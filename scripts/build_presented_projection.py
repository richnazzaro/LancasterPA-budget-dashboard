#!/usr/bin/env python3
"""Build a government's own presented forecast as site JSON (web/<data_path>/presented_projection.json).

Reads the government's hand-kept `notes/presented_projection.csv` (schema
`schemas/csv/presented_projection.schema.json`) — the multi-year forecast it presented at a public meeting,
one row per year with the revenue and expenditure totals it printed and the net it showed — and writes the one
file the site reads:

    source_ref   the meeting moment the forecast was on screen (a ref_id in notes/meeting_refs.csv): the site
                 opens the video there. Every row names the same moment.
    years        one entry per year: `y`, `revenue`, `expenditures`, `net`, in whole dollars, in the order the
                 file lists them. `net` is the presentation's own figure, never recomputed here.

These are the government's figures as presented, not this site's model: nothing in this file feeds
`projection.json` (scripts/build_projections.py), and the two are never added or mixed. Every year the site shows
from here renders as the government's forecast, with the moment it was shown; a year the presentation did not print
is simply absent.

The government's `features.presented_projection` decides whether there is a file: `off` writes none, `auto` writes
one where the government keeps `notes/presented_projection.csv`, and `on` fails the build when that file is missing.
A file left from an earlier build is removed when there is nothing to write, so the site never shows a forecast the
files no longer hold.

scripts/check_dataset.py (check_presented_projection) re-checks the file's arithmetic, that the years are
consecutive, that the cited moment is a checked slide, and that this JSON is exactly what the CSV holds.

Usage:
    python scripts/build_presented_projection.py --gov <id> [--out <dir>]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import govconfig

FEATURE = "presented_projection"
OUT = "presented_projection.json"
CSV = "presented_projection.csv"


def read(path: Path) -> list[dict]:
    """A CSV's rows with every cell stripped; blank lines are not rows; [] when the file is not there."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [{k: (v or "").strip() for k, v in r.items()}
                for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def whole(value: str, where: str, column: str) -> int:
    """A CSV cell as a whole number, or a configuration error naming the row and the column."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise govconfig.ConfigError([f"{where}: {column} {value!r} is not a whole number"]) from None


def build(gov) -> dict | None:
    """The government's presented forecast as the site's JSON, or None when its feature is off or it keeps no file."""
    mode = (gov["features"] or {}).get(FEATURE) or "off"
    if mode == "off":
        return None
    source = gov.notes / CSV
    if not source.exists():
        if mode == "on":
            raise govconfig.ConfigError([f"features.{FEATURE} is on, but {govconfig.rel(source)} does not exist"])
        return None

    problems: list[str] = []
    years: list[dict] = []
    refs: set[str] = set()
    seen: set[int] = set()
    for line, r in enumerate(read(source), start=2):
        where = f"{govconfig.rel(source)} line {line}"
        year = whole(r.get("year", ""), where, "year")
        if year in seen:
            problems.append(f"{where}: {year} is listed twice")
        seen.add(year)
        ref = r.get("source_ref") or ""
        if ref:
            refs.add(ref)
        years.append({"y": year,
                      "revenue": whole(r.get("revenue", ""), where, "revenue"),
                      "expenditures": whole(r.get("expenditures", ""), where, "expenditures"),
                      "net": whole(r.get("net", ""), where, "net")})
    if not years:
        problems.append(f"{govconfig.rel(source)}: no rows (a forecast needs at least one year)")
    if len(refs) != 1:
        problems.append(f"{govconfig.rel(source)}: the rows cite {len(refs)} meeting moments "
                        f"({', '.join(sorted(refs)) or 'none'}); one forecast was shown at one moment")
    if problems:
        raise govconfig.ConfigError(problems)
    return {"source_ref": next(iter(refs)), "years": years}


def write(gov, out_dir: Path) -> dict | None:
    """Write web/<data_path>/presented_projection.json; None (and no file) when there is nothing to write."""
    data = build(gov)
    path = Path(out_dir) / OUT
    if data is None:
        if path.exists():
            path.unlink()       # a government that dropped its forecast loses the file, and the site its panel
        return None
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write a government's presented_projection.json from its forecast CSV.")
    ap.add_argument("--gov", required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    gov = govconfig.resolve_government(a.gov)
    data = write(gov, a.out or gov.web_data)
    if data is None:
        print(f"{gov.id}: no presented_projection.json (features.{FEATURE} is off, or there is no "
              f"{govconfig.rel(gov.notes / CSV)})")
        return 0
    years = data["years"]
    print(f"  {len(years)} year(s), {years[0]['y']}-{years[-1]['y']}, shown at {data['source_ref']}")
    for y in years:
        print(f"    {y['y']}  revenue {y['revenue']:>14,}  expenditures {y['expenditures']:>14,}  "
              f"net {y['net']:>14,}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
