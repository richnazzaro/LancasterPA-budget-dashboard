# Portable budget engine: plan

**Goal (owner, 2026-11-28).** Drop a budget PDF into a folder and get the dashboard for any **City, County or School District**. People edit only YAML/JSON files and check CSVs; no code changes per government or per year. The owner runs the process himself to validate it; Hermes builds, tests and documents it.

- Branch / worktree: `feature/portable-engine` in `Lancaster Dashboard - portable`, from `origin/main` `6693955`.
- Vault spec: `Wiki/Features/portable-engine.md` (decisions, audit, design). This file is the working plan and the hand-off point.
- Baseline inventory of hardcoded values: [`baseline-inventory.csv`](baseline-inventory.csv) (531 code lines at `6693955`; regenerate with `scripts/check_portable.py` once Phase 0 lands).

---

## Status (update this table at the end of every work session)

| Phase | Status | Last commit | Next action |
|---|---|---|---|
| 0 Contracts | **Merged PR #22** (2026-11-28) | 442d37a | — |
| 1 City into its folder | **Merged PR #23** (2026-11-28) | 1b9c5e4 (squashed; see PR #23) | — |
| 2 County into its folder | **Merged PR #24** (2026-11-28) | PR #24 | — |
| 3 Website reads the manifest | 3A + 3B merged (**PR #26**, `124d3c0`) and **3C close-out merged (PR #27, `744eafd`)**: `web/` is strict-clean (`check_portable --strict` lists no hit under `web/`; 84/84 screenshots after every slice) | 744eafd | — |
| 3 single view (separate feature) | **Merged PR #25** (2026-11-28); portable branch re-based on it (Trial merge verified before merging) | 33cbec4 | — |
| 4 Read / Detect / Review tools | **Merged PR #28** (2026-11-29, `c5c98c8`, deployed by Publish run 46310747748): `scripts/budget.py` (7 subcommands) with `detect_pages`, `detect_columns`, `detect_cover`, `budget_review`, `parse_book`, `detect_replay`; `ingest.py` is a thin wrapper; staffing is long form; `governments/replay-city/` scaffold (removed 2026-12-01). Re-verified on `c5c98c8`: `validate_config.py` OK 59 files; `check_dataset.py --all` 0 mismatches, 2 governments; `check_portable.py` 108 code hits (14 allowlisted), **0 under `web/`**. Open: `--strict` still exits 1 (script literals, mostly the County readers); review page has no visual baseline; "Fund Balance Projection" still spelled in `app.js` (8×) | `c5c98c8` | Owner check (≈1 hr): replay-city read → detect → review → parse. Then Phase 5 prep |
| 5 Pilot: School District of Lancaster | **Complete** (2026-12-01, owner sign-off): engine prep merged in **PR #29** (`02dc4a2`: `xposition_rows` detection 91/91, `check_portable --strict` 0 hits in CI, `vocabulary.reserve_document`, `check_vocabulary.py`, `check_review.py`); `pde2028` family (detect + `extract_pde2028.py` + checks); `governments/replay-school/` fixture (Manheim Township SD; removed 2026-12-01); template `docs/portable/templates/school_district/`; guide [`SCHOOL_DISTRICT.md`](SCHOOL_DISTRICT.md); `check_review --all` in CI. **B1 School District build** on `feature/school-build` (2026-11-30, `ad56c17`): `scripts/build_school.py` / `check_school.py` registered for `pde2028` (year from book YAML `book_year`; `units.csv`, `income_rules.csv`, `income_sources.csv` applied; Fund Balance Summary as `reserve` with same-date estimates side by side); the `replay-school` fixture got `income_rules.csv` and a partial `units.csv` and was built and checked in CI into a scratch folder (fixture since removed; CI now builds the unpublished `lancaster-sd` to a scratch folder); City and County at parity. **B2 School District site** on `feature/school-build` (2026-11-30, `a5a166b`): July–June year labels from `fiscal_year` (manifest carries it only for a non-January year; `yl()` in `app.js`), the Fund Balance page for the form's `reserve` (`same_date` estimates side by side, never chained), printed form totals shown as printed, `income: true` departments kept out of spending lists, the district's words in `kinds/school_district.yaml` `text`, a government.yaml without `data_files` loads the files its build wrote, tax page off by `features`; previewed locally with `lancaster-sd` (§3 of SCHOOL_DISTRICT.md), City and County screenshots unchanged. **B3 review fixes and merge prep** (2026-11-30): printed totals carry `covers`, school wording moved to the kind file, `check_school.py` gaps closed; the district is built and checked but **not published** — out of `site.yaml`, `web/school/` and `web/data/lancaster-sd/` removed, no `/pdfs/lancaster-sd` link; the site title and description are stamped from `site.yaml` by `build_pages.py` and allowlisted in `check_portable` (0 hits, `--strict`) | — | Owner sign-off recorded 2026-12-01. To publish the district, restore `- lancaster-sd` in `site.yaml` and rebuild. Open, not blocking portability: the school tax page (D2), the 9100/9200 borrowing class, the owner's own `government.yaml` wording |
| 6 Docs and hand-over | **Complete** (2026-12-01): `docs/ONBOARDING.md` rewritten as two journeys (Part A a new budget year for City/County/School with real runs; Part B a new area), templates README, PIPELINE/REBUILD/SITE/README/README(portable) updated, `docs_config.py --check` added to CI, broken doc links fixed, PLAN status closed, vault notes updated | — | D2 (the school tax page) is the only open school item; no documentation work is outstanding |

**Phase 6 (2026-12-01, Hermes):** documentation and hand-over done. `docs/ONBOARDING.md` now carries both journeys with real outputs: Part A adds a budget year for each kind (City four-command run, County family run and its documents, School PDE-2028), Part B stands up a new area (site.yaml, the government folder, government.yaml fields, mapping, text, tax, publish, removing the Lancaster examples). `docs/portable/README.md` is an index, `docs/portable/templates/README.md` explains the School template and why City/County start from a sibling, PIPELINE and REBUILD point at the one guide and no longer teach `config/*.json` or `Budget PDFs - City/`, SITE's stale links are fixed, `docs/portable/CONFIG.md` is regenerated, and `pages.yml` now runs `docs_config.py --check`. Verified: `validate_config.py` 60 files; `build_dataset.py --all` + `check_dataset.py --all` 0 mismatches; school to scratch 0 mismatches; `check_portable --strict` 0; `check_vocabulary.py` OK; `check_review.py --all` 4/4; `build_pages.py --check` 110 pages; `docs_config.py --check` current; `check_doc_links.py` 0 broken links; `node --check` OK.

**Fixtures removed (2026-12-01, owner):** `governments/replay-city/` and `governments/replay-school/` were deleted with their `data/processed/replay-*` output; there is no separate school fixture any more. CI builds and checks the committed but unpublished `lancaster-sd` into the runner's scratch folder instead. The dated paragraphs below describe the phases as they ran.

**Phase 0 (2026-11-28):** built by an Opus delegate, re-verified by Hermes: `validate_config.py` OK (42 files: 19 CSVs, 23 YAML/JSON, including today's `config/*.json` against the book schema); a `kind: town` copy fails with a plain message; `check_dataset.py` and `--entity county` 0 series mismatches; parity 83/83 files equal; `check_portable.py` 524 code hits (10 allowlisted: the checker's own table and the validator's temporary path table); `requirements-build.txt` installs on a fresh Python 3.12 and the validator and check run there; `pages.yml` has the install step (after PR #21 removed the debounce). Notes from the build: the plan's "531 lines" were 531 hits on 502 lines; book `status`/`layout_family` are optional until books move to YAML (make them required in Phase 1); the "own-year proposed column is never shown" rule can't be expressed yet (`hidden_columns` lists only `actual_ytd`); `income_sources` is `on` for both governments because the panel shows even without mapping rows (Phase 3 makes it `auto` = shown when the government has income lines).

**Phase 1 (2026-11-28, Hermes):** branch `feature/portable-phase1` from `442d37a`, worktree `Lancaster Dashboard - portable-p1`. Steps 1.1, 1.2, 1.4, 1.5 and 1.6 are done; 1.3 is half done (see below).

- **Moved (1.1):** `income_rules.csv`, `income_sources.csv` and `tax_rates.csv` split per government into `mapping/` (the `entity`/`government` column dropped; `tax_rates.json` still says `city`/`county`, taken from `government.yaml` `route`); `known_issues`, `line_notes`, `policy_notes`, `ocr_corrections`, `sign_corrections`, `staffing_corrections` → `notes/`; `tax_limit_lines.csv` and the ex-`config/tax_limit.json` → `content/rules/` (`tax_limit.yaml`); `org_structure_2027.csv` → `mapping/org_structure.csv`, `org_units_2027.csv` → `mapping/units.csv`, `org_descriptions_2027.csv` → `content/org_descriptions.csv`, with the year and the two PDFs in the new `org:` block of `government.yaml`.
- **Books (1.2):** all seven `config/*.json` became `books/<pdf stem>.yaml` (`layout_family`, `status: reviewed`, `figure` instead of `doc_type`, `_comment` keys as YAML comments).
- **Code:** `govconfig.Gov` (every folder of one government) and `govconfig.load_books()`; `--gov` on `ingest.py`, `build_dataset.py`, `check_dataset.py` (the old `--entity city|county` still works); every reader (income rules, income sources, tax rates, tax limit, org structure, changes, fund balance, crosscheck, extractors) takes its paths and its words from the government.
- **Roles (1.4):** `mapping/funds.csv` (`code_prefix, name, role, paid_by, description, printed_names`) with a schema; the build takes the primary fund and the printed roll-up names from it (it must agree with `display.primary_fund`), and the reserve draw is `income_rules.csv` class `draw` instead of object `499000`.
- **PDFs (1.6):** every City PDF (books, org chart, descriptions, audits) is in `sources/`; `web/pdfs` points there, so public addresses are unchanged; the County folder is linked as `sources/county` until Phase 2.
- **1.3 (finished in a second pass, Hermes):** `extract_budget.py` reads `amount_columns`, `note_fonts`, `staffing.columns`, `funds` and the department maps from the 2027 book's YAML. It stays a separate reader inside the `lineitem_columns` family, chosen by `reading: char_rows`: a test run of `extract_layout.py` on the 2027 book with an inferred config left staffing totals unparsed and five section totals off (up to $767,607), because that book's rows must be rebuilt from characters in drawing order; merging would only move the same code. `ingest.py` now picks the reader from a `(layout_family, reading)` table and stops on an unknown pair; the `extractor` key is gone from the schema and the books. `budget_common.make_fund_mapper(cfg, gov)` takes the main fund from `mapping/funds.csv` (`Gov.primary_fund`) and the other funds' department from the new book key `other_fund_department` (all seven books; a book that needs it and lacks it stops with a plain message); inferred drafts now carry `layout_family`, `reading` and `other_fund_department` and pass the schema. Re-extraction of all seven books and both checks give the same results as before the pass (same 20 lines of float noise; with `PYTHONHASHSEED=2` every `web/data` file equals `442d37a`).
- **Moved to Phase 4:** the staffing long form (`fiscal_year, figure, count, salary` rows instead of `count_<year>_<figure>` columns). No year is written in code (the column names come from each book's `staffing.columns`), so it is not portability debt; it belongs with the canonical `data/staffing.csv` that Phase 4's parse step writes, so the four readers (`build_dataset`, `changes`, `check_dataset`, the staffing corrections file) change once.
- **Verified:** `validate_config.py` 45 files; `build_dataset.py` for both governments is byte-identical to `442d37a` (parity 83/83); `check_dataset.py` 0 mismatches for City and County; re-running `ingest.py` for all seven City books reproduces every value and matches a run of the unmodified `442d37a` code on the same OCR cache; `check_portable.py` 524 → 423 code hits at the commit, 421 after the 1.3 pass.
- **Known:** five committed `validation_*.csv` files (2022, 2023, 2024, 2025, 2026 books) differ from a fresh run in staffing-sum float noise (e.g. 11.399999999999999 vs 11.4); no pass/fail flag changes.
- **Known:** the order of two notes in `positions.json` (`pairs.2023~2022.artifacts` 19 and 20, orgs 1861000/1862000) follows `PYTHONHASHSEED`, with the old and the new code alike (seeds 0–1 one order, 2–3 the other). Parity compares lists in order, so a rebuild can report this file as different; fix the sort in Phase 2 (it is a build bug, not a data change). The same fresh-vs-committed drift happens with the unmodified code at `442d37a`, so it predates this phase; the committed files are left as they are.
- **Docs:** README, PIPELINE, REFERENCE, SITE and REBUILD paths updated; `docs/portable/CONFIG.md` regenerated.

**Phase 3A (2026-11-28, Hermes; delegates interrupted twice):** branch `feature/portable-phase3a`, worktree `Lancaster Dashboard - portable-p3`, from `a7e1ae2`.
- **Visual gate:** `scratch/phase3/shots.py` photographs 21 routes × 1440/375 × light/dark (84 images) in Edge headless, with Google Fonts blocked and reduced motion forced, so runs repeat exactly (three runs of main gave 0 differences). **The current baseline is `scratch/phase3/base-sv`, taken from `main` `33cbec4` (after single-view merged)**; `base-main-a7e1ae2` is the earlier one, kept as history. Both are read-only. Expected result from here: 8 images differ — the terms pages — and only because of 3A.3's one intended text change; after that text is accepted (or reverted), the gate returns to 84/84.
- **Docs (2026-11-28):** `docs/portable/CONFIG.md` regenerated from the schemas (it now covers `about.yaml`; `scripts/docs_config.py` lists it); `docs/REFERENCE.md` section 1 is rewritten around `site.yaml` / `government.yaml` / `manifest.json`, with a new table of the `content/` files, and every `web/config.json` reference is gone; `docs/SITE.md` and `docs/PIPELINE.md` follow. `AGENTS.md` (local only) carries the same correction.
- **3A.1** (`dc3b529`): `scripts/manifest.py` writes `web/data/manifest.json` from `site.yaml`, `kinds/` and `governments/<id>/` (names, text, vocabulary, figure measures, funds with roles, paths, resolved features); `markdown_lite.py` converts the content Markdown subset; `web/config.json` deleted; `index.html` holds no site name, tagline or switch.
- **3A.2** (`cde4421`, `517f4d2`, and the changes-page commit): `app.js` gains `V()` (a government's words), `SENT()` (its sentences), `has()` (resolved features), `primFund()`/`isPrim()` (main fund by role). 43 of 52 government branches and all 10 fund-name code sites now read those. New kind vocabulary (`department_plural`, `unit_plural`, `levels`, `division_suffix`, `self_possessive`) and sentences (`units_title`, `units_note`, `figures_note`, `years_note`, `department_figure_word`); three data-derived features: `reserve_curve`, `changes_any_pair`, `elected_units`.
- **Verified after each step:** screenshots 84/84 identical; `build --all`; `check --all` (2 governments passed); `validate_config` 46 files; `web/data` equal to `a7e1ae2` apart from the new manifest; `node --check`.
- **single-view merged (2026-11-28):** `main` `33cbec4` carries it; this branch merged it (`0f2c3da`) with the recipe below and was re-verified against the new baseline: 76 of 84 images identical, the 8 terms pages being 3A.3's intended text change. Its new merged-home view now reads `V('department_plural')` and the changes data (`3baf09a`) instead of asking which government it is; `isCounty()` is down to 4 sites, all prose or the About page.
- **3A.3 done:** `FUND_INFO` → `mapping/funds.csv` (`long_description`, `paid_short`, schema updated; the fund intro names the government's main fund); `TAX_WHO` → `site.yaml tax_estimate.combinations` + per-government `default` (schema updated); the Funds and terms page's figure words, balance and "what is left out" → each government's `content/terms.yaml` (new `schemas/terms.schema.json`, Markdown with `{{slots}}` the site fills, `manifest.py` converts it, `_inline()` keeps a one-paragraph definition inside its `<dd>`).
  - **One intended text change:** that page's income definition now names `governments/<id>/mapping/income_rules.csv` (the file's real home since Phase 1) instead of the removed `data/income_rules.csv`. A DOM text diff of `#/terms` against `main` shows that sentence as the only difference; the only images that differ in the 84-image gate are the 8 terms-page shots.
- **3A.3 done, also:** the savings draw no longer matches a printed name and object 499000 in code: it asks `budget.json` `not_income` (class `draw`, from `mapping/income_rules.csv`) over the accounts list (`78f76ba`, pixel-neutral).
- **About pages done (2026-11-28, `1626576`):** both now read `governments/<id>/content/about.yaml` (`text:` keyed by section, markup with `{0}`, `{1}` … slots filled from the data). `app.js` keeps the data work and the two-column layout; `AT(key, values)` fills a section; a section the government has no data for is skipped in code (projections, reserve, context facts, elected offices, contact). The County's page is word-for-word identical; the City's differs only in the six places the owner asked to capitalise ("the City's"). Schema `schemas/about.schema.json`, `govconfig.about()`, manifest `about`.
- **Why the last two pages wait:** the budget-calendar page (42 remaining hits) and the About page (23) are prose that uses the *short* forms — "Council adopts…", "the Mayor signs…", "the City's Administrative Code" — while `kinds/*.yaml` carries the long ones ("City Council"). Substituting the vocabulary would change the words on the page ("City Council adopts…"), so these pages need their prose moved verbatim into `content/`, not a mechanical swap. That is a content-transcription job (calendar ≈200 lines in seven sections; About ≈170) that should be done with the pixel gate after each section.
- **About pages (2026-11-28, `d4b72c6`):** both now say "the County's" / "the city" through the kinds' `self_possessive` / `self_reference` (`selfPos()`, `selfRef()`), so a new government's About page reads with its own words. Pixel-identical; the five places where the City's prose writes a lowercase "the city's" while the vocabulary says "the City's" were left as literals (parity rule) — that copy mismatch is the owner's to settle.
- **3A.3 left (two page renderers, not just prose):**
  - **About page** (`renderAboutCounty()` for the County and the inline City sections): the paragraphs move to `content/about.md` as Markdown blocks with `{{slots}}`, keeping the *generated* link lists (books, resolutions, ACFRs, org chart) in code as slots — markdown_lite has no data loops.
  - **Budget calendar page** (`#/budget-calendar`, City): the charter timeline, its month-by-month steps, `CHARTER_PAGE`/`OLD_RULES_PAGE` and the "before the charter" section move to `content/calendar.yaml` (the manifest already converts a calendar file; `schemas/calendar.schema.json` exists), with the section/page map as data.
  - Then: the data-center wording, the remaining hardcoded years, `check_portable --strict` on `web/`, and refreshed `docs/REFERENCE.md`/`docs/SITE.md` (`REFERENCE.md` must list where each moved value now lives).

**Phase 3B (2026-11-28, Opus delegate):** same branch and worktree, on top of `b148d09`; commit `f71ccba` (verified: final-tree screenshots 84/84 against a fresh shoot of `b148d09`, plus 16/16 old-hash redirect shots).
- **Addresses** are real paths under each government's manifest `route`: `/city/`, `/city/changes`, `/city/about`, `/city/terms`, `/city/tax`, `/city/budget-calendar`, `/city/department/<d>`, `/city/department/<d>/bureau/<b>`, the same under `/county/`, `budget-calendar` included: that address draws its "no calendar yet" view, so the switch link and a direct open agree. `/` alone is still the default government (or the visitor's saved one). `?y=&m=&c=&f=&k=` unchanged. `app.js`: `parseHash()` reads `location.pathname` + `location.search`; `eh()` (via `ehFor(id, path)`) builds `/<route>/<path>` for every government, the default included; `navigate()` uses `history.pushState` + `onRoute(true)` (the redraw the old `hashchange` did) and a `popstate` listener replaces `hashchange`; one document click handler draws the site's own links in place, so a link no longer reloads the page; the government switch, the jump search and the two cross-government links use the same helpers. No route literal in code: every route comes from the manifest.
- **Old links:** at start-up an address with `#/…` is rewritten to its path with `history.replaceState` (no second load, no 404 for an address with no file) — `#/<page>` = the default government, `#/<route>/<page>` = that government. The content files' own `#/terms`-style links (calendar.yaml) are translated when clicked; they stay as written because editing them would change `manifest.json`.
- **A page at every address:** `scripts/build_pages.py` (engine code, names no government) copies `web/index.html` unchanged to `web/<route>/…/index.html` for every page, department and unit in each government's `budget.json`, plus `web/404.html` (GitHub Pages serves it for any other path, and the site shows "Page not found"); 110 files today (49 City incl. 404.html, 61 County). Called by `build_dataset.py` after `manifest.py`; `check_dataset.py` counts a missing, stale or leftover page as a mismatch (`--check` alone also works). `index.html` links `/styles.css` and `/app.js?v=20241128sv60` (bumped, so a visitor's cached hash-based `app.js` is not served at the new addresses); `app.js` fetches `/data/manifest.json` and makes the manifest's data, PDF and tax-rate paths root-absolute (`rootPath`).
- **Verified:** `node --check`; `validate_config` (51 files); `build_dataset --all` + `check_dataset --all` (0 series mismatches, both governments, pages check inside); `web/data` equal to `b148d09` (parity, 84 files); Python and JS `slug()` agree on 195 names and slugs; all 109 address folders answer 200 locally (with and without the trailing slash); browser: old-hash redirects, path pages, pushState navigation with no reload, back/forward, `?y=&m=` on a path, missing page, no console errors. **Screenshots:** a fresh hash-mode baseline of `b148d09` (`scratch/p3b/base-head`) against the path-mode run: 84/84 identical; 16 old-hash shots (redirect) identical too. `base-sv` itself now differs from `b148d09` in 40 images (home, terms and City About pages: 3A's changes), so it is no longer the gate for this branch.

**Phase 3C (2026-11-28/29, Hermes with Sonnet delegates):** branch `feature/portable-phase3c`, worktree `Lancaster Dashboard - portable-p3c`, from `124d3c0`. Slices: A (About is one renderer with a `layout:` key; tax page governments come from rate rows; calendar `#/` links are real paths), B1 (fund names from `pfName()`/fund roles), B2 (remaining government/fund/phrase literals moved to `text:` keys, `source_labels` and manifest fills; `isCounty()` deleted), B3 (year literals: staff notes, org-source labels and the bureau note read `D.newest_year` and `CFG.org_as_of`; the County rollover row reads the context year; comments carry no example years). Each slice was held to byte-identical rendering: 84/84 screenshots against a baseline of the branch before slice A. `scripts/build_pages.py` now also stamps the site description (`site.yaml`) into the meta tag of `web/index.html`, so every page copy and `404.html` carries it for crawlers (B2 had left it empty and filled it in `app.js` only); `--check` fails if the stamp is missing. One allowlist row covers that generated tag. Not done, on purpose: the CI `--strict` flip (see table), and "Fund Balance Projection" wording.

### Merging `feature/single-view` (owner, announced 2026-11-28)

`single-view` (20 commits, `b278f4e`, branched at Phase 1 `27fef76`) rewrites the home page into one merged view (+336 lines in `app.js`), adds +225 lines in `styles.css`, renames the site ("Lancaster Budget Dashboard"), and re-adds a literal title/wordmark/switch in `index.html` plus an edit to `web/config.json`.

**A trial merge into `feature/portable-phase3a` was done in a scratch worktree and verified.** Conflicts are four files and small:
- `web/app.js` — one hunk: my `has('changes_any_pair')` lines against single-view's `isCounty()` lines **plus a new `mergedHome()` line**. Resolution: keep mine, add the `mergedHome()` line.
- `web/index.html` — two hunks: keep the data-driven empty title/wordmark/switch (manifest fills them), take single-view's `<meta name="description">`.
- `schemas/site.schema.json` — formatting only (mine is expanded) plus the title example: keep mine, set the example to "Lancaster Budget Dashboard".
- `web/config.json` — modify/delete: **stays deleted**. Its only change was `site_title`, which lives in `site.yaml` (auto-merged), so the rename reaches the site through `manifest.json`.
- `site.yaml` merged cleanly.

**Verified after the trial merge:** `validate_config` 48 files; `manifest.py` writes; `node --check`; the site is pixel-identical to `single-view` on 76 of 84 images, and the 8 that differ are the terms pages (the one intended text change in 3A.3). **So single-view's UI survives 3A unchanged.**

**Still to do after the owner merges:**
1. Merge the new `main` into `feature/portable-phase3a` with the resolution above; **re-take the visual baseline from the new `main`** (the `a7e1ae2` baseline is obsolete by design: single-view changes the UI), and keep it read-only.
2. `single-view`'s new code carries **7 `isCounty()` sites** (e.g. `mvFold(outAll, isCounty() ? 'groups' : 'departments')`) and its own wording; convert them to `V('department_plural')` / `has(...)` and move the words with the same treatment as 3A.2.
3. `docs/SINGLE_VIEW.md`, `DESIGN.md`, `REFERENCE.md` and `README.md` come with it: fold the moved values into `REFERENCE.md` (its rule: update it in the same commit as any `web/` change) and make sure `SINGLE_VIEW.md` says where its configuration now lives.
4. Then the rest of 3A.3 (About page, budget-calendar page) as described below.

**Phase 2 (2026-11-28, Opus delegate):** branch `feature/portable-phase2` from `27fef76`, worktree `Lancaster Dashboard - portable-p2`. Steps 2.1–2.7 of the brief are done (the brief's numbering: 2.3 literals, 2.4 one build/check, 2.5 PDFs, 2.6 positions order, 2.7 workflow).

- **Books (2.1):** the nine County JSONs became `governments/lancaster-county/books/<pdf stem>.yaml` (`xposition_rows` for the three budget books, `audited_report` for the ACFRs, `budget_resolution` for the resolutions; `status: reviewed`; new key `folder` names the `sources/` subfolder). `layout_family` and `status` are now required by `book.schema.json`. `govconfig.Gov` gained `books_of(family)`, `books_by(family, year_field)` (stops on two books for one year) and `source_path(doc)` (renamed from `pdf()` in T2e); `government_for_family()` picks the government for a family's stand-alone script (`--gov` on each). `ingest.py --gov lancaster-county --all` (= `--county`) runs books, resolutions, context facts, then ACFRs. The allowlist lives at `scripts/portable_allowlist.csv`.
- **Hand-kept files (2.2):** `org_units` → `mapping/departments.csv`, `account_changes` → `mapping/`, `known_issues`, `ocr_corrections`, `context_facts` → `notes/`, `elected_offices` → `content/` (reader-facing labels). CSV schemas renamed without the `county_` prefix; `validate_config.py` finds every government's hand-kept CSV by its place in the folder (`GOVERNMENT_CSV`) and reports one no schema covers.
- **Literals (2.3):** `mapping/funds.csv` for the County (row order = fund order, replaces `FUND_ORDER`; `General Fund` role primary, so `Gov.primary_fund` replaces the `"General Fund"` comparisons in `build_county`/`check_county`); `government.yaml` `org` block (units, `group_by: code_letter`, chart PDF/page, the elected-office chart and list pages), `context.presentation`, `source_path_label` (the `path` prefix budget.json writes, kept byte-identical), `display.reserve_name` for the balance name, `route` for `entity`. `web/config.json` and `web/app.js` untouched (Phase 3).
- **One build, one check (2.4):** `build_dataset.py` / `check_dataset.py` pick the County modules by the government's book family (`FAMILY_BUILDERS`, `FAMILY_CHECKS`), not by name or kind; `--all` builds/checks every government in `site.yaml`; a configuration error prints one line instead of a traceback. The module code stays in `build_county.py` / `check_county.py`.
- **PDFs (2.5):** `Budget PDFs - County/**` → `governments/lancaster-county/sources/` (subfolders kept); `governments/lancaster-city/sources/county` now links there. `cp -RL web/.` before and after: same 36 files, same SHA-1 for all 22 PDFs.
- **Determinism (2.6):** `changes.py` iterated a set of org codes when pairing moved orgs; it now sorts them. Seeds 0, 1, 2, 3 all give the committed `positions.json`.
- **Workflow (2.7):** one `pages.yml` step runs `build_dataset.py --all` and `check_dataset.py --all`; the symlink comment is fixed; the file parses as YAML.
- **Verified:** `ingest.py --gov lancaster-county --all` and `--county` exit 0 (1720/1794/1743 line items; 181 resolution figures, 201 checks; 34 context facts, 64 page checks, 0 failed; Table 3 12 figures); City `ingest.py --all` exit 0; `build_dataset.py --all` without a fixed seed; parity 78 of 83 equal, the 5 others are the known City `validation_*.csv` float noise (all `web/data` equal); `check_dataset.py --all` 0 series mismatches for both, County check prints the same 113 `ok` lines and the same DIFF lines as at baseline; `validate_config.py` OK, 46 files (23 CSVs); `check_portable.py` 421 → 381 code hits.
- **Known:** County-only extraction code (`extract_county*.py`, `county_rows.py`) still matches printed labels such as "General Fund" and ACFR table titles; those are words the book prints, kept in the family readers. `build_county`/`check_county` still resolve their government at import (the one with `xposition_rows` books); a second government of that family needs them to take `gov` as a parameter.

**Done before Phase 0 (2026-11-28):** plan committed locally; owner decisions D1–D6 and the opening view recorded; origin/main `fcbabbb` merged in; worktree created; PyYAML 6.0.4 and jsonschema 4.26.0 installed in the main checkout's `.venv` (not yet in `requirements.txt`); baseline inventory written; School District of Lancaster sources checked (below); this plan.

---

## Owner decisions (2026-11-28)

1. Government kinds: County, City, School District.
2. One site. The government switch lists only governments with data; with one government there is no switch.
3. City-only features stay in the engine as optional modules, shown when a government uses them.
4. The Home Rule calendar becomes a general **budget calendar** driven by a file.
5. Pilot: **School District of Lancaster**.
6. Top folder name: `governments/`.
7. PyYAML + jsonschema may be added.
8. The owner goes through every step himself to validate it. Every phase ends with an **Owner check** that he runs.
9. **D1:** a July–June year is stored as the year it ends (2027) and shown as "2026–27" (label pattern in `government.yaml`).
10. **D3:** one PR per phase; the owner merges each.
11. **D6:** government ids `lancaster-city`, `lancaster-county`, `sd-lancaster`. Addresses become real paths, **`/city/…`, `/county/…`, `/school/…`**, instead of `#/…` (Phase 3.3). Old `#/` links keep working by redirect.
12. **Opening view:** `/` always opens the City (most readers look there first). It is a setting, `default_government: lancaster-city` in `site.yaml`, not code.
13. **D2:** School District tax **is** included on the tax estimate page once the district's data exists (Phase 5). Main's current note "school district taxes are not included" (`fcbabbb`) then disappears by the same feature rule: shown only while a government in the area has no tax rates.
14. **D4:** PDFs are dropped in `governments/<id>/inbox/`; once a book is reviewed and parses with its checks passing, the pipeline moves it to `governments/<id>/sources/` (a `git mv` when tracked). Today's PDFs move there in Phases 1 and 2. Public PDF addresses stay the same (`/pdfs/…`, `/pdfs/county/…`): the site build copies each government's `sources/` to the `pdf_path` set in `government.yaml`.
15. **D5:** content files are Markdown (small subset, converted at build time).

## Open decisions (ask before the phase that needs them)

| # | Question | Default if not answered | Needed by |
|---|---|---|---|
| — | None open. New questions go here with a default and the phase that needs them. | | |

---

## Target design (short form; full spec in the vault)

```
site.yaml                         site title, contact, repo, government order, default government
kinds/{city,county,school_district}.yaml   default vocabulary (governing body, executive, figure names)
schemas/*.schema.json             one per YAML file and one per hand-kept CSV (columns + types)
governments/<id>/
  government.yaml                 name, kind, route, fiscal year, sources_dir, display rules, features
  books/<book>.yaml               per PDF: layout family, columns -> year + figure, page ranges, status
  mapping/  funds.csv (with role), departments.csv, units.csv, categories.csv,
            account_codes.csv, income_rules.csv, income_sources.csv
  notes/    known_issues.csv, line_notes.csv, policy_notes.csv, corrections.csv, context_facts.csv
  content/  about.md, calendar.yaml, glossary.yaml, rules/*.yaml (e.g. tax_limit.yaml)
  inbox/           drop new PDFs here
  sources/         processed PDFs (moved here after review + passing checks); published at pdf_path
  review/<book>/   generated: pages/NNN.md, words.tsv, headings.csv, checks.csv, index.html
  data/            generated: spending.csv, income.csv, staffing.csv, balance.csv, actuals.csv
engine/ (= today's scripts/, renamed at the end)  read, detect, extractors, build, check, web app
web/data/manifest.json            generated: governments, routes, labels, data paths, features present
```

### Layout families (one extractor each; a new government reuses one)

| Family | Today | Used by |
|---|---|---|
| `lineitem_columns` | `reading: word_boxes` → `extract_layout.py` (text layer or OCR, numbers placed by x-position); `reading: char_rows` → `extract_budget.py` (characters in drawing order, for books printed from a spreadsheet whose titles overflow) | Lancaster City books 2022–2026 (word boxes), 2027 (char rows) |
| `projection_book` | `extract_projections.py` | City 2028–2029 projections |
| `xposition_rows` | `county_rows.py` + `extract_county.py` | Lancaster County books |
| `pde2028` | **new** | Any Pennsylvania school district's PDE-2028 General Fund Budget |
| Supporting pages | `fund_balance.py`, `extract_county_resolutions.py`, `extract_county_acfr.py`, `extract_org_descriptions.py` | balance chain, actuals, org text |

OCR is an option of the Read step (`ocr_pages.py`), not a family.

### Feature modules (shown only when their data exists)

| Module | Shown when | Today |
|---|---|---|
| Reserve / fund balance | `data/balance.csv` has rows | City Reserve Fund, County General Fund Balance |
| Staff and positions | `data/staffing.csv` has rows | City |
| Audited actuals | `data/actuals.csv` has rows | County ACFR |
| Projections | a book with `figure: projection` | City |
| Tax limit test | `content/rules/tax_limit.yaml` | City § 8.08 6% |
| Tax estimate | rows for the government in `tax_rates.csv` | City, County |
| Budget calendar | `content/calendar.yaml` | City Home Rule calendar |
| Context facts | `notes/context_facts.csv` | County |
| Unit descriptions | `mapping/units.csv` has description ids | City org descriptions |
| Income sources | `mapping/income_sources.csv` | City, County |

### Rules for all code (checked by `check_portable.py` in CI from Phase 3)

1. Engine code names no government, year, fund, department, account code or source file.
2. A new feature is a module that reads its own file and shows only when it has data.
3. Reader-facing text lives in `content/`, `kinds/` or mapping CSVs, not in code.
4. Every YAML/CSV the owner edits has a schema; errors name the file, the row/field and what is expected, in plain words.
5. A new PDF layout may need a new family (engine code, once). A new government or year never does.

---

## Cross-phase tools (built in Phase 0, used by every gate)

- **Parity harness** `scripts/parity.py snapshot <git-ref> <dir>` then `scripts/parity.py compare <dir>`: compares every JSON file as parsed data, ignoring `generated`, and sorting the `values` keys in `changes.json` (their order follows `PYTHONHASHSEED`, a known non-issue). The baseline is a snapshot of `web/data/` at `6693955`, saved outside the repo in the scratch dir and also reproducible with `git show 6693955:web/data/...`.
- **Processed-CSV parity**: re-run extraction for every book and diff `data/processed/*.csv` against `6693955` (sorted rows).
- **Screenshot baseline** (Phase 3): every route, 1440 and 375, light and dark, from the live site before Phase 3 starts.
- **`check_portable.py`**: the inventory above as a check, with a reviewed allowlist `scripts/portable_allowlist.csv` (file, pattern, reason). Report-only until Phase 3, then a CI failure.

---

## Phase 0: Contracts (no change to the site)

**Goal:** the file formats exist, validate, and describe Lancaster City and County as they are today.

| Step | Work | Files |
|---|---|---|
| 0.1 | Pin `PyYAML==6.0.4`, `jsonschema==4.26.0` in `requirements.txt`; add `requirements-build.txt` (just those two) and a `pip install -r requirements-build.txt` step to `pages.yml` (the build is stdlib-only today, so CI installs nothing). **Main's debounce step (PR #20) is removed by branch `chore/pages-timeout` (`7deebc3`, keeps `timeout-minutes: 30`); merge that first, then edit `pages.yml` here.** | requirements*.txt, .github/workflows/pages.yml |
| 0.2 | Schemas for `site.yaml`, `government.yaml`, `kinds/*.yaml`, `books/*.yaml`, `calendar.yaml`, `rules/tax_limit.yaml`, and one per hand-kept CSV (required columns, types, allowed values) | schemas/ |
| 0.3 | Loader `scripts/govconfig.py`: `load_site()`, `load_government(id)`, `book_config(gov, pdf)`, path resolution (`sources_dir`, `mapping/`, `notes/`), plain error messages | scripts/govconfig.py |
| 0.4 | `scripts/validate_config.py`: validates every YAML and CSV; exit 1 with readable messages | scripts/ |
| 0.5 | Hand-write `site.yaml`, `governments/lancaster-city/government.yaml`, `governments/lancaster-county/government.yaml`, `kinds/*.yaml` from today's `web/config.json` and AGENTS.md rules (figure rules, default fund, features). Not read by the build yet. | governments/, kinds/, site.yaml |
| 0.6 | `scripts/check_portable.py` (report mode) + allowlist; `scripts/parity.py`; snapshot the baseline | scripts/, config/ |
| 0.7 | `scripts/docs_config.py` generates `docs/portable/CONFIG.md` (every field: meaning, type, example) from the schemas | docs/portable/CONFIG.md |

**Gate:** `validate_config.py` passes; a broken field gives a message naming file + field; `check_dataset.py` and `--entity county` 0 series mismatches; `parity.py` shows `web/data` unchanged.

**Owner check (≈15 min):** open `governments/lancaster-city/government.yaml` and read it against the live site; run `python scripts/validate_config.py`; change `kind: city` to `kind: town` and read the error; read `docs/portable/CONFIG.md`.

## Phase 1: Lancaster City into its folder

**Goal:** every City-specific value the City pipeline uses comes from `governments/lancaster-city/`. Output identical.

| Step | Work |
|---|---|
| 1.1 | `git mv` City hand-kept files: `data/income_rules.csv`, `income_sources.csv`, `known_issues.csv`, `line_notes.csv`, `policy_notes.csv`, `ocr_corrections.csv`, `sign_corrections.csv`, `staffing_corrections.csv`, `tax_limit_lines.csv`, `org_*_2027.csv` → `mapping/`/`notes/`/`content/rules/` (org files lose the `_2027` suffix; `as_of: 2027` and the chart/description PDFs go in `government.yaml`). Note: `income_rules.csv` (and `income_sources.csv`, `tax_rates.csv`) hold City and County rows in one file with an `entity`/`government` column; split each per government (the tax estimate page then gathers every government's `tax_rates.csv`). |
| 1.2 | Per-book configs `config/*.json` → `books/*.yaml` (mechanical conversion; `_comment` keys become YAML comments). |
| 1.3 | Merge `extract_budget.py` into the `lineitem_columns` family: its `AMOUNT_COLUMNS`, `FUNDS`, `GENERAL_FUND_DEPARTMENTS`, overrides, `NOTE_FONT_SUFFIXES` and the `count_2027_*` staffing field names come from the 2027 book's YAML. Done as a reader inside the family (`reading: char_rows`), chosen by `ingest.py` from `(layout_family, reading)`. Staffing long form: moved to 4.5. |
| 1.4 | Fund roles: `mapping/funds.csv` (`code_prefix, name, role, paid_by, description`). Replace `"General Fund"` / `"Reserve Fund"` literals in `build_dataset.py`, `check_dataset.py`, `changes.py`, `fund_balance.py`, `extract_projections.py`, `tax_limit.py` with role lookups; replace object `499000` with the `draw` class already in `income_rules.csv`. |
| 1.5 | `ingest.py`, `build_dataset.py`, `check_dataset.py` take `--gov lancaster-city` (default from `site.yaml`), read paths from the loader. |
| 1.6 | Move the City PDFs from `Budget PDFs - City/` to `governments/lancaster-city/sources/` (`git mv`; the untracked capital budget PDF stays the owner's to place); point `web/pdfs` at it so public PDF addresses do not change (D4). |

**Gate:** processed-CSV parity for all 7 City books; `parity.py` equal for `budget.json`, `changes.json`, `staffing.json`, `positions.json`, `tax_rates.json`; `check_dataset.py` 0 mismatches; `check_portable.py` shows no City literals left in the touched scripts (or each is allowlisted with a reason).

**Owner check (≈30 min):** run the four City commands from the new paths (`ingest --gov lancaster-city --all`, build, check, preview); open `mapping/funds.csv` and `books/2027-….yaml` and confirm they say what the book prints. (Fund descriptions are not in `budget.json` yet; they reach the site in Phase 3, when `FUND_INFO` leaves `app.js`.) Instead, try the guard: change the General Fund's `role` from `primary` to `special` in `mapping/funds.csv`, run `python scripts/build_dataset.py`, read the error, and change it back.

## Phase 2: Lancaster County into its folder

**Goal:** same as Phase 1 for County; one build and one check for every government.

| Step | Work |
|---|---|
| 2.1 | `config/county/*.json`, `acfr/*.json`, `resolutions/*.json` → `governments/lancaster-county/books/` (ACFR and resolutions as books with their own family). |
| 2.2 | `data/county/*` (`account_changes`, `context_facts`, `elected_offices`, `known_issues`, `ocr_corrections`, `org_units`) → `mapping/`, `notes/`, `content/`. `FUND_ORDER`, `CHART_DOC/CHART_PAGE`, the description strings in `build_county.py` and `config.json` `fund_names` → `funds.csv` / `government.yaml` / `content/`. |
| 2.3 | Fold `build_county.py` / `check_county.py` into `build_dataset.py` / `check_dataset.py` as modules (actuals, context facts, resolution-based balance). `--entity county` stays as an alias for `--gov lancaster-county`. |
| 2.4 | `pages.yml`: loop over `site.yaml` governments instead of two fixed steps. |
| 2.5 | Move the County PDFs (books, `Resolutions/`, ACFRs) to `governments/lancaster-county/sources/`; public `/pdfs/county/…` addresses unchanged. |

**Gate:** processed-CSV parity for the 3 County books, ACFRs, resolutions; `parity.py` equal for `web/data/county/*`; both checks 0 mismatches; no County literals in the shared scripts.

**Owner check (≈20 min):** run from the repository root, with the venv active.
1. `python scripts/ingest.py --gov lancaster-county --all` (≈3 min): exits 0; the last line is "Table 3 fund balances: 12 figures …".
2. `python scripts/build_dataset.py --all && python scripts/check_dataset.py --all`: one command builds and checks both governments; it ends "--all: 2 government(s) passed".
3. `python scripts/parity.py snapshot HEAD /tmp/p2-head && python scripts/parity.py compare /tmp/p2-head`: every `web/data` file equal (parity ignores the build time `generated`; `git diff web/data` also shows `changes.json` re-ordered keys, which parity compares as parsed data). Afterwards `git checkout -- web/data data/processed`.
4. Open `governments/lancaster-county/mapping/funds.csv` beside the 2026 budget book's fund list (`governments/lancaster-county/sources/County-2026-Budget-Book.pdf`, the fund summary pages) and the ACFR's fund schedules: every fund the book prints is a row, the names match, the row order is the order you want funds listed. The `description` column is the site's short fund name for now; write a plain sentence where you want one (it reaches the site in Phase 3).
5. Open `governments/lancaster-county/government.yaml` (`org`, `context`, `source_path_label`) and one book YAML, e.g. `books/County-ACFR-2025.yaml`, and confirm they say what the PDFs print.
6. Guard: in `books/County-Resolution-79-of-2025.yaml` change `budget_year: 2026` to `2025`, run `python scripts/build_dataset.py --all`, read the one-line error ("configuration error: governments/lancaster-county/books: two budget_resolution books for budget_year 2025: County-Resolution-79-of-2025.pdf and County-Resolution-83-of-2024.pdf"), and change it back.
7. `python -m http.server 8765 --directory web`, open http://localhost:8765/#/county/ and a County ACFR and a resolution source link: the PDFs still open at `pdfs/county/ACFR/…` and `pdfs/county/Resolutions/…`.

## Phase 3: The website reads the manifest

**Goal:** `web/app.js` names no government. The switch, routes, labels, features and text come from generated files. The site looks exactly as it does today.

| Step | Work |
|---|---|
| 3.0 | Screenshot baseline of the live site (every route, 1440/375, light/dark). |
| 3.1 | Build writes `web/data/manifest.json` (site + per government: id, route, label, kind, names, data/pdf paths, fiscal-year label, vocabulary, features present). `web/config.json` becomes generated from `site.yaml` + `government.yaml` (or is replaced by the manifest; same content). |
| 3.2 | Replace each `isCounty()`/`ENT` branch (71 in `app.js`, listed in the inventory) with a feature check, a vocabulary word, or data. `EXPLAIN_FIGURES`, `FUND_INFO`, `FUND_INTRO`, `TAX_WHO`, `CHARTER_PAGE`, `OLD_RULES_PAGE`, the calendar steps, the County about text and the data-center wording move to content/mapping files. |
| 3.3 | Government switch: built from the manifest; hidden when one government has data. **Path addresses (D6):** `/city/`, `/county/`, `/school/`, then the page (`/city/department/<d>/bureau/<b>`, `/county/changes`, `/school/about`…), with `?y=&m=&c=` unchanged. GitHub Pages has no server rewrites, so the build writes a small `index.html` for every address (the route list is finite: home, changes, about, terms, budget-calendar, tax, each department and bureau, per government) and the app switches pages with the History API. Asset, data and PDF paths become root-absolute (`/styles.css`, `/data/…`, `/pdfs/…`) because a page at `/city/department/x/` would resolve relative paths wrongly. `/` shows the default government (or a chooser; owner decides when the School District arrives). The root page turns every old `#/…` and `#/county/…` link into its new path with `location.replace`, so shared links still open the same view. Gate adds: every generated address returns 200 locally; every old hash route redirects to the matching path. |
| 3.4 | Budget calendar page renders any `calendar.yaml`; the nav item appears only when the current government has one (label from the file). |
| 3.5 | Docs: SITE.md, REFERENCE.md (refresh every line link), README, DESIGN.md; EDITING.md lines listed for the owner. |

**Gate:** screenshot comparison shows no unexplained difference; every route works for City and County; `node --check`; both checks 0; `check_portable.py` passes on `web/` and becomes a CI failure.

**Owner check (≈30 min):** browse both governments; set `features.budget_calendar: off` in `government.yaml`, rebuild, see the page and nav item go; edit `content/about.md` and see it on the About page.

## Phase 4: Read / Detect / Review tools

**Goal:** a new PDF goes from inbox to a reviewed config with as little typing as possible, and the reviewer can see what the script understood.

**Status (2026-11-29): merged in PR #28 (`c5c98c8`, deployed by Publish run 46310747748).** Tools: `scripts/budget.py` (`read/detect/review/parse/build/check/preview`), `detect_pages.py`, `detect_columns.py`, `detect_cover.py`, `parse_book.py`, `budget_review.py`, `detect_replay.py`; `ingest.py` is a thin wrapper; staffing CSVs are long form. `governments/replay-city/` is the owner-check scaffold (not in `site.yaml`, so `--all` skips it). Owner flow replayed on the 2027 City book: read → detect (draft) → review → parse refuses a draft (exit 2) → after review, parse writes the CSVs and moves the PDF `inbox/` → `sources/`; the reviewed run printed 976 line items, 708 positions, 213 checks passed + 1 acknowledged.

**Gate measured (2026-11-29, `detect_replay.py`):** City — family 7/7, columns 38/38, line-item pages 782/810 (97%), staffing 353/353, funds 32/38, departments 54/56. **County — family 9/9 but 0/91 line-item pages and 0 columns**, because `detect_columns.py` only knows `lineitem_columns`. That gap, and the ones listed in row 4 of the status table, are the engine work that comes before the pilot.

| Step | Work |
|---|---|
| 4.1 | `scripts/budget.py` CLI with subcommands `read, detect, review, parse, build, check, preview` (`ingest.py` stays as a wrapper). |
| 4.2 | **read**: text layer or OCR (existing detection in `ingest.py` + `ocr_pages.py`); writes `review/<book>/pages/NNN.md` (readable) and `words.tsv` (word, x0, x1, top, bottom, font, size, page). |
| 4.3 | **detect**: page kinds (line items, summary, staffing, balance, narrative); column headers → year + figure (generalise `ingest.py`'s header inference); account-code pattern (most common leading token shapes); headings (font, caps, position, a `TOTAL - X` that closes them) → `headings.csv` with page, guessed role and confidence; government name, kind and budget year from the cover/title lines; layout family by matching each family's signature. Writes `books/<book>.yaml` with `status: draft` and appends unknown codes to mapping CSVs with `status: review`. |
| 4.4 | **review**: writes `review/<book>/index.html`: summary (what was found, what needs a decision), then per page the rendered PDF page beside the parsed rows, each row's fund/department/category, unmatched lines and failed totals highlighted, and the exact file + row to edit. Read-only: all edits go in YAML/CSV. |
| 4.5 | **parse**: runs the family's extractor; writes `data/*.csv` (staffing in long form, `fiscal_year, figure, count, salary`, replacing the `count_<year>_<figure>` columns; update `build_dataset`, `changes`, `check_dataset` and `notes/staffing_corrections.csv` together) and `review/<book>/checks.csv`; refuses a `status: draft` book. When the book is reviewed and every check passes or is acknowledged, moves the PDF from `inbox/` to `sources/` (D4). |

### Phase 4 hand-off chunks (2026-11-29)

Base: `origin/main` `744eafd` (Phases 0–3 merged, PRs #22–#27). Worktree `Lancaster Dashboard - portable-p4`, branch `feature/portable-phase4`. One sub-commit per chunk; one PR for the phase when the owner says so. Routes are the six-rung ladder in `delegation.backends.model_map.options` (2026-11-29): General (local Qwen3.5-9B), Free (Nous `stepfun/step-3.7-flash:free`), Haiku, DeepSeek (`deepseek-v4-flash-0731`), Sonnet, Opus. Children get their own brief with owned files, "do not commit", "never delete files you did not create; no `rm` of untracked files, no `git clean`"; the parent verifies and commits by file name.

| Chunk | Route | Depends on | Owned files (no overlap in parallel) |
|---|---|---|---|
| **P4-0** CLI skeleton + `read` | General (local) | — | new `scripts/budget.py`; `scripts/ingest.py` untouched here |
| **P4-1** detect A: page kinds + `headings.csv` | DeepSeek | P4-0 | new `scripts/detect_pages.py` |
| **P4-2** detect B: column headers → year + figure | Sonnet | P4-0 | new `scripts/detect_columns.py` |
| **P4-3** detect C: cover, account codes, draft YAML | Haiku | P4-1, P4-2 | new `scripts/detect_cover.py` |
| **P4-4** `review` HTML builder | Haiku | P4-0 | new `scripts/budget_review.py` |
| **P4-5a** staffing long-form refactor | Sonnet | P4-0 | `scripts/build_dataset.py`, `scripts/changes.py`, `scripts/check_dataset.py`, `notes/staffing_corrections.csv` (per government) |
| **P4-5b** `parse` + canonical CSVs + checks + inbox move | DeepSeek | P4-5a | `scripts/budget.py` (parse), new `data/*.csv` writers |
| **P4-6** detect-replay report; `ingest.py` thin wrapper | Free for the report, DeepSeek for the wrapper rewire | P4-2, P4-5b | new `scripts/detect_replay.py`; `scripts/ingest.py` |
| **P4-7** `replay-city` scaffold, docs, status rows | General (local); Opus final review of the whole phase | all | `governments/replay-city/`, `docs/portable/PLAN.md`, `docs/portable/CONFIG.md`, vault note |

**P4-0 — `budget.py` CLI skeleton + `read`.** New file, mechanical. `argparse` subcommands `read, detect, review, parse, build, check, preview`; no government name or year in code. `read <pdf>` resolves a `Gov` through `govconfig.resolve_government()` / `govconfig.government_of()` (both exist in `scripts/govconfig.py`) and reuses detection without reimplementing it: `ingest.text_share()` and `TEXT_PAGE_CHARS` / `TEXT_BOOK_SHARE` for text vs OCR; `ocr_pages.ocr_document()` and `ocr_pages.cache_dir()` for scanned books; `extract_layout.load_text_page_lines()` / `load_page_lines()` for words. Writes `gov.review/<pdf-name>/pages/NNN.md` (readable text, for people) and `gov.review/<pdf-name>/words.tsv` with columns `word,x0,x1,top,bottom,font,size,page` (the parser's real input — markdown loses x-positions). Copy the word attributes from `extract_layout.Word` (`text, left, top, right, bottom, conf`; `fontname` comes from `page.extract_words(extra_attrs=["fontname"])` on the text path). Gate: on one text-layer City book and one scanned book, `words.tsv` has the documented columns and its rows line up with the existing OCR cache; `python -m py_compile scripts/budget.py` passes.

**P4-1 — detect A: page kinds + headings.** New module `scripts/detect_pages.py`, loaded by `budget.py`'s detect subcommand. From words.tsv classify each page `line_items | summary | staffing | balance | narrative` (signals: header-token rows, `STAFFING`, `TOTAL - X`, fund-balance chain rows). Headings by font/size/caps/position with a `TOTAL - X` closing a section → `gov.review/<pdf-name>/headings.csv` columns `page, heading, guessed_role, confidence`. Reuse the font model already in `extract_budget.py` (note fonts vs table fonts) and the staffing header map `ingest.STAFF_HEADER`; do not invent a second font parser. Gate: run on the 2027 City book and the 2026 City book; every known summary/staffing/balance page is classed correctly, and unknown pages are reported rather than guessed silently.

**P4-2 — detect B: column headers → year + figure (generalise `ingest.py`).** New module `scripts/detect_columns.py`, loaded by `budget.py`'s detect subcommand. Lift `ingest._header_signature`, `_column_meaning`, `_staffing_row` and `infer_config` into it, unchanged in behaviour first; columns get `fiscal_year`, `doc_type`/`figure`, regex header, page ranges; layout family matched from each family's signature. Gate: detect re-run on a reviewed book reproduces that book's column years/figures and page ranges; report any column it cannot place instead of guessing.

**P4-3 — detect C: cover, codes, draft YAML.** New module `scripts/detect_cover.py`, loaded by `budget.py`'s detect subcommand. Government name/kind/budget year from cover/title lines; account-code pattern from the most common leading token shapes; write `books/<pdf-name>.yaml` with `status: draft` (the enum in `schemas/book.schema.json` is `draft|reviewed`) and the same keys `ingest.infer_config` writes today (`layout_family`, `reading`, `source`, `_generated`, `_review_notes`, funds/department maps copied from the newest reviewed book via `ingest._newest_layout_config`). Unknown codes append as `status: review` rows — **owner decision D-P4-1**: mapping CSVs have no `status` column today (verified headers: `org_structure.csv`, `units.csv`, `funds.csv`, County `departments.csv`); default is a new `review_queue.csv` under `review/` rather than a schema change to mapping CSVs. Gate: `govconfig.check_file(path, "book")` returns no problems for the draft; `python scripts/validate_config.py` still passes.

**P4-4 — `review` HTML.** Separate module. Writes `review/<pdf-name>/index.html`: summary (found / needs decision), then per page the rendered PDF page beside the parsed rows, each row's fund/department/category, unmatched lines and failed totals highlighted, and the exact file + row to edit. Read-only: all edits go in YAML/CSV. Render with `pypdfium2` (already a dependency, used by `ingest.text_share`). Reuse the arithmetic explanations in `review_failures.py` (the doubled-negative and rounding-bound arguments) for failed totals; that script reads the pre-portability `config/<doc>.json`, so copy the reasoning, not its file reads. Gate: open the HTML from `python -m http.server` in a browser and confirm a known unmatched line points to the right CSV row.

**P4-5a — staffing long form.** Change staffing from `count_<year>_<figure>` columns to rows `fiscal_year, figure, count, salary`. Update the four readers together: `build_dataset.py`, `changes.py`, `check_dataset.py`, each government's `notes/staffing_corrections.csv` (current header: `source_doc,source_page,org_code,object_code,position_title,column,printed_value,corrected_value,subtotal_label,printed_subtotal,line_sum,gap,evidence`). Column names already come from each book's `staffing.columns`, so no year literal is added to code. Gate: `python scripts/parity.py snapshot 744eafd <dir>` then `compare <dir>` — `web/data` byte-equal (the two known Python-hash note-order and float-noise drifts excepted); `check_dataset --all` 0 mismatches.

**P4-5b — `parse`.** Runs the family's reader through the existing `ingest.READERS` table (`reader_key`, `extract_one`), writes canonical `data/income.csv`, `spending.csv`, `staffing.csv`, `balance.csv` (if printed) and `review/<pdf-name>/checks.csv`; refuses a `status: draft` book. Only on reviewed + all checks passed or acknowledged, move the PDF `inbox/` → `sources/` (D4). Gate: `govconfig` book check passes; both `check_dataset --all` and `validate_config.py` pass; no government name, year or fund literal in the new writer (`check_portable.py` shows no new hits).

**P4-6 — replay report + wrapper.** `detect_replay.py`: re-run detect from scratch on every City and County book, compare with the reviewed configs, print the share of columns, page ranges, funds and departments found unaided (no accuracy target promised). Then rewire `ingest.py` to dispatch through `budget.py`'s subcommands as a thin wrapper, keeping every current flag (`pdf...`, `--all`, `--dir`, `--gov`, `-v`, `--county`) working. Gate: the old invocations in `AGENTS.md` still pass; `check_portable.py --strict` shows no new hits from the wrapper.

**P4-7 — owner-check scaffold and docs.** `governments/replay-city/` with a scratch government config and an inbox to copy one City PDF into; `docs/ONBOARDING.md` (visual, step-by-step, screenshots of the review page), `docs/portable/CONFIG.md` regenerated if any schema changed (`python scripts/docs_config.py`), this status table's Phase 4 row, `Wiki/Features/portable-engine.md` and vault `log.md` / `index.md`. Owner check (≈1 hr): copy the PDF, read → detect → review, fix the draft, parse, compare with real City data. Final review of the combined diff on Opus.

**Sequencing:** P4-0 first. Then P4-1, P4-2, P4-4 in parallel (disjoint files), P4-3 after 1+2, P4-5a in its own track, P4-5b after 5a, P4-6 after 5b, P4-7 last. Verify every returned chunk yourself against its gate before the next depends on it; record pass/fail in the route ledger.

**Gate (unchanged):** detect re-run on every Lancaster City and County book from scratch, compared with the reviewed configs: report the share of columns, page ranges, funds and departments found unaided. No accuracy target is promised in advance; the report decides how much review the onboarding guide must ask for.

**Owner check (≈1 hr):** copy one City PDF into a scratch government `governments/replay-city/`, run read → detect → review, read the review page, fix the draft, parse, compare with the real City data.

## Phase 5: Pilot, School District of Lancaster (the owner runs it)

**Complete (2026-12-01).** The district is built, checked and site-ready; it stays out of `site.yaml` until the owner publishes it, and the school tax page (D2) is still open.

**Goal:** onboard a third government by editing only YAML/CSV. The owner does every step from the guide; Hermes fixes engine problems found on the way, and every fix is generic (no School District names in code; `check_portable` enforces it).

**Sources (checked 2026-11-28):**
- The district publishes its budget on the state's uniform form **PDE-2028** ("Final General Fund Budget"). pa.gov hosts every year: `https://www.pa.gov/content/dam/copapwp-pagov/en/education/documents/schools/grants-and-funding/school-finances/finances/gfbdata/<YYYY-YY>/<YYYY-YY>%20gfb%20lancaster%20sd.pdf`. 2022-23 through 2026-27 all return HTTP 200 (PDF).
- The district's own copies (sdlancaster.org "Past Budgets") returned 403 to a script, and its "Budget 2026-2027" link points to the 2025 ACFR, so use the pa.gov copies.
- The 2026-27 form (31 pages, text layer, LEA 113364002, printed 7/7/2026): revenue summary p5 and detail pp6–7 (codes 6000 local, 7000 state, 8000 federal, 9000 other financing; 4-digit detail lines); real estate tax pages pp8–12; expenditure summary p13 and detail pp14–17 (function 1000/1100/… × object 100–800, with a printed "Total <function>" per block); cash, debt and juvenile pages pp18–30; Fund Balance Summary p31. One amount column: the budget year only. Total estimated revenues and other financing sources $301,400,000 (p5).

**What this means for the engine:**
- New family `pde2028` (one extractor for every Pennsylvania school district).
- Figures: each form prints only its own year, so trends use one "Budget" figure per year (like County). Actuals would come later from audited reports.
- General Fund only; no staffing schedule (Staff module stays hidden); the Fund Balance Summary feeds the Reserve module.
- July–June fiscal year (decision D1).
- Tax estimate (D2): the district's millage and its tax pages (pp8–12 of the 2026-27 form) feed `tax_rates.csv`. Its tax year runs July–June while the City's and County's run with the calendar year, and the homestead/farmstead exclusion applies to school district tax: verify both from the district's own documents before building, and say on the page which year each rate is for.
- Departments ≈ functions (1000 Instruction, 2000 Support Services…), categories ≈ objects (100 Salaries, 200 Benefits…). The owner decides that mapping in `mapping/` during review.

**Hermes prepares (before the owner starts):** the `pde2028` family; a template `government.yaml`; the guide's School District page ([`SCHOOL_DISTRICT.md`](SCHOOL_DISTRICT.md)). `kinds/school_district.yaml` is already in the repository.

**Before the pilot, close these Phase 4 gaps (found at the gate, 2026-11-29) — all four closed: 1, 3, 4 by PR #29, 2 by the Phase 5 prep branch:**
1. **`xposition_rows` detection.** `detect_columns.py` handles `lineitem_columns` only, so the County books detect as family-correct but with no columns and no line-item pages (0/91). A second government of that family — or a school form read by position — gets no usable draft until this exists.
2. **`pde2028` family and its signature** (revenue 6000/7000/8000/9000 summary and detail, expenditure function × object with a printed `Total <function>` per block, Fund Balance Summary last, one budget-year column) so detect can recognise the form unaided.
3. **`check_portable.py --strict`** still exits 1 with 108 script hits (14 allowlisted); `web/` is clean. Decide whether the County readers' printed-label literals are allowlisted permanently or the Phase 3 gate ("passes on `web/` and becomes a CI failure") is finished by moving them into book config.
4. **"Fund Balance Projection"** is still spelled out in 8 `app.js` sentences; it should come from the government's vocabulary/fund data.

**Owner runs:** create `governments/sd-lancaster/government.yaml` from the template → download the five PDE-2028 PDFs into its `inbox/` → read → detect → review → fix YAML/CSV → parse → read `checks.csv` (every function total and the revenue total must tie, $5 per cell) → build → preview → decide what the switch and pages say.

**Gate:** zero engine edits that name the district; both existing governments still at parity; owner sign-off.

## Phase 6: Docs and hand-over

- `docs/ONBOARDING.md`: the process diagram, then one section per step with the command, what you see (screenshots from the owner's Phase 5 run), what to check, what to edit, and common failures.
- **Examples everywhere (owner rule, 2026-11-30):** every instruction in the final docs gets a worked example: the command with placeholders, the same command filled in for a real government, and its real output; every file the owner edits gets a table of its columns with an example value and a filled-in example file. All of it run on a scratch copy before it is written down. `docs/portable/SCHOOL_DISTRICT.md` is the model.
- `docs/portable/CONFIG.md`: generated from the schemas (Phase 0.7), regenerated in CI so it cannot go stale.
- Update README, PIPELINE, REBUILD, SITE, REFERENCE, DESIGN; vault notes (`portable-engine`, `budget-pdf-onboarding`, `engine-architecture`, `project-overview`); AGENTS.md lines for the owner to paste.
- Rename `scripts/` → `engine/` only if the owner wants it (many docs link to `scripts/`).

---

## Risks

| Risk | How it is handled |
|---|---|
| A refactor quietly changes a number on the live site | Parity harness at every phase; no phase merges without it |
| Auto-detection is wrong on an unfamiliar book | Detect only drafts; nothing parses until a person sets `status: reviewed`; the review page shows every unmatched line |
| A new publisher's layout fits no family | A new family is a one-time engine change, reused by every government with that layout |
| `app.js` (~4,100 lines) is one scope; the Phase 3 change is large | Split into steps 3.2a–e by area (controls, reserve, about, calendar, tax), each screenshot-checked |
| The owner's main checkout is behind and on a merged branch | All work in this worktree; `pages.yml` changes wait for `chore/pages-timeout` to merge |
| Effort | Rough: Phase 0 1–2 days, 1 3–5, 2 3–5, 3 5–8, 4 5–10, 5 3–5 plus the owner's time, 6 2. Estimates, not commitments. |

## How to pick this up

1. Read this file's **Status** table and the vault note `Wiki/Features/portable-engine.md`.
2. Work in the main checkout, `"/Users/rich/Coding Workspace/Lancaster Dashboard"`: `git fetch origin`; `git status --short`; `git log --oneline -3`. It must read `7626bf2` (or later) with `web/data/manifest.json` and `web/city/` present. If it is behind or diverged, `git reset --hard origin/main` (keep any local-only docs commit as a patch first). The merged worktrees (`- portable-p3`, `- portable-p3c`, `- portable-p4`, `- single-view`, `- sd-build`, `- remove-replay`) hold old work; use them only to inspect it.
3. Phases 0–6 are closed. The only open portability item is the School District tax page (D2); publishing the district is the owner's call. Use the main checkout's venv: `"/Users/rich/Coding Workspace/Lancaster Dashboard/.venv/bin/python"`, and run the scripts with `env -u PYTHONPATH` — this environment exports a `PYTHONPATH` that shadows the venv and breaks `jsonschema`/`rpds`.
4. At the end of a session: update the Status table and "Done so far", add a line to the vault `log.md`, and commit only when the owner has said so.
