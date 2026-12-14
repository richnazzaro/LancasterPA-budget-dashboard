"""Extract and validate one County of Lancaster budget book.

    python scripts/extract_county.py "governments/lancaster-county/sources/County-2026-Budget-Book.pdf"

The book's settings come from governments/<id>/books/<pdf-name>.yaml (layout_family xposition_rows); --gov picks the
government when more than one has books of this family.

The County books print each year's budget beside the prior year's, with the
variance and percent change. The line items come from the "Department Account"
reports (General Fund and Other Funds). Every other table in the book is used
as a check:

  - each department's printed total vs the sum of its lines;
  - each report's Grand Total vs the sum of its departments;
  - the "by department" report vs the department totals;
  - the "by account" report vs the lines summed across departments;
  - the department pages (2026 book onward) vs the lines, line by line;
  - every row's printed variance vs (new year - prior year).

Writes, to data/processed/county/:
    line_items_<stem>.csv   one row per line: both budget years, as printed
    budget_long_<stem>.csv  one row per line x year (the build's input)
    validation_<stem>.csv   every check, printed vs parsed

Exit status 1 when a check fails and is not acknowledged in
governments/lancaster-county/notes/known_issues.csv; 0 otherwise.
"""

import argparse
import re
import sys
from collections import defaultdict
from functools import partial
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from county_ocr_corrections import proposals_for, write_proposals  # noqa: E402
from county_rows import (DEPT_CODE_RE, Primary, amount, ocr_bounds, ocr_lines,  # noqa: E402
                         ocr_words, open_pdf, page_kind, read_page, read_words,
                         split_label)
from ocr_pages import cache_dir, ocr_document  # noqa: E402
import govconfig  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FAMILY = "xposition_rows"   # the layout family this script reads (governments/<id>/books/*.yaml)

# The County's spreadsheet rounds each cell on its own, as the city's does.
ROUNDING_TOLERANCE = 5

LONG_COLUMNS = ["fiscal_year", "doc_type", "fund", "section", "department_code",
                "department", "account_code", "account", "account_name", "side",
                "category", "amount", "source_doc", "source_page"]


FOOTER_RE = re.compile(r"^(\d{1,2}/\d{1,2}/\d{4}\s*)?Page\b")
FOOTER_DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$")
FOOTER_OF_RE = re.compile(r"^\d+ of \d+$")                        # '14 of 26'
FOOTER_CREATED_RE = re.compile(r"^Created \d{1,2}/\d{1,2}/\d{4}$")  # 'Created 12/9/2016'


def is_footer(label_words):
    """A page footer: 'Page N of M' (the books), '11/24/2021 Page 10 of 28', or the two lines '14 of 26' and
    'Created 12/9/2016' (the pre-2023 take-away reports). Read as a row, a footer's date would become a department
    name carried onto the next page's lines."""
    if not label_words:
        return False
    text = " ".join(t for t, _ in label_words)
    return bool(FOOTER_RE.match(text) or FOOTER_DATE_RE.match(text) or FOOTER_OF_RE.match(text)
                or FOOTER_CREATED_RE.match(text))


def num(cell):
    v = amount(cell)
    return 0 if v is None else v


def row_keys(rows):
    """Each row's label as read, with " #2", " #3" ... on repeats within the page."""
    seen, keys = defaultdict(int), []
    for r in rows:
        label = " ".join(t for t, _ in r["label_words"])
        seen[label] += 1
        keys.append(label if seen[label] == 1 else f"{label} #{seen[label]}")
    return keys


class Corrections:
    """Cell and label fixes for misread OCR, from the government's notes/ocr_corrections.csv.

    A fix is found by its page, its row (the row's label as the reader builds
    it, row_keys) and its column ("label", "budget_<year>", "variance" or
    "percent"), never by the text OCR saw: ocr_text is evidence only, so a
    Tesseract that reads the cell differently still gets the same fix. The
    columns are those of the city's ocr_corrections.csv. A fix whose row is
    not found on its page is reported as a failed check, so a re-OCR that
    reads the label differently cannot slip by. (A "label" fix names the row
    by the label as read, which is the text it corrects.)
    """

    FIELDS = {"variance": 2, "percent": 3}

    def __init__(self, doc, gov):
        self.rows = []
        file = gov.notes / "ocr_corrections.csv"
        if file.exists():
            c = pd.read_csv(file, dtype=str, keep_default_na=False)
            self.rows = c[c.source_doc == doc].to_dict("records")
        self.used = set()
        self.stale = []

    def apply(self, page_no, rows, years):
        fixes = [(i, c) for i, c in enumerate(self.rows) if c["source_page"] == str(page_no)]
        if not fixes:
            return rows
        keys = row_keys(rows)
        for i, c in fixes:
            hit = [r for r, k in zip(rows, keys) if k == c["row_label"]]
            if len(hit) != 1:
                self.stale.append((page_no, f"correction row not found: {c['row_label']}"))
                continue
            r = hit[0]
            if c["column"] == "label":
                # keep the words' positions: re-split the corrected text over the old x0s
                xs = [x for _, x in r["label_words"]]
                read = " ".join(t for t, _ in r["label_words"])
                new = c["corrected_value"].split(" ")
                r["label_words"] = [(t, xs[min(j, len(xs) - 1)]) for j, t in enumerate(new)]
                r.setdefault("as_read", []).append(f"label={read}")
            else:
                field = c["column"]
                if field.startswith("budget_"):
                    j = years.index(int(field[7:]))
                else:
                    j = self.FIELDS[field]
                if r["cells"][j] != c["corrected_value"]:
                    r.setdefault("as_read", []).append(f"{field}={r['cells'][j]}")
                    r["cells"][j] = c["corrected_value"]
            self.used.add(i)
        return rows


class Book:
    def __init__(self, pdf_path, cfg, gov):
        self.cfg = cfg or {}
        self.pdf = Path(pdf_path)
        self.doc = self.pdf.name
        self.corrections = Corrections(self.doc, gov)
        self.primary = Primary(gov)
        self.years = None
        self.lines = []          # detail line items
        self.dept_totals = []    # printed department totals in the detail reports
        self.grand = []          # printed grand totals in the detail reports
        self.bydept = []         # "by department" report rows
        self.byaccount = []      # "by account" report rows (accounts and group totals)
        self.dept_pages = []     # department page lines and totals (newer books only)
        self.groups = {}         # 2-digit account group -> printed name ("61" -> "Taxes")
        self.variance = []       # (page, label, y1, y2, printed variance)
        self.proposals = []      # OCR fixes the printed arithmetic singles out (county_ocr_corrections), rows as read
        self.proposals_unresolved = 0
        self.unparsed = []

    # --- reading -------------------------------------------------------------

    def pages(self):
        """Yield (page number, text lines, reader) for every page. reader(bounds)
        returns read_page's (bounds, rows). A book whose config has "ocr" is
        read from its OCR words (scripts/ocr_pages.py, cached)."""
        ocr = self.cfg.get("ocr")
        if not ocr:
            # column_years: the printed amount columns' years, left to right, where a header prints the wrong ones
            column_years = self.cfg.get("column_years")
            with open_pdf(self.pdf) as pdf:
                for page_no, page in enumerate(pdf.pages, 1):
                    text = (page.extract_text() or "").strip().splitlines()
                    yield page_no, text, partial(read_page, page, column_years=column_years)
            return
        dpi, clean, years = ocr["dpi"], ocr.get("clean", False), ocr["column_years"]
        ocr_document(self.pdf, dpi, fallback_rotate=ocr.get("fallback_rotate", 90), clean=clean)
        for tsv in sorted(cache_dir(self.pdf, dpi, clean).glob("page_*.tsv")):
            words = ocr_words(tsv, dpi)
            yield (int(tsv.stem.split("_")[1]), ocr_lines(words, years, self.primary),
                   partial(read_words, words, find_header=partial(ocr_bounds, years=years)))

    def ordered_pages(self):
        """pages() in reading order. Config "page_order" lists pages bound out
        of order, as [page, the page it should be read after]."""
        pages = list(self.pages()) if self.cfg.get("page_order") else self.pages()
        for page, after in self.cfg.get("page_order", []):
            i = next(i for i, p in enumerate(pages) if p[0] == page)
            moved = pages.pop(i)
            j = next(i for i, p in enumerate(pages) if p[0] == after)
            pages.insert(j + 1, moved)
        return pages

    def read(self):
        prev_kind, bounds = None, None
        dp_state = {}
        for page_no, text, reader in self.ordered_pages():
            kind, section, side = page_kind(text, self.primary)
            if kind == "deptpage-cont" and prev_kind not in ("deptpage", "deptpage-cont"):
                kind = None
            if kind is None and prev_kind in ("deptpage", "deptpage-cont") and text \
                    and "$" in text[0] and not text[0].startswith("County of"):
                kind = "deptpage-cont"
            if kind in (None, "deptsummary"):
                prev_kind = kind
                continue
            b, rows = reader(bounds if kind == "deptpage-cont" else None)
            if not b:
                self.unparsed.append((page_no, "no column header"))
                prev_kind = kind
                continue
            if self.cfg.get("ocr"):
                found, unresolved = proposals_for(self.doc, page_no, rows, row_keys(rows), b["years"])
                self.proposals += found
                self.proposals_unresolved += unresolved
            rows = self.corrections.apply(page_no, rows, b["years"])
            bounds = b
            if self.years is None:
                self.years = b["years"]
            elif self.years != b["years"]:
                self.unparsed.append((page_no, f"years {b['years']} differ from {self.years}"))
            if kind == "detail":
                self._detail(page_no, section, side, b, rows)
            elif kind == "bydept":
                self._bydept(page_no, section, side, b, rows)
            elif kind == "byaccount":
                self._byaccount(page_no, section, side, b, rows)
            else:
                self._deptpage(page_no, b, rows, dp_state)
            prev_kind = kind

    def _values(self, page_no, label, cells):
        y1, y2, var = amount(cells[0]), amount(cells[1]), amount(cells[2])
        if var is not None:
            self.variance.append((page_no, label, num(cells[0]), num(cells[1]), var))
        return y1, y2

    def _detail(self, page_no, section, side, b, rows):
        st = getattr(self, "_dstate", {})
        if st.get("key") != (section, side):
            st = {"key": (section, side), "fund": None, "code": None, "dept": None}
        for r in rows:
            if is_footer(r["label_words"]) or not r["label_words"]:
                continue
            fund, dept, acct, name = split_label(r["label_words"], b["label"])
            # 'Grand Total' can straddle the fund and department columns (the 2017 Other Funds report)
            if fund == "Grand Total" or dept == "Grand Total" or (not acct and f"{fund} {dept}" == "Grand Total"):
                y1, y2 = self._values(page_no, f"{section} {side} Grand Total", r["cells"])
                self.grand.append(dict(section=section, side=side, page=page_no, y1=y1, y2=y2))
                continue
            if fund:
                st["fund"] = fund
            if dept.endswith(" Total") and not acct:
                y1, y2 = self._values(page_no, dept, r["cells"])
                self.dept_totals.append(dict(section=section, side=side, fund=st["fund"],
                                             code=st["code"], department=st["dept"],
                                             printed_name=dept[:-6], page=page_no, y1=y1, y2=y2))
                continue
            if dept:
                parts = dept.split(" ", 1)
                if DEPT_CODE_RE.match(parts[0]):
                    st["code"], st["dept"] = parts[0], parts[1] if len(parts) > 1 else ""
                else:
                    st["code"], st["dept"] = None, dept
            if not acct:
                self.unparsed.append((page_no, " ".join(t for t, _ in r["label_words"])))
                continue
            y1, y2 = self._values(page_no, f"{st['dept']} {acct}", r["cells"])
            self.lines.append(dict(section=section, side=side, fund=st["fund"] or "",
                                   department_code=st["code"], department=st["dept"],
                                   account=acct, account_name=name, y1=y1, y2=y2,
                                   page=page_no, as_read="; ".join(r.get("as_read", []))))
        self._dstate = st

    def _bydept(self, page_no, section, side, b, rows):
        for r in rows:
            if is_footer(r["label_words"]) or not r["label_words"]:
                continue
            # Some pages print the revenue and the expenditure report one above
            # the other; the second report's title and header switch the side.
            if "Budgeted Revenues" in r["text"] or "Budgeted Expenditures" in r["text"]:
                side = "revenue" if "Revenues" in r["text"] else "expense"
                continue
            if r["text"].startswith("Department ") and "BUDGET" in r["text"]:
                continue
            words = r["label_words"]
            # A header that prints a Fund column after the department (the 2017 Other Funds report: 'A1300
            # Engineers Office B') puts the fund letter in the label: leave it out of the department name.
            fx, dx = b["label"].get("fund"), b["label"].get("department")
            if fx is not None and dx is not None and fx > dx:
                words = [(t, x) for t, x in words if x < fx - 12]
            label = " ".join(t for t, _ in words)
            y1, y2 = self._values(page_no, label, r["cells"])
            parts = label.split(" ", 1)
            code = parts[0] if DEPT_CODE_RE.match(parts[0]) else None
            name = parts[1] if code else label
            self.bydept.append(dict(section=section, side=side, code=code, department=name,
                                    page=page_no, y1=y1, y2=y2))

    def _byaccount(self, page_no, section, side, b, rows):
        """Rows: "61 Taxes 6111Real Estate At Discount" (group code and name on
        the group's first account), "6112 ..." (an account), "61 Total" and
        "Grand Total". An account's group is its code's first two digits; a
        printed group code that disagrees is reported. OCR may drop the
        group code ("Taxes 6111 ..."), glue "64Total" or misread "79" as "793".
        """
        for r in rows:
            if is_footer(r["label_words"]) or not r["label_words"]:
                continue
            words = [t for t, _ in r["label_words"]]
            label = " ".join(words)
            y1, y2 = self._values(page_no, label, r["cells"])
            if label == "Grand Total":
                self.byaccount.append(dict(section=section, side=side, kind="grand",
                                           group=None, account=None, page=page_no, y1=y1, y2=y2))
                continue
            m = re.fullmatch(r"(\d\d) ?(?:(\D+?) )?Total", label)
            if m:
                # '61 Total' (the books) or '61 Taxes Total' (the 2017-2018 take-away reports name the group)
                if m.group(2):
                    self.groups.setdefault(m.group(1), m.group(2))
                self.byaccount.append(dict(section=section, side=side, kind="group",
                                           group=m.group(1), account=None, page=page_no,
                                           y1=y1, y2=y2))
                continue
            i = next((i for i, t in enumerate(words) if re.match(r"^\d{4}", t)), None)
            pending, self._pending_group_total = getattr(self, "_pending_group_total", None), None
            if i is None:
                # The 2022 take-away report prints a group's "64 Total" label beside its last account line and the
                # total's amounts one line lower, on the next group's heading ("67 Other Revenue" + 64's total).
                hm = re.fullmatch(r"(\d\d) (\D+)", label)
                if pending and hm and y1 is not None:
                    self.groups.setdefault(hm.group(1), hm.group(2))
                    self.byaccount.append(dict(section=section, side=side, kind="group", group=pending,
                                               account=None, page=page_no, y1=y1, y2=y2))
                    continue
                self.unparsed.append((page_no, label))
                continue
            acct = words[i][:4]
            group = acct[:2]
            head = words[:i]
            if head and head[0].isdigit():
                if len(head[0]) == 2 and head[0] != group:
                    self.unparsed.append((page_no, f"{label}: group {head[0]} vs account {acct}"))
                head = head[1:]
            if head == ["Total"]:   # "64 Total" printed beside an account line: its amounts come on the next line
                self._pending_group_total = group
            elif head:
                self.groups[group] = " ".join(head)
            self.byaccount.append(dict(section=section, side=side, kind="account", group=group,
                                       account=acct, page=page_no, y1=y1, y2=y2))

    def _deptpage(self, page_no, b, rows, st):
        for r in rows:
            if is_footer(r["label_words"]) or not r["label_words"]:
                continue
            fund, dept, acct, name = split_label(r["label_words"], b["label"])
            if dept in ("Revenue Total", "Expense Total"):
                y1, y2 = self._values(page_no, f"{st.get('code')} {dept}", r["cells"])
                self.dept_pages.append(dict(kind="total", code=st.get("code"),
                                            side="revenue" if dept.startswith("Revenue") else "expense",
                                            account=None, page=page_no, y1=y1, y2=y2))
                continue
            if dept:
                parts = dept.split(" ", 1)
                if DEPT_CODE_RE.match(parts[0]):
                    st["code"] = parts[0]
            if not acct:
                self.unparsed.append((page_no, " ".join(t for t, _ in r["label_words"])))
                continue
            y1, y2 = self._values(page_no, f"{st.get('code')} {acct}", r["cells"])
            self.dept_pages.append(dict(kind="line", code=st.get("code"),
                                        side="revenue" if acct.startswith("6") else "expense",
                                        account=acct, page=page_no, y1=y1, y2=y2))

    # --- fixing up -----------------------------------------------------------

    def fill_codes(self):
        """Other Funds reports print department names, not codes; take the
        code from the book's own "by department" report."""
        by_name = {(r["department"]): r["code"] for r in self.bydept if r["code"]}
        for row in self.lines + self.dept_totals:
            if not row.get("department_code" if "department_code" in row else "code"):
                code = by_name.get(row["department"])
                if "department_code" in row:
                    row["department_code"] = code
                else:
                    row["code"] = code

    # --- checks --------------------------------------------------------------

    def checks(self):
        out = []
        y1n, y2n = (f"budget_{y}" for y in self.years)

        def add(check, page, label, printed, computed, column):
            p = 0 if printed is None else printed
            c = 0 if computed is None else computed
            diff = round(c - p, 2)
            out.append(dict(check=check, source_page=page, label=label, column=column,
                            printed=p, parsed=c, diff=diff,
                            passed=abs(diff) <= ROUNDING_TOLERANCE))

        def flag(check, page, label, column):
            # a problem, not an amount: always a failure (recorded as printed
            # 0 vs parsed 1, which the $5 tolerance would otherwise pass)
            out.append(dict(check=check, source_page=page, label=label, column=column,
                            printed=0, parsed=1, diff=1, passed=False))

        def pair(check, page, label, printed, computed):
            add(check, page, label, printed[0], computed[0], y1n)
            add(check, page, label, printed[1], computed[1], y2n)

        lines = pd.DataFrame(self.lines)
        lines[["y1", "y2"]] = lines[["y1", "y2"]].fillna(0)

        # 1. department totals vs their lines (detail reports)
        for t in self.dept_totals:
            m = lines[(lines.section == t["section"]) & (lines.side == t["side"])
                      & (lines.department == t["department"]) & (lines.fund == (t["fund"] or ""))]
            pair("department total", t["page"], f"{t['section']} {t['side']}: {t['printed_name']}",
                 (num_or0(t["y1"]), num_or0(t["y2"])), (m.y1.sum(), m.y2.sum()))
            if t["printed_name"] != t["department"]:
                flag("department total name", t["page"], f"{t['printed_name']} vs {t['department']}",
                     "name")

        # 2. grand totals vs the printed department totals (each of which is
        # checked against its lines above; summing ~1,200 separately rounded
        # lines straight to the grand total drifts by more than $5)
        for g in self.grand:
            ts = [t for t in self.dept_totals if t["section"] == g["section"] and t["side"] == g["side"]]
            pair("grand total vs departments", g["page"], f"{g['section']} {g['side']}",
                 (num_or0(g["y1"]), num_or0(g["y2"])),
                 (sum(num_or0(t["y1"]) for t in ts), sum(num_or0(t["y2"]) for t in ts)))

        # 3. by-department report vs detail department totals
        dt = defaultdict(lambda: [0, 0])
        for t in self.dept_totals:
            k = (t["section"], t["side"], t["code"] or t["department"])
            dt[k][0] += num_or0(t["y1"])
            dt[k][1] += num_or0(t["y2"])
        for r in self.bydept:
            if r["department"] == "Grand Total":
                ts = [t for t in self.dept_totals if t["section"] == r["section"] and t["side"] == r["side"]]
                pair("by-department grand total", r["page"], f"{r['section']} {r['side']}",
                     (num_or0(r["y1"]), num_or0(r["y2"])),
                     (sum(num_or0(t["y1"]) for t in ts), sum(num_or0(t["y2"]) for t in ts)))
                continue
            k = (r["section"], r["side"], r["code"] or r["department"])
            got = dt.get(k)
            if got is None:
                m = lines[(lines.section == r["section"]) & (lines.side == r["side"])
                          & (lines.department_code == r["code"])]
                got = (m.y1.sum(), m.y2.sum())
            pair("by-department report", r["page"], f"{r['section']} {r['side']}: {r['code']} {r['department']}",
                 (num_or0(r["y1"]), num_or0(r["y2"])), got)

        # 4. by-account report vs lines summed across departments
        for r in self.byaccount:
            m = lines[(lines.section == r["section"]) & (lines.side == r["side"])]
            if r["kind"] == "account":
                m = m[m.account == r["account"]]
                label = f"{r['side']} account {r['account']}"
            else:
                # group and grand totals: against the printed rows they add up
                # (the account rows, each checked against the lines, and the
                # group totals), since lines summed across every department
                # drift past $5 from separately rounded cells
                same = [a for a in self.byaccount if a["section"] == r["section"] and a["side"] == r["side"]]
                if r["kind"] == "group":
                    parts = [a for a in same if a["kind"] == "account" and a["group"] == r["group"]]
                    label = f"{r['side']} account group {r['group']} total"
                else:
                    parts = [a for a in same if a["kind"] == "group"]
                    label = f"{r['side']} by-account Grand Total"
                pair("by-account report", r["page"], f"{r['section']} {label}",
                     (num_or0(r["y1"]), num_or0(r["y2"])),
                     (sum(num_or0(a["y1"]) for a in parts), sum(num_or0(a["y2"]) for a in parts)))
                continue
            pair("by-account report", r["page"], f"{r['section']} {label}",
                 (num_or0(r["y1"]), num_or0(r["y2"])), (m.y1.sum(), m.y2.sum()))

        # 5. department pages vs detail lines. A department page normally
        # holds every line with its code; the book config can limit a page to
        # some sections, or add lines printed under another department
        # (config "department_pages").
        rules = self.cfg.get("department_pages", {})

        def page_lines(code):
            rule = rules.get(code, {})
            m = lines[lines.department_code == code]
            if rule.get("sections"):
                m = m[m.section.isin(rule["sections"])]
            for fund, dept in rule.get("add", []):
                m = pd.concat([m, lines[(lines.section == "Other Funds") & (lines.fund == fund)
                                        & (lines.department == dept)]])
            return m

        if self.dept_pages:
            dp = pd.DataFrame(self.dept_pages)
            dp[["y1", "y2"]] = dp[["y1", "y2"]].map(num_or0)
            for (code, side, acct), g in dp[dp.kind == "line"].groupby(["code", "side", "account"]):
                m = page_lines(code)
                m = m[(m.side == side) & (m.account == acct)]
                pair("department page line", int(g.page.iloc[0]), f"{code} {acct}",
                     (g.y1.sum(), g.y2.sum()), (m.y1.sum(), m.y2.sum()))
            for _, t in dp[dp.kind == "total"].iterrows():
                m = page_lines(t["code"])
                m = m[m.side == t["side"]]
                pair("department page total", int(t["page"]), f"{t['code']} {t['side']} total",
                     (t["y1"], t["y2"]), (m.y1.sum(), m.y2.sum()))

        # 6. printed variance = new year - prior year, on every row that prints one
        for page, label, a, b, var in self.variance:
            add("printed variance", page, label, var, b - a, "variance")

        # every department line must have a code
        for row in self.lines:
            if not row["department_code"]:
                flag("department code", row["page"], f"{row['department']} has no code", "code")
                break
        for page, text in self.unparsed:
            flag("unparsed row", page, text, "row")
        for page, text in self.corrections.stale:
            flag("ocr correction", page, text, "correction")
        for i, c in enumerate(self.corrections.rows):
            if i not in self.corrections.used and not any(
                    str(p) == c["source_page"] and c["row_label"] in t for p, t in self.corrections.stale):
                flag("ocr correction", c["source_page"], f"correction not applied: {c['row_label']}",
                     "correction")
        return pd.DataFrame(out)


def num_or0(v):
    return 0 if v is None or (isinstance(v, float) and pd.isna(v)) else v


def acknowledge(checks, doc, gov):
    checks["acknowledged"] = ""
    file = gov.notes / "known_issues.csv"
    if not file.exists():
        return checks
    known = pd.read_csv(file, dtype=str)
    known = known[known.source_doc == doc]
    for _, k in known.iterrows():
        hit = (checks.source_page.astype(str) == str(k.source_page)) & (checks.label == k.label)
        checks.loc[hit & ~checks.passed, "acknowledged"] = k.note
    return checks


def category(side, account, groups):
    return groups.get(account[:2], f"{side.title()} {account[:2]}")


def crossbook(gov):
    """Compare every pair of County books that print the same year's budget,
    line by line (section, fund, department, side, account). Writes
    crosscheck_<year>_<older>_vs_<newer>.csv and returns a list of
    (year, older, newer, lines, differing, net) for the report.

    Differences are expected where the County amended the budget after the
    older book or restated it under new accounts (mapping/account_changes.csv);
    they are reported, not failed, as the city's cross-book checks are.
    """
    out_dir = gov.processed
    books = {}
    for f in sorted(out_dir.glob("line_items_*.csv")):
        d = pd.read_csv(f, dtype={"account": str})
        d["fund"] = d.fund.fillna("")
        books[f.stem.removeprefix("line_items_")] = d
    key = ["section", "fund", "department_code", "side", "account"]
    out = []
    for a_name, a in books.items():
        for b_name, b in books.items():
            if a_name == b_name:
                continue
            years_a = {c[7:] for c in a.columns if c.startswith("budget_")}
            years_b = sorted(c[7:] for c in b.columns if c.startswith("budget_"))
            # a is the older book: the year it budgets is b's prior year
            if years_b[0] not in years_a or max(years_a) != years_b[0]:
                continue
            col = f"budget_{years_b[0]}"
            ga = a.groupby(key).agg(older=(col, "sum"), account_name=("account_name", "first"),
                                    older_page=("source_page", "first")).reset_index()
            gb = b.groupby(key).agg(newer=(col, "sum"), newer_page=("source_page", "first")).reset_index()
            m = ga.merge(gb, on=key, how="outer")
            m[["older", "newer"]] = m[["older", "newer"]].fillna(0)
            m["diff"] = m.newer - m.older
            m["differs"] = m["diff"].abs() > ROUNDING_TOLERANCE
            m.insert(0, "fiscal_year", int(years_b[0]))
            m.to_csv(out_dir / f"crosscheck_{years_b[0]}_{a_name}_vs_{b_name}.csv", index=False)
            out.append((years_b[0], a_name, b_name, len(m), int(m.differs.sum()),
                        float(m.loc[m.differs, "diff"].sum())))
    return out


def run(pdf, gov, quiet=False):
    """Extract and validate one book of the government `gov`; return (exit status, report lines). The book's settings
    come from governments/<id>/books/<pdf-name>.yaml."""
    pdf = Path(pdf)
    cfg = govconfig.book_config(gov.id, pdf.name) or {}
    out_dir = gov.processed

    book = Book(pdf, cfg, gov)
    book.read()
    book.fill_codes()
    checks = acknowledge(book.checks(), book.doc, gov)
    y1, y2 = book.years
    if cfg.get("years") and cfg["years"] != book.years:
        return 1, [f"{book.doc}: config years {cfg['years']} differ from the book's {book.years}"]
    groups = {**cfg.get("account_groups", {}), **book.groups}

    out_dir.mkdir(parents=True, exist_ok=True)
    items = pd.DataFrame(book.lines).rename(columns={"y1": f"budget_{y1}", "y2": f"budget_{y2}",
                                                     "page": "source_page"})
    items.insert(0, "source_doc", book.doc)
    if not items.as_read.astype(bool).any():
        items = items.drop(columns="as_read")   # text books: nothing was corrected
    items["category"] = [category(s, a, groups) for s, a in zip(items.side, items.account)]
    items.to_csv(out_dir / f"line_items_{pdf.stem}.csv", index=False)

    primary = gov.primary_fund
    long_rows = []
    for _, r in items.iterrows():
        for y in (y1, y2):
            v = r[f"budget_{y}"]
            if pd.isna(v):
                continue
            long_rows.append(dict(
                fiscal_year=y, doc_type="budget",
                fund=primary if r.section == primary else f"Fund {r.fund}",
                section=r.section, department_code=r.department_code, department=r.department,
                account_code=f"{r.department_code}-{r.account}", account=r.account,
                account_name=r.account_name, side=r.side, category=r.category, amount=v,
                source_doc=book.doc, source_page=r.source_page))
    pd.DataFrame(long_rows, columns=LONG_COLUMNS).to_csv(out_dir / f"budget_long_{pdf.stem}.csv", index=False)
    checks.to_csv(out_dir / f"validation_{pdf.stem}.csv", index=False)
    if cfg.get("ocr"):
        write_proposals(out_dir / f"ocr_proposals_{pdf.stem}.csv", book.proposals)

    failed = checks[~checks.passed]
    unreviewed = failed[failed.acknowledged == ""]
    rep = []
    print = rep.append  # noqa: A001 - collect the report instead of printing
    print(f"{book.doc}: budgets {y1} and {y2}")
    print(f"  line items: {len(items)}  ({primary} {sum(items.section == primary)}, "
          f"Other Funds {sum(items.section == 'Other Funds')})")
    for (sec, side), g in items.groupby(["section", "side"]):
        print(f"  {sec:12s} {side:8s} {y1}: {g[f'budget_{y1}'].sum():>14,.0f}   {y2}: {g[f'budget_{y2}'].sum():>14,.0f}")
    print(f"  checks: {len(checks)}  passed {int(checks.passed.sum())}  "
          f"failed {len(failed)} (reviewed {len(failed) - len(unreviewed)}, unreviewed {len(unreviewed)})")
    if cfg.get("ocr"):
        print(f"  OCR proposals: {len(book.proposals)} rows the printed arithmetic singles out; "
              f"{book.proposals_unresolved} other rows off that % change cannot settle")
    for _, f in unreviewed.head(40).iterrows():
        print(f"    FAIL p{f.source_page} {f.check}: {f.label} [{f.column}] printed {f['printed']:,} parsed {f['parsed']:,} diff {f['diff']:,}")
    if len(unreviewed) > 40:
        print(f"    ... {len(unreviewed) - 40} more in validation_{pdf.stem}.csv")
    return (1 if len(unreviewed) else 0), rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="+")
    ap.add_argument("--gov", help=f"government id (default: the only government with {FAMILY} books)")
    args = ap.parse_args()
    gov = govconfig.government_for_family(args.gov, FAMILY)
    status = 0
    for pdf in args.pdf:
        code, rep = run(pdf, gov)
        print("\n".join(rep))
        status = max(status, code)
    for year, a, b, n, nd, net in crossbook(gov):
        print(f"cross-book {year}: {a} vs {b}: {n} lines, {nd} differ (net {net:+,.0f})")
    return status


if __name__ == "__main__":
    sys.exit(main())
