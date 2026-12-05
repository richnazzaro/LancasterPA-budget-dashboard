"""Drafter for mapping/org_structure.csv of a government whose budget books print line-item columns
(scripts/derive.py protocol).

Source: the government's line-item columns' output (`<processed_dir>/budget_long_<book stem>.csv`, one per book of the
line-item-columns layout family). One row per org code the books print, keyed by org code and fund.

    org_code          the code the books print (first part of account_code)
    fund              the fund the code is budgeted under
    department, unit  the unit the org code belongs to, filled only when the code's four-digit prefix maps to a single
                      unit among the rows of the hand file (and, for a prefix with no hand row, the drafter's last full
                      proposal); an ambiguous prefix is left blank and named under "which unit?"
    printed_department
                      the department the books print for the code, by year: `<department> (<years>)`; where two books
                      print one year, the newest book's wording wins (the newest is the one with the later budget year)
    printed_names     the bureau names the books print, by year, oldest name first: `<name> (<years>); <name> (<years>)`
    notes             blank: the evidence a person writes

A year counts for a code only when the newest book that prints that year prints the code for it with a nonzero amount;
older books' look-back columns do not extend a code past the year it was retired. The projection book is not a
line-item-columns book and does not count. Reads data/processed and config only.
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path

CLAIMS = "mapping/org_structure.csv"
KEY = ("org_code", "fund")
COLUMNS = ["org_code", "fund", "department", "unit", "printed_department", "printed_names", "notes"]
OPTIONAL = ("notes",)                         # the notes are the evidence a person writes, never drafted
FAMILY = "lineitem_columns"                   # the layout family whose output carries org-coded line items
PREFIX = 4                                    # the org code's department+bureau digits, the family a unit maps from
DASH = "\u2013"                               # a printed year range, as the hand file writes it


def applies(gov) -> bool:
    """True when the government has books of the family that prints org-coded line items."""
    return bool(gov.books_of(FAMILY))


def _rows(path: Path) -> list[dict]:
    """A CSV's rows, or none when it does not exist."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def _amount(value) -> float:
    """A printed amount as a number; anything unreadable counts as zero."""
    text = str(value or "").strip().replace(",", "").replace("$", "")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1]
    try:
        return float(text)
    except ValueError:
        return 0.0


def _books(gov) -> list[dict]:
    """The government's line-item books, oldest first: the printed years, budget year (the latest year it prints)
    and the rows of each book's processed output."""
    out = []
    for stem in gov.books_of(FAMILY):
        rows = _rows(gov.processed / f"budget_long_{stem}.csv")
        if not rows:
            continue
        years = {int(r["fiscal_year"]) for r in rows if str(r.get("fiscal_year", "")).strip().isdigit()}
        if not years:
            continue
        out.append({"rows": rows, "years": years, "budget_year": max(years)})
    out.sort(key=lambda b: b["budget_year"])
    return out


def _per_year(books: list[dict]) -> dict[tuple, dict[int, tuple]]:
    """For each (org code, fund), the department and bureau printed for each year: the newest book that prints that
    year wins, and only a nonzero amount counts, so a code retired before a later book's look-back column ends there."""
    printed: dict[tuple, dict[int, tuple]] = defaultdict(dict)
    years = sorted({y for b in books for y in b["years"]})
    for year in years:
        covering = [b for b in books if year in b["years"]]
        if not covering:
            continue
        book = max(covering, key=lambda b: b["budget_year"])
        seen: dict[tuple, list[tuple]] = defaultdict(list)
        for r in book["rows"]:
            if str(r.get("fiscal_year", "")).strip() != str(year):
                continue
            org = (r.get("org_code") or "").strip()
            if not org or _amount(r.get("amount")) == 0:
                continue
            seen[(org, (r.get("fund") or "").strip())].append(
                ((r.get("department") or "").strip(), (r.get("bureau") or "").strip()))
        for key, values in seen.items():
            printed[key][year] = Counter(values).most_common(1)[0][0]
    return printed


def _ranges(years) -> str:
    """A set of years as the hand file writes it: consecutive runs joined with an en dash, runs with `, `."""
    ys = sorted(set(years))
    parts, i = [], 0
    while i < len(ys):
        j = i
        while j + 1 < len(ys) and ys[j + 1] == ys[j] + 1:
            j += 1
        parts.append(str(ys[i]) if i == j else f"{ys[i]}{DASH}{ys[j]}")
        i = j + 1
    return ", ".join(parts)


def _by_year(per: dict[int, tuple], index: int) -> str:
    """A column of per-year values as `name (years); name (years)`, oldest name first."""
    grouped: dict[str, list[int]] = defaultdict(list)
    for year, values in per.items():
        if values[index]:
            grouped[values[index]].append(year)
    ordered = sorted(grouped.items(), key=lambda kv: (min(kv[1]), kv[0]))
    return "; ".join(f"{name} ({_ranges(ys)})" for name, ys in ordered)


def _prefix_units(gov) -> dict[str, set[tuple]]:
    """The (department, unit) each org-code prefix maps to, from the hand file's rows; a prefix the hand file does not
    carry falls back to the drafter's last full proposal (also under data/processed), so re-drafting a deleted hand
    row still knows its unit."""
    hand = _rows(gov.path(CLAIMS))
    proposal = _rows(gov.processed / "derived" / Path(CLAIMS).name)
    out: dict[str, set[tuple]] = defaultdict(set)
    for source in (hand, proposal):
        local: dict[str, set[tuple]] = defaultdict(set)
        for r in source:
            unit = (r.get("unit") or "").strip()
            org = (r.get("org_code") or "").strip()
            if unit and org:
                local[org[:PREFIX]].add(((r.get("department") or "").strip(), unit))
        for prefix, units in local.items():
            if prefix not in out:                 # the hand file wins for any prefix it carries
                out[prefix] = units
    return out


def _which_unit(printed: dict[tuple, dict[int, tuple]], units: dict[str, set[tuple]]) -> list[str]:
    """The org-code prefixes whose unit cannot be decided, as `org code <prefix>xxx: which unit? (… )` lines."""
    codes: dict[str, list[tuple]] = defaultdict(list)
    for (org, _fund) in printed:
        codes[org[:PREFIX]].append((org, _fund))
    lines = []
    for prefix in sorted(codes):
        mapped = units.get(prefix, set())
        if len(mapped) == 1:
            continue
        shown = []
        for org, fund in sorted(codes[prefix]):
            per = printed[(org, fund)]
            name = _by_year(per, 1) or _by_year(per, 0)
            shown.append(f"{org} print{'s' if len(per) == 1 else ''} {name!r}")
        lines.append(f"org code {prefix}xxx: which unit? ({'; '.join(shown)})")
    return lines


def generate(gov) -> list[dict]:
    printed = _per_year(_books(gov))
    units = _prefix_units(gov)
    for line in _which_unit(printed, units):
        print(line)
    rows = []
    for (org, fund), per in sorted(printed.items()):
        mapped = units.get(org[:PREFIX], set())
        one = next(iter(mapped)) if len(mapped) == 1 else ("", "")
        rows.append({
            "org_code": org, "fund": fund,
            "department": one[0], "unit": one[1],
            "printed_department": _by_year(per, 0), "printed_names": _by_year(per, 1),
            "notes": "",
        })
    return rows
