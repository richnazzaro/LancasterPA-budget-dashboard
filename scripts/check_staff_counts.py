#!/usr/bin/env python3
"""Check a government's staff counts: the groups add up, and every figure has a real source page.

Tests web/<data_path>/staff_counts.json (from mapping/staff_counts.csv, built by scripts/build_staff_counts.py) and the
hand-kept table behind it:

  1. totals, per measure and year: the group values sum to the total the document prints. Checked twice, so the JSON and
     the CSV cannot drift apart: the CSV's own group rows must add up to its total row, and the JSON must carry exactly
     those figures;
  2. sources, per row: an as_of date, a document index that points at a real document (never -1, and inside the
     builder's own document list in budget.json) and a page that is a page of that document — a figure whose source
     cannot be opened is a figure the site cannot link;
  3. totals and groups, per measure and year: exactly one total row, the total's group is not also a group row, and no
     group is listed twice;
  4. unit: every row of a measure counts one thing (people, or positions), and the JSON agrees with the table;
  5. privacy: no CSV column and no JSON key is named like a person (name, first or last name, SSN, employee or person
     id). The table counts people; a column that could name one is a defect however it got there.

Returns the failure count; prints "no staff counts" and returns 0 for a government that keeps no table. Needs
pypdfium2 (the build's own dependency) for the page check.

Usage:
    python scripts/check_staff_counts.py --all        every government in site.yaml (check_dataset.py calls it)
    python scripts/check_staff_counts.py --gov <id>
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
import sys
from pathlib import Path

import govconfig

CSV = "staff_counts.csv"
UNITS = ("people", "positions")
# A column or key named like one of these would be a person, not a count. Compared with a name reduced to its letters
# ("Employee ID" -> "employeeid"), so a spelling with spaces, dashes or underscores is caught too.
PERSONAL = ("name", "firstname", "lastname", "fullname", "middlename", "publicid", "personid", "employeeid",
            "gender", "sex", "race", "ethnicity", "age", "birthdate", "dateofbirth", "dob", "address", "street",
            "email", "phone", "ssn", "salary")
COLUMNS = ("measure", "year", "as_of", "group", "value", "is_total", "source_doc", "source_page", "unit")

_pages: dict = {}


def norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower())


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def page_count(gov, doc: str) -> int:
    """How many pages a document in the repository has (pypdfium2, counted once per document)."""
    if doc not in _pages:
        import pypdfium2 as pdfium   # deferred: only a cited document needs it
        with pdfium.PdfDocument(str(gov.source_path(doc))) as pdf:
            _pages[doc] = len(pdf)
    return _pages[doc]


def personal_keys(node, path: str = "") -> list[str]:
    """Every JSON key under `node` that is named like a person's, with where it sits."""
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            here = f"{path}.{k}" if path else k
            if norm(k) in PERSONAL:
                out.append(f"{here} (key {k!r})")
            elif isinstance(v, (dict, list)):
                out += personal_keys(v, here)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += personal_keys(v, f"{path}[{i}]")
    return out


def check(gov) -> int:
    """Every rule in the module docstring. `gov` is a govconfig.Gov."""
    csv_path = gov.mapping / CSV
    json_path = gov.web_data / "staff_counts.json"
    if not csv_path.exists() and not json_path.exists():
        print("Staff counts: none for this government (no mapping/staff_counts.csv)")
        return 0
    bad = 0
    print(f"Staff counts ({govconfig.rel(csv_path)}, {govconfig.rel(json_path)}):")

    def fail(text: str) -> None:
        nonlocal bad
        bad += 1
        print(f"FAIL {text}")

    if not csv_path.exists():
        fail(f"{govconfig.rel(json_path)}: the site's staff counts exist but the table they are built from does not")
        return bad
    with csv_path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        header, table = list(reader.fieldnames or []), [{k: (v or "").strip() for k, v in r.items()} for r in reader]
    # 5. Privacy: a column named like a person's detail.
    for column in header:
        if norm(column) in PERSONAL:
            fail(f"{govconfig.rel(csv_path)}: column {column!r} is named like a person's detail")
    missing = [c for c in COLUMNS if c not in header]
    if missing:
        fail(f"{govconfig.rel(csv_path)}: missing column(s) {', '.join(repr(c) for c in missing)}")
        return bad
    if not table:
        fail(f"{govconfig.rel(csv_path)}: no rows")
        return bad
    if not json_path.exists():
        fail(f"{govconfig.rel(json_path)}: no staff_counts.json (the section would show nothing)")
        return bad
    data = json.loads(json_path.read_text(encoding="utf-8"))
    for where in personal_keys(data)[:10]:
        fail(f"{govconfig.rel(json_path)}: {where} is named like a person's detail")

    budget_path = gov.web_data / "budget.json"
    if not budget_path.exists():
        fail(f"{govconfig.rel(budget_path)}: no budget.json, so the figures' document indexes cannot be resolved")
        return bad
    docs = json.loads(budget_path.read_text(encoding="utf-8")).get("docs") or []

    def source(d, page, where: str) -> None:
        """2. A document index that resolves, and a page of that document."""
        if not isinstance(d, int) or isinstance(d, bool) or not 0 <= d < len(docs):
            fail(f"{where}: document index {d!r} is not one of budget.json's {len(docs)} documents")
            return
        name = docs[d]
        path = gov.source_path(name)
        if not path.exists():
            fail(f"{where}: document {name!r} (index {d}) is not in {govconfig.rel(gov.sources)}")
            return
        if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= page_count(gov, name):
            fail(f"{where}: page {page!r} is not a page of {name} ({page_count(gov, name)} pages)")

    # 1/3/4, measure by measure, year by year, from the table.
    units: dict[str, set] = {}
    years_of: dict[str, dict[int, dict]] = {}
    for n, r in enumerate(table, start=2):
        where = f"{govconfig.rel(csv_path)} line {n} ({r['measure']} {r['year']} {r['group']})"
        units.setdefault(r["measure"], set()).add(r["unit"])
        try:
            datetime.date.fromisoformat(r["as_of"])
        except ValueError:
            fail(f"{where}: as_of {r['as_of']!r} is not a date (YYYY-MM-DD)")
        if r["is_total"] not in ("true", "false"):
            fail(f"{where}: is_total {r['is_total']!r} is not true or false")
            continue
        try:
            year, value, page = int(r["year"]), int(r["value"]), int(r["source_page"])
        except ValueError:
            fail(f"{where}: year, value and source_page must be whole numbers")
            continue
        y = years_of.setdefault(r["measure"], {}).setdefault(year, {"total": None, "groups": {}, "total_where": None})
        if r["is_total"] == "true":
            if y["total"] is not None:
                fail(f"{where}: a second total row for {r['measure']} {year}")
            if r["group"] in y["groups"]:
                fail(f"{where}: the total row's group is also a group row of the year")
            y["total"], y["total_where"] = value, where
        else:
            if r["group"] in y["groups"]:
                fail(f"{where}: the group is listed twice for the year")
            y["groups"][r["group"]] = (value, page)
    for measure in sorted(units):
        if len(units[measure]) != 1:
            fail(f"{govconfig.rel(csv_path)}: {measure} carries units {', '.join(sorted(units[measure]))}; a measure "
                 f"counts one thing")
    measures = data.get("measures") or {}
    stray = sorted(set(years_of) - set(measures))
    if stray:
        fail(f"{govconfig.rel(json_path)}: no measure {', '.join(stray)} (the table has rows for it)")
    for measure in sorted(measures):
        m = measures[measure]
        failed_before = bad
        unit = next(iter(units[measure])) if len(units.get(measure) or ()) == 1 else None
        if not (m.get("unit") == unit and m.get("unit") in UNITS):
            fail(f"{govconfig.rel(json_path)}: {measure} unit {m.get('unit')!r}, the table {unit!r}")
        got_years = [y.get("year") for y in m.get("years") or []]
        if got_years != sorted(got_years) or len(set(got_years)) != len(got_years):
            fail(f"{govconfig.rel(json_path)}: {measure} years {got_years} are not one entry each, oldest first")
        grown: list[str] = []
        for y in m.get("years") or []:
            year = y.get("year")
            row = (years_of.get(measure) or {}).get(year)
            where = f"{measure} {year}"
            if row is None:
                fail(f"{govconfig.rel(json_path)}: {where}: no rows in the table for that year")
                continue
            if not row["groups"] and not y.get("values"):
                print(f"     {where}: total only ({y.get('total'):,}), as the document prints it")
            if y.get("values") and row["groups"]:
                if y.get("total") != row["total"]:
                    fail(f"{where}: staff_counts.json total {y.get('total')!r}, the table {row['total']!r}")
                groups = y["values"]
                if set(groups) != set(row["groups"]):
                    fail(f"{where}: staff_counts.json carries {len(groups)} groups, the table {len(row['groups'])} "
                         f"(missing: {', '.join(sorted(set(row['groups']) - set(groups))) or 'none'}; "
                         f"extra: {', '.join(sorted(set(groups) - set(row['groups']))) or 'none'})")
                for g, v in groups.items():
                    if g in row["groups"] and v.get("value") != row["groups"][g][0]:
                        fail(f"{where} {g}: staff_counts.json {v.get('value')!r}, the table {row['groups'][g][0]!r}")
                    source(v.get("doc"), v.get("page"), f"{where} {g}")
            elif row["groups"]:
                fail(f"{where}: staff_counts.json has no values, the table prints {len(row['groups'])} groups")
            if row["total"] is None:
                fail(f"{where}: no total row in the table for that year")
                continue
            total = row["total"]
            # 2. The total's own source.
            source(y.get("total_doc"), y.get("total_page"), f"{where} total")
            # 1. The groups add up to the printed total — the table's sum and the JSON's sum, each against it.
            for source_of, sums in (("the table", {g: v[0] for g, v in row["groups"].items()}),
                                    ("staff_counts.json", {g: v.get("value") for g, v in (y.get("values") or {}).items()})):
                if not sums:
                    continue
                added = sum(v for v in sums.values() if isinstance(v, int))
                ok = added == total
                if not ok:
                    fail(f"{where}: {source_of}'s {len(sums)} groups add up to {added:,}, the printed total {total:,} "
                         f"(off by {added - total:+,})")
            for g in row["groups"]:
                if g not in grown:
                    grown.append(g)
        if [g for g in m.get("groups") or []] != grown:
            fail(f"{govconfig.rel(json_path)}: {measure} groups are not the table's printed order "
                 f"({len(m.get('groups') or [])} listed, {len(grown)} printed)")
        firsts = [(y.get("year"), y.get("as_of")) for y in m.get("years") or []]
        for year, as_of in firsts:
            dates = {r["as_of"] for r in table if r["measure"] == measure and r["year"] == str(year)}
            if len(dates) > 1:
                fail(f"{measure} {year}: the table carries {len(dates)} dates ({', '.join(sorted(dates))})")
            elif dates:
                printed = next(iter(dates))
                if printed != as_of:
                    fail(f"{measure} {year}: staff_counts.json as_of {as_of!r}, the table {printed!r}")
        print(f"{mark(bad == failed_before)} {measure:22s} {m.get('unit'):9s} {len(grown):3d} groups, "
              f"{len(firsts)} year(s): " + ", ".join(f"{y.get('year')} {y.get('total'):,}" for y in m.get("years") or []))
    print(f"     {sum(len(y['groups']) for ys in years_of.values() for y in ys.values())} group rows, "
          f"{sum(len(ys) for ys in years_of.values())} measure-years, {len(docs)} documents in budget.json")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a government's staff counts: the groups add up, sources resolve.")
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
