# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Existing codebase: static HTML, CSS and vanilla JavaScript in `web/`, Chart.js from a CDN, no build step, no server. Deployed to GitHub Pages at budget.nazwel.net on every push to `main`. A Python 3.12 pipeline (run by hand about once a year) turns the three governments' budget PDFs into the CSVs and the `web/data/` JSON the site reads.

## Users

Primary: a Lancaster, PA resident and taxpayer who wants a verdict: is the city asking for more money, where does it go, and what changed. Confirmed by the owner (2026-11-20): taxpayer first.
Secondary, served after the taxpayer: journalists and analysts who need provenance (every number links to its PDF page, anomalies are disclosed, data is downloadable), and council or city staff checking figures.

## Product Purpose

A public budget-transparency dashboard for the City of Lancaster, PA, the County of Lancaster, PA and the School District of Lancaster. It turns the City's budget books (2022 to 2027, plus its 2028–2029 projections), the County's budget books, budget resolutions and audited annual reports (budgets 2023 to 2027, audited figures 2023 to 2025), and the School District's General Fund Budget forms filed with the state (2021–22 to 2026–27, plus three audited years, 2022–23 to 2024–25) into one plain, checkable view: totals by year, what changed in the newest budget, spending by department and bureau down to line items, which funds are tax-funded, and the General Fund's reserve or balance. Success: a resident understands the headline and the changes in the first screen, and anyone can verify any figure against the source PDF.

## Positioning

Independent, source-linked and honest about the source's flaws. Every figure links to its PDF page; the site discloses where the governments' own books disagree (42 reviewed entries for the City's books, 53 for the County's and none yet for the district's forms, counted from each government's `notes/known_issues.csv` on 12/22/2026; two printed 12/31/2025 reserve balances; two printed balances at 6/30/2026 in the district's forms) and shows one kind of figure per year (Actual, Projected, Proposed, Revised) rather than mixing them. Plain-English narration of what changed. A neighboring site could not copy the validation behind it.

## Operating Context

Data comes from the city's budget PDFs, extracted and validated by a pipeline with cross-checks to the printed totals. The County of Lancaster is a second volume of the same site (City, County and School tabs in the rail): its Budget from the County's own books, with audited Actual only where the annual financial report gives it at the same level. The School District of Lancaster is the third: one Budget figure per state form (July–June), income that leaves out borrowing and transfers, and a Fund Balance page, from the forms and the audited statements for 2022–23, 2023–24 and 2024–25. The General Fund is the default view because it is the tax-funded fund; shifts into it are flagged.

## Capabilities and Constraints

- Views on every government: Overview (the verdict, What it costs you, What changed, Totals by Year, Income and spending, income and spending by fund, a Staff summary, links to detail), detail pages for the full tables (staff, debt and pensions, funds, income sources, per resident, where there is data), department and bureau pages with line items, What changed, the reserve or fund balance, Tax Calculator, The Budget Calendar, Funds and terms, About the data and Corrections. City only: Spending through the year, Capital Plan, Home Rule. County only: Departments, New Prison, Budget Projection, a Budget and Actual section (audited actuals beside the Budget at fund level). School District only: Staff roles. The County's General Fund Balance shows the budget-resolution and audited balances side by side, never combined. Every page heading carries the entity's name as a running head.
- One main kind of figure per year (what the charts over time draw): historic years Actual, the prior budget year Projected, the new year Proposed and Revised. Each earlier year's budget as passed can also be picked in Budget year and Compare with: Amended where the books print it, otherwise Adopted, never both (owner, 2026-11-27).
- Links from numbers to PDF pages (`#page=N`) stay, quiet and without "p. N" text.
- County figures are labelled "Budget" (never Adopted or Proposed on screen; the newest year's status line says whether it is adopted, from its resolution), and audited figures "Actual". County staff are shown as the three counts its documents print, never added together.
- Entity name, title, footer, default fund, fund names and data paths live in `site.yaml` and each government's `government.yaml`; `scripts/manifest.py` turns them into `web/data/manifest.json`, the only file the site reads. All colors live in the `:root` block of `web/styles.css` (charts read them from there). Keep it that way.
- The site must work with no build step on GitHub Pages.

## Brand Commitments

- Name: Lancaster Budget Dashboard. The top bar on phones and tablets carries the disclaimer (the desktop left menu leaves it out, owner 2026-12-22; the Overview's opening line and the footer say the site is independent) "This is an independent project, not associated with the City of Lancaster." (set in each government's `government.yaml` `text.tagline`; the County's reads "not associated with the County of Lancaster").
- Binding visual constraints from the owner: no floating cards, and an accessible color theme drawn from traditional colors for money. `DESIGN.md` holds the rules they became.

## Evidence on Hand

Real City data for 2020 to 2029 (2028–2029 as projections; positions 2022 to 2027) in `web/data/*.json` (budget, changes, staffing, conflicts) County data for 2023 to 2027 in `web/data/county/` and School District data for 2021–22 to 2026–27 in `web/data/lancaster-sd/`; real PDFs under `web/pdfs/`. No testimonials, press or usage metrics; none should be invented.

## Product Principles

1. The verdict comes first: a taxpayer should know in the first screen whether spending is up or down and why.
2. Every number is checkable: it keeps its link to the source page.
3. Be honest about uncertainty: caveats and known source errors appear where the number is read, not only in About.
4. Compare like with like, and say when a comparison mixes a proposal with an estimate.
5. Plain words over budget jargon: grade 6 or below for lead lines, grade 8 or below for method and legal text, no sentence over 25 words. Targets, not a build gate.

## Accessibility & Inclusion

WCAG 2.2 AA at minimum: text contrast 4.5:1 (3:1 large) in both light and dark themes, 3:1 for chart marks, no reader text under 12px, color never the only carrier of meaning, 44px touch targets on phones, keyboard operable, reduced-motion respected. Audience is the general public, so phones and older readers count.
