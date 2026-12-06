"""Drafter for mapping/tax_rates.csv of a government whose budget is a PDE-2028 form (scripts/derive.py protocol).

Source: the form reader's tax page (<processed_dir>/tax_rates_<book>.csv, written by extract_pde2028.py from each form's
"Comparison of Tax Rate Changes to Index" page), one file per book. A government that adopts its budget by resolution
is drafted by derive_tax_rates.py; at most one of the two applies.

    tax            which tax a printed line is: matched on the printed tax name (TAXES); a line of another tax (a flat
                   local services tax, the real estate transfer tax) is not drafted
    year           the book's year (the year the form's budget year ends in)
    label          the form's printed period shortened to the site's school-year label ("2021-2022" -> "2021-22")
    rate, unit     the budget year's printed rate (the second column; a trailing zero dropped); unit from the printed
                   rate: a bare number is mills, a percent is %
    assessed_year  the budget year (the roll the rate is levied on); a rate levied on an older roll is a hand correction
                   a person reads from the form's RETR report, and is listed under "differs"
    account        blank: the form's codes are the state's own and no budget line carries them (OPTIONAL)
    source         <pdf>#page=<page>
    evidence       the printed line(s), in double quotes: the tax's code line, then the rate line printed under it

Every form on the tree is drafted (owner decision 2026-12-05: whatever years have budget data). Reads data/processed
and config only.
"""
from __future__ import annotations

import csv
import re
from decimal import Decimal

CLAIMS = "mapping/tax_rates.csv"
KEY = ("tax", "year")
COLUMNS = ["tax", "year", "label", "rate", "unit", "assessed_year", "account", "source", "evidence"]
OPTIONAL = ("account",)        # a person may leave it blank: nothing in the state form's codes names a budget line
FAMILY = "pde2028"
# tax -> (the printed tax name it matches, {the printed rate's unit: the hand file's unit})
TAXES = {
    "real_estate": (r"\bReal\s+Estate\s+Taxes$", {"": "mills"}),
    "earned_income": (r"\bEarned\s+Income\s+Taxes$", {"%": "%"}),
}


def applies(gov) -> bool:
    return bool(gov.books_of(FAMILY))


def _number(text: str) -> str:
    return format(Decimal(text).normalize(), "f")


def _label(period: str) -> str:
    m = re.fullmatch(r"(\d{4})-(\d{4})", period)
    return f"{m[1]}-{m[2][2:]}" if m else period


def _quote(r: dict) -> str:
    return " ".join(f'"{t}"' for t in (r["heading"], r["line"]) if t)


def generate(gov) -> list[dict]:
    rows = []
    for path in sorted(gov.processed.glob("tax_rates_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            printed = list(csv.DictReader(f))
        for tax, (name, units) in TAXES.items():
            for r in printed:
                if not re.search(name, r["name"], re.I) or r["unit"] not in units:
                    continue
                rows.append({
                    "tax": tax, "year": r["fiscal_year"], "label": _label(r["period"]),
                    "rate": _number(r["rate"]), "unit": units[r["unit"]], "assessed_year": r["fiscal_year"],
                    "account": "", "source": f"{r['source_doc']}#page={r['source_page']}", "evidence": _quote(r),
                })
    return rows
