# School District of Lancaster — handoff

**Status:** built, checked, previewed locally; **not pushed**. Branch `feature/school-district`, 9 commits ahead of
`origin/main` (`01a6519`), nothing merged. `site.yaml` still carries the temporary `- lancaster-sd  # TEMP local preview
(not for commit)` line: drop it (or promote it deliberately) before any push.

Last commits: `629498e` (School EIT rate), `e436beb` ("City and County" label), `006af2e` (one tax page for all three),
`814156d` (audits as actuals, millage, intrafund caveat), `9d5c84e` (older forms 2021–22 … 2024–25), `c9e41c8`
(Fund balance page + Overview panel), `b82bb77` (what the intrafund transfer is), `a52c12a` (debt schedule).

## What exists now

| Area | State |
|---|---|
| Forms on the site | **Six**, 2021–22 … 2026–27 (`sources/*.pdf`, one `books/*.yaml` each). 2025–26 is the district copy (`25-26 budget.pdf`); the other five are PDE's GFB copies. 2022–23's filing carries the form **twice** (pp7–35, 37–65) — its book reads the first copy, so its page numbers are +2. |
| History | Reserve 6/30/2021 $30,588,460 → 2022 $21,620,148 → 2023 $19,993,238 → 2024 $17,679,118 → 2025 $5,288,662 → 2026 −$8,407,459 → 2027 −$7,807,459. Debt $185,994,000 → 175,894,000 → 194,469,000 → 196,400,000 → 185,400,000 → 301,400,000 → 290,400,000. Five dates carry two estimates. |
| `mapping/debt.csv` | 60 rows, `check_debt()` green (15 groups). |
| `mapping/actuals.csv` | 30 rows: ACFR Budgetary Comparison Statement for 2022–23 (p44) and 2023–24 (p43); `check_actuals()` green. Shown as **What the Audits Show**. |
| `mapping/tax_rates.csv` | Millage 2021–22 22.6731 → 2026–27 26.6749 (6 rows) + EIT 0.5% for 2026 and 2027 (2 rows). |
| Tax page | Shared City/County/School page. Combinations: **City and County (property in the City) · City only · County only (outside the City) · School only · City, County and School**. Defaults: city→both, county→county, school→school. School renders 2026 ($3,822 on $150k at 25.4775 mills); 2027 needs a 2027 assessed value. |
| Rail | Overview · What changed · **Your taxes** · Funds and terms · About. The Fund balance page has no rail entry; the Fund list opens it and it marks Overview. |
| Intrafund `9800` $16.0M | Not income. Form prints no `5400` out-side; the audits record transfers out $16.1M (2022–23) and $16.6M (2023–24) against $3.5M budgeted. Caveat on the balance page. |

Gates at `629498e`: `validate_config` 73 files (33 CSVs) · `docs_config` 21 CSV schemas · `build --all` + `check --all`
0 mismatches, 3 governments · `build_pages --check` 139 address pages + 5 redirects (143 built) · browser 1280/375 clean.

## Next, in order

1. **EIT under "School only" (bug).** `web/app.js:5023` builds the income field for
   `taxRateGovs((r) => r.tax === 'earned_income' && r.year === now)[0]` — the *first* government, i.e. the City. The field
   carries `data-govs="<that one>"`, so under School only it is hidden and the School's EIT line disappears. Fix: collect
   every government with an EIT rate that year for the field's `data-govs`, and emit one EIT line per government with a
   rate (not one row keyed to the City). Check "School only" and "City, County and School" in the browser.
2. **`governments/lancaster-sd/notes/policy_notes.csv`** — the row that feeds the Overview's **What it costs you** tile,
   using the City's format: `year 2027, figure budget, item "Property tax", rate_from 25.4775, rate_to 26.6749, unit mills,
   change_pct 4.70, source "2026-27 gfb lancaster sd.pdf#page=12"`. **Quote the text field** (my two attempts failed on
   unquoted commas — the schema rejects the row and `changes.json` `policy` stays empty). Then `changes.py` writes it and
   `taxTiles()` renders it; verify the tile on `/school/`.
3. **FY2024–25 ACFR** — the collapse year. `sdlancaster.org` answers **403 to scripts** (UA/Referer don't help), Wayback
   has no snapshot (checked `archive.org/wayback/available` and the CDX index), Save Page Now returned 302 without
   creating one. Get a copy another way, then add both columns to `mapping/actuals.csv` and one `books/` entry only if the
   ACFR is ever to be read by a script (it isn't today).
4. **School tax page: the reassessment note is wrong for it.** The estimator assumes a government's "next" rate sits on the
   reassessed base (true for the City 12.64 → 5.71). The School's 2027 rate (26.6749) is the **2026–27** millage on the
   *old* base; the reassessment reset lands in its 2027–28 budget. Needs a per-government flag (or a rate-row property)
   saying whether the year is on the reassessed roll, and the "rate was reset" note gated on it.
5. **Earlier EIT years** — only 2025–26 and 2026–27 are in `tax_rates.csv`; the earlier forms' Act 1 pages print the same
   `6151` line (almost certainly 0.5% throughout) but are unverified.

## Facts worth not re-deriving

- **Intrafund transfer:** `9800` is new in 2026–27 ($16.0M). No earlier form prints it, and none prints a `5400` out-side;
  `5100-900` is only $11.37M, so it cannot hide it. PDE pairs 9800 with **function 5400** ("transfers between programs or
  activities within the same fund", eliminated at year-end). `9350 Enterprise Fund Transfers` ($250K, every year) is the
  *interfund* kind — from the Food Service enterprise fund — and is a separate line from `9800`; they used to be summed as
  "$16.3M" in the deck (wrong; fixed in `b82bb77`).
- **Act 1** (Taxpayer Relief Act, 2006): index cap on school property-tax increases, referendum/exception routes, and the
  homestead exclusion funded by gaming. Each form's "Comparison of Tax Rate Changes to Index" page is the test:
  2026–27 +4.70% against an index of 4.9%. 2026–27 form: levy $98,328,963 − homestead $8,723,338, × 95.68016% =
  $85,734,805 net real estate revenue. The site states the index but does not test the rate against it.
- **The School has not published a reassessed millage.** Newest form (printed 7/7/2026) sets 26.6749 for 2026–27 on the
  current roll ($3,686,198,000 taxable). A 2027-reassessment rate would sit in the 2027–28 budget, which isn't published.
- **Form vs audit:** the ACFR puts transfers out and borrowing under *other financing*, so its expenditures run below the
  form's; that difference is where the $16M transfers out live.

## Environment gotchas

- **`PYTHONPATH` is polluted** by the Hermes runtime (a Python 3.14 site-packages). Every project command must run as
  `env -u PYTHONPATH .venv/bin/python scripts/…` or `budget.py` dies importing `PIL._imaging`.
- **sdlancaster.org 403s non-browsers.** Use PDE's GFB address for the forms
  (`…/gfbdata/<YYYY-YY>/<YYYY-YY>%20gfb%20lancaster%20sd.pdf`, see `docs/SCHOOL_DISTRICT.md`); the district's own Past
  Budgets labels its files **a year off** (its "Budget 2024-2025" opens the year ending 6/30/2024).
- `web/data/`, `web/<route>/`, `web/404.html` and `governments/*/review/*/pages_*.md` are generated and git-ignored.
- A duplicate `"actuals": None` key in `build_school.py`'s budget dict silently overwrote the real value for one build —
  check for duplicate keys when a key reads null after a build.
- Local preview: `python3 -m http.server 8765 --directory web` from the repo root; 143 address pages.

## Files a new session will touch

`web/app.js` (`taxPage`, `taxTiles`, `formBalanceView`, `debtBlock`, `actualsBlock`, `yearEndHTML`, `financingSentence`) ·
`site.yaml` (`tax_estimate.combinations`, `default`) · `governments/lancaster-sd/{government.yaml,books/*.yaml,
mapping/{units,debt,actuals,tax_rates}.csv,notes/{known_issues,policy_notes}.csv,data/*.csv}` ·
`scripts/{build_school,check_school,manifest,build_pages,validate_config,changes}.py` ·
`docs/{REFERENCE,SITE,SCHOOL_DISTRICT,CONFIG}.md` · vault `log.md` and `Wiki/Features/school-district-launch.md`.
