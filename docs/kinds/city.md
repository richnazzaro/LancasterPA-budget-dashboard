# A City

This is the City kind page. The shared pipeline is [ONBOARDING.md](../ONBOARDING.md) Part A (a new budget year) and Part B (a new area); this page covers what only a City has. Lancaster City is the worked example, and its files are the ones the commands below name.

## What a City publishes

One budget book per year, and sometimes a projections book:

| Document | What it is | How it is read |
|---|---|---|
| Budget book, 2022–2026 | the City's adopted book, printed as a table per page | `lineitem_columns` + `reading: word_boxes`; the 2026 book is a scan, so it goes through OCR first |
| Budget book, 2027+ | the City's book printed from a spreadsheet (Proposed, Revised, Amended, Adopted) | `lineitem_columns` + `reading: char_rows` |
| Projections book | 2028–2029 and later, made with the newest budget | `projection_book`, read by `extract_projections.py` |
| Org chart and unit descriptions | not budget books; used for the org pages and "What does this department do?" | `extract_org_descriptions.py` (only when the descriptions PDF changes) |

A City book is a line-item book: every line has a 7–8 digit org code and a 6-digit object code, and the site can show it at department, bureau and line level. The 2026 book is a scanned photocopy; prefer a text PDF when the City publishes one. The 2027 book (the 11/19/2026 amended Revised book) is the current example.

## The figures a City shows

`government.yaml` `display` sets them:

- **Proposed and Revised** for the newest year (2027), from the newest book's columns.
- **Projected** for the prior year (2026), from the revision the book prints.
- **Actual** for past years, from the book printed two years later. This is the book's Actual, not an audited figure. The annual audit report's General Fund schedule is shown beside it, never in its place (`features.audited`; see "The audit report" below).
- **Projection** for years after the newest, from the projections book; never a selectable year.
- **Adopted** and **Amended** are selectable when a book prints those columns.

## The audit report

The City's annual financial statements (`COL-Financial-Statements-<year>.pdf` in `governments/lancaster-city/sources/`) are read for three things: the General Fund's Budgetary Comparison Schedule (two pages: sources, then uses), the General Fund column of the governmental funds balance sheet, and the same column of the governmental funds statement of revenues, expenditures and changes in fund balance. The reader is `scripts/extract_county_acfr.py` (layout family `audited_report`).

To add a year:

1. Put the PDF in `governments/lancaster-city/sources/`.
2. Copy the newest `governments/lancaster-city/books/COL-Financial-Statements-<year>.yaml` and change `source_doc`, `title`, `fiscal_year`, `url`, `downloaded`, `pdf_pages` and the four page numbers (`page` = sources page, `uses_page`, `balance_sheet_page`, `fund_statement_page`; PDF page numbers).
3. `python scripts/budget.py --gov lancaster-city --all`: every check must pass.
4. `python scripts/crosscheck_audit.py --gov lancaster-city`: any bureau line it reports as unmapped needs a row in `mapping/audit_lines.csv` (the book org codes the line covers, and the arithmetic in `evidence`).
5. `python scripts/build_dataset.py --all` and `python scripts/check_dataset.py --all`.

The schedule is Required Supplementary Information: the auditor applies limited procedures and gives no opinion on it, so the site labels it "Audit report". The balance-sheet figures are covered by the opinion and are labelled "Audited". Both labels and the notes are `display.audited` in `government.yaml`.

## Run the pipeline

For a new City book, the shared steps A1–A6 in [ONBOARDING.md](../ONBOARDING.md) are unchanged:

```bash
python scripts/budget.py read   --gov lancaster-city "governments/lancaster-city/inbox/<pdf-name>.pdf"
python scripts/budget.py detect --gov lancaster-city "governments/lancaster-city/inbox/<pdf-name>.pdf"
python scripts/budget.py review --gov lancaster-city "governments/lancaster-city/inbox/<pdf-name>.pdf"
python scripts/budget.py parse  --gov lancaster-city "governments/lancaster-city/inbox/<pdf-name>.pdf"
```

The 2027 book's real run: read **284 pages, 71,142 words**; detect `family lineitem_columns`, budget year 2027, account pattern `^(?:\d{7}|\d{8})\s+\d{6}\b` matching 2,906 of 2,919 rows; parse **976 line items, 708 positions, 213 checks passed, 1 acknowledged**.

For a whole rebuild, one command reads every PDF in `governments/lancaster-city/sources/`:

```bash
python scripts/budget.py --gov lancaster-city --all
```

`--all` includes the projections book, which goes through its own extractor, and skips the org chart and descriptions PDFs. Its projection report reads `cross-check vs 2027 Revised: both 953, only_2027 23` in the committed run. The org descriptions are rewritten separately, and only when the PDF changes:

```bash
python scripts/extract_org_descriptions.py
```

## Mapping and site text

| File | What it decides |
|---|---|
| `mapping/org_structure.csv`, `mapping/units.csv` | the department and bureau tree, and where each org code sits |
| `mapping/funds.csv`, `mapping/income_rules.csv`, `mapping/income_sources.csv` | funds, which revenue accounts are not income, and the 18 named income sources |
| `mapping/tax_rates.csv` | the property and earned-income rates, with a page or a `user-provided` note |
| `notes/policy_notes.csv` | what the newest budget does to a rate (the tile wording) |
| `notes/line_notes.csv` | a sourced note about one line in one year |
| `notes/staffing_corrections.csv` | staffing rows the book prints badly |
| `content/rules/tax_limit.yaml`, `content/rules/tax_limit_lines.csv` | which General Fund lines count as tax revenue for the charter limit |
| `content/org_descriptions.csv` | one description per department/bureau (39 rows; from the descriptions PDF) |
| `content/calendar.yaml` | the charter and capital steps on the budget calendar |

The drafters fill some of these from the books' line items on every `python scripts/budget.py --gov lancaster-city --all`: `mapping/org_structure.csv` (each org code's fund and printed names), `mapping/units.csv` (each unit the org structure names), and `notes/sign_corrections.csv` (each minus sign the printed totals prove). The to-do list names every org code it could not place, and every unit you still have to set. The names, kinds, divisions and the income rules are yours; `mapping/tax_rates.csv` and `notes/policy_notes.csv` are typed by hand.

Positions are read from the book's staffing schedules; there is no hand-kept positions file. Staffing, projections, the 6% test, income sources, unit descriptions, the reserve curve and the calendar are all `auto` features in `government.yaml`, so they switch on from the data and the files above.

## Tax and the 6% charter limit

Two things are City-only:

- **The 6% tax revenue limit** (Home Rule Charter § 8.08). `scripts/tax_limit.py` runs in the build, tests every budget made under the charter (2025–2027) against the same book's projection for the year before, and writes `budget.json` `tax_limit`. `check_dataset.py` recomputes every test. A budget over the limit gets the "Exceeds the 6% tax revenue limit" flag and the Council-waiver wording; within it, one muted line. The test table is on *How the City budget is made*.
- **The rates themselves**. The City's book prints no millage. The 2027 Revised rate, 5.71 mills, is owner-provided on the reassessed values; 2026's 12.64 mills is on the old values; the EIT moves 1.10% → 1.30%. Each row in `mapping/tax_rates.csv` carries its source or the `user-provided` note, and `notes/policy_notes.csv` supplies the "what changed" wording.

## Build, check, preview

```bash
python scripts/build_dataset.py --all
python scripts/check_dataset.py --all
python -m http.server 8765 --directory web
```

`--all` builds the City and the County; the City check must end **"0 series mismatches"** and the run **"--all: 2 government(s) passed"**. The City is the default government, so it opens at `/`. A City-only build is `python scripts/build_dataset.py --gov lancaster-city`.

## What not to expect

- **Audited Actuals.** The City's Actual is from a later budget book; the ACFR is not in the site yet.
- **A rate printed in the book.** The millage and the EIT rate are hand-kept, and the 2027 rate is owner-provided.
- **Line-level history for a proposed year not yet in a book.** The site can show a line's history only when the year's book prints the line.
- **Positions for years the books do not print a staffing schedule for.**
