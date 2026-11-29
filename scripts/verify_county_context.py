#!/usr/bin/env python3
"""Check a government's context facts (notes/context_facts.csv) against the text of the pages they cite.

    python scripts/verify_county_context.py [--gov <id>]   (default: the only government with context facts)

Each fact names a source document and page. This reads that page's text layer and confirms the figure is printed there
(`find`: spaces, commas and "$" are ignored, because the resolutions' text layer splits amounts; "YEAR|TOKEN" means a
line that starts with YEAR and contains TOKEN, for the audited report's millage table). A fact's `also_in` (a page of the
County's budget presentation, "file#page") is confirmed the same way, so where the presentation repeats a figure that a
primary document prints, the two are shown to agree. A fact of kind "calculated" has no `find`; its `also_in` page is
checked for the value.

Writes data/processed/county/validation_context_county.csv (fact, document, page, check, expected, passed). Exit status 1
when any figure is not on its page. The arithmetic ties (agency grants add to their totals, the Capital Improvement
Fund adds up, the resolution's lines match) are in scripts/check_county.py.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

import pdfplumber
import pypdfium2

import govconfig

ROOT = Path(__file__).resolve().parent.parent


def facts_file(gov) -> Path:
    """The government's hand-kept context facts (notes/context_facts.csv)."""
    return gov.notes / "context_facts.csv"


def output_file(gov) -> Path:
    """The page checks, in the government's processed folder, named after its route."""
    return gov.processed / f"validation_context_{gov['route']}.csv"


_pages: dict = {}


def page_text(gov, doc: str, page: int) -> str:
    if (doc, page) not in _pages:
        path = gov.source_path(doc)
        if not path.exists():
            raise FileNotFoundError(doc)
        with pdfplumber.open(path) as pdf:
            text = pdf.pages[page - 1].extract_text() or ""
        # A slide whose chart title overlaps its text can scramble pdfplumber's lines; pdfium orders them differently.
        pdfium = pypdfium2.PdfDocument(str(path))[page - 1].get_textpage().get_text_range()
        _pages[(doc, page)] = text + "\n" + pdfium.replace("\r", "")
    return _pages[(doc, page)]


def flat(t: str) -> str:
    return re.sub(r"[\s,$]", "", t)


def present(text: str, find: str) -> bool:
    if "|" in find:
        year, token = find.split("|", 1)
        return any(re.match(rf"\s*{re.escape(year)}\b", ln) and token in ln for ln in text.split("\n"))
    return flat(find) in flat(text)


def main(argv: list[str] | None = None, gov=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--gov", help="government id (default: the only government with context facts)")
    args = ap.parse_args(argv)
    if gov is None and args.gov is None:
        with_facts = [g for g in govconfig.list_governments() if facts_file(govconfig.government(g)).exists()]
        if len(with_facts) != 1:
            sys.exit(f"{len(with_facts)} governments have context facts ({', '.join(with_facts) or 'none'}); "
                     f"choose one with --gov")
        args.gov = with_facts[0]
    gov = gov or govconfig.government(args.gov)
    out_path = output_file(gov)
    rows = list(csv.DictReader(facts_file(gov).open(newline="", encoding="utf-8")))
    out, bad = [], 0
    for r in rows:
        checks = []
        if r["source_kind"] != "calculated":
            checks.append(("source page", r["source_doc"], int(r["source_page"]), r["find"]))
        if r["also_in"]:
            doc, pg = r["also_in"].split("#")
            val = r["find"] if r["source_kind"] != "calculated" and "|" not in r["find"] else (f"{int(r['value']):,}" if r["value"].isdigit() else r["value"])
            if r["unit"] == "text":
                val = r["value"]  # a label (e.g. "Reassessment"): the slide must carry the same word
            if "|" in val:
                val = val.split("|", 1)[1]
            checks.append(("presentation agrees", doc, int(pg), val))
        for name, doc, pg, find in checks:
            ok = present(page_text(gov, doc, pg), find)
            bad += not ok
            out.append({"fact": r["id"], "check": name, "source_doc": doc, "source_page": pg, "expected": find, "passed": ok})
            if not ok:
                print(f"FAIL {r['id']}: {find!r} not on {doc} p{pg}")
    with out_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["fact", "check", "source_doc", "source_page", "expected", "passed"], lineterminator="\n")
        w.writeheader()
        w.writerows(out)
    print(f"{len(rows)} context facts, {len(out)} page checks, {bad} failed -> {govconfig.rel(out_path)}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
