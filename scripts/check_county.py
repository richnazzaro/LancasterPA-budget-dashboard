#!/usr/bin/env python3
"""Check web/data/county/*.json against the County CSVs, recomputing every figure independently.

Run through `python3 scripts/check_dataset.py --entity county`. It reads data/processed/county/budget_long_*.csv,
validation_*.csv and governments/lancaster-county/{mapping,notes,content}/*.csv directly and does not import the build.

1. Figure rule: one series per fiscal year printed by any County book, measure "budget", taken from the newest
   book that prints the year; nothing else.
2. Lines: every shown line equals its CSV row (fund, account, name, department, category, amount, page), and
   every non-zero CSV row of the chosen book and year is shown; totals per fund and revenue/expense are printed.
3. Printed totals: the General Fund and Other Funds grand totals and each department total the book prints,
   against the shown line sums. A difference over $5 is reported with whether known_issues.csv explains it
   (as for the City, not a failure).
4. Org: the department-code mapping equals governments/lancaster-county/mapping/departments.csv (plus any listed as unlisted); each group
   is its department letter; department totals add up to group totals and groups to the series total.
5. Changes: the newest year against the year before, recomputed from the CSVs with governments/lancaster-county/mapping/account_changes.csv
   folded in: every changed line (values and pages), the set of changed lines, every scope total and every
   category, group, department and revenue-category figure, and each merged line's components.
6. Conflicts: every line where an older book prints a different figure for a shown year is in conflicts.json,
   and nothing else is.
7. Actuals (budget.json `actuals`, from data/processed/county/actuals_acfr_<year>.csv): every figure recomputed
   from the CSVs, governments/lancaster-county/books/County-ACFR-*.yaml and known_issues.csv (level, line, actual as printed on its schedule
   page, final, document, page, flags with their kind), and nothing else shown; no Original or variance figure;
   no actual for a year without an ACFR; the General Fund's sources and functions add to its printed totals and
   every fund's net change foots (with the printed figures); the books' totals beside them equal the CSV sums;
   every ACFR check over $5 in validation_acfr_<year>.csv is in known_issues.csv; and fund_balance_gaap.json
   equals data/processed/county/gaap_fund_balance_acfr.csv, with the General Fund and other funds adding to the total.
8. General Fund balance (budget.json `reserve`): one Budget entry per governments/lancaster-county/books/County-Resolution-*.yaml, each line
   (start, encumbrances, receipts, expenditures, commitments, remaining) equal to the General Fund column of
   resolutions_county.csv with its page, signed (expenditures and commitments negative); the calculated line equal to
   receipts - expenditures and marked calculated; start + receipts - expenditures (with encumbrances and commitments)
   = remaining within $5; receipts and expenditures within $5 of every printed General Fund Grand Total in the books
   for that year; one Actual entry per ACFR year, equal to the General Fund rows of gaap_fund_balance_acfr.csv, from
   the ACFR; Budget entries cite only resolutions and Actual entries only ACFRs; every resolution check over $5 in
   validation_resolutions_county.csv is in known_issues.csv; and the known issue on a printed line is linked to it.
9. Context facts (budget.json `context`, from governments/lancaster-county/notes/context_facts.csv): every fact equal to its CSV row (value, document,
   page, kind, fund, slides that repeat it) and nothing else shown; the cited PDFs exist; no fact cites the budget
   presentation as its source unless its kind is "presentation" (a slide is not a primary source); the agency grants add to
   their printed totals (General Fund, Act 13 funds, total request) and the General Fund total and the transit line equal
   Res 79's "Affiliated Agency/Capital Project Grants" and "RRTA Funding"; the Capital Improvement Fund total is the sum of
   its two printed parts; the tax rate, assessed value and increase equal the context year's resolution (the facts' newest year); the rate
   history has one rate for every year 2017 to 2026; and every page check in validation_context_county.csv (written by
   verify_county_context.py: the figure is on its page, and on the presentation slide that repeats it) passed.
Every failure counts toward the final "N series mismatches". Standard library only.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import govconfig
import income_rules
from changes import counts_as_income

ROOT = Path(__file__).resolve().parent.parent
GOV = govconfig.government_for_family(None, "xposition_rows")   # as build_county.py: the government this family reads
PROCESSED = GOV.processed
DATA_FILES = {  # the government's hand-kept files this check reads (Phase 2.2: mapping/, notes/)
    "units": GOV.mapping / "departments.csv",
    "account_changes": GOV.mapping / "account_changes.csv",
    "context_facts": GOV.notes / "context_facts.csv",
    "known_issues": GOV.notes / "known_issues.csv",
}
WEB = GOV.web_data
PRIMARY = GOV.primary_fund   # the main fund's name (mapping/funds.csv role primary)
PRESENTATION = ((GOV.get("context") or {}).get("presentation") or {}).get("file")   # government.yaml context.presentation.file
TOLERANCE = 5


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def amt(text) -> float:
    text = (text or "").strip()
    return float(text) if text else 0.0


def main(extra_failures: int = 0) -> int:
    """extra_failures: problems check_dataset.py already found for this government (its address pages), counted in the
    final total."""
    budget = json.loads((WEB / "budget.json").read_text())
    changes = json.loads((WEB / "changes.json").read_text())
    conflicts = json.loads((WEB / "conflicts.json").read_text())
    acc, funds, cats, depts, bureaus, docs = (budget[k] for k in ("accounts", "funds", "categories", "departments", "bureaus", "docs"))
    failures = extra_failures

    # ---- books and the figure rule --------------------------------------------------------------
    rows_by_doc = defaultdict(list)
    for path in sorted(PROCESSED.glob("budget_long_*.csv")):
        for r in read(path):
            if r["doc_type"] == "budget":
                rows_by_doc[r["source_doc"]].append(r)
    book_year = {d: max(int(r["fiscal_year"]) for r in rs) for d, rs in rows_by_doc.items()}
    sections = {d: {r["section"] for r in rs} for d, rs in rows_by_doc.items()}
    editions = defaultdict(list)
    for d, y in book_year.items():
        editions[y].append(d)
    # {book year: [files]}: one book year can be several files, each printing its own sections; files that print the
    # same section are editions, and the adopted one (else the last by name) is used
    live = {}
    for y, ds in editions.items():
        chosen = []
        for d in sorted(ds, key=lambda d: ("adopt" in d.lower(), d), reverse=True):
            if not any(sections[d] & sections[c] for c in chosen):
                chosen.append(d)
        live[y] = sorted(chosen)
    prints = defaultdict(set)
    for y, ds in live.items():
        for d in ds:
            for r in rows_by_doc[d]:
                prints[int(r["fiscal_year"])].add(y)
    # {fiscal year: [files]}: every file of the newest book year that prints the year
    want_book = {fy: [d for d in live[max(ys)] if any(int(r["fiscal_year"]) == fy for r in rows_by_doc[d])]
                 for fy, ys in prints.items()}
    newest = max(want_book)

    def series_docs(s) -> list[str]:
        return sorted({docs[i] for i in s["doc"]}) if isinstance(s["doc"], list) else [docs[s["doc"]]]

    print("County figure rule (newest book that prints the year, measure budget):")
    want_keys = {f"{fy}|budget" for fy in want_book}
    got_keys = set(budget["series"])
    for k in sorted(want_keys | got_keys):
        s = budget["series"].get(k)
        fy = int(k.split("|")[0])
        if k not in want_keys and s and s["measure"] == "proposed":
            # A newer year the government printed only as Revenue and Expense Summary reports (department totals,
            # no line items): it is a series of its own, marked at department granularity, and is not a budget book.
            ok = (budget.get("granularity") or {}).get(k) == "department" and s["column"] == "proposed" and isinstance(s["doc"], list) and s.get("rows_printed") is True
            failures += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {k:12s} from {'summary reports':32s} expected department granularity")
            continue
        # one file: one document for the series; several: a document per line, naming only those files
        ok = s is not None and k in want_keys and series_docs(s) == want_book[fy] \
            and isinstance(s["doc"], list) == (len(want_book[fy]) > 1) and s["measure"] == "budget" and s["column"] == "budget"
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {k:12s} from {' + '.join(series_docs(s)) if s else '-':32s} expected {' + '.join(want_book.get(fy, ['no series']))}")
    shown_newest = max([newest] + [s["year"] for s in budget["series"].values() if s.get("measure") == "proposed"])
    ok = budget["newest_year"] == shown_newest
    failures += not ok
    print(f"{'ok  ' if ok else 'FAIL'} newest year {budget['newest_year']} (expected {shown_newest}: the newest book year or a proposed year)")

    def csv_rows(fy: int, doc: str | None = None) -> list[dict]:
        return [r for d in ([doc] if doc else want_book[fy]) for r in rows_by_doc[d] if int(r["fiscal_year"]) == fy]

    def kind_of(r):
        return "revenue" if r["side"] == "revenue" else "expense"

    # ---- lines ------------------------------------------------------------------------------------
    print("\nShown lines vs CSV rows (fund, account, name, department, category, amount, page):")
    shown_tot = defaultdict(float)
    for key, s in sorted(budget["series"].items()):
        if s.get("measure") != "budget":
            continue        # the proposed year: checked against the summary reports, below
        fy = s["year"]
        got = Counter()
        line_docs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * len(s["a"])
        for a, v, p, di in zip(s["a"], s["v"], s["p"], line_docs):
            code, name, f, d, b, c = acc[a]
            rev = cats[c] == "Revenue"
            got[(funds[f], code, name, depts[d], bureaus[b] if rev else cats[c], "revenue" if rev else "expense", v, p, docs[di])] += 1
            if not rev and bureaus[b] != depts[d]:
                failures += 1
                print(f"FAIL {key} {code}: expense bureau {bureaus[b]!r} is not the department name")
            shown_tot[(key, funds[f], "revenue" if rev else "expense")] += v
        want = Counter()
        for r in csv_rows(fy):
            v = amt(r["amount"])
            if v:
                want[(r["fund"], r["account_code"], r["account_name"], r["department"], r["category"], kind_of(r),
                      int(v) if v.is_integer() else v, int(r["source_page"]), r["source_doc"])] += 1
        extra, missing = got - want, want - got
        for x in list(extra)[:5]:
            print(f"FAIL {key} shown but not in CSV: {x}")
        for x in list(missing)[:5]:
            print(f"FAIL {key} in CSV but not shown: {x}")
        failures += sum(extra.values()) + sum(missing.values())
        csv_tot = defaultdict(float)
        for r in csv_rows(fy):
            csv_tot[(r["fund"], kind_of(r))] += amt(r["amount"])
        for (f, kd) in sorted(csv_tot):
            sv = shown_tot[(key, f, kd)]
            ok = abs(sv - csv_tot[(f, kd)]) < 0.5
            failures += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {key:12s} {f:14s} {kd:8s} shown {sv:>14,.0f}  csv {csv_tot[(f, kd)]:>14,.0f}")

    # ---- the proposed year (Revenue and Expense Summary reports) -----------------------------------
    prop = [s for s in budget["series"].values() if s.get("measure") == "proposed"]
    if prop:
        print("\nProposed year, shown sums vs the summary reports (fund, side):")
        spath = PROCESSED / f"summaries_{GOV['route']}.csv"
        srows = [r for r in read(spath)] if spath.exists() else []
        for s in prop:
            got = defaultdict(float)
            for a, v in zip(s["a"], s["v"]):
                code, name, f, d, b, c = acc[a]
                got[(funds[f], "revenue" if cats[c] == "Revenue" else "expense")] += v
            want = {}
            for r in srows:      # the report prints each fund's total twice (department table and account table)
                if r["level"] == "total" and int(r["budget_year"]) == s["year"]:
                    want.setdefault((r["fund"], r["side"]), float(r["amount_2027"]))
            for f in sorted({k[0] for k in got} | {k[0] for k in want}):
                for kd in ("revenue", "expense"):
                    a, b = got.get((f, kd), 0.0), want.get((f, kd), 0.0)
                    ok = abs(a - b) < 0.5
                    failures += not ok
                    print(f"{'ok  ' if ok else 'FAIL'} {s['year']}|proposed {f:16s} {kd:8s} shown {a:>14,.0f}  reports {b:>14,.0f}")

    # ---- printed totals ---------------------------------------------------------------------------
    print("\nPrinted totals vs shown sums:")
    known = read(DATA_FILES["known_issues"]) if DATA_FILES["known_issues"].exists() else []
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    dept_sum = defaultdict(float)
    for key, s in budget["series"].items():
        if s.get("measure") != "budget":
            continue
        for a, v in zip(s["a"], s["v"]):
            code, name, f, d, b, c = acc[a]
            grp = PRIMARY if funds[f] == PRIMARY else "Other Funds"
            kd = "revenue" if cats[c] == "Revenue" else "expense"
            dept_sum[(key, grp, kd, depts[d])] += v
            if grp == "Other Funds":
                dept_sum[(key, funds[f], kd, depts[d])] += v  # Other Funds department totals are printed per fund
    undocumented = shown_printed = 0
    for p in budget["printed"]:
        if p["level"] not in ("section", "rollup"):
            continue  # account rows and groups: checked with the flags below
        for key, printed in p["values"].items():
            if "department" in p:
                sv = dept_sum[(key, p.get("dept_fund") or p["group"], p["kind"], p["department"])]
            else:
                sv = sum(v for (k, f, kd), v in shown_tot.items() if k == key and kd == p["kind"]
                         and (f == PRIMARY) == (p["group"] == PRIMARY))
            diff = sv - printed
            shown_printed += 1
            if abs(diff) <= TOLERANCE and "department" in p:
                continue  # department totals: only differences are listed
            tail = ""
            if abs(diff) > TOLERANCE:
                doc = docs[p["doc"]]
                hit = [i for i in known if i["source_doc"] == doc and int(i["source_page"] or 0) == p["page"] and norm(i["label"]) == norm(p["label"])]
                tail = "  -> logged in known_issues.csv" if hit else "  -> NOT in known_issues.csv"
                undocumented += not hit
            print(f"{'ok  ' if abs(diff) <= TOLERANCE else 'DIFF'} {key:12s} {p['label']:58s} p.{p['page']:<4d} printed {printed:>14,.0f}  shown {sv:>14,.0f}  diff {diff:+,.0f}{tail}")
    print(f"{shown_printed} printed totals compared; {undocumented} differences over ${TOLERANCE} are not in governments/lancaster-county/notes/known_issues.csv")
    # The proposed year's fund totals are the summary reports' Grand Totals (extract_variance.py checks each against
    # the department rows). The site shows the printed figure, so check that the rows it covers add up to it.
    prop = budget.get("proposed")
    if prop and f"{prop['year']}|proposed" in budget["series"]:
        pk = f"{prop['year']}|proposed"
        s, accts, cats = budget["series"].get(pk) or {}, budget["accounts"], budget["categories"]
        bad_prop = 0
        for p in budget["printed"]:
            if p.get("level") != "proposed" or pk not in p["values"]:
                continue
            fi = {r[0] for r in p["m"]}   # the funds the printed figure covers (one, or every fund for All funds)
            tot = sum(v for a, v in zip(s.get("a", []), s.get("v", []))
                      if accts[a][2] in fi and (cats[accts[a][5]] == "Revenue") == (p["kind"] == "revenue"))
            if abs(tot - p["values"][pk]) > TOLERANCE:
                bad_prop += 1
                print(f"FAIL proposed total {p['label']}: printed {p['values'][pk]:,.0f}, rows add to {tot:,.0f}")
        n = sum(1 for p in budget["printed"] if p.get("level") == "proposed")
        print(f"{'ok  ' if not bad_prop else 'FAIL'} {n} proposed fund totals equal the department rows shown")
        failures += bad_prop
    failures += check_printed_display(budget, csv_rows, want_book, known, docs)

    # ---- org ------------------------------------------------------------------------------------------
    print("\nCounty groups and departments (governments/lancaster-county/mapping/departments.csv):")
    org = budget["org"]
    units_csv = {r["department_code"]: r for r in read(DATA_FILES["units"])}
    bad = 0
    expect_codes = set(units_csv) | set(org.get("unlisted", []))
    if set(org["codes"]) != expect_codes:
        bad += 1
        print(f"FAIL org codes differ from org_units.csv: {sorted(set(org['codes']) ^ expect_codes)}")
    for code, ui in org["codes"].items():
        u = org["units"][ui]
        g = org["departments"][u["dept"]]
        r = units_csv.get(code)
        if org.get("flat"):   # one level: the department a code belongs to is the department the file names
            ok = (r is None or (u["printed"] == r["department"] and g["printed"] == r["department"]
                                and g["name"] == govconfig.display_department(r["department"])
                                and g["letter"] == r["group_letter"] and u.get("page") == int(r["department_page"])))
        else:
            ok = g["letter"] == code[0] and (r is None or (u["name"] == r["department"] and g["name"] == r["group"]
                                                           and r["group_letter"] == code[0] and u.get("page") == int(r["department_page"])))
        if not ok:
            bad += 1
            print(f"FAIL {code}: shown as {g['name']} / {u['name']}")
    for c in org.get("unlisted", []):
        print(f"NOTE {c} is shown but not listed in org_units.csv (grouped by its letter)")
    for key, s in budget["series"].items():
        by_unit, by_group = defaultdict(float), defaultdict(float)
        for a, v in zip(s["a"], s["v"]):
            code = acc[a][0].split("-")[0]
            if code not in org["codes"]:
                bad += 1
                print(f"FAIL {key} {acc[a][0]}: department not mapped")
                continue
            ui = org["codes"][code]
            kd = "revenue" if cats[acc[a][5]] == "Revenue" else "expense"
            by_unit[(ui, kd)] += v
            by_group[(org["units"][ui]["dept"], kd)] += v
        for (gi, kd), gv in by_group.items():
            us = sum(v for (ui, k), v in by_unit.items() if k == kd and org["units"][ui]["dept"] == gi)
            if abs(us - gv) >= 0.5:
                bad += 1
                print(f"FAIL {key} {org['departments'][gi]['name']} {kd}: departments {us:,.0f} != group {gv:,.0f}")
        for kd in ("revenue", "expense"):
            gs = sum(v for (gi, k), v in by_group.items() if k == kd)
            if s.get("measure") == "proposed":   # no lines loop ran for this series; its own rows are the total
                ts = sum(v for a, v in zip(s["a"], s["v"])
                         if ("revenue" if cats[acc[a][5]] == "Revenue" else "expense") == kd)
            else:
                ts = sum(v for (k, f, kk), v in shown_tot.items() if k == key and kk == kd)
            if abs(gs - ts) >= 0.5:
                bad += 1
                print(f"FAIL {key} {kd}: groups {gs:,.0f} != series {ts:,.0f}")
    what = "departments" if org.get("flat") else "groups"
    print(f"{'ok  ' if not bad else 'FAIL'} {len(org['codes'])} department codes in {len(org['departments'])} {what}; "
          f"department and {what} totals add up in every series")
    failures += bad

    failures += check_changes(budget, changes, csv_rows, want_book, book_year, newest)
    failures += check_conflicts(conflicts, rows_by_doc, live, want_book)
    failures += check_actuals(budget, rows_by_doc, want_book)
    failures += check_fund_balance(budget)
    failures += check_context(budget)
    failures += income_rules.check(budget, gov=GOV)
    # Hand-kept change notes (notes/change_notes.csv): the same check the City runs, so both governments print it.
    from check_dataset import check_change_notes, check_pay_categories, check_search_words
    failures += check_change_notes(budget, gov=GOV)
    failures += check_pay_categories(budget, gov=GOV)
    failures += check_search_words(budget, gov=GOV)
    from check_debt import check_audited_debt
    failures += check_audited_debt(budget, budget["docs"])
    from check_population import check_population
    failures += check_population(budget, budget["docs"], GOV)
    from check_pensions import check_pensions
    failures += check_pensions(budget, budget["docs"])

    print(f"\n{failures} series mismatches")
    return 1 if failures else 0


def check_fund_balance(budget) -> int:
    print(f"\n{PRIMARY} balance (budget.json reserve), recomputed from resolutions_county.csv and gaap_fund_balance_acfr.csv:")
    cfgs = {c["source_doc"]: c for c in GOV.books_by("budget_resolution", "budget_year").values()}
    rpath, gpath, vpath = (PROCESSED / n for n in ("resolutions_county.csv", "gaap_fund_balance_acfr.csv", "validation_resolutions_county.csv"))
    res, docs = budget.get("reserve"), budget["docs"]
    if not cfgs:
        ok = not res
        print(f"{'ok  ' if ok else 'FAIL'} no resolution configs: no balance view")
        return 0 if ok else 1
    bad = 0
    for path in (rpath, gpath, vpath):
        if not path.exists():
            print(f"FAIL {path.name} missing")
            bad += 1
    if bad or not res:
        print("FAIL no reserve block" if not res else "")
        return bad + (not res)
    known = read(DATA_FILES["known_issues"]) if DATA_FILES["known_issues"].exists() else []
    rows = read(rpath)
    signs = {"fb_start": ("beginning", 1), "encumbrances": ("encumbrances", 1), "receipts_total": ("revenues", 1),
             "exp_total": ("expenditures", -1), "commitments": ("commitments", -1), "fb_end": ("ending", 1)}
    entries = res["entries"]
    want, got = Counter(), Counter()
    for doc, cfg in cfgs.items():
        if not GOV.source_path(doc).exists():
            bad += 1
            print(f"FAIL {doc}: PDF missing")
        gf = {r["role"]: r for r in rows if r["source_doc"] == doc and r["column"] == "general_fund"}
        if not gf:
            bad += 1
            print(f"FAIL {doc}: no rows in {rpath.name}")
            continue
        y = cfg["budget_year"]
        for role, (t, sign) in signs.items():
            if role in gf:
                want[(y, "budget", doc, t, gf[role]["line"], sign * int(gf[role]["amount"]), int(gf[role]["source_page"]))] += 1
        rec, exp = int(gf["receipts_total"]["amount"]), int(gf["exp_total"]["amount"])
        want[(y, "budget", doc, "surplus", "calc", rec - exp, None)] += 1
        # every printed primary-fund Grand Total in the books for this year
        for vp in sorted(PROCESSED.glob("validation_County-*-Budget-Book.csv")):
            for c in read(vp):
                if c["check"] == "grand total vs departments" and c["column"] == f"budget_{y}" and c["label"] in (f"{PRIMARY} revenue", f"{PRIMARY} expense"):
                    mine = rec if c["label"].endswith("revenue") else exp
                    if abs(float(c["printed"]) - mine) > TOLERANCE:
                        bad += 1
                        print(f"FAIL {y} {c['label']}: resolution {mine:,} vs {vp.stem[11:]} p{c['source_page']} printed {float(c['printed']):,.0f}")
    for r in read(gpath):
        if r["group"] == PRIMARY:
            t = "ending" if r["line"] == "Total general fund" else re.sub(r"[^a-z0-9]+", "_", r["line"].lower()).strip("_")
            want[(int(r["fiscal_year"]), "actual", r["source_doc"], t, r["line"], int(r["amount"]), int(r["source_page"]))] += 1
    acfr_docs = {c["source_doc"] for c in GOV.books_of("audited_report").values()}
    for e in entries:
        doc = docs[e["doc"]]
        if (e["measure"] == "budget") != (doc in cfgs) or (e["measure"] == "actual") != (doc in acfr_docs):
            bad += 1
            print(f"FAIL {e['year']} {e['measure']} cites {doc}")
        for ln in e["lines"]:
            if ln.get("calc"):
                got[(e["year"], e["measure"], doc, ln["t"], "calc", ln["v"], None)] += 1
            else:
                got[(e["year"], e["measure"], doc, ln["t"], ln["l"], ln["v"], ln["p"])] += 1
            ki = [i for i, k in enumerate(known) if k["source_doc"] == doc and k["label"] == ln["l"]]
            if ki != ([ln["known_issue"]] if "known_issue" in ln else []):
                bad += 1
                print(f"FAIL {e['year']} {ln['l']}: known issue link {ln.get('known_issue')} != {ki}")
        if e["measure"] == "budget":
            v = {ln["t"]: ln["v"] for ln in e["lines"]}
            chain = v.get("beginning", 0) + v.get("encumbrances", 0) + v.get("revenues", 0) + v.get("expenditures", 0) + v.get("commitments", 0)
            if abs(chain - v.get("ending", 0)) > TOLERANCE:
                bad += 1
                print(f"FAIL {e['year']} Budget: start + receipts - expenditures = {chain:,}, remaining printed {v.get('ending', 0):,}")
    diff = (want - got) + (got - want)
    for k in sorted(diff, key=str):
        print(f"FAIL {'missing' if k in want else 'extra'} {k}")
    bad += sum(diff.values())
    nb, na = sum(e["measure"] == "budget" for e in entries), sum(e["measure"] == "actual" for e in entries)
    print(f"{'ok  ' if not bad else 'FAIL'} {nb} Budget entries (one per resolution) and {na} Actual entries (one per ACFR) equal the CSVs; "
          f"each Budget chain adds up and ties to the books' {PRIMARY} Grand Totals")
    vbad = n = 0
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    years = {str(c["budget_year"]) for c in cfgs.values()}
    seen = set()
    for c in read(vpath):
        n += 1
        seen.add(c["budget_year"])
        if abs(float(c["diff"] or 0)) <= TOLERANCE and c["passed"] == "True":
            continue
        hit = [k for k in known if k["source_doc"] == c["source_doc"] and k["source_page"] == c["source_page"] and norm(k["label"]) == norm(c["label"])]
        print(f"{'DIFF' if hit else 'FAIL'} {c['budget_year']} {c['check']}: {c['label']} [{c['column']}] printed {c['printed']} computed {c['computed']}")
        vbad += not hit
    if seen != years:
        vbad += 1
        print(f"FAIL {vpath.name} covers {sorted(seen)}, configs {sorted(years)}")
    print(f"{'ok  ' if not vbad else 'FAIL'} {n} resolution checks (columns, chain, draw, books, reprint); every difference over ${TOLERANCE} is in known_issues.csv")
    return bad + vbad


def check_context(budget) -> int:
    print("\nContext facts (budget.json context), recomputed from context_facts.csv and resolutions_county.csv:")
    path, vpath, rpath = DATA_FILES["context_facts"], PROCESSED / "validation_context_county.csv", PROCESSED / "resolutions_county.csv"
    ctx, docs, bad = budget.get("context"), budget["docs"], 0
    if not path.exists():
        ok = not ctx
        print(f"{'ok  ' if ok else 'FAIL'} no context_facts.csv: no context block")
        return 0 if ok else 1
    rows = read(path)
    if not ctx:
        print("FAIL context_facts.csv has rows but budget.json has no context block")
        return 1
    num = lambda t: int(t) if re.fullmatch(r"-?\d+", t) else float(t) if re.fullmatch(r"-?\d+\.\d+", t) else t
    want = [(r["id"], r["group"], r["label"], num(r["value"]), r["unit"], int(r["year"]), r["fund"], r["source_doc"], int(r["source_page"]),
             r["source_kind"], tuple((d, int(p)) for d, p in (x.split("#") for x in r["also_in"].split(";"))) if r["also_in"] else (), r["note"])
            for r in rows]
    got = [(f["id"], f["group"], f["label"], f["v"], f["unit"], f["year"], f.get("fund", ""), docs[f["d"]], f["p"], f["kind"],
            tuple((docs[d], p) for d, p in f.get("also", [])), f.get("note", "")) for f in ctx["facts"]]
    if want != got:
        bad += 1
        for k in sorted(set(want) ^ set(got), key=str):
            print(f"FAIL {'missing' if k in want else 'extra'} {k}")
    by = {r["id"]: num(r["value"]) for r in rows}
    for r in rows:
        if not GOV.source_path(r["source_doc"]).exists():
            bad += 1
            print(f"FAIL {r['id']}: {r['source_doc']} missing")
        if (r["source_doc"] == PRESENTATION) != (r["source_kind"] == "presentation"):
            bad += 1
            print(f"FAIL {r['id']}: kind {r['source_kind']} cites {r['source_doc']}")
    grants = [r for r in rows if r["group"] == "agency_grants" and r["id"].startswith("grant_") and r["id"][6:].isdigit()]
    gf, a13 = sum(int(r["value"]) for r in grants if r["fund"] == PRIMARY), sum(int(r["value"]) for r in grants if r["fund"] == "Act 13")
    # The context block describes the newest year its facts cover ("The <year> Budget in Context"), so its figures
    # tie to that year's resolution -- not to a newer resolution whose presentation and book are not in hand yet
    # (the 2027 proposed resolution has its own ties in check_fund_balance).
    newest = max(int(r["year"]) for r in rows)
    rbooks = GOV.books_by("budget_resolution", "budget_year")   # {budget year: resolution book}
    ties = [(f"{PRIMARY} grants", gf, by["grants_gf"]), ("Act 13 grants", a13, by["grants_act13"]),
            ("total request", by["grants_gf"] + by["grants_act13"], by["grants_request"]),
            ("Capital Improvement Fund", by[f"cip_{newest}"] + by["cip_rollover"], by["cip_total"])]
    res = read(rpath) if rpath.exists() else []
    rnew = lambda role, line=None: [x for x in res if x["budget_year"] == str(newest) and x["role"] == role and (line is None or x["line"] == line) and x["column"] in ("general_fund", "")]
    one = lambda lst: int(float(lst[0]["amount"])) if len(lst) == 1 else None
    rno = lambda y: "Res " + re.findall(r"\d+", rbooks[y]["resolution"])[0]   # the resolution's number: "Res 83"
    ties += [(f"{rno(newest)} agency grants", by["grants_gf"], one(rnew("expense_line", "Affiliated Agency/Capital Project Grants"))),
             (f"{rno(newest)} RRTA funding", by["scta"], one(rnew("expense_line", "RRTA Funding"))),
             (f"{rno(newest)} assessed value", by["assessed_value"], one(rnew("assessed_value"))),
             (f"{rno(newest)} tax increase", by["tax_increase"], one(rnew("tax_increase_pct"))),
             (f"{rno(newest)} millage", by[f"millage_{newest}"], float(rnew("millage")[0]["amount"]))]
    ties += [(f"{rno(y)} millage", by[f"millage_{y}"], float([x for x in res if x["budget_year"] == str(y) and x["role"] == "millage"][0]["amount"]))
             for y in sorted(rbooks, reverse=True)[1:]]
    # the audited report's ten-year schedule: one rate for each of the ten years ending with the newest budget year
    ties += [("millage history", sorted(int(r["year"]) for r in rows if r["group"] == "millage_history"), list(range(newest - 9, newest + 1))),
             (f"{newest} millage history", by[f"millage_{newest}"], by[f"millage_hist_{newest}"])]
    for name, a, b in ties:
        if a != b:
            bad += 1
            print(f"FAIL {name}: {a} != {b}")
    if not vpath.exists():
        bad += 1
        print(f"FAIL {vpath.name} missing (run scripts/verify_county_context.py)")
    else:
        v = read(vpath)
        need = {(r["id"], "source page") for r in rows if r["source_kind"] != "calculated"} | {(r["id"], "presentation agrees") for r in rows if r["also_in"]}
        have = {(c["fact"], c["check"]) for c in v}
        for k in sorted(need - have):
            bad += 1
            print(f"FAIL no page check for {k}")
        for c in v:
            if c["passed"] != "True":
                bad += 1
                print(f"FAIL {c['fact']}: {c['expected']!r} not on {c['source_doc']} p{c['source_page']}")
    print(f"{'ok  ' if not bad else 'FAIL'} {len(rows)} facts equal the CSV; grants and Capital Improvement Fund add up; "
          f"tax rate, assessed value and grants match the resolutions; every figure is on its cited page")
    return bad


def check_changes(budget, changes, csv_rows, want_book, book_year, newest) -> int:
    print("\nWhat changed (changes.json), recomputed from the CSVs with account merges:")
    classify = income_rules.classifier(income_rules.load(GOV))
    acc, funds, cats, depts, bureaus = (budget[k] for k in ("accounts", "funds", "categories", "departments", "bureaus"))
    org = budget["org"]
    prior = newest - 1
    if prior not in want_book:
        ok = not changes["comparisons"]
        print(f"{'ok  ' if ok else 'FAIL'} only one budget year: no comparison")
        return 0 if ok else 1
    cid = f"{newest}|budget~{prior}|budget"
    comp = changes["comparisons"].get(cid)
    if comp is None or changes["default"] != cid:
        print(f"FAIL comparison {cid} missing or not the default")
        return 1

    def year_of(doc):
        if doc in book_year:
            return book_year[doc]
        m = re.search(r"20\d\d", doc)
        return int(m.group()) if m else None

    rules = []
    for r in read(DATA_FILES["account_changes"]):
        y = year_of(r["first_book"])
        if y is not None and prior < y <= newest:
            scope = r["department_scope"].strip()
            rules.append((set(r["from_accounts"].split(";")), r["to_account"], None if scope in ("", "all") else set(scope.split(";"))))

    def target(code):
        dept, a = code.split("-", 1)
        for frm, to, scope in rules:
            if a in frm and (scope is None or dept in scope):
                return f"{dept}-{to}", True
        return code, False

    # (fund, code) -> {"v", "pages", "kind", "cat", "rev group", "dept code", "merged"}
    def view(fy):
        out = {}
        for r in csv_rows(fy):
            v = amt(r["amount"])
            if not v:
                continue
            code, moved = target(r["account_code"])
            e = out.setdefault((r["fund"], code), {"v": 0.0, "pages": [], "kind": "revenue" if r["side"] == "revenue" else "expense",
                                                    "cat": r["category"], "rcat": r["category"], "dept": code.split("-")[0], "merged": False,
                                                    "cls": classify(code, r["fund"]) if r["side"] == "revenue" else ""})
            e["v"] += v
            e["pages"].append(int(r["source_page"]))
            e["merged"] |= moved
        return out

    f_view, t_view = view(prior), view(newest)
    bad = 0
    want_changed = {k for k in set(f_view) | set(t_view) if (f_view.get(k) or {"v": 0})["v"] != (t_view.get(k) or {"v": 0})["v"]}
    got_changed = {}
    for i, ln in enumerate(comp["lines"]):
        code, _n, f, *_ = acc[ln[0]]
        k = (funds[f], code)
        got_changed[k] = i
        fe, te = f_view.get(k), t_view.get(k)
        for side, e, v, p in (("from", fe, ln[1], ln[3]), ("to", te, ln[4], ln[6])):
            if (e is None) != (v is None) or (e and (abs(e["v"] - v) >= 0.5 or p not in e["pages"])):
                bad += 1
                print(f"FAIL line {k}: {side} shown {v} p.{p}, csv {e and e['v']} pages {e and e['pages']}")
    for k in sorted(want_changed - set(got_changed)):
        bad += 1
        print(f"FAIL changed line missing: {k}")
    for k in sorted(set(got_changed) - want_changed):
        bad += 1
        print(f"FAIL line shown as changed but equal in the CSVs: {k}")
    print(f"{'ok  ' if not bad else 'FAIL'} {len(comp['lines'])} changed lines (values, pages, and the set of lines)")

    # merges
    mbad = 0
    want_merged = {k for k, e in list(f_view.items()) + list(t_view.items()) if e["merged"]}
    got_merged = set()
    for m in comp["merges"]:
        k = (funds[m["fund"]], m["code"])
        got_merged.add(k)
        for side, view_, li in (("f", f_view, 1), ("t", t_view, 4)):
            comps = m[side]
            total = sum(c[1] for c in comps)
            e = view_.get(k)
            if (e["v"] if e else 0) != total:
                mbad += 1
                print(f"FAIL merge {k} {side}: components {total:,} != csv {e and e['v']}")
            for c in comps:
                code = acc[c[0]][0]
                if target(code)[0] != m["code"] or funds[acc[c[0]][2]] != k[0]:
                    mbad += 1
                    print(f"FAIL merge {k}: component {code} does not merge into it")
        if m["line"] is not None and (acc[comp["lines"][m["line"]][0]][0] != m["code"] or funds[acc[comp["lines"][m["line"]][0]][2]] != k[0]):
            mbad += 1
            print(f"FAIL merge {k}: points at the wrong line")
        if m["line"] is None and k in want_changed:
            mbad += 1
            print(f"FAIL merge {k}: changed but has no line")
    for k in sorted(want_merged ^ got_merged):
        mbad += 1
        print(f"FAIL merged line {k}: {'missing from' if k in want_merged else 'not a merge in the CSVs, but in'} merges")
    print(f"{'ok  ' if not mbad else 'FAIL'} {len(comp['merges'])} merged lines; each equals the sum of its accounts in both years")
    bad += mbad

    # scopes
    sbad = 0
    unit_of = lambda dept: org["codes"][dept]
    for scope, kinds in comp["scopes"].items():
        for kind, block in kinds.items():
            def pick(v):
                return {k: e for k, e in v.items() if e["kind"] == kind and (scope == "all" or k[0] == scope)
                        and counts_as_income({"rev": e["kind"] == "revenue", "cls": e["cls"]}, scope)}
            fv, tv = pick(f_view), pick(t_view)
            for side, vw in (("f", fv), ("t", tv)):
                got = (block["total"][side] or {"v": 0})["v"]
                want = sum(e["v"] for e in vw.values())
                if abs(got - want) >= 0.5:
                    sbad += 1
                    print(f"FAIL {scope} {kind} total {side}: {got:,} != csv {want:,.0f}")
            groups = {"by_dept": lambda k, e: org["units"][unit_of(e["dept"])]["dept"],
                      "by_unit": lambda k, e: unit_of(e["dept"])}
            if kind == "expense":
                groups["by_cat"] = lambda k, e: cats.index(e["cat"])
            else:
                groups["by_group"] = lambda k, e: bureaus.index(e["rcat"])
            for name, keyfn in groups.items():
                for side, vw, col in (("f", fv, 1), ("t", tv, 2)):
                    want = defaultdict(float)
                    for k, e in vw.items():
                        want[keyfn(k, e)] += e["v"]
                    got = {row[0]: (row[col] or {"v": 0})["v"] for row in block[name]}
                    for g in set(want) | set(got):
                        if abs(want.get(g, 0) - got.get(g, 0)) >= 0.5:
                            sbad += 1
                            print(f"FAIL {scope} {kind} {name}[{g}] {side}: {got.get(g, 0):,} != csv {want.get(g, 0):,.0f}")
                    tot = (block["total"][side] or {"v": 0})["v"]
                    if abs(sum(got.values()) - tot) >= 0.5:
                        sbad += 1
                        print(f"FAIL {scope} {kind} {name} {side}: groups do not add up to the total")
            # changed lines add up to the change in the total
            idx = [i for i, ln in enumerate(comp["lines"]) if (scope == "all" or funds[acc[ln[0]][2]] == scope)
                   and (cats[acc[ln[0]][5]] == "Revenue") == (kind == "revenue")
                   and counts_as_income({"rev": cats[acc[ln[0]][5]] == "Revenue", "cls": classify(acc[ln[0]][0], funds[acc[ln[0]][2]])}, scope)]
            delta = sum((comp["lines"][i][4] or 0) - (comp["lines"][i][1] or 0) for i in idx)
            tdelta = (block["total"]["t"] or {"v": 0})["v"] - (block["total"]["f"] or {"v": 0})["v"]
            if abs(delta - tdelta) >= 0.5:
                sbad += 1
                print(f"FAIL {scope} {kind}: changed lines add to {delta:,}, total changed by {tdelta:,}")
    want_scopes = {"all"} | {k[0] for k in set(f_view) | set(t_view)}
    if set(comp["scopes"]) != want_scopes:
        sbad += 1
        print(f"FAIL scopes {sorted(comp['scopes'])} != {sorted(want_scopes)}")
    print(f"{'ok  ' if not sbad else 'FAIL'} {len(comp['scopes'])} scopes: totals, categories, groups, departments and "
          f"revenue categories equal the CSV sums; changed lines add up to each total's change")
    a = comp["scopes"]["all"]
    for kind in ("expense", "revenue"):
        if kind in a:
            f, t = a[kind]["total"]["f"]["v"], a[kind]["total"]["t"]["v"]
            print(f"     all funds {kind:8s} {prior} {f:>14,}  {newest} {t:>14,}  change {t - f:+,}")
    return bad + sbad


def check_conflicts(conflicts, rows_by_doc, live, want_book) -> int:
    print("\nConflicts between books (conflicts.json):")
    want = Counter()

    def lines(files, fy):
        """{(fund, account_code): [amount, file]} for one book year's files together."""
        out = {}
        for doc in files:
            for r in rows_by_doc[doc]:
                if int(r["fiscal_year"]) == fy:
                    out.setdefault((r["fund"], r["account_code"]), [0.0, doc])[0] += amt(r["amount"])
        return out

    def cover(files, k, other):
        """The file of a book year that holds a line's section, for a line it does not print."""
        sec = next(r["section"] for r in rows_by_doc[other[k][1]] if (r["fund"], r["account_code"]) == k)
        return next((d for d in files if any(r["section"] == sec for r in rows_by_doc[d])), files[0])

    for fy, used in want_book.items():
        mine = lines(used, fy)
        for year, files in live.items():
            files = [d for d in files if any(int(r["fiscal_year"]) == fy for r in rows_by_doc[d])]
            if not files or set(files) & set(used):
                continue
            theirs = lines(files, fy)
            for k in set(mine) | set(theirs):
                # The same rounding rule the build applies: a few cents is not a difference (the older books print
                # whole dollars, the 2027 book prints cents).
                mv, tv = (mine[k][0] if k in mine else 0), (theirs[k][0] if k in theirs else 0)
                if abs(mv - tv) > ROUNDING_PER_LINE:
                    udoc = mine[k][1] if k in mine else cover(used, k, theirs)
                    odoc = theirs[k][1] if k in theirs else cover(files, k, mine)
                    want[(fy, k[0], k[1], mv, tv, udoc, odoc)] += 1
    got = Counter((c["fiscal_year"], c["fund"], c["account_code"], float(c["used"]), float(c["other"]), c["used_doc"], c["other_doc"])
                  for c in conflicts if c["kind"] == "value")
    bad = sum((want - got).values()) + sum((got - want).values())
    for x in list((want - got) + (got - want))[:10]:
        print(f"FAIL {x}")
    explained = sum(1 for c in conflicts if c.get("account_change"))
    print(f"{'ok  ' if not bad else 'FAIL'} {len(got)} line differences between books, {explained} of them from a recorded account change")
    return bad


ROUNDING_CELL, ROUNDING_PER_LINE = 5, 0.5


def _printed_in(doc: str, fy: int, key: str, acct_re) -> dict:
    """{(doc, page, label, key): printed} for every total one file prints for a shown year."""
    want, fund_rows = {}, {}
    for r in read(PROCESSED / f"validation_{doc[:-4]}.csv"):
        if not r["printed"].strip():
            continue
        # A special fund's summary page prints that fund's own Grand Total (the primary fund's is the rollup).
        fm = re.fullmatch(r"(.+) (revenue|expense)", r["label"]) if r["check"] == "blocks add up to the fund's summary" else None
        fcol = re.fullmatch(r"(\d{4})", r["column"])
        if fm and fcol and int(fcol.group(1)) == fy and fm.group(1) != PRIMARY:
            page, prev = int(r["source_page"]), fund_rows.get(r["label"])
            fund_rows[r["label"]] = (min(page, prev[0]) if prev else page, amt(r["printed"]))
            continue
        if r["column"] != f"budget_{fy}":
            continue
        if r["check"] in ("department total", "grand total vs departments") or \
                (r["check"] == "by-account report" and acct_re.fullmatch(r["label"])):
            want[(doc, int(r["source_page"]), r["label"], key)] = amt(r["printed"])
    for label, (page, value) in fund_rows.items():
        want[(doc, page, label, key)] = value
    return want


def check_printed_display(budget, csv_rows, want_book, known, docs) -> int:
    """Printed-totals rule: every total the chosen book prints for a shown year is in budget.json `printed` with the
    printed figure, and nothing else is; a flag is present exactly where the lines miss the printed figure by more
    than max($5, $0.50 x lines summed), with the right sum, gap, line count, allowance and known issue."""
    print("\nPrinted totals as displayed (printed-totals rule) and their flags:")
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    # A by-account row's label names its fund, the primary fund or any special fund (build_county.ACCOUNT_RE).
    acct_re = re.compile(r"(.+?) (revenue|expense) account (?:(\d{4})|group (\d\d) total)")
    want = {}
    for fy, files in want_book.items():
        key = f"{fy}|budget"
        if key not in budget["series"]:
            continue
        for doc in files:
            want.update(_printed_in(doc, fy, key, acct_re))
    got = {}
    for p in budget["printed"]:
        if p.get("level") == "proposed":
            continue  # the proposed year's fund totals: printed by the summary reports, checked with the series below
        for key, v in p["values"].items():
            got[(docs[p["doc"]], p["page"], p["label"], key)] = v
    bad = 0
    for k in sorted(set(want) | set(got)):
        if want.get(k) is None or got.get(k) is None or abs(want[k] - got[k]) > 0:
            bad += 1
            if bad <= 10:
                print(f"FAIL printed total {k}: shown {got.get(k)}, printed {want.get(k)}")
    print(f"{'ok  ' if not bad else 'FAIL'} {len(got)} printed totals (departments, fund grand totals, by-account rows and groups) "
          f"are shown exactly as printed, and every one the books print for a shown year is there")

    def member(p, r):
        side = "revenue" if r["side"] == "revenue" else "expense"
        if p.get("level") == "fund":  # a fund's summary Grand Total covers every line of that fund
            return side == p.get("kind") and r["fund"] == p.get("fund")
        if side != p.get("kind") or r["section"] != p.get("group"):
            return False
        if "department" in p:
            return r["department"] == p["department"] and ("dept_fund" not in p or r["fund"] == p["dept_fund"])
        if "account" in p:
            return r["account"] == p["account"]
        if "account_group" in p:
            # The lines the summary page prints under the heading (`accounts`), which need not share its two digits.
            inside = (r["account"] in p["accounts"] if p.get("accounts") else r["account"][:2] == p["account_group"])
            return inside and ("fund" not in p or r["fund"] == p["fund"])
        return True

    fbad = nflags = nnotes = 0
    for p in budget["printed"]:
        if p.get("level") == "proposed":
            continue  # the proposed year's fund totals: no book rows to compare (checked with the series above)
        doc = docs[p["doc"]]
        if p["level"] in ("account", "account_group") and not p.get("name"):
            fbad += 1
            print(f"FAIL {p['label']}: no name")
        ki = next((i for i, k in enumerate(known) if k["source_doc"] == doc and int(k["source_page"] or 0) == p["page"]
                   and norm(k["label"]) == norm(p["label"])), None)
        for key, pv in p["values"].items():
            fy = int(key.split("|")[0])
            vals = [amt(r["amount"]) for r in csv_rows(fy) if r["doc_type"] == "budget" and member(p, r)]
            total, n = sum(vals), sum(1 for x in vals if x)
            gap = pv - total
            allowance = max(ROUNDING_CELL, ROUNDING_PER_LINE * n)
            flag = (p.get("flags") or {}).get(key)
            note = (p.get("notes") or {}).get(key)
            if abs(gap) > allowance:
                nflags += 1
                ok = flag is not None and abs(flag["sum"] - total) < 0.5 and abs(flag["gap"] - gap) < 0.5 and flag["lines"] == n \
                    and flag["allowance"] == allowance and flag["known_issue"] == ki \
                    and flag["kind"] == (known[ki].get("kind", "") if ki is not None else None)
                print(f"{'FLAG' if ok else 'FAIL'} {key:12s} {p['label']} p.{p['page']}: printed {pv:,.0f}, lines {total:,.0f} ({n}), "
                      f"gap {gap:+,.0f} > ${allowance:,.2f}; known issue: {ki if ki is not None else 'NONE'}")
                fbad += not ok
                fbad += ki is None  # a real gap must be explained in known_issues.csv
            else:
                if flag is not None:
                    fbad += 1
                    print(f"FAIL {key} {p['label']} p.{p['page']}: flagged, but gap {gap:+,.2f} is within rounding (${allowance:,.2f})")
                want_note = ki if (ki is not None and abs(gap) >= 0.5) else None
                if note != want_note:
                    fbad += 1
                    print(f"FAIL {key} {p['label']} p.{p['page']}: note {note}, expected {want_note}")
                if want_note is not None:
                    nnotes += 1
                    print(f"ok   {key:12s} {p['label']} p.{p['page']}: printed {pv:,.0f}, lines {total:,.0f}, gap {gap:+,.0f} "
                          f"is rounding (allowance ${allowance:,.2f}); not flagged, known issue {ki} ({known[ki].get('kind', '')})")
    print(f"{'ok  ' if not fbad else 'FAIL'} {nflags} flags for gaps beyond rounding (each with its sum, gap and known issue); "
          f"{nnotes} rounding-only gaps linked to known_issues.csv without a flag")
    return bad + fbad


ACFR_LEVEL = {("revenue", "line"): "revenue_source", ("expenditure", "line"): "function",
              ("revenue", "total"): "fund_total", ("expenditure", "total"): "fund_total", ("net_change", "net_change"): "fund_total"}


def check_actuals(budget, rows_by_doc, want_book) -> int:
    print("\nActuals (ACFR, budgetary basis), recomputed from actuals_acfr_*.csv:")
    a, docs = budget.get("actuals"), budget["docs"]
    configs = GOV.books_by("audited_report", "fiscal_year")
    years = [y for y in sorted(configs) if (PROCESSED / f"actuals_acfr_{y}.csv").exists()]
    if not years:
        ok = not a
        print(f"{'ok  ' if ok else 'FAIL'} no ACFR CSVs: no actuals")
        return 0 if ok else 1
    if not a:
        print("FAIL actuals_acfr CSVs exist but budget.json has no actuals")
        return 1
    bad = 0
    ok = a["years"] == years and "actual" in budget["measures"] and a["measure"] == "actual" and a["basis"] == "budgetary"
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} actual years {a['years']} (expected {years}); measure 'actual', budgetary basis")
    ok = max(want_book) not in a["years"] or max(want_book) in configs
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} the newest budget year ({max(want_book)}) has actuals only if its ACFR is configured")

    known = read(DATA_FILES["known_issues"]) if DATA_FILES["known_issues"].exists() else []
    want = Counter()
    for y in years:
        doc = configs[y]["source_doc"]
        for r in read(PROCESSED / f"actuals_acfr_{y}.csv"):
            if r["section"] == "transfer" and r["row_type"] == "line":
                level = "transfer"
            elif r["fund"] != PRIMARY and r["row_type"] == "line":
                continue  # special funds: totals and transfers only
            else:
                level = ACFR_LEVEL.get((r["section"], r["row_type"]))
            if level is None:
                continue
            v, d, p = int(r["actual"]), doc, int(r["source_page"])
            me = f"{y} {r['fund']} {r['line']}"
            flags = tuple((i, k.get("kind", "")) for i, k in sorted((i, k) for i, k in enumerate(known) if k["source_doc"] == doc and int(k["source_page"] or 0) == int(r["source_page"])
                                 and (k["label"] == me or k["label"].startswith(me + " "))))
            want[(y, r["fund"], level, r["section"], r["line"], r["heading"] or None, v,
                  int(r["final"]) if r["final"] != "" else None, d, p, flags)] += 1
    got = Counter()
    forbidden = 0
    for f in a["figures"]:
        forbidden += any(k in f for k in ("original", "variance", "printed", "substitution"))
        got[(f["year"], f["fund"], f["level"], f["section"], f["line"], f.get("heading"), f["v"], f["final"], docs[f["doc"]],
             f["p"], tuple((g["known_issue"], g["kind"]) for g in f.get("flags", [])))] += 1
    for x in list((want - got) + (got - want))[:10]:
        print(f"FAIL actual figure {'missing' if x in want else 'not in the CSVs'}: {x}")
    nbad = sum((want - got).values()) + sum((got - want).values())
    bad += nbad
    print(f"{'ok  ' if not nbad else 'FAIL'} {len(a['figures'])} actual figures equal the CSV rows (value as printed, final budget, document, "
          f"page, flags), and nothing else is shown")
    bad += forbidden
    print(f"{'ok  ' if not forbidden else 'FAIL'} no figure carries the ACFR's Original column, a variance or a substituted value")
    flagged = sum(1 for f in a["figures"] if f.get("flags"))
    print(f"     {flagged} figures flagged from known_issues.csv")

    # Footing with the printed figures, from the JSON.
    fbad = 0
    by = defaultdict(dict)
    for f in a["figures"]:
        by[(f["year"], f["fund"])][(f["level"], f["line"])] = f["v"]
    for (y, fund), figs in sorted(by.items()):
        rev, exp = figs.get(("fund_total", "Total revenues")), figs.get(("fund_total", "Total expenditures"))
        net = figs.get(("fund_total", "Net change in fund balances"))
        tr = sum(v for (lv, _), v in figs.items() if lv == "transfer")
        if None in (rev, exp, net) or abs(rev - exp + tr - net) > 0:
            fbad += 1
            print(f"FAIL {y} {fund}: revenue {rev} - expenditure {exp} + transfers {tr} != net change {net}")
        if fund == PRIMARY:
            for lv, tot in (("revenue_source", rev), ("function", exp)):
                s_ = sum(v for (l, _), v in figs.items() if l == lv)
                if s_ != tot:
                    fbad += 1
                    print(f"FAIL {y} {PRIMARY} {lv} figures add to {s_:,}, total {tot:,}")
    bad += fbad
    print(f"{'ok  ' if not fbad else 'FAIL'} {len(by)} fund-years: net change = revenue - expenditure + transfers (printed figures); "
          f"{PRIMARY} sources and functions add to its totals")

    # The books' totals shown beside the actuals.
    bbad = 0
    want_b = {}
    for y in years:
        if y not in want_book:
            continue
        files = want_book[y]
        tot = defaultdict(float)
        for r in (r for d in files for r in rows_by_doc[d]):
            if int(r["fiscal_year"]) == y:
                tot[(r["fund"], "revenue" if r["side"] == "revenue" else "expense")] += amt(r["amount"])
        for sc in configs[y]["schedules"]:
            # the file cited: the first (by name) that prints any of the schedule's funds
            src = next((d for d in files if any(r["fund"] in sc["book_funds"] for r in rows_by_doc[d])), files[0])
            want_b[(y, sc["fund"])] = (src, round(sum(tot[(bf, "revenue")] for bf in sc["book_funds"])),
                                       round(sum(tot[(bf, "expense")] for bf in sc["book_funds"])))
    got_b = {(b["year"], b["fund"]): (docs[b["doc"]], b["revenue"], b["expense"]) for b in a["book"]}
    for k in sorted(set(want_b) | set(got_b)):
        if want_b.get(k) != got_b.get(k):
            bbad += 1
            print(f"FAIL book totals {k}: shown {got_b.get(k)}, csv {want_b.get(k)}")
    bad += bbad
    print(f"{'ok  ' if not bbad else 'FAIL'} {len(got_b)} book budget totals beside the actuals equal the CSV sums")

    # Every ACFR check over $5 is in known_issues.csv.
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    vbad = nchecks = 0
    for y in years:
        vpath = PROCESSED / f"validation_acfr_{y}.csv"
        if not vpath.exists():
            vbad += 1
            print(f"FAIL {vpath.name} missing")
            continue
        for c in read(vpath):
            nchecks += 1
            if abs(float(c["diff"])) <= TOLERANCE:
                continue
            hit = [k for k in known if k["source_doc"] == c["source_doc"] and k["source_page"] == c["source_page"] and norm(k["label"]) == norm(c["label"])]
            print(f"{'DIFF' if hit else 'FAIL'} {y} p{c['source_page']:>4} {c['label']} [{c['column']}] printed {float(c['printed']):,.0f} "
                  f"computed {float(c['computed']):,.0f}  -> {'logged in known_issues.csv' if hit else 'NOT in known_issues.csv'}")
            vbad += not hit
    bad += vbad
    print(f"{'ok  ' if not vbad else 'FAIL'} {nchecks} ACFR checks (schedules, tie-outs to the books); every difference over ${TOLERANCE} is in known_issues.csv")

    ok = bool(budget.get("actuals_note"))
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} actuals_note has the site wording ({len(budget.get('actuals_note', []))} paragraphs)")

    # GAAP fund balances: a separate file, equal to the CSV.
    gbad = 0
    gpath, gjson = PROCESSED / "gaap_fund_balance_acfr.csv", WEB / "fund_balance_gaap.json"
    if gpath.exists():
        g = json.loads(gjson.read_text()) if gjson.exists() else {"rows": []}
        w = Counter((int(r["fiscal_year"]), r["group"], r["line"], int(r["amount"]), r["source_doc"], int(r["source_page"])) for r in read(gpath))
        h = Counter((r["year"], r["group"], r["line"], r["v"], r["doc"], r["p"]) for r in g["rows"])
        gbad += sum(((w - h) + (h - w)).values())
        for y in sorted({k[0] for k in w}):
            val = {(k[1], k[2]): k[3] for k in w if k[0] == y}
            if val[(PRIMARY, "Total general fund")] + val[("Other governmental funds", "Total all other governmental funds")] != \
                    val[("All governmental funds", "Total fund balances of all governmental funds")]:
                gbad += 1
                print(f"FAIL {y} GAAP fund balances: {PRIMARY} + other funds != total")
        gbad += "basis" not in g or "GAAP" not in g.get("basis", "") or any("fund_balance" in k for k in a)
        print(f"{'ok  ' if not gbad else 'FAIL'} fund_balance_gaap.json: {len(h)} GAAP fund balances equal the CSV and add up; kept out of the budgetary actuals")
    bad += gbad

    bad += check_audited_funds(budget)
    return bad


def check_audited_funds(budget: dict) -> int:
    """The audit report by fund (budget.json `audited`, built by scripts/build_county.py): every fund whose ACFR prints
    a budget-to-actual statement is there, every figure matches the processed CSV, and each statement's lines add to
    the totals it prints (revenues, expenditures, excess + transfers = net change)."""
    print("\nAudit report by fund (budget.json `audited`):")
    A = budget.get("audited")
    if A is None:
        print("ok   no audit report section")
        return 0
    bad = 0
    docs, files = budget["docs"], {s["file"] for s in A["sources"]}
    sched = {f["fund"] for f in A["funds"]}
    want, have = {}, {}
    for y in A["years"]:
        path = PROCESSED / f"actuals_acfr_{y}.csv"
        if not path.exists():
            bad += 1
            print(f"FAIL {path.name} is missing (the audit's statement for {y})")
            continue
        for r in read(path):
            if r["fund"] not in sched:
                continue
            num = lambda t: int(t) if (t or "").strip() else None
            want[(y, r["fund"], r["section"], r["row_type"], r["heading"], r["line"])] = (
                num(r["original"]), num(r["final"]), num(r["actual"]), num(r["variance"]), int(r["source_page"]))
    for ln in A["lines"]:
        k = (ln["year"], ln["fund"], ln["section"], ln["row_type"], ln["heading"], ln["line"])
        have[k] = (ln["o"], ln["f"], ln["a"], ln["var"], ln["p"])
        if docs[ln["doc"]] not in files:
            bad += 1
            print(f"FAIL {k[0]} {k[1]} {k[5]!r}: document {docs[ln['doc']]} is not an audited report in use")
    nmatch = 0
    for k in sorted(set(want) | set(have)):
        if want.get(k) is None:
            bad += 1
            print(f"FAIL {k[0]} {k[1]}: line {k[5]!r} is shown but the CSV does not print it")
        elif have.get(k) is None:
            bad += 1
            print(f"FAIL {k[0]} {k[1]}: line {k[5]!r} is printed but not shown")
        elif want[k] != have[k]:
            bad += 1
            print(f"FAIL {k[0]} {k[1]} {k[5]!r}: shown {have[k][2]}, CSV prints {want[k][2]} on p{want[k][4]}")
        else:
            nmatch += 1
    by = defaultdict(list)
    for ln in A["lines"]:
        by[(ln["year"], ln["fund"])].append(ln)
    for (y, f), rows in sorted(by.items()):
        tot = lambda sec: next((r for r in rows if r["section"] == sec and r["row_type"] == "total"), None)
        lines = lambda sec: sum(r["a"] or 0 for r in rows if r["section"] == sec and r["row_type"] == "line")
        for sec, what in (("revenue", "Total revenues"), ("expenditure", "Total expenditures")):
            t = tot(sec)
            if t and abs(lines(sec) - (t["a"] or 0)) > TOLERANCE:
                bad += 1
                print(f"FAIL {y} {f}: {what} {t['a']:,}, the lines add to {lines(sec):,}")
        ex = next((r for r in rows if r["section"] == "net_change" and r["row_type"] == "excess"), None)
        net = next((r for r in rows if r["section"] == "net_change" and r["row_type"] == "net_change"), None)
        if ex and net:
            tr = sum(r["a"] or 0 for r in rows if r["section"] == "transfer" and r["row_type"] == "line")
            if abs((ex["a"] or 0) + tr - (net["a"] or 0)) > TOLERANCE:
                bad += 1
                print(f"FAIL {y} {f}: net change {net['a']:,} is not the excess {ex['a']:,} plus transfers {tr:,}")
    # The printed variance is actual - final (revenue, transfers, the net lines) or final - actual (expenditure). A line
    # that does not follow it must carry a known_issues row (`flags`); nothing is excused by a tolerance.
    nvar = nflag = 0
    for ln in A["lines"]:
        if ln["f"] is None or ln["a"] is None:
            continue
        want_var = ln["f"] - ln["a"] if ln["section"] == "expenditure" else ln["a"] - ln["f"]
        nvar += 1
        if ln["var"] == want_var:
            continue
        if ln.get("flags"):
            nflag += 1
        else:
            bad += 1
            shown = "blank" if ln["var"] is None else f"{ln['var']:,}"
            print(f"FAIL {ln['year']} {ln['fund']} {ln['line']!r}: prints variance {shown}, final and actual give "
                  f"{want_var:,}, and no known_issues row explains it")
    for f in A["funds"]:  # every fund's statement is there, every year the audit covers
        for y in A["years"]:
            if (y, f["fund"]) not in by:
                bad += 1
                print(f"FAIL {y} {f['fund']}: no statement lines")
    for y in A["years"]:
        t = next((b for b in A["balance"] if b["year"] == y and b["total"]), None)
        u = next((b for b in A["balance"] if b["year"] == y and not b["total"]), None)
        if not t:
            bad += 1
            print(f"FAIL {y}: no audited {PRIMARY} balance")
        elif u and u["v"] > t["v"]:
            bad += 1
            print(f"FAIL {y}: unassigned {u['v']:,} is above the audited total {t['v']:,}")
    print(f"{'ok  ' if not bad else 'FAIL'} {len(A['funds'])} fund statements over {', '.join(map(str, A['years']))}: "
          f"{nmatch} figures match the CSVs, each statement foots, {nvar} variances follow the sign rule ({nflag} do not, each in known_issues), "
          f"and every audited balance is present")
    return bad


if __name__ == "__main__":
    raise SystemExit(main())
