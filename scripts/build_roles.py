#!/usr/bin/env python3
"""Build a government's staff roles as site JSON (web/<data_path>/roles.json).

Roles is a net-new transparency page: what kinds of job a government has, how many people hold each, how many are
full or part time, and what each kind pays — never who they are. This module reads the aggregate tables
`scripts/extract_pde_staff.py` wrote from the publisher's staff report (`data/processed/<id>/roles/roles.csv`,
`role_schools.csv`, `role_assignments.csv`) and the government's own `mapping/state_staff.yaml` (which district, which
years, where the publisher's files are), and writes one JSON:

    source       the report's name, publisher and hub page, as the config gives them
    years        one entry per school year: the year (stored as the calendar year it ends in), the publisher's labels
                 and file addresses, its summary total, and the people and salary figures counted here; and, where the
                 reader found that year's support personnel workbook, a `support` block — that file's address and
                 date, its full-time, part-time and total counts, and its printed categories with their own counts
    roles        one entry per printed category and position, with by_year {<year>: {people, full_time, part_time,
                 salary_people, salary_total, median, min, max}}; a year whose salaries are all excluded prints nulls
    schools      one entry per school, by_year {<year>: {people, salary_total, roles: {position: people}}}
    assignments  {position: [{assignment, by_year: {<year>: {people, median}}}]}

Nothing here carries a name, a person id or a per-person row: the reader counts people and drops them, so the JSON
cannot identify anyone. A government that keeps no such tables writes nothing and its pages render exactly as before.

Called by build_dataset.py (City), build_county.py (County) and build_school.py (School District); `build()` is the
same JSON without writing, which `scripts/check_roles.py` re-derives from the CSVs.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import govconfig

CONFIG = "state_staff.yaml"     # the government's own file: governments/<id>/mapping/state_staff.yaml
SUB = "roles"                   # the folder under the processed dir the reader writes
TABLES = ("roles", "role_schools", "role_assignments")
SUPPORT = "support_staff"       # the support personnel counts (counts only; a year with no file has no rows)


def rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(text) -> int | None:
    """A CSV cell as a number, or None where the table prints none (a year with no salary figure)."""
    text = (text or "").strip()
    return int(text) if text else None


def end_year(school_year: str) -> int:
    """The calendar year a school year ends in, read from the publisher's own label: `2025-26` -> 2026.

    A school year is stored the way every other year on the site is (the year it ends in); the label's second part
    is that year's last two digits.
    """
    start, end = int(school_year[:4]), int(school_year[5:7])
    year = start - start % 100 + end
    return year + 100 if year < start else year


def config(gov) -> dict:
    path = gov.mapping / CONFIG
    cfg = govconfig.read_yaml(path) if path.exists() else None
    if not cfg:
        raise govconfig.ConfigError([f"{govconfig.rel(path)}: the roles tables exist but this file does not, so the "
                                    f"years and the report they come from cannot be described"])
    return cfg


def support_block(rows_: list[dict], year: dict, cfg_rel: str) -> dict:
    """One school year's support block: the publisher's file facts from the config and the counts read from the file.

    `rows_` are that year's `support_staff.csv` rows — its printed categories and the Total row the reader wrote —
    so the figures are the ones the publisher's support workbook carries for the district, never a second copy in the
    config: the config's `support` block only says where the file is and when it was made.
    """
    total = next((r for r in rows_ if r["category"] == "Total"), None)
    if total is None:
        raise govconfig.ConfigError([f"support_staff.csv: no Total row for {year['school_year']} (the reader writes "
                                     f"one per year it reads)"])
    cfg = year.get("support") or {}
    if not cfg.get("url") or not cfg.get("file_created"):
        raise govconfig.ConfigError([f"{cfg_rel}: the support counts for {year['school_year']} are read but the year "
                                     f"carries no `support` block naming that file's url and file_created"])
    return {"url": cfg["url"], "file_created": cfg["file_created"],
            "full_time": int(total["full_time"]), "part_time": int(total["part_time"]),
            "people": int(total["people"]),
            "categories": [{"category": r["category"], "full_time": int(r["full_time"]),
                            "part_time": int(r["part_time"]), "people": int(r["people"])}
                           for r in rows_ if r["category"] != "Total"]}


def build(processed: Path, gov) -> dict | None:
    """The government's roles JSON, or None when it keeps no roles tables."""
    tables = {name: rows(processed / SUB / f"{name}.csv") for name in TABLES}
    if not tables["roles"]:
        return None
    support = rows(processed / SUB / f"{SUPPORT}.csv")
    cfg = config(gov)
    years = cfg.get("years") or []
    known = {y["school_year"]: y for y in years}
    stray = sorted({r["school_year"] for r in tables["roles"]} - set(known))
    if stray:
        raise govconfig.ConfigError([f"{govconfig.rel(processed / SUB / 'roles.csv')}: rows for {', '.join(stray)}, "
                                     f"which {govconfig.rel(gov.mapping / CONFIG)} does not list"])
    out = {
        "source": {"name": cfg["source"]["name"], "publisher": cfg["source"]["publisher"], "hub": cfg["source"]["hub"]},
        "years": [],
        "roles": [],
        "schools": [],
        "assignments": {},
    }
    for year in years:
        sy = year["school_year"]
        mine = [r for r in tables["roles"] if r["school_year"] == sy]
        if not mine:
            continue                     # a configured year the tables do not print: not shown
        entry = {"year": end_year(sy), "school_year": sy, "snapshot": year["snapshot"],
                 "file_created": year["file_created"], "url": year["url"], "summary_url": year["summary_url"],
                 "summary_people": int(year["summary_people"]),
                 "people": sum(int(r["people"]) for r in mine),
                 "salary_people": sum(int(r["salary_people"]) for r in mine),
                 "salary_total": sum(int(r["salary_total"]) for r in mine)}
        # The support personnel counts, for the years the reader found a file for. A year without one has no block:
        # the page shows no support figures rather than a zero it cannot support.
        sup = [r for r in support if r["school_year"] == sy]
        if sup:
            entry["support"] = support_block(sup, year, govconfig.rel(gov.mapping / CONFIG))
        out["years"].append(entry)
    index = {}
    for r in tables["roles"]:
        key = (r["category"], r["role"])
        if key not in index:
            index[key] = {"category": r["category"], "role": r["role"], "by_year": {}}
            out["roles"].append(index[key])
        index[key]["by_year"][str(end_year(r["school_year"]))] = {
            "people": int(r["people"]), "full_time": int(r["full_time"]), "part_time": int(r["part_time"]),
            "salary_people": int(r["salary_people"]), "salary_total": int(r["salary_total"]),
            "median": num(r["salary_median"]), "min": num(r["salary_min"]), "max": num(r["salary_max"])}
    schools = {}
    for r in tables["role_schools"]:
        s = schools.setdefault(r["school"], {"school": r["school"], "by_year": {}})
        y = s["by_year"].setdefault(str(end_year(r["school_year"])),
                                    {"people": 0, "salary_total": 0, "roles": {}})
        y["people"] += int(r["people"])
        y["salary_total"] += int(r["salary_total"])
        y["roles"][r["role"]] = int(r["people"])
    out["schools"] = sorted(schools.values(), key=lambda s: s["school"])
    for r in tables["role_assignments"]:
        lst = out["assignments"].setdefault(r["role"], [])
        a = next((x for x in lst if x["assignment"] == r["assignment"]), None)
        if a is None:
            a = {"assignment": r["assignment"], "by_year": {}}
            lst.append(a)
        a["by_year"][str(end_year(r["school_year"]))] = {"people": int(r["people"]),
                                                         "median": num(r["salary_median"])}
    return out


def write(processed: Path, gov, out_dir: Path) -> dict | None:
    """Write web/<data_path>/roles.json; None (and no file) when the government has no roles tables."""
    data = build(processed, gov)
    if data is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "roles.json").write_text(
        json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Write a government's roles.json from its processed role tables.")
    ap.add_argument("--gov", required=True)
    ap.add_argument("--processed", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    gov = govconfig.resolve_government(a.gov)
    data = write(a.processed or gov.processed, gov, a.out or gov.web_data)
    if data is None:
        print(f"{gov.id}: no roles tables under {govconfig.rel((a.processed or gov.processed) / SUB)}; nothing written")
        return 0
    for y in data["years"]:
        support = y.get("support")
        print(f"  {y['school_year']}: {y['people']:5d} people, salary total {y['salary_total']:>14,}"
              + (f", support {support['people']:,} people ({support['full_time']:,} full-time, "
                 f"{support['part_time']:,} part-time)" if support else ", no support counts"))
    print(f"  {len(data['roles'])} roles, {len(data['schools'])} schools, "
          f"{sum(len(v) for v in data['assignments'].values())} assignments, "
          f"{sum(1 for y in data['years'] if 'support' in y)} support year(s)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
