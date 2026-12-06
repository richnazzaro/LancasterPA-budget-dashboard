# City template

A City budget site in the shape of `lineitem_columns`: a budget book with Proposed and Revised columns, a prior-year
projection, and Actual columns from the book two years later. Copy this folder when you are setting up a **new area**;
to add a year to a City that already exists, follow [ONBOARDING.md Part A](../../ONBOARDING.md#part-a--add-a-new-budget-year)
instead.

The folder is deliberately empty of Lancaster's funds, departments, codes and book YAMLs. The only row in
`mapping/funds.csv` is the primary fund, with a marker; add your own rows as the book shows them.

```bash
mkdir -p governments/<id>/{inbox,sources}
cp -R docs/templates/city/. governments/<id>/
```

Then work in this order. `python scripts/validate_config.py` names every marker still left, with its file and line.

## 1. `government.yaml`

| Field | What to put there |
|---|---|
| `id` | the folder name, lower case with dashes: `york-city` |
| `name`, `short_name` | the full name and the running head |
| `sources_dir`, `pdf_path`, `data_path`, `processed_dir` | replace `<FILL: id>` in each path with the same `id` |
| `display.primary_fund` | the name of the `role: primary` row in `mapping/funds.csv`; the two must match |
| `display.reserve_name` | what the city calls its reserve fund, if the reserve page is on |
| `org.as_of` | the year of the org chart you copy `units.csv` and `org_structure.csv` from (the template starts at 2026; change it) |
| `text.*` | the city's own switch label, possessive, description, tagline and footer |

The four `display.measures` blocks are the four columns. A City that prints fewer columns still parses; turn off the
figures it does not print by deleting the matching `display.figures` entry. Keep `book_offset` unless your books are
published in a different order.

## 2. `content/about.yaml`

Replace the one `sources` paragraph. `terms.yaml` and `calendar.yaml` are optional; without them those pages are left
out, and the kind's vocabulary supplies the general words.

## 3. The first book

Put the PDF in `governments/<id>/inbox/` and follow [ONBOARDING.md Part A](../../ONBOARDING.md#part-a--add-a-new-budget-year):
`read`, `detect`, `review`, mark the book reviewed, `parse`. `detect` writes the first draft
`books/<pdf-name>.yaml`; this folder starts with only `books/README.md`.

## 4. Mapping rows

| File | What to add |
|---|---|
| `mapping/funds.csv` | one row per fund the book prints; the primary row already has the shape |
| `mapping/units.csv` | rows only when you want to group printed departments into units; header only is valid |
| `mapping/org_structure.csv` | one row per org code the book prints, mapping it to fund, department and unit |
| `content/org_descriptions.csv` | header only; add a row when you want the org chart's "what it does" text on the site |
| `mapping/income_rules.csv` | a rule only when the parse flags a transfer or draw line |
| `mapping/income_sources.csv` | optional reader-facing names for printed income groups |
| `mapping/tax_rates.csv` | header only until you turn the tax page on |

`mapping/org_structure.csv` is header only at first. `parse` stops on an org code it cannot place and prints the code;
add the row and run it again. After the first `python scripts/budget.py --gov <id> --all`, the drafters fill the rows the books support (`org_structure.csv`, `units.csv` and `notes/sign_corrections.csv`) and print a to-do list; the City's `tax_rates.csv` and `income_rules.csv` stay yours. `mapping/units.csv` is not required for a first build: unmapped departments show under
their printed name.

## 5. Pages that start off

`actuals`, `projections`, `tax_limit`, `tax_estimate`, `budget_calendar`, `context_facts` and `unit_descriptions`
are `"off"` so the first build shows only what one book supports. Turn each on when its documents and CSVs exist; the
page then appears on its own. `reserve`, `staffing` and `income_sources` are `auto`, which shows them when the parsed
data has something to show.

## 6. What this template does not contain

- Lancaster's fund, department, unit or org-code rows (on purpose; the chart of accounts is the area's own).
- Book YAMLs, PDFs, parsed data, review pages or site JSON.
- `content/terms.yaml`, `content/calendar.yaml`, `content/rules/` and officeholder lists; add them from
  [ONBOARDING.md B6](../../ONBOARDING.md#b6-write-the-sites-text) when the site needs them.

If the new area's book does not fit `lineitem_columns`, do not force it: run `detect` on the first PDF and see which
family it proposes. A new family is the one accepted engine change; see
[ONBOARDING.md Appendix 4](../../ONBOARDING.md#appendix-4--when-the-engine-needs-a-code-change).
