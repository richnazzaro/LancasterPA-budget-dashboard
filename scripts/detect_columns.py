"""Detect B: what each printed column of a budget book means (year + figure), and which layout family reads it.

Loaded by `budget.py detect`. Lifted from ingest.py (Phase 4, P4-2): `_header_signature`, `_column_meaning`,
`_staffing_row` and `infer_config` behave as they did there, except that a column's figure is written as `figure` (the
schema's name; the old `doc_type` is still read), so `ingest.infer_config` differs from `infer_config` here by that key
only. On top of that, `detect_columns()` returns a structured result a person can review:

  family     the layout family whose signature the pages match (None when none or several do: reported, not guessed)
  layouts    each distinct column header block: columns {header, fiscal_year, figure}, `header_last_line`, pages
  pages      page ranges by role (`line_items`, `staffing`) in the `pages:` shape of schemas/book.schema.json
  years      a family read by x-position: its two year columns in printed order (None for lineitem_columns)
  staffing   the field order of the staffing schedule header
  unplaced   every header or column the detector could not place (no year, no figure, duplicate), with its pages

A family read by x-position (report books: one report title and one column header line per page, amounts
placed by position) has no stacked column headers; its FAMILY_SIGNATURES entry carries a `line_items` spec instead,
and `_report_pages` finds the line-item report pages and printed years from it. Pages with the family's column
header that are not line items are listed in `notes`.

A uniform state form (a FAMILY_SIGNATURES entry with `form`, e.g. pde2028) names its section in a title line on every
page: `_form_pages` places each page by role (revenue, spending, balance, ...), reads the year span from the title and
returns the form's one amount column; the result's `form` key carries the entity and title the form prints.

Nothing here names a government or a year: the headers are read from the pages, and `FAMILY_SIGNATURES` below is the
one table where a new family is described (engine code, once).

    python scripts/detect_columns.py <pdf> [--gov ID] [--source text|ocr] [--json]
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import govconfig
from extract_layout import RE_OBJ, RE_ORG, _continues_table, load_page_lines, load_text_page_lines
from ocr_pages import cache_dir, ocr_document

HEADER_WORDS = {"ACTUAL", "ORIGINAL", "AMENDED", "ADOPTED", "BUDGET", "YTD",
                "RECEIVED", "EXPENDED", "PROJECTED", "PROPOSED", "REVISED"}
RE_YEAR = re.compile(r"\b(20\d\d)\b")
RE_DATE = re.compile(r"\b\d{1,2}/\d{1,2}/(\d{4})\b")


# --------------------------------------------------------------------------
# Lifted from ingest.py, unchanged
# --------------------------------------------------------------------------

def _pages(pdf_path, source, dpi=300):
    if source == "text":
        import pdfplumber
        with pdfplumber.open(pdf_path) as pdf:
            for i, page in enumerate(pdf.pages):
                yield i + 1, load_text_page_lines(page), 1.0
    else:
        ocr_document(pdf_path, dpi)
        for tsv in sorted(cache_dir(pdf_path, dpi).glob("page_*.tsv")):
            yield int(tsv.stem.split("_")[1]), load_page_lines(tsv), dpi / 72


def _is_header_token(t):
    return t.upper() in HEADER_WORDS or RE_YEAR.fullmatch(t) or RE_DATE.fullmatch(t)


def _column_meaning(text, budget_years):
    """'2025 ORIGINAL BUDGET' -> (2025, 'adopted'), or None if unknown."""
    t = text.upper()
    year = RE_YEAR.search(t)
    if "YTD" in t:
        return None, "actual_ytd"            # year filled in from its neighbours
    if year is None:
        return None, None
    y = int(year.group(1))
    if "PROPOSED" in t:
        return y, "proposed_revised" if "REVISED" in t else "proposed"
    if "PROJECTED" in t:
        return y, "projected_revised" if "REVISED" in t else "projected"
    if "ORIGINAL" in t or "ADOPTED" in t:
        return y, "adopted"
    if "AMENDED" in t:
        return y, "amended"
    if "ACTUAL" in t:
        return y, "actual"
    return y, None


def _header_signature(lines, unit):
    """Column texts of a line-item page header, or None."""
    block = []
    for line in lines[:8]:
        toks = [w.text for w in line.words]
        if toks and all(_is_header_token(t) for t in toks):
            block.append(line)
        elif block:
            break
    if not block or not any(any(w.text.upper() in HEADER_WORDS for w in l.words) for l in block):
        return None
    line_of = {id(w): i for i, l in enumerate(block) for w in l.words}
    words = sorted((w for l in block for w in l.words), key=lambda w: w.left)
    clusters = []
    for w in words:
        if clusters and w.left <= clusters[-1][-1].right + 5 * unit:
            clusters[-1].append(w)
        else:
            clusters.append([w])
    texts = tuple(" ".join(w.text for w in sorted(c, key=lambda w: (line_of[id(w)], w.left)))
                  for c in clusters)
    last = block[-1].words
    return texts, f"{re.escape(last[0].text)}.*{re.escape(last[-1].text)}"


STAFF_HEADER = {"FTE": "count", "COUNT": "count", "POSITIONS": "count",
                "POSITION": "title", "POSTION": "title", "BU": "bargaining_unit",
                "UNION": "bargaining_unit", "FT/PT": "ft_pt", "FI/PT": "ft_pt",
                "F/PART": "ft_pt", "SALARY": "salary"}


def _staffing_row(lines):
    """Field order from a staffing header such as 'APPROPRIATION CODE FTE
    POSITION SALARY' (some books stack or rotate these labels)."""
    idx = next((i for i, l in enumerate(lines) if "APPROPRIATION" in l.text), None)
    if idx is None:
        return None
    found = []
    for line in lines[max(0, idx - 2): idx + 2]:
        for w in line.words:
            for k, part in enumerate(re.split(r"[|\[\]]+", w.text)):
                key = part.upper().strip()
                field = STAFF_HEADER.get(key) or STAFF_HEADER.get(key[::-1])
                if field:                 # k keeps "[FT/PT|COUNT|" in printed order
                    found.append((w.left, k, field))
    order = [f for *_, f in sorted(found)]
    order = list(dict.fromkeys(order))           # first occurrence wins
    return order if "title" in order and "salary" in order else None


def _newest_layout_config(gov):
    """The newest reviewed book config of the government (its fund and department maps are the template)."""
    import ingest                     # late: ingest will import this module's callers when it becomes a wrapper
    return ingest._newest_layout_config(gov)


def _table_rows(lines, n_cols):
    """Lines of a line-item table with one number per column: an org + object code row, or a TOTAL row (the
    extractor's RE_ORG / RE_OBJ and `_continues_table` count them the same way)."""
    return sum(len(l.words) > 2
               and ((RE_ORG.match(l.words[0].text) and RE_OBJ.match(l.words[1].text)) or l.words[0].text == "TOTAL")
               and sum(bool(re.fullmatch(r"\(?-?[\d,]+\)?", w.text)) for w in l.words[2:]) == n_cols
               for l in lines)


def _scan(pdf_path, source):
    """One pass over the book: header signatures, staffing header rows, and the pages each came from.

    Returns (sigs, staff_rows, pages_of, staffing_pages, page_texts, coded_rows, continued):
      staffing_pages  every page whose text mentions STAFFING (infer_config skips those for headers)
      page_texts      page number -> its text
      coded_rows      header page number -> its table rows (`_table_rows`): tells a line-item page from a summary
                      page that prints a similar header
      continued       page number -> the signature of the header it continues, for pages printed without a header
                      whose rows still carry one number per column (the extractor's own `_continues_table` test)
    """
    sigs, staff_rows = Counter(), Counter()
    pages_of, staffing_pages, page_texts, coded_rows, continued = {}, [], {}, {}, {}
    prev_sig = None
    for page_no, lines, unit in _pages(pdf_path, source):
        text = "\n".join(l.text for l in lines)
        if not lines:                     # a blank page does not end a table (the extractor reads it the same way)
            page_texts[page_no] = text
            continue
        page_texts[page_no] = text
        if "STAFFING" in text:
            staffing_pages.append(page_no)
            prev_sig = None
            row = _staffing_row(lines)
            if row:
                staff_rows[tuple(row)] += 1
            continue
        sig = _header_signature(lines, unit)
        if sig:
            sigs[sig] += 1
            pages_of.setdefault(sig, []).append(page_no)
            coded_rows[page_no] = _table_rows(lines, len(sig[0]))
            prev_sig = sig
        elif prev_sig and lines and _continues_table(lines, (None, [None] * len(prev_sig[0])), unit):
            continued[page_no] = prev_sig
        else:
            prev_sig = None
    return sigs, staff_rows, pages_of, staffing_pages, page_texts, coded_rows, continued


def _build_layouts(sigs, pages_of):
    """Turn header signatures into layouts (as infer_config always did).

    Returns (layouts, notes, side). `side` holds what detect_columns() adds: `pages` (layout name -> every page of
    it), `texts` (layout name -> the printed text of each column), `sig_layout` (header signature -> layout name),
    `unplaced` lists each column that has no year or no figure, or repeats an earlier column of its layout.
    """
    layouts, notes, merged, layout_pages, unplaced, layout_texts, sig_layout = [], [], {}, {}, [], {}, {}
    for (texts, last_line), n in sigs.most_common():
        meanings = [_column_meaning(t, None) for t in texts]
        years = Counter(y for y, d in meanings if d in ("adopted", "amended", "projected"))
        ytd_year = years.most_common(1)[0][0] if years else None
        columns = []
        for text, (y, kind) in zip(texts, meanings):
            if kind == "actual_ytd":
                date_m = RE_DATE.search(text)
                y = ytd_year or (int(date_m.group(1)) if date_m else None)
                header = r"^(?:[A-Z]+ )?YTD (\d{1,2}/\d{1,2}/\d{4})$"
            else:
                header = "^" + re.escape(text) + "$"
            columns.append({"header": header, "fiscal_year": y, "figure": kind})
        pages = pages_of[(texts, last_line)]
        if any(c["figure"] is None or c["fiscal_year"] is None for c in columns):
            # Cover pages, "2024 BUDGET" titles, garbled headers: not a table
            # layout we understand. Listed so a person can check them.
            notes.append(f"header {' | '.join(texts)!r} on page(s) {pages[:8]} not "
                         f"understood; ignored. If those pages hold line items, add a layout.")
            for pos, (text, c) in enumerate(zip(texts, columns)):
                if c["figure"] is None or c["fiscal_year"] is None:
                    why = ("no year" if c["fiscal_year"] is None else "no figure kind")
                    unplaced.append({"what": "column", "text": text, "position": pos,
                                     "header_block": " | ".join(texts), "reason": why,
                                     "pages": list(pages)})
            continue
        key = (json.dumps(columns), last_line)
        if key in merged:                       # same columns, e.g. RECEIVED vs EXPENDED YTD
            merged[key]["pages_seen"] += len(pages)
            sig_layout[(texts, last_line)] = merged[key]["name"]
            layout_pages[merged[key]["name"]].extend(pages)
            continue
        merged[key] = {"name": f"layout_{len(layouts) + 1}", "pages_seen": len(pages),
                       "example_page": pages[0], "columns": columns,
                       "header_last_line": last_line}
        layout_pages[merged[key]["name"]] = list(pages)
        layout_texts[merged[key]["name"]] = list(texts)
        sig_layout[(texts, last_line)] = merged[key]["name"]
        layouts.append(merged[key])
        seen = {}
        for pos, (text, c) in enumerate(zip(texts, columns)):
            pair = (c["fiscal_year"], c["figure"])
            if pair in seen:
                unplaced.append({"what": "column", "text": text, "position": pos,
                                 "header_block": " | ".join(texts),
                                 "reason": f"same year and figure as column {seen[pair]} of its header",
                                 "pages": list(pages)})
            seen.setdefault(pair, pos)
    return layouts, notes, {"pages": layout_pages, "texts": layout_texts, "sig_layout": sig_layout,
                            "unplaced": unplaced}


def infer_config(pdf_path, source, gov):
    sigs, staff_rows, pages_of, *_scanned = _scan(pdf_path, source)
    if not sigs:
        return None

    layouts, notes, _side = _build_layouts(sigs, pages_of)
    if not layouts:
        return None

    main = layouts[0]
    budget_year = max((c["fiscal_year"] for c in main["columns"]
                       if c["figure"] == "proposed"),
                      default=max(c["fiscal_year"] for c in main["columns"]))
    template = _newest_layout_config(gov)
    if template is None:
        raise SystemExit(f"{gov.id} has no reviewed book to copy fund and department maps from; "
                         f"use scripts/budget.py detect, which drafts without one.")
    row = list(staff_rows.most_common(1)[0][0]) if staff_rows else None
    if row is None:
        notes.append("no staffing header found; staffing.row is a guess")
    cfg = {
        "status": "draft",
        "_generated": (f"Inferred by scripts/ingest.py on {date.today()} from the column "
                       f"headers. REVIEW BEFORE TRUSTING: check each column's fiscal_year/"
                       f"figure against the printed header, the staffing row order, and "
                       f"the fund/department maps (copied from {template['source_doc']}). "
                       f"Delete this key once reviewed."),
        "_review_notes": notes,
        "source_doc": Path(pdf_path).name,
        "layout_family": "lineitem_columns",
        "reading": "word_boxes",
        "source": source,
        "budget_year": budget_year,
        "line_items": {"layouts": layouts, "total_prefix": "^TOTAL\\b\\s*[-_]?\\s*",
                       "inherit_header": len(layouts) > 1},
        "staffing": {"columns": [{"fiscal_year": budget_year, "figure": "proposed"}],
                     "row": row or ["title", "count", "salary"]},
        "funds": template["funds"],
        "general_fund_departments": template["general_fund_departments"],
        "general_fund_department_overrides": template.get("general_fund_department_overrides", {}),
    }
    if template.get("other_fund_department"):
        cfg["other_fund_department"] = template["other_fund_department"]
    if source == "ocr":
        cfg["ocr"] = {"dpi": 300, "fallback_rotate": 90}
    return cfg


# --------------------------------------------------------------------------
# Layout family: matched from each family's signature
# --------------------------------------------------------------------------

# A family is recognised by how many pages carry its signature. `page` is a regex matched (MULTILINE) against the
# page's lines; `min_pages` how many such pages make the book that family; `max_doc_pages` (optional) caps the
# book's length (a resolution is one page). lineitem_columns is recognised structurally instead: stacked column
# headers of year + figure words (`_header_signature`), counted from the scan. A new family adds a row here.
FAMILY_SIGNATURES = {
    "projection_book": {
        "page": r"^Org\s+Obj\s+Description(?:\s+\d{4}\s+Projection)+\s*$",
        "min_pages": 2},
    "xposition_rows": {
        "page": r"\d{4}\s*BU\s*DGET\W+\d{4}\s*BU\s*DGET\W+VARIANCE",      # tolerant of OCR noise
        "min_pages": 3,
        # `variance_rows` prints the same header without the label column this family's reader needs; those pages
        # are that family's, not this one's.
        "exclude": r"^\d{4}\s+Budget\s+\d{4}\s+Budget\s+Variance\s+% Change\s*$",
        # Where the line items are (`_report_pages`): a report page prints a title line, then a column header line
        # with two year columns and a variance. Words are matched loosely (scanned books misread them).
        "line_items": {
            "header_words": ["BUDGET", "VARIANCE"],     # every one of them on the column header line
            "title_words": ["BUDGETED"],                # one of them on a line above the header: a report title
            # The label columns left of the years that make a report a line-item report (a summary report prints
            # only one of them). A label may also be proven by its codes: at least LABEL_CODE_ROWS rows that start
            # with a token of this shape (a scan can garble the printed label itself).
            "labels": {"DEPARTMENT": None, "ACCOUNT": r"^\W?\d{4}(?!\d)"},
            "figure": "budget",                         # what each year column prints (the header word BUDGET)
        }},
    "audited_report": {
        "page": r"ANNUAL\s+COMPREHENSIVE\s+FINANCIAL\s+REPORT",
        "min_pages": 2},
    "budget_resolution": {
        "page": r"^\s*TOTAL\s+\d{4}\s+RECEIPTS\b",
        "min_pages": 1, "max_doc_pages": 3,
        # What a resolution page prints that its book YAML repeats (`_resolution_page`); matched on the page's text
        # with whitespace collapsed (a sentence wraps across lines). `{...}` are the named groups of the patterns.
        "resolution": {
            "number": r"\bRESOLUTION\s+NO\.?\s*(?P<number>\d+)\s+OF\s+(?P<year>\d{4})\b",   # the page's first line
            "label": "Resolution No. {number} of {year}",          # how the book YAML writes the number
            "year": r"\bTOTAL\s+(?P<year>\d{4})\s+RECEIPTS\b",     # the budget year: the receipts row's year
            # a proposal: the page says when it is on record until, and what the book YAML's `edition` says of it
            "inspection": r"\bplaced\s+on\s+record\s+for\s+public\s+inspection\s+until\s+the\s+final\s+adoption\s+"
                          r"date\s+of\s+(?:[A-Za-z]+,\s+)?(?P<date>[A-Za-z]+\s+\d{1,2},\s+\d{4})",
            "date_format": "%B %d, %Y",
            "edition": "Proposed: on record for public inspection until adoption on {date}.",
            "title": "{label}: the {entity}'s {stage}{year} budget",
            "stage": "proposed ",                                  # the title's {stage} for a proposal, else empty
        }},
    # A fund's Revenue and Expense Summary report (OpenBook print pages): the header line prints the two budget years,
    # their variance and the % change, with no label column (unlike `xposition_rows`, whose header starts with the
    # printed label column, "Department" or "Account"). Rows are department accounts or object accounts.
    "variance_rows": {
        "page": r"^\d{4}\s+Budget\s+\d{4}\s+Budget\s+Variance\s+% Change\s*$",
        "min_pages": 2,
        # What the reports print (`_variance_reports`): a heading above each report, "<fund title>- <year>/<year>
        # Budgeted <side>", and on a report's first page a cover block (a heading line, the fund title, the period).
        "reports": {
            "heading": r"^(?P<fund>.+?)-\s*(?P<y0>\d{4})/(?P<y1>\d{4})\s+Budgeted\s+(?P<side>Revenues|Expenses)$",
            "period": r"\b[A-Za-z]+\s+\d{1,2},\s+(?P<y0>\d{4})\s+to\s+[A-Za-z]+\s+\d{1,2},\s*(?P<y1>\d{4})\b",
            "title": "{name} ({cover})",     # {name}: the PDF's file name as words; {cover}: the cover's heading line
        }},
    # A budget book whose pages are one block per department (the County's 2027 OpenBook print): a heading line
    # "<fund letter> - <department code> - <title>" opens each block, and the block's tables reuse the two-year
    # header `variance_rows` prints. Both signatures match such a book, and only this reader can read its blocks, so
    # this family is `priority`: it wins whenever it is met (see `match_family`).
    "department_blocks": {
        "page": r"^[A-Z]{1,2}\s+-\s+[A-Z]{1,2}\d{4}\s+-\s+\S",
        "min_pages": 3,
        "priority": True},
    # A capital improvement plan: one table of projects, one cost column per plan year and a total (the header is
    # repeated on some pages only; the reader reuses the geometry it reads once). Its rows are projects, not accounts,
    # and its printed totals are sections, so scripts/extract_capital.py reads it as a family.
    "capital_matrix": {
        "page": r"(?i)^Request\s+Title\s+Department\s+(?:FY\s?\d{4}\s+Cost\s+){1,10}Total\s+Cost\s*$",
        "min_pages": 1},
    # A state's uniform school budget form (PDE-2028, "Final General Fund Budget"): every page of the form opens with
    # the same title line, "<start>-<end> Final General Fund Budget <section>". Everything under `form` is the form's
    # printed grammar -- its section names, line labels and the fund balance account codes it prints -- read by
    # `_form_pages` (detect) and scripts/extract_pde2028.py (the reader). None of it is a fact about one district.
    "pde2028": {
        "page": r"^\d{4}-\d{4}\s+Final\s+General\s+Fund\s+Budget\b",
        "min_pages": 3,
        "form": {
            # the title line; the section name follows it on the same line or, when the text layer splits the line,
            # on the line just above or below it
            "title": r"^(?P<title>(?P<start>\d{4})-(?P<end>\d{4})\s+Final\s+General\s+Fund\s+Budget)\b",
            # page role -> the printed section name after the title (the pages the reader needs)
            "sections": {
                "revenue_summary": r"^Estimated\s+Revenues\s+and\s+Other\s+Financing\s+Sources:\s+Budget\s+Summary$",
                "revenue": r"^Estimated\s+Revenues\s+and\s+Other\s+Financing\s+Sources:\s+Detail$",
                "spending_summary": r"^Estimated\s+Expenditures\s+and\s+Other\s+Financing\s+Uses:\s+Budget\s+Summary$",
                "spending": r"^Estimated\s+Expenditures\s+and\s+Other\s+Financing\s+Uses:\s+Detail$",
                "balance": r"^Fund\s+Balance\s+Summary\b",
            },
            "copy_start": "revenue_summary",   # a printing of the form starts its money pages here; a file may hold two
            "printed": r"^Printed\s+(\d{1,2})/(\d{1,2})/(\d{4})\b",   # the print stamp: listed for every printing; the first is read
            "entity": r"^LEA\s*:\s*\d+\s+(?P<name>\S.*?)\s*$",        # the district as the form names it
            "kind": "school_district",
            "figure": "budget",                # the form's one amount column: the budget year
            "year": "end",                     # a July-June year is stored as its ending year (decision D1)
            # lines that are page furniture, never data (header, print stamp, column heading, page number)
            "skip": [r"^LEA\s*:", r"^Printed\b", r"^P+a+g+e+\s+\d+$",
                     r"^(?:ITEM\s+|Description\s+|Account\s+Description\s+)?Amounts?$"],
            "code": r"^(?P<code>\d{3,4})\s+(?P<name>\S.*?)$",    # a printed account code and its name
            "group_digits": 1,                 # a 4-digit code's 1000s group: 6111 -> 6000, 1100 -> 1000
            "object_digits": 3,                # an expenditure object code (100 Salaries, 200 Benefits, ...)
            "function_digits": 4,              # an expenditure function code (1100 Regular Programs, ...)
            "labels": {                        # printed total lines, matched case-insensitively
                "revenue_total": r"^Total\s+Estimated\s+Revenues\s+And\s+Other\s+(?:Financing\s+)?Sources$",
                "available_total": r"^Total\s+Estimated\s+Fund\s+Balance,\s+Revenues\b",
                "beginning_total": r"^Total\s+Estimated\s+Beginning\b",
                "spending_total": r"^(?:Total\s+Estimated\s+Expenditures\s+and\s+Other\s+Financing\s+Uses"
                                  r"|TOTAL\s+EXPENDITURES)$",
                "ending_balance": r"^Total\s+Ending\s+Fund\s+Balance\b",
                "ending_total": r"^Total\s+Estimated\s+Ending\b",
                "subtotal": r"^Total\s+(?P<name>\S.*?)$",
            },
            # Fund balance account codes as the form prints them, and which ones each printed total adds up
            "balance": {
                "components": ["0810", "0820", "0830", "0840", "0850"],
                "reserve": "5900",
                "beginning_total": ["0830", "0840", "0850"],     # 'Total Estimated Beginning Unreserved ...'
                "ending_balance": ["0830", "0840", "0850"],      # 'Total Ending Fund Balance - Committed, ...'
                "ending_total": ["0810", "0820", "0830", "0840", "0850", "5900"],
            },
        }},
}
LINEITEM_FAMILY = "lineitem_columns"
LINEITEM_MIN_PAGES = 3          # header pages (with understood columns) that make a line-item book
DOMINANCE = 3                   # when several signatures are met, the family with this many times the next one's pages wins


def match_family(page_texts, header_pages):
    """Which layout family do these pages belong to? -> (family or None, evidence {family: page count}).

    None when no family's signature is met, or when several are and none has DOMINANCE times the pages of the next
    (a book may quote another family's pages, e.g. a budget book that includes projection tables); the caller reports
    the evidence, nothing is guessed.
    """
    evidence = {}
    if header_pages >= LINEITEM_MIN_PAGES:
        evidence[LINEITEM_FAMILY] = header_pages
    for family, sig in FAMILY_SIGNATURES.items():
        if "max_doc_pages" in sig and len(page_texts) > sig["max_doc_pages"]:
            continue
        pat = re.compile(sig["page"], re.M | re.I)
        # `exclude`: a page another family prints with the same header but without what this family's reader needs
        # (a label column). Such a page does not count for this family.
        skip = re.compile(sig["exclude"], re.M | re.I) if "exclude" in sig else None
        n = sum(bool(pat.search(t)) and not (skip and skip.search(t)) for t in page_texts.values())
        if n >= sig["min_pages"]:
            evidence[family] = n
    # A `priority` family wins whenever its signature is met: its pages share another family's header but only it can
    # read them (a department-block book counts toward `variance_rows` on every page that repeats the column header).
    preferred = [(f, n) for f, n in evidence.items() if FAMILY_SIGNATURES[f].get("priority")]
    if preferred:
        return max(preferred, key=lambda kv: kv[1])[0], evidence
    ranked = sorted(evidence.items(), key=lambda kv: -kv[1])
    if len(ranked) == 1 or (ranked and ranked[0][1] >= DOMINANCE * ranked[1][1]):
        return ranked[0][0], evidence
    return None, evidence


# --------------------------------------------------------------------------
# The structured detect result
# --------------------------------------------------------------------------

def page_ranges(pages):
    """[3, 4, 5, 9] -> [[3, 5], 9]  (the `pages:` shape of schemas/book.schema.json)."""
    out, pages = [], sorted(set(pages))
    i = 0
    while i < len(pages):
        j = i
        while j + 1 < len(pages) and pages[j + 1] == pages[j] + 1:
            j += 1
        out.append(pages[i] if i == j else [pages[i], pages[j]])
        i = j + 1
    return out


# --------------------------------------------------------------------------
# Report pages of a family read by x-position (its signature's `line_items` entry)
# --------------------------------------------------------------------------

HEADER_SEARCH_LINES = 6         # the column header is among a page's first lines
WORD_MATCH = 0.6                # how alike a read word must be to a header or title word (scans misread letters)
LABEL_MATCH = 0.7               # ... and to a label column's word
LABEL_CODE_ROWS = 3             # rows starting with a code that prove a label column whose word the scan garbled
GROUPS_SHOWN = 8                # report titles listed in the notes; more than this are not grouped (titles misread)
RE_YEAR_ANY = re.compile(r"(?<!\d)(20\d\d)")     # a year inside a misread token: glued to BUDGET, or one digit too many


def _likeness(token, word):
    """How alike a read token is to a printed word, letters only (difflib ratio; 0 for under three letters)."""
    from difflib import SequenceMatcher
    t = re.sub(r"[^A-Za-z]", "", token).upper()
    return SequenceMatcher(None, t, word).ratio() if len(t) >= 3 else 0


def _has_word(tokens, word, cutoff):
    """Is `word` among the tokens, or two neighbouring tokens read apart ('Acco int')?"""
    return any(_likeness(t, word) >= cutoff for t in list(tokens) + [a + b for a, b in zip(tokens, tokens[1:])])


def _report_page(lines, spec):
    """One page against a `line_items` spec -> {kind, header, title, years} or None when it has no column header.

    kind: 'line_items', or why not: 'no title' (a header with no report title above it), 'labels' (a summary report:
    not every label column of a line-item report)."""
    header_at = None
    for i, line in enumerate(lines[:HEADER_SEARCH_LINES]):
        if all(_has_word(line.split(), w, WORD_MATCH) for w in spec["header_words"]):
            header_at = i
            break
    if header_at is None:
        return None
    header = lines[header_at].split()
    first_year = next((k for k, t in enumerate(header) if RE_YEAR_ANY.search(t)), len(header))
    years = [int(y) for t in header for y in RE_YEAR_ANY.findall(t)][:2]
    title = next((ln for ln in lines[:header_at]
                  if any(_has_word(ln.split(), w, WORD_MATCH) for w in spec["title_words"])), None)
    body = [ln.split() for ln in lines[header_at + 1:]]
    lead = [next((t for t in toks if re.search(r"[A-Za-z0-9]", t)), "") for toks in body]   # each row's first token
    missing = []
    for word, code in spec["labels"].items():
        if _has_word(header[:first_year], word, LABEL_MATCH):
            continue
        if code and sum(bool(re.match(code, t)) for t in lead) >= LABEL_CODE_ROWS:
            continue
        missing.append(word)
    kind = "no title" if title is None else ("labels" if missing else "line_items")
    return {"kind": kind, "header": " ".join(header), "title": title, "years": years, "missing": missing}


def _report_pages(page_texts, spec):
    """The line-item report pages of a book read by x-position, its printed years and what was left out.

    Returns {pages, years, layout, groups, notes}: `years` the two year columns in printed order (the pair most
    header lines print), `layout` the columns in detect's layout shape, `groups` (title as read, pages) for runs of
    pages under one report title, `notes` every page with a column header that is not placed, with the reason."""
    found = {p: r for p in sorted(page_texts)
             if (r := _report_page([ln for ln in page_texts[p].splitlines() if ln.strip()], spec))}
    pages = [p for p, r in found.items() if r["kind"] == "line_items"]
    notes = []
    pairs = Counter(tuple(found[p]["years"]) for p in pages if len(found[p]["years"]) == 2)
    years = list(pairs.most_common(1)[0][0]) if pairs else None
    if pages and years is None:
        notes.append(f"line-item pages found but no header printed two years; years not placed (pages "
                     f"{page_ranges(pages)[:8]})")
    odd = [p for p in pages if years and len(found[p]["years"]) == 2 and found[p]["years"] != years]
    short = [p for p in pages if len(found[p]["years"]) < 2]
    if odd:
        notes.append(f"line-item pages {page_ranges(odd)} print years other than {years}; check them")
    if short and years:
        notes.append(f"line-item pages {page_ranges(short)}: header years misread; {years} assumed from the other "
                     f"pages")
    for why, text in (("no title", "a column header but no report title above it (a department page?)"),
                      ("labels", "a column header without every line-item label column (a summary report?)")):
        left = [p for p, r in found.items() if r["kind"] == why]
        if left:
            labels = sorted({w for p in left for w in found[p]["missing"]})
            notes.append(f"not placed: pages {page_ranges(left)}: {text}"
                         + (f"; missing {', '.join(labels)}" if labels else ""))
    groups = []
    for p in pages:
        title = re.sub(r"\s+", " ", found[p]["title"] or "").strip()
        if groups and groups[-1]["title"] == title and groups[-1]["pages"][-1] == p - 1:
            groups[-1]["pages"].append(p)
        elif groups and groups[-1]["title"] == title and all(q not in page_texts or not page_texts[q].strip()
                                                             for q in range(groups[-1]["pages"][-1] + 1, p)):
            groups[-1]["pages"].append(p)        # a blank page inside a report does not end it
        else:
            groups.append({"title": title, "pages": [p]})
    groups = [{"title": g["title"], "pages": page_ranges(g["pages"])} for g in groups]
    if len(groups) > GROUPS_SHOWN:
        notes.append(f"report groupings not placed: the title above the header reads differently on {len(groups)} "
                     f"runs of pages (a scanned book?); group the line-item pages by fund and side by hand")
    elif groups:
        notes.append("line-item reports: " + "; ".join(f"{g['title']!r} pages {g['pages']}" for g in groups))
    layout = None
    if pages and years:
        texts = [f"{y} {spec['figure'].upper()}" for y in years]
        layout = {"name": "layout_1",
                  "columns": [{"text": t, "header": f"^{t}$", "fiscal_year": y, "figure": spec["figure"]}
                              for t, y in zip(texts, years)],
                  "header_last_line": ".*".join(spec["header_words"]), "pages_seen": len(pages),
                  "example_page": pages[0], "pages": page_ranges(pages), "continuation_pages": []}
    return {"pages": pages, "years": years, "layout": layout, "groups": groups, "notes": notes}


# --------------------------------------------------------------------------
# Pages of a uniform state form (its signature's `form` entry): every page names its section in a title line
# --------------------------------------------------------------------------

FORM_TITLE_LINES = 3            # the form's title line is among a page's first lines


def _form_lines(text, form):
    """A page's lines without the form's page furniture (header, print stamp, column heading, page number)."""
    skip = [re.compile(p, re.I) for p in form["skip"]]
    return [ln for ln in (s.strip() for s in text.splitlines()) if ln and not any(rx.search(ln) for rx in skip)]


def _form_pages(page_texts, form):
    """The pages of a uniform form, by role, from the section name each page prints after the form's title.

    A file can hold the form more than once (a printing for public inspection and the final one): each printing
    starts its money pages at the `copy_start` role. The FIRST printing is placed (the one the repo's reader reads);
    every other one is listed in the notes, with its print stamp and whether its money pages read the same.

    Returns {pages, years, layout, title, entity, start, end, copies, notes}: `pages` {role: page ranges}, `years`
    the stored year (the ending year of the printed `<start>-<end>`, or the start year when the form says so), and
    `layout` the form's one amount column in detect's layout shape."""
    title_rx = re.compile(form["title"], re.I)
    roles = {r: re.compile(p, re.I) for r, p in form["sections"].items()}
    printed_rx = re.compile(form["printed"], re.I)
    entity_rx = re.compile(form["entity"], re.I)
    info, notes = {}, []
    for p in sorted(page_texts):
        lines = [ln.strip() for ln in page_texts[p].splitlines() if ln.strip()]
        head = lines[:FORM_TITLE_LINES]
        at = next((i for i, ln in enumerate(head) if title_rx.match(ln)), None)
        if at is None:
            continue
        m = title_rx.match(head[at])
        section = head[at][m.end():].strip()
        if not section:          # the title and its section name were read as two lines
            near = [head[i] for i in (at - 1, at + 1) if 0 <= i < len(head)]
            section = next((s for s in near if any(rx.search(s) for rx in roles.values())), near[0] if near else "")
        stamps = [tuple(int(x) for x in s.groups()) for ln in lines if (s := printed_rx.match(ln))]
        names = [e["name"] for ln in lines if (e := entity_rx.match(ln))]
        info[p] = {"role": next((r for r, rx in roles.items() if rx.search(section)), None),
                   "title": re.sub(r"\s+", " ", m["title"]), "start": int(m["start"]), "end": int(m["end"]),
                   "printed": max(((y, mo, d) for mo, d, y in stamps), default=None), "entity": names}
    copies = []
    for p in sorted(info):
        starts = info[p]["role"] == form["copy_start"]
        if not copies or (starts and any(info[q]["role"] == form["copy_start"] for q in copies[-1])):
            copies.append([p])
        else:
            copies[-1].append(p)

    def start_stamp(copy):
        return next((info[q]["printed"] for q in copy if info[q]["role"] == form["copy_start"]), None)

    # A printing opens with pages before its money pages (the state's validations sheet): a page with no section role
    # at the end of one printing that carries the NEXT printing's stamp, not its own, belongs to the next printing.
    for k in range(1, len(copies)):
        new, old = start_stamp(copies[k]), start_stamp(copies[k - 1])
        while (len(copies[k - 1]) > 1 and new and new != old and info[copies[k - 1][-1]]["role"] is None
               and info[copies[k - 1][-1]]["printed"] == new):
            copies[k].insert(0, copies[k - 1].pop())
    out = {"pages": {}, "years": None, "layout": None, "title": None, "entity": None, "start": None, "end": None,
           "copies": [], "notes": notes}
    if not copies:
        notes.append("no page prints the form's title line; pages not placed")
        return out

    def role_pages(copy):
        return {r: [p for p in copy if info[p]["role"] == r] for r in roles}

    def stamp(copy):
        return max((info[p]["printed"] for p in copy if info[p]["role"] and info[p]["printed"]), default=(0, 0, 0))

    chosen = 0               # the first printing: what the repo's reader takes (a later one is listed in the notes)
    pick = role_pages(copies[chosen])
    for role, pages in pick.items():
        if pages:
            out["pages"][role] = page_ranges(pages)
        else:
            notes.append(f"form section {role!r} ({form['sections'][role]}) not found on any page")
    for i, copy in enumerate(copies):
        rp = role_pages(copy)
        printed = stamp(copy)
        out["copies"].append({"pages": page_ranges(copy), "printed": "%d-%02d-%02d" % printed if printed[0] else None,
                              "placed": i == chosen})
        if i == chosen:
            continue
        same = [r for r in roles if len(rp[r]) == len(pick[r]) and rp[r]
                and all(_form_lines(page_texts[a], form) == _form_lines(page_texts[b], form)
                        for a, b in zip(rp[r], pick[r]))]
        differ = [r for r in roles if r not in same and (rp[r] or pick[r])]
        notes.append(f"the form is printed more than once: pages {page_ranges(copy)} are another printing "
                     f"(stamp {out['copies'][-1]['printed']}); the first printing, pages "
                     f"{page_ranges(copies[chosen])}, is placed (the one the reader reads; stamp "
                     f"{out['copies'][chosen]['printed']}). The other printing's money pages read the same as it for "
                     f"{', '.join(same) or 'no section'}"
                     + (f"; DIFFERENT for {', '.join(differ)}: choose the printing to read" if differ else ""))
    first = info[min(p for ps in pick.values() for p in ps)] if any(pick.values()) else info[copies[chosen][0]]
    out.update(title=first["title"], start=first["start"], end=first["end"])
    spans = {(info[p]["start"], info[p]["end"]) for p in copies[chosen]}
    if len(spans) > 1:
        notes.append(f"the title prints more than one year span: {sorted(spans)}; the first money page's is used")
    if first["end"] != first["start"] + 1:
        notes.append(f"the title prints {first['start']}-{first['end']}, not one fiscal year; check the book year")
    names = Counter(n for p in copies[chosen] for n in info[p]["entity"])
    if names:
        out["entity"] = names.most_common(1)[0][0]
        if len(names) > 1:
            notes.append(f"the pages name more than one entity: {dict(names)}; the most common is used")
    else:
        notes.append("no page names the entity; entity not set")
    year = first["end"] if form.get("year", "end") == "end" else first["start"]
    out["years"] = [year]
    placed = sorted(p for ps in pick.values() for p in ps)
    if placed:
        out["layout"] = {"name": "layout_1",
                         "columns": [{"text": form["figure"].upper(), "header": "", "fiscal_year": year,
                                      "figure": form["figure"]}],
                         "header_last_line": "", "pages_seen": len(placed), "example_page": placed[0],
                         "pages": page_ranges(placed), "continuation_pages": []}
    return out


REPORT_PAGE_ROWS = 6            # a report's cover block (heading, fund title, period) is among a page's first lines


def _variance_reports(page_texts, sig):
    """The reports of a variance_rows PDF: where they are, which two years they print and which funds they cover.

    A report starts with the heading its signature's `reports.heading` describes (\"<fund title>- <y0>/<y1> Budgeted
    <side>\"); every page of a report, headed or continued, repeats the column header line (`sig['page']`). The
    first report page also prints a cover block: a heading line, the fund title and the period the reports cover.

    Returns {pages, reports [{fund, side, page, years}], years, period, cover, notes}: `pages` the page numbers of the
    reports, `years` the pair most headings print, `period` the (start year, end year) of the printed period, and
    `cover` the cover's heading line (the line above the first fund title), or None."""
    spec = sig["reports"]
    heading, period_rx = re.compile(spec["heading"], re.I), re.compile(spec["period"])
    header_rx = re.compile(sig["page"], re.M | re.I)
    pages, reports, notes = [], [], []
    cover = period = None
    for p in sorted(page_texts):
        text = page_texts[p]
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in text.splitlines() if ln.strip()]
        if not header_rx.search(text):
            continue
        pages.append(p)
        for i, ln in enumerate(lines):
            m = heading.match(ln)
            if not m:
                continue
            fund = m["fund"].strip()
            reports.append({"fund": fund, "side": m["side"], "page": p, "years": (int(m["y0"]), int(m["y1"]))})
            if cover is None:
                near = lines[max(0, i - REPORT_PAGE_ROWS):i]
                if fund in near and near.index(fund) >= 1:
                    cover = near[near.index(fund) - 1]
            if period is None and (found := period_rx.search(" ".join(lines[max(0, i - REPORT_PAGE_ROWS):i]))):
                period = (int(found["y0"]), int(found["y1"]))
    pairs = Counter(r["years"] for r in reports)
    years = list(pairs.most_common(1)[0][0]) if pairs else None
    if len(pairs) > 1:
        notes.append(f"the report headings print more than one year pair: {sorted(pairs)}; {years} is the most common")
    if not reports:
        notes.append("no page prints a report heading (\"<fund title>- <year>/<year> Budgeted <side>\"); funds and "
                     "years not placed")
    elif period is None:
        notes.append("no page prints the period the reports cover; the budget year is the newest heading year")
    elif years and period[1] != max(years):
        notes.append(f"the period ends in {period[1]} but the headings' newest year is {max(years)}; check the year")
    return {"pages": pages, "reports": reports, "years": years, "period": period, "cover": cover, "notes": notes}


def _resolution_page(page_texts, sig):
    """The page of a budget_resolution PDF that holds the figures, and what that page prints of the book YAML's keys.

    Returns {page, number, year, label, adoption, notes}: `label` the resolution's number as the book YAML writes it,
    `year` the budget year (the receipts row's), `adoption` the ISO date a proposal is on record until (None when the
    page prints none: an adopted resolution), each None when not printed."""
    spec = sig["resolution"]
    page_rx = re.compile(sig["page"], re.M | re.I)
    found = [p for p in sorted(page_texts) if page_rx.search(page_texts[p])]
    out = {"page": None, "number": None, "year": None, "label": None, "adoption": None, "notes": []}
    if len(found) != 1:
        out["notes"].append(f"{len(found)} pages print the receipts row (pages {found[:8]}); page not placed")
        return out
    out["page"] = found[0]
    flat = re.sub(r"\s+", " ", page_texts[found[0]])
    if m := re.search(spec["number"], flat, re.I):
        out["number"] = int(m["number"])
        out["label"] = spec["label"].format(**m.groupdict())
    else:
        out["notes"].append("no resolution number on the page; resolution and title not set")
    if m := re.search(spec["year"], flat, re.I):
        out["year"] = int(m["year"])
    else:
        out["notes"].append("no receipts row names a year; budget_year not set")
    if m := re.search(spec["inspection"], flat, re.I):
        try:
            out["adoption"] = datetime.strptime(m["date"], spec["date_format"]).date().isoformat()
        except ValueError:
            out["notes"].append(f"the adoption date {m['date']!r} does not read as {spec['date_format']}; edition not set")
    return out



COLUMN_FAMILIES = {LINEITEM_FAMILY} | {f for f, s in FAMILY_SIGNATURES.items() if "form" in s}
# The families whose printed columns (year + figure) detection places: stacked headers, or a form's one column.


def _staffing_like(text):
    """A page that is part of a staffing schedule though it has no STAFFING title (a continuation page, or one that
    holds only the closing 'TOTAL ... EMPLOYEES' rows). The same test extract_layout.extract() applies."""
    return "PROJECTION" not in text.upper() and (
        "STAFFING SCHEDULE" in text
        or bool(re.search(r"^TOTAL\b.*\bEMPLOYEES\b", text, re.M))
        or sum(bool(re.match(r"^\d{7,8} \d{6} ", ln)) for ln in text.splitlines()) >= 3)


def _starts_mid_table(text):
    first = next((ln for ln in text.splitlines() if ln.strip()), "")
    return bool(re.match(r"^(?:\d{7,9} \d{6} |TOTAL\b)", first))


def _with_continuations(marked, page_texts, taken):
    """Pages titled STAFFING plus the untitled pages that run on from one (`_staffing_like`), in page order.

    Only a run directly after a titled page counts, and an untitled page must start on a coded row or a TOTAL row
    (a table of its own, with a heading line, is not a continuation), so a table elsewhere that happens to have org +
    object code rows is not taken for staffing."""
    out, marked, running = [], set(marked), False
    for page in sorted(page_texts):
        if page in marked:
            out.append(page)
            running = True
        elif running and page not in taken and _starts_mid_table(page_texts[page]) \
                and _staffing_like(page_texts[page]):
            out.append(page)
        else:
            running = False
    return out


READING_MIN_PAGES = 2           # pages where drawing order finds a coded row the word boxes lose: a spreadsheet print


def _coded(text):
    """A line-item row: an org code and an object code, then more."""
    words = text.split()
    return len(words) > 2 and bool(RE_ORG.match(words[0])) and bool(RE_OBJ.match(words[1]))


def _reading(pdf_path, source, pages):
    """How the line-item pages are read -> ('word_boxes' | 'char_rows', the pages that decided it).

    A book printed from a spreadsheet draws one cell at a time, so a long title that overflows into the next column
    interleaves with it when the words are sorted by position: the word-box reading loses that row's code or amounts.
    Rebuilding the rows from the characters in drawing order (`extract_budget.rows_from_chars`) keeps them. A book is
    `char_rows` when, on at least READING_MIN_PAGES of its line-item pages, the drawing-order reading finds more coded
    rows than the word boxes do. A scanned book has no characters: word boxes."""
    if source != "text":
        return "word_boxes", []
    import pdfplumber
    import extract_budget
    gains = []
    with pdfplumber.open(pdf_path) as pdf:
        for n in sorted(pages):
            page = pdf.pages[n - 1]
            boxes = sum(_coded(ln.text) for ln in load_text_page_lines(page))
            drawn = sum(_coded(text) for _top, text in extract_budget.page_lines(page)[0])
            if drawn > boxes:
                gains.append(n)
                if len(gains) >= READING_MIN_PAGES:
                    break
    return ("char_rows" if len(gains) >= READING_MIN_PAGES else "word_boxes"), gains


def _plain_header(header):
    """The header regex as people write it in a book YAML: '^2025\\ ACTUAL$' -> '^2025 ACTUAL$' (same match)."""
    return header.replace("\\ ", " ")


def detect_columns(pdf_path, source="text", gov=None):
    """Read the book's column headers and describe them for review. `gov` is accepted for the caller's symmetry
    with infer_config; the detection itself never consults it (the fund/department maps are P4-3's)."""
    sigs, staff_rows, pages_of, staffing_pages, page_texts, coded_rows, continued = _scan(pdf_path, source)
    layouts, notes, side = _build_layouts(sigs, pages_of)
    layout_pages, layout_texts, unplaced = side["pages"], side["texts"], side["unplaced"]
    cont_pages = {}                                  # layout name -> header-less pages that continue it
    for page, sig in continued.items():
        if sig in side["sig_layout"]:
            cont_pages.setdefault(side["sig_layout"][sig], []).append(page)

    out_layouts, line_pages = [], []
    for lay in layouts:
        pages = sorted(layout_pages[lay["name"]])
        bare = [p for p in pages if not coded_rows.get(p)]
        if len(bare) == len(pages):
            # A header block over a page with no coded rows (a summary table titled "2025 PROPOSED BUDGET"):
            # not a line-item layout, so its columns are not placed.
            heading = " | ".join(layout_texts[lay["name"]])
            unplaced.append({"what": "header", "text": heading, "position": None, "header_block": heading,
                             "reason": "header block but no org/object coded rows (summary page?)",
                             "pages": bare})
            continue
        if bare:
            notes.append(f"{lay['name']}: header on page(s) {bare[:8]} but no coded rows there; left out of its pages")
            pages = [p for p in pages if p not in bare]
        cont = cont_pages.get(lay["name"], [])
        line_pages += pages + cont
        out_layouts.append({
            "name": lay["name"],
            "columns": [{"text": text, "header": _plain_header(c["header"]), "fiscal_year": c["fiscal_year"],
                         "figure": c["figure"]} for text, c in zip(layout_texts[lay["name"]], lay["columns"])],
            "header_last_line": lay["header_last_line"],
            "pages_seen": len(pages), "example_page": pages[0], "pages": page_ranges(pages),
            "continuation_pages": page_ranges(cont)})
    family, evidence = match_family(page_texts, len(line_pages))
    if family is None:
        found = ", ".join(f"{k} ({v} pages)" for k, v in sorted(evidence.items())) or "none"
        notes.append(f"layout family not placed: signatures met: {found}")

    taken = set(line_pages) | {p for ps in pages_of.values() for p in ps} | set(continued)
    staffing_pages = _with_continuations(staffing_pages, page_texts, taken)
    years = None
    form_result = None
    spec = FAMILY_SIGNATURES.get(family or "", {}).get("line_items")
    form = FAMILY_SIGNATURES.get(family or "", {}).get("form")
    if spec:
        # A family read by x-position: its line-item report pages and printed years come from its signature's
        # `line_items` entry, not from stacked column headers (it has none of those).
        rep = _report_pages(page_texts, spec)
        line_pages, years = rep["pages"], rep["years"]
        notes.extend(rep["notes"])
        out_layouts = [rep["layout"]] if rep["layout"] else []
        if not line_pages:
            notes.append(f"{family}: no page matches the line-item report of the family signature; pages not placed")
    elif form:
        # A uniform form: every page names its section, so the pages are placed by role (revenue, spending, ...)
        # and its one amount column (the budget year) comes from the title's printed year span.
        form_result = _form_pages(page_texts, form)
        line_pages, years = [], form_result["years"]
        notes.extend(form_result["notes"])
        out_layouts = [form_result["layout"]] if form_result["layout"] else []
    elif family == "capital_matrix":
        notes.append("capital_matrix: one project table; its reader (scripts/extract_capital.py) reads the printed "
                     "amount columns and the section totals from each page, so no column placement is reported here")
    elif family and family != LINEITEM_FAMILY and not {"reports", "resolution"} & set(FAMILY_SIGNATURES[family]):
        notes.append(f"{family}: this module places the printed columns of lineitem_columns books only; "
                     f"the columns of a {family} book are not read here")
    reading, reading_pages = "word_boxes", []
    if family == LINEITEM_FAMILY and line_pages:
        reading, reading_pages = _reading(pdf_path, source, line_pages)
        if reading == "char_rows":
            notes.append(f"reading char_rows: on pages {reading_pages} the characters in drawing order give coded rows "
                         f"the word boxes lose (a book printed from a spreadsheet, long titles overflow); check "
                         f"note_fonts and the staffing columns, which are not drafted")
    sig = FAMILY_SIGNATURES.get(family or "", {})
    reports = resolution = None
    if "reports" in sig:
        # a family of per-fund reports: the pages, the two years and the funds come from what the reports print
        reports = _variance_reports(page_texts, sig)
        line_pages, years = reports["pages"], reports["years"]
        notes.extend(reports["notes"])
    elif "resolution" in sig:
        resolution = _resolution_page(page_texts, sig)
        notes.extend(resolution["notes"])
    staff_row = list(staff_rows.most_common(1)[0][0]) if staff_rows else None
    if staffing_pages and staff_row is None:
        notes.append("staffing pages found but no staffing header could be read; staffing.row not placed")
    pages = {}
    if line_pages:
        pages["line_items"] = page_ranges(line_pages)
    if form_result:
        pages.update(form_result["pages"])
    if staffing_pages:
        pages["staffing"] = page_ranges(staffing_pages)
    return {
        "source_doc": Path(pdf_path).name, "source": source, "page_count": len(page_texts),
        "layout_family": family,
        "inherit_header": bool(continued) and any(p in line_pages for p in continued), "family_evidence": evidence,
        "layouts": out_layouts, "pages": pages, "years": years,
        "staffing": {"row": staff_row, "pages": page_ranges(staffing_pages)} if staffing_pages else None,
        "unplaced": unplaced, "notes": notes, "reading": reading, "reports": reports, "resolution": resolution,
        "form": ({k: form_result[k] for k in ("title", "entity", "start", "end", "copies")}
                 | {"kind": (form or {}).get("kind")} if form_result else None),
    }


def columns_of(result):
    """Every placed column of a detect result as (fiscal_year, figure), in layout order, first sight only."""
    seen = []
    for lay in result["layouts"]:
        for c in lay["columns"]:
            pair = (c["fiscal_year"], c["figure"])
            if pair not in seen:
                seen.append(pair)
    return seen


def main(argv=None):
    ap = argparse.ArgumentParser(description="Detect each printed column's year and figure, and the layout family.")
    ap.add_argument("book", type=Path, metavar="PDF")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--source", choices=["text", "ocr"], help="default: decided from the text share of the pages")
    ap.add_argument("--json", action="store_true", help="print the whole result as JSON")
    args = ap.parse_args(argv)
    gov = govconfig.resolve_government(args.gov) if args.gov else None
    source = args.source
    if source is None:
        import ingest
        source = "text" if ingest.text_share(args.book)[0] >= ingest.TEXT_BOOK_SHARE else "ocr"
    res = detect_columns(args.book, source, gov)
    if args.json:
        print(json.dumps(res, indent=2, default=str))
        return 0
    print(f"{res['source_doc']} ({source}, {res['page_count']} pages): family {res['layout_family']} "
          f"{res['family_evidence']}")
    for lay in res["layouts"]:
        print(f"  {lay['name']}: pages {lay['pages']}  last line /{lay['header_last_line']}/")
        for c in lay["columns"]:
            print(f"    {c['fiscal_year']} {c['figure']:<18} {c['header']}")
    print("  pages:", res["pages"])
    if res["staffing"]:
        print("  staffing row:", res["staffing"]["row"])
    for u in res["unplaced"]:
        print(f"  NOT PLACED column {u['text']!r} ({u['reason']}) pages {u['pages'][:8]}")
    for n in res["notes"]:
        print("  note:", n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
