#!/usr/bin/env python3
"""Detect replay: run the detect family from scratch on every reviewed book and say what it found unaided.

For each reviewed book of the government (every book YAML with `status: reviewed`) this:
  1. decides text vs OCR from the PDF itself (`ingest.text_share`, the rule ingest.py uses), never from the book YAML;
  2. runs `detect_columns.detect_columns()` on the PDF: the printed column headers (year + figure), the page ranges
     and the layout family, with no knowledge of the reviewed config;
  3. compares what it found with what the reviewed record holds: the book YAML's columns (fiscal_year + figure) and
     its fund/department maps, and the pages the reviewed book's extraction actually read (`source_page` in the
     processed CSVs, since the book YAMLs do not record page numbers; a reader that records each row's page `role`,
     such as a form's, is compared role by role). A book YAML with no map of its own is compared
     with the government's mapping files: mapping/funds.csv only when that book's extracted line items carry a fund
     (a resolution or an audited report does not, and the whole fund list would measure the document's scope, not
     detection), mapping/departments.csv for the rows whose source_doc names the book;
  4. prints the unaided share of columns, page ranges, funds and departments, and writes the same figures as JSON.

Column and page-range shares are the detector's own output. Funds and departments are not named by the detector
(`detect_cover`, the only module that writes a fund/department map, copies the names from the newest reviewed book),
so for those two the report measures discovery of the printed code: a reviewed fund or department counts as
"printed" when its code appears where a reader would meet it in the book itself -- a numeric prefix at the start of
a table row's code, or a letter code as a token of such a row. Naming the code still costs the mapping file; that is
review work the share does not hide.

No accuracy target is promised. The report only says how much of each reviewed book this detector would have found
with no help, i.e. how much review the onboarding guide has to ask of a person.

Usage:
    python scripts/detect_replay.py                     # every government with reviewed books
    python scripts/detect_replay.py --gov <id>          # one government
    python scripts/detect_replay.py --route <route>     # the government whose government.yaml route is <route>
    python scripts/detect_replay.py --json <path>       # sidecar (default: data/processed/detect_replay.json)
"""

import argparse
import contextlib
import csv
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import detect_columns
import govconfig
import ingest

RE_AMOUNT = re.compile(r"^\(?-?\$?[\d,]+(?:\.\d+)?\)?$")


# --------------------------------------------------------------------------
# What the reviewed record says
# --------------------------------------------------------------------------

def reviewed_columns(cfg):
    """The (fiscal_year, figure) pairs a reviewed book declares, in order, first sight only.

    Reads every place a book YAML may list printed columns: line_items.columns (flat books), line_items.layouts
    (multi-layout books), amount_columns (books read by character rows) and staffing.columns.
    """
    out = []

    def add(cols):
        for c in cols or []:
            if not isinstance(c, dict):
                continue
            year, figure = c.get("fiscal_year"), c.get("figure") or c.get("doc_type")
            if year is not None and figure:
                out.append((int(year), str(figure)))

    line_items = cfg.get("line_items") or {}
    add(line_items.get("columns"))
    for layout in line_items.get("layouts") or []:
        add(layout.get("columns"))
    add(cfg.get("amount_columns"))
    add((cfg.get("staffing") or {}).get("columns"))
    return list(dict.fromkeys(out))


def _csv_pages(path):
    """The distinct `source_page` values of a processed CSV, or None when the file or the column is absent."""
    if not path.exists():
        return None
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if "source_page" not in (reader.fieldnames or []):
            return None
        pages = {int(v) for r in reader if (v := (r.get("source_page") or "").strip()).isdigit()}
    return pages or None


def _role_pages(path):
    """{role: set(pages)} from a processed CSV whose rows carry the `role` of the page each was read from (a form's
    reader: revenue, spending, balance, ...); {} when the file or the column is absent."""
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if "role" not in (reader.fieldnames or []) or "source_page" not in (reader.fieldnames or []):
            return {}
        out = {}
        for r in reader:
            v = (r.get("source_page") or "").strip()
            if v.isdigit() and (r.get("role") or "").strip():
                out.setdefault(r["role"].strip(), set()).add(int(v))
    return out


def reviewed_pages(gov, stem):
    """The pages the reviewed book's extraction read: {role: set(pages)} from the processed CSVs.

    A reader that records each row's page role (a form's reader) is compared role by role; its line items are then
    not also counted under the generic `line_items` role."""
    by_role = {}
    for name in ("line_items", "fund_balance"):
        for role, pages in _role_pages(gov.processed / f"{name}_{stem}.csv").items():
            by_role.setdefault(role, set()).update(pages)
    out = {
        "line_items": None if by_role else _csv_pages(gov.processed / f"line_items_{stem}.csv"),
        "staffing": _csv_pages(gov.processed / f"staffing_{stem}.csv"),
    }
    out.update(by_role)
    return out


def _map_codes(mapping):
    return [str(k) for k in (mapping or {})]


CODE = re.compile(r"^[A-Za-z0-9]+$")          # a code, not a label like 'H+R+EI' that names several funds at once


def _has_fund_column(gov, stem):
    """Does the reviewed book's extracted line items carry a fund? (A resolution or an audited report does not, so
    the government's whole fund list would measure the document's scope rather than what detection can find.)"""
    path = gov.processed / f"line_items_{stem}.csv"
    if not path.exists():
        return False
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if "fund" not in (reader.fieldnames or []):
            return False
        return any((r.get("fund") or "").strip() for r in reader)


def reviewed_maps(cfg, gov, stem):
    """The fund and department codes the reviewed record holds for this book, and where they came from.

    A book YAML that declares its own maps wins (the City's line-item books). Otherwise the government's mapping
    files are the reviewed record: mapping/funds.csv (every fund's code prefix, only for a book whose extracted line
    items carry a fund) and mapping/departments.csv (the rows whose source_doc names this book).
    """
    funds, funds_from, skipped = _map_codes(cfg.get("funds")), None, []
    if funds:
        funds_from = "book YAML funds"
    elif _has_fund_column(gov, stem):
        path = gov.mapping / "funds.csv"
        if path.exists():
            with path.open(newline="", encoding="utf-8") as f:
                prefixes = [r["code_prefix"].strip() for r in csv.DictReader(f)
                            if (r.get("code_prefix") or "").strip()]
            funds = [c for c in prefixes if CODE.match(c)]
            skipped = [c for c in prefixes if not CODE.match(c)]
            funds_from = "mapping/funds.csv"
    departments, departments_from = _map_codes(cfg.get("general_fund_departments")), None
    if departments:
        departments_from = "book YAML general_fund_departments"
    if cfg.get("department_pages"):
        departments += [str(k) for k in cfg["department_pages"] if str(k) not in departments]
        departments_from = "book YAML department_pages"
    if not departments:
        path = gov.mapping / "departments.csv"
        if path.exists():
            with path.open(newline="", encoding="utf-8") as f:
                departments = [r["department_code"].strip() for r in csv.DictReader(f)
                               if (r.get("source_doc") or "").strip() == cfg["source_doc"]
                               and (r.get("department_code") or "").strip()]
            departments_from = "mapping/departments.csv"
    return (funds, funds_from, skipped), (departments, departments_from)


# --------------------------------------------------------------------------
# What the book prints (fund/department codes) and what detect finds
# --------------------------------------------------------------------------

def _clean(token):
    return re.sub(r"[^A-Za-z0-9]", "", token).upper()


def printed_ids(pdf_path, source):
    """Identifiers printed where a reader meets them, with no config read.

    A table row is a line with at least two amount-like tokens after the first one. Returns (leading, words):
      leading  the cleaned first token of each such row -- the org / department code column (5601000, A1111, ...);
      words    letter-only tokens (up to three letters) seen on those rows -- a fund column spelled 'B'.
    """
    leading, words = set(), set()
    for _page, lines, _unit in detect_columns._pages(pdf_path, source):
        for line in lines:
            tokens = [w.text.strip() for w in line.words]
            if len(tokens) < 3 or sum(bool(RE_AMOUNT.match(t)) for t in tokens[1:]) < 2:
                continue
            first = _clean(tokens[0])
            if first:
                leading.add(first)
            for token in tokens[1:]:
                cleaned = _clean(token)
                if cleaned.isalpha() and len(cleaned) <= 3:
                    words.add(cleaned)
    return leading, words


def code_printed(code, leading, words):
    """Is this fund/department code printed in the book? Numeric prefixes are matched against row-leading codes;
    anything with a letter is matched as a whole token (or a prefix of one)."""
    value = str(code).strip().upper()
    if not value:
        return False
    if value.isdigit():
        return any(t.isdigit() and t.startswith(value) for t in leading)
    return value in leading or value in words or any(t.startswith(value) for t in leading)


def expand_ranges(spec):
    """`pages: [3, [5, 7]]` -> {3, 5, 6, 7}."""
    out = set()
    for item in spec or []:
        if isinstance(item, list):
            out.update(range(item[0], item[1] + 1))
        elif isinstance(item, int):
            out.add(item)
    return out


# --------------------------------------------------------------------------
# One book
# --------------------------------------------------------------------------

def replay_book(gov, stem, cfg):
    """Re-run detect on one reviewed book and compare it with the reviewed record. Returns the book's record."""
    pdf = gov.source_path(cfg["source_doc"])
    reader = "/".join(str(p) for p in ingest.reader_key(cfg) if p)
    rec = {"government": gov.id, "stem": stem, "pdf": cfg["source_doc"], "reader": reader,
           "reviewed_family": cfg.get("layout_family"), "error": None}
    if not pdf.exists():
        rec["error"] = f"source PDF not found at {govconfig.rel(pdf)}"
        return rec

    share, page_count = ingest.text_share(pdf)
    source = "text" if share >= ingest.TEXT_BOOK_SHARE else "ocr"
    rec.update(source=source, page_count=page_count, text_share=round(share, 4))

    try:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):           # OCR progress and module notes belong in the sidecar
            result = detect_columns.detect_columns(pdf, source, gov)
            leading, words = printed_ids(pdf, source)
        rec["raw_log"] = buf.getvalue().strip().splitlines()
    except Exception as e:                              # a book the detector cannot read is a result, not a crash
        rec["error"] = f"{type(e).__name__}: {e}"
        return rec

    # family
    rec["detected_family"] = result["layout_family"]
    rec["family"] = {"found": result["layout_family"] == cfg.get("layout_family"),
                     "evidence": result["family_evidence"]}

    # columns: the detector reads the printed columns of lineitem_columns books and the one column of a form
    done = reviewed_columns(cfg)
    found = detect_columns.columns_of(result)
    rec["columns"] = {
        "reviewed": [list(p) for p in done],
        "detected": [list(p) for p in found],
        "found": [list(p) for p in done if p in found],
        "missing": [list(p) for p in done if p not in found],
        "extra": [list(p) for p in found if p not in done],
        "in_scope": bool(done) and cfg.get("layout_family") in detect_columns.COLUMN_FAMILIES,
    }

    # page ranges: compared with the pages the reviewed book's extraction read. A book whose extraction read pages
    # is always in scope, even when the detector placed none of them: that is the result, not a gap in the report.
    read = reviewed_pages(gov, stem)
    pages = {}
    for role, reviewed_set in read.items():
        detected = expand_ranges((result.get("pages") or {}).get(role))
        pages[role] = {
            "reviewed_count": len(reviewed_set) if reviewed_set else None,
            "detected_count": len(detected),
            "covered": len(reviewed_set & detected) if reviewed_set else None,
            "extra": len(detected - reviewed_set) if reviewed_set else len(detected),
            "missing_pages": sorted(reviewed_set - detected)[:25] if reviewed_set else [],
            "in_scope": bool(reviewed_set),
        }
    rec["pages"] = pages

    # funds and departments: is the reviewed code printed in the book at all?
    (funds, funds_from, skipped), (departments, departments_from) = reviewed_maps(cfg, gov, stem)
    rec["funds"] = {"from": funds_from, "reviewed": funds,
                    "printed": [c for c in funds if code_printed(c, leading, words)],
                    "skipped_labels": skipped}
    rec["funds"]["missing"] = [c for c in funds if c not in rec["funds"]["printed"]]
    rec["departments"] = {"from": departments_from, "reviewed": departments,
                          "printed": [c for c in departments if code_printed(c, leading, words)]}
    rec["departments"]["missing"] = [c for c in departments if c not in rec["departments"]["printed"]]

    rec["unplaced"] = result["unplaced"]
    rec["notes"] = result["notes"]
    return rec


# --------------------------------------------------------------------------
# The report
# --------------------------------------------------------------------------

def _share(found, of):
    return "n/a" if not of else f"{found}/{of} ({found / of:.0%})"


def _print_book(rec, verbose=False):
    head = f"{rec['pdf']}  ({rec.get('source', '?')}, {rec.get('page_count', '?')} pages, reader {rec['reader']})"
    print(head)
    if rec["error"]:
        print(f"  FAILED: {rec['error']}")
        return
    print(f"  family       detected {rec['detected_family']!s:<18} reviewed {rec['reviewed_family']!s:<18} "
          f"{'found' if rec['family']['found'] else 'NOT FOUND'}")
    c = rec["columns"]
    if c["in_scope"]:
        print(f"  columns      {_share(len(c['found']), len(c['reviewed']))}"
              + (f", {len(c['extra'])} extra in the detected set" if c["extra"] else ""))
        if c["missing"]:
            print(f"               missing: " + ", ".join(f"{y} {f}" for y, f in c["missing"]))
    elif c["reviewed"]:
        print(f"  columns      {len(c['reviewed'])} reviewed, detector reads the columns of "
              f"{', '.join(sorted(detect_columns.COLUMN_FAMILIES))} books only -- not in scope")
    else:
        print("  columns      no columns declared in the reviewed config -- not in scope")
    for role, p in rec["pages"].items():
        label = f"{role.replace('_', ' '):<16}"
        if p["in_scope"]:
            print(f"  pages        {label} {_share(p['covered'], p['reviewed_count'])} of the read pages covered "
                  f"(detected {p['detected_count']}, {p['extra']} extra)")
            if p["missing_pages"]:
                if p["covered"] == 0:
                    print(f"               detector placed none of the {p['reviewed_count']} pages")
                else:
                    print("               not detected: pages "
                          + ", ".join(str(x) for x in p["missing_pages"])
                          + (" ..." if p["reviewed_count"] - p["covered"] > len(p["missing_pages"]) else ""))
        else:
            print(f"  pages        {label} no reviewed pages to compare (detected {p['detected_count']})")
    for key, label, noun in (("funds", "funds       ", "fund"), ("departments", "departments ", "department")):
        m = rec[key]
        if m["reviewed"]:
            print(f"  {label} {_share(len(m['printed']), len(m['reviewed']))} of the reviewed codes printed in the "
                  f"book (from {m['from']})")
            if m["missing"]:
                print(f"               not printed: {', '.join(m['missing'][:12])}"
                      + (", ..." if len(m["missing"]) > 12 else ""))
            if m.get("skipped_labels"):
                print(f"               not counted: {', '.join(m['skipped_labels'])} (labels, not codes)")
        else:
            print(f"  {label} no reviewed {noun} code for this book -- not in scope")
    if rec["unplaced"]:
        print(f"  unplaced     {len(rec['unplaced'])} header(s)/column(s) the detector could not place")
    for note in rec["notes"]:
        print(f"  note: {note}")
    if verbose:
        for line in rec.get("raw_log") or []:
            print(f"    | {line}")


def totals(records):
    """Unaided shares across every book: {dimension: {found, of, books}}."""
    out = {"family": {"found": 0, "of": 0, "books": 0},
           "columns": {"found": 0, "of": 0, "books": 0},
           "line_items_pages": {"found": 0, "of": 0, "books": 0},
           "staffing_pages": {"found": 0, "of": 0, "books": 0},
           "funds": {"found": 0, "of": 0, "books": 0},
           "departments": {"found": 0, "of": 0, "books": 0}}
    for rec in records:
        if rec["error"]:
            continue
        out["family"]["of"] += 1
        out["family"]["books"] += 1
        out["family"]["found"] += bool(rec["family"]["found"])
        if rec["columns"]["in_scope"]:
            out["columns"]["of"] += len(rec["columns"]["reviewed"])
            out["columns"]["found"] += len(rec["columns"]["found"])
            out["columns"]["books"] += 1
        for role, p in rec["pages"].items():
            key = f"{role}_pages"
            if p["in_scope"]:
                out.setdefault(key, {"found": 0, "of": 0, "books": 0})
                out[key]["of"] += p["reviewed_count"]
                out[key]["found"] += p["covered"]
                out[key]["books"] += 1
        for key in ("funds", "departments"):
            m = rec[key]
            if m["reviewed"]:
                out[key]["of"] += len(m["reviewed"])
                out[key]["found"] += len(m["printed"])
                out[key]["books"] += 1
    return out


def _print_totals(records, sums):
    print()
    print(f"TOTALS  ({len(records)} reviewed books; no accuracy target is promised)")
    print(f"  layout family   {_share(sums['family']['found'], sums['family']['of'])}")
    print(f"  columns         {_share(sums['columns']['found'], sums['columns']['of'])}"
          f"   [{sums['columns']['books']} book(s) whose columns this detector reads]")
    print(f"  line-item pages {_share(sums['line_items_pages']['found'], sums['line_items_pages']['of'])}"
          f"   [{sums['line_items_pages']['books']} book(s)]")
    print(f"  staffing pages  {_share(sums['staffing_pages']['found'], sums['staffing_pages']['of'])}"
          f"   [{sums['staffing_pages']['books']} book(s)]")
    for key in sums:
        if key.endswith("_pages") and key not in ("line_items_pages", "staffing_pages"):
            name = key[:-len("_pages")].replace("_", " ") + " pages"
            print(f"  {name:<22} {_share(sums[key]['found'], sums[key]['of'])}   [{sums[key]['books']} book(s)]")
    print(f"  fund codes      {_share(sums['funds']['found'], sums['funds']['of'])}"
          f"   [{sums['funds']['books']} book(s) whose reviewed record names funds]")
    print(f"  dept codes      {_share(sums['departments']['found'], sums['departments']['of'])}"
          f"   [{sums['departments']['books']} book(s) whose reviewed record names departments]")
    failed = [r["pdf"] for r in records if r["error"]]
    if failed:
        print(f"  failed          {len(failed)}: " + ", ".join(failed))
    print("\n  columns and pages are the detector's own output. Funds and departments measure whether the reviewed\n"
          "  code is printed in the book at all: the detector does not invent names, so a printed code still costs\n"
          "  a mapping row. A book with nothing in scope is left out of that dimension's denominator, not counted 0.")


def write_json(path, records, sums, scope):
    payload = {"generated": datetime.now().isoformat(timespec="seconds"),
               "scope": scope,
               "totals": sums,
               "books": records}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ap.add_argument("--gov", help="government id (default: every government with reviewed books)")
    ap.add_argument("--route", metavar="ROUTE", help="the government whose government.yaml route is ROUTE")
    ap.add_argument("--json", type=Path, default=Path("data/processed/detect_replay.json"),
                    help="JSON sidecar (default: data/processed/detect_replay.json)")
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="also show the detector's own log for each book (OCR progress, module notes)")
    args = ap.parse_args(argv)

    if args.route:
        govs = [govconfig.government_by_route(args.route)]
    elif args.gov:
        govs = [govconfig.government(args.gov)]
    else:
        govs = []
        for gid in govconfig.list_governments():
            books = [c for c in govconfig.load_books(gid).values() if c.get("status") == "reviewed"]
            if books:
                govs.append(govconfig.government(gid))
    if not govs:
        ap.error("no government with a reviewed book")

    records = []
    for gov in govs:
        books = {stem: cfg for stem, cfg in govconfig.load_books(gov.id).items()
                 if cfg.get("status") == "reviewed"}
        print(f"\n{gov.name}  ({gov.id}, {len(books)} reviewed book(s))")
        for stem in sorted(books):
            rec = replay_book(gov, stem, books[stem])
            _print_book(rec, args.verbose)
            records.append(rec)
            write_json(args.json, records, totals(records), [g.id for g in govs])   # progress survives a stop

    sums = totals(records)
    _print_totals(records, sums)
    write_json(args.json, records, sums, [g.id for g in govs])
    print(f"\nJSON sidecar: {govconfig.rel(args.json)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
