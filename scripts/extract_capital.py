"""Extract a capital improvement plan: one row per project, one cost column per plan year.

A capital plan is not an operating budget book: it prints project titles instead of account codes, its columns are
future years (and, in some plans, how each project is funded) rather than budget figures, and its printed totals are
department, fund and plan subtotals. It is read as a family (`capital_matrix`), not by `parse`: its rows never become
the canonical `budget_long` tables.

Row shape (this family):
    <project title> <FY2026 cost> ... <FY2030 cost> <total> [<funded> <funding sources...> <total unfunded> <...>]
    Total <section label> <the same columns>

Columns come from the printed header, never from a fixed count: a cell starts at its printed `$` (the distinct `$`
positions on the page are the columns), a header label belongs to the column it sits over, and the label decides the
role — `FY<year>` is a plan year, `Total` the row's printed total, `Funded` the total funded, `Total Unfunded` the
total unfunded; every other label is a funding source, and the sources before `Total Unfunded` are the funded ones.

Placement (see the book YAML's `capital:` block):
  * the amount row's baseline groups a row — columns sit on slightly different baselines, so neither text order nor
    x0 sorting rebuilds a row;
  * a token belongs to the column whose printed start is the nearest one at or before it (amounts are left-aligned
    from the `$`; a bare dash sits centred in its cell);
  * a `Total <label>` row closes the block above it, so every project between two totals belongs to the section its
    closing total names. A row label the plan prints is cosmetic: it prints as its own text run over a title the
    column cuts, and its characters are dropped before words are made (drop_label_chars), so the label never
    interleaves into the title;
  * a label the book YAML does not map stops the run, naming the label and the file.

Writes to the government's processed folder:
    capital_projects_<doc>.csv   one row per project x plan year (long), with the row's printed total and its funded
                                 and unfunded totals where the plan prints them
    capital_totals_<doc>.csv     every printed department, fund and plan total, per year, with its printed total
    capital_funding_<doc>.csv    one row per project x printed funding source (kind: funded / unfunded)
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
from pdfplumber.utils import extract_words

import govconfig
from budget_common import ROUNDING_TOLERANCE

RE_TOTAL = re.compile(r"^Total\s+(.+)$", re.I)
RE_FY = re.compile(r"^FY\s?(\d{4})\b", re.I)
DASHES = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2013": "-", "\u2014": "-"})
PROJECT_COLUMNS = ["plan_year", "fiscal_year", "fund", "department", "line", "title", "title_printed",
                   "truncated", "amount", "printed_total", "funded", "unfunded", "source_doc", "source_page"]
TOTAL_COLUMNS = ["level", "label", "fund", "department", "fiscal_year", "amount", "printed_total",
                 "project_count", "source_doc", "source_page"]
FUNDING_COLUMNS = ["line", "label", "kind", "amount", "source_doc", "source_page"]
CHECK_COLUMNS = ["check", "level", "label", "fiscal_year", "expected", "actual", "diff", "tolerance",
                 "passed", "note", "source_page"]


class PlanError(Exception):
    """The plan cannot be read as this family (a header the reader does not understand, an unmapped total)."""


def money(tokens):
    """A cell's tokens -> a number. '$', commas and the split spaces inside a printed amount carry no value."""
    s = "".join(tokens).translate(DASHES).replace("$", "").replace(",", "").replace(" ", "")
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


def column_starts(words):
    """The printed left edge of each amount column: the distinct x positions of the '$' glyph, merged within 2.5 pt."""
    xs = sorted(w["x0"] for w in words if w["text"] == "$")
    groups = []
    for x in xs:
        if groups and x - groups[-1][-1] <= 2.5:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [round(min(g), 1) for g in groups]


def column_role(label):
    """What a printed column label means. No government, year or source name is in this rule: the label says it."""
    text = re.sub(r"\s+", " ", label or "").strip()
    m = RE_FY.match(text)
    if m:
        return "year", int(m.group(1))
    low = text.lower()
    if low in ("total", "total cost"):
        return "total", None
    if low == "funded":
        return "funded", None
    if low in ("total unfunded", "total unfunded cost"):
        return "unfunded", None
    return "source", None


def header(page, prev=None):
    """The table's geometry: (where rows start, title boundary, column starts, columns with their printed labels).

    Most pages continue the table without repeating the header, so it is read once from the first page that prints
    one (`prev`) and reused: it is the same table on every page."""
    words = [w for w in page.extract_words() if w["text"].strip()]
    starts = column_starts(words)
    first_cell = min((w["bottom"] for w in words if w["text"] == "$"), default=None)
    if len(starts) >= 2 and first_cell is not None:
        head = [w for w in words if w["bottom"] < first_cell - 2]
        # A header labels each column and names the table to the left of the first one.
        if head and any(w["x1"] < starts[0] for w in head):
            boundary = starts[0] - 10
            labels = [[] for _ in starts]
            for w in sorted(head, key=lambda w: w["x0"]):
                i = max((k for k, s in enumerate(starts) if s <= w["x0"] + 3), default=None)
                if i is None or w["x0"] < boundary:
                    continue
                labels[i].append(w["text"])
            cols = []
            for start, parts in zip(starts, labels):
                label = re.sub(r"\s+", " ", " ".join(parts)).strip()
                role, year = column_role(label)
                cols.append({"start": start, "label": label, "role": role, "year": year})
            years = [c["year"] for c in cols if c["role"] == "year"]
            if years:
                return max(w["bottom"] for w in head) + 0.5, boundary, starts, cols, years
    if prev:
        return 0.0, prev[1], prev[2], prev[3], prev[4]    # a continuation page: the table starts at the top margin
    raise PlanError("no column header line on the page")


def drop_label_chars(chars, labels):
    """Which of the page's characters belong to a printed row label.

    A label prints as its own text run on the row's baseline, and a title the column cuts runs into
    it: the two runs overlap in x, and word-making sorts characters by x, so the label interleaves
    into the title ("Design PhasWeATER", where the run "WATER" was printed over the cut "Phase").
    Each label prints whole and consecutive in the PDF's own character order however it overlaps
    the title, so matching the book YAML's labels in that order finds every label run. Longest
    label first and a run already matched is not matched again, so "WATER" is never taken out of
    "STORMWATER M". The characters left are the title's own, cut where the column cut it.
    """
    drop = [False] * len(chars)
    labs = sorted((l for l in labels if l), key=len, reverse=True)
    if not labs:
        return drop
    text = "".join(c["text"] for c in chars)
    for lab in labs:
        k = len(lab)
        start = 0
        while True:
            i = text.find(lab, start)
            if i < 0:
                break
            if not any(drop[i:i + k]):
                for j in range(i, i + k):
                    drop[j] = True
                start = i + k
            else:
                start = i + 1
    return drop


def page_rows(page, top, boundary, starts, cols, labels=()):
    """Every row of one page: its title text, one value per column, and the row's raw text.

    The title is read from the page's characters with the row labels' characters dropped (see
    drop_label_chars), so the label never interleaves into the title. `labels` keeps the label in
    the row's raw text, as the old reading printed it.
    """
    chars = [c for c in page.chars if c["bottom"] > top]
    drop = drop_label_chars(chars, labels)
    tagged = [dict(c, lab=d) for c, d in zip(chars, drop)]
    rows = []
    for cluster in clusters(tagged):
        cells = [[] for _ in starts]
        title = []
        for w in sorted(extract_words([c for c in cluster if not c["lab"]]), key=lambda w: w["x0"]):
            i = max((k for k, s in enumerate(starts) if s <= w["x0"] + 3), default=None)
            if i is None:
                title.append(w["text"])
            else:
                cells[i].append(w["text"])
        if sum(1 for c in cells if c) < 3:
            continue                                  # a section heading, a wrapped title line, or page furniture
        printed = " ".join(w["text"] for w in sorted(extract_words(cluster), key=lambda w: w["x0"])
                           if w["x0"] < starts[0] - 3)
        rows.append({"labels": printed, "title": " ".join(title),
                     "values": [money(c) for c in cells]})
    return rows


def strip_labels(title, labels):
    """Take a printed row label out of the title. The column can cut a title, so a label may be glued to the last
    word. Returns (title, torn), `torn` = the label came out of the middle of a word."""
    torn = False
    for lab in sorted(labels, key=len, reverse=True):
        if not lab or not title:
            continue
        if title == lab:
            return "", torn
        if title.endswith(" " + lab):
            title = title[: -len(lab) - 1].rstrip()
            continue
        if title.endswith(lab):
            prefix = title[: -len(lab)]
            if prefix and prefix[-1] not in " ":
                title = prefix.rstrip("$").rstrip()
                torn = True
    return title.strip(), torn


def value_of(cols, values, role):
    """The printed value for one role on a row (0.0 when the plan prints no such column)."""
    return next((values[i] for i, c in enumerate(cols) if c["role"] == role), 0.0)


def source_sum(cols, values, kind):
    """The sum of the printed funding-source columns on one side (funded = before `Total Unfunded`)."""
    u = next((i for i, c in enumerate(cols) if c["role"] == "unfunded"), len(cols))
    return sum(values[i] for i, c in enumerate(cols)
               if c["role"] == "source" and (i < u if kind == "funded" else i > u))


def read_plan(pdf_path, cfg):
    """One plan PDF -> (projects, totals, cols, years). Every row keeps its page and its printed figures."""
    capital = cfg.get("capital") or {}
    sections = {k.translate(DASHES): v for k, v in (capital.get("sections") or {}).items()}
    labels = capital.get("labels") or capital.get("row_labels") or capital.get("department_labels") or []
    if not sections:
        raise PlanError("the book YAML has no capital.sections map")
    book_years = [int(y) for y in cfg.get("years") or []]
    # The pages that print the table (a plan can end with charts that sit in the same columns). No range: every page.
    pages = (cfg.get("pages") or {}).get("projects") or []
    wanted = (lambda n: any((n == p) if isinstance(p, int) else (p[0] <= n <= p[1]) for p in pages)) if pages \
        else (lambda n: True)
    projects, totals, buffer = [], [], []
    geom = None
    with pdfplumber.open(pdf_path) as pdf:
        for page_no, page in enumerate(pdf.pages, start=1):
            if page_no == 1 or not wanted(page_no):
                continue                              # the cover, or a page the book YAML leaves out
            if geom is None and not any(w["text"] == "$" for w in page.extract_words()):
                continue                              # a narrative page before the first table
            geom = header(page, geom)
            top, boundary, starts, cols, years = geom
            if book_years and years != book_years:
                raise PlanError(f"page {page_no}: the header prints {years}, the book YAML says {book_years}")
            for row in page_rows(page, top, boundary, starts, cols, labels):
                m = RE_TOTAL.match(row["labels"])
                if m:
                    label = re.sub(r"\s+", " ", m.group(1)).translate(DASHES).strip()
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
                                   "department": place.get("department"), "values": row["values"],
                                   "source_page": page_no})
                    continue
                # `row["title"]` is the title's own characters, with the label run already dropped
                # (see drop_label_chars). `truncated` keeps its old meaning — a label printed glued
                # to the title's last word, so the column cut the title where the label begins —
                # which is read off the printed text, where the label is still in it.
                title = row["title"]
                _, torn = strip_labels(row["labels"], labels)
                if not title:
                    raise PlanError(f"{pdf_path.name} p{page_no}: a row has no title: {row['labels']!r}")
                buffer.append({"title": title, "title_printed": row["labels"], "truncated": torn,
                               "values": row["values"], "source_page": page_no})
    if buffer:
        raise PlanError(f"{pdf_path.name}: {len(buffer)} project rows after the last printed total; "
                        "the plan's last section has no closing total")
    return projects, totals, cols, book_years


def checks(projects, totals, cols, years, plan_year):
    """Foot every row and every printed total. House tolerances: $5 a cell, $0.50 a line for a roll-up."""
    out = []

    def add(check, level, label, year, expected, actual, tol, page, note=""):
        diff = actual - expected
        out.append({"check": check, "level": level, "label": label, "fiscal_year": year,
                    "expected": round(expected, 2), "actual": round(actual, 2), "diff": round(diff, 2),
                    "tolerance": tol, "passed": abs(diff) <= tol, "note": note, "source_page": page})

    has_funded = any(c["role"] == "funded" for c in cols)
    has_unfunded = any(c["role"] == "unfunded" for c in cols)
    for p in projects:
        v = p["values"]
        add("line_total", "line", p["title"], plan_year, value_of(cols, v, "total"),
            sum(v[i] for i, c in enumerate(cols) if c["role"] == "year"),
            ROUNDING_TOLERANCE, p["source_page"], "the row's years against its printed total")
        if has_funded:
            add("line_funded", "line", p["title"], plan_year, value_of(cols, v, "funded"),
                source_sum(cols, v, "funded"), ROUNDING_TOLERANCE, p["source_page"],
                "the funded sources against the funded total")
        if has_unfunded:
            add("line_unfunded", "line", p["title"], plan_year, value_of(cols, v, "unfunded"),
                source_sum(cols, v, "unfunded"), ROUNDING_TOLERANCE, p["source_page"],
                "the unfunded sources against the unfunded total")
        if has_funded and has_unfunded:
            add("line_funded_and_unfunded", "line", p["title"], plan_year, value_of(cols, v, "total"),
                value_of(cols, v, "funded") + value_of(cols, v, "unfunded"), ROUNDING_TOLERANCE,
                p["source_page"], "funded + unfunded against the row's total")
    for t in totals:
        members = (projects if t["level"] == "plan" else
                   [p for p in projects if p["fund"] == t["fund"]] if t["level"] == "fund" else
                   [p for p in projects if p["fund"] == t["fund"] and p["department"] == t["department"]])
        for i, c in enumerate(cols):
            if c["role"] != "year":
                continue
            add("section_total", t["level"], t["label"], c["year"], t["values"][i],
                sum(m["values"][i] for m in members), 0.5 * max(1, len(members)), t["source_page"],
                f"{len(members)} project rows")
        for role, present in (("funded", has_funded), ("unfunded", has_unfunded)):
            idx = next((k for k, c in enumerate(cols) if c["role"] == role), None)
            if present and idx is not None:
                add("section_" + role, t["level"], t["label"], plan_year, t["values"][idx],
                    sum(m["values"][idx] for m in members), 0.5 * max(1, len(members)), t["source_page"],
                    f"{len(members)} project rows")
    return out


def write_csv(path, rows, columns):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        for r in rows:
            w.writerow({c: r.get(c, "") for c in columns})


def run_one(pdf_path, cfg, gov):
    projects, totals, cols, years = read_plan(pdf_path, cfg)
    plan_year = cfg.get("book_year")
    rows = checks(projects, totals, cols, years, plan_year)
    stem = pdf_path.stem
    processed = gov.processed
    processed.mkdir(parents=True, exist_ok=True)
    has_funded = any(c["role"] == "funded" for c in cols)
    has_unfunded = any(c["role"] == "unfunded" for c in cols)
    year_cols = [k for k, c in enumerate(cols) if c["role"] == "year"]
    un = next((i for i, c in enumerate(cols) if c["role"] == "unfunded"), len(cols))
    long_rows, funding_rows = [], []
    for i, p in enumerate(projects, start=1):
        tot = value_of(cols, p["values"], "total")
        funded = value_of(cols, p["values"], "funded") if has_funded else ""
        unfunded = value_of(cols, p["values"], "unfunded") if has_unfunded else ""
        for k in year_cols:
            long_rows.append({"plan_year": plan_year, "fiscal_year": cols[k]["year"], "fund": p["fund"],
                              "department": p["department"] or "", "line": i, "title": p["title"],
                              "title_printed": p["title_printed"], "truncated": str(p["truncated"]).lower(),
                              "amount": p["values"][k], "printed_total": tot, "funded": funded,
                              "unfunded": unfunded, "source_doc": pdf_path.name, "source_page": p["source_page"]})
        for k, c in enumerate(cols):
            if c["role"] == "source" and p["values"][k]:
                funding_rows.append({"line": i, "label": c["label"],
                                     "kind": "unfunded" if k > un else "funded",
                                     "amount": p["values"][k], "source_doc": pdf_path.name,
                                     "source_page": p["source_page"]})
    total_rows = [{"level": t["level"], "label": t["label"], "fund": t["fund"] or "",
                   "department": t["department"] or "", "fiscal_year": cols[k]["year"], "amount": t["values"][k],
                   "printed_total": value_of(cols, t["values"], "total"),
                   "project_count": (len(projects) if t["level"] == "plan" else
                                     sum(1 for p in projects if p["fund"] == t["fund"] and
                                         (t["level"] == "fund" or p["department"] == t["department"]))),
                   "source_doc": pdf_path.name, "source_page": t["source_page"]}
                  for t in totals for k in year_cols]
    write_csv(processed / f"capital_projects_{stem}.csv", long_rows, PROJECT_COLUMNS)
    write_csv(processed / f"capital_totals_{stem}.csv", total_rows, TOTAL_COLUMNS)
    write_csv(processed / f"capital_funding_{stem}.csv", funding_rows, FUNDING_COLUMNS)
    write_csv(processed / f"validation_capital_{stem}.csv", rows, CHECK_COLUMNS)
    failed = [c for c in rows if not c["passed"]]
    print(f"{pdf_path.name}: {len(projects)} projects, {len(totals)} printed totals, {len(rows)} checks, "
          f"{len(failed)} failed")
    for t in totals:
        if t["level"] != "department":
            print(f"  {t['level']:<10} {t['label']:<40} "
                  + "  ".join(f"{t['values'][k]:>14,.0f}" for k in year_cols)
                  + f"  | total {value_of(cols, t['values'], 'total'):>14,.0f}")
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
