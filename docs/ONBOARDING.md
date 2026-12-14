# Onboarding: a new budget year, or a new area

This is the owner's guide to the portable engine. It has two parts, plus a page per kind:

- **Part A** — add a new budget year for a government already on the site (City, County or School District).
- **Part B** — stand up the engine for a different area: your own city, county or school district, with your own files and site.
- **Part C** — [the three kinds](kinds/city.md): what a City, a County and a School District each publish, and where their pipelines differ.

Both parts use the same engine: a government folder, a YAML description of each PDF, mapping CSVs, and one deterministic pipeline. No assistant is needed at any step; every command below is a script, and the only judgement is the review of the proposed page numbers and the mapping rows.

Every command is shown twice: with the placeholders, then filled in for Lancaster with the output the run printed. The outputs were copied from real runs (the City and County read/detect/review runs on scratch copies of the repository on 2026-11-30; the school runs on the committed district; the committed City parse numbers from the Phase 4 run). Another area's pages, totals and counts will differ.

The pipeline is the same for every kind; what changes — where the PDFs come from, which layout family reads them, and what the mapping has to decide — is on the kind pages: [A City](kinds/city.md), [A County](kinds/county.md), [A School District](kinds/school.md).

## The placeholders in this guide

| Placeholder | What it means | Example |
|---|---|---|
| `<id>` | the government's folder name under `governments/` | `lancaster-city` |
| `<pdf-name>` | the PDF's **file name without the `.pdf` extension**. The scripts call this the file's *stem* — that is the word in some messages — and it is not a second file: the PDF `2026-27 gfb lancaster sd.pdf` has `<pdf-name>` `2026-27 gfb lancaster sd` | `2026-27 gfb lancaster sd` |

Every command below uses those two in place of your own values; the filled-in copy shows the Lancaster value.

## Contents

- [The placeholders in this guide](#the-placeholders-in-this-guide)
- [0. The shape of the engine](#0-the-shape-of-the-engine)
- [1. One-time setup](#1-one-time-setup)
- [Part A — Add a new budget year](#part-a--add-a-new-budget-year)
  - [A1. Put the PDF in `inbox/`](#a1-put-the-pdf-in-inbox)
  - [A2. `read`](#a2-read)
  - [A3. `detect`](#a3-detect)
  - [A4. `review`](#a4-review)
  - [A5. Mark the book reviewed](#a5-mark-the-book-reviewed)
  - [A6. `parse` (or the County's family run)](#a6-parse-or-the-countys-family-run)
  - [A7. Mapping: new funds, departments, codes, income rules](#a7-mapping-new-funds-departments-codes-income-rules)
  - [A8. Tax rates and policy notes](#a8-tax-rates-and-policy-notes)
  - [A9. Build, check, preview](#a9-build-check-preview)
  - [A10. Commit and publish](#a10-commit-and-publish)
- [Part B — Set up a new area](#part-b--set-up-a-new-area)
  - [B1. Decide the shape](#b1-decide-the-shape)
  - [B2. Edit `site.yaml`](#b2-edit-siteyaml)
  - [B3. Make the government folder](#b3-make-the-government-folder)
  - [B4. Fill `government.yaml`](#b4-fill-governmentyaml)
  - [B5. Write the mapping CSVs](#b5-write-the-mapping-csvs)
  - [B6. Write the site's text](#b6-write-the-sites-text)
  - [B7. Run the first PDF through Part A](#b7-run-the-first-pdf-through-part-a)
  - [B8. Tax rates and the site's tax block](#b8-tax-rates-and-the-sites-tax-block)
  - [B9. Build, check, preview](#b9-build-check-preview)
  - [B10. Publish](#b10-publish)
  - [B11. Remove the Lancaster examples](#b11-remove-the-lancaster-examples)
  - [B12. New-area checklist](#b12-new-area-checklist)
- [Part C — The three kinds](#part-c--the-three-kinds)
- [Appendix 1 — Real worked runs](#appendix-1--real-worked-runs)
- [Appendix 2 — What each file is](#appendix-2--what-each-file-is)
- [Appendix 3 — Common failures](#appendix-3--common-failures)
- [Appendix 4 — When the engine needs a code change](#appendix-4--when-the-engine-needs-a-code-change)

---

## 0. The shape of the engine

Each government lives in its own folder and is described by files a person edits. The code names no government, year, fund, department or PDF.

```
governments/<id>/
  government.yaml        names, kind, route, paths, figures shown, features, site words
  books/<pdf-name>.yaml      one per PDF: layout family, pages, columns, status
  mapping/               funds.csv, departments.csv / units.csv, income_rules.csv,
                         income_sources.csv, tax_rates.csv, account_changes.csv, ...
  notes/                 known_issues.csv, corrections, context facts, policy notes
  content/               about.yaml, terms.yaml, calendar.yaml (reader-facing text)
  inbox/                 new PDFs go here
  sources/               PDFs after a successful parse (published at pdf_path)
  review/<pdf-name>/         generated: page text, words, headings, review page, checks
  data/                  generated per-book CSVs (income, spending, staffing, balance)
data/processed/<id>/      generated canonical CSVs the site build reads
web/data/<id>/            generated site JSON (budget, changes, conflicts); not committed
```

**One layout family per PDF kind.** The engine recognises seven families (the first two rows are one family, `lineitem_columns`, with two readings); a new area reuses one:

| Family | Used by | Read by |
|---|---|---|
| `lineitem_columns` + `reading: word_boxes` | Lancaster City books 2022–2026 | `extract_layout.py` |
| `lineitem_columns` + `reading: char_rows` | Lancaster City 2027+ books printed from a spreadsheet | `extract_budget.py` |
| `projection_book` | City multi-year projections | `extract_projections.py` |
| `xposition_rows` | Lancaster County budget books | `extract_county.py` |
| `budget_resolution` | County budget resolutions (one page) | `extract_county_resolutions.py` |
| `variance_rows` | Revenue and Expense Summary reports, one set per fund (County 2027) | `extract_variance.py` |
| `department_blocks` | A budget book of one block per department: a heading, that department's totals, then its Revenues and Expenses tables (the County's 2027 book) | `extract_department_blocks.py` |
| `audited_report` | County audited annual reports (ACFR) | `extract_county_acfr.py` |
| `pde2028` | Any Pennsylvania school district's PDE-2028 form | `extract_pde2028.py` |

**Which figures each kind shows** is a decision in `government.yaml` (`display`):

| Kind | Figures shown | Documents per year |
|---|---|---|
| City | Actual (from the book two years later), Projected (prior year), Proposed and Revised (new year) | one budget book; optionally a projections book |
| County | Budget (one per year, from the newest book); audited Actuals 2023–2025 | budget book + adopting resolution + audited report |
| School District | Budget (one per year, from the newest form) | one PDE-2028 form |

**The commands.** City and School books are read one PDF at a time, so `parse` works:

```bash
python scripts/budget.py read   --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
python scripts/budget.py detect --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
python scripts/budget.py review --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
python scripts/budget.py parse  --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

**County books, resolutions and ACFRs are read as a family**, because the reader compares books with each other. `parse` refuses them and says so; use the same no-subcommand command for one PDF, or `--all` for the whole government:

```bash
python scripts/budget.py --gov lancaster-county "governments/lancaster-county/inbox/County-2027-Budget-Book.pdf"
python scripts/budget.py --gov lancaster-county --all     # books, resolutions, context facts, then ACFRs
```

`budget.py` exits `0` when everything passed, `1` when a check failed and no note explains it, and `2` when it had to infer a config or a PDF could not be read. Treat `1` and `2` as a stop.

## 1. One-time setup

On the machine that runs the pipeline (macOS or Linux):

```bash
git clone https://github.com/richnazzaro/LancasterPA-budget-dashboard.git
cd LancasterPA-budget-dashboard
brew install python@3.12 tesseract          # tesseract only for scanned books
/opt/homebrew/bin/python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Activate the venv (`source .venv/bin/activate`) in every new terminal. Check the install:

```bash
python scripts/validate_config.py
```

```
OK: 60 files valid (28 CSVs, 32 YAML/JSON)
```

If that fails with `ModuleNotFoundError`, the venv is not active. If it fails on `jsonschema` or `yaml`, see [Appendix 3](#appendix-3--common-failures).

The engine reads PDFs (`pdfplumber`, `pypdfium2`) and writes JSON (`PyYAML`, `jsonschema`); it never calls a model or a network service.

---

# Part A — Add a new budget year

The same sequence for every kind; the differences are which PDFs you add and how the book is read. The order matters: `detect` needs the text `read` wrote; `review` needs the draft `detect` wrote; `parse` refuses a draft.

| Step | Command | Writes | You check |
|---|---|---|---|
| 1 | `read` | `review/<pdf-name>/pages_NNN.md`, `words.tsv` | text vs OCR, page count |
| 2 | `detect` | `review/<pdf-name>/headings.csv`, draft `books/<pdf-name>.yaml` | family, year, pages, columns |
| 3 | `review` + `check_review.py` | `review/<pdf-name>/index.html` | the page text is the section the draft says |
| 4 | edit the draft | `books/<pdf-name>.yaml` (`status: reviewed`) | page numbers, columns, maps |
| 5 | `parse` or family run | `data/processed/<id>/*.csv`, `review/<pdf-name>/checks.csv` | `0 UNREVIEWED` |
| 6 | build + check | `web/data/<id>/*.json` | `0 series mismatches` |
| 7 | tax rates, commit, publish | `mapping/tax_rates.csv`, `notes/policy_notes.csv` | the tax page; the live site |

### A1. Put the PDF in `inbox/`

Copy the document under the publisher's name, with spaces if the publisher uses them; the file name becomes the book's name everywhere.

```bash
cp ~/Downloads/<published name>.pdf "governments/<id>/inbox/"
ls governments/<id>/inbox
```

| Kind | What goes in `inbox/` this year |
|---|---|
| City | the new budget book; the amended edition if one replaces it; the new projections book when published |
| County | the new budget book; the adopting resolution; the new audited report |
| School District | the new PDE-2028 form (one per school year) |

Keep each PDF under GitHub's 100 MB file limit. For a City or School book, `parse` moves it from `inbox/` to `sources/` after its checks pass. For a County book, resolution or ACFR the family run does not move it: move it yourself once every check passes (see A6).

### A2. `read`

```bash
python scripts/budget.py read --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

```bash
python scripts/budget.py read --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
```

```
Processed 1 PDF(s):
  25-26 budget.pdf: text source, 33 pages, 5304 words -> .../governments/lancaster-sd/review/25-26 budget
```

The same command on the City's 2027 book (a scratch copy):

```
Processed 1 PDF(s):
  2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26.pdf: text source, 284 pages, 71142 words -> .../review/2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26
```

And on the County's 2026 book:

```
Processed 1 PDF(s):
  County-2026-Budget-Book.pdf: text source, 149 pages, 52905 words -> .../review/County-2026-Budget-Book
```

**Check:** `text source` is normal. `ocr source` means a scan: the numbers are less reliable, so prefer the publisher's text PDF; if only a scan exists, keep it and expect to review every failed total. The page count must match the PDF.

### A3. `detect`

```bash
python scripts/budget.py detect --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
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
  note: the title prints 2025-2026; stored as book_year 2026 (a July-June year is stored as its ending year)
```

City (scratch run on the 2027 book):

```
draft: governments/demo-city/books/2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26.yaml
  entity None, kind budget, budget year 2027, family lineitem_columns, 1 layout(s)
  title 'Proposed 2027 Budget'
  account codes: 1034 distinct, 2919 rows, pattern ^(?:\d{7}|\d{8})\s+\d{6}\b matches 2906/2919; dominant: 7-digit org code, 6 digits object code
  not placed by the mapping: 0 code(s); queue governments/demo-city/review/review_queue.csv: 0 row(s) added
  note: header 'Proposed | 2027 | Budget' on page(s) [1] not understood; ignored. If those pages hold line items, add a layout.
  note: staffing.row ['title', 'bargaining_unit', 'salary', 'count'] has no ft_pt field; check the staffing header
  note: no 'City/County/... of <name>' or '<name> School District' line on the cover; entity not set
```

County (scratch run on the 2026 book):

```
draft: governments/demo-county/books/County-2026-Budget-Book.yaml
  entity 'County of Lancaster, Pennsylvania', kind budget, budget year 2026, family xposition_rows, 1 layout(s)
  title 'County Budget for the Fiscal Year'
  account codes: not read for a xposition_rows book (no org + object code rows); no review-queue rows
  note: line-item reports: 'General Fund- 2025/2026 Budgeted Revenues' pages [[9, 11]]; 'General Fund- 2025/2026 Budgeted Expenditures' pages [[12, 28]]; ...
```

County reports and resolution (scratch runs on the 2027 General Fund reports and Resolution No. 78 of 2026, 2026-12-05):

```
draft: governments/demo-county/books/2027-Budget-Reports-General-Fund.yaml
  entity None, kind budget, budget year 2027, family variance_rows, 0 layout(s)
  title '2027 Budget Reports General Fund (Revenue and Expense Summaries)'
  note: title is the file name and the cover's heading line ('Revenue and Expense Summaries'); reword if you want
  note: fund_titles: General Fund -> General Fund: 2026 in County-2026-Budget-Book.pdf: expense 201,945,901 vs 201,945,911; revenue 192,961,058 vs 192,961,059
  note: url is not printed in the PDF; add it
draft: governments/demo-county/books/County-Resolution-78-of-2026.yaml
  entity None, kind budget, budget year 2027, family budget_resolution, 0 layout(s)
  title "Resolution No. 78 of 2026: the County of Lancaster's proposed 2027 budget"
  note: url, saved_from and copies (reprints of this page in other documents) are not printed on the page; add them by hand
```

**Writes:** `review/<pdf-name>/headings.csv` (the page kinds) and a **draft** book, `books/<pdf-name>.yaml`. A draft is written only where no book YAML exists (or into `--out-dir`); `detect` never overwrites a book.

**Check, in this order:**

1. **Family** — the reader that recognised the layout. City `lineitem_columns`, County `xposition_rows` (the older budget books), `department_blocks` (a book printed one block per department) or `variance_rows` (report PDFs) or `budget_resolution`, School `pde2028`. A family you do not expect means the PDF is not the document the government uses.
2. **Year** — the budget year the draft read from the cover/title. City 2027, County 2026, School 2026 (`2025-26` stored as its ending year).
3. **Entity** — the publisher's own name. `None` is common on a City cover ("Proposed 2027 Budget" names no government); set it from the cover if you want it on the review page, or leave it; the site's name comes from `government.yaml`.
4. **Pages/columns** — open the draft and compare with the PDF. City: each column's `fiscal_year` and `figure` against the printed header (6 columns on 2022–2026, 8 on 2027+ with revised projected/revised proposed); one layout is written as `line_items.columns`, several as `line_items.layouts`; a book printed from a spreadsheet gets `reading: char_rows` and `amount_columns` (check `note_fonts` and the staffing columns, which are not drafted). County: the line-item report pages and the two printed years; for the Revenue and Expense Summary reports (`variance_rows`) also `folder`, the title (the file name and the cover's heading line), `budget_year`, `years`, the report `pages` and `fund_titles` (each printed fund title joined to the fund whose total for the older year it matches; a title the join cannot place is left out and listed), but not `url`; for a budget resolution `resolution`, `budget_year`, `title`, `page` and, for a proposal, `edition`, but not `url`, `saved_from` or `copies`. School: the five `pages` roles (revenue_summary, revenue, spending_summary, spending, balance); a form printed twice is drafted from its **first** printing (the one the reader reads), the other printing listed in the review notes.
5. **Warnings** — a `NOT PLACED` header, a staffing row without `ft_pt`, a missing cover line. Each is a review item, not a failure.

The draft is a proposal. It is normal for a City draft to miss the summary pages or a staffing field; copy those blocks from the previous year's reviewed book YAML (the same government's last book) and check them against the PDF. For a County book, copy `layout`, `department_pages`, `edition` and (for a scan) the `ocr` block from the previous County book, then check the pages.

### A4. `review`

```bash
python scripts/budget.py review --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
open "governments/<id>/review/<pdf-name>/index.html"
```

```bash
python scripts/budget.py review --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
open "governments/lancaster-sd/review/25-26 budget/index.html"
```

```
25-26 budget: /Users/…/governments/lancaster-sd/review/25-26 budget/index.html
```

City scratch run:

```
2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26: /Users/…/governments/demo-city/review/2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26/index.html
```

![The review page: one block per page, with its kind, confidence, headings and a word cloud](onboarding-review.png)

**Check:** read the pages the draft's `pages:` block points at (City: the line-item report pages, staffing pages, summary and fund-balance pages; County: the General Fund and Other Funds revenue/expenditure pages; School: the five roles). The page text must be the section the draft says, and the amounts must be the form's. Low confidence is normal, especially on a form. Garbled text means a bad PDF: stop and fetch it again.

Confirm the page once per PDF:

```bash
python scripts/check_review.py <id> "<pdf-name>"
```

```
OK …/governments/lancaster-sd/review/25-26 budget/index.html: 33 pages, kinds {'narrative': 32, 'summary': 1}, 32 low-confidence, 0 without text file
```

The review page, `headings.csv` and `checks.csv` are committed; the per-page text and `words.tsv` are generated and git-ignored. In a fresh clone run `python scripts/regen_review.py` once before `check_review.py --all` (CI does this; the scanned books are OCR'd on the first run and cached).

### A5. Mark the book reviewed

In `books/<pdf-name>.yaml`:

1. change `status: draft` to `status: reviewed`;
2. delete the `_generated:` key and its indented lines;
3. add a `_reviewed:` line saying what you checked.

```yaml
status: reviewed
_reviewed: Checked entity, book year 2026 and the pages block against the PDF.
```

`parse` refuses a book that still says `draft`:

```
REFUSED: 25-26 budget.pdf: book still carries its generated draft note; parse needs a reviewed book
(set status: reviewed in governments/lancaster-sd/books/25-26 budget.yaml)
```

### A6. `parse` (or the County's family run)

**City and School** — one PDF at a time:

```bash
python scripts/budget.py parse --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

```bash
python scripts/budget.py parse --gov lancaster-sd "governments/lancaster-sd/inbox/25-26 budget.pdf"
```

```
25-26 budget.pdf: 147 line items, 0 positions; checks 61 passed, 0 acknowledged, 0 UNREVIEWED;
  income 38, spending 109, staffing 0, balance 14; checks -> governments/lancaster-sd/review/25-26 budget/checks.csv
  moved to governments/lancaster-sd/sources/25-26 budget.pdf
```

The City's reviewed 2027 book (the committed run, Phase 4) printed **976 line items, 708 positions, 213 checks passed, 1 acknowledged**.

**County** — the book, resolution and audited report are read as a family; `parse` says so:

```
REFUSED: County-2027-Budget-Book.pdf: 'xposition_rows' is read as a family, not one PDF at a time;
run ingest on the government's books instead
```

The County reader expects its PDFs in `sources/` (the book at the top, a resolution in `sources/Resolutions/`, an ACFR in `sources/ACFR/`), because `--all` reads the government's sources folder and the folders its book YAMLs name. After the review, move each PDF there, then run everything:

```bash
mv "governments/lancaster-county/inbox/County-2027-Budget-Book.pdf" governments/lancaster-county/sources/
python scripts/budget.py --gov lancaster-county --all
```

`budget.py --gov <id> --all` ends with the drafters' to-do list. Its last step runs `derive.py --gov <id> --write`, which fills the hand files that a drafter covers (listed in A7 and A8, and in [REFERENCE §6](REFERENCE.md#6-hand-kept-data-files-data)) and prints one section per kind of finding:

- **added**: rows the run appended to a hand file. Read each one and keep or correct it.
- **fill manually**: a blank cell in a row the run added, which the drafter could not fill (for example an org code with two possible units, or a `group` name). Fill it.
- **filled**: blank cells the run filled from the documents. Read them.
- **differs**: a cell you wrote that is not what the documents say. Nothing changes it; keep it, or update it.
- **not produced**: a hand row whose key the documents no longer produce. Check it.

A cell you wrote is never overwritten. Columns a person may leave blank are not listed under "fill manually".

To run one County book on its own, pass its path: `python scripts/budget.py --gov lancaster-county "governments/lancaster-county/sources/County-2027-Budget-Book.pdf"`. Unlike `parse`, the family run does not move a PDF out of `inbox/`; the `mv` above is the move.

The 2026 book's real run printed **1,720 line items**; the 2025 book 1,794 and the 2024 book 1,743. Resolutions print 181 figures with 201 checks; the ACFRs 677 checks. All must pass.

**Writes:**

| Where | What |
|---|---|
| `data/processed/<id>/` | canonical CSVs: `budget_long_*.csv`, `line_items_*.csv`, `validation_*.csv`, `fund_balance_*.csv` and `fund_balance_checks_*.csv` where the book prints a balance |
| `governments/<id>/data/` | `income.csv`, `spending.csv`, `staffing.csv`, `balance.csv` (per-book rows, as printed; local working copies for `budget.py preview`, git-ignored, not used by the site) |
| `review/<pdf-name>/checks.csv` | one row per check: `printed`, `computed`, `max_abs_diff`, `passed`, `acknowledged` |
| `sources/` | the PDF; `parse` moves it out of `inbox/` for a City or School book, and for a County document you move it before the family run |

**Check:** `0 UNREVIEWED`. Open `checks.csv` and read every `passed` column. A `False` row is one of two things:

- **our reader is wrong** — fix the book YAML (page, column, map) and run the step again;
- **the document prints a wrong total** (or leaves a line out) — add a row to `notes/known_issues.csv` with the page, the printed value and the evidence, then run again; the check is acknowledged, not failed.

Never widen the tolerance. A City new year also cross-checks against the previous book; a County new year cross-checks against every book printing the same year.

### A7. Mapping: new funds, departments, codes, income rules

The draft copies the previous book's maps. Anything new in this year's book is review work:

| File | What to add | When | Who fills it |
|---|---|---|---|
| `mapping/funds.csv` | a new fund (its code prefix, name, role, `paid_by`/descriptions) | a new fund appears | you |
| `mapping/departments.csv` (County) | the code and printed name are drafted from the books; you add the group, book section, section page and description id | a new department appears | the drafter, then you |
| `mapping/units.csv` (City, School) | City: the drafter adds each unit from `org_structure.csv`; you set its kind, division and chart page. School: the drafter adds each function the form prints; you set division and descriptions if you want them | a new department, bureau or function | the drafter, then you |
| `mapping/org_structure.csv` (City) | the drafter adds each new 7-digit org code with its fund and printed names; you set its unit where the to-do list says "which unit?" | the City prints a new org code | the drafter, then you |
| `mapping/income_rules.csv` | a row for each revenue line that looks like a transfer or a draw and is not income | a new look-alike line; the parse fails with a message naming it | you |
| `mapping/income_sources.csv` | City: a reader-facing name for a revenue source. School: the drafter adds the form's default names | optional; without rows the form's own groups are used | the drafter (School), otherwise you |
| `notes/known_issues.csv` | a printed error or a documented gap | a check fails for a reason in the document | you |
| `notes/context_facts.csv` (County) | the year's rate, assessed value, balances, grants | a new County year | you |

The build stops on an unmapped City org code; add it to `org_structure.csv`, or let the next `budget.py --all` draft its row and set the unit yourself. A County department with no row still builds under its printed name with a note. `income_rules.csv` is the file that changes most years: a transfer or a draw counted as income distorts the income totals, so the parse fails until a rule row explains it. No drafter writes this file.

Detailed column tables for every mapping file are in [CONFIG.md](CONFIG.md).

### A8. Tax rates and policy notes

None of the four commands reads a tax rate. Most budget books do not print one: the City's 2027 book prints no millage, so the City's rates are typed by hand. The County's rate is in its adopting resolution, and the School District's is on its form's tax page. `budget.py --all` drafts those rows (`derive_tax_rates.py` and `derive_tax_rates_pde2028.py`), so check each row the to-do list names as **differs**, and write the policy note yourself.

`governments/<id>/mapping/tax_rates.csv` — one row per tax and year, the rate in force for that year **before** the budget's change:

| Column | What goes in it |
|---|---|
| `tax` | `real_estate` (mills) or `earned_income` (percent) |
| `year` | the tax year |
| `label` | what the page calls it ("2026", "2026 Budget") |
| `rate`, `unit` | the printed rate; `mills` or `%` |
| `assessed_year` | `real_estate` only: whose assessed values the rate applies to |
| `account` | the budget line the tax is booked to (`org-object`), so a change can attach; empty allowed |
| `source` | `<pdf>#page=N` under `web/pdfs/`, an `https://` address, or `user-provided; …` |
| `evidence` | the exact wording or table row that gives the rate |

Real rows:

```
real_estate,2026,2026,12.64,mills,2026,1000001-400000,https://co.lancaster.pa.us/DocumentCenter/View/19105/2026-County-Municipal-and-2025-2026-School,"County millage table, 2026: ""331-339 Lancaster City 3.201 12.640000 25.4776 41.3186"""
real_estate,2026,2026 Budget,3.201,mills,2026,,County-Resolution-79-of-2025.pdf#page=1,"""TAX RATE ON ASSESSED VALUE OF REAL ESTATE = 3.201 MILLS"""
real_estate,2027,2027,5.71,mills,2027,1000001-400000,user-provided; not printed in the 2027 budget book,"Owner-provided 2027 revenue-neutral rate on the reassessed values"
```

`governments/<id>/notes/policy_notes.csv` — what the newest budget does to a rate, matched by `year` and `account`: `rate_to` is the new rate, or `change_pct` raises the row's rate by that percent (the page marks that one "calculated"). City 2027: `1.10 → 1.30%` on the earned income tax.

Then the settings: `government.yaml` `features.tax_estimate: auto`, and in `site.yaml` the `tax_estimate` block (`this_year`, `next_year`, a `combinations` entry naming the governments whose rates add up for one property, `default.<id>`, and a `lookup` address per assessed year).

`check_dataset.py` validates the rows, cross-checks rates printed elsewhere, and fails if `web/data/tax_rates.json` is stale. It does **not** check coverage: a new year with no rate row passes silently, so add the row when the rate is set.

School specifics: the form's codes are plain (`6111`), not `org-object`, so `account` stays empty and a change cannot attach; its tax year runs July–June, and the homestead/farmstead exclusion applies — settle both, then check the drafted rows ([the School District page, step 10](kinds/school.md#step-10-tax-rates-check-the-drafted-rows)).

### A9. Build, check, preview

```bash
python scripts/build_dataset.py --gov <id>
python scripts/check_dataset.py --gov <id>
```

The build turns the canonical CSVs into `web/data/<id>/{budget,changes,conflicts}.json` and refreshes `web/data/manifest.json`; the check recomputes every figure without importing the build and must end `0 series mismatches`.

A government not listed in `site.yaml` (a new area, or a district you have not published yet) gets no address pages and stays out of `--all`. Send its build to a scratch folder instead:

```bash
python scripts/build_dataset.py --gov <id> --out "$TMPDIR/<id>"
python scripts/check_dataset.py --gov <id> --data "$TMPDIR/<id>"
```

Preview the published site:

```bash
python -m http.server 8765 --directory web
open http://localhost:8765/city/
```

On a fresh clone run the build once first (`python scripts/build_dataset.py --all`, about 2 seconds): `web/data/`, `web/city/`, `web/county/` and `web/404.html` are generated at build time and are not committed, so `web/` has nothing to serve until the build has run.

Check the new year on the summary, Income, What changed and the Reserve/Fund Balance page, in light and dark, at desktop and 375 px.

### A10. Commit and publish

Commit the PDF (now in `sources/`), the book YAML, `data/processed/<id>/` and the review page (`governments/<id>/data/` is git-ignored):

```bash
git add governments/<id>/sources governments/<id>/books governments/<id>/mapping governments/<id>/notes \
        governments/<id>/review data/processed/<id>
git commit -m "Budget year <year>: <government>"
git push
```

Pushing `main` republishes the site (`.github/workflows/pages.yml` builds and checks every government first). An amended edition replaces the old book: see [REBUILD.md](REBUILD.md#an-amended-edition-of-the-current-book).

A new year for a **published** government needs no `site.yaml` change. A new **government** does: see Part B.

---

# Part B — Set up a new area

The goal: your own city, county or school district on your own copy of this project, with your PDFs and your words. Part B gets the folder and settings in place; Part A does the first document.

### B1. Decide the shape

- **One site, one government of each kind.** Addresses are `/city/…`, `/county/…`, `/school/…`; `route` is an enum of those three. A second city would collide on `/city/`, so the engine is built for at most one of each kind per site. To cover another city, run a second copy of the site.
- **Fork or clone.** Fork `richnazzaro/LancasterPA-budget-dashboard` (or clone it) and work in your own repository. You keep the engine, the schemas and the docs; you replace the governments, the PDFs and the site's words.
- **Pick your kind.** `kinds/{city,county,school_district}.yaml` hold the default vocabulary (Council/Commissioners/School Board, Mayor/County Executive/Superintendent, department/function, and the figure words). A government can override a word in its own `government.yaml`, but the kind file is shared.

### B2. Edit `site.yaml`

`site.yaml` is site-wide: title, description, contact, repository, the governments on the site, the default one, and the tax calculator's groupings.

```yaml
title: My Area Budget Dashboard
description: City of Example budget information, straight from its published materials.
contact_email: budget@example.org
repository: https://github.com/<you>/<repo>
default_government: example-city
governments:
  - example-city
```

Then the `tax_estimate` block: `rates: data/tax_rates.json`, the `this_year` and `next_year` the page compares, a `combinations` entry for each set of governments whose rates apply to one property, `default.<id>` for each government's opening view, and a `lookup` address where a reader finds an assessed value. A government with no rates keeps the tax feature off and shows the note.

Validate after editing:

```bash
python scripts/validate_config.py
```

It names the file, the field and what is expected, in plain words.

### B3. Make the government folder

```bash
mkdir -p governments/<id>/{books,mapping,notes,content,inbox,sources}
```

**School District:** copy the template, then fill every `FILL` marker.

```bash
cp -R docs/templates/school_district/. governments/<id>/
```

The template's [README](templates/school_district/README.md) lists every marker and what to put there. `validate_config.py` refuses a marker until it is filled.

**City or County:** copy the template for the kind, then fill every `FILL` marker.

```bash
cp -R docs/templates/city/. governments/<id>/      # or docs/templates/county/.
```

The [City template](templates/city/README.md) and [County template](templates/county/README.md) are neutral: `government.yaml`,
the mapping CSV headers, one primary-fund row, `content/about.yaml` and the `notes/` headers. They contain no Lancaster
fund, department, unit or org-code rows and no book YAMLs, so there is nothing to empty. The README lists the fill order;
the next two steps are the same field table as for a School District.

If you would rather start from a real book, copy **one** `books/<pdf-name>.yaml` from the nearest sibling as a model and
change its values; do not copy the sibling's `mapping/` rows, `sources/`, `data/`, `review/`, or `data/processed/<id>/`.
They are its chart of accounts, PDFs and output, and copying them makes a build that looks right but describes Lancaster.

### B4. Fill `government.yaml`

Every value is data; the schema is in `schemas/government.schema.json` and the field reference in [CONFIG.md](CONFIG.md). The fields that matter first:

| Field | Example (school) | What it does |
|---|---|---|
| `id` | `lancaster-sd` | the folder name under `governments/`; lower case letters, digits, dashes |
| `name` | `School District of Lancaster` | the full name, as the publisher prints it |
| `short_name` | `School District of Lancaster` | the first part of each tab title, the government's row in the tax tables and the Funds and terms cross-links; short of the full name, and never an abbreviation a reader has to decode |
| `kind` | `school_district` | picks the kind's vocabulary; `city`, `county` or `school_district` |
| `route` | `school` | `/school/…`; one government of each kind per site |
| `fiscal_year.start_month` | `7` | 7 for a July–June school year; 1 for a calendar year |
| `fiscal_year.label` | `{start}–{end_short}` | how a year is drawn: 2026–27 |
| `sources_dir`, `pdf_path`, `data_path`, `processed_dir` | `governments/lancaster-sd/sources`, `pdfs/lancaster-sd/`, `data/lancaster-sd/`, `data/processed/lancaster-sd` | where PDFs live, where they are published, where the site data and the canonical CSVs go |
| `display.figures` | see below | which figure is shown for each year |
| `display.measures` | `budget: {label: Budget, columns: [budget]}` | the words and the printed columns behind each figure |
| `display.primary_fund` | `General Fund` | must equal the `role: primary` row of `mapping/funds.csv` |
| `features.*` | `reserve: auto`, `staffing: off`, … | optional pages; `auto` shows a page when its data exists |
| `text.*` | switch label, possessive, description, tagline, footer | the government's own words on the site |

A City's `display` shows Actual/Projected/Proposed/Revised; a County's and a School District's show Budget. A one-measure example (a County or School District):

```yaml
display:
  figures:
    - years: all
      show: [budget]
      note: One Budget figure per year, from the newest book that prints the year.
  measures:
    budget:
      label: Budget
      columns: [budget]
      book: newest_that_prints_the_year
      status: Budget
  primary_fund: General Fund
```

The exact blocks to copy are in the existing governments' `government.yaml` and in CONFIG.md; keep the shape and change the values.

**Paths:** use a subfolder per government (`data/processed/<id>`, `data/<id>/`, `pdfs/<id>/`). Lancaster City predates that convention and uses the roots (`data/processed/`, `data/`, `pdfs/`); a new area should not.

### B5. Write the mapping CSVs

The minimum for a first build:

| File | Minimum | Grows when |
|---|---|---|
| `mapping/funds.csv` | one row with `role: primary` for the main fund | another fund appears |
| `mapping/units.csv` (City, School) or `mapping/departments.csv` (County) | header only; unmapped units show as their own department | you want to group printed units |
| `mapping/org_structure.csv` (City) | header only; `parse` stops on an org code until a row maps it | the first book is parsed |
| `content/org_descriptions.csv` (City) | header only | you want the org chart's "what it does" text on the site |
| `mapping/income_rules.csv` | header only; the parse fails on a look-alike line until a rule explains it | a transfer/draw line appears |
| `mapping/income_sources.csv` | header only; the printed groups are used | you want reader-facing source names |
| `mapping/tax_rates.csv` | header only until a rate is known | you turn the tax page on |

`validate_config.py` checks every CSV against its schema and names the column and row when something is wrong.

### B6. Write the site's text

Reader-facing words live in files, never in `app.js`:

- `content/about.yaml` — the About page (sections keyed by topic; `{0}`, `{1}` slots are filled from the data).
- `content/terms.yaml` — the Funds and terms page (definitions, figure words, what is left out).
- `content/calendar.yaml` — the budget calendar (optional; without it the nav item is hidden).
- `kinds/<kind>.yaml` — the shared vocabulary (Council, Mayor, department/function, figures).
- `government.yaml` `text:` — the government's own switch label, possessive, description, tagline, footer.

A missing optional content file leaves its page out; the site's own words still come from the kind.

### B7. Run the first PDF through Part A

Put your first PDF in `governments/<id>/inbox/` and follow [Part A](#part-a--add-a-new-budget-year) from `read` to `parse`. The first book of a new area has no previous book, so its draft has no maps to copy: every fund and department it finds is a review placeholder. Fill `funds.csv` and the department/unit CSV from the printed budget during [A7](#a7-mapping-new-funds-departments-codes-income-rules), then run the parse again.

Expect the first build of a new area to stop on:

- an unmapped fund or department (add the row);
- an income look-alike (add an `income_rules.csv` row with the book's evidence);
- a check that fails because the document prints a wrong total (record it in `known_issues.csv` with the page and value).

### B8. Tax rates and the site's tax block

Follow [A8](#a8-tax-rates-and-policy-notes), then set `features.tax_estimate: auto` and fill the `site.yaml` `tax_estimate` block. With one government, `combinations` has one entry (its id) and `default.<id>` points at it. A school district's tax year and homestead exclusion need settling before its rates are trustworthy.

### B9. Build, check, preview

```bash
python scripts/build_dataset.py --gov <id>
python scripts/check_dataset.py --gov <id>
```

Then list the government in `site.yaml` and run the whole site:

```bash
python scripts/build_dataset.py --all
python scripts/check_dataset.py --all
python -m http.server 8765 --directory web
open http://localhost:8765/
```

The build writes `web/data/<id>/` and, because the government is now listed, the address pages under `web/<route>/`. Both are generated at build time and are not committed: commit the CSVs and config under `data/processed/<id>/` and `governments/<id>/`, and the build regenerates them.

### B10. Publish

1. Push the repository to GitHub.
2. **Settings → Pages → Build and deployment → Source: GitHub Actions.**
3. Every push to `main` runs `.github/workflows/pages.yml`: it validates the config, runs the portability check, builds and checks every government (the City, the County and the School District), copies `web/` with the PDFs in place of the `pdfs` link, and publishes.
4. Custom domain (optional): add the DNS record, enter it under **Settings → Pages → Custom domain**, wait for the certificate, then tick **Enforce HTTPS**. The domain is stored in Pages settings; no `CNAME` file.

The PDFs are published at `<site>/pdfs/<id>/…` if you set `pdf_path` that way and point `web/pdfs` at your government's `sources/` folder. In this repository `web/pdfs` is a symlink; `cp -RL` in the workflow follows it.

### B11. Remove the Lancaster examples

For a site that is only your area, delete the example governments and their output so nothing stale can be built or published:

```bash
git rm -r governments/lancaster-city governments/lancaster-county governments/lancaster-sd
git rm -r data/processed/county data/processed/lancaster-sd data/processed/*.csv
rm -rf web/data web/city web/county web/school web/404.html   # generated output: not tracked, so not `git rm`
```

The City's canonical CSVs sit in the root of `data/processed/` (its older convention); `data/processed/*.csv` removes them. Then:

- edit `site.yaml` to list only your government(s) and set `default_government`;
- recreate `web/pdfs` as a symlink to your government's `sources/` (`ln -sfn ../../governments/<id>/sources web/pdfs`);
- rebuild (`build_dataset.py --all`) and check (`check_dataset.py --all`); the manifest and address pages are regenerated for your site;
- replace the site description and contact details in `site.yaml`;
- update `README.md` for your site (the visitor-facing page).

If you keep the Lancaster examples as reference, remove them from `site.yaml` `governments`; `--all` and the site then ignore them, and they stay as documentation.

### B12. New-area checklist

- [ ] `site.yaml`: title, description, contact, repository, governments, default, tax block
- [ ] `governments/<id>/government.yaml`: id, names, kind, route, fiscal year, paths, figures, features, words
- [ ] `mapping/funds.csv` with one `role: primary`
- [ ] mapping CSVs for departments/units, income rules, income sources, tax rates
- [ ] `content/about.yaml` (and terms/calendar if you want them)
- [ ] first PDF in `inbox/`, through Part A, `0 UNREVIEWED`
- [ ] `build_dataset.py --gov <id>` + `check_dataset.py --gov <id>` → `0 series mismatches`
- [ ] listed in `site.yaml`, `--all` passes
- [ ] previewed at desktop and 375 px, light and dark
- [ ] Pages workflow green; live URL opens; a number links to its PDF page

---

## Part C — The three kinds

Parts A and B are the same for every kind. These pages cover only the differences, with one worked example each:

- **[A City](kinds/city.md)** — one line-item book per year, a projections book, the org chart, staffing, and the 6% Home Rule charter test.
- **[A County](kinds/county.md)** — a family of documents (books, resolutions, ACFRs and the 2027 summary reports), letter groups, millage and the fund balance, and neither staffing nor projections.
- **[A School District](kinds/school.md)** — Pennsylvania's PDE-2028 form, function and object codes, a July–June year, millage and the homestead exclusion, and the hidden site.

Adding a year to a government already on the site? Read Part A, then its kind page. Standing up a new area? Read Part B first. If your kind is not on this list, start from Part B's shape and reuse the closest layout family.

## Appendix 1 — Real worked runs

Every figure below was printed by a run, not estimated.

| | City of Lancaster, 2027 book | County of Lancaster, 2026 book | School District of Lancaster, 2025-26 form |
|---|---|---|---|
| `read` | text, 284 pages, 71,142 words | text, 149 pages, 52,905 words | text, 33 pages, 5,304 words |
| `detect` | family `lineitem_columns`, 8 columns, 1,034 account codes, 179 line-item pages, 46 staffing pages | family `xposition_rows`, years 2025/2026, 84 line-item pages | family `pde2028`, book year 2026, 5 page roles |
| `review` | 276 page blocks: 179 line items, 46 staffing, 2 summary, 1 balance, 48 narrative | book YAML carries the pages; the review page classes the pages as narrative | 33 blocks: 32 narrative, 1 summary, 0 without text |
| parse/family run | 976 line items, 708 positions, 213 checks + 1 acknowledged (the committed run) | 1,720 line items; resolutions 181 figures/201 checks; ACFRs 677 checks | 147 line items, 61 checks, 0 unreviewed |
| build/check | `0 series mismatches` | `0 series mismatches` | `0 series mismatches` |

The City read/detect/review numbers and the County numbers were reproduced on scratch copies on 2026-11-30. The school numbers are the district's committed 2025-26 form; its 2026-27 form printed 31 pages, 145 line items and 61 checks.

## Appendix 2 — What each file is

| File/folder | Generated? | Edited by | Purpose |
|---|---|---|---|
| `site.yaml` | no | site owner | site name, contact, repository, governments, tax groupings |
| `kinds/<kind>.yaml` | no | rarely | shared vocabulary for a government kind |
| `governments/<id>/government.yaml` | no | the area's maintainer | names, route, paths, figures, features, words |
| `governments/<id>/books/<pdf-name>.yaml` | draft by `detect` | reviewer | how to read one PDF |
| `governments/<id>/mapping/*.csv` | no | reviewer; the drafters fill some (REFERENCE §6) | funds, units/departments, income rules, sources, tax rates |
| `data/processed/<id>/derived/*.csv` | yes | `derive.py` (run by `budget.py --all`) | each drafter's proposal, committed; never edited by hand |
| `governments/<id>/notes/*.csv` | no | reviewer | printed errors, corrections, context facts, policy notes |
| `governments/<id>/content/*.yaml` | no | reviewer | About, terms, calendar text |
| `governments/<id>/inbox/`, `sources/` | no | reviewer | PDFs before and after a successful parse |
| `governments/<id>/review/<pdf-name>/` | yes | `read`/`detect`/`review`/`parse` | review page, headings and checks (committed); page text and words (generated, not committed — run `scripts/regen_review.py`) |
| `governments/<id>/data/*.csv` | yes | `parse` | per-book rows as printed; git-ignored, read only by `budget.py preview` |
| `data/processed/<id>/*.csv` | yes | `parse`/family run | canonical CSVs the build reads |
| `web/data/<id>/*.json` | yes | `build_dataset.py` | the site's data (not committed; rebuilt at build time) |
| `web/data/manifest.json` | yes | `manifest.py` | the only file the site reads (not committed) |
| `web/<route>/…/index.html`, `web/404.html` | yes | `build_pages.py` | one page per address (not committed) |
| `web/sitemap.xml`, `web/robots.txt` | yes | `build_pages.py` | every address in a sitemap, absolute under `site.yaml` `url`, and a robots.txt pointing at it (not committed) |
| `docs/CONFIG.md` | yes | `scripts/docs_config.py` | every field, from the schemas |

## Appendix 3 — Common failures

| Message | What it means | What to do |
|---|---|---|
| `REFUSED: … generated draft note` | the book is still a draft | set `status: reviewed`, delete `_generated` |
| `REFUSED: … 'xposition_rows' is read as a family` | County book given to `parse` | use `budget.py --gov <id> "<pdf>"` or `--all` |
| `… UNREVIEWED` in the parse line | a check failed and no note explains it | open `checks.csv`, find the `False` row, fix the book or record a `known_issues.csv` note |
| `ocr source` from `read` | the PDF is a scan | prefer a text copy; if none, review every failed total |
| `family …` not recognised | the PDF is not the document this government uses | check that you downloaded the right file |
| `budget year` differs from the cover | the draft read the wrong year | correct `book_year` in the draft and say why in `_review_notes` |
| `configuration error: … field id: … is not in the expected form` | an `id` or `route` has characters the schema does not allow | lower case letters, digits and dashes; `route` is `city`, `county` or `school` |
| `ModuleNotFoundError: No module named '…'` | the venv is not active | `source .venv/bin/activate` |
| `govconfig: rpds.rpds is not installed` | a shell `PYTHONPATH` shadows the venv | run `env -u PYTHONPATH python …` or `unset PYTHONPATH` |
| `FAIL page for an address the site no longer has` | a stale generated page | rerun `build_dataset.py --all` |
| `two … books for <year>` | duplicate book YAMLs for one year in a family that takes one document per year (a resolution, an audited report) | keep one, or set the correct `budget_year` / `fiscal_year`. A budget book year printed as several files (one per section) is allowed: give each file its own YAML with the same `book_year` |

## Appendix 4 — When the engine needs a code change

A new **government** or a new **year** never needs code: it needs a folder, a book YAML and mapping rows. A new **layout family** does: a publisher's book whose layout no existing family recognises needs one new reader (and its signature in `detect_columns.py`), once for every government that uses that layout. That is the one accepted engine change in the plan; everything else is files.

Two known limits, by design: `route` allows one government of each kind per site; and `check_dataset.py` does not yet fail when a new budget year has no tax-rate row, so add the row when the rate is set.
