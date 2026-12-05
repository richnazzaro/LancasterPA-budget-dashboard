"""Drafter for mapping/debt.csv of a government whose budget is a PDE-2028 form (scripts/derive.py protocol).

Source: the form reader's schedule (<processed_dir>/debt_<book>.csv, written by extract_pde2028.py from each form's
Schedule Of Indebtedness), one file per book. Every figure the schedule prints for every date it prints is drafted, per
form: two forms' estimates of one date stay two rows.

    as_of, fund, kind   the printed date (ISO), the printed fund heading, the kind of line the reader found; the form's
                        TOTAL INDEBTEDNESS covers every fund, so its fund is the government's primary fund
    code                the printed liability code (05xx) of a line; `total` / `short` for the printed totals (the
                        hand file's vocabulary, schemas/csv/debt.schema.json)
    name                the printed name: a line's, the printed `Total <fund>`, the printed Short-Term Payables
                        heading, TOTAL INDEBTEDNESS
    amount              the printed figure, in dollars
    source_doc, source_page   the form and its page
    evidence            the printed line, in double quotes, and the printed column heading in parentheses

Reads data/processed and config only (never a PDF); the schedule's footing is checked by the reader.
"""
from __future__ import annotations

import csv

CLAIMS = "mapping/debt.csv"
KEY = ("as_of", "fund", "source_doc", "kind", "code")
COLUMNS = ["as_of", "fund", "kind", "code", "name", "amount", "source_doc", "source_page", "evidence"]
OPTIONAL = ()                  # every column is filled from the printed schedule
FAMILY = "pde2028"
PRINTED_CODE = {"long_term_total": "total", "short_term": "short", "total_indebtedness": "total"}


def applies(gov) -> bool:
    return bool(gov.books_of(FAMILY))


def _amount(text: str) -> str:
    value = float(text)
    return str(int(value)) if value.is_integer() else text


def generate(gov) -> list[dict]:
    rows = []
    for path in sorted(gov.processed.glob("debt_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                kind = r["kind"]
                rows.append({
                    "as_of": r["as_of"],
                    "fund": r["fund"] or gov.primary_fund,
                    "kind": kind,
                    "code": r["code"] or PRINTED_CODE[kind],
                    "name": r["name"],
                    "amount": _amount(r["amount"]),
                    "source_doc": r["source_doc"],
                    "source_page": r["source_page"],
                    "evidence": f"\"{r['line']}\" ({r['column']})",
                })
    return rows
