#!/usr/bin/env python3
"""Check web/data/budget.json against the processed CSVs it was built from.

1. Every series total per fund and revenue/expense equals the sum of the chosen
   column in the designated book's budget_long CSV (exact, to the dollar).
2. One main kind of figure per year: the newest year has "proposed" and "revised" (both
   when the newest book has both columns); every earlier year has "actual" when any
   book reports an audited actual for it, otherwise "projected"; never year-to-date.
   Plus one budget figure per year (selectable, not charted): "amended" when the next
   book prints an amended column for the year, otherwise "adopted"; never both.
3. Printed totals: every section, department and fund total the books print equals the validation CSV, its
   line sum and rounding flag re-add from budget_long ($5 for a section, $0.50 per line for a roll-up), and the
   totals the site can display are matched to them; every flag that shows is listed (failures: value, sum, flag).
4. Org structure (2027 org chart): every shown line's org code maps to an org unit; the
   mapping in budget.json equals mapping/org_structure.csv; for every year, figure and
   revenue/expense, the unit (bureau) totals of each department add up to that department's
   total (department taken straight from the CSV), and the departments add up to the series total;
   departments with no bureaus have exactly one unit; every description has text.
5. Reserve draw: the "Fund Balance Reserve" revenue lines (object 499000) the General Fund view
   shows as drawn from the reserve equal the sum of those lines in the source CSVs, and tie to the
   Reserve Fund page's drawdown where both exist. A year that does not tie is reported (NOTE), not forced.
6. "What changed" (web/data/changes.json, scripts/changes.py): for every comparison, scope (all funds and
   each fund) and spending/income, the from and to totals equal the sums of the shown series; every
   category, department, bureau and revenue-group figure equals the series sum for that group, and the
   groups add up to the total; every changed line equals its series line (value and page), and the
   changed lines add up to the change in the total; the reserve draw equals the draw lines. Shifts between
   funds are listed with their evidence (the city's notes) and their sums are re-added from the series;
   position counts equal the staffing CSVs, and the adjusted counts differ from the raw ones only by the
   listed artifacts (moves between funds net to zero across funds).
7. Department and bureau summaries (changes.json `summary`): every number a summary uses is re-derived from
   the series and the staffing CSVs: the net change, the driver lines and categories, position counts and why
   raw and adjusted differ, and the fund shifts named.
8. Lines far above the years either side of them (the site's "stands out" notes, app.js lineSpikes()): listed with
   the same rule (SPIKE_X, SPIKE_SHARE); every row of notes/line_notes.csv names a line printed in that year and
   figure (FAIL otherwise), and is reported as matching a listed line or not.
9. Projections (budget.json `projection`, the multi-year projections book): never in `series` (so never a
   selectable year) and only for years after the newest year; every projection series total per fund and
   revenue/expense equals its budget_long CSV, line for line in count; every line's org code maps to an org unit;
   every printed section and fund total equals the validation CSV, its line sum and flag re-add from budget_long;
   each fund's printed Surplus/(Deficit) equals the CSV and its printed Total Revenue less Total Expense; the
   assumptions equal the extracted assumptions page.
10. Home Rule 6% tax revenue limit (budget.json `tax_limit`, scripts/tax_limit.py): every budget made under the charter
    is re-tested from the budget_long CSVs (the counted tax lines of content/rules/tax_limit_lines.csv, the same book's
    preceding-year figure) and must match the JSON (amounts, baseline, change, over/within); a General Fund tax revenue
    line the CSV does not list fails.
11. Audited figures (budget.json `audited`, scripts/build_audited.py): every row of the audited report's processed
    schedule CSVs appears once with the same amounts and page; the schedule's lines add to its printed sources and
    uses totals (every column, within $5); every spending line is one hand row of mapping/audit_lines.csv and its
    units are org-chart units; the balance-sheet lines add to Total Fund Balance; every document named exists under
    the government's sources.
Exits 1 on any failure of checks 1, 2, 3, 4, 6, 7, 8, 9, 10, 11 and the CSV part of 5. Standard library only.
Usage: python3 scripts/check_dataset.py [--entity city|county]
  --entity county checks web/data/county/ against data/processed/county/ (scripts/check_county.py).
  --gov <id> --data DIR checks a `build_dataset.py --out DIR` folder (a family check that takes it: check_school.py).
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import build_pages
import income_rules
import tax_limit
import tax_rates
from build_audited import BALANCE_TOTAL_LINE
from changes import counts_as_income
from check_debt import check_audited_debt
from check_net_position import check_net_position
from check_population import check_population
from check_pensions import check_pensions
import check_roles
import check_meeting_refs
import check_staff_counts
from crosscheck_audit import LINE_SECTIONS, applies, codes_of, load_mapping

ROOT = Path(__file__).resolve().parent.parent
TOLERANCE = 5
GOV: Any = None      # the government being checked (set in main); its files and display rules come from it


def processed() -> Path:
    """The government's generated CSVs."""
    return GOV.processed if GOV is not None else ROOT / "data" / "processed"


def org_codes() -> Path:
    """The government's org code -> unit table."""
    return GOV.path(GOV["org"]["codes"])


def primary_fund() -> str:
    """The government's main fund: mapping/funds.csv role primary (government.yaml display.primary_fund)."""
    return GOV.primary_fund


def reserve_name() -> str:
    """The name the site lists the reserve page under (government.yaml display.reserve_name)."""
    return GOV["display"]["reserve_name"]


def check_reserve(budget: dict) -> int:
    """Reserve Fund: every line shown equals the CSV row (same book, column, year, type, label, page)
    and the entries follow the one-kind-per-year rule."""
    reserve = budget.get("reserve")
    print(f"\n{reserve_name()} ({primary_fund()} balance):")
    if not reserve:
        print("     no fund_balance data")
        return 0
    rows = defaultdict(list)
    for path in sorted(processed().glob("fund_balance_*.csv")):
        if "_checks_" in path.name or "crossbook" in path.name:
            continue
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows[(r["source_doc"], r["scenario"], int(r["fiscal_year"]), r["line_type"], r["label"])].append(r)
    bad = 0
    for e in reserve["entries"]:
        doc = budget["docs"][e["doc"]]
        for ln in e["lines"]:
            hit = rows.get((doc, e["sc"], ln["fy"], ln["rt"], ln["l"]), [])
            ok = len(hit) == 1 and abs(float(hit[0]["amount"]) - ln["v"]) < 0.5 and int(hit[0]["source_page"]) == ln["p"]
            if not ok:
                bad += 1
                print(f"FAIL {e['year']} {e['measure']:9s} {ln['t']:12s} shown {ln['v']:>14,}  csv {[h['amount'] for h in hit]}")
    newest = budget["newest_year"]
    got = defaultdict(set)
    for e in reserve["entries"]:
        got[e["year"]].add(e["measure"])
    for y, ms in sorted(got.items()):
        want = {"proposed", "revised"} if y == newest else {"projected"} if y == newest - 1 else {"actual"}
        if y == newest:
            want &= {"proposed" if sc != "revised" else "revised" for (_, sc, fy, *_x) in rows if fy == newest}
        ok = ms == want
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {y}: {', '.join(sorted(ms))}" + ("" if ok else f" (expected {', '.join(sorted(want))})"))
    # chain: beginning + surplus + adjustments = ending, and revenues + expenditures = surplus + adjustments
    for e in reserve["entries"]:
        by_t = defaultdict(int)
        for ln in e["lines"]:
            by_t[ln["t"]] += ln["v"]
        if "revenues" not in by_t:
            continue
        end_gap = by_t["beginning"] + by_t["surplus"] + by_t["adjustment"] - by_t["ending"]
        op_gap = by_t["revenues"] + by_t["expenditures"] - by_t["surplus"] - by_t["adjustment"]
        flag = "ok  " if abs(end_gap) <= TOLERANCE and abs(op_gap) <= TOLERANCE else "NOTE"
        print(f"{flag} {e['year']} {e['measure']:9s} balance chain off by {end_gap:+,}; revenues+expenditures vs surplus+adjustments off by {op_gap:+,}" + ("  (logged in known_issues.csv)" if flag == "NOTE" else ""))
    # the displayed 2-column disagreement
    for e in reserve["entries"]:
        if e.get("alt"):
            print(f"note {e['year']} actual: {e['sc']} column {e['lines'][0]['v']:,} used; other column(s) {[(a['sc'], a['v']) for a in e['alt']]} kept for the on-screen note")
    return bad


def check_org(budget: dict) -> int:
    org = budget.get("org")
    print(f"\nOrg structure ({(GOV.get('org') or {}).get('as_of')} org chart):")
    if not org:
        print("FAIL budget.json has no org block")
        return 1
    bad = 0
    units, depts, codes = org["units"], org["departments"], org["codes"]
    with org_codes().open(newline="", encoding="utf-8") as f:
        table = {r["org_code"]: (r["department"], r["unit"]) for r in csv.DictReader(f)}
    built = {c: (depts[units[u]["dept"]]["name"], units[u]["name"]) for c, u in codes.items()}
    if built != table:
        diff = sorted(set(built.items()) ^ set(table.items()))
        print(f"FAIL org.codes differs from {GOV['org']['codes']}: {diff[:10]}")
        bad += 1
    acc = budget["accounts"]
    unmapped = set()
    for key, s in budget["series"].items():
        dept_total = defaultdict(float)   # (kind, department) via the CSV's department column
        unit_total = defaultdict(float)   # (kind, department) via unit -> department
        total = defaultdict(float)
        for a, v in zip(s["a"], s["v"]):
            org_code = acc[a][0].split("-")[0]
            kind = "revenue" if budget["categories"][acc[a][5]] == "Revenue" else "expense"
            total[kind] += v
            if org_code not in codes or org_code not in table:
                unmapped.add(org_code)
                continue
            dept_total[(kind, table[org_code][0])] += v
            unit_total[(kind, depts[units[codes[org_code]]["dept"]]["name"])] += v
        for dk in sorted(set(dept_total) | set(unit_total)):
            if abs(dept_total[dk] - unit_total[dk]) >= 0.5:
                bad += 1
                print(f"FAIL {key:16s} {dk[1]:42s} {dk[0]:8s} bureaus {unit_total[dk]:>14,.0f}  department {dept_total[dk]:>14,.0f}")
        for kind, t in sorted(total.items()):
            d_sum = sum(v for (k, _), v in dept_total.items() if k == kind)
            ok = abs(d_sum - t) < 0.5
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {key:16s} {kind:8s} departments {d_sum:>14,.0f}  series {t:>14,.0f}  ({len([1 for (k, _) in dept_total if k == kind])} departments; each one's bureaus checked above)")
    for c in sorted(unmapped):
        print(f"FAIL org code {c} in budget.json has no org unit")
    bad += len(unmapped)
    for i, d in enumerate(depts):
        mine = [u for u in units if u["dept"] == i]
        ok = d["bureaus"] == any(u["kind"] == "bureau" for u in mine) and (d["bureaus"] or (len(mine) == 1 and mine[0]["kind"] == "whole-department"))
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {d['name']}: {'bureaus: ' + ', '.join(u['name'] for u in mine) if d['bureaus'] else 'no bureaus'}")
    for who in depts + units:
        for e in who["desc"]:
            if not e["t"].strip() or e["p"] < 1:
                bad += 1
                print(f"FAIL empty description or page for {who['name']}")
    return bad


def draw_codes() -> set[str]:
    """The object codes reviewed as draws on savings (income_rules.csv class draw)."""
    return {r["code"] for r in income_rules.load(GOV) if r["class"] == "draw"}


def check_reserve_draw(budget: dict) -> int:
    """The tax-funded fund's revenue includes money drawn from savings. Verify what the site shows."""
    draws = draw_codes()
    print(f"\nReserve draw ({primary_fund()} revenue lines class draw: object {', '.join(sorted(draws))}):")
    acc = budget["accounts"]
    is_draw = lambda a: acc[a][0].split("-")[-1] in draws
    csv_sum = defaultdict(float)
    for path in sorted(processed().glob("budget_long_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["object_code"] in draws and r["amount"].strip():
                    csv_sum[(r["fiscal_year"], r["doc_type"], r["source_doc"])] += float(r["amount"])
    reserve = {(e["year"], e["measure"]): e for e in (budget.get("reserve") or {}).get("entries", [])}
    bad = 0
    for key, s in sorted(budget["series"].items()):
        docs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * len(s["a"])
        cols = s["column"] if isinstance(s["column"], list) else [s["column"]] * len(s["a"])
        shown = sum(v for a, v in zip(s["a"], s["v"]) if is_draw(a))
        pairs = {(d, c) for a, d, c in zip(s["a"], docs, cols) if is_draw(a)}
        expect = sum(csv_sum[(key.split("|")[0], c, budget["docs"][d])] for d, c in pairs)
        ok = abs(shown - expect) < 0.5
        bad += not ok
        if not shown and not expect:
            print(f"ok   {key:16s} no draw")
            continue
        line = f"{'ok  ' if ok else 'FAIL'} {key:16s} draw shown {shown:>12,.0f}  csv {expect:>12,.0f}"
        e = reserve.get((s["year"], s["measure"]))
        if e and shown:
            by_t = defaultdict(int)
            for ln in e["lines"]:
                by_t[ln["t"]] += ln["v"]
            drawdown = -(by_t["surplus"] + by_t["adjustment"])      # what the Fund Balance page takes out of the reserve
            op = -(by_t["revenues"] + by_t["expenditures"])           # revenues less expenditures on the same page
            gf = budget["funds"].index(primary_fund())
            gf_rev = sum(v for a, v in zip(s["a"], s["v"]) if acc[a][2] == gf and budget["categories"][acc[a][5]] == "Revenue")
            gap_rev = by_t["revenues"] + shown - gf_rev
            ties = abs(drawdown - shown) <= TOLERANCE and abs(op - shown) <= TOLERANCE and abs(gap_rev) <= TOLERANCE
            line += f"  Reserve page drawdown {drawdown:,}, revenues+draw-GF revenue {gap_rev:+,.0f}: " + ("ties" if ties else f"DOES NOT TIE (drawdown off by {shown - drawdown:+,.0f}; revenues-expenditures off by {shown - op:+,.0f})" + ("  (page note: " + e["note"][:60] + "...)" if e.get("note") else ""))
            line = line.replace("ok  ", "NOTE", 1) if not ties and ok else line
        elif shown:
            line += f"  (no {reserve_name()} page entry for this figure)"
        print(line)
        # The split the site shows (app.js drawParts): where the reserve page prints the dedicated-revenue adjustment
        # named by government.yaml text.data_center_line, and it plus the operating deficit equals the draw, the draw
        # is shown as those two parts.
        if e and shown:
            dc_text = (GOV["text"].get("data_center_line") or "").lower()
            sur = next((ln for ln in e["lines"] if ln["t"] == "surplus"), None)
            dc = next((ln for ln in e["lines"] if ln["t"] == "adjustment" and dc_text and dc_text in ln["l"].lower()), None)
            if sur and dc and sur["v"] < 0 and dc["v"] < 0 and abs(-(sur["v"] + dc["v"]) - shown) <= TOLERANCE:
                doc = budget["docs"][e["doc"]]
                fb = processed() / f"fund_balance_{doc[:-4]}.csv"
                with fb.open(newline="", encoding="utf-8") as f:
                    rows = [r for r in csv.DictReader(f) if r["fiscal_year"] == str(s["year"]) and r["scenario"] in (e["sc"], "single")]
                want = {t: [float(r["amount"]) for r in rows if r["line_type"] == t and (t != "adjustment" or dc_text in r["label"].lower())]
                        for t in ("surplus_deficit", "adjustment")}
                parts = {"surplus_deficit": (sur, -sur["v"]), "adjustment": (dc, -dc["v"])}
                for t, (ln, v) in parts.items():
                    ok = len(want[t]) == 1 and abs(-want[t][0] - v) < 0.5 and ln["p"] > 0
                    bad += not ok
                    name = "drawn from reserves" if t == "surplus_deficit" else dc_text
                    print(f"{'ok  ' if ok else 'FAIL'} {key:16s}   split: {v:>12,.0f} {name} = fund balance CSV {t} {want[t]} (p{ln['p']})")
                total = parts["surplus_deficit"][1] + parts["adjustment"][1]
                ok = abs(total - shown) < 0.5
                bad += not ok
                print(f"{'ok  ' if ok else 'FAIL'} {key:16s}   split parts add to {total:,.0f}, the draw shown {shown:,.0f}")
            else:
                print(f"     {key:16s}   no split (the reserve page prints no {dc_text or 'dedicated revenue'} adjustment that, with the deficit, equals the draw)")
    return bad


def check_changes(budget: dict) -> int:
    path = GOV.web_data / "changes.json"
    print("\nWhat changed (changes.json):")
    if not path.exists():
        print("FAIL web/data/changes.json is missing")
        return 1
    ch = json.loads(path.read_text())
    acc, cats, funds = budget["accounts"], budget["categories"], budget["funds"]
    codes, units = budget["org"]["codes"], budget["org"]["units"]
    bad = 0
    classify = income_rules.classifier(income_rules.load(GOV))
    draws = draw_codes()

    def entries(key):
        s = budget["series"][key]
        docs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * len(s["a"])
        out = []
        for a, v, p, d in zip(s["a"], s["v"], s["p"], docs):
            code = acc[a][0]
            u = codes[code.split("-")[0]]
            out.append({"a": a, "v": v, "p": p, "d": d, "fund": acc[a][2], "cat": acc[a][5], "bureau": acc[a][4],
                        "unit": u, "dept": units[u]["dept"], "rev": cats[acc[a][5]] == "Revenue",
                        "draw": code.split("-")[-1] in draws,
                        "cls": classify(code, funds[acc[a][2]]) if cats[acc[a][5]] == "Revenue" else ""})
        return out

    val = lambda x: (x or {}).get("v", 0) if isinstance(x, dict) or x is None else x
    for cid, c in ch["comparisons"].items():
        E = {"f": entries(c["from"]), "t": entries(c["to"])}
        n_checked = 0
        for scope, kinds in c["scopes"].items():
            fi = None if scope == "all" else funds.index(scope)
            for kind, b in kinds.items():
                sel = {side: [e for e in E[side] if (fi is None or e["fund"] == fi) and e["rev"] == (kind == "revenue")
                              and counts_as_income(e, scope)] for side in "ft"}
                for side in "ft":
                    want = sum(e["v"] for e in sel[side])
                    got = val(b["total"][side])
                    if abs(want - got) >= 0.5:
                        bad += 1
                        print(f"FAIL {cid} {scope} {kind} total[{side}] {got:,} vs series {want:,}")
                    n_checked += 1
                    keyfns = {"by_cat": lambda e: e["cat"], "by_dept": lambda e: e["dept"],
                              "by_unit": lambda e: e["unit"], "by_group": lambda e: e["bureau"]}
                    if b.get("by_group_of") == "source":
                        # income grouped by mapping/income_sources.csv's names: strings, not bureau indexes
                        isrc = budget.get("income_sources") or {}
                        names = isrc.get("names") or []
                        amap = {int(k): v for k, v in (isrc.get("a") or {}).items()}
                        keyfns["by_group"] = (lambda e: names[amap[e["a"]]] if e["a"] in amap
                                              else budget["bureaus"][e["bureau"]])
                    for gname, keyf in keyfns.items():
                        if gname not in b:
                            continue
                        gsum = defaultdict(float)
                        for e in sel[side]:
                            gsum[keyf(e)] += e["v"]
                        shown = {r[0]: val(r[1 if side == "f" else 2]) for r in b[gname]}
                        for g in set(gsum) | set(shown):
                            n_checked += 1
                            if abs(gsum[g] - shown.get(g, 0)) >= 0.5:
                                bad += 1
                                print(f"FAIL {cid} {scope} {kind} {gname}[{g}][{side}] {shown.get(g, 0):,} vs series {gsum[g]:,}")
                        if abs(sum(shown.values()) - got) >= 0.5:
                            bad += 1
                            print(f"FAIL {cid} {scope} {kind} {gname}[{side}] groups add to {sum(shown.values()):,}, total {got:,}")
                    if "draw" in b:
                        want = sum(e["v"] for e in E[side] if (fi is None or e["fund"] == fi) and e["rev"] and e["draw"])
                        if abs(val(b["draw"][side]) - want) >= 0.5:
                            bad += 1
                            print(f"FAIL {cid} {scope} draw[{side}] {val(b['draw'][side]):,} vs series {want:,}")
                # changed lines add up to the change in the total
                idx = set(b["up"]) | set(b["down"]) | set(b["new"]["i"]) | set(b["removed"]["i"])
                in_scope = [ln for ln in c["lines"] if (fi is None or acc[ln[0]][2] == fi) and (cats[acc[ln[0]][5]] == "Revenue") == (kind == "revenue")
                            and counts_as_income({"rev": cats[acc[ln[0]][5]] == "Revenue", "cls": classify(acc[ln[0]][0], funds[acc[ln[0]][2]])}, scope)]
                diff = sum((ln[4] or 0) - (ln[1] or 0) for ln in in_scope)
                if abs(diff - (val(b["total"]["t"]) - val(b["total"]["f"]))) >= 0.5:
                    bad += 1
                    print(f"FAIL {cid} {scope} {kind} changed lines add to {diff:+,}, totals change {val(b['total']['t']) - val(b['total']['f']):+,}")
                if not idx <= set(range(len(c["lines"]))):
                    bad += 1
                    print(f"FAIL {cid} {scope} {kind} line index out of range")
        # every changed line equals a series line (account, value, doc, page)
        pool = {side: Counter((e["a"], e["v"], e["d"], e["p"]) for e in E[side]) for side in "ft"}
        for ln in c["lines"]:
            for side, off in (("f", 1), ("t", 4)):
                if ln[off] is None:
                    continue
                k = (ln[0], ln[off], ln[off + 1], ln[off + 2])
                hit = [x for x in pool[side] if x[1:] == k[1:] and acc[x[0]][0] == acc[k[0]][0]]
                if not hit:
                    bad += 1
                    print(f"FAIL {cid} line {acc[ln[0]][0]} [{side}] {ln[off]:,} p{ln[off + 2]} not in series")
        g = c["scopes"].get(primary_fund(), {}).get("expense")
        gl = f"; {primary_fund()} spending {val(g['total']['f']):,} -> {val(g['total']['t']):,} ({val(g['total']['t']) - val(g['total']['f']):+,})" if g else ""
        print(f"ok   {cid:30s} {len(c['lines'])} changed lines, {n_checked} totals tied to the series{gl}")

    # Shifts between funds
    print("\nShifts between funds (from the city's line notes):")
    keys = {k for c in ch["comparisons"].values() for k in (c["from"], c["to"])}
    E = {k: entries(k) for k in keys}
    for s in ch["shifts"]:
        fr, to = s["from"], s.get("to")
        print(f"     {fr['label']}: {s['from_fund']} (org {', '.join(fr['orgs'])}) -> {s['to_fund']}"
              + (f" ({units[to['unit']]['name']}{', org ' + ', '.join(to['orgs']) if to['orgs'] else ''})" if to else " (destination not found)"))
        for k, v in sorted(fr["values"].items()):
            org_total = sum(e["v"] for e in E[k] if acc[e["a"]][0].split("-")[0] in fr["orgs"])
            ok = v["v"] <= org_total + 0.5
            bad += not ok
            line = f"{'ok  ' if ok else 'FAIL'}   from {k:16s} {v['v']:>12,} (org total {org_total:,.0f})"
            if to and to.get("values"):
                tv = to["values"][k]["v"]
                tt = sum(e["v"] for e in E[k] if acc[e["a"]][0].split("-")[0] in to["orgs"])
                ok2 = tv <= tt + 0.5 and (not to["how"].startswith("new org") or abs(tv - tt) < 0.5)
                bad += not ok2
                line += f"   to {tv:>12,} (org total {tt:,.0f})" + ("" if ok2 else "  FAIL")
            if s.get("billed"):
                line += f"   billed back {s['billed']['values'][k]['v']:,}" + (f", income line {s['billed']['reimb']['code']} {s['billed']['reimb']['values'][k]['v']:,}" if s["billed"].get("reimb") else "")
            print(line)
        for e in s["evidence"]:
            print(f"       note p.{e['p']} x{e['n']}: {e['t'][:110]}")
        if s.get("note_org_mismatch"):
            print(f"NOTE   the note names org {', '.join(s['note_orgs'])}, but the matching new lines are in org {', '.join(to['orgs'])}")
        for cid, pos in s.get("positions", {}).items():
            print(f"       positions moved ({cid}): {pos}")

    # Positions
    print("\nPositions (staffing schedules, per org-chart bureau):")
    staffing_sum = {}
    for p in sorted(processed().glob("staffing_*.csv")):
        with p.open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for fy_fig in dict.fromkeys(f"{r['fiscal_year']}_{r['figure']}" for r in rows):  # long form: one sum per (year, figure)
            staffing_sum[(p.name, fy_fig)] = sum(float(r["count"]) for r in rows
                                                 if f"{r['fiscal_year']}_{r['figure']}" == fy_fig and r["count"].strip())
    # The staffing CSVs are long (fiscal_year, figure, count, salary): no count_/salary_ columns, and every row's
    # (fiscal_year, figure) is a staffing column its book's YAML declares.
    import govconfig
    for p in sorted(processed().glob("staffing_*.csv")):
        with p.open(newline="", encoding="utf-8") as f:
            rd = csv.DictReader(f)
            rows, head = list(rd), rd.fieldnames or []
        cfg = govconfig.book_config(GOV.id, p.name[len("staffing_"):-len(".csv")] + ".pdf") or {}
        declared = {(str(c["fiscal_year"]), c["doc_type"]) for c in (cfg.get("staffing") or {}).get("columns", [])}
        used = {(r["fiscal_year"], r["figure"]) for r in rows}
        wide = [c for c in head if c.startswith(("count_", "salary_"))]
        ok = not wide and {"fiscal_year", "figure", "count", "salary"} <= set(head) and used <= declared \
            and all(re.fullmatch(r"-?\d+(\.\d+)?", r[k]) for r in rows for k in ("count", "salary") if r[k].strip())
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {p.name}: long form, {len(rows)} rows, columns {sorted(used)}"
              + ("" if ok else f" (declared {sorted(declared)}; wide columns {wide})"))
    for cid, c in ch["comparisons"].items():
        P = c.get("positions")
        if not P:
            continue
        T = P["totals"]["all"]
        raw_f = sum(T[x]["f"] for x in P["classes"])
        raw_t = sum(T[x]["t"] for x in P["classes"])
        adj_f = sum(T[x]["af"] for x in P["classes"])
        adj_t = sum(T[x]["at"] for x in P["classes"])
        # raw counts equal the staffing CSVs
        for side, n in (("from", raw_f), ("to", raw_t)):
            doc = budget["docs"][P[side + "_doc"]]
            label = P[side + "_label"]
            col = re.search(r"(\d{4}) (Revised|Proposed)", label)
            yr = col.group(1) if col else re.search(r"(\d{4})", label).group(1)
            colname = f"{yr}_proposed_revised" if col and col.group(2) == "Revised" else f"{yr}_proposed"
            want = [v for (fn, cn), v in staffing_sum.items() if cn == colname and fn and budget_stem(doc) in fn]
            ok = len(want) == 1 and abs(want[0] - n) < 0.01
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {cid:30s} {side:4s} positions {n:,.2f} = staffing CSV count, {colname.replace('_', ' ')} {want}")
        missing = {side: sum(a["n_other"] for a in P["artifacts"] if a["kind"] == "missing_schedule" and a["side"] != side) for side in ("from", "to")}
        ok = abs(adj_f - (raw_f - missing["from"])) < 0.01 and abs(adj_t - (raw_t - missing["to"])) < 0.01
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {cid:30s} adjusted = raw - missing schedules (moves between funds net to zero): "
              f"{adj_f:,.2f} -> {adj_t:,.2f}")
        for fk, tt in sorted(P["totals"].items(), key=lambda kv: kv[0]):
            name = "All funds" if fk == "all" else funds[int(fk)]
            parts = [f"{x}: {tt[x]['f']:g} -> {tt[x]['t']:g} (raw {tt[x]['t'] - tt[x]['f']:+.2f}; adjusted {tt[x]['af']:g} -> {tt[x]['at']:g}, {tt[x]['at'] - tt[x]['af']:+.2f})" for x in P["classes"]]
            print(f"       {name:30s} " + "  ".join(parts))
        if cid == ch["default"]:
            for a in P["artifacts"]:
                print(f"       artifact [{a['kind']}] {a['text']}")

    bad += check_position_pairs(budget, ch, staffing_sum)

    print("\nTax-policy notes (notes/policy_notes.csv):")
    for n in ch["policy"]:
        print(f"     {n['year']} {n['figure']:8s} {n['item']:18s} {n['text']}  [{n['source']}]")
    return bad


def check_summaries(budget: dict) -> int:
    """Department and bureau summaries (changes.json comparisons[*].summary), re-derived from budget.json's
    series and the staffing CSVs rather than from changes.json's own groups: the net change; that each driver
    line is in the department or bureau, moves the same way as the net and is among the largest moves (no line
    left out is larger); each category driver's change; position counts from both schedules; that raw minus
    adjusted equals the moved and missing-schedule positions; and that each fund
    shift named touches the General Fund and the department or bureau."""
    print("\nDepartment and bureau summaries (What changed):")
    ch = json.loads((GOV.web_data / "changes.json").read_text())
    acc, cats, funds = budget["accounts"], budget["categories"], budget["funds"]
    codes, units, depts = budget["org"]["codes"], budget["org"]["units"], budget["org"]["departments"]
    rev = cats.index("Revenue")
    with org_codes().open(newline="", encoding="utf-8") as f:
        org_fund = {r["org_code"]: r["fund"] for r in csv.DictReader(f)}
    bad, n_checked = 0, 0

    def series_by(key):
        s = budget["series"][key]
        docs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * len(s["a"])
        return [(a, v, d, p) for a, v, p, d in zip(s["a"], s["v"], s["p"], docs)]

    def schedule(doc_i, label):
        doc = budget["docs"][doc_i]
        m = re.search(r"(\d{4}) (Revised|Proposed)", label)
        yr = m.group(1) if m else re.search(r"(\d{4})", label).group(1)
        figure = "proposed_revised" if m and m.group(2) == "Revised" else "proposed"
        path = next(p for p in processed().glob("staffing_*.csv") if budget_stem(doc) in p.name)
        out = []  # (org, n)
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["fiscal_year"] != yr or r["figure"] != figure:
                    continue
                n = float(r["count"]) if r["count"].strip() else 0.0
                if not n:
                    continue
                org = r["org_code"]
                if org not in codes:
                    near = [c for c in codes if len(c) == len(org) and c[:-1] == org[:-1]]
                    org = near[0]
                out.append((org, n))
        return out

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL {msg}")

    for cid, c in ch["comparisons"].items():
        Sm = c.get("summary")
        if not Sm:
            continue
        F, T = series_by(c["from"]), series_by(c["to"])
        P = c.get("positions")
        if P:
            SF, ST = schedule(P["from_doc"], P["from_label"]), schedule(P["to_doc"], P["to_label"])
            moved = [a for a in P["artifacts"] if a["kind"] == "moved"]
            missing = [a for a in P["artifacts"] if a["kind"] == "missing_schedule"]
        for scope, block in Sm.items():
            fi = None if scope == "all" else funds.index(scope)
            for kind, groups in block.items():
                for g, s in groups.items():
                    g = int(g)
                    name = f"{cid} {scope} {'dept ' + depts[g]['name'] if kind == 'd' else 'bureau ' + units[g]['name']}"
                    in_group = (lambda u: units[u]["dept"] == g) if kind == "d" else (lambda u: u == g)
                    sel = lambda a: acc[a][5] != rev and (fi is None or acc[a][2] == fi) and in_group(codes[acc[a][0].split("-")[0]])
                    net = sum(v for a, v, _d, _p in T if sel(a)) - sum(v for a, v, _d, _p in F if sel(a))
                    n_checked += 1
                    if abs(net - s["net"]) >= 0.5:
                        fail(f"{name}: net {s['net']:+,} vs series {net:+,.0f}")
                    lines = c["lines"]
                    dl = lambda i: (lines[i][4] or 0) - (lines[i][1] or 0)
                    mine = [i for i, ln in enumerate(lines) if sel(ln[0])]
                    for i in s.get("drivers", []):
                        n_checked += 1
                        if i not in mine or dl(i) * s["net"] <= 0:
                            fail(f"{name}: driver line {acc[lines[i][0]][0]} is outside the scope or moves against the net change")
                    if s.get("drivers"):
                        smallest = min(abs(dl(i)) for i in s["drivers"])
                        bigger = [i for i in mine if i not in s["drivers"] and dl(i) * s["net"] > 0 and abs(dl(i)) > smallest]
                        if bigger and len(s["drivers"]) < 3 and any(abs(dl(i)) >= 0.15 * abs(s["net"]) for i in bigger) or \
                                (bigger and len(s["drivers"]) == 3):
                            fail(f"{name}: line {acc[lines[bigger[0]][0]][0]} moves more than a named driver")
                    for ci, v, d, p in s.get("cat_drivers", []):
                        want = sum(vv for a, vv, _d, _p in T if sel(a) and acc[a][5] == ci) - sum(vv for a, vv, _d, _p in F if sel(a) and acc[a][5] == ci)
                        n_checked += 1
                        if abs(want - v) >= 0.5 or v * s["net"] <= 0:
                            fail(f"{name}: category {cats[ci]} {v:+,} vs series {want:+,.0f}")
                        if not any(dd == d and pp == p and acc[a][5] == ci and sel(a) for a, _v, dd, pp in T + F):
                            fail(f"{name}: category {cats[ci]} links to doc {d} p{p}, where none of its lines is")
                    pos = s.get("pos")
                    if pos and P:
                        keep = lambda o: in_group(codes[o]) and (fi is None or org_fund[o] == funds[fi])
                        for side, rows in (("f", SF), ("t", ST)):
                            want = sum(n for o, n in rows if keep(o))
                            n_checked += 1
                            if abs(want - pos[side]) > 0.005:
                                fail(f"{name}: positions[{side}] {pos[side]} vs staffing CSV {want:g}")
                        mi = sum(sum(a["n"].values()) for a in moved if in_group(a["unit"]) and (fi is None or a["fund"] == funds[fi])
                                 and not (in_group(a["from_unit"]) and (fi is None or a["from_fund"] == funds[fi])))
                        mo = sum(sum(a["n"].values()) for a in moved if in_group(a["from_unit"]) and (fi is None or a["from_fund"] == funds[fi])
                                 and not (in_group(a["unit"]) and (fi is None or a["fund"] == funds[fi])))
                        ms = sum(a["n_other"] * (1 if a["side"] == "from" else -1) for a in missing
                                 if in_group(a["unit"]) and (fi is None or a["fund"] == funds[fi]))
                        n_checked += 1
                        if abs(mi - pos["moved_in"]) > 0.005 or abs(mo - pos["moved_out"]) > 0.005 or abs(ms - pos["missing"]) > 0.005:
                            fail(f"{name}: moved/missing {pos['moved_in']}/{pos['moved_out']}/{pos['missing']} vs artifacts {mi:g}/{mo:g}/{ms:g}")
                        if abs((pos["t"] - pos["f"]) - (pos["at"] - pos["af"]) - (mi - mo + ms)) > 0.005:
                            fail(f"{name}: raw change {pos['t'] - pos['f']:+g} - adjusted {pos['at'] - pos['af']:+g} is not moved and missing {mi - mo + ms:+g}")
                    for j in s.get("shifts", []):
                        x = ch["shifts"][j]
                        n_checked += 1
                        touches = in_group(x["from"]["unit"]) or (x.get("to") and in_group(x["to"]["unit"]))
                        if funds[0] not in (x["from_fund"], x["to_fund"]) or not touches:
                            fail(f"{name}: shift {x['from']['label']} does not touch the {primary_fund()} and this group")
        if cid == ch["default"]:
            for g, s in sorted(Sm.get(primary_fund(), {}).get("d", {}).items(), key=lambda kv: int(kv[0])):
                p = s.get("pos") or {}
                drv = [f"{acc[c['lines'][i][0]][1]} {((c['lines'][i][4] or 0) - (c['lines'][i][1] or 0)):+,}" for i in s.get("drivers", [])]
                drv += [f"{cats[ci]} {v:+,}" for ci, v, _d, _p in s.get("cat_drivers", [])]
                print(f"     {depts[int(g)]['name'][:34]:34s} net {s['net']:>+12,}  positions {p.get('f', '-')} -> {p.get('t', '-')}"
                      f"  drivers: {'; '.join(drv) or '-'}" )
    print(f"{'ok  ' if not bad else 'FAIL'} {n_checked} summary figures re-derived from the series and the staffing CSVs")
    return bad


ROUNDING_PER_CELL, ROUNDING_PER_LINE = 5, 0.5


def check_printed(budget: dict) -> int:
    """Printed totals (budget.json `printed`): the site shows each as printed and flags only real gaps.

    For every printed total: the value equals the validation CSV's printed cell (same book, label and page, the
    column the selection rule uses); our sum of the lines it covers, re-added from budget_long (not from
    budget.json's series), equals `sum` and `n`; `flag` is set exactly when the gap is more than rounding ($5 for a
    section, $0.50 per line for a roll-up). Then every total the site can display (all funds, each fund, department,
    bureau and What changed income source, by year, figure and income/spending) is matched to the printed total that covers
    exactly its lines, the way app.js does; those are listed, with every flag that shows."""
    print("\nPrinted totals (shown as printed; flagged only beyond rounding):")
    processed = ROOT / "data" / "processed"
    docs, funds, bureaus = budget["docs"], budget["funds"], budget["bureaus"]
    stem_of = {b["doc"]: b["csv"][len("budget_long_"):-len(".csv")] for b in budget["books"]}
    year_of = {b["doc"]: b["year"] for b in budget["books"]}
    val, csv_rows = {}, {}
    for doc, stem in stem_of.items():
        vp = processed / f"validation_{stem}.csv"
        if vp.exists():
            with vp.open(newline="", encoding="utf-8") as f:
                val[doc] = list(csv.DictReader(f))
        with (processed / f"budget_long_{stem}.csv").open(newline="", encoding="utf-8") as f:
            csv_rows[doc] = [r for r in csv.DictReader(f) if r["source_doc"] == doc]
    bad = 0
    for p in budget["printed"]:
        doc = docs[p["doc"]]
        row = next((r for r in val.get(doc, []) if r["level"] == p["level"] and r["label"] == p["label"] and int(r["source_page"]) == p["page"]), None)
        if row is None:
            print(f"FAIL {doc} p{p['page']} {p['label']!r}: not in the validation CSV")
            bad += 1
            continue
        for key, printed in p["values"].items():
            fy, measure = key.split("|")
            rule = budget["rule"][measure]
            want = next((float(row[c]) for c in (f"printed_{col}_{fy}" for col in rule["columns"]) if (row.get(c) or "").strip()), None)
            if year_of[doc] - int(fy) != rule["book_offset"] or want is None or abs(want - printed) > 0.001:
                print(f"FAIL {doc} p{p['page']} {p['label']!r} {key}: shown {printed} but the CSV prints {want}")
                bad += 1
            col = budget["series"][key]["column"]
            total, n = 0.0, 0
            for r in csv_rows[doc]:
                if r["fiscal_year"] != fy or (r["doc_type"] != col if isinstance(col, str) else r["doc_type"] not in col):
                    continue
                if (r["category"] == "Revenue") != (p["kind"] == "revenue") or not r["amount"].strip() or float(r["amount"]) == 0:
                    continue
                pg = int(r["source_page"])
                if any(r["fund"] == funds[f] and (b == -1 or r["bureau"] == bureaus[b]) and lo <= pg <= hi for f, b, lo, hi in p["m"]):
                    total += float(r["amount"])
                    n += 1
            if abs(total - p["sum"][key]) > 0.001 or n != p["n"][key]:
                print(f"FAIL {doc} p{p['page']} {p['label']!r} {key}: line sum {p['sum'][key]} ({p['n'][key]} lines) but the CSV gives {total} ({n})")
                bad += 1
            tol = ROUNDING_PER_CELL if p["level"] == "section" else max(ROUNDING_PER_CELL, ROUNDING_PER_LINE * n)
            if (abs(total - printed) > tol) != (key in p["flag"]):
                print(f"FAIL {doc} p{p['page']} {p['label']!r} {key}: gap {total - printed:+,.0f} vs rounding {tol:g}, flag {'set' if key in p['flag'] else 'not set'}")
                bad += 1
    n_vals = sum(len(p["values"]) for p in budget["printed"])
    print(f"{'ok  ' if not bad else 'FAIL'} {len(budget['printed'])} printed totals, {n_vals} figures: values match the validation CSVs, line sums and flags re-derived from budget_long")

    # Which displayed totals are printed, and which flags show (app.js totalOf / printedFor).
    acc, org = budget["accounts"], budget["org"]
    rev = budget["categories"].index("Revenue")
    ch_path = ROOT / "web" / "data" / "changes.json"
    wc_keys = {k for c in json.loads(ch_path.read_text())["comparisons"].values() for k in (c["from"], c["to"])} if ch_path.exists() else set()
    shown, flags, calc_scopes = 0, [], Counter()
    for key, s in budget["series"].items():
        sdocs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * len(s["a"])
        R = []
        for i, (a, v, pg, d) in enumerate(zip(s["a"], s["v"], s["p"], sdocs)):
            u = org["codes"][acc[a][0].split("-")[0]]
            R.append({"i": i, "fund": acc[a][2], "bureau": acc[a][4], "rev": acc[a][5] == rev, "p": pg, "d": d,
                      "unit": u, "dept": org["units"][u]["dept"]})
        members = {}
        for j, p in enumerate(budget["printed"]):
            if key in p["values"]:
                members[j] = frozenset(r["i"] for r in R if r["d"] == p["doc"] and r["rev"] == (p["kind"] == "revenue")
                                       and any(r["fund"] == f and (b == -1 or r["bureau"] == b) and lo <= r["p"] <= hi for f, b, lo, hi in p["m"]))
        scopes = defaultdict(list)
        for kind in (True, False):
            K = [r for r in R if r["rev"] == kind]
            def add(name, l):
                if l:
                    scopes[frozenset(r["i"] for r in l)].append(name)
            add("all funds", K)
            for f in {r["fund"] for r in K}:
                add(funds[f], [r for r in K if r["fund"] == f])
                for d in {r["dept"] for r in K}:
                    add(f"{org['departments'][d]['name']} ({funds[f]})", [r for r in K if r["fund"] == f and r["dept"] == d])
                for u in {r["unit"] for r in K}:
                    add(f"{org['units'][u]['name']} ({funds[f]})", [r for r in K if r["fund"] == f and r["unit"] == u])
                if kind and key in wc_keys:  # income sources on What changed (printed revenue groups)
                    for b in {r["bureau"] for r in K if r["fund"] == f}:
                        add(f"income source {bureaus[b]} ({funds[f]})", [r for r in K if r["fund"] == f and r["bureau"] == b])
            for d in {r["dept"] for r in K}:
                add(org["departments"][d]["name"], [r for r in K if r["dept"] == d])
            for u in {r["unit"] for r in K}:
                add(org["units"][u]["name"], [r for r in K if r["unit"] == u])
        for sc, names in scopes.items():
            hits = [j for j, m in members.items() if m == sc]
            if not hits:
                calc_scopes[key] += 1
                continue
            j = min(hits, key=lambda j: (2 if key in budget["printed"][j]["flag"] else 0) + (0 if budget["printed"][j].get("fund") else 1))
            shown += 1
            p = budget["printed"][j]
            if key in p["flag"]:
                flags.append((key, p, names))
    print(f"ok   {shown} displayable totals are printed (shown as printed); {sum(calc_scopes.values())} have no printed total (shown as calculated)")
    seen = set()
    for key, p, names in sorted(flags, key=lambda x: (x[0], x[1]["page"])):
        if (key, id(p)) in seen:
            continue
        seen.add((key, id(p)))
        gap = p["sum"][key] - p["values"][key]
        has = "issue" in p
        print(f"FLAG {key:14s} {docs[p['doc']][:34]:34s} p{p['page']:<4d} {p['label'][:30]:30s} printed {p['values'][key]:>13,.0f} lines {p['sum'][key]:>13,.0f} gap {gap:+,.0f}"
              f"  [{'; '.join(sorted(names))[:80]}]{'' if has else '  -> NOT in known_issues.csv'}")
    print(f"{len(seen)} flags show on the site; {sum('issue' not in p for _, p, _ in flags)} without a reviewed note")
    return bad


def check_projection(budget: dict) -> int:
    """Check 9 (see the module docstring)."""
    pj = budget.get("projection")
    print("\nProjections (multi-year projections book; shown after the newest year, never selectable):")
    processed = ROOT / "data" / "processed"
    have_csv = []
    for path in sorted(processed.glob("budget_long_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["doc_type"] == "projection"]
        if rows:
            have_csv.append((path, rows))
    if not pj:
        newest = budget["newest_year"]
        later = [p.name for p, rows in have_csv if min(int(r["fiscal_year"]) for r in rows) > newest]
        for name in later:
            print(f"FAIL {name} has projection years after {newest} but budget.json has no projection block")
        if not later:
            print("     no projections book after the newest year")
        return len(later)
    bad = 0
    acc, funds, bureaus, cats, docs = budget["accounts"], budget["funds"], budget["bureaus"], budget["categories"], budget["docs"]
    doc = docs[pj["doc"]]
    stem = budget_stem(doc)
    path = processed / f"budget_long_{stem}.csv"
    with path.open(newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r["source_doc"] == doc and r["doc_type"] == "projection"]
    newest = budget["newest_year"]
    # Not selectable: no projection figure in `series`, and every projection year is after the newest year.
    stray = [k for k, s in budget["series"].items() if s["measure"] == "projection" or k.endswith("|projection")]
    early = [k for k, s in pj["series"].items() if s["year"] <= newest]
    for k in stray:
        print(f"FAIL projection figure {k} is in `series` (it would be a selectable year)")
    for k in early:
        print(f"FAIL projection {k} is not after the newest year {newest}")
    bad += len(stray) + len(early)
    if sorted(pj["years"]) != sorted({int(r["fiscal_year"]) for r in rows}) or sorted(pj["series"]) != [f"{y}|projection" for y in sorted(pj["years"])]:
        print(f"FAIL projection years {pj['years']} / series {sorted(pj['series'])} differ from the CSV")
        bad += 1
    if not stray and not early:
        print(f"ok   {', '.join(sorted(pj['series']))} are after {newest} and not in `series`")

    # Totals per fund and kind, and line counts, against the CSV.
    raw, n_raw = defaultdict(float), Counter()
    for r in rows:
        if r["amount"].strip() and float(r["amount"]) != 0:
            k = (f"{r['fiscal_year']}|projection", r["fund"], "revenue" if r["category"] == "Revenue" else "expense")
            raw[k] += float(r["amount"])
            n_raw[k] += 1
    shown, n_shown = defaultdict(float), Counter()
    unmapped = set()
    for key, s in pj["series"].items():
        if s["doc"] != pj["doc"]:
            print(f"FAIL {key}: series doc {s['doc']} is not the projections book")
            bad += 1
        for a, v in zip(s["a"], s["v"]):
            k = (key, funds[acc[a][2]], "revenue" if cats[acc[a][5]] == "Revenue" else "expense")
            shown[k] += v
            n_shown[k] += 1
            if acc[a][0].split("-")[0] not in budget["org"]["codes"]:
                unmapped.add(acc[a][0].split("-")[0])
    for k in sorted(set(raw) | set(shown)):
        ok = abs(raw[k] - shown[k]) < 0.5 and n_raw[k] == n_shown[k]
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {k[0]:16s} {k[1]:30s} {k[2]:8s} shown {shown[k]:>14,.0f} ({n_shown[k]} lines)  csv {raw[k]:>14,.0f} ({n_raw[k]})")
    for o in sorted(unmapped):
        print(f"FAIL projection org code {o} has no org unit ({org_codes().name})")
    bad += len(unmapped)
    if not unmapped:
        print("ok   every projection line maps to an org unit")

    # Printed totals and Surplus/(Deficit), against the validation CSV and re-added from the CSV lines.
    with (processed / f"validation_{stem}.csv").open(newline="", encoding="utf-8") as f:
        val = list(csv.DictReader(f))
    def find(level, label, page):
        return next((r for r in val if r["level"] == level and r["label"] == label and int(r["source_page"]) == page), None)
    nbad = 0
    for p in pj["printed"]:
        fund_name = p.get("fund") or funds[p["m"][0][0]]
        row = find("section", p["label"], p["page"]) if p["level"] == "section" else find("fund", f"{fund_name} / {p['label']}", p["page"])
        if row is None:
            print(f"FAIL p{p['page']} {p['label']!r}: not in the validation CSV")
            nbad += 1
            continue
        for key, printed in p["values"].items():
            fy = key.split("|")[0]
            want = float(row[f"printed_projection_{fy}"])
            total, n = 0.0, 0
            for r in rows:
                if r["fiscal_year"] != fy or not r["amount"].strip() or float(r["amount"]) == 0:
                    continue
                if (r["category"] == "Revenue") != (p["kind"] == "revenue"):
                    continue
                pg = int(r["source_page"])
                if any(r["fund"] == funds[f] and (b == -1 or r["bureau"] == bureaus[b]) and lo <= pg <= hi for f, b, lo, hi in p["m"]):
                    total += float(r["amount"])
                    n += 1
            tol = ROUNDING_PER_CELL if p["level"] == "section" else max(ROUNDING_PER_CELL, ROUNDING_PER_LINE * n)
            errs = []
            if abs(want - printed) > 0.001:
                errs.append(f"shown {printed} but the CSV prints {want}")
            if abs(total - p["sum"][key]) > 0.001 or n != p["n"][key]:
                errs.append(f"line sum {p['sum'][key]} ({p['n'][key]}) but the CSV gives {total} ({n})")
            if (abs(total - printed) > tol) != (key in p["flag"]):
                errs.append(f"gap {total - printed:+,.0f} vs rounding {tol:g}, flag {'set' if key in p['flag'] else 'not set'}")
            for e in errs:
                print(f"FAIL p{p['page']} {p['label']!r} {key}: {e}")
            nbad += bool(errs)
    nflag = sum(len(p["flag"]) for p in pj["printed"])
    print(f"{'ok  ' if not nbad else 'FAIL'} {len(pj['printed'])} printed projection totals: values match the validation CSV, line sums and flags re-derived ({nflag} flagged)")
    bad += nbad
    tot = {(p.get("fund"), p["kind"]): p for p in pj["printed"] if p["level"] == "rollup"}
    for sp in pj["surplus"]:
        fund_name = funds[sp["fund"]]
        row = find("surplus", f"{fund_name} / Surplus/(Deficit) = printed Total Revenue - Total Expense", sp["page"])
        rv, ex = tot.get((fund_name, "revenue")), tot.get((fund_name, "expense"))
        for key, v in sp["values"].items():
            fy = key.split("|")[0]
            ok = row is not None and abs(float(row[f"printed_projection_{fy}"]) - v) < 0.001 and rv and ex \
                and abs(rv["values"][key] - ex["values"][key] - v) <= ROUNDING_PER_CELL
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {key:16s} {fund_name:30s} Surplus/(Deficit) {v:>13,.0f} = printed revenue - expense")
    ap = processed / f"projection_assumptions_{stem}.csv"
    with ap.open(newline="", encoding="utf-8") as f:
        text = " ".join(r["text"].strip() for r in csv.DictReader(f))
    ok = " ".join(a["t"] for a in pj["assumptions"]) == text and all(a["p"] >= 1 for a in pj["assumptions"])
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {len(pj['assumptions'])} assumption lines equal {ap.name}")
    return bad


def budget_stem(doc: str) -> str:
    return doc[:-4] if doc.lower().endswith(".pdf") else doc


def check_position_pairs(budget: dict, ch: dict, staffing_sum: dict, override: dict | None = None) -> int:
    """web/data/positions.json (positions for every pair of position schedules), re-derived from the staffing CSVs:
    each side's all-funds total per class equals the schedule column's sum (unplaced positions included); the
    unplaced count equals the CSV lines whose org code the org chart doesn't have; adjusted = raw minus the positions
    left out for a missing schedule page (moves and relabels net to zero); and each pair that changes.json also has
    is identical to it. `override` replaces the file's data (to show the check catches a wrong number)."""
    print("\nPositions for every pair of schedules (positions.json):")
    path = ROOT / "web" / "data" / "positions.json"
    if override is None and not path.exists():
        print("FAIL web/data/positions.json is missing (run build_dataset.py)")
        return 1
    pos: dict = override if override is not None else json.loads(path.read_text())
    codes, docs, newest = budget["org"]["codes"], budget["docs"], ch["year"]
    csv_cache, bad = {}, 0

    def sched_rows(sid):
        """(class, n, placed) per CSV line of a schedule; class as changes.load_schedule() assigns it."""
        if sid in csv_cache:
            return csv_cache[sid]
        doc = docs[pos["schedules"][sid]["doc"]]
        y, _, m = sid.partition("|")
        col = f"{y}_proposed_revised" if m == "revised" else f"{y}_proposed"
        path = next(p for p in processed().glob("staffing_*.csv") if budget_stem(doc) in p.name)
        with path.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if f"{r['fiscal_year']}_{r['figure']}" == col]
        ftpt = any(r.get("ft_pt") in ("FT", "PT") for r in rows)
        out = []
        for r in rows:
            n = float(r["count"]) if r["count"].strip() else 0.0
            if not n:
                continue
            org = r["org_code"]
            placed = org in codes or len([c for c in codes if len(c) == len(org) and c[:-1] == org[:-1]]) == 1
            out.append(("PT" if ftpt and r["ft_pt"] == "PT" else "FT" if ftpt else "ALL", n, placed))
        csv_cache[sid] = (out, sum(v for (fn, cn), v in staffing_sum.items() if cn == col and budget_stem(doc) in fn))
        return csv_cache[sid]

    sk = lambda k: k if k.startswith(f"{newest}|") else k.split("|")[0]
    n_ok = 0
    for pid, P in pos["pairs"].items():
        t_id, f_id = pid.split("~")
        T = P["totals"]["all"]
        fails = []
        for side, sid, raw, adj in (("from", f_id, "f", "af"), ("to", t_id, "t", "at")):
            rows, col_sum = sched_rows(sid)
            for c in P["classes"]:
                want = sum(n for cl, n, _ in rows if c == "ALL" or cl == c)
                if abs(T[c][raw] - want) > 0.005:
                    fails.append(f"{side} {c} total {T[c][raw]:g} vs staffing CSV {want:g}")
            if abs(sum(T[c][raw] for c in P["classes"]) - col_sum) > 0.005:
                fails.append(f"{side} total {sum(T[c][raw] for c in P['classes']):g} vs staffing CSV sum of counts {col_sum:g}")
            up_csv = sum(n for _, n, placed in rows if not placed)
            up_art = sum(sum(a["n"].values()) for a in P["artifacts"] if a["kind"] == "unplaced" and a["side"] == side)
            if abs(up_csv - up_art) > 0.005:
                fails.append(f"{side} unplaced {up_art:g} vs CSV lines with unknown org codes {up_csv:g}")
            rows_sum = sum(r[3 if side == "from" else 4] for r in P["rows"])
            if abs(rows_sum + up_art - sum(T[c][raw] for c in P["classes"])) > 0.005:
                fails.append(f"{side} bureau rows {rows_sum:g} + unplaced {up_art:g} is not the total")
            other = "to" if side == "from" else "from"
            missing = sum(a["n_other"] for a in P["artifacts"] if a["kind"] == "missing_schedule" and a["side"] == other)
            r_tot, a_tot = sum(T[c][raw] for c in P["classes"]), sum(T[c][adj] for c in P["classes"])
            if abs(a_tot - (r_tot - missing)) > 0.005:
                fails.append(f"{side} adjusted {a_tot:g} is not raw {r_tot:g} - missing schedules {missing:g}")
        for cid, c in ch["comparisons"].items():
            if c.get("positions") and f"{sk(c['to'])}~{sk(c['from'])}" == pid and c["positions"] != P:
                fails.append(f"differs from changes.json {cid}")
        bad += len(fails)
        n_ok += not fails
        for x in fails:
            print(f"FAIL {pid:24s} {x}")
    same = [cid for cid, c in ch["comparisons"].items() if c.get("positions") and pos["pairs"].get(f"{sk(c['to'])}~{sk(c['from'])}") == c["positions"]]
    print(f"{'ok  ' if n_ok == len(pos['pairs']) else 'FAIL'} {n_ok} of {len(pos['pairs'])} pairs ({len(pos['schedules'])} schedules): totals per class = "
          f"staffing CSV sums (unplaced included), adjusted = raw - missing schedules; {len(same)} identical to changes.json ({', '.join(same)})")
    for sid in pos["schedules"]:
        rows, col_sum = sched_rows(sid)
        up = sum(n for _, n, placed in rows if not placed)
        print(f"       {sid:14s} {col_sum:8.2f} positions" + (f", {up:g} under org codes the org chart doesn't have" if up else ""))
    return bad


SPIKE_X, SPIKE_SHARE = 2, 0.05  # keep equal to app.js


def check_spikes(budget: dict) -> int:
    """The same rule as app.js lineSpikes(): along the Actual / Projected line (then the newest year's Revised, else
    Proposed), a line at least SPIKE_X times both neighbours (both above zero) whose jump is at least SPIKE_SHARE of its
    fund's total of that kind that year."""
    acc, funds, cats = budget["accounts"], budget["funds"], budget["categories"]
    ser = budget["series"]
    keys = []
    for y in sorted({s["year"] for s in ser.values()}):
        m = next((x for x in ("actual", "projected") if f"{y}|{x}" in ser), None)
        if m is None and y == budget["newest_year"]:
            m = "revised" if f"{y}|revised" in ser else "proposed" if f"{y}|proposed" in ser else None
        if m:
            keys.append(f"{y}|{m}")

    def lines(k):
        by, tot = defaultdict(float), defaultdict(float)
        for a, v in zip(ser[k]["a"], ser[k]["v"]):
            kind = "revenue" if cats[acc[a][5]] == "Revenue" else "expense"
            if kind == "revenue" and budget["not_income"].get(str(a)) in ("draw", "transfer", "borrowing"):
                continue  # not income (app.js lineSpikes leaves them out the same way)
            by[(kind, acc[a][2], acc[a][0])] += v
            tot[(kind, acc[a][2])] += v
        return by, tot

    L = [lines(k) for k in keys]
    spikes = set()
    print("\nLines far above the years either side (site notes under Totals by Year and on What changed):")
    for i in range(1, len(keys) - 1):
        (a, _), (x, tot), (b, _) = L[i - 1], L[i], L[i + 1]
        for idk, v in sorted(x.items()):
            pa, pb = a.get(idk, 0), b.get(idk, 0)
            if pa <= 0 or pb <= 0:
                continue
            nb = max(pa, pb)
            if v >= SPIKE_X * nb and v - nb >= SPIKE_SHARE * tot[idk[:2]]:
                spikes.add((keys[i], idk[2]))
                print(f"     {keys[i]:16s} {funds[idk[1]]:28s} {idk[0]:8s} {idk[2]:16s} {v:>12,.0f}  (before {pa:,.0f}, after {pb:,.0f}; {(v - nb) / tot[idk[:2]]:.1%} of the fund)")
    bad = 0
    ch = json.loads((GOV.web_data / "changes.json").read_text())
    print("Line notes (notes/line_notes.csv):")
    for n in ch.get("line_notes", []):
        k = f"{n['year']}|{n['figure']}"
        found = k in ser and any(acc[a][0] == n["account"] for a in ser[k]["a"])
        bad += not found
        print(f"{'ok  ' if found else 'FAIL'} {k:16s} {n['account']:16s} {'matches a listed line' if (k, n['account']) in spikes else 'no listed line (shown only if one appears)'}"
              + ("" if found else "  (no such line in that series)"))
    return bad


def checked_ref_ids(gov) -> set:
    """The ref_ids of a government's meeting moments that carry a `checked` date (notes/meeting_refs.csv). A row with no
    checked date is a draft, and nothing the site shows may rest on one: a `source_ref` in a hand file must name one of
    these."""
    return {r["ref_id"].strip() for r in check_meeting_refs.read(gov.notes / check_meeting_refs.REFS) if (r.get("checked") or "").strip()}


def source_ref_problem(ref: str, checked: set, gov) -> str | None:
    """Why a `source_ref` cannot stand, or None when it names a checked moment the site will render. It cannot stand when: the government's meeting_refs feature resolves off (scripts/build_meetings.py
    writes no meetings.json, so the front end would show a reference with no source); the id is unknown; the row is a
    draft; or the row is a resident's statement (a resident is cited only through the staff or official row of the same
    meeting that `confirms` it, and that row is the citation)."""
    import build_meetings
    if not build_meetings.writes_file(gov):
        return (f"source_ref {ref!r} cannot be cited: features.meeting_refs is off or mapping/meetings.csv is missing, "
                f"so no meetings.json is written and the reference would show with no source")
    rows = check_meeting_refs.read(gov.notes / check_meeting_refs.REFS)
    known = {r["ref_id"].strip() for r in rows}
    if ref not in known:
        return f"source_ref {ref!r} is not a ref_id in notes/meeting_refs.csv"
    if ref not in checked:
        return f"source_ref {ref!r} is a draft (no checked date in notes/meeting_refs.csv): only a checked moment may be cited"
    row = next(r for r in rows if r["ref_id"].strip() == ref)
    if (row.get("speaker_kind") or "").strip() == "resident":
        by = [r["ref_id"].strip() for r in rows if (r.get("confirms") or "").strip() == ref
              and (r.get("speaker_kind") or "").strip() in check_meeting_refs.SPEAKERS_WHO_CONFIRM]
        by.sort(key=lambda i: i not in checked)
        return (f"source_ref {ref!r} is a resident's statement: cite the staff or official row that confirms it "
                + (f"({by[0]!r}) instead" if by else "(none exists yet in notes/meeting_refs.csv; add one with `confirms` set to this id)"))
    return None


def json_diffs(got, want, path: str = "", out: list[str] | None = None) -> list[str]:
    """Where a built file differs from the JSON its hand CSV implies, as `where: JSON x, CSV y` lines (at most 8)."""
    out = [] if out is None else out
    if len(out) >= 8:
        return out
    if isinstance(got, dict) and isinstance(want, dict):
        for k in sorted(set(got) | set(want)):
            json_diffs(got.get(k), want.get(k), f"{path}.{k}" if path else k, out)
    elif isinstance(got, list) and isinstance(want, list):
        if len(got) != len(want):
            out.append(f"{path}: {len(got)} in the JSON, {len(want)} from the CSV")
        else:
            for i, (g, w) in enumerate(zip(got, want)):
                json_diffs(g, w, f"{path}[{i}]", out)
    elif got != want:
        out.append(f"{path}: JSON {got!r}, CSV {want!r}")
    return out


def check_presented_projection(gov) -> int:
    """The government's own presented forecast (scripts/build_presented_projection.py) against notes/presented_projection.csv.

    The years run strictly increasing and consecutive (a forecast with a hole in it would draw a line across a year
    the presentation never showed); every row's printed revenue minus its printed expenditures equals its printed net;
    every row cites one moment, a `kind: shown` row of notes/meeting_refs.csv with a `checked` date (a forecast rests
    on a slide, so an unchecked one — or a spoken statement, which is not a printed forecast — cannot carry it), and
    the government's meeting_refs feature is on (scripts/build_meetings.py writes meetings.json, so the link renders);
    and web/<data_path>/presented_projection.json holds exactly what the builder reads from the CSV. A government with
    no notes/presented_projection.csv passes with nothing to check: the feature is optional, and a file left behind
    for a government that dropped its CSV fails."""
    import build_presented_projection as bpp
    import govconfig as gc
    path = gov.web_data / bpp.OUT
    print("\nPresented forecast (notes/presented_projection.csv, web/<data_path>/presented_projection.json):")
    rows = bpp.read(gov.notes / bpp.CSV)
    if not rows:
        if path.exists():
            print(f"FAIL presented forecast: {gc.rel(path)} exists, but the government keeps no "
                  f"{gc.rel(gov.notes / bpp.CSV)}")
            return 1
        print("ok   no presented forecast")
        return 0
    bad = 0

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL presented forecast: {msg}")

    mode = (gov["features"] or {}).get(bpp.FEATURE) or "off"
    if mode == "off":
        if path.exists():
            fail(f"{gc.rel(path)} exists, but features.{bpp.FEATURE} is off (the build writes no file)")
        else:
            print(f"ok   features.{bpp.FEATURE} is off: the {len(rows)} row(s) in {gc.rel(gov.notes / bpp.CSV)} are "
                  f"not shown")
        return bad

    parsed = []
    for i, r in enumerate(rows, start=2):
        where = f"notes/{bpp.CSV} line {i}"
        try:
            parsed.append((where, int(r["year"]), int(r["revenue"]), int(r["expenditures"]), int(r["net"]),
                           (r.get("source_ref") or "").strip()))
        except (KeyError, ValueError):
            fail(f"{where}: a figure is not a whole number ({r.get('year')!r}, {r.get('revenue')!r}, "
                 f"{r.get('expenditures')!r}, {r.get('net')!r})")
    if not parsed:
        return bad

    # The years: strictly increasing, consecutive, and one row each.
    for i, (where, y, *_rest) in enumerate(parsed):
        if i:
            before = parsed[i - 1][1]
            if y == before:
                fail(f"{where}: {y} is listed twice")
            elif y != before + 1:
                fail(f"{where}: {y} does not follow {before}; the forecast's years run consecutively")
    if len(parsed) > 1:
        print(f"ok   years {parsed[0][1]}-{parsed[-1][1]}, {len(parsed)} in a row"
              if all(b[1] == a[1] + 1 for a, b in zip(parsed, parsed[1:])) else
              f"     years {', '.join(str(p[1]) for p in parsed)}")

    # The arithmetic the presentation printed: revenue - expenditures = net.
    for where, y, rev, exp, net, _ref in parsed:
        ok = rev - exp == net
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {y}: revenue {rev:>14,} - expenditures {exp:>14,} = {rev - exp:>14,}, "
              f"printed net {net:>14,}" + ("" if ok else f"  ({where})"))

    # The moment: one, a checked slide, in a government whose meetings.json the build writes.
    refs = {p[5] for p in parsed}
    if len(refs) != 1:
        fail(f"the rows cite {len(refs)} meeting moments ({', '.join(sorted(refs)) or 'none'}); one forecast was "
             f"shown at one moment")
    else:
        ref = next(iter(refs))
        why = source_ref_problem(ref, checked_ref_ids(gov), gov)
        if why:
            fail(why)
        else:
            row = next(r for r in check_meeting_refs.read(gov.notes / check_meeting_refs.REFS)
                       if (r.get("ref_id") or "").strip() == ref)
            if (row.get("kind") or "").strip() != "shown":
                fail(f"source_ref {ref!r} is a {(row.get('kind') or 'no kind')!r} moment, but a presented forecast "
                     f"was on screen: it must name a `kind: shown` row")
            else:
                print(f"ok   source_ref {ref}: a checked slide ({row.get('checked')})")

    # The site's file: exactly what the builder reads from the CSV. (features.presented_projection is not off here: the
    # block above returned for that.)
    try:
        want = bpp.build(gov)
    except govconfig.ConfigError as e:   # a file the builder refuses (a year twice, two moments): say it, don't crash
        fail(f"the builder cannot read the CSV: {e}")
        want = None
    if want is None:
        return bad
    if not path.exists():
        fail(f"the build wrote no {gc.rel(path)} (run scripts/build_dataset.py, or "
             f"scripts/build_presented_projection.py --gov)")
    else:
        diffs = json_diffs(json.loads(path.read_text(encoding="utf-8")), want)
        for d in diffs:
            fail(f"presented_projection.json differs from the CSV, {d}")
        if not diffs:
            print(f"ok   presented_projection.json: {len(want['years'])} years, every figure the CSV holds")
    return bad


def page_numbers(gov, doc: str, page: int) -> set[str]:
    """The comma-formatted whole-dollar figures a page of a PDF prints (whitespace removed), so a check can see that a
    printed total is the one the page shows."""
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(str(gov.source_path(doc))) as pdf:
        text = pdf[page - 1].get_textpage().get_text_range()
    return set(re.findall(r"\d{1,3}(?:,\d{3})+", text))


def check_bond_schedule(gov) -> int:
    """The government's audited bond schedule (scripts/build_bond_schedule.py) against notes/bond_schedule.csv.

    The periods run in ascending order — a single year, a band of years as `YYYY-YYYY`, then the report's own TOTAL
    row last — and no period overlaps the one before it; every row's printed principal plus its printed interest
    equals its printed total; the period rows add to the TOTAL row in all three columns, and the TOTAL row reads as
    printed on the page the rows cite (its three figures appear there); the cited report is under the government's
    sources/ and the cited page is one of its pages; and web/<data_path>/bond_schedule.json holds exactly what the
    builder reads from the CSV. A government with no notes/bond_schedule.csv passes with nothing to check."""
    import build_bond_schedule as bbs
    import govconfig as gc
    path = gov.web_data / bbs.OUT
    print("\nBond schedule (notes/bond_schedule.csv, web/<data_path>/bond_schedule.json):")
    rows = bbs.read(gov.notes / bbs.CSV)
    if not rows:
        if path.exists():
            print(f"FAIL bond schedule: {gc.rel(path)} exists, but the government keeps no "
                  f"{gc.rel(gov.notes / bbs.CSV)}")
            return 1
        print("ok   no bond schedule")
        return 0
    bad = 0

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL bond schedule: {msg}")

    mode = (gov["features"] or {}).get(bbs.FEATURE) or "off"
    if mode == "off":
        if path.exists():
            fail(f"{gc.rel(path)} exists, but features.{bbs.FEATURE} is off (the build writes no file)")
        else:
            print(f"ok   features.{bbs.FEATURE} is off: the {len(rows)} row(s) in {gc.rel(gov.notes / bbs.CSV)} are "
                  f"not shown")
        return bad

    periods, total, docs, pages = [], None, set(), set()
    sinking_total = None
    for i, r in enumerate(rows, start=2):
        where = f"notes/{bbs.CSV} line {i}"
        doc, page = (r.get("source_doc") or "").strip(), (r.get("source_page") or "").strip()
        docs.add(doc)
        pages.add(page)
        try:
            figures = {c: int(r[c]) for c in bbs.COLUMNS}
        except (KeyError, ValueError):
            fail(f"{where}: a figure is not a whole number ({r.get('principal')!r}, {r.get('interest')!r}, "
                 f"{r.get('total')!r})")
            continue
        period = (r.get("period") or "").strip()
        if period == bbs.TOTAL:
            if total is not None:
                fail(f"{where}: a second TOTAL row (the report prints one)")
            total = figures
            sink = (r.get("sinking") or "").strip()
            if sink:
                try:
                    sinking_total = int(sink)
                except ValueError:
                    fail(f"{where}: sinking {sink!r} is not a whole number")
            continue
        if (r.get("sinking") or "").strip():
            fail(f"{where}: {period} carries a sinking-fund deposit; the report prints it once, under the TOTAL row")
        if total is not None:
            fail(f"{where}: {period} follows the TOTAL row; the TOTAL row is the last row")
        match = re.fullmatch(r"(\d{4})(?:-(\d{4}))?", period)
        if not match:
            fail(f"{where}: period {period!r} is not a year, a band of years (YYYY-YYYY) or TOTAL")
            continue
        first, last = int(match.group(1)), int(match.group(2) or match.group(1))
        if last < first:
            fail(f"{where}: period {period!r} ends ({last}) before it starts ({first})")
        periods.append((where, period, first, last, figures))
        ok = figures["principal"] + figures["interest"] == figures["total"]
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {period:>10s}: principal {figures['principal']:>14,} + interest "
              f"{figures['interest']:>14,} = {figures['principal'] + figures['interest']:>14,}, printed total "
              f"{figures['total']:>14,}")

    # Ascending, and no period runs into the one before it.
    for i in range(1, len(periods)):
        where, period, first, _last, _f = periods[i]
        _w, before, _bf, blast, _bfig = periods[i - 1]
        if first <= blast:
            fail(f"{where}: {period} starts at {first}, but {before} runs through {blast} (the periods ascend without "
                 f"overlapping)")

    if total is None:
        fail(f"notes/{bbs.CSV}: no TOTAL row (the report's own total is carried in `total`)")
    else:
        ok = total["principal"] + total["interest"] == total["total"]
        bad += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {'TOTAL':>10s}: principal {total['principal']:>14,} + interest "
              f"{total['interest']:>14,} = {total['principal'] + total['interest']:>14,}, printed total "
              f"{total['total']:>14,}")
    if total is not None and periods:
        for c in bbs.COLUMNS:
            got = sum(p[4][c] for p in periods)
            ok = got == total[c]
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {len(periods)} periods add to {got:>14,} {c}, printed TOTAL "
                  f"{total[c]:>14,}")
    if sinking_total is not None:
        # The deposit into sinking funds the report prints under its TOTAL line: a separate figure, held to repay
        # bonds, never added to the principal or the interest above.
        print(f"ok   {'SINKING':>10s}: deposits into sinking funds {sinking_total:>14,} (not part of the debt service "
              f"above)")

    # The report and its page, and the TOTAL row as the page prints it.
    if len(docs) != 1 or not next(iter(docs), ""):
        fail(f"the rows cite {len(docs)} documents ({', '.join(sorted(docs)) or 'none'}); one report prints the "
             f"schedule")
    if len(pages) != 1 or not next(iter(pages), "").isdigit():
        fail(f"the rows cite {len(pages)} pages ({', '.join(sorted(pages)) or 'none'}); the schedule prints on "
             f"one page")
    if len(docs) == 1 and len(pages) == 1 and next(iter(pages), "").isdigit():
        doc, page = next(iter(docs)), int(next(iter(pages)))
        n = check_meeting_refs.page_count(gov, doc)
        if n is None:
            fail(f"{doc} is not under {gc.rel(gov.sources)}")
        elif not 1 <= page <= n:
            fail(f"page {page} is not a page of {doc} ({n} pages)")
        elif total is not None:
            printed = page_numbers(gov, doc, page)
            missing = [f"${total[c]:,}" for c in bbs.COLUMNS if f"{total[c]:,}" not in printed]
            ok = not missing
            bad += not ok
            print(f"{'ok  ' if ok else 'FAIL'} {doc} p.{page}: the TOTAL row prints there"
                  + ("" if ok else f" — not found: {', '.join(missing)}"))
            if sinking_total is not None:
                ok = f"{sinking_total:,}" in printed
                bad += not ok
                print(f"{'ok  ' if ok else 'FAIL'} {doc} p.{page}: the sinking-fund line prints there"
                      + ("" if ok else f" — not found: ${sinking_total:,}"))

    # The site's file: exactly what the builder reads from the CSV. (features.bond_schedule is not off here: the block
    # above returned for that.)
    try:
        want = bbs.build(gov)
    except Exception as e:      # a file the builder refuses (two TOTAL rows, two documents): say it, don't crash
        fail(f"the builder cannot read the CSV: {e}")
        want = None
    if want is None:
        return bad
    if not path.exists():
        fail(f"the build wrote no {gc.rel(path)} (run scripts/build_dataset.py, or "
             f"scripts/build_bond_schedule.py --gov)")
    else:
        diffs = json_diffs(json.loads(path.read_text(encoding="utf-8")), want)
        for d in diffs:
            fail(f"bond_schedule.json differs from the CSV, {d}")
        if not diffs:
            print(f"ok   bond_schedule.json: {len(want['years'])} periods and the TOTAL row, every figure the CSV "
                  f"holds")
    return bad


def check_pay_categories(budget: dict, gov=None) -> int:
    """Every category the kind names as pay and benefits (kinds/<kind>.yaml `pay_categories`) is one this government's
    budget prints: a misspelt or renamed one would drop out of the Overview's Staff summary with nothing to show it."""
    gov = gov or GOV
    from govconfig import load_kind
    names = load_kind(gov.kind).get("pay_categories") or []
    missing = [n for n in names if n not in budget["categories"]]
    for n in missing:
        print(f"FAIL pay_categories: {n!r} is not a category in budget.json (kinds/{gov.kind}.yaml)")
    if names and not missing:
        print(f"ok   {len(names)} pay categories are in the data")
    return len(missing)


def check_search_words(budget: dict, gov=None) -> int:
    """Every `lines` phrase the search box's everyday words point at (kinds/<kind>.yaml `search_words`) is in the name of
    at least one budget line this government prints, so a reader's word never leads to nothing."""
    gov = gov or GOV
    from govconfig import load_kind
    phrases = [e["lines"] for e in load_kind(gov.kind).get("search_words") or [] if e.get("lines")]
    names = {a[1].lower() for a in budget["accounts"]}
    missing = [p for p in phrases if not any(p in n for n in names)]
    for p in missing:
        print(f"FAIL search_words: no budget line is named {p!r} (kinds/{gov.kind}.yaml)")
    if phrases and not missing:
        print(f"ok   {len(phrases)} search word line name(s) are in the data")
    return len(missing)


def check_change_notes(budget: dict, gov=None) -> int:
    """Hand-kept notes about one pair of figures (budget.json `change_notes`, notes/change_notes.csv): each note's
    pair of years and figures exists in `series` (a blank figure means any figure for that year), its placement's
    target resolves (a department slug, a department/bureau slug, or a fund name, and none for home/changes/tax),
    and its source, where it has one, is a document in `docs` with a page from 1. A note's `source_ref` (`ref` in the
    JSON) names a checked meeting moment of the same government: an unknown id or a draft fails."""
    gov = gov or GOV
    checked = checked_ref_ids(gov) if gov is not None else set()
    notes = budget.get("change_notes", [])
    series, funds, docs = budget["series"], budget["funds"], budget["docs"]
    dept_slugs = [d["slug"] for d in budget["org"]["departments"]]
    unit_dept = {u["slug"]: u["dept"] for u in budget["org"]["units"]}
    print("\nChange notes (notes/change_notes.csv):")
    bad, counts = 0, Counter()

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL {msg}")

    for n in notes:
        placement = n["placement"]
        counts[placement] += 1
        where = f"{n['to_year']}|{n['to_figure'] or '*'}:{n['from_year']}|{n['from_figure'] or '*'} {placement}"
        for year, figure in ((n["to_year"], n["to_figure"]), (n["from_year"], n["from_figure"])):
            if figure:
                ok = f"{year}|{figure}" in series
                want = f"{year}|{figure}"
            else:
                ok = any(str(s["year"]) == str(year) for s in series.values())
                want = f"{year}|any figure"
            if not ok:
                fail(f"{where}: no series for {want}")
        target = n["target"]
        if placement in ("home", "changes", "tax"):
            if target:
                fail(f"{where}: target must be empty, got {target!r}")
        elif placement == "department":
            if target not in dept_slugs:
                fail(f"{where}: no department with slug {target!r}")
        elif placement == "bureau":
            dept, _, unit = target.partition("/")
            if dept not in dept_slugs:
                fail(f"{where}: no department with slug {dept!r}")
            elif unit not in unit_dept:
                fail(f"{where}: no bureau with slug {unit!r}")
            elif unit_dept[unit] != dept_slugs.index(dept):
                fail(f"{where}: {unit!r} is not in {dept!r}")
        elif placement == "fund":
            if target not in funds:
                fail(f"{where}: no fund named {target!r}")
        else:
            fail(f"{where}: unknown placement {placement!r}")
        if "d" in n or "p" in n:
            if not (0 <= n.get("d", -1) < len(docs)) or n.get("p", 0) < 1:
                fail(f"{where}: source page {n.get('d')}/{n.get('p')} is outside docs")
        if n.get("ref"):
            if gov is None:
                fail(f"{where}: source_ref {n['ref']!r} cannot be checked (no government)")
            elif (why := source_ref_problem(n["ref"], checked, gov)):
                fail(f"{where}: {why}")
    parts = [f"{counts[p]} {p}" for p in ("home", "changes", "tax", "department", "bureau", "fund") if counts[p]]
    cited = sum(1 for n in notes if n.get("ref"))
    print(f"{len(notes)} change notes" + (": " + ", ".join(parts) if parts else "") + (f"; {cited} cite a meeting moment" if cited else ""))
    return bad


FAMILY_CHECKS = {"xposition_rows": "check_county", "pde2028": "check_school"}   # as build_dataset.py FAMILY_BUILDERS


def check_audited(budget: dict) -> int:
    """budget.json `audited` (scripts/build_audited.py), recomputed from the audited report's processed CSVs:

    1. every row of every actuals_acfr_<year>.csv appears once in `audited.lines`, with the same amounts and page;
    2. per year, the schedule's lines add to its printed sources and uses totals, every column, within $5;
    3. every spending line is one hand row of mapping/audit_lines.csv (with the same codes) and its units are org units;
    4. per year, the balance-sheet lines other than the total add to Total Fund Balance;
    5. every document named is a file under the government's sources.

    A government whose audited reports print a uses page but whose budget.json has no `audited` block fails."""
    gov = GOV
    audited = budget.get("audited")
    print("\nAudited figures (budget.json `audited`):")
    books = gov.books_of("audited_report")
    prints_uses = any(s.get("uses_page") for cfg in books.values() for s in cfg.get("schedules") or [])
    if audited is None:
        if prints_uses:
            print("FAIL the audited reports print a uses page but budget.json has no `audited` block")
            return 1
        print("ok   no audited figures")
        return 0

    bad = 0

    def fail(msg: str) -> None:
        nonlocal bad
        bad += 1
        print(f"FAIL {msg}")

    def cell(text: str) -> int | None:
        text = (text or "").strip()
        return int(text) if text else None

    def usd(value) -> str:
        return "blank" if value is None else f"{value:,}"

    fund, years, lines = audited["fund"], audited["years"], audited["lines"]
    docs = budget["docs"]
    doc_of: dict = {}
    for i, name in enumerate(docs):
        doc_of.setdefault(name, i)
    by_key = defaultdict(list)
    for ln in lines:
        by_key[(ln["year"], ln["section"], ln["row_type"], ln["heading"], ln["line"])].append(ln)

    # 1. Every processed row, once, with the same amounts and page.
    at = bad
    rows = 0
    for year in years:
        path = processed() / f"actuals_acfr_{year}.csv"
        if not path.exists():
            fail(f"{path.name} is missing (the audited report's schedule for {year})")
            continue
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["fund"] != fund:
                    continue
                rows += 1
                key = (year, r["section"], r["row_type"], r["heading"], r["line"])
                got = by_key.get(key, [])
                if len(got) != 1:
                    fail(f"{key}: {len(got)} audited lines for one printed row (one expected)")
                    continue
                ln = got[0]
                want = {"o": cell(r["original"]), "f": cell(r["final"]), "a": cell(r["actual"]),
                        "var": cell(r["variance"])}
                have = {k: ln.get(k) for k in want}
                if have != want:
                    fail(f"{key}: amounts {have} but the CSV has {want}")
                if ln["doc"] != doc_of.get(r["source_doc"]) or ln["p"] != int(r["source_page"]):
                    fail(f"{key}: page {ln['doc']}/{ln['p']} but the CSV says {r['source_doc']} "
                         f"p{r['source_page']}")
    if len(lines) != rows:
        fail(f"{len(lines)} audited lines for {rows} printed rows")
    if bad == at:
        print(f"ok   {rows} audited report rows, each once, with its amounts and page")

    # 2. The schedule's lines add to its printed sources and uses totals, every column.
    at = bad
    for year in years:
        for section, parts in (("sources", ("revenue", "transfer_in")), ("uses", LINE_SECTIONS)):
            totals = [ln for ln in lines if ln["year"] == year and ln["section"] == section
                      and ln["row_type"] == "total"]
            if len(totals) != 1:
                fail(f"{year}: {len(totals)} printed {section} total lines (one expected)")
                continue
            for col in ("o", "f", "a", "var"):
                added = sum(ln[col] for ln in lines if ln["year"] == year and ln["row_type"] == "line"
                            and ln["section"] in parts and ln[col] is not None)
                printed = totals[0][col]
                if printed is None or abs(added - printed) > TOLERANCE:
                    fail(f"{year} {section} {col}: the lines add to {usd(added)}, the total prints {usd(printed)}")
    if bad == at:
        print(f"ok   {len(years)} years: the lines add to the printed sources and uses totals, every column "
              f"(within ${TOLERANCE})")

    # 3. Every spending line is one hand row, and its codes and units are the org chart's.
    at = bad
    line_file = gov.mapping / "audit_lines.csv"
    ok_file = line_file.exists()
    if not ok_file:
        fail("mapping/audit_lines.csv is missing (the audit line to org code crosswalk)")
    mapping = load_mapping(line_file) if ok_file else {}
    org = budget["org"]
    spending = [ln for ln in lines if ln["section"] in LINE_SECTIONS and ln["row_type"] == "line"]
    for ln in (spending if ok_file else []):
        key = (ln["heading"], ln["line"])
        hand = [h for _n, h in mapping.get(key, []) if applies(h, ln["year"])]
        if len(hand) != 1:
            fail(f"{ln['year']} {key}: {len(hand)} hand rows in mapping/audit_lines.csv (one expected)")
            continue
        codes = codes_of(hand[0])
        if list(ln.get("codes") or []) != codes:
            fail(f"{ln['year']} {key}: codes {ln.get('codes')} but the hand file says {codes}")
        missing = [c for c in codes if c not in org["codes"]]
        if missing:
            fail(f"{ln['year']} {key}: org code(s) {', '.join(missing)} have no org unit")
        units = sorted({org["codes"][c] for c in codes if c in org["codes"]})
        got = ln.get("units") or []
        if any(not (isinstance(u, int) and 0 <= u < len(org["units"])) for u in got):
            fail(f"{ln['year']} {key}: units {got} are not org.units indices")
        elif got != units:
            fail(f"{ln['year']} {key}: units {got} but its codes give {units}")
    if bad == at:
        print(f"ok   {len(spending)} spending lines, each one hand row with its codes and org units")

    # 4. The balance-sheet lines add to Total Fund Balance, every year.
    at = bad
    balance = audited.get("balance") or []
    by_year = defaultdict(list)
    for b in balance:
        by_year[b["year"]].append(b)
    for year, got in sorted(by_year.items()):
        totals = [b for b in got if b.get("total")]
        if len(totals) != 1:
            fail(f"{year}: {len(totals)} {BALANCE_TOTAL_LINE} rows (one expected)")
            continue
        added = sum(b["v"] for b in got if not b.get("total") and b["v"] is not None)
        if totals[0]["v"] is None or abs(added - totals[0]["v"]) > TOLERANCE:
            fail(f"{year}: the balance lines add to {usd(added)}, {BALANCE_TOTAL_LINE} prints "
                 f"{usd(totals[0]['v'])}")
    if bad == at:
        print(f"ok   {len(by_year)} years: the balance-sheet lines add to {BALANCE_TOTAL_LINE} (within ${TOLERANCE})")

    # 5. Every document named is in `docs` and is a file under the government's sources.
    at = bad
    used = sorted({s["doc"] for s in audited["sources"]} | {ln["doc"] for ln in lines}
                  | {b["doc"] for b in balance})
    for d in used:
        if not (isinstance(d, int) and 0 <= d < len(docs)):
            fail(f"doc index {d} is outside budget.json `docs`")
        elif not gov.source_path(docs[d]).exists():
            fail(f"{docs[d]}: no such file under the government's sources")
    if bad == at:
        print(f"ok   {len(used)} documents, each a file under the government's sources")

    return bad


def main() -> int:
    import argparse
    import govconfig
    ap = argparse.ArgumentParser(description="Check the dashboard JSON against the processed CSVs.")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--all", action="store_true", help="check every government in site.yaml; fails if any fails")
    ap.add_argument("--entity", choices=[govconfig.government(g)["route"] for g in govconfig.published_governments()],
                    help="old name for --gov: a published government's route (governments/<id>/government.yaml)")
    ap.add_argument("--data", type=Path, default=None,
                    help="check the JSON in this folder instead of web/<data_path> (a build_dataset.py --out folder; "
                         "only for a family check that takes it)")
    args = ap.parse_args()
    if args.all:
        if args.gov or args.entity or args.data:
            ap.error("--all checks every government; leave out --gov/--entity/--data")
        failed = []
        for gid in govconfig.published_governments():
            print(f"== {gid}")
            if check_one(govconfig.government(gid)):
                failed.append(gid)
        print(f"--all: {len(govconfig.published_governments()) - len(failed)} government(s) passed"
              + (f"; FAILED: {', '.join(failed)}" if failed else ""))
        return 1 if failed else 0
    gov_id = args.gov or (govconfig.government_by_route(args.entity).id if args.entity else None)
    return check_one(govconfig.resolve_government(gov_id), args.data)


def check_capital(gov) -> int:
    """The capital page's JSON against the reader's CSV: every project's years vs its printed total, every fund and
    department block vs its printed total, the plan total vs its funds, and every cited page inside the PDF.

    A government with no capital plan prints a zero count and passes: the module is optional."""
    path = gov.web_data / "capital.json"
    if not path.exists():
        print("capital: no plan for this government")
        return 0
    plan = json.loads(path.read_text(encoding="utf-8"))
    failures = 0
    proj = plan["projects"]
    # The reader's CSV is the record: the JSON is a view of it, so every figure is checked against the file, not
    # against itself.
    import build_capital
    plans = build_capital.books(gov)
    if not plans:
        print("FAIL capital: capital.json exists but no book YAML names layout_family capital_matrix")
        return 1
    stem = Path(plans[0]["source_doc"]).stem
    from_csv = {}
    for r in csv.DictReader((processed() / f"capital_projects_{stem}.csv").open(newline="", encoding="utf-8")):
        from_csv.setdefault((r["fund"], r["department"], int(r["line"])), {})[int(r["fiscal_year"])] = float(r["amount"])
    for p in proj:
        row = from_csv.get((p["fund"], p["department"] or "", p["print"]["line"]))
        if row is None:
            print(f"FAIL capital project {p['title'][:50]}: no row in the CSV")
            failures += 1
            continue
        for a in p["amounts"]:
            if abs((a["v"] or 0) - row.get(a["y"], 0)) > 0.005:
                print(f"FAIL capital project {p['title'][:50]} {a['y']}: json {a['v']:,.0f} vs csv "
                      f"{row.get(a['y'], 0):,.0f}")
                failures += 1
    bad = [p for p in proj if abs(sum(a["v"] or 0 for a in p["amounts"]) - p["total"]) > 5]
    for p in bad[:10]:
        print(f"FAIL capital project {p['title'][:50]}: years {sum(a['v'] or 0 for a in p['amounts']):,.0f} "
              f"vs printed {p['total']:,.0f}")
    failures += len(bad)
    for level, rows, pick in (
            ("fund", plan["funds"], lambda r, p: p["fund"] == r["name"]),
            ("department", plan["departments"],
             lambda r, p: p["fund"] == r["fund"] and p["department"] == r["name"])):
        for r in rows:
            members = [p for p in proj if pick(r, p)]
            for i, y in enumerate(r["years"]):
                shown = sum((p["amounts"][i]["v"] or 0) for p in members)
                tol = 0.5 * max(1, len(members))
                if abs(shown - (y["v"] or 0)) > tol:
                    print(f"FAIL capital {level} {r['name']} {y['y']}: projects {shown:,.0f} vs printed "
                          f"{y['v']:,.0f} (tol {tol:,.0f})")
                    failures += 1
    fund_total = sum(f["total"] for f in plan["funds"])
    if plan["plan"].get("total") is not None and abs(fund_total - plan["plan"]["total"]) > 2:
        print(f"FAIL capital plan total: funds {fund_total:,.0f} vs printed {plan['plan']['total']:,.0f}")
        failures += 1
    # The printed section totals against the reader's totals file, year by year.
    totals_csv = {}
    for r in csv.DictReader((processed() / f"capital_totals_{stem}.csv").open(newline="", encoding="utf-8")):
        key = (r["level"], r["label"], r["fund"], r["department"])
        totals_csv.setdefault(key, {})[int(r["fiscal_year"])] = float(r["amount"])
    for level, rows in (("fund", plan["funds"]), ("department", plan["departments"])):
        for b in rows:
            row = next((v for k, v in totals_csv.items()
                        if k[0] == level and k[2] == b["fund"]
                        and (level == "fund" or k[1] == b["name"])), None)
            if row is None:
                print(f"FAIL capital {level} {b['name']}: no printed total in the CSV")
                failures += 1
                continue
            for a in b["years"]:
                if abs((a["v"] or 0) - row.get(a["y"], 0)) > 0.005:
                    print(f"FAIL capital {level} {b['name']} {a['y']}: json {a['v']:,.0f} vs csv "
                          f"{row.get(a['y'], 0):,.0f}")
                    failures += 1
    # The bond issues behind the plan: every row's principal against the notice's table, and the slice it says this plan
    # spends against the financing row it names (a label that matches nothing shows no slice on the page, silently).
    bond_rows = list(csv.DictReader((gov.mapping / "capital_bonds.csv").open(newline="", encoding="utf-8"))) \
        if (gov.mapping / "capital_bonds.csv").exists() else []
    fin_labels = {f["label"]: f["v"] for f in (plan.get("financing") or [])}
    shown_bonds = plan.get("bonds") or []
    if len(shown_bonds) != len(bond_rows):
        print(f"FAIL capital bonds: {len(shown_bonds)} in the JSON, {len(bond_rows)} in capital_bonds.csv")
        failures += 1
    for b, r in zip(shown_bonds, bond_rows):
        if abs(b["principal"] - float(r["principal"] or 0)) > 0.005:
            print(f"FAIL capital bond {b['series']}: json principal {b['principal']:,.0f} vs csv "
                  f"{float(r['principal'] or 0):,.0f}")
            failures += 1
        label = (r.get("plan_label") or "").strip()
        if label and label not in fin_labels:
            print(f"FAIL capital bond {b['series']}: plan_label {label!r} matches no financing row")
            failures += 1
        elif label and abs((b.get("plan_v") or 0) - fin_labels[label]) > 0.005:
            print(f"FAIL capital bond {b['series']}: slice {b.get('plan_v'):,.0f} vs financing {label!r} "
                  f"{fin_labels[label]:,.0f}")
            failures += 1
        if not b.get("url") or not b.get("published_on"):
            print(f"FAIL capital bond {b['series']}: no notice address or publication date")
            failures += 1
    # What PENNVEST has awarded: every row in the JSON against its CSV row, each with a source address, and each
    # amount a number the page can print.
    award_rows = list(csv.DictReader((gov.mapping / "pennvest_awards.csv").open(newline="", encoding="utf-8"))) \
        if (gov.mapping / "pennvest_awards.csv").exists() else []
    shown_awards = plan.get("pennvest") or []
    if len(shown_awards) != len(award_rows):
        print(f"FAIL capital awards: {len(shown_awards)} in the JSON, {len(award_rows)} in pennvest_awards.csv")
        failures += 1
    for a in shown_awards:
        row = next((r for r in award_rows if r["awarded_on"] == a["awarded_on"] and r["project"] == a["project"]), None)
        if row is None:
            print(f"FAIL capital award {a['awarded_on']} {a['project'][:40]}: no row in pennvest_awards.csv")
            failures += 1
            continue
        for k, col in (("loan", "loan"), ("forgiveness", "principal_forgiveness")):
            if abs(a[k] - float(row.get(col) or 0)) > 0.005:
                print(f"FAIL capital award {a['awarded_on']} {a['project'][:40]}: {k} {a[k]:,.0f} vs csv "
                      f"{float(row.get(col) or 0):,.0f}")
                failures += 1
        if not a.get("url") or not a.get("awarded_on"):
            print(f"FAIL capital award {a['project'][:40]}: no source address or award date")
            failures += 1
    doc = plan["docs"][0] if plan.get("docs") else None
    if doc:
        import pdfplumber
        pdf = gov.source_path(doc)
        with pdfplumber.open(pdf) as fh:
            pages = len(fh.pages)
        outside = [p for p in proj if not 1 <= p["print"]["p"] <= pages]
        for p in outside[:5]:
            print(f"FAIL capital project {p['title'][:50]}: page {p['print']['p']} outside {doc} ({pages} pages)")
        failures += len(outside)
    failures += check_capital_quarterly(gov, plan)
    print(f"ok   capital: {len(proj)} projects, {len(plan['funds'])} funds, "
          f"{sum(1 for p in proj if not any(a['v'] for a in p['amounts']))} with no amount")
    return failures


def check_capital_quarterly(gov, plan) -> int:
    """The DPW quarterly reports (right-to-know 26-722): every row traces to a committed document,
    the workbooks' project rows tie to each sheet's own printed grand total, and the JSON's funding
    basis is the latest quarter with its counts tying to the CSV. A government with no quarterly CSVs
    has no section and passes: the module is optional."""
    q = plan.get("quarterly")
    fund_csv = gov.mapping / "capital_quarterly_funding.csv"
    stat_csv = gov.mapping / "capital_quarterly_status.csv"
    rep_csv = gov.mapping / "capital_quarterly_reports.csv"
    if not q and not (fund_csv.exists() or stat_csv.exists() or rep_csv.exists()):
        return 0
    if not q:
        print("FAIL capital quarterly: the hand-kept CSVs exist but capital.json has no quarterly section")
        return 1
    failures = 0

    def doc_ok(name):
        return bool(name) and gov.source_path(name).exists()

    fund_rows = list(csv.DictReader(fund_csv.open(newline="", encoding="utf-8"))) if fund_csv.exists() else []
    stat_rows = list(csv.DictReader(stat_csv.open(newline="", encoding="utf-8"))) if stat_csv.exists() else []
    rep_rows = list(csv.DictReader(rep_csv.open(newline="", encoding="utf-8"))) if rep_csv.exists() else []

    # Every row's source address is a committed document (the plan's row check: a source-less row fails).
    for r in fund_rows:
        if not doc_ok(r["source_doc"]) or not r["source_ref"].strip():
            print(f"FAIL capital quarterly funding {r['quarter']} {r['title'][:40]}: no committed source "
                  f"({r['source_doc']!r} {r['source_ref']!r})")
            failures += 1
    for r in stat_rows:
        if not doc_ok(r["source_doc"]) or not r["source_ref"].strip():
            print(f"FAIL capital quarterly status {r['quarter']} {r['title'][:40]}: no committed source "
                  f"({r['source_doc']!r} {r['source_ref']!r})")
            failures += 1
    for r in rep_rows:
        for col in ("deck_doc", "workbook_doc"):
            if r[col].strip() and not doc_ok(r[col].strip()):
                print(f"FAIL capital quarterly reports {r['quarter']}: {col} {r[col]!r} not in sources/")
                failures += 1

    # The workbooks' project rows tie to each sheet's own printed grand total: the transcription is
    # faithful to the document. (The printed total ties to neither adopted plan; it is the basis's own.)
    sum_by_q = {}
    for r in fund_rows:
        sum_by_q[r["quarter"]] = sum_by_q.get(r["quarter"], 0.0) + float(r["total"] or 0)
    for r in rep_rows:
        printed = (r["printed_total"] or "").strip()
        if printed and r["quarter"] in sum_by_q:
            gap = sum_by_q[r["quarter"]] - float(printed)
            if abs(gap) > 0.5:
                print(f"FAIL capital quarterly {r['quarter']}: project rows {sum_by_q[r['quarter']]:,.0f} "
                      f"vs the workbook's printed total {float(printed):,.0f} (gap {gap:,.0f})")
                failures += 1

    # The JSON's funding basis is the latest quarter, its counts tie to the CSV, and its documents exist.
    basis = q.get("basis")
    latest = max(sum_by_q) if sum_by_q else None
    if basis:
        if latest and basis["quarter"] != latest:
            print(f"FAIL capital quarterly basis: {basis['quarter']} is not the latest quarter ({latest})")
            failures += 1
        n_latest = sum(1 for r in fund_rows if r["quarter"] == basis["quarter"])
        if len(basis["projects"]) + basis["unmatched"] != n_latest:
            print(f"FAIL capital quarterly basis: {len(basis['projects'])} matched + {basis['unmatched']} unmatched "
                  f"!= {n_latest} rows in the {basis['quarter']} sheet")
            failures += 1
        if not doc_ok(basis["workbook"]):
            print(f"FAIL capital quarterly basis: workbook {basis['workbook']!r} not in sources/")
            failures += 1
    for s in (q.get("statuses") or []):
        if not doc_ok(s["deck"]):
            print(f"FAIL capital quarterly status {s['quarter']} {s['id'][:40]}: deck {s['deck']!r} not in sources/")
            failures += 1
    for rep in q.get("reports", []):
        if rep["deck"] and not doc_ok(rep["deck"]):
            print(f"FAIL capital quarterly reports {rep['quarter']}: deck {rep['deck']!r} not in sources/")
            failures += 1
        if rep["workbook"] and not doc_ok(rep["workbook"]):
            print(f"FAIL capital quarterly reports {rep['quarter']}: workbook {rep['workbook']!r} not in sources/")
            failures += 1
    if not failures:
        n_status = len(q.get("statuses") or [])
        print(f"ok   capital quarterly: basis {basis['quarter'] if basis else '-'} "
              f"({len(basis['projects']) if basis else 0} projects), {len(q.get('dates') or [])} dates, "
              f"{n_status} statuses")
    return failures


def check_projects(gov) -> int:
    """The project pages' JSON (scripts/build_projects.py) against the hand-kept CSVs and the documents they cite.

    Every row's document exists under sources/ and its page is within the document (or the row carries a source
    address); every figure and every doc link in the JSON opens a page that exists. The debt schedule's payments add
    up to each printed year total and series total within $0.50 per cell added (the document's rounding, never more),
    and the series' principal to the printed principal total. Each scenario's actual-year bar equals the schedule's
    printed total for that year; scenario rows and years match the CSVs; a scenario whose figures are not published
    carries no years; the JSON's row counts equal the CSVs'. The equivalents' spot values in projects.yaml
    `equivalents.checks` are recomputed from the JSON's own inputs.
    A government with no content/projects.yaml passes with nothing to check: the module is optional."""
    import build_projects
    import govconfig as gc
    path = gov.web_data / "projects.json"
    print("\nProjects (content/projects.yaml, mapping/project_*.csv, debt_schedule.csv, financing_scenario*.csv):")
    if not (gov.content / "projects.yaml").exists():
        if path.exists():
            print("FAIL projects.json exists but the government has no content/projects.yaml")
            return 1
        print("ok   no project pages")
        return 0
    if not path.exists():
        print("FAIL content/projects.yaml exists but the build wrote no projects.json")
        return 1
    J = json.loads(path.read_text(encoding="utf-8"))
    bad = 0

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL projects: {msg}")

    import pdfplumber
    pages: dict[str, int | None] = {}

    def count(rel_path: str) -> int | None:
        if rel_path not in pages:
            p = gov.sources / rel_path
            if not p.exists():
                pages[rel_path] = None
            else:
                with pdfplumber.open(p) as fh:
                    pages[rel_path] = len(fh.pages)
        return pages[rel_path]

    # Documents and pages: the JSON's own list, every figure's {d, p} and every doc link in the reader text.
    docs = J["docs"]
    for d in docs:
        if count(d["path"]) is None:
            fail(f"document {d['path']} is not under {gc.rel(gov.sources)}")
    refs = []

    def walk(x, where):
        if isinstance(x, dict):
            if isinstance(x.get("d"), int) and isinstance(x.get("p"), int):
                refs.append((x["d"], x["p"], where))
            for k, v in x.items():
                walk(v, f"{where}.{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{where}[{i}]")
        elif isinstance(x, str):
            for m in re.finditer(r'data-doc="(\d+)" data-page="(\d+)"', x):
                refs.append((int(m.group(1)), int(m.group(2)), where))
    walk(J, "projects.json")
    for d, p, where in refs:
        n = count(docs[d]["path"]) if 0 <= d < len(docs) else None
        if n is None or not 1 <= p <= n:
            fail(f"{where}: page {p} of document {d} ({docs[d]['path'] if 0 <= d < len(docs) else '?'}) does not exist")
    # Every CSV row: a document under sources/ with the page in range, or a source address.
    csvs = {name: build_projects.rows(gov, name) for name in build_projects.CSV_FILES}
    checked = checked_ref_ids(gov)
    for name, rs in csvs.items():
        for i, r in enumerate(rs, start=2):
            doc = r.get("source_doc", "")
            ref = (r.get("source_ref") or "").strip() if name == "project_milestones" else ""
            if ref and (why := source_ref_problem(ref, checked, gov)):
                fail(f"mapping/{name}.csv line {i}: {why}")
            if not doc:
                if name == "project_milestones" and not ref:
                    # origin/main required source_doc + source_page on every milestone; a source_ref is the one new way out
                    fail(f"mapping/{name}.csv line {i}: no source_doc and page, and no source_ref (a milestone needs a document page or a cited moment)")
                elif not r.get("source_url") and not ref:
                    fail(f"mapping/{name}.csv line {i}: no source_doc, no source_url and no source_ref")
                elif ref and not r.get("source_url") and (r.get("vote") or r.get("kind") != "presentation"):
                    fail(f"mapping/{name}.csv line {i}: a row whose only source is a meeting moment must be a presentation with no vote (a vote comes only from the minutes)")
                continue
            rel_path = build_projects.doc_path(gov, doc)
            n = count(rel_path)
            if n is None:
                fail(f"mapping/{name}.csv line {i}: {doc} is not under {gc.rel(gov.sources)}")
            elif not r.get("source_page") or not 1 <= int(r["source_page"]) <= n:
                fail(f"mapping/{name}.csv line {i}: page {r.get('source_page') or '(none)'} is past the last page of {doc} ({n})")

    # Row counts: the JSON lists every CSV row once.
    for key, name in (("estimates", "project_estimates"), ("milestones", "project_milestones"),
                      ("budget_lines", "project_budget_lines")):
        shown = sum(len(p[key]) for p in J["projects"])
        if shown != len(csvs[name]):
            fail(f"{shown} {key} in the JSON, {len(csvs[name])} rows in mapping/{name}.csv")

    D = J.get("debt")
    ds = csvs["debt_schedule"]
    if ds and not D:
        fail("mapping/debt_schedule.csv has rows but projects.json has no debt block (no project sets financing: true)")
    if D:
        shown = (len(D["years"]) + sum(len(s["payments"]) + (s["total"] is not None) + (s["principal"] is not None)
                                       for s in D["series"]) + (D["total"] is not None) + (D["principal"] is not None))
        if shown != len(ds):
            fail(f"debt: {shown} figures in the JSON, {len(ds)} rows in mapping/debt_schedule.csv")
        by_year = defaultdict(list)
        for s in D["series"]:
            for a in s["payments"]:
                by_year[a["y"]].append(a["v"])
            if s["total"] is not None:
                got, n = sum(a["v"] for a in s["payments"]), len(s["payments"])
                if abs(got - s["total"]["v"]) > 0.5 * n:
                    fail(f"debt {s['name']}: payments add to {got:,.0f}, printed total {s['total']['v']:,.0f} "
                         f"(allowed ${0.5 * n:.2f} for {n} cells)")
        for y in D["years"]:
            cells = by_year.get(y["y"], [])
            if abs(sum(cells) - y["v"]) > 0.5 * len(cells):
                fail(f"debt {y['y']}: payments add to {sum(cells):,.0f}, printed total {y['v']:,.0f} "
                     f"(allowed ${0.5 * len(cells):.2f} for {len(cells)} cells)")
        if set(by_year) - {y["y"] for y in D["years"]}:
            fail(f"debt: payments in {sorted(set(by_year) - {y['y'] for y in D['years']})} have no printed year total")
        if D["total"] is not None:
            n = len(D["years"])
            got = sum(y["v"] for y in D["years"])
            if abs(got - D["total"]["v"]) > 0.5 * n:
                fail(f"debt: year totals add to {got:,.0f}, printed grand total {D['total']['v']:,.0f} "
                     f"(allowed ${0.5 * n:.2f} for {n} cells)")
        if D["principal"] is not None:
            parts = [s["principal"]["v"] for s in D["series"] if s["principal"] is not None]
            if abs(sum(parts) - D["principal"]["v"]) > 0.5 * len(parts):
                fail(f"debt principal: series add to {sum(parts):,.0f}, printed total {D['principal']['v']:,.0f}")
        year_total = {y["y"]: y["v"] for y in D["years"]}

    S = J.get("scenarios") or []
    srows, yrows = csvs["financing_scenarios"], csvs["financing_scenario_years"]
    if len(S) != len(srows):
        fail(f"{len(S)} scenarios in the JSON, {len(srows)} rows in mapping/financing_scenarios.csv")
    if sum(len(s["years"]) for s in S) != len(yrows):
        fail(f"{sum(len(s['years']) for s in S)} scenario years in the JSON, {len(yrows)} rows in "
             f"mapping/financing_scenario_years.csv")
    csv_by_n = {int(r["scenario"]): r for r in srows}
    for n in {int(r["scenario"]) for r in yrows} - set(csv_by_n):
        fail(f"financing_scenario_years.csv: scenario {n} is not in financing_scenarios.csv")
    for s in S:
        r = csv_by_n.get(s["n"])
        if r is None:
            fail(f"scenario {s['n']}: no row in financing_scenarios.csv")
            continue
        for k, col in (("title", "title"), ("presented_on", "presented_on")):
            if s[k] != r[col]:
                fail(f"scenario {s['n']}: {k} {s[k]!r} vs csv {r[col]!r}")
        for k in ("project_financed", "total_cost"):
            want = float(r[k]) if r.get(k) else None
            if s[k] != want:
                fail(f"scenario {s['n']}: {k} {s[k]} vs csv {want}")
        if s["published"] != (r["figures_published"] == "yes"):
            fail(f"scenario {s['n']}: published flag does not match the csv")
        # The advisors' totals count different things scenario by scenario: a total with no footnote would read as
        # like for like with the others.
        if r.get("total_cost") and not (r.get("total_cost_includes") or "").strip():
            fail(f"scenario {s['n']}: a total_cost needs its total_cost_includes footnote")
        if s.get("total_cost_includes") != ((r.get("total_cost_includes") or "").strip() or None):
            fail(f"scenario {s['n']}: total_cost_includes in the JSON differs from the csv")
        mine = sorted((int(x["year"]), float(x["total_debt_service"])) for x in yrows if int(x["scenario"]) == s["n"])
        if not s["published"] and (mine or s["years"]):
            fail(f"scenario {s['n']}: figures_published=no but it carries {len(mine)} year rows")
        if sorted((a["y"], a["v"]) for a in s["years"]) != mine:
            fail(f"scenario {s['n']}: years in the JSON differ from financing_scenario_years.csv")
        for a in s["years"]:
            if a["basis"] == "actual":
                if not D or a["y"] not in year_total:
                    fail(f"scenario {s['n']} {a['y']}: an actual bar but the debt schedule prints no total for the year")
                elif abs(a["v"] - year_total[a["y"]]) > 0.5:
                    fail(f"scenario {s['n']} {a['y']}: actual {a['v']:,.0f} vs the debt schedule's printed total "
                         f"{year_total[a['y']]:,.0f}")

    # The equivalents: recompute the spot values from the JSON's own inputs, as the page does.
    E = J.get("equivalents")
    if E:
        mill = E["tax_line"]["v"] / E["rate"]["v"]
        for c in E.get("checks") or []:
            s = next((x for x in S if x["n"] == c["scenario"]), None)
            base = next((a["v"] for a in (s or {}).get("years", []) if a["basis"] == "actual"), None)
            bar = next((a["v"] for a in (s or {}).get("years", []) if a["y"] == c["year"]), None)
            if base is None or bar is None:
                fail(f"equivalents check: scenario {c['scenario']} has no actual year or no {c['year']} bar")
                continue
            change = bar - base
            mills = change / mill
            if abs(change - c["change"]) > 0.5 or round(mills, 4) != round(c["mills"], 4) \
                    or round(mills * 100, 2) != round(c["per_100k"], 2):
                fail(f"equivalents scenario {c['scenario']} {c['year']}: change {change:,.0f}, {mills:.4f} mills, "
                     f"${mills * 100:.2f} per $100,000; expected {c['change']:,.0f}, {c['mills']}, ${c['per_100k']}")
    if not bad:
        print(f"ok   {len(J['projects'])} project(s), {len(docs)} documents, {len(refs)} page links; "
              f"debt schedule foots ({len(ds)} rows); {len(S)} scenarios, {len(yrows)} scenario years; "
              f"{len((E or {}).get('checks') or [])} equivalents spot values")
    return bad


def check_debt(gov) -> int:
    """The government's own debt schedule (scripts/build_debt.py) against mapping/debt_schedule.csv and the project page.

    Every payment's series carries a printed series total; every series' payments add to that total and every year's
    payments to that year's printed total, within $0.50 per cell added (the schedule's own rounding, never more). The
    All series row's printed debt service equals the year totals added and the series totals added, and its printed
    principal equals the series' principal figures added, the same way. A payment or a printed total with no year, two
    printed totals for one year, or a year with a total and no payment fails. web/<data_path>/debt.json must hold
    exactly the figures the builder reads from the CSV (the whole file is compared, so a figure that drifts from its
    row fails), and the same schedule's first year total and principal outstanding must equal the figures
    projects.json draws on the project page: one schedule, two views of it.
    A government with no mapping/debt_schedule.csv passes with nothing to check: the module is optional."""
    import build_debt
    import govconfig as gc
    path = gov.web_data / "debt.json"
    print("\nDebt schedule (mapping/debt_schedule.csv, web/<data_path>/debt.json):")
    rs = build_debt.rows(gov, build_debt.SCHEDULE)
    if not rs:
        if path.exists():
            print("FAIL debt schedule: debt.json exists but the government keeps no mapping/debt_schedule.csv")
            return 1
        print("ok   no debt schedule")
        return 0
    bad = 0

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL debt schedule: {msg}")

    def amt(r):
        return float(r["amount"])

    names = sorted({r["series"] for r in rs if r["kind"] == "year_total"})
    if len(names) != 1:
        fail(f"the year_total rows name {len(names)} series; they must share one name")
        return bad
    total_name = names[0]

    def one(kind: str):
        found = [r for r in rs if r["series"] == total_name and r["kind"] == kind]
        if len(found) != 1:
            fail(f"{len(found)} printed {kind} rows for {total_name!r} (one expected)")
            return None
        return found[0]

    # Each series: its payments add to its printed total.
    series_tot = {r["series"]: r for r in rs if r["kind"] == "series_total" and r["series"] != total_name}
    pays = defaultdict(list)
    for r in rs:
        if r["kind"] == "payment":
            pays[r["series"]].append(r)
            if r["series"] not in series_tot:
                fail(f"{r['series']} {r['year']}: a payment for a series with no printed series total")
    for name, rr in series_tot.items():
        cells = [amt(x) for x in pays.get(name, [])]
        if not cells:
            fail(f"{name}: a printed series total and no payments")
        elif abs(sum(cells) - amt(rr)) > 0.5 * len(cells):
            fail(f"{name}: payments add to {sum(cells):,.0f}, printed total {amt(rr):,.0f} "
                 f"(allowed ${0.5 * len(cells):.2f} for {len(cells)} cells)")

    # Each year: its payments add to the printed year total; no year is empty or printed twice.
    years = {}
    for r in rs:
        if r["kind"] != "year_total":
            continue
        if not r["year"]:
            fail("a year_total row with no year")
            continue
        if r["year"] in years:
            fail(f"{r['year']}: two printed year totals")
        years[r["year"]] = r
    by_year = defaultdict(list)
    for r in rs:
        if r["kind"] != "payment":
            continue
        if not r["year"]:
            fail(f"{r['series']}: a payment with no year")
            continue
        by_year[r["year"]].append(r)
    for y in sorted(years):
        cells = [amt(x) for x in by_year.get(y, [])]
        if not cells:
            fail(f"{y}: a printed year total and no payments")
        elif abs(sum(cells) - amt(years[y])) > 0.5 * len(cells):
            fail(f"{y}: payments add to {sum(cells):,.0f}, printed total {amt(years[y]):,.0f} "
                 f"(allowed ${0.5 * len(cells):.2f} for {len(cells)} cells)")
    for y in sorted(set(by_year) - set(years)):
        fail(f"{y}: payments for a year with no printed year total")

    # The All series row: the year totals and the series totals add to it, and the series' principal to its principal.
    grand, princ = one("series_total"), one("principal")
    if grand and years:
        ys = sum(amt(r) for r in years.values())
        if abs(ys - amt(grand)) > 0.5 * len(years):
            fail(f"the {len(years)} year totals add to {ys:,.0f}, printed total {amt(grand):,.0f} "
                 f"(allowed ${0.5 * len(years):.2f})")
        st = sum(amt(r) for r in series_tot.values())
        if abs(st - amt(grand)) > 0.5 * len(series_tot):
            fail(f"the {len(series_tot)} series totals add to {st:,.0f}, printed total {amt(grand):,.0f} "
                 f"(allowed ${0.5 * len(series_tot):.2f})")
    if princ:
        ps = [amt(r) for r in rs if r["kind"] == "principal" and r["series"] != total_name]
        if len(ps) != len(series_tot):
            fail(f"{len(ps)} principal figures for {len(series_tot)} series")
        if abs(sum(ps) - amt(princ)) > 0.5 * len(ps):
            fail(f"the series' principal adds to {sum(ps):,.0f}, printed total {amt(princ):,.0f} "
                 f"(allowed ${0.5 * len(ps):.2f})")

    # debt.json: exactly the figures the builder reads from the CSV.
    J = None
    if not path.exists():
        fail(f"the build wrote no {gc.rel(path)} (run scripts/build_dataset.py, or scripts/build_debt.py --gov)")
    else:
        J = json.loads(path.read_text(encoding="utf-8"))
        want = build_debt.build(gov)
        diffs: list[str] = []

        def walk(a, b, where):
            if len(diffs) >= 8:
                return
            if isinstance(a, dict) and isinstance(b, dict):
                for k in sorted(set(a) | set(b)):
                    walk(a.get(k), b.get(k), f"{where}.{k}" if where else k)
            elif isinstance(a, list) and isinstance(b, list):
                if len(a) != len(b):
                    diffs.append(f"{where}: {len(a)} in the JSON, {len(b)} from the CSV")
                    return
                for i, (x, y) in enumerate(zip(a, b)):
                    walk(x, y, f"{where}[{i}]")
            elif a != b:
                diffs.append(f"{where}: JSON {a!r}, CSV {b!r}")

        walk(J, want, "")
        for d in diffs:
            fail(f"debt.json differs from the CSV, {d}")
        if not diffs:
            print(f"ok   debt.json: {len(J['series'])} series, {len(J['years'])} years, every figure the CSV holds")

    # One schedule, two views: the project page's copy (projects.json `debt`) must show the same first year and principal.
    pj = gov.web_data / "projects.json"
    if J and pj.exists():
        P = json.loads(pj.read_text(encoding="utf-8"))
        D2 = P.get("debt") or {}
        first = (J.get("years") or [None])[0]
        if D2 and first:
            theirs = next((y for y in D2.get("years") or [] if y["y"] == first["y"]), None)
            if theirs is None:
                fail(f"projects.json prints no {first['y']} total to compare with debt.json")
            elif abs(theirs["v"] - first["v"]) > 0.5:
                fail(f"{first['y']}: debt.json {first['v']:,.0f}, projects.json {theirs['v']:,.0f}")
            mine, theirs = (J.get("principal") or {}).get("v"), (D2.get("principal") or {}).get("v")
            if mine is not None and theirs is not None and abs(mine - theirs) > 0.5:
                fail(f"principal: debt.json {mine:,.0f}, projects.json {theirs:,.0f}")
    if not bad and grand and princ:
        print(f"ok   printed totals: {amt(grand):,.0f} gross debt service over {len(years)} years, "
              f"{amt(princ):,.0f} principal outstanding")
    return bad


def check_about(gov) -> int:
    """About (content/about.yaml): every section the layout lists has its words, and a government with a budget
    calendar has the note that points to it. The page leaves out a section whose words are missing, so without this
    check the gap would pass unseen. notes/site_corrections.csv: each row's date is a real day, not in the future."""
    import datetime
    import govconfig
    ab = govconfig.about(gov.id)
    print("\nAbout (content/about.yaml, notes/site_corrections.csv):")
    if ab is None:
        print("ok   no About page")
        return 0
    bad = 0

    def fail(msg):
        nonlocal bad
        bad += 1
        print(f"FAIL {msg}")

    text = ab["text"]
    layout = ab.get("layout") or {}
    keys = [k for col in layout.get("columns", []) for k in col] + list(layout.get("after", []))
    # Sections with no words of their own (a table the page builds) or with two wordings (one is shown).
    wordless, either = set(), {"balance": ("balance", "balance_absent")}
    for k in keys:
        if k not in wordless and not any(w in text for w in either.get(k, (k,))):
            fail(f"layout lists {k!r} but about.yaml `text` has no {k!r}: the section would be left out of the page")
    if "books" in keys and (gov.content / "calendar.yaml").exists() and "calendar_note" not in text:
        fail("the government has a budget calendar but about.yaml `text` has no 'calendar_note' to point to it")
    path = gov.notes / "site_corrections.csv"
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8"))) if path.exists() else []
    if "corrections" in keys and not path.exists():
        fail("layout lists 'corrections' but notes/site_corrections.csv does not exist")
    if "corrections" in keys:   # the Corrections page and the About summary read these; a missing one would blank the page
        for k in ("corrections_title", "corrections_page", "corrections_empty", "corrections_one", "corrections_none"):
            if k not in text:
                fail(f"layout lists 'corrections' but about.yaml `text` has no {k!r}: the Corrections page would be left blank")
    for r in rows:
        try:
            if datetime.date.fromisoformat(r["date"]) > datetime.date.today():
                fail(f"site_corrections.csv: {r['date']} is in the future")
        except ValueError:
            fail(f"site_corrections.csv: {r['date']!r} is not a date")
    if not bad:
        print(f"ok   {len(keys)} About sections each have their words; {len(rows)} site corrections")
    return bad


def check_one(gov, data: Path | None = None) -> int:
    global GOV
    import inspect
    from build_dataset import family_module
    GOV = gov
    module = family_module(GOV, FAMILY_CHECKS)
    takes = set(inspect.signature(module.main).parameters) if module else set()
    if data is not None and "data" not in takes:
        sys.exit("--data: this government's check reads only its web/<data_path> folder")
    if module:
        # A family check that serves several governments takes the government (and optionally the JSON folder).
        own = {k: v for k, v in (("gov", GOV), ("data", data)) if k in takes and v is not None}
        cap_failures = check_capital(GOV) + check_projects(GOV) + check_debt(GOV) + check_about(GOV) + check_roles.check(GOV) + check_staff_counts.check(GOV) + check_meeting_refs.check(GOV) + check_presented_projection(GOV) + check_bond_schedule(GOV)
        return max(module.main(extra_failures=build_pages.check(GOV.id), **own), 1 if cap_failures else 0)
    budget = json.loads((GOV.web_data / "budget.json").read_text())
    acc = budget["accounts"]
    shown = defaultdict(float)
    for key, s in budget["series"].items():
        docs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * len(s["a"])
        cols = s["column"] if isinstance(s["column"], list) else [s["column"]] * len(s["a"])
        for a, v, d, c in zip(s["a"], s["v"], docs, cols):
            fund = budget["funds"][acc[a][2]]
            kind = "revenue" if budget["categories"][acc[a][5]] == "Revenue" else "expense"
            shown[(key, fund, kind, budget["docs"][d], c)] += v

    raw = defaultdict(float)
    for path in sorted(processed().glob("budget_long_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r["amount"].strip():
                    kind = "revenue" if r["category"] == "Revenue" else "expense"
                    raw[(r["fiscal_year"], r["doc_type"], r["fund"], kind, r["source_doc"])] += float(r["amount"])

    failures = 0
    for (key, fund, kind, doc, col), total in sorted(shown.items()):
        fy = key.split("|")[0]
        expected = raw[(fy, col, fund, kind, doc)]
        ok = abs(expected - total) < 0.5
        failures += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {key:16s} {fund:30s} {kind:8s} shown {total:>14,.0f}  csv[{col}] {expected:>14,.0f}")

    newest = budget["newest_year"]
    proposed_keys = {k for k, s in budget["series"].items() if s["measure"] in ("proposed", "revised")}
    stray = sorted(k for k in proposed_keys if budget["series"][k]["year"] != newest)
    newest_cols = {c for (fy, c, *_rest) in raw if fy == str(newest)}
    expected = {f"{newest}|proposed"} if "proposed" in newest_cols else set()
    if "proposed_revised" in newest_cols:
        expected.add(f"{newest}|revised")
    missing = sorted(expected - proposed_keys)
    for k in stray:
        print(f"FAIL proposed-type series for a non-newest year: {k}")
    for k in missing:
        print(f"FAIL newest book has the column but series is missing: {k}")
    if not stray and not missing:
        print(f"ok   proposed-type series: {', '.join(sorted(proposed_keys))} (newest year {newest} only)")
    failures += len(stray) + len(missing)

    # one kind per year
    raw_cols = defaultdict(set)  # fiscal year -> doc_types present in any book
    for (fy, c, *_rest) in raw:
        raw_cols[fy].add(c)
    by_year = defaultdict(set)
    for sr in budget["series"].values():
        by_year[sr["year"]].add(sr["measure"])
    bad_years = 0
    # The year's budget figure comes from the next book only (its adopted / amended columns for the prior year).
    year_of_doc = {b["doc"]: b["year"] for b in budget["books"] if b["used"]}
    budget_cols = defaultdict(set)  # fiscal year -> adopted / amended columns printed by the book a year later
    for (fy, c, _fund, _kind, doc) in raw:
        if c in ("adopted", "amended") and year_of_doc.get(doc) == int(fy) + 1:
            budget_cols[int(fy)].add(c)
    for y, got in sorted(by_year.items()):
        if y == newest:
            want = {"proposed", "revised"} & {m for m, c in (("proposed", "proposed"), ("revised", "proposed_revised")) if c in raw_cols[str(y)]}
        elif "actual" in raw_cols[str(y)]:
            want = {"actual"}
        else:
            want = {"projected"}
        want |= {"amended"} if "amended" in budget_cols[y] else {"adopted"} if "adopted" in budget_cols[y] else set()
        ok = got == want
        bad_years += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {y}: shows {', '.join(sorted(got))}" + ("" if ok else f" (expected {', '.join(sorted(want))})"))
    failures += bad_years

    failures += check_capital(GOV)
    failures += check_projects(GOV)
    failures += check_meeting_refs.check(GOV)
    failures += check_presented_projection(GOV)
    failures += check_bond_schedule(GOV)
    failures += check_debt(GOV)
    failures += check_about(GOV)
    failures += check_printed(budget)

    failures += check_reserve(budget)
    failures += check_org(budget)
    failures += check_reserve_draw(budget)
    failures += income_rules.check(budget, gov=GOV)
    failures += check_changes(budget)
    failures += check_summaries(budget)
    failures += check_spikes(budget)
    failures += check_change_notes(budget, gov=GOV)
    failures += check_pay_categories(budget, gov=GOV)
    failures += check_search_words(budget, gov=GOV)
    failures += check_projection(budget)
    failures += check_audited(budget)
    failures += check_audited_debt(budget, budget["docs"])
    failures += check_net_position(budget, budget["docs"])
    failures += check_population(budget, budget["docs"], GOV)
    failures += check_pensions(budget, budget["docs"])
    failures += check_roles.check(GOV)
    failures += check_staff_counts.check(GOV)
    failures += tax_limit.check(budget, gov=GOV)
    failures += tax_rates.check()
    failures += build_pages.check(GOV.id)   # a page at every address of this government (scripts/build_pages.py)

    print(f"\n{failures} series mismatches")
    return 1 if failures else 0


if __name__ == "__main__":
    import govconfig
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:   # a configuration mistake: say what and where, without a traceback
        sys.exit(f"configuration error: {e}")
