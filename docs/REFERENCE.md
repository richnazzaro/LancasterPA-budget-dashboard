# Reference: every setting and wording on the site

**Keep this file current.** Any change to `web/` (or to a hand-kept data file listed below) updates this sheet in the same commit: a new setting gets a row, a changed value gets its new value, a removed one loses its row.

This is the index of everything someone might want to change on https://budget.nazwel.net: names, wording, colors, fonts, numbers that steer what is shown, and the data files behind them. Each row gives the file, where to find it (a line link and the exact text to search for), what it controls and its current value. Line numbers drift as files change; the search text does not, so search for it if a line link lands in the wrong place.

How to edit and check:
- Preview locally with `python -m http.server 8765 --directory web` and open http://localhost:8765 (see [REBUILD.md](REBUILD.md#6-preview-locally)). Opening `index.html` from disk does not work.
- `web/` files take effect on reload (Cmd-Shift-R skips the cache). Files under `data/` take effect only after a rebuild: `python scripts/build_dataset.py` and `python scripts/check_dataset.py` (add `--gov lancaster-county` for the County, or `--all` for both).
- In `app.js`, the labels and sentences that remain sit inside template strings (`` `…` ``). Change the words, keep every `${…}` placeholder and HTML tag. In `content/*.yaml`, keep the `{0}`, `{1}` … slots and the HTML.
- To find any phrase you see on screen: `grep -rn "the phrase" web/ governments/*/content/ kinds/` — the page text now lives in the `content/*.yaml` files (About, the budget calendar, Funds and terms) and in each `government.yaml`, not in `app.js`.

Contents:
1. [Where the settings live](#1-where-the-settings-live-siteyaml-governmentyaml-manifestjson): `site.yaml`, `government.yaml`, `manifest.json`
2. [`web/index.html`](#2-webindexhtml): page title, description, header, navigation
3. [`web/styles.css`](#3-webstylescss): colors (light and dark), fonts, sizes, breakpoints
4. [`web/app.js`](#4-webappjs): labels, constants and wording, by page
5. [Data files the site reads](#5-data-files-the-site-reads-webdata): `web/data/` and `web/data/county/`
6. [Hand-kept data files](#6-hand-kept-data-files-data): `data/` and `governments/<id>/` (`mapping/`, `notes/`, `content/`)
7. [Pipeline settings that change what the site says](#7-pipeline-settings-that-change-what-the-site-says)

---

## 1. Where the settings live: `site.yaml`, `government.yaml`, `manifest.json`

The website reads one generated file, `web/data/manifest.json`. It is built by `scripts/manifest.py` from the hand-kept files below, so **edit those, never the manifest**: rebuild it with `python scripts/manifest.py` (the publish workflow does this on every push to `main`). Right after it, `build_dataset.py` runs `scripts/build_pages.py`, which writes a copy of `web/index.html` at every address (below).

| File | Holds |
|---|---|
| [`site.yaml`](../site.yaml) | Settings for the whole site: its name, contact address, repository, the order of the government switch and which one `/` opens, the tax-estimate settings |
| `governments/<id>/government.yaml` | One government: its names, description, tagline, footer, where its data and PDFs are published, which optional parts it has, its vocabulary and its own wording |
| `kinds/city.yaml`, `kinds/county.yaml`, `kinds/school_district.yaml` | The defaults for a kind of government (vocabulary such as `governing_body`, `self_reference`; the kind's `text` sentences), overridden by the government's file |
| `governments/<id>/content/*.yaml` and `mapping/*.csv` | The page text (About, the budget calendar, Funds and terms), the fund names and roles, the income rules |
| [`web/data/manifest.json`](../web/data/manifest.json) | **Generated. Do not edit.** What `app.js` reads: every government's entry, and the site's settings |
| `web/<route>/…/index.html`, `web/404.html` | **Generated. Do not edit.** One copy of `web/index.html` per address (`/city/`, `/city/changes`, `/city/department/<slug>/bureau/<slug>`, …, the same under `/county/`), written by [`scripts/build_pages.py`](../scripts/build_pages.py) from each government's `route` and its `budget.json` departments and units (one page per page, department and bureau, `budget-calendar` included), so GitHub Pages (no server rewrites) answers every address. `404.html` is what Pages serves for any other path; the site then shows "Page not found". `check_dataset.py` (and `build_pages.py --check`) fails on a missing, stale or leftover page. Edit `web/index.html` and rebuild |

`python scripts/validate_config.py` checks every file above against its schema in `schemas/`; `python scripts/docs_config.py` regenerates [CONFIG.md](CONFIG.md), the field-by-field schema reference.

### `site.yaml`

| Key | Current value | What it controls |
|---|---|---|
| `title` | `Lancaster Budget Dashboard` | The site name: wordmark in the header, every browser tab title, About. |
| `contact_email` | `budget@nazwel.net` | "Questions or corrections" in the footer and the Contact section of About. Remove the key to hide both. |
| `repository` | https://github.com/richnazzaro/LancasterPA-budget-dashboard | Every "the project repository" link. |
| `default_government` | `lancaster-city` | Which government `/` opens on a first visit. A visitor's last choice wins after that (`localStorage` key `entity`). |
| `governments` | `lancaster-city`, `lancaster-county` | The government switch, in this order. Each id is a folder under `governments/`. |
| `tax_estimate` | `rates` `data/tax_rates.json`; `this_year` 2026; `next_year` 2027; `reassessment_year` 2027; `combinations` both / city / county with their labels; `default` per government; `lookup` the County's property search per year of value; `reassessment_source` the County's "Taxpayers Guide to the 2027 Reassessment" | The What would you pay? page (`/city/tax`, `/county/tax`). `rates` is loaded once at start-up; without it the page says the rates could not be loaded. `this_year` and `next_year` are the two years compared (update both when a new budget year arrives). A property rate whose `assessed_year` is at or after `reassessment_year` asks for "The new value on your reassessment notice". `combinations` is what the page can add up, `default` the one a government's page opens on, `lookup` the rows behind Find your assessed values. |

### `governments/<id>/government.yaml`

One file per government. The City's is [`governments/lancaster-city/government.yaml`](../governments/lancaster-city/government.yaml), the County's [`governments/lancaster-county/government.yaml`](../governments/lancaster-county/government.yaml). A new municipality copies one and edits it.

| Key | City value | County value | What it controls |
|---|---|---|---|
| `id`, `kind`, `route` | `lancaster-city`, `city`, `city` | `lancaster-county`, `county`, `county` | The folder name, the kind it follows (`kinds/<kind>.yaml`), and its address: every page of the government is under `/<route>/` (`/city/`, `/county/`; `/` alone opens `site.yaml` `default_government`). Old `#/…` (City) and `#/county/…` links open the same page. |
| `name` | `City of Lancaster, PA` | `County of Lancaster, PA` | The full name on About. |
| `short_name` | `City of Lancaster` | `County of Lancaster` | The running head above every page heading, the first part of every tab title, the Funds and terms cross-link, and the fallback name in "Totals by Year" notes. |
| `title_suffix` | (none) | `: County` | Added to the site name (the County's wordmark and tab titles read "Lancaster Budget Dashboard: County"). |
| `possessive` | `the City of Lancaster's` | `the County of Lancaster's` | Funds and terms intro, About. |
| `description` | "City of Lancaster, PA budget by department, bureau and line item, from the city's published budget books." | "Lancaster County, PA budget by department and line item, with audited actuals by fund, from the County's published budget books and annual financial reports." | The `<meta name="description">` once the page has loaded (search engines read the one in `index.html`). |
| `tagline`, `footer` | the independence disclaimer | its County wording | The line under the site name, and the footer. |
| `display.primary_fund`, `display.fund_names` | `General Fund`; (none) | `General Fund`; `Fund B` → `Liquid Fuels (Fund B)`, `Fund E` → `Drug & Alcohol (Fund E)`, … | The fund every page opens on (or `mapping/funds.csv` role `primary`), and how a fund letter is shown everywhere. A fund not listed shows as printed. |
| `text.adopted` | (none) | `year: 2026`, `text: adopted Dec 24, 2025 (Resolution 79 of 2025)` | Added to the status stamp for that year, and used on Funds and terms and About. Update it when a new County budget year arrives. |
| `text.*` | the site's other wording for this government | idem | Short page text: `years_note`, `figures_note`, `terms_*`, `calendar_missing`, and the rest listed in [CONFIG.md](CONFIG.md). |
| `features` | `auto` / `on` / `off` per optional part | idem | Which optional parts show: `staffing`, `changes`, `reserve_curve`, `elected_units`, `budget_calendar`, `context_facts`, `tax_estimate` … `auto` means "when the data has it". |
| `vocabulary` | `governing_body: City Council`, `self_reference: the city`, `self_possessive: the City's`, … | `Commissioners`, `the County`, `the County's`, … | The words the pages use for this government and its parts. Pages read them (`V('governing_body')`), never a literal. Defaults are in `kinds/<kind>.yaml`. A word `app.js` reads with no fallback (`V('key')` with one argument) must be defined in every kind: `schemas/kind.schema.json` lists them under `vocabulary.required`, and `python scripts/check_vocabulary.py` fails on any government whose manifest lacks one. |
| `vocabulary.reserve_document` | `reserve_document: Fund Balance Projection` | `Fund Balance Projection` (a school district's default is `Fund Balance Summary`) | The name of the document that prints the reserve fund's balance. Read as `V('reserve_document')` in the draw-from-savings labels and note (`drawLineLabel()`, `drawNote()`), the What changed reserve page (empty state, note, table header "… line", Drawn-from-savings tile) and the Reserve Fund's draw sentence. Schema: `schemas/government.schema.json`, `schemas/kind.schema.json`. |
| `data_files` | `changes`, `staffing`; `lazy: positions` | `changes`, `fund_balance_gaap` | Which optional data files to load besides `budget.json`, and which only when their page first opens (`positions.json`). Left out (a School District made from the template): `scripts/manifest.py` lists every file the site can read that the build wrote for the government (`DATA_FILES`: `changes`, `staffing`, `fund_balance_gaap`; lazy `positions`), so a school district loads `changes.json`. |
| `fiscal_year` | `start_month: 1`, `label: "{end}"` | idem | How a year is shown. A year that does not start in January (a School District: `start_month: 7`, `label: "{start}–{end_short}"`) is carried into the manifest as `fiscal_year`, and `yl()` in `app.js` shows the stored year 2027 as "2026–27" everywhere: headings, decks, the Budget year and Compare with lists, chart axes and tooltips, tables, What changed, the Fund Balance page, About, tab titles. A calendar year (City, County) has no manifest `fiscal_year` and shows as stored. |
| `pdf_path`, `data_path` | `pdfs/`, `data/` | `pdfs/county/`, `data/county/` | Where the "open the source page" links point, and where the government's JSON is loaded from. `web/pdfs` is a symlink to `governments/lancaster-city/sources/`, which holds a `county` symlink to the County's sources. |

### `governments/<id>/content/`: the page text

The words on the pages that are not built from the data. Each is YAML with a schema in `schemas/`; `python scripts/validate_config.py` checks them, and [CONFIG.md](CONFIG.md) gives every field.

| File | Holds | Read by |
|---|---|---|
| `content/about.yaml` | The About page, section by section (`text:`), with `{0}`, `{1}` … filled from the data: the book lists, counts, fund and department names, links. A section with no data for that government is left out. | `renderAbout()` in `web/app.js`, through `AT(key, values)`; the sections and their order come from the `layout:` key of the same file |
| `content/calendar.yaml` | The budget calendar page: `documents` (the PDFs, with the page printing each section), `steps` (the timeline), `sections` (the panels, written with `[[8.05(e)]]` citations and `{{timeline}}`, `{{limit_test}}`, `{{projections_note}}`, `{{old_link:…}}` slots) | `calendarPage()`, `calTimeline()`, `cite()` |
| `content/terms.yaml` | Funds and terms: the figure words, the balance words, and what is not shown | `termsPage()` |
| `content/rules/tax_limit.yaml` | The tax limit rule and the worked example | `calLimitTest()`, the tax pages |

---

## 2. `web/index.html`

The page shell. `app.js` replaces the wordmark, tagline, description, footer and nav links once `data/manifest.json` loads, so the values here are what shows before that (and what search engines and link previews read). `scripts/build_pages.py` copies this file to every address with the site's `title` and `description` (from `site.yaml`) stamped into `<title>` and the `meta name="description"` tag, so its own links are root-absolute (`/styles.css`, `/app.js?v=…`) and its wordmark and header links point at `/` until `applyChrome()` sets them.

| What | Search for | Current value | Notes |
|---|---|---|---|
| Browser tab title (before load) | `<title>` ([L6](../web/index.html#L6)) | `Lancaster Budget Dashboard` | Stamped from `site.yaml` `title` by `scripts/build_pages.py`, in this file and every page copy. After load, `pageTitle()` in `app.js` sets "<entity short> · <page> · <site_title>". |
| Page description (search engines, link previews) | `meta name="description"` ([L7](../web/index.html#L7)) | "County and City of Lancaster budget information, straight from their published materials." | Stamped from `site.yaml` `description` by `scripts/build_pages.py`. After load, replaced by the entity's `description`. |
| Light/dark support | `meta name="color-scheme"` ([L10](../web/index.html#L10)) | `light dark` | Kept in step with the theme toggle by the inline script below it and `applyTheme()`. |
| Saved-theme script | `localStorage.getItem('theme')` ([L15](../web/index.html#L15)) | key `theme`, values `light` / `dark` | Applies the visitor's choice before the first paint. |
| Favicon | `rel="icon"` ([L23](../web/index.html#L23)) | inline SVG: `%231d5a3a` (#1d5a3a green), `%23fcfcfa`, `%237fc99b` | Colors are URL-encoded (`%23` = `#`). |
| Web fonts | `fonts.googleapis.com/css2` ([L26](../web/index.html#L26)) | Source Sans 3 (400–800) and Source Serif 4 (400, 600, 700) | Two copies of the link (one in `<noscript>`): change both. The names must match `--font` and `--serif` in `styles.css`. |
| Skip link | `id="skip-link"` ([L31](../web/index.html#L31)) | "Skip to content" | |
| Wordmark | `id="wordmark"` ([L35](../web/index.html#L35)) | "Lancaster Budget Dashboard" | Replaced by `site_title` (+ `title_suffix`). |
| City / County tabs | `id="entity-switch"` ([L36](../web/index.html#L36)) | "City" (`/city/`), "County" (`/county/`); group label "Budget" | Their links are reset per page by `renderSwitch()` in `app.js`. |
| Disclaimer | `id="tagline"` ([L37](../web/index.html#L37)) | "This is an independent project, not associated with the City of Lancaster." | Replaced by the entity's `tagline`. |
| Header navigation | `id="site-nav"` ([L41](../web/index.html#L41)) | Overview · What changed · Your taxes · Home Rule and the Budget · Funds and terms · About the data (each `data-nav`: `home`, `changes`, `tax`, `calendar`, `terms`, `about`) | `applyChrome()` sets the links per entity, hides "Your taxes" (the What would you pay? page) when `tax_rates.json` did not load or the government's `features.tax_estimate` is off (a School District today; its `/school/tax` page says "This site does not estimate the School District's taxes yet." with links to the governments that have the page), and hides "Budget calendar" (the How the City budget is made page) for a government whose `features.budget_calendar` is off — no `content/calendar.yaml` and nothing in `government.yaml` (the County). `onRoute()` keeps "What changed" pointing at the current fund and figure. The Reserve Fund (the County's General Fund Balance) has no header link: it is last in every Fund list, and while it is shown Overview is marked current. |
| Jump search label and placeholder | `id="jump-input"` ([L51](../web/index.html#L51)) | label "Jump to a department, bureau or line item"; placeholder "Jump to a department or line" | Results come from `buildJumpIndex()` in `app.js`. A kind's text `jump_label` / `jump_placeholder` replace them for its governments (`applyChrome()`; School District: "Jump to a function or line item" / "Jump to a function or line"). |
| Theme button | `id="theme-toggle"` ([L56](../web/index.html#L56)) | moon icon and "Dark" while light; sun and "Light" while dark | Label and title set by `applyTheme()`. |
| Loading text | `Loading budget…` ([L62](../web/index.html#L62)) | "Loading budget…" | Shown until the data arrives. |
| View announcement | `id="view-status"` ([L63](../web/index.html#L63)) | empty; `aria-live="polite"`, visually hidden | After a control changes, `announceView()` writes one sentence here ("Showing 2027 Revised compared with 2026 Projected, General Fund, spending."); cleared when you open another page. |
| About heading | `id="about-title"` ([L66](../web/index.html#L66)) | "About the data" | The body is written by `renderAbout()`. |
| Footer | `id="site-footer"` ([L71](../web/index.html#L71)) | three spans: `footer-text`, `generated`, `footer-contact` | Filled from `footer`, the data's build date and `contact_email`. |
| Chart library | `Chart.js/4.4.1` ([L77](../web/index.html#L77)) | Chart.js 4.4.1 from cdnjs, with an `integrity` hash | A new version needs its new hash. |

---

## 3. `web/styles.css`

All colors live in three blocks at the top of the file; the charts read them from there (`loadTokens()` in `app.js`), so no color is set in JavaScript.

- `:root { … }` ([L17](../web/styles.css#L17)): the light theme, plus the fonts;
- `:root[data-theme="dark"] { … }` ([L55](../web/styles.css#L55)): dark, when chosen with the header toggle;
- `@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) { … } }` ([L68](../web/styles.css#L68)): the same dark values, for visitors who have not chosen (the site follows their device).

**Change a dark value in both dark blocks** (they hold identical values). Keep text at 4.5:1 contrast on `--bg` and chart marks, borders that identify a control and the focus ring at 3:1, in both themes (DESIGN.md, "The Contrast Rule"). The comment above `:root` gives the reasoning and the measured ratios.

### Color and font tokens

"Read by `app.js`" names the JavaScript variable that `loadTokens()` copies the token into for the charts.

| Token | Light | Dark | Used for (CSS) | Read by `app.js` |
|---|---|---|---|---|
| `--bg` | `#fcfcfa` | `#101512` | Page background (paper); text on the selected City/County tab and selected segmented tabs | `BG` (chart background; slice borders on the side pies) |
| `--card` | `#fff` | `#171e19` | Inputs, menus and the jump list (sections have no box) | `SURFACE` (point fills, pie borders) |
| `--card-50` | `#fff` | `#171e19` | Not used by any rule | |
| `--header-bg` | `#fcfcfa` | `#101512` | Header and contents rail background | |
| `--border` | `#d3d8d2` | `#2c3731` | Hairline rules between rows and around inputs | `GRID` (chart grid lines) |
| `--border-50` | `#d3d8d2` | `#2c3731` | Not used by any rule | |
| `--border-strong` | `#7d867f` | `#6d7d73` | Stronger rules and the underline of source links in sentences | |
| `--track` | `#e6e9e4` | `#232c26` | Empty part of a bar (`.track`, `.share-bar`) | |
| `--proj-band` | `#f0f2ee` | `#18201b` | (no CSS rule) | `TRACK`: the shaded band behind 2028–2029 projections on Totals by Year |
| `--muted-bg` | `#eceee9` | `#232c26` | Outline-button hover | |
| `--hover` | `rgba(29, 90, 58, .06)` | `rgba(127, 201, 155, .09)` | Row, card, tab and jump-result hover wash | |
| `--fg` | `#1a1d1b` | `#eef1ec` | Main text, ink rules, control outlines | `INK` (chart labels, legend text) |
| `--muted` | `#4a524d` | `#a9b4ac` | Secondary text, notes, labels | `MUTED` (chart default text color, projection label) |
| `--sel` | `#1d5a3a` | `#7fc99b` | Banknote green: selected figure bars, chart series, current nav page | `SEL` (selected series, Actual in County charts, Income on the fund chart) |
| `--sel-ink` | `#1d5a3a` | `#7fc99b` | Green as text: big totals, running head, selected labels | |
| `--btn-bg`, `--btn-fg` | `#1d5a3a`, `#fff` | `#7fc99b`, `#0d1410` | Primary button background and text | |
| `--cmp` | `#5f6862` | `#8b968e` | Comparison figure (ink gray) in bars and legends; the projection line | `CMP` (comparison series and the projection line) |
| `--cmp-ink` | `#4a524d` | `#a9b4ac` | Comparison figure as text | |
| `--rule` | `#1a1d1b` | `#eef1ec` | Double ink rule under list and description headings | |
| `--accent` | `#1d5a3a` | `#7fc99b` | Not used by any rule | |
| `--footer-bg`, `--footer-fg` | `#14201a`, `#e7ece8` | `#0b100d`, `#d3dbd5` | Footer | |
| `--link` | `#1d5a3a` | `#7fc99b` | Links in prose, breadcrumbs, back links | |
| `--mint` | `var(--sel)` | (follows `--sel`) | Selected bar fill (`.fill.sel`) | |
| `--gold` | `var(--cmp)` | (follows `--cmp`) | Comparison bar fill (`.fill.cmp`) | |
| `--cat-1` | `#1a1d1b` (ink) | `#eef1ec` | Category color 1 | `PALETTE[0]`: also Proposed on trend and Reserve Fund charts, County "Budget: planned" |
| `--cat-2` | `#6b7770` (sage) | `#98a59c` | Category color 2 | `PALETTE[1]`: also Revised on the Reserve Fund chart, Spending on the fund chart |
| `--cat-3` | `#8a7a2c` (olive gold) | `#d0bd5e` | Category color 3 | `PALETTE[2]` |
| `--cat-4` | `#938f80` (stone) | `#b8b09a` | Category color 4 | `PALETTE[3]` |
| `--cat-5` | `#5f7f8f` (steel) | `#8fb0c0` | Category color 5 | `PALETTE[4]` |
| `--cat-6` | `#4d6b86` (slate) | `#8aa9c6` | Category color 6 | `PALETTE[5]` |
| `--cat-7` | `#8a5a44` (umber) | `#d19a82` | Category color 7 | `PALETTE[6]` |
| `--cat-8` | `#3b4a42` (deep ink) | `#c2cdc5` | Category color 8; the half-bar on What changed (`.wc-half i`) | `PALETTE[7]` |
| `--cat-other` | `#d0d4cd` | `#4a5750` | Swatch of side-pie rows past `PIE_SLICES` (`.pie-key`, set inline by `pieKey()`) | `OTHER_COLOR`: categories and side-pie rows past `PIE_SLICES` |
| `--red` | `#a12626` | `#ef7b6f` | Ledger red: shortfalls (`.neg`) and the ≠ gap mark only | |
| `--blue` | `#1d5a3a` | `#7fc99b` | Keyboard focus ring (the name is historical; the value is green) | |
| `--cal-deadline` | `#1d5a3a` | `#7fc99b` | How the budget is made: the 3px rule over a step with a charter deadline, the "Deadline" label's fill and the filled step marker (7.9:1 / 9.4:1 on paper) | |
| `--cal-deadline-fg` | `#fff` | `#0d1410` | Text on the "Deadline" label (8.2:1 / 9.5:1) | |
| `--font` | `"Source Sans 3", ui-sans-serif, system-ui, …, sans-serif` | (same) | Body, labels, tables, controls | `Chart.defaults.font.family` in `boot()` |
| `--serif` | `"Source Serif 4", Georgia, "Times New Roman", serif` | (same) | Headlines, big figures, deck sentence, running head, department names | |
| `--rail-w` | `260px` | (same) | Width of the left contents rail on wide screens (1100px and up). It fits the 26px wordmark (“Lancaster Budget Dashboard”, three lines at 260px) and the longest rail entries on one line; measure them before narrowing it further. | |
| `--mv-tone` | `var(--fg)` | (follows `--fg`) | The money in/out bars' colour (`.mv-flow`). Both sides use the ink; the five-step ramp `.rv1`–`.rv5` is `--mv-tone` mixed toward `--mv-rest`. Red stays reserved for the shortfall | |
| `--mv-rest` | `#eff0ec` | `#414a44` | What the ramp mixes toward. Deliberately not `--bg`: the palest step has to stay a mark, not a hole. `.rv5` measures 3.8:1 on light paper and 7.0:1 on dark | |

Other colors outside the token blocks:
- **Printing How the budget is made** (`Printing the budget calendar`, at the end of the file): a `@media print` `:root:has(body.calendar-page)` block repeats the light values of the main tokens, so the page prints as paper and ink even when the screen is dark. Change it with the light tokens.
- **Dropdown chevron** ([L153](../web/styles.css#L153)): drawn in the `select` background image, light `%234a524d` (#4a524d), dark `%23a9b4ac` (#a9b4ac) in both dark rules at the end of the file ([L980](../web/styles.css#L980)).

### Type sizes (main ones)

| Element | Rule | Current |
|---|---|---|
| Body text | `body {` ([L102](../web/styles.css#L102)) | 16px / 1.5, `--font`, tabular figures |
| Site name | `.wordmark {` ([L119](../web/styles.css#L119)) | serif 24px bold |
| Running head above headings ("City of Lancaster") | `.eyebrow {` ([L977](../web/styles.css#L977)) | serif 18px semibold, `--sel-ink` |
| Page heading | `.page-head h1 {` ([L143](../web/styles.css#L143)) | serif 56px (44px under 1024px, 32px on phones) |
| Deck sentence ("Up $5.0M (6.0%) …") | `.deck {` ([L868](../web/styles.css#L868)) | serif 26px semibold |
| Big total | `.big-total {` ([L872](../web/styles.css#L872)) | serif 44px, `--sel-ink`; label `.big-total .big-label` 13px uppercase |
| Department name | `.dept-name {` ([L200](../web/styles.css#L200)) | serif 52px |
| Chart text | `Chart.defaults.font.size` in `app.js` ([L4435](../web/app.js#L4435)) | 13px |

### Breakpoints

| Width | What changes | Search for |
|---|---|---|
| 1280px and up | About sections two to a row | `min-width: 1280px` ([L860](../web/styles.css#L860)) |
| 1099px and down | Header is a top bar; the sections are one row (16px apart, fits from about 750px; narrower it scrolls sideways) | `max-width: 1099px` |
| 1100px and up | Header becomes the contents rail (`--rail-w`, 260px; 26px wordmark, 24px side padding); main column `max-width: 1360px` | `min-width: 1100px` ([L772](../web/styles.css#L772)) |
| 1024px and up / 1023px and down | Bureau cards and What changed tiles two to a row; smaller page headings and big totals below | `min-width: 1024px`, `max-width: 1023px` |
| 767px and down | Phone layout (stacked tables, "On this page" outline, 46px tabs; the pinned controls in two rows of two, the status stamp scrolling away, field notes read by screen readers only) | `max-width: 767px` |
| 1024px and up | "What do these mean?" ends the row of controls; below 1024px it sits on its own line under them | `.controls-define` inside `min-width: 1024px` |
| 420px, 339px and down | Narrowest phones | `max-width: 420px`, `max-width: 339px` |
| Container 880px and up (`.cal-wrap`) | How the budget is made: the timeline runs across, five steps a row; narrower it runs down the left | `@container (min-width: 880px)` |

---

## 4. `web/app.js`

### Labels and constants

| Name | Search for | Current value | What it controls |
|---|---|---|---|
| `LABEL` ([L25](../web/app.js#L25)) | `const LABEL` | `proposed` "Proposed", `revised` "Revised", `projected` "Projected", `actual` "Actual", `budget` "Budget", `projection` "Projection", `adopted` "Adopted", `amended` "Amended" | The figure word everywhere (controls, legends, tables, sentences). |
| `ORDER` ([L27](../web/app.js#L27)) | `const ORDER` | `actual`, `projected`, `budget`, `proposed`, `revised` | The one kind of figure per year that the multi-year charts and tables draw, and a year's default figure (`defaultMeasure()`). |
| `PICK_ORDER` ([L30](../web/app.js#L30)) | `const PICK_ORDER` | `revised`, `proposed`, `actual`, `projected`, `budget`, `amended`, `adopted` | Order of the figures within a year in the Budget year and Compare with lists (`figureKeys()`, `figuresFor()`). Amended / Adopted are selectable but never charted. |
| `STATUS` ([L31](../web/app.js#L31)) | `const STATUS` | `proposed` "Proposed, not adopted"; `revised` "Revised proposal, not adopted"; `projected` "Projected year-end estimate"; `actual` "Actual spending"; `budget` "Budget"; `adopted` "Adopted budget"; `amended` "Amended budget" | The status stamp above the controls ("2027: Revised proposal, not adopted", "2026: Amended budget"); the County adds `text.adopted` from its `government.yaml`. Built by `statusHTML()`. |
| `CAT_ORDER` ([L36](../web/app.js#L36)) | `const CAT_ORDER` | Salaries & Wages, Benefits, Operating, Equipment & Capital, Debt, Transfers & Allocations, Revenue, Uncoded | Order of City categories in charts and tables, and which `--cat-*` color each gets. The names themselves come from the data (`category_for()` in `scripts/budget_common.py`; County: `scripts/build_county.py`). |
| `PAGE_SIZE` ([L48](../web/app.js#L48)) | `const PAGE_SIZE` | `20` | Line-item rows shown at a time (the "Show 20 more" button adds this many). |
| `PIE_SLICES` ([L49](../web/app.js#L49)) | `const PIE_SLICES` | `7` | How many categories, and how many rows of a side pie (departments, bureaus, funds), get their own color; the rest use `--cat-other` and fold into one "All other (n)" slice. |
| `MINUS` ([L85](../web/app.js#L85)) | `const MINUS` | `−` (−) | The one minus sign used in every number. Formats: `money()`, `fmtPct()`, `short()`, `mny()`. |
| `CALC_TAG` ([L186](../web/app.js#L186)) | `const CALC_TAG` | "calculated" (`.calc-tag`) | The label on the site's own sums. |
| `GAP_SIGN` ([L187](../web/app.js#L187)) | `const GAP_SIGN` | `≠` (≠) | The mark on a printed total whose lines miss it beyond rounding (`gapMark()`, `gapNote()`). |
| `CFG.explain_figures` ([L415](../web/app.js#L415)) | manifest `explain_figures` (`scripts/manifest.py` `FIGURE_ORDER`, filtered to the government's `display.measures`) | City: actual, projected, proposed, revised, amended, adopted, projection (only while the data has projection years), calculated; County: budget, actual, calculated | Which figure words the "What do these mean?" panel lists, in this order. The wording itself is `figureWords()` (Funds and terms), not a copy. |
| "What do these mean?" panel ([L413](../web/app.js#L413)) | `function explainHTML` | Toggle "What do these mean?"; headings "Figures" and "Funds"; markers "shown" (the figure in Budget year), "comparing" (the one in Compare with), "selected" (the chosen fund); link "More in Funds and terms →" to `/<route>/terms` | The last of the controls: one explainer for the figures and the funds in the page's Fund list, using `figureWords()`, `FUND_INTRO`, `fundInfo()` / `FUND_INFO` and `balanceWord()`. Opened and closed by `setExplain()` ([L3559](../web/app.js#L3559)); Escape, a click outside the controls or Tab out of them close it, and Escape returns focus to the toggle. The open state lasts while the page's controls change and resets on a new page. |
| Controls ([L447](../web/app.js#L447)) | `function controlsWrap` | always open on wide screens; on phones a compact bar (`controlsSummary()`, `setControls()`) naming only the selected view, above the headline, which expands on tap and closes on scroll; pinned to the top of the main column while the page scrolls | The stamp, the "View" group (Budget year, Compare with, Fund, Spending / Income) and the "What do these mean?" panel (`explainHTML()`). Field helpers: `selField` ([L383](../web/app.js#L383)), `tabField` ([L381](../web/app.js#L381)), `figureOptions()` ([L386](../web/app.js#L386): options grouped by year, the shown figure disabled in Compare with as "(the budget year shown)"). Live sentence: `viewSentence()` / `announceView()` ([L506](../web/app.js#L506)) into `#view-status` in `index.html`. Pinning: `pinControls()` ([L3520](../web/app.js#L3520)) sets `--pin-h` on `<html>` (the height of the bar left on screen once pinned, `0px` on pages without controls) and `--stamp-h` on the bar (phones), and adds `.is-stuck` once the bar is pinned. |
| `SPIKE_X`, `SPIKE_SHARE` ([L718](../web/app.js#L718)) | `const SPIKE_X` | `2`, `0.05` | "Stands out" notes: a line at least 2× both neighbouring years, with a jump of at least 5% of its fund's total. Keep equal to `SPIKE_X, SPIKE_SHARE` in `scripts/check_dataset.py` (section 7). |
| `RES_STATUS` ([L965](../web/app.js#L965)) | `const RES_STATUS` | `actual` "Actual year-end balance"; `projected` "Projected year-end balance"; `proposed` "Proposed, not adopted"; `revised` "Revised proposal, not adopted" | Status stamp on the Reserve Fund page. |
| `resLabel` ([L956](../web/app.js#L956)) | `const resLabel` | "<year> <LABEL>", "Actual (unaudited)" for an unaudited year-end | Year labels on the Reserve Fund chart and table. |
| `WC_TOP` ([L2643](../web/app.js#L2643)) | `const WC_TOP` | `10` | Rows in "Largest changes" on What changed before "All N changed lines". |
| `unitLabel` ([L2524](../web/app.js#L2524)) | `const unitLabel` | "Department-wide costs (not a bureau)" / "Department revenue (not a bureau)" | Name of the City's department-wide group. |
| `plainName` ([L247](../web/app.js#L247)) | `const plainName` | drops a trailing " Exp" / " Expense" | Display names of old printed budget groups. |
| `isDraw` ([L789](../web/app.js#L789)) | `const isDraw` | name starts "Fund Balance Reserve" and object `499000` | Which revenue lines count as money drawn from savings. |
| `taxLimitFlag()`, `tlTest()` | `function taxLimitFlag` | over: "▲ Exceeds the 6% tax revenue limit" / "Needs a Council waiver vote, majority of the whole Council plus one (§ 8.08). In the 2027 Revised budget, General Fund tax revenue is up 8.6% from 2026 Projected. How this is worked out", plus for `transition.budget_years` "Section 13.14 may waive the limit for budgets adopted in the charter's first two years, if passed by a simple majority of Council. This site does not say whether it applies to this budget."; within: "2026 budget: within the 6% tax revenue limit, +5.1% from 2025 Projected. How this is worked out" | The Home Rule 6% flag (`budget.json` `tax_limit`; City, General Fund or All funds only). Under the tiles in the home "What changed in 2027" panel and on What changed (follows the Budget year choice); for an earlier year, under the total on the Income view (that year's budget as tested; nothing before `first_year`). CSS `.tl-flag`, `.tl-over`, `.tl-within`, `.tl-sign`, `.tl-note` (existing tokens only: `--fg`, `--muted`). |
| `nonIncome`, `isIncome`, `ofKind` ([L243](../web/app.js#L243)) | `const isIncome` | from `budget.json` `not_income` (`governments/lancaster-city/mapping/income_rules.csv`) | What counts as income. `draw` and `transfer` lines are never income; `charge` lines are income of one fund but not of All funds. Edit the CSV, not these. |
| `lineTag` ([L833](../web/app.js#L833)) | `const lineTag` | "Charged to another of the City's funds" / "Transfer from another of the City's funds: not counted as income" | The tag under a charge or transfer line in line-item tables. `ownFunds()` gives "the City's" / "the County's". |
| `drawDC`, `drawSplit` ([L814](../web/app.js#L814)) | `const drawDC` | "… drawn from savings (… of it from dedicated data center revenue)" | The reserve-draw phrase used on every page. |
| `drawLabel` ([L2926](../web/app.js#L2926)) | `const drawLabel` | "Drawn from savings (the “Fund Balance Reserve” lines)" / "Drawn from the reserve (the “Fund Balance Reserve” line)" | Row label on What changed. |
| `countyGap` ([L1348](../web/app.js#L1348)) | `const countyGap` | ", spending $9.0M more than it expects to collect, covered from the General Fund's balance" | The County deck sentence's second half. |
| `JT` ([L3684](../web/app.js#L3684)) | `const JT` | City: Department, Bureau, Line item; County: Group, Department, Line item; School District: Function, Program, Line item | Result type labels in the Jump search (`vocabulary.levels`). |
| `yl` ([L100](../web/app.js#L100)) | `const yl` | City, County: the year as stored ("2027"); School District: "2026–27" for 2027 | Every year shown on a page: from the manifest's `fiscal_year` (government.yaml `fiscal_year.label`, tokens `{start}`, `{end}`, `{end_short}`). `seriesLabel()`, `docLabel()`, `bookOf()`, `rangeText()` ("2025–26 to 2026–27" when the label has its own dash) and the chart axes go through it. |
| `bookWord` ([L107](../web/app.js#L107)) | `const bookWord` | City, County: "budget book"; School District: "budget form" | What the source document is called in link titles ("View in budget book"), gap notes, "Amounts open the source page in the budget book." and About's book names ("2026–27 Budget Form"). `vocabulary.budget_document`. |
| `kindDept` ([L2521](../web/app.js#L2521)) | `const kindDept` | a department marked `income: true` (only revenue lines; a School District's revenue groups) is left out of spending lists, one marked `income: false` out of income lists; unmarked (City, County) on both | The department list on a department page; a department page opened on the wrong side moves to the other (`deptPage()`); Jump to… links an income department on Income. |
| `formMember` ([L149](../web/app.js#L149)) | `function formMember` | which lines a state budget form's printed total covers: a function's Total (`covers.function`), a revenue group's subtotal (`covers.category`), a 1000s group (`covers.prefix`, its digits) or a whole side (`fund`, no `covers`); the item's `covers` field is what tells it from a County item (which carries `name` and `group` too), tested in `membersOf()` before `countyMember()` | So `totalOf()` shows a School District's printed totals as printed (total expenditures, each function's Total), not as calculated. |
| Fund rows | `fundInfo()` | see "Funds and terms" below | What pays for each fund, and what it is — `governments/<id>/mapping/funds.csv` `paid_by` / `description` / `long_description` (Funds and terms and the "What do these mean?" panel). Edit the CSV, not the code. |
| Font wait ([L4437](../web/app.js#L4437)) | `setTimeout(r, 1500)` | 1.5 s | How long the first chart waits for the web font. |
| Saved choices | `localStorage` | keys `theme`, `entity` | Theme, last entity. (`controlsOpen` is no longer used and is deleted on load.) |

### Funds and terms (`/city/terms`, `/county/terms`)

One row per fund in `governments/<id>/mapping/funds.csv`: `paid_by` ("paid for by"), `description` ("what it is"), `long_description` (the longer Funds and terms text), `role` (`primary` is the fund every page opens on). A fund in the data with no row shows "See the books". The table follows the data's funds, so a fund is listed only if the data has it.

| Entity | Fund | "Paid for by" | "What it is" starts |
|---|---|---|---|
| City | General Fund | Mostly taxes | "The city's everyday budget: police, fire, streets, parks and administration. …" |
| City | Stormwater Management Fund | Fees, not taxes | "Paid for by the stormwater management fee …" |
| City | Sewer Fund | Fees, not taxes | "Paid for by sewage treatment charges …" |
| City | Water Fund | Fees, not taxes | "Paid for by water rents …" |
| City | Solid Waste & Recycling Fund | Fees, not taxes | "Paid for by trash fees, with some state recycling grant money." |
| City | Liquid Fuels Fund | State money, not city taxes | "The city's share of the state's liquid fuels (motor fuel) money …" |
| City | Long's Park Fund | Rentals and gifts, not taxes | "Paid for by pavilion and amphitheater rentals …" |
| County | General Fund | Mostly taxes | "Pays for most County services. Paid for mostly by property taxes …" |
| County | Fund B | State money, not County taxes | "The County's share of the state's liquid fuels (motor fuel) money …" |
| County | Fund E | Grants, not taxes | "… for drug and alcohol programs." |
| County | Fund EI | Grants, not taxes | "… for early intervention services for young children." |
| County | Fund F | Fees and grants, not taxes | "… for the domestic relations (child support) office." |
| County | Fund G | Grants, not taxes | "… for aging services." |
| County | Fund H | Grants, not taxes | "… for behavioral health services." |
| County | Fund R | Grants, not taxes | "… for developmental services." |
| County | Fund Y | Grants, not taxes | "… for children and youth services." |

The wording itself is `governments/<id>/content/terms.yaml` (schema `schemas/terms.schema.json`): its `figures` are the figure words, its `balance` the main fund's balance definition, `not_shown` the "Not shown" panel. `app.js` turns those into the page and the shared "What do these mean?" panel through `FUND_INTRO` ("A fund is a separate account kept for a purpose. …"), `fundInfo()` (a fund's `FUND_INFO` row, or "See the books"), `balanceWord()` ([L3870](../web/app.js#L3870): the Reserve Fund / General Fund Balance definition, anchor `term-balance`) and `figureWords()` ([L3878](../web/app.js#L3878): the figure words, Actual, Projected, Proposed, Revised, Adopted, Amended, Projection, Income, calculated; County: Budget, Actual, Income, calculated; the Income text is the `income` entry, anchor `term-income`; Adopted and Amended are anchors `term-adopted` and `term-amended`). Edit a definition there and both places change. The rest of the page is `termsPage()` ([L3890](../web/app.js#L3890)): the heading "Funds and terms", the intro, those definitions and `notShown` (City: "Not shown", anchor `term-not-shown`: year-to-date columns and older books' own proposals; County: "Adopted and Amended", anchor `term-adopted`). The panel and the status stamp link to it through `termHref()`.

### How the City budget is made (`/city/budget-calendar`)

City only (the County shows its `text.calendar_missing` sentence and a link, from its `government.yaml`). The page itself is `governments/lancaster-city/content/calendar.yaml`: its `documents` name the PDFs and the page each section is printed on, its `steps` are the timeline, and its `sections` are the panels, written with `[[8.05(e)]]` citations and `{{timeline}}`-style slots that `calendarPage()` fills.

| Name | In `content/calendar.yaml` | Current value | What it controls |
|---|---|---|---|
| Charter pages | `documents.charter.section_pages` | `cover` 1; 8.01–8.04 (intro) 35; 8.04(a)–(f), 8.05(a) 36; 8.05(b)–(f) 37; 8.05(g)–(h), 8.06 38; 8.07, 8.08 39; 8.09, 8.10(a) 40; 8.10(b)–(d), 8.11(a) 41; 8.11(b) 42; 13.02 58; 13.14 61 | Which page each § link opens. A subsection not listed uses its section's page. Checked against the PDF text on 2026-11-27 (every cited section). |
| Earlier rules pages | `documents.old_rules.section_pages` | `government` 42, `budget` 58 | Pages of the 2024 audited financial statements cited in Before 2025 (the Optional Third Class City Charter Law; the November 30 / end of December rule). |
| `cite()`, `cites()` | `const cite = ` | "§ 8.05(e)" as a quiet dotted link; `cites()` wraps several in parentheses, muted 14px | Every charter citation. Title "Read it in the Home Rule Charter". |
| Timeline | `steps` | ten steps: Capital program due (By June 30); Council adopts the capital program (By Sept 30); The Mayor presents the budget (By Council's last scheduled October meeting); Vote on a 6% waiver, if one is proposed (By the first Council meeting in November); Public hearings and questions (7 to 30 days after the notice); Answers published, changes made (At least 7 days before adoption); Council adopts the budget (By Dec 15); The Mayor signs or vetoes (Within 10 days; override by Dec 31); The budget year begins (Jan 1); A revised budget, if any (By Feb 15, only after a municipal election year) | The timeline. Each step: `month` (band label, or `null`), `deadline`, `when`, `cite` (the section after the Deadline label), `title`, `who`, `body`, `missed` / `missed_label` ("If it is missed" / "If it does not pass"). The bodies write citations as `[[8.05(e)]]`. |
| `WHO_TAG` | `const WHO_TAG` | "Mayor", "Council", "Public" (`.cal-who-tag`) | Who acts at a step. |
| `calTimeline()` | `function calTimeline` | `<ol class="cal-line" aria-label="The budget calendar, in time order">` | Builds the list; shows a step's month only when it differs from the step before. |
| Page text | `sections`, `title`, `intro`, `footer` | heading "How the City budget is made"; sections The budget calendar, The Mayor's budget, The 6% limit on tax revenue, Council's deadlines, When you can take part, During the budget year, Before 2025; the key under the timeline; the example ($30.0M, $1.8M, $31.8M, $33.0M, $1.2M, "An illustration only; these are not the City's figures."); the § 13.14 quotation | All wording on the page. |
| `calLimitTest()` | `function calLimitTest` | heading "The City's budgets against the limit"; columns Budget · Tax revenue (calculated) · Year before (calculated) · Change · Against the 6% limit ("▲ Exceeds: needs a waiver" / "Within"); the note on the year before; "Which lines count" (from `tax_limit.lines`) | The test table in the 6% section (`id="cal-limit-test"`, linked from every flag as `/city/budget-calendar?s=cal-limit-test`). Amounts open the book page that prints the lines; on phones each budget stacks into labelled rows. |
| About link | `How the City budget is made</a>, the budget calendar` | "Who prepares and approves the budget, and by when: How the City budget is made, the budget calendar in the City's Home Rule Charter." | City About, under Sources. |

CSS: the `.cal-*` rules under `/* How the City budget is made` in `styles.css` (band, month label, Deadline label, who-tags, step text, key, example, quotation, print).

### What would you pay? (`/city/tax`, `/county/tax`)

City and County alike; in the header as "Your taxes" (`data-nav="tax"`). This year against next year: the reader's taxes this year (`tax_estimate.this_year`) and next year (`next_year`) under the newest City budget's latest figure (2027 Revised; the Proposal is not shown). Also reached from "Estimate what you would pay →" (`taxLinkHTML()`, class `.tax-link`) under the property tax and earned income tax tiles on the Income view's What changed (`taxTiles()`; the County's real estate tax tile too) and under those notes in "What the revision changed" (`policyHTML()`, `.tax-link-p`). Rates come from `web/data/tax_rates.json` (`TAXR`); search `What would you pay?` in `web/app.js`.

| Name | Search for | Current value | What it controls |
|---|---|---|---|
| `TAX_NAME` | `const TAX_NAME` | `real_estate` "Property tax", `earned_income` "Earned income tax" | Row names in the table. |
| `TAX_WHO` | `const TAX_WHO` | "Both (property in the City)" (City and County), "City only", "County only (outside the City)" | The "Taxes to include" choices. Opens on Both from a City page, County only from a County page. |
| `TX` | `const TX = ` | `{ who, av: {year: value}, inc }` | What the reader typed, kept while the page is open; never put in the address or stored. |
| `taxRow()`, `taxNextRate()` | `const taxRow`, `function taxNextRate` | a tax's row for a year; next year's rate under one figure (its step, else the year's own rate, else none) | Where each cell's rate comes from. No next-year row (the County today): "{next} rate not set yet". |
| `taxNextCols()` | `function taxNextCols` | "2027 Revised" (the latest step of the City rows); County only: "2027" | The next-year column. Only the latest figure is shown; earlier steps (the Proposal) stay in `tax_rates.json` but not on the page. |
| `taxValueYears()` | `function taxValueYears` | "Assessed value, 2026" ("The value on your 2026 tax bill.") and "Assessed value, 2027" ("The new value on your reassessment notice.") | One field per year of value a shown property rate uses. |
| `taxPage()` | `function taxPage` | heading "What would you pay?"; lede "Your City and County taxes this year, and what they would be next year under the City's 2027 Revised budget. An estimate, not a tax bill. School district taxes are not included."; sections Your details (fields, Earned income "Wages and business profits, as on your PA tax return. City residents only. Used for both years. This is the City's earned income tax only; your school district's is not included.", the privacy line), How your taxes change, This year and next year, How this is worked out | All wording on the page. |
| `taxFindHTML()`, `taxFindGo()`, `taxStreet()` | `function taxFindHTML`, `function taxFindGo`, `const taxStreet` | section "Find your assessed values", first on the page (above Your details): "Don't have your assessment notice? …"; House number, Street name ("With its direction, like S Duke or E James."), or Parcel number ("From your tax bill or notice, like 332-32083-0-0000."); one "Look up your {year} value ↗" button per `tax_estimate.lookup` site (shown only for a year the chosen taxes use); "Type a street name, or a parcel number, first."; "Opened the County's {name} in a new tab."; where to read the value (Assessments, the Total in the Non-Exempt row, or Pref. Total if above zero); the lede says only the address or parcel number goes to the County | A hand-off, not a proxy: `taxStreet()` turns a spelled-out direction into its letter (South Duke → S DUKE) and drops a spelled-out street type at the end (Street, Avenue, Road, …), which the County's search does not match; the visitor's browser posts the search (`property_key`, or `house_number_min`/`house_number_max`/`street_name`) to the County's site in a new tab (`rel="noopener noreferrer"`). This site fetches nothing: the County's sites send no CORS headers and ask robots not to fetch parcel pages. |
| `taxModel()` | `function taxModel` | each shown tax this year and next year (`lines`), per-government totals (`G`) and the change (`all`: only the governments with next year's rates) | The numbers both sections use. Property tax = value ÷ 1,000 × mills; earned income tax = income × rate; whole dollars (`money()`). |
| `taxSummaryHTML()` | `function taxSummaryHTML` | section "How your taxes change": the years ("2026 → 2027 Revised"), one line per tax ("City property tax  $1,896 → $1,884  ▼ −$12 (−0.6%)"; a tax with no rate yet: "$480 → 2027 rate not set yet  Not in the total"), then "Total increase" / "Total decrease" / "Total change" ("(City taxes)" when the County is left out) with the change large in green; "The County has not set its 2027 rate yet, so it is not in the total." | The change summary, above the table. |
| `taxTableHTML()` | `function taxTableHTML` | section "This year and next year": Tax (with "On $150,000 → $330,000 value" / "On $60,000 income") · 2026 · 2027 Revised · Change, grouped by government, each amount with its rate under it; City total, County total, Total; notes: why the City's rate is lower next year (reassessment, the revenue-neutral rate, `reassessment_source`), a calculated rate if a shown figure has one, the rates not printed in the budget book | The table. |
| `rateHTML()` | `function rateHTML` | linked rate; "(calculated)"; "(not in the budget book)" | How a rate is shown under an amount. |

CSS: the `.tx-*` and `.tax-link` rules under `/* What would you pay?` in `styles.css`: `.tx-find*` for Find your assessed values, `.tx-sum*` for How your taxes change (on phones the amounts drop under the name), `.tx-table` for the compact table (on phones each tax stacks into labelled rows).

### The Overview: income and spending (`/city/` or `/`, `/county/`)

The Overview is one page: the fund's verdict, what it costs you, then both sides of the account. The build and the reasoning are in [`docs/SINGLE_VIEW.md`](history/SINGLE_VIEW.md).

| Function | Where | What it writes |
|---|---|---|
| `mergedHome()` | `function mergedHome` | Whether this render is the merged page: on for the Overview unless the address carries `?merged=0`, which serves the previous Overview unchanged. |
| `mergedHeaderHTML()` | `function mergedHeaderHTML` | Running head, the fund name as the `h1` ("All funds" when no fund is chosen), the `2027: REVISED PROPOSAL, NOT ADOPTED` status line (linked to its definition), the INCOME / SPENDING spread with its change (income first, the order the bars and the ledgers use), the deck sentence, and the view bar. The deck is `headlineSentence()` itself, so it is written once for this page and for the What changed block (which hides its copy with `body.mv-home .wc-lede-sm`); it names the gap's source and, when `changes.json` `policy` has a `rate_to` row for the year and figure, the rate rise as the paragraph's closing sentence ("The budget also raises the earned income tax from 1.10% to 1.30%"). |
| `mergedCostsHTML()` | `function mergedCostsHTML` | The "What it costs you" section: one row per `taxTiles()` entry — the label, the cost in the block's largest type (27px serif), the note under it — and one "Estimate what you would pay →" link for the set. The big figure is `figure()`: a percentage rate is stated as dollars per $1,000 of earned income (one point = $10), a millage as dollars per $1,000 of assessed value (one mill = $1), so both columns answer "what does this cost me" in one unit. A `<section class="panel mv-panel">`, so it reaches the contents rail. |
| `mergedSectionHTML()` | `function mergedSectionHTML` | "Income and spending": the note, the tick scale, both bars (the largest segment names itself inside the bar), the dashed income rule, the deficit bracket and its caption, and the two ledgers — which are the bars' text equivalent, so no second list is printed. The axis runs to a multiple of the tick step — 20M, 40M, 100M or 200M, chosen so the axis carries 6–7 labels — so its last tick is its end; below 900px every other label is dropped (the last one is kept) and below 440px only the axis's extent is labelled. |
| `mvBar()` | `function mvBar` | One bar: segments as `<button class="mv-seg">` carrying `data-tip`, `data-mvhref`/`data-mvsrc`/`data-mvmore`, `tabindex="-1"` and `aria-hidden` (the ledger is the keyboard path, as with a pie slice). The bar keeps one `role="img"` label listing every segment; the Out bar's label ends with the gap sentence, because the bracket is decorative. |
| `mvRamp()`, `.rv1`–`.rv5` | `function mvRamp`, `.rv1` | The segment's ramp step by index, largest share strongest. |
| `mvFold()` | `function mvFold(all, noun)` | The first four groups by size, the rest summed into `Other ${noun}` — `Other sources` on the income side, `Other departments` (or `groups`, County) on the spending side — with the sources kept on the entry (`other`), then re-sorted by size so a large bucket takes its own place in the ramp rather than the palest step. The count lives in the disclosure ("Show the 9 other sources"), not in the name. |
| `mvLedgerHead()`, `mvLedger()` | `function mvLedgerHead`, `function mvLedger` | One side's list and its head: the head is an `h3` (name and count) with the Amount / Change sort beside it in its own `role="group"` named "Sort … by", so the heading does not announce the buttons; the rows carry `data-v`/`data-d` (the swatches keep the bar's colours) and each row's name link covers the whole row (`a::after` at `inset: 0`) while the amount keeps its own source link above it (`z-index: 1`); each row is swatch, name (a link), share, amount (with its source), change; the `Other n` disclosure with every folded source; the "All income" / "All spending" total row. |
| `mountMergedFlow()` | `function mountMergedFlow` | The bar's behaviour: hover or focus reads out name · amount · share in a chip under the pointer; a click opens the department, the source's history or the `Other n` disclosure; on a coarse pointer the first tap only reads (the chip says "tap again to open") and a second tap opens. |

CSS: the `.mv-*` rules under `/* The Overview: one page, money in and money out`. `--mv-tone`/`--mv-rest` are listed under Color and font tokens. On phones the page head comes before the contents and the view bar, and a ledger row keeps its change and percent on one line.

### Wording by page

Each row names the function that writes the text; search for it in `web/app.js`.

**On every page**

| What you see | Where |
|---|---|
| Running head above the heading ("City of Lancaster") | `addEyebrow()` ([L3509](../web/app.js#L3509)); the name is `short_name` in `governments/<id>/government.yaml` |
| Browser tab titles ("City of Lancaster · Overview · Lancaster Budget Dashboard") | `pageTitle` ([L83](../web/app.js#L83)) |
| Wordmark, tagline, footer, contact line ("Questions or corrections: …"), nav links | `applyChrome()` ([L4365](../web/app.js#L4365)) |
| City / County tab links (each opens the same kind of page in the other entity) | `renderSwitch()` ([L4397](../web/app.js#L4397)) |
| Addresses: reading the path (`/<route>/<page>`, the query `?y=&m=&c=&f=&k=`), building every internal link, moving to a page in place (`history.pushState`; Back and Forward via `popstate`), following the site's own links without reloading, and moving an old `#/…` address to its path at start-up | `parseHash()` ([L293](../web/app.js#L293)), `ehFor` ([L60](../web/app.js#L60)) and `eh` ([L61](../web/app.js#L61)) (the one link builder: `/<route>/<path>`), `navigate()` ([L341](../web/app.js#L341)), `isAppPath` ([L349](../web/app.js#L349)), `oldHashPath()` ([L352](../web/app.js#L352)), the click and `popstate` listeners in `wire()` ([L3575](../web/app.js#L3575)), `boot()` ([L4406](../web/app.js#L4406)); data and PDF paths from the site's root: `rootPath` ([L63](../web/app.js#L63)); the page files at each address: `scripts/build_pages.py` |
| Status stamp ("2027: Revised proposal, not adopted"), above the controls | `statusHTML()` ([L362](../web/app.js#L362)), `STATUS` |
| Controls (wide screens: stamp, then Budget year, Compare with, Fund, Spending / Income, then "What do these mean?"; phones: a compact 45px summary that expands on tap and closes on scroll; pinned while scrolling) | `controlsWrap()` ([L447](../web/app.js#L447)), `filtersHTML()` ([L463](../web/app.js#L463)), `reserveFiltersHTML()` ([L396](../web/app.js#L396)), `cbFiltersHTML()` ([L1089](../web/app.js#L1089)), `changesFiltersHTML()` ([L3218](../web/app.js#L3218)), `onFilter()` ([L524](../web/app.js#L524)), `pinControls()` ([L3520](../web/app.js#L3520)); look: `.controls` (sticky, `.is-stuck`), `.controls-compact`, `.controls-body`, `.controls-stamp`, `.controls-fields`, `.controls-define` in `styles.css` ([L418](../web/styles.css#L418)), and `html { scroll-padding-top: var(--pin-h) }` |
| "What do these mean?" panel (Figures and Funds, the "shown" / "comparing" / "selected" markers) | `explainHTML()` ([L413](../web/app.js#L413)), `CFG.explain_figures`, `setExplain()`; wording from `figureWords()`, `FUND_INTRO`, `FUND_INFO`, `balanceWord()`; look: `.explain-toggle`, `.explain`, `.explain-h`, `.explain-grid` (columns `repeat(auto-fit, minmax(16rem, 1fr))`), `.explain-item`, `.explain-tag` in `styles.css` ([L441](../web/styles.css#L441)) |
| Field labels: Budget year, Compare with, Fund, Show (Spending / Income), "No comparison", "(the budget year shown)", "Only the funds this department uses are listed.", "What changed covers 2026 only." (County) | `filtersHTML()`, `changesFiltersHTML()`, `figureOptions()` |
| Live sentence after a change ("Showing 2027 Revised compared with 2026 Projected, General Fund, spending.") | `viewSentence()` ([L495](../web/app.js#L495)); the region is `<p id="view-status" aria-live="polite">` in `index.html` |
| Fund list order (All funds, General Fund, other funds, Reserve Fund last) and "Only the funds this department uses are listed." | `fundChoices()` ([L372](../web/app.js#L372); `fundOptions()` turns it into the list's options, and the "What do these mean?" panel defines the same funds), `filtersHTML()` |
| "Known issues for this view" | `knownLink` ([L368](../web/app.js#L368)) |
| Printed vs calculated totals, the ≠ note ("The lines this total covers add up to …") | `totalOf()` ([L180](../web/app.js#L180)), `fig()` ([L191](../web/app.js#L191)), `gapNote()` ([L201](../web/app.js#L201)), `missingNote()` ([L209](../web/app.js#L209)) |
| Contents rail ("On this page") | `renderRail()` ([L3402](../web/app.js#L3402)) |
| Jump search results and "No matches." | `buildJumpIndex()` ([L3685](../web/app.js#L3685)), `initJump()` ([L3702](../web/app.js#L3702)) |
| Theme button label | `applyTheme()` ([L4307](../web/app.js#L4307)) |
| "Could not load the budget data" | `loadEntity()` ([L4332](../web/app.js#L4332)), `boot()` ([L4406](../web/app.js#L4406)) |
| A kind's own sentences, where the City's wording would be wrong (`kinds/<kind>.yaml` `text`; a government's `content/*.md` block of the same name wins): `departments_title`, `departments_note`, `units_title`, `units_note`, `figures_note`, `years_note`, `department_figure_word`, and with the City's wording as the fallback in `app.js`: `department_label` ("Department"), `all_departments` ("All departments", the link on a page that is not found), `jump_label`, `jump_placeholder`, `income_sources_note` (the Income Sources note's middle sentence), and the School District's Fund Balance page words, read only for a form's reserve (no fallback in `app.js`): `form_balance_stamp`, `form_balance_hint` (`{fund}` and `{document}` are filled in), `form_revenues_line`, `form_expenditures_line`, `form_earlier`, `form_later`, plus `form_surplus_label` and `form_basis`, which `scripts/build_school.py` writes into `budget.json`. School District values: "Spending by Function"; "Spending as the budget form groups it, by function. Select a function to see its line items, or the arrow beside it to see it year by year."; "Spending by Program"; "Programs as the budget form prints them. Select one to see its line items."; "Every figure on the District pages is one of these."; "Each year shows the District's budget for that school year."; "Spending"; "Function"; "All functions"; "Jump to a function or line item"; "Jump to a function or line"; "Sources are the revenue groups the budget form prints."; "Budget estimates of the balance"; "The {fund}'s balance as each year's {document} estimates it, at the start and at the end of that school year. Each year's form makes its own estimates; where two forms give a balance for the same date, both are shown side by side."; "Revenues and other financing sources"; "Expenditures and other financing uses"; "The earlier form"; "The later form"; "Revenues minus expenditures"; "budget form (estimated)" | `SENT()` |
| What changed by department: "Select a department to see its bureaus and lines." (County "a group … departments"; School District "Select a function to see its lines.": no programs) | `aWord()`, `changesPage()` |

**Home (Overview)**

| What you see | Where |
|---|---|
| Page layout and order of sections; the deck sentence ("Up $5.0M (6.0%) from 2026 Projected, with $4.7M drawn from savings …"); "Income vs. Spending by Fund" | `homeView()` ([L1698](../web/app.js#L1698)) (the `deck` block), `heroDelta()` ([L1323](../web/app.js#L1323)), `drawNote()` ([L822](../web/app.js#L822)) |
| "What changed in 2027" summary beside Totals by Year | `homeChangesHTML()` ([L3293](../web/app.js#L3293)) |
| Departments ledger. Each row opens its department; a chevron button before the name (`.hist-toggle`, in `th.has-hist`) unfolds the department's (County: group's) history under the row, the same totals as its page's "Over time" tab, printed totals linked to their page and calculated ones tagged. Panel note: "Select a department to see its detailed breakdown, or the arrow beside it to see it year by year." | `ledgerHTML()` ([L1305](../web/app.js#L1305)), `mountDeptHistory()` ([L2435](../web/app.js#L2435)); styles `.hist-toggle` ([L994](../web/styles.css#L994)) |
| Side pies beside the Departments ledger, the Spending (Income) by Bureau cards, the Income vs. Spending by Fund table and the Income Sources table and the Staff ledgers: caption "Share of 2027 Revised spending by department" (… by group / bureau / department on County pages / fund; "income" on the Income view; Income Sources: "Share of 2027 Revised income by source"; Staff: "Share of 2027 Revised positions by department" on home, "… positions by bureau" and "… salaries and wages by bureau" on department pages), each row's color swatch, slice click opens the row's page (Income Sources and Staff: the slice opens or closes that row's history through `piePick[canvasId]`, a map from pie canvas id to function, set by `mountIncomeSources()` for `pie-src` and by `mountStaff()` for the Staff pies; an item's `pick` is its toggle id, and the grey "All other" slice has none, so it does nothing; `drawSidePie(id, items, fmt)` takes the number format of its tooltips: `money`, or `fmtN` for positions) | `sidePieHTML()` ([L1264](../web/app.js#L1264)), `drawSidePie()` ([L1270](../web/app.js#L1270)), `pieKey()` ([L1261](../web/app.js#L1261)); called from `homeView()`, `revExpAfter()` ([L1824](../web/app.js#L1824)), `incomeSourcesHTML()` (adds `['pie-src', items]` to `homePies`), `staffLedger()` (adds `[id, items, fmt]` to `staffPies`, drawn by `mountStaff()`) and `deptPage()`. Layout: `.with-pie`, `.side-pie`, `.pie-key`, `.keyed` (swatch + name; on phones the fund table puts the swatch above the name so the table gets no wider) in `styles.css`; inside `.with-pie` the Income Sources `.share-bar` is hidden, and from 768px its non-first columns use 12px side padding so the five columns fit beside the pie |
| Totals by Year chart, legend, "Show values" table | `trendHTML()` ([L633](../web/app.js#L633)), `trendLegend()` ([L621](../web/app.js#L621)), `drawTrend()` ([L656](../web/app.js#L656)); the chart itself is `trendChart()` ([L664](../web/app.js#L664)), also used by a line item's history and, with `count = true` (position ticks and tooltips, a zero baseline under 10, `LABEL.budgeted` for staffing years), by the Staff charts |
| The projection note ("2028 and 2029 are projections, not budgets: …") and "The city's assumptions" | `projectionNote()` ([L587](../web/app.js#L587)); the assumption lines come from the data |
| "Stands out" notes ("2025 stands out: Building Permits …") | `spikeSentence()` ([L756](../web/app.js#L756)), `spikeNotes` ([L764](../web/app.js#L764)), `lineSpikes()` ([L725](../web/app.js#L725)); the same note, with any `governments/lancaster-city/notes/line_notes.csv` text for the line, also opens under a line's name in the line-item table (`lineHistoryNotes()`) |
| How the reserve draw is split ("$4.7M drawn from savings ($1.9M of it from dedicated data center revenue)") | `drawParts()` ([L804](../web/app.js#L804)), `drawLineLabel()` ([L816](../web/app.js#L816)), `reserveTie()` ([L940](../web/app.js#L940)) |
| Tax tiles on the Income view of "What changed" (home panel and page), shaped like the Income change tile: heading, the rate change with its arrow ("+0.20 pts", "+0.290 mills", "No change"), the rate before → after | `taxTiles()` ([L848](../web/app.js#L848)), called from `tilesHTML()` |
| Income highlights under the total where there is no "What changed" panel, and on department and bureau pages ("Earned income tax: The revised proposal raises …", "Real estate tax: the rate rises from 2.911 to 3.201 mills, a 10% tax increase.", "Largest changes from 2026 Projected: …"; how many lines: `INCOME_TOP`, 3), the Income vs. Spending footnote, and the About section "What counts as income" | `incomeHighlights()` ([L905](../web/app.js#L905)), `countyTax()` ([L840](../web/app.js#L840)), `revExpAfter()`, `aboutPage()` (search `about-income`) |

**Department and bureau pages**

| What you see | Where |
|---|---|
| Layout, headings (Compare, Line Items), in-page links | `entityView()` ([L2271](../web/app.js#L2271)), `crumbsHTML` ([L1910](../web/app.js#L1910)), `jumpNav` ([L1915](../web/app.js#L1915)) |
| Department page: bureau cards, "What does this department do?"; the department list's label ("Department"; a kind's text `department_label`: "Function"), also the "… not found" heading | `deptPage()` ([L2555](../web/app.js#L2555)), `cardList()` ([L1290](../web/app.js#L1290)), `aboutHTML()` ([L2539](../web/app.js#L2539)) |
| Bureau page: "What does this bureau do?", department-wide group | `bureauPage()` ([L2605](../web/app.js#L2605)) |
| Short "What changed" section and its summary ("Budgeted positions:", "Largest increases:", …) | `deptChangesHTML()` ([L3370](../web/app.js#L3370)), `deptSummaryHTML()` ([L3308](../web/app.js#L3308)) |
| Category table | `categorySection()` ([L1878](../web/app.js#L1878)) |
| Line items: count ("97 line items (1 only in 2026 Projected)"), headers, the search box ("Search line items, account numbers…"), "Show 20 more" | `lineCountText()` ([L2355](../web/app.js#L2355)), `lineTable()` ([L2360](../web/app.js#L2360)) |
| A line item's history: the line's name is a toggle (`.li-toggle`, an ink chevron like the bureau "What does it do" summary: pointing right closed, down open; a muted hint above the table, `.li-hint`: "Select a line's name to see it year by year.") that unfolds a full-width row (`tr.li-hist`) under it: a small line chart (legend, "The vertical axis starts at …, not zero."), the "stands out" note and any line note, and a "Show values" table (Year, Figure, Amount; every Amount links to its PDF page). Figures are the line's rows (same account code and fund) per year by the site's own rule: Actual, Projected, Proposed and Revised, then Projection (County: Budget); a year with no row shows —. One row open at a time; re-sorting, searching or "Show more" closes it | `lineHistoryPoints()` ([L2399](../web/app.js#L2399)), `lineHistoryNotes()` ([L2411](../web/app.js#L2411)), `lineHistoryHTML()` ([L2430](../web/app.js#L2430)) and the shared `histBodyHTML()` ([L2422](../web/app.js#L2422)), `toggleLineHistory()` ([L2463](../web/app.js#L2463)), `closeLineHistory()` ([L2457](../web/app.js#L2457)), `mountLines()` ([L2492](../web/app.js#L2492)); styles `.li-toggle`, `.li-hist` ([L1004](../web/styles.css#L1004)) |
| "Export this view (CSV)": columns and file name | `exportCSV()` ([L2476](../web/app.js#L2476)) |
| Staff section (positions chart, Budgeted positions, Salaries and wages) | `staffHTML()` ([L2026](../web/app.js#L2026)); the chart and its values are `staffHistoryHTML()` ([L1978](../web/app.js#L1978)) (a bureau's Salaries and wages: `salHistoryHTML()` ([L1990](../web/app.js#L1990)), money chart, row id `s<unit>`, hint "Select a bureau to open its page, or the arrow beside it to see its salaries and wages year by year."), drawn by `mountStaff()` ([L2000](../web/app.js#L2000)) with `trendChart(…, count = true)`. Chart points: `staffPoints()`, kept in `staffPts` by row id (`scope`, `u<unit>`, `d<dept>`, `s<unit>`); `staffCols()` ([L1941](../web/app.js#L1941)) lists the schedules. The two tables are Income Sources-format ledgers built by `staffLedger()` ([L1957](../web/app.js#L1957)): Bureau | comparison (`seriesLabel(S.c)`, `hide-sm`) | selected figure | Change (`deltaHTML(…, fmtN)` for positions, `mny` for salaries) | Share (`hide-sm`; left out on a bureau page, where there is one row, no toggle and no pie), an **All** row (sums of the rows; positions: `sumCol()` of the schedule's counts), and a side pie (`pie-st-pos`, `pie-st-sal`; caption "Share of <selected figure> positions by bureau" / "… salaries and wages by bureau"; none when the selected figure has no schedule). Positions take the schedule a series key stands for, `posSched()` ([L1946](../web/app.js#L1946)): the newest year's Revised or Proposed is that schedule, any other key `<y>|<m>` is year `y`'s `budgeted` schedule, and a year with none (2020, 2021, 2028, 2029) shows "—" (`noSched()`, title "No staffing schedule for <label>") with a blank change; salaries use the series keys directly (`salOf()`), gathered for every year (history) plus the selected and comparison keys. Rows with nothing in either shown figure are left out and rows sort by the selected figure desc. A bureau's name in either ledger is a link to its page (`tr[data-go]`, `unitHash()`), and the arrow before it (`.hist-toggle.staff-toggle`, `data-st`, `aria-controls` the history row) folds its history in a row (`tr.li-hist`, id `st-row-<row id>`) directly under it, built by `openInlineRow()` ([L1934](../web/app.js#L1934)) and closed by `closeInlineRows()` ([L1929](../web/app.js#L1929)), like a line item's money history; a pie slice opens or closes the same row (`piePick[id]`, set in `mountStaff()`). Hints (`.li-hint`): "Select a bureau to open its page, or the arrow beside it to see its positions year by year." / "… its salaries and wages year by year." One open history at a time in the section, across both ledgers (`staffChart`, freed by `closeStaffChart()` ([L1928](../web/app.js#L1928)) and `destroyCharts()`). The panel note says an Actual or Projected year's positions are that year's budgeted positions (the books print no actual headcount). |
| Home page Staff panel (positions by department, "Not placed in a department" row, city-wide chart) | `homeStaffHTML()` ([L2117](../web/app.js#L2117)); the same `staffLedger()` (Department | comparison | selected | Change | Share, **All** row = every schedule line including the "Not placed in a department" row, side pie `pie-st-home`, caption "Share of <selected figure> positions by department"; the "Not placed" row has no toggle and is the last pie slice's row); a department's name is a link to its page (`tr[data-go]`, `deptHash()`) and the arrow before it (`data-st="d<dept>"`) folds its history in an inline row under it (`openInlineRow()`, `tr.li-hist`); hint: "Select a department to open its page, or the arrow beside it to see its positions year by year." |
| Income Sources panel (home page, Income view only, City and County, not the Reserve Fund) | `incomeSourcesHTML()` ([L2179](../web/app.js#L2179)); a line's source is `sourceOf()` ([L2172](../web/app.js#L2172)): the `budget.json` `income_sources` name for its account, else "Charges to other funds" (a `charge` in `not_income`), else the group the book prints it under; in every column a line takes the source it has in the newest book that prints the account (same account and fund; `newestSrc`), so a group the books renamed ("Public Safety Revenues" → "Public Safety - Police Fees") stays one row and the projections book's single group, "Revenue", does not split a trend; `sourceKey()` ([L2178](../web/app.js#L2178)) still merges spelling variants of one name (case, "&"/"and", hyphens, a trailing "s"). Columns follow the Budget year and Compare with controls, as the Departments ledger (`ledgerHTML()`) does: Source | comparison (`seriesLabel(S.c)`, `hide-sm`, omitted with no comparison) | selected figure | Change (`deltaHTML(…, mny)`, signed with %) | Share (`hide-sm`, the percentage only: the `.share-bar` of `categorySection()` is hidden inside `.with-pie`); amounts are `src()` links, the figure history for every year is still gathered per source (`bySrc`) for the chart; sources with nothing in either shown figure are omitted; rows sort by the selected figure desc; the **All** row is `fig()` of `totalOf()` of the same `scoped()` lines the page total uses (with `gapNotes`), for both figures. Heading: "Income Sources". Side pie (`.with-pie` around the table, `sidePieHTML('pie-src', …)`): caption "Share of <selected figure> income by source" (same on the County), slice i = row i (each row's th starts with `pieKey(i)` in a `.keyed` span before the toggle), share of the selected figure, rows past the seventh in the grey "All other (n)" slice, zero or negative sources add nothing; a slice toggles that source's history row (`piePick['pie-src']`, set by `mountIncomeSources()`; scrolls it into view). On phones `.table th .li-toggle` is set `position: relative` (the global `.table th button { all: unset }` otherwise leaves the toggle's 44px `::after` hit area unpositioned, which widened the page to 381px at 375px). Note: "Sources follow the books' account numbers: taxes are shown one by one, and other lines are grouped as the newest book that prints them does, so a group renamed over the years stays one row. Draws from savings and transfers between funds are not income and are left out.", plus "In All funds, charges to other funds are left out too." and a link to What counts as income. Hint (`.li-hint`): "Select a source's name to see it year by year." A source's name is a toggle (`.li-toggle.is-toggle`, `data-is="i<n>"`) that folds down its full history in a row (`tr.li-hist`, id `is-row-i<n>`, set as the toggle's `aria-controls`) directly under it, the same markup as a line item's (`salHistoryHTML(name, pts, 'Income')` ([L1990](../web/app.js#L1990)), `trendChart()` money mode); the Staff ledgers use the same fold-down (`staffLedger()`, `openInlineRow()`); `mountIncomeSources()` ([L2243](../web/app.js#L2243)); one open at a time (`srcChart`, freed by `closeSrcChart()` ([L2171](../web/app.js#L2171)) and `destroyCharts()`). Sources and their evidence: `governments/lancaster-city/mapping/income_sources.csv`. |

**What changed (`/city/changes`, `/county/changes`)**

| What you see | Where |
|---|---|
| Page layout and section order (Spending by category, Positions, Largest line-item changes, New and removed lines, How it's paid for) | `changesPage()` ([L3231](../web/app.js#L3231)) |
| Summary sentence (Spending / Income; "In 2023 the city spent …" for an Actual Budget year) | `headlineSentence()` ([L2870](../web/app.js#L2870)), `incomeSentence()` ([L2901](../web/app.js#L2901)), `toSubject()` ([L2821](../web/app.js#L2821)) |
| Badge ("Comparing a proposal with a year-end estimate", "Comparing an amended budget with actual spending", and the "Compare with … instead" switch) | `figureWhat`, `badgeHTML()` ([L2936](../web/app.js#L2936)) |
| Four headline numbers | `tilesHTML()` ([L2950](../web/app.js#L2950)) |
| Moved into / out of the General Fund | `shiftCard()` ([L2999](../web/app.js#L2999)), `shiftsHTML()` ([L3015](../web/app.js#L3015)) |
| Positions ("Full-time positions budgeted, General Fund: …", "How positions are counted") | `positionsHTML()` ([L3064](../web/app.js#L3064)) |
| "A line that stands out" | `spikeWCNote()` ([L2910](../web/app.js#L2910)) |
| What the revision changed, tax-policy notes | `revisionHTML()` ([L3129](../web/app.js#L3129)), `policyHTML()` ([L3153](../web/app.js#L3153)) |
| What changed controls: Budget year (every year and figure), Compare with (every other figure; County: the comparisons in its changes.json), Fund, Show first (Spending / Income) | `changesFiltersHTML()` ([L3218](../web/app.js#L3218)) |
| Which comparison is shown, and any pair not in changes.json computed in the browser (port of `compare()` in `scripts/changes.py`: lines, totals, by category / department / bureau / revenue group, draw, largest changes, new and removed lines) | `changeCmp()` ([L2662](../web/app.js#L2662)), `wcDefaultFrom()` ([L2712](../web/app.js#L2712)), `buildComparison()` ([L2750](../web/app.js#L2750)) |
| Page heading ("What changed in 2024", "2023 Actual against 2026 Projected") | `wcTitle` ([L3288](../web/app.js#L3288)) |
| Positions for a pair changes.json doesn't hold: positions.json loaded on the first What changed visit, a series mapped to its position schedule, "Both figures use the 2026 position schedule, so the count of positions is the same.", "There is no position schedule for 2021 or 2020." | `loadPositions()` ([L2686](../web/app.js#L2686)), `seriesSchedule` ([L2685](../web/app.js#L2685)), `pairPositions()` ([L2702](../web/app.js#L2702)) |
| Reserve Fund version ("The 2027 Revised budget leaves $14.6M in the Reserve Fund …", "What moves the balance") | `reserveChangesPage()` ([L3178](../web/app.js#L3178)) |
| County "Accounts merged: …" note under a line | `mergeNote` ([L3047](../web/app.js#L3047)) |

**Reserve Fund (City) and General Fund Balance (County)**

| What you see | Where |
|---|---|
| City Reserve Fund page ("Year-End Balance", "Year-End Balance by Year", the 2025 two-balances note) | `reserveView()` ([L1006](../web/app.js#L1006)), `resAltNote()` ([L983](../web/app.js#L983)), `resLineLabel()` ([L987](../web/app.js#L987)) |
| County General Fund Balance page ("Balance at Year-End", "Balance by Year", the tie notes) | `countyBalanceView()` ([L1122](../web/app.js#L1122)), `cbLineLabel()` ([L1094](../web/app.js#L1094)), `cbTieNote()` ([L1107](../web/app.js#L1107)) |
| School District Fund Balance page (`/school/?f=Fund%20Balance`; the name is `display.reserve_name`), shown when `budget.json` `reserve` has `same_date` (`formRes()`): heading "Fund Balance: 2026–27"; "Estimated balance at June 30, 2027"; deck "The 2026–27 budget form puts the balance at … on June 30, 2026 and … on June 30, 2027: it plans to take in $600K more than it spends (calculated)."; hint "The General Fund's balance as each year's Fund Balance Summary estimates it, at the start and at the end of that school year. Each year's form makes its own estimates; where two forms give a balance for the same date, both are shown side by side."; sections Estimated Balance at Each Date (bars only, one per form and date: "One bar per form and date; two bars on one date are two estimates of the same balance."), How the Balance Changes (Balance at the start (estimated, <date>), Revenues and other financing sources, Expenditures and other financing uses, Revenues more than expenditures / Expenditures more than revenues (calculated), Balance at the end (estimated, <date>)), Two Estimates for the Same Date (Date · The earlier form · The later form · Difference (calculated); "The 2025–26 budget form estimated the balance at June 30, 2026 at …. The 2026–27 budget form, made a year later, estimates the same date at …, $15.1M lower. These are two estimates of one date, made at different times: this site shows both and does not join them or correct one with the other."), What the Balance Is Made Of (the printed parts, at the start and at the end), Balance by Year; stamp "2026–27: Budget estimates of the balance". A balance below zero keeps its minus sign and is shown in `--red` (`.neg`) | `formBalanceView()` ([L1191](../web/app.js#L1191)), `formLineLabel()` ([L1183](../web/app.js#L1183)), `drawFormBalance()` ([L1229](../web/app.js#L1229)), `balStamp` ([L1083](../web/app.js#L1083)), `longDate` ([L1180](../web/app.js#L1180)) |

**County-only sections**

| What you see | Where |
|---|---|
| Deck sentence's gap and the note under it | `countyGap` ([L1348](../web/app.js#L1348)), `countyGapNote()` ([L1350](../web/app.js#L1350)) |
| Budget and Actual | `actualsHTML()` ([L1382](../web/app.js#L1382)); its note paragraphs are `actuals_note` in `web/data/county/budget.json`, copied by `scripts/build_county.py` from `text.actuals_note` in `governments/lancaster-county/government.yaml` |
| The 2026 Budget in Context | `contextHTML()` ([L1772](../web/app.js#L1772)); the facts come from `governments/lancaster-county/notes/context_facts.csv` |
| "Group" / "Department" in place of "Department" / "Bureau" | search `isCounty()` in `homeView()`, `deptPage()`, `ledgerHTML()` and `JT` |

**About the data and Funds and terms**

| What you see | Where |
|---|---|
| City About (Sources, Projections, Reserve Fund, Departments and bureaus, Validation, Printed and calculated totals, Known problems, Get the data, Contact) | `renderAbout()` ([L3771](../web/app.js#L3771)); the words are `governments/<id>/content/about.yaml` |
| County About (Context facts, Sources, Actual figures, Departments and funds, How the County is run, General Fund balance, Validation, Merged accounts, …) | `renderAbout()` (the County's list is its `layout:` in about.yaml); the words are `governments/<id>/content/about.yaml` |
| Funds and terms | `termsPage()` ([L3890](../web/app.js#L3890)), `FUND_INFO` |
| How the City budget is made | `calendarPage()`, `calTimeline()` (see the section above); the words are `governments/lancaster-city/content/calendar.yaml` |

---

## 5. Data files the site reads (`web/data/`)

Built by `scripts/build_dataset.py` (City) and `scripts/build_dataset.py --gov lancaster-county` (County, via `scripts/build_county.py`, selected by its books' layout family). Never edit them by hand: change the CSVs and rebuild. Each government's are listed in its `government.yaml` `data_files`; `budget.json` is always loaded.

| File | Top-level fields |
|---|---|
| `web/data/budget.json` | `generated` (build time, shown in the footer), `newest_year`, `measures`, `rule` (which book each figure comes from), `books`, `docs`, `funds`, `departments`, `bureaus`, `categories`, `accounts`, `not_income` (revenue accounts that are not income: {account index: `draw` | `transfer` | `charge`}, from `governments/lancaster-city/mapping/income_rules.csv`), `tax_limit` (City only, `scripts/tax_limit.py`: `limit_pct`, `first_year`, `fund`, `section`, `baseline_measure`, `transition` {`section`, `budget_years`}, `lines` [[object code, name, counts, reason]], `tests`: one per budget made under the charter and tested column, each {`year`, `measure` (`proposed`/`revised`), `column`, `book_year`, `doc`, `value` (calculated sum), `lines` [[code, name, amount, page]], `newest` (the year's newest figure), `base` {`year`, `measure`, `column`, `doc`, `value`, `lines`}, `change_pct`, `limit`, `over`}), `series` (one per year and figure, e.g. `2027|revised`), `printed` (every printed total), `known_issues`, `missing_bureaus`, `reserve` (`name`, `entries`), `projection` (`label`, `doc`, `after_year`, `years`, `series`, `printed`, `surplus`, `assumptions`), `conflict_count`, `org` (`chart_doc`, `desc_doc`, `departments`, `units`, `codes`) |
| `web/data/changes.json` | `year`, `default` (the comparison What changed opens on), `note`, `comparisons` (one per pair, e.g. `2027|revised~2026|projected`), `shifts`, `policy`, `line_notes` |
| `web/data/staffing.json` | `units`, `books` (one staffing schedule each; positions counted by bureau, no titles) |
| `web/data/positions.json` | `note`, `schedules` (id → `label`, `doc`; ids `2027|proposed`, `2027|revised`, `2026` … `2022`), `pairs` (`"<to>~<from>"` for every ordered pair of schedules, 42: the same positions block as a changes.json comparison, plus `unplaced` artifacts for positions under org codes the org chart doesn't have). Built by `build_positions()` in `scripts/changes.py`; loaded lazily (`lazy_files`). |
| `web/data/tax_rates.json` | `rates`: one per government, tax and year {`gov`, `tax`, `year`, `label`, `rate`, `unit`, `assessed_year`, `account`, `href` (source link: a PDF page under `pdfs/` or an https address; `null` when user-provided), `doc`, `user_provided`, `carried` (a base carried from the year before for a tax with a budget change and no row of its own), `steps` (the newest budget's changes from `governments/lancaster-city/notes/policy_notes.csv`: each {`figure`, `label`, `rate`, `tax`, `change_pct`, `calculated`, `href`, `doc`, `user_provided`, `change_href`})}. Built from `governments/<id>/mapping/tax_rates.csv` by `scripts/tax_rates.py`; shared by City and County, loaded at start-up from `site.yaml` `tax_estimate.rates` (carried in the manifest). |
| `web/data/conflicts.json` | a list: one entry per figure two books print differently (empty today) |
| `web/data/county/budget.json` | as the City's, plus `entity`, `context` (`year`, `presentation`, `facts`), `actuals` (`measure`, `basis`, `years`, `levels`, `sign`, `funds`, `sources`, `figures`, `book`) and `actuals_note`; `reserve` adds `entity`, `measures`, `basis`, `sources`; `org` adds `chart_page`, `unlisted`, `elected_chart`, `elected_list`. No `projection`. |
| `web/data/county/changes.json` | `year`, `default`, `note`, `account_changes`, `comparisons`, `shifts`, `policy` |
| `web/data/county/conflicts.json` | a list (11 entries today): `kind`, `account_code`, `fund`, `fiscal_year`, `measure`, `account_name`, `used`, `used_doc`, `used_page`, `other`, `other_doc`, `other_page`, … |
| `web/data/county/fund_balance_gaap.json` | `basis`, `note`, `sources`, `rows` (audited year-end fund balances) |
| `web/data/<school>/budget.json` (a School District, `scripts/build_school.py`; none is published yet, see [SCHOOL_DISTRICT.md](SCHOOL_DISTRICT.md) §3 for the local preview) | as the County's, plus `fiscal_year`; one `budget` series per year (the year is the July–June year's end); `org.departments[].income` (`true` for a department made only of revenue groups); `printed` items say what they total in `covers` (`{function}`, `{category}`, `{prefix}`; none, but `fund`, for a side's grand total) and carry the printed `name`; `reserve` has `entries` (one per form: `lines` with `as_of` dates, `parts`) and `same_date` (two estimates of one date, with the `difference`). With `changes.json` and `conflicts.json`; no `staffing.json`. |

What each field holds in detail: [REBUILD.md](REBUILD.md#5-build-the-site-data-and-check-it) and [CONFIG.md](CONFIG.md).

---

## 6. Hand-kept data files (`data/`)

These are edited by a person and committed; the pipeline reads them and never writes them (except `org_descriptions_2027.csv`, below). After editing one, rebuild and check. Each keeps its evidence: never delete the printed value or the source.

| File | Rows | Columns | What it changes on the site |
|---|---|---|---|
| `governments/lancaster-city/notes/known_issues.csv` | 40 | `source_doc`, `source_page`, `label`, `note` | City "Known problems in the source books" on About, the explanation in each ≠ note, and bureaus with no staffing page. |
| `governments/lancaster-city/notes/line_notes.csv` | 1 | `year`, `figure`, `account`, `text`, `source` | What the book says about a "stands out" line, added after the generated note. `source` is `<pdf>#page=N`. |
| `governments/lancaster-city/mapping/income_rules.csv` | 16 | `code` (City object code or County account), `fund` (blank: every fund), `class` (`draw`, `transfer`, `charge`, `income`), `lines`, `evidence` | Which revenue lines are not income (draws from savings, transfers between the government's own funds), which are charges between funds (income of one fund, left out of All funds), and reviewed look-alikes that are income. Read by `scripts/income_rules.py` into `budget.json` `not_income`; `check_dataset.py` fails on an unreviewed look-alike. |
| `governments/lancaster-city/content/rules/tax_limit_lines.csv` | 9 | `code` (City object code), `name`, `counts` (`yes`/`no`), `reason` | Which General Fund lines are tax revenue for the Home Rule 6% limit (§ 8.08): `yes` lines are summed for each budget's test; `no` lines are tax-looking lines left out, with why (listed under "Which lines count" on How the City budget is made). Read by `scripts/tax_limit.py` into `budget.json` `tax_limit`; `check_dataset.py` fails on a General Fund "Tax Revenue" line not listed. |
| `governments/lancaster-city/mapping/income_sources.csv` | 18 | `code` (City object code; the County has no rows), `fund` (blank: every fund), `source`, `evidence` | The source an income line is shown under in the Income Sources panel: the taxes one by one (real estate, earned income, local services, real estate transfer, payments in lieu of taxes), the one-time federal ARPA revenue replacement, and grants and reimbursements. Lines with no row are shown under the group the book prints them under. No County rows. Read and validated by `scripts/income_sources.py` into `budget.json` `income_sources`. |
| `governments/lancaster-city/notes/policy_notes.csv` | 5 | `year`, `figure`, `item`, `text`, `source`, `account`, `rate_from`, `rate_to`, `unit`, `change_pct` | Tax-policy notes in "What the revision changed" and in the income highlights under an income total (for the year and figure in view, where the view holds the `account` line). Rows with `rate_from`/`rate_to`/`unit` (all three, or the build stops) or `change_pct` (0 = no change) become tax tiles in What changed. `source` is a book page or a short description; `account` (optional) puts the note beside that revenue line. The City's notes with `rate_to` or `change_pct` also set next year's rates on What would you pay? (via `scripts/tax_rates.py`). |
| `governments/<id>/mapping/tax_rates.csv` | 3 City + 1 County | `tax` (`real_estate` in mills, `earned_income` in %), `year`, `label`, `rate`, `unit`, `assessed_year` (real estate: which year's assessed value the rate applies to), `account` (City budget line: matches `policy_notes.csv` and the links from What changed), `source` (`<pdf>#page=N`, an https address, or `user-provided; …`), `evidence` | The rates in force each year before any budget change: this year's (City 12.64 mills and 1.10%, County 3.201 mills, all 2026) and the City's 2027 revenue-neutral property rate after the reassessment (5.71 mills, user-provided). Next year's rates are built from `policy_notes.csv` (`rate_to`, or `change_pct` on this file's rate); the page shows the latest figure only (2027 Revised: 5.71 mills, 1.3%). Read by `scripts/tax_rates.py` into `web/data/tax_rates.json`; `check_dataset.py` fails on a bad row, a County rate that differs from `context_facts.csv`, a policy note whose `rate_from` differs from the rate here, or a stale JSON. |
| `governments/lancaster-city/mapping/units.csv` | 42 | `department`, `unit`, `kind`, `division`, `chart_page`, `descriptions`, `aliases`, `notes` | City department and bureau names, order, kinds (`bureau`, `department-wide`, `whole-department`), divisions, which descriptions show, old link slugs (`aliases`). |
| `governments/lancaster-city/mapping/org_structure.csv` | 74 | `org_code`, `fund`, `department`, `unit`, `printed_department`, `printed_names`, `notes` | Which bureau each budget org code belongs to, with the evidence. |
| `governments/lancaster-city/content/org_descriptions.csv` | 39 | `id`, `level`, `parent`, `heading`, `source_page`, `text` | "What does this department/bureau do?" text. Generated by `scripts/extract_org_descriptions.py`; hand edits are lost if it is rerun. |
| `governments/lancaster-city/notes/sign_corrections.csv` | 60 | `source_doc`, `source_page`, `account_code`, `column`, `printed_value`, `corrected_value`, `section`, `section_page`, `printed_total`, `line_sum`, `gap`, `evidence` | Minus signs the City's books dropped, each proven by a printed total. |
| `governments/lancaster-city/notes/ocr_corrections.csv` | 4 | `source_doc`, `source_page`, `row_label`, `column`, `ocr_text`, `corrected_value`, `evidence` | Amounts the OCR of the City's scanned 2026 book misread. |
| `governments/lancaster-city/notes/staffing_corrections.csv` | 1 | `source_doc`, `source_page`, `org_code`, `object_code`, `position_title`, `column`, `printed_value`, `corrected_value`, `subtotal_label`, `printed_subtotal`, `line_sum`, `gap`, `evidence` | Staffing values proven wrong by a printed subtotal. |
| `governments/lancaster-county/notes/known_issues.csv` | 27 | `source_doc`, `source_page`, `label`, `kind`, `note` | County "Known problems" on About, ≠ notes and the General Fund Balance tie notes. `kind`: `rounding`, `source_error` or `basis_difference`. |
| `governments/lancaster-county/notes/context_facts.csv` | 34 | `id`, `group`, `label`, `value`, `unit`, `year`, `fund`, `source_doc`, `source_page`, `source_kind`, `find`, `also_in`, `note` | Every figure in "The 2026 Budget in Context" and the tax-rate chart. Checked by `scripts/verify_county_context.py`. |
| `governments/lancaster-county/content/elected_offices.csv` | 12 | `department_code`, `department`, `label`, `line`, `source_doc`, `source_page`, `also_in`, `note` | The "Elected office" / "Elected judges" labels on departments, and About's "How the County is run". |
| `governments/lancaster-county/mapping/departments.csv` | 51 | `department_code`, `department`, `group_letter`, `group`, `book_section`, `section_page`, `department_page`, `source_doc` | County department names, codes and groups (General Government, Courts and Row Offices, Corrections, Human Services). |
| `governments/lancaster-county/mapping/account_changes.csv` | 2 | `first_book`, `department_scope`, `from_accounts`, `to_account`, `to_name`, `evidence` | Accounts the County folded together between books; What changed compares them as one line ("Accounts merged: …"). |
| `governments/lancaster-county/notes/ocr_corrections.csv` | 177 | `source_doc`, `source_page`, `row_label`, `column`, `ocr_text`, `corrected_value`, `evidence` | Amounts the OCR of the County's scanned 2024 book misread. |

The 6% limit's settings are in `governments/lancaster-city/content/rules/tax_limit.yaml` (section 7). Book layouts, OCR settings and source addresses are in each government's `books/*.yaml` (`governments/lancaster-city/books/`, `governments/lancaster-county/books/`: budget books, ACFRs, resolutions); see each government's `books/*.yaml` and [CONFIG.md](CONFIG.md).

---

## 7. Pipeline settings that change what the site says

| Setting | File | Search for | Current value | What it controls |
|---|---|---|---|---|
| `SPIKE_X`, `SPIKE_SHARE` | `scripts/check_dataset.py` ([L921](../scripts/check_dataset.py#L921)) | `SPIKE_X, SPIKE_SHARE =` | `2`, `0.05` | The check's copy of the "stands out" rule; must equal `app.js`. |
| `TOLERANCE` | `scripts/check_dataset.py` ([L68](../scripts/check_dataset.py#L68)), `scripts/check_county.py` ([L70](../scripts/check_county.py#L70)) | `TOLERANCE = 5` | `5` (dollars) | Rounding allowed per printed total. Never widen it to make a check pass. |
| `DRIVER_SHARE` | `scripts/changes.py` ([L566](../scripts/changes.py#L566)) | `DRIVER_SHARE =` | `0.15` | A line is named in a department summary when it is at least 15% of the net change. |
| `DRIVER_COVER` | `scripts/changes.py` ([L567](../scripts/changes.py#L567)) | `DRIVER_COVER =` | `0.5` | Below this share, the summary names categories instead of lines. |
| Category names | `scripts/budget_common.py` ([L76](../scripts/budget_common.py#L76)) | `def category_for` | Salaries & Wages, Benefits, … | The City's category for each object code. |
| 6% tax revenue limit | `governments/lancaster-city/content/rules/tax_limit.yaml` | `first_year`, `limit_pct`, `tested`, `baseline_measure`, `transition` | `first_year` 2025; `limit_pct` 6; `tested` `proposed` → Proposed, `proposed_revised` → Revised; `baseline_measure` `projected` (the same book's revised projection, else its projection, per `build_dataset.py` `RULE`); `transition.budget_years` [2025, 2026, 2027], `transition.section` 13.14 | Which City budgets are tested against Home Rule Charter § 8.08 (books from `first_year` on; none before), the limit, which column is the budget and which is "the year before", and which flagged budgets carry the § 13.14 note ("may waive the limit for budgets adopted in the charter's first two years"). Which lines count: `governments/lancaster-city/content/rules/tax_limit_lines.csv`. |
