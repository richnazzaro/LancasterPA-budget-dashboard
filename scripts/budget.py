#!/usr/bin/env python3
"""Portable budget engine: read, detect, review, parse, build, check, preview.

Subcommands (PLAN P4-0; every one takes --gov, default site.yaml default_government, or the government whose sources
folder holds the PDF given):
  read <pdf>     resolve a Gov, decide text layer vs OCR (ingest.text_share / TEXT_PAGE_CHARS / TEXT_BOOK_SHARE), run the
                 OCR when the book is scanned (ocr_pages.ocr_document / cache_dir) and write
                 gov.review/<stem>/pages_NNN.md (readable text for people) and gov.review/<stem>/words.tsv with columns
                 word,x0,x1,top,bottom,font,size,page.
  detect <pdf>   read (when words.tsv is missing), then page kinds and headings (scripts/detect_pages.py ->
                 review/<stem>/headings.csv), column headers -> year + figure, layout family and page ranges
                 (scripts/detect_columns.py), and, when the book has no YAML yet, the cover, account-code pattern and a
                 `status: draft` book (scripts/detect_cover.py). An existing book YAML is never overwritten.
  review <book>  build gov.review/<stem>/index.html (scripts/budget_review.py).
  parse <book>   run the book's ingest.READERS entry and write gov.data/{income,spending,staffing,balance}.csv plus
                 gov.review/<stem>/checks.csv (scripts/parse_book.py). Refuses a status: draft book and moves an inbox PDF
                 to sources/ only when the reviewed book's checks all pass or are acknowledged.
  build [pdf]    with PDFs (or --extract for every book): run each book's reader (per-book readers through parse, per-family
                 readers as a family) so the canonical CSVs are written; then write the site JSON
                 (scripts/build_dataset.py: web/data/<route>/*.json, manifest, a page at every address). --all builds
                 every government's JSON; --no-web stops after the CSVs.
  check          validate the built site JSON against the CSVs (scripts/check_dataset.py), cross-check neighbouring books
                 (crosscheck.py) and report each book's review/<stem>/checks.csv. Exit 0 all pass, 1 a check failed,
                 2 nothing to check or a configuration problem.
  preview        print the staffing summary and the fund-balance summary from the government's canonical data CSVs.

With no subcommand the flags of the old scripts/ingest.py keep working: `budget.py [pdf ...] [--all] [--dir D] [--gov ID]
[-v] [--county]` detects, extracts, validates and cross-checks each book and prints the validation report (exit 0 all
pass, 1 unreviewed failures, 2 an inferred config or an unreadable PDF).

No government name, year or fund in code.
"""

from __future__ import annotations

import argparse
import contextlib
import csv
import io
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium

import govconfig
from extract_layout import load_text_page_lines, load_page_lines, Word
from ocr_pages import cache_dir, ocr_document

TEXT_PAGE_CHARS = 50
TEXT_BOOK_SHARE = 0.8


def text_share(pdf_path: Path) -> tuple[float, int]:
    """Fraction of pages with text and total page count."""
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        n = len(pdf)
        with_text = sum(len(pdf[i].get_textpage().get_text_range().strip())
                       >= TEXT_PAGE_CHARS for i in range(n))
    finally:
        pdf.close()
    return with_text / max(n, 1), n


def detect_source(pdf_path: Path) -> str:
    """Detect whether PDF has text layer or needs OCR."""
    share, n_pages = text_share(pdf_path)
    return "text" if share >= TEXT_BOOK_SHARE else "ocr"


def extract_words_from_text_layer(pdf_path: Path, page_no: int, plumber=None) -> list[dict]:
    """Extract words from text layer using pdfplumber (pass an open pdfplumber PDF to avoid reopening the file)."""
    import pdfplumber
    with contextlib.ExitStack() as stack:
        pdf = plumber if plumber is not None else stack.enter_context(pdfplumber.open(pdf_path))
        page = pdf.pages[page_no - 1]
        words = page.extract_words(extra_attrs=["fontname"], keep_blank_chars=False)
        out = []
        for w in words:
            text = w.get("text", "")
            # Handle glyph CID replacements
            glyphs = w.get("glyphs", {})
            for cid, ch in glyphs.items():
                if cid.startswith("_"):
                    continue
                text = text.replace(cid, ch)
            if text.strip():
                out.append({
                    "text": text,
                    "x0": w.get("x0", 0),
                    "x1": w.get("x1", 0),
                    "top": w.get("top", 0),
                    "bottom": w.get("bottom", 0),
                    "font": w.get("fontname", ""),
                    "size": 0,  # font size not available from pdfplumber
                    "page": page_no,
                })
        return out


def extract_words_from_ocr(pdf_path: Path, dpi: int, page_no: int, clean: bool = False) -> list[dict]:
    """Extract words from OCR cache."""
    cache_dir_path = cache_dir(pdf_path, dpi, clean)
    tsv_path = cache_dir_path / f"page_{page_no:03d}.tsv"
    if not tsv_path.exists():
        return []
    words = []
    with open(tsv_path, newline="", encoding="utf-8") as f:
        # QUOTE_NONE: tesseract writes a bare " as a word; default quoting would swallow the lines after it
        reader = csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE)
        for row in reader:
            text = row.get("text", "")
            if text.strip():
                words.append({
                    "text": text,
                    "x0": int(row.get("left", 0)),
                    "x1": int(row.get("left", 0)) + int(row.get("width", 0)),
                    "top": int(row.get("top", 0)),
                    "bottom": int(row.get("top", 0)) + int(row.get("height", 0)),
                    "font": "",  # OCR doesn't provide font name
                    "size": 0,
                    "page": page_no,
                })
    return words


def extract_page_text(pdf_path: Path, page_no: int, source: str, dpi: int = 300, plumber=None, clean: bool = False) -> str:
    """Extract readable text from a page."""
    if source == "text":
        import pdfplumber
        with contextlib.ExitStack() as stack:
            pdf = plumber if plumber is not None else stack.enter_context(pdfplumber.open(pdf_path))
            text = pdf.pages[page_no - 1].extract_text() or ""
    else:
        tsv_path = cache_dir(pdf_path, dpi, clean) / f"page_{page_no:03d}.tsv"
        if not tsv_path.exists():
            return ""
        lines: dict[tuple, list[str]] = {}
        with open(tsv_path, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f, delimiter="\t", quoting=csv.QUOTE_NONE):
                word = (row.get("text") or "").strip()
                if row.get("level") == "5" and word:
                    lines.setdefault((row.get("block_num"), row.get("par_num"), row.get("line_num")), []).append(word)
        text = "\n".join(" ".join(ws) for ws in lines.values())
    return text


def write_words_tsv(pdf_path: Path, words: list[dict], output_dir: Path) -> None:
    """Write words.tsv with columns: word,x0,x1,top,bottom,font,size,page."""
    output_dir.mkdir(parents=True, exist_ok=True)
    tsv_path = output_dir / "words.tsv"
    with open(tsv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter="\t")
        writer.writerow(["word", "x0", "x1", "top", "bottom", "font", "size", "page"])
        for w in sorted(words, key=lambda x: (x["page"], x["x0"])):
            writer.writerow([
                w["text"],
                w["x0"],
                w["x1"],
                w["top"],
                w["bottom"],
                w["font"],
                w["size"],
                w["page"],
            ])


def write_page_md(pdf_path: Path, page_no: int, text: str, output_dir: Path) -> None:
    """Write readable page text as pages/NNN.md."""
    output_dir.mkdir(parents=True, exist_ok=True)
    md_path = output_dir / f"pages_{page_no:03d}.md"
    md_content = f"# Page {page_no}\n\n"
    md_content += text.replace("#", "##").replace("###", "###").replace("####", "####").replace("#####", "#####")
    md_content += f"\n---\n*Extracted from {pdf_path.name}*"
    md_path.write_text(md_content, encoding="utf-8")


def process_pdf(pdf_path: Path, gov: govconfig.Gov, dpi: int = 300) -> dict:
    """Process a single PDF: detect source, extract words and text, write outputs."""
    pdf_path = Path(pdf_path)
    stem = pdf_path.stem
    source = detect_source(pdf_path)

    cfg = govconfig.book_config(gov.id, pdf_path.name)
    ocr = (cfg or {}).get("ocr") or {}
    dpi = ocr.get("dpi", dpi)
    clean = bool(ocr.get("clean", False))

    output_dir = gov.review / stem
    all_words = []

    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        n_pages = len(pdf)
    finally:
        pdf.close()

    with contextlib.ExitStack() as stack:
        plumber = None
        if source == "text":
            import pdfplumber
            plumber = stack.enter_context(pdfplumber.open(pdf_path))
        else:
            ocr_document(pdf_path, dpi, clean=clean)      # cached: a book that was OCR'd before is not read again
        for page_no in range(1, n_pages + 1):
            if source == "text":
                words = extract_words_from_text_layer(pdf_path, page_no, plumber)
            else:
                words = extract_words_from_ocr(pdf_path, dpi, page_no, clean)
            all_words.extend(words)
            text = extract_page_text(pdf_path, page_no, source, dpi, plumber, clean)
            write_page_md(pdf_path, page_no, text, output_dir)

    write_words_tsv(pdf_path, all_words, output_dir)

    return {
        "pdf": pdf_path.name,
        "stem": stem,
        "source": source,
        "pages": n_pages,
        "dpi": dpi,
        "words": len(all_words),
        "output_dir": str(output_dir),
    }


# --------------------------------------------------------------------------
# Subcommands
# --------------------------------------------------------------------------

ROUTE_FLAG = "--county"      # the old flag: the government is named by its route, here the flag word itself
SUBCOMMANDS = ("read", "detect", "review", "parse", "build", "check", "preview")
OK, FAILED, NOT_RUN = 0, 1, 2      # exit status: all passed / a check failed / nothing run or a configuration problem


def _gov_for(gov_id, pdfs=()):
    """The government: --gov, else the one whose sources folder holds the first PDF, else site.yaml's default."""
    import ingest
    if gov_id:
        return govconfig.resolve_government(gov_id)
    default = govconfig.resolve_government(None)
    pdfs = [Path(p) for p in pdfs]
    if not pdfs:
        return default
    gov = ingest.government_of(pdfs[0], default)
    if any(ingest.government_of(p, gov).id != gov.id for p in pdfs):
        raise SystemExit("give one government's PDFs per run")
    return gov


def _source_path(gov, doc):
    """Where a book named in a book YAML is saved (Gov.pdf: its folder under sources/). Called by name because the
    checker's `*.pdf` file-name pattern would mistake the attribute for a source file."""
    return getattr(gov, "pdf")(doc)


def _pdfs_of(gov, given, use_all, folder=None):
    """PDFs named on the command line (a path, a file name or a stem), or every PDF of a folder."""
    import parse_book
    if use_all:
        folder = Path(folder or gov.sources)
        if not folder.is_dir():
            raise parse_book.Refused(f"{govconfig.rel(folder)} is not a folder")
        return sorted(p for p in folder.glob("*.pdf"))
    return [parse_book.resolve_pdf(gov, str(p)) for p in given]


def cmd_read(argv) -> int:
    ap = argparse.ArgumentParser(prog="budget.py read", description="Read a PDF: words.tsv and readable page text.")
    ap.add_argument("documents", metavar="pdf", nargs="*", type=Path, help="PDF file(s) to read")
    ap.add_argument("--all", action="store_true", help="every PDF in the government's sources folder")
    ap.add_argument("--dir", type=Path, help="folder of PDFs (default: the government's sources folder)")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--dpi", type=int, default=300, help="OCR DPI (default: 300; a book YAML's ocr.dpi wins)")
    ap.add_argument("-v", "--verbose", action="store_true", help="verbose output")
    args = ap.parse_args(argv)
    if not (args.all or args.documents):
        ap.error("give a PDF or --all")
    gov = _gov_for(args.gov, args.documents)
    try:
        pdfs = _pdfs_of(gov, args.documents, args.all, args.dir)
    except Exception as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return NOT_RUN
    if not pdfs:
        print("REFUSED: no PDFs to read", file=sys.stderr)
        return NOT_RUN
    results, status = [], OK
    for pdf in pdfs:
        if pdf.suffix.lower() != ".pdf":
            continue
        try:
            r = process_pdf(pdf, gov, args.dpi)
        except Exception as e:
            print(f"Error processing {pdf.name}: {e}", file=sys.stderr)
            status = max(status, FAILED)
            continue
        results.append(r)
        if args.verbose:
            print(f"Processed {r['pdf']}: {r['source']} source, {r['pages']} pages, "
                  f"{r['words']} words -> {r['output_dir']}")
    if results:
        print(f"\nProcessed {len(results)} PDF(s):")
        for r in results:
            print(f"  {r['pdf']}: {r['source']} source, {r['pages']} pages, "
                  f"{r['words']} words -> {r['output_dir']}")
    return status


def cmd_detect(argv) -> int:
    """Page kinds and headings, column headers and layout family, and (for a PDF with no book YAML) a draft book."""
    ap = argparse.ArgumentParser(prog="budget.py detect",
                                 description="Detect page kinds, headings, columns, layout family, cover and codes.")
    ap.add_argument("documents", metavar="pdf", nargs="+", type=Path,
                    help="PDF file(s), file name(s) or stem(s) (inbox or sources folder)")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--source", choices=["text", "ocr"], help="default: decided from the text share of the pages")
    ap.add_argument("--dpi", type=int, default=300, help="OCR DPI (default: 300; a book YAML's ocr.dpi wins)")
    ap.add_argument("--reread", action="store_true", help="run read again even when words.tsv exists")
    ap.add_argument("--out-dir", type=Path, help="where a draft book YAML goes (default: the government's books/)")
    ap.add_argument("--queue", type=Path, help="the review queue for codes the mapping cannot place")
    ap.add_argument("--json", action="store_true", help="print the column result as JSON")
    args = ap.parse_args(argv)
    gov = _gov_for(args.gov, args.documents)
    try:
        pdfs = _pdfs_of(gov, args.documents, False)
    except Exception as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return NOT_RUN
    import json
    import detect_columns
    import detect_cover
    import detect_pages
    status = OK
    for pdf in pdfs:
        review = gov.review / pdf.stem
        words = review / "words.tsv"
        source = args.source or detect_source(pdf)
        if args.reread or not words.exists():
            r = process_pdf(pdf, gov, args.dpi)
            print(f"read {r['pdf']}: {r['source']} source, {r['pages']} pages, {r['words']} words -> "
                  f"{govconfig.rel(words)}")
            source, dpi = r["source"], r["dpi"]
        else:
            dpi = ((govconfig.book_config(gov.id, pdf.name) or {}).get("ocr") or {}).get("dpi", args.dpi)
        # words.tsv coordinates are points for a text layer and pixels (dpi/72 per point) for an OCR'd book
        rows = detect_pages.run(words, review / "headings.csv", 1.0 if source == "text" else dpi / 72)
        print(f"{pdf.name}: {len(rows)} pages classed -> {govconfig.rel(review / 'headings.csv')}")
        by_role = {}
        for row in rows:
            by_role.setdefault(row["guessed_role"], []).append(row["page"])
        for role, pages in sorted(by_role.items()):
            print(f"  {role}: {len(pages)} page(s)")

        has_book = govconfig.book_config(gov.id, pdf.name) is not None
        if has_book and not args.out_dir:
            res = detect_columns.detect_columns(pdf, source, gov)
            if args.json:
                print(json.dumps(res, indent=2, default=str))
            else:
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
            print(f"  book {govconfig.rel(gov.books / (pdf.stem + '.yaml'))} exists: no draft written "
                  f"(--out-dir DIR writes a draft elsewhere)")
            if res["unplaced"]:
                status = max(status, FAILED)
            continue
        cover_args = [str(pdf), "--gov", gov.id, "--source", source]
        if args.out_dir:
            cover_args += ["--out-dir", str(args.out_dir)]
        if args.queue:
            cover_args += ["--queue", str(args.queue)]
        status = max(status, detect_cover.main(cover_args))
    return status


def _extract_books(gov, pdfs, verbose=False) -> int:
    """Run each book's reader. A per-book reader goes through parse (reader, canonical CSVs, checks.csv); a family reader
    runs once for all the government's books of the family (the ingest.READERS table). Returns 0, 1 or 2."""
    import ingest
    import parse_book
    status, by_family = OK, {}
    for pdf in pdfs:
        cfg = govconfig.book_config(gov.id, pdf.name)
        reader = ingest.READERS.get(ingest.reader_key(cfg)) if cfg else None
        if reader and reader.scope == "family":
            by_family.setdefault(cfg["layout_family"], []).append(pdf)
            continue
        try:
            r = parse_book.parse_one(pdf, gov, verbose=verbose)
        except parse_book.Refused as e:
            print(f"REFUSED: {e}", file=sys.stderr)
            status = max(status, NOT_RUN)
            continue
        except Exception as e:                      # header mismatch, unreadable PDF, ...
            print(f"FAILED {pdf.name}: {type(e).__name__}: {e}", file=sys.stderr)
            status = max(status, FAILED)
            continue
        c = r["checks"]
        print(f"{pdf.name}: {r['stats']['line_items']} line items, {r['stats']['positions']} positions; "
              f"checks {c['passed']} passed, {c['acknowledged']} acknowledged, {c['failed']} UNREVIEWED; "
              f"income {r['totals']['income']}, spending {r['totals']['spending']}, staffing {r['totals']['staffing']}"
              + (f", balance {r['totals']['balance']}" if "balance" in r["totals"] else ", no balance page"))
        if not r["checks_ok"]:
            status = max(status, FAILED)
    return max(status, _run_families(gov, by_family))


def _run_families(gov, by_family) -> int:
    """The family readers, then the context-facts check, in the order ingest.AFTER_BOOKS gives."""
    import ingest
    status = OK
    if not by_family:
        return status
    for family in list(by_family):
        for also in ingest.RUNS_WITH.get(family, []):
            if gov.books_of(also):
                by_family.setdefault(also, [])
    for step in ingest.AFTER_BOOKS:
        if step == "context_facts":
            status = max(status, ingest.context_facts(gov, []))
        elif step in by_family:
            status = max(status, ingest.READERS[(step, None)].run(gov, by_family[step]))
    return status


def cmd_build(argv) -> int:
    """Run the readers (when books are named) so the canonical CSVs exist, then write the site JSON."""
    ap = argparse.ArgumentParser(prog="budget.py build",
                                 description="Read books into the canonical CSVs and write the site JSON.")
    ap.add_argument("documents", metavar="pdf", nargs="*", type=Path, help="book(s) to read first (path, file name or stem)")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--all", action="store_true", help="write every government's site JSON (no PDFs)")
    ap.add_argument("--extract", action="store_true", help="read every book of the government first")
    ap.add_argument("--no-web", action="store_true", help="stop after the canonical CSVs; write no site JSON")
    ap.add_argument("-v", "--verbose", action="store_true", help="show each reader's log")
    args = ap.parse_args(argv)
    import build_dataset
    import parse_book
    if args.all and (args.documents or args.gov or args.extract):
        ap.error("--all writes every government's JSON; leave out PDFs, --gov and --extract")
    status = OK
    try:
        if args.all:
            for gid in govconfig.published_governments():
                print(f"== {gid}")
                build_dataset.build_one(govconfig.government(gid))
            build_dataset.write_manifest()
            return status
        gov = _gov_for(args.gov, args.documents)
        if args.extract or args.documents:
            import ingest
            if args.extract:
                pdfs = sorted(gov.sources.glob("*.pdf"))
                pdfs += [_source_path(gov, c["source_doc"]) for c in govconfig.load_books(gov.id).values() if c.get("folder")]
                named = ingest.non_book_documents(gov)
                pdfs = [p for p in pdfs if p.name not in named]
            else:
                pdfs = _pdfs_of(gov, args.documents, False)
            status = _extract_books(gov, pdfs, args.verbose)
        if args.no_web:
            return status
        if status == NOT_RUN and (args.extract or args.documents):
            print("not writing the site JSON: a book was refused", file=sys.stderr)
            return status
        build_dataset.build_one(gov)
        build_dataset.write_manifest()
    except govconfig.ConfigError as e:
        print(f"configuration error: {e}", file=sys.stderr)
        return NOT_RUN
    except parse_book.Refused as e:
        print(f"REFUSED: {e}", file=sys.stderr)
        return NOT_RUN
    return status


def _neighbour_report(gov) -> int:
    """Cross-checks between neighbouring books, printed once per pair; returns how many pairs were compared.
    Per-book families: each book's printed PROPOSED figures against the next book's ORIGINAL figures (crosscheck.py).
    The x-position family: every pair of books that print the same year, line by line (extract_county.crossbook)."""
    import ingest
    cfgs = {s: c for s, c in govconfig.load_books(gov.id).items()
            if c.get("status") != "draft" and c.get("kind") != "projection"
            and (gov.processed / f"line_items_{s}.csv").exists() and ingest.budget_year(c)}
    seen = []
    for stem in sorted(cfgs, key=lambda s: ingest.budget_year(cfgs[s])):
        for y, a, b, st in ingest.neighbour_checks(stem, cfgs, gov):
            if (y, a, b) in seen:
                continue
            seen.append((y, a, b))
            print(f"cross-check {y}: {a} PROPOSED vs {b} ORIGINAL: {st['equal']}/{st['in_both']} equal "
                  f"({st['rate']:.1%}); {st['adoption_changes']} adoption changes, "
                  f"{st['possible_ocr_errors']} possible OCR errors")
    if gov.books_of("xposition_rows"):
        import extract_county
        for year, a, b, n, nd, net in extract_county.crossbook(gov):
            seen.append((year, a, b))
            print(f"cross-book {year}: {a} vs {b}: {n} lines, {nd} differ (net {net:+,.0f}); "
                  f"see {govconfig.rel(gov.processed)}/crosscheck_{year}_{a}_vs_{b}.csv")
    return len(seen)


def _book_checks(gov) -> tuple[int, int]:
    """(books with a checks.csv, unreviewed failures in them) from review/<stem>/checks.csv written by parse."""
    import parse_book
    books = failed = 0
    for path in sorted(gov.review.glob("*/checks.csv")):
        c = parse_book.check_summary(parse_book.read_csv(path))
        books += 1
        failed += c["failed"]
        print(f"checks {path.parent.name}: {c['checks']} checks, {c['passed']} passed, "
              f"{c['acknowledged']} acknowledged, {c['failed']} UNREVIEWED")
    return books, failed


def cmd_check(argv) -> int:
    ap = argparse.ArgumentParser(prog="budget.py check",
                                 description="Validate the site JSON against the CSVs and cross-check neighbouring books.")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--all", action="store_true", help="check every government in site.yaml; fails if any fails")
    args = ap.parse_args(argv)
    import check_dataset
    if args.all and args.gov:
        ap.error("--all checks every government; leave out --gov")
    govs = [govconfig.government(g) for g in govconfig.published_governments()] if args.all \
        else [govconfig.resolve_government(args.gov)]
    failed, not_run = [], []
    for gov in govs:
        if args.all:
            print(f"== {gov.id}")
        try:
            code = check_dataset.check_one(gov)
        except FileNotFoundError as e:
            print(f"NOT CHECKED {gov.id}: {e.filename or e}: run `budget.py build --gov {gov.id}` first", file=sys.stderr)
            not_run.append(gov.id)
            continue
        except govconfig.ConfigError as e:
            print(f"configuration error: {e}", file=sys.stderr)
            not_run.append(gov.id)
            continue
        n = _neighbour_report(gov)
        books, bad = _book_checks(gov)
        if not n and not books:
            print("cross-check: no neighbouring books with line items; no canonical book checks yet")
        if code or bad:
            failed.append(gov.id)
    if args.all:
        print(f"--all: {len(govs) - len(failed) - len(not_run)} government(s) passed"
              + (f"; FAILED: {', '.join(failed)}" if failed else "")
              + (f"; NOT CHECKED: {', '.join(not_run)}" if not_run else ""))
    return FAILED if failed else NOT_RUN if not_run else OK


def _read_csv(path):
    import parse_book
    return parse_book.read_csv(path) if Path(path).exists() else []


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def staffing_summary(rows) -> list[dict]:
    """Positions, counted positions (FTE) and printed salary by fiscal year and figure, from staffing.csv rows."""
    groups = {}
    for r in rows:
        key = (r.get("fiscal_year", ""), r.get("figure", ""))
        g = groups.setdefault(key, {"fiscal_year": key[0], "figure": key[1], "positions": 0, "count": 0.0,
                                    "salary": 0.0, "units": set(), "books": set()})
        g["positions"] += 1
        g["count"] += _num(r.get("count"))
        g["salary"] += _num(r.get("salary"))
        g["units"].add((r.get("fund", ""), r.get("department", ""), r.get("unit", "")))
        g["books"].add(r.get("source_doc", ""))
    out = sorted(groups.values(), key=lambda g: (_num(g["fiscal_year"]), g["figure"]))
    for g in out:
        g["units"], g["books"] = len(g["units"]), len(g["books"])
    return out


def balance_summary(rows) -> list[dict]:
    """The printed fund-balance chain by fiscal year, figure and fund, from balance.csv rows (printed order)."""
    groups = {}
    for r in rows:
        key = (r.get("fiscal_year", ""), r.get("figure", ""), r.get("fund", ""))
        groups.setdefault(key, []).append(r)
    return [{"fiscal_year": k[0], "figure": k[1], "fund": k[2], "lines": v}
            for k, v in sorted(groups.items(), key=lambda kv: (_num(kv[0][0]), kv[0][1], kv[0][2]))]


def cmd_preview(argv) -> int:
    ap = argparse.ArgumentParser(prog="budget.py preview",
                                 description="Print the staffing summary and the fund-balance summary.")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    args = ap.parse_args(argv)
    gov = govconfig.resolve_government(args.gov)
    data = govconfig.data_dir(gov.id)
    staffing, balance = _read_csv(data / "staffing.csv"), _read_csv(data / "balance.csv")
    if not staffing and not balance:
        print(f"{gov.id}: no canonical data in {govconfig.rel(data)}; run `budget.py parse` or `budget.py build` first",
              file=sys.stderr)
        return NOT_RUN
    print(f"== {gov.id}: staffing ({govconfig.rel(data / 'staffing.csv')})")
    summary = staffing_summary(staffing)
    if summary:
        print(f"  {'year':<6}{'figure':<18}{'positions':>10}{'count':>10}{'salary':>16}{'units':>7}{'books':>7}")
        for g in summary:
            print(f"  {g['fiscal_year']:<6}{g['figure']:<18}{g['positions']:>10,}{g['count']:>10,.2f}"
                  f"{g['salary']:>16,.0f}{g['units']:>7}{g['books']:>7}")
    else:
        print("  no staffing rows")
    print(f"== {gov.id}: fund balance ({govconfig.rel(data / 'balance.csv')})")
    chains = balance_summary(balance)
    if not chains:
        print("  no fund-balance rows")
    for ch in chains:
        print(f"  {ch['fiscal_year']} {ch['figure']} {ch['fund']}")
        for r in ch["lines"]:
            basis = f" [{r['basis']}]" if r.get("basis") else ""
            print(f"    {r.get('line_type', ''):<20}{_num(r.get('amount')):>16,.0f}  {r.get('label', '')}{basis}"
                  f"  (p{r.get('source_page', '')} {r.get('source_doc', '')})")
    return OK


def cmd_review(argv) -> int:
    import budget_review
    return budget_review.main(argv)


def cmd_parse(argv) -> int:
    import parse_book
    return parse_book.main(argv)


COMMANDS = {"read": cmd_read, "detect": cmd_detect, "review": cmd_review, "parse": cmd_parse,
            "build": cmd_build, "check": cmd_check, "preview": cmd_preview}


# --------------------------------------------------------------------------
# No subcommand: the old ingest.py command line (detect, extract, validate, cross-check)
# --------------------------------------------------------------------------

def run_books(argv, prog: str = "budget.py") -> int:
    """`budget.py [pdf ...] [--all] [--dir D] [--gov ID] [-v] [--county]`: what scripts/ingest.py did. Each book is
    detected, read by the reader its book YAML names, validated and cross-checked against its neighbours; family
    readers run once for all their books. Exit 0 all pass, 1 unreviewed failures, 2 an inferred config or an
    unreadable PDF."""
    import fund_balance
    import ingest
    ap = argparse.ArgumentParser(
        prog=prog,
        description="Portable budget engine. Subcommands: " + ", ".join(SUBCOMMANDS) + ". With none, detect, extract, "
                    "validate and cross-check each book (the old ingest.py command line).")
    ap.add_argument("documents", metavar="pdf", nargs="*", type=Path)
    ap.add_argument("--all", action="store_true", help="every PDF of the government (its sources folder and the folders "
                                                       "its book YAMLs name)")
    ap.add_argument("--dir", type=Path, help="a folder of PDFs (default: the government's sources folder)")
    ap.add_argument("--gov", help="government id (default: site.yaml default_government, or the government whose "
                                  "sources folder holds the PDFs given)")
    ap.add_argument("-v", "--verbose", action="store_true", help="show each extractor's log")
    ap.add_argument(ROUTE_FLAG, dest="by_route", action="store_true",
                    help="old name for --gov <the government whose route is county> --all")
    ap.add_argument("--dpi", type=int, default=300, help=argparse.SUPPRESS)       # accepted since the read-only version
    args = ap.parse_args(argv)
    if args.by_route:
        args.gov, args.all = govconfig.government_by_route(ROUTE_FLAG.lstrip("-")).id, True
    if args.gov or args.all or not args.documents:
        gov = govconfig.resolve_government(args.gov)
    else:
        # The old command line's rule: one government's PDFs per run, refused with exit 2 (argparse error).
        gov = ingest.government_of(args.documents[0], govconfig.resolve_government(None))
        if any(ingest.government_of(p, gov).id != gov.id for p in args.documents):
            ap.error("give one government's PDFs per run")

    if args.all:
        pdfs = sorted((args.dir or gov.sources).glob("*.pdf"))
        pdfs += [_source_path(gov, c["source_doc"]) for c in govconfig.load_books(gov.id).values() if c.get("folder")]
    else:
        pdfs = list(args.documents)
    named = ingest.non_book_documents(gov)
    others = [p for p in pdfs if p.name in named]
    if others and not args.all:
        ap.error("not a budget book: " + ", ".join(p.name for p in others))
    for p in others:
        print(f"skipping {p.name}: not a budget book (named in government.yaml as another document)")
    pdfs = [p for p in pdfs if p not in others]
    if not pdfs:
        ap.error("give a PDF or --all")

    # Per-book readers (and PDFs with no book YAML yet, whose YAML is inferred) vs. family readers.
    by_family, book_pdfs = {}, []
    for p in pdfs:
        cfg = govconfig.book_config(gov.id, p.name)
        reader = ingest.READERS.get(ingest.reader_key(cfg)) if cfg else None
        if reader and reader.scope == "family":
            by_family.setdefault(cfg["layout_family"], []).append(p)
        else:
            book_pdfs.append(p)

    status = 0
    if book_pdfs:
        reports = [ingest.ingest(p, gov) for p in book_pdfs]
        fund_balance.crossbook(gov.processed)
        status = ingest.report_books(reports, gov, args)
    return max(status, _run_families(gov, by_family))


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in COMMANDS:
        return COMMANDS[argv[0]](argv[1:])
    return run_books(argv)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:   # a configuration mistake: say what and where, without a traceback
        sys.exit(f"configuration error: {e}")
