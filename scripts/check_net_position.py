#!/usr/bin/env python3
"""Check the audited enterprise-fund net position, shared by every government's check.

`check_net_position(budget, docs)` tests budget.json `fund_net_position` (from mapping/fund_net_position.csv, built by
build_net_position.py): for every date, each column's printed lines add to its printed Total Net Position; each line's
fund columns add to the printed Total column; every row names a source page; and every fund a column names is one of
the government's funds, so the page can find it. Returns the failure count; prints "no rows" and returns 0 for a
government that keeps no file."""
from __future__ import annotations

from collections import defaultdict


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def check_net_position(budget, docs) -> int:
    """Lines add to each column's printed total, fund columns add to the Total column, and every row is placed."""
    N = budget.get("fund_net_position") or {}
    print("\nAudited enterprise-fund net position (mapping/fund_net_position.csv):")
    if not N.get("rows"):
        print("   no rows: the government keeps no fund_net_position.csv")
        return 0
    bad = 0
    funds = set(budget.get("funds") or [])
    grid = defaultdict(dict)   # (as_of, column) -> {line: row}
    for r in N["rows"]:
        grid[(r["as_of"], r["column"])][r["line"]] = r
        if r.get("doc") is None or not r.get("p"):
            bad += 1
            print(f"FAIL {r['as_of']} {r['column']} {r['line']}: no source page")
        for f in r["funds"]:
            if f not in funds:
                bad += 1
                print(f"FAIL {r['as_of']} {r['column']}: fund {f!r} is not one of the government's funds")
    for (as_of, col), L in sorted(grid.items()):
        tot = [r for r in L.values() if r["kind"] == "total"]
        if len(tot) != 1:
            bad += 1
            print(f"FAIL {as_of} {col}: {len(tot)} total rows, want 1")
            continue
        want = sum(r["v"] for r in L.values() if r["kind"] == "line")
        ok = abs(tot[0]["v"] - want) <= 0.5
        bad += not ok
        print(f"{mark(ok)} {as_of} {col}: lines add to {want:,}, printed Total Net Position {tot[0]['v']:,}")
    for as_of in sorted({k[0] for k in grid}):
        cols = {c: L for (d, c), L in grid.items() if d == as_of}
        total = next((L for c, L in cols.items() if all(not r["funds"] for r in L.values())), None)
        if total is None:
            bad += 1
            print(f"FAIL {as_of}: no Total column (a column naming no fund)")
            continue
        for line, t in sorted(total.items()):
            want = sum(L[line]["v"] for c, L in cols.items() if L is not total and line in L)
            ok = abs(t["v"] - want) <= 0.5
            bad += not ok
            print(f"{mark(ok)} {as_of} {line}: fund columns add to {want:,}, printed Total {t['v']:,}")
        print(f"     {as_of}: {docs[next(iter(total.values()))['doc']]} p. {next(iter(total.values()))['p']}")
    return bad
