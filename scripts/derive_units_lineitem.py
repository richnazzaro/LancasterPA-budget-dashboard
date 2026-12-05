"""Drafter for mapping/units.csv of a government whose budget books print line-item columns (scripts/derive.py protocol).

Source: `mapping/org_structure.csv`, the hand file that maps each budget org code to a unit. Every (department, unit)
that file names is a unit the budget prints; if `mapping/units.csv` lacks it, this drafter adds the row.

    department, unit  the unit the org codes belong to, from org_structure.csv; and one department row (unit blank,
                      kind "department") for every department it names, before that department's units
    kind, division, chart_page, descriptions, aliases
                      blank: whether the unit is a bureau or a department-wide group, its chart division and page,
                      which descriptions it shows and its old link slugs are a person's choice (listed by name)
    notes             blank: the evidence a person writes

Reads data/processed and config only.
"""
from __future__ import annotations

import csv
from pathlib import Path

CLAIMS = "mapping/units.csv"
KEY = ("department", "unit")
COLUMNS = ["department", "unit", "kind", "division", "chart_page", "descriptions", "aliases", "notes"]
OPTIONAL = ("aliases", "notes")               # old link slugs and the evidence are a person's to leave blank
FAMILY = "lineitem_columns"                   # the layout family whose output carries org-coded line items
ORG = "mapping/org_structure.csv"             # the org-code map that names the units this file groups


def applies(gov) -> bool:
    """True when the government has books of the family that prints org-coded line items."""
    return bool(gov.books_of(FAMILY))


def _rows(path: Path) -> list[dict]:
    """A CSV's rows, or none when it does not exist."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _named_units(gov) -> list[tuple]:
    """Every (department, unit) the org-code map names, in first-seen order; the drafter's last full proposal fills
    in any pair the hand file no longer carries, so re-drafting a deleted hand row still knows what to add."""
    pairs: dict[tuple, None] = {}
    for source in (_rows(gov.path(ORG)),
                   _rows(gov.processed / "derived" / Path(ORG).name)):
        for r in source:
            pair = ((r.get("department") or "").strip(), (r.get("unit") or "").strip())
            if pair[0]:
                pairs.setdefault((pair[0], ""), None)        # the department's own row
            if pair[0] and pair[1]:
                pairs.setdefault(pair, None)
    return list(pairs)


def generate(gov) -> list[dict]:
    """The full proposal: a row for every department and unit the org-code map names, each department before its units
    (the missing ones are what --write appends)."""
    pairs = _named_units(gov)
    rows = []
    for department in dict.fromkeys(d for d, _ in pairs):
        for d, unit in pairs:
            if d == department:
                rows.append({"department": d, "unit": unit, "kind": "" if unit else "department", "division": "",
                             "chart_page": "", "descriptions": "", "aliases": "", "notes": ""})
    return rows
