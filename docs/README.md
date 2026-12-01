# Documentation

What each document answers. Planning and status are kept in the Obsidian vault (`Wiki/Features/portable-engine`), not in this repository.

## The site

| Question | Read |
|---|---|
| What is the site, who is it for, and what does it promise? | [README.md](../README.md), [PRODUCT.md](../PRODUCT.md) |
| How does it look, and why? | [DESIGN.md](../DESIGN.md) |
| What does each page show, and which file does it read? | [SITE.md](SITE.md) |
| Where is every setting, label, colour and value? | [REFERENCE.md](REFERENCE.md) |
| How do I rebuild and publish everything by hand? | [REBUILD.md](REBUILD.md) |

## Adding data, or a new area

| Question | Read |
|---|---|
| How do I add a budget year? | [ONBOARDING.md](ONBOARDING.md) Part A |
| How do I stand this up for my own city, county or school district? | [ONBOARDING.md](ONBOARDING.md) Part B |
| How do I add a School District? | [SCHOOL_DISTRICT.md](SCHOOL_DISTRICT.md) |
| What files does a government need? | [CONFIG.md](CONFIG.md) (every field, generated) and [templates/](templates/) |

## Generated

- [CONFIG.md](CONFIG.md) is generated from `schemas/` by `scripts/docs_config.py`; `pages.yml` runs `--check` so it cannot go stale.
- The `[L####]` anchors in [REFERENCE.md](REFERENCE.md) point into `web/app.js`; re-read the row you change.

## History

Completed work, kept for reference only:

- [history/COUNTY_PLAN.md](history/COUNTY_PLAN.md) and [history/COUNTY_RESEARCH.md](history/COUNTY_RESEARCH.md) — the County build.
- [history/SINGLE_VIEW.md](history/SINGLE_VIEW.md) — the single-view home page.
- [history/baseline-inventory.csv](history/baseline-inventory.csv) — the old count of hardcoded values.

## Outside `docs/`

- `README.md` — visitors: what the site is, where the numbers come from, known limits.
- `PRODUCT.md`, `DESIGN.md` — audience, goals and design system.
- `AGENTS.md` — local-only instructions for an AI agent (never committed).
- `EDITING.md` — the owner's local how-to for wording, fonts and colours (never committed).
