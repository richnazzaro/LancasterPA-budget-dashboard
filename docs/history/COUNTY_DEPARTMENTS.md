# County departments — handoff

**Written 2026-12-02.** Branch `feature/county-reorganization`, cut from `origin/main` at `49d823a` (PR #49 and #50,
the change-notes stages, are merged). Committed on the owner's instruction; `AGENTS.md` hard rules apply — no AI
attribution, branch only, never weaken a check.

Local preview: `python3 -m http.server 8766 --directory web` → <http://localhost:8766/county/>.

---

## 1. What changed, and why

The County's pages grouped its departments under four letters (A–D) that the site named itself: General Government,
Courts and Row Offices, Corrections, Human Services. **The budget book groups them no such way.** Its Revenue and
Expense Summary prints one department per line — 51 of them — and those letters are only the first character of the
account code. So the letters stopped being a level and the 51 printed departments became the pages (owner, 2026-12-02).

The owner's four decisions, which the code follows:

| # | Decision |
|---|---|
| D1 | The old "Change by bureau" bars move to the fund page's department list. |
| D2 | The department list is **not** grouped; a list is grouped only where a department is explicitly part of a larger one (the City's departments and bureaux). |
| D3 | The four old group addresses redirect to the fund's department list. |
| D4 | `change_notes.csv` keeps the placement `bureau` for the City. |

## 2. How it is built

- `org.group_by: none` in `governments/lancaster-county/government.yaml` (schema enum `code_letter | none`).
  `build_org_flat()` in `scripts/build_county.py` emits one department per line of `mapping/departments.csv`, in the
  book's order, carrying `letter` and `group` as labels only.
- Each department keeps **one unit — itself** — so every account code still resolves and the site's unit lookups keep
  working; the department is `bureaus: false`, so `build_pages.py` writes no bureau address and the department's own
  page is every unit's page.
- `budget.json` gains `redirects` (`[{from, to}]`); `build_pages.py` writes each as a noindex stub with a canonical
  link and a meta refresh, refuses a `from` that is still a page or not a plain path, and `--check` verifies the stubs.
  The County's five: the four group addresses → `?f=General Fund#sec-flow`, and
  `department/department-of-public-safety` → `department/public-safety`.
- A department's **name** drops a leading "Department of" (`govconfig.display_department()`): the book's
  "Department of Public Safety" is **Public Safety** on the site, with the printed words kept in
  `org.departments[].printed` and the old slug in `aliases`.
- Anything read out of a report's rows resolves both spellings (`siteDeptName()` in `web/app.js`): `thinSpendingGroups()`
  and the 2027 change panel match on `printed`; `thinChangeData()` and `bureauName()` show the site's name.

## 3. What the pages show now

- **Fund page**: the Income and spending flow, then a **Departments** panel listing every department in the scope
  (comparison, figure, change, share) with a **Change by department** disclosure — the bars the group pages carried.
  The ledgers show the five largest and fold the rest; the **bar** shows every group as its own segment after the
  five named ones (`mvBar(all, …)`), so nothing is left as an anonymous "Other departments".
- **Department page**: both totals when the year prints both, the flow at the department's scope, its own What changed,
  Over time, and the line items. No bureau cards, no bureau count, no "Change by bureau".
- **2027**: income is shown by department (the report prints one revenue row per department), headed
  "Income · N departments".
- A department headed by an elected official says so on its own page (`electedLineHTML` on the flat page).

## 4. Checks and what is left

Local gate set (all green at `fe5aa16`): `validate_config`, `docs_config --check`, `check_vocabulary`,
`build_dataset --all`, `check_dataset --all` (0 mismatches), `build_pages --check` (103 pages, 5 redirects),
`regen_review`, `check_school`. Browser passes at 375, 560, 900, 1100, 1280, 1320+, 1440 and 1600, light and dark.

Left: **the merge** — that deploys, so it waits for the owner. `styles.css` is not version-stamped like `app.js`, so a
returning browser may hold the old file until it revalidates. The School District is still commented out in `site.yaml`
and inherits all of this when published.
