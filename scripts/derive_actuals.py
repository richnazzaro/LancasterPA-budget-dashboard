"""Drafter for mapping/actuals.csv of a government that keeps its audited actuals by hand (scripts/derive.py protocol).

Source: <processed_dir>/actuals_acfr_<year>.csv, written by extract_county_acfr.py from each audited report's
budget-vs-actual statement, one file per audited_report book (`fiscal_year` in the book's YAML).

Applies to a government with audited_report books none of whose schedules names `book_funds`: those books are not
tied out to line-item budget books, so their statement reaches the site through this hand file. A government whose
schedules name `book_funds` (the County) is built straight from the processed CSV and keeps no hand file.

One hand row per fund, year, column and line (the file's own vocabulary, schemas/csv/actuals.schema.json):

    column        budget = the statement's Final column; actual = its Actual column (Original is not kept)
    revenues      the Total revenues row
    expenditures  the Total expenditures row
    transfers_in, transfers_out, debt_issued
                  the other financing lines, by their printed words (LINES below); a line with other words stops the run
                  with a message naming it, so a new kind of financing is a decision, not a silent omission
    net_change    the Net change in fund balance row
    beginning_balance
                  the Beginning of year row, budget column only (the hand file keeps the one figure the statement
                  prints for the year's start; check_school.check_actuals falls back to it for the actual column)
    ending_balance
                  the End of year row
    fund, source_doc, source_page, fiscal_year
                  from the processed row and the book (the statement's PDF page)
    evidence      blank: the statement's heading and the line's own words are the person's note (the schema needs one);
                  it is listed under "fill manually" for every row this drafter adds. Not derived, never guessed.

Amounts are the printed dollars with the printed sign (transfers out negative). Reads data/processed and config only.
"""
from __future__ import annotations

import csv

import govconfig
from govconfig import ConfigError, rel

CLAIMS = "mapping/actuals.csv"
KEY = ("fiscal_year", "fund", "column", "line")
COLUMNS = ["fiscal_year", "fund", "column", "line", "amount", "source_doc", "source_page", "evidence"]
FAMILY = "audited_report"

# The hand file's column of each processed column (the Original budget is not kept).
CELL_COLUMN = {"final": "budget", "actual": "actual"}
# Printed starts of the other financing lines -> the hand file's line.
LINES = {"transfers in": "transfers_in", "transfers out": "transfers_out", "issuance of debt": "debt_issued"}
# The processed (section, row_type) -> the hand file's line.
ROWS = {("revenue", "total"): "revenues", ("expenditure", "total"): "expenditures",
        ("net_change", "net_change"): "net_change", ("fund_balance", "beginning"): "beginning_balance",
        ("fund_balance", "ending"): "ending_balance"}
# Lines the statement prints once for the year's start: only this column is drafted.
ONLY_COLUMN = {"beginning_balance": "budget"}


def applies(gov) -> bool:
    books = gov.books_of(FAMILY)
    return bool(books) and not any(s.get("book_funds") for b in books.values() for s in b.get("schedules", []))


def _line(row: dict, path) -> str | None:
    """The hand file's line for a processed row, or None for a row the hand file does not keep (a group or sub-total)."""
    key = (row["section"], row["row_type"])
    if key in ROWS:
        return ROWS[key]
    if key == ("transfer", "line"):
        low = row["line"].lower()
        for start, line in LINES.items():
            if low.startswith(start):
                return line
        raise ConfigError(f"{rel(path)}: p{row['source_page']}: the other financing line {row['line']!r} is not one of "
                          f"{', '.join(LINES)} (scripts/derive_actuals.py LINES): decide where the hand file keeps it")
    return None


def generate(gov) -> list[dict]:
    rows = []
    for year in gov.books_by(FAMILY, "fiscal_year"):
        path = gov.processed / f"actuals_acfr_{year}.csv"
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                line = _line(r, path)
                if line is None:
                    continue
                for cell, column in CELL_COLUMN.items():
                    if ONLY_COLUMN.get(line, column) != column or r[cell] == "":
                        continue
                    rows.append({"fiscal_year": r["fiscal_year"], "fund": r["fund"], "column": column, "line": line,
                                 "amount": r[cell], "source_doc": r["source_doc"], "source_page": r["source_page"],
                                 "evidence": ""})
    return rows
