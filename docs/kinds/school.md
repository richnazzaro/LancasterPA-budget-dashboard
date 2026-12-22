# A School District

This is the School District kind page: the differences from [ONBOARDING.md](../ONBOARDING.md) Parts A and B, for a district that files Pennsylvania's PDE-2028 form. The common pipeline is in ONBOARDING; this page covers what only a district has: finding the state's PDFs, the form's pages, the income rules, the district's wording and its tax rates. Every command below was run from the repository root on a scratch copy of the repository, with the School District of Lancaster's 2025-26 and 2026-27 forms set up as `lancaster-sd`. The output excerpts are real; the scratch copy has been deleted. Each step shows the command with placeholders, then the same command filled in for Lancaster, then what it printed. Another district's page numbers, totals and counts will differ.

Where the guide stops: **publish**. Steps 3–7 take one form through `read` → `detect` → `review` → `parse`, step 9 maps the district, step 10 adds its tax rates, and [section 3](#3-taking-it-to-the-site) builds and checks the site data and says how a district is published. The School District of Lancaster is listed in `site.yaml` and published with the City and the County.

In the commands, two placeholders stand for your district's names. Type your own value in place of the whole placeholder, angle brackets included:

| Placeholder | Means | Example |
|---|---|---|
| `<id>` | The district's short id: lower case letters, digits and dashes. It becomes the folder name under `governments/` | `lancaster-sd` |
| `<pdf-name>` | A PDF's file name without `.pdf` (the scripts call this the file's *stem*) | `2026-27 gfb lancaster sd` |

So `python scripts/budget.py read --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"` becomes:

```bash
python scripts/budget.py read --gov lancaster-sd "governments/lancaster-sd/inbox/2026-27 gfb lancaster sd.pdf"
```

File names contain spaces, so keep the quotes. **Each line in a code block is one command:** paste and run them one at a time, or paste the whole block. Never join two lines into one. **Every `python` command below needs the project's virtual environment (venv) switched on first:** see [Python setup](#python-setup).

## 1. What you need

- **Python with the project's packages:** see [Python setup](#python-setup).
- **The PDE-2028 form for each year** ("Final General Fund Budget"). See [Finding the budget PDFs](#finding-the-budget-pdfs) below.
- **The template folder:** `docs/templates/school_district/` (its [README](../templates/school_district/README.md) lists every `FILL` marker).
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

The pilot carries **six years** of the form, 2021-22 to 2026-27, all from the state's GFB address above: `2021-22 gfb lancaster sd.pdf`, `2022-23 …`, `2023-24 …`, `2024-25 …`, `2026-27 …`, plus the district copy of 2025-26 (`25-26 budget.pdf`, the same form printed 7/8/2025). Two things to know when you copy this:

- The **2022-23 filing** carries the whole form twice (pages 7–35 and 37–65, identical). Its book reads the first copy; `pages:` in the book YAML must point at that copy's pages.
- The district's own Past Budgets page labels its files a year off from the forms inside them (its "Budget 2024-2025" link opens the form whose year ends 6/30/2024). The form's own dates win: the year it closes on is the `book_year`.

With six forms the site shows the whole run: the Fund Balance from $30.6M at 6/30/2021 to −$8.4M at 6/30/2026, and total indebtedness from $186.0M to $301.4M, with five dates carrying two estimates (2022, 2023, 2024, 2025 and 2026) because each form prints the date it opens with as well as the one it closes.

## 2. Steps

### Step 1. Copy the template and fill the markers

```bash
cp -R docs/templates/school_district governments/<id>
rm governments/<id>/README.md
mkdir -p governments/<id>/inbox governments/<id>/sources
```

For Lancaster:

```bash
cp -R docs/templates/school_district governments/lancaster-sd
rm governments/lancaster-sd/README.md
mkdir -p governments/lancaster-sd/inbox governments/lancaster-sd/sources
```

This makes the folder `governments/<id>/` (`government.yaml`, `mapping/`, `content/about.yaml`, `notes/`, `books/README.md`). Three files hold `<FILL: ...>` markers: `government.yaml`, `mapping/funds.csv` and `content/about.yaml` (the template [README](../templates/school_district/README.md) lists every marker). Replace each marker, including its `<FILL: ` and `>`, and keep the quotes around your text. Leave the lines marked "safe default" alone.

**`government.yaml`.** `<FILL: id>` appears five times (the `id` line and four path lines); every one must be the folder name. The lines with markers, filled in for Lancaster:

```yaml
id: "lancaster-sd"
name: "School District of Lancaster"            # as the district names itself
short_name: "the School District"               # used in running text: "the School District spends ..."
sources_dir: "governments/lancaster-sd/sources"
pdf_path: "pdfs/lancaster-sd/"
data_path: "data/lancaster-sd/"
processed_dir: "data/processed/lancaster-sd"
text:
  switch_label: "School"                        # the word on the City / County / School switch: keep it to one short word
  possessive: "the School District of Lancaster's"   # a whole phrase that reads right before a noun: "the School District of Lancaster's budget"
  description: "School District of Lancaster, PA budget by function and object, from the district's state budget forms (PDE-2028)."
  tagline: "This is an independent project, not associated with the School District of Lancaster."
  footer: "An independent project that uses the School District of Lancaster's published state budget forms."
```

`description` is a full sentence for search engines and link previews, saying what the pages show. Compare the City's: "City of Lancaster, PA budget by department, bureau and line item, from the city's published budget books." Check the spelling of the reader-facing lines: they appear on every page.

**`mapping/funds.csv`.** The one marker is the `long_description`: a sentence or two for the Funds and terms page. Lancaster's row:

```
code_prefix,name,role,paid_by,description,long_description,paid_short,printed_names
,General Fund,primary,Local property taxes and state and federal payments,The district's main operating fund.,"Pays for teaching, buses, buildings and the district office. Most of it comes from local property and earned income taxes; the rest is state and federal money.",Mostly taxes,general fund
```

Put the text in double quotes if it contains a comma.

**`content/about.yaml`.** One marker: where the figures come from. For example:

```yaml
text:
  sources: "Every figure comes from the district's Final General Fund Budget, the state form PDE-2028 it files with the Pennsylvania Department of Education each year."
```

Check it:

```bash
python scripts/validate_config.py
```

With markers still in place it stops and lists every one with its file and line, which is the check working. Straight after copying the template:

```
governments/lancaster-sd/government.yaml, field id: '<FILL: id>' is not in the expected form: The government's id: lower case letters, digits and dashes.
governments/lancaster-sd/government.yaml, line 8: template marker '<FILL: id>' not filled in
governments/lancaster-sd/government.yaml, line 9: template marker '<FILL: full name>' not filled in
...
15 problem(s) in 3 of 74 files
```

Fill the lines it names until none is left. After filling every marker:

```
OK: 74 files valid (37 CSVs, 37 YAML/JSON)
```

To find a marker you missed: `grep -rn "FILL" governments/lancaster-sd` (it also lists template comments that mention FILL; only quoted `"<FILL: ...>"` values matter).

The new district is not in `site.yaml`, so it stays out of `--all` builds, checks and the site. Always pass `--gov <id>`.

### Step 2. Put the PDFs in `inbox/`

```bash
cp "<download folder>/<pdf-name>.pdf" governments/<id>/inbox/
```

For Lancaster, with both years saved in the Downloads folder:

```bash
cp ~/Downloads/"2025-26 gfb lancaster sd.pdf" ~/Downloads/"2026-27 gfb lancaster sd.pdf" governments/lancaster-sd/inbox/
ls governments/lancaster-sd/inbox
```

```
2025-26 gfb lancaster sd.pdf
2026-27 gfb lancaster sd.pdf
```

Only copy files from pa.gov ([Finding the budget PDFs](#finding-the-budget-pdfs)). `parse` moves each PDF from `inbox/` to `sources/` once its checks pass, so `inbox/` shows what is still to do.

Steps 3 to 6 are done once per PDF. The examples use the 2026-27 form; repeat them with `2025-26 gfb lancaster sd` for the other year.

### Step 3. `read`

```bash
python scripts/budget.py read --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

For Lancaster:

```bash
python scripts/budget.py read --gov lancaster-sd "governments/lancaster-sd/inbox/2026-27 gfb lancaster sd.pdf"
```

```
Processed 1 PDF(s):
  2026-27 gfb lancaster sd.pdf: text source, 31 pages, 5133 words -> .../governments/lancaster-sd/review/2026-27 gfb lancaster sd
```

It writes `governments/<id>/review/<pdf-name>/`, with one `pages_NNN.md` text file per page and `words.tsv`. Look for `text source`: the form has a text layer. `ocr source` would mean a scanned copy; download it again from pa.gov.

### Step 4. `detect`

```bash
python scripts/budget.py detect --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

For Lancaster:

```bash
python scripts/budget.py detect --gov lancaster-sd "governments/lancaster-sd/inbox/2026-27 gfb lancaster sd.pdf"
```

```
2026-27 gfb lancaster sd.pdf: 31 pages classed -> governments/lancaster-sd/review/2026-27 gfb lancaster sd/headings.csv
  narrative: 31 page(s)
draft: governments/lancaster-sd/books/2026-27 gfb lancaster sd.yaml
  entity 'Lancaster SD', kind budget, budget year 2027, family pde2028, 1 layout(s)
  title '2026-2027 Final General Fund Budget'
  account codes: not read for a pde2028 book (no org + object code rows); no review-queue rows
  note: the title prints 2026-2027; stored as book_year 2027 (a July-June year is stored as its ending year)
```

It writes `review/<pdf-name>/headings.csv` and a **draft** book, `books/<pdf-name>.yaml`. Check the summary against the PDF's cover:

- `entity 'Lancaster SD'`: the state's name for the district, as printed on the form.
- `budget year 2027`: correct for 2026-27. A July-June year is stored as the year it ends in.
- `family pde2028`: the state form was recognised. Anything else means the file is not a PDE-2028 form.

Then open `books/<pdf-name>.yaml` and compare its `pages:` block with the PDF. Lancaster's 2026-27 draft says:

```yaml
pages:
  revenue_summary:
  - 5            # the one-page revenue summary
  revenue:
  - - 6          # revenue detail runs from page 6 ...
    - 7          # ... to page 7
  spending_summary:
  - 13           # the expenditure summary
  spending:
  - - 14         # expenditure detail, pages 14 to 17
    - 17
  balance:
  - 31           # the Fund Balance Summary
```

Open the PDF at each page and check the heading is the section named. If one is wrong, change the number. The 2025-26 form is 33 pages, so its numbers differ: check each year's book on its own.

### Step 5. `review`

```bash
python scripts/budget.py review --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
open "governments/<id>/review/<pdf-name>/index.html"
```

For Lancaster (two commands, one per line):

```bash
python scripts/budget.py review --gov lancaster-sd "governments/lancaster-sd/inbox/2026-27 gfb lancaster sd.pdf"
open "governments/lancaster-sd/review/2026-27 gfb lancaster sd/index.html"
```

```
2026-27 gfb lancaster sd: .../governments/lancaster-sd/review/2026-27 gfb lancaster sd/index.html
```

The first command writes `review/<pdf-name>/index.html`: one block per page with its detected kind, confidence, headings and word cloud, and a link to the page text. The second opens it in the browser. If the two get joined into one line, `budget.py` treats `open` and the `index.html` path as more PDFs and prints `Error reviewing open: ... words.tsv missing` and `Error reviewing index: ...`. The review page was still written; run `open` on its own.

Optionally check the page itself:

```bash
python scripts/check_review.py <id> "<pdf-name>"
python scripts/check_review.py lancaster-sd "2026-27 gfb lancaster sd"
```

```
OK .../governments/lancaster-sd/review/2026-27 gfb lancaster sd/index.html: 31 pages, kinds {'narrative': 31}, 31 low-confidence, 0 without text file
```

Do not worry that every page reads `narrative` with low confidence (the 2025-26 form had one `summary` page, the rest `narrative`). The page classifier doesn't know the form's sections yet (a known gap, see [section 3](#3-taking-it-to-the-site)). Use the review page to read each page's text; the reliable page map is the `pages:` block from step 4.

### Step 6. Mark the book reviewed

Open `governments/<id>/books/<pdf-name>.yaml`. Make two edits at the top: change `status: draft` to `status: reviewed`, **and delete the `_generated:` note** (it runs over two lines). You may put a `_reviewed:` line in its place saying what you checked.

Before (Lancaster's 2026-27 draft):

```yaml
status: draft
_generated: 'Written by scripts/detect_cover.py on 2026-11-30 from the form''s page titles. REVIEW BEFORE TRUSTING: check
  the entity, the book year and figure, and each section''s pages against the PDF. Set status: reviewed once checked.'
_review_notes:
- the title prints 2026-2027; stored as book_year 2027 (a July-June year is stored as its ending year)
```

After:

```yaml
status: reviewed
_reviewed: Checked entity, book year 2027 and the pages block against the PDF (revenue p5-7, spending p13-17, Fund Balance Summary p31).
_review_notes:
- the title prints 2026-2027; stored as book_year 2027 (a July-June year is stored as its ending year)
```

Leave `_review_notes` as it is. Changing the status alone is not enough. Parse refuses a book that still has `_generated`, and says so:

```
REFUSED: 2026-27 gfb lancaster sd.pdf: book still carries its generated draft note; parse needs a reviewed book (set status: reviewed in governments/lancaster-sd/books/2026-27 gfb lancaster sd.yaml)
```

Repeat steps 3 to 6 for every year's PDF.

### Step 7. `parse`

```bash
python scripts/budget.py parse --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

For Lancaster, both years:

```bash
python scripts/budget.py parse --gov lancaster-sd "governments/lancaster-sd/inbox/2025-26 gfb lancaster sd.pdf"
python scripts/budget.py parse --gov lancaster-sd "governments/lancaster-sd/inbox/2026-27 gfb lancaster sd.pdf"
```

```
2025-26 gfb lancaster sd.pdf: 147 line items, 0 positions; checks 61 passed, 0 acknowledged, 0 UNREVIEWED; income 38, spending 109, staffing 0, balance 14; checks -> governments/lancaster-sd/review/2025-26 gfb lancaster sd/checks.csv
  moved to governments/lancaster-sd/sources/2025-26 gfb lancaster sd.pdf
2026-27 gfb lancaster sd.pdf: 145 line items, 0 positions; checks 61 passed, 0 acknowledged, 0 UNREVIEWED; income 76, spending 216, staffing 0, balance 24; checks -> governments/lancaster-sd/review/2026-27 gfb lancaster sd/checks.csv
  moved to governments/lancaster-sd/sources/2026-27 gfb lancaster sd.pdf
```

The line to look for is `0 UNREVIEWED`: every check passed or is explained. (The `income`, `spending` and `balance` counts are for the district's files so far, so the second year's include the first.) Parse writes:

- `data/processed/<id>/` (`budget_long_*.csv`, `line_items_*.csv`, `validation_*.csv`, `fund_balance_*.csv`, `fund_balance_checks_*.csv`);
- `governments/<id>/data/` (`income.csv`, `spending.csv`, `balance.csv`, `staffing.csv`);
- `governments/<id>/review/<pdf-name>/checks.csv`;
- and it moves the PDF from `inbox/` to `sources/`.

Open `checks.csv` (in a spreadsheet, or `open "governments/lancaster-sd/review/2026-27 gfb lancaster sd/checks.csv"`). Every row must have `passed` = `True`. `printed` is what the form says; `computed` is our sum of the lines; `max_abs_diff` is the gap, allowed up to $5 per cell. Rows from Lancaster's 2026-27 form:

```
stage,level,label,source_page,members,max_abs_diff,passed,acknowledged,printed,computed
extract,function_total,function 1100 Regular Programs - Elementary / Secondary: object lines = printed Total,14,8,0,True,,118284282,118284282
extract,function_summary,function 1100 Regular Programs - Elementary / Secondary: detail Total = summary line,13,1,0,True,,118284282,118284282
extract,revenue_total,revenue: detail lines = printed detail total,7,38,0,True,,301400000,301400000
extract,spending_total,spending: detail lines = printed detail total,17,107,0,True,,300800000,300800000
balance,fund_balance_chain,ending balance = beginning balance + revenues - expenditures,31,3,0,True,,-7807459,-7807459
```

Read the first row as: function 1100's 8 object lines on page 14 add up to $118,284,282, which is the printed Total. The second: that Total matches function 1100's line on the summary page 13. The last: the Fund Balance Summary on page 31 adds up (a negative ending balance is what this form prints, not an error). The full list of checks is written by `scripts/extract_pde2028.py` into `review/<pdf-name>/checks.csv`.

If a row fails, compare `printed` with `computed` on the page in `source_page` and find which is wrong. A wrong page in the book's `pages:` block is the usual cause: fix it and parse again. **Never widen the $5 tolerance.** If the printed form itself is wrong, go to step 8. A printed amount on a section page that no rule reads is reported as a failed `unread` check, never dropped.

To find failed rows quickly:

```bash
grep ",False," "governments/lancaster-sd/review/2026-27 gfb lancaster sd/checks.csv"
```

No output means none failed.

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

### Step 8. `known_issues.csv`: only for a real print error

If the form itself misprints a total (the lines are right and the printed figure does not add up), add one row to `governments/<id>/notes/known_issues.csv`:

| Column | What to write | Example |
|---|---|---|
| `source_doc` | The PDF's file name | `2026-27 gfb lancaster sd.pdf` |
| `source_page` | The page of the wrong total | `7` |
| `label` | The failed check's `label`, copied exactly from `checks.csv` | `revenue 9000 Other Financing Sources: detail lines = printed subtotal` |
| `note` | What is wrong and how you know, in plain words | see below |

A made-up example of the shape (Lancaster's forms needed none; every check passed):

```
source_doc,source_page,label,note
2026-27 gfb lancaster sd.pdf,7,revenue 9000 Other Financing Sources: detail lines = printed subtotal,"EXAMPLE: the printed 9000 subtotal is $1,000 above the sum of its four lines; each line was read correctly and the digits were confirmed against the page."
```

A real one from the City's file, for the level of evidence expected:

```
2026-Adopted-Budget-2026.pdf,220,Water Expenses,"Printed 2026 PROPOSED Water - Expenses total 38,965,502 is 79,215 above the sum of the 7 Water bureau totals (38,886,287). Each bureau total matches its own line items. Other columns agree within $1. Digits confirmed against the page image."
```

Parse again: the check then counts as `acknowledged` rather than `UNREVIEWED`, and the site lists the note on its About panel. Do not use this to excuse a reader bug or a wrong page in your book file: only a misprint in the form belongs here.

### Step 9. Decide the mapping

Step 9 is the mapping. Five of its files are drafted by `python scripts/budget.py --gov lancaster-sd --all`: `mapping/units.csv` (the state's default function table), `mapping/income_sources.csv` (the default names), `mapping/debt.csv`, `mapping/actuals.csv` and `mapping/tax_rates.csv`. A drafter appends rows and fills blank cells, never overwrites one you wrote, and the to-do list it prints names what is left for you. `mapping/income_rules.csv` and the notes are not drafted.

These are your decisions, written into three files in `governments/<id>/mapping/`. They use the files `parse` wrote in step 7, so write them once every year's form has parsed. The School District build (section 3) applies them; a file that is missing or has only its header row means "no decisions yet" (every function is its own department, every revenue line counts as income, income is grouped by the printed groups).

The parsed data keeps the form's own grammar (the `governments/<id>/data/*.csv` files `parse` writes are local working copies, git-ignored and not committed; the site reads `data/processed/`). Each spending line's `department` is the printed function, its `category` the printed object, and its `account_code` is function-object. A line from `governments/lancaster-sd/data/spending.csv`:

```
fiscal_year,figure,fund,department,unit,account_code,account_name,category,amount,source_doc,source_page
2027,budget,General Fund,1100 Regular Programs - Elementary / Secondary,,1100-100,Personnel Services - Salaries,100 Personnel Services - Salaries,55417121,2026-27 gfb lancaster sd.pdf,14
```

reads: in 2026-27, function 1100 (regular classroom teaching) budgets $55,417,121 for object 100 (salaries), printed on page 14. Income lines carry the four-digit revenue code as `account_code` and the printed 1000s group as `category` (`6000 Revenue from Local Sources`).

#### 9a. `mapping/units.csv`: how spending is grouped

The form spends through 18 functions in Lancaster's 2026-27 budget, from `1100 Regular Programs - Elementary / Secondary` ($118,284,282) to `5100 Debt Service / Other Expenditures and Financing Uses` ($20,420,508). To list your district's functions, year by year:

```bash
cut -d, -f1,4 governments/lancaster-sd/data/spending.csv | sort -u
```

```
2026,1100 Regular Programs - Elementary / Secondary
2026,1200 Special Programs - Elementary / Secondary
2026,1300 Vocational Education
...
```

The site shows two levels: departments, and units under them. You decide what they are. One natural choice follows the state's own grouping by thousands: departments are the groups (1000 Instruction, 2000 Support Services, 3000 Noninstructional Services, 5000 Other Financing Uses), and units are the functions. One row per department, then one per unit:

| Column | What to write | Example |
|---|---|---|
| `department` | The department's name, as the site shows it | `Instruction` |
| `unit` | Empty on the department's own row; on a unit row (and on a `whole-department` row), the function exactly as `spending.csv` prints it in `department` | `1100 Regular Programs - Elementary / Secondary` |
| `kind` | `department` for the department's row; `bureau` for a unit under it; `whole-department` for a department with no units | `bureau` |
| `division`, `chart_page`, `descriptions`, `aliases` | Leave empty (the City uses them for its org chart) | |
| `notes` | Where on the form you found it | `Form function 1100 (p14).` |

A start of Lancaster's file (add every function the command above lists):

```
department,unit,kind,division,chart_page,descriptions,aliases,notes
Instruction,,department,,,,,"Form functions 1000-1999 (expenditure detail p14-15): teaching, special education, vocational and pre-K programs."
Instruction,1100 Regular Programs - Elementary / Secondary,bureau,,,,,Form function 1100 (p14).
Instruction,1200 Special Programs - Elementary / Secondary,bureau,,,,,Form function 1200 (p14).
Support Services,,department,,,,,"Form functions 2000-2999 (p15-16): student services, administration, buildings, buses."
Support Services,2700 Student Transportation Services,bureau,,,,,Form function 2700 (p16).
Other Financing Uses,5100 Debt Service / Other Expenditures and Financing Uses,whole-department,,,,,"Form function 5100 (p17): debt payments and transfers out. One function, so no units under it; the row names the function in unit."
```

A function the file does not list is shown as its own department, so you can start with a few rows; Lancaster's `mapping/units.csv` writes the grouping above (the file's four department rows are Instruction, Support Services, Noninstructional Services and Debt & Other Financing, with all 18 functions under them), so 18 spending functions and 4 revenue groups become 8 departments.

The site's words for these levels come from `kinds/school_district.yaml`: today "Area" for a department (the state form's 1000s group) and "Function" for a unit. If you group differently, those words should change too (see [section 4](#4-decisions-you-make-in-the-pilot)). Write the decision down there either way.

#### 9b. `mapping/income_rules.csv`: what is not income

The site's Income figures count only **money coming in from outside**: taxes, state and federal money, tuition, interest, donations. Some lines in the form's revenue section are not that. They are the district moving its own money around, and counting them would make income look bigger than it is. `income_rules.csv` lists those lines, one row each. **A line with no row is counted as income**, so you only write rows for exceptions.

Find the lines to decide on with this command (one line; change `lancaster-sd` to your id):

```bash
grep -E 'ransfer|llocation|ndirect|und [Bb]alance|Financing' governments/lancaster-sd/data/income.csv
```

It prints every revenue line in the form's 9000 group ("Other Financing Sources"), plus any line whose name contains a word the site's check treats as suspicious (transfer, allocation, indirect, fund balance). For the School District of Lancaster's 2025-26 and 2026-27 forms it prints seven lines, one per year per line (columns: year, figure, fund, -, -, **code**, **name**, group, **amount**, PDF, **page**):

```
2026,budget,General Fund,,,7340,State Property Tax Reduction Allocation,7000 Revenue from State Sources,8711623,2025-26 gfb lancaster sd.pdf,6
2026,budget,General Fund,,,9200,"Proceeds from Extended Term Financing, Leases, and Other Right-to-Use Arrangements",9000 Other Financing Sources,4000000,2025-26 gfb lancaster sd.pdf,7
2026,budget,General Fund,,,9350,Enterprise Fund Transfers,9000 Other Financing Sources,250000,2025-26 gfb lancaster sd.pdf,7
2027,budget,General Fund,,,7340,State Property Tax Reduction Allocation,7000 Revenue from State Sources,8723338,2026-27 gfb lancaster sd.pdf,6
2027,budget,General Fund,,,9200,"Proceeds from Extended Term Financing, Leases, and Other Right-to-Use Arrangements",9000 Other Financing Sources,3000000,2026-27 gfb lancaster sd.pdf,7
2027,budget,General Fund,,,9350,Enterprise Fund Transfers,9000 Other Financing Sources,250000,2026-27 gfb lancaster sd.pdf,7
2027,budget,General Fund,,,9800,Intrafund Transfers In,9000 Other Financing Sources,16000000,2026-27 gfb lancaster sd.pdf,7
```

That is four different codes. One row in `income_rules.csv` covers a code in every year, so you decide each code once.

**For each line, decide what it is.** The state's [Chart of Accounts](https://www.pa.gov/content/dam/copapwp-pagov/en/education/documents/schools/grants-and-funding/school-finances/comptrollers-office/chart%20of%20accounts%202026-2027.pdf) defines every code; search it for the four digits. Then pick a `class`:

| `class` | Means | Effect on the site |
|---|---|---|
| `transfer` | Money moved in from another of the district's own funds, or between programs inside the same fund | Left out of income everywhere |
| `borrowing` | Money the district receives by borrowing: bond and note proceeds, extended-term financing, leases, right-to-use agreements | Left out of income. The form itself classes these as other financing sources, "separately from revenues"; the site says how much borrowed money fills the gap between income and spending |
| `charge` | A charge one of the district's funds pays another for services | Kept in the receiving fund's income, labelled, left out of the All funds total |
| `draw` | Money taken from savings (fund balance) to balance the budget | Left out of income. The state form has no such revenue line (its savings are on the Fund Balance Summary page), so you shouldn't need it |
| `income` | The name looks like one of the above, but it really is outside money | Counted as income. The row records that you checked it, so the check stops flagging it |

**The row's five columns:**

| Column | What to write | Example |
|---|---|---|
| `code` | The four-digit code, exactly as in `income.csv` | `9800` |
| `fund` | Leave empty. The form has only the General Fund | |
| `class` | One of the five above | `transfer` |
| `lines` | The line's name as printed | `Intrafund Transfers In` |
| `evidence` | Why, with the form page and the Chart of Accounts' own words. Put it in double quotes if it contains a comma | see below |

**Worked examples, using the four Lancaster codes above** (2026-27 amounts):

1. **9800 Intrafund Transfers In ($16,000,000, p7) → `transfer`.** The Chart of Accounts says: "Proceeds received from one program or activity from another program or activity within the same fund ... reported here as a transfer in, NOT as revenues". It is the district's own money moving inside the General Fund.
2. **9350 Enterprise Fund Transfers ($250,000, p7) → `transfer`.** "Fund transfers from an Enterprise Fund" (sub-code 9351 is the Food Service Fund). It is money from another of the district's own funds.
3. **7340 State Property Tax Reduction Allocation ($8,723,338, p6) → `income`.** The word "Allocation" makes the check flag it, but it is real state money: "Revenue received from the Commonwealth of PA designated for school district property tax reduction" (Act 1 of 2006). The row marks it as checked.
4. **9200 Proceeds from Extended Term Financing ($3,000,000, p7) → `borrowing`.** This is borrowed money (loans and leases). The Chart of Accounts defines 9200 as "proceeds from extended term financing agreements, leases, and SBITAs" and says the whole 9000 group is "classified separately from revenues", so it is not income. The site leaves it out and names it when it explains what fills the gap between income and spending.

The finished file:

```
code,fund,class,lines,evidence
9800,,transfer,Intrafund Transfers In,"Form p7, 9000 Other Financing Sources. Chart of Accounts 2026-27: proceeds from another program within the same fund, reported as a transfer in, NOT as revenues."
9350,,transfer,Enterprise Fund Transfers,"Form p7, 9000 Other Financing Sources. Chart of Accounts 2026-27: fund transfers from an Enterprise Fund (9351 Food Service Fund)."
9200,,borrowing,"Proceeds from Extended Term Financing, Leases, and Other Right-to-Use Arrangements","Form p7, 9000 Other Financing Sources. Chart of Accounts 2026-27: 9200 is ""proceeds from extended term financing agreements, leases, and SBITAs"", and the 9000 group is ""classified separately from revenues"". Money the district borrows and must repay (the repayments are in function 5100), not revenue."
7340,,income,State Property Tax Reduction Allocation,"Form p6, 7000 Revenue from State Sources. Chart of Accounts 2026-27: revenue from the Commonwealth designated for property tax reduction (Act 1 of 2006). Outside money; ""Allocation"" is only in the name."
```

Other lines you may meet in another district's or year's form:

| Code and name | Usual decision | Why |
|---|---|---|
| 9100 Sale of Bonds / Notes | `borrowing` | borrowed money |
| 9300 Interfund Transfers In (and other 93xx) | `transfer` | from another of the district's funds |
| 9400 Sale of or Compensation for Loss of Fixed Assets | no row (income) | money from outside, for property sold or insured losses |
| 9900 Other Financing Sources Not Listed Elsewhere | look it up in the district's own budget book; usually no row | the form gives no detail |
| 6970 Services Provided Other Funds | `charge` | one of the district's funds paying another for services such as printing (rare in the General Fund) |

Use the Chart of Accounts for the year of the form: codes and wording change a little each year.

**Check the file** after saving it (the venv must be on):

```bash
python scripts/validate_config.py
```

It should end `OK: 74 files valid (35 CSVs, 39 YAML/JSON)` (the count depends on your files). If a row is wrong it names the file, line and column, for example:

```
governments/lancaster-sd/mapping/income_rules.csv, line 3, column 'class': 'transfr' is not allowed; use one of: draw, transfer, charge, income
1 problem(s) in 1 of 74 files
```

The School District build (section 3) applies the file: `check_dataset.py --gov <id>` then fails on any look-alike line without a row, for example `FAIL 7340 State Property Tax Reduction Allocation (General Fund): looks like a draw, transfer or charge but has no rule`.

#### 9c. `mapping/income_sources.csv`: names for the income sources

The site's Income Sources panel shows income by source (each tax, the big state payments). Lines with no row here fall back to their printed 1000s group (`7000 Revenue from State Sources`). Write one row per revenue code you want named; several codes can share one source name, and their amounts are added together.

| Column | What to write | Example |
|---|---|---|
| `code` | The four-digit revenue code | `6111` |
| `fund` | Leave empty | |
| `source` | The name the site shows | `Real estate tax` |
| `evidence` | The line's printed name and page, and why it belongs to this source | `Line "Current Real Estate Taxes" in 6000 Revenue from Local Sources (form p6).` |

Lancaster's file names its 37 income lines in 19 sources; the 38th, `9200`, is borrowed money and has a rule in `income_rules.csv` instead. The names group only what the form itself puts together, and each row's evidence quotes the printed line: real estate tax takes `6111`, `6112` (new construction billed during the year) and `6400` (the same tax collected late); `6140` and `6150` are the Act 511 taxes; `7311`/`7312` are pupil transportation; `7810`/`7820` are the state's share of Social Security and pensions; Title II–IV, the vocational grant, other restricted grants and the bond interest subsidy are "Other federal grants"; the small state lines (orphans, vocational, migratory, building reimbursement, health services, Safe Schools) are "Other state aid". `9200` has no row: `income_rules.csv` classes it `borrowing`, so it never reaches the panel, and the pages name it where they explain the gap between income and spending.

The panel's note follows the file: a district that names no sources shows the kind file's sentence about the printed revenue groups; one that names them (as Lancaster now does) shows the City's sentence about following the account numbers.

`mapping/units.csv` can also name the four revenue groups, so a group's own page and the breadcrumb read plainly instead of "6000 Revenue from Local Sources". Lancaster's rows map them to Local revenue, State revenue, Federal revenue and Other financing; What changed still lists income by the form's printed groups (`6000`–`9000`), because that summary is built from the groups, not from this file.

To list your district's revenue lines, largest first:

```bash
cut -d, -f1,6,7,9 governments/lancaster-sd/data/income.csv | sort -t, -k4 -rn | head -20
```

```
2027,6111,Current Real Estate Taxes,85734805
2026,6111,Current Real Estate Taxes,81541651
2027,7111,Basic Education Funding-Formula,80777920
...
```

(A name that contains a comma shifts its row's columns; read that row in `income.csv` itself.) A start of Lancaster's file:

```
code,fund,source,evidence
6111,,Real estate tax,"Line ""Current Real Estate Taxes"" in 6000 Revenue from Local Sources (form p6)."
6112,,Real estate tax,"Line ""Interim Real Estate Taxes"" (p6): tax on new construction billed during the year, so it is counted with the real estate tax."
6150,,Earned income and other Act 511 taxes,"Line ""Current Act 511 Taxes - Proportional Assessments"" (p6). The form prints one total; the Chart of Accounts puts earned income tax and real estate transfer tax under 6150."
7111,,Basic education funding,"Line ""Basic Education Funding-Formula"" in 7000 Revenue from State Sources (p6)."
7820,,State share of pensions,"Line ""State Share of Retirement Contributions"" (p6)."
```

To put a quote inside a quoted field, double it (`""Current Real Estate Taxes""`).

#### 9d. `mapping/debt.csv`: what the district owes

The form prints a **Schedule of Indebtedness** (Lancaster: pages 20–25, headed "Schedule Of Indebtedness (DEBT)"): each fund's `0510` Bonds Payable, `0520` Extended-Term Financing Agreements, `0530` Lease and Other Right-To-Use Obligations, `0540` Accumulated Compensated Absences, `0550` Authority Lease Obligations, `0560` OPEB and `0599` Other Noncurrent Liabilities, at two dates (its prior 30 June, estimated, and the budget year's 30 June, projected), then the fund's printed Total, the Short-Term Payables block and **TOTAL INDEBTEDNESS**.

The reader `extract_pde2028.py` writes the schedule to `data/processed/lancaster-sd/debt_<book>.csv`, and `derive_debt.py` drafts one row per printed line and total into the file, with the printed line as `evidence`. Check the drafted rows against the form. The columns are:

| Column | What to write |
|---|---|
| `as_of` | The date the figure is at, `YYYY-MM-DD` |
| `fund` | The fund the form's block names |
| `kind` | `line` (one 05xx row), `long_term_total` (the fund's printed Total), `short_term` (the Short-Term Payables row), `total_indebtedness` (the printed TOTAL INDEBTEDNESS) |
| `code` | The 05xx code, or `total` / `short` for the printed totals |
| `name` | The line's name as printed |
| `amount` | The printed amount |
| `source_doc`, `source_page` | The form and the page it is on |
| `evidence` | The printed heading or total the row comes from |

Rows keep their document, so two forms' estimates of one date stay two estimates, as the Fund Balance Summary does. `build_school.py` (`build_debt()`) writes them into `budget.json` `debt`, the Fund Balance page prints them under **What the District Owes** (newest form per date, the older estimate named under the table), and `check_school.py` re-adds each fund's lines to its printed total and the long-term plus short-term payables to the printed TOTAL INDEBTEDNESS.

For Lancaster the schedule shows `0510` bonds of $150.0M at 6/30/2025 and $266.0M at 6/30/2026 (the 2025–26 form projected $150.0M for that date), $255.0M projected for 6/30/2027, $5.4M of compensated absences throughout, and $30.0M of short-term payables at every date. `0520` and `0530` print no balance even though the revenue side shows `9200` proceeds of $4.0M (2025–26) and $3.0M (2026–27): the year's new financing is not yet an outstanding balance on the schedule, which is worth asking the district about.

**The audit's own debt note: `mapping/audited_debt.csv`.** The ACFR's Note 8 prints the governmental activities' general-obligation debt with its beginning balance, additions, reductions and ending balance, plus the bond discount and premium it carries; `build_audited_debt()` puts it in `budget.json` `audited_debt` and the Fund Balance page prints it under the form's debt table, with a note that sets the auditor's 30 June 2025 $266,589,000 (face) against the form's $150,000,000 for the same date and explains the schedule's $116.0M step as its earlier estimate meeting the audited figure. The audit already showed $218,939,000 at 30 June 2024, $57.9M more than the 2024–25 form's estimate for that date, so the schedule lagged a year before FY2025's $75,165,000 of additions. `check_school.py` `check_audited_debt()` re-adds each line's beginning + additions − reductions to its printed ending, and the lines to the printed total. The note covers the whole general-obligation debt, not one fund's block: never add it to the form's rows.

### The audits: `mapping/actuals.csv`

The ACFR's **Budgetary Comparison Statement – General Fund** prints the final budget and the actual side by side (revenues by source, spending by function, other financing, net change, beginning and ending fund balance). `extract_county_acfr.py` reads that statement into `data/processed/lancaster-sd/actuals_acfr_<year>.csv`, and `derive_actuals.py` drafts one row per line and column into `mapping/actuals.csv` (`budget`, `actual`, with the page). You fill each drafted row's `evidence`. Three years are there now (2022–23, `ACFR-2023.pdf` p. 44; 2023–24, `ACFR-2024.pdf` p. 43; 2024–25, `ACFR-2025.pdf` p. 47 — beginning 7,955,681, net change (17,599,083), ending **(9,643,402)**).

**Downloading the ACFR when `curl` gets a 403.** `sdlancaster.org` refuses `curl` whatever the user agent, but the browser reads the file: open the site, fetch the PDF path from the page's own origin, and save the bytes (or use a copy the owner downloaded in the browser). Check `file -b` says PDF and record the SHA-256; the 2024–25 file is 9,615,074 bytes, `601175e5…e9d9853`.

**The 2025 statement's page shape differs from 2023/2024's in three ways** the reader now handles: its fund-balance lines print as "Fund Balance - Beginning of Year" and "FUND BALANCE - END OF YEAR" rather than "Beginning of year"/"End of year"; its "EXCESS (DEFICIENCY) OF REVENUES OVER (UNDER) EXPENDITURES" label wraps in capitals across two lines, where the older books lower-case the second line; and it prints a Facilities Acquisition line with no sub-total of its own, so a sub-total's block is the run of lines under its own heading, not every line since the last total.

`build_school.py` `build_actuals()` writes it to `budget.json` `actuals`; `check_school.py` re-adds each column's revenues, spending and financing to its net change and the net change to the ending balance. The page prints it as **What the Audits Show**.

Two things the statements show that the forms do not: the audit groups **transfers out** and borrowed money under other financing, so its "expenditures" run below the form's; and the transfers out were far larger than budgeted — $3.5M budgeted against **$16.1M** actual in 2022–23 and **$16.6M** in 2023–24. That is the only record of money being moved between funds at this size, and it is why the site does not treat the 2026–27 `9800` transfer as income.

### The tax rate: `mapping/tax_rates.csv`

Each form's "Comparison of Tax Rate Changes to Index" page prints the millage for the year and the year before, with the Act 1 index. `derive_tax_rates_pde2028.py` drafts one row per year into `mapping/tax_rates.csv` (2021–22 22.6731 → 2026–27 26.6749) from the page the reader writes, which `features.tax_estimate: auto` turns into the **Tax Calculator** page: the rate table and a box that puts the rate on an assessed value. The Act 1 index stays in each row's evidence; the page says a rate is tested against it but does not test it.

### The Fund balance page

`build_pages.py` gives a government whose `budget.json` has both `reserve` and `debt` one more address, `/<route>/fund-balance`: the Fund Balance view (the estimate at each date, how the balance changes, the two estimates, What the District Owes, what the balance is made of, and the balance by year), linked in the header between **What changed** and **Tax Calculator**. `manifest.py` sets the same rule as `fund_balance_page`, which is what shows or hides that link; City and County keep their reserve as a Fund-list view only. The Overview keeps a compact **Fund Balance and Debt by Year** panel (two line charts side by side — the printed balance and the printed total indebtedness, each on its own dollar scale, one point per 30 June at the newest form's figure for that date, the axis caption saying where a scale starts when it is not zero, with the values in a "Show values" fold-down and a footnote where two forms give a balance), and the Fund list's Fund balance entry opens the page rather than drawing the balance twice.



### Step 10. Tax rates: check the drafted rows

**Check the drafted rates.** `budget.py --gov lancaster-sd --all` drafts `mapping/tax_rates.csv` from each form's tax page (`derive_tax_rates_pde2028.py`, which reads the page the reader writes). The form prints its rates on the Real Estate Tax Rate Report (pages 8–12). The to-do list names any cell that differs from the form; the rows below show what the drafted rows should say. The policy note is yours to write. Do this step once you want the district's "What would you pay?" page, and only after the three points in [section 4](#4-decisions-you-make-in-the-pilot) under D2 are settled.

**What the form prints** (Lancaster's 2026-27 form; the letters are the form's own labels on p8–p9):

| Line | What it is | 2025-26 | 2026-27 | Where |
|---|---|---|---|---|
| `b` | Real estate mills | 25.4775 | 25.4775 (prior year) | p8 |
| `l` | Real Estate Tax Rate | — | **26.6749** | p8 |
| `p` | Maximum mills based on the index | — | 26.7258 | p9 |
| `q` | Mills in excess of the index | — | 0.0000 | p9 |
| `s` | Millage rate within the index? | — | Yes (index 4.9%) | p9 |
| — | Levy needed (`k`) / prior year's levy (`f`) | 93,724,352 | 98,328,963 | p8 |
| — | Assessed value (`a` / `d`) | 3,678,710,700 | 3,686,198,000 | p8 |
| — | Homestead exclusion per property | 33,271.85 | 32,153.56 | p9 |
| — | Homestead/farmstead properties | 10,283 | 10,176 | p9 |
| — | Median assessed value of homesteads | 115,000 | 115,200 | p9 |

p12 states the change in words as well: `25.4775 → 26.6749, 4.70%, Yes, index 4.9%`. That line is the quickest check that you copied the right two numbers.

**Write the rows** in `governments/<id>/mapping/tax_rates.csv`. One row per rate, in force for that year before any change the budget makes:

```
tax,year,label,rate,unit,assessed_year,account,source,evidence
real_estate,2026,2025–26,25.4775,mills,2026,,2026-27 gfb lancaster sd.pdf#page=8,"b. Real Estate Mills 25.4775 (the 2025-26 rate this form compares against)"
real_estate,2027,2026–27,26.6749,mills,2026,,2026-27 gfb lancaster sd.pdf#page=8,"l. 2026-27 Real Estate Tax Rate 26.6749, computed on the 2026-27 assessed value of $3,686,198,000 (d), with the base mills subject to the index still 25.4775, ""if no reassessment"""
```

- `tax`: `real_estate` (mills on assessed value) or `earned_income` (percent). A PDE-2028 form prints the earned income rate only on its Act 1 page (`6151`, "%"), where a district has one.
- `year`: the tax year the site's tax page compares (`site.yaml` `tax_estimate.this_year` and `next_year`). **The form labels rates by school year, not tax year.** Work out which calendar year the county bills each rate in from the county's millage table (Lancaster's table prints `25.4776` for `2025-2026 School`), write the choice down, and if the district's 2026-27 rate is billed in 2026, both years move down by one from the example above.
- `assessed_year`: the county roll the rate is levied on, **not** the form's school-year label. Lancaster's 2026-27 rate applies to the 2026 assessment (p8 `d`, $3,686,198,000 — the 2025-26 roll plus new construction), so it names 2026, the same roll as the row above it: the tax page then asks for one value, and the reassessment note stays off the district's page. A rate across a reassessment names the new roll (the City's 2027 row names 2027), and the page asks for two values.
- `account`: **leave it empty.** The schema takes a City/County `org-object` code (`1001-400000`) or a plain code, but a school rate is not booked to one budget line. A blank `account` also means a `policy_notes.csv` row cannot attach a step to this rate: the rate row's own figure is the one shown.
- `source`: `<pdf>#page=N` under `web/pdfs/<route>/`, an `https://` address, or `user-provided; …` when no document prints it (the page then says so).
- `evidence`: the form's own words or table row, so the next reader can check it.

**Then the site's own settings:** `government.yaml` gets `features.tax_estimate: auto`, and `site.yaml` needs the tax page's years and groupings — `this_year`, `next_year`, a `combinations` entry naming the governments whose rates add up for one property, `default.<id>` for the district's opening view, and a `lookup` address where a reader finds their assessed value. Without a combination that includes the district, its tax page has no grouping to show.

**Check it:** `python scripts/validate_config.py` (the CSV against its schema) and `python scripts/check_dataset.py --all` (or `--gov <id>`), whose "Tax rates for the tax estimate page" section validates every row, cross-checks a rate the government also prints as a context fact, and fails when `web/data/tax_rates.json` is out of date. Our code does **not** yet check the index arithmetic: compare your rows with p9 by hand (`26.6749 ≤ 26.7258`, excess `0.0000`, "within index Yes") until it does.

**Give the district a "What it costs you" block.** `notes/policy_notes.csv` (schema `schemas/csv/policy_notes.schema.json`) carries the rate change the home page reports, one row for the newest budget:

```
year,figure,item,text,source,account,rate_from,rate_to,unit,change_pct
2027,budget,Property tax,"The 2026-27 budget raises the real estate tax from 25.4775 to 26.6749 mills, 4.70% against the Act 1 index of 4.9%.",2026-27 gfb lancaster sd.pdf#page=12,,25.4775,26.6749,mills,4.70
```

`figure` is `budget` — a district shows one figure a year. `rate_from` must equal the year-before row in `tax_rates.csv` (`check_dataset.py` fails otherwise), and `unit` is `mills` or `%`. **Quote `text`**: an unquoted comma breaks the CSV and the schema rejects the row. Leave `account` empty (a district's rate is not booked to one line; see step 10). `build_school.py` writes the rows into `changes.json` `policy`; the home's **What it costs you** block and the What changed tax tile read them. A rate levied on the assessment as it stands — not a reassessed one — is named as such under the block, from the rate rows' `assessed_year`.

## 3. Taking it to the site

Once every year's form has parsed (step 7) and the mapping is written (step 9), build the district's site data and check it. The tax page's rates are a separate step (step 10):

```bash
python scripts/build_dataset.py --gov <id>
python scripts/check_dataset.py --gov <id>
```

`build_dataset.py` sees that the district's books are `layout_family: pde2028` and runs the School District build (`scripts/build_school.py`); `check_dataset.py` runs its check (`scripts/check_school.py`).

**Not listed, not published.** A district is on the site only when `site.yaml` `governments` lists it; Lancaster is listed and published with the City and the County. A district you have not listed is skipped by `--all`, and the site keeps the City's and County's pages; to verify one while it is unpublished, send the output to a scratch folder and check that instead (the last two commands in the Lancaster example below; `--data` takes the same folder):

**What the build writes.** Three files in `web/data/<id>/` (`budget.json`, `changes.json`, `conflicts.json`), a fresh `web/data/manifest.json`, and the address pages (`web/<route>/…/index.html`, for this district `web/school/…`) only when the district is listed in `site.yaml`. These are generated at build time and are not committed, published or not. Until the district is listed they are a preview: after you have looked at them, delete the folder (`rm -rf web/data/<id>`), and `git status --short` stays clean because `web/data/` is not tracked. Lancaster's are kept, the district being published:

```bash
rm -rf web/data/<id>                  # only for a district you have not listed
git status --short                    # clean: web/data/ is not tracked
```

`web/data/` is already git-ignored (the site JSON is build output, never committed), so there is no rule to add here and nothing to take out of Git when you preview a district.

What the build does:

- **One Budget figure per year**, from the form for that year. The year is the book file's `book_year` (step 6), never the PDF's name: a form saved as `25-26 budget.pdf` is still 2025-26.
- **Spending** is grouped by your `mapping/units.csv` (step 9a): a function the file lists goes under its department; a function it does not list is shown as its own department. **Income** is grouped by the form's 1000s groups (`6000 Revenue from Local Sources`, …), or by your `mapping/income_sources.csv` names where it has rows (step 9c).
- **What is not income** comes from your `mapping/income_rules.csv` (step 9b): those lines stay in the printed revenue, but not in the income figures.
- **Every total the form prints** (each function's Total, each 1000s group's Total, each revenue group's subtotal, total revenue, total expenditures, on the detail and the summary pages) is kept as printed with its page. It is flagged only if the lines miss it by more than rounding.
- **The Fund Balance Summary** becomes the district's balance page (named by `display.reserve_name` in `government.yaml`): for each form, the beginning balance, revenues, expenditures and ending balance with their July–June dates. One form's ending balance and the next form's beginning balance for the same day are two separate estimates; they are listed side by side with the difference, never joined into one chain.
- **What changed**: the newest year against the year before, line by line.

The check recomputes all of it from the parsed CSVs and must end **`0 series mismatches`**. Any `FAIL` line names what disagrees; a revenue line that looks like a transfer but has no row in `income_rules.csv` is one (step 9b).

For Lancaster (both forms parsed; `income_rules.csv` with the three rows of step 9b; `units.csv` and `income_sources.csv` still header-only):

```bash
python scripts/build_dataset.py --gov lancaster-sd
python scripts/check_dataset.py --gov lancaster-sd
```

```
Books: 25-26 budget.pdf (book_year 2026; used for 2026), 2026-27 gfb lancaster sd.pdf (book_year 2027; used for 2027)
  2026|budget   147 lines  revenue    282,998,632  income    278,748,632  spending    281,548,710  from 25-26 budget.pdf
  2027|budget   145 lines  revenue    301,400,000  income    282,150,000  spending    300,800,000  from 2026-27 gfb lancaster sd.pdf
  printed totals: 112, flagged 0
  not in mapping/units.csv (each its own department): 4
  2026|budget Fund Balance: beginning    5,288,662 (2025-06-30)  ending    6,738,584 (2026-06-30)  from 25-26 budget.pdf
  2027|budget Fund Balance: beginning   -8,407,459 (2026-06-30)  ending   -7,807,459 (2027-06-30)  from 2026-27 gfb lancaster sd.pdf
  2026-06-30: 2026 form ending 6,738,584 vs 2027 form beginning -8,407,459 (two estimates, difference -15,146,043; not chained)
Conflicts: 0 (web/data/lancaster-sd/conflicts.json)
  budget.json: 64,167 bytes
  conflicts.json: 3 bytes
  changes.json: 12,768 bytes
Manifest: web/data/manifest.json (76,400 bytes)
Pages: 107 address pages + web/404.html under web/ (scripts/build_pages.py)
```

Read it as: in 2026-27 the form prints $301,400,000 of revenue and other financing sources (p5-7), of which $282,150,000 is income: borrowing is not counted (`9200`, $3,000,000) and neither are the $16,000,000 of 9800 Intrafund Transfers In and the $250,000 of 9350 Enterprise Fund Transfers, by `income_rules.csv`. Spending is $300,800,000 (p13). All 112 printed totals match their lines. Spending is grouped by the state's own thousands groups (Instruction, Support Services, Noninstructional Services, Debt & Other Financing), and each group's total is the Total the form prints for it (p15–17), not this site's sum; the 18 functions sit under those four areas. The 2025-26 form expects to end the year (June 30, 2026) with $6,738,584; the 2026-27 form starts from −$8,407,459 for the same day. Both are shown, with the difference.

The check, shortened (it prints about 50 lines):

```
ok   2026|budget  from 25-26 budget.pdf (expected 25-26 budget.pdf, book_year 2026)
ok   2027|budget  from 2026-27 gfb lancaster sd.pdf (expected 2026-27 gfb lancaster sd.pdf, book_year 2027)
ok   2027|budget: 145 lines shown, 145 non-zero CSV rows
ok   58 account codes in 22 units and 8 departments (0 not in units.csv); unit and department totals add up in every series; income flags match the lines
ok   112 printed totals of 112 re-read with page and document, sums re-added; 0 over rounding
ok   2026-27 gfb lancaster sd.pdf: beginning -8,407,459 + revenues 301,400,000 - expenditures 300,800,000 = -7,807,459; printed ending -7,807,459
ok   2026-06-30: 2026 form ending 6,738,584 and 2027 form beginning -8,407,459 shown side by side (difference -15,146,043, two estimates, not chained)
ok   128 changed lines (expected 128), values, documents and pages
ok   all            revenue  2027|budget  changes.json    282,150,000  CSV    282,150,000
ok   revenue accounts not counted as income: {'transfer': 2}; no unreviewed look-alikes

0 series mismatches
```

The build writes `web/data/<id>/` (`budget.json`, `changes.json`, `conflicts.json`). Tax rates are drafted from the form (`derive_tax_rates_pde2028.py`, step 10), and the tax estimate stays off until you set `features.tax_estimate: auto`. The review page classes the form's pages `narrative`. What the engine gets wrong, it fixes as a generic change (no district name in code). You report what you hit.

### Previewing the district on your computer

The site shows a government only when `site.yaml` lists it, and the committed `site.yaml` must not list your district until its folder is committed (the publish workflow would fail without it). To look at it first, list it in your copy only, build everything, and serve the `web/` folder:

1. Add `  - <id>` under `governments:` in `site.yaml` (the same line as in the publishing step below).
2. Build and check every listed government, then start a local web server:

```bash
python scripts/build_dataset.py --all
python scripts/check_dataset.py --all
python -m http.server 8765 --directory web
```

3. Open `http://localhost:8765/school/` (the district's `route`). Stop the server with Ctrl+C.
4. **Undo it before you commit anything**: take the line out of `site.yaml` again, delete what the preview wrote, and rebuild without it:

```bash
rm -rf web/data/<id> web/school
python scripts/build_dataset.py --all
git status --short                # clean: web/data/ is not tracked
```

For Lancaster, with `  - lancaster-sd` listed after `lancaster-county`, `build_dataset.py --all` ends with the district's part of the build (the City and County parts above it are unchanged). The sample below is from the guide's two-form scratch set-up, 138 address pages in all; with the district's six forms as it stands today the same run reports the same shape of lines for each of the six years, 352 printed totals, and `Pages: 143 address pages + web/404.html` (then `build_pages.py --check`: 139 address pages and 5 redirects):

```
== lancaster-sd
Books: 25-26 budget.pdf (book_year 2026; used for 2026), 2026-27 gfb lancaster sd.pdf (book_year 2027; used for 2027)
  2026|budget   147 lines  revenue    282,998,632  income    278,748,632  spending    281,548,710  from 25-26 budget.pdf
  2027|budget   145 lines  revenue    301,400,000  income    282,150,000  spending    300,800,000  from 2026-27 gfb lancaster sd.pdf
  printed totals: 112, flagged 0
  not in mapping/units.csv (each its own department): 4
  2026|budget Fund Balance: beginning    5,288,662 (2025-06-30)  ending    6,738,584 (2026-06-30)  from 25-26 budget.pdf
  2027|budget Fund Balance: beginning   -8,407,459 (2026-06-30)  ending   -7,807,459 (2027-06-30)  from 2026-27 gfb lancaster sd.pdf
  2026-06-30: 2026 form ending 6,738,584 vs 2027 form beginning -8,407,459 (two estimates, difference -15,146,043; not chained)
Conflicts: 0 (web/data/lancaster-sd/conflicts.json)
  budget.json: 64,167 bytes
  conflicts.json: 3 bytes
  changes.json: 12,768 bytes
Manifest: web/data/manifest.json (84,476 bytes)
Pages: 138 address pages + web/404.html under web/ (scripts/build_pages.py)
```

`check_dataset.py --all` checks the three governments; the district's part starts with its pages and ends like the City's and the County's:

```
== lancaster-sd
ok   pages: 31 address pages for lancaster-sd match web/index.html
...
0 series mismatches
--all: 3 government(s) passed
```

and the server answers:

```
Serving HTTP on :: port 8765 (http://[::]:8765/) ...
```

What you should see at `http://localhost:8765/school/`:

- the switch at the top of the left rail has a third tab with your `text.switch_label`, and every page of the district is under `/school/…`;
- every year as a school year: **2026–27 Budget**, "What changed in 2026–27", "2025–26 Budget" in Compare with, 2025–26 and 2026–27 on the Totals by Year chart;
- Spending $300,800,000 as printed, and Income $282,150,000 marked *calculated* (it leaves out the borrowed $3.0M and the two transfers); the spending list is the state's four areas — Instruction, Support Services, Noninstructional Services and Debt & Other Financing — with the 18 functions under them ("Spending by Function" on each area's page); the income list names 19 sources, and the four revenue groups' own pages (Local revenue, State revenue, Federal revenue, Other financing) open on Income;
- **Fund Balance** last in the Fund list: "Estimated balance at June 30, 2027 −$7,807,459" in the shortfall colour, with the page's own note that a balance below zero is a deficit carried into the year and this budget's $600K only reduces it, the 2026–27 form's start and end, "Two Estimates for the Same Date" with June 30, 2026 at $6,738,584 (2025–26 form) beside −$8,407,459 (2026–27 form) and the difference −$15,146,043 *calculated*, the chart with two bars on that date and no line between them, and the parts of the balance the form lists;
- a **Staff** section holding the link to the district's Staff roles page (every professional role the District reports to the state, with its people, pay and schools), and no Figure words on Funds and terms until the district has `content/terms.yaml`; the header shows "Tax Calculator" (the shared page, from `mapping/tax_rates.csv`) and "The Budget Calendar" (`content/calendar.yaml`: the Public School Code and Act 1 of 2006, with the 2027–28 cycle's election dates — refresh those each December from the Department of Education's new Act 1 timeline);
- About shows the sections your `content/about.yaml` lists.

The words on these pages come from `kinds/school_district.yaml` (Area, Function, budget form, Fund Balance Summary, School Board) unless your `government.yaml` sets its own; the names, tagline and footer are your `government.yaml` `text`, and `short_name` is the running head above every heading.

The form's PDFs publish under `pdfs/<route>/`. `web/pdfs` is a symlink to the City's sources folder, which already holds `county` -> `../../lancaster-county/sources`; give the district a `<id>` -> `../../<id>/sources` link beside it (Lancaster's is `lancaster-sd`), or every source link on its pages, and on its About page, opens a 404. The publish workflow copies `web/` with `cp -RL`, which follows the link.

When the build and `check_dataset.py` both work for the district and you want it published, add its id to the `governments:` list in `site.yaml`:

```yaml
governments:                                     # switch order: City, County, School
  - lancaster-city
  - lancaster-county
  - lancaster-sd
```

Not before: once it is listed, every `--all` build and check, and the publish workflow, include it.

## 4. Decisions you make in the pilot

Write each decision down (here, in the pilot notes, or in the file's `notes`/`evidence` column) with its source.

- **The function and object mapping** (step 9): which functions become which departments, which revenue codes are not income, and how income sources are named. Example: "Departments are the state's thousands groups; units are the functions (units.csv). 9200 is `borrowing` since 2026-12-02, so income is the form's revenue groups without it."
- **The income sources** (step 9c): the names the income panel shows, how the What changed page groups income, and what borrowed money is called. Example (2026-12-02): 37 income lines in 19 sources, grouped only where the form itself groups them; `9200` a `borrowing` rule (not income), named in the deck's gap sentence; `display.income_group_by: source`, so What changed lists those sources instead of the form's bare 6000s groups; the four revenue groups named Local revenue, State revenue, Federal revenue and Other financing in `units.csv`.
- **The tax-year check (D2):** the district's tax year runs July–June, and the homestead/farmstead exclusion applies to school tax. Verify both from the district's own documents before turning `tax_estimate` on, and say on the page which year each rate is for. Example: the district's 2026-27 tax resolution prints the millage and the homestead exclusion amount; cite its page. The rates themselves are typed in by hand until the form's pages 8–12 are read: [Step 10](#step-10-tax-rates-add-them-by-hand).
- **The switch label** (`text.switch_label` in `government.yaml`): the short word on the City / County / School switch. The others are `City` and `County`, so `School` reads naturally; an abbreviation such as `SDoL` is shorter but readers may not know it.
- **The School District words** in `kinds/school_district.yaml`. They are generic defaults to confirm against the district's own documents: `department` Area and `department_plural` Areas (the state form's 1000s group), `unit` Function and `unit_plural` Functions, `self_possessive` "the District's", and `reserve_document` "Fund Balance Summary". A district that lists no `units.csv` rows shows the functions themselves at the department level, so it would want `department: Function` and `unit: Program` back.
  - **For this district only**, add a `vocabulary:` block to its `government.yaml`, just above `text:`. For example, if the district's own documents call its board the Board of School Directors:

    ```yaml
    vocabulary:
      governing_body: Board of School Directors
    ```

    This block takes only the singular words (`governing_body`, `executive`, `department`, `unit`, `category`, `line_item`, `budget_document`, `reserve_document`, `division`, `self_reference`). Plurals and `self_possessive` can't be set here: `validate_config.py` stops with `unknown fields 'department_plural', 'unit_plural'`. If you change `department` or `unit` (for the grouping in step 9a), change the plurals in the kind file too.
  - **For every school district**, edit `kinds/school_district.yaml` itself. It already carries the words for the grouping in step 9a:

    ```yaml
      department: Area
      department_plural: Areas
      unit: Function
      unit_plural: Functions
    ```

    Leave them alone for a district grouped by the state's thousands groups; change them if the district's own documents use other words. The kind's `text` block carries the matching headings (`Spending by Area`, `Spending by Function`) and the Jump labels.

  - After editing, run `python scripts/validate_config.py` and `python scripts/check_vocabulary.py` (it checks the governments in `site.yaml`, so your district only once it is listed), and, if the kind file changed, `python scripts/manifest.py`.

## Pitfalls found while proving this page

- Step 6 needs two edits, not one (`status` and deleting `_generated`); the draft's own header comment mentions only the status.
- The review page shows the form's pages as `narrative` with low confidence; `check_review.py` still passes.
- A district's `sources/` and `inbox/` hold PDFs meant to be committed (they are what the site links to), so check the file sizes (GitHub's limit is 100 MB) before committing. Lancaster's forms are about 3 MB each.
- The `parse` step writes into `data/processed/<id>/`, outside the government folder. If you remove a scratch government, remove that folder too.
- A government's `vocabulary:` block can't set plurals or `self_possessive`; only the kind file can.
