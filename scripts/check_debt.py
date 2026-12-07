#!/usr/bin/env python3
"""Check the audited long-term debt note, shared by every government's check.

`check_audited_debt(budget, docs)` tests budget.json `audited_debt` (from mapping/audited_debt.csv, built by
build_debt.py): for every date and activities group, each printed line's beginning + additions - reductions equals its
printed ending, and the printed lines add to the note's printed total in every column. Returns the failure count;
prints "no rows" and returns 0 for a government that keeps no file. A line's `class`, when set, must be one of
borrowing / premium / other (the schema also enforces this)."""
from __future__ import annotations

from collections import defaultdict

CLASSES = {"", "borrowing", "premium", "other"}


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def check_audited_debt(budget, docs) -> int:
    """Each printed line's beginning + additions - reductions = its printed ending, and the printed lines add to the
    note's printed total, for every date and group."""
    A = budget.get("audited_debt") or {}
    print("\nAudited long-term debt note (mapping/audited_debt.csv):")
    if not A.get("rows"):
        print("   no rows: the government keeps no audited_debt.csv")
        return 0
    bad = 0
    groups = defaultdict(lambda: defaultdict(dict))
    for r in A["rows"]:
        groups[(r["as_of"], r["fund"])][r["line"]][r["column"]] = r
        if r.get("class", "") not in CLASSES:
            bad += 1
            print(f"FAIL {r['as_of']} {r['fund']} {r['line']}: class {r['class']!r} is not borrowing, premium or other")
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
