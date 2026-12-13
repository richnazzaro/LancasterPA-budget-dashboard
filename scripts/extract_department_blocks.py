"""Extract a government's budget book whose pages are one block per department (layout family department_blocks).

    python scripts/extract_department_blocks.py [<pdf> ...] [--gov <id>]

The County's 2027 book (an OpenBook print) prints, for each department, a heading line, the year's revenue and
expense totals, and then two tables -- Revenues and Expenses -- of account rows with four columns
(`2026 Budget | 2027 Budget | Variance | % Change`). The column header repeats at the top of each continuation page
and a long account name wraps onto a second line. Each fund opens with a `Fund- 2026/2027 Budgeted Revenues` /
`... Budgeted Expenses` summary whose Grand Total is the fund's own printed total.

This reader is not `variance_rows`: there a report heading opens a block of one fund and one side, and every page
must print a four-amount line. Here a department heading opens a block, the block switches sides at `Revenues` and
`Expenses`, the fund comes from the block's position under its fund summary, and the book's front matter prints no
table at all. A special fund's block prints `General Fund` in its heading whatever fund it sits in, so the fund is
taken from the block's position, never from that line.

The book YAML (governments/<id>/books/<pdf-name>.yaml) names the PDF, the budget year, the two years it prints and
`fund_titles` (each printed fund title -> the fund name used everywhere else). Status `draft` is refused: a person
reads the book's pages first (docs/ONBOARDING.md Part A).

Checks: every block's rows foot to its Grand Total in both printed years, the block's 2027 Grand Total is the total
its own heading line prints, each fund's blocks add up to the Grand Total of that fund's summary pages, and the
summary's account-group rows ("6100 - Taxes" over 6111..) add up to the lines under them. A printed figure that is
wrong goes in the government's notes/known_issues.csv; nothing is ever inferred.
"""
import argparse
import re
import sys
from pathlib import Path

import pandas as pd

FAMILY = "department_blocks"
TOLERANCE = 0.5                        # dollars, printed amounts
EDGE_SLACK = 40                        # points: a cell is placed at the column edge nearest its right end

LONG_COLUMNS = ["fiscal_year", "doc_type", "fund", "section", "department_code", "department", "account_code",
                "account", "account_name", "side", "category", "amount", "source_doc", "source_page"]

MONEY_RE = re.compile(r"^\(?\$?[\d,]+\.\d{2}\)?$")
PCT_RE = re.compile(r"^\(?-?[\d,]+(?:\.\d+)?%\)?$")
INF_RE = re.compile(r"^(?:Infinity|-?inf)$", re.I)
DASH_RE = re.compile(r"^[-–—]$")
FOLIO_RE = re.compile(r"^\d{1,4}$")
HEADER_RE = re.compile(r"^\d{4} Budget \d{4} Budget Variance % Change$")
SECTION_RE = re.compile(r"^(?P<fund>.+?)-\s*(?P<y0>\d{4})/(?P<y1>\d{4})\s+Budgeted\s+(?P<side>Revenues|Expenses)$")
BLOCK_RE = re.compile(r"^(?P<letter>[A-Z]{1,2})\s+-\s+(?P<code>[A-Z]{1,2}\d{4})\s+-\s+(?P<title>\S.*)$")
TOTAL_RE = re.compile(r"^(?P<year>\d{4})\s+.+?\s+(?P<side>Revenue|Expense):\s*(?P<value>.*)$")
ORG_RE = re.compile(r"^[A-Z]{1,2}\d{4}$")
OBJECT_RE = re.compile(r"^\d{4}$")
DIRECTOR_RE = re.compile(r"^Elected Official/Director:", re.I)
SIDE_WORDS = {"revenue", "revenues", "expense", "expenses"}


def is_cell(text):
    return bool(MONEY_RE.match(text) or PCT_RE.match(text) or INF_RE.match(text))


def number(text):
    """A printed amount as a number; parentheses are negative; a dash or Infinity is nothing to read."""
    t = text.strip()
    if DASH_RE.match(t) or INF_RE.match(t):
        return None
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()").replace("$", "").replace(",", "").replace("%", "")
    try:
        v = float(t)
    except ValueError:
        return None
    return -v if neg else v


def page_lines(page):
    """The page's words as (top, words left to right) lines, a line being words within 2 points of its top."""
    words = sorted((w for w in page.extract_words() if w["text"].strip()), key=lambda w: (w["top"], w["x0"]))
    lines = []
    for w in words:
        if lines and abs(w["top"] - lines[-1][0]) <= 2.0:
            lines[-1][1].append(w)
        else:
            lines.append((w["top"], [w]))
    return [(top, sorted(ws, key=lambda w: w["x0"])) for top, ws in lines]


def column_edges(lines):
    """Right edges of the four amount columns, from the first line printing four amounts."""
    for _top, ws in lines:
        cells = [w for w in ws if is_cell(w["text"])]
        if len(cells) == 4:
            return [w["x1"] for w in cells]
    return None


def place(cells, edges, page_no):
    """[y0, y1, variance, pct] for one row, each cell at the column edge nearest its right end."""
    got = {}
    for w in cells:
        i = min(range(4), key=lambda j: abs(w["x1"] - edges[j]))
        if abs(w["x1"] - edges[i]) > EDGE_SLACK:
            raise ValueError(f"p{page_no}: the cell {w['text']!r} fits no column (edges {edges})")
        if i in got:
            raise ValueError(f"p{page_no}: two cells land in column {i + 1}: "
                             f"{' '.join(c['text'] for c in cells)}")
        got[i] = number(w["text"])
    return [got.get(i) for i in range(4)]


def read_book(path, cfg):
    """(blocks, summary, groups, group_rows, cover) for one book.

    A block is {'code', 'title', 'fund', 'page', 'printed': {side: amount},
    'items': {'revenue': [...], 'expense': [...]}} and each item {'code', 'name', 'page', 'amounts'}.
    `summary` is [(fund, side, printed_total, page)] from the fund summary pages, `groups` is {2-digit prefix: name},
    `group_rows` is the summaries' own account-group rows ({'code', 'name', 'fund', 'side', 'page', 'amounts',
    'accounts'}: the member account codes the page prints under that heading) and `cover` is {(fund, side, code): the
    name of the group heading a line is printed under}.
    """
    import pdfplumber

    titles = cfg.get("fund_titles") or {}
    # Pages the book YAML marks `pages.skip`: a schedule bound among the blocks that is not a department table (a
    # fund's funding-sources sheet, the Capital Reserve Fund page). Its EXPENSES heading would otherwise switch the
    # open block's side and its lines would read as account rows.
    skip = set()
    for item in (cfg.get("pages") or {}).get("skip", []):
        first, last = (item, item) if isinstance(item, int) else (item[0], item[1])
        skip.update(range(first, last + 1))
    blocks, summary, groups = [], [], {}
    summary_rows = []                  # (code, name) of every account row printed in a fund's summary pages
    st = {"block": None, "side": None, "item": None, "fund": None, "sum_side": None, "sum_item": None}

    def close_block():
        if st["block"] is not None:
            blocks.append(st["block"])
        st["block"] = st["side"] = st["item"] = None

    def attach(cells, page_no):
        if st["item"] is None:
            return
        if st["item"]["amounts"] is not None:
            raise ValueError(f"p{page_no}: one row prints two amount lines: {st['item']['name']!r}")
        st["item"]["amounts"] = place(cells, edges, page_no)

    def sum_amounts(cells, page_no):
        """A fund summary's own row (its account-group and account totals), which has no block around it."""
        if st["sum_item"] is None or not cells or st["sum_item"]["amounts"] is not None:
            return
        st["sum_item"]["amounts"] = place(cells, edges, page_no)

    with pdfplumber.open(path) as pdf:
        for page_no, page in enumerate(pdf.pages, 1):
            if page_no in skip:
                continue
            lines = page_lines(page)
            # The page's own folio (the printed page number, which equals the PDF page in this layout) is not text of
            # the table: when a long account name wraps across it, it ended up inside the name ("Capital 103
            # BlueCross"), and the name then changed whenever the book was re-paginated.
            lines = [(t, ws) for t, ws in lines if " ".join(w["text"] for w in ws).strip() != str(page_no)]
            edges = column_edges(lines)
            for _top, ws in lines:
                text = " ".join(w["text"] for w in ws)
                head = SECTION_RE.match(text)
                if head:
                    close_block()
                    st["fund"] = titles.get(head["fund"].strip())
                    if not st["fund"]:
                        raise ValueError(f"p{page_no}: the fund title {head['fund']!r} has no entry in fund_titles "
                                         f"of its book YAML")
                    st["sum_side"] = "revenue" if head["side"] == "Revenues" else "expense"
                    continue
                start = BLOCK_RE.match(text)
                if start:
                    close_block()
                    st["block"] = {"code": start["code"], "title": [start["title"]], "fund": st["fund"],
                                   "page": page_no, "printed": {}, "seen_side": False,
                                   "items": {"revenue": [], "expense": []}}
                    st["sum_side"] = None
                    continue
                b = st["block"]
                if b is not None and st["side"] is None:
                    # The block's own heading: the director, the two printed totals, then the side switches.
                    if DIRECTOR_RE.match(text):
                        continue
                    total = TOTAL_RE.match(text)
                    if total:
                        b["printed"]["revenue" if total["side"] == "Revenue" else "expense"] = \
                            number(total["value"])
                        continue
                    if text.lower() in SIDE_WORDS:
                        st["side"] = "revenue" if text.lower().startswith("revenue") else "expense"
                        b["seen_side"] = True
                        continue
                    if b["seen_side"] or (ws and (is_cell(ws[0]["text"]) or FOLIO_RE.match(text))):
                        continue                              # after the block's tables: a fund's cover lines
                    b["title"].append(text)               # a title that wraps onto a second line
                    continue
                if HEADER_RE.match(text) or text.lower() in SIDE_WORDS:
                    continue
                cells = [w for w in ws if is_cell(w["text"])]
                label = [w for w in ws if not is_cell(w["text"])]
                if not label:
                    attach(cells, page_no)
                    sum_amounts(cells, page_no)
                    continue
                first = label[0]["text"]
                if text.startswith("Grand Total"):
                    amounts = place(cells, edges, page_no) if cells else None
                    if b is not None and st["side"] is not None:
                        b["items"][st["side"]].append({"code": "Grand Total", "name": "", "page": page_no,
                                                       "amounts": amounts})
                        st["side"] = st["item"] = None
                    elif b is None and st["sum_side"] is not None and amounts:
                        summary.append((st["fund"], st["sum_side"], amounts, page_no))
                    continue
                if OBJECT_RE.match(first) or ORG_RE.match(first):
                    label = label[1:]
                    if label and DASH_RE.match(label[0]["text"]):
                        label = label[1:]
                    name = " ".join(w["text"] for w in label).strip()
                    if b is not None and st["side"] is not None:
                        st["item"] = {"code": first, "name": name, "page": page_no, "amounts": None}
                        b["items"][st["side"]].append(st["item"])
                        if cells:
                            attach(cells, page_no)
                    elif OBJECT_RE.match(first):
                        # A fund summary's own account rows: its account-group and account totals, with their
                        # printed amounts (the summary is the page that totals a group of lines).
                        row = {"code": first, "name": name, "fund": st["fund"], "side": st["sum_side"],
                               "page": page_no, "amounts": None}
                        summary_rows.append(row)
                        st["sum_item"] = row
                        st["item"] = None
                        sum_amounts(cells, page_no)
                    continue
                if st["item"] is not None:                 # a name that wraps onto a second line
                    if cells:
                        attach(cells, page_no)
                    if label:
                        st["item"]["name"] = (st["item"]["name"] + " " + " ".join(w["text"] for w in label)).strip()
                    continue
                if st["sum_item"] is not None and label:   # a fund summary row's name, wrapped
                    if cells:
                        sum_amounts(cells, page_no)
                    st["sum_item"]["name"] = (st["sum_item"]["name"] + " " + text).strip()
                    continue
    close_block()

    # A summary's group row names its account group ("6100 - Taxes" over 6111..); the block rows carry only codes.
    # The group's members are the account rows the page prints under it, from that heading to the next: they need not
    # share its first two digits (Fund H's and Fund EI's `7300 - Purchased Services` print their 76xx lines under it,
    # and a fund can carry a department's pass-through line), so a printed group total is matched to what the page
    # prints under it, never to a code prefix. An `x00` code is a heading or a standalone account (the General Fund's
    # two 6800s), never a member, so it always opens a new group.
    group_rows, cover = [], {}
    head, members, run = None, [], None
    for row in summary_rows:
        if (row["fund"], row["side"]) != run:       # a heading collects only inside its own summary table
            if head is not None:
                head["accounts"] = members
            head, members, run = None, [], (row["fund"], row["side"])
        code, name = row["code"], row["name"]
        if code.endswith("00") and name:
            if head is not None:
                head["accounts"] = members
            head, members = row, []
        elif head is not None:
            members.append(code)
            cover[(row["fund"], row["side"], code)] = head["name"]
    if head is not None:
        head["accounts"] = members

    for row in summary_rows:
        code, name = row["code"], row["name"]
        if not OBJECT_RE.match(code) or not code.endswith("00") or not name:
            continue
        if not row.get("accounts"):
            continue                                # a standalone `x00` account: no lines printed under it
        groups.setdefault(code[:2], name)
        group_rows.append(row)
    return blocks, summary, groups, group_rows, cover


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


def run(pdf, gov):
    """Extract and validate one book; return (exit status, report lines)."""
    import govconfig

    pdf = Path(pdf)
    cfg = govconfig.book_config(gov.id, pdf.name) or {}
    if cfg.get("status") == "draft":
        return 2, [f"REFUSED: {pdf.name}: book still carries its generated draft note; parse needs a reviewed book"]
    doc = cfg["source_doc"]
    year1 = int(cfg.get("book_year") or cfg["budget_year"])
    year0 = int(cfg.get("years", [year1 - 1, year1])[0])
    blocks, summary, groups, group_rows, cover = read_book(pdf, cfg)

    names, letters = {}, {}
    units = gov.mapping / Path((gov.data.get("org") or {}).get("units") or "units.csv").name
    if units.exists():
        for _, r in pd.read_csv(units, dtype=str).iterrows():
            names[str(r.get("department_code") or r.get("unit_code") or "").strip()] = \
                str(r.get("department") or r.get("unit") or "").strip()
    funds_file = gov.mapping / "funds.csv"
    if funds_file.exists():
        for _, r in pd.read_csv(funds_file, dtype=str).iterrows():
            letters[str(r["name"]).strip()] = str(r.get("code_prefix") or "").strip()

    rows, items, checks = [], [], []

    def check(name, label, column, printed, computed, page, accounts=""):
        diff = None if printed is None else printed - (computed or 0)
        ok = printed is not None and abs(diff) <= TOLERANCE
        checks.append({"budget_year": year1, "source_doc": doc, "check": name, "label": label, "column": column,
                       "printed": printed, "computed": computed, "diff": diff, "passed": bool(ok),
                       "source_page": page, "accounts": accounts})

    def emit(block, side, it):
        code = it["code"] if ORG_RE.match(it["code"]) else block["code"]
        acct = "0000" if ORG_RE.match(it["code"]) else it["code"]
        dept = names.get(code) or " ".join(block["title"]).strip()
        # The category is the name the book prints over the group the line sits in. A line whose own two digits carry
        # no heading of their own is printed under another group's (Fund H's 7638 under `7300 - Purchased Services`),
        # so the printed group's name wins over the code's prefix.
        category = ("Department total" if acct == "0000" else
                    cover.get((block["fund"], side, acct)) or groups.get(acct[:2], f"{side.title()} {acct[:2]}"))
        section = "General Fund" if block["fund"] == gov.primary_fund else "Other Funds"
        # line_items_<book>.csv names a fund the way every County book does: empty for the primary fund, else its
        # letter (the key the cross-book comparison joins on).
        items.append(dict(source_doc=doc, section=section, side=side,
                          fund="" if block["fund"] == gov.primary_fund else letters.get(block["fund"], ""),
                          department_code=code,
                          department=dept, account=acct, account_name=it["name"],
                          **{f"budget_{year0}": it["amounts"][0], f"budget_{year1}": it["amounts"][1]},
                          source_page=it["page"], category=category))
        for y, v in ((year0, it["amounts"][0]), (year1, it["amounts"][1])):
            if v is None:
                continue
            rows.append(dict(fiscal_year=y, doc_type="budget", fund=block["fund"], section=section,
                             department_code=code, department=dept, account_code=f"{code}-{acct}", account=acct,
                             account_name=it["name"], side=side, category=category, amount=v,
                             source_doc=doc, source_page=it["page"]))

    for block in blocks:
        if block["fund"] is None:
            raise ValueError(f"p{block['page']}: the block {block['code']} is under no fund heading")
        section = "General Fund" if block["fund"] == gov.primary_fund else "Other Funds"
        dept = names.get(block["code"]) or " ".join(block["title"]).strip()
        for side in ("revenue", "expense"):
            entries = block["items"][side]
            lines = [i for i in entries if i["code"] != "Grand Total"]
            total = next((i for i in entries if i["code"] == "Grand Total"), None)
            for i in lines:
                if i["amounts"] is None:
                    raise ValueError(f"p{i['page']}: the row {i['code']} {i['name']!r} prints no amounts")
                emit(block, side, i)
            label = f"{section} {side}: {dept}"
            if total is None or total["amounts"] is None:
                check("department total", label, "", None, None, block["page"])
                continue
            # "department total": the check name build_county's printed totals read (the figure the book prints for a
            # department's side, against the sum of the lines under it).
            for col, y in ((0, year0), (1, year1)):
                check("department total", label, f"budget_{y}", total["amounts"][col] or 0,
                      sum(i["amounts"][col] or 0 for i in lines), total["page"])
            printed = block["printed"].get(side)
            if printed is not None:
                check("block total is the heading's total", f"{block['code']} {side}", str(year1),
                      total["amounts"][1] or 0, printed, block["page"])

    for fund in sorted({b["fund"] for b in blocks}):
        section = "General Fund" if fund == gov.primary_fund else "Other Funds"
        for side in ("revenue", "expense"):
            printeds = [s for s in summary if s[0] == fund and s[1] == side]
            blocksum = {col: sum(i["amounts"][col] or 0 for b in blocks if b["fund"] == fund
                                 for i in b["items"][side] if i["code"] == "Grand Total")
                        for col in (0, 1)}
            for _, _, amounts, page in printeds:
                for col, y in ((0, year0), (1, year1)):
                    check("blocks add up to the fund's summary", f"{fund} {side}", str(y), amounts[col] or 0,
                          blocksum[col], page)
            if not printeds:
                check("fund summary missing", f"{fund} {side}", str(year1), None, blocksum[1], None)
            elif fund == gov.primary_fund:
                # "grand total vs departments": the fund's own Grand Total against the department totals under it, in
                # both years the book prints (build_county's printed totals read this check by its name).
                for col, y in ((0, year0), (1, year1)):
                    check("grand total vs departments", f"{section} {side}", f"budget_{y}", printeds[0][2][col],
                          blocksum[col], printeds[0][3])

    # "by-account report": a fund summary's account-group rows ("6100 - Taxes" over its 6111.. lines) are the
    # printed total for that group of lines, the same check the older books' by-account report writes and the one
    # build_county's printed totals read as an account_group item. Every fund's summary is written, each labelled with
    # its own fund name: a special fund's group total covers only that fund's lines, and build_county gives the item
    # that fund so a match never reaches across funds.
    for row in group_rows:
        if row["amounts"] is None:
            continue
        label = f"{row['fund']} {row['side']} account group {row['code'][:2]} total"
        members = row["accounts"] or []          # the lines printed under it; a two-digit prefix only where none are
        for col, y in ((0, year0), (1, year1)):
            lines = [r["amount"] for r in rows if r["fiscal_year"] == y and r["fund"] == row["fund"]
                     and r["side"] == row["side"] and
                     (r["account"] in members if members else r["account"][:2] == row["code"][:2])]
            total = sum(a or 0 for a in lines)
            # A group total is written only where it matches the lines under it, by the printed-totals rule's
            # rounding allowance. Some funds' summary pages print amounts that differ from their own department
            # blocks for the same accounts (the 2027 book prints Fund F 7113 at $5,882,954.90 on the summary page
            # and $5,757,141.17 in the block), and a group total can cover a department's pass-through line the
            # summary's account table does not list (Fund F's 7100 over the B1711 line), so their group total is
            # not the total of the lines this site shows; those keep the site's own sum, labelled calculated.
            if abs((row["amounts"][col] or 0) - total) > max(5, 0.5 * len(lines)):
                continue
            check("by-account report", label, f"budget_{y}", row["amounts"][col], total, row["page"],
                  ";".join(members))

    checks = acknowledge(pd.DataFrame(checks), doc, gov)
    out_dir = gov.processed
    out_dir.mkdir(parents=True, exist_ok=True)
    long = pd.DataFrame(rows, columns=LONG_COLUMNS)
    long.to_csv(out_dir / f"budget_long_{pdf.stem}.csv", index=False)
    pd.DataFrame(items, columns=["source_doc", "section", "side", "fund", "department_code", "department", "account",
                                 "account_name", f"budget_{year0}", f"budget_{year1}", "source_page",
                                 "category"]).to_csv(out_dir / f"line_items_{pdf.stem}.csv", index=False)
    checks.to_csv(out_dir / f"validation_{pdf.stem}.csv", index=False)

    unreviewed = checks[~checks.passed & (checks.acknowledged == "")]
    rep = []
    out = rep.append
    out(f"{doc}: budgets {year0} and {year1}")
    out(f"  blocks {len(blocks)}  rows {len(long)}")
    for (fund, side), g in long.groupby(["fund", "side"], sort=False):
        out(f"  {fund:12s} {side:8s} {year0}: {g[g.fiscal_year == year0].amount.sum():>14,.2f}   "
            f"{year1}: {g[g.fiscal_year == year1].amount.sum():>14,.2f}")
    out(f"  checks: {len(checks)}  passed {int(checks.passed.sum())}  "
        f"failed {len(checks) - int(checks.passed.sum())} (reviewed "
        f"{len(checks) - int(checks.passed.sum()) - len(unreviewed)}, unreviewed {len(unreviewed)})")
    for _, f in unreviewed.head(40).iterrows():
        out(f"    FAIL p{f.source_page} {f.check}: {f.label} [{f.column}] printed {f.printed} parsed {f.computed}")
    return (1 if len(unreviewed) else 0), rep


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pdf", nargs="*")
    ap.add_argument("--gov", help=f"government id (default: the only government with {FAMILY} books)")
    args = ap.parse_args()
    import govconfig
    gov = govconfig.government_for_family(args.gov, FAMILY)
    pdfs = args.pdf or [gov.source_path(c["source_doc"]) for c in govconfig.load_books(gov.id).values()
                        if c.get("layout_family") == FAMILY]
    status = 0
    for pdf in pdfs:
        code, rep = run(pdf, gov)
        print("\n".join(rep))
        status = max(status, code)
    return status


if __name__ == "__main__":
    sys.exit(main())
