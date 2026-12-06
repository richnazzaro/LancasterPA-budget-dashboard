# County template

A County budget site in the shape of `xposition_rows`: one budget book per year, a one-page adopting resolution, and
audited annual reports (ACFRs) for the actuals. Copy this folder when you are setting up a **new area**; to add a year
to a County that already exists, follow [ONBOARDING.md Part A](../../ONBOARDING.md#part-a--add-a-new-budget-year) and
the family command for a County instead of `parse`.

The folder is deliberately empty of Lancaster's funds, departments and book YAMLs. After the first `python scripts/budget.py --gov <id> --all`, the drafters fill `mapping/departments.csv` (codes and printed names), `mapping/account_changes.csv` and the rate in `mapping/tax_rates.csv` from the books and the resolution, and print a to-do list.

```bash
mkdir -p governments/<id>/{inbox,sources}
cp -R docs/templates/county/. governments/<id>/
```

Then work in this order. `python scripts/validate_config.py` names every marker still left, with its file and line.

## 1. `government.yaml`

| Field | What to put there |
|---|---|
| `id` | the folder name, lower case with dashes: `berks-county` |
| `name`, `short_name` | the full name and the running head |
| `sources_dir`, `pdf_path`, `data_path`, `processed_dir` | replace `<FILL: id>` in each path with the same `id` |
| `display.primary_fund` | the name of the `role: primary` row in `mapping/funds.csv`; the two must match |
| `display.reserve_name` | what the county calls its unassigned fund balance, if the reserve page is on |
| `text.*` | the county's own switch label, possessive, description, tagline and footer |

A County book prints one year. `display.measures` therefore has `budget` (the newest book that prints the year) and
`actual` (the audited reports), and `display.figures` shows `all` budgets and `audited` actuals. Keep both; the site
hides the Actual line until an ACFR is parsed.

## 2. `content/about.yaml`

Replace the one `sources` paragraph. `terms.yaml` and `calendar.yaml` are optional; the kind's vocabulary supplies the
general words.

## 3. The first book

Put the budget book in `governments/<id>/inbox/` and run the County family command:

```bash
python scripts/budget.py --gov <id> "governments/<id>/inbox/<pdf-name>.pdf"
```

That reads, detects the book, and writes the draft `books/<pdf-name>.yaml`; review it, mark it reviewed, then add the
adopting resolution and any ACFR the same way. `--all` reads every PDF in `inbox/` and `sources/`. This folder starts
with only `books/README.md`; the resolution and ACFR YAMLs are written by `detect` too.

## 4. Mapping rows

| File | What to add |
|---|---|
| `mapping/funds.csv` | one row per fund the book prints; the primary row already has the shape |
| `mapping/departments.csv` | one row per printed department, with its group letter and book section; header only is valid and shows departments as printed |
| `mapping/account_changes.csv` | a row when an account is renamed or moved between books |
| `mapping/income_rules.csv` | a rule only when the parse flags a transfer or draw line |
| `mapping/income_sources.csv` | optional reader-facing names for printed income groups |
| `mapping/tax_rates.csv` | header only until you turn the tax page on |

Departments can start header only. `parse` groups them by the code letter the book prints; add rows when you want the
county's own department names, sections or page references on the site.

## 5. Pages that start off

`staffing`, `projections`, `tax_limit`, `tax_estimate`, `budget_calendar`, `context_facts` and `unit_descriptions`
are `"off"`; turn each on when its documents and CSVs exist. `reserve`, `actuals` and `income_sources` are `auto`.
`context_facts` becomes useful once `notes/context_facts.csv` has rows from the budget message; the page appears on its
own when it does.

## 6. What this template does not contain

- Lancaster's fund, department or account rows (on purpose; the chart of accounts is the area's own).
- Book, resolution or ACFR YAMLs, PDFs, parsed data, review pages or site JSON.
- `content/terms.yaml`, `content/calendar.yaml`, `content/elected_offices.csv` or a `context:` block; add them from
  [ONBOARDING.md B6](../../ONBOARDING.md#b6-write-the-sites-text) when the site needs them.

The County reader compares books with each other, which is why there is no `parse` subcommand. If the book's layout is
not `xposition_rows`, run the family command on the first PDF and read the family it proposes; a new family is the one
accepted engine change — [ONBOARDING.md Appendix 4](../../ONBOARDING.md#appendix-4--when-the-engine-needs-a-code-change).
