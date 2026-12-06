"""Extract and check a government's audited actuals from its Annual Comprehensive
Financial Reports (ACFR), budgetary basis.

    python scripts/extract_county_acfr.py            # every audited_report book of the government
    python scripts/extract_county_acfr.py 2024 2025  # some years
    python scripts/extract_county_acfr.py --gov <id> # a government (default: the only one with audited reports)

Each ACFR prints one "Schedule of Revenues, Expenditures, and Changes in Fund
Balances - Budget and Actual, Budgetary Basis" (or a "Budgetary Comparison
Statement") per budgeted fund, with four columns: Original budget, Final budget,
Actual, and Variance with final budget (positive / negative). The family covers
every statement of that shape: the fourth-from-left header words (Original, Final,
the actual column's own label, the variance label) place the columns, whatever the
actual column is called ("Actual Amounts", "Actual (GAAP Basis)").
governments/<id>/books/<pdf-name>.yaml (layout_family audited_report) names the
PDF pages (docs/history/COUNTY_RESEARCH.md, "ACFR actuals: import spec").

What a book names decides what is read beyond the schedules: `book_funds` on a
schedule ties its original budget to the government's budget books; `gaap_statement_page`
and `fund_balance_table_page` add the governmental funds statement and the ten-year
fund balance table (and their checks). A statement printed with sub-totals (Total
instruction, Total debt service ...) is checked line by line to each sub-total, and
one printing "Beginning of year" / "End of year" rows is read through them: those rows
are written (section fund_balance, row_type beginning / ending) and, per column,
beginning + net change = ending.

A schedule printed on two pages (`uses_page`: the first page's revenue and other
financing sources, the second page's expenditure and other financing uses) is read as
one schedule ending in two grand totals (sections sources and uses), its department
sub-totals printed with no label at all checked to the lines under their heading. Its
header may be printed on two lines, Original and Final above the actual column's label
and the variance label. `balance_sheet_page` and `fund_statement_page` add the primary
fund's balance-sheet lines (from "Fund Balance:" to "Total Fund Balance") and the
statement's beginning and ending fund balance and net change, and check them against
each other and against the year before.

The 2023 and 2024 text layers split many amounts ("3 ,398,006", "( 18,962,872)",
"$ 3 1,019,399"). As in county_rows.py, amounts are rebuilt by position, not by
splitting on spaces: the pieces of one amount touch (gap under 3 pt) while
columns are 15 pt or more apart, and each rebuilt amount goes to the column
whose header it sits under.

Checks inside each schedule (every column):
  - revenue lines add to Total revenues; expenditure lines to Total expenditures;
  - Excess = Total revenues - Total expenditures;
  - other financing lines add to their printed total, where one is printed;
  - Net change = Excess + other financing sources (uses);
  - each printed variance is the favourable difference from the final budget:
    Actual - Final for revenue, other financing and the net lines, and
    Final - Actual for expenditure.
Checks against the County's budget books (the book the site uses for the year):
  - General Fund original revenue = the book's General Fund revenue;
  - General Fund original expenditure + transfers out = the book's expenditure;
  - each special fund's original revenue + transfers in = the book's revenue,
    and its original expenditure = the book's expenditure.
Fund balances (Table 3, statistical section, GAAP / modified accrual): the
General Fund, other governmental funds and total, and the General Fund's
unassigned balance, for the ACFR's own year; the General Fund total must equal
the schedule's "Fund balance at December 31, modified accrual basis", and the
same year printed in a later ACFR's ten-year table must agree.

Every check allows the books' $5 rounding. A difference over $5 fails the run
unless governments/lancaster-county/notes/known_issues.csv lists it (same source_doc, page and label),
and is still written to the validation file with the note.

Writes, to the government's processed folder (data/processed/county/ for the County):
    actuals_acfr_<year>.csv         the schedule rows (budgetary basis)
    validation_acfr_<year>.csv      every check
    gaap_fund_balance_acfr.csv      Table 3 balances, or the balance sheet's fund balance lines (GAAP), one row
                                    per fund group x year / line
"""

import argparse
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import pdfplumber

sys.path.insert(0, str(Path(__file__).resolve().parent))
from county_rows import _cluster  # noqa: E402  (rows of words by position)
import govconfig  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FAMILY = "audited_report"   # the layout family this script reads (governments/<id>/books/*.yaml)
TOLERANCE = 5
PIECE_GAP = 3  # points: pieces of one split amount touch; columns are 15+ pt apart

COLUMNS = ["fiscal_year", "doc_type", "fund", "book_funds", "acfr_fund", "section", "row_type", "heading",
           "line", "basis", "original", "final", "actual", "variance", "source_doc", "source_page"]
CELLS = ["original", "final", "actual", "variance"]
VALIDATION_COLUMNS = ["check", "fund", "label", "column", "printed", "computed", "diff", "passed",
                      "source_doc", "source_page", "known_issue"]
GAAP_COLUMNS = ["fiscal_year", "group", "line", "amount", "basis", "source_doc", "source_page"]

NUM_RE = re.compile(r"^[$(]*[\d,.\-–]*[\d\-–][\d,.)]*$|^[$()]+$")
AMOUNT_RE = re.compile(r"^\(?\$?\(?([\d,]+|[-–])(?:\.00)?\)?$")   # whole dollars; a printed ".00" is allowed


def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def parse_amount(text):
    """'(1,234)' -> -1234, '-' -> 0. None when it is not an amount."""
    t = text.replace("$", "").replace(" ", "")
    if t in ("-", "–"):
        return 0
    m = AMOUNT_RE.match(t)
    if not m or not any(c.isdigit() for c in t):
        return None
    v = int(m.group(1).replace(",", ""))
    return -v if t.startswith("(") else v


def amounts_of(words):
    """Rebuild amounts from number pieces: [(text, x0, x1)] in x order, '$' dropped."""
    groups = []
    for w in sorted(words, key=lambda w: w["x0"]):
        if groups and w["x0"] - groups[-1][2] < PIECE_GAP:
            g = groups[-1]
            groups[-1] = (g[0] + w["text"], g[1], w["x1"])
        else:
            groups.append((w["text"], w["x0"], w["x1"]))
    out = []
    for text, x0, x1 in groups:
        text = text.replace("$", "")
        if text:
            out.append((text, x0, x1))
    return out


# --- budget-vs-actual schedules -----------------------------------------------------------------------

def _word(row, text):
    """The word of a clustered row with this text, or None."""
    return next((w for w in row if w["text"] == text), None)


def schedule_rows(page):
    """[(label, {cell: amount}, label indent)] for every printed row from the column header to the net change line,
    plus the rows below it (actual column only), and the basis the actual column is printed on.

    The header is one row (Original, Final, the actual column's label and the variance label side by side), or two:
    Original and Final above, the actual column's label and the variance label under them."""
    words = page.extract_words(x_tolerance=1.5, keep_blank_chars=False)
    rows = _cluster(words)
    header = None
    for i, r in enumerate(rows):
        texts = [w["text"] for w in r]
        if "Original" not in texts or "Final" not in texts:
            continue
        top = r
        if all(t in texts for t in ("Original", "Final", "(Negative)")):
            bottom = r
        else:
            # A header printed on two lines: the actual column's label and the variance label sit on the row under
            # Original and Final, a few points down.
            bottom = next((x for x in rows[i + 1:] if 0 < x[0]["top"] - r[0]["top"] <= 15
                           and _word(x, "(Negative)") is not None), None)
            if bottom is None:
                continue
        first, last, neg = _word(top, "Original"), _word(top, "Final"), _word(bottom, "(Negative)")
        if not first or not last or not neg:
            continue
        # The actual column is whatever label sits between Final and (Negative): "Actual", "(GAAP Basis)".
        between = [w for w in bottom if last["x1"] <= w["x0"] and w["x1"] <= neg["x0"]]
        if not between:
            continue
        actual = {"x0": min(w["x0"] for w in between), "x1": max(w["x1"] for w in between)}
        # A printed "(GAAP Basis)" under the actual column names the basis; otherwise it is the budgetary basis.
        m = re.search(r"\((.+?) basis\)", " ".join(w["text"] for w in between), re.I)
        header = {"top": max(r[0]["top"], bottom[0]["top"]), "label_limit": first["x0"] - 15,
                  "basis": f"{m.group(1)} basis" if m else "budgetary",
                  "centres": [(c, (w["x0"] + w["x1"]) / 2) for c, w in
                              zip(CELLS, (first, last, actual, neg))]}
        break
    if header is None:
        raise ValueError(f"p{page.page_number}: no Original / Final / Amounts / (Negative) header row")
    out = []
    for r in rows:
        if r[0]["top"] <= header["top"] + 1:
            continue
        # A currency sign printed left of the first amount is part of that amount, not of the label.
        label = [w for w in r if w["x1"] < header["label_limit"] and w["text"] != "$"]
        nums = [w for w in r if w["x1"] >= header["label_limit"]]
        has_text = any(any(c.isalpha() for c in w["text"]) for w in nums)
        has_digit = any(any(c.isdigit() for c in w["text"]) for w in nums)
        if nums and has_text and not has_digit:
            # No amount on the row at all: a long heading or a footer line ("See accompanying notes") that runs
            # under the amount columns. It is a label with no cells.
            out.append((" ".join(w["text"] for w in r).strip(), {}, round(r[0]["x0"])))
            continue
        if any(not NUM_RE.match(w["text"]) for w in nums):
            raise ValueError(f"p{page.page_number}: text in the amount columns: {' '.join(w['text'] for w in r)}")
        cells = {}
        for text, x0, x1 in amounts_of(nums):
            v = parse_amount(text)
            if v is None:
                raise ValueError(f"p{page.page_number}: cannot read amount {text!r} in row {' '.join(w['text'] for w in r)}")
            mid = (x0 + x1) / 2
            col = min(header["centres"], key=lambda c: abs(c[1] - mid))[0]
            if col in cells:
                raise ValueError(f"p{page.page_number}: two amounts in the {col} column: {' '.join(w['text'] for w in r)}")
            cells[col] = v
        out.append((" ".join(w["text"] for w in label).strip(), cells, round(label[0]["x0"]) if label else None))
    return out, header["basis"]


SECTION_WORDS = {"revenues", "expenditures", "other financing sources (uses)", "other financing sources",
                 "other financing uses"}


def join_wrapped(rows):
    """A label printed on two lines ("Excess (deficiency) of revenues over (under)" / "expenditures 1,2 ...") carries
    its amounts on the second; the second starts in lower case, no label does. A statement printed in capitals wraps
    the same way ("EXCESS (DEFICIENCY) OF REVENUES" / "OVER (UNDER) EXPENDITURES"): both lines are capitals, and no
    section heading ("REVENUES", "EXPENDITURES") is followed by a capitals line. The joined row keeps the first
    line's indent, where the label starts."""

    def caps(text):
        return any(ch.isalpha() for ch in text) and text.upper() == text

    out = []
    for label, cells, indent in rows:
        prev = out[-1] if out else None
        if cells and prev and not prev[1]:
            lower = label[:1].islower()
            capitals = caps(label) and caps(prev[0]) and prev[0].strip().lower() not in SECTION_WORDS
            if lower or capitals:
                first = out.pop()
                out.append((f"{first[0]} {label}", cells, first[2]))
                continue
        out.append((label, cells, indent))
    return out


def parse_schedule(page, sched, cfg):
    """Rows of one schedule as CSV dicts, from REVENUES to the net change line."""
    rows, basis = schedule_rows(page)
    rows = join_wrapped(rows)
    out, section, heading, done = [], None, "", False
    title = " ".join(w["text"] for w in page.extract_words()[:40])
    if norm(sched["acfr_fund"]) not in norm(title):
        raise ValueError(f"p{page.page_number}: expected the {sched['acfr_fund']} schedule")
    for label, cells, _indent in rows:
        low = label.lower()
        if done:
            break
        if not cells:
            if low == "revenues":
                section = "revenue"
            elif low == "expenditures":
                section = "expenditure"
            elif low.startswith("other financing"):
                section = "transfer"
            elif label.endswith(":") and section:
                heading = label[:-1] if low != "current:" else ""
            elif section in ("revenue", "expenditure"):
                heading = label   # a group heading printed without a colon ("Instruction", "Debt service")
            continue
        if section is None:
            continue  # page title lines carry no amounts; anything else before REVENUES is not ours
        if low.startswith("total revenues"):
            row_type, sec = "total", "revenue"
        elif low.startswith("total expenditures"):
            row_type, sec = "total", "expenditure"
        elif low.startswith("excess"):
            row_type, sec, section, heading = "excess", "net_change", "transfer", ""
        elif low.startswith("total other financing"):
            row_type, sec = "total", "transfer"
        elif low.startswith("total "):
            row_type, sec = "subtotal", section   # a group's printed sub-total (Total instruction)
        elif low.startswith("net change in fund balance"):
            row_type, sec, done = "net_change", "net_change", True
        else:
            row_type, sec = "line", section
            if low == "capital outlay":
                heading = ""  # its own category, printed after the "Current:" lines
        out.append({"fiscal_year": cfg["fiscal_year"], "doc_type": "actual", "fund": sched["fund"],
                    "book_funds": ";".join(sched.get("book_funds", [])), "acfr_fund": sched["acfr_fund"],
                    "section": sec, "row_type": row_type, "heading": heading if row_type == "line" else "",
                    "line": label, "basis": basis,
                    **{c: cells.get(c, "") for c in CELLS},
                    "source_doc": cfg["source_doc"], "source_page": page.page_number})
        if row_type != "line":
            heading = ""
    if not done:
        raise ValueError(f"p{page.page_number}: no 'Net change in fund balances' row")
    below = []
    started = False
    for label, cells, _indent in rows:
        if label.lower().startswith("net change in fund balance"):
            started = True
            continue
        if started and cells:
            below.append((label, cells))
    # A statement that prints "Beginning of year" / "End of year" under the net change: read them (every column).
    for label, cells in below:
        low = label.lower()
        # "Beginning of year" / "End of year", or the same words inside a printed prefix ("Fund Balance - Beginning
        # of Year", "FUND BALANCE - END OF YEAR").
        kind = ("beginning" if "beginning of year" in low else
                "ending" if "end of year" in low else None)
        if kind:
            out.append({"fiscal_year": cfg["fiscal_year"], "doc_type": "actual", "fund": sched["fund"],
                        "book_funds": ";".join(sched.get("book_funds", [])), "acfr_fund": sched["acfr_fund"],
                        "section": "fund_balance", "row_type": kind, "heading": "", "line": label,
                        "basis": basis, **{c: cells.get(c, "") for c in CELLS},
                        "source_doc": cfg["source_doc"], "source_page": page.page_number})
    return out, below


def v(row, col):
    x = row.get(col, "")
    return 0 if x == "" else int(x)


def schedule_checks(rows, below, add):
    fund = rows[0]["fund"]
    by_type = defaultdict(list)
    for r in rows:
        by_type[(r["section"], r["row_type"])].append(r)

    def one(key):
        found = by_type.get(key, [])
        if len(found) != 1:
            add("schedule row", fund, f"{fund}: one {key[0]} {key[1]} row", "count", 1, len(found), rows[0]["source_page"])
            return None
        return found[0]

    rev_t, exp_t, excess, net = (one(k) for k in (("revenue", "total"), ("expenditure", "total"),
                                                  ("net_change", "excess"), ("net_change", "net_change")))
    fin_lines = by_type.get(("transfer", "line"), [])
    fin_t = by_type.get(("transfer", "total"), [])
    page = rows[0]["source_page"]
    for c in CELLS:
        for sec, tot in (("revenue", rev_t), ("expenditure", exp_t)):
            if tot:
                add("lines add to total", fund, f"{fund} {tot['line']}", c, v(tot, c),
                    sum(v(r, c) for r in by_type[(sec, "line")]), page)
        if fin_t:
            add("lines add to total", fund, f"{fund} {fin_t[0]['line']}", c, v(fin_t[0], c),
                sum(v(r, c) for r in fin_lines), page)
        if excess and rev_t and exp_t:
            # The variance of an expenditure is final - actual, so the excess variance is their sum.
            want = v(rev_t, c) + v(exp_t, c) if c == "variance" else v(rev_t, c) - v(exp_t, c)
            add("excess foots", fund, f"{fund} {excess['line']}", c, v(excess, c), want, page)
        if net and excess:
            add("net change foots", fund, f"{fund} {net['line']}", c, v(net, c),
                v(excess, c) + sum(v(r, c) for r in fin_lines), page)
    for r in rows:
        if r["variance"] == "" and r["final"] == "" and r["actual"] == "":
            continue
        fav = v(r, "final") - v(r, "actual") if r["section"] == "expenditure" else v(r, "actual") - v(r, "final")
        add("variance = favourable difference from final", fund, f"{fund} {r['line']}", "variance",
            v(r, "variance"), fav, page)
    # Sub-totals (Total instruction ...): the lines under the sub-total's own heading add to it. A heading can print
    # one line and no sub-total of its own (the 2025 School District statement's facilities line, immediately before
    # Debt service), so the lines since the last total row are not always the block: take the run of lines ending at
    # the sub-total that share the heading printed above it.
    group = []
    for r in rows:
        if r["row_type"] == "line":
            group.append(r)
            continue
        if r["row_type"] == "subtotal":
            head = group[-1]["heading"] if group else ""
            block = []
            for g in reversed(group):
                if g["heading"] != head:
                    break
                block.append(g)
            for c in CELLS:
                add("lines add to sub-total", fund, f"{fund} {r['line']}", c, v(r, c), sum(v(g, c) for g in block), page)
        group = []
    # Fund balance roll-forward on the statement itself, per column: beginning + net change = ending.
    begin, end = (by_type.get(("fund_balance", k), []) for k in ("beginning", "ending"))
    if net and len(begin) == 1 and len(end) == 1:
        for c in CELLS:
            add("fund balance rolls forward", fund, f"{fund} {end[0]['line']}", c, v(end[0], c),
                v(begin[0], c) + v(net, c), page)
    # Below the line: cash-basis roll-forward (fund balance January 1 + net change + interfund change = December 31).
    jan = [c["actual"] for lab, c in below if "january 1" in lab.lower() and "actual" in c]
    dec = [c["actual"] for lab, c in below if "december 31, cash basis" in lab.lower() and "actual" in c]
    if net and jan and dec:
        moves = 0
        for lab, c in below:
            if "january 1" in lab.lower():
                break
            moves += c.get("actual", 0)
        add("cash-basis fund balance rolls forward", fund, f"{fund} Fund balance, December 31, cash basis", "actual",
            dec[0], jan[0] + v(net, "actual") + moves, page)
    mod = [(lab, c) for lab, c in below if "modified accrual basis" in lab.lower() and "actual" in c]
    if dec and mod:
        recon, started = 0, False
        for lab, c in below:
            if "december 31, cash basis" in lab.lower():
                started = True
                continue
            if started and "modified accrual" not in lab.lower():
                recon += c.get("actual", 0)
        add("modified-accrual fund balance reconciles", fund, f"{fund} {mod[0][0]}", "actual",
            mod[0][1]["actual"], dec[0] + recon, page)
    return {"modified_accrual": mod[0][1]["actual"] if mod else None}


# --- a schedule printed on two pages (a sources page and a uses page) ---------------------------------

def _rank(indent, ranks):
    """A label's indent as a rank, left to right (0 = the page's widest left margin)."""
    return min(range(len(ranks)), key=lambda k: abs(ranks[k] - indent))


def _next_rank(rows, start, ranks):
    """The indent rank of the next printed line that carries amounts and a label."""
    for _label, cells, indent in rows[start + 1:]:
        if cells and indent is not None:
            return _rank(indent, ranks)
    return None


def parse_split_schedule(pages, sched, cfg):
    """Rows of a schedule printed on two pages, as CSV dicts.

    The first page holds the revenues and other financing sources (sections revenue, then transfer_in), the second
    the expenditures and other financing uses (expenditure, then transfer_out); each page ends in a grand total
    (sections sources, uses). `heading` is the department or income group printed above the line; a sub-heading (a
    bureau, a nested group) is prefixed into the line; a department's sub-total, printed with no label at all, takes
    the department's heading as its line. Nothing after a page's grand total is read (the page number sits there)."""
    out = []
    for page, first in zip(pages, ("revenue", "expenditure")):
        rows, basis = schedule_rows(page)
        rows = join_wrapped(rows)
        title = " ".join(w["text"] for w in page.extract_words()[:40])
        if norm(sched["acfr_fund"]) not in norm(title):
            raise ValueError(f"p{page.page_number}: expected the {sched['acfr_fund']} schedule")
        # The page's grand total ends the table; the footer and the page number under it are not rows of it.
        end = next((i for i, (label, _c, _i) in enumerate(rows)
                    if label.lower().startswith(("total revenues", "total expenditures"))), len(rows) - 1)
        rows = rows[:end + 1]
        ranks = sorted({indent for _l, _c, indent in rows if indent is not None})
        section, heading, heading_rank, sub, sub_rank, done = first, "", None, "", None, False
        for pos, (label, cells, indent) in enumerate(rows):
            low = label.lower()
            rank = _rank(indent, ranks) if indent is not None else None
            if not cells:
                if low.startswith("other financing sources"):
                    section, heading, heading_rank, sub, sub_rank = "transfer_in", "", None, "", None
                elif low.startswith("other financing uses"):
                    section, heading, heading_rank, sub, sub_rank = "transfer_out", "", None, "", None
                elif rank is not None:
                    child = _next_rank(rows, pos, ranks)
                    if child is None:
                        continue      # nothing printed under it: a footer, not a heading
                    if heading_rank is None or (rank == heading_rank and child <= rank + 1):
                        heading, heading_rank, sub, sub_rank = label.rstrip(":").strip(), rank, "", None
                    else:
                        sub, sub_rank = label.rstrip(":").strip(), rank
                continue
            if rank is None:
                # Amounts and no label at all: a department's own sub-total, printed under its last line.
                if not heading:
                    raise ValueError(f"p{page.page_number}: amounts with no label and no heading above them: {label!r}")
                row_type, sec, line = "subtotal", section, heading
            elif low.startswith("total revenues"):
                row_type, sec, line, done = "total", "sources", label, True
            elif low.startswith("total expenditures"):
                row_type, sec, line, done = "total", "uses", label, True
            elif low.startswith("total "):
                row_type, sec, line = "subtotal", section, label
            else:
                row_type, sec = "line", section
                if rank == 0:
                    # A line at the page's widest margin stands on its own and ends the heading above it.
                    heading, heading_rank, sub, sub_rank = "", None, "", None
                    line = label
                else:
                    if sub and sub_rank is not None and rank <= sub_rank:
                        sub, sub_rank = "", None
                    line = f"{sub}: {label}" if sub else label
            out.append({"fiscal_year": cfg["fiscal_year"], "doc_type": "actual", "fund": sched["fund"],
                        "book_funds": ";".join(sched.get("book_funds", [])), "acfr_fund": sched["acfr_fund"],
                        "section": sec, "row_type": row_type, "heading": heading if row_type == "line" else "",
                        "line": line, "basis": basis,
                        **{c: cells.get(c, "") for c in CELLS},
                        "source_doc": cfg["source_doc"], "source_page": page.page_number})
            if done:
                break
    if len({r["section"] for r in out if r["row_type"] == "total"}) != 2:
        raise ValueError(f"p{pages[0].page_number}: the two pages print {sum(r['row_type'] == 'total' for r in out)} "
                         f"grand totals, not one for the sources and one for the uses")
    return out


def split_schedule_checks(rows, add):
    """Checks of a schedule printed on two pages: every printed sub-total, and every department sub-total printed
    with no label, against the lines since its heading; each page's grand total against all of its lines; and every
    printed variance against the favourable difference from the final budget."""
    fund = rows[0]["fund"]
    group, seen = [], None
    for r in rows:
        if r["row_type"] == "line":
            key = (r["section"], r["heading"])
            if key != seen:
                group, seen = [], key
            group.append(r)
            continue
        if r["row_type"] == "subtotal":
            for c in CELLS:
                add("lines add to sub-total", fund, f"{fund} {r['line']}", c, v(r, c),
                    sum(v(g, c) for g in group), r["source_page"])
            group, seen = [], None
    for section, parts in (("sources", ("revenue", "transfer_in")), ("uses", ("expenditure", "transfer_out"))):
        found = [r for r in rows if r["section"] == section and r["row_type"] == "total"]
        if len(found) != 1:
            add("schedule row", fund, f"{fund}: one {section} total row", "count", 1, len(found), rows[0]["source_page"])
            continue
        for c in CELLS:
            add("lines add to total", fund, f"{fund} {found[0]['line']}", c, v(found[0], c),
                sum(v(r, c) for r in rows if r["section"] in parts and r["row_type"] == "line"),
                found[0]["source_page"])
    for r in rows:
        if all(r[c] == "" for c in CELLS):
            continue
        fav = (v(r, "final") - v(r, "actual") if r["section"] in ("expenditure", "transfer_out", "uses")
               else v(r, "actual") - v(r, "final"))
        add("variance = favourable difference from final", fund, f"{fund} {r['line']}", "variance",
            v(r, "variance"), fav, r["source_page"])


# --- tie-outs against the budget books ----------------------------------------------------------------

def book_totals(fy, gov):
    """{(fund, side): amount} and the book used for the year (the newest book that prints it)."""
    best = None
    for path in sorted(gov.processed.glob("budget_long_*.csv")):
        with path.open(newline="", encoding="utf-8") as f:
            rows = [r for r in csv.DictReader(f) if r["doc_type"] == "budget"]
        years = {int(r["fiscal_year"]) for r in rows}
        if fy in years and (best is None or max(years) > best[0]):
            best = (max(years), rows)
    if best is None:
        return None, {}
    tot = defaultdict(float)
    doc = None
    for r in best[1]:
        if int(r["fiscal_year"]) == fy:
            tot[(r["fund"], "revenue" if r["side"] == "revenue" else "expense")] += float(r["amount"] or 0)
            doc = r["source_doc"]
    return doc, tot


def tieouts(rows, cfg, add, gov):
    if not any(s.get("book_funds") for s in cfg["schedules"]):
        return   # a book that names no budget-book funds is not tied out (its budget is not a line-item book)
    if any(s.get("uses_page") for s in cfg["schedules"]):
        # A schedule printed on two pages is checked to the book by its own line crosswalk, not by these totals.
        print("  split schedule: tie-out to the budget books is crosscheck_audit.py's")
        return
    fy = cfg["fiscal_year"]
    doc, book = book_totals(fy, gov)
    if doc is None:
        print(f"  no budget book prints {fy}: tie-outs skipped")
        return
    by_fund = defaultdict(list)
    for r in rows:
        by_fund[r["fund"]].append(r)
    for sched in cfg["schedules"]:
        rs = by_fund[sched["fund"]]
        page = sched["page"]
        find = lambda sec, rt: [r for r in rs if r["section"] == sec and r["row_type"] == rt]
        rev = sum(v(r, "original") for r in find("revenue", "total"))
        exp = sum(v(r, "original") for r in find("expenditure", "total"))
        tin = sum(v(r, "original") for r in find("transfer", "line") if r["line"].lower().startswith("transfers in"))
        tout = -sum(v(r, "original") for r in find("transfer", "line") if r["line"].lower().startswith("transfers out"))
        brev = sum(book[(f, "revenue")] for f in sched["book_funds"])
        bexp = sum(book[(f, "expense")] for f in sched["book_funds"])
        f = sched["fund"]
        if f == gov.primary_fund:
            add("ACFR original vs book", f, f"{fy} {f} original revenue vs {doc}", "original",
                rev, round(brev), page)
            add("ACFR original vs book", f, f"{fy} {f} original expenditure + transfers out vs {doc}", "original",
                exp + tout, round(bexp), page)
        else:
            add("ACFR original vs book", f, f"{fy} {f} original revenue + transfers in vs {doc}", "original",
                rev + tin, round(brev), page)
            add("ACFR original vs book", f, f"{fy} {f} original expenditure vs {doc}", "original",
                exp, round(bexp), page)


# --- governmental funds statement (GAAP): General Fund transfers out -----------------------------------

def gaap_transfers_out(page):
    """The General Fund (first) column of the "Transfers out" row of the governmental funds statement."""
    text = " ".join(w["text"] for w in page.extract_words()[:40])
    if "Governmental Funds" not in text:
        raise ValueError(f"p{page.page_number}: not the governmental funds statement")
    for r in _cluster(page.extract_words(x_tolerance=1.5)):
        label = " ".join(w["text"] for w in r if not NUM_RE.match(w["text"]))
        if label == "Transfers out":
            amts = amounts_of([w for w in r if NUM_RE.match(w["text"])])
            return parse_amount(amts[0][0])
    raise ValueError(f"p{page.page_number}: no Transfers out row")


# --- Table 3: fund balances (GAAP) -----------------------------------------------------------------------

GAAP_LINES = [("General Fund", "Unassigned"), ("General Fund", "Total general fund"),
              ("Other governmental funds", "Total all other governmental funds"),
              ("All governmental funds", "Total fund balances of all governmental funds")]


def fund_balance_table(page, cfg):
    rows = _cluster(page.extract_words(x_tolerance=1.5))
    years = None
    for r in rows:
        ys = [w for w in r if re.fullmatch(r"20\d\d", w["text"])]
        if len(ys) == 10:
            years = [(int(w["text"]), (w["x0"] + w["x1"]) / 2) for w in ys]
            break
    if not years:
        raise ValueError(f"p{page.page_number}: no ten-year header")
    out, in_gf = [], False
    label_prev = ""
    for r in rows:
        label = " ".join(w["text"] for w in r if w["x1"] < years[0][1] - 40)
        nums = [w for w in r if w["x1"] >= years[0][1] - 40]
        if label.lower().startswith("general fund"):
            in_gf = True
        if label.lower().startswith("all other governmental"):
            in_gf = False
        full = (label_prev + " " + label).strip() if label_prev.lower().startswith("total fund balances") else label
        label_prev = label
        for group, want in GAAP_LINES:
            if norm(full) != norm(want) or (group == "General Fund" and want == "Unassigned" and not in_gf):
                continue
            amts = amounts_of(nums)
            if len(amts) != 10:
                raise ValueError(f"p{page.page_number}: {want}: {len(amts)} amounts, not 10")
            for (text, x0, x1), (yr, centre) in zip(amts, years):
                val = parse_amount(text)
                if val is None:
                    raise ValueError(f"p{page.page_number}: cannot read {text!r}")
                out.append({"fiscal_year": yr, "group": group, "line": want, "amount": val, "basis": "modified accrual (GAAP)",
                            "source_doc": cfg["source_doc"], "source_page": page.page_number})
    found = {(r["group"], r["line"]) for r in out}
    if found != set(GAAP_LINES):
        raise ValueError(f"p{page.page_number}: fund balance lines missing: {set(GAAP_LINES) - found}")
    return out


# --- a balance sheet, and the statement of revenues, expenditures and changes in fund balance ------------

FUND_BALANCE_LINE = "Fund Balance"
FUND_BALANCE_TOTAL = "Total Fund Balance"
STATEMENT_LINES = {"beginningofyear": "beginning", "netchangeinfundbalance": "net_change", "endofyear": "ending"}


def fund_columns(page, gov):
    """(rows, index of the last header row, column centres, label limit) of a statement printed with one column per
    fund.

    The header prints the left-most fund's name down two lines (its first word over its second, at the same indent)
    and one word per column in the line under them; the amounts are right-aligned under those words. The left-most
    column must be the government's primary fund: it is the fund this reader takes."""
    rows = _cluster(page.extract_words(x_tolerance=1.5, keep_blank_chars=False))
    parts = gov.primary_fund.split()
    for i, r in enumerate(rows[:-1]):
        if r[0]["text"] != parts[0] or r[0]["x0"] > 300:
            continue
        under = rows[i + 1]
        if len(parts) > 1 and (under[0]["text"] != parts[1] or abs(under[0]["x0"] - r[0]["x0"]) > 12):
            continue
        if len(under) < 2:
            continue      # one word: not a row of column headings
        return rows, i + 1, [(w["x0"] + w["x1"]) / 2 for w in under], r[0]["x0"] - 15
    raise ValueError(f"p{page.page_number}: no {gov.primary_fund} column heading")


def fund_column_rows(page, gov):
    """[(label, {column: amount}, indent)] for every printed row, its amounts placed by the column headings."""
    rows, head, centres, limit = fund_columns(page, gov)
    out = []
    for r in rows[head + 1:]:
        label = [w for w in r if w["x1"] < limit and w["text"] != "$"]
        nums = [w for w in r if w["x1"] >= limit]
        has_text = any(any(c.isalpha() for c in w["text"]) for w in nums)
        has_digit = any(any(c.isdigit() for c in w["text"]) for w in nums)
        if nums and has_text and not has_digit:
            nums = []          # a title or a footer line running across the amount columns: no amounts
        elif any(not NUM_RE.match(w["text"]) for w in nums):
            raise ValueError(f"p{page.page_number}: text in the amount columns: {' '.join(w['text'] for w in r)}")
        cells = {}
        for text, x0, x1 in amounts_of(nums):
            val = parse_amount(text)
            if val is None:
                raise ValueError(f"p{page.page_number}: cannot read amount {text!r}")
            mid = (x0 + x1) / 2
            col = min(range(len(centres)), key=lambda k: abs(centres[k] - mid))
            if abs(centres[col] - mid) > 45:
                raise ValueError(f"p{page.page_number}: {text!r} sits under no fund column")
            cells[col] = val
        out.append((" ".join(w["text"] for w in label).strip(), cells, round(label[0]["x0"]) if label else None))
    return join_wrapped(out)


def balance_sheet_rows(page, cfg, gov):
    """The primary fund's column of a balance sheet, from "Fund Balance:" to "Total Fund Balance": one row per
    printed line whose cell is not "-", its sub-heading ("Nonspendable:", "Assigned for:") prefixed into the line."""
    fund = gov.primary_fund
    out, inside, at, sub, sub_at = [], False, None, "", None
    for label, cells, indent in fund_column_rows(page, gov):
        if not inside:
            if norm(label) == norm(FUND_BALANCE_LINE):
                inside, at = True, indent
            continue
        if indent is None or indent < at:
            break                     # past the fund balance block
        if not label:
            continue
        if not cells:
            sub, sub_at = label.rstrip(":").strip(), indent
            continue
        if sub and sub_at is not None and indent <= sub_at:
            sub, sub_at = "", None
        total = norm(label).startswith(norm(FUND_BALANCE_TOTAL))
        line = label if total or not sub else f"{sub}: {label}"
        if 0 not in cells:
            raise ValueError(f"p{page.page_number}: {line!r} prints no amount in the {fund} column")
        if cells[0] == 0:
            continue                  # printed "-": this fund holds none of it
        out.append({"fiscal_year": cfg["fiscal_year"], "group": fund, "line": line, "amount": cells[0],
                    "basis": "modified accrual (GAAP)", "source_doc": cfg["source_doc"], "source_page": page.page_number})
        if total:
            break                     # the block ends here; the liabilities + fund balance total sits below it
    if not any(r["line"] == FUND_BALANCE_TOTAL for r in out):
        raise ValueError(f"p{page.page_number}: no {FUND_BALANCE_TOTAL} line in the {fund} column")
    return out


def fund_statement_balances(page, gov):
    """{beginning | net_change | ending: (printed label, amount)} for the primary fund's column of the statement of
    revenues, expenditures and changes in fund balance."""
    found = {}
    for label, cells, _indent in fund_column_rows(page, gov):
        kind = STATEMENT_LINES.get(norm(label))
        if kind is None or kind in found or 0 not in cells:
            continue
        found[kind] = (label, cells[0])
    missing = set(STATEMENT_LINES.values()) - set(found)
    if missing:
        raise ValueError(f"p{page.page_number}: no {', '.join(sorted(missing))} line in the {gov.primary_fund} column")
    return found


# --- run --------------------------------------------------------------------------------------------------

def known_file(gov):
    return gov.notes / "known_issues.csv"


def load_known(gov):
    if not known_file(gov).exists():
        return []
    with known_file(gov).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path, columns, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def run(cfg, known, gov, state=None):
    pdf_path = gov.source_path(cfg["source_doc"])
    primary = gov.primary_fund
    checks = []

    def add(check, fund, label, column, printed, computed, page):
        diff = printed - computed
        hit = [k for k in known if k["source_doc"] == cfg["source_doc"] and str(k["source_page"]) == str(page)
               and norm(k["label"]) == norm(label)]
        checks.append({"check": check, "fund": fund, "label": label, "column": column, "printed": printed,
                       "computed": computed, "diff": diff, "passed": abs(diff) <= TOLERANCE,
                       "source_doc": cfg["source_doc"], "source_page": page,
                       "known_issue": hit[0]["note"][:80] + "..." if hit and abs(diff) > TOLERANCE else ""})

    rows, gaap = [], []
    gp, t3 = cfg.get("gaap_statement_page"), cfg.get("fund_balance_table_page")
    bsp, fsp = cfg.get("balance_sheet_page"), cfg.get("fund_statement_page")
    gf_mod = gaap_out = stmt = None
    with pdfplumber.open(pdf_path) as pdf:
        for sched in cfg["schedules"]:
            if sched.get("uses_page"):
                srows = parse_split_schedule([pdf.pages[sched["page"] - 1], pdf.pages[sched["uses_page"] - 1]],
                                             sched, cfg)
                rows.extend(srows)
                split_schedule_checks(srows, add)
                continue
            page = pdf.pages[sched["page"] - 1]
            srows, below = parse_schedule(page, sched, cfg)
            rows.extend(srows)
            extra = schedule_checks(srows, below, add)
            if sched["fund"] == primary:
                gf_mod = extra["modified_accrual"]
        if gp:
            gaap_out = gaap_transfers_out(pdf.pages[gp - 1])
        if t3:
            gaap = fund_balance_table(pdf.pages[t3 - 1], cfg)
        if bsp:
            gaap.extend(balance_sheet_rows(pdf.pages[bsp - 1], cfg, gov))
        if fsp:
            stmt = fund_statement_balances(pdf.pages[fsp - 1], gov)
    fy = cfg["fiscal_year"]
    if t3:
        gf_t3 = next(r["amount"] for r in gaap if r["fiscal_year"] == fy and r["line"] == "Total general fund")
        add(f"Table 3 vs {primary} schedule", primary, f"{fy} Total general fund (Table 3) vs schedule modified accrual balance",
            "actual", gf_t3, gf_mod, t3)
    if bsp:
        bs_total = next(r["amount"] for r in gaap if r["fiscal_year"] == fy and r["line"] == FUND_BALANCE_TOTAL)
        components = sum(r["amount"] for r in gaap if r["fiscal_year"] == fy and r["line"] != FUND_BALANCE_TOTAL)
        add("fund balance components add to total", primary, f"{fy} {FUND_BALANCE_TOTAL}", "actual",
            bs_total, components, bsp)
        if fsp and stmt:
            add("fund balance rolls forward", primary,
                f"{fy} {primary} {stmt['ending'][0]} vs {stmt['beginning'][0]} + {stmt['net_change'][0]}", "actual",
                stmt["ending"][1], stmt["beginning"][1] + stmt["net_change"][1], fsp)
            add("statement ending vs balance sheet", primary,
                f"{fy} {primary} {stmt['ending'][0]} vs balance sheet {FUND_BALANCE_TOTAL}", "actual",
                stmt["ending"][1], bs_total, fsp)
            if state is not None and (fy - 1) in state:
                add("statement beginning vs prior balance sheet", primary,
                    f"{fy} {primary} {stmt['beginning'][0]} vs {fy - 1} {FUND_BALANCE_TOTAL}", "actual",
                    stmt["beginning"][1], state[fy - 1], fsp)
            print(f"  {primary} p{bsp} {FUND_BALANCE_TOTAL} {bs_total:,}; p{fsp} {stmt['beginning'][0]} "
                  f"{stmt['beginning'][1]:,}, {stmt['net_change'][0]} {stmt['net_change'][1]:,}, "
                  f"{stmt['ending'][0]} {stmt['ending'][1]:,}")
        if state is not None:
            state[fy] = bs_total
    # Transfers are the same on both bases (2025 Notes to RSI): the schedule's actual must equal the statement's.
    if gp:
        sched_out = next(v(r, "actual") for r in rows if r["fund"] == primary and r["line"] == "Transfers out")
        gf_page = next(s["page"] for s in cfg["schedules"] if s["fund"] == primary)
        add("schedule vs governmental funds statement", primary,
            f"{fy} {primary} Transfers out actual vs governmental funds statement p{gp}", "actual", sched_out, gaap_out, gf_page)
    tieouts(rows, cfg, add, gov)
    gov.processed.mkdir(parents=True, exist_ok=True)
    write_csv(gov.processed / f"actuals_acfr_{fy}.csv", COLUMNS, rows)
    write_csv(gov.processed / f"validation_acfr_{fy}.csv", VALIDATION_COLUMNS, checks)
    return rows, gaap, checks


def configs(gov):
    """{fiscal year: book config} for every audited_report book of the government, by year."""
    return gov.books_by(FAMILY, "fiscal_year")


def main(argv=None, gov=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("years", nargs="*", type=int)
    ap.add_argument("--gov", help=f"government id (default: the only government with {FAMILY} books)")
    args = ap.parse_args(argv)
    gov = gov or govconfig.government_for_family(args.gov, FAMILY)
    known = load_known(gov)
    cfgs = configs(gov)
    years = args.years or sorted(cfgs)
    unknown_fail = 0
    gaap_all = []
    state = {}          # last year's balance-sheet total, for the year-on-year roll-forward
    for fy in years:
        rows, gaap, checks = run(cfgs[fy], known, gov, state)
        gaap_all.extend(gaap)
        bad = [c for c in checks if not c["passed"]]
        unlogged = [c for c in bad if not c["known_issue"]]
        unknown_fail += len(unlogged)
        print(f"{cfgs[fy]['source_doc']}: {len(rows)} schedule rows, {len(checks)} checks, "
              f"{len(bad)} over ${TOLERANCE} ({len(bad) - len(unlogged)} in known_issues.csv)")
        for c in bad:
            print(f"  {'KNOWN' if c['known_issue'] else 'FAIL '} p{c['source_page']} {c['label']} [{c['column']}]: "
                  f"printed {c['printed']:,} computed {c['computed']:,} diff {c['diff']:+,}")
    # Table 3: keep each year from its own ACFR; a later ACFR printing the same year must agree.
    if not args.years and gaap_all:
        year_of = {c["source_doc"]: y for y, c in cfgs.items()}   # each report's own year
        own = {}
        for r in gaap_all:
            k = (r["fiscal_year"], r["group"], r["line"])
            if year_of[r["source_doc"]] == r["fiscal_year"]:
                own[k] = r
        for r in gaap_all:
            k = (r["fiscal_year"], r["group"], r["line"])
            if k in own and own[k] is not r and own[k]["amount"] != r["amount"]:
                unknown_fail += 1
                print(f"  FAIL Table 3 {k}: {own[k]['source_doc']} {own[k]['amount']:,} vs {r['source_doc']} {r['amount']:,}")
        if any(c.get("fund_balance_table_page") for c in cfgs.values()):
            ordered = sorted(own.values(), key=lambda r: (r["fiscal_year"],
                                                          [g for g, _ in GAAP_LINES].index(r["group"]), r["line"]))
        else:
            ordered = list(own.values())     # a balance sheet: the printed order of its lines
        write_csv(gov.processed / "gaap_fund_balance_acfr.csv", GAAP_COLUMNS, ordered)
        if any(c.get("fund_balance_table_page") for c in cfgs.values()):
            print(f"Table 3 fund balances: {len(own)} figures for {sorted({k[0] for k in own})}, "
                  f"each agreeing with every later ACFR that prints its year")
        else:
            print(f"Balance sheet fund balances: {len(own)} figures for {sorted({k[0] for k in own})}, "
                  f"from each year's own balance sheet")
    if unknown_fail:
        print(f"{unknown_fail} differences not in {govconfig.rel(known_file(gov))}")
    return 1 if unknown_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
