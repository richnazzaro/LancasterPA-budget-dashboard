#!/usr/bin/env python3
"""Pension plans from the audited report, shared by every government's builder.

`build_pensions(gov, docs)` reads `governments/<id>/mapping/pensions.csv`, the pension figures of an audited report kept
by hand (schema `schemas/csv/pensions.schema.json`), into budget.json `pensions`:
`{"rows": [{plan, as_of, measure, v, basis, doc, p}], "plans": [...], "dates": [...]}`, or None when the government
keeps no such file. One row per plan, measurement date and measure; `basis` says whether the figure is from the notes
to the audited statements (`note`) or from the report's supplementary schedule, which the auditor does not audit
(`rsi`). A row carries the same `doc` index and page as every other figure (as `audited_debt` does).

`check_pensions.py` re-adds each plan's total liability less its assets to its net liability. The Overview's Pensions
panel draws the funded percentage and the net liability from these rows (web/app.js pensionsHTML); they are not
budget figures and are never added to one.

Called by build_dataset.py (City), build_county.py (County) and build_school.py (School District)."""
from __future__ import annotations


def build_pensions(gov, docs) -> dict | None:
    """The government's pension rows, or None. `docs` is the builder's document interner."""
    from build_dataset import read_csv   # deferred: build_dataset imports this module
    path = gov.mapping / "pensions.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = []
    for r in rows:
        amount = float(r["amount"].strip())
        out.append({"plan": r["plan"].strip(), "as_of": r["as_of"].strip(), "measure": r["measure"].strip(),
                    "v": int(amount) if amount == int(amount) else amount, "basis": r["basis"].strip(),
                    "doc": docs(r["source_doc"].strip()), "p": int(r["source_page"])})
        if out[-1]["measure"].endswith("_pct"):   # a percentage is shown with the digits the report prints
            out[-1]["txt"] = r["amount"].strip()
    plans = []
    for r in out:
        if r["plan"] not in plans:
            plans.append(r["plan"])
    return {"rows": out, "plans": plans, "dates": sorted({r["as_of"] for r in out})}
