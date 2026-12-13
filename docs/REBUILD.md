# Rebuilding everything by hand

One ordered path from a fresh copy of the repository to the published site, for the **City of Lancaster**, the **County of Lancaster** and the **School District of Lancaster**: every CSV in `data/processed/`, `data/processed/county/` and `data/processed/lancaster-sd/`, every JSON file in `web/data/`, `web/data/county/` and `web/data/lancaster-sd/`, a local preview, and the live site. Nothing here needs Claude or any other assistant. For what each step does in detail, see [ONBOARDING.md](ONBOARDING.md); for what each page shows, [SITE.md](SITE.md); for every setting and label on the site, [REFERENCE.md](REFERENCE.md).

Commands run from the repository root on macOS (Linux works the same way with its own package manager). After step 2, every `python` below is the project's Python 3.12, from the activated `.venv`.

**Testing:** a fresh clone was rebuilt from the PDFs on 2026-12-04 (the H1 test). Every publish-workflow gate exited 0, and `check_dataset.py --all` ended `0 series mismatches` for the three governments. That run found two faults, both fixed since: the County's extraction (`budget.py --gov lancaster-county --all`) exited 1 on eight 2027 summary-total checks (the resolution check now runs once per year, one total per fund and side), and `fund_balance_crossbook.csv` was written without a header when no pair matched. On 2026-12-05 the County extraction was re-run with an empty OCR cache: exit 0, every County 2024 check passed, and its outputs were byte-identical to the committed files. The paths below follow the current layout.

## 1. What you need

| Tool | Used for | How to get it |
|---|---|---|
| git | the repository | Xcode command-line tools (`xcode-select --install`) or git-scm.com |
| Python 3.12 | the pipeline and the publish workflow | `brew install python@3.12`, which installs `/opt/homebrew/bin/python3.12` (or python.org). The macOS system `python3` is 3.9 and cannot install the pinned, security-patched packages in `requirements.txt`, and 3.13 and newer are not supported by them either. |
| Tesseract | OCR of the two scanned books (the City's 2026 book and the County's 2024 book) | `brew install tesseract` (tested with 5.5.4) |
| A web browser | the local preview | any |
| A GitHub account | publishing (optional) | github.com |

## 2. Get the repository and set up Python

```bash
git clone https://github.com/richnazzaro/LancasterPA-budget-dashboard.git
cd LancasterPA-budget-dashboard
brew install tesseract
/opt/homebrew/bin/python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python --version        # must print Python 3.12.x
```

Activate the venv again (`source .venv/bin/activate`) in every new terminal before the steps below.

### The source PDFs

`governments/lancaster-city/sources/` comes with the clone. It holds every City source book:

| File | Year | Text or scanned |
|---|---|---|
| `2022-City-of-Lancaster-Adopted-Budget-122121.pdf` | 2022 | text |
| `2023-City-of-Lancaster-ADOPTED-Budget-122022.pdf` | 2023 | text |
| `2024-Adopted-Budget.pdf` | 2024 | text |
| `City-of-Lancaster-Adopted-2025-Budget.pdf` | 2025 | text |
| `2026-Adopted-Budget-2026.pdf` | 2026 | scanned (OCR) |
| `2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26.pdf` | 2027 | text (the 11/19/2026 amended Revised book) |
| `2028-2029-Budget-Projections.pdf` | 2028 and 2029 projections (made with the 2027 budget) | text; its own extractor, not a budget book |
| `2027 Org Chart.pdf`, `Org Descriptions 2027.pdf` | org chart and unit descriptions | text; not budget books |
| `2027-Revised-Budget-Overview.pdf` | the City's 2027 Revised Budget Overview deck (Nov 17, 2026) | text; not a budget book, cited only for the revenue-neutral 5.71-mill rate (page 2) in `mapping/tax_rates.csv` |

`governments/lancaster-county/sources/` also comes with the clone (99 MB, every file under GitHub's 100 MB limit). If a file is ever missing, download it from the source below and save it under exactly the name in the table; the book YAMLs are keyed by these names, and the books are byte-identical to the County's own downloads.

| File | Year | Text or scanned | Where it comes from |
|---|---|---|---|
| `governments/lancaster-county/sources/County-2024-Budget-Book.pdf` | 2024 (also prints the 2023 budget) | scanned photocopy (OCR) | <https://www.lancastercountypa.gov/DocumentCenter/View/16123/Lancaster-County-Budget-Book-2024> |
| `governments/lancaster-county/sources/County-2025-Budget-Book.pdf` | 2025 (also prints the 2024 budget) | text | the County's budget index, <https://lancastercountypa.gov/591/Budget-Financial-Information> ("Budget Book 2025"; the County's own file name is in `governments/lancaster-county/books/County-2025-Budget-Book.yaml`) |
| `governments/lancaster-county/sources/County-2026-Budget-Book.pdf` | 2026 (also prints the 2025 budget) | text | <https://www.lancastercountypa.gov/DocumentCenter/View/18342/Lancaster-County-Budget-Book-2026> (adopted Dec 24, 2025, Resolution 79 of 2025) |
| `governments/lancaster-county/sources/ACFR/County-ACFR-2023.pdf` | 2023 audited annual report | text | <https://lancastercountypa.gov/ArchiveCenter/ViewFile/Item/3395> (archive page: `Archive.aspx?ADID=3395`) |
| `governments/lancaster-county/sources/ACFR/County-ACFR-2024.pdf` | 2024 audited annual report | text | <https://lancastercountypa.gov/ArchiveCenter/ViewFile/Item/3399> |
| `governments/lancaster-county/sources/ACFR/County-ACFR-2025.pdf` | 2025 audited annual report | text | <https://lancastercountypa.gov/ArchiveCenter/ViewFile/Item/3414> |
| `governments/lancaster-county/sources/Resolutions/County-Resolution-91-of-2023.pdf` | 2024 budget resolution (one page) | text | <https://lancastercountypa.gov/DocumentCenter/View/16142/Resolution-No-91-of-2023> (the County's file name: `Resolution No. 91 of 2023- FINAL 2024 BUDGET.pdf`) |
| `governments/lancaster-county/sources/Resolutions/County-Resolution-83-of-2024.pdf` | 2025 budget resolution (one page; also reprinted on p3 of the 2025 book) | text | <https://lancastercountypa.gov/DocumentCenter/View/17144/Resolution-No-83-of-2024> (the County's file name: `Resolution No. 83 of 2024_202412111412040001.pdf`) |
| `governments/lancaster-county/sources/County-2026-Budget-Presentation.pdf` | the County's 2026 budget presentation (21 slides = 21 pages); used only for the context facts, never as a primary source | slides | the County publishes it at <https://www.co.lancaster.pa.us/591/Budget-Financial-Information> (slide 21). The County's file is a pptx named `2026 Budget Presentation_202512180856433056.pptx`; this PDF was made from it with `soffice --headless --convert-to pdf` (LibreOffice) and saved under the clean name |
| `governments/lancaster-county/sources/Resolutions/County-Resolution-79-of-2025.pdf` | 2026 budget resolution (one page) | text | <https://lancastercountypa.gov/DocumentCenter/View/18652/Resolution-No-79-of-2025> (the County's file name: `Resolution No. 79 of 2025.pdf`) |

The `Archive.aspx?ADID=` addresses return an HTML page; the PDF itself is at the `ViewFile/Item/<ADID>` address. Each `governments/lancaster-county/books/County-ACFR-<year>.yaml` records both addresses and the schedule pages; each `governments/lancaster-county/books/County-Resolution-<number>-of-<year>.yaml` (keyed by its `budget_year`) records a resolution's address, the County's file name and any reprint in a book. The 2023 budget's resolution (Res 109 of 2022, <https://lancastercountypa.gov/DocumentCenter/View/14688/Resolution-No-109-of-2022>) is not used, so 2023 has no Budget balance. The County is a separate entity from the City: its books, configs, CSVs and web data all live in `county/` subfolders, and `governments/lancaster-city/sources/county` is a symlink to `governments/lancaster-county/sources` so that the site's `pdfs/county/` links resolve.

Each budget book has a book YAML in `governments/<government>/books/` with the same name (`.yaml`). If you start from the PDFs alone, `budget.py detect` writes a first draft of the book YAML for you to review (exit status 2, below).

## 3. Extract and validate the City books

```bash
python scripts/budget.py --gov lancaster-city --all
```

`--all` reads every PDF in `governments/lancaster-city/sources/`: the six budget books (2022–2027) **and** the 2028–2029 projections book. It skips the org chart and descriptions PDFs, and it does not touch the County (step 4).

For each budget book this detects text or scan, runs OCR where needed, extracts every line item, staffing row and the Fund Balance page, checks every printed total, and cross-checks the book against its neighbours. It prints one short report per book.

- **Warnings:** lines such as `Cannot set gray non-stroke color` come from the PDF library reading the 2027 book and are harmless.
- **Time:** the text books take seconds each. The scanned 2026 book takes a minute or more the first time (OCR at 300 DPI); the result is cached in `data/ocr_cache/` (not committed), so later runs are fast.
- **Exit status 0:** every check passed or is a reviewed source error in `governments/lancaster-city/notes/known_issues.csv`.
- **Exit status 1:** a check failed and has not been reviewed. Fix the cause; see "When a check fails" below.
- **Exit status 2:** a config was inferred (review it, delete its `_generated` key, run again) or a PDF could not be read.

Run one book at a time with `python scripts/budget.py --gov lancaster-city "governments/lancaster-city/sources/<file>.pdf"`.

### The 2028–2029 projections book

The projections book (`governments/lancaster-city/books/2028-2029-Budget-Projections.yaml`, `"kind": "projection"`) goes through `scripts/extract_projections.py`. Its report line reads `projections book (doc_type 'projection'): cross-check vs 2027 Revised: both 953, only_2027 23`: every projection line matched to a 2027 Revised line, and 23 lines printed only in the 2027 book (listed in `crosscheck_projection_*.csv`). It has no Fund Balance page and no neighbouring-book cross-check.

### Org descriptions (only when the descriptions PDF changes)

```bash
python scripts/extract_org_descriptions.py
```

This rewrites `governments/lancaster-city/content/org_descriptions.csv` from `Org Descriptions 2027.pdf`. The committed file is already current, so a plain rebuild skips it.

## 4. Extract and validate the County books, resolutions and audited reports

```bash
python scripts/budget.py --gov lancaster-county --all     # the old name, python scripts/ingest.py --county, does the same
```

`budget.py --gov lancaster-county --all` runs five things, in this order (`AFTER_BOOKS` in `scripts/ingest.py`: one reader per layout family), and exits 0 only when all pass:
1. **the budget books only:** every PDF in `governments/lancaster-county/sources/` that has a book YAML in `governments/lancaster-county/books/` with `layout_family: xposition_rows` (the three books). The budget presentation in the same folder is named in `government.yaml` `context.presentation`, has no book YAML and is skipped here;
2. **the budget resolutions** in `governments/lancaster-county/sources/Resolutions/` (`extract_county_resolutions.py`);
3. **the context facts** in `governments/lancaster-county/notes/context_facts.csv`, each checked against the page it cites (`verify_county_context.py`);
4. **the Revenue and Expense Summary reports** in `governments/lancaster-county/sources/Reports/` (`extract_variance.py`), the 2027 reports the County printed from OpenBook;
5. **the audited annual reports** in `governments/lancaster-county/sources/ACFR/` (`extract_county_acfr.py`).

`extract_county_acfr.py` runs as the last step of the same command; on its own, `python scripts/extract_county_acfr.py`.

- **`budget.py --gov lancaster-county --all`** extracts every budget book in `governments/lancaster-county/sources/` (each PDF with an `xposition_rows` book YAML in `governments/lancaster-county/books/`; the budget presentation has none and is skipped) with `scripts/extract_county.py` (not the City extractor), checks every printed department, fund and by-account total, then compares each pair of County books that print the same year line by line (`data/processed/county/crosscheck_*.csv`). Then it runs `scripts/extract_county_resolutions.py` on the budget resolutions, `scripts/verify_county_context.py` on the context facts, `scripts/extract_variance.py` on the summary reports and `scripts/extract_county_acfr.py` on the audited reports, in that order (all below). Output goes to `data/processed/county/`. Exit status as above: 0 when every check passes, 1 when one fails.
- **`extract_county_resolutions.py`** (also run by `budget.py --gov lancaster-county --all`; on its own, `python scripts/extract_county_resolutions.py`) reads every printed figure of each budget resolution in `governments/lancaster-county/sources/Resolutions/` (General Fund, Other Funds and Total columns: receipts, fund balance available, expenditures, fund balance remaining, the tax rate and assessed value, and footnotes; the 2027 proposed resolution is read the same way, and one resolution book per budget year means the adopted one replaces it) into `data/processed/county/resolutions_county.csv`, and its 245 checks into `validation_resolutions_county.csv`: lines add to printed totals in every column, General Fund + Other Funds = Total, start + receipts − expenditures = remaining, the planned draw = expenditures − receipts, the General Fund totals match every book's printed Grand Totals for the year, and the 2025 book's reprint of Res 83 matches figure for figure. The text layer splits amounts (`$ 1 42,786,672`), so amounts are rebuilt by position, as in `county_rows.py`. It runs after the books because it reads their validation files.
- **`extract_department_blocks.py`** (also run by `budget.py --gov lancaster-county --all`) reads a book printed one block per department (`layout_family: department_blocks`, the County's 2027 book). Each block opens with a heading line (`A - A1111 - Commissioners' Office`), the director, the year's revenue and expense totals and then two tables — Revenues and Expenses — of account lines in the two-year columns (`2026 Budget | 2027 Budget | Variance | % Change`), the column header repeating on every continuation page and long account names wrapping onto a second line. A special fund's block prints `General Fund` in that heading whatever fund it sits in, so the fund comes from the block's position under its fund's summary pages. Rows go to `data/processed/county/budget_long_County-2027-Budget-Book.csv` (and `line_items_…csv`, the wide form the build and the cross-book comparison read); the checks to `validation_…csv`: every block's rows add to its own Grand Total in both years, that Grand Total is the total the block's heading prints, and each fund's blocks add up to the fund summary's printed total. The book's own `2026 Budget` column is compared with the 2026 book line by line (`crosscheck_2026_…_vs_County-2027-Budget-Book.csv`) and the differences reported, not failed — the newest book wins.
- **`extract_variance.py`** (also run by `budget.py --gov lancaster-county --all`; on its own, `python scripts/extract_variance.py`) reads the Revenue and Expense Summary reports (`layout_family: variance_rows`, the 2027 PDFs printed from OpenBook). Each fund prints four reports: revenue and expense by department account (A1111, B1117, …) and revenue and expense by object account (6100 Taxes, 6111 Real Estate, …), each with the two budget years, their variance and the % change. Rows go to `data/processed/county/summaries_county.csv` (department, group and account levels, tagged in `level`; each account row carries the `category` its code's group names, the same grouping the books use) and the checks to `validation_summaries_county.csv`: department rows, object groups and each group's children add to the printed Grand Total; the variance and % change columns agree with the two amounts; and the budget-year totals agree with the resolution. Each fund's older-year totals against the books printing that year are written to `crosscheck_<year>_<book>_vs_<report>.csv` and reported, not failed (a newer book may restate the year; the site shows the newest book printing it). It runs after the resolutions and books because it reads their output. The reports print no department × account pairing: an account belongs to its fund, not to a department.
- **The 2024 book is a scanned photocopy.** It is read by OCR with the settings in the `ocr` block of `governments/lancaster-county/books/County-2024-Budget-Book.yaml` (400 DPI, with the page cleaned first), and p111 and p112, which are bound in the wrong order, are put right by its `page_order`. The first OCR run takes a few minutes and is cached in `data/ocr_cache/` (not committed).
- **OCR corrections.** `governments/lancaster-county/notes/ocr_corrections.csv` (177 rows) fixes amounts the OCR misread, each with the corrected value and the evidence, and with the text OCR saw kept as evidence (84 are proven by the row's printed variance and % change, 93 were read from the page image). A correction is found by its page, its row label and its column, never by the OCR text, so a different Tesseract version that reads a cell differently still gets the fix. A row whose label a new Tesseract reads differently is not found; the check then fails with "ocr correction" and names the row. To propose fixes for a new scan, run `python scripts/county_ocr_corrections.py "governments/lancaster-county/sources/County-2024-Budget-Book.pdf"` and review every row against the page image before keeping it (the drafter appends the proven ones to `ocr_corrections.csv` on the next `budget.py --all`).
- **`verify_county_context.py`** (also run by `budget.py --gov lancaster-county --all`; on its own, `python scripts/verify_county_context.py`) reads the page each row of `governments/lancaster-county/notes/context_facts.csv` cites and confirms the figure is printed there, and on the presentation slide named in `also_in`; it writes `data/processed/county/validation_context_county.csv` (64 checks). It needs the packages in `requirements.txt`. The facts file is kept by hand: to add or change a fact, edit the CSV, cite the primary page (resolution, budget book or audited report; the presentation only for a fact nothing else prints), then run this script and the build and check commands.
- **`extract_county_acfr.py`** reads the budget-versus-actual schedules (General Fund, Children & Youth, Behavioral Health and Developmental Services, Domestic Relations, Aging, Drug & Alcohol, Liquid Fuels) and the GAAP fund balances from each audited report named in `governments/lancaster-county/books/County-ACFR-<year>.yaml`, into `data/processed/county/actuals_acfr_<year>.csv`, `validation_acfr_<year>.csv` and `gaap_fund_balance_acfr.csv`. It runs 677 checks (lines add to printed totals, variances foot, balances roll forward, and each report agrees with the others). It needs the packages in `requirements.txt`.

### Files a person keeps

Every file a person edits, in three groups. The columns, row counts and what each changes on the site are in [REFERENCE.md §6](REFERENCE.md#6-hand-kept-data-files-data). Scripts read these files; the only ones that write into a hand file are the drafters, and only when `budget.py --gov <id> --all` (or `derive.py --write`) runs.

**Hand-kept, typed by a person** (decisions and prose; no script writes them):

- `governments/<id>/books/*.yaml`: each book's layout, columns, page ranges, staffing field order and code maps, and each County ACFR and resolution's addresses and pages.
- `governments/lancaster-city/notes/known_issues.csv`, `line_notes.csv`, `policy_notes.csv`, `ocr_corrections.csv`, `staffing_corrections.csv`: reviewed errors, notes and proven value fixes.
- `governments/lancaster-city/mapping/income_rules.csv`, `income_sources.csv`, `tax_rates.csv`, `governments/lancaster-city/content/rules/tax_limit_lines.csv`: which lines are not income, the income source names, the rates, and which lines count toward the 6% limit.
- `governments/<id>/mapping/funds.csv` (all three governments): the funds, their roles and order.
- `governments/lancaster-county/mapping/income_rules.csv` and `governments/lancaster-sd/mapping/income_rules.csv`: which lines are not income.
- `governments/lancaster-county/notes/known_issues.csv`, `context_facts.csv`, `change_notes.csv`, and `governments/lancaster-county/content/elected_offices.csv`.
- `governments/lancaster-sd/notes/policy_notes.csv` and `governments/lancaster-sd/notes/known_issues.csv`.
- `kinds/school_district/pde2028_units.csv` and `pde2028_income_sources.csv`: the state form's codes and names, the source tables `derive_units_pde2028.py` and `derive_income_sources_pde2028.py` draft from.
- The config YAMLs: `site.yaml`, `kinds/*.yaml`, `governments/<id>/government.yaml` and `governments/<id>/content/*.yaml` (`validate_config.py` checks them against `schemas/`).

**Hand-kept, drafted by a script** (`scripts/derive_<name>.py`, run by `scripts/derive.py`). A drafter appends the rows whose key the file lacks and fills blank cells. It never overwrites a cell a person wrote, and its proposal never reads the hand file it fills. It restores cells by key, in key order (not in the order of the bytes the file had): appended rows go at the end, the file keeps its line terminator (five files are CRLF) and every untouched row's bytes. The last column names the cells a person fills or checks:

| File | Drafter | Left to a person |
|---|---|---|
| City `mapping/units.csv` | `derive_units_lineitem.py` | `kind`, `division`, `chart_page`, `descriptions`, `aliases`, `notes`. It reads `mapping/org_structure.csv`: after editing that file, run `derive.py` (`budget.py --all` does) |
| City `mapping/org_structure.csv` | `derive_org_structure.py` | `department` and `unit` of every row (the to-do list says "which unit?" for codes not mapped yet; the books print the codes and names, not the unit), `notes` |
| City `notes/sign_corrections.csv` | `derive_sign_corrections.py` | none: each proposal is proven by a printed total |
| County `mapping/departments.csv` | `derive_departments.py` | `group`, `book_section`, `section_page`, `descriptions`, and `department_page` for 2 rows (A2400, A2413: only the 2024 and 2025 books print them) |
| County `mapping/account_changes.csv` | `derive_account_changes.py` | none: hand rows and hand wording win |
| County `mapping/tax_rates.csv` | `derive_tax_rates.py` | `account` (optional) |
| County `content/org_descriptions.csv` | `derive_org_descriptions.py` | which departments show text (the `descriptions` column of `departments.csv`); `parent` (optional) |
| County `notes/ocr_corrections.csv` | `derive_ocr_corrections.py` | the 93 image-read rows (the drafter proposes none and does not list them); check each drafted row against the page image |
| School `mapping/units.csv` | `derive_units_pde2028.py` | `division`, `chart_page`, `descriptions`, `aliases`: blank by design, the form prints none |
| School `mapping/income_sources.csv` | `derive_income_sources_pde2028.py` | none: `fund` blank means every fund |
| School `mapping/debt.csv` | `derive_debt.py` | the 24 `total` and short-term names the form does not print |
| School `mapping/actuals.csv` | `derive_actuals.py` | `evidence` on every row it adds |
| School `mapping/tax_rates.csv` | `derive_tax_rates_pde2028.py` | `account`: blank by design; the 2027 row's `assessed_year` and its RETR evidence |

**Generated** (never edited by hand):

- `data/processed/derived/*.csv`, `data/processed/county/derived/*.csv` and `data/processed/lancaster-sd/derived/*.csv`: each drafter's full proposal, committed. `derive.py` rewrites them on every run except `--check`. The matching `<name>.todo.txt` lists are git-ignored.
- `governments/lancaster-city/content/org_descriptions.csv`: written by `scripts/extract_org_descriptions.py --gov lancaster-city` from the descriptions PDF; run it again when that PDF changes. Hand edits are lost.
- The other `data/processed/**` CSVs and `web/` output: written by the readers and the build (see the sections above).

### When a check fails

1. Read the failure: the report names the page, the section and the gap.
2. If the extraction misread the page, fix the book's YAML (`governments/lancaster-city/books/<book>.yaml`) or the reader its `layout_family`/`reading` points to (`scripts/extract_layout.py`; `scripts/extract_budget.py` for `reading: char_rows`; `scripts/extract_projections.py` for `projection_book`).
3. If the city's book is itself wrong, add a row to `governments/lancaster-city/notes/known_issues.csv` explaining the evidence. `python scripts/review_failures.py <book name without .pdf>` drafts these rows for you to read and edit.
4. If a value is provably misprinted (for example a negative printed without its minus sign), record the fix in the matching corrections file. `python scripts/sign_corrections.py <book> --append` proposes sign flips only when the printed total proves them.
5. Never widen the $5 rounding tolerance to make a check pass.

For the County the same rules apply with its own files: fix `scripts/extract_county.py`, `scripts/county_rows.py` or `governments/lancaster-county/books/<book>.yaml`; record a reviewed source error in `governments/lancaster-county/notes/known_issues.csv`; record a proven OCR fix in `governments/lancaster-county/notes/ocr_corrections.csv`.

## 5. Build the site data and check it

```bash
python scripts/build_dataset.py --all
python scripts/check_dataset.py --all
```

`--all` builds and checks every government in `site.yaml` (today the City, the County and the School District); each check must end with **"0 series mismatches"** and the run ends `--all: 3 government(s) passed`. `build_dataset.py` and `check_dataset.py` use only the Python standard library (plus PyYAML for the configuration files).

A government you have not listed yet is left out of `--all`; to build and check one anyway, send it to a scratch folder so nothing of it lands in `web/`:

```bash
python scripts/build_dataset.py --gov <id> --out "$TMPDIR/<id>"
python scripts/check_dataset.py --gov <id> --data "$TMPDIR/<id>"   # must end "0 series mismatches"
```

Without `--out`, `build_dataset.py --gov <id>` writes `web/data/<id>/` and its site pages; `web/data/` and the address pages are generated at build time and are not committed, so that output is a preview the build rewrites.

`build_dataset.py` writes `web/data/budget.json`, `staffing.json`, `changes.json`, `positions.json` and `conflicts.json`, then `web/data/manifest.json` (`scripts/manifest.py`) and last a copy of `web/index.html` at every address of the site (`scripts/build_pages.py`: `web/city/…/index.html`, `web/county/…/index.html`, `web/404.html`, plus `web/sitemap.xml` listing every address under `site.yaml` `url` and a `web/robots.txt` pointing at it; run it alone with `python scripts/build_pages.py`, check with `--check`). `check_dataset.py` also fails when one of those pages is missing or stale, or the sitemap is missing or names an address the build does not write. `check_dataset.py` recomputes every figure the site shows from the CSVs, checks every printed total and gap flag (it lists each ≠ flag the site shows), and must end with **"0 series mismatches"**.

The County build (`scripts/build_county.py`) writes `web/data/county/budget.json`, `changes.json`, `conflicts.json` and `fund_balance_gaap.json`. `budget.json` also carries the `context` block (from `governments/lancaster-county/notes/context_facts.csv`). County figures are all labelled **Budget** (one per year, from the newest book that prints that year: 2023 to 2026); the audited **Actual** figures for 2023 to 2025 sit in a separate `actuals` block at fund, revenue-source and function level only. The `reserve` block is the County's **General Fund Balance** page: Budget balances (start, receipts, expenditures, remaining) from the budget resolutions for 2024 to 2026, and the audited Actual year-end balances for 2023 to 2025 as separate entries, never combined. The County follows the same printed-totals rule as the City: every total is shown as the book printed it, a gap is flagged only when the lines miss it by more than rounding, and our own sums are labelled calculated. `check_county.py` recomputes everything from the CSVs without importing the build.

### Check the rebuild matches the repository

```bash
git status --short
git diff --stat
```

On a clean rebuild of an unchanged repository, every file in `data/processed/`, `data/processed/county/` and `data/processed/lancaster-sd/` comes out identical, except that the City's `validation_*.csv` files may differ in float noise in their staffing rows (`1.5300000000000002` against `1.53`, or a gap of `1.7763568394002505e-15` against `0.0`); the checks are unaffected. In `web/data/` and `web/data/county/`, `budget.json` differs only in its `"generated"` timestamp, and `changes.json` may list some keys in a different order with identical content — but these are build output and are not committed, so they never show in `git status`. To throw away any `data/processed/` differences: `git checkout -- data/processed/`.

Two kinds of file are not written by `budget.py --all`, so a rebuild that starts from an empty `data/processed/` does not bring them back:

- `data/processed/detect_replay.json` (committed; restore it with `git checkout` or regenerate it by hand) is a report written only by `python scripts/detect_replay.py` (run it after changing the detection code; nothing reads it). Its first line is the time it ran, so a rerun always differs.
- `governments/lancaster-city/data/*.csv` and `governments/lancaster-sd/data/*.csv` (balance, income, spending, staffing) are written by `budget.py parse`, one book at a time, and read only by `budget.py preview`. They are local working copies, git-ignored and not committed: the site build and the checks do not use them, and a full rebuild does not write them.

### The School District's data

The district's 47 processed CSVs (`data/processed/lancaster-sd/`: six each of `budget_long_*`, `fund_balance_*`, `fund_balance_checks_*`, `line_items_*`, `validation_*`, `debt_*` and `tax_rates_*`, one of each per form; two each of `actuals_acfr_*` and `validation_acfr_*`, one per audited report; and `fund_balance_crossbook.csv`, which has only its header because no form's ending balance has the same date as the next form's beginning balance) are committed like the City's and the County's, and `scripts/build_school.py` turns them into `web/data/lancaster-sd/`. The extract → review → parse path that produced them, the hand-kept mapping and notes files, and the tax rates are described step by step in [kinds/school.md](kinds/school.md); `check_school.py` (run by `check_dataset.py --gov lancaster-sd`) recomputes every figure it writes.

## 6. Preview locally

```bash
python -m http.server 8765 --directory web
```

On a fresh clone this serves nothing useful until you run step 5: `web/data/`, `web/city/`, `web/county/`, `web/school/` and `web/404.html` are generated at build time and are not committed, so build first (`python scripts/build_dataset.py --all`, about 2 seconds).

Open http://localhost:8765. The site has to be served (opening `web/index.html` from disk does not work, because the browser blocks it from loading the data files). `web/pdfs` is a link to `governments/lancaster-city/sources/`, which holds a `county` link to `governments/lancaster-county/sources/` and a `lancaster-sd` link to `governments/lancaster-sd/sources/`, so the PDF links work for all three governments. Each government has its own address: http://localhost:8765/city/, /county/ and /school/ (old `#/` links redirect); the City / County / School switch in the header moves between them. After editing `web/` files, reload with Cmd-Shift-R to skip the browser cache.

## 7. Publish

### On GitHub Pages (how the live site is published)

1. Push the repository to GitHub.
2. In the repository: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
3. Every push to `main` now runs `.github/workflows/pages.yml`. It builds the City, County and School District data, runs `check_dataset.py` for each (a mismatch in any stops the publish), copies `web/` with the PDFs themselves in place of the `pdfs` link, and publishes it. You can also run it by hand from the **Actions** tab ("Publish dashboard" → Run workflow).
4. **Custom domain (optional):**
   - At your DNS provider, add a `CNAME` record for the subdomain (for example `budget`) pointing to `<owner>.github.io`.
   - In **Settings → Pages → Custom domain**, enter the full name (for example `budget.example.net`) and save. GitHub stores it in the Pages settings; no `CNAME` file is needed in the repository.
   - When the certificate is ready (minutes to an hour), tick **Enforce HTTPS**.

### Anywhere else

The published site is plain files. Build the data (step 5), then copy `web/` with the PDFs included:

```bash
mkdir _site
cp -RL web/. _site/
```

Upload `_site/` to any static host. No server code or database is involved.

## 8. Every year, or when the City or County publishes a new or amended book

### A new budget year
The full sequence, with a real run of every command, is [ONBOARDING.md](ONBOARDING.md) Part A. In short, for the City:
1. Put the PDF in `governments/lancaster-city/inbox/`. GitHub refuses files over 100 MB; compress the PDF first if needed.
2. Run `python scripts/budget.py read --gov lancaster-city "<pdf>"`, then `detect`, then `review`, on `governments/lancaster-city/inbox/<file>.pdf`; check the draft, set `status: reviewed`, then `python scripts/budget.py parse --gov lancaster-city "governments/lancaster-city/inbox/<file>.pdf"`.
3. `python scripts/build_dataset.py --gov lancaster-city` and `python scripts/check_dataset.py --gov lancaster-city`. The new year becomes Proposed/Revised and the earlier years move forward automatically. If the build stops on an unmapped org code, add the code to `governments/lancaster-city/mapping/org_structure.csv`.
4. Look at the site locally (step 6), then commit the PDF, its book YAML, `data/processed/` and `governments/lancaster-city/data/`, and push to `main`.

### New projections
When the city publishes projections for later years (as `2028-2029-Budget-Projections.pdf` came with the 2027 budget):
1. Add the PDF under a clean name and copy `governments/lancaster-city/books/2028-2029-Budget-Projections.yaml` to the new name, changing `source_doc`.
2. `python scripts/budget.py --gov lancaster-city "governments/lancaster-city/sources/<file>.pdf"`. Clear every failure; read the cross-check list of lines that appear in only one book.
3. Remove the old projections book (`git rm` its PDF, book YAML and `data/processed/*<old>*.csv`): the build stops if two projections books both cover years after the newest year. A projections book whose first year is not after the newest budget year is ignored, so after a new budget book arrives the old projections drop off the site on their own.
4. Rebuild, check, preview, commit, push.

### An amended edition of the current book
This is how the 11/16/2026 2027 book was replaced by the 11/19/2026 one:
1. Add the new PDF and copy the old book's YAML to the new file name (`governments/lancaster-city/books/<new name>.yaml`), changing `source_doc` and any page numbers in its comments.
2. `python scripts/budget.py --gov lancaster-city "governments/lancaster-city/sources/<new file>.pdf"`.
3. Compare `data/processed/line_items_<old>.csv` with `line_items_<new>.csv` by `org_code` + `object_code`: only the amended lines should differ. If others differ, the new PDF is being read differently; fix that first. (The 11/19 book was re-saved through macOS, which renamed the note font; `extract_budget.py` now accepts both names.)
4. Move rows in `governments/lancaster-city/notes/known_issues.csv` and `governments/lancaster-city/notes/policy_notes.csv` from the old file name and page to the new ones, and delete rows the new edition fixes.
5. Remove the old book: `git rm` its PDF, `governments/lancaster-city/books/<old>.yaml` and every `data/processed/*<old>*.csv`.
6. Rebuild and check (step 5), preview, commit, push.

### A new org chart
Add the PDFs, run `python scripts/extract_org_descriptions.py --pdf "<new descriptions PDF>" --out data/org_descriptions_<year>.csv`, and review `governments/lancaster-city/mapping/units.csv` and `governments/lancaster-city/mapping/org_structure.csv` against the new chart (the file names and the build's references to them would move to the new year).

### A new County budget year or audited report
1. Save the new County book as `governments/lancaster-county/sources/County-<year>-Budget-Book.pdf` (keep it under 100 MB) and give it a `governments/lancaster-county/books/County-<year>-Budget-Book.yaml` modelled on the 2026 one (a scan also needs the `ocr` block). Run `python scripts/budget.py --gov lancaster-county --all` and clear every failure: fix the parsing, or record a reviewed source error in `governments/lancaster-county/notes/known_issues.csv`. Never widen the tolerance.
2. Add rows to `governments/lancaster-county/mapping/departments.csv` for new departments (an unlisted code still builds, under its printed name, with a note) and to `governments/lancaster-county/mapping/account_changes.csv` when the County folds accounts together.
3. For a new audited report, save it as `governments/lancaster-county/sources/ACFR/County-ACFR-<year>.pdf`, add `governments/lancaster-county/books/County-ACFR-<year>.yaml` (copy the 2025 one; update the addresses and schedule pages) and run `python scripts/extract_county_acfr.py`.
4. For a new budget resolution, save it as `governments/lancaster-county/sources/Resolutions/County-Resolution-<number>-of-<year>.pdf`, add `governments/lancaster-county/books/County-Resolution-<number>-of-<year>.yaml` (copy the 2026 one, set `budget_year`; update the file name, resolution number, address and `copies`) and run `python scripts/budget.py --gov lancaster-county --all`. The General Fund Balance page gains the Budget year by itself.
5. Update `governments/lancaster-county/notes/context_facts.csv` for the new year (tax rate, assessed value, Capital Improvement Fund, agency grants and the rest, each from the resolution, book or audited report; add the new year's presentation to `governments/lancaster-county/sources/` the same way if the County publishes one) and run `python scripts/verify_county_context.py`.
6. Run build and check (`build_dataset.py --all`, `check_dataset.py --all`). The County's newest year changes automatically: `display.measures.budget.book: newest_that_prints_the_year` picks it, and the status line cites the newest book.
