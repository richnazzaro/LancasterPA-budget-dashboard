#!/usr/bin/env python3
"""Audited long-term debt, shared by every government's builder.

`build_audited_debt(gov, docs)` reads `governments/<id>/mapping/audited_debt.csv`, an audited report's note on
long-term liabilities kept by hand (schema `schemas/csv/audited_debt.schema.json`), into budget.json `audited_debt`:
`{"rows": [{as_of, fund, line, kind, class, name, form_code, column, v, doc, p}], "dates": [...]}`, or None when the
government keeps no such file. One row per printed line per column (beginning, additions, reductions, ending), so the
page can show the audit's year-end figure and `check_debt.py` can re-add each line's change to its printed ending and
the lines to the printed total. `class` (borrowing / premium / other, blank allowed) lets the Overview draw
borrowing apart from the other liabilities the note prints.

Called by build_dataset.py (City), build_county.py (County) and build_school.py (School District)."""
from __future__ import annotations


def build_audited_debt(gov, docs) -> dict | None:
    """The government's audited long-term debt note, or None. `docs` is the builder's document interner."""
    from build_dataset import parse_amount, read_csv   # deferred: build_dataset imports this module
    path = gov.mapping / "audited_debt.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = [{"as_of": r["as_of"], "fund": r["fund"], "line": r["line"], "kind": r["kind"],
            "class": r.get("class", ""), "name": r["name"], "form_code": r.get("form_code", ""),
            "column": r["column"], "v": int(parse_amount(r["amount"])),
            "doc": docs(r["source_doc"]), "p": int(r["source_page"])} for r in rows]
    return {"rows": out, "dates": sorted({r["as_of"] for r in out})}
