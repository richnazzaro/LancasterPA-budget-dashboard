"""Detect B: what each printed column of a budget book means (year + figure), and which layout family reads it.

Loaded by `budget.py detect`. Lifted from ingest.py (Phase 4, P4-2): `_header_signature`, `_column_meaning`,
`_staffing_row` and `infer_config` behave exactly as they did there (`infer_config` here and `ingest.infer_config`
return the same config for the same book). On top of that, `detect_columns()` returns a structured result a person can review:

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

Nothing here names a government or a year: the headers are read from the pages, and `FAMILY_SIGNATURES` below is the
one table where a new family is described (engine code, once).

    python scripts/detect_columns.py <pdf> [--gov ID] [--source text|ocr] [--json]
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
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
            columns.append({"header": header, "fiscal_year": y, "doc_type": kind})
        pages = pages_of[(texts, last_line)]
        if any(c["doc_type"] is None or c["fiscal_year"] is None for c in columns):
            # Cover pages, "2024 BUDGET" titles, garbled headers: not a table
            # layout we understand. Listed so a person can check them.
            notes.append(f"header {' | '.join(texts)!r} on page(s) {pages[:8]} not "
                         f"understood; ignored. If those pages hold line items, add a layout.")
            for pos, (text, c) in enumerate(zip(texts, columns)):
                if c["doc_type"] is None or c["fiscal_year"] is None:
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
            pair = (c["fiscal_year"], c["doc_type"])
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
                       if c["doc_type"] == "proposed"),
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
                       f"doc_type against the printed header, the staffing row order, and "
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
        "staffing": {"columns": [{"fiscal_year": budget_year, "doc_type": "proposed"}],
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
        "min_pages": 1, "max_doc_pages": 3},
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
        n = sum(bool(pat.search(t)) for t in page_texts.values())
        if n >= sig["min_pages"]:
            evidence[family] = n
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
                         "figure": c["doc_type"]} for text, c in zip(layout_texts[lay["name"]], lay["columns"])],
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
    spec = FAMILY_SIGNATURES.get(family or "", {}).get("line_items")
    if spec:
        # A family read by x-position: its line-item report pages and printed years come from its signature's
        # `line_items` entry, not from stacked column headers (it has none of those).
        rep = _report_pages(page_texts, spec)
        line_pages, years = rep["pages"], rep["years"]
        notes.extend(rep["notes"])
        out_layouts = [rep["layout"]] if rep["layout"] else []
        if not line_pages:
            notes.append(f"{family}: no page matches the line-item report of the family signature; pages not placed")
    elif family and family != LINEITEM_FAMILY:
        notes.append(f"{family}: this module places the printed columns of lineitem_columns books only; "
                     f"the columns of a {family} book are not read here")
    staff_row = list(staff_rows.most_common(1)[0][0]) if staff_rows else None
    if staffing_pages and staff_row is None:
        notes.append("staffing pages found but no staffing header could be read; staffing.row not placed")
    pages = {}
    if line_pages:
        pages["line_items"] = page_ranges(line_pages)
    if staffing_pages:
        pages["staffing"] = page_ranges(staffing_pages)
    return {
        "source_doc": Path(pdf_path).name, "source": source, "page_count": len(page_texts),
        "layout_family": family,
        "inherit_header": bool(continued) and any(p in line_pages for p in continued), "family_evidence": evidence,
        "layouts": out_layouts, "pages": pages, "years": years,
        "staffing": {"row": staff_row, "pages": page_ranges(staffing_pages)} if staffing_pages else None,
        "unplaced": unplaced, "notes": notes,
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
