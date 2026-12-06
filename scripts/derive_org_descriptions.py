"""Drafter for content/org_descriptions.csv of a government whose budget book opens each department with a summary
page (scripts/derive.py protocol).

Source: the book's summary pages as read by scripts/extract_org_descriptions.py (<processed_dir>/org_descriptions_<book
stem>.csv: source_doc, page, end_page, heading, text), the department list `org.units` (its `department_code`,
`department`, `department_page`, `source_doc` and `descriptions` columns) and the book's YAML (`pages.descriptions` is
what makes a book a description source; `org.descriptions_pdf` names it).

    id           the id the department list already names under `descriptions` (a person decides which departments show
                 text); a department with no id is drafted only when a summary names its code in its heading, as
                 <code lowercased>-<department name as a slug>
    level        1 (a summary has one level)
    parent       blank (optional)
    heading      the summary's department line as printed
    source_page  the summary's first page
    text         the first section under the summary's metadata block (mission statement, else summary)

Which summary is a department's: the one whose heading names its code; else the one that ends on the page before the
department's account table (`department_page`), when that summary prints a single department. A department no summary
can be matched to gets a row with blank cells, listed under "fill manually". Only the first id of a department is
drafted when it names several, and `[n]` narrowing is ignored. Reads data/processed and config only.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import govconfig

CLAIMS = "content/org_descriptions.csv"
KEY = ("id",)
COLUMNS = ["id", "level", "parent", "heading", "source_page", "text"]
OPTIONAL = ("parent",)
UNIT_COLUMNS = ("department_code", "department", "department_page", "descriptions")


def _units(gov) -> tuple[Path, list[dict]]:
    path = gov.path((gov.get("org") or {}).get("units", ""))
    if not path.is_file():
        return path, []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not set(UNIT_COLUMNS) <= set(reader.fieldnames or []):
            return path, []
        return path, list(reader)


def _book(gov) -> dict | None:
    """The config of the book the descriptions PDF is, when that book names summary pages."""
    org = gov.get("org") or {}
    pdf = org.get("descriptions_pdf")
    for cfg in govconfig.load_books(gov.id).values():
        if cfg.get("source_doc") == pdf and (cfg.get("pages") or {}).get("descriptions"):
            return cfg
    return None


def applies(gov) -> bool:
    org = gov.get("org") or {}
    return bool(org.get("descriptions") and org.get("descriptions_pdf") and _book(gov) and _units(gov)[1])


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("&", " and ")).strip("-")


def _summaries(gov, cfg: dict) -> list[dict]:
    """[{page, end_page, headings: [...], text}] in book order, from the reader's CSV."""
    stem = Path(cfg["source_doc"]).stem
    path = gov.processed / f"org_descriptions_{stem}.csv"
    if not path.exists():
        return []
    out: dict[tuple[int, int], dict] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            key = (int(r["page"]), int(r["end_page"]))
            s = out.setdefault(key, {"page": key[0], "end_page": key[1], "headings": [], "text": r["text"]})
            s["headings"].append(r["heading"])
    return list(out.values())


def _names(heading: str, code: str) -> bool:
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(code)}(?![A-Za-z0-9])", heading, re.I) is not None


def _match(unit: dict, summaries: list[dict], codes: list[str]):
    """(summary, heading) for a department, or None."""
    code = unit["department_code"].strip()
    for s in summaries:
        for h in s["headings"]:
            if code and _names(h, code):
                return s, h
    page = unit["department_page"].strip()
    if page.isdigit():
        for s in summaries:
            if s["end_page"] + 1 == int(page) and len(s["headings"]) == 1 \
                    and not any(_names(s["headings"][0], c) for c in codes if c != code):
                return s, s["headings"][0]
    return None


def generate(gov) -> list[dict]:
    cfg = _book(gov)
    _, units = _units(gov)
    summaries = _summaries(gov, cfg)
    codes = [u["department_code"].strip() for u in units]
    rows = []
    for u in units:
        ids = [re.sub(r"\[.*?\]$", "", i.strip()) for i in u["descriptions"].split(";") if i.strip()]
        in_book = not u.get("source_doc") or u["source_doc"].strip() == cfg["source_doc"]
        found = _match(u, summaries, codes) if in_book else None
        if ids:
            rid = ids[0]
        elif found and _names(found[1], u["department_code"].strip()):
            rid = f"{u['department_code'].strip().lower()}-{_slug(u['department'])}"
        else:
            continue
        s, h = found if found else (None, "")
        rows.append({"id": rid, "level": "1", "parent": "", "heading": h,
                     "source_page": str(s["page"]) if s else "", "text": s["text"] if s else ""})
    return rows
