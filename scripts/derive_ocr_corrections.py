"""Drafter for notes/ocr_corrections.csv of a government whose scanned books are read by x-position (scripts/derive.py protocol).

Source: the proposals the reader writes for each scanned book (<processed_dir>/ocr_proposals_<book stem>.csv, from
extract_county.py with county_ocr_corrections.propose). A proposal is a row whose printed variance does not add up as
OCR read it, where the printed % change singles out the one misread amount and the value that restores both:

    source_doc, source_page   the scanned book and its page
    row_label                 the row's label as the reader builds it (extract_county.row_keys), with " #2" on a repeat
    column                    the misread cell: budget_<year> or variance
    ocr_text                  the cell as OCR read it (evidence only: the reader finds a fix by page + row + column)
    corrected_value           the value the printed arithmetic gives
    evidence                  the arithmetic, in the hand file's wording, ending "Proven by the printed arithmetic; not
                              yet checked against the page image."

Nothing here reads a page image, so the draft never says it did. Where the hand file already holds a row for the same
key and the same corrected value, the draft carries the hand row's `ocr_text` and `evidence` as they are (a person
checked the image, or read it there): only a different corrected value is a difference. Hand rows no proposal covers
(amounts and labels read from the page image, which the arithmetic cannot prove) are carried into the draft unchanged
so that they are not listed as "not produced" on every run; the drafter never proposes them.

Reads data/processed and the hand file only (never a PDF).
"""
from __future__ import annotations

import csv

CLAIMS = "notes/ocr_corrections.csv"
KEY = ("source_doc", "source_page", "row_label", "column")
COLUMNS = ["source_doc", "source_page", "row_label", "column", "ocr_text", "corrected_value", "evidence"]
OPTIONAL = ()                  # every column is filled from the proposal
FAMILY = "xposition_rows"
NOT_CHECKED = " Proven by the printed arithmetic; not yet checked against the page image."


def applies(gov) -> bool:
    """True when the government has a scanned book (an `ocr` block) of the family the reader proposes for."""
    return any(cfg.get("ocr") for cfg in gov.books_of(FAMILY).values())


def _rows(path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _key(row: dict) -> tuple:
    return tuple(str(row.get(k, "")).strip() for k in KEY)


def generate(gov) -> list[dict]:
    books = {f"{stem}.pdf" for stem, cfg in gov.books_of(FAMILY).items() if cfg.get("ocr")}
    hand = {_key(r): r for r in _rows(gov.path(CLAIMS)) if r["source_doc"] in books}
    rows = {}
    for path in sorted(gov.processed.glob("ocr_proposals_*.csv")):
        for p in _rows(path):
            row = {c: p[c] for c in COLUMNS}
            row["evidence"] = p["evidence"] + NOT_CHECKED
            h = hand.get(_key(row))
            if h is not None and h["corrected_value"].strip() == row["corrected_value"].strip():
                row["ocr_text"], row["evidence"] = h["ocr_text"], h["evidence"]
            rows[_key(row)] = row
    for k, h in hand.items():
        rows.setdefault(k, {c: h[c] for c in COLUMNS})
    return list(rows.values())
