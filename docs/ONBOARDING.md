# Onboarding a budget PDF

A new PDF goes from `inbox/` to a reviewed book and canonical CSVs in four commands, run **one at a time** (`budget.py` takes one subcommand per call). Every command takes `--gov <id>`; the PDF is a file name, a stem or a path, looked up in the government's `inbox/` and then `sources/`.

The owner check uses the scratch government `governments/replay-city/` (kind `school_district`, route `school`, not listed in `site.yaml`, so `--all` never builds or checks it).

```bash
S=2027-Mayors-Revised-Proposed-Budget-Rev-11-19-26      # the PDF's stem
cp "Budget PDFs - City/$S.pdf" governments/replay-city/inbox/

python scripts/budget.py read   --gov replay-city $S
python scripts/budget.py detect --gov replay-city $S
python scripts/budget.py review --gov replay-city $S
python scripts/budget.py parse  --gov replay-city $S     # exit 2 until the draft is reviewed
```

Needs the packages in `requirements.txt` (PyYAML, jsonschema, pdfplumber, pypdfium2, pandas).

## 1. read

Decides text layer or OCR, then writes `governments/<id>/review/<stem>/pages_NNN.md` (readable text, one file per page) and `words.tsv` (`word,x0,x1,top,bottom,font,size,page`). `read --all` reads every PDF in `sources/` (not `inbox/`); for an inbox PDF name it.

## 2. detect

Reads first if `words.tsv` is missing, then writes:
- `review/<stem>/headings.csv` (page, heading, guessed role, confidence) and the page kinds (line items, summary, staffing, balance, narrative);
- column headers → fiscal year + figure, the layout family and page ranges;
- cover (name, kind, budget year, title) and the account-code pattern;
- `books/<stem>.yaml` with `status: draft`, never overwriting an existing book;
- `review/review_queue.csv`: one `status: review` row per account code the mapping cannot place.

A government with no reviewed book yet has nothing to copy fund and department maps from. The draft then takes the prefixes from the account codes (7-digit org codes → `general_fund_departments` by their first two digits, other org codes → `funds` by their first three) and every name reads `REVIEW: ...`. Replace those names and `other_fund_department` from the printed book.

## 3. review

Writes `review/<stem>/index.html`: what was found, what needs a decision, each page beside its parsed rows, the exact file and row to edit. Read-only. Open it in a browser. All edits go in YAML or CSV.

## 4. parse

Refuses a book with `status: draft` or a leftover `_generated` key (exit 2). To review the draft:
1. Check each column's `fiscal_year` and `doc_type` against the printed header, the `staffing.row` order, the entity, kind and budget year, and the fund and department names.
2. Set `status: reviewed` and delete `_generated`.
3. Fill what the mapping needs: `mapping/funds.csv`, `mapping/income_rules.csv` (draw/transfer lines), `mapping/org_structure.csv` as the checks show.
4. If rows are mangled where long names overflow into the amount columns, set `reading: char_rows` with `note_fonts` and `amount_columns` (see `governments/lancaster-city/books/` for an example).

Then `parse` writes `governments/<id>/data/{income,spending,staffing,balance}.csv` and the per-book CSVs in `data/processed/<id>/`, and `review/<stem>/checks.csv`. It prints the check totals: exit 0 when every check passes or is acknowledged, 1 when any is unreviewed. A failed check that is a printing error in the PDF is acknowledged with a row in `notes/known_issues.csv` (`source_doc,source_page,label,note`). When all checks pass or are acknowledged, the PDF moves from `inbox/` to `sources/` and `parse` says so.

## Other subcommands

- `build [pdf ...] [--extract] [--all] [--no-web]`: run the readers and write the site JSON. `--all` covers the governments in `site.yaml` only.
- `check [--all]`: validate the site JSON against the CSVs and report every book's `checks.csv` (exit 0 pass, 1 failed, 2 nothing to check).
- `preview`: staffing and fund-balance summaries from the canonical CSVs.

Exit codes: 0 done, 1 a check failed, 2 refused or nothing run.

## Gates before merging

```bash
python scripts/validate_config.py
python scripts/check_dataset.py --all
```

Do not commit the PDF in `replay-city/inbox/` or `sources/`.
