"""Drafter for mapping/tax_rates.csv of a government whose budget is adopted by resolution (scripts/derive.py protocol).

Source: the resolutions' output (<processed_dir>/resolutions_<route>.csv, written by extract_county_resolutions.py),
one `tax` / `millage` row per resolution book, and each resolution book's YAML (`budget_year`, `edition`).

    tax            real_estate (the resolution prints the real estate rate)
    year           the book's budget_year
    label          the kind's text.tax_rate_label_proposed when the book's edition says proposed, else
                   text.tax_rate_label ({year} is filled in); a government.yaml `text` entry of the same name wins
    rate, unit     the printed rate; unit from the printed line (MILLS -> mills)
    assessed_year  the budget year (the rate is levied on that year's roll)
    account        blank: the resolution names no budget line (fill by hand when a note needs one)
    source         <pdf>#page=<page>
    evidence       the printed line, in double quotes

Every year a resolution book prints a rate for is drafted (owner decision 2026-12-05: whatever years have budget data).
Reads data/processed and config only.
"""
from __future__ import annotations

import csv
import re

import govconfig

CLAIMS = "mapping/tax_rates.csv"
KEY = ("tax", "year")
COLUMNS = ["tax", "year", "label", "rate", "unit", "assessed_year", "account", "source", "evidence"]
OPTIONAL = ("account",)   # the resolution names no budget line; a person adds one only when a note needs it
FAMILY = "budget_resolution"
UNITS = {"MILLS": "mills"}


def applies(gov) -> bool:
    return bool(gov.books_of(FAMILY))


def _labels(gov) -> tuple[str, str]:
    """(the label of an adopted rate, of a proposed rate): the kind's text, a government.yaml text entry winning."""
    text = dict(govconfig.load_kind(gov["kind"]).get("text", {}))
    text.update(gov.get("text") or {})
    return text.get("tax_rate_label", "{year}"), text.get("tax_rate_label_proposed", text.get("tax_rate_label", "{year}"))


def generate(gov) -> list[dict]:
    books = gov.books_by(FAMILY, "budget_year")
    figures = gov.processed / f"resolutions_{gov['route']}.csv"
    if not figures.exists():
        return []
    adopted_label, proposed_label = _labels(gov)
    with figures.open(newline="", encoding="utf-8") as f:
        millage = [r for r in csv.DictReader(f) if r["section"] == "tax" and r["role"] == "millage"]
    rows = []
    for r in millage:
        year = int(r["budget_year"])
        if year not in books:
            continue
        proposed = re.search(r"\bproposed\b", str(books[year].get("edition", "")), re.I)
        words = re.findall(r"[A-Za-z]+", r["line"].upper())
        unit = next((UNITS[w] for w in words if w in UNITS), "")
        rows.append({
            "tax": "real_estate", "year": str(year),
            "label": (proposed_label if proposed else adopted_label).format(year=year),
            "rate": r["amount"], "unit": unit, "assessed_year": str(year), "account": "",
            "source": f"{r['source_doc']}#page={r['source_page']}",
            "evidence": f"\"{r['line']}\"",
        })
    return rows