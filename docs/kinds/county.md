# A County

This is the County kind page. The shared pipeline is [ONBOARDING.md](../ONBOARDING.md) Part A (a new budget year) and Part B (a new area); this page covers what only a County has. Lancaster County is the worked example.

## What a County publishes

A County year is a **family of documents**, not one book:

| Document | What it is | Layout family | Where it lives |
|---|---|---|---|
| Budget book, 2024–2026 | the County's adopted book; each prints the year before as well; 2024 is a scanned photocopy | `xposition_rows` | `sources/` |
| Take Away Reports, 2017–2022 | the years before the books: a **General Fund** report and an **Other Fund** report, two PDFs per year with the same Department Account pages as the books (new year printed first). Each PDF is a book YAML of its own with the same `book_year`; the build reads a year's files together as that year's book | `xposition_rows` | `sources/` |
| Budget resolution | one page: receipts, expenditures, fund balance, the tax rate, the assessed value | `budget_resolution` | `sources/Resolutions/` |
| Audited annual report (ACFR) | the budget-versus-actual schedules and the GAAP fund balances, 2023–2025 | `audited_report` | `sources/ACFR/` |
| Revenue and Expense Summary reports | the County's 2027 OpenBook reports: every fund's revenue and expense by department (totals only) and by account (fund-wide), the 2026 and 2027 columns with the variance | `variance_rows` | `sources/Reports/` |
| 2027 Budget Book | the County's 2027 book, an OpenBook print: one block per department (a heading, the year's revenue and expense totals, then that department's Revenues and Expenses account lines in the 2026 and 2027 columns), and a summary page per fund | `department_blocks` | `sources/` |
| Budget presentation | slides used only for the context facts, never as a primary source | — | `sources/` |

The budget presentation is named in `government.yaml` `context.presentation` and skipped by the book run. A County book prints funds, letter groups (General Government, Public Safety, …) and departments. The 2024–2026 books (`xposition_rows`) print account totals for the fund as a whole, not under a department; the 2027 book (`department_blocks`) prints each department's own Revenue and Expenses account lines in its two columns, so 2027 has lines and line history like the City's books.

## The figures a County shows

- **Budget**, one figure per year, from the newest book that prints that year (2023–2027). A book year printed as several files (one per section, as the Take Away Reports are) counts as one book: the year's lines come from all of its files, each line citing its own file. Two files of one year that print the same section are editions: the adopted one is used and the other is listed as a `duplicate_book` conflict.
- **Actual**, audited, for 2023–2025, from the ACFRs: fund totals, General Fund revenue by source and spending by function. Actuals sit beside the Budget, never combined, and no variance is shown because the bases differ.
- **Proposed**, while the newest book's year awaits adoption. The 2027 book is on the site as that year; Resolution No. 84 of 2026 adopted it on December 23, 2026, so the stamp no longer reads "Proposed, not adopted" (the edition no longer says proposed), and the resolution stays the source of the General Fund draw.
- `features.staffing` stays **off** — no book prints a staffing schedule — but `features.staff_counts` is **on**: the Staff section shows the three measures the County does print (`mapping/staff_counts.csv` → `staff_counts.json`). `features.projections` and `features.tax_limit` are **off**: no projections book, no home-rule charter. `features.actuals`, `context_facts` and elected offices are on.

## Run the pipeline — a family, not one PDF

`parse` refuses a County book by design, because the reader compares books with each other:

```
REFUSED: County-2027-Budget-Book.pdf: 'xposition_rows' is read as a family, not one PDF at a time;
run ingest on the government's books instead
```

Put the PDFs where the family run expects them, then run the whole government:

```bash
mv "governments/lancaster-county/inbox/County-2027-Budget-Book.pdf" governments/lancaster-county/sources/
python scripts/budget.py --gov lancaster-county --all
```

`--all` runs five readers in this order (`AFTER_BOOKS` in `scripts/ingest.py`), and exits 0 only when all pass:

1. the budget books (`extract_county.py`), with a cross-check of every pair of books that prints the same year;
2. the budget resolutions (`extract_county_resolutions.py`);
3. the context facts, each verified against the page it cites (`verify_county_context.py`);
4. the Revenue and Expense Summary reports (`extract_variance.py`);
5. the audited reports (`extract_county_acfr.py`).

The 2026 book's real run printed **1,720 line items**; the 2025 book 1,794 and the 2024 book 1,743. The resolutions print **181 figures** (245 checks in the 2027 run), the context facts **64 checks**, the ACFRs **677 checks**, and the 2027 summary reports 844 rows (627 account, 98 department, 83 group, 36 total). The report cross-checks against older books are reported, not failed: a newer book may restate a year, and the site shows the newest book printing it.

The 2024 book is a scan read at 400 DPI with the page cleaned, and pages 111 and 112 are bound in the wrong order; its `page_order` puts them right. `notes/ocr_corrections.csv` holds 177 reviewed corrections. To propose corrections for a new scan, run `python scripts/county_ocr_corrections.py "<pdf>"` and review every row against the page image before you keep it. The drafter adds the arithmetic-proven rows to `notes/ocr_corrections.csv` on the next `budget.py --all`; it never reads the page image.

## Mapping and site text

| File | What it decides |
|---|---|
| `mapping/departments.csv` | the letter groups and the department names; the drafter adds each code with its printed name, and you add the group, section and descriptions |
| `mapping/funds.csv` | the nine funds, their letters and the printed long names (`Fund B` is Liquid Fuels, `Fund Y` is Children & Youth, …) |
| `mapping/income_rules.csv` | which revenue lines are not income (transfers, charges, draws) |
| `mapping/account_changes.csv` | accounts the County merged or renamed across years, so a line can be compared; drafted from the books' printed columns, and checked by you |
| `mapping/tax_rates.csv` | the millage rows, with the resolution page or a `user-provided` note; drafted from each adopting resolution |
| `notes/context_facts.csv` | the 34 cited facts (bond rating, staffing, CIP, agency grants, millage history) shown for the newest year |
| `notes/known_issues.csv` | printed errors, each with the page and the evidence |
| `notes/ocr_corrections.csv` | the 2024 scan's corrections; the drafter appends the arithmetic-proven ones, and the image-read rows are yours |

`budget.py --gov lancaster-county --all` drafts the department codes and names, the account-change rows, the County's tax rows and the OCR proposals, then prints the to-do list (REFERENCE §6 names each file's manual columns).

For 2027 the book is the year's source; the Revenue and Expense Summary reports that first carried the year are its document list and the cross-check (`extract_variance.py`, `check_county.py`), and the build keeps their printed fund totals (`printed`, 18 fund totals) so a fund total still links to the page that prints it.

## Tax, the balance and actuals

- **Millage.** The 2026 rate is 3.201 mills; the 2027 proposed rate is 1.802 mills on the reassessed values. The resolution prints the rate, the assessed value and its own "tax increase over 2026" figure (0% in Resolution 78 of 2026); the tax page explains that the rate is not comparable with 3.201 because the valuations changed.
- **General Fund Balance.** The `reserve` block is the resolution's chain (start, receipts, expenditures, draw, end) for 2024–2027, with the 2027 entry marked proposed, beside the audited year-end balances for 2023–2025. The two are never added together; the page says which is which.
- **Actuals.** The ACFR figures are budgetary-basis schedules: General Fund, Children & Youth, Behavioral Health, Domestic Relations, Aging, Drug & Alcohol and Liquid Fuels, plus the GAAP fund balances. They are shown on the *Budget and Actual* panels, not as a variance against the budget.

## Build, check, preview

```bash
python scripts/build_dataset.py --all
python scripts/check_dataset.py --all
python -m http.server 8765 --directory web
```

The County's build is `scripts/build_county.py`; its check is `scripts/check_county.py`, which recomputes every figure from the CSVs without importing the build. The run must end **"0 series mismatches"** and **"--all: 3 government(s) passed"**. Preview at `/county/`.

## What not to expect

- **Line items in the Revenue and Expense Summary reports.** Those reports print department totals and fund-wide accounts, never an account under a department; the 2027 *book* is the year's line-item source, and the site reads the book.
- **A staffing schedule.** The County prints no positions-by-department schedule for any year. The Staff section shows the three measures it does print: full-time employees by function over ten fiscal years (the ACFR's statistical table), employees by department at 12/2022 and 12/2023 beside 2024 funded positions (the 2024 budget presentation), and each budget's funded-position total (2024–2027). They are different measures and are never added together; a year-by-year department series would take a Right-to-Know request.
- **Projections past the budget year.** There is no County projections book.
- **A 6% charter test.** The County has no home-rule charter; the test is City-only.
- **Account-level actuals.** The ACFRs print fund, revenue-source and function totals, not line items.
