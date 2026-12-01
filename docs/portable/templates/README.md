# Government templates

A starting folder for a new government. The engine reads `governments/<id>/`; the files below give you the shape and the fields, and you replace the placeholders with your area's facts.

## What is here

| Template | Use |
|---|---|
| [`school_district/`](school_district/) | A Pennsylvania school district on the state's PDE-2028 form. Complete: `government.yaml`, `mapping/` CSV headers, `content/about.yaml`, `notes/known_issues.csv`, `books/README.md`. Every value to fill is a quoted `"<FILL: …>"` marker; `validate_config.py` lists the ones left |

A School District can use the template as it is: copy it, fill the markers, add the form to `inbox/` and follow [ONBOARDING.md](../../ONBOARDING.md) Part A.

## City and County

There is no City or County template, on purpose. Their mapping files are the area's own chart of accounts (funds, department codes, units), so a template would be Lancaster's chart under another name. Start from the nearest sibling and delete its data:

```bash
cp -R governments/lancaster-city/{government.yaml,mapping,notes,content,books} governments/<id>/
```

Then empty the mapping CSVs except their headers, delete the book YAMLs (or keep one as a model), and set `id`, `route`, names and paths in `government.yaml`. [ONBOARDING.md Part B](../../ONBOARDING.md#part-b--set-up-a-new-area) has the ordered steps and the field table.

Do not copy `sources/`, `data/`, `review/` or `data/processed/<id>/` from the sibling: those are its PDFs and its output.

## Filling a template

- A marker is a quoted value: `"<FILL: short name>"`. Keep the quotes around what you type.
- `python scripts/validate_config.py` refuses a marker and names the file, the field and the line. It also says when a value is the wrong shape (an `id` with capitals, a `route` other than `city`, `county` or `school`).
- `python scripts/check_vocabulary.py` checks the words a kind of government needs.
- The template files themselves are not validated as a government (they are not under `governments/`), so they may contain markers; a copy under `governments/<id>/` must not.
