# Documentation map

Which file answers which question. The engine itself is described in [PORTABLE.md](portable/README.md); the full instructions are [ONBOARDING.md](ONBOARDING.md).

## Start here

| Question | Read |
|---|---|
| How do I add a budget year, or set this up for my own area? | [ONBOARDING.md](ONBOARDING.md) — Part A (a year) and Part B (a new area) |
| What does the site show, page by page? | [SITE.md](SITE.md) |
| How do PDFs become the numbers? | [PIPELINE.md](PIPELINE.md) |
| How do I rebuild and publish everything by hand? | [REBUILD.md](REBUILD.md) |
| Where is every setting, label, colour and value? | [REFERENCE.md](REFERENCE.md) |
| What is the portable engine, and where does it live? | [portable/README.md](portable/README.md) |
| How do I add a School District? | [portable/SCHOOL_DISTRICT.md](portable/SCHOOL_DISTRICT.md) |
| What is planned, decided and done? | [portable/PLAN.md](portable/PLAN.md) |
| Every field of every YAML/CSV | [portable/CONFIG.md](portable/CONFIG.md) — generated, do not edit |

## Generated files

- [portable/CONFIG.md](portable/CONFIG.md) is generated from `schemas/` by `scripts/docs_config.py`; `pages.yml` runs `--check` so it cannot go stale.
- The `[L####]` anchors in [REFERENCE.md](REFERENCE.md) point into `web/app.js`; re-read the row you change.

## History

These record completed work and are kept for reference, not as current instructions:

- [COUNTY_PLAN.md](COUNTY_PLAN.md) and [COUNTY_RESEARCH.md](COUNTY_RESEARCH.md) — the County build.
- [SINGLE_VIEW.md](SINGLE_VIEW.md) — the single-view home page.
- [portable/baseline-inventory.csv](portable/baseline-inventory.csv) — the Phase-0 count of hardcoded values.
- [portable/PLAN.md](portable/PLAN.md) — the phase log; the Status table is the current state.

## Outside `docs/`

- `README.md` — for visitors (what the site is, where the numbers come from, known limits).
- `DESIGN.md`, `PRODUCT.md` — the design system and the audience.
- `AGENTS.md` — local-only instructions for an AI agent (never committed).
- `EDITING.md` — the owner's local how-to for wording, fonts and colours (never committed).
