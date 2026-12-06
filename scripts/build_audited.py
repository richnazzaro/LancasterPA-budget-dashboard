#!/usr/bin/env python3
"""Build budget.json's `audited` block: the annual audit report's figures beside the books' Actual.

An audited report prints the primary fund's Budgetary Comparison Schedule (every income line, every
line of spending, and the original budget, the final budget and the year's actual) and the fund's
balance sheet. scripts/extract_county_acfr.py reads both into data/processed/:

    actuals_acfr_<year>.csv        the schedule's rows (all sections and row types)
    gaap_fund_balance_acfr.csv     the balance sheet's fund-balance lines, one row per printed line

This module copies those rows, as printed, into one `audited` block:

    {"fund", "basis", "years", "labels": {schedule_label, balance_label}, "note": [...],
     "sources": [{year, doc, file, url, title}],
     "lines":   [{year, section, row_type, heading, line, o, f, a, var, doc, p, codes, units}],
     "balance": [{year, line, v, doc, p, total}]}

`codes` (the book org codes an audit line covers) come from the government's mapping/audit_lines.csv,
whose `years` cell says which years a row covers (blank = every year, else a year or an inclusive
range); `units` are the org-chart units those codes resolve to through budget.json `org` ([] where no
book line prints a counterpart). A printed spending line whose year has no single hand row, or a code
with no unit, stops the build with a plain message.

The reader's own vocabulary is used as written (sections revenue / transfer_in / expenditure /
transfer_out / sources / uses; row types line / subtotal / total). Nothing here is forced or adjusted.

Called once by scripts/build_dataset.py, for a government whose `features.audited` is not "off" and
whose audited reports print a two-page schedule; returns None otherwise, so no other government's
budget.json gains the key.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import govconfig
from crosscheck_audit import LINE_SECTIONS, applies, audit_years, codes_of, load_mapping

FAMILY = "audited_report"                    # the layout family of an annual audit report (books/*.yaml)
BALANCE_FILE = "gaap_fund_balance_acfr.csv"  # the reader's balance-sheet rows, all funds
BALANCE_TOTAL_LINE = "Total Fund Balance"    # the reader's label for a fund's total fund balance


def read_rows(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def amount(text: str) -> int | None:
    """A printed whole-dollar amount; None where the cell is blank."""
    text = (text or "").strip()
    return int(text) if text else None


def primary_schedule(gov, cfg: dict) -> dict | None:
    """The book's schedule for the primary fund that prints a uses page: the two-page comparison."""
    for sched in cfg.get("schedules") or []:
        if sched.get("uses_page") and sched.get("fund") == gov.primary_fund:
            return sched
    return None


def build_audited(gov, processed: Path, docs, org: dict) -> dict | None:
    """The `audited` block for one government, or None when the feature is off or nothing is read yet."""
    if gov["features"].get("audited") == "off":
        return None
    configs = gov.books_by(FAMILY, "fiscal_year")   # {year: book config}, in year order
    csvs = audit_years(processed)                   # {year: actuals_acfr_<year>.csv}
    books = {y: (cfg, primary_schedule(gov, cfg)) for y, cfg in configs.items() if y in csvs}
    books = {y: v for y, v in books.items() if v[1]}
    if not books:
        return None
    labels = gov["display"].get("audited")
    if labels is None:
        sys.exit(f"{govconfig.rel(gov.path('government.yaml'))}: display.audited is missing (the labels and "
                 "note the audited section shows)")
    line_file = gov.mapping / "audit_lines.csv"
    if not line_file.exists():
        sys.exit(f"{govconfig.rel(line_file)}: missing (the audit line to org code crosswalk)")
    mapping = load_mapping(line_file)
    fund = gov.primary_fund

    sources: list[dict] = []
    lines: list[dict] = []
    for year in sorted(books):
        cfg, sched = books[year]
        doc = docs(cfg["source_doc"])
        sources.append({"year": year, "doc": doc, "file": cfg["source_doc"],
                        "url": cfg.get("url"), "title": cfg.get("title")})
        for r in read_rows(csvs[year]):
            if r["fund"] != sched["fund"]:
                continue
            item = {"year": year, "section": r["section"], "row_type": r["row_type"],
                    "heading": r["heading"], "line": r["line"],
                    "o": amount(r["original"]), "f": amount(r["final"]),
                    "a": amount(r["actual"]), "var": amount(r["variance"]),
                    "doc": doc, "p": int(r["source_page"])}
            if r["section"] in LINE_SECTIONS and r["row_type"] == "line":
                key = (r["heading"], r["line"])
                hand = [h for _n, h in mapping.get(key, []) if applies(h, year)]
                if len(hand) != 1:
                    sys.exit(f"{govconfig.rel(line_file)}: {year} printed line {key!r} matches {len(hand)} "
                             "rows (it needs exactly one)")
                codes = codes_of(hand[0])
                unknown = sorted(c for c in codes if c not in (org.get("codes") or {}))
                if unknown:
                    sys.exit(f"{govconfig.rel(line_file)}: {year} line {key[1]!r}: org code(s) "
                             f"{', '.join(unknown)} have no unit in budget.json org.codes")
                item["codes"] = codes
                item["units"] = sorted({org["codes"][c] for c in codes})
            lines.append(item)

    balance: list[dict] = []
    path = processed / BALANCE_FILE
    if path.exists():
        for r in read_rows(path):
            if r["group"] != fund:
                continue
            balance.append({"year": int(r["fiscal_year"]), "line": r["line"], "v": amount(r["amount"]),
                            "doc": docs(r["source_doc"]), "p": int(r["source_page"]),
                            "total": r["line"] == BALANCE_TOTAL_LINE})

    return {"fund": fund, "basis": "budgetary", "years": sorted(books),
            "labels": {"schedule_label": labels["schedule_label"], "balance_label": labels["balance_label"]},
            "note": list(labels["note"]), "sources": sources, "lines": lines, "balance": balance}
