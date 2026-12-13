#!/usr/bin/env python3
"""Detect C: the government's name, kind and budget year from the cover, the account-code shapes, and a draft book.

Loaded by `budget.py detect`. For one PDF it:
  1. reads the layout with detect_columns (column headers, layout family, page ranges, staffing row);
  2. reads the cover pages (before the first line-item page) for the government's name and kind, the budget year
     and the document title;
  3. reads every line-item row (org code + object code) outside the staffing pages, and derives the account-code
     pattern from the most common token shapes;
  4. writes governments/<id>/books/<stem>.yaml with status: draft, the keys ingest.infer_config writes (layout_family,
     reading, source, _generated, _review_notes, funds and department maps copied from the newest reviewed book via
     ingest._newest_layout_config), plus entity, title, kind, pages and what it found on the cover. A book of a family
     read by x-position (its FAMILY_SIGNATURES entry has `line_items`) gets the keys that family's reviewed books carry
     instead: entity, book_year, years, pages and, when scanned, ocr (`draft_report_book`); steps 3 and 5 do not apply.
     A uniform form (its entry has `form`, e.g. pde2028) gets the entity and title the form prints, book_year, years,
     its one column (year + figure) and the page of each section (`draft_form_book`); steps 3 and 5 do not apply.
     A book of per-fund reports (its entry has `reports`, e.g. variance_rows) gets folder, title, book year, years, the
     report pages and `fund_titles` (printed fund title -> the fund the site uses, joined by propose_fund_titles
     against the totals already processed); a one-page resolution (its entry has `resolution`) gets folder, the
     resolution number, budget year, title, page and, for a proposal, edition (`draft_variance_book`,
     `draft_resolution_book`). Neither prints a url, so neither draft has one; steps 3 and 5 do not apply.
     A book printed from a spreadsheet gets `reading: char_rows` and `amount_columns` (detect_columns._reading); a
     book with one column layout gets its columns under `line_items.columns`, as the reviewed books write them;
  5. appends each account code that the government's mapping files cannot place to review/review_queue.csv, as a
     status: review row (mapping CSVs keep their headers).

Nothing here names a government, year, fund or account code: the cover words come from the PDF, the mapping from
the government's own files. An existing book YAML is never overwritten (a reviewed book is replaced only by a person).

    python scripts/detect_cover.py <pdf> [--gov ID] [--source text|ocr] [--out-dir DIR] [--queue FILE]
"""

import argparse
import csv
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import detect_columns as dc
import govconfig

COVER_MAX_PAGES = 4           # the cover, title and contents pages: never read past this (or the first line-item page)
SHAPE_MIN_SHARE = 0.05        # an org-code length or object-code kind carrying at least this share joins the pattern
QUEUE_NAME = "review_queue.csv"
QUEUE_HEADER = ["status", "source_doc", "account_code", "org_code", "object_code", "account_name", "rows", "pages",
                "evidence"]

RE_ORG = re.compile(r"^\d{7,9}$")
RE_OBJ = re.compile(r"^(?:\d{6}|TBD)$")
RE_AMOUNT = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?\)?$")
# "City of Lancaster, PA" / "COUNTY OF LANCASTER" on a line of its own (the kind word is read, not assumed)
RE_GOV = re.compile(r"\b(City|County|Borough|Township|Town)\s+of\s+([A-Za-z][A-Za-z .'&-]*[A-Za-z])\s*"
                    r"(?:,\s*(PA|Pennsylvania)\b.*)?$", re.I)
RE_SCHOOL = re.compile(r"^([A-Za-z][A-Za-z .'&-]*?)\s+School\s+District\s*(?:,\s*(PA|Pennsylvania)\b.*)?$", re.I)
RE_SCHOOL_OF = re.compile(r"^School\s+District\s+of\s+([A-Za-z][A-Za-z .'&-]*[A-Za-z])\s*(?:,\s*(PA|Pennsylvania)\b.*)?$",
                          re.I)
KIND_WORDS = {"city": "city", "county": "county", "borough": "borough", "township": "township", "town": "town"}
# (pattern, weight): a printed "FISCAL YEAR 2027" counts double a "2027 ... BUDGET" title line
RE_BUDGET_YEAR = [
    (re.compile(r"\bFISCAL\s+YEAR\s+(20\d\d)\b", re.I), 2),
    (re.compile(r"\b(20\d\d)\b(?:\s+[A-Za-z'’-]+){0,4}?\s+BUDGET\b", re.I), 1),
    (re.compile(r"\bBUDGET\s+(?:FOR\s+)?(20\d\d)\b", re.I), 1),
]


# --------------------------------------------------------------------------
# Reading the PDF (one pass over the cover and the line-item rows)
# --------------------------------------------------------------------------

def _expand(spec):
    """Page ranges as written in a book (`[3, 5]`, `9`) -> a set of page numbers."""
    out = set()
    for p in spec or []:
        if isinstance(p, list):
            out.update(range(p[0], p[1] + 1))
        else:
            out.add(p)
    return out


def _code_of(line):
    """(org code, object code, account name) when the line starts with an org code and an object code, else None."""
    words = [w.text for w in line.words]
    if len(words) < 2 or not RE_ORG.match(words[0]) or not RE_OBJ.match(words[1]):
        return None
    name = []
    for t in words[2:]:
        if RE_AMOUNT.match(t):
            break
        name.append(t)
    return words[0], words[1], " ".join(name)


def scan_pdf(pdf_path, source, staffing_pages):
    """-> (cover_lines [(page, text)], code_rows [(page, org, obj, name)]).

    Cover lines run from page 1 to the first page with a coded row (or COVER_MAX_PAGES). Code rows skip the staffing
    pages, whose rows repeat the line items' codes."""
    cover, rows, cover_open = [], [], True
    for page_no, lines, _unit in dc._pages(pdf_path, source):
        if cover_open:
            if page_no > COVER_MAX_PAGES or any(_code_of(l) for l in lines):
                cover_open = False
            else:
                cover.extend((page_no, l.text.strip()) for l in lines if l.text.strip())
        if page_no in staffing_pages:
            continue
        for l in lines:
            found = _code_of(l)
            if found:
                rows.append((page_no, *found))
    return cover, rows


# --------------------------------------------------------------------------
# The cover: government name and kind, budget year, title
# --------------------------------------------------------------------------

def _title_case(name):
    return " ".join(w[:1].upper() + w[1:].lower() if w.isupper() else w for w in name.split())


def read_cover(cover_lines):
    """Government name/kind, budget year (vote over the cover's year phrases) and the title line, with evidence."""
    out = {"government": None, "government_evidence": None, "budget_year": None, "votes": {}, "title": None,
           "projection_word": False}
    for page, text in cover_lines:
        s = text.strip()
        if out["government"] is None:
            m = RE_GOV.search(s)
            if m:
                name = _title_case(m.group(2))
                state = f", {m.group(3)}" if m.group(3) else ""        # the state suffix as the cover prints it
                out["government"] = {"kind": KIND_WORDS[m.group(1).lower()],
                                     "name": f"{m.group(1).title()} of {name}{state}"}
                out["government_evidence"] = f"page {page}: {s!r}"
            else:
                m = RE_SCHOOL.search(s) or RE_SCHOOL_OF.search(s)
                if m:
                    state = f", {m.group(2)}" if m.group(2) else ""
                    out["government"] = {"kind": "school_district",
                                         "name": f"{_title_case(m.group(1))} School District{state}"}
                    out["government_evidence"] = f"page {page}: {s!r}"
        for pattern, weight in RE_BUDGET_YEAR:
            for y in pattern.findall(s):
                out["votes"][int(y)] = out["votes"].get(int(y), 0) + weight
        if out["title"] is None and re.search(r"\b(BUDGET|PROJECTIONS?)\b", s, re.I) and len(s) <= 120 \
                and not re.search(r"\bpage\b", s, re.I):
            out["title"] = s
            out["projection_word"] = bool(re.search(r"\bPROJECTIONS?\b", s, re.I))
    if out["votes"]:
        # most weight; ties go to the later year (a cover that also quotes the prior year's budget)
        out["budget_year"] = max(out["votes"], key=lambda y: (out["votes"][y], y))
    return out


# --------------------------------------------------------------------------
# Account codes: the pattern from the token shapes, and the codes the mapping cannot place
# --------------------------------------------------------------------------

def code_pattern(rows):
    """Account-code shapes (org-code digits x object kind) and the pattern built from the common ones."""
    shapes = Counter((len(org), obj == "TBD") for _, org, obj, _ in rows)
    total = sum(shapes.values())
    listed = []
    for (n, tbd), k in shapes.most_common():
        listed.append({"org_digits": n, "object": "TBD or 6 digits" if tbd else "6 digits",
                       "rows": k, "share": round(k / total, 4) if total else 0})
    common = [(n, tbd) for (n, tbd), k in shapes.items() if total and k / total >= SHAPE_MIN_SHARE]
    org_lens = sorted({n for n, _ in common})
    org_part = "(?:" + "|".join(f"\\d{{{n}}}" for n in org_lens) + ")" if org_lens else "\\d{7,9}"
    obj_part = "(?:\\d{6}|TBD)" if any(t for _, t in common) else "\\d{6}"
    pattern = f"^{org_part}\\s+{obj_part}\\b"
    rx = re.compile(pattern)
    matched = sum(bool(rx.match(f"{org} {obj}")) for _, org, obj, _ in rows)
    dominant = listed[0] if listed else None
    return {"pattern": pattern,
            "dominant": (f"{dominant['org_digits']}-digit org code, {dominant['object']} object code"
                         if dominant else None),
            "shapes": listed, "rows": total, "rows_matching_pattern": matched,
            "distinct_codes": len({(org, obj) for _, org, obj, _ in rows})}


def load_mapping(gov):
    """What the government's own mapping files place: org codes, fund code prefixes, department prefixes."""
    known_orgs, fund_prefixes = set(), []
    org_file = gov.mapping / "org_structure.csv"
    if org_file.exists():
        with open(org_file, newline="", encoding="utf-8") as f:
            known_orgs = {r["org_code"].strip() for r in csv.DictReader(f) if r.get("org_code", "").strip()}
    funds_file = gov.mapping / "funds.csv"
    if funds_file.exists():
        with open(funds_file, newline="", encoding="utf-8") as f:
            fund_prefixes = [r["code_prefix"].strip() for r in csv.DictReader(f) if r.get("code_prefix", "").strip()]
    return known_orgs, fund_prefixes


def placed(org, known_orgs, fund_prefixes, dept_prefixes):
    """A code is placed when its org code is listed, a fund's prefix starts it, or a General Fund department prefix
    (the first two digits of a 7-digit code) covers it."""
    if org in known_orgs:
        return True
    if any(org.startswith(p) for p in fund_prefixes):
        return True
    return len(org) == 7 and org[:2] in dept_prefixes


def unplaced_codes(rows, known_orgs, fund_prefixes, dept_prefixes):
    """Distinct account codes (org-object) the mapping cannot place, with their rows, pages and a sample name."""
    found = {}
    for page, org, obj, name in rows:
        if placed(org, known_orgs, fund_prefixes, dept_prefixes):
            continue
        key = f"{org}-{obj}"
        rec = found.setdefault(key, {"account_code": key, "org_code": org, "object_code": obj, "account_name": "",
                                     "rows": 0, "pages": set()})
        rec["rows"] += 1
        rec["pages"].add(page)
        if not rec["account_name"] and name:
            rec["account_name"] = name
    return [found[k] for k in sorted(found)]


def _page_list(pages):
    pages = sorted(pages)
    shown = ", ".join(str(p) for p in pages[:12])
    return shown + (", ..." if len(pages) > 12 else "")


# --------------------------------------------------------------------------
# The draft book and the review queue
# --------------------------------------------------------------------------

def _layouts(result):
    """detect_columns' layouts in the shape infer_config writes (header regex, fiscal_year, figure)."""
    out = []
    for lay in result["layouts"]:
        out.append({"name": lay["name"], "pages_seen": lay["pages_seen"], "example_page": lay["example_page"],
                    "columns": [{"header": c["header"], "fiscal_year": c["fiscal_year"], "figure": c["figure"]}
                                for c in lay["columns"]],
                    "header_last_line": lay["header_last_line"]})
    return out


FUND_PREFIX_DIGITS = 3      # a fund's code prefix, as in funds.csv / the book's `funds` map (e.g. 560)
DEPT_PREFIX_DIGITS = 2      # a `general_fund_departments` key: the first two digits of a 7-digit org code


def _template_from_codes(rows, notes):
    """Fund and department maps for a government with no reviewed book: keys from the org codes detected in the PDF,
    values are placeholders a person must name. 7-digit org codes are General Fund departments, others funds."""
    funds, depts = {}, {}
    for _, org, _obj, _name in rows:
        if len(org) == 7:
            depts.setdefault(org[:DEPT_PREFIX_DIGITS], f"REVIEW: department {org[:DEPT_PREFIX_DIGITS]}")
        elif len(org) >= FUND_PREFIX_DIGITS:
            funds.setdefault(org[:FUND_PREFIX_DIGITS], f"REVIEW: fund {org[:FUND_PREFIX_DIGITS]}")
    notes.append(f"no reviewed book to copy maps from: {len(depts)} general_fund_departments prefix(es) and "
                 f"{len(funds)} fund prefix(es) were taken from the account codes; every name is a REVIEW "
                 f"placeholder to replace from the printed budget")
    return {"funds": dict(sorted(funds.items())), "general_fund_departments": dict(sorted(depts.items())),
            "other_fund_department": "REVIEW: department the other funds belong to",
            "source_doc": "the account codes in this PDF"}


def _template_of(gov, rows, notes):
    return dc._newest_layout_config(gov) or _template_from_codes(rows, notes)


def draft_book(pdf_path, source, gov, result, cover, pattern, unplaced, rows=()):
    """The book YAML as a dict (status: draft), before any file is written."""
    notes = list(result["notes"])
    layouts = _layouts(result)
    main = layouts[0]
    col_years = [c["fiscal_year"] for c in main["columns"] if c["figure"] == "proposed"]
    col_budget = max(col_years, default=max(c["fiscal_year"] for c in main["columns"]))
    by = cover["budget_year"] or col_budget
    if cover["budget_year"] and cover["budget_year"] != col_budget:
        notes.append(f"budget year {cover['budget_year']} from the cover differs from the newest proposed column "
                     f"({col_budget}); the cover year is used. Check both.")
    if cover["budget_year"] is None:
        notes.append(f"no budget year on the cover; {by} taken from the newest proposed column")
    family = result["layout_family"]
    if family is None:
        family = dc.LINEITEM_FAMILY
        notes.append("no layout family signature met; lineitem_columns assumed because line-item headers were found")
    kind = "projection" if family == "projection_book" else "budget"
    if cover["projection_word"] and kind == "budget":
        notes.append("the cover says PROJECTION but the layout is a budget layout; check the kind")
    row = result["staffing"]["row"] if result["staffing"] else None
    if row is None:
        notes.append("no staffing header found; staffing.row is a guess")
        row = ["title", "count", "salary"]
    elif "ft_pt" not in row:
        notes.append(f"staffing.row {row} has no ft_pt field; check the staffing header")
    for u in result["unplaced"]:
        notes.append(f"NOT PLACED: {u.get('what', 'column')} {u.get('text', '')!r} ({u.get('reason', '')}) "
                     f"pages {u.get('pages', [])[:8]}")
    if unplaced:
        notes.append(f"{len(unplaced)} account code(s) not placed by mapping/org_structure.csv, funds.csv or the "
                     f"general_fund_departments prefixes; see review/{QUEUE_NAME}")
    if cover["government"] is None:
        notes.append("no 'City/County/... of <name>' or '<name> School District' line on the cover; entity not set")
    if cover["title"] is None:
        notes.append("no title line with BUDGET or PROJECTION on the cover; title not set")
    template = _template_of(gov, rows, notes)
    cfg = {
        "status": "draft",
        "_generated": (f"Written by scripts/detect_cover.py on {date.today()} from the PDF's column headers, cover and "
                       f"account codes. REVIEW BEFORE TRUSTING: check each column's fiscal_year/figure against the "
                       f"printed header, the staffing row order, the entity, kind and budget year against the cover, "
                       f"and the fund/department maps (copied from {template['source_doc']}). Set status: reviewed "
                       f"once checked."),
        "_review_notes": notes,
        "source_doc": Path(pdf_path).name,
        "layout_family": family,
        "kind": kind,
    }
    if cover["government"]:
        cfg["entity"] = cover["government"]["name"]
    if cover["title"]:
        cfg["title"] = cover["title"]
    cfg.update({
        "reading": result.get("reading") or "word_boxes",
        "source": source,
        "budget_year": by,
    })
    columns = main["columns"]
    if cfg["reading"] == "char_rows":
        # a spreadsheet print is read by drawing order with one list of amount columns, not by layouts of headers
        notes.append("reading char_rows: amount_columns are the first layout's columns, in printed order; note_fonts "
                     "(the fonts of the explanatory notes) and any staffing column beyond the first are not drafted")
        cfg["amount_columns"] = [{"fiscal_year": c["fiscal_year"], "figure": c["figure"]} for c in columns]
        if len(layouts) > 1:
            notes.append(f"{len(layouts)} layouts were found; amount_columns holds the first: check the others")
    elif len(layouts) == 1:
        # one layout: the columns sit directly under line_items (the layouts list is for several)
        cfg["line_items"] = {"columns": columns, "header_last_line": main["header_last_line"],
                             "total_prefix": "^TOTAL\\b\\s*[-_]?\\s*", "inherit_header": bool(result["inherit_header"])}
    else:
        cfg["line_items"] = {"layouts": layouts, "total_prefix": "^TOTAL\\b\\s*[-_]?\\s*",
                             "inherit_header": bool(result["inherit_header"])}
    cfg.update({
        "staffing": {"columns": [{"fiscal_year": by, "figure": "proposed"}], "row": row},
        "funds": template.get("funds", {}),
        "general_fund_departments": template.get("general_fund_departments", {}),
        "general_fund_department_overrides": template.get("general_fund_department_overrides", {}),
    })
    if template.get("other_fund_department"):
        cfg["other_fund_department"] = template["other_fund_department"]
    if result["pages"]:
        cfg["pages"] = result["pages"]
    if source == "ocr":
        cfg["ocr"] = {"dpi": 300, "fallback_rotate": 90}
    cfg["_cover"] = {"government": cover["government"], "government_evidence": cover["government_evidence"],
                     "budget_year_votes": {str(y): w for y, w in sorted(cover["votes"].items())}}
    cfg["_account_code"] = pattern
    return cfg


def draft_report_book(pdf_path, source, result, cover):
    """The book YAML (status: draft) for a family read by x-position (its signature has a `line_items` entry): the
    keys its reviewed books carry -- book_year, years, the line-item pages and, for a scanned book, the OCR settings
    detection read it with and the years in printed order (`ocr.column_years`). No column block: the family's reader
    finds its columns on each page from the printed years."""
    notes = list(result["notes"])
    years = result.get("years")
    family = result["layout_family"]
    cfg = {
        "status": "draft",
        "_generated": (f"Written by scripts/detect_cover.py on {date.today()} from the PDF's report headers and cover. "
                       f"REVIEW BEFORE TRUSTING: check the line-item pages, the printed years and the book year "
                       f"against the PDF, and the entity against the cover. Set status: reviewed once checked."),
        "_review_notes": notes,
        "source_doc": Path(pdf_path).name,
        "layout_family": family,
    }
    if cover["government"]:
        cfg["entity"] = cover["government"]["name"]
    else:
        notes.append("no 'City/County/... of <name>' or '<name> School District' line on the cover; entity not set")
    if cover["title"]:
        cfg["title"] = cover["title"]
    if years:
        # this family's reader takes its years from the report headers, so the newest printed year is the book's
        # year; a cover that votes for another year (the pre-2023 County take-away reports' first pages vote for
        # the prior year) is noted, not used
        newest = max(years)
        by = newest
        if cover["budget_year"] and cover["budget_year"] != newest:
            notes.append(f"budget year {cover['budget_year']} from the cover differs from the newest printed year "
                         f"({newest}); the newest printed year is used. Check both.")
        if cover["budget_year"] is None:
            notes.append(f"no budget year on the cover; {by} taken from the newest printed year")
        cfg["book_year"] = by
        cfg["years"] = sorted(years)
    else:
        notes.append("no printed years placed; book_year and years not set")
    if result["pages"].get("line_items"):
        cfg["pages"] = {"line_items": result["pages"]["line_items"]}
    if source == "ocr":
        # the settings detection itself read the scan with (detect_columns._pages); a person may tune them
        ocr = {"dpi": 300, "fallback_rotate": 90}
        cfg["ocr"] = {**ocr, "column_years": list(years)} if years else ocr
    cfg["_cover"] = {"government": cover["government"], "government_evidence": cover["government_evidence"],
                     "budget_year_votes": {str(y): w for y, w in sorted(cover["votes"].items())}}
    return cfg


def draft_form_book(pdf_path, source, result):
    """The book YAML (status: draft) for a uniform form (its signature has a `form` entry): the entity and title as
    the form prints them, the stored year, the one amount column (year + figure) and the page of every section the
    family's reader needs. No fund or department map: the form's codes are its own (function, object, revenue
    source); the reader takes the fund from the government's mapping/funds.csv."""
    notes = list(result["notes"])
    form = result["form"] or {}
    family = result["layout_family"]
    cfg = {
        "status": "draft",
        "_generated": (f"Written by scripts/detect_cover.py on {date.today()} from the form's page titles. REVIEW "
                       f"BEFORE TRUSTING: check the entity, the book year and figure, and each section's pages "
                       f"against the PDF. Set status: reviewed once checked."),
        "_review_notes": notes,
        "source_doc": Path(pdf_path).name,
        "layout_family": family,
        "kind": "budget",
    }
    if form.get("entity"):
        cfg["entity"] = form["entity"]
    if form.get("title"):
        cfg["title"] = form["title"]
    cfg["source"] = source
    years = result.get("years") or []
    if years:
        cfg["book_year"] = years[0]
        cfg["years"] = list(years)
        figure = result["layouts"][0]["columns"][0]["figure"] if result["layouts"] else None
        if figure:
            cfg["line_items"] = {"columns": [{"fiscal_year": years[0], "figure": figure}]}
        if form.get("start") and form.get("end"):
            notes.append(f"the title prints {form['start']}-{form['end']}; stored as book_year {years[0]} (a "
                         f"July-June year is stored as its ending year, decision D1)")
    else:
        notes.append("no year span on the form's title; book_year and years not set")
    if result["pages"]:
        cfg["pages"] = result["pages"]
    if source == "ocr":
        cfg["ocr"] = {"dpi": 300, "fallback_rotate": 90}
    cfg["_form"] = {"kind": form.get("kind"), "printings": form.get("copies") or []}
    return cfg


def _folder_of(pdf_path, gov):
    """The subfolder of the government's sources folder that holds the PDF (a book YAML's `folder`), or None when
    the PDF is in the sources folder itself or not under it at all (the inbox: where it ends up is not known yet)."""
    try:
        parts = Path(pdf_path).resolve().relative_to(gov.sources.resolve()).parts
    except ValueError:
        return None
    return parts[0] if len(parts) == 2 else None


def _folder_note(pdf_path, gov, cfg, notes):
    folder = _folder_of(pdf_path, gov)
    if folder:
        cfg["folder"] = folder
    elif not Path(pdf_path).resolve().is_relative_to(gov.sources.resolve()):
        notes.append("the PDF is not in the government's sources folder yet; folder (its subfolder there) not set")


def draft_variance_book(pdf_path, gov, result):
    """The book YAML (status: draft) for a variance_rows PDF (its signature has `reports`): folder, title, the
    budget year and the two years the reports print, the pages that hold the reports, and `fund_titles` (each
    printed fund title -> the fund name the site uses), joined by `propose_fund_titles` against the government's
    already-processed per-fund totals for the older year. Left out, each with a note: `url` (not in the PDF), a title
    the PDF does not let us build, a fund title the join cannot place."""
    notes = list(result["notes"])
    spec = dc.FAMILY_SIGNATURES[result["layout_family"]]["reports"]
    rep = result["reports"]
    cfg = {
        "status": "draft",
        "_generated": (f"Written by scripts/detect_cover.py on {date.today()} from the report headings and the cover "
                       f"page. REVIEW BEFORE TRUSTING: check the title, the years, the pages and each fund title's "
                       f"fund against the PDF; add url. Set status: reviewed once checked."),
        "_review_notes": notes,
        "source_doc": Path(pdf_path).name,
        "layout_family": result["layout_family"],
    }
    _folder_note(pdf_path, gov, cfg, notes)
    if rep["cover"]:
        name = re.sub(r"[-_]+", " ", Path(pdf_path).stem).strip()
        cfg["title"] = spec["title"].format(name=name, cover=rep["cover"])
        notes.append(f"title is the file name and the cover's heading line ({rep['cover']!r}); reword if you want")
    else:
        notes.append("no cover heading line above the first fund title; title not set")
    years = result["years"]
    if years:
        by = rep["period"][1] if rep["period"] else max(years)
        cfg["budget_year"] = by
        cfg["years"] = sorted(years)
    else:
        notes.append("no report heading printed two years; budget_year and years not set")
    if result["pages"].get("line_items"):
        cfg["pages"] = {"line_items": result["pages"]["line_items"]}
    titles = []
    for r in rep["reports"]:
        if r["fund"] not in titles:
            titles.append(r["fund"])
    if titles:
        import propose_fund_titles
        try:
            lines, why = propose_fund_titles.propose_pdf(Path(pdf_path), gov)
        except (ValueError, OSError) as e:            # a page the report reader cannot place (extract_variance)
            lines, why = [], [f"the report reader stopped: {e}"]
        notes.extend(f"fund_titles: {w}" for w in why)
        said = {t: fund for t, fund, _figures in lines}
        if said:
            cfg["fund_titles"] = {t: said[t] for t in titles if t in said}
            notes.extend(f"fund_titles: {t} -> {fund}: {figures}" for t, fund, figures in lines)
        left = [t for t in titles if t not in said]
        if left:
            notes.append(f"fund_titles: no fund placed for {left}; add them by hand")
    notes.append("url is not printed in the PDF; add it")
    return cfg


def draft_resolution_book(pdf_path, gov, result):
    """The book YAML (status: draft) for a budget_resolution PDF (its signature has `resolution`): folder, the
    resolution's number, budget year, title and page, and `edition` for a proposal (a page that says until when it is
    on record). Left out, each with a note: `url`, `saved_from` and `copies` (not printed on the page)."""
    notes = list(result["notes"])
    spec = dc.FAMILY_SIGNATURES[result["layout_family"]]["resolution"]
    res = result["resolution"]
    cfg = {
        "status": "draft",
        "_generated": (f"Written by scripts/detect_cover.py on {date.today()} from the resolution page. REVIEW BEFORE "
                       f"TRUSTING: check the number, the budget year, the edition and the page against the PDF; add "
                       f"url (and saved_from, copies). Set status: reviewed once checked."),
        "_review_notes": notes,
        "source_doc": Path(pdf_path).name,
        "layout_family": result["layout_family"],
    }
    _folder_note(pdf_path, gov, cfg, notes)
    if res["adoption"]:
        cfg["edition"] = spec["edition"].format(date=res["adoption"])
    if res["label"]:
        cfg["resolution"] = res["label"]
    if res["year"]:
        cfg["budget_year"] = res["year"]
    if res["label"] and res["year"]:
        stage = spec["stage"] if res["adoption"] else ""
        cfg["title"] = spec["title"].format(label=res["label"], entity=gov.get("short_name") or gov.name,
                                            stage=stage, year=res["year"])
    if res["page"]:
        cfg["page"] = res["page"]
    notes.append("url, saved_from and copies (reprints of this page in other documents) are not printed on the "
                 "page; add them by hand")
    return cfg


def append_queue(queue_path, source_doc, unplaced, pattern_note):
    """Append one status: review row per unplaced code not already listed for this document. Returns rows added."""
    queue_path = Path(queue_path)
    existing = set()
    if queue_path.exists():
        with open(queue_path, newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            header = next(reader, None)
            if header != QUEUE_HEADER:
                raise SystemExit(f"{govconfig.rel(queue_path)}: header {header} is not {QUEUE_HEADER}")
            existing = {(r[1], r[2]) for r in reader if len(r) > 2}
    new_rows = []
    for u in unplaced:
        if (source_doc, u["account_code"]) in existing:
            continue
        new_rows.append({"status": "review", "source_doc": source_doc, "account_code": u["account_code"],
                         "org_code": u["org_code"], "object_code": u["object_code"],
                         "account_name": u["account_name"], "rows": u["rows"], "pages": _page_list(u["pages"]),
                         "evidence": pattern_note})
    if not queue_path.exists():
        queue_path.parent.mkdir(parents=True, exist_ok=True)
        with open(queue_path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(QUEUE_HEADER)
    if new_rows:
        with open(queue_path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=QUEUE_HEADER)
            w.writerows(new_rows)
    return len(new_rows)


def _write_draft(pdf_path, gov, cfg, out_dir):
    """Write a draft book YAML (never over an existing one) -> (path, schema problems)."""
    out_path = Path(out_dir or gov.books) / f"{Path(pdf_path).stem}.yaml"
    if out_path.exists():
        raise SystemExit(f"{govconfig.rel(out_path)} exists: a book is never overwritten by a draft. "
                         f"Move it aside or use --out-dir.")
    problems = govconfig.schema_problems(cfg, govconfig.SCHEMA_FOR["book"], govconfig.rel(out_path))
    if problems:
        raise SystemExit("draft does not match schemas/book.schema.json:\n  " + "\n  ".join(problems))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    header = (f"# {Path(pdf_path).stem}.yaml: one City/County/School PDF, how to read it. Written as a DRAFT by "
              f"scripts/detect_cover.py; a person reviews it and sets status: reviewed.\n"
              f"# Schema: schemas/book.schema.json.\n")
    import yaml
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(header + yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=120))
    _, check = govconfig.check_file(out_path, "book")
    return out_path, check


def _run_report_book(pdf_path, source, gov, result, out_dir):
    """A family read by x-position: the draft carries its pages and printed years. Its rows have no org + object
    code, so no account-code pattern is derived and no review-queue row is added."""
    if not result["pages"].get("line_items"):
        return {"book": None, "reason": "no line-item report pages found; no draft written", "notes": result["notes"]}
    cover_lines, _rows = scan_pdf(pdf_path, source, set())
    cfg = draft_report_book(pdf_path, source, result, read_cover(cover_lines))
    out_path, check = _write_draft(pdf_path, gov, cfg, out_dir)
    return {"book": out_path, "problems": check, "layout_family": cfg["layout_family"], "kind": "budget",
            "entity": cfg.get("entity"), "title": cfg.get("title"), "budget_year": cfg.get("book_year"),
            "layouts": len(result["layouts"]), "account_codes": None, "unplaced": 0, "queue": None,
            "queue_rows_added": 0, "notes": cfg["_review_notes"]}


def _run_form_book(pdf_path, source, gov, result, out_dir):
    """A uniform form: the draft carries the form's entity, year, figure and section pages. Its codes are the form's
    own chart of accounts, so no account-code pattern is derived and no review-queue row is added."""
    if not result["pages"]:
        return {"book": None, "reason": "no page of the form was placed; no draft written", "notes": result["notes"]}
    cfg = draft_form_book(pdf_path, source, result)
    out_path, check = _write_draft(pdf_path, gov, cfg, out_dir)
    return {"book": out_path, "problems": check, "layout_family": cfg["layout_family"], "kind": cfg["kind"],
            "entity": cfg.get("entity"), "title": cfg.get("title"), "budget_year": cfg.get("book_year"),
            "layouts": len(result["layouts"]), "account_codes": None, "unplaced": 0, "queue": None,
            "queue_rows_added": 0, "notes": cfg["_review_notes"]}


def _run_reports_book(pdf_path, gov, result, out_dir):
    """A variance_rows PDF: the draft carries the reports' pages, years and funds (no account-code pattern, no
    review-queue row: its codes are the County's own report codes, read by the family's reader)."""
    if not result["pages"].get("line_items"):
        return {"book": None, "reason": "no report pages found; no draft written", "notes": result["notes"]}
    cfg = draft_variance_book(pdf_path, gov, result)
    return _summary(pdf_path, gov, cfg, out_dir, result)


def _run_resolution_book(pdf_path, gov, result, out_dir):
    """A budget_resolution PDF: one page, three columns of receipts and spending; the draft carries the page's
    number, year and edition."""
    if not result["resolution"] or not result["resolution"]["page"]:
        return {"book": None, "reason": "no resolution page found; no draft written", "notes": result["notes"]}
    cfg = draft_resolution_book(pdf_path, gov, result)
    return _summary(pdf_path, gov, cfg, out_dir, result)


def _summary(pdf_path, gov, cfg, out_dir, result):
    out_path, check = _write_draft(pdf_path, gov, cfg, out_dir)
    return {"book": out_path, "problems": check, "layout_family": cfg["layout_family"], "kind": "budget",
            "entity": cfg.get("entity"), "title": cfg.get("title"), "budget_year": cfg.get("budget_year"),
            "layouts": 0, "account_codes": None, "unplaced": 0, "queue": None, "queue_rows_added": 0,
            "notes": cfg["_review_notes"]}


def run(pdf_path, gov=None, source=None, out_dir=None, queue=None):
    """Detect one PDF: writes the draft book and the queue rows, returns a summary dict (for budget.py detect)."""
    pdf_path = Path(pdf_path)
    gov = govconfig.resolve_government(gov)
    if source is None:
        import ingest
        source = "text" if ingest.text_share(pdf_path)[0] >= ingest.TEXT_BOOK_SHARE else "ocr"
    result = dc.detect_columns(pdf_path, source, gov)
    if result["reports"]:
        return _run_reports_book(pdf_path, gov, result, out_dir)
    if result["resolution"]:
        return _run_resolution_book(pdf_path, gov, result, out_dir)
    if dc.FAMILY_SIGNATURES.get(result["layout_family"] or "", {}).get("line_items"):
        return _run_report_book(pdf_path, source, gov, result, out_dir)
    if dc.FAMILY_SIGNATURES.get(result["layout_family"] or "", {}).get("form"):
        return _run_form_book(pdf_path, source, gov, result, out_dir)
    if not result["layouts"]:
        return {"book": None, "reason": "no line-item column headers found; no draft written",
                "notes": result["notes"]}
    cover_lines, rows = scan_pdf(pdf_path, source, _expand(result["pages"].get("staffing")))
    cover = read_cover(cover_lines)
    pattern = code_pattern(rows)
    known_orgs, fund_prefixes = load_mapping(gov)
    dept_prefixes = set((dc._newest_layout_config(gov) or {}).get("general_fund_departments", {}))
    unplaced = unplaced_codes(rows, known_orgs, fund_prefixes, dept_prefixes)
    cfg = draft_book(pdf_path, source, gov, result, cover, pattern, unplaced, rows)

    out_path, check = _write_draft(pdf_path, gov, cfg, out_dir)
    queue_path = Path(queue) if queue else gov.review / QUEUE_NAME
    added = append_queue(queue_path, pdf_path.name, unplaced,
                         "org code not in mapping/org_structure.csv, not under a funds.csv code_prefix, and not a "
                         "general_fund_departments prefix")
    return {"book": out_path, "problems": check, "layout_family": cfg["layout_family"], "kind": cfg["kind"],
            "entity": cfg.get("entity"), "title": cfg.get("title"), "budget_year": cfg["budget_year"],
            "layouts": len(result["layouts"]), "account_codes": pattern, "unplaced": len(unplaced),
            "queue": queue_path, "queue_rows_added": added, "notes": cfg["_review_notes"]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Detect the cover, account codes and layout of one budget PDF; "
                                             "write a draft book YAML and review rows.")
    ap.add_argument("pdf", type=Path, metavar="PDF")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--source", choices=["text", "ocr"], help="default: decided from the text share of the pages")
    ap.add_argument("--out-dir", type=Path, help="where the draft YAML goes (default: the government's books/)")
    ap.add_argument("--queue", type=Path, help=f"the review queue (default: the government's review/{QUEUE_NAME})")
    args = ap.parse_args(argv)
    res = run(args.pdf, args.gov, args.source, args.out_dir, args.queue)
    if res.get("book") is None:
        print(res["reason"])
        for n in res["notes"]:
            print("  note:", n)
        return 2
    print(f"draft: {govconfig.rel(res['book'])}")
    print(f"  entity {res['entity']!r}, kind {res['kind']}, budget year {res['budget_year']}, "
          f"family {res['layout_family']}, {res['layouts']} layout(s)")
    print(f"  title {res['title']!r}")
    ac = res["account_codes"]
    if ac:
        print(f"  account codes: {ac['distinct_codes']} distinct, {ac['rows']} rows, pattern {ac['pattern']} "
              f"matches {ac['rows_matching_pattern']}/{ac['rows']}; dominant: {ac['dominant']}")
        print(f"  not placed by the mapping: {res['unplaced']} code(s); queue {govconfig.rel(res['queue'])}: "
              f"{res['queue_rows_added']} row(s) added")
    else:
        print(f"  account codes: not read for a {res['layout_family']} book (no org + object code rows); "
              f"no review-queue rows")
    for p in res["problems"]:
        print("  SCHEMA:", p)
    for n in res["notes"]:
        print("  note:", n)
    return 1 if res["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
