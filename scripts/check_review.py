#!/usr/bin/env python3
"""Structural check of a generated review page (governments/<id>/review/<stem>/index.html).

Stdlib only.  Parses the page written by budget_review.py and asserts:

  * the summary block exists and its counts (pages, per-kind, low-confidence)
    equal the counts recomputed from the per-page blocks;
  * one <section class="page" id="pN"> per page, ids unique and ascending,
    with a kind badge (class and data-kind agree, kind is one of budget_review.KINDS),
    a confidence figure, a "Headings" block and a "Words" block;
  * the nav lists exactly the pages that have a section;
  * each page's text-file pointer is either a link to a file that exists in the
    review folder, or the marked "no page text file" span (and that mark is only
    used when neither file exists);
  * when headings.csv sits next to the page, each block's kind, confidence and
    headings match it.

Usage:
    python scripts/check_review.py <gov> <stem> [--file PATH]

Exit 0 and one OK line on success; exit 1 and one line per failure otherwise.
"""

import argparse
import csv
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import budget_review  # noqa: E402  (KINDS, CLOUD_TOP, page_file)
import govconfig  # noqa: E402

RE_SUMMARY = re.compile(r"^\s*(\d+) pages\.\s*(.*?)\.\s+(\d+) page\(s\) with detector confidence below 0\.50")
RE_KIND_COUNT = re.compile(r"^(\w+) (\d+)$")
RE_CONF = re.compile(r"^confidence (\d+\.\d{2})$")
RE_WORDS = re.compile(r"^(\d+) words$")


class ReviewParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.summary = None          # text of the summary div
        self.nav = None              # list of hrefs
        self.pages = []              # one dict per <section class="page">
        self._stack = []             # (tag, role) for open elements we track
        self._cur = None
        self._sub = None             # current h3 text inside a page
        self._text = None            # buffer for the element being read

    # -- helpers
    def _open(self, tag, role, buf=False):
        self._stack.append((tag, role))
        if buf:
            self._text = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        cls = (a.get("class") or "").split()
        if tag == "div" and "summary" in cls:
            self._open(tag, "summary", True)
        elif tag == "nav" and "nav" in cls:
            self.nav = []
            self._open(tag, "nav")
        elif tag == "a" and self._in("nav"):
            self.nav.append(a.get("href"))
        elif tag == "section" and "page" in cls:
            self._cur = {"id": a.get("id"), "h2": "", "kind_class": None, "kind": None, "conf": None,
                         "headings": [], "no_headings": False, "cloud": 0, "link": None,
                         "missing": False, "words": None}
            self.pages.append(self._cur)
            self._sub = None
            self._open(tag, "page")
        elif self._cur is not None:
            if tag == "h3":
                self._open(tag, "h3", True)
            elif tag == "h2":
                self._open(tag, "h2")
            elif tag == "span" and "badge" in cls:
                self._cur["kind_class"] = [c[5:] for c in cls if c.startswith("kind-")]
                self._cur["kind"] = a.get("data-kind")
                self._open(tag, "badge", True)
            elif tag == "span" and "conf" in cls:
                self._open(tag, "conf", True)
            elif tag == "span" and "missing" in cls:
                self._open(tag, "missing", True)
            elif tag == "li" and self._sub == "Headings":
                self._open(tag, "li", True)
            elif tag == "a" and self._sub == "Page text":
                self._cur["link"] = a.get("href")
                self._open(tag, "link", True)
            elif tag == "p" and "muted" in cls:
                self._open(tag, "muted", True)
            elif tag == "div" and "cloud" in cls:
                self._open(tag, "cloud")
            elif tag == "span" and self._in("cloud"):
                self._cur["cloud"] += 1
                self._open(tag, "cloudword")

    def _in(self, role):
        return any(r == role for _, r in self._stack)

    def handle_data(self, data):
        if self._text is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if not self._stack or self._stack[-1][0] != tag:
            return
        _, role = self._stack.pop()
        text = " ".join("".join(self._text or []).split()) if self._text is not None else ""
        if role == "summary":
            self.summary = text
        elif role == "h3":
            self._sub = text
        elif role == "badge":
            self._cur["kind_text"] = text
        elif role == "conf":
            self._cur["conf"] = text
        elif role == "missing":
            self._cur["missing"] = text
        elif role == "li":
            self._cur["headings"].append(text)
        elif role == "link":
            self._cur["link_text"] = text
        elif role == "muted":
            if text == "No headings detected.":
                self._cur["no_headings"] = True
            elif RE_WORDS.match(text):
                self._cur["words"] = int(RE_WORDS.match(text).group(1))
        elif role == "page":
            self._cur = None
        if role in ("summary", "h3", "badge", "conf", "missing", "li", "link", "muted"):
            self._text = None


def check(page_path, headings_csv=None):
    """Return a list of failure strings (empty = pass) and an OK summary string."""
    fails = []
    review_dir = page_path.parent
    p = ReviewParser()
    p.feed(page_path.read_text(encoding="utf-8"))
    p.close()

    # --- summary
    m = RE_SUMMARY.match(p.summary or "")
    if not m:
        return [f"summary block missing or unreadable: {p.summary!r}"], ""
    n_pages, kinds_txt, n_low = int(m.group(1)), m.group(2), int(m.group(3))
    summary_kinds = {}
    for part in [s for s in kinds_txt.split(" · ") if s and s != "no pages"]:
        km = RE_KIND_COUNT.match(part)
        if not km:
            fails.append(f"summary kind list unreadable: {part!r}")
            continue
        summary_kinds[km.group(1)] = int(km.group(2))

    # --- one block per page
    if not p.pages:
        fails.append("no <section class=\"page\"> blocks")
    ids = []
    counts = {}
    low = 0
    for blk in p.pages:
        pid = blk["id"] or ""
        mm = re.fullmatch(r"p(\d+)", pid)
        if not mm:
            fails.append(f"section has bad id {pid!r}")
            continue
        n = int(mm.group(1))
        ids.append(n)
        label = f"page {n}"
        if blk["kind"] not in budget_review.KINDS:
            fails.append(f"{label}: kind {blk['kind']!r} not one of {', '.join(budget_review.KINDS)}")
        elif blk["kind_class"] != [blk["kind"]] or blk.get("kind_text") != blk["kind"]:
            fails.append(f"{label}: badge class/data-kind/text disagree "
                         f"({blk['kind_class']}, {blk['kind']!r}, {blk.get('kind_text')!r})")
        counts[blk["kind"]] = counts.get(blk["kind"], 0) + 1
        cm = RE_CONF.match(blk["conf"] or "")
        if not cm:
            fails.append(f"{label}: confidence missing or unreadable ({blk['conf']!r})")
            conf = None
        else:
            conf = float(cm.group(1))
            if conf < 0.5:
                low += 1
        if not blk["headings"] and not blk["no_headings"]:
            fails.append(f"{label}: neither headings nor the 'No headings detected' note")
        if blk["headings"] and blk["no_headings"]:
            fails.append(f"{label}: has headings and the 'No headings detected' note")
        if blk["cloud"] > budget_review.CLOUD_TOP:
            fails.append(f"{label}: word cloud has {blk['cloud']} words (max {budget_review.CLOUD_TOP})")
        if blk["words"] is None:
            fails.append(f"{label}: word count line missing")
        # file pointer: a link to an existing file, or the marked missing span (never both/neither)
        expected = budget_review.page_file(review_dir, n)
        if blk["link"]:
            if blk["missing"]:
                fails.append(f"{label}: has both a text-file link and the missing mark")
            elif not (review_dir / blk["link"]).is_file():
                fails.append(f"{label}: links to {blk['link']} which does not exist")
            elif blk["link"] != expected:
                fails.append(f"{label}: links to {blk['link']}, expected {expected}")
            elif blk.get("link_text") != blk["link"]:
                fails.append(f"{label}: link text {blk.get('link_text')!r} differs from href {blk['link']!r}")
        elif blk["missing"] != "no page text file":
            fails.append(f"{label}: no text-file link and no 'no page text file' mark")
        elif expected:
            fails.append(f"{label}: marked 'no page text file' but {expected} exists")

    if ids != sorted(set(ids)):
        fails.append("page section ids are not unique and ascending")

    # --- summary counts vs recomputed
    if n_pages != len(p.pages):
        fails.append(f"summary says {n_pages} pages, page blocks number {len(p.pages)}")
    if summary_kinds != {k: v for k, v in counts.items() if v}:
        fails.append(f"summary kinds {summary_kinds} differ from page blocks {counts}")
    if n_low != low:
        fails.append(f"summary says {n_low} low-confidence pages, page blocks have {low}")

    # --- nav
    if p.nav is None:
        fails.append("nav block missing")
    elif p.nav != [f"#p{n}" for n in ids]:
        fails.append(f"nav links ({len(p.nav)}) do not match the page sections ({len(ids)})")

    # --- agree with headings.csv when present
    hc = headings_csv or review_dir / "headings.csv"
    if Path(hc).is_file():
        want = {}
        with open(hc, newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                want.setdefault(int(row["page"]), []).append(
                    (row["heading"].strip(), row["guessed_role"].strip(), row["confidence"].strip()))
        for blk in p.pages:
            mm = re.fullmatch(r"p(\d+)", blk["id"] or "")
            if not mm:
                continue
            n = int(mm.group(1))
            hs = want.get(n, [])
            role = hs[0][1] if hs else "narrative"
            if role not in budget_review.KINDS:
                role = "narrative"
            cf = float(hs[0][2]) if hs and hs[0][2] else 0.0
            if blk["kind"] != role:
                fails.append(f"page {n}: kind {blk['kind']!r} but headings.csv says {role!r}")
            if blk["conf"] != f"confidence {cf:.2f}":
                fails.append(f"page {n}: {blk['conf']!r} but headings.csv says {cf:.2f}")
            if blk["headings"] != [h for h, _, _ in hs if h]:
                fails.append(f"page {n}: headings differ from headings.csv")
        extra = sorted(set(want) - set(ids))
        if extra:
            fails.append(f"headings.csv pages with no block: {extra[:10]}")

    ok = (f"OK {page_path}: {len(p.pages)} pages, kinds {dict(sorted(counts.items()))}, "
          f"{low} low-confidence, {sum(1 for b in p.pages if b['missing'])} without text file")
    return fails, ok


def check_all():
    """Check every committed review/<stem>/index.html of the published governments, then of any other government
    folder that has them (a scratch one such as replay-city).  One OK or FAIL line per page; returns the exit code."""
    published = govconfig.published_governments()
    ids = published + [g for g in govconfig.list_governments() if g not in published]
    bad = total = 0
    for gid in ids:
        review = govconfig.GOVERNMENTS_DIR / gid / "review"
        for page in sorted(review.glob("*/index.html")):
            total += 1
            label = f"{gid}/{page.parent.name}"
            fails, ok = check(page)
            if fails:
                bad += 1
                for f in fails:
                    print(f"FAIL {label}: {f}")
            else:
                print(ok)
    if not total:
        print("FAIL no review pages found")
        return 1
    print(f"--all: {total - bad} of {total} review page(s) passed")
    return 1 if bad else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Structural check of a generated review page")
    ap.add_argument("gov", nargs="?", help="government id (a folder under governments/)")
    ap.add_argument("stem", nargs="?", help="book stem (the review/<stem> folder)")
    ap.add_argument("--file", help="page to check instead of review/<stem>/index.html")
    ap.add_argument("--all", action="store_true",
                    help="check every committed review page of every government folder")
    args = ap.parse_args(argv)
    if args.all:
        if args.gov or args.stem or args.file:
            ap.error("--all takes no gov, stem or --file")
        return check_all()
    if not (args.gov and args.stem):
        ap.error("give <gov> <stem>, or --all")
    gov = govconfig.resolve_government(args.gov)
    page = Path(args.file) if args.file else gov.review / args.stem / "index.html"
    if not page.is_file():
        print(f"FAIL {page}: not found (run: python scripts/budget.py review --gov {args.gov} <pdf>)")
        return 1
    fails, ok = check(page)
    if fails:
        for f in fails:
            print(f"FAIL {page.parent.name}: {f}")
        return 1
    print(ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
