#!/usr/bin/env python3
"""Check the pension plans, shared by every government's check.

`check_pensions(budget, docs)` tests budget.json `pensions` (from mapping/pensions.csv, built by build_pensions.py):
every measure and basis is a known one; no plan, date, measure and basis repeats; for every plan and date that prints
all three, the total pension liability less the fiduciary net position equals the net pension liability exactly; and
where a funded percentage and both of those are printed, the percentage is within 0.01 of the fiduciary net position
over the total liability. Returns the failure count; prints "no rows" and returns 0 for a government that keeps no
file."""
from __future__ import annotations

from collections import defaultdict

MEASURES = {"total_pension_liability", "fiduciary_net_position", "net_pension_liability", "funded_pct",
            "employer_contribution", "covered_payroll", "proportionate_share_npl", "proportion_pct"}
BASES = {"note", "rsi"}


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def check_pensions(budget, docs) -> int:
    """Known measure and basis, no repeated row, TPL - FNP = NPL exactly, and a funded % within 0.01 of FNP / TPL."""
    P = budget.get("pensions") or {}
    print("\nPension plans (mapping/pensions.csv):")
    rows = P.get("rows") or []
    if not rows:
        print("   no rows: the government keeps no pensions.csv")
        return 0
    bad, seen = 0, {}
    by = defaultdict(lambda: defaultdict(dict))   # (plan, as_of) -> measure -> basis -> row
    for n, r in enumerate(rows, start=1):
        name = f"{r['plan']} {r['as_of']} {r['measure']}"
        for field, known in (("measure", MEASURES), ("basis", BASES)):
            if r[field] not in known:
                bad += 1
                print(f"FAIL {name}: {field} {r[field]!r} is not one of {', '.join(sorted(known))}")
        if r["measure"].endswith("_pct") and (r.get("txt") is None or abs(float(r["txt"]) - r["v"]) > 1e-9):
            bad += 1
            print(f"FAIL {name}: a percentage must carry the digits as printed (txt {r.get('txt')!r}, value {r['v']})")
        key = (r["plan"], r["as_of"], r["measure"], r["basis"])
        if key in seen:
            bad += 1
            print(f"FAIL {name} ({r['basis']}): row {n} repeats row {seen[key]}")
        seen.setdefault(key, n)
        by[(r["plan"], r["as_of"])][r["measure"]][r["basis"]] = r
    identities = 0
    for (plan, as_of), m in sorted(by.items()):
        for basis in sorted(BASES):
            got = {k: v[basis] for k, v in m.items() if basis in v}
            if all(k in got for k in ("total_pension_liability", "fiduciary_net_position", "net_pension_liability")):
                tpl, fnp, npl = (got[k]["v"] for k in ("total_pension_liability", "fiduciary_net_position",
                                                       "net_pension_liability"))
                identities += 1
                ok = tpl - fnp == npl
                bad += not ok
                if not ok:
                    print(f"FAIL {plan} {as_of} ({basis}): total liability {tpl:,} - net position {fnp:,} = "
                          f"{tpl - fnp:,}, printed net liability {npl:,}")
                if "funded_pct" in got and tpl:
                    calc = 100 * fnp / tpl
                    ok = abs(calc - got["funded_pct"]["v"]) <= 0.01
                    bad += not ok
                    if not ok:
                        print(f"FAIL {plan} {as_of} ({basis}): funded {got['funded_pct']['v']} vs {calc:.2f} calculated")
    plans = P.get("plans") or []
    print(f"{mark(not bad)} {len(rows)} rows, {len(plans)} plan(s) ({', '.join(plans)}), {identities} plan-years with "
          f"total liability - net position = net liability checked")
    return bad
