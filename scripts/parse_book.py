#!/usr/bin/env python3
"""Parse one reviewed book into the government's canonical CSVs (Phase 4, P4-5b).

`parse` is the step after a person has reviewed a book's YAML and the mapping CSVs: the book's reader runs through
the existing `ingest.READERS` table (`ingest.reader_key`, `ingest.extract_one`), and its output is normalised into
the four canonical tables the rest of the engine reads:

    <government>/data/income.csv      money coming in (the printed revenue category)
    <government>/data/spending.csv    everything else, as printed
    <government>/data/staffing.csv    one row per position line and printed figure
    <government>/data/balance.csv     the printed fund-balance chain, when the book has the page
    <government>/review/<stem>/checks.csv  every section, staffing and balance check with its result

The canonical files hold every book parsed so far: parsing a book again replaces that book's rows (matched on
`source_doc`) and leaves the other books alone, so the step is idempotent.

A book is refused, and nothing is written, unless its YAML says `status: reviewed`: parse must never turn an
unreviewed draft into data. A reviewed book whose checks fail still writes its rows and its checks file (so the
reviewer can see what is wrong) but is not moved.

The PDF is moved from the government's `inbox/` to its `sources/` only when the book is reviewed and every check
passed or was acknowledged as a known source-document issue (PLAN.md decision D4). A PDF already in `sources/` is
left where it is.

Usage:
    python scripts/budget.py parse <pdf-or-stem> [--gov ID] [-v]
    python scripts/budget.py parse --all [--gov ID] [--dir INBOX]
"""

from __future__ import annotations

import argparse
import csv
import shutil
import sys
from pathlib import Path

import fund_balance
import govconfig
import ingest

# The canonical line-item shape: today's long table with the portable names (`figure`, `unit`).
LINE_COLUMNS = ["fiscal_year", "figure", "fund", "department", "unit", "account_code",
                "account_name", "category", "amount", "source_doc", "source_page"]
STAFF_COLUMNS = ["fiscal_year", "figure", "fund", "department", "unit", "account_code",
                 "title", "ft_pt", "count", "salary", "source_doc", "source_page"]
BALANCE_COLUMNS = ["fiscal_year", "figure", "fund", "line_type", "label", "amount",
                   "as_of_date", "basis", "note", "source_doc", "source_page"]
# The printed revenue category. It is an accounting word, not a government, fund or department name.
REVENUE_CATEGORY = "Revenue"
INCOME_SIDE = "income"          # the `side` value a reader writes for an income row
# Every `side` value a reader's long table may carry: a reader's own words for the two sides (the County's family
# reader writes revenue/expense) map onto income/spending; anything else stops the parse instead of guessing.
SIDE_WORDS = {"income": True, "revenue": True, "spending": False, "expense": False}
CHECK_CORE = ["stage", "level", "label", "source_page", "members", "max_abs_diff",
              "passed", "acknowledged"]


class Refused(Exception):
    """The book may not be parsed (a draft, an unreadable PDF, or a move that would overwrite)."""


def read_csv(path: Path) -> list[dict]:
    """Rows of a CSV as text (no type guessing, so printed formatting is preserved)."""
    with Path(path).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    """Write a CSV with a fixed column order, creating its folder."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for row in rows:
            w.writerow({c: row.get(c, "") for c in columns})


def _number(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def sort_key(row: dict) -> tuple:
    """A stable order for a canonical table: year, figure, fund, department, unit, account."""
    return (_number(row.get("fiscal_year")), row.get("figure", ""), row.get("fund", ""),
            row.get("department", ""), row.get("unit", ""), row.get("account_code", ""),
            row.get("line_type", ""), row.get("label", ""), row.get("source_page", ""))


def upsert(path: Path, columns: list[str], rows: list[dict], source_doc: str) -> int:
    """Replace this book's rows in a canonical CSV, keeping every other book's rows. Returns the total."""
    kept = [r for r in read_csv(path) if r.get("source_doc") != source_doc] if Path(path).exists() else []
    total = kept + list(rows)
    total.sort(key=sort_key)
    write_csv(path, columns, total)
    return len(total)


def line_rows(long_path: Path) -> tuple[list[dict], list[dict]]:
    """Split a book's long table into canonical spending and income rows.

    A reader whose categories are printed group names (not the one revenue category) says which side each row is on
    in a `side` column (income / spending); without it, a row is income when its category is the revenue category."""
    spending, income = [], []
    for r in read_csv(long_path):
        row = {
            "fiscal_year": r.get("fiscal_year", ""),
            "figure": r.get("doc_type", ""),
            "fund": r.get("fund", ""),
            "department": r.get("department", ""),
            "unit": r.get("bureau", ""),
            "account_code": r.get("account_code", ""),
            "account_name": r.get("account_name", ""),
            "category": r.get("category", ""),
            "amount": r.get("amount", ""),
            "source_doc": r.get("source_doc", ""),
            "source_page": r.get("source_page", ""),
        }
        side = (r.get("side") or "").strip().lower()
        if side and side not in SIDE_WORDS:
            raise Refused(f"{long_path.name}: unknown side {side!r} in the reader's long table (expected one of "
                          f"{', '.join(sorted(SIDE_WORDS))})")
        is_income = SIDE_WORDS[side] if side else row["category"] == REVENUE_CATEGORY
        (income if is_income else spending).append(row)
    return spending, income


def staff_rows(staff_path: Path, pdf_name: str) -> list[dict]:
    """One canonical row per position line and printed figure."""
    out = []
    for r in read_csv(staff_path):
        org, obj = r.get("org_code", ""), r.get("object_code", "")
        account = f"{org}-{obj}" if org and obj else ""
        out.append({
            "fiscal_year": r.get("fiscal_year", ""),
            "figure": r.get("figure", ""),
            "fund": r.get("fund", ""),
            "department": r.get("department", ""),
            "unit": r.get("unit", ""),
            "account_code": account,
            "title": r.get("position_title", ""),
            "ft_pt": r.get("ft_pt", ""),
            "count": r.get("count", ""),
            "salary": r.get("salary", ""),
            "source_doc": pdf_name,
            "source_page": r.get("source_page", ""),
        })
    return out


def balance_rows(balance_path: Path, gov) -> list[dict]:
    """The printed fund-balance chain, one row per year, figure and line."""
    out = []
    for r in read_csv(balance_path):
        out.append({
            "fiscal_year": r.get("fiscal_year", ""),
            "figure": r.get("scenario", ""),
            "fund": gov.primary_fund,
            "line_type": r.get("line_type", ""),
            "label": r.get("label", ""),
            "amount": r.get("amount", ""),
            "as_of_date": r.get("as_of_date", ""),
            "basis": r.get("basis", ""),
            "note": r.get("note", ""),
            "source_doc": r.get("source_doc", ""),
            "source_page": r.get("source_page", ""),
        })
    return out


def check_rows(path: Path | None, stage: str) -> list[dict]:
    """A check table with the stage it came from; empty when the file is missing."""
    if path is None or not Path(path).exists():
        return []
    return [{"stage": stage, **r} for r in read_csv(path)]


def write_checks(path: Path, extract_checks: Path, balance_checks: Path | None) -> list[dict]:
    """Write every check (extraction, staffing and fund balance) to one review table."""
    rows = check_rows(extract_checks, "extract") + check_rows(balance_checks, "balance")
    columns = list(CHECK_CORE)
    for r in rows:
        for c in r:
            if c not in columns:
                columns.append(c)
    write_csv(path, columns, rows)
    return rows


def check_summary(rows: list[dict]) -> dict:
    """passed / acknowledged / failed counts from a checks table (extraction, staffing and balance)."""
    def true(v):
        return str(v).strip().lower() == "true"

    passed = sum(1 for r in rows if true(r.get("passed")))
    acknowledged = sum(1 for r in rows if not true(r.get("passed")) and str(r.get("acknowledged", "")).strip())
    return {"checks": len(rows), "passed": passed, "acknowledged": acknowledged,
            "failed": sum(1 for r in rows
                          if not true(r.get("passed")) and not str(r.get("acknowledged", "")).strip())}


def in_folder(pdf: Path, folder: Path) -> bool:
    try:
        Path(pdf).resolve().relative_to(Path(folder).resolve())
        return True
    except ValueError:
        return False


def move_to_sources(pdf: Path, cfg: dict, gov) -> Path:
    """Move a parsed inbox PDF into the processed sources folder, never overwriting one."""
    dest = gov.sources / cfg.get("folder", "") / Path(pdf).name
    if dest.exists():
        raise Refused(f"{govconfig.rel(dest)} already exists; not overwriting it with the inbox copy")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(pdf), str(dest))
    return dest


def resolve_pdf(gov, given: str) -> Path:
    """A PDF from a path, a file name or a stem: look in the government's inbox and sources folders."""
    p = Path(given)
    if p.exists():
        return p
    names = [p.name] if p.suffix else [p.name, f"{p.name}.pdf"]
    for folder in (gov.inbox, gov.sources):
        for name in names:
            if (folder / name).exists():
                return folder / name
    found = [q for folder in (gov.inbox, gov.sources) for q in folder.rglob(names[-1])]
    if found:
        return sorted(found)[0]
    raise Refused(f"{given}: no such PDF in {govconfig.rel(gov.inbox)} or {govconfig.rel(gov.sources)}")


def parse_one(pdf: Path, gov, cfg: dict | None = None, verbose: bool = False) -> dict:
    """Parse one reviewed book and write its canonical rows. Raises Refused before writing anything."""
    pdf = Path(pdf)
    cfg = cfg if cfg is not None else govconfig.book_config(gov.id, pdf.name)
    if cfg is None:
        raise Refused(f"{govconfig.rel(gov.books / (pdf.stem + '.yaml'))}: no book config for {pdf.name}")
    status = cfg.get("status")
    if status != "reviewed" or cfg.get("_generated"):
        why = ("still carries its generated draft note" if cfg.get("_generated")
               else f"status is {status or 'missing'!r}")
        raise Refused(f"{pdf.name}: book {why}; parse needs a reviewed book "
                      f"(set status: reviewed in {govconfig.rel(gov.books / (pdf.stem + '.yaml'))})")
    key = ingest.reader_key(cfg)
    reader = ingest.READERS.get(key)
    if reader is None:
        raise Refused(f"{pdf.name}: no reader for layout family {key[0]!r}"
                      + (f" with reading {key[1]!r}" if key[1] else ""))
    if reader.scope != "book":
        raise Refused(f"{pdf.name}: {key[0]!r} is read as a family, not one PDF at a time; "
                      f"run ingest on the government's books instead")

    stats, log = ingest.extract_one(pdf, cfg, gov)
    if verbose:
        print(log)

    processed = gov.processed
    long_path = processed / f"budget_long_{pdf.stem}.csv"
    staff_path = processed / f"staffing_{pdf.stem}.csv"
    extract_checks = processed / f"validation_{pdf.stem}.csv"
    for path in (long_path, extract_checks):
        if not path.exists():
            raise Refused(f"{pdf.name}: the reader did not write {govconfig.rel(path)}")

    fb = {"ok": True, "found": False}
    balance_path = None
    balance_checks = None
    if cfg.get("kind") != "projection":
        # a reader that reads its own fund balance page returns that result; the others use fund_balance.py
        fb = stats["fund_balance"] if "fund_balance" in stats else fund_balance.run(pdf, processed, gov=gov)
        if fb.get("found"):
            balance_path = processed / f"fund_balance_{pdf.stem}.csv"
            balance_checks = processed / f"fund_balance_checks_{pdf.stem}.csv"

    data = govconfig.data_dir(gov.id)
    spending, income = line_rows(long_path)
    positions = staff_rows(staff_path, pdf.name) if staff_path.exists() else []
    totals = {
        "income": upsert(data / "income.csv", LINE_COLUMNS, income, pdf.name),
        "spending": upsert(data / "spending.csv", LINE_COLUMNS, spending, pdf.name),
        "staffing": upsert(data / "staffing.csv", STAFF_COLUMNS, positions, pdf.name),
    }
    if balance_path is not None:
        totals["balance"] = upsert(data / "balance.csv", BALANCE_COLUMNS,
                                   balance_rows(balance_path, gov), pdf.name)

    review_dir = gov.review / pdf.stem
    checks_path = review_dir / "checks.csv"
    checks = write_checks(checks_path, extract_checks, balance_checks)
    counts = check_summary(checks)
    checks_ok = counts["failed"] == 0 and fb.get("ok", True)

    moved = None
    if checks_ok and in_folder(pdf, gov.inbox):
        moved = move_to_sources(pdf, cfg, gov)

    return {"pdf": pdf.name, "stats": stats, "fund_balance": fb, "totals": totals,
            "checks": counts, "checks_path": checks_path, "checks_ok": checks_ok,
            "moved": moved}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Parse a reviewed book into the canonical CSVs.")
    ap.add_argument("documents", nargs="*", metavar="pdf", type=Path,
                    help="PDF, file name or stem (in the inbox or sources folder)")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--all", action="store_true", help="every PDF in the government's inbox")
    ap.add_argument("--dir", type=Path, help="a folder of PDFs for --all (default: the government's inbox)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show each reader's log")
    args = ap.parse_args(argv)

    gov = govconfig.resolve_government(args.gov)
    folder = args.dir or gov.inbox
    if args.all:
        if not folder.is_dir():
            print(f"REFUSED: {govconfig.rel(folder)} is not a folder; give PDFs or --dir", file=sys.stderr)
            return 2
        pdfs = sorted(p for p in folder.glob("*") if p.suffix.lower() == ".pdf")
    else:
        if not args.documents:
            ap.error("give a PDF or --all")
        try:
            pdfs = [resolve_pdf(gov, str(p)) for p in args.documents]
        except Refused as e:
            print(f"REFUSED: {e}", file=sys.stderr)
            return 2
    if not pdfs:
        print(f"REFUSED: no PDFs in {govconfig.rel(folder)}", file=sys.stderr)
        return 2

    status = 0
    for pdf in pdfs:
        try:
            r = parse_one(pdf, gov, verbose=args.verbose)
        except Refused as e:
            print(f"REFUSED: {e}", file=sys.stderr)
            status = max(status, 2)
            continue
        except Exception as e:                     # header mismatch, unreadable PDF, ...
            print(f"FAILED {pdf.name}: {type(e).__name__}: {e}", file=sys.stderr)
            status = max(status, 1)
            continue
        c = r["checks"]
        print(f"{pdf.name}: {r['stats']['line_items']} line items, {r['stats']['positions']} positions; "
              f"checks {c['passed']} passed, {c['acknowledged']} acknowledged, {c['failed']} UNREVIEWED; "
              f"income {r['totals']['income']}, spending {r['totals']['spending']}, "
              f"staffing {r['totals']['staffing']}"
              + (f", balance {r['totals']['balance']}" if "balance" in r["totals"] else ", no balance page")
              + f"; checks -> {govconfig.rel(r['checks_path'])}")
        if r["moved"]:
            print(f"  moved to {govconfig.rel(r['moved'])}")
        if not r["checks_ok"]:
            status = max(status, 1)
    return status


if __name__ == "__main__":
    sys.exit(main())
