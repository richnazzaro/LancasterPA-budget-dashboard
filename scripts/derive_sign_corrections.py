"""Drafter for notes/sign_corrections.csv of a government whose books are line-item columns (scripts/derive.py protocol).

Source: <processed_dir>/sign_proposals_<book>.csv, written by extract_layout.py for each book it reads. The reader
applies the hand file's flips, so it computes the proposals first, from the book as printed, with the rule of
scripts/sign_corrections.py (a section's printed total proves exactly one flip of one or two lines). The reader still
applies only what the hand file holds; this drafter only appends the proposals the hand file lacks.

    source_doc, source_page, account_code, column   the line and the column whose minus sign the book dropped
    printed_value, corrected_value                  the figure as printed, and with its sign
    section, section_page, printed_total, line_sum, gap   the section whose printed total proves it
    evidence                                        the arithmetic, in words

Sections that no one or two lines explain (sign_corrections.py's `leave`) are not proposals and are never drafted.
Reads data/processed and config only (never a PDF). A book read by another reader (char_rows) has no proposals file.
"""
from __future__ import annotations

import csv

CLAIMS = "notes/sign_corrections.csv"
KEY = ("source_doc", "source_page", "account_code", "column")
COLUMNS = ["source_doc", "source_page", "account_code", "column", "printed_value", "corrected_value", "section",
           "section_page", "printed_total", "line_sum", "gap", "evidence"]
OPTIONAL = ()                  # every column comes from the proposal
FAMILY = "lineitem_columns"


def applies(gov) -> bool:
    return bool(gov.books_of(FAMILY))


def generate(gov) -> list[dict]:
    rows = []
    for path in sorted(gov.processed.glob("sign_proposals_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            rows += [{c: r[c] for c in COLUMNS} for r in csv.DictReader(f)]
    return rows
