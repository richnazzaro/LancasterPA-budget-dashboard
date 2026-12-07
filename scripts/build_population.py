#!/usr/bin/env python3
"""Resident population, shared by every government's builder.

`build_population(gov, docs)` reads `governments/<id>/mapping/population.csv`, the government's resident population
kept by hand from the source that prints it (schema `schemas/csv/population.schema.json`), into budget.json
`population`: `{"rows": [{year, as_of, population, kind, vintage, doc, p} | {..., url}], "years": [...]}`, or None
when the government keeps no such file. A row from a document in the repository carries the same `doc` index and page
as every other figure (as `audited_debt` does); a row from an outside page carries its `url` instead.

The Overview divides a spending, income or borrowing figure by the population of the year that figure is for
(web/app.js perResidentHTML); it is not a budget figure and is never added to one.

Called by build_dataset.py (City), build_county.py (County) and build_school.py (School District)."""
from __future__ import annotations


def build_population(gov, docs) -> dict | None:
    """The government's resident population by year and kind, or None. `docs` is the builder's document interner."""
    from build_dataset import read_csv   # deferred: build_dataset imports this module
    path = gov.mapping / "population.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = []
    for r in rows:
        row = {"year": int(r["year"]), "as_of": (r.get("as_of") or "").strip(),
               "population": int(r["population"]), "kind": r["kind"], "vintage": r["vintage"].strip()}
        if (r.get("source_doc") or "").strip():
            row["doc"] = docs(r["source_doc"].strip())
            row["p"] = int(r["source_page"])
        else:
            row["url"] = r["source_url"].strip()
        out.append(row)
    return {"rows": out, "years": sorted({r["year"] for r in out})}
