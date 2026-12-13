#!/usr/bin/env python3
"""Build a government's staff counts as site JSON (web/<data_path>/staff_counts.json).

Reads `governments/<id>/mapping/staff_counts.csv` — the government's staff counts, kept by hand from the tables its own
documents print (schema `schemas/csv/staff_counts.schema.json`): one row per measure, year and printed group, plus that
measure's printed total row — and writes one JSON:

    measures   one entry per measure, keyed by the measure's name as the CSV gives it:
                 unit    people (a head count) or positions (posts funded); every row of a measure carries one unit
                 groups  the printed groups, in the document's printed order, across every year of the measure
                 years   one entry per year, oldest first: the year, its as_of date, the printed total with the
                         document index and page it is printed on, and `values` — each group's count, document index
                         and page. A year the document prints as a total only (the newer budget presentations print
                         2025 and 2026 funded positions as a county-wide figure with no department columns) has an
                         empty `values` map; the site shows the total alone rather than a breakdown it does not have.

Every figure carries the same `doc` index as every other figure on the site and the PDF page it is printed on
(budget.json `docs`), so a staff count links to its source page like a budget amount does. The document interner is the
builder's own (`build_dataset.Interner`), so this module must be called before budget.json is written: an index into a
list that is then serialised. A `source_doc` cell names a document under the government's sources folder (a path, or the
file name alone) and is stored as the file name the site uses.

Reader-facing text is not here. A measure's heading is the site's wording, taken from the government's content/ files,
not from this data; the JSON carries the measure's name and unit and nothing a reader reads as a sentence.

Called by build_dataset.py (City) and build_county.py (County). A government that keeps no `mapping/staff_counts.csv`
writes no file and its pages render exactly as before.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import govconfig

CSV = "staff_counts.csv"        # governments/<id>/mapping/staff_counts.csv
UNITS = ("people", "positions")


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def doc_name(gov, cell: str, where: str) -> str:
    """The document interner's name for a `source_doc` cell: the PDF's file name, as every other figure's doc is named.

    A cell names a document under the government's sources folder, as a path from the repository root
    (`governments/<id>/sources/ACFR/<file>.pdf`) or as the file name alone. The path is checked to sit inside that
    folder and to exist, so a typo is a configuration error here rather than a link that goes nowhere on the site.
    """
    raw = cell.strip()
    if not raw:
        raise govconfig.ConfigError([f"{CSV}: {where}: no source_doc (every row cites the document that prints it)"])
    path = Path(raw)
    if path.suffix.lower() != ".pdf":
        raise govconfig.ConfigError([f"{CSV}: {where}: source_doc {raw!r} is not a PDF"])
    if len(path.parts) > 1:
        full = path if path.is_absolute() else govconfig.ROOT / path
        if not full.exists() and not path.is_absolute():
            also = gov.sources / path       # a path relative to the sources folder, e.g. ACFR/<file>.pdf
            if also.exists():
                full = also
        try:
            full.resolve().relative_to(gov.sources.resolve())
        except ValueError:
            raise govconfig.ConfigError([f"{CSV}: {where}: source_doc {raw!r} is not under "
                                         f"{govconfig.rel(gov.sources)}"]) from None
        if not full.exists():
            raise govconfig.ConfigError([f"{CSV}: {where}: source_doc {raw!r} does not exist"])
        return path.name
    found = gov.source_path(path.name)
    if not found.exists():
        raise govconfig.ConfigError([f"{CSV}: {where}: source_doc {raw!r} is not in {govconfig.rel(gov.sources)}"])
    return path.name


def build(gov, docs) -> dict | None:
    """The government's staff counts JSON, or None when it keeps no `mapping/staff_counts.csv`.

    `docs` is the builder's document interner: every cited document is interned here, so its index is the one
    budget.json's `docs` list holds, never -1.
    """
    path = gov.mapping / CSV
    if not path.exists():
        return None
    rows = read_rows(path)
    if not rows:
        return None
    problems: list[str] = []
    measures: dict[str, dict] = {}
    seen_group: set[tuple[str, int, str]] = set()
    as_of: dict[tuple[str, int], str] = {}
    totals: set[tuple[str, int]] = set()
    for n, r in enumerate(rows, start=2):          # n = line number in the file (header is line 1)
        where = f"line {n} ({r.get('measure') or '?'} {r.get('year') or '?'} {r.get('group') or '?'})"
        missing = [c for c in ("measure", "year", "as_of", "group", "value", "is_total", "source_doc",
                               "source_page", "unit") if not r.get(c)]
        if missing:
            problems.append(f"{CSV}: {where}: no {', '.join(missing)}")
            continue
        if r["is_total"] not in ("true", "false"):
            problems.append(f"{CSV}: {where}: is_total {r['is_total']!r} is not true or false")
            continue
        if r["unit"] not in UNITS:
            problems.append(f"{CSV}: {where}: unit {r['unit']!r} is not one of {', '.join(UNITS)}")
            continue
        try:
            year, value, page = int(r["year"]), int(r["value"]), int(r["source_page"])
        except ValueError:
            problems.append(f"{CSV}: {where}: year {r['year']!r}, value {r['value']!r} and source_page "
                            f"{r['source_page']!r} must be whole numbers")
            continue
        m = measures.setdefault(r["measure"], {"unit": r["unit"], "groups": [], "years": {}, "total": None})
        if m["unit"] != r["unit"]:
            problems.append(f"{CSV}: {where}: unit {r['unit']!r}, but every {r['measure']} row is "
                            f"{m['unit']!r} (a measure counts one thing)")
            continue
        if as_of.setdefault((r["measure"], year), r["as_of"]) != r["as_of"]:
            problems.append(f"{CSV}: {where}: as_of {r['as_of']!r}, but another {r['measure']} row for {year} is "
                            f"{as_of[(r['measure'], year)]!r} (one measure-year has one date)")
            continue
        is_total = r["is_total"] == "true"
        if is_total:
            if (r["measure"], year) in totals:
                problems.append(f"{CSV}: {where}: a second total row for {r['measure']} {year}")
                continue
            if m["total"] not in (None, r["group"]):
                problems.append(f"{CSV}: {where}: the total row is {r['group']!r}, but another {r['measure']} total "
                                f"row is {m['total']!r} (a measure's total row keeps one label)")
                continue
            totals.add((r["measure"], year))
            m["total"] = r["group"]
        if (r["measure"], year, r["group"]) in seen_group:
            problems.append(f"{CSV}: {where}: the group is listed twice for the year")
            continue
        seen_group.add((r["measure"], year, r["group"]))
        doc = docs(doc_name(gov, r["source_doc"], where))
        figure = {"value": value, "doc": doc, "page": page}
        y = m["years"].setdefault(year, {"year": year, "as_of": r["as_of"], "total": None, "total_doc": None,
                                         "total_page": None, "values": {}})
        if is_total:
            y["total"], y["total_doc"], y["total_page"] = value, doc, page
        else:
            y["values"][r["group"]] = figure
            if r["group"] not in m["groups"]:
                m["groups"].append(r["group"])
    for name, m in measures.items():
        for year, y in m["years"].items():
            if y["total"] is None:
                problems.append(f"{CSV}: {name} {year}: no total row (is_total true); every year needs the figure "
                                f"the document prints as its total")
        # The groups are the printed departments in printed order; a measure whose every year is a total only keeps
        # the groups it prints where it prints them, and no groups at all where it never does.
        m.pop("total", None)          # the total row's label: checked above, not part of the site's data
        m["years"] = [m["years"][y] for y in sorted(m["years"])]
    if problems:
        raise govconfig.ConfigError(problems)
    return {"measures": {name: measures[name] for name in sorted(measures)}}


def write(gov, out_dir: Path, docs) -> dict | None:
    """Write web/<data_path>/staff_counts.json; None (and no file) when the government keeps no such CSV.

    Called before budget.json is written so each figure's document index points into that file's `docs` list.
    """
    data = build(gov, docs)
    if data is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "staff_counts.json").write_text(
        json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Write a government's staff_counts.json from its mapping CSV.")
    ap.add_argument("--gov", required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    from build_dataset import Interner
    gov = govconfig.resolve_government(a.gov)
    docs = Interner()
    data = write(gov, a.out or gov.web_data, docs)
    if data is None:
        print(f"{gov.id}: no {govconfig.rel(gov.mapping / CSV)}; nothing written")
        return 0
    for name, m in data["measures"].items():
        years = m["years"]
        print(f"  {name:22s} {m['unit']:9s} {len(m['groups']):3d} groups, {len(years)} year(s) "
              f"({years[0]['year']}-{years[-1]['year']}): "
              + ", ".join(f"{y['year']} {y['total']:,}" for y in years))
    print(f"  {len(docs.items)} document(s) cited")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
