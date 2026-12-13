#!/usr/bin/env python3
"""County build: web/data/county/{budget,changes,conflicts}.json from data/processed/county/.

Run through `python3 scripts/build_dataset.py --entity county` (the City build is unchanged).

Figure rule (the County exception to the City's "one kind per year"): every year shows its **budget**,
measure "budget", taken from the **newest County book that prints that year**. Each County book prints
two budget columns (the prior year and its own year), so e.g. 2025 comes from the 2026 book's
"2025 BUDGET" column, not the 2025 book's own. Where an older book prints a different figure for the
same line and year, the newer book is still used and the difference goes to conflicts.json. Two
editions of one book year: an "adopted" edition wins, else the later file name (as for the City).
One book year printed as several files, each with its own sections (the pre-2023 County books: a
General Fund report and an Other Funds report), is read as one book: the year's figures come from all
of its files, and the series carries a document per line (`doc` is a list) instead of one.

Lines are keyed by (fund, account_code, nth), because a department can print the same account in more
than one fund (A3100 Facilities Management appears in the General Fund and Funds Y and H).

Shapes follow the City JSON so web/app.js can reuse its code:
  accounts   [account_code, account_name, fund, department, bureau, category]
             revenue lines: category "Revenue" (what app.js tests) and bureau = the printed revenue
             category (Taxes, Intergovernmental, ...), as the City's bureau is its printed revenue group;
             expense lines: category = the printed category, bureau = the printed department name.
  series     "<year>|budget": a, v, p, doc, column ("budget"), funds, plus book_year.
  printed    every total the books print, for the columns shown, with page: department totals (level "section";
             in Other Funds with `dept_fund`, the fund whose lines the total closes), General Fund / Other Funds
             grand totals ("rollup"), and the by-account report's account rows ("account", with `account` and
             `name`) and account-group totals ("account_group", with `account_group` and `name`).
             Printed-totals rule (user, 2026-11-21): each printed figure in `values` is the displayed total for
             its grouping and year, never our sum. `flags` {key: {sum, gap (printed - sum), lines, allowance,
             known_issue, kind}} marks a gap larger than rounding: max($5, $0.50 x the lines summed). A
             rounding-only gap that known_issues.csv explains is linked in `notes` {key: known_issue}, not flagged.
             Our sums appear only where no printed total exists (e.g. per-fund totals in Other Funds), and
             the site labels those as calculated.
  org        County groups by department letter (A general government, B courts and row offices,
             C corrections, D human services) as `departments`, and each department code as a unit,
             from governments/lancaster-county/mapping/departments.csv.
  changes    the newest year against the year before, line by line (changes.compare), with the account
             merges in governments/lancaster-county/mapping/account_changes.csv applied to both years so merged accounts are
             compared as their combined total. Each merged line is listed under `merges`.
No staffing.json: the County books print no positions.

General Fund balance (budget.json `reserve`, named "General Fund Balance"; build_fund_balance): the County's books print
no balance page, but each year's budget resolution (data/processed/county/resolutions_county.csv, from
extract_county_resolutions.py) prints the General Fund balance at the start of the year and the balance remaining at its
end. Those are the entries with measure "budget"; the audited year-end balances from the ACFRs
(gaap_fund_balance_acfr.csv) are separate entries with measure "actual". The two are never combined.

Actuals (measure "actual", 2023-2025): from the County's audited ACFRs, budgetary basis
(data/processed/county/actuals_acfr_<year>.csv, written by extract_county_acfr.py). They are not account lines,
so they sit in their own block, budget.json `actuals`, not in `series`:
  figures    one per shown figure: year, fund (B, E, F, G, Y; "Fund H+R+EI", which the ACFR reports as one fund;
             General Fund), level, section, line (as printed), v (actual, as printed: transfers out and deficits
             negative), final (the ACFR's final budget), doc (index into docs) and p (PDF page). Levels:
               fund_total      Total revenues, Total expenditures, Net change in fund balances, every fund;
               transfer        Transfers in / Transfers out lines, every fund that prints one;
               revenue_source  General Fund revenue by source;
               function        General Fund expenditure by function (heading "Debt service" for its two lines).
             The ACFR's Original column and its variances are never exported: for 2023 and 2024 its Original is not
             the adopted budget (governments/lancaster-county/notes/known_issues.csv), and the budget shown is the books'.
             Every figure is shown as printed on its schedule page. A figure with a known issue carries `flags`:
             [{"known_issue": index into known_issues, "kind": its kind}]. A General Fund or special-fund total
             never maps to departments.
  book       the books' budget totals for the same year and fund (revenue, expense), from the book the series uses,
             for showing beside the actual totals. A special fund's book revenue includes transfers in.
  sources    each ACFR: doc index, file, path, URL, title.
`actuals_note` holds the site wording (docs/history/COUNTY_RESEARCH.md, "What the site should say").
fund_balance_gaap.json: the ACFRs' Table 3 fund balances (modified accrual, GAAP), kept apart from the budgetary rows.

Standard library only.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from build_dataset import Interner, parse_amount, read_csv, write_json
from build_debt import build_audited_debt
from build_population import build_population
from build_pensions import build_pensions
import build_roles
import build_staff_counts
from changes import compare, change_notes
import govconfig
import income_rules
import income_sources
from org_structure import slug, title_case

ROOT = Path(__file__).resolve().parent.parent
# The government's folders and files come from governments/<id>/: the one government whose budget books this
# module's layout family reads (build_dataset.py FAMILY_BUILDERS selects this module by that family).
FAMILY = "xposition_rows"
GOV = govconfig.government_for_family(None, FAMILY)
PROCESSED = GOV.processed
DATA_FILES = {  # the government's hand-kept files this build reads (Phase 2.2: mapping/, notes/, content/)
    "units": GOV.mapping / "departments.csv",
    "account_changes": GOV.mapping / "account_changes.csv",
    "elected_offices": GOV.content / "elected_offices.csv",
    "context_facts": GOV.notes / "context_facts.csv",
    "known_issues": GOV.notes / "known_issues.csv",
}
OUT = GOV.web_data
MEASURE = "budget"
REVENUE = "Revenue"  # the category app.js and changes.compare read as income
ORG = GOV.get("org") or {}   # departments, groups and the org chart page (government.yaml org)
ACTUAL = "actual"
ACTUALS_NOTE = (GOV.get("text") or {}).get("actuals_note", [])   # government.yaml text.actuals_note


def fund_order() -> list[str]:
    """Fund names in the government's order (mapping/funds.csv row order)."""
    return [r["name"] for r in read_csv(GOV.mapping / "funds.csv")]


def source_path(doc: str) -> str:
    """A source PDF's `path` as budget.json writes it: government.yaml source_path_label, then the book YAML's
    sources subfolder, then the file name."""
    folder = (govconfig.book_config(GOV.id, doc) or {}).get("folder")
    return "/".join(p for p in (GOV["source_path_label"], folder, doc) if p)


def file_year(doc: str) -> int | None:
    m = re.search(r"20\d\d", doc)
    return int(m.group()) if m else None


def load_books(processed: Path) -> dict:
    books = {}
    for path in sorted(processed.glob("budget_long_*.csv")):
        rows = read_csv(path)
        for doc in sorted({r["source_doc"] for r in rows}):
            doc_rows = [r for r in rows if r["source_doc"] == doc]
            years = sorted({int(r["fiscal_year"]) for r in doc_rows})
            books[doc] = {"doc": doc, "csv": path.name, "stem": path.name[len("budget_long_"):-len(".csv")],
                          "rows": doc_rows, "years": years, "year": max(years)}
    return books


def sections_of(book: dict) -> set:
    """The sections a book prints lines for (the primary fund, Other Funds)."""
    return {r["section"] for r in book["rows"]}


def designate(books: dict, conflicts: list) -> tuple[list, dict]:
    """(live books, {fiscal year: [books]}) under the newest-book-that-prints-it rule.

    A book year can be printed as several files that each cover their own sections (a primary-fund report and an
    Other Funds report): they are read together as that year's book, and a year's figures come from every file of the
    newest book year that prints it. Files of one book year that print the same section are editions of one book: the
    adopted one (else the last by name) is used and the others are listed as duplicate_book conflicts."""
    by_year = defaultdict(list)
    for b in books.values():
        by_year[b["year"]].append(b)
    live, parts = [], {}
    for year, group in sorted(by_year.items()):
        group.sort(key=lambda b: ("adopt" in b["doc"].lower(), b["doc"]))
        chosen, ignored = [], defaultdict(list)
        for b in reversed(group):   # the preferred edition first
            clash = next((c for c in chosen if sections_of(b) & sections_of(c)), None)
            if clash is None:
                chosen.append(b)
            else:
                ignored[clash["doc"]].append(b["doc"])
        chosen.sort(key=lambda b: b["doc"])
        live.extend(chosen)
        parts[year] = chosen
        for used, docs_ in sorted(ignored.items()):
            conflicts.append({"kind": "duplicate_book", "book_year": year, "used": used, "ignored": sorted(docs_)})
    fig_book = {}
    for fy in sorted({y for b in live for y in b["years"]}):
        newest = max(year for year, ps in parts.items() if any(fy in b["years"] for b in ps))
        fig_book[fy] = [b for b in parts[newest] if fy in b["years"]]
    return live, fig_book


def uses(fig_book: dict, fy: int, book: dict) -> bool:
    """Whether `book` is one of the files a year's figures come from."""
    return any(b is book for b in fig_book.get(fy, ()))


def lines_of(book: dict | list, fy: int) -> dict:
    """{(fund, account_code, nth): row} for one book's column of one year, zero lines included. A list of books (the
    files of one book year) gives their lines together; each file prints its own funds, so the keys do not meet."""
    out, seen = {}, defaultdict(int)
    for b in (book if isinstance(book, list) else [book]):
        for r in b["rows"]:
            if int(r["fiscal_year"]) != fy or r["doc_type"] != MEASURE:
                continue
            k = (r["fund"], r["account_code"])
            out[(*k, seen[k])] = r
            seen[k] += 1
    return out


def account_tuple(r: dict, funds, depts, bureaus, cats) -> tuple:
    rev = r["side"] == "revenue"
    return (r["account_code"], r["account_name"], funds(r["fund"]), depts(r["department"]),
            bureaus(r["category"] if rev else r["department"]), cats(REVENUE if rev else r["category"]))


def load_account_changes(books: dict) -> list[dict]:
    path = DATA_FILES["account_changes"]
    rules = []
    for r in (read_csv(path) if path.exists() else []):
        doc = r["first_book"]
        year = books[doc]["year"] if doc in books else file_year(doc)
        scope = r["department_scope"].strip()
        rules.append({"first_book": doc, "year": year,
                      "departments": None if scope in ("", "all") else set(scope.split(";")),
                      "from": [a.strip() for a in r["from_accounts"].split(";") if a.strip()],
                      "to": r["to_account"].strip(), "to_name": r["to_name"].strip(), "evidence": r["evidence"].strip()})
    return rules


class Lines:
    """A shown series (or its merged view) as changes.compare expects: .key, .lines, .get()."""

    def __init__(self, key: str, lines: dict):
        self.key, self.lines = key, lines

    def get(self, k):
        return self.lines.get(k)


def merged_views(frm: dict, to: dict, rules: list, accounts, acc_items: list) -> tuple[dict, dict, list]:
    """Fold merged accounts into their target account in both years. frm/to: {(fund, code, nth): (a, v, d, p)}.
    Returns the two merged views and the list of merged lines (with every component)."""
    def target(k):
        fund, code, nth = k
        dept, acct = code.split("-", 1)
        for i, rule in enumerate(rules):
            if acct in rule["from"] and (rule["departments"] is None or dept in rule["departments"]):
                return (fund, f"{dept}-{rule['to']}", 0), i
        return k, None

    groups = {}
    for side, view in (("f", frm), ("t", to)):
        for k, e in view.items():
            tk, ri = target(k)
            g = groups.setdefault(tk, {"f": [], "t": [], "rules": set()})
            g[side].append((k, e))
            if ri is not None:
                g["rules"].add(ri)

    out = {"f": {}, "t": {}}
    merges = []
    for tk, g in sorted(groups.items()):
        if not g["rules"]:
            for side in ("f", "t"):
                for k, e in g[side]:
                    out[side][k] = e
            continue
        own = next((e for side in ("t", "f") for k, e in g[side] if k == tk), None)
        if own is not None:
            a = own[0]
        else:  # only merged-away accounts carry money: name the line after the target account
            base = acc_items[g["f"][0][1][0] if g["f"] else g["t"][0][1][0]]
            rule = rules[min(g["rules"])]
            a = accounts((tk[1], rule["to_name"], *base[2:]))
        entry = {}
        for side in ("f", "t"):
            comps = sorted(g[side], key=lambda c: (c[0] != tk, c[0]))
            if comps:
                d = comps[0][1][2]
                entry[side] = [list(c[1]) for c in comps]
                out[side][tk] = (a, sum(c[1][1] for c in comps), d, min(c[1][3] for c in comps if c[1][2] == d))
        merges.append({"a": a, "fund": acc_items[a][2], "code": tk[1], "rules": sorted(g["rules"]),
                       "f": entry.get("f", []), "t": entry.get("t", [])})
    return out["f"], out["t"], merges


def attach_elected(units: list, codes: dict) -> None:
    """Mark departments headed by an elected official, or serving elected judges (governments/lancaster-county/content/elected_offices.csv).
    Each row cites the printed page that says so and other pages that say the same. A row naming a department that
    org_units.csv does not list, or under another name, stops the build."""
    path = DATA_FILES["elected_offices"]
    if not path.exists():
        return
    for r in read_csv(path):
        c = r["department_code"]
        if c not in codes:
            sys.exit(f"elected_offices.csv: {c} ({r['department']}) is not a County department in org_units.csv")
        u = units[codes[c]]
        if u["name"] != r["department"]:
            sys.exit(f"elected_offices.csv: {c} is {u['name']!r} in org_units.csv, not {r['department']!r}")
        if "elected" in u:
            sys.exit(f"elected_offices.csv: {c} listed twice")
        also = [x.split("#") for x in r["also_in"].split(";") if x]
        u["elected"] = {"label": r["label"], "line": r["line"], "doc": r["source_doc"], "p": int(r["source_page"]),
                        "also": [[d, int(pg)] for d, pg in also]}


display_name = govconfig.display_department   # the book's words without a leading "Department of"


def description_index() -> dict:
    """The government's org_descriptions.csv, by id (ORG `descriptions`); empty when it has none."""
    if not ORG.get("descriptions"):
        return {}
    return {_d["id"]: _d for _d in read_csv(GOV.path(ORG["descriptions"]))}


def description_entries(row: dict, descs: dict, errors: list) -> list:
    """The description blocks a departments.csv row names in its `descriptions` column, as the site reads them:
    [{h: heading, p: printed page, t: text}], one per id, each with its own paragraphs. A row names one or more ids,
    ';'-separated, and may narrow one to a paragraph or range with `[n]` / `[n-m]`; the first block carries the
    printed heading. An id the file does not have, or a range past its paragraphs, is an error, not a silent skip."""
    out = []
    for ref in [x.strip() for x in (row.get("descriptions") or "").split(";") if x.strip()]:
        m = re.fullmatch(r"([a-z0-9-]+)(?:\s*\[(\d+)(?:-(\d+))?\])?", ref)
        if not m or m.group(1) not in descs:
            errors.append(f"{DATA_FILES['units'].name}: unknown description '{ref}' for {row['department']} ({row['department_code']})")
            continue
        _d = descs[m.group(1)]
        paras = _d["text"].split("\n\n")
        heading = title_case(_d["heading"])
        if m.group(2):
            a = int(m.group(2))
            b = int(m.group(3) or a)
            if not 1 <= a <= b <= len(paras):
                errors.append(f"{DATA_FILES['units'].name}: paragraph range {a}-{b} outside {len(paras)} paragraphs in '{ref}' for {row['department']} ({row['department_code']})")
                continue
            paras = paras[a - 1:b]
            heading = ""
        text = "\n\n".join(paras).strip()
        if text:
            out.append({"h": heading if not out else "", "p": int(_d["source_page"]), "t": text})
    return out


def build_org_flat(rows: list, shown_codes: set, printed_names: dict, descs: dict) -> dict:
    """Departments are the departments the budget book prints, one per line of the mapping, with no group above them
    (`group_by: none`): the report's own Revenue and Expense Summary is the list a reader would write down.

    Each department still has one unit — itself — because every line carries an account code whose department the org
    chart resolves, and the site reads departments through those units. The unit is not a bureau and has no page of its
    own (`bureaus: false`), so nothing about it shows."""
    depts, units, codes, errors, seen, moved = [], [], {}, [], {}, []
    for r in rows:
        printed = r["department"]
        c, name, sl = r["department_code"], display_name(printed), slug(display_name(printed))
        if c in codes:
            errors.append(f"departments.csv: {c} listed twice")
            continue
        if sl in seen:
            errors.append(f"departments.csv: {name!r} and {seen[sl]!r} share the slug {sl!r}")
            continue
        seen[sl] = name
        old = slug(printed)
        if old != sl:
            moved.append({"from": f"department/{old}", "to": f"department/{sl}"})
        codes[c] = len(depts)
        _desc = description_entries(r, descs, errors)   # the book's printed paragraph, from org_descriptions.csv
        depts.append({"name": name, "printed": printed, "slug": sl, "letter": r["group_letter"], "group": r["group"],
                      "code": c, "aliases": [old] if old != sl else [], "chart_page": None, "desc": _desc, "bureaus": False})
        units.append({"name": name, "printed": printed, "slug": sl, "dept": len(depts) - 1, "kind": "bureau",
                      "division": r["book_section"], "chart_page": None, "desc": _desc, "code": c,
                      "page": int(r["department_page"]) if r["department_page"] else None,
                      "section_page": int(r["section_page"]) if r["section_page"] else None,
                      "doc": r["source_doc"]})
    attach_elected(units, codes)
    for i, u in enumerate(units):
        depts[i]["elected"] = u.get("elected")
    unlisted = sorted(shown_codes - set(codes))
    for c in unlisted:
        printed = printed_names.get(c, c)
        name, sl = display_name(printed), slug(display_name(printed))
        print(f"note: department {c} ({name}) is not in governments/lancaster-county/mapping/departments.csv; "
              f"listed under its printed name", file=sys.stderr)
        codes[c] = len(depts)
        depts.append({"name": name, "printed": printed, "slug": sl, "letter": c[0], "group": "", "code": c,
                      "aliases": [], "chart_page": None, "desc": [], "bureaus": False})
        units.append({"name": name, "printed": printed, "slug": sl, "dept": len(depts) - 1, "kind": "bureau",
                      "division": "", "chart_page": None, "desc": [], "code": c})
    if errors:
        sys.exit("County org errors:\n  " + "\n  ".join(errors))
    # The letters stop being pages: their old addresses send a reader to the fund's department list (PLAN.md D3).
    groups = list(dict.fromkeys(r["group"] for r in rows if r.get("group")))
    redirects = [{"from": f"department/{slug(g)}", "to": f"?f={GOV.primary_fund}#sec-flow"} for g in groups] + moved
    return {"chart_doc": ORG["chart_pdf"], "chart_page": ORG["chart_page"], "desc_doc": ORG.get("descriptions_pdf"),
            "departments": depts, "units": units, "codes": dict(sorted(codes.items())), "unlisted": unlisted,
            "flat": True, "redirects": redirects}


def build_org(shown_codes: set, printed_names: dict) -> dict:
    """Groups (by department letter) and departments from governments/lancaster-county/mapping/departments.csv. A department code
    the file does not list (e.g. from a newly added book) is placed in its letter's group under its printed
    name and listed in `unlisted`, so a new book never stops the build."""
    rows = read_csv(DATA_FILES["units"])
    descs = description_index()
    if (ORG.get("group_by") or "code_letter") == "none":
        return build_org_flat(rows, shown_codes, printed_names, descs)
    group_order = list(dict.fromkeys(r["group_letter"] for r in rows))  # the order the letters first appear in units
    letters = sorted({r["group_letter"] for r in rows} | {c[0] for c in shown_codes},
                     key=lambda x: (group_order.index(x) if x in group_order else -1, x))
    group_name = {r["group_letter"]: r["group"] for r in rows}
    depts = [{"name": group_name.get(L, f"Departments {L}"), "slug": slug(group_name.get(L, f"departments {L}")),
              "letter": L, "aliases": [], "chart_page": None, "desc": [], "bureaus": True} for L in letters]
    units, codes = [], {}
    errors = []
    for r in rows:
        c = r["department_code"]
        if c in codes:
            errors.append(f"org_units.csv: {c} listed twice")
            continue
        if c[0] != r["group_letter"]:
            errors.append(f"org_units.csv: {c} is in group {r['group_letter']}, not its letter {c[0]}")
        codes[c] = len(units)
        unit_desc = description_entries(r, descs, errors)
        units.append({"name": r["department"], "slug": slug(r["department"]), "dept": letters.index(r["group_letter"]),
                      "kind": "bureau", "division": r["book_section"], "chart_page": None, "desc": unit_desc, "code": c,
                      "page": int(r["department_page"]), "section_page": int(r["section_page"]), "doc": r["source_doc"]})
    attach_elected(units, codes)
    unlisted = sorted(shown_codes - set(codes))
    for c in unlisted:
        print(f"note: department {c} ({printed_names.get(c, '?')}) is not in governments/lancaster-county/mapping/departments.csv; "
              f"placed in group {c[0]} under its printed name", file=sys.stderr)
        codes[c] = len(units)
        units.append({"name": printed_names.get(c, c), "slug": slug(printed_names.get(c, c)), "dept": letters.index(c[0]),
                      "kind": "bureau", "division": "", "chart_page": None, "desc": [], "code": c})
    for i in range(len(depts)):
        mine = [u["slug"] for u in units if u["dept"] == i]
        if len(set(mine)) != len(mine):
            errors.append(f"org_units.csv: duplicate department slugs in group {depts[i]['name']}")
    if errors:
        sys.exit("County org errors:\n  " + "\n  ".join(errors))
    return {"chart_doc": ORG["chart_pdf"], "chart_page": ORG["chart_page"], "desc_doc": ORG.get("descriptions_pdf"), "departments": depts,
            "units": units, "codes": dict(sorted(codes.items())), "unlisted": unlisted}


def closing_fund(book: dict, fy: int, department: str, side: str, page: int) -> str | None:
    """The Other Funds fund whose lines for this department end closest before the printed total's page. Lines of
    either year the book prints count: a fund new in the book's year has no lines in the prior year's column (the
    2020 Other Funds report's Fund H for A3100), and the page layout is the same for both columns."""
    last = defaultdict(int)
    for r in book["rows"]:
        if (r["section"] == "Other Funds" and r["department"] == department
                and r["side"] == side and int(r["source_page"]) <= page):
            last[r["fund"]] = max(last[r["fund"]], int(r["source_page"]))
    return max(last, key=lambda f: (last[f], f)) if last else None


SECTIONS = "(" + re.escape(GOV.primary_fund) + "|Other Funds)"   # the two sections a book prints: the primary fund and the rest
# An account row's label names its fund ("General Fund revenue account group 61 total", "Fund B
# revenue account group 61 total"): a group total covers only that fund's lines, so the item carries
# the fund and the member test keeps to it. A primary-fund label's fund word is also its section.
ACCOUNT_RE = re.compile(r"(.+?) (revenue|expense) account (?:(\d{4})|group (\d\d) total)")
ROUNDING_CELL, ROUNDING_PER_LINE = 5, 0.5  # the printed-totals rule: rounding is at most 5 dollars a cell or 50 cents a line summed


def printed_totals(processed: Path, live: list, fig_book: dict, docs, shown: set) -> list:
    """Every total each book prints, for the columns shown: department totals (level "section"), General Fund /
    Other Funds grand totals ("rollup"), each special fund's own revenue and expense Grand Total from its summary
    page (level "fund"), and the by-account report's account rows ("account") and account-group totals
    ("account_group"). The printed figure is the displayed total for that grouping and year."""
    out = []
    for book in live:
        path = processed / f"validation_{book['stem']}.csv"
        if not path.exists():
            continue
        items, funds = {}, {}
        for r in read_csv(path):
            # A special fund's summary page prints that fund's own revenue and expense Grand Total (the amount its
            # department blocks add up to). The primary fund's totals are the rollups above, so it has no entry here.
            fm = re.fullmatch(r"(.+) (revenue|expense)", r["label"]) if r["check"] == "blocks add up to the fund's summary" else None
            fcol = re.fullmatch(r"(\d{4})", r["column"])
            amt = parse_amount(r["printed"])
            if fm and fcol and amt is not None and fm.group(1) != PRIMARY:
                key = f"{int(fcol.group(1))}|{MEASURE}"
                if uses(fig_book, int(fcol.group(1)), book) and key in shown:
                    item = funds.setdefault(r["label"], {
                        "level": "fund", "label": r["label"], "page": int(r["source_page"]), "doc": docs(book["doc"]),
                        "values": {}, "passed": True, "fund": fm.group(1), "kind": fm.group(2)})
                    item["page"] = min(item["page"], int(r["source_page"]))  # the fund's summary page, not a repeat
                    item["values"][key] = amt
                    item["passed"] &= r["passed"] == "True"
            level = {"department total": "section", "grand total vs departments": "rollup"}.get(r["check"])
            am = ACCOUNT_RE.fullmatch(r["label"]) if r["check"] == "by-account report" else None
            if am:
                level = "account" if am.group(3) else "account_group"
            m = re.fullmatch(r"budget_(\d{4})", r["column"])
            if not level or not m or parse_amount(r["printed"]) is None:
                continue
            fy = int(m.group(1))
            key = f"{fy}|{MEASURE}"
            if not uses(fig_book, fy, book) or key not in shown:
                continue
            item = items.setdefault((level, r["label"], r["source_page"]), {
                "level": level, "label": r["label"], "page": int(r["source_page"]), "doc": docs(book["doc"]),
                "values": {}, "passed": True})
            item["values"][key] = parse_amount(r["printed"])
            item["passed"] &= r["passed"] == "True"
            if am:
                # the label's first part is the fund whose summary page prints the row; its section is the
                # primary fund itself or, for every special fund, "Other Funds"
                fund = am.group(1)
                item["kind"] = am.group(2)
                item["group"] = PRIMARY if fund == PRIMARY else "Other Funds"
                item["fund"] = fund
                if am.group(3):
                    item["account"] = am.group(3)
                else:
                    item["account_group"] = am.group(4)
                    # The lines the summary page prints under that heading, which need not share its first two digits
                    # (a fund's `7300 - Purchased Services` can cover 76xx lines). Empty for a book that prints none.
                    accts = [c for c in (r.get("accounts") or "").split(";") if c]
                    if accts:
                        item["accounts"] = accts
                continue
            lm = re.fullmatch(SECTIONS + r" (revenue|expense)(?:: (.+))?", r["label"])
            if lm:
                item["group"], item["kind"] = lm.group(1), lm.group(2)
                if lm.group(3):
                    item["department"] = lm.group(3)
                    if lm.group(1) == "Other Funds":  # a department can print a total in each fund it spends from
                        item["dept_fund"] = closing_fund(book, fy, lm.group(3), lm.group(2), int(r["source_page"]))
                elif lm.group(1) == PRIMARY:
                    item["fund"] = PRIMARY
        out.extend(items.values())
        out.extend(funds.values())
    return out


def members(item: dict, r: dict) -> bool:
    """Whether a budget_long row is one of the lines a printed total adds up."""
    side = "revenue" if r["side"] == "revenue" else "expense"
    if item.get("level") == "fund":  # a fund's summary Grand Total covers every line of that fund, both sections
        return side == item["kind"] and r["fund"] == item["fund"]
    if side != item.get("kind") or r["section"] != item.get("group"):
        return False
    if "department" in item:
        return r["department"] == item["department"] and ("dept_fund" not in item or r["fund"] == item["dept_fund"])
    if "account" in item:
        return r["account"] == item["account"]
    if "account_group" in item:
        # A group covers the lines its summary page prints under the heading (`accounts`); only a book that records no
        # members falls back to the two-digit prefix.
        inside = (r["account"] in item["accounts"] if item.get("accounts") else r["account"][:2] == item["account_group"])
        return inside and ("fund" not in item or r["fund"] == item["fund"])
    return True  # a primary fund / Other Funds grand total


def flag_printed(printed: list, fig_book: dict, known: list, docs) -> None:
    """Under the printed-totals rule the printed figure is shown. A flag is added only where the lines differ from
    it by more than rounding can explain: max($5, $0.50 x the lines summed). Rounding-only gaps that known_issues.csv
    explains are linked as `notes` (not flags). Each item also gets `name` for account rows and groups."""
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    for item in printed:
        doc = docs.items[item["doc"]]
        ki = next((i for i, k in enumerate(known) if k["source_doc"] == doc and int(k["source_page"] or 0) == item["page"]
                   and norm(k["label"]) == norm(item["label"])), None)
        for key, pv in item["values"].items():
            fy = int(key.split("|")[0])
            year_rows = [r for b in fig_book[fy] for r in b["rows"]]   # every file the year's figures come from
            rows = [r for r in year_rows if int(r["fiscal_year"]) == fy and r["doc_type"] == MEASURE and members(item, r)]
            vals = [parse_amount(r["amount"]) or 0 for r in rows]
            total, n = sum(vals), sum(1 for x in vals if x)
            if "account" in item or "account_group" in item:
                # name from the book's lines in either of its years (an account can print 0 in the year shown)
                names = [r["account_name"] if "account" in item else r["category"] for r in year_rows
                         if r["doc_type"] == MEASURE and members(item, r)]
                if names and "name" not in item:
                    item["name"] = max(sorted(set(names)), key=names.count)  # sorted: a tie must not depend on the hash seed
                elif not names and "name" not in item:
                    # the book prints the account's total but none of its lines (the 2019 take-away report omits
                    # 6111): take the name the other books print for it
                    seen = {id(b): b for bs in fig_book.values() for b in bs}
                    names = [r["account_name"] if "account" in item else r["category"]
                             for b in seen.values() for r in b["rows"] if r["doc_type"] == MEASURE and members(item, r)]
                    if names:
                        item["name"] = max(sorted(set(names)), key=names.count)
            gap = round(pv - total, 2)
            allowance = max(ROUNDING_CELL, ROUNDING_PER_LINE * n)
            if abs(gap) > allowance:
                item.setdefault("flags", {})[key] = {"sum": total, "gap": gap, "lines": n, "allowance": allowance,
                                                     "known_issue": ki, "kind": known[ki].get("kind", "") if ki is not None else None}
            elif ki is not None and gap:
                item.setdefault("notes", {})[key] = ki


def actual_level(r: dict) -> str | None:
    """The level an ACFR schedule row is shown at, or None when it is not shown."""
    if r["row_type"] == "line" and r["section"] == "transfer":
        return "transfer"
    if r["row_type"] in ("total", "net_change") and r["section"] in ("revenue", "expenditure", "net_change"):
        return "fund_total"
    if r["row_type"] == "line" and r["fund"] == PRIMARY:
        return {"revenue": "revenue_source", "expenditure": "function"}.get(r["section"])
    return None


def build_actuals(processed: Path, docs, known: list, fig_book: dict) -> dict | None:
    configs = GOV.books_by("audited_report", "fiscal_year")
    years = [y for y in sorted(configs) if (processed / f"actuals_acfr_{y}.csv").exists()]
    if not years:
        return None
    flag_of = defaultdict(list)
    for i, k in enumerate(known):
        flag_of[(k["source_doc"], int(k["source_page"] or 0), k["label"])].append(i)
    figures, sources, book = [], [], []
    for y in years:
        cfg = configs[y]
        d = docs(cfg["source_doc"])
        sources.append({"year": y, "doc": d, "file": cfg["source_doc"], "path": source_path(cfg["source_doc"]),
                        "url": cfg["url"], "title": cfg["title"]})
        rows = read_csv(processed / f"actuals_acfr_{y}.csv")
        order = fund_order()
        for r in sorted(rows, key=lambda r: order.index(r["fund"])):  # stable: printed order within a fund
            level = actual_level(r)
            if level is None:
                continue
            f = {"year": y, "fund": r["fund"], "level": level, "section": r["section"], "line": r["line"],
                 "v": int(r["actual"]), "final": int(r["final"]) if r["final"] != "" else None,
                 "doc": d, "p": int(r["source_page"])}
            if r["heading"]:
                f["heading"] = r["heading"]
            # Known issues about this figure: same page, label "<year> <fund> <line>" (or that followed by more words).
            me = f"{y} {r['fund']} {r['line']}"
            flags = sorted(i for (doc, page, label), ids in flag_of.items() for i in ids
                           if doc == cfg["source_doc"] and page == int(r["source_page"]) and (label == me or label.startswith(me + " ")))
            if flags:
                f["flags"] = [{"known_issue": i, "kind": known[i].get("kind", "")} for i in flags]
            figures.append(f)
        # The books' totals for the same year and fund, from the files the budget series uses: the first file (by
        # name) that prints any of the schedule's funds is cited.
        parts = fig_book.get(y) or []
        if parts:
            tot = defaultdict(float)
            for r in (r for b in parts for r in b["rows"]):
                if int(r["fiscal_year"]) == y and r["doc_type"] == MEASURE:
                    tot[(r["fund"], "revenue" if r["side"] == "revenue" else "expense")] += parse_amount(r["amount"]) or 0
            for sched in cfg["schedules"]:
                src = next((b for b in parts if any(r["fund"] in sched["book_funds"] for r in b["rows"])), parts[0])
                book.append({"year": y, "fund": sched["fund"], "book_funds": sched["book_funds"], "doc": docs(src["doc"]),
                             "revenue": round(sum(tot[(bf, "revenue")] for bf in sched["book_funds"])),
                             "expense": round(sum(tot[(bf, "expense")] for bf in sched["book_funds"]))})
    funds = []
    for name in fund_order():
        sched = next((s for c in configs.values() for s in c["schedules"] if s["fund"] == name), None)
        if sched:
            funds.append({"fund": name, "acfr_fund": sched["acfr_fund"], "book_funds": sched["book_funds"]})
    return {"measure": ACTUAL, "basis": "budgetary", "years": years,
            "levels": ["fund_total", "transfer", "revenue_source", "function"],
            "sign": "as printed: transfers out and deficits are negative",
            "funds": funds, "sources": sources, "figures": figures, "book": book}


def build_audited(processed: Path, docs, known: list) -> dict | None:
    """The audit report's own figures (budget.json `audited`): every fund whose ACFR prints a budget-to-actual
    statement, with the original budget, the final budget, the year's actual and the printed variance, plus the
    General Fund balance from the audited statements. The same block the City builds in scripts/build_audited.py;
    the County's statements print functions rather than bureaus, so no line carries org codes.

    A line with a known issue (notes/known_issues.csv, same document and page) carries `flags` like build_actuals():
    the issue's label names the line as "<fund> <line>" or "<year> <fund> <line>" (then more words); a source_error
    that names the original expenditure ("<year> <fund> original expenditure ...") belongs to the Total expenditures
    row. A basis_difference compares two sources and marks no line as wrong, so it is not flagged."""
    configs = GOV.books_by("audited_report", "fiscal_year")
    years = [y for y in sorted(configs) if (processed / f"actuals_acfr_{y}.csv").exists()]
    labels = (GOV.get("display") or {}).get("audited")
    if not years or not labels:
        return None
    amt = lambda t: int(t) if (t or "").strip() else None
    flag_of = defaultdict(list)
    for i, k in enumerate(known):
        flag_of[(k["source_doc"], int(k["source_page"] or 0))].append(i)

    def flags_of(y, r, doc_file):
        names = [f"{y} {r['fund']} {r['line']}", f"{r['fund']} {r['line']}"]
        if r["section"] == "expenditure" and r["row_type"] == "total":
            names.append(f"{y} {r['fund']} original expenditure")
        out = []
        for i in flag_of.get((doc_file, int(r["source_page"])), []):
            label = known[i]["label"]
            hit = any(label == n or label.startswith(n + " ") for n in names[:2])
            if not hit and known[i].get("kind") == "source_error":
                hit = len(names) > 2 and (label == names[2] or label.startswith(names[2] + " "))
            if hit:
                out.append({"known_issue": i, "kind": known[i].get("kind", "")})
        return out

    sources, lines, funds = [], [], {}
    for y in years:
        cfg = configs[y]
        doc = docs(cfg["source_doc"])
        schedules = [s for s in cfg.get("schedules") or [] if s.get("fund")]
        sources.append({"year": y, "doc": doc, "file": cfg["source_doc"], "path": source_path(cfg["source_doc"]),
                        "url": cfg.get("url"), "title": cfg.get("title")})
        for s in schedules:  # the newest book's names win
            funds[s["fund"]] = {"fund": s["fund"], "acfr_fund": s.get("acfr_fund") or s["fund"],
                                "book_funds": s.get("book_funds") or [s["fund"]], "p": s.get("page")}
        for r in read_csv(processed / f"actuals_acfr_{y}.csv"):
            if r["fund"] not in funds or not any(s["fund"] == r["fund"] for s in schedules):
                continue
            ln = {"year": y, "fund": r["fund"], "section": r["section"], "row_type": r["row_type"],
                  "heading": r["heading"], "line": r["line"], "o": amt(r["original"]), "f": amt(r["final"]),
                  "a": amt(r["actual"]), "var": amt(r["variance"]), "doc": doc, "p": int(r["source_page"])}
            fl = flags_of(y, r, cfg["source_doc"])
            if fl:
                ln["flags"] = fl
            lines.append(ln)
    if not lines:
        return None
    balance = []
    bpath = processed / "gaap_fund_balance_acfr.csv"
    if bpath.exists():
        for r in read_csv(bpath):
            if r["group"] != PRIMARY:
                continue
            balance.append({"year": int(r["fiscal_year"]), "line": r["line"], "v": amt(r["amount"]),
                            "doc": docs(r["source_doc"]), "p": int(r["source_page"]),
                            "total": r["line"].strip().lower().startswith("total general fund")})
    return {"fund": PRIMARY, "basis": "budgetary", "years": years,
            "labels": {"schedule_label": labels["schedule_label"], "balance_label": labels["balance_label"]},
            "note": list(labels["note"]), "sources": sources, "funds": list(funds.values()),
            "lines": lines, "balance": balance}


def build_gaap_fund_balance(processed: Path) -> dict | None:
    path = processed / "gaap_fund_balance_acfr.csv"
    if not path.exists():
        return None
    configs = {c["source_doc"]: c for c in GOV.books_by("audited_report", "fiscal_year").values()}
    rows = read_csv(path)
    return {"basis": "modified accrual (GAAP)",
            "note": "Fund balances at December 31 from the ACFR's statistical section (Table 3, Fund Balances of Governmental "
                    "Funds), on the GAAP (modified accrual) basis. They are not on the budgetary basis of the actuals in "
                    "budget.json and are not comparable with budget figures.",
            "sources": [{"file": d, "path": source_path(d), "url": configs[d]["url"]} for d in sorted({r["source_doc"] for r in rows})],
            "rows": [{"year": int(r["fiscal_year"]), "group": r["group"], "line": r["line"], "v": int(r["amount"]),
                      "doc": r["source_doc"], "p": int(r["source_page"])} for r in rows]}


BALANCE_NAME = GOV["display"]["reserve_name"]
PRIMARY = GOV.primary_fund   # the main fund's name (mapping/funds.csv role primary)
# Resolution rows shown on the balance page, in order, as City-style reserve lines (t). Expenditures and commitments are
# negative, as on the City's Fund Balance Projection.
BALANCE_ROLES = [("fb_start", "beginning", 1), ("encumbrances", "encumbrances", 1), ("receipts_total", "revenues", 1),
                 ("exp_total", "expenditures", -1), ("commitments", "commitments", -1), ("fb_end", "ending", 1)]


def build_proposed(processed: Path, docs) -> dict | None:
    """The newest year's Revenue and Expense Summary reports, when the government publishes them.

    Each fund prints four reports: revenue and expense by department account, then by object account. The two lists
    are separate -- an object account carries no department -- so the page shows department totals and the fund-wide
    accounts side by side and says so. For each fund-wide account the page also counts the departments the detailed
    books print it under the year before, which is the evidence that the account cannot be placed in one department.
    """
    path = processed / f"summaries_{GOV['route']}.csv"
    if not path.exists():
        return None
    rows = [r for r in read_csv(path)]
    year = max(int(r["budget_year"]) for r in rows)
    prev = year - 1
    used = defaultdict(set)
    for stem in GOV.books_of("xposition_rows"):
        book = processed / f"line_items_{stem}.csv"
        if not book.exists():
            continue
        for r in read_csv(book):
            if f"budget_{prev}" in r and (r["fund"].strip() or PRIMARY) == PRIMARY:
                used[r["account"]].add(r["department_code"])

    funds = {}
    for r in rows:
        if int(r["budget_year"]) != year:
            continue
        f = funds.setdefault(r["fund"], {"fund": r["fund"], "income": [0.0, 0.0], "spending": [0.0, 0.0],
                                         "depts": {}, "categories": {"revenue": [], "expense": []},
                                         "accounts": {"revenue": [], "expense": []},
                                         "doc": docs(r["source_doc"]), "page": int(r["source_page"])})
        pair = [float(r["amount_2026"]), float(r["amount_2027"])]
        side = "revenue" if r["side"] == "revenue" else "expense"
        if r["level"] == "total":
            f["income" if side == "revenue" else "spending"] = pair
            f["doc"], f["page"] = docs(r["source_doc"]), int(r["source_page"])
            # The page each side's Grand Total is printed on. The department report prints it before the account
            # report, so the first one wins: the page a reader lands on shows the total beside its department rows.
            f.setdefault("income_page" if side == "revenue" else "spending_page", int(r["source_page"]))
        elif r["level"] == "department":
            d = f["depts"].setdefault(r["code"], {"code": r["code"], "name": r["name"], "page": int(r["source_page"]),
                                                  "income": [0.0, 0.0], "spending": [0.0, 0.0]})
            d["income" if side == "revenue" else "spending"] = pair
            # The page each side prints on: the department tables show spending, and a department's revenue row
            # sits on another page than its spending row, so the page follows the spending one when there is one.
            d.setdefault("income_page" if side == "revenue" else "spending_page", int(r["source_page"]))
            d["page"] = d.get("spending_page") or d["page"]
        elif r["level"] == "group":
            f["categories"][side].append([r["name"], pair, int(r["source_page"])])
        elif r["level"] == "account":
            f["accounts"][side].append([r["code"], r["name"], pair, len(used.get(r["code"], ())),
                                        int(r["source_page"])])
    out = []
    for f in funds.values():
        f["depts"] = sorted(f["depts"].values(), key=lambda d: -d["spending"][1])
        for k in f["categories"]:
            f["categories"][k].sort(key=lambda x: -x[1][1])
        for k in f["accounts"]:
            f["accounts"][k].sort(key=lambda x: -x[2][1])
        out.append(f)
    out.sort(key=lambda f: (f["fund"] != PRIMARY, -f["spending"][1]))
    return {"year": year, "year_before": prev,
            "income": sum(f["income"][1] for f in out), "spending": sum(f["spending"][1] for f in out),
            "funds": out, "sources": sorted({r["source_doc"] for r in rows})}


def build_fund_balance(processed: Path, docs, known: list) -> dict | None:
    """The County's General Fund balance view (budget.json `reserve`, as the City's Reserve Fund).

    Two measures, never mixed:
      budget  one entry per budget resolution (resolutions_county.csv, General Fund column): balance at the start of the
              year, receipts, expenditures (and the 2024 resolution's encumbrances and commitments), balance remaining,
              all as printed, plus the planned change (receipts - expenditures), which is calculated (`calc`).
      actual  one entry per ACFR year (gaap_fund_balance_acfr.csv): the audited General Fund balance at December 31 and
              its unassigned part, GAAP (modified accrual).
    The resolution balances are budget-basis estimates and do not tie to the audited year-ends; the page says so."""
    rpath, gpath = processed / "resolutions_county.csv", processed / "gaap_fund_balance_acfr.csv"
    if not rpath.exists():
        return None
    cfgs = {c["source_doc"]: c for c in GOV.books_by("budget_resolution", "budget_year").values()}
    rows = read_csv(rpath)
    entries, sources = [], []
    for doc in sorted({r["source_doc"] for r in rows}, key=lambda d: cfgs[d]["budget_year"]):
        cfg, d = cfgs[doc], docs(doc)
        mine = [r for r in rows if r["source_doc"] == doc]
        gf = {r["role"]: r for r in mine if r["column"] == "general_fund"}
        fy = cfg["budget_year"]
        lines = []
        for role, t, sign in BALANCE_ROLES:
            r = gf.get(role)
            if not r:
                continue
            ln = {"t": t, "l": r["line"], "v": sign * int(r["amount"]), "p": int(r["source_page"])}
            if r["as_of"]:
                ln["as_of"] = r["as_of"]
                ln["fy"] = int(r["as_of"][:4])
            ki = [i for i, k in enumerate(known) if k["source_doc"] == doc and k["label"] == r["line"]]
            if ki:
                ln["known_issue"] = ki[0]
            lines.append(ln)
        change = int(gf["receipts_total"]["amount"]) - int(gf["exp_total"]["amount"])
        lines.insert(next(i for i, l in enumerate(lines) if l["t"] == "ending"),
                     {"t": "surplus", "l": "Receipts minus expenditures", "v": change, "calc": True})
        notes = [{"l": r["line"], "v": int(r["amount"]), "p": int(r["source_page"])}
                 for r in mine if r["role"] == "footnote" and r["amount"]]
        entries.append({"year": fy, "measure": MEASURE, "doc": d, "basis": "budget", "resolution": cfg["resolution"],
                        "lines": lines, "footnotes": notes,
                        "proposed": "proposed" in (cfg.get("edition") or "").lower()})
        sources.append({"doc": d, "file": doc, "path": source_path(doc), "url": cfg["url"],
                        "title": cfg["title"], "resolution": cfg["resolution"], "budget_year": fy})
    if gpath.exists():
        for r in read_csv(gpath):
            if r["group"] != PRIMARY:
                continue
            y = int(r["fiscal_year"])
            e = next((x for x in entries if x["year"] == y and x["measure"] == ACTUAL), None)
            if not e:
                e = {"year": y, "measure": ACTUAL, "doc": docs(r["source_doc"]), "basis": "audited", "lines": []}
                entries.append(e)
            e["lines"].append({"t": "ending" if r["line"] == "Total general fund" else slug(r["line"]).replace("-", "_"),
                               "l": r["line"], "v": int(r["amount"]), "p": int(r["source_page"]), "fy": y,
                               "as_of": f"{y}-12-31"})
    entries.sort(key=lambda e: (e["year"], e["measure"] != ACTUAL))
    return {"name": BALANCE_NAME, "entity": GOV["route"], "measures": [ACTUAL, MEASURE],
            "basis": {MEASURE: "budget resolution (budget basis, estimated)", ACTUAL: "audited, GAAP (modified accrual)"},
            "sources": sources, "entries": entries}


CONTEXT_PRESENTATION = (GOV.get("context") or {}).get("presentation")   # government.yaml context.presentation


def build_context(docs) -> dict | None:
    """Context facts (governments/lancaster-county/notes/context_facts.csv): the tax rate and its history, the assessed value, bond rating, staffing,
    Capital Improvement Fund and agency grants for the newest budget year. Each fact cites the primary document and page that
    print it (a resolution, the budget book or the audited report), not the County's budget presentation; `also` lists the
    presentation slides that repeat it. Only a fact of kind "presentation" (staffing) rests on the presentation alone; kind
    "calculated" is the sum of printed figures. scripts/verify_county_context.py confirms every figure is on its page."""
    path = DATA_FILES["context_facts"]
    if not path.exists():
        return None
    facts = []
    for r in read_csv(path):
        v = r["value"]
        v = int(v) if re.fullmatch(r"-?\d+", v) else float(v) if re.fullmatch(r"-?\d+\.\d+", v) else v
        f = {"id": r["id"], "group": r["group"], "label": r["label"], "v": v, "unit": r["unit"], "year": int(r["year"]),
             "d": docs(r["source_doc"]), "p": int(r["source_page"]), "kind": r["source_kind"]}
        if r["fund"]:
            f["fund"] = r["fund"]
        if r["also_in"]:
            f["also"] = [[docs(d), int(pg)] for d, pg in (x.split("#") for x in r["also_in"].split(";"))]
        if r["note"]:
            f["note"] = r["note"]
        facts.append(f)
    return {"year": max(f["year"] for f in facts), "presentation": CONTEXT_PRESENTATION, "facts": facts}


def build(processed: Path = PROCESSED, out: Path = OUT) -> dict:
    books = load_books(processed)
    if not books:
        sys.exit(f"No budget_long_*.csv files in {processed}")
    conflicts: list[dict] = []
    live, fig_book = designate(books, conflicts)
    newest = max(fig_book)
    rules = load_account_changes(books)

    docs, funds, depts, bureaus, cats, accounts = (Interner() for _ in range(6))
    series, views = {}, {}
    by_year = defaultdict(list)          # book year -> its live files (one book can be several files)
    for b in live:
        by_year[b["year"]].append(b)

    def cover(parts: list, section: str) -> str:
        """The file of a book year that prints a section (the first file when none does)."""
        return next((b["doc"] for b in parts if section in sections_of(b)), parts[0]["doc"])

    for fy, parts in sorted(fig_book.items()):
        key = f"{fy}|{MEASURE}"
        s = {"a": [], "v": [], "p": [], "d": []}
        covered, view = set(), {}
        for b in parts:
            docs(b["doc"])   # each file is listed in the year's order even when none of its lines is shown
        for k, r in sorted(lines_of(parts, fy).items(), key=lambda kv: (kv[1]["section"] != PRIMARY, kv[0])):
            covered.add(funds(r["fund"]))
            amount = parse_amount(r["amount"])
            if not amount:
                continue  # zero lines add size without adding information (as for the City)
            a = accounts(account_tuple(r, funds, depts, bureaus, cats))
            d = docs(r["source_doc"])
            s["a"].append(a)
            s["v"].append(amount)
            s["p"].append(int(r["source_page"]))
            s["d"].append(d)
            view[k] = (a, amount, d, int(r["source_page"]))
        # one file: its document; several files (one book year printed as a report per section): a document per line
        doc = docs(parts[0]["doc"]) if len(parts) == 1 else s["d"]
        series[key] = {"year": fy, "measure": MEASURE, "funds": sorted(covered), "a": s["a"], "v": s["v"], "p": s["p"],
                       "doc": doc, "column": MEASURE, "book_year": parts[0]["year"]}
        views[key] = view
        # Older books that print the same year: every line where they disagree (a book year's files together).
        mine = lines_of(parts, fy)
        for year, others in sorted(by_year.items()):
            others = [b for b in others if fy in b["years"]]
            if year == parts[0]["year"] or not others:
                continue
            theirs = lines_of(others, fy)
            for k in sorted(set(mine) | set(theirs)):
                u, o = mine.get(k), theirs.get(k)
                uv, ov = (parse_amount(u["amount"]) or 0) if u else 0, (parse_amount(o["amount"]) or 0) if o else 0
                # Rounding is not a difference: the older books print whole dollars, the 2027 book prints cents
                # (ROUNDING_PER_LINE, the house rule for a line summed).
                if abs(uv - ov) <= ROUNDING_PER_LINE:
                    continue
                acct = k[1].split("-", 1)[1]
                used_doc = u["source_doc"] if u else cover(parts, o["section"])
                other_doc = o["source_doc"] if o else cover(others, u["section"])
                c = {"kind": "value", "account_code": k[1], "fund": k[0], "fiscal_year": fy, "measure": MEASURE,
                     "account_name": (u or o)["account_name"], "used": uv, "used_doc": used_doc,
                     "used_page": int(u["source_page"]) if u else None, "other": ov, "other_doc": other_doc,
                     "other_page": int(o["source_page"]) if o else None, "other_column": MEASURE}
                why = [i for i, rule in enumerate(rules) if rule["first_book"] == used_doc and (acct in rule["from"] or acct == rule["to"])]
                if why:
                    c["account_change"] = why
                conflicts.append(c)

    printed_names = {}
    for b in live:
        for r in b["rows"]:
            printed_names[r["department_code"]] = r["department"]  # live is oldest first: the newest name wins
    shown_codes = {accounts.items[a][0].split("-")[0] for s in series.values() for a in s["a"]}
    org = build_org(shown_codes, printed_names)
    for u in org["units"]:  # the elected-office citations use the same document list as every figure
        if "elected" in u:
            e = u["elected"]
            e["d"], e["also"] = docs(e.pop("doc")), [[docs(d), pg] for d, pg in e["also"]]
    if any("elected" in u for u in org["units"]):  # the two pages the About section cites for how the government is run
        for key in ("elected_chart", "elected_list"):   # government.yaml org.elected_chart / org.elected_list
            if key in ORG:
                org[key] = {"d": docs(ORG[key]["doc"]), "p": ORG[key]["page"]}

    printed = printed_totals(processed, live, fig_book, docs, set(series))
    kpath = DATA_FILES["known_issues"]
    known = read_csv(kpath) if kpath.exists() else []
    flag_printed(printed, fig_book, known, docs)

    # The newest year's Revenue and Expense Summary reports, when the government publishes them: one line per
    # department per fund and side. The reports print no account under a department, so this year's lines stop at
    # department level; app.js shows a plain "not revealed" note where a year like this has no breakdown or lines.
    # A book that prints the same year supersedes them (the newest book that prints a year wins): the year is then an
    # ordinary book year, and `proposed` stays only as the year's status and its source list for the deck.
    proposed = build_proposed(processed, docs)
    book_prints_proposed = bool(proposed) and f"{proposed['year']}|{MEASURE}" in series
    if proposed and book_prints_proposed:
        proposed["from_book"] = True
    if proposed and not book_prints_proposed:
        # The reports print a Grand Total for every fund and side; the site shows that figure, not its own sum of
        # the department rows (printed_totals reads books, and these reports are not books). Each entry carries the
        # fund's report and the page its Grand Total is printed on, so the figure links to its source like a book year's.
        for f in proposed["funds"]:
            fi = funds.items.index(f["fund"])
            for kind, field in (("revenue", "income"), ("expense", "spending")):
                if not f[field][1]:
                    continue
                # level "proposed": not a book total, so check_county's book comparison leaves it alone; the
                # reports' Grand Totals are checked against the summary rows by extract_variance.py.
                printed.append({"level": "proposed", "label": f"{f['fund']} {kind}", "kind": kind,
                                "page": f["income_page" if kind == "revenue" else "spending_page"], "doc": f["doc"],
                                "values": {f"{proposed['year']}|proposed": f[field][1]}, "passed": True,
                                "m": [[fi, -1, 0, 99999]]})
        # No All funds entry: the reports print a Grand Total per fund and no county-wide total, so All funds is the
        # site's own sum of the fund totals. totalOf() labels it calculated, the rule for a grouping of our own.
    granularity = {}
    if proposed and not book_prints_proposed:
        names = {r["department_code"]: r["department"] for r in read_csv(DATA_FILES["units"])}
        prop_key = f"{proposed['year']}|proposed"
        s = {"a": [], "v": [], "p": [], "doc": []}
        for f in proposed["funds"]:
            for side, field in (("revenue", "income"), ("expense", "spending")):
                for d in f["depts"]:
                    v = d[field][1]
                    if not v:
                        continue
                    dname = names.get(d["code"], d["name"])
                    a = accounts((f"{d['code']}-0000", "Department total", funds(f["fund"]), depts(dname),
                                  bureaus(REVENUE if side == "revenue" else dname),
                                  cats(REVENUE if side == "revenue" else "Department total")))
                    s["a"].append(a)
                    s["v"].append(v)
                    s["p"].append(d["page"])
                    s["doc"].append(f["doc"])   # one report per fund: every row links to its own PDF page
        series[prop_key] = {"year": proposed["year"], "measure": "proposed",
                            "funds": sorted({f["fund"] for f in proposed["funds"]}),
                            "a": s["a"], "v": s["v"], "p": s["p"], "doc": s["doc"], "column": "proposed",
                            "rows_printed": True,   # every row is a total the report prints (a department's total)
                            "book_year": proposed["year"]}
        granularity[prop_key] = "department"

    # What changed: newest year against the year before, with account merges folded in.
    comparisons, merge_rules = {}, []
    to_key, from_key = f"{newest}|{MEASURE}", f"{newest - 1}|{MEASURE}"
    if from_key in views:
        applied = [r for r in rules if r["year"] is not None and newest - 1 < r["year"] <= newest]
        merge_rules = [{"from": r["from"], "to": r["to"], "to_name": r["to_name"], "departments": sorted(r["departments"] or []) or "all",
                        "first_book": r["first_book"], "evidence": r["evidence"]} for r in applied]
        f_view, t_view, merges = merged_views(views[from_key], views[to_key], applied, accounts, accounts.items)
        cid = f"{to_key}~{from_key}"
        ctx = {"id": cid, "from_label": f"{newest - 1} Budget", "to_label": f"{newest} Budget"}
        view_budget = {"accounts": accounts.items, "categories": cats.items, "funds": funds.items, "org": org, "printed": printed}
        comp = {"to": to_key, "from": from_key, "same_kind": True}
        comp |= compare(view_budget, Lines(from_key, f_view), Lines(to_key, t_view), ctx, GOV)
        where = {ln[0]: i for i, ln in enumerate(comp["lines"])}
        for m in merges:
            m["line"] = where.get(m.pop("a"))
        comp["merges"] = merges
        comparisons[cid] = comp

    for b in live:
        docs(b["doc"])
    used = {b["doc"] for parts in fig_book.values() for b in parts}
    actuals = build_actuals(processed, docs, known, fig_book)
    reserve = build_fund_balance(processed, docs, known)
    # Whether the newest year is a proposal comes from its adopting document, not from the book's title: the
    # resolution on record says "Proposed" until the adopted one replaces it (scripts/build_county.py, entries).
    if proposed:
        e = next((x for x in (reserve or {}).get("entries", [])
                  if x["year"] == proposed["year"] and x["measure"] == MEASURE), None)
        if e is not None:
            proposed["proposal"] = bool(e.get("proposed"))
    context = build_context(docs)
    # An address that moves leaves its old one behind in a stub page (scripts/build_pages.py); the org says which.
    redirects = org.pop("redirects", None)
    budget = {
        "entity": GOV["route"],
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "newest_year": max(newest, proposed["year"]) if proposed else newest,   # the site opens on the newest year it has
        "measures": [MEASURE] + ([ACTUAL] if actuals else []),
        "rule": {MEASURE: {"book": "newest book that prints the year", "columns": [MEASURE]},
                 **({ACTUAL: {"source": "County ACFR, budget-vs-actual schedules (budgetary basis)", "years": actuals["years"],
                              "block": "actuals"}} if actuals else {})},
        "books": [{"doc": b["doc"], "year": b["year"], "years": b["years"], "csv": b["csv"], "used": b["doc"] in used,
                   "figures": [fy for fy in sorted(fig_book) if uses(fig_book, fy, b)]} for b in live],
        "docs": docs.items,
        "funds": funds.items,
        "departments": depts.items,
        "bureaus": bureaus.items,
        "categories": cats.items,
        # [account_code, account_name, fund, department, bureau, category]
        "accounts": [list(a) for a in accounts.items],
        # Revenue accounts that are not income: {account index: draw | transfer | charge | borrowing} (mapping/income_rules.csv).
        "not_income": income_rules.not_income(accounts.items, funds.items, cats.items, REVENUE, GOV),
        # Income sources (mapping/income_sources.csv); the County has no rows, so the panel uses the printed groups.
        "income_sources": income_sources.income_sources(accounts.items, funds.items, cats.items, GOV, REVENUE),
        "series": dict(sorted(series.items())),
        "printed": printed,
        "known_issues": known,
        # Hand-kept notes about one pair of figures, by page and target (notes/change_notes.csv).
        "change_notes": change_notes(docs.items, GOV),
        # The audit's note on long-term liabilities (mapping/audited_debt.csv; scripts/build_debt.py); null when none.
        "audited_debt": build_audited_debt(GOV, docs),
        # The resident population by year and kind (mapping/population.csv; scripts/build_population.py); null when none.
        "population": build_population(GOV, docs),
        # The pension plans from the audit (mapping/pensions.csv; scripts/build_pensions.py); null when none.
        "pensions": build_pensions(GOV, docs),
        "missing_bureaus": {},
        "reserve": reserve,
        "proposed": proposed,
        "granularity": granularity,
        "context": context,
        "conflict_count": len(conflicts),
        "org": org,
        **({"redirects": redirects} if redirects else {}),
        "actuals": actuals,
        "actuals_note": ACTUALS_NOTE if actuals else [],
        **({"audited": build_audited(processed, docs, known)} if GOV["features"].get("audited") != "off" else {}),
    }
    changes = {
        "year": newest,
        "default": next(iter(comparisons), None),
        "note": "Indexes: account -> budget.json accounts; d -> budget.json docs; unit -> budget.json org.units "
                "(County departments); dept -> org.departments (groups by department letter); cat -> categories; "
                "by_group key -> bureaus (printed revenue category). merges: lines compared as the combined total of "
                "accounts the County merged (account_changes), with each component [account, v, d, p] per year.",
        "account_changes": merge_rules,
        "comparisons": comparisons,
        "shifts": [],
        "policy": [],
    }
    out.mkdir(parents=True, exist_ok=True)
    # Staff counts (scripts/build_staff_counts.py; mapping/staff_counts.csv): its own file, read only by the site's
    # staff-counts section, and written before budget.json so each figure's document index points into its `docs`. A
    # government that keeps no such CSV writes nothing here and its pages stay as they were.
    build_staff_counts.write(GOV, out, docs)
    write_json(out / "budget.json", budget)
    write_json(out / "conflicts.json", conflicts)
    write_json(out / "changes.json", changes)
    gaap = build_gaap_fund_balance(processed)
    if gaap:
        write_json(out / "fund_balance_gaap.json", gaap)
    # Staff roles (scripts/build_roles.py; mapping/state_staff.yaml): its own file, read only by the roles page. A
    # government with no role tables writes nothing here and its pages stay as they were.
    build_roles.write(processed, GOV, out)
    return budget


def report(budget: dict, out: Path) -> None:
    print("County books: " + ", ".join(f"{b['doc']} (prints {', '.join(map(str, b['years']))}; used for "
                                       f"{', '.join(map(str, b['figures'])) or 'nothing'})" for b in budget["books"]))
    for key, s in budget["series"].items():
        d = s["doc"]
        src = ", ".join(sorted({budget["docs"][x] for x in (d if isinstance(d, list) else [d])})) if d else "Revenue and Expense Summary reports"
        print(f"  {key:12s} {len(s['a']):4d} lines  total {sum(s['v']):>14,}  from {src}")
    if budget["org"]["unlisted"]:
        print(f"  departments not in org_units.csv: {', '.join(budget['org']['unlisted'])}")
    a = budget.get("actuals")
    if a:
        for y in a["years"]:
            figs = [f for f in a["figures"] if f["year"] == y]
            gf = {f["line"]: f["v"] for f in figs if f["fund"] == PRIMARY and f["level"] == "fund_total"}
            print(f"  {y}|actual  {len(figs):4d} figures  {PRIMARY} revenue {gf.get('Total revenues', 0):>14,}  "
                  f"expenditure {gf.get('Total expenditures', 0):>14,}  from {budget['docs'][figs[0]['doc']] if figs else '-'}")
    r = budget.get("reserve")
    if r:
        for e in r["entries"]:
            end = next(l for l in e["lines"] if l["t"] == "ending")
            print(f"  {e['year']}|{e['measure']:6s} {r['name']}: year-end {end['v']:>12,}  from {budget['docs'][e['doc']]}")
    if budget.get("context"):
        print(f"  context: {len(budget['context']['facts'])} facts from governments/lancaster-county/notes/context_facts.csv")
    print(f"Conflicts: {budget['conflict_count']} ({out / 'conflicts.json'})")
    for name in ("budget.json", "conflicts.json", "changes.json", "fund_balance_gaap.json"):
        if (out / name).exists():
            print(f"  {name}: {(out / name).stat().st_size:,} bytes")
