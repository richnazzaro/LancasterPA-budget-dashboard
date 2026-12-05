"""Drafter for mapping/units.csv of a government whose budget is the state's PDE-2028 form (scripts/derive.py protocol).

Source: the kind's default table, kinds/<kind>/pde2028_units.csv -- the state form's function codes, the name each
function is printed under, and the form's own series grouping -- and the government's processed line items
(<processed_dir>/budget_long_*.csv), which say which of those functions its forms actually print.

    department, unit, kind, notes    the default table's row, unchanged
    division, chart_page, descriptions, aliases
                                     blank: the form prints no org chart, division or description

A department row (no unit) is drafted when at least one function under it is printed. A function the table does not
name is not drafted: the government's own file decides how to place it. Reads data/processed and config only.
"""
from __future__ import annotations

import csv

import govconfig

CLAIMS = "mapping/units.csv"
KEY = ("department", "unit")
COLUMNS = ["department", "unit", "kind", "division", "chart_page", "descriptions", "aliases", "notes"]
OPTIONAL = ("division", "chart_page", "descriptions", "aliases")   # a state form prints no org chart, division, description ids or old slugs
FAMILY = "pde2028"
TABLE = "pde2028_units.csv"                 # the kind's default table for this layout family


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
    """The function codes the government's processed line items print, and the thousand-series group each sits in.

    A line's account code is the form's function (or revenue) code, followed by the object code where the form prints
    one; the group a line rolls up to is its first digit and three zeros (the form's own numbering).
    """
    codes = set()
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        with path.open(newline="", encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                code = (row.get("account_code") or "").strip().split("-")[0]
                if code:
                    codes.add(code)
                    codes.add(code[0] + "000")
    return codes


def _code(row: dict) -> str:
    """The function code a default row names: its unit starts with the printed code."""
    return (row.get("unit") or "").strip().split(" ", 1)[0]


def generate(gov) -> list[dict]:
    defaults = _defaults(gov)
    printed = _printed(gov)
    functions = {(r.get("department") or "").strip() for r in defaults
                 if (r.get("unit") or "").strip() and _code(r) in printed}
    rows = []
    for d in defaults:
        if (d.get("unit") or "").strip():
            if _code(d) not in printed:
                continue
        elif (d.get("department") or "").strip() not in functions:
            continue
        rows.append({c: (d.get(c) or "").strip() for c in COLUMNS})
    return rows