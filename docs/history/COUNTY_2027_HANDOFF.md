# County 2027 — handoff

**Written 2026-12-02.** Branch `feature/county-2027-proposed`, cut from `origin/main` at PR #47 (the earlier
`feature/county-budget-calendar` was merged as PR #46 and deleted). Committed on the owner's instruction; `AGENTS.md`
hard rules apply — no AI attribution, branch only, never weaken a check.

Local preview: `python3 -m http.server 8765 --directory web` → <http://localhost:8765/county/>. The County now opens
on **2027 Proposed against the 2026 Budget**.

---

## 1. Where it stands

The County's 2027 year is the **proposed** budget, published as four Revenue and Expense Summary reports (General
Fund, Other Funds) plus **Resolution No. 78 of 2026**. Those reports print, for every fund: revenue and expense by
department (totals only) and by object account for the fund as a whole. They print **no account under a department**,
so 2027 is a `granularity: department` year — department pages show a total and a "not revealed" note, and the home
page renders the sections that the printed figures support.

Working on the site:

| Where | What it shows for 2027 |
|---|---|
| `/county/` | Income and spending (bars, six printed income groups, three County departments, the gap "paid from savings"); **What changed in 2027** in the site's `wc-home` block (lede + spending/income/draw tiles); Income Sources; Income vs. Spending by Fund (chart, pie, table, All funds) |
| `/county/proposed/` | The proposal page: fund table, General Fund departments, account groups, every fund-wide account with "Departments in 2026" counts, sources |
| `/county/changes` | Three tables at the levels the reports print (spending by department, spending by account group, income by account group) |
| `/county/?f=General+Fund+Balance` | **2027 Proposed** entry: 73,284,676 at 12/31/2026 → 65,844,469 at 12/31/2027, draw −7,440,207, each figure linked to Res 78 |
| `/county/tax/` | County property tax 3.201 mills (2026) → **1.802 mills (2027)**, linked to Res 78 p.1 |
| Department pages | Offer `2027 Proposed`: the total, the Over time trend, and `text.proposed_no_detail` where the breakdown and line items would be |

Each fund's 2027 totals are the reports' printed Grand Totals, carried in `budget.json` `printed` at level `"proposed"`
(per fund and side, with the fund's report and the page its total prints on). The All funds row adds those nine totals,
so it is the site's own sum and is labelled calculated — the reports print no county-wide total. The proposed series
carries a document per row (`series["2027|proposed"].doc` is an array), so every 2027 figure links to its PDF page
like a book year's.

Checks: `validate_config` 64 files OK · `build_dataset --all` · `check_dataset --all` **0 series mismatches** for both
governments · `check_county` prints **"ok 18 proposed fund totals equal the department rows shown"**.

---

## 2. Numbers you should not have to re-derive

**Resolution 78 of 2026 (2027 proposed)** — on record for public inspection until adoption **2026-12-23**:

- Real estate **1.802 mills** on taxable assessed value **$80,464,568,200**; "TAX INCREASE OVER 2026 = 0%".
  The millage halves because every property was reassessed for 2027; 80.46B × 1.802/1000 ≈ $145.0M matches the
  2027 real-estate receipts of $142,786,672, so the figures are internally consistent — but they are **not
  comparable with the 3.201 mills** of Resolution 79 of 2025 without saying so (the tax page's reassessment note
  does say so).
- General Fund: receipts 197,820,663 · expenditures 205,260,870 · **draw 7,440,207** · balance 73,284,676
  (12/31/26 estimate) → 65,844,469 (12/31/27).
- All funds: receipts 340,509,094 · spending 347,949,302.
- Agency/capital-project grants (GF) 2,560,716; RRTA 602,115; both printed in the resolution, neither itemised.

**By fund (report Grand Totals, 2027):** B 2,502,350 · E 8,115,718 · EI 9,441,202 · F 10,258,234 · G 12,043,601 ·
H 25,951,154 · R 10,378,000 · Y 63,998,172 · GF 197,820,663 in / 205,260,870 out.

**General Fund income groups (2026 → 2027):** Taxes 144,609,672 → 146,472,195 · Charges for Services 30,988,176 →
30,449,208 · Intergovernmental 7,114,190 → 8,044,929 · Other Revenue 3,190,918 → 5,829,469 · Charges to County
Agencies 4,382,588 → 4,158,032 · Licenses 2,675,514 → 2,866,830.

**Spending by County department (org letters):** General Government 99,346,504 (+2.4%) · Courts and Row Offices
63,064,603 (+0.4%) · Corrections 42,849,763 (+1.8%) — 2026: 96,998,102 · 62,835,503 · 42,112,295. (No spending from
Human Services letter D in the General Fund: those are the special funds.)

**Restatement to know about:** 2026 Early Intervention revenue is 8,943,516 in the 2026 book but 8,412,963 in the
2027 reports (−530,553). Reported in `data/processed/county/crosscheck_2026_*.csv`; not a failure.

---

## 3. What changed, and where

**Pipeline**

- `scripts/extract_variance.py` — **new stage.** Reads the 2027 reports → `data/processed/county/summaries_county.csv`
  (one row per fund/side/level: total, department, group, account, with `amount_2026`, `amount_2027`, variance, page)
  and `validation_summaries_county.csv`. Groups accounts by **printed position**, not code prefix (7638/7693 print
  under 7300 Purchased Services; two ordinary `6800` rows). Writes `crosscheck_<year>_<older>_vs_<newer>.csv` for
  restatements.
- `scripts/build_county.py`
  - `build_proposed(processed, docs)` — the `proposed` block: per fund `income`/`spending` pairs, `depts`
    (code, name, page, both years), `categories` (`[name, [y0,y1], page]`, the printed account groups), `accounts`
    (`[code, name, [y0,y1], dept_count, page]`), `doc`/`page` of the fund's total.
  - The `2027|proposed` series (one row per department per fund and side, `granularity` marks it `department`,
    `series.doc` is an array of documents and `rows_printed` says every row is a department total the report prints).
  - **`printed` entries at level `"proposed"`** — one per fund and side (18), each with the fund's report `doc` and
    the page its Grand Total prints on, key `"2027|proposed"`, `m: [[fundIdx, -1, 0, 99999]]`. This is what makes
    `printedFor` match and the fund totals link; All funds is not among them (a sum of the nine, labelled calculated).
  - `newest_year = max(book newest, proposed year)`.
  - `build_fund_balance` marks a resolution entry `proposed: true` from the book's `edition`.
- `scripts/check_county.py`
  - Newest-year expectation is "the newest book year or a proposed year".
  - Skips `printed` entries at level `proposed` in both book comparisons, and **checks them instead** against the
    department rows shown (18 totals: nine funds × two sides; All funds is no longer a printed entry — it is the site's
    sum of the fund totals, so `totalOf()` labels it calculated).
  - `check_context` now ties the context facts to **the facts' newest year's resolution** (2026), not the newest
    resolution — the 2027 context (bond rating, staffing, CIP, agency grants) is not published.
- `scripts/tax_rates.py` — a rate with no `millage_<year>` context fact is verified by requiring the rate (or the
  row's `evidence`) to be **printed on the cited page** (`verify_county_context.page_text` + `present`).
- `scripts/manifest.py`, `schemas/{government,book}.schema.json` — `proposed_no_detail` sentence; books may carry
  `edition`.

**Site (`web/app.js`)**

- `thinFlowHTML(k)` — the merged flow with spending by org letter (from the dept codes) and income by the printed
  groups; `mergedSectionHTML(..., drawOverride)` gained an optional 8th argument so the gap reads "paid from savings"
  for a year with no draw rows.
- `thinChangedHTML()` — the `wc-home` block (lede, three tiles, "See everything that changed"), replacing the ad-hoc
  table that used to be there.
- `thinIncomeSourcesHTML()` — Source | 2027 Proposed | Change on 2026.
- `thinFundsHTML(k)` — the standard by-fund section markup; `revExpAfter()` fills the chart, pie and table.
- `docLabel()` falls back to "<year> Budget Reports" for a document that is not a book.
- `countyBalanceView` labels a `proposed` entry "Proposed" (big label, deck, section title, `resLabel`).

**Data / config**

- `governments/lancaster-county/sources/Resolutions/County-Resolution-78-of-2026.pdf` (moved out of `inbox/`)
  and `books/County-Resolution-78-of-2026.yaml` — `budget_resolution`, `budget_year: 2027`,
  `edition: "Proposed: … adoption on 2026-12-23."`, published `url` (required by `build_fund_balance`).
- `books/2027-Budget-Reports-{General-Fund,Other-Funds}.yaml` — `variance_rows`, with the county's published URLs
  (DocumentCenter View/23091, View/23092; the resolution is View/23090).
- `mapping/tax_rates.csv` — 2027 row: `real_estate,2027,2027 Proposed Budget,1.802,mills,2027,,County-Resolution-78-of-2026.pdf#page=1,"TAX RATE … = 1.802 MILLS"`.
- Docs: `docs/SITE.md` (the 2027 section), `docs/REBUILD.md`, `docs/ONBOARDING.md`, `docs/CONFIG.md`,
  `docs/REFERENCE.md` — **`REFERENCE.md` is not yet updated for the new 2027 variables; do that before any commit**
  (AGENTS.md requires it in the same commit as `web/` changes).

---

## 4. Open items, in the order I would take them

1. **`docs/REFERENCE.md` catch-up** — new `budget.json` keys (`proposed`, `granularity`, `printed` level
   `"proposed"`), the `edition` book key, the new `app.js` functions (`thinFlowHTML`, `thinChangedHTML`,
   `thinIncomeSourcesHTML`, `thinFundsHTML`, `docLabel` fallback, `mergedSectionHTML` draw override), and the
   `tax_rates.py` page-evidence rule. CI does not check this; the owner's rule does.
2. ~~**`doc: None` on the proposed series**~~ **Done (2026-12-01).** The series now carries a document per row
   (`doc` is an array of `D.docs` indices, from `summaries_county.csv`), each fund total carries its report and the
   page its Grand Total prints on, and `docRel()` maps the report documents to `Reports/`. The home header, the ledger,
   the proposed page, department pages and `/county/changes` all link; the only unlinked 2027 amounts are changes and
   the site's own sums (All funds, group totals, the draw), which are calculated. Each department row is a total the
   report prints (`series.rows_printed`), so a department's own total is shown as printed, not calculated. The All
   funds printed entries were
   removed: the reports print no county-wide total, so it is the site's sum and is tagged calculated (18 printed fund
   totals now, not 20).
3. **`/county/changes` year pair** — `changes.json` holds one pair (`2026|budget~2025|budget`) and the manifest
   feature `changes_any_pair` is false, so the changes view always shows the newest pair. The 2027 comparison could
   become a real pair (departments + account groups), which would need `changes.json` to carry a thin comparison;
   nothing does that today.
4. **The $9.0M step on the balance chart** — Res 78's 12/31/2026 estimate (73,284,676) sits about $9.0M above Res 79's
   projection (64,247,361). Not logged in `notes/known_issues.csv`. Decide whether it is a restatement to note or a
   real re-estimate; the chart shows the step either way.
5. **Agency grants 2027** — the resolution prints 2,560,716, the same total as 2026. The itemised 2026 list
   (`context_facts.csv`) sums to it, so the totals agree, but **each 2027 grant amount is not printed anywhere**.
   Do not relabel the 2026 list as 2027. When the 2027 presentation appears, add the 2027 rows and the
   `millage_2027`/`cip_2027` facts that would move the context block to 2027.
6. **Book status** — `books/County-Resolution-78-of-2026.yaml` is `status: draft`. Flip to `reviewed` after the
   owner checks the page; the **adopted** 2027 resolution replaces the file (and the PDF) when published (~2026-12-23).
7. **Tax page basis** — the 2027 rate is live; the estimate rows use the entered assessed values, so a reader who
   types the 2026 value with the 2027 rate sees a cut. The reassessment note explains it; if the owner wants more,
   the place is the note under "This year and next year" in `taxPage()`.

---

## 5. Engine gotchas that cost time here

- `src(text, k, d, p)` links only when **k is non-null** and needs `d` to be an **index into `D.docs`**. Passing
  `null` for `k` yields plain text. Passing a document *name* yields `pdfHref(undefined)` → crash. The 2027 sections
  passed `null` and so never linked; they now pass the series key. `docRel()` maps the report documents to `Reports/`
  (from `proposed.sources`), as it maps ACFRs to `ACFR/` and resolutions to `Resolutions/`.
- `printedFor(list, k)` requires `x.doc === list[0].d`, the entry's `values[k]` to exist and `membersOf(i, k)` to
  equal the list **exactly** (size and identity). A printed entry with `doc: null` therefore only matches a series
  whose rows have `doc: null`.
- Book print totals are checked in two places in `check_county` (`printed totals compared` and
  `check_printed_display`), both of which indexed `docs[p["doc"]]` — hence the two `doc is None` skips. If a third
  loop appears, it needs the same guard.
- A `granularity: department` year is a different page shape: `homeView`'s branch renders `thin*` functions, and
  department pages use the proposed series rows (`od`-less totals). Do not assume `rows(k)` has accounts there.
- `build_proposed` now takes `docs`; the report PDFs are registered in `D.docs` (indices 5 and 6 today). The fund's
  `page` is the page of its printed Grand Total (GF 10, Fund Y 28), not the report's first page.
- The County has no `income_sources` mapping rows; its income groups are the **printed account groups** (sourceOf
  falls back to the bureau name). "Charges to County Agencies" is shown as "Charges to other funds"
  (`thinSourceName`).
- `cp -RL web/. _site/` in `.github/workflows/pages.yml` dereferences the PDF symlinks; PDFs stay in
  `governments/<id>/sources/` and must not be copied into `web/`.

---

## 6. Verify in five minutes

```bash
source .venv/bin/activate
python scripts/validate_config.py                 # OK: 64 files valid
python scripts/build_dataset.py --all && python scripts/check_dataset.py --all
#   -> 0 series mismatches (twice), "ok 18 proposed fund totals equal the department rows shown"
python scripts/build_pages.py --check             # address pages match index.html
python3 -m http.server 8765 --directory web
```

Then in a browser: `/county/` (2027 default, four sections, no "calculated"), `/county/?y=2026` (unchanged book year),
`/county/?f=General+Fund+Balance` (2027 Proposed), `/county/tax/` (1.802 mills), `/city/` (untouched, opens on 2027
Revised). Check light and dark, desktop and 375px.

Vault record: `Obsidian Vaults/LancBudgetVault/log.md` entry of 2026-12-02 and the status block in
`Wiki/Documentation/county-overview.md`.
