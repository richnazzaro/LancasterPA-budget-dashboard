#!/usr/bin/env python3
"""Extract the "what does this unit do" text from the city's org descriptions PDF.

Input:  Budget PDFs - City/Org Descriptions 2027.pdf (text layer; pages 1-17 are prose,
        pages 18-23 repeat the org chart as one word per line and are skipped).
Output: content/org_descriptions.csv with one row per printed heading:
        id, level, parent, heading, source_page, text

Wording is kept exactly as printed (typos included). Cleanup is limited to:
  * wrapped lines are joined into paragraphs (a blank-line-sized gap starts a new one);
  * a line ending in "-" is joined without a space, keeping the hyphen (every line-end
    hyphen in this book is a real compound such as "data-driven" or "non-emergency");
  * a paragraph that runs over a page break is joined when the page ends mid-sentence;
  * the two-column bullet lists on page 13 are read column by column;
  * the footnote marker on page 13 becomes a superscript and the footnote its own paragraph.

Text markup in the `text` column (rendered by web/app.js):
  blank line  = paragraph break
  "• " prefix = bullet item
  "### " prefix = a bold in-text subheading as printed (e.g. "Uniformed Platoons")

Headings: 13.5pt bold lines are level 1 (department, bureau, division of Public Works);
10.7pt bold lines in capitals are level 2 (e.g. the Police and Fire divisions) and record
their level-1 parent.

Needs pdfplumber (requirements.txt). Run by hand when the city publishes a new edition:
    python scripts/extract_org_descriptions.py

Second page shape, "summary pages" (a budget book that opens each department with an executive-summary page: a
title block, a metadata block whose first line names the department, then sections under centred headings). Which pages hold one is the book YAML's `pages.descriptions` (a list of pages; a [first, last] pair is
one summary that runs over several pages). `run(pdf, cfg, gov)` reads them and writes
<processed_dir>/org_descriptions_<book stem>.csv, one row per department heading:
    source_doc, page, end_page, heading, text
where `heading` is the department line as printed (wrapped lines joined; a line that ends in ")" closes one
department of a list, so a page for several departments gives several rows with the same text) and `text` is the
first section under the metadata block (its mission statement, or its summary when the page prints no mission).
Nothing in this shape names a label: title lines are the lines most summaries repeat, a section heading is a
line centred on the page, and a metadata label is a word ending in ":". scripts/derive_org_descriptions.py drafts the hand file from
the CSV. `ingest.py` runs it with the book's other readers (budget.py --gov <id> --all).
"""
from __future__ import annotations

import argparse
import csv
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parent.parent
def default_pdf(gov) -> Path:
    """The government's descriptions PDF (government.yaml org.descriptions_pdf)."""
    return gov.sources / gov["org"]["descriptions_pdf"]


def default_out(gov) -> Path:
    """The descriptions table the build reads (government.yaml org.descriptions)."""
    return gov.path(gov["org"]["descriptions"])

BODY, HEAD, FOOT = 10.7, 13.5, 7.7
# Two-column bullet lists: page -> [(top, bottom, x split)]. Read left column, then right.
# A list that starts in the left column and overflows into the right one is read in flow order:
# the left column up to its second "...consisting of:" heading, then the right column up to its
# first heading, then the rest of each column.
COLUMN_REGIONS = {13: [(240, 405, 320), (535, 705, 320)]}


def is_bold(ch) -> bool:
    return "AAAAAB" in ch["fontname"]


def size_of(chars) -> float:
    sizes = [round(c["size"], 1) for c in chars if c["text"].strip()]
    return max(set(sizes), key=sizes.count) if sizes else BODY


def line_text(chars) -> str:
    """Text of one line, with a small raised digit turned into a superscript marker."""
    out, prev = [], None
    for c in sorted(chars, key=lambda c: c["x0"]):
        t = c["text"]
        if t.isdigit() and c["size"] < 7:
            t = "¹²³⁴⁵⁶⁷⁸⁹"[int(t) - 1] if t != "0" else "⁰"
        if prev is not None and t not in "¹²³⁴⁵⁶⁷⁸⁹⁰" and c["x0"] - prev["x1"] > min(c["size"], prev["size"]) * 0.2 and not out[-1].endswith(" ") and t != " ":
            out.append(" ")
        out.append(t)
        prev = c
    return re.sub(r"\s+", " ", "".join(out)).strip()


def page_lines(page, pno: int) -> list[dict]:
    """Lines in reading order: {top, x0, size, bold, text}."""
    chars = [c for c in page.chars if c["text"] != ""]
    regions = COLUMN_REGIONS.get(pno, [])

    def group(cs):
        rows = []
        # normal-size characters first, so raised superscripts join an existing line
        for c in sorted(cs, key=lambda c: (c["size"] < 7, round(c["top"]), c["x0"])):
            # superscripts sit a little higher than their line: attach them to the nearest line
            for r in rows:
                if abs(r["bottom"] - c["bottom"]) < 3.5 or (c["size"] < 7 and -2 < c["top"] - r["top"] < 6):
                    r["chars"].append(c)
                    break
            else:
                rows.append({"top": c["top"], "bottom": c["bottom"], "chars": [c]})
        out = []
        for r in sorted(rows, key=lambda r: r["top"]):
            vis = [c for c in r["chars"] if c["text"].strip()]
            if not vis:
                continue
            out.append({"top": min(c["top"] for c in vis), "x0": min(c["x0"] for c in vis),
                        "size": size_of(vis), "bold": all(is_bold(c) for c in vis), "text": line_text(r["chars"])})
        return out

    in_region = lambda c, r: r[0] <= c["top"] <= r[1]
    plain = [c for c in chars if not any(in_region(c, r) for r in regions)]
    blocks = [(l["top"], [l]) for l in group(plain)]
    for r in regions:
        cs = [c for c in chars if in_region(c, r)]
        left = group([c for c in cs if c["x0"] < r[2]])
        right = group([c for c in cs if c["x0"] >= r[2]])
        for l in left + right:
            l["column"] = True
        heads = lambda ls: [i for i, l in enumerate(ls) if l["text"].endswith(":")]
        lh, rh = heads(left), heads(right)
        if len(lh) >= 2 and rh:
            ordered = left[:lh[1]] + right[:rh[0]] + left[lh[1]:] + right[rh[0]:]
        else:
            ordered = left + right
        blocks.append((r[0], ordered))
    return [l for _, ls in sorted(blocks, key=lambda b: b[0]) for l in ls]


def is_prose_page(page) -> bool:
    lines = page.extract_text_lines()
    return bool(lines) and sum(len(l["text"].split()) for l in lines) / len(lines) >= 3


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("&", " and ")).strip("-")


def join(a: str, b: str) -> str:
    if not a:
        return b
    return a + b if a.endswith("-") else a + " " + b


def extract(pdf_path: Path) -> list[dict]:
    entries: list[dict] = []
    cur = None
    para: list[str] = []   # paragraphs of the current entry
    buf = ""               # paragraph being built
    last = None            # previous line (for gap detection)
    parent_l1 = None

    def flush():
        nonlocal buf
        if buf.strip() and cur is not None:
            para.append(buf.strip())
        buf = ""

    def close():
        flush()
        if cur is not None:
            cur["text"] = "\n\n".join(para)

    with pdfplumber.open(pdf_path) as pdf:
        for pno, page in enumerate(pdf.pages, start=1):
            if not is_prose_page(page):
                continue
            for ln in page_lines(page, pno):
                t, size = ln["text"], ln["size"]
                heading_l1 = ln["bold"] and size >= HEAD - 0.5
                heading_l2 = ln["bold"] and abs(size - BODY) < 0.5 and t.upper() == t and len(t) > 3
                if heading_l1 or heading_l2:
                    close()
                    para = []
                    level = 1 if heading_l1 else 2
                    hid = f"p{pno}-{slug(t)}"
                    cur = {"id": hid, "level": level, "parent": "" if level == 1 else (parent_l1 or ""),
                           "heading": t, "source_page": pno, "text": ""}
                    if level == 1:
                        parent_l1 = hid
                    entries.append(cur)
                    last = ln | {"page": pno}
                    continue
                if cur is None:
                    continue
                new_para = False
                if last is not None:
                    if last["page"] != pno:
                        # page break: continue only when the previous page stopped mid-sentence
                        new_para = bool(re.search(r"[.:)]$", buf.strip())) or not buf
                    else:
                        new_para = ln["top"] - last["top"] > 20 if not ln.get("column") else False
                if ln["bold"] and abs(size - BODY) < 0.5:                       # in-text subheading
                    flush(); para.append("### " + t); last = ln | {"page": pno}; continue
                if abs(size - FOOT) < 0.5:                                      # footnote
                    if not (last and abs(last["size"] - FOOT) < 0.5):
                        flush(); t = re.sub(r"^(\d)\s+", lambda m: "¹²³⁴⁵⁶⁷⁸⁹"[int(m.group(1)) - 1] + " ", t)
                    elif ln["top"] - last["top"] > 20:
                        flush()
                    if t.startswith("•"):
                        flush()
                    buf = join(buf, t)
                    last = ln | {"page": pno}
                    continue
                if last is not None and abs(last["size"] - FOOT) < 0.5:
                    new_para = True
                if ln.get("column"):
                    # a list line continues the item above unless it starts a new bullet or heading,
                    # follows a heading, or sits a full item-step below (an item printed without a bullet)
                    new_para = (t.startswith("•") or t.endswith(":") or buf.endswith(":")
                                or not (last is not None and last.get("column") and 0 < ln["top"] - last["top"] < 15.5))
                    if new_para and not t.startswith("•") and not t.endswith(":") and not buf.endswith(":") and last is not None and last.get("column"):
                        t = "• " + t
                elif t.startswith("•"):
                    new_para = True
                if new_para:
                    flush()
                buf = join(buf, t)
                last = ln | {"page": pno}
        close()
    for e in entries:
        # "•Name" -> "• Name"
        e["text"] = re.sub(r"(?m)^•\s*", "• ", e["text"])
    return entries


SENTENCE_END = ".:)!?\"'”’"


def summary_pages(cfg: dict) -> list[tuple[int, int]]:
    """The book YAML's pages.descriptions as (first, last) pairs: a single page or a [first, last] pair each."""
    out = []
    for item in (cfg.get("pages") or {}).get("descriptions", []):
        first, last = (item, item) if isinstance(item, int) else (item[0], item[1])
        out.append((first, last))
    return out


def _lines(page, pno: int) -> list[dict]:
    """The page's text lines in reading order: {page, top, x0, x1, text}. Words that share a baseline (within 3 pt)
    are one line, so a bullet glyph set a point lower joins its text."""
    words = page.extract_words(keep_blank_chars=False)
    rows: list[dict] = []
    for w in sorted(words, key=lambda w: (round(w["bottom"]), w["x0"])):
        for r in rows:
            if abs(r["bottom"] - w["bottom"]) < 3:
                r["words"].append(w)
                break
        else:
            rows.append({"bottom": w["bottom"], "words": [w]})
    out = []
    for r in sorted(rows, key=lambda r: r["bottom"]):
        ws = sorted(r["words"], key=lambda w: w["x0"])
        out.append({"page": pno, "top": min(w["top"] for w in ws), "x0": ws[0]["x0"], "x1": max(w["x1"] for w in ws),
                    "mid": page.width / 2, "text": " ".join(w["text"] for w in ws)})
    return out


CENTRED = 15      # pt: a section heading is centred on the page, within this
LABEL_WORDS = 4   # a metadata label is a word ending in ":" among a line's first words


def _is_heading(ln: dict) -> bool:
    """Centred on the page, narrower than three fifths of it (a full-width paragraph line is centred too), and words
    only (a wrapped list of departments can sit centred by chance, but it carries codes and amounts)."""
    return (abs((ln["x0"] + ln["x1"]) / 2 - ln["mid"]) <= CENTRED and ln["x1"] - ln["x0"] < 0.6 * ln["mid"] * 2
            and re.fullmatch(r"[^\W\d_]+(?:[ /&-]+[^\W\d_]+)*", ln["text"]) is not None)


def _label_end(ln: dict) -> int:
    """The number of words up to and including a label (a word ending in ":" among the first few); 0 for none."""
    for i, w in enumerate(ln["text"].split()[:LABEL_WORDS]):
        if w.endswith(":"):
            return i + 1
    return 0


def _starts_label(ln: dict, starters: set[str]) -> bool:
    """A metadata line: it has a label, or opens with a word that opens the second line of most summaries."""
    return bool(_label_end(ln)) or ln["text"].split()[0] in starters


def _entries(lines: list[dict], starters: set[str]) -> list[str]:
    """The department line(s) of a summary: the first line, less its label when it has one, plus the lines that follow
    it until the next label. A line that closes with ")" ends one department, so a list prints as several; a line that
    does not is wrapped, and joins the next."""
    first = lines[0]
    parts = [" ".join(first["text"].split()[_label_end(first):])]
    for ln in lines[1:]:
        if _starts_label(ln, starters):
            break
        parts.append(ln["text"])
    out: list[str] = []
    for p in parts:
        if out and not out[-1].endswith(")"):
            out[-1] = join(out[-1], p)
        else:
            out.append(p)
    return out


def _section(lines: list[dict], pitch: float) -> str:
    """The text of the first section under the metadata block: the lines between the first and the second centred
    heading. Paragraphs split at a gap of more than 1.5 line pitches (or at a bullet); at a page break the paragraph
    goes on unless the page ended on a sentence."""
    heads = [i for i, ln in enumerate(lines) if _is_heading(ln)]
    if not heads:
        return ""
    end = heads[1] if len(heads) > 1 else len(lines)
    body = lines[heads[0] + 1:end]
    paras: list[str] = []
    buf, last = "", None
    for ln in body:
        t = ln["text"]
        if last is None:
            new = True
        elif ln["page"] != last["page"]:
            new = bool(re.search("[" + re.escape(SENTENCE_END) + "]$", buf))
        else:
            new = ln["top"] - last["top"] > 1.5 * pitch
        if t.startswith("•"):
            new = True
        if new and buf:
            paras.append(buf)
            buf = ""
        buf = join(buf, t)
        last = ln
    if buf:
        paras.append(buf)
    return "\n\n".join(re.sub(r"^•\s*", "• ", p) for p in paras)


def extract_summaries(pdf_path: Path, spans: list[tuple[int, int]]) -> list[dict]:
    """One row per department heading of the summary pages `spans` (see the module docstring)."""
    with pdfplumber.open(pdf_path) as pdf:
        raw = [[ln for pno in range(a, b + 1) for ln in _lines(pdf.pages[pno - 1], pno)] for a, b in spans]
    # the title block: the lines at the top of a summary that most summaries repeat word for word
    seen = Counter(t for lines in raw for t in {ln["text"] for ln in lines[:2]})
    furniture = {t for t, n in seen.items() if n * 2 >= len(raw)}
    docs = []
    for lines in raw:
        k = 0
        while k < len(lines) and lines[k]["text"] in furniture:
            k += 1
        docs.append(lines[k:])
    second = Counter(lines[1]["text"].split()[0] for lines in docs if len(lines) > 1)
    starters = {w for w, n in second.items() if n * 2 >= len(docs)}
    gaps = [b["top"] - a["top"] for lines in docs for a, b in zip(lines, lines[1:]) if a["page"] == b["page"]]
    pitch = statistics.median(g for g in gaps if 5 < g < 20)
    rows = []
    for (first, last), lines in zip(spans, docs):
        if not lines:
            continue
        text = _section(lines, pitch)
        for heading in _entries(lines, starters):
            rows.append({"source_doc": pdf_path.name, "page": first, "end_page": last, "heading": heading, "text": text})
    return rows


SUMMARY_COLUMNS = ["source_doc", "page", "end_page", "heading", "text"]


def run(pdf, cfg, gov) -> int:
    """Read a book's summary pages (pages.descriptions) into <processed_dir>/org_descriptions_<book stem>.csv."""
    pdf = Path(pdf)
    rows = extract_summaries(pdf, summary_pages(cfg))
    out = gov.processed / f"org_descriptions_{pdf.stem}.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SUMMARY_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    empty = [r for r in rows if not r["text"].strip()]
    for r in empty:
        print(f"{pdf.name} p{r['page']}: no text read for {r['heading']!r}")
    print(f"{pdf.name}: {len(rows)} description rows from {len(summary_pages(cfg))} summaries -> {out}")
    return 1 if empty else 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--gov", help="government id (default: site.yaml default_government)")
    ap.add_argument("--pdf", dest="doc", type=Path, metavar="PDF")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()
    import govconfig
    gov = govconfig.resolve_government(args.gov)
    doc = args.doc or default_pdf(gov)
    cfg = govconfig.book_config(gov.id, doc.name) or {}
    if summary_pages(cfg):                       # a budget book with executive-summary pages: the book's reader
        sys.exit(run(doc, cfg, gov))
    args.out = args.out or default_out(gov)
    entries = extract(doc)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["id", "level", "parent", "heading", "source_page", "text"])
        w.writeheader()
        w.writerows(entries)
    for e in entries:
        print(f"{e['id']:55s} L{e['level']} p{e['source_page']:<3} {len(e['text']):5d} chars")
    print(f"{len(entries)} entries -> {args.out}")


if __name__ == "__main__":
    main()
