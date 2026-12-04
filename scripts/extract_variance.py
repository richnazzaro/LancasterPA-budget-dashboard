"""Extract and check a government's Revenue and Expense Summary reports (layout family variance_rows).

    python scripts/extract_variance.py                 # every variance_rows book of the government
    python scripts/extract_variance.py --gov <id>      # a government

Some governments publish their budget as per-fund summary reports (OpenBook "Budget Book Print Page"
exports) instead of the detailed Department Account books. Each fund prints four reports, in this order:

    <Fund>- <y0>/<y1> Budgeted Revenues      rows by department account (A1111, B1117, ...)
    <Fund>- <y0>/<y1> Budgeted Expenses      rows by department account
    <Fund>- <y0>/<y1> Budgeted Revenues      rows by object account (6100 Taxes, 6111 Real Estate ...)
    <Fund>- <y0>/<y1> Budgeted Expenses      rows by object account

Every row prints four amounts: the two budget years, their variance and the % change. Object accounts come in two
levels: a group (a code ending 00 with children, e.g. 6100 Taxes) and its child accounts (6111, 6112, ...). A code
ending 00 with no children is an ordinary account (the reports print 6800 Over/Short and 6800 Hold twice). The group's
children add to the group, and the groups add to the report's printed Grand Total. A department account's amount is
that department's total; the reports print no account-by-department pairing, so an object account belongs to the
fund, not to a department.

The book YAML (layout_family variance_rows) names the PDF (saved in the sources folder's `folder`), the budget year,
the two printed years and a `fund_titles` map from the fund title printed in each heading to the fund name used
everywhere else. A printed fund title with no entry stops the run.

Checks (each report, each printed year; $5 allowed for rounding):
  - the department rows add to the printed Grand Total;
  - the object groups add to the printed Grand Total, and each group's children add to the group;
  - the variance column = year 1 - year 0, and the % change column = variance / year 0 (0 when year 0 is 0);
  - a fund's totals of the budget year against the government's budget resolution, when
    resolutions_<route>.csv has a row for that year (the resolution reader's own check runs the other way).

Reported, not failed: a fund's totals of the older year against every budget book of layout family xposition_rows
that prints the same year (the books' line_items_<book>.csv, summed by fund and side). A newer report may restate the
older year and the site shows the newest book that prints it, so the differences go to
crosscheck_<year>_<book>_vs_<report>.csv, as the books' own cross-check does.

A check over the tolerance fails the run unless governments/<id>/notes/known_issues.csv lists it (same source_doc,
page and label); it is still written with the note.

Writes, to the government's processed folder:
    summaries_<route>.csv              every printed row, one row per account and year pair
    validation_summaries_<route>.csv   every check
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
import govconfig  # noqa: E402

FAMILY = "variance_rows"
BOOK_FAMILY = "xposition_rows"      # the detailed books whose per-fund totals the summaries are checked against
TOLERANCE = 5                       # dollars, printed amounts
PCT_TOLERANCE = 0.011               # percentage points, printed to two decimals
VARIANCE_TOLERANCE = 1              # dollars, the printed variance against the two printed amounts

COLUMNS = ["budget_year", "fund", "side", "level", "code", "name", "category", "amount_2026", "amount_2027", "variance",
           "pct_change", "source_doc", "source_page"]
VALIDATION_COLUMNS = ["budget_year", "source_doc", "fund", "side", "check", "label", "column", "printed", "computed",
                      "diff", "passed", "known_issue", "source_page"]
LEVELS = ("department", "group", "account", "total")

MONEY_RE = re.compile(r"^\(?\$?[\d,]+\.\d{2}\)?$")
PCT_RE = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?%\)?$")
ORG_RE = re.compile(r"^[A-Z]{1,2}\d{4}$")
OBJECT_RE = re.compile(r"^\d{4}$")
HEADER_RE = re.compile(r"^\d{4} Budget \d{4} Budget Variance % Change$")
SECTION_RE = re.compile(r"^(?P<fund>.+?)-\s*(?P<y0>\d{4})/(?P<y1>\d{4})\s+Budgeted\s+(?P<side>Revenues|Expenses)$")
EDGE_SLACK = 3                      # points: a right-aligned amount ends within this of its column's edge


def number(text):
    """An amount or percentage as printed: parentheses mean negative."""
    negative = text.startswith("(") and text.endswith(")")
    value = float(re.sub(r"[(),$%]", "", text))
    return -value if negative else value


def page_lines(page):
    """The page's words as (top, words left to right) lines, a line being words within 2 points of its top."""
    words = sorted((w for w in page.extract_words() if w["text"].strip()), key=lambda w: (w["top"], w["x0"]))
    lines = []
    for w in words:
        if lines and abs(w["top"] - lines[-1][0]) <= 2.0:
            lines[-1][1].append(w)
        else:
            lines.append((w["top"], [w]))
    return [(top, sorted(ws, key=lambda w: w["x0"])) for top, ws in lines]


def column_edges(lines):
    """Right edges of the four amount columns, from the first line printing four amounts."""
    for _top, ws in lines:
        cells = [w for w in ws if MONEY_RE.match(w["text"]) or PCT_RE.match(w["text"])]
        if len(cells) == 4:
            return [w["x1"] for w in cells]
    return None


def read_book(path):
    """Every report of the PDF: [{'fund_title', 'side', 'page', 'items': [...]}], in printed order.

    An item is one account row: {'code', 'name', 'page', 'amounts': [y0, y1, variance, pct] or None}."""
    books, block, item = [], None, None

    def close():
        nonlocal item
        if item is not None and item["amounts"] is not None:
            block["items"].append(item)
        item = None

    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            lines = page_lines(page)
            edges = column_edges(lines)
            if edges is None:
                raise ValueError(f"p{page_no}: no line prints four amounts, so the columns cannot be placed")
            for _top, ws in lines:
                text = " ".join(w["text"] for w in ws)
                heading = SECTION_RE.match(text)
                if heading:
                    close()
                    if block is not None:
                        books.append(block)
                    block = {"fund_title": heading["fund"].strip(), "side": heading["side"], "page": page_no,
                             "year0": int(heading["y0"]), "year1": int(heading["y1"]), "items": []}
                    continue
                if HEADER_RE.match(text):
                    continue
                cells = [w for w in ws if MONEY_RE.match(w["text"]) or PCT_RE.match(w["text"])]
                label_words = [w for w in ws if not (MONEY_RE.match(w["text"]) or PCT_RE.match(w["text"]))]
                first = label_words[0]["text"] if label_words else ""
                if ORG_RE.match(first) or OBJECT_RE.match(first):
                    close()
                    item = {"code": first, "name": "", "page": page_no, "amounts": None}
                    label_words = label_words[1:]
                    if label_words and label_words[0]["text"] == "-":
                        label_words = label_words[1:]
                elif text.startswith("Grand Total"):
                    close()
                    item = {"code": "Grand Total", "name": "", "page": page_no, "amounts": None}
                    label_words = label_words[2:]
                elif item is None:
                    continue                      # a cover line (report title, fund name, the dates)
                if cells:
                    if item["amounts"] is not None:
                        raise ValueError(f"p{page_no}: one row prints two amount lines: {text!r}")
                    placed = {}
                    for w in cells:
                        i = next((i for i, edge in enumerate(edges) if w["x1"] <= edge + EDGE_SLACK), None)
                        if i is None:
                            raise ValueError(f"p{page_no}: an amount lies right of the last column: {text!r}")
                        placed[i] = w["text"]
                    item["amounts"] = [number(placed[i]) if i in placed else None for i in range(4)]
                if label_words:
                    item["name"] = (item["name"] + " " + " ".join(w["text"] for w in label_words)).strip()
            close()
    if block is not None:
        books.append(block)
    return books


def classify(block):
    """'department' or 'object' for one report, checking that every row is code-tagged the same way."""
    codes = [i["code"] for i in block["items"] if i["code"] != "Grand Total"]
    if not codes:
        return "department"
    orgs = sum(1 for c in codes if ORG_RE.match(c))
    if orgs == len(codes):
        return "department"
    if orgs == 0:
        return "object"
    raise ValueError(f"{block['fund_title']} {block['side']}: department and object codes in one report ({codes[:6]})")


def groups_of(items):
    """{group code: [child codes]} for one object report, read in printed order.

    A group is an account code ending 00 followed by at least one row that is not itself a 00 code. The children are
    the rows printed under it until the next 00 code: the County's chart nests them by position, not by prefix (the
    2027 reports print 7638 and 7693 under 7300 Purchased Services). A 00 code with no children under it is an
    ordinary account (the reports print 6800 Over/Short and 6800 Hold as two such rows)."""
    groups = {}
    codes = [i["code"] for i in items]
    i, n = 0, len(codes)
    while i < n:
        code = codes[i]
        if code.endswith("00"):
            j = i + 1
            kids = []
            while j < n and not codes[j].endswith("00"):
                kids.append(codes[j])
                j += 1
            if kids:
                groups[code] = kids
                i = j
                continue
        i += 1
    return groups


def known_file(gov):
    return gov.notes / "known_issues.csv"


def load_known(gov):
    if not known_file(gov).exists():
        return []
    with known_file(gov).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def output_files(gov):
    """(rows CSV, checks CSV) in the government's processed folder, named after its route."""
    return (gov.processed / f"summaries_{gov['route']}.csv",
            gov.processed / f"validation_summaries_{gov['route']}.csv")


def fund_names(gov):
    """{code prefix: fund name} from mapping/funds.csv; '' is the primary fund (its rows print no fund code)."""
    out = {}
    path = gov.mapping / "funds.csv"
    if path.exists():
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                out[r["code_prefix"].strip()] = r["name"]
    out.setdefault("", gov.primary_fund)
    return out


def book_totals(year, gov):
    """{(fund, side): (printed total, book, page)} for every budget book of BOOK_FAMILY printing `year`.

    A book's per-fund total is the sum of its line items (blank fund = the primary fund), except the primary fund's,
    where the book's own printed Grand Total wins: the 2026 book's expense lines add up $10 off its printed total, a
    difference notes/known_issues.csv already documents, and the summaries are compared with what the book prints."""
    out, names = {}, fund_names(gov)
    for stem, cfg in sorted(gov.books_of(BOOK_FAMILY).items()):
        path = gov.processed / f"line_items_{stem}.csv"
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        column = f"budget_{year}"
        if not rows or column not in rows[0]:
            continue
        sums = defaultdict(float)
        for r in rows:
            sums[(names.get(r["fund"].strip(), r["fund"].strip() or gov.primary_fund), r["side"])] += \
                float(r[column] or 0)
        for key, total in sums.items():
            out.setdefault(key, (total, cfg["source_doc"], 0))
        validation = gov.processed / f"validation_{stem}.csv"
        if not validation.exists():
            continue
        with validation.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if (r["check"] == "grand total vs departments" and r["column"] == column
                        and r["label"] in (f"{gov.primary_fund} revenue", f"{gov.primary_fund} expense")):
                    out[(gov.primary_fund, r["label"].split()[-1])] = \
                        (float(r["printed"]), cfg["source_doc"], int(r["source_page"]))
    return out


def resolution_totals(year, gov):
    """[(column, printed)] for the budget resolution of `year`, or [] when resolutions_<route>.csv has none."""
    path = gov.processed / f"resolutions_{gov['route']}.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["budget_year"] == str(year)]
    return rows


def run(cfg, known, gov):
    """(rows, checks) for one book."""
    doc = cfg["source_doc"]
    year1 = cfg["budget_year"]
    year0 = cfg.get("years", [None, year1])[0]
    titles = cfg.get("fund_titles") or {}
    rows, checks = [], []

    def check(name, label, column, printed, computed, source_page, source_doc=doc, tolerance: float = TOLERANCE):
        diff = printed - computed
        ok = abs(diff) <= tolerance
        note = "" if ok else next((k["note"] for k in known if k["source_doc"] == source_doc
                                   and str(k["source_page"]) == str(source_page) and k["label"] == label), "")
        checks.append({"budget_year": year1, "source_doc": source_doc, "check": name, "label": label,
                       "column": column, "printed": printed, "computed": computed, "diff": diff, "passed": ok,
                       "known_issue": note, "source_page": source_page})

    for block in read_book(gov.source_path(doc)):
        fund = titles.get(block["fund_title"])
        if not fund:
            raise ValueError(f"{doc} p{block['page']}: the fund title {block['fund_title']!r} has no entry in "
                             f"fund_titles of its book YAML")
        if (year0, year1) != (block["year0"], block["year1"]):
            raise ValueError(f"{doc} p{block['page']}: the report prints {block['year0']}/{block['year1']}, "
                             f"the book YAML says {year0}/{year1}")
        side = "revenue" if block["side"] == "Revenues" else "expense"
        total = next((i for i in block["items"] if i["code"] == "Grand Total"), None)
        if total is None:
            raise ValueError(f"{doc} p{block['page']}: {fund} {side} report prints no Grand Total")
        items = [i for i in block["items"] if i["code"] != "Grand Total"]
        level = classify(block)
        children = groups_of(items) if level == "object" else {}
        # Categories are the same in prior years' books: the two printed digits of the account code name its group
        # (61 Taxes, 72 Supplies). The 2027 print nests 7638 and 7693 under 7300 Purchased Services, but their code
        # says 76, and the books print 76xx as "Expense 76", so the category follows the code, not the nesting.
        prefix_names = {code[:2]: item["name"] for code, item in
                        ((i["code"], i) for i in items if i["code"] in children)}

        def category_of(code):
            return prefix_names.get(code[:2], f"{side.title()} {code[:2]}")

        def emit(item, row_level):
            a = item["amounts"]
            # the account's category is its code's group name (6100 Taxes, 7200 Supplies), as the books group them;
            # a group is its own category
            category = (item["name"] if row_level == "group" else category_of(item["code"])
                        if row_level == "account" else "")
            rows.append({"budget_year": year1, "fund": fund, "side": side, "level": row_level,
                         "code": "" if row_level == "total" else item["code"],
                         "name": "Grand Total" if row_level == "total" else item["name"],
                         "category": category,
                         "amount_2026": a[0], "amount_2027": a[1], "variance": a[2], "pct_change": a[3],
                         "source_doc": doc, "source_page": item["page"]})

        for item in items:
            emit(item, "department" if level == "department" else
                 ("group" if item["code"] in children else "account"))
        emit(total, "total")

        for col, year in ((0, year0), (1, year1)):
            printed = total["amounts"][col]
            # an object report's rows nest: children belong to their group, so only groups (and accounts under
            # no group) make the total; a department report's rows are all departments
            child_codes = {c for kids in children.values() for c in kids}
            counted = (items if level == "department"
                       else [i for i in items if i["code"] in children or i["code"] not in child_codes])
            computed = sum(i["amounts"][col] or 0 for i in counted)
            what = "department rows" if level == "department" else "object groups"
            check(f"{what} add to the Grand Total", f"{fund} {side} {year}", str(year), printed, computed,
                  total["page"])
        if level == "object":
            for group, kids in children.items():
                page = next(i["page"] for i in items if i["code"] == group)
                name = next(i["name"] for i in items if i["code"] == group)
                for col, year in ((0, year0), (1, year1)):
                    printed = next(i["amounts"][col] for i in items if i["code"] == group)
                    computed = sum(i["amounts"][col] or 0 for i in items if i["code"] in kids)
                    check("child accounts add to their group", f"{group} {name} {year}", str(year), printed,
                          computed, page)
        for item in items:
            a = item["amounts"]
            if None in (a[0], a[1], a[2]):
                continue
            check("variance = year 1 - year 0", f"{item['code']} {item['name']}", "variance", a[2], a[1] - a[0],
                  item["page"], tolerance=VARIANCE_TOLERANCE)
            if a[3] is None:
                continue
            base = a[0]
            computed = ((a[1] - base) / base * 100) if base else 0.0
            check("percent change", f"{item['code']} {item['name']}", "% change", a[3], computed, item["page"],
                  tolerance=PCT_TOLERANCE)

    # The older year against the detailed books: reported, not failed (the newest book that prints a year is the one
    # the site shows, so a newer report may restate it; ingest.py's crossbook reports the same way).
    restatements = []
    if year0:
        for (fund, side), (printed, book_doc, book_page) in sorted(book_totals(year0, gov).items()):
            mine = next((r["amount_2026"] for r in rows
                         if r["level"] == "total" and r["fund"] == fund and r["side"] == side), None)
            if mine is None:
                continue
            restatements.append({"fiscal_year": year0, "fund": fund, "side": side, "older": printed,
                                 "newer": mine, "diff": mine - printed, "older_doc": book_doc,
                                 "newer_doc": doc, "older_page": book_page,
                                 "differs": abs(mine - printed) > TOLERANCE})

    return rows, checks, restatements


def run_against_resolution(rows, checks, gov, year1):
    """Check the summary's budget-year totals against the resolution of the same year ($5)."""
    resolution = resolution_totals(year1, gov)
    if not resolution:
        return False
    primary = gov.primary_fund
    printed = {(r["column"], r["role"]): r for r in resolution if r["column"]}
    # a fund's Grand Total prints once per report block (department and object), so count it once per fund and side
    mine = list({(r["fund"], r["side"]): r for r in rows
                 if r["level"] == "total" and r["budget_year"] == year1}.values())

    def total_of(funds, side):
        return sum(r["amount_2027"] or 0 for r in mine if r["fund"] in funds and r["side"] == side)

    pairs = [(("general_fund", "receipts_total"), "revenue", {primary}),
             (("general_fund", "exp_total"), "expense", {primary})]
    others = {r["fund"] for r in mine} - {primary}
    pairs += [(("other_funds", "receipts_total"), "revenue", others),
              (("other_funds", "exp_total"), "expense", others)]
    for (column, role), side, funds in pairs:
        cell = printed.get((column, role))
        if cell is None:
            continue
        computed = total_of(funds, side)
        printed_amount = float(cell["amount"])
        diff = printed_amount - computed
        ok = abs(diff) <= TOLERANCE
        checks.append({"budget_year": year1, "source_doc": "resolutions", "check": "summary totals vs resolution",
                       "label": f"{side} {column}", "column": column, "printed": printed_amount,
                       "computed": computed, "diff": diff, "passed": ok, "known_issue": "",
                       "source_page": cell["source_page"]})
    return True


def main(argv=None, gov=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--gov", help=f"government id (default: the only government with {FAMILY} books)")
    args = ap.parse_args(argv)
    gov = gov or govconfig.government_for_family(args.gov, FAMILY)
    known = load_known(gov)
    cfgs = [cfg for _stem, cfg in sorted(gov.books_of(FAMILY).items())]
    all_rows, all_checks, all_restatements, unlogged_n = [], [], [], 0
    for cfg in cfgs:
        year = cfg["budget_year"]
        rows, checks, restatements = run(cfg, known, gov)
        all_rows += rows
        all_checks += checks
        all_restatements += restatements
        bad = [c for c in checks if not c["passed"]]
        unlogged = [c for c in bad if not c["known_issue"]]
        unlogged_n += len(unlogged)
        print(f"{cfg['source_doc']} ({year} budget): {len(rows)} rows, {len(checks)} checks, {len(bad)} over "
              f"the tolerance ({len(bad) - len(unlogged)} in known_issues.csv)")
        totals = {(r["fund"], r["side"]): r for r in rows if r["level"] == "total"}
        for (fund, side), r in totals.items():
            print(f"  {fund:<28} {side:<8} {r['amount_2026']:>16,.0f} {r['amount_2027']:>16,.0f}")
        for c in bad:
            print(f"  {'KNOWN' if c['known_issue'] else 'FAIL '} {c['check']}: {c['label']} [{c['column']}] "
                  f"printed {c['printed']:,} computed {c['computed']:,} diff {c['diff']:+,} "
                  f"({c['source_doc']} p{c['source_page']})")
    # The budget-year totals against the resolution: once per year, over every report book of the family
    for year in sorted({cfg["budget_year"] for cfg in cfgs}):
        res_checks = []
        run_against_resolution(all_rows, res_checks, gov, year)
        all_checks += res_checks
        for c in res_checks:
            if not c["passed"]:
                unlogged_n += 1
                print(f"  FAIL  {c['check']}: {c['label']} [{c['column']}] printed {c['printed']:,} computed "
                      f"{c['computed']:,} diff {c['diff']:+,} ({c['source_doc']} p{c['source_page']})")
    # The older year against the books printing it: written and reported as the books' own cross-check is, not failed
    # (a newer report may restate the year; the site shows the newest book that prints it).
    by_pair = {}
    for r in all_restatements:
        by_pair.setdefault((r["older_doc"], r["newer_doc"]), []).append(r)
    for (older_doc, newer_doc), items in sorted(by_pair.items()):
        stem = f"crosscheck_{items[0]['fiscal_year']}_{Path(older_doc).stem}_vs_{Path(newer_doc).stem}.csv"
        cols = ["fiscal_year", "fund", "side", "older", "newer", "diff", "differs", "older_page"]
        write_csv(gov.processed / stem, cols, [{k: r[k] for k in cols} for r in items])
        differed = [r for r in items if r["differs"]]
        print(f"cross-book {items[0]['fiscal_year']}: {Path(older_doc).stem} vs {Path(newer_doc).stem}: "
              f"{len(items)} fund/side groups, {len(differed)} differ (net {sum(r['diff'] for r in differed):+,.0f}); "
              f"see {govconfig.rel(gov.processed)}/{stem}")
        for r in differed:
            print(f"  {r['fund']} {r['side']}: the book prints {r['older']:,.0f}, the newer report "
                  f"{r['newer']:,.0f} (diff {r['diff']:+,.0f}; book p{r['older_page'] or '-'})")
    rows_csv, checks_csv = output_files(gov)
    write_csv(rows_csv, COLUMNS, all_rows)
    write_csv(checks_csv, VALIDATION_COLUMNS, all_checks)
    print(f"wrote {len(all_rows)} rows and {len(all_checks)} checks to {govconfig.rel(gov.processed)}/")
    if unlogged_n:
        print(f"{unlogged_n} differences not in {govconfig.rel(known_file(gov))}")
    return 1 if unlogged_n else 0


if __name__ == "__main__":
    raise SystemExit(main())
