# The single view: money in and money out

Branch `feature/single-view` (from `main` at `27fef76`, local only, not pushed). A working version of the merged Overview — the same page as `.impeccable/mocks/single-view.html`, wired into the real data instead of typed figures.

Run it:

```bash
python3 -m http.server 8770 --directory web    # from this worktree
# then open http://127.0.0.1:8770/
```

`#/?merged=0` (or `&merged=0` on any address) gives the old two-mode page back, so the two can be compared side by side.

## What changed

| Piece | Where |
|---|---|
| `MERGED`, `mergedHome()` | `web/app.js` — on for the home route; off for the Reserve Fund and for `merged=0` |
| `mergedHeaderHTML()` | two totals as a spread, one deck sentence, the tax row's data |
| `mergedCostsHTML()` | "What it costs you", from the site's own `taxTiles()` |
| `mergedSectionHTML()`, `mvBar()`, `mvFold()`, `mvLedger()`, `incomeGroups()` | the ribbon and the two ledgers |
| `homeView()` | returns the merged branch before the old single-figure header (Reserve Fund keeps its own view) |
| `filtersHTML()` | the Show / Spending·Income switch is not offered on the merged page |
| `incomeSourcesHTML()` | renders with spending selected, so the money-in detail and its history stay below the block |
| `stylesheet` | `.mv-*` block at the end of `web/styles.css` |

The Departments panel is not rendered on the merged page: its list is the money-out ledger, and the ledger's rows link to each department page. `Totals by Year`, `What changed`, `Staff`, `Income Sources` and the fund table are untouched.

## What the numbers are

Every figure comes from the site's existing helpers, not new arithmetic:

- **Money out** — `totalOf(scoped(k), k)`, the same total the old header printed.
- **Money in** — `totalOf(scoped(k, { kind: 'revenue' }), k)`; the income rules (`draw` and `transfer` are not income) already apply inside `scoped()`.
- **The gap** — the difference of the two, printed with a minus and ledger red, per the site's rule.
- **The draw** — `reserveDraw()` and `drawParts()`, so "The gap comes out of savings: $1.9M of it from dedicated data center revenue" is the site's own sentence, with its source links. Where the book prints no draw lines (the County, other funds) the sentence stops at the gap, and the bracket reads "not covered by income".
- **The tax line** — `taxTiles(k)[0]`, the same tile the Income view used, so the rate, the reassessment note and the source link are the site's.
- **Grouping** — money in uses `sourceOf()` / `sourceKey()`, the Income Sources table's own grouping. Money out uses the department totals the Departments ledger already computed.

## Design decisions

- **Two ramps, not eight colours.** Money out is tints of `--sel` (the figure being read); money in is tints of `--cmp` (the comparison). The category palette was tried first and fails in dark mode: `--cat-1` is ink, so the largest slice turns near-white. The ramps invert with the theme.
- **One scale, one rule, one bracket.** The bars share a `$0`–max axis so their ends compare; the dashed rule is the income total; the bracket covers the part of spending past it.
- **Folded at four.** Each bar names four groups and folds the rest into "Other n", with a disclosure under the ledger so every row is still reachable. The bar and the list share one key.
- **The tax row moved up** from the Income view into the header block, which is the critique's P0.
- **The bars read out and open.** Each segment is a button: hover shows name, amount and share in an ink chip (placed under the pointer so it never covers the In bar over an Out segment); a click opens what the segment stands for — a department page for money out, that source's history row in Income Sources for money in, the "Other n" disclosure for a folded group. Segments are out of the tab order and `aria-hidden`, like a pie slice: the ledger below is the keyboard path and the bar keeps one summary description.
- **"What moved"** names the largest line on each side with its share of that side's change — earned income tax ▲ $4.6M, 70% of the $6.6M more income; Public Safety ▲ $3.2M, 65% of the $5.0M more spending. Computed from the same group values as the bars, so it cannot drift from them.
- **The What changed panel carries an Income change tile** on the merged page. With no Show switch, that panel is the only place income is totalled.

## Known limits of this build

- The old Income view still exists behind `?merged=0`; nothing was deleted.
- `Income Sources` now renders with spending selected, so its own "Show" affordances are gone there — it is a money-in detail list under the merged block.
- The `--cat-other` contrast trap and the other audit findings are untouched; this branch is about the view, not a cleanup.
- The ramps' palest step is about 2.6:1 against the page in light mode (3.1:1 in dark). Segments adjoin through paper rules and the list is the key, so this is a deliberate trade-off, not an oversight.
- `docs/REFERENCE.md` has not been updated; if this lands, it needs the `.mv-*` selectors and the `MERGED` switch in the same commit.
