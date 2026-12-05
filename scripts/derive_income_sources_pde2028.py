"""Drafter for mapping/income_sources.csv of a government whose budget is the state's PDE-2028 form
(scripts/derive.py protocol).

Source: the kind's default table, kinds/<kind>/pde2028_income_sources.csv -- each revenue code the form prints, the
income source the site shows it under, and the printed line in `evidence` -- and the government's processed line items
(<processed_dir>/budget_long_*.csv), which say which of those codes its forms actually print.

    code, source, evidence    the default table's row, unchanged
    fund                      blank: the row names the line in every fund

A code no form prints is not drafted; a code the table does not define (a one-off grant, borrowed money) is left to the
government's own file. Reads data/processed and config only.
"""
from __future__ import annotations

import csv

import govconfig

CLAIMS = "mapping/income_sources.csv"
KEY = ("code", "fund")
COLUMNS = ["code", "fund", "source", "evidence"]
FAMILY = "pde2028"
TABLE = "pde2028_income_sources.csv"        # the kind's default table for this layout family


def applies(gov) -> bool:
    return bool(gov.books_of(FAMILY))


def _defaults(gov) -> list[dict]:
    """The kind's default rows for this form; none when the kind has no table."""
    path = govconfig.KINDS_DIR / gov.kind / TABLE
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _printed(gov) -> set[str]:
    """The revenue object codes the government's processed line items print."""
    codes = set()
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        with path.open(newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            sides = "side" in (reader.fieldnames or [])     # budget_long marks each line's side
            for row in reader:
                if sides and (row.get("side") or "").strip() != "income":
                    continue
                code = (row.get("account_code") or "").strip().rsplit("-", 1)[-1]
                if code:
                    codes.add(code)
    return codes


def generate(gov) -> list[dict]:
    printed = _printed(gov)
    return [{c: (d.get(c) or "").strip() for c in COLUMNS}
            for d in _defaults(gov) if (d.get("code") or "").strip() in printed]
