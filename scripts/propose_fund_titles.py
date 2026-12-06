#!/usr/bin/env python3
"""Propose a book's `fund_titles` map: which fund name the site uses for the title a report prints.

Usage:
  python scripts/propose_fund_titles.py [--gov <id>] [--book <stem>]

Every report of a book read by the variance_rows family prints a fund title and that fund's totals for its two years.
The book YAML's `fund_titles` says which fund name the rest of the site uses for each printed title. This script
proposes that map: it matches each printed title's older-year total against the fund totals of the newest detailed
book printing that year (line_items_<book>.csv, summed by fund and side; the fund names come from mapping/funds.csv),
and prints the YAML lines to paste in, the figures behind each match, and whether the book's map already says the same.

A title whose total matches no fund, or more than one, is printed with the reason and no YAML line: the map is the
person's decision. The two figures are compared at the nearest thousand dollars, because a report's printed Grand
Total can be a few dollars off the detailed book's line sum (the County's General Fund expense report prints 10 less
for 2026) and fund totals are millions apart.

This is a review aid for writing a book YAML, like the detect_*.py scripts: it reads the PDF through the book's own
reader (extract_variance.read_book), so it is run by hand next to the PDF, not in CI, and it writes nothing.
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import govconfig  # noqa: E402
import extract_variance  # noqa: E402
from govconfig import ConfigError  # noqa: E402

FAMILY = "variance_rows"
DETAILED = "xposition_rows"        # the detailed budget books whose per-fund totals the reports restate
YEAR_PREFIX = "budget_"            # a printed column of line_items_<book>.csv
MATCH_AT = -3                      # compare totals at the nearest thousand dollars


def _money(text) -> float:
    text = (text or "").strip()
    return float(text) if text else 0.0


def _detailed_books(gov) -> list[dict]:
    """The government's books with printed line items, oldest first."""
    out = []
    for stem, cfg in govconfig.load_books(gov.id).items():
        path = gov.processed / f"line_items_{stem}.csv"
        if not path.exists():
            continue
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            columns = [c for c in (reader.fieldnames or []) if c.startswith(YEAR_PREFIX)]
            rows = list(reader)
        years = sorted(int(c[len(YEAR_PREFIX):]) for c in columns if c[len(YEAR_PREFIX):].isdigit())
        if len(years) < 2 or not rows:
            continue
        out.append({"doc": cfg["source_doc"], "book_year": int(cfg.get("book_year") or years[-1]),
                    "years": years, "rows": rows, "funds": sorted({(r.get("fund") or "").strip() for r in rows})})
    return sorted(out, key=lambda b: (b["book_year"], b["doc"]))


def _fund_names(gov) -> dict[str, str]:
    """{the code the line items print: the government's fund name}, from mapping/funds.csv."""
    path = gov.mapping / "funds.csv"
    if not path.exists():
        return {}
    with path.open(newline="", encoding="utf-8") as f:
        return {(r.get("code_prefix") or "").strip(): r["name"].strip() for r in csv.DictReader(f)}


def _totals(book: dict, year: int) -> dict[tuple[str, str], float]:
    """{(fund code, side): amount} for one printed column."""
    out = defaultdict(float)
    for r in book["rows"]:
        out[((r.get("fund") or "").strip(), (r.get("side") or "").strip())] += _money(r.get(YEAR_PREFIX + str(year)))
    return dict(out)


def _printed(path: Path) -> list[dict]:
    """The reports' printed fund titles in printed order, each with {side: the older year's printed Grand Total}."""
    titles: dict[str, dict] = {}
    for block in extract_variance.read_book(path):
        total = next((i for i in block["items"] if i["code"] == "Grand Total"), None)
        if total is None:
            continue
        side = "revenue" if block["side"] == "Revenues" else "expense"
        entry = titles.setdefault(block["fund_title"],
                                  {"title": block["fund_title"], "year": block["year0"], "amounts": {}})
        entry["amounts"].setdefault(side, set()).add(total["amounts"][0])
    return list(titles.values())


def propose(cfg: dict, gov) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(YAML lines, notes) for one book: [(title, fund name, the figures behind the match)]."""
    path = gov.source_path(cfg["source_doc"])
    if not path.exists():
        return [], [f"{cfg['source_doc']}: no PDF at {govconfig.rel(path)}"]
    return propose_pdf(path, gov)


def propose_pdf(path: Path, gov) -> tuple[list[tuple[str, str, str]], list[str]]:
    """(YAML lines, notes) for the reports in one PDF, with or without a book YAML (`detect` drafts `fund_titles`
    from it for a new PDF): [(title, fund name, the figures behind the match)]."""
    books = _detailed_books(gov)
    names = _fund_names(gov)
    lines, notes = [], []
    for printed in _printed(path):
        year = printed["year"]
        amounts = {side: sorted(v) for side, v in printed["amounts"].items()}
        if any(len(v) > 1 for v in amounts.values()):
            notes.append(f"{printed['title']}: the reports print two different {year} totals for one side "
                         f"({amounts}); not proposed")
            continue
        book = next((b for b in reversed(books) if year in b["years"]), None)
        if book is None:
            notes.append(f"{printed['title']}: no detailed book prints {year}")
            continue
        totals = _totals(book, year)
        scored = []
        for code in {c for c, _side in totals}:
            matched = [side for side in sorted(amounts)
                       if round(totals.get((code, side), 0.0), MATCH_AT) == round(amounts[side][0], MATCH_AT)]
            if matched:
                scored.append((len(matched), code, matched))
        best = max((n for n, _code, _m in scored), default=0)
        top = [(code, matched) for n, code, matched in scored if n == best]
        if best == 0 or len(top) != 1:
            seen = ", ".join(f"{names.get(code) or code} ({len(m)} of {len(amounts)} sides)" for _n, code, m in scored)
            notes.append(f"{printed['title']}: {len(top)} of the funds of {book['doc']} match its {year} totals "
                         f"{ {s: v[0] for s, v in amounts.items()} } at the nearest thousand "
                         f"({seen or 'none matched'}); not proposed")
            continue
        code, matched = top[0]
        figures = "; ".join(f"{side} {amounts[side][0]:,.0f} vs {totals.get((code, side), 0.0):,.0f}"
                            f"{'' if side in matched else ', the one side that differs'}"
                            for side in sorted(amounts))
        lines.append((printed["title"], names.get(code) or code, f"{year} in {book['doc']}: {figures}"))
    return lines, notes


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--gov", help="government id (default: the one government with %s books)" % FAMILY)
    ap.add_argument("--book", help="only this book (its YAML's file name without .yaml)")
    args = ap.parse_args(argv)
    status = 0
    try:
        gov = govconfig.government_for_family(args.gov, FAMILY)
        books = gov.books_of(FAMILY)
        if args.book:
            books = {k: v for k, v in books.items() if k == args.book}
            if not books:
                raise ConfigError(f"{gov.id}: no {FAMILY} book named {args.book!r}")
        for stem, cfg in sorted(books.items(), key=lambda kv: str(kv[1].get("budget_year")) + kv[0]):
            lines, notes = propose(cfg, gov)
            print(f"{cfg['source_doc']} (fund_titles):")
            if not lines:
                print("  no titles matched")
            else:
                print("fund_titles:")
                for title, fund, _figures in lines:
                    print(f"  {title}: {fund}")
                print("how each was matched:")
                for title, fund, figures in lines:
                    print(f"  {title} -> {fund}: {figures}")
                said = {k.strip(): (v or "").strip() for k, v in (cfg.get("fund_titles") or {}).items()}
                proposed = {t: f for t, f, _ in lines}
                if said == proposed:
                    print("the book YAML says the same")
                else:
                    print("the book YAML differs:")
                    for title in sorted(set(said) | set(proposed)):
                        if said.get(title) != proposed.get(title):
                            print(f"  {title}: YAML says {said.get(title)!r}, the totals say {proposed.get(title)!r}")
            for note in notes:
                print(f"  {note}")
            print()
    except ConfigError as e:
        print("\n".join(e.problems) if getattr(e, "problems", None) else str(e), file=sys.stderr)
        return 1
    return status


if __name__ == "__main__":
    sys.exit(main())
