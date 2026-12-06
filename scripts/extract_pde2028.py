#!/usr/bin/env python3
"""Reader for the `pde2028` layout family: a state's uniform school budget form ("Final General Fund Budget").

Every Pennsylvania school district files the same form (PDE-2028), so one reader serves all of them. The form prints
one amount column (the budget year) and these sections, each on pages whose title line names it; the book YAML's
`pages` gives the page of each (detect places them, a person reviews them):

  revenue_summary   Estimated Revenues and Other Financing Sources: Budget Summary -- the beginning fund balance
                    (0810-0850), one line per 1000s revenue group (6000, 7000, ...) and the printed totals
  revenue           ... : Detail -- one line per 4-digit revenue code under its group heading, a printed subtotal
                    per group and the grand total
  spending_summary  Estimated Expenditures and Other Financing Uses: Budget Summary -- one line per function under
                    its 1000s group, a printed Total per group and the grand total
  spending          ... : Detail -- per function, one line per object (100 Salaries, 200 Benefits, ...) and a printed
                    "Total <function>"; a printed Total per group; the grand total
  balance           Fund Balance Summary -- the ending fund balance (0810-0850), the budgetary reserve (5900) and
                    the two printed totals

What it writes (in the government's processed folder, the same files the other book readers write):

  budget_long_<doc>.csv       one row per printed line: income rows (account code = the 4-digit revenue code,
                              category = the printed 1000s group) and spending rows (department = the printed
                              function, category = the printed object, account code = function-object); `side` says
                              which, so parse does not have to guess from the category
  line_items_<doc>.csv        the same lines, wide, with the role of the page each came from
  validation_<doc>.csv        every printed total against the sum of what was read ($5 per cell)
  fund_balance_<doc>.csv      the beginning and ending fund balance lines, revenues and expenditures
  fund_balance_checks_<doc>.csv  the fund balance chain
  debt_<doc>.csv              the Schedule Of Indebtedness, found by its printed title (any page; a filing that carries
                              the form twice is read once): one row per printed figure per printed date -- a fund's
                              liability lines, its printed long-term Total, its short-term payables and TOTAL
                              INDEBTEDNESS -- with the printed line and the printed column heading
  tax_rates_<doc>.csv         the "Comparison of Tax Rate Changes to Index" page, found by its printed title: one row
                              per printed tax line (code, name, the prior and the budget year's rate, percent change,
                              the index) with the printed line
  validation_<doc>.csv also holds the schedule's footing (each fund's lines to its printed Total, the short-term
  lines to the printed Total Short-Term Payables, long-term totals plus short-term payables to TOTAL INDEBTEDNESS)

Fund = the government's primary fund (mapping/funds.csv role primary). Year and figure = the book YAML's one
`line_items.columns` entry (else its book_year and the form's figure). Parentheses mean negative; a blank amount is
skipped; every printed amount is kept as printed. A failed check keeps its numbers (printed, computed, difference):
nothing is forced to tie. Every word of the form this reader matches (section names, total labels, the fund balance
codes) lives in detect_columns.FAMILY_SIGNATURES["pde2028"]["form"]; nothing here names a district, year or fund.

    python scripts/extract_pde2028.py <pdf> --gov ID [--out DIR]
"""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

import detect_columns as dc
import govconfig
from budget_common import (LONG_COLUMNS, ROUNDING_TOLERANCE, acknowledge_known_issues, check_counts,
                           to_number)

FAMILY = "pde2028"
ROLES = ("revenue_summary", "revenue", "spending_summary", "spending", "balance")
RE_MONEY = re.compile(r"^\(?\$?-?\d{1,3}(?:,\d{3})*(?:\.\d+)?\)?$")
EDGE_SLACK = 3.0          # points: an amount ends within this of the page's amount column (right-aligned)


def form_spec() -> dict:
    """The form's printed grammar (the family table in detect_columns)."""
    return dc.FAMILY_SIGNATURES[FAMILY]["form"]


# --------------------------------------------------------------------------
# Pages -> printed rows (label + amount)
# --------------------------------------------------------------------------

@dataclass
class Row:
    label: str
    amount: float | None
    page: int
    raw: str
    name_extra: list = field(default_factory=list)      # wrapped name lines printed under the row

    @property
    def name(self):
        return _join(self.label, self.name_extra)


def _join(name, extras):
    """A printed name with its wrapped lines; a word broken at a hyphen ('Right-to-' / 'Use') is rejoined."""
    for extra in extras:
        name = name + extra if re.search(r"\w-$", name) else f"{name} {extra}"
    return name


def _is_money(token: str) -> bool:
    return bool(RE_MONEY.match(token)) and token.startswith("(") == token.endswith(")")


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().upper()


def page_rows(lines, page: int, unit: float, form: dict) -> list[Row]:
    """A page's lines as rows of (label, amount), without the form's title and page furniture.

    The amount is the last word of a line when it is a money figure that ends at the page's amount column (the
    right-most edge printed amounts reach): a name that ends in a number ("Act 25)") is not an amount. An amount
    printed on a line of its own belongs to the label line just above it (a long total label wraps)."""
    skip = [re.compile(p, re.I) for p in form["skip"]]
    title = re.compile(form["title"], re.I)
    sections = [re.compile(p, re.I) for p in form["sections"].values()]
    lines = [l for l in lines if l.words]
    # where printed amounts end: the right edge of every figure with a thousands comma, a dollar sign or
    # parentheses (totals print in their own, wider column, so there can be more than one edge)
    edges = [l.words[-1].right for l in lines if _is_money(l.words[-1].text)
             and any(c in l.words[-1].text for c in ",$(")]
    rows = []
    for l in lines:
        text = l.text.strip()
        if any(rx.search(text) for rx in skip) or title.match(text) or any(rx.search(text) for rx in sections):
            continue
        last = l.words[-1]
        plain = _is_money(last.text) and not any(c in last.text for c in ",$(")
        if _is_money(last.text) and len(l.words) > 1 and (
                not plain or any(abs(last.right - e) <= EDGE_SLACK * unit for e in edges)):
            rows.append(Row(" ".join(w.text for w in l.words[:-1]).strip(), to_number(last.text), page, text))
        elif _is_money(last.text) and len(l.words) == 1 and not plain:
            rows.append(Row("", to_number(last.text), page, text))
        else:
            rows.append(Row(text, None, page, text))
    out = []
    for r in rows:
        if r.label == "" and r.amount is not None and out and out[-1].amount is None:
            out[-1].amount, out[-1].raw = r.amount, f"{out[-1].raw} {r.raw}"
            continue
        out.append(r)
    return out


def read_pages(pdf, source: str, pages: dict, form: dict, loaded=None) -> dict:
    """{role: [Row, ...]} for the roles' pages, in page order. `loaded` is the document's pages, when already read."""
    want = {p: role for role, spec in pages.items() for p in _expand(spec)}
    out = {role: [] for role in pages}
    for page_no, lines, unit in (dc._pages(pdf, source) if loaded is None else loaded):
        if page_no in want:
            out[want[page_no]].extend(page_rows(lines, page_no, unit, form))
    return out


def _expand(spec) -> list[int]:
    out = []
    for p in spec or []:
        out.extend(range(p[0], p[1] + 1) if isinstance(p, list) else [p])
    return out


# --------------------------------------------------------------------------
# The sections
# --------------------------------------------------------------------------

class Grammar:
    """The form's line grammar, compiled once from the family table."""

    def __init__(self, form):
        self.form = form
        self.code = re.compile(form["code"])
        self.labels = {k: re.compile(v, re.I) for k, v in form["labels"].items()}
        self.g = form["group_digits"]
        self.fn_digits, self.obj_digits = form["function_digits"], form["object_digits"]
        self.balance = form["balance"]

    def is_group(self, code: str) -> bool:
        """A 1000s group code (6000, 1000): every digit after the group's is zero."""
        return len(code) == self.fn_digits and set(code[self.g:]) == {"0"}

    def group_of(self, code: str) -> str:
        return code[:self.g] + "0" * (len(code) - self.g)

    def label(self, key: str, text: str):
        return self.labels[key].match(text.strip())


def read_revenue_summary(rows, gr: Grammar) -> dict:
    """Beginning fund balance components, the 1000s revenue groups and the printed totals of the summary page."""
    out = {"components": {}, "groups": {}, "beginning_total": None, "revenue_total": None, "available_total": None,
           "unread": []}
    for r in rows:
        for key in ("beginning_total", "revenue_total", "available_total"):
            if gr.label(key, r.label):
                out[key] = r
                break
        else:
            m = gr.code.match(r.label)
            if m and m["code"] in gr.balance["components"]:
                out["components"][m["code"]] = r
            elif m and gr.is_group(m["code"]):
                out["groups"][m["code"]] = (m["name"], r)
            elif r.amount is not None:
                out["unread"].append(r)
    return out


def read_revenue_detail(rows, gr: Grammar, group_titles: dict) -> dict:
    """Revenue lines under their group headings, the printed group subtotals and the grand total.

    A group heading (or subtotal) is a line whose words are a group title the summary page prints. A line with no
    code and no amount under a revenue line continues that line's name (long names wrap)."""
    by_title = {_norm(t): code for code, t in group_titles.items()}
    out = {"lines": [], "subtotals": {}, "total": None, "unread": [], "headings": {}}
    group, last = None, None
    for r in rows:
        m = gr.code.match(r.label)
        if gr.label("revenue_total", r.label):
            out["total"], last = r, None
        elif m and len(m["code"]) == gr.fn_digits and not gr.is_group(m["code"]):
            code = m["code"]
            last = {"code": code, "group": gr.group_of(code), "heading": group, "row": r, "name": m["name"]}
            if r.amount is not None:
                out["lines"].append(last)
        elif _norm(r.label) in by_title:
            code = by_title[_norm(r.label)]
            if r.amount is not None:
                out["subtotals"][code] = r
            else:
                group = code
                out["headings"].setdefault(code, r)
            last = None
        elif r.amount is None and last is not None:
            last["row"].name_extra.append(r.label)
        elif r.amount is not None:
            out["unread"].append(r)
    for line in out["lines"]:
        line["name"] = _join(line["name"], line["row"].name_extra)
    return out


def read_spending(rows, gr: Grammar, detail: bool) -> dict:
    """The expenditure pages: groups (1000 Instruction, ...), functions (1100 Regular Programs, ...) and, on the
    detail pages, objects (100 Salaries, ...) with the printed Total of each function and group.

    A group heading is a group code printed with no amount; the same code printed again under its own heading (a
    group with one function, e.g. 4000 under 4000) is the function. On the summary page a function prints its
    amount on its own line; on the detail pages it is a heading closed by its printed Total."""
    out = {"groups": {}, "functions": {}, "objects": [], "function_totals": {}, "group_totals": {}, "total": None,
           "unread": []}
    group, function, last = None, None, None
    for r in rows:
        m = gr.code.match(r.label)
        sub = gr.label("subtotal", r.label)
        if gr.label("spending_total", r.label):
            out["total"], last = r, None
        elif m and len(m["code"]) == gr.fn_digits:
            code = m["code"]
            if gr.is_group(code) and r.amount is None and (group is None or group["code"] != code or function):
                group, function = {"code": code, "name": m["name"], "row": r}, None
                out["groups"][code] = group
                last = group
            else:
                function = {"code": code, "name": m["name"], "row": r, "group": group["code"] if group else None}
                out["functions"][code] = function
                last = function
                if not detail:
                    function = None            # a summary function line is complete on its own line
        elif m and len(m["code"]) == gr.obj_digits and function is not None:
            last = {"function": function, "code": m["code"], "name": m["name"], "row": r}
            if r.amount is not None:
                out["objects"].append(last)
        elif sub and r.amount is not None and function is not None and detail:
            out["function_totals"][function["code"]] = r
            function, last = None, None
        elif sub and r.amount is not None and group is not None:
            out["group_totals"][group["code"]] = r
            group, function, last = None, None, None
        elif r.amount is None and last is not None and not sub:
            last["row"].name_extra.append(r.label)
        elif r.amount is not None:
            out["unread"].append(r)
    for d in list(out["groups"].values()) + list(out["functions"].values()) + out["objects"]:
        d["name"] = _join(d["name"], d["row"].name_extra)
    return out


def read_balance(rows, gr: Grammar) -> dict:
    out = {"components": {}, "reserve": None, "ending_balance": None, "ending_total": None, "unread": []}
    for r in rows:
        m = gr.code.match(r.label)
        if gr.label("ending_total", r.label):
            out["ending_total"] = r
        elif gr.label("ending_balance", r.label):
            out["ending_balance"] = r
        elif m and m["code"] in gr.balance["components"]:
            out["components"][m["code"]] = r
        elif m and m["code"] == gr.balance["reserve"]:
            out["reserve"] = r
        elif r.amount is not None:
            out["unread"].append(r)
    return out


# --------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------

def check(level, label, page, members, printed, computed) -> dict:
    """One printed total against what was read. A missing printed total fails (printed is left empty)."""
    diff = None if printed is None else computed - printed
    return {"level": level, "label": label, "source_page": page, "members": members, "printed": printed,
            "computed": computed, "max_abs_diff": None if diff is None else abs(diff),
            "passed": diff is not None and abs(diff) <= ROUNDING_TOLERANCE}


def _amt(row) -> float:
    """A printed line's amount; a line printed blank (or not printed at all) counts as 0 in a sum."""
    return 0 if row is None or row.amount is None else row.amount


def _page(row, default=None):
    return row.page if row is not None else default


def revenue_checks(summ, det) -> list[dict]:
    out = []
    groups = sorted(set(summ["groups"]) | set(det["subtotals"]) | {l["group"] for l in det["lines"]})
    for g in groups:
        title = summ["groups"].get(g, (g, None))[0]
        members = [l for l in det["lines"] if l["group"] == g]
        sub = det["subtotals"].get(g)
        page = _page(sub, members[-1]["row"].page if members else None)
        out.append(check("revenue_group", f"revenue {g} {title}: detail lines = printed subtotal", page,
                         len(members), None if sub is None and members else _amt(sub),
                         sum(l["row"].amount for l in members)))
        srow = summ["groups"].get(g, (None, None))[1]
        out.append(check("revenue_summary", f"revenue {g} {title}: detail subtotal = summary line",
                         _page(srow, page), 1, _amt(srow), _amt(sub)))
        stray = [l for l in members if l["heading"] not in (None, g)]
        if stray:
            out.append(check("revenue_heading", f"revenue {g} {title}: lines printed under another group's heading",
                             stray[0]["row"].page, len(stray), 0, len(stray)))
    lines_sum = sum(l["row"].amount for l in det["lines"])
    out.append(check("revenue_total", "revenue: detail lines = printed detail total", _page(det["total"]),
                     len(det["lines"]), None if det["total"] is None else _amt(det["total"]), lines_sum))
    out.append(check("revenue_total", "revenue: detail lines = summary total", _page(summ["revenue_total"]),
                     len(det["lines"]), None if summ["revenue_total"] is None else _amt(summ["revenue_total"]),
                     lines_sum))
    return out


def spending_checks(summ, det) -> list[dict]:
    out = []
    for code, fn in det["functions"].items():
        objs = [o for o in det["objects"] if o["function"] is fn]
        tot = det["function_totals"].get(code)
        out.append(check("function_total", f"function {code} {fn['name']}: object lines = printed Total",
                         _page(tot, fn["row"].page), len(objs), None if tot is None else _amt(tot),
                         sum(o["row"].amount for o in objs)))
    for code in sorted(set(det["functions"]) | set(summ["functions"])):
        sf, tot = summ["functions"].get(code), det["function_totals"].get(code)
        name = (sf or det["functions"].get(code))["name"]
        out.append(check("function_summary", f"function {code} {name}: detail Total = summary line",
                         _page(sf["row"] if sf else None, _page(tot)), 1, _amt(sf["row"] if sf else None),
                         _amt(tot)))
    for code in sorted(set(det["groups"]) | set(summ["groups"])):
        g = det["groups"].get(code) or summ["groups"][code]
        objs = [o for o in det["objects"] if o["function"]["group"] == code]
        dt, st = det["group_totals"].get(code), summ["group_totals"].get(code)
        out.append(check("group_total", f"group {code} {g['name']}: detail lines = printed detail Total",
                         _page(dt, g["row"].page), len(objs), None if dt is None else _amt(dt),
                         sum(o["row"].amount for o in objs)))
        fns = [f for f in summ["functions"].values() if f["group"] == code]
        out.append(check("group_summary", f"group {code} {g['name']}: summary lines = printed summary Total",
                         _page(st, g["row"].page), len(fns), None if st is None else _amt(st),
                         sum(_amt(f["row"]) for f in fns)))
    lines_sum = sum(o["row"].amount for o in det["objects"])
    out.append(check("spending_total", "spending: detail lines = printed detail total", _page(det["total"]),
                     len(det["objects"]), None if det["total"] is None else _amt(det["total"]), lines_sum))
    out.append(check("spending_total", "spending: detail lines = summary total", _page(summ["total"]),
                     len(det["objects"]), None if summ["total"] is None else _amt(summ["total"]), lines_sum))
    return out


def balance_checks(rsum, ssum, bal, gr: Grammar) -> list[dict]:
    b = gr.balance

    def plus(codes):
        return " + ".join(codes)

    beg, rev, avail = rsum["beginning_total"], rsum["revenue_total"], rsum["available_total"]
    exp, end_b, end_t = ssum["total"], bal["ending_balance"], bal["ending_total"]
    comp = {**bal["components"], b["reserve"]: bal["reserve"]}
    out = [
        check("fund_balance_chain", f"beginning balance = {plus(b['beginning_total'])}", _page(beg),
              len(b["beginning_total"]), None if beg is None else _amt(beg),
              sum(_amt(rsum["components"].get(c)) for c in b["beginning_total"])),
        check("fund_balance_chain", "available = beginning balance + revenues", _page(avail), 2,
              None if avail is None else _amt(avail), _amt(beg) + _amt(rev)),
        check("fund_balance_chain", f"ending balance = {plus(b['ending_balance'])}", _page(end_b),
              len(b["ending_balance"]), None if end_b is None else _amt(end_b),
              sum(_amt(comp.get(c)) for c in b["ending_balance"])),
        check("fund_balance_chain", f"ending total = {plus(b['ending_total'])}", _page(end_t),
              len(b["ending_total"]), None if end_t is None else _amt(end_t),
              sum(_amt(comp.get(c)) for c in b["ending_total"])),
        check("fund_balance_chain", "ending balance = beginning balance + revenues - expenditures", _page(end_b), 3,
              None if end_b is None else _amt(end_b), _amt(beg) + _amt(rev) - _amt(exp)),
    ]
    return out


def unread_checks(sections) -> list[dict]:
    """A printed amount on a section page that no rule read is a failure, never dropped silently."""
    out = []
    for role, sec in sections.items():
        for r in sec["unread"]:
            c = check("unread", f"{role}: amount on a line not read: {r.raw[:80]}", r.page, 1, r.amount, 0)
            c["passed"] = False         # any unread amount fails, however small: the rounding tolerance is for sums
            out.append(c)
    return out


# --------------------------------------------------------------------------
# The Schedule of Indebtedness and the tax-rate comparison page (found by their printed headings, any page)
# --------------------------------------------------------------------------

# The state form's printed grammar for these two pages (the same for every district; nothing here is one district's).
DEBT_FORM = {
    "section": r"Schedule\s+Of\s+Indebtedness\b",                  # on every page of the schedule (title line)
    "long_term": r"^Long-Term\s+Indebtedness\s+(?P<cols>(?:\d{2}/\d{2}/\d{4}\s+[A-Za-z]+\s*)+)$",
    "short_term": r"^(?P<what>Short-Term\s+Payables)\s+(?P<cols>(?:\d{2}/\d{2}/\d{4}\s+[A-Za-z]+\s*)+)$",
    "column": r"(\d{2})/(\d{2})/(\d{4})\s+([A-Za-z]+)",           # one printed column: the date and its word
    "line": r"^(?P<code>\d{4})\s+(?P<name>\S.*)$",                 # a liability line: code and name
    "fund_total": r"^Total\s+(?P<name>\S.*)$",                     # 'Total <fund>' closes a fund's block
    "short_total": r"^Total\s+Short-Term\s+Payables$",
    "long_total": r"^Total\s+Long-Term\s+Indebtedness$",          # the printed sum of every fund's Total
    "grand_total": r"^TOTAL\s+INDEBTEDNESS$",
    "skip": [r"^Page\s*-", r"^P+a+g+e+\b"],                        # page furniture the form's own skip list lacks
}
TAX_FORM = {
    "section": r"Comparison\s+of\s+Tax\s+Rate\s+Changes\s+to\s+Index\b",
    "row": (r"^(?:(?P<code>\d{4})\s+)?(?P<name>\S.*?)\s+(?P<prior>\$?\d[\d,]*(?:\.\d+)?%?)\s+(?P<rate>\$?\d[\d,]*(?:\.\d+)?%?)"
            r"\s+(?P<change>-?\d+(?:\.\d+)?%)\s+(?P<within>Yes|No)(?:\s+(?P<index>\d+(?:\.\d+)?%))?\s*$"),
    "heading": r"^(?P<code>\d{4})\s+(?P<name>[^\d$%]+)$",           # a tax's code line; its rate row is printed below
}
CSV_DEBT = ["source_doc", "source_page", "as_of", "column", "fund", "kind", "code", "name", "amount", "line"]
CSV_TAX = ["source_doc", "source_page", "fiscal_year", "period", "code", "name", "area", "prior_rate", "rate",
           "change", "within_index", "index", "unit", "heading", "line"]


def _money_tail(text: str):
    """(the text before its trailing amounts, [the amounts as printed]); an amount carries a comma, $ or parentheses."""
    toks = text.split()
    vals = []
    while toks and _is_money(toks[-1]) and any(c in toks[-1] for c in ",$("):
        vals.append(toks.pop())
    return " ".join(toks), vals[::-1]


def _clean_lines(lines, form: dict, extra_skip) -> list[str]:
    skip = [re.compile(p, re.I) for p in list(form["skip"]) + list(extra_skip)]
    title = re.compile(form["title"], re.I)
    out = []
    for l in lines:
        t = re.sub(r"\s+", " ", l.text).strip() if l.words else ""
        if t and not any(rx.search(t) for rx in skip) and not title.match(t):
            out.append(t)
    return out


def _label(col) -> str:
    """A printed column heading: '06/30/2026 Estimate'."""
    return f"{col[0]}/{col[1]}/{col[2]} {col[3]}"


def _iso(col) -> str:
    m, d, y, _word = col
    return f"{y}-{m}-{d}"


def read_schedule(pages, form: dict) -> tuple[list[dict], list[dict]]:
    """The Schedule Of Indebtedness: (rows, checks). A row per printed figure per printed date (two columns).

    The schedule starts on the first page whose title names it and ends on the page that prints TOTAL INDEBTEDNESS (a
    filing that carries the form twice is read once). kind: `line` (a liability line of a fund), `long_term_total`
    (the fund's printed Total), `short_term` (the fund's line on the Short-Term Payables page), `total_indebtedness`.
    A line whose number of amounts is not the number of printed columns, or whose printed total names another fund,
    fails as unread; so does a missing schedule."""
    spec = DEBT_FORM
    rx = {k: re.compile(v, re.I) for k, v in spec.items() if isinstance(v, str)}
    rows, short_totals, long_totals, unread, checks = [], {}, {}, [], []
    mode, cols, fund, what, started, done = None, [], None, "", False, False
    page_of_total = None
    for page_no, lines, _unit in pages:
        texts = _clean_lines(lines, form, spec["skip"])
        if not started:
            started = any(rx["section"].search(t) for t in texts) and any(rx["long_term"].match(t) for t in texts)
        if not started:
            continue
        for t in texts:
            hm = rx["long_term"].match(t) or rx["short_term"].match(t)
            if hm:
                mode = "long_term" if rx["long_term"].match(t) else "short_term"
                cols = [tuple(c) for c in re.findall(spec["column"], hm["cols"])]
                fund, what = None, (hm.groupdict().get("what") or "")
                continue
            if rx["section"].search(t) or mode is None:
                continue
            head, vals = _money_tail(t)
            if vals and len(vals) != len(cols):
                unread.append((page_no, t, vals))
                continue
            if rx["grand_total"].match(head) and vals:
                for c, v in zip(cols, vals):
                    rows.append({"source_page": page_no, "as_of": _iso(c), "column": _label(c),
                                 "fund": "", "kind": "total_indebtedness", "code": "", "name": head,
                                 "amount": to_number(v), "line": t})
                done, page_of_total = True, page_no
            elif rx["short_total"].match(head) and vals:
                for c, v in zip(cols, vals):
                    short_totals[_iso(c)] = (to_number(v), page_no)
            elif mode == "long_term" and rx["long_total"].match(head) and vals:
                for c, v in zip(cols, vals):
                    long_totals[_iso(c)] = (to_number(v), page_no)
            elif mode == "long_term" and rx["fund_total"].match(head) and vals:
                name = rx["fund_total"].match(head)["name"]
                if name != fund:
                    unread.append((page_no, t, vals))
                    continue
                for c, v in zip(cols, vals):
                    rows.append({"source_page": page_no, "as_of": _iso(c), "column": _label(c),
                                 "fund": fund, "kind": "long_term_total", "code": "", "name": head,
                                 "amount": to_number(v), "line": t})
            elif mode == "long_term" and rx["line"].match(head):
                if vals:
                    m = rx["line"].match(head)
                    for c, v in zip(cols, vals):
                        rows.append({"source_page": page_no, "as_of": _iso(c), "column": _label(c),
                                     "fund": fund, "kind": "line", "code": m["code"], "name": m["name"],
                                     "amount": to_number(v), "line": t})
            elif mode == "long_term" and not vals:
                fund = head                                    # a fund's heading
            elif mode == "short_term" and vals:
                for c, v in zip(cols, vals):
                    rows.append({"source_page": page_no, "as_of": _iso(c), "column": _label(c),
                                 "fund": head, "kind": "short_term", "code": "", "name": what,
                                 "amount": to_number(v), "line": t})
            elif vals:
                unread.append((page_no, t, vals))
        if done:
            break
    if not rows or not done:
        checks.append(check("debt_schedule", "schedule of indebtedness: not found, or no printed TOTAL INDEBTEDNESS",
                            None, 0, None, 0))
        return rows, checks
    for page_no, t, vals in unread:
        c = check("unread", f"debt: amount on a line not read: {t[:80]}", page_no, 1, to_number(vals[0]), 0)
        c["passed"] = False
        checks.append(c)
    dates = sorted({r["as_of"] for r in rows})
    funds = sorted({r["fund"] for r in rows if r["kind"] in ("line", "long_term_total")})
    for d in dates:
        for f in funds:
            lines_ = [r for r in rows if (r["as_of"], r["fund"], r["kind"]) == (d, f, "line")]
            tot = next((r for r in rows if (r["as_of"], r["fund"], r["kind"]) == (d, f, "long_term_total")), None)
            if not lines_ and tot is None:
                continue
            page = tot["source_page"] if tot else lines_[-1]["source_page"]
            checks.append(check("debt_fund_total", f"debt {d} {f}: lines = printed long-term total", page, len(lines_),
                                None if tot is None else tot["amount"], sum(r["amount"] for r in lines_)))
        shorts = [r for r in rows if (r["as_of"], r["kind"]) == (d, "short_term")]
        st = short_totals.get(d)
        checks.append(check("debt_short_term", f"debt {d}: short-term payables lines = printed Total Short-Term Payables",
                            st[1] if st else page_of_total, len(shorts), None if st is None else st[0],
                            sum(r["amount"] for r in shorts)))
        grand = next((r for r in rows if (r["as_of"], r["kind"]) == (d, "total_indebtedness")), None)
        long_total = sum(r["amount"] for r in rows if (r["as_of"], r["kind"]) == (d, "long_term_total"))
        lt = long_totals.get(d)
        checks.append(check("debt_long_term", f"debt {d}: fund totals = printed Total Long-Term Indebtedness",
                            lt[1] if lt else page_of_total, len([r for r in rows if (r["as_of"], r["kind"]) == (d, "long_term_total")]),
                            None if lt is None else lt[0], long_total))
        checks.append(check("debt_total", f"debt {d}: printed long-term totals + short-term payables = printed TOTAL INDEBTEDNESS",
                            page_of_total, 2, None if grand is None else grand["amount"],
                            long_total + (st[0] if st else 0)))
    return rows, checks


def read_tax_page(pages, form: dict) -> tuple[list[dict], str, list[dict]]:
    """The first page titled "Comparison of Tax Rate Changes to Index": (rows, the printed period, checks).

    A row per printed tax line: the code, the printed name (a rate printed on its own line under the code line, like the
    real estate millage, names its area), both printed rates (the prior year's and the budget year's), the percent
    change, whether it is within the index, the index, and the printed line(s). An unmatched line with a percent fails."""
    rx = {k: re.compile(v, re.I) for k, v in TAX_FORM.items()}
    title = re.compile(form["title"], re.I)
    checks, rows, period = [], [], ""
    for page_no, lines, _unit in pages:
        raw = [re.sub(r"\s+", " ", l.text).strip() for l in lines if l.words]
        if not any(rx["section"].search(t) for t in raw):
            continue
        period = next((f"{m['start']}-{m['end']}" for m in (title.match(t) for t in raw) if m), "")
        pending = None
        for t in _clean_lines(lines, form, DEBT_FORM["skip"]):
            m = rx["row"].match(t)
            if m:
                code, name, area, heading = m["code"], m["name"], "", ""
                if not code and pending:
                    code, name, area, heading = pending["code"], pending["name"], m["name"], pending["line"]
                pending = None
                unit = "%" if m["rate"].endswith("%") else "$" if m["rate"].startswith("$") else ""
                bare = lambda s: s.strip("$%").replace(",", "")
                rows.append({"source_page": page_no, "code": code or "", "name": name, "area": area,
                             "prior_rate": bare(m["prior"]), "rate": bare(m["rate"]), "change": m["change"],
                             "within_index": m["within"], "index": m["index"] or "", "unit": unit,
                             "heading": heading, "line": t})
                continue
            h = rx["heading"].match(t)
            if h:
                pending = {"code": h["code"], "name": h["name"].strip(), "line": t}
            elif "%" in t:
                c = check("unread", f"tax rates: a line with a percent was not read: {t[:80]}", page_no, 1, 0, 0)
                c["passed"] = False
                checks.append(c)
        break
    if not rows:
        checks.append(check("tax_rates", "tax rate comparison page: not found or no rate row read", None, 0, None, 0))
    return rows, period, checks


# --------------------------------------------------------------------------
# The book
# --------------------------------------------------------------------------

def _year_figure(cfg, form):
    cols = (cfg.get("line_items") or {}).get("columns") or []
    if cols:
        return int(cols[0]["fiscal_year"]), cols[0].get("doc_type") or cols[0].get("figure")
    if cfg.get("book_year"):
        return int(cfg["book_year"]), form["figure"]
    raise ValueError(f"{cfg.get('source_doc')}: no line_items.columns and no book_year; the year is not known")


def _fiscal_dates(gov, year):
    """(day before the fiscal year starts, its last day) for the stored year (the year it ends in)."""
    start_month = int(gov["fiscal_year"]["start_month"])
    start = date(year if start_month == 1 else year - 1, start_month, 1)
    return start - timedelta(days=1), date(start.year + 1, start_month, 1) - timedelta(days=1)


def extract(pdf, cfg, gov, source):
    form = form_spec()
    gr = Grammar(form)
    pages = cfg.get("pages") or {}
    missing = [r for r in ROLES if not pages.get(r)]
    if missing:
        raise ValueError(f"{cfg['source_doc']}: the book YAML gives no pages for {', '.join(missing)} "
                         f"(pages.{missing[0]}); detect places them, or add them from the PDF")
    loaded = list(dc._pages(pdf, source))
    rows = read_pages(pdf, source, {r: pages[r] for r in ROLES}, form, loaded)
    rsum = read_revenue_summary(rows["revenue_summary"], gr)
    titles = {code: name for code, (name, _r) in rsum["groups"].items()}
    rdet = read_revenue_detail(rows["revenue"], gr, titles)
    ssum = read_spending(rows["spending_summary"], gr, detail=False)
    sdet = read_spending(rows["spending"], gr, detail=True)
    bal = read_balance(rows["balance"], gr)
    debt, debt_checks = read_schedule(loaded, form)
    tax, period, tax_checks = read_tax_page(loaded, form)
    checks = (revenue_checks(rsum, rdet) + spending_checks(ssum, sdet)
              + unread_checks({"revenue_summary": rsum, "revenue": rdet, "spending_summary": ssum, "spending": sdet,
                               "balance": bal}) + debt_checks + tax_checks)
    return {"rsum": rsum, "rdet": rdet, "ssum": ssum, "sdet": sdet, "bal": bal, "checks": checks,
            "debt": debt, "tax": tax, "period": period,
            "fb_checks": balance_checks(rsum, ssum, bal, gr), "titles": titles}


def _checks_frame(rows, source_doc, gov) -> pd.DataFrame:
    """Checks as a table with whole page numbers (a check whose printed total is missing has no page of its own) and
    the failed ones a person has logged in notes/known_issues.csv marked acknowledged."""
    df = pd.DataFrame(rows, columns=["level", "label", "source_page", "members", "printed", "computed",
                                     "max_abs_diff", "passed"])
    df["source_page"] = df["source_page"].astype("Int64")
    df["passed"] = df["passed"].astype(bool)
    return acknowledge_known_issues(df, source_doc, gov)


def run(pdf, out=None, gov=None, cfg=None):
    """Read one form and write its tables (see the module docstring). Returns the stats ingest/parse report."""
    gov = govconfig.resolve_government(gov)
    pdf = Path(pdf)
    cfg = cfg or govconfig.book_config(gov.id, pdf.name)
    if cfg is None:
        raise SystemExit(f"{govconfig.rel(gov.books / (pdf.stem + '.yaml'))}: no book config for {pdf.name}")
    out = Path(out or gov.processed)
    out.mkdir(parents=True, exist_ok=True)
    form = form_spec()
    year, figure = _year_figure(cfg, form)
    fund = gov.primary_fund
    res = extract(pdf, cfg, gov, cfg.get("source", "text"))

    long_rows, wide = [], []
    for l in res["rdet"]["lines"]:
        cat = f"{l['group']} {res['titles'].get(l['group'], '')}".strip()
        base = {"fund": fund, "department": "", "bureau": "", "account_code": l["code"], "org_code": "",
                "object_code": l["code"], "account_name": l["name"], "category": cat}
        long_rows.append({"fiscal_year": year, "doc_type": figure, **base, "amount": l["row"].amount,
                          "source_doc": pdf.name, "source_page": l["row"].page, "side": "income"})
        wide.append({"role": "revenue", **base, f"{figure}_{year}": l["row"].amount, "source_page": l["row"].page})
    for o in res["sdet"]["objects"]:
        fn = o["function"]
        base = {"fund": fund, "department": f"{fn['code']} {fn['name']}", "bureau": "",
                "account_code": f"{fn['code']}-{o['code']}", "org_code": fn["code"], "object_code": o["code"],
                "account_name": o["name"], "category": f"{o['code']} {o['name']}"}
        long_rows.append({"fiscal_year": year, "doc_type": figure, **base, "amount": o["row"].amount,
                          "source_doc": pdf.name, "source_page": o["row"].page, "side": "spending"})
        wide.append({"role": "spending", **base, f"{figure}_{year}": o["row"].amount, "source_page": o["row"].page})
    pd.DataFrame(long_rows, columns=LONG_COLUMNS + ["side"]).to_csv(out / f"budget_long_{pdf.stem}.csv", index=False)
    pd.DataFrame(wide).to_csv(out / f"line_items_{pdf.stem}.csv", index=False)

    checks = _checks_frame(res["checks"], pdf.name, gov)
    checks.to_csv(out / f"validation_{pdf.stem}.csv", index=False)
    pd.DataFrame([{**r, "source_doc": pdf.name} for r in res["debt"]], columns=CSV_DEBT).to_csv(
        out / f"debt_{pdf.stem}.csv", index=False)
    pd.DataFrame([{**r, "source_doc": pdf.name, "fiscal_year": year, "period": res["period"]} for r in res["tax"]],
                 columns=CSV_TAX).to_csv(out / f"tax_rates_{pdf.stem}.csv", index=False)

    begin, end = _fiscal_dates(gov, year)
    rsum, bal, ssum, b = res["rsum"], res["bal"], res["ssum"], form["balance"]
    fb = []

    def fb_row(row, line_type, role, as_of=""):
        if row is not None and row.amount is not None:
            fb.append({"source_doc": pdf.name, "source_page": row.page, "scenario": figure, "fiscal_year": year,
                       "as_of_date": as_of, "line_type": line_type, "label": row.name, "amount": row.amount,
                       "basis": figure, "note": "", "role": role})

    for code in b["components"]:
        fb_row(rsum["components"].get(code), "beginning_component", "revenue_summary", begin.isoformat())
    fb_row(rsum["beginning_total"], "beginning_balance", "revenue_summary", begin.isoformat())
    fb_row(rsum["revenue_total"], "revenues", "revenue_summary")
    fb_row(rsum["available_total"], "available", "revenue_summary")
    fb_row(ssum["total"], "expenditures", "spending_summary")
    for code in b["components"]:
        fb_row(bal["components"].get(code), "ending_component", "balance", end.isoformat())
    fb_row(bal["ending_balance"], "ending_balance", "balance", end.isoformat())
    fb_row(bal["reserve"], "budgetary_reserve", "balance", end.isoformat())
    fb_row(bal["ending_total"], "ending_total", "balance", end.isoformat())
    pd.DataFrame(fb, columns=["source_doc", "source_page", "scenario", "fiscal_year", "as_of_date", "line_type",
                              "label", "amount", "basis", "note", "role"]).to_csv(
        out / f"fund_balance_{pdf.stem}.csv", index=False)
    fbc = _checks_frame(res["fb_checks"], pdf.name, gov)
    fbc.to_csv(out / f"fund_balance_checks_{pdf.stem}.csv", index=False)

    c, f = check_counts(checks), check_counts(fbc)
    for name, df in (("extract", checks), ("balance", fbc)):
        for r in df[~df.passed & (df.acknowledged == "")].itertuples():
            print(f"  p{r.source_page} [{r.level}] {r.label}: printed {r.printed}, computed {r.computed}")
    print(f"{pdf.name}: {len(res['rdet']['lines'])} revenue lines, {len(res['sdet']['objects'])} expenditure lines; "
          f"checks {c['passed']}/{c['checks']} passed, {c['acknowledged']} acknowledged, {c['failed']} unreviewed; "
          f"fund balance {f['passed']}/{f['checks']} passed")
    balance_page = _page(bal["ending_total"]) or _page(bal["ending_balance"])
    return {"line_items": len(long_rows), "positions": 0, **c,
            "revenue_total": sum(l["row"].amount for l in res["rdet"]["lines"]),
            "spending_total": sum(o["row"].amount for o in res["sdet"]["objects"]),
            "fund_balance": {"ok": f["failed"] == 0, "found": bool(fb), "page": balance_page, "rows": len(fb),
                             **f}}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Read a uniform school budget form (layout family pde2028).")
    ap.add_argument("book", type=Path, metavar="PDF")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--out", type=Path, help="output folder (default: the government's processed folder)")
    args = ap.parse_args(argv)
    stats = run(args.book, args.out, govconfig.resolve_government(args.gov))
    return 0 if stats["failed"] == 0 and stats["fund_balance"]["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
