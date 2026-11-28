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

- **One ink ramp for both bars, and colour only for the shortfall.** The first version put money out in green and money in in the comparison grey, which ranked one half of the same account as secondary and contradicted the site's own fund chart (income green, spending grey). Both bars are now ink, largest share strongest, and red is the only colour in the block. `--mv-tone` is the switch if a coloured side is ever wanted back.
- The category palette was tried before either: it fails in dark mode, because `--cat-1` is ink and the largest slice turns near-white.
- **One scale, one rule, one bracket.** The bars share a `$0`–max axis so their ends compare; the dashed rule is the income total; the bracket covers the part of spending past it.
- **Folded at four.** Each bar names four groups and folds the rest into "Other n", with a disclosure under the ledger so every row is still reachable. The bar and the list share one key.
- **The tax row is a section of its own.** "What it costs you" has a heading at the same weight as the others, appears in the "On this page" outline, and sets the rate step (+0.20 pts, 1.10% → 1.30%) at 17px ink above its explanation. The deck names the same rise in words, so the page's most consequential fact is not left in a sub-row.
- **Both totals are ink.** Neither side is "the selected figure", so neither claims the accent; red is the only colour in the block, marking the shortfall.
- **One vocabulary: income and spending.** "Money in / money out" described the layout; the site's own charts already say Income and Spending, so the page uses those two words everywhere — the section heading, the spread's labels, the bars, the ledgers' heads and the deck ("Income minus spending"). The tax change is stated in one unit ("+0.20 points"), with the rate step as the note under it.
- **The cost is stated in dollars.** "What it costs you" leads with the cost per $1,000 rather than a rate to convert: "+$2.00 more per $1,000 of earned income" (one point of a percentage rate is $10 per $1,000) and, for a millage, "+$0.29 more per $1,000 of assessed value" (one mill is $1). The rate step stays under it as the note, and the figure is the block's largest type — bigger than its own heading.
- **The bracket's caption hangs from the bracket.** It sits under the bar's end, flush with the bracket's right edge, so the reader connects the sentence to the gap it names rather than to the income bar's tail.
- **The largest segment names itself.** The bar carries "Public Safety 53%" inside its first segment, so the bar is not anonymous at rest; narrow segments stay unnamed and are read by hover or by the list below. On a phone a 41% segment cannot hold the name, so it rides under the bar as a caption instead of being ellipsised away.
- **A folded "Other" takes its own place.** The ramp says largest share strongest, so Other n is re-sorted into the order by size: at 17.4% of the General Fund's income it sits third, not last, and takes the third step rather than the palest.
- **Names, not codes.** The folded bucket is "Other sources" or "Other departments", with the count in the disclosure ("Show the 9 other sources") — "Other 9" read as a code. Shares carry one decimal everywhere: the bar label, its caption and the ledger row all say 40.7%.
- **The row is the target.** Each ledger row's name link covers the full row (`a::after` at `inset: 0`, row min-height 44px), so a thumb anywhere on the row opens the department; the amount keeps its own source link, held above the row's overlay. The Amount / Change sort sits beside the heading rather than inside it, so the heading announces "Income, 13 sources" and the group announces "Sort Income by".
- **The ledger is the bar's text, so there is no second list.** A collapsed "read the bars as numbers" fold lived under the bars for one round; it printed the same ten groups, amounts and shares as the ledgers 26px below it, and opening it revealed a poorer copy of the table it sat above. It is gone. The chart contract's text path still holds — the ledgers are keyboard-reachable and carry one link per row — because here the equivalents sit adjacent, which is the condition that rule assumes.
- **Ledgers sort by amount or by change.** The rows carry their figures, and the swatches keep the bar's colours, so a re-sorted list still maps onto the bars.
- **The verdict is the "What changed" sentence, printed once.** The deck under the title is `headlineSentence()` — what the year does to the fund, what it does to a resident's bill, and what pays for it — and it closes on the rate rise ("The budget also raises the earned income tax from 1.10% to 1.30%"). The What changed block below no longer repeats it (`body.mv-home .wc-lede-sm` is hidden); its tiles, badge and notes stay.
- **The comparison stays put.** Changing the figure is not a request to pick a new comparison: 2027 Revised compared with 2026 Projected, switched to 2026 Projected, reads 2026 Projected compared with 2027 Revised — the pair swaps rather than resetting to the default, and the bar says both halves. It falls back only when there is no comparison, or when the pair would collapse to one figure.
- **The shortfall survives at phone width.** The dashed income rule and the red bracket are hidden at ≤900px (they are too small to read there), so the note under the bars states the gap in the bracket's own words — "−$4,735,089 paid from savings." in ledger red, or "Income covers spending, with $X left over." when there is no gap. Without it the phone showed two bars of similar length and no relationship between them.
- **The bars read on touch.** A coarse pointer gets a 44px row and a non-destructive first tap: it reads the segment out ("… · tap again to open") and only a second tap on the same one navigates. The ledger rows are the equivalent full-size control.
- **The heading is the fund.** `General Fund`, not `General Fund: money in, money out` — the page shows both sides, so the second half described its own layout. Under it sits the site's own status stamp (`2027: revised proposal, not adopted`, linked to its definition) as the page's status line: it carries the year itself, so there is no separate subhead beside it. The comparison year is still named in each figure's change line and in the view bar, and the tab title keeps `General Fund: 2027 Revised`.
- **The controls start collapsed** (57px pinned instead of 200px), using the compact bar the site already has on phones: one line naming the view, opened by "Change view", closed again on scroll. The stamp moved out of the collapse into the header so it is never hidden behind a tap.
- **Section headings are 23px serif on this page** rather than 14px capitals, so a rail item lands on something that looks like what it promised. The site's small-capital label stays for the sub-headings inside a section (`Money in`, `Money out`).
- **The bars read out and open.** Each segment is a button: hover shows name, amount and share in an ink chip (placed under the pointer so it never covers the In bar over an Out segment); a click opens what the segment stands for — a department page for money out, that source's history row in Income Sources for money in, the "Other n" disclosure for a folded group. Segments are out of the tab order and `aria-hidden`, like a pie slice: the ledger below is the keyboard path and the bar keeps one summary description.
- **"What moved"** names the largest line on the spending side with its share of the change — Public Safety ▲ $3.2M, 65% of the $5.0M more spending. The income side is not repeated here: it is a tax, and it is told properly in the row above.
- **"What it costs you" carries every tax tile, not just the property tax** (`taxTiles()` returns both). In 2027 the property rate holds but the earned income rate rises 1.10% → 1.30% (+0.20 pts, +18.2%) — a line on a resident's bill, and not something to file under "what moved" in the budget.
- **The What changed panel carries an Income change tile** on the merged page. With no Show switch, that panel is the only place income is totalled.

## Known limits of this build

- The old Income view still exists behind `?merged=0`; nothing was deleted.
- `Income Sources` now renders with spending selected, so its own "Show" affordances are gone there — it is a money-in detail list under the merged block.
- The `--cat-other` contrast trap and the other audit findings are untouched; this branch is about the view, not a cleanup.
- The ink ramp's palest step is about 2.5:1 against the page in light mode (2.6:1 in dark). Segments adjoin through paper rules, the list is the key, and every segment reads its value on hover, so this is a deliberate trade-off, not an oversight.
- `docs/REFERENCE.md` has not been updated; if this lands, it needs the `.mv-*` selectors and the `MERGED` switch in the same commit.
