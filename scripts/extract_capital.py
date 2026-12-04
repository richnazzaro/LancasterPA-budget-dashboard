"""Extract a capital improvement plan: one row per project, one amount column per plan year.

A capital plan is not an operating budget book: it prints project titles instead of account codes, its columns are
future years rather than budget figures, and its printed totals are department, fund and plan subtotals. It is read as
a family (`capital_matrix`), not by `parse`: its rows never become the canonical `budget_long` tables.

Row shape (this family):
    <project title> <department label> <FY2027 cost> ... <FY2031 cost> <total cost>
    Total <section label> <the same six columns>

Placement (see the book YAML's `capital:` block):
  * the amount row's baseline groups a row — columns sit on slightly different baselines and titles overflow into the
    department column, so neither text order nor x0 sorting rebuilds a row;
  * a cell is assigned to the column whose *right* edge is nearest (amounts are right-aligned), then the cell's tokens
    are joined before converting: thousands print split inside a number ("$ 2 00,000.00");
  * a `Total <label>` row closes the block above it, so every project between two totals belongs to the section its
    closing total names. The row's department label is cosmetic (it glues to a title the column truncates), so the
    section decides placement and the label is only stripped off the title;
  * a label the book YAML does not map stops the run, naming the label and the file.

Writes to the government's processed folder:
    capital_projects_<doc>.csv   one row per project x plan year (long)
    capital_totals_<doc>.csv     every printed department, fund and plan total, per year
    validation_capital_<doc>.csv every reconstructed row and section total against the printed one

Usage:
    python scripts/budget.py --gov lancaster-city --all          (runs through ingest.READERS)
    python scripts/extract_capital.py <pdf> --gov lancaster-city
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import pdfplumber

import govconfig
from budget_common import ROUNDING_TOLERANCE

RE_TOTAL = re.compile(r"^Total\s+(.+)$", re.I)
RE_FY = re.compile(r"^FY\s?(\d{4})$", re.I)
PROJECT_COLUMNS = ["plan_year", "fiscal_year", "fund", "department", "line", "title", "title_printed",
                   "truncated", "amount", "printed_total", "source_doc", "source_page"]
TOTAL_COLUMNS = ["level", "label", "fund", "department", "fiscal_year", "amount", "printed_total",
                 "project_count", "source_doc", "source_page"]
CHECK_COLUMNS = ["check", "level", "label", "fiscal_year", "expected", "actual", "diff", "tolerance",
                 "passed", "note", "source_page"]


class PlanError(Exception):
    """The plan cannot be read as this family (a header the reader does not understand, an unmapped total)."""


def money(tokens):
    """A cell's tokens -> a number. '$', commas and the split spaces inside a printed amount carry no value."""
    s = "".join(tokens).replace("$", "").replace(",", "").replace(" ", "")
    if s in ("", "-", "--"):
        return 0.0
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s)
    except ValueError:
        raise PlanError(f"not an amount: {''.join(tokens)!r}")
    return -v if neg else v


def clusters(tokens, gap=3.0):
    """Group tokens into rows: consecutive baselines within `gap` points belong together (the row pitch is wider)."""
    out, cur, last = [], [], None
    for t in sorted(tokens, key=lambda w: w["bottom"]):
        if last is not None and t["bottom"] - last > gap:
            out.append(cur)
            cur = []
        cur.append(t)
        last = t["bottom"]
    if cur:
        out.append(cur)
    return out


def header(page, prev=None):
    """(where the table starts, title/department boundary, amount area start, column right edges, printed years).

    Most pages continue the table without repeating the column header, so the geometry is read once from the first
    page that prints one (`prev`) and reused: it is the same table on every page."""
    words = [w for w in page.extract_words() if w["text"].strip()]
    dept = [w for w in words if w["text"].lower() == "department"]
    years = [int(m.group(1)) for w in sorted(words, key=lambda w: w["x0"])
             if (m := RE_FY.match(w["text"]))]
    if dept and len(years) >= 2:
        top = max(w["bottom"] for w in words if w["bottom"] <= dept[0]["bottom"] + 6)
        boundary = dept[0]["x0"] - 4
        body = [w for w in words if w["bottom"] > top]
        dollars = [w for w in body if w["text"] == "$"]
        if not dollars:
            raise PlanError("no amount cells below the header")
        area = min(w["x0"] for w in dollars) - 4
        # The right edge of each amount column: the last token of a cell always ends on it. The '$' is not a cell, and
        # a lone '-' ends short of the edge, so the clusters are built from the glide of every printed value.
        xs = sorted({round(w["x1"], 1) for w in body if w["x0"] >= area and "$" not in w["text"]})
        groups = []
        for x in xs:
            if groups and x - groups[-1][-1] <= 60:
                groups[-1].append(x)
            else:
                groups.append([x])
        bounds = [max(g) for g in groups]
        if len(bounds) != len(years) + 1:
            raise PlanError(f"{len(bounds)} amount columns found, but the header prints {len(years)} years "
                            f"plus a total")
        return top, boundary, area, bounds, years
    if prev:
        return 0.0, prev[1], prev[2], prev[3], prev[4]    # a continuation page: the table starts at the top margin
    raise PlanError("no column header line on the page")


def cells_of(cluster, area, bounds):
    """A row's amount cells, left to right: tokens touching (within a couple of points) belong to one cell.

    A wide number starts left of its column's neighbour, so assigning each token by its own position misfiles its
    leading digit. A cell ends where a gap wider than intra-cell kerning begins, and the cell's *last* token sits on
    the column's right edge."""
    toks = sorted((w for w in cluster if w["x0"] >= area), key=lambda w: w["x0"])
    cells, cur = [], []
    for w in toks:
        if cur and w["x0"] - cur[-1]["x1"] > 8:
            cells.append(cur)
            cur = []
        cur.append(w)
    if cur:
        cells.append(cur)
    out = [[] for _ in bounds]
    for cell in cells:
        i = min(range(len(bounds)), key=lambda k: abs(bounds[k] - cell[-1]["x1"]))
        out[i].extend(t["text"] for t in cell)
    return out


def page_rows(page, top, boundary, area, bounds):
    """Every row of one page: the title text, the printed cells in column order, and the raw text."""
    rows = []
    for cluster in clusters([w for w in page.extract_words() if w["bottom"] > top]):
        cells = cells_of(cluster, area, bounds)
        title, dept = [], []
        for w in sorted((w for w in cluster if w["x0"] < area), key=lambda w: w["x0"]):
            (dept if w["x0"] >= boundary else title).append(w["text"])
        if sum(1 for c in cells if c) < 4:
            continue                                  # a wrapped title line, or the page's own furniture
        rows.append({"title": " ".join(title), "dept": " ".join(dept),
                     "amounts": [money(c) for c in cells],
                     "text": " ".join(title + dept)})
    return rows


def strip_label(title, labels):
    """Take a department label out of the title. The column cuts titles, so the label can be glued to the last word.

    Returns (title, torn) where `torn` says the label came out of the middle of a word (a cut title)."""
    torn, words = False, []
    for word in title.split():
        hit = next((lab for lab in labels if word.endswith(lab) and word != lab), None)
        if hit:
            prefix = word[: -len(hit)].strip("$")
            if prefix:
                words.append(prefix)
            torn = True
        elif word.lstrip("$") in labels:
            continue
        else:
            words.append(word)
    return " ".join(w for w in words if w).strip(), torn


def read_plan(pdf_path, cfg):
    """One plan PDF -> (projects, totals). Every row keeps its page."""
    capital = cfg.get("capital") or {}
    sections = capital.get("sections") or {}
    labels = capital.get("labels") or capital.get("row_labels") or capital.get("department_labels") or []
    if not sections:
        raise PlanError("the book YAML has no capital.sections map")
    book_years = [int(y) for y in cfg.get("years") or []]
    projects, totals, buffer = [], [], []
    geom = None
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            if page_no == 1:
                continue                              # the cover prints no table
            geom = header(page, geom)
            top, boundary, area, bounds, years = geom
            if book_years and years != book_years:
                raise PlanError(f"page {page_no}: the header prints {years}, the book YAML says {book_years}")
            for row in page_rows(page, top, boundary, area, bounds):
                m = RE_TOTAL.match(row["text"])
                if m:
                    label = re.sub(r"\s+", " ", m.group(1)).strip()
                    if label not in sections:
                        raise PlanError(f"{pdf_path.name} p{page_no}: printed total {label!r} is not in the book "
                                        f"YAML's capital.sections; known: {', '.join(sorted(sections))}")
                    place = sections[label]
                    level = "department" if place.get("department") else "fund" if place.get("fund") else "plan"
                    for b in buffer:
                        b["fund"], b["department"] = place.get("fund"), place.get("department")
                    projects.extend(buffer)
                    buffer = []
                    totals.append({"level": level, "label": label, "fund": place.get("fund"),
                                   "department": place.get("department"), "amounts": row["amounts"],
                                   "source_page": page_no})
                    continue
                title, torn = strip_label(row["title"], labels)
                # A two-word label can straddle the column edge: the title ends with its first word and the
                # department column holds the rest ("... for 2027-2031 PW" + "ADMIN"). Rejoin them and strip both.
                dept_text, tw = row["dept"].strip(), title.split()
                for lab in labels:
                    if dept_text and lab.endswith(dept_text):
                        head = lab[: len(lab) - len(dept_text)].split()
                        if head and tw[-len(head):] == head:
                            title = " ".join(tw[: -len(head)])
                        break
                if not title:
                    raise PlanError(f"{pdf_path.name} p{page_no}: a row has no title: {row['text']!r}")
                buffer.append({"title": title, "title_printed": row["title"], "truncated": torn,
                               "amounts": row["amounts"], "source_page": page_no,
                               "department_label": row["dept"]})
    if buffer:
        raise PlanError(f"{pdf_path.name}: {len(buffer)} project rows after the last printed total; "
                        "the plan's last section has no closing total")
    return projects, totals, book_years


def checks(projects, totals, years, plan_year):
    """Foot every row and every printed total. House tolerances: $5 a cell, $0.50 a line for a roll-up."""
    out = []

    def add(check, level, label, year, expected, actual, tol, page, note=""):
        diff = actual - expected
        out.append({"check": check, "level": level, "label": label, "fiscal_year": year,
                    "expected": round(expected, 2), "actual": round(actual, 2), "diff": round(diff, 2),
                    "tolerance": tol, "passed": abs(diff) <= tol, "note": note, "source_page": page})

    for p in projects:
        add("line_total", "line", p["title"], plan_year, p["amounts"][-1], sum(p["amounts"][:-1]),
            ROUNDING_TOLERANCE, p["source_page"], "the row's years against its printed total")
    for t in totals:
        members = (projects if t["level"] == "plan" else
                   [p for p in projects if p["fund"] == t["fund"]] if t["level"] == "fund" else
                   [p for p in projects if p["fund"] == t["fund"] and p["department"] == t["department"]])
        for i, year in enumerate(years):
            add("section_total", t["level"], t["label"], year, t["amounts"][i],
                sum(m["amounts"][i] for m in members), 0.5 * max(1, len(members)), t["source_page"],
                f"{len(members)} project rows")
    return out


def write_csv(path, rows, columns):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in columns})


def run_one(pdf_path, cfg, gov):
    projects, totals, years = read_plan(pdf_path, cfg)
    plan_year = cfg.get("budget_year")
    rows = checks(projects, totals, years, plan_year)
    stem = pdf_path.stem
    processed = gov.processed
    processed.mkdir(parents=True, exist_ok=True)
    long_rows = [{"plan_year": plan_year, "fiscal_year": year, "fund": p["fund"],
                  "department": p["department"] or "", "line": i, "title": p["title"],
                  "title_printed": p["title_printed"], "truncated": str(p["truncated"]).lower(),
                  "amount": amount, "printed_total": p["amounts"][-1],
                  "source_doc": pdf_path.name, "source_page": p["source_page"]}
                 for i, p in enumerate(projects, start=1)
                 for year, amount in zip(years, p["amounts"][:-1])]
    total_rows = [{"level": t["level"], "label": t["label"], "fund": t["fund"] or "",
                   "department": t["department"] or "", "fiscal_year": year, "amount": amount,
                   "printed_total": t["amounts"][-1],
                   "project_count": (len(projects) if t["level"] == "plan" else
                                     sum(1 for p in projects if p["fund"] == t["fund"] and
                                         (t["level"] == "fund" or p["department"] == t["department"]))),
                   "source_doc": pdf_path.name, "source_page": t["source_page"]}
                  for t in totals for year, amount in zip(years, t["amounts"][:-1])]
    write_csv(processed / f"capital_projects_{stem}.csv", long_rows, PROJECT_COLUMNS)
    write_csv(processed / f"capital_totals_{stem}.csv", total_rows, TOTAL_COLUMNS)
    write_csv(processed / f"validation_capital_{stem}.csv", rows, CHECK_COLUMNS)
    failed = [c for c in rows if not c["passed"]]
    print(f"{pdf_path.name}: {len(projects)} projects, {len(totals)} printed totals, {len(rows)} checks, "
          f"{len(failed)} failed")
    for t in totals:
        if t["level"] != "department":
            print(f"  {t['level']:<10} {t['label']:<28} "
                  + "  ".join(f"{v:>14,.0f}" for v in t["amounts"]))
    for c in failed[:20]:
        print(f"  FAIL p{c['source_page']} [{c['level']}] {c['label']} {c['fiscal_year']}: "
              f"{c['actual']:,.0f} vs printed {c['expected']:,.0f} (diff {c['diff']:+,.0f}, "
              f"tol {c['tolerance']:,.0f})")
    return 0 if not failed else 1


def run(gov, pdfs):
    status = 0
    for pdf in pdfs:
        cfg = govconfig.book_config(gov.id, pdf.name) or {}
        try:
            status = max(status, run_one(pdf, cfg, gov))
        except PlanError as e:
            print(f"{pdf.name}: {e}")
            status = max(status, 1)
    return status


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read a capital improvement plan (capital_matrix).")
    ap.add_argument("pdf", nargs="+")
    ap.add_argument("--gov", required=True)
    args = ap.parse_args(argv)
    gov = govconfig.resolve_government(args.gov)
    return run(gov, [Path(p) for p in args.pdf])


if __name__ == "__main__":
    sys.exit(main())
