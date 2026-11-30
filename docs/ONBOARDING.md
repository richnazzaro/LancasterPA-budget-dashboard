# Onboarding a new budget PDF

One PDF, four commands, in this order. `read` shows you the page text, `detect` proposes which page is which section, `review` gives you one page to check that proposal, and `parse` writes the data files the site is built from. The site shows nothing until `parse` has run and the build picks the files up.

The examples below are one real run: the School District of Lancaster's 2025-26 form. Every command appears twice, once with `<placeholders>` and once filled in for that district. The outputs are copied from the run, not written from memory.

```
governments/<id>/inbox/<stem>.pdf
  │
  ├─ read    page text + words           → review/<stem>/pages_NNN.md, words.tsv
  ├─ detect  page kinds + draft book      → review/<stem>/headings.csv, books/<stem>.yaml
  ├─ review  you read one page            → review/<stem>/index.html
  │   └─ edit the draft: status: reviewed, check the pages block
  └─ parse   the reviewed book            → data/processed/<id>/*.csv, <id>/data/*.csv,
                                            review/<stem>/checks.csv, PDF moves to sources/
                                            │
                                            └─ build + check → web/data/<id>/, the site's pages
```

## Before you start

- **A government folder:** `governments/<id>/`, with `government.yaml`, `mapping/funds.csv` (one row `role: primary`) and an `inbox/` and `sources/` folder. A new City, County or School District starts from `docs/portable/templates/`, or from a sibling government's folder. A School District has a guide of its own: [SCHOOL_DISTRICT.md](portable/SCHOOL_DISTRICT.md).
- **The PDF** in `governments/<id>/inbox/`. Keep the file name: it becomes the book's name everywhere, including the addresses of its pages.
- **The virtual environment switched on** (`source .venv/bin/activate`; see [Python setup](portable/SCHOOL_DISTRICT.md#python-setup)).

## Step 1: `read`

```bash
python scripts/budget.py read --gov <id> "governments/<id>/inbox/<stem>.pdf"
```

```bash
python scripts/budget.py read --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
```

```
Processed 1 PDF(s):
  25-26 budget.pdf: text source, 33 pages, 5304 words -> .../governments/lancaster-sd/review/25-26 budget
```

**Writes:** `governments/<id>/review/<stem>/`, with a `pages_NNN.md` text file per page and `words.tsv`.

**Check:** the word `text source`. `ocr source` means the PDF is a scan: download the published copy again, because a scan reads numbers less reliably. If the page count is not what the PDF has, stop and look at the file.

## Step 2: `detect`

```bash
python scripts/budget.py detect --gov <id> "governments/<id>/inbox/<stem>.pdf"
```

```bash
python scripts/budget.py detect --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
```

```
25-26 budget.pdf: 33 pages classed -> governments/lancaster-sd/review/25-26 budget/headings.csv
  narrative: 32 page(s)
  summary: 1 page(s)
draft: governments/lancaster-sd/books/25-26 budget.yaml
  entity 'Lancaster SD', kind budget, budget year 2026, family pde2028, 1 layout(s)
  title '2025-2026 Final General Fund Budget'
  note: the title prints 2025-2026; stored as book_year 2026 (a July-June year is stored as its ending year, PLAN.md D1)
```

**Writes:** `review/<stem>/headings.csv` (the page kinds) and a **draft** book, `books/<stem>.yaml`.

**Check:** the summary against the cover. `entity` is the publisher's own name for itself, `budget year` the year the book is for, `family` the reader that recognised the layout (a family you do not recognise means the PDF is not the kind of form the government expects). Then open the draft and check its `pages:` block against the PDF, one section at a time:

```yaml
pages:
  revenue_summary:
  - 5            # the one-page revenue summary
  revenue:
  - - 6          # revenue detail, pages 6 to 7
    - 7
  spending_summary:
  - 13
  spending:
  - - 14         # expenditure detail, pages 14 to 17
    - 17
  balance:
  - 33           # the fund balance summary
```

**Edit:** a page number that is wrong. Nothing else in a draft needs editing before `review`; the numbers the reader uses come from this block, so get it right first.

## Step 3: `review`

```bash
python scripts/budget.py review --gov <id> "governments/<id>/inbox/<stem>.pdf"
open "governments/<id>/review/<stem>/index.html"
```

```bash
python scripts/budget.py review --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
open "governments/lancaster-sd/review/25-26 budget/index.html"
```

```
25-26 budget: /Users/…/governments/lancaster-sd/review/25-26 budget/index.html
```

![The review page: one block per page, with its kind, confidence, headings and a word cloud](onboarding-review.png)

**Writes:** `review/<stem>/index.html`, one block per page: the kind it was given, how confident the classifier is, the page's headings and a word cloud, and a link to the page text.

**Check:** read the pages the `pages:` block points at. Low confidence is normal on a form (the classifier does not know the sections yet); what matters is that the page text is the section the draft says it is, and that the amounts are the form's amounts. A page whose text is garbled is a bad PDF: stop here.

Confirmed once per PDF:

```bash
python scripts/check_review.py <id> "<stem>"
```

```
OK .../governments/lancaster-sd/review/25-26 budget/index.html: 33 pages, kinds {'narrative': 32, 'summary': 1}, 32 low-confidence, 0 without text file
```

## Step 4: mark the book reviewed, then `parse`

In `books/<stem>.yaml`, change `status: draft` to `status: reviewed` and delete the `_generated:` note. Put a `_reviewed:` line in its place saying what you checked:

```yaml
status: reviewed
_reviewed: Checked entity, book year 2026 and the pages block against the PDF.
```

`parse` refuses a book that still says `draft`, and says so:

```
REFUSED: 25-26 budget.pdf: book still carries its generated draft note; parse needs a reviewed book
(set status: reviewed in governments/lancaster-sd/books/25-26 budget.yaml)
```

```bash
python scripts/budget.py parse --gov <id> "governments/<id>/inbox/<stem>.pdf"
```

```bash
python scripts/budget.py parse --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
```

```
25-26 budget.pdf: 147 line items, 0 positions; checks 61 passed, 0 acknowledged, 0 UNREVIEWED;
  income 38, spending 109, staffing 0, balance 14; checks -> governments/lancaster-sd/review/25-26 budget/checks.csv
  moved to governments/lancaster-sd/sources/25-26 budget.pdf
```

**Writes:**

| Where | What |
|---|---|
| `data/processed/<id>/` | the canonical CSVs the build reads: `budget_long_*.csv`, `line_items_*.csv`, `validation_*.csv`, and `fund_balance_*.csv` / `fund_balance_checks_*.csv` where the book prints a balance page |
| `governments/<id>/data/` | `income.csv`, `spending.csv`, `balance.csv`, `staffing.csv` (the per-book files, as the PDF prints them) |
| `governments/<id>/review/<stem>/checks.csv` | one row per check: `printed`, `computed`, `max_abs_diff`, `passed` |
| `governments/<id>/sources/` | the PDF, moved out of `inbox/` |

**Check:** the line `0 UNREVIEWED`. Then open `checks.csv` and look at every `passed` column: `False` means our sum of the lines and the printed total disagree by more than $5. Two kinds of gap:

- **Our reader is wrong.** Fix the book (a page number, a column) and run `parse` again.
- **The published form prints the wrong total**, or prints one that leaves a line out. Record it in `governments/<id>/notes/known_issues.csv` with the page and the printed value, then re-run `parse`: the check is acknowledged instead of failed. Never widen the tolerance to make it pass.

`budget.py` exits non-zero when it will not take the book as it stands: `1` for a validation failure nobody has reviewed, `2` when it had to infer a config that needs a person. Treat both as a stop.

## After `parse`

```bash
python scripts/build_dataset.py --gov <id>
python scripts/check_dataset.py --gov <id>
```

The build turns the CSVs into `web/data/<id>/{budget,changes,conflicts}.json`; the check recomputes every figure from the CSVs without importing the build and must end `0 series mismatches`. A government not yet listed in `site.yaml` gets no address pages and stays out of the `--all` runs: pass `--gov`. Publishing is one line in `site.yaml`, and is described for a district in [SCHOOL_DISTRICT.md §3](portable/SCHOOL_DISTRICT.md#3-taking-it-to-the-site).

## Common failures

| Message | What it means | What to do |
|---|---|---|
| `REFUSED: … generated draft note` | the book is still a draft | set `status: reviewed`, delete `_generated:` |
| `Error reviewing open: … words.tsv missing` | two commands were pasted as one line, so `open` was read as a PDF name | run `review` and `open` on separate lines |
| `… UNREVIEWED` in the parse line | at least one check failed and no note explains it | open `checks.csv`, find the `False` row, fix the reader or record a `known_issues.csv` note |
| `ocr source` from `read` | the PDF is a scan | download the published copy again; a scan's numbers are less reliable |
| `family …` not recognised | the PDF is not the kind of book this government uses | check that you downloaded the right document |
| `budget year` differs from the cover | the draft read the wrong year from the title | correct `book_year` in the draft and say why in `_review_notes` |
| a page of garbled text on the review page | a bad PDF, or the wrong page | stop; fetch the document again |

## Worked example (School District of Lancaster, 2025-26)

| Step | Real output |
|---|---|
| `read` | 33 pages, 5,304 words, `text source` |
| `detect` | `family pde2028`, `budget year 2026`, revenue p5-7, spending p13-17, balance p33 |
| `review` | 33 pages: 32 `narrative`, 1 `summary`; 0 pages without text |
| `parse` | 147 line items, 61 checks passed, 0 unreviewed; revenue 282,998,632, spending 281,548,710, ending balance 6,738,584 |

Its 2026-27 form went through the same four commands: 31 pages, 145 line items, 61 checks, revenue 301,400,000, spending 300,800,000, ending balance −7,807,459. Two forms, both years on the site: [SCHOOL_DISTRICT.md §3](portable/SCHOOL_DISTRICT.md#3-taking-it-to-the-site).
