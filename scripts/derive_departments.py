"""Drafter for mapping/departments.csv of a government whose budget books print department-coded line items
(scripts/derive.py protocol).

Source: the books' line-item output (<processed_dir>/line_items_<book stem>.csv), their line-by-line checks
(validation_<book stem>.csv) and the department-level summary reports (summaries_<route>.csv). The newest book that
prints a department code wins.

    department_code   the code the newest book prints
    department        that book's printed name, in its own words (the hand file keeps the printed name; the site
                      drops a leading "Department of" itself, govconfig.display_department)
    group_letter      the code's first character
    group             blank: the group names are authored, printed in no book
    book_section      blank: no processed file carries the book's section name
    section_page      blank: no processed file carries a section's page
    department_page   the first page of that book's own pages for the department (its line-by-line page checks);
                      blank when the book prints no such page, or when the newest book printing the code has none
    source_doc        that book's PDF
    descriptions      blank: which description blocks (ids into the government's description file) a department
                      shows is a person's choice

A department that only the newest reports print (a department-level report, no line items) is drafted from those
reports instead: its printed name, that report's document and page; its group and description are left to the person.
Reads data/processed and config only.
"""
from __future__ import annotations

import csv
from pathlib import Path

CLAIMS = "mapping/departments.csv"
KEY = ("department_code",)
COLUMNS = ["department_code", "department", "group_letter", "group", "book_section", "section_page",
           "department_page", "source_doc", "descriptions"]
OPTIONAL = ("descriptions",)   # a department with no printed description shows none
FAMILY = "xposition_rows"                      # the layout family whose output carries department codes per line
PAGE_CHECKS = ("department page line", "department page total")


def applies(gov) -> bool:
    """True when the government has books of the family that prints department-coded line items."""
    return bool(gov.books_of(FAMILY))


def _rows(path: Path) -> list[dict]:
    """A processed CSV's rows, or none when the extractor has not written it."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _year(value) -> int:
    """A printed year as an integer for ordering; anything unreadable sorts oldest."""
    text = str(value or "").strip()
    return int(text) if text.isdigit() else 0


def _department_pages(checks: Path) -> dict[str, int]:
    """Each department's own page in one book: the first of the pages its lines and totals are printed on.

    The book's checks label a department page row with the department code first ("<code> <account>", "<code> revenue
    total"), so the code is the label's first word; a department whose rows spill onto a second page keeps the first.
    """
    pages: dict[str, int] = {}
    for r in _rows(checks):
        if r.get("check") not in PAGE_CHECKS:
            continue
        code = (r.get("label") or "").split(" ", 1)[0].strip()
        page = (r.get("source_page") or "").strip()
        if code and page.isdigit():
            pages[code] = min(pages.get(code, int(page)), int(page))
    return pages


def _printed_departments(items: Path) -> dict[str, str]:
    """The department codes one book prints, in the order it first prints them, with that book's printed name."""
    out: dict[str, str] = {}
    for r in _rows(items):
        code = (r.get("department_code") or "").strip()
        name = (r.get("department") or "").strip()
        if code and name and code not in out:
            out[code] = name
    return out


def generate(gov) -> list[dict]:
    rows: dict[str, dict] = {}
    line_books = sorted([b for b in gov.books_by_year_and_file(FAMILY, "book_year").values()
                         if (gov.processed / f"line_items_{Path(b['source_doc']).stem}.csv").exists()],
                        key=lambda b: (b["book_year"], b["source_doc"]), reverse=True)
    # A code's page: its own page in the newest budget book that has department page checks. The 2017-2022
    # take-away reports have no department pages; a code only they print gets the first page of its lines in the
    # newest report that prints it. A code a budget book prints but without a page check stays blank for a person.
    newest_page: dict[str, tuple[str, str]] = {}
    budgeted: set[str] = set()
    report_books = []
    for book in line_books:
        stem = Path(book["source_doc"]).stem
        pages = _department_pages(gov.processed / f"validation_{stem}.csv")
        if not pages:
            report_books.append(book)
            continue
        budgeted |= set(_printed_departments(gov.processed / f"line_items_{stem}.csv"))
        for code, page in pages.items():
            newest_page.setdefault(code, (book["source_doc"], str(page)))
    for book in report_books:
        stem = Path(book["source_doc"]).stem
        first: dict[str, int] = {}
        for r in _rows(gov.processed / f"line_items_{stem}.csv"):
            code, page = (r.get("department_code") or "").strip(), (r.get("source_page") or "").strip()
            if code and page.isdigit():
                first[code] = min(first.get(code, int(page)), int(page))
        for code, page in first.items():
            if code not in budgeted:
                newest_page.setdefault(code, (book["source_doc"], str(page)))
    # The department list, oldest first; the newest printing wins.
    for book in line_books:
        doc = book["source_doc"]
        stem = Path(doc).stem
        for code, name in _printed_departments(gov.processed / f"line_items_{stem}.csv").items():
            if code in rows:                   # an older book: the newest printing of the code wins
                continue
            page_doc, page = newest_page.get(code, (doc, ""))
            rows[code] = {
                "department_code": code, "department": name, "group_letter": code[:1],
                "group": "", "book_section": "", "section_page": "",
                "department_page": page,
                "source_doc": page_doc, "descriptions": "",
            }
    reports = sorted(_rows(gov.processed / f"summaries_{gov['route']}.csv"),
                     key=lambda r: _year(r.get("budget_year")), reverse=True)
    for r in reports:
        code = (r.get("code") or "").strip()
        name = (r.get("name") or "").strip()
        if r.get("level") != "department" or not code or not name or code in rows:
            continue
        rows[code] = {
            "department_code": code, "department": name, "group_letter": code[:1],
            "group": "", "book_section": "", "section_page": "",
            "department_page": (r.get("source_page") or "").strip(),
            "source_doc": (r.get("source_doc") or "").strip(), "descriptions": "",
        }
    return list(rows.values())
