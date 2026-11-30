# Adding a School District

The School District section of the onboarding guide (Phase 6 folds it into `docs/ONBOARDING.md`). It takes a Pennsylvania school district from its state budget form to checked data files. Every command below was run from the repository root on a scratch copy of the template with another district's forms (Manheim Township SD, 2025-26 and 2026-27); the output excerpts are real. The scratch copy has been deleted. Page numbers, totals and counts in your run will differ.

Where the guide stops: **parse**. The site build for this kind of form does not exist yet (see [section 3](#3-taking-it-to-the-site)).

In the commands, `<id>` is the district's short id (lower case letters, digits, dashes) and `<stem>` is a PDF's file name without `.pdf`. File names contain spaces, so quote them. **Every `python` command below needs the project's virtual environment (venv) switched on first:** see [Python setup](#python-setup).

## 1. What you need

- **Python with the project's packages:** see [Python setup](#python-setup).
- **The PDE-2028 form for each year** ("Final General Fund Budget"). See [Finding the budget PDFs](#finding-the-budget-pdfs) below.
- **The template folder:** `docs/portable/templates/school_district/` (its [README](templates/school_district/README.md) lists every `FILL` marker).
- **Time:** each command runs in seconds. The time goes to reading the review page, deciding the mapping and writing the district's wording. Plan on a few hours for the first district (an estimate, not measured).

### Python setup

**Every command in this guide needs the venv.** All of them read the YAML files, and `budget.py` also reads PDFs, so they need packages that macOS doesn't have (`pdfplumber`, `pypdfium2`, `PyYAML` and others in `requirements.txt`). Without the venv you get one of these:

- `zsh: command not found: python` (macOS only has `python3`, and it is version 3.9, too old)
- `ModuleNotFoundError: No module named 'pypdfium2'` (or another package)
- `govconfig: yaml is not installed`

The venv is a folder called `.venv` in the repository root. It is git-ignored, so each computer makes its own.

**Switch it on in every new Terminal window,** from the repository root:

```bash
cd "/path/to/Lancaster Dashboard"      # the repository root
source .venv/bin/activate
```

The prompt now starts with `(.venv)`, and `which python` prints a path ending in `.venv/bin/python`. It stays on until you close the window or type `deactivate`.

**If there is no `.venv` folder yet** (a new computer or a fresh clone), make it once. This needs Python 3.12 (`brew install python@3.12`); 3.13 and newer can't install the pinned packages:

```bash
/opt/homebrew/bin/python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Check it worked with `python scripts/validate_config.py`, which should end `OK: ... files valid`. Tesseract (the OCR program in [REBUILD.md](../REBUILD.md)) isn't needed: the state forms have a text layer.

**Without activating,** you can call the venv's Python by its path instead of `python`, for example `.venv/bin/python scripts/validate_config.py`.

### Finding the budget PDFs

The state (Pennsylvania Department of Education, PDE) keeps every district's filed form as a PDF, but **no web page links to them**. The state's [General Fund Budget (GFB) Data page](https://www.pa.gov/agencies/education/programs-and-services/schools/grants-and-funding/school-finances/financial-data/general-fund-budget-gfb-data) only offers one Excel file per year with every district's numbers. You build each PDF's address yourself. It takes three steps.

**1. Find the district's name exactly as the state spells it.** On the GFB Data page, download any year's Excel file (for example "GFB Data 2026-27 (Excel)"). Open it and look in the `InstName` column. School districts end in `SD`, for example `Lancaster SD` or `Eastern Lancaster County SD`. If you can't find the district, search the column for one word of its name; the state's spelling can differ from the district's own name ("Area", "Township", "City" and the like).

**2. Put it into the address.** Write the name in **lower case** (capitals give "page not found"), replace each space with `%20`, and put the school year in twice, as `YYYY-YY`:

```
https://www.pa.gov/content/dam/copapwp-pagov/en/education/documents/schools/grants-and-funding/school-finances/finances/gfbdata/<YYYY-YY>/<YYYY-YY>%20gfb%20<name>.pdf
```

For `Lancaster SD` and the 2026-27 school year that gives:

```
https://www.pa.gov/content/dam/copapwp-pagov/en/education/documents/schools/grants-and-funding/school-finances/finances/gfbdata/2026-27/2026-27%20gfb%20lancaster%20sd.pdf
```

Paste it into a browser: the form opens as a PDF. Change both `2026-27` parts for the other years.

**3. Save each file under the state's name**, with spaces: `2026-27 gfb lancaster sd.pdf`. The browser usually suggests this name. Or download all the years from Terminal in one go (set `name` to the lower-case name with spaces):

```bash
name="lancaster sd"
for y in 2021-22 2022-23 2023-24 2024-25 2025-26 2026-27; do
  curl -fsS -o "$y gfb $name.pdf" \
    "https://www.pa.gov/content/dam/copapwp-pagov/en/education/documents/schools/grants-and-funding/school-finances/finances/gfbdata/$y/$y%20gfb%20${name// /%20}.pdf" \
    && echo "saved $y" || echo "not found: $y"
done
```

**If you get "page not found":** check the name is all lower case and matches `InstName` letter for letter, and that the year is written `2026-27` (not `2026-2027`). The newest year appears after the state posts it (its page says new files go up at the end of August). Checked on 2026-11-30: 2021-22 through 2026-27 were there for `lancaster sd`; 2017-18 was not.

Use the state's copy rather than the district's own website: a district's site may block downloads by script (the pilot district's returned 403 when checked on 2026-11-28, and its "Budget 2026-2027" link pointed at a different document).

## 2. Steps

### Step 1. Copy the template and fill the markers

```bash
cp -R docs/portable/templates/school_district governments/<id>
rm governments/<id>/README.md
mkdir -p governments/<id>/inbox governments/<id>/sources
```

Writes the folder `governments/<id>/` (`government.yaml`, `mapping/`, `content/about.yaml`, `notes/`, `books/README.md`). Open each file in the README's marker table and replace every `<FILL: ...>` (the README's table lists them: `government.yaml`, `mapping/funds.csv`, `content/about.yaml`). Keep the quotes. `<FILL: id>` must equal the folder name, and it appears five times in `government.yaml` (the `id` line and the four path lines). Leave the "safe default" lines alone.

Check it:

```bash
python scripts/validate_config.py
```

With the markers still in place it stops, which is the check working:

```
governments/guide-check/government.yaml, field id: '<FILL: id>' is not in the expected form: The government's id: lower case letters, digits and dashes.
1 problem(s) in 1 of 72 files
```

After filling every marker:

```
OK: 72 files valid (35 CSVs, 37 YAML/JSON)
```

The template is not in `site.yaml`, so the new government stays out of `--all` builds, checks and the site. Always pass `--gov <id>`.

### Step 2. Put the PDFs in `inbox/`

```bash
cp "<download folder>/2025-26 gfb <district>.pdf" "<download folder>/2026-27 gfb <district>.pdf" governments/<id>/inbox/
```

Only copy files from pa.gov. `parse` moves each PDF from `inbox/` to `sources/` once its checks pass, so `inbox/` shows what is still to do.

### Step 3. `read`

```bash
python scripts/budget.py read --gov <id> "governments/<id>/inbox/<stem>.pdf"
```

Writes `governments/<id>/review/<stem>/` with one `pages_NNN.md` text file per page and `words.tsv`. Look at the last line: a text-layer form says `text source`.

```
2025-26 gfb manheim township sd.pdf: text source, 25 pages, 5147 words -> .../governments/guide-check/review/2025-26 gfb manheim township sd
```

### Step 4. `detect`

```bash
python scripts/budget.py detect --gov <id> "governments/<id>/inbox/<stem>.pdf"
```

Writes `review/<stem>/headings.csv` and a **draft** book, `books/<stem>.yaml`. Read the printed summary against the PDF's cover and title:

```
draft: governments/guide-check/books/2025-26 gfb manheim township sd.yaml
  entity 'Manheim Township SD', kind budget, budget year 2026, family pde2028, 1 layout(s)
  title '2025-2026 Final General Fund Budget'
  account codes: not read for a pde2028 book (no org + object code rows); no review-queue rows
  note: the title prints 2025-2026; stored as book_year 2026 (a July-June year is stored as its ending year, PLAN.md D1)
```

"Budget year 2026" is correct for 2025-26: a July-June year is stored as the year it ends in. In the draft, check `entity`, `book_year`, and the `pages:` block (revenue summary, revenue detail, expenditure summary, expenditure detail, Fund Balance Summary). Compare each page number with the PDF.

### Step 5. `review`

```bash
python scripts/budget.py review --gov <id> "governments/<id>/inbox/<stem>.pdf"
open "governments/<id>/review/<stem>/index.html"
```

Writes `review/<stem>/index.html` (one block per page, with its detected kind, confidence, headings and word cloud, and a link to the page text). Optionally check the page itself:

```bash
python scripts/check_review.py <id> "<stem>"
```

```
OK .../governments/guide-check/review/2025-26 gfb manheim township sd/index.html: 25 pages, kinds {'narrative': 25}, 25 low-confidence, 0 without text file
```

Do not worry that every page reads `narrative` with low confidence: the page classifier knows nothing of the form's sections (a known gap, see [section 3](#3-taking-it-to-the-site)). The review page here is a way to read each page's text; the reliable page map is the `pages:` block of the book YAML from step 4. Check that block against the PDF.

### Step 6. Mark the book reviewed

Open `governments/<id>/books/<stem>.yaml`. Change `status: draft` to `status: reviewed` **and delete the `_generated:` note** (two lines). You may replace it with a `_reviewed:` line saying what you checked. Changing the status alone is not enough. Parse refuses a book that still has `_generated`, and says so:

```
REFUSED: 2026-27 gfb manheim township sd.pdf: book still carries its generated draft note; parse needs a reviewed book (set status: reviewed in governments/guide-check/books/2026-27 gfb manheim township sd.yaml)
```

(The draft's own header comment mentions only the status. That is a gap in the draft's wording; see the findings in the pilot notes below.) Repeat steps 3 to 6 for every year's PDF.

### Step 7. Decide the mapping

This is the owner's decision. The extractor keeps the form's own grammar: each spending line's `department` is the printed function (for example `1100 Regular Programs - Elementary / Secondary`) and its `category` is the printed object (`100 Personnel Services - Salaries`). Income lines carry the printed 1000s group as `category` (`6000 Revenue from Local Sources`) and the four-digit code as `account_code`. After step 8, `governments/<id>/data/spending.csv` shows it:

```
fiscal_year,figure,fund,department,unit,account_code,account_name,category,amount,source_doc,source_page
2026,budget,General Fund,1100 Regular Programs - Elementary / Secondary,,1100-100,Personnel Services - Salaries,100 Personnel Services - Salaries,30099251,2025-26 gfb manheim township sd.pdf,14
```

Decide, and write into the template's empty files:

- `mapping/units.csv`: group the functions into departments (and programs under them), if you want the site grouped differently from the form's functions.
- `mapping/income_rules.csv`: which revenue lines are not money coming in. See [Writing income_rules.csv](#writing-income_rulescsv) below.
- `mapping/income_sources.csv`: names for the revenue sources the site shows.

`parse` does not read these (it ran on the empty files), and no build reads them for this family yet. Write them during the pilot, with the build work, and cite the form line for each rule in `evidence`.

#### Writing income_rules.csv

The site's Income figures count only **money coming in from outside**: taxes, state and federal money, tuition, interest, donations. Some lines in the form's revenue section are not that. They are the district moving its own money around, and counting them would make income look bigger than it is. `income_rules.csv` lists those lines, one row each. **A line with no row is counted as income**, so you only write rows for exceptions.

**Do this after step 8 (`parse`)**, because you need the parsed `data/income.csv` to see the lines. Find the lines to decide on with this command (one line; change `lancaster-sd` to your id):

```bash
grep -E 'ransfer|llocation|ndirect|und [Bb]alance|Financing' governments/lancaster-sd/data/income.csv
```

It prints every revenue line in the form's 9000 group ("Other Financing Sources"), plus any line whose name contains a word the site's check treats as suspicious (transfer, allocation, indirect, fund balance). For the School District of Lancaster's 2026-27 form it prints these four (columns: year, figure, fund, -, -, **code**, **name**, group, **amount**, PDF, **page**):

```
2027,budget,General Fund,,,7340,State Property Tax Reduction Allocation,7000 Revenue from State Sources,8723338,2026-27 gfb lancaster sd.pdf,6
2027,budget,General Fund,,,9200,"Proceeds from Extended Term Financing, Leases, and Other Right-to-Use Arrangements",9000 Other Financing Sources,3000000,2026-27 gfb lancaster sd.pdf,7
2027,budget,General Fund,,,9350,Enterprise Fund Transfers,9000 Other Financing Sources,250000,2026-27 gfb lancaster sd.pdf,7
2027,budget,General Fund,,,9800,Intrafund Transfers In,9000 Other Financing Sources,16000000,2026-27 gfb lancaster sd.pdf,7
```

**For each line, decide what it is.** The state's [Chart of Accounts](https://www.pa.gov/content/dam/copapwp-pagov/en/education/documents/schools/grants-and-funding/school-finances/comptrollers-office/chart%20of%20accounts%202026-2027.pdf) defines every code; search it for the four digits. Then pick a `class`:

| `class` | Means | Effect on the site |
|---|---|---|
| `transfer` | Money moved in from another of the district's own funds, or between programs inside the same fund | Left out of income everywhere |
| `charge` | A charge one of the district's funds pays another for services | Kept in the receiving fund's income, labelled, left out of the All funds total |
| `draw` | Money taken from savings (fund balance) to balance the budget | Left out of income. The state form has no such revenue line (its savings are on the Fund Balance Summary page), so you shouldn't need it |
| `income` | The name looks like one of the above, but it really is outside money | Counted as income. The row records that you checked it, so the check stops flagging it |

**The row's five columns:**

| Column | What to write | Example |
|---|---|---|
| `code` | The four-digit code, exactly as in `income.csv` | `9800` |
| `fund` | Leave empty. The form has only the General Fund | |
| `class` | One of the four above | `transfer` |
| `lines` | The line's name as printed | `Intrafund Transfers In` |
| `evidence` | Why, with the form page and the Chart of Accounts' own words. Put it in double quotes if it contains a comma | see below |

**Worked examples, using the four Lancaster lines above:**

1. **9800 Intrafund Transfers In ($16,000,000, p7) → `transfer`.** The Chart of Accounts says: "Proceeds received from one program or activity from another program or activity within the same fund ... reported here as a transfer in, NOT as revenues". It is the district's own money moving inside the General Fund.
2. **9350 Enterprise Fund Transfers ($250,000, p7) → `transfer`.** "Fund transfers from an Enterprise Fund" (sub-code 9351 is the Food Service Fund). It is money from another of the district's own funds.
3. **7340 State Property Tax Reduction Allocation ($8,723,338, p6) → `income`.** The word "Allocation" makes the check flag it, but it is real state money: "Revenue received from the Commonwealth of PA designated for school district property tax reduction" (Act 1 of 2006). The row marks it as checked.
4. **9200 Proceeds from Extended Term Financing ($3,000,000, p7) → your decision.** This is borrowed money (loans and leases). It isn't a transfer, and it isn't taxes, grants or fees either. None of the four classes says "borrowed". Either write no row, so it is counted as income for now, or ask for a `borrowing` class to be added to the engine first. Record the choice in [section 4](#4-decisions-you-make-in-the-pilot) either way.

The finished file for those decisions (9200 left out until you decide):

```
code,fund,class,lines,evidence
9800,,transfer,Intrafund Transfers In,"Form p7, 9000 Other Financing Sources. Chart of Accounts 2026-27: proceeds from another program within the same fund, reported as a transfer in, NOT as revenues."
9350,,transfer,Enterprise Fund Transfers,"Form p7, 9000 Other Financing Sources. Chart of Accounts 2026-27: fund transfers from an Enterprise Fund (9351 Food Service Fund)."
7340,,income,State Property Tax Reduction Allocation,"Form p6, 7000 Revenue from State Sources. Chart of Accounts 2026-27: revenue from the Commonwealth designated for property tax reduction (Act 1 of 2006). Outside money; ""Allocation"" is only in the name."
```

Other lines you may meet in another district's or year's form:

| Code and name | Usual decision | Why |
|---|---|---|
| 9100 Sale of Bonds / Notes | your decision, as for 9200 | borrowed money |
| 9300 Interfund Transfers In (and other 93xx) | `transfer` | from another of the district's funds |
| 9400 Sale of or Compensation for Loss of Fixed Assets | no row (income) | money from outside, for property sold or insured losses |
| 9900 Other Financing Sources Not Listed Elsewhere | look it up in the district's own budget book; usually no row | the form gives no detail |
| 6970 Services Provided Other Funds | `charge` | one of the district's funds paying another for services such as printing (rare in the General Fund) |

Use the Chart of Accounts for the year of the form: codes and wording change a little each year.

**Check the file** after saving it (the venv must be on):

```bash
python scripts/validate_config.py
```

It should end `OK: ... files valid`. A typo in `class`, a missing column or a code with letters is reported with the file and row. Remember that, for now, nothing else reads the file: the rules take effect when the School District build exists (see the gaps in [section 3](#3-taking-it-to-the-site)). Until then, writing them records your decisions with their evidence.

### Step 8. `parse`

```bash
python scripts/budget.py parse --gov <id> "governments/<id>/inbox/<stem>.pdf"
```

Writes the canonical CSVs and the checks:

- `data/processed/<id>/` (`budget_long_*.csv`, `line_items_*.csv`, `validation_*.csv`, `fund_balance_*.csv`, `fund_balance_checks_*.csv`);
- `governments/<id>/data/` (`income.csv`, `spending.csv`, `balance.csv`, `staffing.csv`);
- `governments/<id>/review/<stem>/checks.csv`;
- and it moves the PDF from `inbox/` to `sources/`.

```
2025-26 gfb manheim township sd.pdf: 117 line items, 0 positions; checks 61 passed, 0 acknowledged, 0 UNREVIEWED; income 35, spending 82, staffing 0, balance 15; checks -> governments/guide-check/review/2025-26 gfb manheim township sd/checks.csv
  moved to governments/guide-check/sources/2025-26 gfb manheim township sd.pdf
```

Open `checks.csv`. Every row must have `passed` = `True`, at $5 per cell. Each line has `printed` and `computed`: `computed` is our sum of the lines, `printed` is what the form says. Every function's object lines must equal its printed Total, the function's summary line must equal its detail Total, and the revenue lines must equal the printed revenue total. The 2026-27 form gave:

```
extract,function_total,function 1100 Regular Programs - Elementary / Secondary: object lines = printed Total,14,7,0,True,,55843952,55843952
extract,revenue_total,revenue: detail lines = printed detail total,7,36,0,True,,137579596,137579596
extract,spending_total,spending: detail lines = printed detail total,17,84,0,True,,138528643,138528643
```

and the summary line was `checks 67 passed, 0 acknowledged, 0 UNREVIEWED`. The fund balance chain is checked too (beginning = its parts; ending = beginning + revenues − expenditures; and so on). The full list of checks is in [PIPELINE.md](../PIPELINE.md#school-districts-the-pde-2028-form-pde2028).

If any row fails, read `printed` against `computed` and the page in `source_page`, find which of the two is wrong, and fix the reader or the book YAML's `pages`. **Never widen the $5 tolerance.** If the printed form itself is wrong, go to step 9. A printed amount on a section page that no rule reads is reported as a failed `unread` check, never dropped.

After every parse, run both checks once more across everything:

```bash
python scripts/check_review.py --all
python scripts/validate_config.py
```

```
--all: 7 of 7 review page(s) passed
OK: 74 files valid (35 CSVs, 39 YAML/JSON)
```

(`--all` also covers every unpublished government folder that has a review page, so your new `<id>` is included.)

### Step 9. `known_issues.csv`: only for a real print error

If the form itself misprints a total (the lines are right and the printed figure does not add up), add one row to `governments/<id>/notes/known_issues.csv`, columns `source_doc,source_page,label,note`:

- `source_doc` is the PDF name, `source_page` the page, `label` the check's label exactly as `checks.csv` prints it, and `note` says what is wrong, with the evidence in plain words.

The check is then counted `acknowledged` rather than `UNREVIEWED` (see the parse summary line). Do not use this to excuse a reader bug. Your own mistake in step 4 or 6 is not a print error. The two Manheim forms needed no rows (all checks passed), so this step is described from the field list in [CONFIG.md](CONFIG.md#known_issuescsv), not run.

## 3. Taking it to the site

Everything above ends at the canonical CSVs and `checks.csv`. The site build for this form is not written. The list of what it does not do yet is in [PIPELINE.md, "Known gaps for the pilot"](../PIPELINE.md#school-districts-the-pde-2028-form-pde2028); use it as it stands. In short: no builder or checker for `pde2028`, no function-to-department mapping applied, the 9000 group still counted as income, the Reserve module not yet reading the form's July-June balances, tax pages not read, the review classifier blind to the form's sections, and the site entry and "July–June" labels still to do. During the pilot, Hermes fixes each as a generic engine change (no district name in code). You report what you hit.

Add `<id>` to `site.yaml` only when the build and `check_dataset.py` both work for it and you want it published. Until then it stays out of `--all` builds and checks.

## 4. Decisions you make in the pilot

- **The function and object mapping** (step 7): which functions become which departments and which objects become which categories; which revenue codes are not income.
- **The tax-year check (D2):** the district's tax year runs July–June, and the homestead/farmstead exclusion applies to school tax. Verify both from the district's own documents before turning `tax_estimate` on, and say on the page which year each rate is for.
- **The switch label** (`text.switch_label` in `government.yaml`): the short word in the City / County / School switch.
- **The School District words** in `kinds/school_district.yaml`, which are generic defaults to confirm against the district's own documents: `unit` Program and `unit_plural` Programs, `department` Function and `department_plural` Functions, `self_possessive` "the District's", and `reserve_document` "Fund Balance Summary". Override one for a district in a `vocabulary:` block in its `government.yaml`; change the kind file only for every school district. After editing, run `python scripts/check_vocabulary.py` and, if the kind file changed, `python scripts/manifest.py`.

## Findings from proving this page

- Step 6 needs two edits, not one (`status` and deleting `_generated`); the draft's own header comment mentions only the status.
- The review page shows every form page as `narrative` with low confidence; `check_review.py` still passes.
- `governments/<id>/sources/` and `inbox/` are git-ignored only for `replay-school`; a real district's PDFs are meant to be committed (they are what the site links to), so check the file sizes (GitHub's limit is 100 MB) before committing.
- The `parse` step writes into `data/processed/<id>/`, outside the government folder. If you remove a scratch government, remove that folder too.
