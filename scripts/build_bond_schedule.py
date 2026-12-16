#!/usr/bin/env python3
"""Build a government's audited bond schedule as site JSON (web/<data_path>/bond_schedule.json).

Reads the government's hand-kept `notes/bond_schedule.csv` (schema `schemas/csv/bond_schedule.schema.json`) — the
annual debt service requirements to maturity exactly as its audited report prints them, one row per printed year or
band of years and the report's own TOTAL row — and writes the one file the site reads:

    source_doc   the report, as a path inside the government's sources/ folder; every row names the same report.
    source_page  the page that prints the schedule; the site links every figure there.
    years        one entry per printed period except TOTAL: `period` (a year, or a band as `YYYY-YYYY`), `principal`,
                 `interest` and `total` in whole dollars, in the order the file lists them.
    total        the report's TOTAL row, the same three figures, plus `sinking` (the deposit into sinking funds the
                 report prints under the TOTAL line) where the CSV carries one. It is a separate figure, held to repay
                 bonds, never added to the principal or the interest.

Every figure is the CSV's; nothing is recomputed, so the page shows what the audit prints and
scripts/check_dataset.py (check_bond_schedule) can re-add the periods to the printed TOTAL. This is the debt the
audit reports as still owed at its balance-sheet date: it is not a government's own bond-by-bond schedule
(mapping/debt_schedule.csv, scripts/build_debt.py), it is never added to the audited balances, and its periods are
never budget years the site can pick.

The government's `features.bond_schedule` decides whether there is a file: `off` writes none, `auto` writes one where
the government keeps `notes/bond_schedule.csv`, and `on` fails the build when that file is missing. A file left from
an earlier build is removed when there is nothing to write.

Usage:
    python scripts/build_bond_schedule.py --gov <id> [--out <dir>]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import govconfig

FEATURE = "bond_schedule"
OUT = "bond_schedule.json"
CSV = "bond_schedule.csv"
TOTAL = "TOTAL"
COLUMNS = ("principal", "interest", "total")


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
    """The government's bond schedule as the site's JSON, or None when its feature is off or it keeps no file."""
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
    total: dict | None = None
    docs, pages = set(), set()
    for line, r in enumerate(read(source), start=2):
        where = f"{govconfig.rel(source)} line {line}"
        period = r.get("period") or ""
        if not period:
            problems.append(f"{where}: no period")
            continue
        docs.add(r.get("source_doc") or "")
        pages.add(r.get("source_page") or "")
        figures = {c: whole(r.get(c, ""), where, c) for c in COLUMNS}
        sinking = (r.get("sinking") or "").strip()
        if period == TOTAL:
            if total is not None:
                problems.append(f"{where}: a second TOTAL row (the report prints one)")
                continue
            if sinking:
                figures["sinking"] = whole(sinking, where, "sinking")
            total = figures
            continue
        if sinking:
            problems.append(f"{where}: {period} carries a sinking-fund deposit (the report prints it once, under the "
                            f"TOTAL row)")
        if total is not None:
            problems.append(f"{where}: {period} follows the TOTAL row; the TOTAL row is the last one")
        years.append({"period": period, **figures})
    if total is None:
        problems.append(f"{govconfig.rel(source)}: no TOTAL row (the report's own total is carried in `total`)")
    if not years:
        problems.append(f"{govconfig.rel(source)}: no period rows (the schedule needs at least one)")
    if len(docs) != 1 or not next(iter(docs), ""):
        problems.append(f"{govconfig.rel(source)}: the rows cite {len(docs)} documents "
                        f"({', '.join(sorted(docs)) or 'none'}); one report prints the schedule")
    if len(pages) != 1 or not next(iter(pages), ""):
        problems.append(f"{govconfig.rel(source)}: the rows cite {len(pages)} pages "
                        f"({', '.join(sorted(pages)) or 'none'}); the schedule prints on one page")
    if problems:
        raise govconfig.ConfigError(problems)
    return {"source_doc": next(iter(docs)), "source_page": int(next(iter(pages))), "years": years, "total": total}


def write(gov, out_dir: Path) -> dict | None:
    """Write web/<data_path>/bond_schedule.json; None (and no file) when there is nothing to write."""
    data = build(gov)
    path = Path(out_dir) / OUT
    if data is None:
        if path.exists():
            path.unlink()
        return None
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write a government's bond_schedule.json from its audited schedule CSV.")
    ap.add_argument("--gov", required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    gov = govconfig.resolve_government(a.gov)
    data = write(gov, a.out or gov.web_data)
    if data is None:
        print(f"{gov.id}: no bond_schedule.json (features.{FEATURE} is off, or there is no "
              f"{govconfig.rel(gov.notes / CSV)})")
        return 0
    print(f"  {len(data['years'])} period(s), {data['source_doc']} p.{data['source_page']}")
    for y in data["years"] + [{"period": TOTAL, **data["total"]}]:
        print(f"    {y['period']:>10s}  principal {y['principal']:>14,}  interest {y['interest']:>14,}  "
              f"total {y['total']:>14,}")
    if "sinking" in data["total"]:
        print(f"    {'sinking':>10s}  {data['total']['sinking']:>44,}  (deposits into sinking funds, "
              f"not in the debt service above)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
