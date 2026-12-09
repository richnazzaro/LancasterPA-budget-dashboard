#!/usr/bin/env python3
"""Audited net position of the enterprise (utility) funds, shared by every government's builder.

`build_fund_net_position(gov, docs)` reads `governments/<id>/mapping/fund_net_position.csv`, the Net Position section
of an audited proprietary funds statement kept by hand (schema `schemas/csv/fund_net_position.schema.json`), into
budget.json `fund_net_position`: `{"rows": [{as_of, column, funds: [...], also, line, kind, name, v, doc, p}],
"dates": [...]}`, or None when the government keeps no such file. `funds` lists the site's fund names a printed column
covers (several where the statement combines funds in one column); the Total column has none. The fund table's note
quotes a fund's net position where the fund takes its gap out of its own balance; `check_net_position.py` re-adds the
lines to each printed total and the fund columns to the printed Total column.

Called by build_dataset.py (City)."""
from __future__ import annotations


def build_fund_net_position(gov, docs) -> dict | None:
    """The government's audited enterprise-fund net position, or None. `docs` is the builder's document interner."""
    from build_dataset import parse_amount, read_csv   # deferred: build_dataset imports this module
    path = gov.mapping / "fund_net_position.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = [{"as_of": r["as_of"], "column": r["column"],
            "funds": [f.strip() for f in r["funds"].split(";") if f.strip()],
            "also": r.get("also_includes", ""), "line": r["line"], "kind": r["kind"], "name": r["name"],
            "v": int(parse_amount(r["amount"])), "doc": docs(r["source_doc"]), "p": int(r["source_page"])}
           for r in rows]
    return {"rows": out, "dates": sorted({r["as_of"] for r in out})}
