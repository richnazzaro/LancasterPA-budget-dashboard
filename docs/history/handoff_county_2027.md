# Handoff — County 2027 Budget Dashboard (Lancaster, PA)

**Date:** 2026-12-02
**Scope:** County of Lancaster budget transparency site: 2027 proposed budget, department descriptions data file, mission-statement placement.

**Status: superseded 2026-12-03.** The work this handoff lists as open has shipped, except the agency grants: PR #52 (the 47 printed department descriptions wired to their pages, one filter bar at every width, a crash on department-level years), PR #53 (the home page's verdict-first order), PR #54 and #56 (the site says which Lancaster: title, head, prose and running head) and #55 (the rail wordmark). The vault's `log.md` for 2026-12-02 and 2026-12-03 carries the detail. This file is kept as the record of the state at handoff, and section 4 is annotated with what happened to each item.

---

## 1. What's done

- **County 2027 proposed budget site is built** — four Budget Reports (General Fund + Other Funds) plus Resolution 78 of 2026. The site opens on **2027 Proposed vs 2026**.
- **`org_descriptions.csv` rewritten** — `governments/lancaster-county/content/org_descriptions.csv` now has 47 rows (13 General Fund departments + 34 County departments), all with a `text` field. The earlier CSV had a missing `a1300-engineers-office` row and broken quoting (the a1300 text was being split on commas by the CSV parser). **Shipped in PR #52:** the site shows each department's printed paragraph under "What does … do?", linked to its own page, and the file's literal `\n` escapes (45 rows) were repaired into real paragraphs — one transcription slip, "man-\nman-made", was corrected against the printed page.
- **`government.yaml`** is the source of truth for features; `org_descriptions.csv` is referenced as `org.descriptions` (`content/org_descriptions.csv`).
- **`data/processed/county/`** holds the generated CSV intermediates (`budget_long_County-2026-Budget-Book.csv`, `validation_County-2026-Budget-Book.csv`, `summaries_county.csv`, `crosscheck_2026_*.csv`, etc.).

## 2. Where department mission statements go

The City's "What does this bureau do?" section is rendered by `aboutHTML('What does this department do?', dept.desc)` in `web/app.js`. `dept.desc` is populated from the government's `content/org_descriptions.csv` `text` column.

**For the County: add mission statements to `governments/lancaster-county/content/org_descriptions.csv`, in the `text` column of each row.** The CSV columns are:

| Column | Purpose |
|---|---|
| `id` | Department code (e.g. `a1111-commissioners-office`) |
| `level` | `1` for department |
| `parent` | blank (department-level) |
| `heading` | display name |
| `source_page` | printed page in the budget book PDF |
| `text` | **description / mission statement** (multi-line, blank-line-separated paragraphs) |

**What belongs in `text`:** a short mission statement (2–4 sentences), e.g.:

```csv
a1111-commissioners-office,1,,Commissioners Office,31,"The Commissioners Office…"
```

- The text is rendered by `descBody()` in `web/app.js`: paragraphs are separated by blank lines, `• ` starts a bullet, `### ` a printed subheading.
- A "Source document ↗" link opens `County-2026-Budget-Book.pdf` at the printed page (`#page=N`).

**Verification:** the existing City file (`governments/lancaster-city/content/org_descriptions.csv`) shows the format. The County CSV has 47 rows now; non-department entries (`level != 1`) are bureau-level units that can also carry descriptions.

## 3. Build & check commands

```bash
source .venv/bin/activate
python scripts/validate_config.py                 # OK: 64 files valid
python scripts/build_dataset.py --all && python scripts/check_dataset.py --all
#   -> 0 series mismatches (twice), "ok 18 proposed fund totals equal the department rows shown"
python scripts/build_pages.py --check             # address pages match index.html
python3 -m http.server 8765 --directory web
```

Then in a browser:
- `/county/` — 2027 default, four sections, no "calculated"
- `/county/?y=2026` — unchanged book year
- `/county/?f=General+Fund+Balance` — 2027 Proposed
- `/county/tax/` — 1.802 mills
- `/city/` — untouched, opens on 2027 Revised

## 4. Open items (from COUNTY_2027_HANDOFF.md) — annotated 2026-12-03

1. **`docs/REFERENCE.md` catch-up** — **done.** The `proposed`, `granularity` and `printed`-level keys, the `edition` book key, the `thin*` functions, `mergedSectionHTML` and the `tax_rates.py` page rule are documented in REFERENCE.md (PR #48 and #51), and #52 added the org-description keys and both description CSVs.
2. **`/county/changes` year pair** — **done, by the honest route.** The reports print one prior year, so the department-level year's Compare with offers that year and "No comparison" only, and an address asking for another year is snapped back to it (PR #52). *Still open if you want it:* comparing 2027 with 2025 means summing that book's accounts by department and labelling the result calculated, since those department totals are not printed.
3. **The $9.0M step on the balance chart** — **done.** A tile on What changed and the overview: "Fund balance, 12/31/2026 +$9.0M (+14.1%)", Resolution No. 79 of 2025's $64,247,361 against Resolution No. 78 of 2026's $73,284,676 for the same day, each linked to its resolution (PR #52, #53).
4. **Agency grants 2027** — **still open, and it needs a source, not code.** The resolution prints $2,560,716, which is 2026's figure; no 2027 amounts are printed in the documents the site reads, so the list must not be relabelled.
5. **Book status** — **done.** `books/County-Resolution-78-of-2026.yaml` is `status: reviewed`. The adopted 2027 resolution replaces the file and PDF when it is published (~2026-12-23); then re-check the balance tile's re-estimate and the "No tax increase" note against the adopted numbers.
6. **Tax page basis** — **done.** The 2027 field's note reads "The value on your reassessment notice, not your current bill", and "How this is worked out" adds "Two values, two years": the same value in both drops the reassessment from the comparison, leaving the rate change alone (PR #52).

## 5. Engine gotchas (for future County work)

- `src(text, k, d, p)` links only when `k` is non-null and `d` is an index into `D.docs`. Passing `null` for `k` yields plain text. Passing a document *name* yields `pdfHref(undefined)` → crash. The 2027 sections passed `null` and so never linked; they now pass the series key.
- `printedFor(list, k)` requires `x.doc === list[0].d`, the entry's `values[k]` to exist, and `membersOf(i, k)` to equal the list **exactly** (size and identity).
- A `granularity: department` year is a different page shape: `homeView`'s branch renders `thin*` functions; department pages use the proposed series rows (`od`-less totals). Don't assume `rows(k)` has accounts there.
- The County has no `income_sources` mapping rows; its income groups are the **printed account groups** (sourceOf falls back to the bureau name). "Charges to County Agencies" shows as "Charges to other funds" (`thinSourceName`).
- `cp -RL web/. _site/` dereferences PDF symlinks; PDFs stay in `governments/<id>/sources/` and must not be copied into `web/`.
- `src(text, k, d, p)` — the 2027 series carries a document per row (`doc` is an array), so every 2027 figure links to its PDF page.

## 6. Vault record

- `Obsidian Vaults/LancBudgetVault/log.md` — entry of 2026-12-02
- `Obsidian Vaults/LancBudgetVault/Wiki/Documentation/county-overview.md` — status block
