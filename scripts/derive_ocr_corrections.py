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

Nothing here reads a page image, so the draft never says it did. The draft is the arithmetic proposals and nothing
else: it does not depend on the hand file. A hand row whose evidence a person extended after checking the image
(the drafted text, then "Checked against the page image.") agrees with its proposal; a different corrected value is a
difference. Hand rows read from the page image (evidence beginning "Read from the page image": amounts and labels the
arithmetic cannot prove) are the person's own: the drafter never proposes them and does not list them as "not produced".

Reads data/processed only (never a PDF, never the hand file).
"""
from __future__ import annotations

import csv

CLAIMS = "notes/ocr_corrections.csv"
KEY = ("source_doc", "source_page", "row_label", "column")
COLUMNS = ["source_doc", "source_page", "row_label", "column", "ocr_text", "corrected_value", "evidence"]
OPTIONAL = ()                  # every column is filled from the proposal
FAMILY = "xposition_rows"
IMAGE_READ = "Read from the page image"    # how a person's evidence begins for a row read from the image, not proven
NOT_CHECKED = " Proven by the printed arithmetic; not yet checked against the page image."


def applies(gov) -> bool:
    """True when the government has a scanned book (an `ocr` block) of the family the reader proposes for."""
    return any(cfg.get("ocr") for cfg in gov.books_of(FAMILY).values())


def _rows(path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def hand_only(row: dict) -> bool:
    """A hand row read from the page image: the arithmetic cannot prove it, so the drafter never produces it."""
    return row.get("evidence", "").strip().startswith(IMAGE_READ)


def agrees(column: str, hand: str, draft: str) -> bool:
    """A person's evidence that is the drafted arithmetic plus what the image check added is the same evidence."""
    return column == "evidence" and hand.startswith(draft.removesuffix(NOT_CHECKED))


def generate(gov) -> list[dict]:
    rows = {}
    for path in sorted(gov.processed.glob("ocr_proposals_*.csv")):
        for p in _rows(path):
            row = {c: p[c] for c in COLUMNS}
            row["evidence"] = p["evidence"] + NOT_CHECKED
            rows[tuple(row[k] for k in KEY)] = row
    return list(rows.values())
