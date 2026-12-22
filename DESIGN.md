---
name: Lancaster, PA Budget Dashboard
description: The city's budget book, set properly online: open ruled sections, a contents rail with the page's own outline, and money colors (paper, ink, banknote green, ledger red).
colors:
  paper: "#fcfcfa"
  ink: "#1a1d1b"
  ink-muted: "#4a524d"
  banknote-green: "#1d5a3a"
  ledger-red: "#a12626"
  ink-gray: "#5f6862"
  hairline: "#d3d8d2"
  track: "#e6e9e4"
  hover-wash: "#eceee9"
  footer-ink: "#14201a"
  cat-ink: "#1a1d1b"
  cat-sage: "#6b7770"
  cat-olive-gold: "#8a7a2c"
  cat-stone: "#938f80"
  cat-steel: "#5f7f8f"
  cat-slate: "#4d6b86"
  cat-umber: "#8a5a44"
  cat-deep-ink: "#3b4a42"
  dark-paper: "#101512"
  dark-ink: "#eef1ec"
  dark-green: "#7fc99b"
  dark-red: "#ef7b6f"
typography:
  display:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "56px"
    fontWeight: 700
    lineHeight: 1.04
    letterSpacing: "-0.01em"
  deck:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "26px"
    fontWeight: 600
    lineHeight: "32px"
  figure:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "44px"
    fontWeight: 700
    lineHeight: "48px"
  headline:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "52px"
    fontWeight: 700
    lineHeight: "56px"
  section:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "23px"
    fontWeight: 600
    lineHeight: 1.24
  wordmark:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "24px"
    fontWeight: 700
    lineHeight: 1.1
  title:
    fontFamily: "Source Serif 4, Georgia, Times New Roman, serif"
    fontSize: "22px"
    fontWeight: 600
    lineHeight: "30px"
  body:
    fontFamily: "Source Sans 3, ui-sans-serif, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
  table:
    fontFamily: "Source Sans 3, ui-sans-serif, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 400
    lineHeight: "20px"
  label:
    fontFamily: "Source Sans 3, ui-sans-serif, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 600
    lineHeight: "20px"
    letterSpacing: "0.16em"
rounded:
  square: "0px"
  control: "2px"
spacing:
  xs: "8px"
  sm: "16px"
  md: "24px"
  lg: "48px"
  section: "56px"
components:
  button-outline:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "8px 16px"
  button-outline-hover:
    backgroundColor: "{colors.hover-wash}"
  button-primary:
    backgroundColor: "{colors.banknote-green}"
    textColor: "#ffffff"
    rounded: "{rounded.control}"
    padding: "8px 16px"
  tab-selected:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    height: "40px"
    padding: "0 14px"
  select-field:
    backgroundColor: "#ffffff"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    height: "40px"
    padding: "8px 36px 8px 12px"
  status-stamp:
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "2px 10px"
---

# Design System: Lancaster, PA Budget Dashboard

## Overview

**Creative North Star: "The Printed Budget Book"**

The site is the city's budget book, set properly: open sections divided by rules rather than boxes, a contents rail on the left, running section labels, and figures set in a serif the way a ledger prints them. Color is money color: paper, ink, banknote green for the figure you are reading, ledger red only for shortfalls. Nothing floats; nothing is carded.

Density is that of a reference book: hairline-ruled rows, tabular figures, text capped at about 70 characters a line (the user's choice on 2026-12-07, reversing the full-column text chosen on 2026-11-20: at 1440px a note ran 140–160 characters and the eye lost its place). Voice is plain and sober. On the home page the total sits under the title, and a serif deck sentence directly beneath it says what changed (the user's choice, 2026-11-21): the year and figure, the total, the change against the comparison, then what pays for the gap or draw ("It's paid for by drawing $4.7M from the Reserve Fund…"). A year whose reports print totals only (the County's 2027 proposal) gets the same sentence from its totals, so both governments open the same way; then the charts and tables. The Reserve Fund page uses the same order.

Reading level (owner, 2026-12-14): lead lines and the notes above a chart aim for grade 6 or below, method and legal text for grade 8 or below, and no sentence runs past 25 words. These are targets, not a build gate: proper names, the books' own figure words and quoted law stay as they are.

The previous look (blue and amber boxed cards matched to another site) is retired; none of its rules carry over.

**Key Characteristics:**
- Sections are open and separated by a 3px double ink rule, never boxed. The one box on the page is the filter bar, which is a control rather than a section: a 1px hairline frame with square corners, firming to the strong border while it is pinned.
- Controls are square-ish (2px), 1px ink outline; selected tabs invert to ink on paper.
- Lists and tables are hairline-ruled rows with a 1px or 2px ink head rule.
- Serif for headlines and figures, sans for labels, tables and prose; all numerals tabular.
- Light by default, dark follows the device or the header toggle; both are tuned for contrast.

## Colors

Every token's light and dark value, and which rules and charts use it, is listed in [docs/REFERENCE.md](docs/REFERENCE.md#3-webstylescss).

A restrained money palette: near-white paper, green-black ink, one green, one red, and gray for comparison.

### Primary
- **Banknote Green** (#1d5a3a; dark theme #7fc99b): the selected figure, the reserve or fund-balance total, selected bars and the selected state (current rail page, selected underline tab), income wherever a chart draws it beside spending, primary buttons, links in running prose, the focus ring. Section labels, department names, crumbs and ledger links are ink, not green. Fill and text versions are the same value here (7.4:1 on paper).

### Secondary
- **Ledger Red** (#a12626; dark #ef7b6f): a fall, a shortfall, and any negative number, always paired with a minus sign or a ▼ (7.0:1).

### Neutral
- **Paper** (#fcfcfa; dark #101512): page ground and header.
- **Ink** (#1a1d1b; dark #eef1ec): text, rules, control outlines, selected-tab fill.
- **Ink Muted** (#4a524d; dark #a9b4ac): secondary text, notes, comparison labels (7.6:1).
- **Ink Gray** (#5f6862; dark #8b968e): the comparison figure, at least 3:1 on paper and on the bar track; differs from green in lightness as well as hue and is drawn thinner (12px track versus 18px) at 65% opacity.
- **Hairline** (#d3d8d2) and **Track** (#e6e9e4): row dividers and empty bar tracks. **Hover Wash** (#eceee9; green at 6% for row hover).
- **Footer Ink** (#14201a): the only dark slab in light theme.
- **Category set**, for chart series, legends and the side pies (the category breakdown is a ruled table, not a pie): ink, sage (#6b7770), olive gold (#8a7a2c), stone (#938f80, 3.15:1 on paper; dark #b8b09a), steel (#5f7f8f), slate (#4d6b86), umber (#8a5a44), deep ink (#3b4a42). Slate is also spending wherever a chart draws it beside income. On a one-line trend, ink marks Proposed (a hollow diamond) and Revised is drawn in the selected green. Rows past the set share `--cat-other` (#888f89, 3.2:1 on paper; dark #66746b, 3.8:1).

### Named Rules
**The Money Colors Rule.** Green means the figure being read: selected bars, the selected state, a chart's one line. Where a chart draws income and spending together, green is always income and slate is always spending (owner, 2026-12-22): Totals by Year, the fund chart and the Budget Projection. The Overview's Income and spending bars are the exception: both use the ink ramp. Red means a shortfall; gray means the thing compared against. Labels, names and crumbs are ink. A change is colored by its sign and by nothing else: a rise is green with a ▲ and a plus, a fall is ledger red with a ▼ and a minus, in every table and on every page, so the same direction never prints in two colors. The sign and the arrow carry the same message as the color, so the color is never the only mark.
**The Contrast Rule.** Body text 4.5:1 and non-text (chart marks, focus ring, borders that identify a control, category colors) 3:1, in both themes; every pair in `:root` and its dark blocks is checked (2026-11-22: all pass; changed that day: dark border-strong #55645b to #6d7d73, light cat-stone #b8b09a to #938f80, dark select chevron drawn in Ink Muted).
**The Never-Color-Alone Rule.** Every color distinction also carries a second cue: a sign, an arrow, line dash, hollow diamond versus solid dot marker, or bar thickness.
**The Tokens-In-:root Rule.** All colors live in the `:root` blocks of styles.css (light, dark explicit, dark by device); charts read them from there.

## Typography

**Display Font:** Source Serif 4 (Georgia, Times New Roman, serif)
**Body Font:** Source Sans 3 (system sans fallbacks)

**Character:** A bookish serif carries headlines and every headline number; a clear humanist sans carries labels, tables and prose. Both share one superfamily lineage, so the pairing reads as one printed page.

### Hierarchy
- **Display** (700, 56px, 1.04, -0.01em): page headline. Steps to 44px under 1024px and 32px on phones.
- **Deck** (serif, ink): the sentence saying what changed, set directly under the figures. On the Overview and on a page that shows both sides (`.mv-deck`) it is 17–21px by width, 1.4 line height, at most 74ch; elsewhere (`.deck`) it is 600, 26px, 32px.
- **Figure** (700 serif): the income and spending pair on the Overview and on department pages (`.mv-fig`) is ink, 29–45px by width, up to 36px in a phone's half column; the reserve or fund-balance figure (`.big-total`) is banknote green, 44px on 48px. A department's name is set at the page-headline size.
- **Section heading** (600, 23px, 1.24, serif, set as written): the h2 that opens each ruled section, the one the contents rail lists, on every page (owner rule 2026-11-28 on the Overview, every page from 2026-12-06): a rail jump visibly arrives at a heading.
- **Wordmark** (700, 24px serif; 21px in the rail).
- **Title** (600, 22px, 30px): list-row names such as department and bureau.
- **Stat** (700 serif): tile values, 34px on What changed, smaller in the Overview's narrower column and 22px on phones.
- **Body** (400, 16px, 1.5): prose, capped at 70ch.
- **Table** (400, 14px, 20px; 13px on phones): rows, with right-aligned tabular numbers; headers 600 with a 2px ink rule. Ledger department names are 18px/26px serif 600, in the Overview's Income and Spending lists too (no underline until hover: the row is the target).
- **Label** (600, 14px, 0.16em, uppercase, ink): labels inside a section (a sub-table, a What changed tile head), never the section's own heading; the rail outline heading is 12px, 0.14em, muted.
- **Smallest size:** 12px for any text a reader is meant to read, on every screen, chart labels and calendar tags included (owner, 2026-12-22). Only symbols (▲, ▼, ≠) go smaller.

### Named Rules
**The Serif Figures Rule.** Headline numbers are serif and bold; table numbers are sans, tabular, right-aligned.
**The Balanced Headline Rule.** Headings wrap balanced, paragraphs wrap pretty, and amounts never split across lines. The What changed sentences (`.wc-lede`, `.wc-lede-sm`) are paragraphs, not headings: they wrap pretty and stop at the reading measure, on the home page and on every department and bureau page alike.

**The Reading Measure Rule.** Prose stops at 70ch (owner, 2026-12-07): a note, a lede, a hint, a definition or a list of facts holds the measure even where the tables and charts beside and under it run the full column. Anything with its own narrower or wider measure keeps it — the 62ch short lede, the 74ch deck sentence. Layout rows never take the cap: a row whose label sits left and whose amount sits at the right edge (the "All spending" line, the tax table's heading row) stays full width. The selector lists prose classes explicitly; a new block of prose is added to it rather than inheriting the cap by accident. **A capped paragraph that must fill a form row is a grid item spanning every column, never a flex item with a percentage basis** (`flex: 1 1 100%`): the cap clamps the basis, so the item shrinks to the measure and the fields wrap up beside it (the tax form's two-values intro sat beside "Taxes to include" and the assessed-value boxes until the form became a grid).

## Layout

On wide screens (1100px and up) the masthead becomes a sticky 260px contents rail on the left (`--rail-w`; the wordmark drops to 21px so "Lancaster, PA Budget Dashboard" still sets on two lines in the 194px of rail interior left once the scrollbar gutter is reserved) (name, Overview / What changed / Tax Calculator / New Prison (County only) / Budget Projection (County only) / The Budget Calendar / Capital Plan (City only) / Home Rule (City only) / Funds and terms / About the data, then search and theme; the Reserve Fund is reached from the Fund list). An entry shows only where the government has that page, and a new one needs the owner's yes. The rail is closed by a 3px double ink rule; the main column is at most 1360px with 64px side padding and 48px top. Under the active page only, the rail nests that page's trail and an "On this page" outline, folded closed until opened (owner, 2026-12-22). Below 1100px the rail becomes a top bar whose sections wrap onto a second row when they need it. On phones (767px and narrower) they are one row that swipes sideways, with a faded right edge and the current page's entry scrolled into view (owner, 2026-12-22): three wrapped rows pushed the opening sentence off the first screen. On phones the outline becomes a collapsed "On this page" details block under the page heading. Breakpoints: 1100, 1023, 767, 420, 339px.

Rhythm: 8px base; 16px gaps; 24px between grid items; 56px between sections (40px on phones). The Overview is a quick view of this year's budget (owner, 2026-12-21). It leads with the verdict, in this order on every government: the figures and the deck, then "What it costs you" where a rate lands on a resident's bill, then What changed with Totals by Year beside it in a two-column grid (never split; it stacks What changed first under 1024px), then Income and spending, income and spending by fund where there is more than one (owner, 2026-12-22), a short Staff summary, and More detail, a list of links. A section stays only if it helps explain this year's budget. Background and full tables get pages of their own, linked under More detail and in a More detail group indented under Overview in the left menu (owner, 2026-12-22), never as main menu entries: Staff, Debt and pensions, Funds, Income sources, Departments (the County), Spending through the year (the City) and Per resident, each only where the government has the data. About is its own page (#/about) with readable book names linking to the PDFs; from 1280px its sections sit two to a row in a grid, with the known-problems list and the downloads spanning the full width (a grid, not CSS columns, so opening the list does not reflow the page). Department and bureau pages open What changed with the same serif section heading as home ("What changed in 2027"), the 17px headline sentence, then a short bulleted summary (`.wc-sum`, 16px body, muted markers, a bold run-in label per item: Budgeted positions, Largest increases and decreases, Moved into / out of the General Fund) at full column width; its amounts are quiet dotted links. The government's hand-written notes for the page (a department or bureau row in `change_notes.csv`) join that list, and a report that prints department totals only carries the same panel built from its printed department rows — with **Change by bureau** where a book year has line changes. Notes that explain a figure (the "stands out" note under Totals by Year and on What changed, the Reserve Fund page's note on why General Fund income is higher than its Revenues line, which sits directly under that table) are plain 14–17px paragraphs at full column width with a bold run-in label where they have one: no box, no side stripe. On What changed, the Positions section opens with its tables and their notes, then the budgeted count in body text (bold run-in label) and the explanation in muted 14px notes; "How this is counted" lands on the count. Department and bureau pages carry a Staff section (budgeted positions and salaries by year) after the category table and before the line items; the order is What changed, the flow where there is one, Compare, the bureau list, the breakdown, Staff, Line items, then the Audit report on a City bureau page. Department and bureau lists run as hairline rows, two columns from 1024px. A department that both takes in and spends (the City's Public Safety, Community Planning & Economic Development and Public Works; every County department) opens with the home's INCOME / SPENDING spread and its one-sentence deck instead of a single total, then the Income and spending panel at the department's scope; there is no side switch anywhere (owner, 2026-12-03), the bureau cards yield to the flow's spending ledger, and the line table holds both sides under **All · Spending · Income** chips with a Kind column and a footer row per side (income and spending do not add up). Inside a panel, the chart or table comes before its explanation; at most one caption line sits above it. The panels that follow this order: Income Sources, Staff, Pensions, Per resident, What the City or County owes, Fund Balance and Debt by Year, Departments, Income and spending (the bars, then the scale note), Positions and What the revision changed on What changed, the Capital Plan, the Budget Projection and project panels, What the Audits Show, What the District Owes and Staff roles. The page head and the What changed verdict panels keep their prose first, and so does the Budget Projection's How the projection is made, whose figures sit in a fold under the assumptions they support. Phones reorder so the verdict comes first, then controls, then charts. Touch targets are 44px on phones, with invisible hit areas grown around quiet amount links.

The **What changed panels** (home and the top of the What changed page) summarise what the totals do not say, rather than repeating them. The tiles are the largest department spending **increase** and the largest department **cut** (each with its name linked to the page), then, where the book prints them, how the revision changed the proposal. The What changed page also carries the **tax** change and budgeted positions. On the Overview those two have no tile (owner, 2026-12-22): the tax change is in "What it costs you" and positions are in the Staff summary. The increase and the cut are one pair (`.wc-pair`): two equal columns, side by side at every width and on every page that draws them (owner, 2026-12-03), never the first tile's display size, and on one shared three-row grid so their figures stay on the same line when a narrow column wraps one heading to two lines. The display size belongs to a ledger that is not a pair (the Reserve Fund's balance change). Income gets no tile — the deck above already states it — and neither does the draw, which the deck describes. Under the tiles, the owner's hand-written change notes (`governments/<id>/notes/change_notes.csv`) use the same `.wc-sum` list as a department page: bold run-in label, full-column body text, a dotted source link, and a muted "(commentary)" where a note has no source. A tax note already carried by a tile or by "What it costs you" is not repeated in the list. No new component, no new colour: the bullets are the list's own.

## Elevation & Depth

Flat. Depth comes from rules and position, not shadow: a 3px double ink rule opens each section, hairlines divide rows, and the rail is set apart by a vertical double rule. Hover is a pale green wash. Two things float over content and carry a small shadow (`0 4px 12px rgba(0,0,0,.22)`): the jump-search results menu and the read-out chip on the Income and spending bars.

### Named Rules
**The No-Box Rule.** Sections, lists, tiles and notes are never framed cards with shadow or rounded corners. Group with a rule, not a container.
**The No-Repeat Rule.** A summary may not restate what the reader has just read (a department page prints its totals and their change once in the head and once in the deck; the What changed opening sentence and the Compare totals are left out there): the income total lives in the page head, not in a tile; on the Overview the tax change lives in "What it costs you", not in a tile; a tile's figure is not repeated as a bullet. Each fact appears once, where it is most useful. One exception: the deck may name a tax rise, because it is the verdict.

## Shapes

Square. Panels, rows, bars, tiles and swatches have 0 radius; controls, stamps and notices have a 2px radius with a 1px ink border. Focus is a 2px outline offset 2px. The only round shapes are the data-encoding markers on trend lines (Revised solid dot, Actual dots); Proposed is a rotated square. The jump-search menu is square too, with a 1px ink border.

## Components

### Buttons
- **Shape:** 2px radius, 600 weight 14px sans, padding 8px 16px, 40px tall (44px on phones).
- **Outline (default):** transparent, 1px ink border, ink text; hover fills with Hover Wash.
- **Primary:** banknote green fill with white text (dark theme: light green with near-black text); hover brightens 10%.

### Tabs and segmented controls
- **Style:** 40px tall, 1px ink border, buttons separated by 1px ink rules. Selected tab inverts to ink fill with paper text; hover is the green wash.
- **County pages (reviewed 2026-11-22, one level since 2026-12-02):** the same components with County wording: one level called Department — the 51 departments its budget book prints, with no group above them and no bureau below (the City keeps "Department" and "Bureau") — fund names in the Fund list, a status stamp that cites the adopting resolution, and a **Budget and Actual** section made of the ordinary ruled tables (fund totals, then General Fund income by source and spending by function as separate small tables). Audited Actual figures are links like any amount and carry the ≠ mark only where a reviewed known issue says the printed figure is wrong; no variance is drawn. The County adds no color, no card and no new component.
- **Entity switch (City / County / School):** three square tabs under the site name at the top of the rail, the same 40px (46px on phones) 1px-ink buttons as above, inverted when selected. They are links (`/city/`, `/county/`, `/school/`), not radio buttons, and have no color of their own: each government is told apart by its name, the tagline, the tabs and the running status line, never by a second accent.
- **Section tabs (Compare panel) and Jump links:** underline style: muted text, selected is ink with a 3px green underline.

### Inputs / Fields
- **Style:** 40px, white (dark: raised green-black) field, 1px ink border, 2px radius, 14px sans; selects carry an inline chevron. Labels sit above at 14px 500 muted.
- **Focus:** 2px green outline, 2px offset.

### Lists and tables
- **Rows:** top 1px ink rule, rows separated by 1px hairline, 22px vertical padding; hover washes green; the chevron nudges 3px right.
- **Tables:** 14px, 12px 16px cell padding, 2px ink head rule, sortable heads show an arrow; totals in a 600 footer.
- **Wide tables:** a table wider than its column scrolls inside its own box, never the page. While there is more to see, a muted line under it says "Scroll sideways to see every column." (`tableScrollHints()`, every page; owner, 2026-12-22). A table that fits shows no hint.
- **Year grids (Staff section):** the same table with 8px horizontal padding and headers stacked year over figure ("2027" / "Revised"), so up to nine year columns fit the column without scrolling. Sub-blocks inside a section use the 16px 700 sans sub-heading (`.wc-h3`), not a second label.
- **Printed and calculated totals:** a total the book prints is shown as printed, with no mark. A total the site adds up itself (no printed total covers exactly those lines) carries a quiet muted sans 14px "calculated" label: "(calculated)" after a figure in a sentence or header, on its own line under the amount in a table cell or bar label, and once in a column head when every figure in the column is calculated. Never colored.
- **Gap flag:** a printed total whose lines add up to something else by more than rounding keeps the printed figure and carries a ledger-red ≠ sign (half size beside the big total), with a muted 14px note, no box, starting with the same ≠: what the book prints, what its lines add up to, the difference, and the reviewed explanation. A page gives each note once, where the figure first appears; later copies carry the sign only. The red never appears without the sign and the words.
- **Department ledger:** a table under a 1px ink rule; the department name is an 18px serif ink link in a flush-left first column, whole rows are clickable with the green wash, the footer total has a 2px ink rule.
- **Side pie:** the Departments ledger, the bureau cards and the fund table carry a pie of each row's share to their right (200–280px, no legend, a 13px muted caption "Share of 2027 Revised spending by department"). The list is the key: each row's name starts with a 12px square swatch in its slice's category color, in list order; rows past `PIE_SLICES` share `--cat-other`. Slices are split by a 2px paper line, carry no labels, and open the row's page. No box around it. When the list and the pie don't both fit (flex wrap, so it follows the space the rail leaves), the pie moves above the list rather than squeezing the table's columns.
- **Category table:** the share column carries an inline square share bar (10px tall, track fill, banknote green bar) beside the percentage, on hairline-ruled rows; the bar is hidden on phones. Amounts are the links to the PDF page: ink, no underline, dotted underline on hover or focus.

### Navigation
- **Rail links:** 15px 600 ink, hairline-divided rows; current page has a 3px green left bar and green text. Beneath it, a 1px hairline-ruled outline: a trail and an "On this page" list in 14px 500 ink; the current page is a green bar with bold text, the section in view is bold and underlined. On narrow screens the same links run as a row with a 3px green bottom bar.
- **Breadcrumbs:** 14px, ink links separated by a chevron, current page in ink 600.
- **Theme toggle:** an outline button with a drawn 18px SVG icon (moon while light, sun while dark) and a Dark/Light word, icon only on phones.
- **Phone header:** the wordmark on its own line, then the City / County / School switch with two 44px icon buttons beside it: search (a drawn magnifier; it opens the jump search in place under the sections, inverted while open) and the theme toggle. Income and Spending sit side by side under the stamp, split by a hairline, and the deck follows them directly; the Next line, the fund's note and the line saying what the site is move under the deck, so the opening sentence reaches the first screen (owner, 2026-12-22).

### Funds and terms, and the page running head
- **Running head.** Every page heading is preceded by the entity's full name ("City of Lancaster, Pennsylvania", "County of Lancaster, Pennsylvania", from the government's `name` in `governments/<id>/government.yaml`) in 18px Source Serif semibold sentence case, banknote green: a printed book's running head, not a tracked-caps eyebrow chip (the detector rightly calls that an AI-hero signature). The heading is described by it for screen readers. The document title is "{page} · {entity short_name}" on every route: the page first so two of the site's tabs differ where a narrow tab cuts the tail, the entity last, and the site's name left to the wordmark.
- **Funds and terms** (`#/terms`, `#/county/terms`) is the book's key: a Funds section (a ruled table: fund, what pays for it in plain words, what it is; the General Fund is labelled just "General Fund", and the tax link lives in the text; stacked per fund on phones) and a Figure words section (serif term, then its meaning: Actual, Projected, Proposed, Revised, Adopted and Amended, Projection, Income, calculated, and what is not shown). The "What do these mean?" panel under the controls carries the same words (one copy, shared in code) and ends with a link into it, the status stamp is a link to its word, and About points to it.

### Budget calendar timeline (the three Budget Calendar pages)
- **Purpose.** `/<route>/budget-calendar` draws each government's budget calendar as a year strip over a step list (the owner's pick C, "Today's position", 2026-12-14). It leads with what a reader asks: has this happened, and what is next. No photos or clip art.
- **Order.** The panel's one-sentence lead; one "Next:" sentence (a `--cal-next` tag, the step's title as a link, its timing and source: the same step and words as the Overview's Next line); the strip; the key; the step list.
- **Strip.** A column per month from the first step's month (12, or 13 when a month comes round again), a 2px ink rule under small ink-inverted month labels (12px 700 uppercase; empty months are narrow and muted; the budget year's first month carries a thin ring), one chip per step, and a last dashed column, "No fixed month", for steps tied to another step. A chip is a numbered square in the colour of the first name in the step's `who`, then the step's `short` title (12.5px 600, six words or fewer); a deadline chip has the 3px green rule. Today is a dashed 2px ink line with a small "Today" tab inside the current month's column (the reader's clock, read as `calNextIndex()` reads it). The next step is outlined 2px in `--cal-next` on `--cal-next-tint` and flagged NEXT; a step whose one-cycle date has passed, or that is Done, has a muted title and is flagged DATE PASSED or DONE; its number keeps full contrast. Chips link to their step in the list.
- **Who acts.** Three tokens, `--who-exec` (an official or office that proposes, prepares or reports: umber), `--who-board` (the body that votes: slate) and `--who-public` (residents: olive gold, darker than `--cat-3` in light so the numbers keep 4.5:1). Each government's file maps its names to them (`actors`); a name left out is drawn in `--muted`. The names are always in text beside the colour; colour never carries meaning alone. No orange, and no red (ledger red stays for shortfalls).
- **Phones and narrow columns.** The strip is drawn by its container, not the screen: below 960px of column it turns vertical, one labelled row per month (empty months drop out), with a dashed "Today, <month> <day>" divider inside the current month and the no-month steps in a last row. Nothing scrolls sideways at 375px.
- **List.** Each step is a ruled row: timing and tags (Next, Done, Date passed, the green Deadline label) with its section as a muted, dotted-underlined § link on the left; on the right a serif 18px title with its number square and square 1px-ink who tags, one plain 16px line (`plain`, 15 words or fewer: who does what by when), and the rules text folded under "What the rules say" (15px, a hairline on its left). The next step's fold is open. A Done step's sentence and its source stay visible. What happens if a deadline is missed is ink text with a bold run-in ("If it is missed:"), not ledger red: a consequence, not a shortfall. A step with no `plain` line shows its rules text open.
- **Deadline.** A date the rules set carries a 3px green rule (`--cal-deadline`) and a green-filled "Deadline" label. This is the one use of green as a status rather than the figure being read, always paired with the word.
- **Prose sections** under it use the ordinary ruled panels, hairline lists, a ruled two-column example (serif tabular figures) and a serif italic quotation with no box or side stripe. The Home Rule page's 6% panel puts one lead sentence, then the anatomy bars, then the test table (all three, in that order), before its explanation.
- **Print.** The page prints in the light tokens without the rail; the folded rules text is opened for printing; "Next", "Date passed" and today's mark are left off (they mean nothing on paper read later); steps do not split across pages.

### Tax revenue limit flag (Home Rule § 8.08)
- **Over the limit.** A 1px ink rule, then a bold 17px line with a ▲ sign: "Exceeds the 6% tax revenue limit"; under it, 15px ink: "Needs a Council waiver vote, majority of the whole Council plus one (§ 8.08)" (an adopted budget's own `limit_note` in its place), the change from the year before and a "How this is worked out" link; a § 13.14 note in 14px muted where it may apply. Ink, not ledger red: a legal threshold passed is not a shortfall, and the word and the sign say it, never color alone. No box, no fill.
- **Within it.** One muted 15px line ("2026 budget: within the 6% tax revenue limit, +5.1% from 2025 Projected"). Calm: no green, no check mark.
- **Where.** Under the What changed tiles (home panel and page), under the total on an earlier year's Income view, and as a ruled table on How the City budget is made (stacked labelled rows on phones). Existing tokens only (`--fg`, `--muted`, `--border`).

### Status stamp and notices
- A 1px ink bordered stamp in uppercase 13px with 0.08em tracking labels the figure status and links to that word on Funds and terms (no underline until hover); it is the first thing inside the opened controls on every page (the Reserve Fund and department pages included; no page prints a second stamp in its header). The controls are one component everywhere (`controlsWrap()`): a **compact bar at every width**, folded by default, that names only the selections (a muted "Comparing:" label, then e.g. "2027 Revised · 2026 Projected · General Fund") with a 13px uppercase CHANGE VIEW cue and a rotating chevron at its right. Tapping it opens the fields; it folds again on a scroll, on Escape, or as soon as a choice is made in it (`foldControls()`). Opened, it holds the stamp, then a `<fieldset>` named "View" holding Budget year, Compare with and Fund (square 1px-ink selects, each with a visible `<label for>` above it in 14px 500 muted Source Sans 3), then the "What do these mean?" toggle (from 1024px it ends the row, level with the selects; narrower it sits under them). **One view per page** (owner, 2026-12-03): there is no Spending / Income switch; a page shows both sides together where it has both, and the side it has where it has one. Desktop: one row (selects 170–260px wide).
- **Pinned controls** (owner, 2026-11-27): the whole controls bar is `position: sticky` at the top of the main column on every page that has controls, so the view can be changed from anywhere on the page; it never covers the contents rail. The bar is opaque paper (`--bg`, both themes) in a 1px `--border` frame with square corners at every width, in the flow and while pinned; once pinned (`.is-stuck`) the frame firms to `--border-strong`; no shadow. Its pinned height is measured into `--pin-h` (`pinControls()`), and `html { scroll-padding-top: var(--pin-h) }` keeps "On this page" jumps and keyboard focus below it. Folded, the City home's bar is 62px at 1440px and 68px at 375px (measured 2026-12-04). Phones (767px and narrower): opened, a compact form, two controls to a row (Budget year | Compare with, then Fund), 12px labels, 44px targets; field notes are kept for screen readers only. Printing, the bar is static and unframed.
- **"What do these mean?"** is one explainer for the figures and the funds. The toggle is a quiet 14px 600 ink button with the `.org-about` chevron (right when closed, down when open), `aria-expanded` and `aria-controls`. It opens a panel the full width of the bar, laid over the page below (never pushing it), ruled like a section: a 1px ink rule above, the 3px double rule below, paper background, no box or shadow. Inside, two 13px tracked-caps labels, "Figures" and "Funds", each over a grid `repeat(auto-fit, minmax(16rem, 1fr))` of hairline-ruled definitions (three columns at 1440 and 1024px, two at 768px, one on phones). The figure in Budget year carries a 1px-ink "shown" tag, the one in Compare with "comparing", the chosen fund "selected"; those items are bold with a 3px banknote-green left rule, so colour is never the only cue. The panel is capped at 60% of the window and scrolls inside; Escape, the toggle, a click outside or tabbing out close it (Escape returns focus to the toggle). It opens with a 160ms top-down reveal, none under reduced motion. A change keeps focus where it was and is announced once in the polite live region `#view-status`. Year-and-figure lists group by year (`<optgroup>`) and name every option in full ("2026 Amended"); the figure already chosen as Budget year stays listed in Compare with, disabled, with the reason in its name. Notices are 1px ink bordered, 2px radius, muted text.

### Charts (Chart.js)
- Colors come from the tokens. Selected is green, comparison ink gray and thinner; with income and spending on one chart, income is green and spending slate; Actual is a solid line and Projected dashed; Proposed is a hollow diamond and Revised a solid green dot joined to the last Projected point by a dashed line; where a government's newest figure is the proposal rather than a revised one (the County), the proposal itself gets that dashed join, so every government's Over time ends the same way; the line chart's axis starts above zero and says so beneath the chart; the city's projection years (2028–2029) follow the newest year as a thin ink-gray dotted line with hollow points, continuing from the Revised point, over a quiet shaded band labelled "Projection" at its foot, with muted year labels; in tables they are muted italic rows or columns labelled "Projection". On a one-line trend a projection is never green (not the figure being read); on a chart with both sides each line keeps its own color through the projection years, and the dots, the hollow points and the band mark them as tentative. A projection is never red (not a warning), and a short muted note under the chart gives the city's assumptions; bars have 0 radius; diverging change bars are neutral deep ink; tooltips use paper with a hairline. Animation is 300ms and off under reduced motion.

### The three places the arithmetic is shown (the tax table's sums, the 6% limit, positions moved)
- **They are set, not charted.** All three are HTML and CSS in the site's own type and rules — no canvas, no Chart.js — so every figure and every caption is real text in the DOM (a screen reader reads "$100,000 ÷ 1,000 × 12.64 mills = $1,264"), every mark that matters can be its own link, and the hatching is a mark rather than a plot. Their text equivalents are the page's own: the tax table IS the tax arithmetic, set as a table; the Home Rule table sits under the limit bars; and the moved-between-funds cards sit under the arrow lines.
- **The tax table as sums** (Tax Calculator, "This year and next year"): each amount cell writes its bill out as the sum it is — the value over its own caption ("2026 value"), the operator, the rate over "mills" or "rate" (a link to the page that prints it), then the bill over "tax a year (calculated)". Terms are a serif 19px number over a 12px tracked-caps caption, flush right in their column; next year's bill is banknote green, the change sits in its own column (green up, ledger red down), and the totals close on a 3px double rule with the calculated tag. Each rate sits beside the value it applies to, so no rate ever crosses a valuation base (the School's 2026–27 rate stays on the 2026 value). Below 767px the year label stacks over a left-aligned sum, wrapping only between terms. The table is its own text equivalent and its own print copy: nothing in it depends on CSS to be read.
- **The 6% limit as anatomy bars**: one bar per budget from $0 — the year before in `--cmp`, the growth the limit allows in `--sel`, then the part over the limit in ink hatching (a threshold passed is not a shortfall, so never ledger red) or the room left as a 1px green outline, with a 2px ink tick where the limit falls. The dollars are in the header, the limit and the room or excess under the bar, the status in words. The bars start at $0 and say so; the table underneath is untouched.
- **Positions moved as arrow lines**: a ruled row per move, three columns — from-fund in 15px 600 ink, the count in serif 20px above a 2px ink arrow with the work's name under it, to-fund in green 700 — closed by the total on a 2px ink rule, with the sum written out ("11.25 + 4.3 + 2.2"). A move with no positions is a dashed arrow with dollars on it. The three columns hold at 375px with smaller type.
- **Colour never carries a fact.** Every status is a word (`Within`, "▲ Exceeds: needs a waiver"), every count and dollar is text, and the bars, the hatching and the ticks are `aria-hidden`.

### Income and spending (the Overview)

- One ink ramp for both bars: five steps, largest share strongest, mixed toward `--mv-rest` (near paper, never `--bg`) so the palest step stays a mark in both themes (3.8:1 light, 7.0:1 dark). Red is the only colour in the block and means the shortfall.
- Both totals are ink. In this block neither side of one account is "the selected figure", so neither claims the accent. This covers the page-head totals and these two bars only; charts that draw both sides follow the Money Colors Rule.
- Both bars share one axis that ends on its last labelled tick (a multiple of the 20M step). The income total is a dashed rule across both rows; the deficit is a bracket whose caption is the reserve-draw sentence, and the bar's label carries the same sentence because the bracket is decorative.
- Segments are buttons out of the tab order, with one `role="img"` label per bar and the ledger beneath as the keyboard path — the contract a pie slice has. Hover or focus reads out name · amount · share in a chip under the pointer; a click opens the thing the segment stands for; a coarse pointer's first tap only reads, and a second tap on the same segment opens it.
- "What it costs you" is a section with a heading, not a labelled div, so it reaches the contents rail. Every cost the product has for that figure is listed, at one link, and the cost is stated in dollars per $1,000 — "$2.00 more per $1,000 of earned income", "$0.29 more per $1,000 of assessed value" — at the block's largest type, bigger than its own heading, with the rate step as the note. A rate that lands on a resident's bill is never filed under "What changed".
- `2027: REVISED PROPOSAL, NOT ADOPTED` is the page's status line under the `h1`, linked to its definition; the comparison year lives in the change lines, the view bar and the tab title.
- On a phone the heading block comes before the view bar, and a ledger row keeps its change and percent on one line under the amount. The dashed income rule and the bracket are hidden there, so the sentence under the bars carries the gap in the bracket's own words; a day's phone view without it read as two bars of similar length.
- The deck is the "What changed" sentence, not the accounting identity: what the year does to the fund, what it does to a resident's bill (the rate rise, named), and what pays for it. It is written once — the block below keeps its tiles but not its opening paragraph.
- The view bar's comparison survives a figure change: the two halves of the pair swap rather than the comparison resetting to a default the reader never chose.
- One vocabulary: the section, the spread's labels, the bars, the ledgers and the deck all say income and spending, never money in / money out as well. Totals by Year is the one exception (owner, 2026-12-22): its two lines and its Show values columns are labelled Money in and Money out. A tax change is stated in one unit (points), with the rate step as the note under it.
- A ledger row is the target, not the text in it: the name link's overlay covers the whole row (44px minimum), and the amount's source link sits above it so both remain reachable. The sort control sits beside the list's heading, never inside it.
- The bars name their segments rather than one of them: `fitBarLabels()` writes the names in after layout, left to right, whole words, at most two lines, until one no longer fits — so the largest segment always says what it is and the bar stops being anonymous at rest, without a caption under it on a phone. A segment keeps its share only when name and share both fit: the share is the first thing dropped.
- The five largest groups carry the ink ramp and the names; every group after them is its own segment in the rest tone, alternating two tones, so a County bar of 28 departments reads as a strip of many rather than one "Other" block — and each small segment still answers for itself on hover and opens its own page. The ledger beneath keeps the fold (five rows and "Show the 23 other departments"), because a list is where the fold belongs. Each ledger sorts by amount or by change while its swatches keep the bar's colours, and the ledgers themselves are the bars' text equivalent — they sit directly under the marks, so a separate "read as numbers" list would only print the same rows twice.

## Do's and Don'ts

### Do:
- **Do** open every section with the 3px double ink rule and a serif heading, set as written.
- **Do** pair every red figure with a minus sign and every change with an arrow.
- **Do** reserve green for the figure being read (selected bars, selected state) and for income drawn beside spending.
- **Do** keep comparison figures in ink gray, thinner than the selected green.
- **Do** keep the amount itself as the link to its PDF page, quiet until hovered.
- **Do** keep colors in the `:root` blocks and retune dark tokens whenever a light one changes.
- **Do** respect reduced motion and keep 44px touch targets on phones.

### Don't:
- **Don't** wrap sections, tiles or list rows in boxed, rounded, shadowed cards.
- **Don't** use orange or amber anywhere; keep category colors away from the green and red.
- **Don't** color a change by anything but its sign, or without its sign and arrow: a rise is green with ▲ and a plus, a fall is ledger red with ▼ and a minus.
- **Don't** show "p. N" text next to figures.
- **Don't** show Adopted and Amended for the same year, or draw either on the multi-year charts: the charts keep one kind of figure per year, and the year's budget as passed is one selectable figure, Amended where the books print it, otherwise Adopted (owner, 2026-11-27). County exception: its figures are labelled "Budget", and the newest year's status line may say "adopted Dec 24, 2025 (Resolution 79 of 2025)" because that is the County's own record, not a label on the figures.
