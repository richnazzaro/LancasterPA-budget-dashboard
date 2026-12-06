#!/usr/bin/env python3
"""Check a school district's site JSON (`pde2028` books) against the canonical CSVs, recomputing every figure.

Run through `python scripts/check_dataset.py --gov <id>` (FAMILY_CHECKS selects this module for a government whose
budget books are `layout_family: pde2028`). It reads data/processed/<id>/budget_long_*.csv, validation_*.csv and
fund_balance_*.csv, the book YAMLs and mapping/units.csv, mapping/income_rules.csv and notes/known_issues.csv
directly; it does not import the build (build_school.py).

1. Figure rule: one series per fiscal year a form prints, measure "budget", from the newest book that prints the
   year, the book's year taken from its book YAML `book_year` (never the file name); the newest year; the book list.
2. Lines: every shown line equals its CSV row (fund, account, name, department, bureau, category, side, amount, page)
   and every non-zero CSV row of the chosen book and year is shown; totals per side are printed.
3. Org: every shown account code maps to a unit; each printed function (and revenue group) is under the department
   mapping/units.csv gives it, else its own; unit totals add up to department totals and those to the series total.
4. Printed totals: every total the designated book's validation CSV prints (function, group, revenue group and grand
   totals, detail and summary pages) is in budget.json with its value, page and document, and nothing else; our sum
   and line count re-added from the CSV; a flag exactly where the gap is over rounding ($5 for a section, max($5,
   $0.50 per line) for a roll-up); every printed total within that allowance of the lines, unless known_issues.csv
   explains it.
5. Fund balance (budget.json `reserve`): each form's beginning, revenues, expenditures (negative) and ending equal
   its fund_balance CSV with page and date; the calculated surplus; ending = beginning + revenues - expenditures
   within $5; revenues and expenditures within $5 of the printed revenue and expenditure totals; each entry's
   beginning is its own form's figure (never another form's ending); every same-date pair of one form's ending and
   the next form's beginning is listed side by side with both printed figures and their difference.
6. Changes: the newest year against the year before, recomputed from the CSV: the set of changed lines with both
   values and pages, and the expense and income totals of every scope (income without draws and transfers, and in
   All funds without charges).
7. Conflicts: every line where another book prints a different figure for a shown year, and nothing else.
8. Income rules (income_rules.check): budget.json `not_income` equals the rules, and every revenue line that looks
   like a draw, transfer or charge has a rule (a look-alike line with no rule fails).
Every failure counts toward the final "N series mismatches"; the exit status is non-zero on any failure.
Standard library only (plus PyYAML through govconfig).
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import govconfig
import income_rules

FAMILY = "pde2028"
MEASURE = "budget"
TOLERANCE = 5            # $ per printed cell
PER_LINE = 0.5           # $ per line summed for a roll-up
PRINTED = {   # validation level -> (site level, side); the checks that print a total
    "function_total": ("section", "expense"), "function_summary": ("section", "expense"),
    "group_total": ("rollup", "expense"), "group_summary": ("rollup", "expense"),
    "revenue_group": ("section", "revenue"), "revenue_summary": ("section", "revenue"),
    "revenue_total": ("rollup", "revenue"), "spending_total": ("rollup", "expense"),
}


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def amt(text) -> float:
    text = (text or "").strip()
    return float(text) if text else 0.0


def num(v: float):
    return int(v) if float(v).is_integer() else v


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def check_estimate_conflicts(gov, conflicts, live) -> int:
    """conflicts.json `kind: estimate`: two forms that estimate one 30 June differently — the fund balance each form's
    Fund Balance Summary puts at that date, and total indebtedness each form's Schedule of Indebtedness prints. Both
    are recomputed from the CSVs (fund_balance_*.csv, mapping/debt.csv), so a pair must be listed with both figures and
    both pages, and every such pair must be listed. The site shows both and names the difference; this is the log."""
    print("\nTwo forms, one date (conflicts.json `estimate`):")
    stems = {}
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        for r in read(path):
            stems.setdefault(r["source_doc"], path.name[len("budget_long_"):-len(".csv")])
    want = set()
    at_date = defaultdict(list)
    for year, doc in sorted(live.items()):
        path = gov.processed / f"fund_balance_{stems[doc]}.csv"
        if not path.exists():
            continue
        one = {r["line_type"]: r for r in read(path)}
        for t, lt in (("ending", "ending_balance"), ("beginning", "beginning_balance")):
            r = one.get(lt)
            if r and r["as_of_date"]:
                at_date[r["as_of_date"]].append((t, doc, num(amt(r["amount"])), int(r["source_page"])))
    for as_of, rows in at_date.items():
        for e in (x for x in rows if x[0] == "ending"):
            for b in (x for x in rows if x[0] == "beginning"):
                if e[1] != b[1] and e[2] != b[2]:
                    want.add(("balance", as_of, e[1], e[2], e[3], b[1], b[2], b[3]))
    year_of = {doc: year for year, doc in live.items()}
    by_date = defaultdict(list)
    dpath = gov.mapping / "debt.csv"
    for r in (read(dpath) if dpath.exists() else []):
        if r["kind"] == "total_indebtedness":
            by_date[r["as_of"]].append((year_of.get(r["source_doc"], 0), r["source_doc"],
                                        num(amt(r["amount"])), int(r["source_page"])))
    for as_of, rows in by_date.items():
        if len({v for _y, _d, v, _p in rows}) < 2:
            continue
        rows.sort()
        a, b = rows[0], rows[-1]
        want.add(("total_indebtedness", as_of, a[1], a[2], a[3], b[1], b[2], b[3]))
    got = {(c["subject"], c["as_of"], c["older"]["doc"], c["older"]["v"], c["older"]["page"],
            c["newer"]["doc"], c["newer"]["v"], c["newer"]["page"])
           for c in conflicts if c["kind"] == "estimate"}
    for x in sorted(want - got):
        print(f"FAIL {x[0]} at {x[1]}: two forms print different figures; not in conflicts.json")
    for x in sorted(got - want):
        print(f"FAIL {x[0]} at {x[1]}: in conflicts.json but the CSVs do not pair these forms")
    ok = got == want
    print(f"{mark(ok)} {len(got)} dates two forms estimate differently (expected {len(want)}): "
          f"{', '.join(sorted({x[0] for x in got})) or 'none'}")
    return 0 if ok else 1


def main(extra_failures: int = 0, gov=None, data: Path | None = None) -> int:
    """extra_failures: problems check_dataset.py already found (the government's address pages). data: the folder
    with the JSON to check (default: the government's web/<data_path>)."""
    gov = govconfig.resolve_government(gov) if gov is not None else govconfig.government_for_family(None, FAMILY)
    web = Path(data) if data else gov.web_data
    budget = json.loads((web / "budget.json").read_text())
    changes = json.loads((web / "changes.json").read_text())
    conflicts = json.loads((web / "conflicts.json").read_text())
    acc, funds, cats, depts, bureaus, docs = (budget[k] for k in ("accounts", "funds", "categories", "departments",
                                                                  "bureaus", "docs"))
    failures = extra_failures
    print(f"Checking {govconfig.rel(web)} against {govconfig.rel(gov.processed)}")

    # ---- 1. books and the figure rule -----------------------------------------------------------------------
    rows_by_doc = defaultdict(list)
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        for r in read(path):
            if r["doc_type"] == MEASURE:
                rows_by_doc[r["source_doc"]].append(r)
    year_of = {}
    for d in rows_by_doc:
        cfg = govconfig.book_config(gov.id, d) or {}
        year_of[d] = cfg.get("book_year")
        if cfg.get("layout_family") != FAMILY or year_of[d] is None:
            failures += 1
            print(f"FAIL {d}: no {FAMILY} book YAML with a book_year")
    editions = defaultdict(list)
    for d, y in year_of.items():
        editions[y].append(d)
    live = {y: sorted(ds)[-1] for y, ds in editions.items() if y is not None}
    prints = defaultdict(set)
    for d in live.values():
        for r in rows_by_doc[d]:
            prints[int(r["fiscal_year"])].add(d)
    want_book = {fy: max(ds, key=lambda d: year_of[d]) for fy, ds in prints.items()}
    newest = max(want_book)
    print("\nFigure rule (one Budget figure per year, from the newest form that prints it; year from book_year):")
    want_keys = {f"{fy}|{MEASURE}" for fy in want_book}
    for k in sorted(want_keys | set(budget["series"])):
        s, fy = budget["series"].get(k), int(k.split("|")[0])
        ok = (s is not None and k in want_keys and docs[s["doc"]] == want_book[fy] and s["measure"] == MEASURE
              and s["column"] == MEASURE and s["year"] == fy and s.get("book_year") == year_of[want_book[fy]])
        failures += not ok
        print(f"{mark(ok)} {k:12s} from {docs[s['doc']] if s else '-'} (expected {want_book.get(fy, 'no series')}, "
              f"book_year {year_of.get(want_book.get(fy))})")
    ok = budget["newest_year"] == newest and budget["measures"] == [MEASURE]
    failures += not ok
    print(f"{mark(ok)} newest year {budget['newest_year']} (expected {newest}); measures {budget['measures']}")
    want_books = sorted((y, d) for y, d in live.items())
    got_books = sorted((b["year"], b["doc"]) for b in budget["books"])
    ok = want_books == got_books
    failures += not ok
    print(f"{mark(ok)} books: {', '.join(f'{d} = {y}' for y, d in got_books)}")

    def csv_rows(fy: int) -> list[dict]:
        return [r for r in rows_by_doc[want_book[fy]] if int(r["fiscal_year"]) == fy]

    rev_of = lambda r: r["side"] == "income"
    kind_of = lambda r: "revenue" if rev_of(r) else "expense"
    group_of = lambda r: r["category"] if rev_of(r) else r["department"]

    # ---- 3 (first half). the department each printed function or group belongs to ---------------------------
    units_path = gov.mapping / "units.csv"
    unit_rows = {r["unit"].strip(): r for r in (read(units_path) if units_path.exists() else []) if r["unit"].strip()}
    dept_of = lambda g: unit_rows[g]["department"].strip() if g in unit_rows else g

    # ---- 2. lines ------------------------------------------------------------------------------------------
    print("\nShown lines vs CSV rows (fund, account, name, department, bureau, category, side, amount, page):")
    shown_tot = defaultdict(float)
    for key, s in sorted(budget["series"].items()):
        fy = s["year"]
        if fy not in want_book:
            continue
        got = Counter()
        for a, v, p in zip(s["a"], s["v"], s["p"]):
            code, name, f, d, b, c = acc[a]
            kd = "revenue" if cats[c] == "Revenue" else "expense"
            got[(funds[f], code, name, depts[d], bureaus[b], cats[c], kd, v, p)] += 1
            shown_tot[(key, kd)] += v
        want = Counter()
        csv_tot = defaultdict(float)
        for r in csv_rows(fy):
            v = amt(r["amount"])
            csv_tot[kind_of(r)] += v
            if v:
                want[(r["fund"], r["account_code"], r["account_name"], dept_of(group_of(r)), group_of(r),
                      "Revenue" if rev_of(r) else r["category"], kind_of(r), num(v), int(r["source_page"]))] += 1
        extra, missing = got - want, want - got
        for x in list(extra)[:5]:
            print(f"FAIL {key} shown but not in CSV: {x}")
        for x in list(missing)[:5]:
            print(f"FAIL {key} in CSV but not shown: {x}")
        failures += sum(extra.values()) + sum(missing.values())
        print(f"{mark(not extra and not missing)} {key}: {sum(got.values())} lines shown, {sum(want.values())} non-zero CSV rows")
        for kd in ("revenue", "expense"):
            ok = abs(shown_tot[(key, kd)] - csv_tot[kd]) < 0.5
            failures += not ok
            print(f"{mark(ok)} {key:12s} {kd:8s} shown {shown_tot[(key, kd)]:>14,.0f}  csv {csv_tot[kd]:>14,.0f}")

    # ---- 3. org --------------------------------------------------------------------------------------------
    print(f"\nDepartments and units ({govconfig.rel(units_path)}; a function or group it does not list is its own department):")
    org, bad = budget["org"], 0
    for key, s in budget["series"].items():
        by_unit, by_dept = defaultdict(float), defaultdict(float)
        for a, v in zip(s["a"], s["v"]):
            prefix = acc[a][0].split("-")[0]
            ui = org["codes"].get(prefix)
            if ui is None:
                bad += 1
                print(f"FAIL {key} {acc[a][0]}: not mapped to a unit")
                continue
            u = org["units"][ui]
            g = bureaus[acc[a][4]]
            dname = org["departments"][u["dept"]]["name"]
            if u["name"] != g or dname != dept_of(g) or depts[acc[a][3]] != dname:
                bad += 1
                print(f"FAIL {key} {acc[a][0]}: shown under {dname} / {u['name']}, expected {dept_of(g)} / {g}")
            kd = "revenue" if cats[acc[a][5]] == "Revenue" else "expense"
            by_unit[(ui, kd)] += v
            by_dept[(u["dept"], kd)] += v
        for (di, kd), dv in by_dept.items():
            us = sum(v for (ui, k), v in by_unit.items() if k == kd and org["units"][ui]["dept"] == di)
            if abs(us - dv) >= 0.5:
                bad += 1
                print(f"FAIL {key} {org['departments'][di]['name']} {kd}: units {us:,.0f} != department {dv:,.0f}")
        for kd in ("revenue", "expense"):
            ds = sum(v for (di, k), v in by_dept.items() if k == kd)
            if abs(ds - shown_tot[(key, kd)]) >= 0.5:
                bad += 1
                print(f"FAIL {key} {kd}: departments {ds:,.0f} != series {shown_tot[(key, kd)]:,.0f}")
    unmapped = sorted({u["name"] for u in org["units"]} - set(unit_rows))
    # A department is income-only when every line shown under it is revenue (org.departments[].income).
    side = defaultdict(set)
    for fy in want_book:
        for r in csv_rows(fy):
            if amt(r["amount"]):
                side[dept_of(group_of(r))].add(rev_of(r))
    for d in org["departments"]:
        want_income = side.get(d["name"]) == {True}
        if bool(d.get("income")) != want_income:
            bad += 1
            print(f"FAIL department {d['name']}: income flag {d.get('income')}, expected {want_income} "
                  f"({'only revenue lines' if want_income else 'it has spending lines'})")
    if sorted(org.get("unmapped", [])) != unmapped:
        bad += 1
        print(f"FAIL unmapped list {sorted(org.get('unmapped', []))} != {unmapped}")
    print(f"{mark(not bad)} {len(org['codes'])} account codes in {len(org['units'])} units and {len(org['departments'])} "
          f"departments ({len(unmapped)} not in units.csv); unit and department totals add up in every series; income flags match the lines")
    failures += bad

    # ---- 4. printed totals ---------------------------------------------------------------------------------
    failures += check_printed(gov, budget, want_book, csv_rows, rev_of, kind_of)

    # ---- 5. fund balance -----------------------------------------------------------------------------------
    failures += check_reserve(gov, budget, live, want_book)
    failures += check_debt(budget, docs)
    failures += check_audited_debt(budget, docs)
    failures += check_actuals(budget, docs)

    # ---- 6. changes ----------------------------------------------------------------------------------------
    failures += check_changes(gov, budget, changes, want_book, csv_rows, newest, kind_of)

    # ---- 7. conflicts --------------------------------------------------------------------------------------
    print("\nConflicts (a shown line another form prints differently):")
    want_c = set()
    for fy, d in want_book.items():
        for other in live.values():
            if other == d or fy not in {int(r["fiscal_year"]) for r in rows_by_doc[other]}:
                continue
            mine, theirs = Counter(), Counter()
            for src, cnt in ((d, mine), (other, theirs)):
                for r in rows_by_doc[src]:
                    if int(r["fiscal_year"]) == fy:
                        cnt[(r["account_code"], cnt_key(cnt, r["account_code"]))] = amt(r["amount"])
            for k in set(mine) | set(theirs):
                if mine.get(k, 0) != theirs.get(k, 0):
                    want_c.add((fy, k[0], d, other, num(mine.get(k, 0)), num(theirs.get(k, 0))))
    got_c = {(c["fiscal_year"], c["account_code"], c["used_doc"], c["other_doc"], c["used"], c["other"])
             for c in conflicts if c["kind"] == "value"}
    dup = [c for c in conflicts if c["kind"] == "duplicate_book"]
    want_dup = sum(len(ds) > 1 for ds in editions.values())
    failures += check_estimate_conflicts(gov, conflicts, live)
    ok = got_c == want_c and len(dup) == want_dup and budget["conflict_count"] == len(conflicts)
    failures += not ok
    print(f"{mark(ok)} {len(got_c)} value conflicts (expected {len(want_c)}), {len(dup)} duplicate books (expected {want_dup}), "
          f"{budget['conflict_count']} entries in all")

    # ---- 8. income rules -----------------------------------------------------------------------------------
    failures += income_rules.check(budget, gov=gov)

    # Hand-kept change notes (notes/change_notes.csv): the same check the City and County run, so every
    # government prints it — a family check returns before check_dataset's shared tail.
    from check_dataset import check_change_notes
    failures += check_change_notes(budget)

    print(f"\n{failures} series mismatches")
    return 1 if failures else 0


def cnt_key(cnt: Counter, code: str) -> int:
    """The nth occurrence of an account code in one book's year (a form can print a code twice)."""
    return sum(1 for (c, _n) in cnt if c == code)


def check_printed(gov, budget, want_book, csv_rows, rev_of, kind_of) -> int:
    print("\nPrinted totals (every total the form prints, as printed, with our sum of its lines):")
    docs = budget["docs"]
    known_path = gov.notes / "known_issues.csv"
    known = read(known_path) if known_path.exists() else []
    stems = {}
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        for r in read(path):
            stems.setdefault(r["source_doc"], path.name[len("budget_long_"):-len(".csv")])
    want = {}
    for fy, doc in want_book.items():
        vpath = gov.processed / f"validation_{stems[doc]}.csv"
        if not vpath.exists():
            continue
        for r in read(vpath):
            if r["level"] in PRINTED and r["printed"].strip():
                want[(doc, int(r["source_page"]), r["label"])] = (fy, r)
    bad, seen, flagged = 0, set(), 0
    for p in budget["printed"]:
        doc = docs[p["doc"]]
        k = (doc, p["page"], p["label"])
        if k not in want or k in seen:
            bad += 1
            print(f"FAIL {doc} p{p['page']} {p['label']!r}: {'listed twice' if k in seen else 'not a printed total in the validation CSV'}")
            continue
        seen.add(k)
        fy, r = want[k]
        key = f"{fy}|{MEASURE}"
        level, kind = PRINTED[r["level"]]
        m = re.match(r"^(?:revenue|function|group) (.+?): ", r["label"])
        subject = m.group(1) if m else None
        if r["level"].startswith("function"):
            member = lambda x: not rev_of(x) and x["department"] == subject
            covers = {"function": subject}
        elif r["level"].startswith("group"):
            lead = subject.split()[0].rstrip("0")
            member = lambda x: not rev_of(x) and x["account_code"].split("-")[0].startswith(lead)
            covers = {"prefix": lead}
        elif r["level"] in ("revenue_group", "revenue_summary"):
            member = lambda x: rev_of(x) and x["category"] == subject
            covers = {"category": subject}
        else:
            member = lambda x: kind_of(x) == kind
            covers = None
        vals = [amt(x["amount"]) for x in csv_rows(fy) if member(x)]
        total, n = sum(vals), sum(1 for v in vals if v)
        printed = amt(r["printed"])
        allowance = TOLERANCE if level == "section" else max(TOLERANCE, PER_LINE * n)
        over = abs(printed - total) > allowance
        ki = [i for i, q in enumerate(known) if q["source_doc"] == doc and str(q["source_page"]).strip() == str(p["page"])
              and q["label"].strip() == p["label"]]
        ok = (p["level"] == level and p["kind"] == kind and list(p["values"]) == [key] and p["values"][key] == num(printed)
              and abs(p["sum"][key] - total) < 0.5 and p["n"][key] == n and bool(p.get("flags")) == over
              and (not over or p["flags"][key]["gap"] == round(printed - total, 2))
              and p.get("issue") == (ki[0] if ki else None) and p["passed"] == (r["passed"] == "True")
              and (subject is None or p.get("name") == subject) and p.get("covers") == covers
              and not {"function", "group", "category"} & set(p))
        if over and not ki:
            ok = False
            print(f"FAIL {doc} p{p['page']} {p['label']}: printed {printed:,.0f} vs lines {total:,.0f} "
                  f"(over ${allowance:g}) and not in {govconfig.rel(known_path)}")
        flagged += over
        bad += not ok
        if not ok:
            print(f"FAIL {key} p{p['page']} {p['label']}: budget.json {p['values']} sum {p['sum']} n {p['n']} flags "
                  f"{p.get('flags')}; CSV printed {printed:,.0f} sum {total:,.0f} n {n}")
    missing = set(want) - seen
    for k in sorted(missing)[:5]:
        print(f"FAIL printed total not in budget.json: {k}")
    bad += len(missing)
    print(f"{mark(not bad)} {len(seen)} printed totals of {len(want)} re-read with page and document, sums re-added; "
          f"{flagged} over rounding")
    return bad


def check_reserve(gov, budget, live, want_book) -> int:
    print(f"\nFund balance ({gov['display']['reserve_name']}; the form's Fund Balance Summary):")
    res, bad = budget.get("reserve"), 0
    docs = budget["docs"]
    start = gov["fiscal_year"]["start_month"]
    fy_of = lambda day: (lambda d: d.year if start == 1 or d.month < start else d.year + 1)(date.fromisoformat(day))
    stems = {}
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        for r in read(path):
            stems.setdefault(r["source_doc"], path.name[len("budget_long_"):-len(".csv")])
    expected = []
    for y, doc in sorted(live.items()):
        path = gov.processed / f"fund_balance_{stems[doc]}.csv"
        if path.exists():
            expected.append((doc, read(path)))
    if not expected:
        ok = res is None
        print(f"{mark(ok)} no fund balance files, no reserve block")
        return not ok
    if not res or res["name"] != gov["display"]["reserve_name"]:
        print("FAIL reserve block missing or misnamed")
        return 1
    entries = {docs[e["doc"]]: e for e in res["entries"]}
    if set(entries) != {d for d, _ in expected}:
        bad += 1
        print(f"FAIL reserve entries for {sorted(entries)}, expected {sorted(d for d, _ in expected)}")
    vtot = {}
    for fy, doc in want_book.items():
        vpath = gov.processed / f"validation_{stems[doc]}.csv"
        for r in (read(vpath) if vpath.exists() else []):
            if r["level"] in ("revenue_total", "spending_total"):
                vtot.setdefault((doc, r["level"]), []).append(amt(r["printed"]))
    for doc, rows in expected:
        e = entries.get(doc)
        if not e:
            continue
        one = {r["line_type"]: r for r in rows}
        got = {ln["t"]: ln for ln in e["lines"]}
        ebad = 0
        for t, lt, sign in (("beginning", "beginning_balance", 1), ("revenues", "revenues", 1),
                            ("expenditures", "expenditures", -1), ("ending", "ending_balance", 1)):
            r, ln = one.get(lt), got.get(t)
            if r is None and ln is None:
                continue
            want_ln = r and {"v": sign * amt(r["amount"]), "p": int(r["source_page"]), "l": r["label"],
                             "as_of": r["as_of_date"] or None}
            if not r or not ln or ln["v"] != want_ln["v"] or ln["p"] != want_ln["p"] or ln["l"] != want_ln["l"] \
                    or ln.get("as_of") != want_ln["as_of"] or (ln.get("as_of") and ln["fy"] != fy_of(ln["as_of"])):
                ebad += 1
                print(f"FAIL {doc} {t}: budget.json {ln} vs CSV {want_ln}")
        b, rv, ex, en = (amt(one[k]["amount"]) if k in one else None
                         for k in ("beginning_balance", "revenues", "expenditures", "ending_balance"))
        sur = got.get("surplus")
        if rv is not None and ex is not None and (not sur or not sur.get("calc") or sur["v"] != rv - ex):
            ebad += 1
            print(f"FAIL {doc} surplus: {sur} (expected {rv - ex:,.0f}, calculated)")
        if None not in (b, rv, ex, en):
            ok = abs(b + rv - ex - en) <= TOLERANCE
            ebad += not ok
            print(f"{mark(ok)} {doc}: beginning {b:,.0f} + revenues {rv:,.0f} - expenditures {ex:,.0f} = {b + rv - ex:,.0f}; "
                  f"printed ending {en:,.0f}")
        for lt, lvl, v in (("revenues", "revenue_total", rv), ("expenditures", "spending_total", ex)):
            for pv in vtot.get((doc, lvl), []):
                if v is not None and abs(v - pv) > TOLERANCE:
                    ebad += 1
                    print(f"FAIL {doc} {lt} {v:,.0f} differs from the printed total {pv:,.0f}")
        parts = sorted((p["l"], p["v"], p["p"]) for p in e.get("parts", []))
        want_parts = sorted((r["label"], int(amt(r["amount"])), int(r["source_page"])) for r in rows
                            if r["line_type"] in ("beginning_component", "ending_component", "ending_total"))
        if parts != want_parts:
            ebad += 1
            print(f"FAIL {doc} parts {parts} != {want_parts}")
        bad += ebad
        if not ebad:
            print(f"ok   {doc}: {len(e['lines'])} lines and {len(parts)} printed components equal the CSV, with pages and dates")
    # Same-date pairs: one form's ending and the next form's beginning, side by side, never chained.
    pairs = []
    for da, ea in entries.items():
        end = next((ln for ln in ea["lines"] if ln["t"] == "ending"), None)
        for db, eb in entries.items():
            beg = next((ln for ln in eb["lines"] if ln["t"] == "beginning"), None)
            if da != db and end and beg and end.get("as_of") == beg.get("as_of"):
                pairs.append((end["as_of"], ea["year"], end["v"], eb["year"], beg["v"]))
    got_pairs = sorted((x["as_of"], x["ending"]["year"], x["ending"]["v"], x["beginning"]["year"], x["beginning"]["v"])
                       for x in res.get("same_date", []))
    diffs_ok = all(x["difference"] == x["beginning"]["v"] - x["ending"]["v"] and x.get("calc") for x in res.get("same_date", []))
    ok = sorted(pairs) == got_pairs and diffs_ok
    fy_ok = all(x.get("fy") == fy_of(x["as_of"]) for x in res.get("same_date", []))
    for x in res.get("same_date", []):
        if x.get("fy") != fy_of(x["as_of"]):
            print(f"FAIL same-date pair {x['as_of']}: fiscal year {x.get('fy')}, expected {fy_of(x['as_of'])}")
    ok = ok and fy_ok
    bad += not ok
    for p in sorted(pairs):
        print(f"{mark(ok)} {p[0]}: {p[1]} form ending {p[2]:,} and {p[3]} form beginning {p[4]:,} shown side by side "
              f"(difference {p[4] - p[2]:+,}, two estimates, not chained)")
    if not pairs:
        print(f"{mark(ok)} no two forms print a balance for the same date")
    return bad


def check_actuals(budget, docs) -> int:
    """mapping/actuals.csv (budget.json `actuals`): each column's revenues, spending and financing add to its net change,
    and the net change to the ending fund balance, for the final budget and the actual."""
    A = budget.get("actuals") or {}
    print("\nBudget vs actual (mapping/actuals.csv):")
    if not A.get("rows"):
        print("   no rows: the government keeps no actuals.csv")
        return 0
    bad = 0
    groups = defaultdict(lambda: defaultdict(dict))
    for r in A["rows"]:
        groups[(r["year"], r["fund"])][r["column"]][r["line"]] = r
    for (year, fund), cols in sorted(groups.items()):
        for col, L in sorted(cols.items()):
            v = L.get
            # The statement prints one Beginning of year for both columns; a column without its own row uses it.
            beg = L.get("beginning_balance") or cols.get("budget", {}).get("beginning_balance")
            net = (v("revenues")["v"] - v("expenditures")["v"] + v("transfers_in")["v"] + v("transfers_out")["v"]
                   + v("debt_issued")["v"])
            ok = abs(net - v("net_change")["v"]) <= 0.5
            bad += not ok
            print(f"{mark(ok)} {year} {fund} {col}: revenues - spending + financing = {net:,}, printed net change "
                  f"{v('net_change')['v']:,}")
            end = (beg["v"] + v("net_change")["v"]) if beg else None
            if end is None:
                bad += 1
                print(f"FAIL {year} {fund} {col}: no printed Beginning of year")
                continue
            ok2 = abs(end - v("ending_balance")["v"]) <= 0.5
            bad += not ok2
            print(f"{mark(ok2)} {year} {fund} {col}: beginning + net change = {end:,}, printed ending "
                  f"{v('ending_balance')['v']:,}")
        b, a = cols.get("budget", {}), cols.get("actual", {})
        if b.get("ending_balance") and a.get("ending_balance"):
            d = a["ending_balance"]["v"] - b["ending_balance"]["v"]
            print(f"     {year}: budgeted ending {b['ending_balance']['v']:,} against actual "
                  f"{a['ending_balance']['v']:,} ({d:+,})")
    return bad


def check_debt(budget, docs) -> int:
    """mapping/debt.csv (budget.json `debt`): each fund's printed lines add to its printed total, and long-term plus
    short-term payables add to the printed total indebtedness, for every document and date."""
    D = budget.get("debt") or {}
    print("\nSchedule of Indebtedness (mapping/debt.csv):")
    if not D.get("rows"):
        print("   no rows: the government keeps no debt.csv")
        return 0
    bad = 0
    groups = defaultdict(list)
    for r in D["rows"]:
        groups[(r["doc"], r["as_of"])].append(r)
    for (doc, as_of), rows in sorted(groups.items()):
        lines = [r for r in rows if r["kind"] == "line"]
        find = lambda k: next((r for r in rows if r["kind"] == k), None)
        lt, st, tot = find("long_term_total"), find("short_term"), find("total_indebtedness")
        want = sum(r["v"] for r in lines)
        ok = lt is not None and abs(lt["v"] - want) <= 0.5
        bad += not ok
        if lt:
            print(f"{mark(ok)} {as_of} {docs[doc]}: lines add to {want:,}, printed long-term {lt['v']:,}")
        else:
            print(f"FAIL {as_of} {docs[doc]}: no printed long-term total")
        if lt and st and tot:
            ok2 = abs(tot["v"] - (lt["v"] + st["v"])) <= 0.5
            bad += not ok2
            print(f"{mark(ok2)} {as_of}: long-term {lt['v']:,} + short-term {st['v']:,} = "
                  f"{lt['v'] + st['v']:,}, printed TOTAL INDEBTEDNESS {tot['v']:,}")
        else:
            bad += 1
            print(f"FAIL {as_of}: a printed short-term or TOTAL INDEBTEDNESS row is missing")
    return bad


def check_audited_debt(budget, docs) -> int:
    """mapping/audited_debt.csv (budget.json `audited_debt`): each printed line's beginning + additions - reductions =
    its printed ending, and the printed lines add to the note's printed total, for every date."""
    A = budget.get("audited_debt") or {}
    print("\nAudited long-term debt note (mapping/audited_debt.csv):")
    if not A.get("rows"):
        print("   no rows: the government keeps no audited_debt.csv")
        return 0
    bad = 0
    groups = defaultdict(lambda: defaultdict(dict))
    for r in A["rows"]:
        groups[(r["as_of"], r["fund"])][r["line"]][r["column"]] = r
    for (as_of, fund), lines in sorted(groups.items()):
        total_key = next((k for k, L in lines.items() if next(iter(L.values()))["kind"] == "total"), None)
        total = lines.get(total_key) if total_key else None
        for key, L in sorted(lines.items()):
            if not all(c in L for c in ("beginning", "additions", "reductions", "ending")):
                bad += 1
                print(f"FAIL {as_of} {fund} {key}: a printed column is missing")
                continue
            want = L["beginning"]["v"] + L["additions"]["v"] - L["reductions"]["v"]
            ok = abs(L["ending"]["v"] - want) <= 0.5
            bad += not ok
            print(f"{mark(ok)} {as_of} {fund} {key}: beginning {L['beginning']['v']:,} + additions "
                  f"{L['additions']['v']:,} - reductions {L['reductions']['v']:,} = {want:,}, printed ending "
                  f"{L['ending']['v']:,}")
        if total is None:
            bad += 1
            print(f"FAIL {as_of} {fund}: no printed total row")
            continue
        for c in ("beginning", "additions", "reductions", "ending"):
            want = sum(L[c]["v"] for k, L in lines.items() if k != total_key and c in L)
            ok = abs(total[c]["v"] - want) <= 0.5
            bad += not ok
            print(f"{mark(ok)} {as_of} {fund} {c}: lines add to {want:,}, printed total {total[c]['v']:,}")
        print(f"     {as_of} {fund}: {docs[total['ending']['doc']]}")
    return bad


def check_changes(gov, budget, changes, want_book, csv_rows, newest, kind_of) -> int:
    print("\nWhat changed (newest year against the year before, recomputed from the CSVs):")
    to_key, from_key = f"{newest}|{MEASURE}", f"{newest - 1}|{MEASURE}"
    comp = changes["comparisons"].get(f"{to_key}~{from_key}")
    if newest - 1 not in want_book:
        ok = not changes["comparisons"]
        print(f"{mark(ok)} no year before {newest}: no comparison")
        return not ok
    if not comp:
        print(f"FAIL no comparison {to_key}~{from_key} in changes.json")
        return 1
    docs, acc = budget["docs"], budget["accounts"]
    classify = income_rules.classifier(income_rules.load(gov))

    def view(fy):
        out, seen = {}, Counter()
        for r in csv_rows(fy):
            v = amt(r["amount"])
            if not v:
                continue
            k = (r["account_code"], seen[r["account_code"]])
            seen[r["account_code"]] += 1
            out[k] = (num(v), docs.index(want_book[fy]), int(r["source_page"]), r)
        return out

    f, t = view(newest - 1), view(newest)
    want = {}
    for k in set(f) | set(t):
        a, b = f.get(k), t.get(k)
        if a and b and a[0] == b[0]:
            continue
        want[k[0], k[1]] = (a[:3] if a else (None, None, None)) + (b[:3] if b else (None, None, None))
    got, seen = {}, Counter()
    for ln in comp["lines"]:
        code = acc[ln[0]][0]
        got[(code, seen[code])] = tuple(ln[1:])
        seen[code] += 1
    bad = 0
    ok = got == want
    bad += not ok
    if not ok:
        for k in sorted(set(got) ^ set(want) | {k for k in set(got) & set(want) if got[k] != want[k]})[:5]:
            print(f"FAIL line {k}: changes.json {got.get(k)} vs CSV {want.get(k)}")
    print(f"{mark(ok)} {len(got)} changed lines (expected {len(want)}), values, documents and pages")
    funds = sorted({r["fund"] for fy in (newest - 1, newest) for r in csv_rows(fy)})
    for scope in ["all"] + funds:
        for kind in ("expense", "revenue"):
            for side, v in (("f", f), ("t", t)):
                def counts(r):
                    if kind_of(r) != kind or (scope != "all" and r["fund"] != scope):
                        return False
                    if kind == "expense":
                        return True
                    c = classify(r["account_code"], r["fund"])
                    return c not in ("draw", "transfer", "borrowing") and not (scope == "all" and c == "charge")
                total = sum(e[0] for e in v.values() if counts(e[3]))
                blk = comp["scopes"].get(scope, {}).get(kind, {}).get("total", {}).get(side)
                ok = blk is not None and abs(blk["v"] - total) < 0.5
                bad += not ok
                print(f"{mark(ok)} {scope:14s} {kind:8s} {from_key if side == 'f' else to_key:12s} "
                      f"changes.json {format(blk['v'], ',') if blk else '-':>14}  CSV {total:>14,.0f}")
    return bad
