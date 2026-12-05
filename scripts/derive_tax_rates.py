"""Drafter for mapping/tax_rates.csv of a government whose budget is adopted by resolution (scripts/derive.py protocol).

Source: the resolutions' output (<processed_dir>/resolutions_<route>.csv, written by extract_county_resolutions.py),
one `tax` / `millage` row per resolution book, and each resolution book's YAML (`budget_year`, `edition`).

    tax            real_estate (the resolution prints the real estate rate)
    year           the book's budget_year
    label          "<year> Proposed Budget" when the book's edition says proposed, else "<year> Budget"
    rate, unit     the printed rate; unit from the printed line (MILLS -> mills)
    assessed_year  the budget year (the rate is levied on that year's roll)
    account        blank: the resolution names no budget line (fill by hand when a note needs one)
    source         <pdf>#page=<page>
    evidence       the printed line, in double quotes

Only the two years the tax page compares (site.yaml tax_estimate this_year and next_year) are drafted: the page reads
no other year, and a row for an older year would change the rates the site publishes. Without that setting, every book.
Reads data/processed and config only.
"""
from __future__ import annotations

import csv
import re

import govconfig

CLAIMS = "mapping/tax_rates.csv"
KEY = ("tax", "year")
COLUMNS = ["tax", "year", "label", "rate", "unit", "assessed_year", "account", "source", "evidence"]
FAMILY = "budget_resolution"
UNITS = {"MILLS": "mills"}


def applies(gov) -> bool:
    return bool(gov.books_of(FAMILY))


def _years() -> set[int] | None:
    est = govconfig.load_site().get("tax_estimate") or {}
    years = {est[k] for k in ("this_year", "next_year") if est.get(k)}
    return years or None


def generate(gov) -> list[dict]:
    books = gov.books_by(FAMILY, "budget_year")
    figures = gov.processed / f"resolutions_{gov['route']}.csv"
    if not figures.exists():
        return []
    keep = _years()
    with figures.open(newline="", encoding="utf-8") as f:
        millage = [r for r in csv.DictReader(f) if r["section"] == "tax" and r["role"] == "millage"]
    rows = []
    for r in millage:
        year = int(r["budget_year"])
        if year not in books or (keep and year not in keep):
            continue
        proposed = re.search(r"\bproposed\b", str(books[year].get("edition", "")), re.I)
        words = re.findall(r"[A-Za-z]+", r["line"].upper())
        unit = next((UNITS[w] for w in words if w in UNITS), "")
        rows.append({
            "tax": "real_estate", "year": str(year),
            "label": f"{year} Proposed Budget" if proposed else f"{year} Budget",
            "rate": r["amount"], "unit": unit, "assessed_year": str(year), "account": "",
            "source": f"{r['source_doc']}#page={r['source_page']}",
            "evidence": f"\"{r['line']}\"",
        })
    return rows
