# Government templates

A starting folder for a new government. The engine reads `governments/<id>/`; the files here give you the shape and the
fields, and you replace the markers with your area's facts. None of them contains Lancaster's funds, departments, codes,
books, PDFs or parsed data.

## What is here

| Template | Use |
|---|---|
| [`city/`](city/) | A City budget book in the `lineitem_columns` shape: Proposed/Revised newest year, prior-year projection, Actual from the later book. `government.yaml`, mapping CSV headers, one primary-fund row, `content/about.yaml`, `content/org_descriptions.csv`, `notes/` headers and `books/README.md` |
| [`county/`](county/) | A County budget book in the `xposition_rows` shape: one budget per year, a resolution, audited ACFRs for actuals. The same file set, with `mapping/departments.csv` and `mapping/account_changes.csv` |
| [`school_district/`](school_district/) | A Pennsylvania school district on the state's PDE-2028 form. The same file set; its form supplies the page roles, so it is the most complete example |

## Which to use

- **A new City** — copy `city/`. Read its [README](city/README.md) for the fill order and the four columns.
- **A new County** — copy `county/`. Read its [README](county/README.md) for the budget/actual pair and the family command.
- **A new School District** — copy `school_district/`. Its [README](school_district/README.md) is the worked example; the
  form is the same for every district in the state.

Use a template only for a **new area**. To add a year to a government that already exists, follow
[ONBOARDING.md Part A](../ONBOARDING.md#part-a--add-a-new-budget-year).

## Copying and filling

```bash
mkdir -p governments/<id>/{inbox,sources}
cp -R docs/templates/<kind>/. governments/<id>/
```

Then work through [ONBOARDING.md Part B](../ONBOARDING.md#part-b--set-up-a-new-area) in order. The markers are the only
values the engine refuses to guess:

- In YAML a marker is a quoted value: `"<FILL: short name>"`. Keep the quotes around what you type.
- In a CSV a marker is the cell itself: `<FILL: primary fund name>`.
- `python scripts/validate_config.py` names every marker still left, with its file, field and line. It also says when a
  value is the wrong shape (an `id` with capitals, a `route` other than `city`, `county` or `school`).
- `python scripts/check_vocabulary.py` checks the words a kind of government needs.
- The template files themselves are not validated as a government (they are not under `governments/`), so they may
  contain markers; a copy under `governments/<id>/` must not.

## When the first book does not fit

A City template assumes `lineitem_columns` and a County template assumes `xposition_rows`. Run `budget.py read` and
`detect` on the first PDF and read the family it proposes. If it names a family the templates do not use, that is the one
accepted engine change; see [ONBOARDING.md Appendix 4](../ONBOARDING.md#appendix-4--when-the-engine-needs-a-code-change).
