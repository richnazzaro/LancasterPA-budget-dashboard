# School District template

A copyable starter for one Pennsylvania school district that publishes its budget on the state's PDE-2028 form
("Final General Fund Budget"). It holds no district's name, number or year. Not read by any script and not listed in
`site.yaml`; `validate_config.py` does not check it (it checks `governments/*/`).

## Use it

From the repository root, with `<id>` a lower case id of letters, digits and dashes:

```bash
cp -R docs/templates/school_district governments/<id>
rm governments/<id>/README.md
mkdir -p governments/<id>/inbox governments/<id>/sources
```

Then replace each `FILL` placeholder below (they sit inside quotes; keep the quotes), drop the PDFs in
`governments/<id>/inbox/`, and run `python scripts/budget.py read|detect|review|parse --gov <id> <pdf>`.
Run `python scripts/validate_config.py` after each edit.

Add `<id>` to `site.yaml` only when you want it published. Until then it stays out of `--all` builds and checks and out
of the site; use `--gov <id>` to work on it.

## FILL markers

| File | Marker | Where to find it |
|---|---|---|
| `government.yaml` | `<FILL: id>` (once, plus four paths that repeat it: `sources_dir`, `pdf_path`, `data_path`, `processed_dir`) | you choose; must equal the folder name |
| `government.yaml` | `<FILL: full name>` | the PDE-2028 cover |
| `government.yaml` | `<FILL: short name>` | you choose |
| `government.yaml` | `<FILL: switch label>` | the label in the site's government switch |
| `government.yaml` | `<FILL: possessive name>` | the name as a possessive (running text) |
| `government.yaml` | `<FILL: one-sentence site description>` | you write it |
| `government.yaml` | `<FILL: independence statement>` | you write it |
| `government.yaml` | `<FILL: footer sentence>` | you write it |
| `mapping/funds.csv` | `<FILL: one or two sentences for the Funds and terms page>` | you write it |
| `content/about.yaml` | `<FILL: where the figures come from, in the district's own terms>` | you write it |

Features are set for a first run: `staffing`, `projections`, `tax_limit`, `actuals`, `tax_estimate`,
`budget_calendar`, `context_facts` and `unit_descriptions` are `"off"`; `reserve` and `income_sources` are `auto`.
Turn one on only when its data file exists (`tax_estimate` after the district's rates, its July–June tax year and the
homestead exclusion are verified).

`mapping/units.csv`, `income_rules.csv`, `income_sources.csv` and `notes/known_issues.csv` hold only headers; the review step fills them. After the first `python scripts/budget.py --gov <id> --all`, the drafters fill `units.csv`, `income_sources.csv`, `debt.csv`, `actuals.csv` and `tax_rates.csv` from the form and print a to-do list; `income_rules.csv` and `known_issues.csv` stay yours. `books/` holds only its README until `budget.py detect` writes a draft.
