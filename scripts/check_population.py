#!/usr/bin/env python3
"""Check the resident population, shared by every government's check.

`check_population(budget, docs, gov)` tests budget.json `population` (from mapping/population.csv, built by
build_population.py): every row has exactly one kind of source (a document and page, or an outside address); the
population is greater than zero; no two rows give the same year and kind; and a row from a document in the
repository prints its population on that page — the figure with the comma formatting the source prints. Returns the
failure count; prints "no rows" and returns 0 for a government that keeps no file."""
from __future__ import annotations

_pages: dict = {}


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def page_text(gov, doc: str, page: int) -> str:
    """The text layer of one page of a document in the repository (pypdfium2, read once per page)."""
    if (doc, page) not in _pages:
        import pypdfium2 as pdfium   # deferred: only a row citing a repository document needs it
        path = gov.source_path(doc)
        with pdfium.PdfDocument(str(path)) as pdf:
            _pages[(doc, page)] = pdf[page - 1].get_textpage().get_text_range().replace("\r", "")
    return _pages[(doc, page)]


def check_population(budget, docs, gov) -> int:
    """One source per row, a positive population, one row per year and kind, and a repository row's figure printed on
    its page."""
    P = budget.get("population") or {}
    print("\nResident population (mapping/population.csv):")
    rows = P.get("rows") or []
    if not rows:
        print("   no rows: the government keeps no population.csv")
        return 0
    bad, seen = 0, {}
    for n, r in enumerate(rows, start=1):
        name = f"{r['year']} {r['kind']}"
        has_doc, has_url = r.get("doc") is not None, bool(r.get("url"))
        ok = has_doc != has_url
        bad += not ok
        source = (f"document {docs[r['doc']]} page {r['p']}" if has_doc and not has_url else r["url"]
                  if has_url and not has_doc else "two sources or none")
        print(f"{mark(ok)} {name}: {source}")
        ok = r["population"] > 0
        bad += not ok
        if not ok:
            print(f"FAIL {name}: population {r['population']} is not greater than zero")
        key = (r["year"], r["kind"])
        if key in seen:
            bad += 1
            print(f"FAIL {name}: row {n} repeats the year and kind of row {seen[key]}")
        seen.setdefault(key, n)
        if has_doc and not has_url:
            text = page_text(gov, docs[r["doc"]], r["p"])
            want = f"{r['population']:,}"
            ok = want in text
            bad += not ok
            print(f"{mark(ok)} {name}: {want} " + ("is printed on" if ok else "is NOT printed on")
                  + f" page {r['p']} of {docs[r['doc']]}")
    years = sorted({r["year"] for r in rows})
    print(f"     {len(rows)} rows over {len(years)} years: " + ", ".join(
        f"{y} {', '.join(sorted({r['kind'] for r in rows if r['year'] == y}))}" for y in years))
    return bad
