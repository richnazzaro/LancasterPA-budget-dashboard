#!/usr/bin/env python3
"""Self-contained HTML review page for one read/detect run (Phase 4 P4-4, first cut).

Reads the read step's and detect step's outputs for one book:

    gov.review/<stem>/words.tsv     word,x0,x1,top,bottom,font,size,page
    gov.review/<stem>/headings.csv  page,heading,guessed_role,confidence

and writes gov.review/<stem>/index.html: one section per page with

  * a page-kind badge (line_items | summary | staffing | balance | narrative),
    with its detector confidence;
  * the page's headings from headings.csv;
  * a word cloud of the page's most frequent words (font size = frequency; the
    words.tsv `size` column is 0 for text-layer books, so there is no size histogram);
  * a link to the page's readable text file.

Link target: the read step writes `pages_NNN.md` next to words.tsv today; the plan says
`pages/NNN.md`.  Both are accepted here (`pages/NNN.md` first); whichever exists is linked,
and a page with neither is shown as missing rather than linked to a 404.

If headings.csv is missing, detect_pages.run() creates it first.

No government name, year or fund name appears in this file.

Usage (loaded by budget.py's review subcommand):
    python scripts/budget.py review <pdf-or-stem> [...] [--gov ID]
"""

import argparse
import csv
import html
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import govconfig

KINDS = ("line_items", "summary", "staffing", "balance", "narrative")
RE_WORD = re.compile(r"[A-Za-z]{3,}")
CLOUD_STOP = {"the", "and", "for", "with", "from", "that", "this", "are", "was", "not"}
CLOUD_TOP = 14


def load_words(path):
    """Group words.tsv rows by page number (int)."""
    pages = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            pages[int(row["page"])].append(row["word"])
    return pages


def load_headings(path):
    """headings.csv -> {page: [(heading, role, confidence), ...]}."""
    out = defaultdict(list)
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out[int(row["page"])].append(
                (row["heading"].strip(), row["guessed_role"].strip(), row["confidence"].strip()))
    return out


def page_file(review_dir, page):
    """Relative link for a page's readable text, or None if neither file exists."""
    for rel in (f"pages/{page:03d}.md", f"pages_{page:03d}.md"):
        if (review_dir / rel).is_file():
            return rel
    return None


def word_cloud(words, top=CLOUD_TOP):
    """[(word, count)] most frequent alphabetic words on a page, lower-cased."""
    c = Counter()
    for w in words:
        for tok in RE_WORD.findall(w):
            t = tok.lower()
            if t not in CLOUD_STOP:
                c[t] += 1
    return c.most_common(top)


def cloud_html(items):
    if not items:
        return '<p class="muted">No words to show.</p>'
    hi = items[0][1]
    lo = items[-1][1]
    spans = []
    for word, n in items:
        # 0.75rem .. 1.75rem, linear in count between the page's lowest and highest
        scale = 0.0 if hi == lo else (n - lo) / (hi - lo)
        size = 0.75 + scale * 1.0
        spans.append(f'<span style="font-size:{size:.2f}rem" title="{n}">{html.escape(word)}</span>')
    return '<div class="cloud">' + " ".join(spans) + "</div>"


def build_html(stem, review_dir, words, headings):
    pages = sorted(set(words) | set(headings))
    kinds = Counter()
    low = 0
    rows = []
    for p in pages:
        hs = headings.get(p, [])
        role = hs[0][1] if hs else "narrative"
        conf = float(hs[0][2]) if hs and hs[0][2] else 0.0
        if role not in KINDS:
            role = "narrative"
        kinds[role] += 1
        if conf < 0.5:
            low += 1
        link = page_file(review_dir, p)
        link_html = (f'<a href="{html.escape(link)}">{html.escape(link)}</a>' if link
                     else '<span class="missing">no page text file</span>')
        heads = [h for h, _, _ in hs if h]
        heads_html = ("<ul>" + "".join(f"<li>{html.escape(h)}</li>" for h in heads) + "</ul>"
                      if heads else '<p class="muted">No headings detected.</p>')
        rows.append(f"""<section class="page" id="p{p}">
  <h2>Page {p} <span class="badge kind-{role}" data-kind="{role}">{role}</span>
      <span class="conf">confidence {conf:.2f}</span></h2>
  <div class="grid">
    <div>
      <h3>Headings</h3>
      {heads_html}
      <h3>Words</h3>
      {cloud_html(word_cloud(words.get(p, [])))}
    </div>
    <div>
      <h3>Page text</h3>
      <p>{link_html}</p>
      <p class="muted">{len(words.get(p, []))} words</p>
    </div>
  </div>
</section>""")

    summary = " · ".join(f"{k} {kinds[k]}" for k in KINDS if kinds[k])
    nav = " ".join(f'<a href="#p{p}">{p}</a>' for p in pages)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Review: {html.escape(stem)}</title>
<style>
  body {{ font-family: system-ui, sans-serif; margin: 2rem; color: #1d1d1f; background: #fff; }}
  h1 {{ font-size: 1.4rem; margin: 0 0 .3rem; }}
  h2 {{ font-size: 1.05rem; margin: 0 0 .5rem; }}
  h3 {{ font-size: .85rem; margin: .8rem 0 .3rem; text-transform: uppercase; color: #555; }}
  .summary {{ background: #f5f5f7; padding: .8rem 1rem; border-radius: 6px; margin-bottom: 1.5rem; }}
  .nav {{ font-size: .8rem; line-height: 1.8; margin-bottom: 1.5rem; }}
  .nav a {{ margin-right: .35rem; }}
  .page {{ border-top: 1px solid #ddd; padding: 1rem 0; }}
  .grid {{ display: grid; grid-template-columns: 2fr 1fr; gap: 1.5rem; }}
  .badge {{ font-size: .75rem; padding: .15rem .5rem; border-radius: 999px; color: #fff; vertical-align: middle; margin-left: .3rem; }}
  .kind-line_items {{ background: #1f6feb; }}
  .kind-summary {{ background: #8250df; }}
  .kind-staffing {{ background: #1a7f37; }}
  .kind-balance {{ background: #bc4c00; }}
  .kind-narrative {{ background: #6e7781; }}
  .conf {{ font-size: .75rem; color: #666; font-weight: normal; margin-left: .5rem; }}
  .cloud {{ line-height: 1.6; color: #333; }}
  .cloud span {{ margin-right: .4rem; }}
  .muted {{ color: #666; font-size: .85rem; }}
  .missing {{ color: #b00020; }}
  ul {{ margin: .2rem 0 .5rem 1.1rem; padding: 0; font-size: .9rem; }}
</style>
</head>
<body>
<h1>Review: {html.escape(stem)}</h1>
<div class="summary">
  <strong>{len(pages)} pages.</strong> {html.escape(summary) or "no pages"}.
  {low} page(s) with detector confidence below 0.50 (read these first).
</div>
<nav class="nav">{nav}</nav>
{chr(10).join(rows)}
</body>
</html>
"""


def run(stem, review_dir):
    """Write review_dir/index.html for one book; returns the output path."""
    review_dir = Path(review_dir)
    words_path = review_dir / "words.tsv"
    heads_path = review_dir / "headings.csv"
    if not words_path.exists():
        raise FileNotFoundError(f"{words_path} missing: run the read step first")
    if not heads_path.exists():
        import detect_pages   # here, not at the top: check_review.py imports this module in CI, where pandas is absent
        detect_pages.run(words_path, heads_path)
    words = load_words(words_path)
    headings = load_headings(heads_path)
    out = review_dir / "index.html"
    out.write_text(build_html(stem, review_dir, words, headings), encoding="utf-8")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="budget.py review",
                                 description="Build gov.review/<stem>/index.html")
    ap.add_argument("books", nargs="+", help="PDF path(s) or book stems already read")
    ap.add_argument("--gov", type=str, help="Government id (default: site.yaml default_government)")
    args = ap.parse_args(argv)
    gov = govconfig.resolve_government(args.gov)
    rc = 0
    for b in args.books:
        stem = Path(b).stem
        try:
            out = run(stem, gov.review / stem)
            print(f"{stem}: {out}")
        except Exception as e:  # report and keep going over the other books
            print(f"Error reviewing {stem}: {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
