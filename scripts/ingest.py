"""One command for any government's budget books: detect, extract, check.

Thin wrapper: the command line lives in scripts/budget.py (no subcommand = run_books). The helpers below
(READERS, ingest(), report_books(), neighbour_checks(), ...) stay here and are imported by budget.py and by
downstream code.

Usage:
    python scripts/ingest.py "governments/lancaster-city/sources/2026-Adopted-Budget-2026.pdf"
    python scripts/ingest.py --all                 # every PDF of the default government (site.yaml)
    python scripts/ingest.py --gov lancaster-county --all
    python scripts/ingest.py --all --dir "/path/to/folder of PDFs"
    python scripts/ingest.py --county              # old name for --gov <route county> --all

Each PDF is read by the reader its book YAML (governments/<id>/books/<pdf-name>.yaml) names with layout_family
(the READERS table below). PDFs that government.yaml names as other documents (an org chart, unit descriptions, a
budget presentation) are skipped by --all. Two kinds of reader:
  - per book (lineitem_columns, projection_book, pde2028): steps 1-4 below, one PDF at a time (a pde2028 form's
    reader reads its own Fund Balance Summary, so the fund balance step uses its result);
  - per family (xposition_rows, budget_resolution, variance_rows, audited_report): all of the government's books of
    the family at once, then the next family (AFTER_BOOKS): budget books read by x-position (extract_county.py) and
    every pair of them that print the same year compared line by line; budget resolutions
    (extract_county_resolutions.py, checked against the books' printed Grand Totals); the context facts in
    notes/context_facts.csv checked against the pages they cite (verify_county_context.py); the Revenue and Expense
    Summary reports (extract_variance.py, checked against the books' older year and the resolutions); audited reports
    (extract_county_acfr.py, tied out to the books). A scanned
    book is OCR'd (cached) with the "ocr" settings of its book YAML.

For each per-book PDF:
  1. Detect whether it has a usable text layer (share of pages with text) or
     needs OCR. OCR runs automatically and is cached (data/ocr_cache/).
  2. Load its layout from its book YAML. If there is none, infer one
     from the column header rows ("2025 ORIGINAL BUDGET", "RECEIVED YTD
     11/14/2025", "2026 PROPOSED", ...) and the staffing header, write it,
     and say so: an inferred config must be reviewed before it is trusted.
  3. Extract and validate (extract_layout.py, or extract_budget.py for the
     2027-style book; both write staffing_<doc>.csv in long form: one row per
     position and staffing column, with fiscal_year, figure, count, salary) and cross-check against the neighbouring books:
     book B-1's PROPOSED vs this book's ORIGINAL BUDGET, and this book's
     PROPOSED vs book B+1's ORIGINAL BUDGET.
  4. Print a short report.

Exit status: 0 when everything passes or is a reviewed source issue; 1 when
any book has unreviewed failed checks; 2 when a config was inferred this run
(review it, then run again) or a PDF could not be processed.
"""

import contextlib
import io
import json
import re
import sys
from collections import Counter, namedtuple
from datetime import date
from pathlib import Path

import pypdfium2 as pdfium
import yaml

from budget_common import OUT_DIR, ROOT
import crosscheck
import extract_budget
import extract_layout
import extract_projections
import fund_balance
import govconfig
from extract_layout import load_page_lines, load_text_page_lines
from ocr_pages import cache_dir, ocr_document
TEXT_PAGE_CHARS = 50       # a page "has text" when it yields this many characters
TEXT_BOOK_SHARE = 0.8      # a book is text-layer when this share of pages has text

HEADER_WORDS = {"ACTUAL", "ORIGINAL", "AMENDED", "ADOPTED", "BUDGET", "YTD",
                "RECEIVED", "EXPENDED", "PROJECTED", "PROPOSED", "REVISED"}
RE_YEAR = re.compile(r"\b(20\d\d)\b")
RE_DATE = re.compile(r"\b\d{1,2}/\d{1,2}/(\d{4})\b")


# --------------------------------------------------------------------------
# 1. Text layer or OCR?
# --------------------------------------------------------------------------

def text_share(pdf_path):
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        n = len(pdf)
        with_text = sum(len(pdf[i].get_textpage().get_text_range().strip())
                        >= TEXT_PAGE_CHARS for i in range(n))
    finally:
        pdf.close()
    return with_text / max(n, 1), n


# --------------------------------------------------------------------------
# 2. Infer a layout config from the header rows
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


def infer_config(pdf_path, source, gov):
    sigs, staff_rows = Counter(), Counter()
    pages_of = {}
    for page_no, lines, unit in _pages(pdf_path, source):
        text = "\n".join(l.text for l in lines)
        if "STAFFING" in text:
            row = _staffing_row(lines)
            if row:
                staff_rows[tuple(row)] += 1
            continue
        sig = _header_signature(lines, unit)
        if sig:
            sigs[sig] += 1
            pages_of.setdefault(sig, []).append(page_no)
    if not sigs:
        return None

    layouts, notes, merged = [], [], {}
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
            continue
        key = (json.dumps(columns), last_line)
        if key in merged:                       # same columns, e.g. RECEIVED vs EXPENDED YTD
            merged[key]["pages_seen"] += len(pages)
            continue
        merged[key] = {"name": f"layout_{len(layouts) + 1}", "pages_seen": len(pages),
                       "example_page": pages[0], "columns": columns,
                       "header_last_line": last_line}
        layouts.append(merged[key])
    if not layouts:
        return None

    main = layouts[0]
    budget_year = max((c["fiscal_year"] for c in main["columns"]
                       if c["doc_type"] == "proposed"),
                      default=max(c["fiscal_year"] for c in main["columns"]))
    template = _newest_layout_config(gov)
    if template is None:        # a government with no reviewed book: nothing to copy the fund/department maps from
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


def _layout_configs(gov):
    """Every book config of the government: {pdf stem: config}."""
    return govconfig.load_books(gov.id)


def budget_year(cfg):
    if cfg.get("budget_year"):
        return cfg["budget_year"]
    li = cfg.get("line_items", {})
    cols = li.get("columns") or [c for l in li.get("layouts", []) for c in l["columns"]]
    years = [c["fiscal_year"] for c in cols if c["doc_type"] == "proposed"]
    return max(years) if years else None


def _newest_layout_config(gov):
    """The newest reviewed book config of the government, or None when it has no reviewed book yet."""
    cfgs = [c for c in _layout_configs(gov).values() if "funds" in c and c.get("status") != "draft"]
    return max(cfgs, key=lambda c: budget_year(c) or 0) if cfgs else None


# --------------------------------------------------------------------------
# 3. Extract, validate, cross-check
# --------------------------------------------------------------------------

# Which code reads a book: its layout_family, and for line-item books how its pages are read (`reading`).
# A new layout needs a new row here (engine code, once); a new government or year never does.
#   scope "book":   one PDF at a time, with the per-book report below (line items, fund balance page, neighbours).
#   scope "family": every book of the family at once (they share output files or compare books with each other);
#                   run(gov, pdfs) prints its own report and returns an exit status.
Reader = namedtuple("Reader", "scope run")


def _xposition_books(gov, pdfs):
    """Budget books read by x-position rows (extract_county.py), then every pair of books printing the same year."""
    import extract_county
    status = 0
    for p in pdfs:
        cfg = govconfig.book_config(gov.id, p.name) or {}
        if text_share(p)[0] < TEXT_BOOK_SHARE and "ocr" not in cfg:
            # A scanned book is read by OCR with the "ocr" settings of its book YAML (dpi, clean, column_years).
            print(f"{p.name}: scanned, and {govconfig.rel(gov.books / (p.stem + '.yaml'))} has no \"ocr\" "
                  "settings. Skipped.")
            status = max(status, 2)
            continue
        code, rep = extract_county.run(p, gov)
        print("\n".join(rep))
        status = max(status, code)
        if (cfg.get("pages") or {}).get("descriptions"):       # the book's executive-summary pages (department descriptions)
            import extract_org_descriptions
            status = max(status, extract_org_descriptions.run(p, cfg, gov))
    for year, a, b, n, nd, net in extract_county.crossbook(gov):
        print(f"cross-book {year}: {a} vs {b}: {n} lines, {nd} differ (net {net:+,.0f}); "
              f"see {govconfig.rel(gov.processed)}/crosscheck_{year}_{a}_vs_{b}.csv")
    return status


def _resolutions(gov, pdfs):
    """Budget resolutions: the primary fund's balance at the start and end of each budget year. Run after the budget
    books, whose printed Grand Totals they are checked against."""
    import extract_county_resolutions
    return extract_county_resolutions.main([], gov=gov)


def _department_blocks(gov, pdfs):
    """A budget book of one block per department (extract_department_blocks.py), then every pair of books printing the
    same year -- its older column is checked against the book that budgeted that year."""
    import extract_department_blocks
    import extract_county
    status = 0
    for p in pdfs:
        code, rep = extract_department_blocks.run(p, gov)
        print("\n".join(rep))
        status = max(status, code)
    for year, a, b, n, nd, net in extract_county.crossbook(gov):
        print(f"cross-book {year}: {a} vs {b}: {n} lines, {nd} differ (net {net:+,.0f}); "
              f"see {govconfig.rel(gov.processed)}/crosscheck_{year}_{a}_vs_{b}.csv")
    return status


def _audited_reports(gov, pdfs):
    """Audited reports: actuals by fund (budgetary basis) and fund balances (GAAP), tied out to the budget books."""
    import extract_county_acfr
    return extract_county_acfr.main([], gov=gov)


def _summaries(gov, pdfs):
    """Revenue and Expense Summary reports: fund totals by department and by object account, checked against the
    detailed books' older year and the resolution of the budget year."""
    import extract_variance
    return extract_variance.main([], gov=gov)


def _pde2028(pdf, cfg, gov):
    """A state's uniform school budget form: one book at a time; the reader writes its own fund balance tables."""
    import extract_pde2028
    return extract_pde2028.run(pdf, gov.processed, gov=gov, cfg=cfg)


def _capital_books(gov, pdfs):
    """Capital improvement plans: one table per PDF, read as a family. Their rows never become the canonical
    budget tables (a capital plan has no account codes and no operating figure), so `parse` does not handle them."""
    import extract_capital
    return extract_capital.run(gov, pdfs)


READERS = {
    ("lineitem_columns", "word_boxes"): Reader("book", lambda pdf, cfg, gov: extract_layout.run(pdf, None, gov.processed, gov=gov)),
    ("lineitem_columns", "char_rows"): Reader("book", lambda pdf, cfg, gov: extract_budget.run(pdf, gov.processed, gov=gov, cfg=cfg)),
    ("projection_book", None): Reader("book", lambda pdf, cfg, gov: extract_projections.run(pdf, gov.processed, gov=gov, cfg=cfg)),
    ("pde2028", None): Reader("book", _pde2028),
    ("xposition_rows", None): Reader("family", _xposition_books),
    ("budget_resolution", None): Reader("family", _resolutions),
    ("variance_rows", None): Reader("family", _summaries),
    ("department_blocks", None): Reader("family", _department_blocks),
    ("audited_report", None): Reader("family", _audited_reports),
    ("capital_matrix", None): Reader("family", _capital_books),
}
# The order the "family" readers run in after the per-book readers: resolutions and audited reports are checked
# against the budget books' output, and the summary reports against the resolutions', so they come after them. A
# capital plan depends on no other family, so it runs last.
FAMILY_ORDER = ["xposition_rows", "department_blocks", "budget_resolution", "variance_rows", "audited_report", "capital_matrix"]


def reader_key(cfg):
    family = cfg.get("layout_family")
    return (family, cfg.get("reading", "word_boxes")) if family == "lineitem_columns" else (family, None)


def extract_one(pdf_path, cfg, gov):
    key = reader_key(cfg)
    if key not in READERS or READERS[key].scope != "book":
        sys.exit(f"{cfg.get('source_doc')}: no reader for layout_family {key[0]!r}"
                 + (f" with reading {key[1]!r}" if key[1] else "")
                 + f"; known: {', '.join(sorted({k[0] for k in READERS}))}")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        stats = READERS[key].run(pdf_path, cfg, gov)
    return stats, buf.getvalue()


def neighbour_checks(stem, cfgs, gov):
    year = budget_year(cfgs[stem])
    if year is None:              # a book with no proposed column (a one-figure form): no PROPOSED/ORIGINAL pair
        return []
    by_year = {budget_year(c): s for s, c in cfgs.items()}
    li = lambda s: gov.processed / f"line_items_{s}.csv"
    results = []
    for a, b, y in ((by_year.get(year - 1), stem, year - 1), (stem, by_year.get(year + 1), year)):
        if a and b and li(a).exists() and li(b).exists():
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                _, st = crosscheck.run_pair(li(a), f"proposed_{y}", li(b), f"adopted_{y}", gov.processed, gov)
            results.append((y, a, b, st))
    return results


# --------------------------------------------------------------------------

def ingest(pdf_path, gov):
    pdf_path = Path(pdf_path)
    rep = {"pdf": pdf_path.name}
    share, n_pages = text_share(pdf_path)
    source = "text" if share >= TEXT_BOOK_SHARE else "ocr"
    rep.update(pages=n_pages, text_share=share, detected=source)

    cfg_path = gov.books / f"{pdf_path.stem}.yaml"
    if cfg_path.exists():
        cfg = govconfig.book_config(gov.id, pdf_path.name)
        rep["config"] = "existing"
        if cfg.get("source", "ocr") != source and reader_key(cfg) == ("lineitem_columns", "word_boxes"):
            rep["warning"] = (f"config says source={cfg.get('source', 'ocr')!r} but the PDF "
                              f"looks {source!r} ({share:.0%} of pages have text)")
    else:
        cfg = infer_config(pdf_path, source, gov)
        if cfg is None:
            rep["skip"] = "no budget column found; not a budget book?"
            return rep
        body = yaml.safe_dump(cfg, sort_keys=False, allow_unicode=True, width=100)
        cfg_path.parent.mkdir(parents=True, exist_ok=True)
        cfg_path.write_text(f"# Inferred {date.today()} by scripts/ingest.py. REVIEW BEFORE TRUSTING.\n" + body,
                            encoding="utf-8")
        rep["config"] = "INFERRED"
    if cfg.get("status") == "draft" or cfg.get("_generated"):
        rep["config"] = "INFERRED"
        rep["config_path"] = cfg_path

    try:
        stats, log = extract_one(pdf_path, cfg, gov)
    except Exception as e:                         # header mismatch etc.
        rep["error"] = f"{type(e).__name__}: {e}"
        return rep
    rep.update(stats=stats, log=log)
    if cfg.get("kind") == "projection":   # no Fund Balance page, no neighbouring budget books
        rep["projection"] = True
        return rep
    if "fund_balance" in stats:           # the book's reader read its fund balance page itself
        rep["fund_balance"], rep["fb_log"] = stats["fund_balance"], ""
        return rep
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rep["fund_balance"] = fund_balance.run(pdf_path, gov.processed, gov=gov)
        except Exception as e:                     # never hide the main results
            rep["fund_balance"] = {"ok": False, "found": None,
                                   "error": f"{type(e).__name__}: {e}"}
    rep["fb_log"] = buf.getvalue()
    return rep


def context_facts(gov, pdfs):
    """The government's context facts (notes/context_facts.csv): confirm every figure is on the page it cites."""
    import verify_county_context
    if not verify_county_context.facts_file(gov).exists():
        return 0
    return verify_county_context.main([], gov=gov)


# After the per-book readers: the family readers and the context-facts check, in this order. The resolutions are
# checked against the budget books' output, the summary reports against the resolutions', context facts cite the
# resolutions and books, and the audited reports are tied out to the books.
AFTER_BOOKS = ["xposition_rows", "department_blocks", "budget_resolution", "context_facts", "variance_rows", "audited_report",
               "capital_matrix"]
# A family that runs whenever another one does (the resolutions are re-checked against fresh budget books).
RUNS_WITH = {"xposition_rows": ["budget_resolution"]}


def draft_hand_files(gov) -> int:
    """The last step of a run over all the government's books: the drafters (scripts/derive.py --write) append the
    rows the fresh output supports to the hand files and fill blank cells, never overwriting one, and print the to-do
    list. Returns derive.py's exit status."""
    import derive
    print("\nDrafters (scripts/derive.py --write): to-do list")
    return derive.main(["--gov", gov.id, "--write"])


def non_book_documents(gov) -> set[str]:
    """Source PDFs the government names in government.yaml that are not budget books (an org chart, the descriptions
    of its units, a budget presentation that context facts cite); --all skips them, and naming one is an error."""
    org, ctx = gov.get("org") or {}, (gov.get("context") or {}).get("presentation") or {}
    named = {n for n in (org.get("chart_pdf"), org.get("descriptions_pdf"), ctx.get("file")) if n}
    return {n for n in named if govconfig.book_config(gov.id, n) is None}  # an org chart printed in a book stays a book


def government_of(pdf: Path, default):
    """The government whose sources folder holds the PDF; `default` when none does."""
    for gid in govconfig.list_governments():
        g = govconfig.government(gid)
        try:
            pdf.resolve().relative_to(g.sources.resolve())
            return g
        except ValueError:
            continue
    return default


def report_books(reports, gov, args) -> int:
    """Print the per-book report (line items, fund balance page, neighbouring books); return the exit status."""
    cfgs = _layout_configs(gov)
    status = 0
    print()
    for r in reports:
        stem = Path(r["pdf"]).stem
        head = f"{r['pdf']}  [{r.get('detected', '?')}, {r.get('text_share', 0):.0%} of {r.get('pages', '?')} pages have text]"
        print(head)
        if "skip" in r:
            print(f"  skipped: {r['skip']}")
            if not args.all:
                status = max(status, 2)
            continue
        if "error" in r:
            print(f"  FAILED: {r['error']}")
            status = max(status, 2)
            continue
        if r.get("warning"):
            print(f"  warning: {r['warning']}")
        if r["config"] == "INFERRED":
            print(f"  config: INFERRED -> {r.get('config_path')}  REVIEW IT before trusting "
                  f"these numbers, then delete its _generated key and run again.")
            for note in cfgs.get(stem, {}).get("_review_notes", []):
                print(f"    - {note}")
            status = max(status, 2)
        s = r["stats"]
        print(f"  line items {s['line_items']}, positions {s['positions']}; checks "
              f"{s['passed']} passed, {s['acknowledged']} acknowledged source issues, "
              f"{s['failed']} UNREVIEWED failures")
        if s["failed"]:
            status = 1 if status != 2 else 2
            if not args.verbose:
                fails = [l for l in r["log"].splitlines() if l.startswith("  p")][-8:]
                print("    " + "\n    ".join(fails))
        if r.get("projection"):
            xc = s.get("crosscheck")
            print(f"  projections book (doc_type 'projection'): cross-check vs {xc['base']} Revised: "
                  + ", ".join(f"{k} {v}" for k, v in sorted(xc["counts"].items()))
                  if xc else "  projections book: no Revised column to cross-check against")
            if args.verbose:
                print(r["log"])
            continue
        fb = r.get("fund_balance", {})
        if fb.get("error"):
            print(f"  fund balance page: FAILED ({fb['error']})")
            status = max(status, 1)
        elif fb.get("found"):
            print(f"  fund balance page p{fb['page']}: {fb['rows']} amounts; chain checks "
                  f"{fb['passed']} passed, {fb['acknowledged']} acknowledged, "
                  f"{fb['failed']} UNREVIEWED")
            if fb["failed"]:
                status = 1 if status != 2 else 2
        else:
            print("  fund balance page: none found")
        if stem in cfgs:
            for y, a, b, st in neighbour_checks(stem, cfgs, gov):
                print(f"  cross-check {y}: {a} PROPOSED vs {b} ORIGINAL: "
                      f"{st['equal']}/{st['in_both']} equal ({st['rate']:.1%}); "
                      f"{st['adoption_changes']} adoption changes, "
                      f"{st['possible_ocr_errors']} possible OCR errors")
        if args.verbose:
            print(r["log"])
    return status

def main():
    """The old command line (every flag of the docstring above). budget.py owns it: its no-subcommand path
    (run_books) parses the flags and drives the helpers in this file. Exit status is unchanged: 0, 1, 2."""
    import budget
    sys.exit(budget.run_books(sys.argv[1:], prog="ingest.py"))


if __name__ == "__main__":
    main()
