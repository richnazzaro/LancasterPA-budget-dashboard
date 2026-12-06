#!/usr/bin/env python3
"""Cross-check the audited budget-to-actual schedule against the budget books.

The audited report prints the primary fund's spending by bureau (its uses page, read by
scripts/extract_county_acfr.py into data/processed/actuals_acfr_<year>.csv) and totals on
its sources and uses pages. The budget books print spending by org code. This script
compares the two, three ways:

  line   every audit line against the summed book Actual of the org codes a person mapped
         to it in the government's mapping/audit_lines.csv
  fund   the audit's Original and Final sources and uses totals against the budget series
         the site shows for that year (amended when it exists, otherwise adopted), income
         leaving out the draw-class lines of mapping/income_rules.csv
  fund   the audit's Actual sources and uses totals against the site's Actual series

A hand row's `years` cell (blank, one year or an inclusive range) says which years it covers:
blank means every year its line is printed. The file must resolve cleanly for every printed
(heading, line, year) to exactly one row, and within one year no org code may sit on two
different lines; the script stops with exit 2 when either rule is broken.

It writes <processed>/crosscheck_audit_<year>.csv, one row per comparison:

  year,level,heading,line,org_codes,audited,book,diff,book_doc,book_page

`diff` is audited minus book. A line with no code printed in that year is a "no counterpart"
row: its book sum is 0. Nothing here is forced to match; a difference is reported with both
figures. The script is a report, not a gate: it exits 0 whatever it finds, and 2 only when an
input is missing (run scripts/build_dataset.py --all first: it reads web/data/budget.json).

Usage: python scripts/crosscheck_audit.py --gov <id>
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path
from typing import NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parent))
import govconfig  # noqa: E402
import income_rules  # noqa: E402

COLUMNS = ["year", "level", "heading", "line", "org_codes", "audited", "book", "diff",
           "book_doc", "book_page"]
# The processed reader's own vocabulary: which section a row belongs to and whether it is a line.
LINE_SECTIONS = ("expenditure", "transfer_out")
REVENUE = "Revenue"                     # budget.json's category word for money coming in
AUDIT_FILE = re.compile(r"^actuals_acfr_(\d{4})\.csv$")
YEARS_CELL = re.compile(r"^(\d{4})(?:-(\d{4}))?$")     # the hand file's `years`: one year or an inclusive range


def die(message: str) -> NoReturn:
    """An input is missing or unusable: stop with a plain line (exit 2)."""
    print(f"crosscheck_audit: {message}", file=sys.stderr)
    raise SystemExit(2)


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def audit_years(processed: Path) -> dict[int, Path]:
    """{year: path} for every actuals_acfr_<year>.csv the reader wrote."""
    out = {}
    for path in sorted(processed.glob("actuals_acfr_*.csv")):
        m = AUDIT_FILE.match(path.name)
        if m:
            out[int(m.group(1))] = path
    return out


def load_mapping(path: Path) -> dict[tuple[str, str], list[tuple[int, dict]]]:
    """(heading, line) -> [(file row number, row)] in file order, from mapping/audit_lines.csv."""
    out: dict[tuple[str, str], list[tuple[int, dict]]] = {}
    for n, row in enumerate(read_rows(path), start=2):
        row["_line"] = n                      # the row's own line in the file, for messages
        out.setdefault((row["heading"], row["line"]), []).append((n, row))
    return out


def row_years(row: dict) -> tuple[int | None, int | None]:
    """(first year, last year) a hand row covers; (None, None) when its `years` cell is blank."""
    text = (row.get("years") or "").strip()
    if not text:
        return None, None
    m = YEARS_CELL.match(text)
    if not m:
        die(f"audit_lines.csv line {row.get('_line')}: years {text!r} is not a year or a year range")
    first = int(m.group(1))
    last = int(m.group(2) or first)
    if last < first:
        die(f"audit_lines.csv line {row.get('_line')}: years {text!r} ends before it starts")
    return first, last


def applies(row: dict, year: int) -> bool:
    first, last = row_years(row)
    if first is None:
        return True
    return first <= year <= (first if last is None else last)


def codes_of(row: dict) -> list[str]:
    return [c for c in row["org_codes"].split(";") if c]


class Books:
    """The site's budget.json: its series, accounts, funds, categories and docs."""

    def __init__(self, data: dict):
        self.data = data
        self.accounts = data["accounts"]
        self.funds = data["funds"]
        self.categories = data["categories"]
        self.docs = data["docs"]
        self.series = data["series"]

    def fund_of(self, account: list) -> str:
        return self.funds[account[2]]

    def doc_name(self, s: dict) -> str:
        return self.docs[s["doc"]]

    @staticmethod
    def org_code(account: list) -> str:
        return account[0].split("-")[0]

    def key(self, year: int, measures: tuple[str, ...]) -> str | None:
        """The first of the series keys `<year>|<measure>` that the build wrote."""
        for measure in measures:
            name = f"{year}|{measure}"
            if name in self.series:
                return name
        return None

    def view(self, name: str, fund: str) -> list[tuple[int, list, int]]:
        """(account index, amount, page) for every series row of one fund."""
        s = self.series[name]
        return [(ai, v, p) for ai, v, p in zip(s["a"], s["v"], s["p"]) if self.fund_of(self.accounts[ai]) == fund]

    def totals(self, name: str, fund: str, draw) -> tuple[int, int, int | None]:
        """(income, spending, page): Revenue-category money less draw-class lines, every other
        account's money, and the page of the largest amount (the figure's source page)."""
        income = spending = 0
        page, biggest = None, -1
        for ai, v, p in self.view(name, fund):
            account = self.accounts[ai]
            if self.categories[account[5]] == REVENUE:
                if draw(account[0], fund) != "draw":
                    income += v
            else:
                spending += v
            if abs(v) > biggest:
                page, biggest = p, abs(v)
        return income, spending, page

    def org_totals(self, name: str, fund: str, codes: list[str]) -> tuple[int, int | None]:
        """(summed money, page) for the org codes of one series; page of the largest amount."""
        total = 0
        page, biggest = None, -1
        wanted = set(codes)
        for ai, v, p in self.view(name, fund):
            if self.org_code(self.accounts[ai]) not in wanted:
                continue
            total += v
            if abs(v) > biggest:
                page, biggest = p, abs(v)
        return total, page

    def codes_printed(self, name: str, fund: str, codes: list[str]) -> set[str]:
        """Which of the codes print any account in that series (a code absent from the book has
        no counterpart, which is not the same as a printed zero)."""
        wanted = set(codes)
        return {self.org_code(self.accounts[ai]) for ai, _v, _p in self.view(name, fund)
                if self.org_code(self.accounts[ai]) in wanted}


def audit_totals(rows: list[dict]) -> dict[str, dict]:
    """The schedule's printed grand totals by section (`sources`, `uses`)."""
    out = {}
    for row in rows:
        if row["row_type"] == "total":
            out[row["section"]] = row
    return out


def fmt(value: int | None) -> str:
    return "" if value is None else str(value)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--gov", required=True, help="government id (governments/<id>/)")
    args = parser.parse_args()

    try:
        gov = govconfig.resolve_government(args.gov)
    except govconfig.ConfigError as e:
        die(str(e))
    processed = gov.processed
    years = audit_years(processed)
    if not years:
        die(f"no actuals_acfr_<year>.csv under {govconfig.rel(processed)} (run the audited-report reader first)")
    line_file = gov.mapping / "audit_lines.csv"
    if not line_file.exists():
        die(f"{govconfig.rel(line_file)} is missing (the audit line to org code crosswalk)")
    rules_file = gov.mapping / "income_rules.csv"
    if not rules_file.exists():
        die(f"{govconfig.rel(rules_file)} is missing")
    budget_file = gov.web_data / "budget.json"
    if not budget_file.exists():
        die(f"{govconfig.rel(budget_file)} is missing (run scripts/build_dataset.py --all)")

    book = Books(json.loads(budget_file.read_text(encoding="utf-8")))
    mapping = load_mapping(line_file)
    hand_rows = [row for entries in mapping.values() for _n, row in entries]
    draw = income_rules.classifier(income_rules.load(gov.id))
    fund = gov.primary_fund

    print(f"crosscheck_audit: {gov.name} ({fund})")
    print(f"  audit years: {', '.join(str(y) for y in sorted(years))}")
    print(f"  hand rows: {len(hand_rows)} in {govconfig.rel(line_file)}")

    unknown = sorted({c for row in hand_rows for c in codes_of(row) if c not in book.data["org"]["codes"]})
    if unknown:
        print(f"  codes not in budget.json org.codes: {', '.join(unknown)}")

    printed = 0
    used_rows = set()
    written = 0
    for year in sorted(years):
        rows = read_rows(years[year])
        totals = audit_totals(rows)
        actual_key = book.key(year, ("actual",))
        budget_key = book.key(year, ("amended", "adopted"))
        out = []
        exact = differ = counterpart = 0
        code_owner: dict[str, tuple[str, str]] = {}

        # 1. Each audit line against the summed book Actual of its codes. A (heading, line, year)
        #    must resolve to exactly one hand row, and a code may sit on only one line per year.
        for row in rows:
            if row["section"] not in LINE_SECTIONS or row["row_type"] != "line":
                continue
            printed += 1
            key = (row["heading"], row["line"])
            candidates = [r for _n, r in mapping.get(key, []) if applies(r, year)]
            if len(candidates) != 1:
                die(f"{year}: printed line {key!r} matches {len(candidates)} hand rows in "
                    f"{govconfig.rel(line_file)} (it needs exactly one)")
            hand = candidates[0]
            used_rows.add(hand["_line"])
            audited = int(row["actual"])
            codes = codes_of(hand)
            org_codes = hand["org_codes"]
            for code in codes:
                if code in code_owner and code_owner[code] != key:
                    die(f"{year}: org code {code} is used by {code_owner[code]!r} and {key!r} "
                        f"(one code may sit on only one line per year)")
                code_owner[code] = key
            if actual_key:
                book_value, page = book.org_totals(actual_key, fund, codes)
            else:
                book_value, page = 0, None
            diff = audited - book_value
            printed_codes = book.codes_printed(actual_key, fund, codes) if (codes and actual_key) else set()
            if not codes or not printed_codes:
                counterpart += 1
            elif diff == 0:
                exact += 1
            else:
                differ += 1
            out.append({
                "year": year, "level": "line", "heading": row["heading"], "line": row["line"],
                "org_codes": org_codes, "audited": audited, "book": book_value, "diff": diff,
                "book_doc": book.doc_name(book.series[actual_key]) if actual_key else "",
                "book_page": fmt(page),
            })

        # 2. Original and Final totals against the budget series the site shows.
        fund_rows = []
        if budget_key is None:
            print(f"  {year}: no amended or adopted series in budget.json; Original/Final rows skipped")
        else:
            income, spending, page = book.totals(budget_key, fund, draw)
            for section in ("sources", "uses"):
                total = totals.get(section)
                if not total:
                    continue
                value = income if section == "sources" else spending
                for column in ("original", "final"):
                    audited = int(total[column])
                    fund_rows.append((f"{section} ({column.capitalize()})", audited, value, page))
            for label, audited, value, pg in fund_rows:
                diff = audited - value
                out.append({
                    "year": year, "level": "fund", "heading": fund, "line": label, "org_codes": "",
                    "audited": audited, "book": value, "diff": diff,
                    "book_doc": book.doc_name(book.series[budget_key]), "book_page": fmt(pg),
                })

        # 3. Actual totals against the site's Actual series.
        if actual_key is None:
            print(f"  {year}: no actual series in budget.json; Actual fund rows skipped")
        else:
            income, spending, page = book.totals(actual_key, fund, draw)
            for section in ("sources", "uses"):
                total = totals.get(section)
                if not total:
                    continue
                audited = int(total["actual"])
                value = income if section == "sources" else spending
                out.append({
                    "year": year, "level": "fund", "heading": fund, "line": f"{section} (Actual)",
                    "org_codes": "", "audited": audited, "book": value, "diff": audited - value,
                    "book_doc": book.doc_name(book.series[actual_key]), "book_page": fmt(page),
                })

        path = processed / f"crosscheck_audit_{year}.csv"
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(out)
        written += len(out)
        print(f"  {year}: {exact} lines exact, {differ} differ, {counterpart} no counterpart "
              f"-> {govconfig.rel(path)}")

    unused = sorted(set(row["_line"] for row in hand_rows) - used_rows)
    if unused:
        print(f"check: hand row(s) on line(s) {', '.join(str(n) for n in unused)} match no printed line")
    print(f"  {printed} printed lines, each matched to exactly one hand row; {written} rows written")
    print("  diff = audited - book; a difference is reported, never adjusted")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
