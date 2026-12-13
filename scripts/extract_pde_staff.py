#!/usr/bin/env python3
"""Read a government's state staff workbooks into aggregate role tables (no names, no person ids).

The publisher's report lists one row per person per assignment, with an AUN column that names the district. This
reader keeps the rows of the government's own AUN (mapping/state_staff.yaml `aun`), counts each person once — the row
marked Primary Assignment = Yes, else the first row seen for that person — and writes counts only. A person id is read
into memory to count a person once and is never written: nothing here, in the CSVs it writes, or in the site's JSON
carries a name, a person id, an assignment row, or any other personal detail.

Writes to the government's processed folder (data/processed/<id>/roles/, committed):
    roles.csv              one row per school year x printed category x printed position: people, full/part-time
                           counts, and salary people, total, median, min and max over the people whose salary is a
                           number (a row the report marks as salary-excluded is still a person, and is left out of the
                           salary figures)
    role_schools.csv       one row per school year x school x position: people and salary total
    role_assignments.csv   one row per school year x position x assignment: people and salary median
    support_staff.csv      one row per school year x printed support category (plus the year's Total row): full-time,
                           part-time and total people, from the publisher's separate support personnel report. Written
                           only for the years whose config names a support workbook (`years[].support.url`) and whose
                           file was found; the file is counts per district only and names no one.

Each year is one workbook, named `<school_year>.xlsx` in the --src folder (or by the file name its config `url` ends
with), so the publisher's files are read from wherever they were downloaded and are never committed here. A year's
support workbook is looked for the same way — in --src, in a `support` or `sup` folder under it, then in one beside it
— and a year whose file is not there is skipped with a note (its support counts are simply not shown).

Usage:
    python scripts/extract_pde_staff.py --gov <id> --src <dir with the workbooks>
Standard library only (the workbook is unzipped and its sheet read as XML): no openpyxl or pandas needed.
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse
from xml.etree import ElementTree as ET

import govconfig

CONFIG = "state_staff.yaml"          # the government's own file: governments/<id>/mapping/state_staff.yaml
SUB = "roles"                        # the folder under the processed dir these tables live in
M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
P = "{http://schemas.openxmlformats.org/package/2006/relationships}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

# The report's own column names (this publisher's printed headers), normalised (lower case, letters only) with the
# spellings its files use: a year may print "Position Description" or "Position Desc", "Category Description" or
# "Category Description 2017". Nothing here is a fact about a government: the file says which columns it has.
COLUMNS = {
    "aun": ("aun",),
    "person": ("publicid",),
    "salary": ("annualsalary",),
    "ftpt": ("ftpt",),
    "school": ("school",),
    "primary": ("primaryassignment",),
    "position": ("positiondescription", "positiondesc"),
    "category": ("categorydescription", "categorydesc", "categorydescription2017"),
    "assignment": ("assignmentdescription", "assignmentdesc"),
}
ROLES_COLUMNS = ["school_year", "category", "role", "people", "full_time", "part_time", "salary_people", "salary_total",
                 "salary_median", "salary_min", "salary_max"]
SCHOOLS_COLUMNS = ["school_year", "school", "role", "people", "salary_total"]
ASSIGNMENTS_COLUMNS = ["school_year", "role", "assignment", "people", "salary_median"]
SUPPORT_COLUMNS = ["school_year", "category", "full_time", "part_time", "people"]
SUPPORT_TABLE = "support_staff.csv"
# Where a year's support workbook may sit: --src itself, or a folder under it or beside it named for those files.
SUPPORT_DIRS = ("support", "sup")


def norm(header: str) -> str:
    """A printed column name reduced to its letters: `FT/PT` -> `ftpt`, `Public ID` -> `publicid`."""
    return re.sub(r"[^a-z]", "", (header or "").lower())


class StaffError(Exception):
    """The workbook cannot be read as this report (a column and its spellings are not in the file)."""


# ----------------------------------------------------------------------------------------------------------------
# Reading one workbook (standard library only: the xlsx is a zip of XML)
# ----------------------------------------------------------------------------------------------------------------

def shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    root = ET.fromstring(z.read("xl/sharedStrings.xml"))
    return ["".join(t.text or "" for t in si.iter(M + "t")) for si in root.findall(M + "si")]


def first_sheet(z: zipfile.ZipFile) -> str:
    """The path of the workbook's first sheet (the report prints its rows there)."""
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    targets = {r.get("Id"): r.get("Target", "") for r in rels.findall(P + "Relationship")}
    sh = wb.find(M + "sheets").findall(M + "sheet")[0]
    t = targets[sh.get(R + "id")].lstrip("/")
    return t if t.startswith("xl/") else "xl/" + t


def col_index(ref: str) -> int:
    """The 0-based column a cell reference names (`C7` -> 2)."""
    n = 0
    for ch in ref:
        if not ch.isalpha():
            break
        n = n * 26 + (ord(ch.upper()) - 64)
    return n - 1


def rows(path: Path):
    """Every row of the first sheet, each a list of cell values placed by the cell's own column reference.

    Placing by reference matters: some years leave blank cells out of the XML entirely, so a row's cells cannot be
    counted along.
    """
    with zipfile.ZipFile(path) as z:
        ss = shared_strings(z)
        with z.open(first_sheet(z)) as fh:
            for _, el in ET.iterparse(fh, events=("end",)):
                if el.tag != M + "row":
                    continue
                vals: list[str] = []
                for c in el.findall(M + "c"):
                    t = c.get("t")
                    v = c.find(M + "v")
                    if t == "inlineStr":
                        val = "".join(x.text or "" for x in c.iter(M + "t"))
                    elif v is None:
                        val = ""
                    elif t == "s":
                        val = ss[int(v.text)]
                    else:
                        val = v.text or ""
                    ref = c.get("r")
                    i = col_index(ref) if ref else len(vals)
                    while len(vals) < i:
                        vals.append("")
                    vals.append(val)
                el.clear()
                yield vals


def index_of(header: list[str]) -> dict[str, int]:
    """{logical column: its position in this year's header}, from the names that header prints."""
    found = {norm(h): i for i, h in enumerate(header)}
    out = {}
    for key, names in COLUMNS.items():
        for name in names:
            if name in found:
                out[key] = found[name]
                break
    missing = [key for key in COLUMNS if key not in out]
    if missing:
        printed = ", ".join(sorted({h for h in header if h}))
        raise StaffError(f"no column for {', '.join(missing)}; the file's columns are: {printed}")
    return out


def ftpt(value: str) -> str:
    """`full_time` / `part_time` from the report's own full/part wording, or empty when it says neither."""
    v = (value or "").strip().lower()
    return "full_time" if v.startswith("full") else "part_time" if v.startswith("part") else ""


def people_of(path: Path, aun: str) -> dict[str, dict]:
    """One record per person of this district: their primary-assignment row, else the first row seen.

    The key is the report's person id, used in memory only to count each person once; it is not returned to any
    caller that writes, and no id, name or other personal field is kept in the record.
    """
    it = rows(path)
    idx = index_of(next(it))

    def get(row: list[str], key: str) -> str:
        i = idx[key]
        return row[i].strip() if 0 <= i < len(row) else ""

    people: dict[str, dict] = {}
    for row in it:
        if get(row, "aun") != aun:
            continue
        pid = get(row, "person")
        primary = get(row, "primary").lower() in ("yes", "y", "true", "1")
        if pid in people and (not primary or people[pid]["primary"]):
            continue                     # already counted, and this row is not this person's primary assignment
        try:
            salary = float(get(row, "salary"))
        except ValueError:
            salary = None                # e.g. a salary the report excludes: a person, not a salary figure
        people[pid] = {"primary": primary, "salary": salary, "ft": ftpt(get(row, "ftpt")),
                       "school": get(row, "school"), "position": get(row, "position"),
                       "category": get(row, "category"), "assignment": get(row, "assignment")}
    return people


# ----------------------------------------------------------------------------------------------------------------
# Aggregating one year
# ----------------------------------------------------------------------------------------------------------------

def group(people: dict[str, dict], *keys: str) -> list[tuple[tuple, list[dict]]]:
    """The people grouped by the named fields, in the file's own order (category, then position, ...)."""
    groups: dict[tuple, list[dict]] = {}
    for p in people.values():
        groups.setdefault(tuple(p[k] for k in keys), []).append(p)
    return sorted(groups.items())


def salaries(ps: list[dict]) -> list[float]:
    return [p["salary"] for p in ps if p["salary"] is not None]


def year_tables(sy: str, people: dict[str, dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """(role rows, school rows, assignment rows) for one school year."""
    roles = []
    for (category, position), ps in group(people, "category", "position"):
        sal = salaries(ps)
        roles.append({"school_year": sy, "category": category, "role": position, "people": len(ps),
                      "full_time": sum(p["ft"] == "full_time" for p in ps),
                      "part_time": sum(p["ft"] == "part_time" for p in ps),
                      "salary_people": len(sal), "salary_total": round(sum(sal)),
                      "salary_median": round(statistics.median(sal)) if sal else "",
                      "salary_min": round(min(sal)) if sal else "", "salary_max": round(max(sal)) if sal else ""})
    schools = []
    for (school, position), ps in group(people, "school", "position"):
        sal = salaries(ps)
        schools.append({"school_year": sy, "school": school, "role": position, "people": len(ps),
                        "salary_total": round(sum(sal))})
    assignments = []
    for (position, assignment), ps in group(people, "position", "assignment"):
        sal = salaries(ps)
        assignments.append({"school_year": sy, "role": position, "assignment": assignment, "people": len(ps),
                            "salary_median": round(statistics.median(sal)) if sal else ""})
    return roles, schools, assignments


def workbook_for(src: Path, year: dict) -> Path:
    """The workbook of one configured year: `<school_year>.xlsx` in --src, else the file name its `url` ends with."""
    names = [f"{year['school_year']}.xlsx", unquote(Path(urlparse(year["url"]).path).name)]
    for name in names:
        if (src / name).exists():
            return src / name
    raise StaffError(f"no workbook for {year['school_year']} in {src} (looked for {' and '.join(names)})")


# ----------------------------------------------------------------------------------------------------------------
# The support personnel report (counts per district: the file prints no one)
# ----------------------------------------------------------------------------------------------------------------

def support_workbook(src: Path, year: dict, individual: Path | None = None) -> Path | None:
    """One year's support workbook, or None when the year names none or the file is not where the rest of them are.

    The support report is published as its own file, so it is looked for beside the individual staff workbooks: in
    --src, in a `support` (or `sup`) folder under it, then in one beside it. Either the name the year's config
    `support.url` ends with, or `<school_year>.xlsx`, as the publisher's downloads name it — but never the year's
    individual staff report itself, which carries the same `<school_year>.xlsx` name and is a different report.
    """
    url = (year.get("support") or {}).get("url") or ""
    if not url:
        return None
    names = [unquote(Path(urlparse(url).path).name), f"{year['school_year']}.xlsx"]
    folders = [src, *(src / d for d in SUPPORT_DIRS), *(src.parent / d for d in SUPPORT_DIRS)]
    for folder in folders:
        for name in names:
            found = folder / name
            if found.is_file() and (individual is None or found.resolve() != individual.resolve()):
                return found
    return None


def whole(value: str) -> int:
    """A printed count as an int: a cell the report leaves out is a zero, and anything else is not a count."""
    text = (value or "").strip().replace(",", "")
    if not text:
        return 0
    try:
        return int(float(text))
    except ValueError:
        raise StaffError(f"{value!r} is printed where a count belongs") from None


def pair_side(cell: str) -> str:
    """`ft` / `pt` from a header cell's own wording (`FT`, `PT`, `Full Time`, `Part Time`), or empty."""
    n = norm(cell)
    return "ft" if n in ("ft", "full", "fulltime") else "pt" if n in ("pt", "part", "parttime") else ""


def support_header(header: list[str], subheader: list[str]) -> tuple[list[tuple[str, int, int]], int]:
    """(the year's categories as (name, FT column, PT column), the column the report's own Total prints in).

    The header block is two rows: the printed category names (one cell over its FT/PT pair), then `FT` / `PT`. The pairs
    are placed from those two rows rather than from a fixed offset, and the header's own `Total` is used to check the
    width: a file whose last category's PT column is not the one before `Total` is not laid out as this report is. The
    `Total` column carries an FT/PT pair of its own, which is the year's total and not a category.
    """
    names = [norm(h) for h in header]
    total = names.index("total") if "total" in names else -1
    pairs: list[tuple[str, int, int]] = []
    for i, cell in enumerate(subheader):
        if pair_side(cell) != "ft" or 0 <= total <= i:
            continue                     # the Total's own FT/PT pair, not one of the categories
        if i + 1 >= len(subheader) or pair_side(subheader[i + 1]) != "pt":
            raise StaffError(f"the header block prints FT in column {i + 1} with no PT under it")
        name = next((header[j] for j in range(i, -1, -1) if (header[j] or "").strip()), "")
        pairs.append((name.strip(), i, i + 1))
    if not pairs:
        raise StaffError("the header block prints no FT/PT pairs: the file does not look like the support report")
    if total != pairs[-1][2] + 1:
        raise StaffError(f"the header prints Total in column {total + 1} and the last category's PT in column "
                         f"{pairs[-1][2] + 1}: the printed column count does not add up")
    return pairs, total


def support_of(path: Path, aun: str) -> tuple[list[dict], tuple[int, int]]:
    """(one year's support counts by printed category, the workbook's own Total as (full-time, part-time)).

    The district's row is found by its AUN, and the counts are read from the columns the header block names. The
    report prints no name, person id or row of any kind: what comes back is counts, and the file's own Total so the
    caller can print it beside the categories' sum rather than choose between them.
    """
    it = rows(path)
    header = None
    subheader: list[str] = []
    for row in it:
        printed = {norm(c) for c in row}
        if {"schoolyear", "aun", "total"} <= printed:
            header, subheader = row, next(it, [])
            break
    if header is None:
        raise StaffError("no header row naming School Year, AUN and Total: this file does not look like the "
                         "support report")
    pairs, total_col = support_header(header, subheader)
    aun_col = next(i for i, c in enumerate(header) if norm(c) == "aun")

    def cell(row: list[str], i: int) -> str:
        return row[i].strip() if 0 <= i < len(row) else ""

    for row in it:
        if cell(row, aun_col) != aun:
            continue
        categories = []
        for name, ft_col, pt_col in pairs:
            ft, pt = whole(cell(row, ft_col)), whole(cell(row, pt_col))
            categories.append({"category": name, "full_time": ft, "part_time": pt, "people": ft + pt})
        return categories, (whole(cell(row, total_col)), whole(cell(row, total_col + 1)))
    raise StaffError(f"no row for AUN {aun}: the report prints no such district")


def write_csv(path: Path, rows_: list[dict], columns: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns)
        w.writeheader()
        w.writerows(rows_)


def run(gov, src: Path) -> int:
    cfg = govconfig.read_yaml(gov.mapping / CONFIG) or {}
    aun, years = str(cfg.get("aun") or "").strip(), cfg.get("years") or []
    if not aun or not years:
        sys.exit(f"{govconfig.rel(gov.mapping / CONFIG)}: needs an `aun` and at least one `years` row")
    roles, schools, assignments, support = [], [], [], []
    for year in years:
        sy = year["school_year"]
        path = workbook_for(src, year)
        try:
            people = people_of(path, aun)
        except StaffError as e:
            sys.exit(f"{path.name}: {e}")
        r, s, a = year_tables(sy, people)
        roles += r
        schools += s
        assignments += a
        total = sum(x["salary_total"] for x in r)
        print(f"{sy}: {len(people):5d} people, {len(r):3d} roles, {len(s):3d} school rows, "
              f"{len(a):3d} assignments, salary total {total:>14,}  (from {path.name})")
        if year.get("summary_people") is not None and len(people) != int(year["summary_people"]):
            print(f"  note: the publisher's summary prints {int(year['summary_people'])} people for {sy}; "
                  f"scripts/check_roles.py fails this year")
        # The support personnel report: its own file, counts only. A year whose file is not there is skipped, and
        # nothing is invented for it.
        support_path = support_workbook(src, year, path)
        if support_path is None:
            print(f"{sy}: no support workbook found; this year gets no support counts")
            continue
        try:
            categories, printed = support_of(support_path, aun)
        except StaffError as e:
            sys.exit(f"{support_path.name}: {e}")
        ft = sum(c["full_time"] for c in categories)
        pt = sum(c["part_time"] for c in categories)
        support += [{"school_year": sy, **c} for c in categories]
        support.append({"school_year": sy, "category": "Total", "full_time": ft, "part_time": pt,
                        "people": ft + pt})
        print(f"{sy}: support {ft + pt:5,d} people ({ft:,} full-time, {pt:,} part-time) in {len(categories)} "
              f"categories  (from {support_path.name})")
        if printed != (ft, pt):
            print(f"  WARNING {sy}: the file's own Total prints {printed[0]:,} full-time and {printed[1]:,} "
                  f"part-time, while its {len(categories)} categories add up to {ft:,} and {pt:,}. Both are printed "
                  f"here: {SUPPORT_TABLE} keeps the category sum in its Total row, and scripts/check_roles.py "
                  f"compares that row with the Total state_staff.yaml stores for the year")
    out = gov.processed / SUB
    write_csv(out / "roles.csv", roles, ROLES_COLUMNS)
    write_csv(out / "role_schools.csv", schools, SCHOOLS_COLUMNS)
    write_csv(out / "role_assignments.csv", assignments, ASSIGNMENTS_COLUMNS)
    print(f"Wrote {govconfig.rel(out)}/roles.csv, role_schools.csv, role_assignments.csv ({len(roles)} role rows)")
    if support:
        write_csv(out / SUPPORT_TABLE, support, SUPPORT_COLUMNS)
        print(f"Wrote {govconfig.rel(out / SUPPORT_TABLE)} ({len(support)} rows: "
              f"{len({r['school_year'] for r in support})} year(s), each with its Total row)")
    elif (out / SUPPORT_TABLE).exists():
        (out / SUPPORT_TABLE).unlink()
        print(f"Removed {govconfig.rel(out / SUPPORT_TABLE)}: no configured year's support workbook was read")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Read a government's state staff workbooks into aggregate role tables.")
    ap.add_argument("--gov", required=True, help="government id (its mapping/state_staff.yaml says which district and years)")
    ap.add_argument("--src", type=Path, required=True, help="folder holding the publisher's workbooks, one per year")
    args = ap.parse_args(argv)
    gov = govconfig.resolve_government(args.gov)
    return run(gov, args.src)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
