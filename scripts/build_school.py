#!/usr/bin/env python3
"""School district build: web/<data_path>/{budget,changes,conflicts}.json from a government's `pde2028` books.

Run through `python scripts/build_dataset.py --gov <id>` (FAMILY_BUILDERS selects this module for a government whose
budget books are `layout_family: pde2028`, the state's uniform school budget form). It reads only the canonical files
the parse step wrote (data/processed/<id>/budget_long_*.csv, validation_*.csv, fund_balance_*.csv) and the
government's own files (government.yaml, books/*.yaml, mapping/*.csv, notes/known_issues.csv). Nothing here names a
government, year, fund, function or account code. Standard library only (plus PyYAML through govconfig).

Figure rule: each form prints one column, its own budget year, so every year shows one figure, measure "budget",
taken from the newest book (by the book YAML's `book_year`, never the file name) that prints the year. Two books
that print the same line and year differently: the newer book is used and the difference goes to conflicts.json
(with one year per form this does not normally happen). Two books with the same `book_year`: the later file name is
used and the other is listed as a duplicate_book conflict. Two forms that estimate one 30 June differently — the
fund balance, or total indebtedness — are listed too (`kind: "estimate"`, subject `balance` / `total_indebtedness`),
because the site shows both and names the difference: the About page's conflict count is every disagreement it shows.

Shapes follow the City and County JSON so web/app.js can reuse its code:
  accounts   [account_code, account_name, fund, department, bureau, category]
             revenue lines: category "Revenue" (what app.js tests), bureau = the printed 1000s group
             (e.g. "6000 Revenue from Local Sources"), department = the department mapping/units.csv gives that
             group, else the group itself;
             spending lines: category = the printed object ("100 Personnel Services - Salaries"), bureau = the
             printed function ("1100 Regular Programs ..."), department = the department mapping/units.csv gives
             that function (its `unit` column holds the function exactly as printed), else the function itself.
  series     "<year>|budget": a, v, p, doc, column ("budget"), funds, book_year. Zero lines are left out.
  org        departments and units for the site: one unit per printed function and per printed revenue group.
             A units.csv row whose `unit` is a printed function (or group) puts it under that row's department,
             with the row's kind; anything units.csv does not list is its own department with one unit
             (kind whole-department) and is listed in `unmapped`. `codes` maps the first part of every shown account
             code (the function code of a spending line, the revenue code of a revenue line) to its unit, as the
             City's org block does; departments made only of revenue groups carry `income: true`.
  printed    every total the form prints that the reader checks (validation_<book>.csv, the designated book of each
             year): each function's Total (detail page) and its summary line, each 1000s group's Total (detail and
             summary), each revenue group's subtotal and its summary line, total revenue and total expenditures
             (detail and summary). Per item: level (section | rollup), label (the check's label, which is also the
             key known_issues.csv uses), page, doc, kind (revenue | expense), `covers` (what it totals: {function: name} |
             {prefix: leading digits of a 1000s group} | {category: name}; none for a grand total, which has `fund`), fund for the grand totals, values {key: printed}, sum and n (our sum
             of the shown lines it covers and how many), passed (the parse check), flags {key: {sum, gap, lines,
             allowance}} only where our sum misses the printed figure by more than rounding ($5 for a section,
             max($5, $0.50 per line) for a roll-up), and issue (index into known_issues) when one matches.
  not_income from mapping/income_rules.csv (income_rules.not_income); a government with no file has no rules.
  income_sources  mapping/income_sources.csv when it has rows; otherwise empty and the site uses the printed groups.
  reserve    the Fund Balance Summary, named government.yaml display.reserve_name: one entry per form (measure
             "budget"), lines beginning (as of the day before the year starts), revenues, expenditures (negative),
             the calculated surplus (revenues - expenditures, `calc`), ending (as of the year's last day), each with
             its page and `fy` (the fiscal year the date falls in, from fiscal_year.start_month); `parts` holds the
             printed fund balance components and the ending total with the budgetary reserve. Where one form's
             ending balance and the next form's beginning balance carry the same date they are two different
             estimates: `same_date` lists them side by side with the difference (calculated), and neither is chained
             to or corrected by the other.
  changes    the newest year against the year before, line by line (changes.compare), as for the County.
No staffing.json (the form prints no positions) and no tax_rates.json (the form's tax pages are not read).
"""
from __future__ import annotations

import re
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

from build_dataset import Interner, parse_amount, read_csv, write_json
from changes import change_notes, compare, policy_notes
import govconfig
import income_rules
import income_sources
from org_structure import slug

FAMILY = "pde2028"
MEASURE = "budget"
REVENUE = "Revenue"        # the category app.js and changes.compare read as income
INCOME_SIDE = "income"     # budget_long `side` of a revenue line (the reader writes income / spending)
# The printed-totals rule: rounding is at most five dollars a cell, or fifty cents a line summed for a roll-up.
ROUNDING_CELL, ROUNDING_PER_LINE = 5, 0.5

# The checks the reader writes to validation_<book>.csv (extract_pde2028.py) that print a total, and what each covers.
# level: section (a total over its own lines) or rollup (a total over several sections or the whole side).
PRINTED_LEVELS = {
    "function_total": ("section", "expense", "function"),
    "function_summary": ("section", "expense", "function"),
    "group_total": ("rollup", "expense", "group"),
    "group_summary": ("rollup", "expense", "group"),
    "revenue_group": ("section", "revenue", "category"),
    "revenue_summary": ("section", "revenue", "category"),
    "revenue_total": ("rollup", "revenue", None),
    "spending_total": ("rollup", "expense", None),
}
SUBJECT = re.compile(r"^(?:revenue|function|group) (?P<name>.+?): ")   # "function <printed function>: ..." etc.


def gov_of(gov) -> govconfig.Gov:
    return govconfig.resolve_government(gov) if gov is not None else govconfig.government_for_family(None, FAMILY)


def group_prefix(code: str) -> str:
    """A printed 1000s group code's leading digits ("1000" -> "1"): the functions whose code starts with them."""
    return code.rstrip("0") or code


def fiscal_year_of(day: str, start_month: int) -> int:
    """The fiscal year (stored as its ending year) a date falls in."""
    d = date.fromisoformat(day)
    return d.year if start_month == 1 or d.month < start_month else d.year + 1


def book_years(gov, docs: list[str]) -> dict[str, dict]:
    """{source_doc: book YAML} for every document; the year comes from the YAML's book_year, never the file name."""
    out = {}
    for doc in docs:
        cfg = govconfig.book_config(gov.id, doc)
        if cfg is None:
            sys.exit(f"{doc}: no book YAML in {govconfig.rel(gov.books)}; the build takes each form's year from it")
        if cfg.get("layout_family") != FAMILY or cfg.get("book_year") is None:
            sys.exit(f"{govconfig.rel(gov.books / (Path(doc).stem + '.yaml'))}: needs layout_family {FAMILY} and a book_year")
        out[doc] = cfg
    return out


def load_books(gov, processed: Path) -> dict:
    books = {}
    for path in sorted(processed.glob("budget_long_*.csv")):
        rows = [r for r in read_csv(path) if r["doc_type"] == MEASURE]
        for doc in sorted({r["source_doc"] for r in rows}):
            books[doc] = {"doc": doc, "csv": path.name, "stem": path.name[len("budget_long_"):-len(".csv")],
                          "rows": [r for r in rows if r["source_doc"] == doc]}
    cfgs = book_years(gov, list(books))
    for doc, b in books.items():
        cfg = cfgs[doc]
        b["year"] = int(cfg["book_year"])
        b["years"] = sorted({int(r["fiscal_year"]) for r in b["rows"]})
        stray = [y for y in b["years"] if y not in (cfg.get("years") or [b["year"]])]
        if stray:
            sys.exit(f"{b['csv']}: rows for {stray}, which the book YAML's years {cfg.get('years')} do not list")
    return books


def designate(books: dict, conflicts: list) -> tuple[list, dict]:
    """(live books, {fiscal year: book}): one book per book_year, and each year from the newest book that prints it."""
    by_year = defaultdict(list)
    for b in books.values():
        by_year[b["year"]].append(b)
    live = []
    for year, group in sorted(by_year.items()):
        group.sort(key=lambda b: b["doc"])
        live.append(group[-1])
        if len(group) > 1:
            conflicts.append({"kind": "duplicate_book", "book_year": year, "used": group[-1]["doc"],
                              "ignored": [b["doc"] for b in group[:-1]]})
    fig_book = {}
    for fy in sorted({y for b in live for y in b["years"]}):
        fig_book[fy] = max((b for b in live if fy in b["years"]), key=lambda b: b["year"])
    return live, fig_book


def lines_of(book: dict, fy: int) -> dict:
    """{(account_code, nth): row} for one book's column of one year, zero lines included."""
    out, seen = {}, defaultdict(int)
    for r in book["rows"]:
        if int(r["fiscal_year"]) != fy:
            continue
        out[(r["account_code"], seen[r["account_code"]])] = r
        seen[r["account_code"]] += 1
    return out


def is_revenue(r: dict) -> bool:
    return r["side"] == INCOME_SIDE


def group_key(r: dict) -> str:
    """What the form groups a line under: the printed 1000s group (revenue) or the printed function (spending)."""
    return r["category"] if is_revenue(r) else r["department"]


def unit_map(gov) -> tuple[list[dict], dict]:
    """mapping/units.csv: (department rows in file order, {printed function or group: unit row}). Header-only or
    missing: no rows."""
    path = gov.mapping / "units.csv"
    rows = read_csv(path) if path.exists() else []
    depts = [r for r in rows if not r["unit"].strip()]
    units = {}
    for r in rows:
        u = r["unit"].strip()
        if not u:
            continue
        if u in units:
            sys.exit(f"{govconfig.rel(path)}: {u!r} listed twice")
        units[u] = r
    return depts, units


def build_org(gov, lines: list[dict]) -> dict:
    """Departments and units (see the module docstring). `lines`: every shown budget_long row."""
    dept_rows, unit_rows = unit_map(gov)
    keys = {}   # printed function or group -> (account-code prefixes, revenue?)
    for r in lines:
        k = keys.setdefault(group_key(r), (set(), is_revenue(r)))
        k[0].add(r["account_code"].split("-")[0])
    order = lambda k: (keys[k][1], min(keys[k][0]), k)   # spending first, then revenue; by code
    departments, units, codes, unmapped = [], [], {}, []
    dept_index = {}

    def dept(name: str, income: bool) -> int:
        if name not in dept_index:
            dept_index[name] = len(departments)
            departments.append({"name": name, "slug": slug(name), "aliases": [], "chart_page": None, "desc": [],
                                "bureaus": False, "income": income})
        d = departments[dept_index[name]]
        d["income"] = d["income"] and income
        return dept_index[name]

    for r in dept_rows:   # the owner's order first
        dept(r["department"].strip(), True)
    for k in sorted(keys, key=order):
        prefixes, rev = keys[k]
        row = unit_rows.get(k)
        if row:
            di, kind = dept(row["department"].strip(), rev), row["kind"].strip() or "bureau"
        else:
            di, kind = dept(k, rev), "whole-department"
            unmapped.append(k)
        ui = len(units)
        units.append({"name": k, "slug": slug(k), "dept": di, "kind": kind, "division": "", "chart_page": None,
                      "desc": []})
        for p in prefixes:
            if p in codes:
                sys.exit(f"account code {p} is printed under both {units[codes[p]]['name']!r} and {k!r}")
            codes[p] = ui
    used = {u["dept"] for u in units}
    keep = [i for i in range(len(departments)) if i in used]   # a units.csv department with no lines shown is dropped
    remap = {old: new for new, old in enumerate(keep)}
    departments = [departments[i] for i in keep]
    for u in units:
        u["dept"] = remap[u["dept"]]
    for i, d in enumerate(departments):
        mine = [u for u in units if u["dept"] == i]
        d["bureaus"] = len(mine) > 1 or any(u["kind"] == "bureau" for u in mine)
    listed = sorted(set(unit_rows) - set(keys))
    for k in listed:
        print(f"note: mapping/units.csv lists {k!r}, which no shown line prints", file=sys.stderr)
    # `aliases` (units.csv, semicolon-separated): old department addresses of a function that used to be its own
    # department, kept working by a redirect stub (scripts/build_pages.py) to the department that now holds it.
    redirects = []
    for k, row in sorted(unit_rows.items()):
        for old in [a.strip() for a in row.get("aliases", "").split(";") if a.strip()]:
            if k in keys and row["department"].strip() in dept_index:
                redirects.append({"from": f"department/{old}", "to": f"department/{slug(row['department'].strip())}"})
    return {"chart_doc": None, "desc_doc": None, "departments": departments, "units": units,
            "codes": dict(sorted(codes.items())), "unmapped": unmapped, **({"redirects": redirects} if redirects else {})}


def account_tuple(r: dict, org: dict, funds, depts, bureaus, cats) -> tuple:
    unit = org["units"][org["codes"][r["account_code"].split("-")[0]]]
    dept_name = org["departments"][unit["dept"]]["name"]
    return (r["account_code"], r["account_name"], funds(r["fund"]), depts(dept_name), bureaus(group_key(r)),
            cats(REVENUE if is_revenue(r) else r["category"]))


def known_issue(known: list, doc: str, page: int, label: str):
    hit = [i for i, k in enumerate(known) if k["source_doc"] == doc and str(k["source_page"]).strip() == str(page)
           and k["label"].strip() == label]
    return hit[0] if hit else None


def covers(item: dict, r: dict) -> bool:
    """Whether a budget_long row is one of the lines a printed total adds up."""
    if is_revenue(r) != (item["kind"] == "revenue"):
        return False
    cv = item.get("covers")
    if cv is None:
        return True
    if "function" in cv:
        return r["department"] == cv["function"]
    if "prefix" in cv:
        return r["account_code"].split("-")[0].startswith(cv["prefix"])
    return r["category"] == cv["category"]


def printed_totals(processed: Path, live: list, fig_book: dict, docs, primary: str, known: list) -> list:
    out = []
    for book in live:
        path = processed / f"validation_{book['stem']}.csv"
        if not path.exists():
            continue
        years = [fy for fy, b in fig_book.items() if b is book]
        if len(years) != 1:
            continue   # the form prints one year; a book used for no year (or several) has no totals to show
        fy = years[0]
        key = f"{fy}|{MEASURE}"
        for r in read_csv(path):
            spec = PRINTED_LEVELS.get(r["level"])
            if not spec or parse_amount(r["printed"]) is None:
                continue
            level, kind, what = spec
            item = {"level": level, "label": r["label"], "page": int(r["source_page"]), "doc": docs(book["doc"]),
                    "kind": kind}
            m = SUBJECT.match(r["label"])
            if what and not m:
                sys.exit(f"{path.name}: cannot read what {r['label']!r} totals")
            if what == "function":
                item["name"] = m.group("name")
                item["covers"] = {"function": item["name"]}
            elif what == "category":
                item["name"] = m.group("name")
                item["covers"] = {"category": item["name"]}
            elif what == "group":
                item["name"] = m.group("name")
                item["covers"] = {"prefix": group_prefix(m.group("name").split()[0])}
            else:
                item["fund"] = primary
            members = [x for x in book["rows"] if int(x["fiscal_year"]) == fy and covers(item, x)]
            vals = [parse_amount(x["amount"]) or 0 for x in members]
            total, n = sum(vals), sum(1 for v in vals if v)
            total = int(total) if float(total).is_integer() else total
            pv = parse_amount(r["printed"])
            item.update(values={key: pv}, sum={key: total}, n={key: n}, passed=r["passed"] == "True")
            allowance = ROUNDING_CELL if level == "section" else max(ROUNDING_CELL, ROUNDING_PER_LINE * n)
            gap = round(pv - total, 2)
            if abs(gap) > allowance:
                item["flags"] = {key: {"sum": total, "gap": gap, "lines": n, "allowance": allowance}}
            ki = known_issue(known, book["doc"], item["page"], r["label"])
            if ki is not None:
                item["issue"] = ki
            out.append(item)
    return out


def kind_text(gov, key: str) -> str:
    """A reader-facing phrase from the kind file's `text` (kinds/<kind>.yaml): no wording lives in this script."""
    text = govconfig.load_kind(gov["kind"]).get("text") or {}
    if key not in text:
        sys.exit(f"kinds/{gov['kind']}.yaml: text.{key} is missing (build_school.py needs it)")
    return text[key]


def build_actuals(gov, docs) -> dict | None:
    """mapping/actuals.csv: the audited report's own budget-vs-actual statement, kept by hand (no ACFR reader yet).

    One row per printed line for each column, so the page can show the final budget beside the actual. Nothing is summed
    here; check_school.py re-adds the revenue, spending and financing lines to each net change and the net change to the
    ending balance."""
    path = gov.mapping / "actuals.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = [{"year": int(r["fiscal_year"]), "fund": r["fund"], "column": r["column"], "line": r["line"],
            "v": int(parse_amount(r["amount"])), "doc": docs(r["source_doc"]), "p": int(r["source_page"])} for r in rows]
    years = sorted({r["year"] for r in out})
    return {"years": years, "rows": out,
            "basis": "budgetary (the ACFR's Budgetary Comparison Statement); the actual column is the report's "
                     "Actual (GAAP Basis). The statement groups transfers in and out under other financing, not with "
                     "expenditures as the budget form does."}


def build_debt(gov, docs) -> dict | None:
    """mapping/debt.csv: the form's Schedule of Indebtedness, kept by hand until the reader parses those pages.

    Rows keep the document they come from, so two forms' estimates of one date stay two estimates (the site shows the
    newest and names the other). Nothing is summed here; check_school.py re-adds the printed lines and totals."""
    path = gov.mapping / "debt.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    return {"rows": [{"as_of": r["as_of"], "fund": r["fund"], "kind": r["kind"], "code": r["code"], "name": r["name"],
                      "v": int(parse_amount(r["amount"])), "doc": docs(r["source_doc"]), "p": int(r["source_page"])}
                     for r in rows]}


def build_audited_debt(gov, docs) -> dict | None:
    """mapping/audited_debt.csv: an audited report's long-term debt note, kept by hand.

    One row per printed line per column (beginning, additions, reductions, ending), so the page can put the audit's
    year-end figure beside the forms' and check_school.py can re-add each line's change to its printed ending. The
    note covers the government's whole general-obligation debt, which is a wider measure than a form's fund block."""
    path = gov.mapping / "audited_debt.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = [{"as_of": r["as_of"], "fund": r["fund"], "line": r["line"], "kind": r["kind"], "name": r["name"],
            "form_code": r.get("form_code", ""), "column": r["column"], "v": int(parse_amount(r["amount"])),
            "doc": docs(r["source_doc"]), "p": int(r["source_page"])} for r in rows]
    return {"rows": out, "dates": sorted({r["as_of"] for r in out})}


def build_reserve(gov, processed: Path, live: list, docs, known: list) -> dict | None:
    """The Fund Balance Summary of every live book (see the module docstring)."""
    start = gov["fiscal_year"]["start_month"]
    entries = []
    for book in live:
        path = processed / f"fund_balance_{book['stem']}.csv"
        if not path.exists():
            continue
        rows = read_csv(path)
        d = docs(book["doc"])
        one = lambda t: next((r for r in rows if r["line_type"] == t), None)

        def line(t, r, sign=1):
            ln = {"t": t, "l": r["label"], "v": sign * int(parse_amount(r["amount"])), "p": int(r["source_page"])}
            if r["as_of_date"]:
                ln["as_of"] = r["as_of_date"]
                ln["fy"] = fiscal_year_of(r["as_of_date"], start)
            ki = known_issue(known, book["doc"], ln["p"], r["label"])
            if ki is not None:
                ln["known_issue"] = ki
            return ln

        begin, rev, exp, end = (one(t) for t in ("beginning_balance", "revenues", "expenditures", "ending_balance"))
        lines = []
        if begin:
            lines.append(line("beginning", begin))
        if rev:
            lines.append(line("revenues", rev))
        if exp:
            lines.append(line("expenditures", exp, -1))
        if rev and exp:
            lines.append({"t": "surplus", "l": kind_text(gov, "form_surplus_label"),
                          "v": int(parse_amount(rev["amount"])) - int(parse_amount(exp["amount"])), "calc": True})
        if end:
            lines.append(line("ending", end))
        parts = [line(r["line_type"], r) for r in rows if r["line_type"] in ("beginning_component", "ending_component",
                                                                              "ending_total")]
        fys = sorted({int(r["fiscal_year"]) for r in rows})
        entries.append({"year": fys[-1] if fys else book["year"], "measure": MEASURE, "doc": d, "basis": MEASURE,
                        "lines": lines, "parts": parts})
    if not entries:
        return None
    entries.sort(key=lambda e: e["year"])
    # One form's ending balance and the next form's beginning balance on the same date: two estimates, side by side.
    same_date = []
    for a in entries:
        end = next((ln for ln in a["lines"] if ln["t"] == "ending"), None)
        for b in entries:
            beg = next((ln for ln in b["lines"] if ln["t"] == "beginning"), None)
            if a is b or not end or not beg or end.get("as_of") != beg.get("as_of"):
                continue
            same_date.append({"as_of": end["as_of"], "fy": end["fy"],
                              "ending": {"year": a["year"], "v": end["v"], "doc": a["doc"], "p": end["p"], "l": end["l"]},
                              "beginning": {"year": b["year"], "v": beg["v"], "doc": b["doc"], "p": beg["p"], "l": beg["l"]},
                              "difference": beg["v"] - end["v"], "calc": True})
    return {"name": gov["display"]["reserve_name"], "entity": gov["route"], "measures": [MEASURE],
            "basis": {MEASURE: kind_text(gov, "form_basis")}, "fiscal_year": dict(gov["fiscal_year"]),
            "entries": entries, "same_date": same_date}


class Lines:
    """A shown series as changes.compare expects: .key, .lines, .get()."""

    def __init__(self, key: str, lines: dict):
        self.key, self.lines = key, lines

    def get(self, k):
        return self.lines.get(k)


def build(processed: Path | None = None, out: Path | None = None, gov=None) -> dict:
    gov = gov_of(gov)
    processed = processed or gov.processed
    out = out or gov.web_data
    books = load_books(gov, processed)
    if not books:
        sys.exit(f"No budget_long_*.csv files in {processed}")
    conflicts: list[dict] = []
    live, fig_book = designate(books, conflicts)
    newest = max(fig_book)
    primary = gov.primary_fund

    shown_rows = [r for fy, b in fig_book.items() for r in lines_of(b, fy).values() if parse_amount(r["amount"])]
    org = build_org(gov, shown_rows)
    docs, funds, depts, bureaus, cats, accounts = (Interner() for _ in range(6))
    series, views = {}, {}
    for fy, book in sorted(fig_book.items()):
        key = f"{fy}|{MEASURE}"
        s = {"a": [], "v": [], "p": []}
        covered, view = set(), {}
        d = docs(book["doc"])
        mine = lines_of(book, fy)
        for k, r in sorted(mine.items(), key=lambda kv: (is_revenue(kv[1]), kv[0])):
            covered.add(funds(r["fund"]))
            amount = parse_amount(r["amount"])
            if not amount:
                continue
            a = accounts(account_tuple(r, org, funds, depts, bureaus, cats))
            s["a"].append(a)
            s["v"].append(amount)
            s["p"].append(int(r["source_page"]))
            view[k] = (a, amount, d, int(r["source_page"]))
        series[key] = {"year": fy, "measure": MEASURE, "funds": sorted(covered), "a": s["a"], "v": s["v"], "p": s["p"],
                       "doc": d, "column": MEASURE, "book_year": book["year"]}
        views[key] = view
        for other in live:   # older books that print the same year: every line where they disagree
            if other is book or fy not in other["years"]:
                continue
            theirs = lines_of(other, fy)
            for k in sorted(set(mine) | set(theirs)):
                u, o = mine.get(k), theirs.get(k)
                uv = (parse_amount(u["amount"]) or 0) if u else 0
                ov = (parse_amount(o["amount"]) or 0) if o else 0
                if uv != ov:
                    conflicts.append({"kind": "value", "account_code": k[0], "fund": (u or o)["fund"], "fiscal_year": fy,
                                      "measure": MEASURE, "account_name": (u or o)["account_name"], "used": uv,
                                      "used_doc": book["doc"], "used_page": int(u["source_page"]) if u else None,
                                      "other": ov, "other_doc": other["doc"],
                                      "other_page": int(o["source_page"]) if o else None, "other_column": MEASURE})

    kpath = gov.notes / "known_issues.csv"
    known = read_csv(kpath) if kpath.exists() else []
    printed = printed_totals(processed, live, fig_book, docs, primary, known)

    label = lambda y: f"{govconfig.year_label(gov.data, y)} {gov['display']['measures'][MEASURE]['label']}"
    comparisons = {}
    to_key, from_key = f"{newest}|{MEASURE}", f"{newest - 1}|{MEASURE}"
    if from_key in views:
        cid = f"{to_key}~{from_key}"
        ctx = {"id": cid, "from_label": label(newest - 1), "to_label": label(newest)}
        view_budget = {"accounts": accounts.items, "categories": cats.items, "funds": funds.items, "org": org,
                       "printed": printed, "bureaus": bureaus.items,
                       "income_sources": income_sources.income_sources(accounts.items, funds.items, cats.items, gov, REVENUE)}
        comp = {"to": to_key, "from": from_key, "same_kind": True}
        comp |= compare(view_budget, Lines(from_key, views[from_key]), Lines(to_key, views[to_key]), ctx, gov)
        comp["merges"] = []
        comparisons[cid] = comp

    for b in live:
        docs(b["doc"])
    used = {b["doc"] for b in fig_book.values()}
    reserve = build_reserve(gov, processed, live, docs, known)
    debt = build_debt(gov, docs)
    audited_debt = build_audited_debt(gov, docs)
    actuals = build_actuals(gov, docs)
    # Two forms, one 30 June: a balance and a debt total each form estimates are disagreements the site shows side by
    # side (reserve `same_date`, the debt table's note under it). Listed here so the About page's count is the whole set,
    # each entry carrying both documents and their pages; the newer form's figure is the one the site shows.
    doc_name = lambda i: docs.items[i]
    year_of_doc = {b["doc"]: b["year"] for b in live}
    for x in (reserve or {}).get("same_date", []):
        conflicts.append({"kind": "estimate", "subject": "balance", "fund": primary, "as_of": x["as_of"],
                          "older": {"year": x["ending"]["year"], "v": x["ending"]["v"],
                                    "doc": doc_name(x["ending"]["doc"]), "page": x["ending"]["p"]},
                          "newer": {"year": x["beginning"]["year"], "v": x["beginning"]["v"],
                                    "doc": doc_name(x["beginning"]["doc"]), "page": x["beginning"]["p"]},
                          "difference": x["difference"]})
    totals = defaultdict(list)
    for r in (debt or {}).get("rows", []):
        if r["kind"] == "total_indebtedness":
            totals[r["as_of"]].append(r)
    for as_of, rows in sorted(totals.items()):
        rows = sorted(rows, key=lambda r: year_of_doc.get(doc_name(r["doc"]), 0))
        if len({r["v"] for r in rows}) < 2:
            continue
        old, new = rows[0], rows[-1]
        conflicts.append({"kind": "estimate", "subject": "total_indebtedness", "fund": new["fund"], "as_of": as_of,
                          "older": {"year": year_of_doc.get(doc_name(old["doc"])), "v": old["v"],
                                    "doc": doc_name(old["doc"]), "page": old["p"]},
                          "newer": {"year": year_of_doc.get(doc_name(new["doc"])), "v": new["v"],
                                    "doc": doc_name(new["doc"]), "page": new["p"]},
                          "difference": new["v"] - old["v"]})
    budget = {
        "entity": gov["route"],
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "newest_year": newest,
        "fiscal_year": dict(gov["fiscal_year"]),
        "measures": [MEASURE],
        "rule": {MEASURE: {"book": "newest book that prints the year (book YAML book_year)", "columns": [MEASURE]}},
        "books": [{"doc": b["doc"], "year": b["year"], "years": b["years"], "csv": b["csv"], "used": b["doc"] in used,
                   "figures": [fy for fy, fb in sorted(fig_book.items()) if fb is b]} for b in live],
        "docs": docs.items,
        "funds": funds.items,
        "departments": depts.items,
        "bureaus": bureaus.items,
        "categories": cats.items,
        # [account_code, account_name, fund, department, bureau, category]
        "accounts": [list(a) for a in accounts.items],
        # Revenue accounts that are not income: {account index: draw | transfer | charge | borrowing} (mapping/income_rules.csv).
        "not_income": income_rules.not_income(accounts.items, funds.items, cats.items, REVENUE, gov),
        "income_sources": income_sources.income_sources(accounts.items, funds.items, cats.items, gov, REVENUE),
        "series": dict(sorted(series.items())),
        "printed": printed,
        "known_issues": known,
        # Hand-kept notes about one pair of figures, by page and target (notes/change_notes.csv).
        "change_notes": change_notes(docs.items, gov),
        "missing_bureaus": {},
        "reserve": reserve,
        "debt": debt,
        "audited_debt": audited_debt,
        "actuals": actuals,
        "context": None,
        "conflict_count": len(conflicts),
        "org": org,
        "actuals_note": [],
    }
    if org.get("redirects"):   # old department addresses (units.csv `aliases`); build_pages.py writes the stubs
        budget["redirects"] = org.pop("redirects")
    changes = {
        "year": newest,
        "default": next(iter(comparisons), None),
        "note": "Indexes: account -> budget.json accounts; d -> budget.json docs; unit -> budget.json org.units "
                "(printed functions and revenue groups); dept -> org.departments; cat -> categories; by_group key -> "
                "bureaus (printed revenue group).",
        "account_changes": [],
        "comparisons": comparisons,
        "shifts": [],
        # The tax-policy facts the form does not print (notes/policy_notes.csv): the real estate rate change, which the
        # home's "What it costs you" block and the tax tiles read. `docs.items` is budget.json's own list, so a note's
        # source page indexes it the same way.
        "policy": policy_notes(docs.items, gov),
    }
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "budget.json", budget)
    write_json(out / "conflicts.json", conflicts)
    write_json(out / "changes.json", changes)
    return budget


def report(budget: dict, out: Path) -> None:
    acc, cats = budget["accounts"], budget["categories"]
    print("Books: " + ", ".join(f"{b['doc']} (book_year {b['year']}; used for "
                                f"{', '.join(map(str, b['figures'])) or 'nothing'})" for b in budget["books"]))
    for key, s in budget["series"].items():
        rev = [(a, v) for a, v in zip(s["a"], s["v"]) if cats[acc[a][5]] == REVENUE]
        income = sum(v for a, v in rev if str(a) not in budget["not_income"])
        spend = sum(v for a, v in zip(s["a"], s["v"]) if cats[acc[a][5]] != REVENUE)
        print(f"  {key:12s} {len(s['a']):4d} lines  revenue {sum(v for _, v in rev):>14,}  income {income:>14,}  "
              f"spending {spend:>14,}  from {budget['docs'][s['doc']]}")
    flagged = sum(1 for p in budget["printed"] if p.get("flags"))
    print(f"  printed totals: {len(budget['printed'])}, flagged {flagged}")
    if budget["org"]["unmapped"]:
        print(f"  not in mapping/units.csv (each its own department): {len(budget['org']['unmapped'])}")
    r = budget.get("reserve")
    if r:
        for e in r["entries"]:
            got = {ln["t"]: ln for ln in e["lines"]}
            show = lambda ln: f"{ln['v']:>12,} ({ln.get('as_of', '-')})" if ln else f"{'-':>12} (not printed)"
            print(f"  {e['year']}|{e['measure']} {r['name']}: beginning {show(got.get('beginning'))}"
                  f"  ending {show(got.get('ending'))}  from {budget['docs'][e['doc']]}")
        for x in r["same_date"]:
            print(f"  {x['as_of']}: {x['ending']['year']} form ending {x['ending']['v']:,} vs {x['beginning']['year']} "
                  f"form beginning {x['beginning']['v']:,} (two estimates, difference {x['difference']:+,}; not chained)")
    print(f"Conflicts: {budget['conflict_count']} ({govconfig.rel(out / 'conflicts.json')})")
    for name in ("budget.json", "conflicts.json", "changes.json"):
        if (out / name).exists():
            print(f"  {name}: {(out / name).stat().st_size:,} bytes")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--gov", required=True)
    ap.add_argument("--processed", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    g = govconfig.government(a.gov)
    o = a.out or g.web_data
    report(build(a.processed, o, g), o)
