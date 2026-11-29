#!/usr/bin/env python3
"""Detect page kinds and headings from a read step's words.tsv (Phase 4 detect A).

Reads gov.review/<stem>/words.tsv (word,x0,x1,top,bottom,font,size,page) and, for every
page, classifies it into one of:

    line_items | summary | staffing | balance | narrative

then writes gov.review/<stem>/headings.csv with columns
    page, heading, guessed_role, confidence

The signals are the ones the extractors already use, so this detector stays in step
with them instead of inventing a second view of the same pages:

  * FUND BALANCE PROJECTION  (fund_balance.find_page)            -> balance
  * STAFFING SCHEDULE / the staffing header row (ingest._staffing_row,
    ingest.STAFF_HEADER) / a "TOTAL ... EMPLOYEES" row, or enough
    FT/PT rows next to account codes (extract_layout.is_staffing) -> staffing
  * account-code rows "<7-9 digits> <6 digits> ..."               -> line_items
  * a rolled-up summary table: header-token rows (ingest.HEADER_WORDS /
    _is_header_token) with a "SUMMARY" title and a TOTAL - X row   -> summary
  * everything else                                                -> narrative

A page that shows none of these signals is reported as narrative with a low
confidence rather than silently guessed into a table kind.  The font column is used
only as an extra hint for the heading text (bold = more likely a section title); the
font model itself (note vs table fonts) is extract_budget.py's, and is NOT re-derived
here.  No government name, year or fund name appears in this file.

Usage:
    python scripts/detect_pages.py <words.tsv> [--out <headings.csv>]
    (loaded by budget.py's detect subcommand; the function it calls is `run`.)
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import extract_layout
import ingest

# A budget table column header ends in one of these last-line patterns; a page whose
# first lines all read as header tokens (year / figure word) is not narrative.
RE_ORG = re.compile(r"^\d{7,9}$")
RE_OBJ = re.compile(r"^\d{6}$")
RE_ORG_OBJ = re.compile(r"^\d{7,9}\s+\d{6}\b")
RE_FT_PT = re.compile(r"\b(?:FT|PT|F/PART|FI/PT)\b")
RE_BOLD = re.compile(r"Bold", re.I)
RE_HEAVY_TITLE = re.compile(r"(?:SUMMARY|SCHEDULE|PROJECTION|FUND|BUDGET|REVENUE|EXPENSE)")


def group_words(records, unit=1.0):
    """Cluster words.tsv rows into lines by vertical position.

    `unit` is 1.0 point for a text-layer words.tsv and ~dpi/72 pixels for an OCR
    words.tsv (budget.py writes the same columns either way).  Words within a visual
    line are joined in x order; the returned list is top-sorted.
    """
    tol = 2.5 if unit <= 1.0 else 10.0
    lines = []
    for r in sorted(records, key=lambda r: float(r["top"])):
        top = float(r["top"])
        placed = False
        for ln in lines:
            if abs(ln["top"] - top) <= tol:
                ln["words"].append(r)
                placed = True
                break
        if not placed:
            lines.append({"top": top, "words": [r]})
    out = []
    for ln in lines:
        ws = sorted(ln["words"], key=lambda r: float(r["x0"]))
        out.append((ln["top"], ws))
    return out


def line_text(ws):
    return " ".join(w["word"] for w in ws)


def account_code_rows(lines):
    """How many lines start with an account code '<org> <object>'."""
    return sum(1 for _, ws in lines if RE_ORG_OBJ.match(line_text(ws)))


def derive_kind(lines):
    """(kind, confidence, why) for one page's grouped lines.

    `lines` is [(top, [word-dicts])].  `_staffing_row` needs the extract_layout
    Line/Word shape, so words are wrapped once here rather than re-implemented.
    """
    wrapped = []
    for top, ws in lines:
        wrapped.append(extract_layout.Line(
            [extract_layout.Word(w["word"], float(w["x0"]),
                                 float(w["top"]),
                                 float(w["x1"]) - float(w["x0"]),
                                 float(w["bottom"]) - float(w["top"]), 100.0)
             for w in ws]))
    text = "\n".join(l.text for l in wrapped)
    upper = text.upper()
    first8 = "\n".join(l.text for l in wrapped[:8]).upper()

    # balance: the reserve walk (fund_balance.py finds it the same way)
    if "FUND BALANCE PROJECTION" in first8:
        return "balance", 0.98, "FUND BALANCE PROJECTION in page head"

    # staffing: schedule title, the staffing header row, a TOTAL..EMPLOYEES row,
    # or enough FT/PT rows next to account codes (extract_layout.is_staffing).
    st_row = ingest._staffing_row(wrapped)
    if "STAFFING SCHEDULE" in upper or st_row \
            or re.search(r"^TOTAL\b.*\bEMPLOYEES\b", text, re.M) \
            or (account_code_rows(lines) >= 3 and len(RE_FT_PT.findall(upper)) >= 3):
        why = "STAFFING SCHEDULE" if "STAFFING SCHEDULE" in upper else \
              ("staffing header row" if st_row else "TOTAL..EMPLOYEES / FT-PT rows")
        return "staffing", 0.92, why

    # line items: account-code rows make it a detail table
    if account_code_rows(lines) >= 1:
        return "line_items", 0.9, f"{account_code_rows(lines)} account-code rows"

    # summary: a rolled-up revenue/expenditure table --- no account codes, a SUMMARY
    # title and a TOTAL - X closing row.  Requiring the printed word "SUMMARY" keeps
    # ambiguous header+total pages (line-item continuations, positions tables) out of
    # this kind; they fall through to narrative and are reported at low confidence.
    total_rows = sum(1 for _, ws in lines if line_text(ws).startswith("TOTAL"))
    if "SUMMARY" in upper and total_rows >= 1:
        return "summary", 0.85, "SUMMARY title + TOTAL row"

    return "narrative", 0.45, "no account codes, staffing, balance or summary signal"


def heading_for(lines, kind):
    """The most title-like line of a page, or '' when none stands out.

    Prefers a short all-caps / bold line near the top that names the section (contains
    a title word).  Falls back to the first all-caps line that is not a table header.
    This is a hint only -- the kind above is the real result.
    """
    def score(ws):
        wstext = line_text(ws)
        if not wstext.strip():
            return -1
        bold = any(RE_BOLD.search(w.get("font", "")) for w in ws)
        title_word = bool(RE_HEAVY_TITLE.search(wstext.upper()))
        caps = wstext.isupper() and not any(c.isdigit() for c in wstext)
        s = 0
        if bold:
            s += 2
        if caps:
            s += 2
        if title_word and 1 < len(wstext.split()) <= 8:
            s += 2
        if any(_is_table_header_token(t) for t in wstext.split()):
            s -= 1
        return s

    candidates = [ws for _, ws in lines if score(ws) >= 3]
    if not candidates:
        return ""
    candidates.sort(key=lambda ws: (score(ws), -float(ws[0]["top"])), reverse=True)
    return line_text(candidates[0]).strip()


def _is_table_header_token(t):
    return t.upper() in ingest.HEADER_WORDS or re.fullmatch(r"(20\d\d)", t) is not None


def detect(words_tsv, unit=1.0):
    """Classify every page; returns [dict(page, heading, guessed_role, confidence)]."""
    pages = defaultdict(list)
    with open(words_tsv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            pages[row["page"]].append(row)

    rows = []
    for pg in sorted(pages, key=lambda p: int(p)):
        lines = group_words(pages[pg], unit)
        kind, conf, why = derive_kind(lines)
        heading = heading_for(lines, kind)
        rows.append({
            "page": int(pg),
            "heading": heading,
            "guessed_role": kind,
            "confidence": f"{conf:.2f}",
            "_why": why,
        })
    return rows


def run(words_tsv, out_csv, unit=1.0):
    """Detect page kinds and headings; write headings.csv. Returns the row list."""
    rows = detect(words_tsv, unit)
    with open(out_csv, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["page", "heading", "guessed_role", "confidence"])
        for r in rows:
            writer.writerow([r["page"], r["heading"], r["guessed_role"], r["confidence"]])
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("words_tsv", type=Path, help="the read step's words.tsv")
    ap.add_argument("--out", type=Path, required=True, help="headings.csv to write")
    ap.add_argument("--unit", type=float, default=1.0,
                    help="coordinates per point (1.0 = text layer, ~4 = 300dpi OCR)")
    args = ap.parse_args(argv)
    return run(args.words_tsv, args.out, args.unit)


if __name__ == "__main__":
    main()
