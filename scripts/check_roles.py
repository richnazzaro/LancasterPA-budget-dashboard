#!/usr/bin/env python3
"""Check a government's staff roles: the counts add up, and nothing personal is in them.

Tests web/<data_path>/roles.json (from mapping/state_staff.yaml and the tables scripts/extract_pde_staff.py wrote) and
the tables themselves, `data/processed/<id>/roles/*.csv`:

  1. people, per year: the year's counted people equal the total the publisher's own summary report prints for it
     (`summary_people` in mapping/state_staff.yaml), and every table agrees with it — the printed roles add up to the
     year, the schools add up to the year, and each role's assignments add up to that role;
  2. salary, per year: the year's salary total is the sum of its roles' salary totals, in the JSON and in the table,
     and no role prints salary figures for a year in which none of its people has a salary (or the reverse);
  3. years: the JSON's years are the configured years, once each, oldest first, and every table row belongs to one;
  4. support personnel, per year: the support workbook's printed categories add up to its own Total row, that Total is
     full-time plus part-time, `support_staff.csv` and the JSON's `years[].support` carry the same counts and
     categories, and the Total is the one `mapping/state_staff.yaml` stores for the year. A year with no support counts
     prints "no support block for <year>" and does not fail: no file was read for it;
  5. privacy: no CSV column and no JSON key is named like a person's name, id, sex, race, age or address. A person is
     only ever a count here; the reader drops each person after counting them, so a column or key that could name one
     is a defect however it got there.

Returns the failure count; prints "no staff report" and returns 0 for a government that keeps none. Standard library
only.

Usage:
    python scripts/check_roles.py --all        every government in site.yaml (check_dataset.py calls it per government)
    python scripts/check_roles.py --gov <id>
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import govconfig

CONFIG = "state_staff.yaml"
SUB = "roles"
TABLES = ("roles", "role_schools", "role_assignments")
SUPPORT = "support_staff"        # the support personnel counts: rows per printed category plus a Total row
# A key or column named like one of these would be a person, not a count. Compared with a name reduced to its letters
# ("Public ID" -> "publicid"), so a spelling with spaces, dashes or underscores is caught too.
PERSONAL = ("name", "firstname", "lastname", "fullname", "middlename", "publicid", "personid", "employeeid",
            "gender", "sex", "race", "ethnicity", "age", "birthdate", "dateofbirth", "dob", "address", "street",
            "email", "phone", "ssn", "salary")   # `salary` as a column of its own would be one person's pay
# Keys that hold the publisher's naming of the report itself, not a person's: the report's `name` is its title.
NOT_PEOPLE = {"source"}


def norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower())


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def personal_keys(node, path: str = "") -> list[str]:
    """Every JSON key (or CSV column) under `node` that is named like a person's, with where it sits."""
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            here = f"{path}.{k}" if path else k
            if norm(k) in PERSONAL and not (path == "" and k in NOT_PEOPLE):
                out.append(f"{here} (key {k!r})")
            elif isinstance(v, (dict, list)):
                out += personal_keys(v, here)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += personal_keys(v, f"{path}[{i}]")
    return out


def check(gov) -> int:
    """Every rule in the module docstring. `gov` is a govconfig.Gov."""
    cfg_path = gov.mapping / CONFIG
    csv_dir = gov.processed / SUB
    json_path = gov.web_data / "roles.json"
    have_csv = (csv_dir / "roles.csv").exists()
    if not have_csv and not json_path.exists():
        print("Staff roles: none for this government (no mapping/state_staff.yaml, no roles tables)")
        return 0
    bad = 0
    print(f"Staff roles ({govconfig.rel(csv_dir)}, {govconfig.rel(json_path)}):")

    def fail(text: str) -> None:
        nonlocal bad
        bad += 1
        print(f"FAIL {text}")

    if not cfg_path.exists():
        fail(f"{govconfig.rel(cfg_path)}: the roles data exists but its config does not")
        return bad
    cfg = govconfig.read_yaml(cfg_path) or {}
    years = cfg.get("years") or []
    if not have_csv:
        fail(f"{govconfig.rel(csv_dir / 'roles.csv')}: the site's roles.json exists but the tables it is built from "
             f"do not")
        return bad
    tables = {name: read_csv(csv_dir / f"{name}.csv") for name in TABLES}
    if not tables["roles"]:
        fail(f"{govconfig.rel(csv_dir / 'roles.csv')}: no rows")
        return bad
    # The support personnel counts (the publisher's separate support workbook). Optional: a year the reader found no
    # file for has no rows here, and the checks below then say so without failing.
    support = read_csv(csv_dir / f"{SUPPORT}.csv") if (csv_dir / f"{SUPPORT}.csv").exists() else []

    data = None
    personal = 0
    for name, rows in {**tables, SUPPORT: support}.items():
        if not rows:
            continue
        for column in rows[0]:
            if norm(column) in PERSONAL:
                personal += 1
                fail(f"{govconfig.rel(csv_dir / (name + '.csv'))}: column {column!r} is named like a person's detail")
    if not json_path.exists():
        fail(f"{govconfig.rel(json_path)}: no roles.json (the feature would show nothing)")
    else:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        for where in personal_keys({k: v for k, v in data.items() if k not in NOT_PEOPLE})[:10]:
            personal += 1
            fail(f"{govconfig.rel(json_path)}: {where} is named like a person's detail")

    # 3. Years: the configured ones, once each, oldest first.
    want = [y["school_year"] for y in years]
    in_csv = sorted({r["school_year"] for r in tables["roles"]})
    stray = sorted(set(in_csv) - set(want))
    if stray:
        fail(f"{govconfig.rel(csv_dir / 'roles.csv')}: years {', '.join(stray)} are not in {govconfig.rel(cfg_path)}")
    missing = [sy for sy in want if sy not in in_csv]
    if missing:
        fail(f"{govconfig.rel(csv_dir / 'roles.csv')}: no rows for configured years {', '.join(missing)}")
    if data is not None:
        got = [y["school_year"] for y in data["years"]]
        if got != [sy for sy in want if sy in in_csv]:
            fail(f"{govconfig.rel(json_path)}: years {got} are not the configured years {want} in order")

    by_year = {y["school_year"]: y for y in (data or {}).get("years") or []}
    for sy in [s for s in want if s in in_csv]:
        role_rows = [r for r in tables["roles"] if r["school_year"] == sy]
        school_rows = [r for r in tables["role_schools"] if r["school_year"] == sy]
        people = sum(int(r["people"]) for r in role_rows)
        schools = sum(int(r["people"]) for r in school_rows)
        summary = next((y.get("summary_people") for y in years if y["school_year"] == sy), None)
        # 1. People, and every table agreeing with the year's own total.
        ok = people == summary
        if not ok:
            fail(f"{sy}: {people:,} people counted, the publisher's summary prints {summary:,}")
        if schools != people:
            fail(f"{sy}: schools hold {schools:,} people, the roles {people:,}")
            ok = False
        seen = by_year.get(sy)
        if data is not None and (seen is None or seen.get("people") != people
                                 or seen.get("salary_people") != sum(int(r["salary_people"]) for r in role_rows)):
            fail(f"{sy}: roles.json says {None if seen is None else seen.get('people')} people, the tables {people:,}")
            ok = False
        # 2. Salary: the year is the sum of its roles, and a role's salary people are the people it prints salaries for.
        salary_total = sum(int(r["salary_total"]) for r in role_rows)
        if seen is not None and seen.get("salary_total") != salary_total:
            fail(f"{sy}: roles.json salary total {seen.get('salary_total'):,} vs the tables {salary_total:,}")
            ok = False
        for r in role_rows:
            no_salary = int(r["salary_people"]) == 0
            printed = any((r[c] or "").strip() for c in ("salary_median", "salary_min", "salary_max"))
            if no_salary != (not printed):
                fail(f"{sy} {r['role']}: salary_people {r['salary_people']} with "
                     f"{'printed' if printed else 'no'} salary figures")
                ok = False
            if seen is not None:
                role = next((x for x in data["roles"] if x["category"] == r["category"] and x["role"] == r["role"]), None)
                y = ((role or {}).get("by_year") or {}).get(str(seen["year"]))
                if y is None or y.get("people") != int(r["people"]) or y.get("salary_total") != int(r["salary_total"]):
                    fail(f"{sy} {r['role']}: roles.json does not carry this row")
                    ok = False
        # The role's assignments add up to the role, per year.
        for r in role_rows:
            held = sum(int(a["people"]) for a in tables["role_assignments"]
                       if a["school_year"] == sy and a["role"] == r["role"])
            if held != int(r["people"]):
                fail(f"{sy} {r['role']}: assignments hold {held:,} people, the role {int(r['people']):,}")
                ok = False
        if seen is not None:
            print(f"{mark(ok)} {sy}: {people:5,d} people (summary {summary:,}), salary total {salary_total:>13,}, "
                  f"schools {schools:,}, assignments {sum(int(a['people']) for a in tables['role_assignments'] if a['school_year'] == sy):,}")
    # 4. Support personnel, per year: the file's categories add up to its Total, its Total is full-time plus part-time,
    # and roles.json carries exactly what the table does. A year with no support counts is not a failure — the reader
    # found no file for it, so the page shows none — it is said out loud and passed over.
    stray_support = sorted({r["school_year"] for r in support} - set(want))
    if stray_support:
        fail(f"{govconfig.rel(csv_dir / (SUPPORT + '.csv'))}: years {', '.join(stray_support)} are not in "
             f"{govconfig.rel(cfg_path)}")
    for sy in [s for s in want if s in in_csv]:
        rows_ = [r for r in support if r["school_year"] == sy]
        seen = by_year.get(sy)
        block = (seen or {}).get("support")
        year_cfg = next((y for y in years if y["school_year"] == sy), {})
        cfg_support = year_cfg.get("support") or {}
        if not rows_:
            if block:
                fail(f"{sy}: roles.json carries support counts, {govconfig.rel(csv_dir / (SUPPORT + '.csv'))} "
                     f"prints none for the year")
            else:
                print(f"no support block for {sy}")
            continue
        ok = True
        cats = [r for r in rows_ if r["category"] != "Total"]
        totals = [r for r in rows_ if r["category"] == "Total"]
        if len(totals) != 1:
            fail(f"{sy}: {len(totals)} support Total rows, the reader writes one per year")
            ok = False
        total = totals[0] if totals else None
        ft = sum(int(r["full_time"]) for r in cats)
        pt = sum(int(r["part_time"]) for r in cats)
        for r in rows_:
            if int(r["people"]) != int(r["full_time"]) + int(r["part_time"]):
                fail(f"{sy} {r['category']}: support people {r['people']} is not full-time {r['full_time']} plus "
                     f"part-time {r['part_time']}")
                ok = False
        if total is not None:
            if int(total["full_time"]) != ft or int(total["part_time"]) != pt:
                fail(f"{sy}: support categories add up to {ft:,} full-time and {pt:,} part-time, the Total row "
                     f"prints {total['full_time']} and {total['part_time']}")
                ok = False
            # The publisher's own Total, as the config stores it: the table and the config must agree on it, so a year
            # whose categories sum to something else is visible here and in the reader's warning, not silently kept.
            if cfg_support and (int(total["full_time"]), int(total["part_time"]), int(total["people"])) != (
                    int(cfg_support["full_time"]), int(cfg_support["part_time"]), int(cfg_support["people"])):
                fail(f"{sy}: the support Total row prints {total['full_time']}/{total['part_time']}/{total['people']} "
                     f"(full-time/part-time/people), the Total {govconfig.rel(cfg_path)} stores is "
                     f"{cfg_support['full_time']}/{cfg_support['part_time']}/{cfg_support['people']}")
                ok = False
            if block is None:
                fail(f"{sy}: the support table has counts but roles.json carries no support block")
                ok = False
            else:
                counts = (int(total["full_time"]), int(total["part_time"]), int(total["people"]))
                if (block.get("full_time"), block.get("part_time"), block.get("people")) != counts:
                    fail(f"{sy}: roles.json's support counts {block.get('full_time')}/{block.get('part_time')}/"
                         f"{block.get('people')} are not the table's {counts[0]}/{counts[1]}/{counts[2]}")
                    ok = False
                if (block.get("categories") or []) != [
                        {"category": r["category"], "full_time": int(r["full_time"]),
                         "part_time": int(r["part_time"]), "people": int(r["people"])} for r in cats]:
                    fail(f"{sy}: roles.json's support categories are not the table's")
                    ok = False
                if cfg_support and (block.get("url") != cfg_support.get("url")
                                    or block.get("file_created") != cfg_support.get("file_created")):
                    fail(f"{sy}: roles.json's support file is not the one {govconfig.rel(cfg_path)} names")
                    ok = False
        print(f"{mark(ok)} {sy}: support {ft + pt:5,d} people ({ft:,} full-time, {pt:,} part-time) in "
              f"{len(cats)} categories")
    # The school totals the page draws are the school rows of the table, so their salaries must add up too.
    for sy in [s for s in want if s in in_csv]:
        role_sal = sum(int(r["salary_total"]) for r in tables["roles"] if r["school_year"] == sy)
        school_sal = sum(int(r["salary_total"]) for r in tables["role_schools"] if r["school_year"] == sy)
        if role_sal != school_sal:
            fail(f"{sy}: schools pay {school_sal:,}, the roles {role_sal:,} (a person's row has one school and one role)")
    print(f"{mark(not bad)} {len(in_csv)} year(s), {len(tables['roles'])} role rows, {len(tables['role_schools'])} "
          f"school rows, {len(tables['role_assignments'])} assignment rows"
          + (f", {len(support)} support rows" if support else "")
          + ("" if personal else "; no personal column or key"))
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a government's staff roles: the counts add up, nothing personal.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="check every government in site.yaml")
    group.add_argument("--gov", help="government id")
    args = ap.parse_args(argv)
    if args.all:
        failed = []
        for gid in govconfig.published_governments():
            print(f"== {gid}")
            if check(govconfig.government(gid)):
                failed.append(gid)
        print(f"--all: {len(govconfig.published_governments()) - len(failed)} government(s) passed"
              + (f"; FAILED: {', '.join(failed)}" if failed else ""))
        return 1 if failed else 0
    return 1 if check(govconfig.resolve_government(args.gov)) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
