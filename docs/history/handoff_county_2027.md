# Handoff — County 2027 Budget Dashboard (Lancaster, PA)

**Date:** 2026-12-02
**Scope:** County of Lancaster budget transparency site: 2027 proposed budget, department descriptions data file, mission-statement placement.

---

## 1. What's done

- **County 2027 proposed budget site is built** — four Budget Reports (General Fund + Other Funds) plus Resolution 78 of 2026. The site opens on **2027 Proposed vs 2026**.
- **`org_descriptions.csv` rewritten** — `governments/lancaster-county/content/org_descriptions.csv` now has 47 rows (13 General Fund departments + 34 County departments), all with a `text` field. The earlier CSV had a missing `a1300-engineers-office` row and broken quoting (the a1300 text was being split on commas by the CSV parser).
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

## 4. Open items (from COUNTY_2027_HANDOFF.md, in priority order)

1. **`docs/REFERENCE.md` catch-up** — new `budget.json` keys (`proposed`, `granularity`, `printed` level `"proposed"`), the `edition` book key, the new `app.js` functions (`thinFlowHTML`, `thinChangedHTML`, `thinIncomeSourcesHTML`, `thinFundsHTML`, `docLabel` fallback, `mergedSectionHTML` draw override), and the `tax_rates.py` page-evidence rule. AGENTS.md requires this in the same commit as `web/` changes.
2. **`/county/changes` year pair** — `changes.json` holds one pair (`2026|budget~2025|budget`); the 2027 comparison could become a real pair (departments + account groups) which would need `changes.json` to carry a thin comparison.
3. **The $9.0M step on the balance chart** — Res 78's 12/31/2026 estimate (73,284,676) sits ~$9.0M above Res 79's projection (64,247,361). Not logged in `notes/known_issues.csv`. Decide whether it is a restatement to note or a real re-estimate.
4. **Agency grants 2027** — the resolution prints 2,560,716 (same as 2026), but each 2027 grant amount is not printed anywhere. Don't relabel the 2026 list as 2027.
5. **Book status** — `books/County-Resolution-78-of-2026.yaml` is `status: draft`. Flip to `reviewed` after the owner checks the page; the adopted 2027 resolution replaces the file/PDF when published (~2026-12-23).
6. **Tax page basis** — the 2027 rate is live; estimate rows use entered assessed values, so a reader who types the 2026 value with the 2027 rate sees a cut. The reassessment note explains it.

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
