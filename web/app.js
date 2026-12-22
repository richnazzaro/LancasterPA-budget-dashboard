/* Budget Explorer: plain JS, no build step. Entity name, title and data paths come from config.json;
 * brand and chart colors (light and dark) come from the CSS variables in styles.css. Data: <paths.data>budget.json (scripts/build_dataset.py).
 * Routes: real paths under each government's manifest `route` (/ alone = the default government's overview). Every
 * address has its own copy of index.html on disk (scripts/build_pages.py), since GitHub Pages has no server rules;
 * old #/… addresses are moved to their path at start-up (oldHashPath).
 *   /<route>/                                 all departments
 *   /<route>/department/<dept>                one department
 *   /<route>/department/<dept>/bureau/<unit>  one bureau (org-chart unit)
 *   /<route>/changes                          what changed in the newest year (changes.json, scripts/changes.py)
 *   /<route>/terms                            funds and terms: which funds are tax-funded, what each figure word means
 *   /<route>/budget-calendar                  how the budget is made (features.budget_calendar)
 *   /<route>/home-rule                        what the rules require of it (calendar.yaml `home_rule`)
 *   /<route>/fund-balance                     a form's Fund Balance and what it owes (manifest fund_balance_page)
 * Departments and bureaus follow the city's 2027 org chart (budget.json `org` block, built by
 * scripts/org_structure.py): every line's org code maps to one unit, and each unit to one department.
 * Older bureau links (/<route>/department/<dept>/bureau/<fund--printed group>) redirect to the unit.
 * Shared query: y=year m=measure c=compare k=revenue f=fund. The Budget year select sets y and m together (e.g.
 * y=2026&m=amended); Compare with sets c (<year>-<measure>, e.g. c=2026-projected, or c=none). Addresses made before the
 * selects (…?y=2027&m=proposed&c=2026-projected) use the same parameters, so they still open the same view.
 * Projections (budget.json `projection`, the city's multi-year projections book): years after the newest year, drawn
 * at the end of the multi-year charts and tables as "Projection". They are not in D.series, so they are never a
 * selectable year and never reach the headline, deck or What changed; series(k) and rows(k) still read them.
 */
(() => {
  'use strict';

  const LABEL = { proposed: 'Proposed', revised: 'Revised', projected: 'Projected', actual: 'Actual', budget: 'Budget', budgeted: 'Budgeted', projection: 'Projection', adopted: 'Adopted', amended: 'Amended' };
  // The one kind of figure per year that the multi-year charts and tables draw (and the default figure of a year).
  const ORDER = ['actual', 'projected', 'budget', 'proposed', 'revised'];
  // Every figure a year can be picked as in Budget year / Compare with, newest first within a year. A year's budget as
  // passed (budget.json: Amended where the next book prints it, else Adopted; never both) is selectable but never charted.
  const PICK_ORDER = ['revised', 'proposed', 'actual', 'projected', 'budget', 'amended', 'adopted'];
  const STATUS = {
    proposed: 'Proposed, not adopted', revised: 'Revised proposal, not adopted',
    projected: 'Projected year-end estimate', actual: 'Actual spending', budget: 'Budget',
    adopted: 'Adopted budget', amended: 'Amended budget',
  };
  const CAT_ORDER = ['Salaries & Wages', 'Benefits', 'Operating', 'Equipment & Capital', 'Debt, Transfers & Allocations', 'Revenue', 'Uncoded'];
  // Colors are read from CSS variables at start-up (see loadTokens), so branding lives in styles.css.
  let PALETTE = [], OTHER_COLOR = '#777', SEL = '#41ffca', CMP = '#ffca41', INK = '#fff', MUTED = '#b3b3b3', GRID = '#262626', SURFACE = '#0d0d0d', BG = '#000', TRACK = '#222';
  let CFG = null, DEFAULT_FUND = '', BASE = null, ENT = '', SITE = '', GB = null; // BASE: web/data/manifest.json; ENT: the id of the government in view; CFG: its manifest entry plus the site's settings; GB: audited fund balances (fund_balance_gaap.json)
  let TAXR = null; // the tax estimate page's rates (manifest `site.tax_estimate.rates`, every government's)
  function loadTokens() {
    const cs = getComputedStyle(document.documentElement), v = (n, d) => cs.getPropertyValue(n).trim() || d;
    PALETTE = [1, 2, 3, 4, 5, 6, 7, 8].map((i) => v(`--cat-${i}`, '#888'));
    OTHER_COLOR = v('--cat-other', OTHER_COLOR); SEL = v('--sel', SEL); CMP = v('--cmp', CMP);
    INK = v('--fg', INK); MUTED = v('--muted', MUTED); GRID = v('--border', GRID); SURFACE = v('--card', SURFACE); BG = v('--bg', BG);
    TRACK = v('--proj-band', TRACK);
  }
  const PAGE_SIZE = 20; // line-item rows shown at a time (keeps department pages short)
  const PIE_SLICES = 7;

  let D = null, O = null; // O = D.org (departments, units, org code -> unit)
  let rowCache = new Map(), memberCache = new Map();
  // A government whose books give one plain "Budget" figure per year (display.measures has `budget`), worded "from the 2025 Budget"
  // with the fund named, rather than the staged proposed/revised/projected figures.
  const singleBudget = () => !!D?.rule?.budget;
  /* Every page lives under its government's route, a real path from the manifest (/<route>/, /<route>/changes, …); / alone
     is the default government's overview. Old #/… links are moved to their path once at start-up (oldHashPath). */
  const GOV = (id) => BASE.governments[id];
  const govIds = () => BASE.site.governments;
  const ehFor = (id, path = '') => `/${GOV(id).route}/${path}`;
  const eh = (path = '') => ehFor(ENT, path);
  // A manifest path (data/, pdfs/county/, data/tax_rates.json) from the site's root, so it works from any address's depth.
  const rootPath = (p) => (/^(\/|[a-z][a-z0-9+.-]*:)/i.test(p) ? p : `/${p}`);
  const fn = (f) => (CFG?.fund_label || {})[f] || f; // a fund as shown (mapping/funds.csv names, with government.yaml display.fund_names on top)
  /* What this government is and has, all from the manifest: its words (kinds/<kind>.yaml overridden by its
     government.yaml), its sentences, and which features its data supports. Nothing here names a government. */
  const V = (k, d = '') => (CFG?.vocabulary && CFG.vocabulary[k] != null ? CFG.vocabulary[k] : d);
  const SENT = (k, d = '') => (CFG?.text && CFG.text[k] != null ? CFG.text[k] : d);
  const has = (f) => !!(CFG?.features && CFG.features[f]);
  const primFund = () => CFG?.primary_fund || '';
  const pfName = () => esc(fn(primFund())); // the primary fund's own name, HTML-safe, for sentences and labels
  const isPrim = (name) => name === primFund();
  let charts = [], histChart = null; // histChart: the one open line-item history chart (see lineHistory), kept apart from the page's charts
  function closeHist() { if (histChart) { histChart.destroy(); histChart = null; } }
  const S = { y: 0, m: '', c: '', k: 'expense', f: '' };
  let route = { name: 'home' };
  let drawnAt = ''; // the address (path + query) onRoute() last drew
  let aboutOpen = false; // "What does this … do?" stays open when the page re-renders (theme, filters)
  let bothPage = false; // this page shows both income and spending, so its controls carry no kind switch
  const T = { sort: 'sel', dir: -1, q: '', shown: PAGE_SIZE, kind: 'all' };

  const $ = (id) => document.getElementById(id);
  /* The document title leads with the page and ends with the entity: narrow tabs cut the tail, and the page is what
     tells two of this site's tabs apart (three governments share one site). The site's name is not part of it. */
  const pageTitle = (t) => `${t} · ${CFG.short}`;
  const esc = (s) => String(s).replace(/[&<>"']/g, (ch) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch]));
  const MINUS = '\u2212'; // one minus sign everywhere (not the hyphen)
  const money = (n) => (Math.round(n) < 0 ? `${MINUS}$` : '$') + Math.abs(Math.round(n)).toLocaleString('en-US');
  // The sign follows the rounded figure, so a change under 0.05% prints 0.0%, never −0.0% or +0.0%.
  const fmtPct = (p, signed = false) => { const r = Math.round(p * 10) / 10; return `${r < 0 ? MINUS : signed && r > 0 ? '+' : ''}${Math.abs(r).toFixed(1)}%`; };
  const short = (n) => {
    const a = Math.abs(n), sg = n < 0 ? MINUS : '';
    return a >= 1e9 ? `${sg}$${(a / 1e9).toFixed(1)}B` : a >= 1e6 ? `${sg}$${(a / 1e6).toFixed(0)}M` : a >= 1e3 ? `${sg}$${(a / 1e3).toFixed(0)}K` : `${sg}$${a}`;
  };
  const pctOf = (a, b) => (b ? (a / Math.abs(b)) * 100 : null);
  /* Y-axis ticks for a money axis: the unit comes from the tick's size ($3.2M, $850K, $40), the decimals from the
     gap between ticks, so two ticks never print the same number (a $400 step used to read "$1K, $1K, $1K") and no
     tick is rounded off its own value. `ticks` is Chart.js's own list, which the tick callback receives third. */
  function moneyTicks(ticks) {
    const uOf = (n) => (Math.abs(n) >= 1e9 ? 1e9 : Math.abs(n) >= 1e6 ? 1e6 : Math.abs(n) >= 1e3 ? 1e3 : 1);
    const sfx = { 1000000000: 'B', 1000000: 'M', 1000: 'K' };
    const need = (v) => { for (let d = 0; d < 3; d++) if (Math.abs(v - parseFloat(v.toFixed(d))) < 1e-9) return d; return 3; };
    // The usual gap between ticks: the most common one, since an axis can start on an odd tick (40, then 1K, 2K…).
    const counts = new Map();
    for (let i = 1; i < ticks.length; i++) { const g = ticks[i].value - ticks[i - 1].value; if (g > 0) counts.set(g, (counts.get(g) || 0) + 1); }
    let step = 0, seen = 0;
    for (const [g, c] of counts) if (c > seen) { seen = c; step = g; }
    return (n) => {
      const a = Math.abs(n), u = uOf(n), sg = n < 0 ? MINUS : '';
      return u === 1 ? `${sg}$${a}` : `${sg}$${(a / u).toFixed(Math.max(need(step / u), need(a / u)))}${sfx[u]}`;
    };
  }
  const slug = (s) => String(s).toLowerCase().replace(/&/g, ' and ').replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  const key = (y, m) => `${y}|${m}`;
  const parseKey = (k) => { const [y, m] = k.split('|'); return { y: +y, m }; };
  /* A stored year as the government shows it: a July–June year is stored as the year it ends and shown by the label in
     government.yaml `fiscal_year` ("{start}–{end_short}": the start year, a dash and the end year's last two digits;
     PLAN.md D1), carried as the manifest's `fiscal_year`. A calendar year has no manifest `fiscal_year` and shows as
     stored. Every year on a page goes through here. */
  const yl = (y) => {
    const fy = CFG?.fiscal_year, n = Number(y);
    if (!fy || y == null || y === '' || !Number.isInteger(n)) return String(y);
    return fy.label.replace(/\{end_short\}/g, String(n % 100).padStart(2, '0')).replace(/\{end\}/g, String(n))
      .replace(/\{start\}/g, String(fy.start_month === 1 ? n : n - 1));
  };
  // What the government calls its budget document in running text ("budget book"; "budget form" for a state form).
  const bookWord = () => V('budget_document', 'budget book');
  const series = (k) => D.series[k] || D.projection?.series[k];
  // Projection years (budget.json `projection`): shown after the newest year, never selectable.
  const projectionYears = () => (D.projection ? D.projection.years.filter((y) => D.projection.series[key(y, 'projection')]) : []);
  /* A government whose books print no projections may still have presented its own forecast at a recorded meeting
     (web/<data_path>/presented_projection.json, scripts/build_presented_projection.py). Its years extend Totals by Year
     the way a printed projections book's do, so the trend draws them as its ordinary `projection` points — dotted line,
     hollow points, shaded band, a Projection label and rows — and both the money out and the money in come from that
     file, never from this site's own lines beside it. */
  const presentedRows = () => { const F = PPF.get(CFG.data_path); return F && Array.isArray(F.years) ? F.years : []; };
  const presentedRow = (y) => presentedRows().find((r) => Number(r.y) === Number(y)) || null;
  // The trend's projection years: the printed projections book where there is one, else the government's presented forecast.
  const trendProjYears = () => (D.projection ? projectionYears() : presentedRows().map((r) => Number(r.y)));
  // A government's forecast is the whole government's, not a department's or one fund's: it joins Totals by Year only
  // where the view is the government itself (no department, no unit, and no fund narrower than the government's only one).
  const presentedIn = (scope = {}) => !!presentedRows().length && !scope.dept && scope.unit == null && (D.funds.length <= 1 || !S.f);
  // The total a presented year shows on one side: a figure with no document page, so it links the meeting moment instead.
  const presentedTotal = (k, v, ref) => ({ v, calc: v, x: null, k, d: null, p: null, mt: ref });
  const isProjKey = (k) => !!k && parseKey(k).m === 'projection';
  const projBook = () => `${D.projection.years[0]}–${D.projection.years[D.projection.years.length - 1]} projections book`;
  // "the 2027 budget book" / "the 2028–2029 projections book": the book a source document is.
  const docLabel = (d) => {
    if (D.projection && d === D.projection.doc) return projBook();
    const b = D.books.find((x) => x.doc === D.docs[d]);
    if (b) return `${yl(b.year)} ${bookWord()}`;
    // The newest year's Revenue and Expense Summary reports are not a budget book; the site names them as the County does.
    if (D.proposed && (D.proposed.sources || []).includes(D.docs[d])) return `${yl(D.proposed.year)} Budget Reports`;
    return bookWord();
  };
  const seriesLabel = (k) => { const { y, m } = parseKey(k); return `${yl(y)} ${LABEL[m]}`; };
  const sum = (list) => list.reduce((t, r) => t + r.v, 0);
  /* Source links: the amount itself links to its page in the budget book (no page text is shown). */
  const bookYearOf = (k) => { const s = series(k); return s.book_year != null ? s.book_year : s.year + D.rule[s.measure].book_offset; };
  const bookOf = (k) => (isProjKey(k) ? projBook() : `${yl(bookYearOf(k))} ${bookWord()}`);
  // County audited reports sit in the ACFR/ folder of the County PDFs, budget resolutions in Resolutions/, and the
  // newest year's Revenue and Expense Summary reports in Reports/ (from `proposed.sources`, so no file name is coded).
  const isReportDoc = (d) => !!(D.proposed && (D.proposed.sources || []).includes(D.docs[d]));
  const docRel = (d) => (/^County-ACFR-/.test(D.docs[d]) ? `ACFR/${D.docs[d]}` : /^County-Resolution-/.test(D.docs[d]) ? `Resolutions/${D.docs[d]}` : isReportDoc(d) ? `Reports/${D.docs[d]}` : D.docs[d]);
  const pdfHref = (d, p) => `${CFG.pdf_path}${docRel(d).split('/').map(encodeURIComponent).join('/')}#page=${p}`;
  const src = (text, k, d, p) => (d == null || !k ? text
    : `<a class="src" href="${pdfHref(d, p)}" target="_blank" rel="noopener" title="View in ${esc(bookWord())}" aria-label="${esc(text)}: open source page in the ${esc(docLabel(d))}">${text}</a>`);
  const firstPage = (list) => { let d = null, p = Infinity; for (const r of list) { if (d == null) d = r.d; if (r.d === d && r.p < p) p = r.p; } return { d, p }; };
  /* ---------- printed totals ----------
     A total is shown exactly as the city printed it when the book prints a total for exactly the lines in view
     (budget.json `printed`, scripts/build_dataset.py: a section, a department roll-up or a fund total; `m` lists the
     lines each covers). Otherwise the site shows its own sum of the lines and labels it "calculated". Where the printed
     figure and its lines disagree by more than rounding (`flag`), the printed figure stays and a note gives our sum, the
     gap and the reviewed explanation from known_issues.csv. Rounding-only gaps are not mentioned. */
  /* What a County printed item covers follows from its kind, group, department (and fund), account or account group,
     as in scripts/build_county.py. An account-group total carries `accounts`, the lines its summary page prints under
     the heading (they need not share its first two digits); the older books carry none and fall back to the prefix. */
  function countyMember(x) {
    const gf = D.funds.indexOf(primFund()), df = x.dept_fund != null ? D.funds.indexOf(x.dept_fund) : -1;
    return (r) => {
      if (isPrim(x.group) !== (r.fund === gf)) return false;
      if (x.department != null) return D.departments[r.dept] === x.department && (df < 0 || r.fund === df);
      const acct = r.code.split('-')[1] || '';
      // A row's fund is a fund name; x.fund is set on an account row or account-group total whose page belongs to one
      // fund's summary (a special fund's own group totals), so a match never reaches into another fund.
      if (x.fund != null && D.funds[r.fund] !== x.fund) return false;
      if (x.account != null) return acct === x.account;
      // A group total covers the lines its summary page prints under the heading (`accounts`, which need not share its
      // two digits); only a book that records no members falls back to the prefix.
      if (x.account_group != null) return x.accounts ? x.accounts.includes(acct) : acct.slice(0, 2) === x.account_group;
      return true;
    };
  }
  /* A state budget form's printed items (scripts/build_school.py) say what they total in `covers`, a field no City or
     County item has: a function's Total (`function`, the lines printed under it), a revenue group's subtotal
     (`category`, the lines of that printed group) or a 1000s group (`prefix`, the account codes that start with its
     digits). The whole side of a fund (`fund`, no subject) has no `covers`. */
  function formMember(c) {
    if (c.function != null) return (r) => D.bureaus[r.bureau] === c.function;
    if (c.category != null) return (r) => D.bureaus[r.bureau] === c.category;
    if (c.prefix != null) return (r) => r.code.split('-')[0].startsWith(c.prefix);
    return () => false;
  }
  const isFlag = (x, k) => (x.flags ? !!x.flags[k] : (x.flag || []).includes(k));
  function membersOf(i, k) {
    const id = `${i}|${k}`;
    if (memberCache.has(id)) return memberCache.get(id);
    const x = D.printed[i], rev = x.kind === 'revenue';
    const test = x.m ? (r) => x.m.some(([f, b, lo, hi]) => r.fund === f && (b === -1 || r.bureau === b) && r.p >= lo && r.p <= hi)
      : x.covers != null ? formMember(x.covers) : x.fund != null && x.group == null && x.department == null ? (r) => D.funds[r.fund] === x.fund : countyMember(x);
    const set = new Set(rows(k).filter((r) => r.d === x.doc && isRevenue(r) === rev && test(r)));
    memberCache.set(id, set);
    return set;
  }
  function printedFor(list, k) {
    if (!list.length || !series(k)) return null;
    const rev = isRevenue(list[0]), d = list[0].d;
    let best = null, bestScore = Infinity;
    D.printed.forEach((x, i) => {
      if (!(k in x.values) || x.doc !== d || (x.kind === 'revenue') !== rev) return;
      const m = membersOf(i, k);
      if (m.size !== list.length || !list.every((r) => m.has(r))) return;
      const score = (isFlag(x, k) ? 2 : 0) + (x.fund ? 0 : 1); // a figure that adds up, then the fund total
      if (score < bestScore) { best = x; bestScore = score; }
    });
    return best;
  }
  /* The total shown for a list of lines: { v, calc (our sum), x (printed item or null), flag, k, d, p (its page) }. */
  function totalOf(list, k) {
    const calc = sum(list), x = printedFor(list, k);
    if (x) return { v: x.values[k], calc, x, k, d: x.doc, p: x.page, flag: isFlag(x, k) };
    // A series whose rows are themselves printed totals (a report's department totals, `series(k).rows_printed`):
    // one row is that printed figure, not the site's sum, so it is shown as printed and linked to its page.
    // A group of one line is that line as printed, on its own page: not a sum, so not calculated.
    if (list.length === 1 && series(k)) {
      const r = list[0];
      return { v: r.v, calc, x: { row: true }, k, d: r.d, p: r.p, flag: false };
    }
    const fp = firstPage(list);
    return { v: calc, calc, x: null, k, d: fp.d, p: fp.p, flag: false };
  }
  const CALC_TAG = '<span class="calc-tag">calculated</span>';
  /* A figure this site adds up itself (labelled calculated) is printed on no page, so it links to the "calculated" entry
     on the terms page instead of to one of the pages it adds up; each line it adds up keeps its own page link. */
  const calcLink = (text) => `<a class="src" href="${termHref('term-calculated')}" title="This site's own sum: what calculated means" aria-label="${esc(text)}: this site's own sum, printed on no page; what calculated means">${text}</a>`;
  const GAP_SIGN = '\u2260'; // ≠
  const gapMark = (t) => `<span class="gap-mark" title="${esc(`The lines this total covers add up to ${money(t.calc)}`)}"><span aria-hidden="true">${GAP_SIGN}</span><span class="sr-only"> (the lines it covers add up to ${money(t.calc)}; see the note)</span></span>`;
  /* An amount as shown: the link to its page (a calculated figure: to what calculated means), then the ≠ mark (a flagged
     printed total) or the calculated label.
     `tag: false` when the column or sentence already says the figures are calculated. `notes` collects flagged totals. */
  function fig(t, { text = money(t.v), tag = true, notes = null, what = '' } = {}) {
    // A figure the government presented at a recorded meeting has no document page: it opens the moment instead, and
    // the tooltip says where it comes from (content `trend_proj_src_title`).
    if (t.mt) return mtLink(text, t.mt, 'trend_proj_src_title');
    const a = t.x ? src(text, t.k, t.d, t.p) : t.d == null || !t.k ? text : calcLink(text);
    if (t.x) {
      if (!t.flag) return a;
      if (notes) notes.set(`${D.printed.indexOf(t.x)}|${t.k}`, { t, what });
      return a + gapMark(t);
    }
    return a + (tag ? ` ${CALC_TAG}` : '');
  }
  /* The note under a flagged printed total: what the book prints, what its lines add up to, and why. */
  function gapNote(t, what = '') {
    const g = Math.round(t.calc - t.v), ki = t.x.flags ? t.x.flags[t.k]?.known_issue : t.x.issue, iss = ki != null ? D.known_issues[ki] : null;
    return `<p class="gap-note"><span class="gap-mark" aria-hidden="true">${GAP_SIGN}</span> ${what ? `<strong>${esc(what)}, ${esc(seriesLabel(t.k))}:</strong> ` : ''}the ${esc(bookOf(t.k))} prints ${src(money(t.v), t.k, t.d, t.p)}, but the lines it totals add up to ${money(t.calc)}, <span class="nb">${money(Math.abs(g))} ${g < 0 ? 'less' : 'more'}.</span> ${iss ? esc(scrubPages(iss.note).replace(/^Text layer, every cell read cleanly \(no OCR\)\.\s*/i, '')) : 'Not yet explained.'} ${knownLink()}</p>`;
  }
  // A page says each gap once, where the figure first appears; later copies of the figure carry the ≠ sign only.
  let notesShown = new Set();
  const gapNotes = (notes) => [...notes].filter(([id]) => !notesShown.has(id)).map(([id, n]) => { notesShown.add(id); return gapNote(n.t, n.what); }).join('');
  /* A calculated total that cannot be complete because the book leaves a whole bureau out (missing_bureaus). */
  function missingNote(k, scope, kind = S.k) {
    if (kind !== 'expense' || !series(k)) return '';
    const s = series(k), doc = D.docs[Array.isArray(s.doc) ? s.doc[0] : s.doc];
    const miss = (D.missing_bureaus[doc] || []).filter((m) => {
      const u = O.codes[m.org];
      return (!scope.fund || scope.fund === m.fund) && (scope.dept == null || (u != null && O.units[u].dept === scope.dept)) && (scope.unit == null || u === scope.unit);
    });
    if (!miss.length) return '';
    return `<p class="gap-note"><span class="gap-mark" aria-hidden="true">${GAP_SIGN}</span> <strong>Incomplete, ${esc(seriesLabel(k))}:</strong> the ${esc(bookOf(k))} has no line-item pages for ${esc(miss.map((m) => m.name).join(' and '))}, so the calculated figures here leave ${miss.length === 1 ? 'it' : 'them'} out. ${knownLink()}</p>`;
  }

  /* ---------- data access ---------- */
  function rows(k) {
    if (!k || !series(k)) return [];
    if (rowCache.has(k)) return rowCache.get(k);
    const s = series(k);
    const out = s.a.map((acct, i) => {
      const a = D.accounts[acct];
      const unit = O.codes[a[0].split('-')[0]];
      return { ai: acct, code: a[0], name: a[1], fund: a[2], dept: a[3], bureau: a[4], cat: a[5], v: s.v[i], p: s.p[i], d: Array.isArray(s.doc) ? s.doc[i] : s.doc,
        unit, od: O.units[unit].dept }; // od: department on the org chart
    });
    rowCache.set(k, out);
    return out;
  }
  const isRevenue = (r) => D.categories[r.cat] === 'Revenue';
  /* Income is money coming in: taxes, fees, grants, interest. The books also list as revenue money drawn from savings
     ("draw"), money moved in from the government's own funds ("transfer") and money borrowed ("borrowing": bond and note
     proceeds, leases, extended-term financing); none is income anywhere on the site. Charges to its own funds for services
     ("charge": indirect costs, Treasury and IT allocations) are income of the fund that receives them, labelled, and are
     left out of All funds income, where the paying fund's revenue already covers that money. They stay in the fund table's
     All funds row, which adds that column up: the same money is in the paying funds' spending, so the two cancel there.
     budget.json `not_income`, from data/income_rules.csv. Spending is every expense line, as printed. */
  const nonIncome = (ai) => (D.not_income && D.not_income[ai]) || '';
  const incomeAcct = (ai, allFunds = false) => { const c = nonIncome(ai); return c !== 'draw' && c !== 'transfer' && c !== 'borrowing' && !(allFunds && c === 'charge'); };
  const isIncome = (r, allFunds = false) => isRevenue(r) && incomeAcct(r.ai, allFunds);
  const ofKind = (r, kind, allFunds = false) => (kind === 'revenue' ? isIncome(r, allFunds) : !isRevenue(r));
  const acctKindOk = (ai, kind, allFunds = false) => (D.categories[D.accounts[ai][5]] === 'Revenue' ? kind === 'revenue' && incomeAcct(ai, allFunds) : kind === 'expense');
  const bureauKey = (r) => `${r.fund}|${r.bureau}`;
  // Old budget-group names end in " Exp" / " Expense" (the book's section label). Show the plain name.
  const plainName = (n) => String(n).replace(/\s+Exp(?:ense)?$/i, '');
  // The book's own word for the line's group, shown with the site's department name where the two differ (siteDeptName).
  const bureauName = (i) => siteDeptName(plainName(D.bureaus[i]));
  const bureauSlug = (fund, bureau) => `${slug(D.funds[fund])}--${slug(D.bureaus[bureau])}`;

  function scoped(k, over = {}) {
    const kind = over.kind || S.k;
    const f = D.funds.indexOf(S.f);
    return rows(k).filter((r) =>
      (over.any || ofKind(r, kind, f < 0)) &&
      (over.unit != null || f < 0 || r.fund === f) && // a bureau page shows all of its funds
      (over.dept == null || r.od === over.dept) &&
      (over.unit == null || r.unit === over.unit));
  }
  function aggregate(list, keyFn, labelFn) {
    const m = new Map();
    for (const r of list) {
      const k = keyFn(r);
      let g = m.get(k);
      if (!g) { g = { key: k, label: labelFn(r), total: 0, funds: new Set(), sample: r, d: r.d, p: r.p }; m.set(k, g); }
      g.total += r.v; g.funds.add(r.fund);
      if (r.d === g.d && r.p < g.p) g.p = r.p;
    }
    return m;
  }
  const catRank = (i) => { const n = CAT_ORDER.indexOf(D.categories[i]); return n < 0 ? 99 : n; };
  const catColor = (i) => PALETTE[catRank(i) % PALETTE.length];

  /* Extra Fund-selector entries that are not budget lines. Placeholder for the "Reserve Fund" (General Fund
     balance projection: year-end balance and year-over-year change; Actual (unaudited) for past years,
     Projected for the prior budget year, Proposed and Revised for the new year). It appears when
     budget.json has a `reserve` block (built from data/processed/fund_balance_*.csv) and is rendered by
     reserveView() on the home route. */
  const extraFundViews = () => (D.reserve ? [D.reserve.name] : []);
  const isReserve = () => !!D.reserve && S.f === D.reserve.name;

  const years = () => [...new Set(Object.values(D.series).map((s) => s.year))].sort((a, b) => b - a);
  const measuresFor = (y) => ORDER.filter((m) => series(key(y, m))); // the year's charted kind(s)
  const figuresFor = (y) => PICK_ORDER.filter((m) => D.series[key(y, m)]); // everything the Budget year select offers for it
  const defaultMeasure = (y) => { const ms = measuresFor(y); return ms.includes('revised') ? 'revised' : ms.includes('proposed') ? 'proposed' : ms[0] || figuresFor(y)[0]; };
  // Every selectable figure, newest year first, then PICK_ORDER within the year: "2027 Revised", "2027 Proposed", "2026 Projected", …
  const figureKeys = () => Object.keys(D.series).sort((a, b) => parseKey(b).y - parseKey(a).y || PICK_ORDER.indexOf(parseKey(a).m) - PICK_ORDER.indexOf(parseKey(b).m));
  function defaultCompare(y, m) {
    return [key(y - 1, m), ...ORDER.map((x) => key(y - 1, x))].find((k) => series(k)) || '';
  }
  /* What Compare with offers for a figure (owner, 2026-12-06): the comparisons that read the right way round, newest
     first. The year's other figures (a proposal against its revision, a budget against what was spent), every figure
     of the year before, and the latest Actual before the year (what the "Compare with … instead" switch offers against
     a year-end estimate). Never a later year, which turns the verdict upside down ("down on 2026" for a 2025 figure),
     and no longer spans: those are the multi-year charts' job. The figure itself is listed; callers disable or drop it. */
  function compareKeys(to) {
    const { y } = parseKey(to), all = figureKeys();
    const lastActual = all.find((k) => parseKey(k).m === 'actual' && parseKey(k).y < y);
    return all.filter((k) => parseKey(k).y === y || parseKey(k).y === y - 1 || k === lastActual);
  }
  const compareOk = (to, c) => !!c && c !== to && compareKeys(to).includes(c);

  /* ---------- routing ---------- */
  function parseHash() {
    const parts = location.pathname.split('/').filter(Boolean).map(decodeURIComponent);
    if (parts[parts.length - 1] === 'index.html') parts.pop();
    const q = new URLSearchParams(location.search);
    // /<route>/... is the government with that route (the default one included); any other path is the default government.
    const named = govIds().find((id) => GOV(id).route === parts[0]);
    const ent = named || BASE.site.default_government;
    if (named) parts.shift();
    let r = { name: 'home' };
    if (parts[0] === 'changes') r = { name: 'changes' };
    else if (parts[0] === 'about') r = { name: 'about' };
    else if (parts[0] === 'terms') r = { name: 'terms' };
    else if (parts[0] === 'corrections') r = { name: 'corrections' }; // not in the header: About links to it
    else if (parts[0] === 'capital' && has('capital')) r = { name: 'capital' };
    else if (parts[0] === 'project' && parts[1] && !parts[2] && (GOV(ent)?.projects || []).some((p) => p.slug === parts[1])) r = { name: 'project', slug: parts[1] }; // a page per project in projects.json (manifest `projects`)
    else if (parts[0] === 'staff-roles' && GOV(ent)?.features?.roles) r = { name: 'staff-roles' }; // not in the header: the Overview's Staff section links to it
    else if (parts[0] === 'budget-projection' && GOV(ent)?.features?.budget_projection) r = { name: 'projection' }; // projection.json (manifest features.budget_projection)
    else if (parts[0] === 'budget-calendar') r = { name: 'calendar' };
    else if (parts[0] === 'home-rule' && GOV(ent)?.calendar?.home_rule) r = { name: 'home-rule' }; // no block: not a page
    else if (parts[0] === 'fund-balance') r = { name: 'balance' };
    else if (parts[0] === 'tax') r = { name: 'tax' };
    else if (parts[0] === 'department' && parts[1]) {
      r = parts[2] === 'bureau' && parts[3] ? { name: 'bureau', dept: parts[1], bureau: parts[3] } : { name: 'dept', dept: parts[1] };
    } else if (DETAIL_SLUGS.includes(parts[0])) r = { name: 'detail', slug: parts[0] }; // one of the Overview's long sections on a page of its own; whether this government has it is decided where it is drawn (detailPage), from the same data the build uses
    else if (parts.length) r = { name: 'missing' }; // any other path is not a page
    return { r, q, ent };
  }
  function applyQuery(q) {
    const ys = years();
    S.y = ys.includes(+q.get('y')) ? +q.get('y') : ys.includes(D.newest_year) ? D.newest_year : ys[0];
    const ms = figuresFor(S.y);
    // A year's budget figure is Amended or Adopted, never both: an address naming the other one opens the one shown.
    const qm = ['adopted', 'amended'].includes(q.get('m')) && !ms.includes(q.get('m')) ? ms.find((m) => m === 'adopted' || m === 'amended') : q.get('m');
    S.m = ms.includes(qm) ? qm : defaultMeasure(S.y);
    let c = (q.get('c') || '').replace('-', '|');
    if (!D.series[c] && /\|(adopted|amended)$/.test(c)) { const y = parseKey(c).y; c = key(y, figuresFor(y).find((m) => m === 'adopted' || m === 'amended') || parseKey(c).m); }
    // An address naming a comparison Compare with no longer offers (a later year, a span of years) opens the usual one.
    S.c = q.get('c') === 'none' ? '' : q.has('c') && compareOk(key(S.y, S.m), c) ? c : defaultCompare(S.y, S.m);
    S.k = q.get('k') === 'revenue' ? 'revenue' : 'expense';
    S.f = q.get('f') === 'all' ? '' : (D.funds.includes(q.get('f')) || extraFundViews().includes(q.get('f'))) ? q.get('f') : DEFAULT_FUND; // opens on the default fund unless f=all
  }
  function query(over = {}) {
    const s = { ...S, ...over };
    const q = new URLSearchParams();
    q.set('y', s.y); q.set('m', s.m);
    if (s.c !== defaultCompare(s.y, s.m)) q.set('c', s.c ? s.c.replace('|', '-') : 'none');
    if (s.k !== 'expense') q.set('k', s.k);
    if (!s.f) q.set('f', 'all'); else if (s.f !== DEFAULT_FUND) q.set('f', s.f);
    return q.toString();
  }
  const deptHash = (dept, over) => eh(`department/${O.departments[dept].slug}?${query(over)}`);
  const unitHash = (unit, over) => eh(`department/${O.departments[O.units[unit].dept].slug}/bureau/${O.units[unit].slug}?${query(over)}`);
  const homeHash = (over) => eh(`?${query(over)}`);

  /* Every move within the site is a history entry (pushState) drawn in place, like a click on a link; the back and
     forward buttons redraw the address they land on (popstate, wire()). An address equal to the current one does
     nothing, as following a link to the page you are on did. */
  function navigate(hash, replace = false) {
    if (replace) { history.replaceState(null, '', hash); onRoute(false); return; }
    const to = new URL(hash, location.href);
    if (to.pathname + to.search === location.pathname + location.search) return;
    history.pushState(null, '', to.pathname + to.search);
    onRoute(true);
  }
  // A same-site link the site draws itself: / or a path under a government's route (not data/, pdfs/ or another site).
  const isAppPath = (u) => u.origin === location.origin && (u.pathname === '/' || govIds().some((id) => u.pathname === `/${GOV(id).route}` || u.pathname.startsWith(`/${GOV(id).route}/`)));
  /* An old #/… address (shared before the site moved to paths) as its path: #/<page> meant the default government,
     #/<route>/<page> any other one. */
  function oldHashPath(h) {
    const [path, qs = ''] = h.replace(/^#\/?/, '').split('?');
    const parts = path.split('/').filter(Boolean);
    const other = govIds().find((id) => id !== BASE.site.default_government && GOV(id).route === parts[0]);
    if (other) parts.shift();
    return ehFor(other || BASE.site.default_government, parts.join('/')) + (qs ? `?${qs}` : '');
  }
  const balanceHash = (o) => eh(`fund-balance?${query(o)}`);
  const currentHash = () => (route.name === 'home' ? homeHash : route.name === 'detail' ? (o) => eh(`${route.slug}?${query(o)}`) : route.name === 'staff-roles' ? (o) => eh(`staff-roles?${query(o)}`) : route.name === 'balance' ? (o) => balanceHash(o) : route.name === 'changes' ? (o) => changesHash(o) : route.name === 'dept' ? (o) => deptHash(route.deptIdx, o) : (o) => unitHash(route.unitIdx, o));

  /* ---------- shared UI pieces ---------- */
  /* A proposal the governing body has adopted before its adopted book is out (government.yaml `text.adoption`): the
     figure is still the proposal's, so the measure stays; only its status and definition say it was adopted. */
  const adoptionOf = (y, m) => { const a = CFG.adoption; return a && a.year === y && a.measure === m ? a : null; };
  const adoptionSource = (a) => `<a class="src" href="${esc(a.source.url)}" target="_blank" rel="noopener">${esc(a.source.label)}</a>`;
  function statusHTML() {
    // A year whose book prints the proposal while its adopting resolution is still on record says so even though the
    // figure it shows is the Budget one (budget.json `proposed.proposal`, from the resolution's edition).
    const proposal = !!(D.proposed && D.proposed.proposal && D.proposed.year === S.y && S.m === 'budget');
    const adoption = adoptionOf(S.y, S.m);
    const draft = !adoption && (proposal || S.m === 'proposed' || S.m === 'revised');
    const ad = CFG.adopted && CFG.adopted.year === S.y && S.m === 'budget' ? `, ${CFG.adopted.text}` : ''; // the County's newest budget cites its resolution
    return `<a class="status${draft ? ' not-adopted' : ''}" href="${termHref(`term-${S.m}`)}" title="What this means">${yl(S.y)}: ${adoption ? esc(adoption.status) : proposal ? STATUS.proposed : STATUS[S.m]}${ad}<span class="sr-only"> (what this means)</span></a>`;
  }

  // A link to the reviewed notes on the source books. Only where the government has notes: a link to a section the
  // About page leaves out is a dead end (the School District's forms have none logged).
  const knownLink = () => ((D.known_issues || []).length ? `<a class="known-link" href="${eh('about?s=about-issues')}">Known issues for this view</a>` : '');

  /* The one Fund list, used by every view: "All funds" (on a department page only while it is the choice), the funds that
   * have lines in what is shown (plus the current choice), and the Reserve Fund view where the page allows it. */
  function fundChoices(present, scope) {
    return [...(!scope || !S.f ? [['', 'All funds']] : []),
      ...D.funds.filter((f, i) => present.has(i) || f === S.f).map((f) => [f, fn(f)]),
      ...(scope ? [] : extraFundViews().map((f) => [f, f]))];
  }
  const fundOptions = (present, scope) => fundChoices(present, scope).map(([v, label]) => `<option value="${esc(v)}"${v === S.f ? ' selected' : ''}>${esc(label)}</option>`).join('');

  /* A labelled select (Budget year, Compare with, Fund). `note` is a short line under it, read with it (aria-describedby). */
  const selField = (id, sel, label, opts, note = '') => `<div class="field"><label class="field-label" for="${id}">${label}</label><select id="${id}" data-sel="${sel}"${note ? ` aria-describedby="${id}-note"` : ''}>${opts}</select>${note ? `<p class="field-note" id="${id}-note">${note}</p>` : ''}</div>`;
  /* Year-and-figure options grouped by year (<optgroup label="2027">), each option named in full ("2027 Revised") so it
     reads the same with or without the group. `off`: a key listed but not choosable, with the reason in its name. */
  function figureOptions(list, cur, { none = false, off = null, offWhy = '', label = (x) => seriesLabel(x) } = {}) {
    const groups = [];
    for (const x of list) { const y = parseKey(x).y; if (!groups.length || groups[groups.length - 1].y !== y) groups.push({ y, ks: [] }); groups[groups.length - 1].ks.push(x); }
    return (none ? `<option value="none"${!cur ? ' selected' : ''}>No comparison</option>` : '')
      + groups.map((g) => `<optgroup label="${g.y}">${g.ks.map((x) => `<option value="${x}"${x === cur ? ' selected' : ''}${x === off ? ' disabled' : ''}>${esc(label(x))}${x === off ? ` (${offWhy})` : ''}</option>`).join('')}</optgroup>`).join('');
  }

  /* The Reserve Fund: Budget year lists its balances (year and figure, e.g. "2027 Revised", "2025 Actual (unaudited)");
     there is no Compare with, because each balance is shown with its change from the year before. */
  const resCur = () => resFind(S.y, S.m) || resFind(S.y, ORDER.find((m) => resFind(S.y, m)));
  function reserveFiltersHTML() {
    const ks = D.reserve.entries.map((e) => key(e.year, e.measure)).sort((a, b) => parseKey(b).y - parseKey(a).y || PICK_ORDER.indexOf(parseKey(a).m) - PICK_ORDER.indexOf(parseKey(b).m));
    const e = resCur(), cur = e ? key(e.year, e.measure) : '';
    const lbl = (x) => resLabel(resFind(parseKey(x).y, parseKey(x).m));
    const ym = measuresFor(S.y)[0], funds = fundOptions(new Set(ym ? rows(key(S.y, ym)).map((r) => r.fund) : D.funds.map((f, i) => i)), null);
    return selField('f-y', 'ym', 'Budget year', figureOptions(ks, cur, { label: lbl })) + selField('f-f', 'f', 'Fund', funds);
  }

  /* "What do these mean?": one explainer for the figures and the funds, the last of the controls. Its toggle opens a panel
     the width of the pinned controls bar, laid over the page under it, with the definitions in columns that reflow to the
     width (one column on phones): "Figures", then "Funds". The wording is the Funds and terms page's own (figureWords,
     fundInfo, FUND_INTRO, balanceWord), not a copy. The figure in Budget year is marked "shown", the one in Compare with
     "comparing" and the chosen fund "selected" (in words, in bold and with a rule, not by colour alone). It closes with
     the toggle, with Escape (focus returns to the toggle) and when focus leaves the controls. */
  let explainOpen = false;
  let controlsOpen = false; // every width: the compact bar is the default; tapping it opens the fields
  let controlsOpenedAt = 0, controlsIgnoreUntil = 0, drawnRoute = '';
  function explainHTML({ shown = [], comparing = [], funds = [] } = {}) {
    const item = (title, text, tags) => `<div class="explain-item${tags.length ? ' is-on' : ''}"><dt>${title}${tags.map((t) => ` <span class="explain-tag">${t}</span>`).join('')}</dt><dd>${text}</dd></div>`;
    const ids = CFG.explain_figures.concat('calculated').filter((id) => id !== 'projection' || projectionYears().length);
    const words = figureWords();
    const figs = ids.map((id) => words.find((w) => w[0] === id)).filter(Boolean)
      .map(([id, t, d]) => item(t, d, [shown.includes(id) && 'shown', comparing.includes(id) && 'comparing'].filter(Boolean))).join('');
    const bal = balanceWord();
    const fundItems = funds.filter((f) => f).map((f) => {
      if (bal && f === D.reserve.name) return item(esc(f), bal[2], f === S.f ? ['selected'] : []);
      const [paid, text] = fundInfo(f);
      return item(esc(fn(f)), `<strong>${esc(paid)}.</strong> ${esc(text)}`, f === S.f ? ['selected'] : []);
    }).join('');
    return `<div class="controls-define"><button type="button" class="explain-toggle" id="explain-toggle" aria-expanded="${explainOpen}" aria-controls="explain">What do these mean?</button></div>
      <div class="explain" id="explain" role="region" aria-label="What these mean" tabindex="0"${explainOpen ? '' : ' hidden'}>
        ${figs ? `<h2 class="explain-h">Figures</h2><dl class="explain-grid">${figs}</dl>` : ''}
        <h2 class="explain-h">Funds</h2><p class="explain-intro">${FUND_INTRO()}</p>${fundItems ? `<dl class="explain-grid">${fundItems}</dl>` : ''}
        <p class="define-more"><a href="${eh('terms')}">More in Funds and terms →</a></p></div>`;
  }
  const mOf = (k) => (k ? parseKey(k).m : null);

  /* One controls component for every page (home with any fund, the Reserve Fund, department and bureau pages, What changed),
     a compact bar at every width, naming only the current selections; tapping it opens
     the fields, and scrolling closes them again. The bar stays pinned at the top of the main column while the page scrolls
     (.controls in styles.css; pinControls measures it). */
  function controlsSummary(fields) {
    if (route.name === 'home' && isReserve()) {
      const e = has('reserve_curve') ? resCur() : null;
      return [e ? resLabel(e) : `${yl(S.y)}: ${balStamp()}`, /id="f-f"/.test(fields) ? fn(S.f) : null].filter(Boolean).join(' · ');
    }
    if (route.name === 'staff-roles') return seriesLabel(key(S.y, S.m)); // the Staff roles page has Budget year only
    if (route.name === 'detail') { // a detail page's bar names only the controls it carries
      const dp = [];
      if (/id="f-y"/.test(fields)) dp.push(seriesLabel(key(S.y, S.m)));
      if (/id="f-c"/.test(fields)) dp.push(S.c ? seriesLabel(S.c) : 'No comparison');
      if (/id="f-f"/.test(fields)) dp.push(fn(S.f) || 'All funds');
      return dp.join(' · ');
    }
    const parts = [seriesLabel(key(S.y, S.m)), S.c ? seriesLabel(S.c) : 'No comparison'];
    if (/id="f-f"/.test(fields)) parts.push(fn(S.f) || 'All funds');
    return parts.join(' · '); // the bar names the selections only: year, comparison and fund
  }
  function controlsWrap(fields, stamp = statusHTML(), explain = '') {
    const summary = esc(controlsSummary(fields));
    // "Comparing:" names what the two figures are: the year on screen and the one it is set against. The balance page
    // compares nothing, so it carries no label.
    const label = isReserve() || route.name === 'staff-roles' || route.name === 'detail' ? '' : 'Comparing';
    return `<div class="controls${controlsOpen ? ' is-open' : ''}" id="controls">
      <button type="button" class="controls-compact" id="controls-compact" aria-expanded="${controlsOpen}" aria-controls="controls-body" aria-label="Change view.${label ? ` ${label}:` : ''} ${summary}">${label ? `<span class="controls-compact-k" aria-hidden="true">${label}:</span>` : ''}<span class="controls-compact-vals">${summary}</span><span class="controls-compact-cue" aria-hidden="true">Change view</span></button>
      <div class="controls-body" id="controls-body">${stamp ? `<p class="controls-stamp">${stamp}</p>` : ''}
        <fieldset class="controls-fields"><legend class="sr-only">View</legend>${fields}</fieldset>
        ${explain}</div></div>`;
  }
  const kindWordPlain = () => (S.k === 'revenue' ? 'Income' : 'Spending');

  /* Lines of a department or bureau in either shown figure, ignoring the Fund selector: what that page can offer. */
  function scopeRows(scope) {
    const ks = [key(S.y, S.m), S.c].filter(Boolean);
    return ks.flatMap((kk) => rows(kk).filter((r) => (scope.dept == null || r.od === scope.dept) && (scope.unit == null || r.unit === scope.unit)));
  }

  function filtersHTML({ fund = true, scope = null } = {}) {
    const allFunds = () => fundChoices(new Set(measuresFor(S.y)[0] ? rows(key(S.y, measuresFor(S.y)[0])).map((r) => r.fund) : D.funds.map((f, i) => i)), null).map(([v]) => v);
    if (isReserve() && !has('reserve_curve')) return controlsWrap(cbFiltersHTML(), `<a class="status" href="${termHref('term-balance')}" title="What this means">${yl(S.y)}: ${balStamp()}<span class="sr-only"> (what this means)</span></a>`, explainHTML({ shown: formRes() ? ['budget'] : ['budget', 'actual'], funds: allFunds() }));
    if (isReserve()) {
      const e = resCur();
      const ea = e && adoptionOf(e.year, e.measure);
      const stamp = e ? `<a class="status${!ea && (e.measure === 'proposed' || e.measure === 'revised') ? ' not-adopted' : ''}" href="${termHref('term-balance')}" title="What this means">${yl(e.year)}: ${esc(ea ? ea.status : RES_STATUS[e.measure])}<span class="sr-only"> (what this means)</span></a>` : '';
      return controlsWrap(reserveFiltersHTML(), stamp, explainHTML({ shown: e ? [e.measure] : [], funds: allFunds() }));
    }
    const k = key(S.y, S.m), all = figureKeys();
    const thinYear = !!(D.granularity && D.granularity[k] === 'department');
    // Compare with lists the comparisons compareKeys() allows; the one shown as Budget year stays listed but cannot be
    // picked. On a year its reports print only at department level, the report prints one prior year and no other, so
    // only that one is offered.
    const cmpKeys = thinYear && D.proposed ? [k, key(D.proposed.year_before, 'budget')].filter(Boolean) : compareKeys(k);
    const cmp = figureOptions(cmpKeys, S.c, { none: true, off: k, offWhy: 'the budget year shown' });
    // Home offers every fund plus "All funds" and the Reserve Fund. A department page offers only the funds it has lines in
    // (and the current choice, so the control never disagrees with the page).
    const sr = scope ? scopeRows(scope) : null;
    const present = new Set((sr || rows(k)).map((r) => r.fund));
    const funds = fundOptions(present, scope), fundList = fundChoices(present, scope).map(([v]) => v);
    // One view per page: a fund's income and spending are shown together where the page has both (the merged home, a
    // department or bureau with both kinds), and the side it has where it has one. There is no Spending/Income switch:
    // the page picks the side from its own rows (deptPage's `income` flag, bureauPage's redirect), so a control could
    // only offer an empty view.
    const showFund = fund && (!scope || [...present].length + (S.f && !present.has(D.funds.indexOf(S.f)) ? 1 : 0) > 1 || !S.f);
    const fields = selField('f-y', 'ym', 'Budget year', figureOptions(all, k))
      + selField('f-c', 'c', 'Compare with', cmp)
      + (showFund ? selField('f-f', 'f', 'Fund', funds, scope ? `Only the funds this ${scope.unit != null ? 'bureau' : 'department'} uses are listed.` : '') : '');
    // On the merged page the controls start collapsed, so the stamp that says which figure this is moves up
    // beside the heading rather than hiding behind a tap.
    return controlsWrap(fields, mergedHome() ? '' : statusHTML(), explainHTML({ shown: [S.m], comparing: [mOf(S.c)], funds: showFund ? fundList : [...present].map((i) => D.funds[i]) }));
  }

  /* One sentence for the live region after a control changes: "Showing 2027 Revised compared with 2026 Projected, General
   * Fund, spending." It names only what this page's controls offer (no Fund on a bureau page, no kind on the Reserve Fund). */
  function viewSentence() {
    if (route.name === 'home' && isReserve()) {
      const e = has('reserve_curve') ? resCur() : null;
      return `Showing the ${D.reserve.name}, ${e ? resLabel(e) : S.y}.`;
    }
    const parts = [`Showing ${seriesLabel(key(S.y, S.m))}${S.c ? ` compared with ${seriesLabel(S.c)}` : ', no comparison'}`];
    if ($('f-f')) parts.push(fn(S.f) || 'All funds');
    if (bothPage || (route.name === 'changes' && !isReserve())) parts.push('spending and income');
    return `${parts.join(', ')}.`;
  }
  let announceTimer = null;
  function announceView() {
    const el = $('view-status'); if (!el) return;
    el.textContent = '';
    clearTimeout(announceTimer);
    announceTimer = setTimeout(() => { el.textContent = viewSentence(); }, 100); // emptied first, so the same sentence is read again
  }

  /* The comparison on screen survives a figure change while Compare with still offers it for the new figure (2027
     Revised to 2027 Proposed keeps 2026 Projected); otherwise the year before takes over, never a swap that would put
     a later year in Compare with. */
  function keepCompare(nk) {
    return compareOk(nk, S.c) ? S.c : defaultCompare(...parseKeyOnce(nk));
  }
  const parseKeyOnce = (k) => { const p = parseKey(k); return [p.y, p.m]; };

  function onFilter(name, v) {
    const over = {};
    if (name === 'ym') {
      // Budget year (year and figure). The comparison on screen stays: changing the figure is not a request to
      // pick a new one, and on the Overview it is the second half of the page's verdict. It falls back only when
      // the old comparison is now the figure itself, or when there is none.
      const { y, m } = parseKey(v), nk = key(y, m);
      over.y = y; over.m = m;
      over.c = keepCompare(nk);
    } else if (name === 'y') {
      const ms = figuresFor(+v);
      over.y = +v; over.m = ms.includes(S.m) ? S.m : defaultMeasure(+v);
      over.c = keepCompare(key(over.y, over.m));
    } else if (name === 'm') {
      over.m = v; over.c = keepCompare(key(S.y, v));
    } else if (name === 'c') {
      over.c = v === 'none' ? '' : v;
    } else if (name === 'k') {
      over.k = v;
    } else if (name === 'f') {
      over.f = v;
    }
    // The page re-renders; keep keyboard focus on the control that was used (a select keeps its id; a tab group puts it
    // on the chosen button), then say what is shown now.
    const id = document.activeElement?.id;
    navigate(currentHash()(over), true);
    const a = document.activeElement;
    if (!a || a === document.body || !$('view').contains(a)) {
      if (id && $(id)) $(id).focus({ preventScroll: true });
      else $('view').querySelector(`[data-tab="${name}"][aria-checked="true"]`)?.focus({ preventScroll: true });
    }
    announceView();
  }

  function destroyCharts() { charts.forEach((c) => c.destroy()); charts = []; closeHist(); closeStaffChart(); closeSrcChart(); }
  const chartTheme = () => ({
    tip: { backgroundColor: BG, borderColor: GRID, borderWidth: 1, titleColor: INK, bodyColor: INK, padding: 10 },
    tick: MUTED, grid: GRID,
  });
  const reduceMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* ---------- multi-year trend and printed-total notes ---------- */
  let trendScope = null, trendBare = false; // trendBare: the Over time pane, one line only
  function trendData(scope) {
    const pts = [];
    for (const y of years().slice().sort((a, b) => a - b)) {
      for (const m of ORDER) {
        const kk = key(y, m);
        if (!series(kk)) continue;
        const l = scoped(kk, scope), t = l.length ? totalOf(l, kk) : null;
        pts.push({ y, m, v: t ? t.v : null, t });
      }
    }
    // The projection years follow the newest year (never selectable; see trendProjYears): the printed projections
    // book's own lines, or, for a government that presented a forecast instead, that forecast's own figures.
    for (const y of trendProjYears()) {
      const kk = key(y, 'projection'), pr = presentedRow(y);
      if (pr) {
        const ref = PPF.get(CFG.data_path).source_ref;
        if (presentedIn(scope)) pts.push({ y, m: 'projection', v: pr.expenditures, t: presentedTotal(kk, pr.expenditures, ref) });
        continue;                                                // a department or a fund view has no forecast of its own
      }
      const l = scoped(kk, scope), t = l.length ? totalOf(l, kk) : null;
      pts.push({ y, m: 'projection', v: t ? t.v : null, t });
    }
    return pts;
  }
  /* Totals by Year's second line: the money coming in, for the same years and figures. It is the sum the Income Sources
     table's All row shows (scoped() over the income lines, the printed total where the book prints one), so the two
     panels never disagree; a year whose lines carry no income leaves its point empty, never zero. The projection years
     read the projections' own revenue lines, as their spending already does. */
  function trendIncome(scope) {
    const pts = [], fi = S.f ? D.funds.indexOf(S.f) : -1;
    for (const y of years().slice().sort((a, b) => a - b)) {
      for (const m of ORDER) {
        const kk = key(y, m);
        if (!series(kk)) continue;
        const l = scoped(kk, { ...scope, kind: 'revenue' }), t = l.length ? printedIncome(totalOf(l, kk), kk, fi) : null;
        pts.push({ y, m, v: t ? t.v : null, t });
      }
    }
    for (const y of trendProjYears()) {
      const kk = key(y, 'projection'), pr = presentedRow(y);
      if (pr) {                                                  // the forecast's own revenue, not this site's income lines
        const ref = PPF.get(CFG.data_path).source_ref;
        if (presentedIn(scope)) pts.push({ y, m: 'projection', v: pr.revenue, t: presentedTotal(kk, pr.revenue, ref) });
        continue;
      }
      const l = scoped(kk, { ...scope, kind: 'revenue' }), t = l.length ? totalOf(l, kk) : null;
      pts.push({ y, m: 'projection', v: t ? t.v : null, t });
    }
    return pts;
  }
  /* Money in minus money out. A shortfall reads in parentheses, ledger red, with no page link: no document prints a
     subtraction (the gap note under the table says what it is). */
  const gapCell = (g) => (g < 0 ? `<span class="neg">(${money(Math.abs(g))})</span>` : money(g));
  /* Under the trend, for a government whose books print no projections: its projected years come from the forecast it
     presented at a recorded meeting, and the note says so in the government's own words (content `trend_presented_note`,
     one paragraph whose {{date}} is that moment's date, linked). Nothing renders without the note, or without the moment
     the forecast was presented at. */
  function presentedProjectionNote(ys) {
    const F = PPF.get(CFG.data_path), ref = F && F.source_ref, r = ref && mtRef(ref), tpl = SENT('trend_presented_note');
    if (!ys.length || !r || !tpl) return '';
    const date = mtLink(esc(longDate(r.meeting.date)), ref);
    return `<div class="trend-proj"><p>${mtFill('trend_presented_note', { date }, ['date'])}</p></div>`;
  }
  /* Under the trend: the projection years are the city's estimates, with its printed assumptions (linked to their page),
   * the fund's printed Surplus/(Deficit) when one fund is in view, and, for the General Fund, that the newest year is
     balanced with money drawn from savings (not income) and the projections plan none. Plain muted text: tentative, not alarming. */
  function projectionNote(scope, pts) {
    const P = D.projection, ys = pts.filter((p) => p.m === 'projection' && p.v != null).map((p) => p.y);
    if (!ys.length) return '';
    if (!P) return presentedProjectionNote(ys); // a forecast the government presented, not a printed projections book
    const yrs = ys.length > 1 ? `${yl(ys[0])} and ${yl(ys[ys.length - 1])}` : yl(ys[0]);
    const page = (P.assumptions[0] || {}).p;
    const assume = page ? srcDoc('assumptions', P.doc, page) : 'assumptions';
    let extra = '';
    const fi = D.funds.indexOf(S.f);
    if (fi >= 0 && scope.dept == null && scope.unit == null) {
      const sp = P.surplus.find((x) => x.fund === fi);
      const vals = sp ? ys.map((y) => ({ y, v: sp.values[key(y, 'projection')] })).filter((x) => x.v != null) : [];
      if (vals.length) {
        const neg = vals.every((x) => x.v < 0), pos = vals.every((x) => x.v >= 0);
        const amts = vals.map((x) => `${srcDoc(mny(Math.abs(x.v)), P.doc, sp.page)} in ${x.y}`).join(' and ');
        extra += neg ? ` They show the ${esc(S.f)} spending more than it brings in, by ${amts}.`
          : pos ? ` They show the ${esc(S.f)} bringing in more than it spends, by ${amts}.`
          : ` Their printed surplus or deficit: ${vals.map((x) => `${srcDoc(money(x.v), P.doc, sp.page)} in ${x.y}`).join(', ')}.`;
      }
      const gf = D.funds.indexOf(DEFAULT_FUND), nk = key(D.newest_year, defaultMeasure(D.newest_year));
      const dr = fi === gf && D.reserve && S.k !== 'revenue' ? reserveDraw(nk, gf) : null; // the draw is not income
      if (dr && !ys.some((y) => reserveDraw(key(y, 'projection'), gf))) {
        extra += ` The ${esc(seriesLabel(nk))} budget is balanced with ${src(millions(dr.v), nk, dr.d, dr.p)} drawn from the ${esc(reserveFund())}. That draw is not income. The projections plan no draw.`;
      }
    }
    const groups = [];
    for (const a of P.assumptions.slice(1)) {
      if (a.k === 'head' || !groups.length) groups.push({ head: a.k === 'head' ? a.t : '', items: [] });
      if (a.k !== 'head') groups[groups.length - 1].items.push(a);
    }
    const list = groups.map((g) => `${g.head ? `<p class="proj-head">${esc(g.head)}</p>` : ''}<ul>${g.items.map((a) => `<li${a.k === 'note' ? ' class="proj-fine"' : ''}>${esc(a.t.replace(/^\([a-z]\)\s*/, ''))}</li>`).join('')}</ul>`).join('');
    return `<div class="trend-proj"><p><strong>${yrs} are projections</strong>, not budgets: the city's estimates made with its ${D.projection.after_year} budget, based on its ${assume}.${extra}</p>
      ${groups.length ? `<details class="values proj-assume"><summary>The city's assumptions</summary>${list}</details>` : ''}</div>`;
  }
  // The legend under a trend: one entry per kind of figure the points hold (shared by Totals by Year and a line item's
  // history). Totals by Year draws two lines, the money out and the money in (`inPts`): each gets its own row in its own
  // colour with the same marks, so the solid line, the dashed projected year and the dotted projections read the same way
  // on both. Owner: where the two are drawn together the money in is SEL (green) and the money out is the slate blue
  // (--cat-6, PALETTE[5]). Returns the whole list (one <ul>, or two stacked), so a caller interpolates it as markup.
  function trendLegend(pts, inPts = null) {
    const marks = (p, c = {}) => {
      const has = (m) => p.some((x) => x.m === m && x.v != null);
      const st = (col) => (col ? ` style="border-top-color:${col}"` : ''), ring = c.proj ? ` style="border-color:${c.proj}"` : '';
      return [
        has('actual') && `<li><i class="ln"${st(c.line)}></i>Actual</li>`,
        has('budget') && `<li><i class="ln"${st(c.line)}></i>Budget</li>`,
        has('budgeted') && `<li><i class="ln"${st(c.line)}></i>Budgeted</li>`,
        has('projected') && `<li><i class="ln dashed"${st(c.line)}></i>Projected</li>`,
        has('proposed') && `<li><i class="dot diamond" style="background:${c.diamond || PALETTE[0]}"></i>Proposed</li>`,
        has('revised') && `<li><i class="dot" style="background:${c.revised || SEL}"></i>Revised</li>`,
        has('projection') && `<li><i class="ln dotted proj"${st(c.proj)}></i><i class="dot ring proj"${ring}></i>Projection</li>`,
      ].filter(Boolean).join('');
    };
    const name = (c, t) => `<li class="lg-series"><i class="ln" style="border-top-color:${c}"></i>${esc(t)}</li>`;
    if (!inPts) return `<ul class="trend-legend" aria-hidden="true">${marks(pts)}</ul>`;
    // The money in is SEL; the money out takes the slate blue, and each side's diamond, revision and projections carry
    // that side's colour (trendChart draws the same).
    const outC = PALETTE[5] || CMP, inC = SEL;
    const rows = [name(outC, SENT('trend_out_label')) + marks(pts, { line: outC, diamond: outC, revised: outC, proj: outC }),
      name(inC, SENT('trend_in_label')) + marks(inPts, { line: inC, diamond: inC, revised: inC, proj: inC })];
    return rows.map((r) => `<ul class="trend-legend" aria-hidden="true">${r}</ul>`).join('');
  }
  // Totals by Year: the chart, its legend, the Show values table, and — on the Overview, on the primary fund or All funds
  // (a fund's own view is not what a forecast of the government's year is about), and not inside a Compare with pane,
  // where the years are shown again out of context — the government's own note on a year it has since forecast
  // (`SENT('overview_forecast_note')`, a content/*.md block; a government with none shows nothing).
  function trendHTML(scope, title, { bare = false } = {}) {
    trendScope = scope; trendBare = bare;
    const pts = trendData(scope);
    if (!pts.some((p) => p.v != null)) return '';
    // Totals by Year draws the money in beside the money out, so the gap between them reads by eye. A department's or
    // bureau's Over time pane keeps its one line: that pane is about one side's figures, and its years are already set
    // against the page's own. A government whose year prints no income line gets no second line, never a flat zero.
    const inPts = bare ? null : trendIncome(scope);
    const hasIn = !!inPts && inPts.some((p) => p.v != null);
    const inAt = (p) => (hasIn ? inPts.find((q) => q.y === p.y && q.m === p.m) : null);
    const has = (m) => pts.some((p) => p.m === m && p.v != null);
    const legend = trendLegend(pts, hasIn ? inPts : null);
    // Proposed and Revised sit a few pixels apart on a $0-based axis, so state the revision in words.
    const budgetPts = pts.filter((p) => p.m !== 'projection');
    const ly = budgetPts.length ? Math.max(...budgetPts.map((p) => p.y)) : null;
    const pv = pts.find((p) => p.y === ly && p.m === 'proposed' && p.v != null), rv = pts.find((p) => p.y === ly && p.m === 'revised' && p.v != null);
    const revision = pv && rv ? `<p class="trend-revision">${yl(ly)}: Proposed ${mny(pv.v)} → Revised ${mny(rv.v)}, ${deltaHTML(rv.v - pv.v, pv.v, mny)}</p>` : '';
    const notes = new Map(), what = trendWhat(scope), inWhat = SENT('trend_in_label');
    const rowsHtml = pts.map((p) => {
      const q = inAt(p), g = q && q.t && p.t ? q.v - p.v : null;
      return `<tr${p.m === 'projection' ? ' class="proj-row"' : ''}><th scope="row">${yl(p.y)}</th><td>${LABEL[p.m]}</td><td class="num">${p.t ? fig(p.t, { notes, what }) : '—'}</td>`
        + (hasIn ? `<td class="num">${q && q.t ? fig(q.t, { notes, what: inWhat }) : '—'}</td><td class="num">${g == null ? '—' : gapCell(g)}</td>` : '') + '</tr>';
    }).join('');
    const hasProj = has('projection');
    const projYs = pts.filter((p) => p.m === 'projection' && p.v != null).map((p) => p.y);
    const head = bare ? '' : `<h2 class="panel-title" id="tr-t">${esc(title)}</h2>`;
    const aria = `Totals by year, ${yl(pts[0].y)} to ${yl(pts[pts.length - 1].y)}. ${hasIn ? `${esc(SENT('trend_aria_series').replace('{out}', SENT('trend_out_label')).replace('{in}', SENT('trend_in_label').replace(/^./, (c) => c.toLowerCase())))} ` : ''}${[has('actual') && 'Solid line: actual.', has('budget') && 'Solid line: budget.', has('budgeted') && 'Solid line: budgeted.', has('projected') && 'Dashed line: projected.', has('proposed') && `Hollow diamond: proposed${rv ? '' : ', joined to the year before by a dashed line'}.`, has('revised') && 'Solid dot: revised, joined to the previous figure by a dashed line.'].filter(Boolean).join(' ')}${hasProj ? ` Dotted line with hollow points, on a shaded band: the projections, ${projYs.length > 1 ? `${yl(projYs[0])} and ${yl(projYs[projYs.length - 1])}` : yl(projYs[0])}.` : ''} The table below has the values.`;
    const headRow = `<tr><th scope="col">Year</th><th scope="col">Figure</th><th scope="col" class="num">${hasIn ? esc(SENT('trend_out_label')) : 'Total'}</th>`
      + (hasIn ? `<th scope="col" class="num">${esc(SENT('trend_in_label'))}</th><th scope="col" class="num">${esc(SENT('trend_gap_head'))}</th>` : '') + '</tr>';
    const inner = `${head}
      <p class="panel-note${bare ? ' panel-note-left' : ''}">${hasIn ? esc(SENT('trend_both_label')) : kindWordPlain()}${S.f ? ' · ' + esc(fn(S.f)) : ''}. ${SENT('years_note').replace('{projections}', hasProj ? ', then the projections' : '')}</p>
      ${legend}${revision}
      <div class="chart-box short"><canvas id="trend-chart" role="img" aria-label="${aria}"></canvas></div>
      <p class="trend-axis" id="trend-axis"></p>${spikeNotes(scope, S.k)}${projectionNote(scope, pts)}
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table"><thead>${headRow}</thead><tbody>${rowsHtml}</tbody></table></div>${gapNotes(notes)}${hasIn ? `<p class="panel-note after">${SENT('trend_gap_note')}</p>` : ''}</details>${bare || (S.f && S.f !== DEFAULT_FUND) ? '' : SENT('overview_forecast_note')}`;
    return bare ? inner : `<section class="panel" aria-labelledby="tr-t">${inner}</section>`;
  }
  function drawTrend() {
    const cv = $('trend-chart');
    if (!cv || !window.Chart || !trendScope) return;
    const inPts = trendBare ? null : trendIncome(trendScope); // the same test as trendHTML(), so the chart and its legend agree
    charts.push(trendChart(cv, trendData(trendScope), $('trend-axis'), false, inPts?.some((p) => p.v != null) ? inPts : null));
  }
  /* The trend line chart for a list of points ({ y, m, v }, v null where there is no figure): Totals by Year, and the
     history of one line item (lineHistory). `axisEl` receives the note that the axis does not start at zero; `count`
     charts positions, not money. `inPts` (the same list for the money coming in) draws the second line Totals by Year
     carries; a history passes none and draws one line. */
  function trendChart(cv, pts, axisEl, count = false, inPts = null) {
    const th = chartTheme();
    const yrs = [...new Set(pts.map((p) => p.y))];
    const projAt = new Set(pts.filter((p) => p.m === 'projection').map((p) => p.y));
    const main = yrs.map((y) => pts.find((p) => p.y === y && (p.m === 'actual' || p.m === 'projected' || p.m === 'budget' || p.m === 'budgeted')) || null);
    // Owner: where the money in is drawn beside the money out, the money in is SEL (green) and the money out is the
    // slate blue (--cat-6), and the out side's proposed diamond and projections take that colour too, so each side is
    // one colour with the same marks. A chart that draws one side only keeps today's colours: the line stays SEL.
    const inOn = !!inPts && inPts.some((p) => p.v != null);
    const outC = inOn ? PALETTE[5] || CMP : SEL, inC = SEL, prC = inOn ? outC : PALETTE[0], prjC = inOn ? outC : CMP;
    const dot = (m, c) => ({ label: LABEL[m], data: yrs.map((y) => pts.find((p) => p.y === y && p.m === m)?.v ?? null), borderColor: c, backgroundColor: c, showLine: false, pointRadius: 5, pointHoverRadius: 7 });
    const datasets = [{
      label: 'Actual / Projected', data: main.map((p) => p?.v ?? null), borderColor: outC, borderWidth: 2, tension: 0, spanGaps: true,
      pointRadius: 4, pointHoverRadius: 6, pointBorderColor: outC, pointBackgroundColor: (c) => (main[c.dataIndex]?.m === 'projected' ? SURFACE : outC),
      segment: { borderDash: (c) => (main[c.p1DataIndex]?.m === 'projected' ? [6, 4] : undefined) },
    }];
    // Proposed is a hollow ink diamond. Revised is the figure the page is about, so it is a solid dot in the side's
    // colour, joined to the last Actual/Projected point by a dashed line: the reader can see where the revision lands.
    // Where there is no revised figure (a proposal year, as in the County), the proposal is the newest figure, so it
    // gets the same dashed join.
    const prPt = pts.filter((p) => p.m === 'proposed' && p.v != null).pop();
    const rvPt = pts.filter((p) => p.m === 'revised' && p.v != null).pop();
    if (prPt && !rvPt) {
      const pi = yrs.indexOf(prPt.y), ai = main.map((p, i) => (p && p.v != null ? i : -1)).filter((i) => i >= 0 && i < pi).pop();
      if (ai != null) datasets.push({ label: LABEL.proposed, data: yrs.map((y, i) => (i === pi ? prPt.v : i === ai ? main[ai].v : null)), borderColor: prC, backgroundColor: prC, borderWidth: 2, borderDash: [6, 4], showLine: true, spanGaps: false, pointRadius: 0, pointHoverRadius: 0, pointHitRadius: 0 });
    }
    if (prPt) datasets.push({ ...dot('proposed', prC), pointStyle: 'rectRot', pointRadius: 7, pointHoverRadius: 9, backgroundColor: SURFACE, borderWidth: 2.5 });
    if (rvPt) {
      const ri = yrs.indexOf(rvPt.y), pi = main.map((p, i) => (p && p.v != null ? i : -1)).filter((i) => i >= 0 && i < ri).pop();
      datasets.push({ label: 'Revised', data: yrs.map((y, i) => (i === ri ? rvPt.v : i === pi ? main[pi].v : null)), borderColor: outC, backgroundColor: outC, borderWidth: 2, borderDash: [6, 4], showLine: true, spanGaps: false,
        pointRadius: (c) => (c.dataIndex === ri ? 8 : 0), pointHoverRadius: (c) => (c.dataIndex === ri ? 10 : 0), pointHitRadius: (c) => (c.dataIndex === ri ? 10 : 0), pointBorderColor: SURFACE, pointBorderWidth: 2 });
    }
    // Projections: a thin dotted line with hollow points, continuing from the newest year's figure in view
    // (Revised, else Proposed), over a shaded band labelled "Projection". On a one-side chart it is ink-gray, not the
    // side's colour: it is not the figure being read. Where the money in is drawn beside it, each line keeps its own
    // colour in the band, so the two projections stay distinguishable.
    const prPts = pts.filter((p) => p.m === 'projection' && p.v != null);
    if (prPts.length) {
      const nm = defaultMeasure(D.newest_year), anchor = pts.find((p) => p.y === D.newest_year && p.m === nm && p.v != null);
      const ai = anchor ? yrs.indexOf(anchor.y) : -1;
      const at = (i) => (i === ai ? anchor.v : prPts.find((p) => p.y === yrs[i])?.v ?? null);
      datasets.push({ label: LABEL.projection, data: yrs.map((_, i) => at(i)), borderColor: prjC, backgroundColor: SURFACE, borderWidth: 1.5, borderDash: [2, 4], showLine: true, spanGaps: false,
        pointStyle: 'circle', pointRadius: (c) => (c.dataIndex === ai ? 0 : 4), pointHoverRadius: (c) => (c.dataIndex === ai ? 0 : 6), pointHitRadius: (c) => (c.dataIndex === ai ? 0 : 8), pointBorderColor: prjC, pointBorderWidth: 1.5 });
    }
    // The money-in line (Totals by Year): the same marks in SEL green, the money out in the slate blue, so the gap
    // between the two lines reads by eye. Solid for the year's figures, dashed where the year is a projection of the
    // year's end, dotted with hollow points for the projection years.
    const inL = SENT('trend_in_label');
    if (inOn) {
      const im = yrs.map((y) => inPts.find((p) => p.y === y && (p.m === 'actual' || p.m === 'projected' || p.m === 'budget' || p.m === 'budgeted')) || null);
      const il = (m) => `${inL} · ${LABEL[m]}`;
      datasets.push({
        label: inL, data: im.map((p) => p?.v ?? null), borderColor: inC, borderWidth: 2, tension: 0, spanGaps: true,
        pointRadius: 4, pointHoverRadius: 6, pointBorderColor: inC, pointBackgroundColor: (c) => (im[c.dataIndex]?.m === 'projected' ? SURFACE : inC),
        segment: { borderDash: (c) => (im[c.p1DataIndex]?.m === 'projected' ? [6, 4] : undefined) },
      });
      // The year's other figures, as above: the proposal a hollow diamond, the revision a solid dot, each joined to the
      // year before by a dashed line, in the money-in colour.
      const iPr = inPts.filter((p) => p.m === 'proposed' && p.v != null).pop(), iRv = inPts.filter((p) => p.m === 'revised' && p.v != null).pop();
      if (iPr && !iRv) {
        const pi = yrs.indexOf(iPr.y), ai = im.map((p, i) => (p && p.v != null ? i : -1)).filter((i) => i >= 0 && i < pi).pop();
        if (ai != null) datasets.push({ label: il('proposed'), data: yrs.map((y, i) => (i === pi ? iPr.v : i === ai ? im[ai].v : null)), borderColor: inC, backgroundColor: inC, borderWidth: 2, borderDash: [6, 4], showLine: true, spanGaps: false, pointRadius: 0, pointHoverRadius: 0, pointHitRadius: 0 });
      }
      if (iPr) datasets.push({ label: il('proposed'), data: yrs.map((y) => inPts.find((p) => p.y === y && p.m === 'proposed')?.v ?? null), borderColor: inC, backgroundColor: SURFACE, showLine: false, pointStyle: 'rectRot', pointRadius: 7, pointHoverRadius: 9, borderWidth: 2.5 });
      if (iRv) {
        const ri = yrs.indexOf(iRv.y), pi = im.map((p, i) => (p && p.v != null ? i : -1)).filter((i) => i >= 0 && i < ri).pop();
        datasets.push({ label: il('revised'), data: yrs.map((y, i) => (i === ri ? iRv.v : i === pi ? im[pi].v : null)), borderColor: inC, backgroundColor: inC, borderWidth: 2, borderDash: [6, 4], showLine: true, spanGaps: false,
          pointRadius: (c) => (c.dataIndex === ri ? 8 : 0), pointHoverRadius: (c) => (c.dataIndex === ri ? 10 : 0), pointHitRadius: (c) => (c.dataIndex === ri ? 10 : 0), pointBorderColor: SURFACE, pointBorderWidth: 2 });
      }
      const iPrj = inPts.filter((p) => p.m === 'projection' && p.v != null);
      if (iPrj.length) {
        const nm = defaultMeasure(D.newest_year), anchor = inPts.find((p) => p.y === D.newest_year && p.m === nm && p.v != null);
        const ai = anchor ? yrs.indexOf(anchor.y) : -1;
        const at = (i) => (i === ai ? anchor.v : iPrj.find((p) => p.y === yrs[i])?.v ?? null);
        datasets.push({ label: il('projection'), data: yrs.map((_, i) => at(i)), borderColor: inC, backgroundColor: SURFACE, borderWidth: 1.5, borderDash: [2, 4], showLine: true, spanGaps: false,
          pointStyle: 'circle', pointRadius: (c) => (c.dataIndex === ai ? 0 : 4), pointHoverRadius: (c) => (c.dataIndex === ai ? 0 : 6), pointHitRadius: (c) => (c.dataIndex === ai ? 0 : 8), pointBorderColor: inC, pointBorderWidth: 1.5 });
      }
    }
    const band = { id: 'projBand', beforeDatasetsDraw(chart) {
      if (!projAt.size) return;
      const xs = chart.scales.x, { top, bottom, right } = chart.chartArea, first = yrs.findIndex((y) => projAt.has(y));
      const left = first > 0 ? (xs.getPixelForValue(first - 1) + xs.getPixelForValue(first)) / 2 : chart.chartArea.left;
      const g = chart.ctx; g.save(); g.fillStyle = TRACK; g.fillRect(left, top, right - left, bottom - top);
      g.fillStyle = MUTED; g.font = `600 12px ${getComputedStyle(document.documentElement).getPropertyValue('--font')}`; g.textBaseline = 'bottom'; g.fillText('Projection', left + 6, bottom - 4); g.restore(); // at the foot: the line runs high
    } };
    // The line chart does not start at zero (a line shows movement, not size), so the axis says where it starts.
    // The floor sits just under the lowest figure — 3% of margin, rounded down to two significant figures — so the
    // lines fill the plot instead of a decade below them (owner, 2026-12-15: the School's five projected years were
    // squeezed into the top half of a $100M–$400M box). A count of positions under ten keeps its zero.
    const vals = [...pts, ...(inOn ? inPts : [])].map((p) => p.v).filter((v) => v != null && v > 0);
    let yMin = 0;
    if (vals.length) {
      const low = Math.min(...vals);
      if (!(count && low < 10)) {
        const lo = low * 0.97, step = 10 ** (Math.floor(Math.log10(lo)) - 1);
        yMin = Math.max(0, Math.floor(lo / step) * step);
      }
    }
    // A line chart of money gives its ticks the decimals their spacing needs, so none of them repeats (moneyTicks).
    let tickFmt = null, tickSource = null;
    const tickText = (n, ticks) => {
      if (count) return fmtN(n);
      if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); }
      return tickFmt(n);
    };
    const val = (n) => (count ? fmtN(n) : money(n));
    if (axisEl) axisEl.textContent = yMin > 0 ? `The vertical axis starts at ${count ? `${fmtN(yMin)} positions` : short(yMin)}, not zero.` : '';
    return new Chart(cv, { type: 'line', data: { labels: yrs.map(yl), datasets }, plugins: [band],
      options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => (c.datasetIndex === 0 ? `${LABEL[main[c.dataIndex].m]}: ${val(c.raw)}` : `${c.dataset.label}: ${val(c.raw)}`) } } },
        scales: { x: { offset: true, ticks: { color: (c) => (projAt.has(yrs[c.index]) ? MUTED : INK) }, grid: { color: th.grid } }, y: { beginAtZero: yMin === 0, min: yMin || undefined, ticks: { color: th.tick, precision: count ? 0 : undefined, callback: (n, i, ticks) => tickText(n, ticks) }, grid: { color: th.grid } } } } });
  }
  /* ---------- A line far above the years either side of it (e.g. 2025 Building Permits) ----------
     Along the Actual / Projected line (then the newest year's figure), a line whose amount in one year is at least
     SPIKE_X times its amount in both the year before and the year after (both printed and above zero), where the jump
     is at least SPIKE_SHARE of its fund's total of that kind that year. Found from the lines, never typed in; named under
     Totals by Year and on What changed. check_dataset.py lists the same lines. */
  const SPIKE_X = 2, SPIKE_SHARE = 0.05;
  const spikeCache = new Map();
  const trendKeys = () => years().slice().sort((a, b) => a - b)
    .map((y) => { const m = ['actual', 'projected'].find((x) => series(key(y, x))) || (y === D.newest_year ? defaultMeasure(y) : null); return m ? key(y, m) : null; })
    .filter(Boolean);
  function lineSpikes(kind) {
    if (spikeCache.has(kind)) return spikeCache.get(kind);
    const ks = trendKeys();
    const by = ks.map((k) => {
      const m = new Map(), tot = new Map();
      for (const r of rows(k)) {
        if (!ofKind(r, kind)) continue; // per fund: draws and transfers are not income
        tot.set(r.fund, (tot.get(r.fund) || 0) + r.v);
        const id = `${r.fund}|${r.code}`, g = m.get(id);
        if (g) g.v += r.v; else m.set(id, { k, v: r.v, d: r.d, p: r.p, r });
      }
      return { m, tot };
    });
    const out = [];
    for (let i = 1; i < ks.length - 1; i++) {
      for (const [id, x] of by[i].m) {
        const a = by[i - 1].m.get(id), b = by[i + 1].m.get(id);
        if (!a || !b || a.v <= 0 || b.v <= 0) continue;
        const nb = Math.max(a.v, b.v);
        if (x.v >= SPIKE_X * nb && x.v - nb >= SPIKE_SHARE * by[i].tot.get(x.r.fund)) {
          out.push({ k: x.k, v: x.v, d: x.d, p: x.p, prev: a, next: b, code: x.r.code, name: x.r.name, fund: x.r.fund, unit: x.r.unit, od: x.r.od });
        }
      }
    }
    spikeCache.set(kind, out);
    return out;
  }
  // The spikes inside a scope (the Fund selector, and a department or bureau). A bureau page covers all its funds.
  const spikesIn = (kind, scope = {}, k = null) => lineSpikes(kind).filter((s) => (!k || s.k === k)
    && (scope.unit != null ? s.unit === scope.unit : (!S.f || s.fund === D.funds.indexOf(S.f)) && (scope.dept == null || s.od === scope.dept)));
  // "Building Permits brought in $9.03M in 2025 Actual, against $1.34M in 2024 Actual and $1.94M in 2026 Projected"
  function spikeSentence(s, kind) {
    const at = (x) => `${src(mny(x.v), x.k, x.d, x.p)} in ${esc(seriesLabel(x.k))}`;
    return `${S.f ? '' : `${esc(D.funds[s.fund])} `}${esc(s.name)} ${kind === 'revenue' ? 'brought in' : 'came to'} ${at(s)}, against ${at(s.prev)} and ${at(s.next)}`;
  }
  // What the budget book says about that line in that year, where data/line_notes.csv records it (changes.json line_notes).
  const spikeContext = (s) => (CH?.line_notes || [])
    .filter((n) => key(n.year, n.figure) === s.k && n.account === s.code)
    .map((n) => ` ${esc(n.text)} <span class="wc-srcnote">${srcDoc('Budget book', n.d, n.p)}</span>`).join('');
  const spikeNotes = (scope, kind, inYears = null) => spikesIn(kind, scope).filter((s) => !inYears || inYears.has(parseKey(s.k).y)).map((s) => `<p class="trend-spike"><strong>${esc(yl(parseKey(s.k).y))} stands out:</strong> ${spikeSentence(s, kind)}.${spikeContext(s)}</p>`).join('');

  /* What a scope's total is called in a gap note ("General Fund spending", "Public Safety spending"). */
  function trendWhat(scope) {
    const name = scope.unit != null ? unitLabel(scope.unit) : scope.dept != null ? O.departments[scope.dept].name : fn(S.f) || CFG.short;
    const fund = (scope.unit == null && S.f && (scope.dept != null)) ? ` (${fn(S.f)})` : '';
    return `${name}${fund} ${kindWordPlain().toLowerCase()}`;
  }

  /* ---------- Reserve draw: the primary fund's revenue includes money taken from the reserve ----------
     These are the revenue lines the government's income rules class `draw`. The amount is summed from the lines
   * of the chosen figure, never typed in. scripts/check_dataset.py checks it against the CSVs and the reserve page. */
  /* The government's own "money drawn from savings" rule, from mapping/income_rules.csv (class `draw`), carried as
     budget.json `not_income` over the accounts list. No account number is written here, and the lines' printed name
     is the one the accounts list carries for them (drawName). */
  let drawSet = null, drawNm = '', drawFor = null;
  const drawCodes = () => {
    if (!drawSet || drawFor !== D) {
      const dl = Object.entries(D.not_income || {}).filter(([, c]) => c === 'draw').map(([i]) => D.accounts[+i] || []);
      drawSet = new Set(dl.map((a) => a[0])); drawNm = (dl[0] || [])[1] || ''; drawFor = D;
    }
    return drawSet;
  };
  const drawName = () => { drawCodes(); return drawNm; }; // the draw lines' printed name, as the budget books spell it
  const drawQuoted = () => `“${drawName()}”`; // that name in typographic quotes, for the sentences that quote it
  const isDraw = (r) => drawCodes().has(r.code);
  function reserveDraw(k, fundIdx) {
    const l = rows(k).filter((r) => isDraw(r) && (fundIdx == null || r.fund === fundIdx));
    if (!l.length) return null;
    const v = sum(l);
    return v > 0 ? { v, ...firstPage(l) } : null;
  }
  const millions = (n) => `$${(n / 1e6).toFixed(1)}M`;
  /* Where the draw comes from, as the reserve page prints it (D.reserve, from data/processed/fund_balance_*.csv):
     when the page has an adjustment line named by the government's text `data_center_line` and that plus the operating
     deficit equals the draw, the draw is shown as its total with the dedicated part in parentheses. Otherwise null: the
     total alone, as before (always, for a government with no such line). The page's line matches when its label
     contains that name, whatever the capitalisation. check_dataset.py checks both parts against the fund balance CSV
     and that they add up to the draw. */
  const dcLine = () => SENT('data_center_line').toLowerCase(), dcSource = () => SENT('data_center_source');
  function drawParts(k, drawV) {
    if (!D.reserve || !drawV || !dcLine()) return null;
    const { y, m } = parseKey(k), e = resFind(y, m);
    const sur = e?.lines.find((l) => l.t === 'surplus'), dc = e?.lines.find((l) => l.t === 'adjustment' && l.l.toLowerCase().includes(dcLine()));
    if (!sur || !dc || sur.v >= 0 || dc.v >= 0 || Math.abs(-(sur.v + dc.v) - drawV) > 5) return null;
    return { res: { v: -sur.v, d: e.doc, p: sur.p }, dc: { v: -dc.v, d: e.doc, p: dc.p } };
  }
  /* The government's reserve, under the name its own Fund list gives it (City: "Reserve Fund"; County: "General Fund
     Balance"): every sentence about money drawn to cover a gap says this, never "savings". */
  const reserveFund = () => (D.reserve && D.reserve.name) || 'reserve fund';
  // "($1.9M of it from <the dedicated revenue>)" and "$4.7M drawn from the reserve fund ($1.9M of it from <the dedicated revenue>)":
  // the total first, the dedicated part in parentheses, both linked to the reserve page.
  const drawDC = (P, f = millions) => `(${srcDoc(f(P.dc.v), P.dc.d, P.dc.p)} of it from ${dcSource()})`;
  const drawSplit = (P, f = millions) => `${srcDoc(f(P.res.v + P.dc.v), P.res.d, P.res.p)} drawn from the ${esc(reserveFund())} ${drawDC(P, f)}`;
  // Label under a draw line: which part it is, where its amount matches one.
  function drawLineLabel(k, v) {
    const P = drawParts(k, reserveDraw(k, D.funds.indexOf(DEFAULT_FUND))?.v);
    if (P && Math.abs(v - P.dc.v) < 0.5) return `Drawn from the ${esc(reserveFund())}: ${dcSource()} (${V('reserve_document')})`;
    if (P && Math.abs(v - P.res.v) < 0.5) return `Drawn from the ${esc(reserveFund())} (${V('reserve_document')})`;
    return `Money drawn from the ${esc(reserveFund())}`;
  }
  function drawNote(k) {
    if (!D.reserve) return '';
    const gf = D.funds.indexOf(DEFAULT_FUND);
    if (gf < 0 || S.f !== D.funds[gf]) return ''; // the draw sits in the primary fund; shown on that view
    const dr = reserveDraw(k, gf);
    if (!dr) return '';
    const P = drawParts(k, dr.v);
    return `<p class="draw-note">${P ? `Balanced by ${drawSplit(P)}, as the ${esc(V('reserve_document'))} shows (the budget's ${drawQuoted()} lines).` : `Balanced by drawing ${src(millions(dr.v), k, dr.d, dr.p)} from the ${esc(reserveFund())} (the budget's ${drawQuoted()} line).`} <a href="${esc(homeHash({ f: D.reserve.name }))}">See the ${esc(D.reserve.name)}</a></p>`;
  }
  const ownFunds = () => V('self_possessive', 'its');
  const andList = (a) => (a.length < 3 ? a.join(' and ') : `${a.slice(0, -1).join(', ')} and ${a[a.length - 1]}`);
  const lineTag = (ai) => ({ charge: `Charged to another of ${ownFunds()} funds`, transfer: `Transfer from another of ${ownFunds()} funds: not counted as income` }[nonIncome(ai)] || '');
  /* Under an income total: what is worth knowing about the change in income. Tax changes for the year in view (City:
     changes.json `policy`, from data/policy_notes.csv, where the scope holds the tax's line; County: the context facts'
     tax increase and rate) and the income lines that changed most against the comparison. Income only: nothing here
     mentions money drawn from savings or transfers, which are not income. */
  const INCOME_TOP = 3;
  // County: "rises from 2.911 to 3.201 mills, a 10% tax increase", from the context facts (null for another year).
  function countyTax(y) {
    if (!has('context_facts') || !D.context || y !== D.context.year) return null;
    const inc = ctxFact('tax_increase'), now = ctxFact(`millage_${y}`), was = ctxFact(`millage_${y - 1}`);
    return inc && now && was ? `rises from ${ctxLink(was, was.v.toFixed(3))} to ${ctxLink(now, `${now.v.toFixed(3)} mills`)}, a ${ctxLink(inc, `${inc.v}%`)} tax increase` : null;
  }
  /* The headline's closing sentence about the tax rate, in plain words and from whichever source the tax tiles use:
     a policy row's rate pair, or the context facts' millage for the newest year. A percentage rate is named by its
     two rates; a millage is not itself a percentage, so the size of the change goes in front of them. */
  function taxSentence(k) {
    // Only where the tax tiles are shown (the primary fund or All funds, where the taxes are): a utility fund's deck
    // has no tax line to speak of.
    if (S.f && S.f !== DEFAULT_FUND) return '';
    const { y, m } = parseKey(k);
    const pol = (CH?.policy || []).filter((x) => x.year === y && x.figure === m && x.rate_to != null && Number.isFinite(+x.rate_from))
      .sort((a, b) => Math.abs(b.rate_to - b.rate_from) - Math.abs(a.rate_to - a.rate_from))[0];
    let from = null, to = null, unit = '%', item = '';
    if (pol) {
      from = +pol.rate_from; to = +pol.rate_to; unit = pol.unit || '%'; item = pol.item || 'tax';
    } else if (has('context_facts') && y === D.context.year) {
      const now = ctxFact(`millage_${y}`), was = ctxFact(`millage_${y - 1}`);
      if (now && was) { from = was.v; to = now.v; unit = 'mills'; item = 'real estate tax'; }
    }
    if (from == null || to == null || from === to) return '';
    const verb = to > from ? 'raises' : 'cuts', word = esc(String(item).toLowerCase());
    if (unit === 'mills') {
      const p = from ? Math.abs((to - from) / from) * 100 : null;
      // Mills as the form prints them (25.4775 → 26.6749), not rounded to three places.
      return ` The budget also ${verb} the ${word}${p == null ? '' : ` ${p.toFixed(1)}%`}, from ${rateNum(from)} to ${rateNum(to)} mills.`;
    }
    return ` The budget also ${verb} the ${word} from ${from.toFixed(2)}% to ${to.toFixed(2)}%.`;
  }
  /* The Income view's tax-change tiles in "What changed", shaped like the Income change tile: the change with its arrow,
     then the rate before → after. City and School: changes.json `policy` rows with a rate (rate_from, rate_to, unit) or
   * only a change in percent (change_pct); County: the context facts' rates, and for a year they do not cover (2027) the
   * rate rows mapping/tax_rates.csv keeps for the tax page. General Fund or All funds only, where the tax is. */
  function taxTiles(k) {
    if (S.f && S.f !== DEFAULT_FUND) return [];
    const { y, m } = parseKey(k), lbl = esc(seriesLabel(k)), out = [];
    if (has('context_facts')) {
      const now = D.context && y === D.context.year ? ctxFact(`millage_${y}`) : null, was = now ? ctxFact(`millage_${y - 1}`) : null;
      if (now && was) {
        const mills = (n) => `${n.toFixed(3)} mills`;
        out.push(['Real estate tax', deltaHTML(now.v - was.v, was.v, mills), `${yl(y - 1)} ${ctxLink(was, mills(was.v))} → ${lbl} ${ctxLink(now, mills(now.v))}${taxLinkHTML(CFG.route, 'real_estate')}`,
          { from: was.v, to: now.v, unit: 'mills' }]);
        return out;
      }
      // The context facts describe one year (the County's, 2026). A newer budget's rate is still printed, in the
      // resolution that set it, and mapping/tax_rates.csv carries it for the tax page: the block reads it below
      // rather than going blank for the newest year.
    }
    const ps = (CH?.policy || []).filter((x) => x.year === y && x.figure === m && (x.rate_to != null || x.change_pct != null));
    for (const it of [...new Set(ps.map((x) => x.item))]) {
      const x = ps.find((q) => q.item === it);
      const at = (t) => (x.d != null ? srcDoc(t, x.d, x.p) : t);
      const re = taxRow(CFG.route, 'real_estate', y), onRoll = re && x.account && re.account === x.account ? reassessNoteHTML(y) : '';
      const from = (/^user-provided/i.test(x.source) ? '<br><span class="muted">From the city\'s proposal; not printed in the budget book.</span>' : '') + (onRoll || taxLinkHTML(CFG.route, null, x.account));
      if (x.rate_to != null) {
        // Mills to four decimals where the form prints them (25.4775 → 26.6749): two would round the School's rate.
        const r = (n) => (x.unit === '%' ? `${n.toFixed(2)}%` : `${rateNum(n)} mills`);
        out.push([esc(it), deltaHTML(x.rate_to - x.rate_from, x.rate_from, (n) => (x.unit === '%' ? `${n.toFixed(2)} points` : `${n.toFixed(2)} mills`)), `${yl(y - 1)} ${r(x.rate_from)} → ${lbl} ${at(r(x.rate_to))}${from}`,
          { from: x.rate_from, to: x.rate_to, unit: x.unit }]);
      } else {
        const d = x.change_pct;
        out.push([esc(it), deltaHTML(d, null, (n) => `${n}%`), d ? `${at(`Rate ${d > 0 ? 'up' : 'down'} ${Math.abs(d)}%`)} from ${yl(y - 1)} to the ${lbl}.${from}` : `Rate unchanged from ${yl(y - 1)}. ${at(esc(x.text))}${from}`]);
      }
    }
    // A year the context facts and the policy notes do not cover, but the rate rows do (the County's 2027 resolution sets
    // 1.802 mills where its context stops at 2026): the same rows the tax page reads, so the two cannot disagree. A note
    // with change_pct 0 (the County's "no tax increase") gives "No change" and the two rates, not a dollars-per-$1,000
    // figure a reassessment would make meaningless.
    if (!out.length) {
      const now = taxRow(CFG.route, 'real_estate', y), was = taxRow(CFG.route, 'real_estate', y - 1);
      if (now && was) {
        // The note for this year's levy against the year before: the pair the tile shows, whatever Compare with holds.
        const note = taxNoteFor() || taxNoteYear(y), pct = note && note.change_pct != null ? note.change_pct : null;
        // A rate on the reassessed values against one on the old roll is never compared in mills (AGENTS.md tax rule).
        const revalued = revaluedPair(now, was), T = BASE.site.tax_estimate || {};
        const big = revalued
          ? `<span class="flat">${esc(pct === 0 ? T.reassessed_no_change || 'No change' : pct != null ? '' : T.reassessed_not_comparable || '')}</span>${pct != null && pct !== 0 ? deltaHTML(pct, 0, (x) => `${x}%`) : ''}`
          : pct != null ? deltaHTML(pct, 0, (x) => `${x}%`) : deltaHTML(now.rate - was.rate, was.rate, (n) => `${n.toFixed(2)} mills`);
        const what = revalued ? (pct === 0 ? ', the revenue-neutral rate on the reassessed values' : ', on the reassessed values') : '';
        out.push(['Real estate tax', big,
          `${yl(y - 1)} ${rateHTML(was)} → ${lbl} ${rateHTML(now)}${what}${reassessNoteHTML(y) || taxLinkHTML(CFG.route, 'real_estate')}`]);
      }
    }
    return out;
  }
  /* Whether a rate pair straddles a real reassessment: the later rate is levied on the reassessed roll (site.yaml
     tax_estimate.reassessment_year) and the earlier on the roll before it. A rate row's assessed_year changing from one
     year to the next is not a reassessment (the School's rows carry each year's own roll; its rises are Act 1 increases). */
  function revaluedPair(now, was) {
    const R = BASE.site.tax_estimate?.reassessment_year;
    return !!(R && now && was && now.assessed_year != null && was.assessed_year != null && now.assessed_year >= R && was.assessed_year < R);
  }
  // The reassessment year, for a government whose rate for that year is on the reassessed roll (not the School's 2026–27,
  // levied on the 2026 roll).
  const reassessedYear = (y) => { const R = BASE.site.tax_estimate?.reassessment_year, r = taxRow(CFG.route, 'real_estate', y); return !!(R && y === R && r && r.assessed_year >= R); };
  /* Under a property tax tile for that year: the levy's change says nothing about one bill, so the tile says so and links
     to the tax page (site.yaml tax_estimate.reassessed_bill_note and reassessed_link). '' for any other year. */
  function reassessNoteHTML(y) {
    const T = BASE.site.tax_estimate || {};
    if (!reassessedYear(y) || !T.reassessed_bill_note) return '';
    return `<br><span class="reassess-note">${taxFill(T.reassessed_bill_note)} <a class="tax-link" href="${esc(eh('tax'))}">${esc(T.reassessed_link || '')}</a></span>`;
  }
  // The government's note on the year's levy against the year before (notes/change_notes.csv kind tax with change_pct).
  const taxNoteYear = (y) => (D.change_notes || []).find((n) => n.kind === 'tax' && n.to_year === y && n.from_year === y - 1 && n.change_pct != null && n.placement !== 'tax') || null;
  /* Home Rule Charter § 8.08, the 6% limit on tax revenue (budget.json `tax_limit`, scripts/tax_limit.py; City only).
   * Each budget made under the charter is tested in the build: its General Fund tax revenue (the lines counted in
     data/tax_limit_lines.csv) against the same book's figure for the year before (config/tax_limit.json). Over the limit:
     ink with a ▲ sign over a 1px ink rule, not ledger red (a legal threshold passed, not a shortfall; never color alone).
     Within it: one calm muted line. Years before the charter's first budget have no test and show nothing. Every flag
     links to the test on How the City budget is made. */
  const TLIM = () => (has('tax_limit') && D.tax_limit) || null;
  function tlTest(y, m) {
    const T = TLIM(); if (!T) return null;
    const ts = T.tests.filter((t) => t.year === y);
    return ts.find((t) => t.measure === m) || ts.find((t) => t.newest) || null; // an earlier year: its budget as tested
  }
  const tlLabel = (t) => (t.year === D.newest_year ? `${yl(t.year)} ${LABEL[t.measure]}` : `${yl(t.year)} budget`);
  const tlBase = (t) => `${yl(t.base.year)} ${LABEL[t.base.measure]}`;
  const tlScope = () => !S.f || S.f === DEFAULT_FUND; // the primary fund or All funds, where the taxes are
  const tlCite = (s) => (calB() ? cites(s) : `(§&nbsp;${esc(s)})`);
  const tlSec = (s) => (calB() ? cite(s, s) : esc(s)); // "Section 13.14", the number linked
  const tlFill = (t, v) => t.replace(/\{(\w+)\}/g, (m, k) => (v[k] != null ? v[k] : m)); // the limit's sentences from tax_limit.yaml: {cite}, {section}
  function taxLimitFlag(t) {
    if (!t) return '';
    const T = TLIM(), pct = fmtPct(t.change_pct, true);
    const more = calB() ? ` <a class="tl-more" href="${esc(eh(`${calB().home_rule ? 'home-rule' : 'budget-calendar'}?s=cal-limit-test`))}">How this is worked out</a>` : '';
    if (!t.over) return `<p class="tl-flag tl-within">${esc(tlLabel(t))}: within the ${T.limit_pct}% tax revenue limit, ${pct} from ${esc(tlBase(t))}.${more}</p>`;
    const tr = T.transition && T.transition_note && T.transition.budget_years.includes(t.year)
      ? `<p class="tl-note">${tlFill(T.transition_note, { section: tlSec(T.transition.section) })}</p>` : '';
    // A budget the governing body has adopted no longer needs a vote: its own note (government.yaml `text.adoption.limit_note`).
    const ado = adoptionOf(t.year, t.measure);
    const wv = ado ? (ado.limit_note ? `${esc(ado.limit_note)} ` : '') : T.waiver_note ? `${tlFill(T.waiver_note, { cite: tlCite(T.section) })} ` : '';
    return `<div class="tl-flag tl-over"><p class="tl-head"><span class="tl-sign" aria-hidden="true">▲</span> Exceeds the ${T.limit_pct}% tax revenue limit</p>
      <p class="tl-sub">${wv}In the ${esc(tlLabel(t).replace(/ budget$/, ''))} budget, ${pfName()} tax revenue is up ${fmtPct(t.change_pct)} from ${esc(tlBase(t))}.${more}</p>${tr}</div>`;
  }
  function incomeHighlights(k, scope = {}) {
    if (S.k !== 'revenue' || !series(k)) return '';
    const f = D.funds.indexOf(S.f), all = f < 0;
    const inScope = (r) => isIncome(r, all) && (scope.unit != null || all || r.fund === f) && (scope.dept == null || r.od === scope.dept) && (scope.unit == null || r.unit === scope.unit);
    const cur = rows(k).filter(inScope), codes = new Set(cur.map((r) => r.code)), { y, m } = parseKey(k);
    const out = [];
    // Tax changes
    if (CH && (CH.policy || []).length) {
      const ps = (CH.policy || []).filter((x) => x.year === y && x.figure === m && (!x.account || codes.has(x.account)));
      for (const it of [...new Set(ps.map((x) => x.item))]) {
        const x = ps.find((q) => q.item === it);
        const srcTxt = x.d != null ? ` ${srcDoc('Source', x.d, x.p)}` : /^user-provided/i.test(x.source) ? ' <span class="muted">(from the city\'s proposal; not printed in the budget book)</span>' : '';
        out.push(`<strong>${esc(it)}:</strong> ${esc(x.text)}${srcTxt}`);
      }
    }
    if (has('context_facts') && D.context && y === D.context.year && (all || S.f === DEFAULT_FUND) && scope.dept == null && scope.unit == null) {
      const ct = countyTax(y);
      if (ct) out.push(`<strong>Real estate tax:</strong> the rate ${ct}.`);
    }
    // The income lines that changed most against the comparison
    if (S.c && series(S.c)) {
      const by = new Map();
      const add = (r, side) => { const g = by.get(r.code) || { name: r.name, where: r.unit != null ? O.units[r.unit].name : D.departments[r.dept], sel: null, cmp: null }; if (!g[side]) g[side] = { v: 0, d: r.d, p: r.p }; g[side].v += r.v; by.set(r.code, g); };
      cur.forEach((r) => add(r, 'sel'));
      rows(S.c).filter(inScope).forEach((r) => add(r, 'cmp'));
      const moves = [...by.values()].map((g) => ({ ...g, dv: (g.sel?.v || 0) - (g.cmp?.v || 0) })).filter((g) => Math.round(g.dv) !== 0)
        .sort((a, b) => Math.abs(b.dv) - Math.abs(a.dv)).slice(0, INCOME_TOP);
      const twice = (g) => moves.filter((x) => x.name === g.name).length > 1; // the same name in two departments: say which
      if (moves.length) out.push(`<strong>Largest changes from ${esc(seriesLabel(S.c))}:</strong> ${andList(moves.map((g) => { const at = g.sel ? src(mny(Math.abs(g.dv)), k, g.sel.d, g.sel.p) : src(mny(Math.abs(g.dv)), S.c, g.cmp.d, g.cmp.p); return `${esc(g.name)}${twice(g) ? ` (${esc(g.where)})` : ''} ${g.dv > 0 ? 'up' : 'down'} ${at}${g.sel ? '' : ' (no longer budgeted)'}${g.cmp ? '' : ' (new)'}`; }))}.`);
    }
    return out.length ? `<div class="income-notes">${out.map((t) => `<p class="draw-note">${t}</p>`).join('')}</div>` : '';
  }
  /* A fund's income as its book prints it. The primary fund's income is the site's own sum of its income lines; where
     the reserve page prints the same year's Revenues total (the City's p. 35, "Proposed Revenues: 2027") and the two
     agree to $5 of rounding, the printed figure is shown and used in every sum, so income + the printed draw lines =
     spending with no $1 drift. Any other total, or a Revenues line that also counts transfers in (reserveTie), is
     returned unchanged. */
  function printedIncome(t, k, fi) {
    if (!t || t.x || !D.reserve?.entries || fi < 0 || fi !== D.funds.indexOf(primFund())) return t;
    const { y, m } = parseKey(k), e = resFind(y, m), rev = e?.lines.find((l) => l.t === 'revenues');
    if (!rev || rev.calc || Math.abs(rev.v - t.v) > 5) return t;
    return { ...t, v: rev.v, x: { row: true }, d: e.doc, p: rev.p, flag: false };
  }
  /* Under the "How the Balance Changes" table, where the General Fund's income differs from the projection's Revenues line.
     Income leaves out the draw from savings, as the projection does; the projection's Revenues also count any transfers
     in from the utility funds, which income leaves out. No note when the two agree. */
  function reserveTie(e) {
    const k = key(e.year, e.measure), rev = e.lines.find((l) => l.t === 'revenues');
    if (!rev || !series(k)) return '';
    const gf = D.funds.indexOf(DEFAULT_FUND), gr = rows(k).filter((r) => r.fund === gf);
    const gfT = totalOf(gr.filter((r) => isIncome(r)), k), tr = gr.filter((r) => isRevenue(r) && nonIncome(r.ai) === 'transfer' && r.v);
    const trV = sum(tr), gap = Math.round(rev.v - gfT.v);
    if (Math.abs(gap) <= 5) return '';
    const fp = firstPage(tr), ties = tr.length && Math.abs(rev.v - gfT.v - trV) <= 5;
    const why = ties ? ` The difference is the ${src(mny(trV), k, fp.d, fp.p)} transferred in from the utility funds. The projection counts it as revenue. This site does not count transfers as income.`
      : ` The difference, ${money(Math.abs(gap))}, is not explained by the budget's lines.`;
    return `<p class="hint tie-note">The ${esc(DEFAULT_FUND)} pages show ${fig(gfT)} of income for ${esc(resLabel(e))}, not the ${srcDoc(money(rev.v), e.doc, rev.p)} on the Revenues line above.${why} <a href="${esc(homeHash({ f: DEFAULT_FUND, k: 'revenue', y: e.year, m: e.measure }))}">See ${esc(DEFAULT_FUND)} income</a></p>`;
  }

  /* ---------- Reserve Fund (General Fund balance) ---------- */
  const resFind = (y, m) => D.reserve.entries.find((e) => e.year === y && e.measure === m);
  const resEnd = (e) => e.lines.find((l) => l.t === 'ending');
  const resLabel = (e) => `${yl(e.year)} ${e.proposed ? 'Proposed' : e.measure === 'actual' && e.basis === 'unaudited' ? 'Actual (unaudited)' : LABEL[e.measure]}`;
  const resBookYear = (e) => (D.books.find((b) => b.doc === D.docs[e.doc]) || {}).year;
  // What a source document is called in link titles: a budget book, or a budget resolution or an audited report.
  const auditedDoc = (d) => !!((D.actuals || {}).rows || []).some((x) => x.doc === d)
    || !!((D.audited_debt || {}).rows || []).some((x) => x.doc === d);
  const docTitle = (d) => {
    const f = D.docs[d], r = (D.reserve?.sources || []).find((x) => x.file === f), a = /^County-ACFR-(\d{4})/.exec(f);
    if (/Presentation\.pdf$/.test(f)) return `${D.context?.year || ''} budget presentation`.trim();
    return r ? `budget resolution (${r.resolution})` : a ? `${a[1]} audited annual report`
      : auditedDoc(d) ? 'audited annual report' : docLabel(d);
  };
  const srcDoc = (text, d, p) => `<a class="src" href="${pdfHref(d, p)}" target="_blank" rel="noopener" title="View in the ${esc(docTitle(d))}" aria-label="${esc(text)}: open source page in the ${esc(docTitle(d))}">${text}</a>`;
  /* ---------- Hand-written change notes, and the automatic "what else changed" ----------
     One row per note per page (governments/<id>/notes/change_notes.csv). A note shows only on the pair it names: the
     later year and (when set) its figure must match the Budget year in view, and the earlier year and figure must match
     Compare with. The tax page has no pair control, so its notes are year-scoped to the newest year. Notes and the
     automatic highlights share one bulleted summary (`.wc-sum`, the same component a department page's What changed
     uses): a bold run-in label, muted bullets, and a source link where the note has one. */
  const noteYear = (k) => (k ? +String(k).split('|')[0] : null);
  function notesFor(placement, target = '') {
    const all = D.change_notes || [];
    return all.filter((n) => {
      if (n.placement !== placement) return false;
      if (target ? !(n.target === target || (placement === 'fund' && n.target === fn(target))) : n.target) return false;
      if (placement === 'tax') return n.to_year === D.newest_year;
      if (n.to_year !== S.y || (n.to_figure && n.to_figure !== S.m)) return false;
      return n.from_year === noteYear(S.c) && (!n.from_figure || n.from_figure === String(S.c).split('|')[1]);
    });
  }
  function noteItems(placement, target = '', { hideTax = false } = {}) {
    return notesFor(placement, target).filter((n) => !(hideTax && n.kind === 'tax'))
      .map((n) => `<li><strong>${esc(n.label || 'Note')}:</strong> ${esc(n.text)}${noteLinks(n, true)}</li>`);
  }
  // A note's links: its book page (`source`), and the moment in a meeting video it cites (`source_ref`, as `ref`), where
  // the government's meetings.json holds it. A note with neither is commentary.
  function noteLinks(n, commentary = false) {
    const page = n.d != null ? srcDoc('Source', n.d, n.p) : '', vid = n.ref ? mtNote(n.ref) : '';
    return (page ? ` ${page}` : '') + (vid ? ` ${vid}` : '') + (!page && !vid && commentary ? ' <span class="muted">(commentary)</span>' : '');
  }
  const taxNoteFor = () => [...notesFor('home'), ...notesFor('changes')].find((n) => n.kind === 'tax') || null;
  const taxTileShown = (k) => !!(taxNoteFor()?.change_pct != null || taxTiles(k).length);
  const changeSummaryHTML = (items) => {
    const list = items.filter(Boolean);
    return list.length ? `<ul class="wc-sum">${list.join('')}</ul>` : '';
  };
  /* The tiles, as one ruled ledger. A tile flagged `pair` (the largest increase and the largest cut) is drawn in a
     `.wc-pair` row: the two sit side by side at every width, in every layout, so the reader compares them directly.
     One flagged on its own is an ordinary tile. */
  const tileInner = ([h, big, sub]) => `<h2 class="wc-tile-h">${h}</h2><p class="wc-tile-v">${big}</p><p class="wc-tile-s">${sub}</p>`;
  const tileHTML = (t) => `<li class="wc-tile">${tileInner(t)}</li>`;
  const tileListHTML = (tiles) => {
    const out = [];
    for (let i = 0; i < tiles.length; i++) {
      if (tiles[i][3] === 'pair' && tiles[i + 1]?.[3] === 'pair') {
        out.push(`<li class="wc-pair"><div class="wc-tile">${tileInner(tiles[i])}</div><div class="wc-tile">${tileInner(tiles[i + 1])}</div></li>`);
        i++;
      } else out.push(tileHTML(tiles[i]));
    }
    return `<ul class="wc-tiles">${out.join('')}</ul>`;
  };
  function taxChangeTile(k) {
    if (S.f && S.f !== DEFAULT_FUND) return null;
    const n = taxNoteFor();
    if (n && n.change_pct != null) {
      return ['Tax change', deltaHTML(n.change_pct, 0, (x) => `${x}%`),
        `${esc(n.text)}${noteLinks(n)}`];
    }
    const tax = taxTiles(k);            // the government's own rate notes (City: policy_notes.csv)
    if (tax.length) {
      const pts = tax.filter((t) => t[3] && t[3].unit !== 'mills' && t[3].to !== t[3].from)
        .sort((a, b) => Math.abs(b[3].to - b[3].from) - Math.abs(a[3].to - a[3].from));
      const pick = pts[0] || tax[0];
      return ['Tax change', pick[1], `${pick[0]}: ${pick[2]}`];
    }
    return null;
  }
  /* The biggest department spending increase and the biggest cut, for the What changed tiles: the income total is
     already in the deck above them, so the second department tile is the more useful fact. */
  function largestDeptTile(c, sc, dir = 'up') {
    const ex = sc?.expense;
    if (!ex?.by_dept) return null;
    const cands = ex.by_dept.map(([d]) => {
      const f = wcTotal(c.from, 'expense', S.f, (r) => r.od === d), t = wcTotal(c.to, 'expense', S.f, (r) => r.od === d);
      return f && t ? { d, from: f.v, to: t.v, f, t } : null;
    }).filter((r) => r && (dir === 'up' ? r.to > r.from : r.to < r.from));
    if (!cands.length) return null;
    const b = cands.sort((a, z) => (dir === 'up' ? (z.to - z.from) - (a.to - a.from) : (a.to - a.from) - (z.to - z.from)))[0];
    const name = `<a href="${esc(deptHash(b.d, { k: 'expense' }))}">${esc(O.departments[b.d].name)}</a>`;
    const word = V('department', 'department').toLowerCase();
    const head = dir === 'up' ? `Largest ${word} increase` : `Largest ${word} cut`;
    const span = `${esc(seriesLabel(c.from))} ${fig(b.f, { what: wcWhat('expense') })} → ${esc(seriesLabel(c.to))} ${fig(b.t, { what: wcWhat('expense') })}`;
    // Under half a percent, the largest move is not news: printing "−$22K (−0.0%)" at display size read as a cut that
    // did not happen (critique 2026-12-06). The tile says no area moved that much and names the one that moved most.
    const small = b.from && Math.abs(b.to - b.from) / Math.abs(b.from) < 0.005;
    // No area moved by half a percent, but one of their functions (kinds/<kind>.yaml `unit`) did: the tile names that
    // function and its move, so the tile and the bullet under it tell the same story (the School's 1400 Other
    // Instructional Programs, −57.3%, under an area that moved −0.0%).
    const unit = small ? (() => {
      const us = [...new Set([...rows(c.to), ...rows(c.from)].filter((r) => r.unit != null).map((r) => r.unit))].map((u) => {
        const f = wcTotal(c.from, 'expense', S.f, (r) => r.unit === u), t = wcTotal(c.to, 'expense', S.f, (r) => r.unit === u);
        return f && t && f.v ? { u, from: f.v, to: t.v, f, t } : null;
      }).filter((r) => r && (dir === 'up' ? r.to > r.from : r.to < r.from) && Math.abs(r.to - r.from) / Math.abs(r.from) >= 0.005);
      return us.sort((a, z) => Math.abs(z.to - z.from) - Math.abs(a.to - a.from))[0] || null;
    })() : null;
    if (unit) {
      const uw = V('unit', 'unit').toLowerCase(), U = O.units[unit.u];
      const uName = `<a href="${esc(unitHash(unit.u))}">${esc(U.name)}</a>`;
      const uSpan = `${esc(seriesLabel(c.from))} ${fig(unit.f, { what: wcWhat('expense') })} → ${esc(seriesLabel(c.to))} ${fig(unit.t, { what: wcWhat('expense') })}`;
      const t = [dir === 'up' ? `Largest ${uw} increase` : `Largest ${uw} cut`, deltaHTML(unit.to - unit.from, unit.from, mny),
        `${uName} (${esc(O.departments[U.dept].name)}) · ${uSpan}. No ${word} ${dir === 'up' ? 'rose' : 'fell'} by more than 0.5%.`];
      t.dept = U.dept;
      return t;
    }
    const tile = small
      ? [head, '<span class="flat">Under 0.5%</span>', `No ${word} ${dir === 'up' ? 'rose' : 'fell'} by more than 0.5%. The most: ${name}, ${mny(Math.abs(b.to - b.from))} · ${span}`]
      : [head, deltaHTML(b.to - b.from, b.from, mny), `${name} · ${span}`];
    tile.dept = b.d; // the department named, so its owner note can follow the tile (tileNoteItems)
    return tile;
  }
  /* An owner note on the department a largest-increase or largest-cut tile names (notes/change_notes.csv, placement
     department, for the pair in view) is shown with the tiles too, wherever they are drawn (the Overview's What changed
     panel and the What changed page), so the explanation travels with the figure in every fund that names it. */
  const tileNoteItems = (c, sc) => (sc?.expense && S.k !== 'revenue'
    ? ['up', 'down'].map((dir) => largestDeptTile(c, sc, dir)).filter(Boolean).flatMap((t) => deptNoteItems(t.dept)) : []);
  /* The same for the 2027 proposal, whose reports print department totals only. */
  function thinTiles() {
    const t = thinChangeData();
    if (!t) return [];
    const k = key(t.P.year, 'proposed'), doc = t.f.doc;
    const cell = (v, page) => src(money(v), k, doc, page);
    const out = [];
    const depts = t.depts.map((r) => ({ label: r.label, from: r.a, to: r.b, page: r.page, code: r.code }));
    const up = depts.filter((r) => r.to > r.from).sort((a, z) => (z.to - z.from) - (a.to - a.from))[0];
    const down = depts.filter((r) => r.to < r.from).sort((a, z) => (a.to - a.from) - (z.to - z.from))[0];
    for (const [d, label] of [[up, `Largest ${V('department', 'department').toLowerCase()} increase`], [down, `Largest ${V('department', 'department').toLowerCase()} cut`]]) {
      if (!d) continue;
      const href = O.codes[d.code] != null ? unitHash(O.codes[d.code]) : null;
      const name = href ? `<a href="${esc(href)}">${esc(d.label)}</a>` : esc(d.label);
      out.push([label, deltaHTML(d.to - d.from, d.from, mny),
        `${name} · ${yl(t.P.year_before)} ${cell(d.from, d.page)} → ${yl(t.P.year)} ${cell(d.to, d.page)}`, 'pair']);
    }
    const tax = taxChangeTile(k);
    if (tax) out.push(tax);
    const bal = balanceStepTile();
    if (bal) out.push(bal);
    return out;
  }
  /* One date printed twice: the older budget's ending estimate for 12/31/<year before> and the newer budget's opening
     estimate for the same day. The step is big enough that a reader meets it on the balance page and cannot account for
     it from the budget year, so it is a tile like the department moves and the tax change, not a note under them. */
  function balanceStepTile() {
    const t = thinChangeData();
    if (!t || !D.reserve) return null;
    const nowE = resFind(t.P.year, 'budget'), prevE = resFind(t.P.year_before, 'budget');
    const open = nowE && nowE.lines.find((l) => l.t === 'beginning'), end = prevE && resEnd(prevE);
    if (!open || !end || !end.v) return null;
    const d = open.v - end.v;
    if (!d) return null;
    const yb = yl(t.P.year_before);
    return [`Fund balance, 12/31/${yb}`, deltaHTML(d, end.v, mny),
      `${esc(prevE.resolution || `the ${yb} budget`)} ${srcDoc(money(end.v), prevE.doc, end.p)} → ${esc(nowE.resolution || `the ${yl(t.P.year)} budget`)} ${srcDoc(money(open.v), nowE.doc, open.p)} · a re-estimate of the ${yb} close, not ${yl(t.P.year)} money`];
  }
  const RES_STATUS = { actual: 'Actual year-end balance', projected: 'Projected year-end balance', proposed: 'Proposed, not adopted', revised: 'Revised proposal, not adopted' };
  function resChange(e) {
    let base = null, from = '';
    if (e.measure === 'actual') {
      const pe = resFind(e.year - 1, 'actual');
      if (pe) { base = resEnd(pe).v; from = `12/31/${e.year - 1}`; }
    } else {
      const b = e.lines.find((l) => l.t === 'beginning');
      if (b) { base = b.v; from = `12/31/${b.fy}`; }
    }
    if (base == null) return null;
    const d = resEnd(e).v - base;
    return { d, p: pctOf(d, base), from };
  }
  const chgHTML = (c) => (c ? `<span class="${c.d > 0 ? 'up' : c.d < 0 ? 'down' : 'flat'}">${c.d > 0 ? '+' : ''}${money(c.d)}${c.p == null ? '' : `<span class="pct"> (${fmtPct(c.p, true)})</span>`}</span>` : '—');
  const capWord = (w) => w.charAt(0).toUpperCase() + w.slice(1);
  const aWord = (w) => `${/^[aeiou]/i.test(w) ? 'an' : 'a'} ${w}`; // "a department", "an office"
  /* The 2027 book prints two 12/31/2025 balances. This says which one the site uses and why 2025 jumps. */
  function resAltNote(x) {
    const end = resEnd(x), ch = resChange(x), a = x.alt[0];
    const scCol = x.sc === 'revised' ? `${capWord(x.sc)} column (the corrected one)` : `${capWord(x.sc)} column`;
    return `The ${resBookYear(x)} book prints two different 12/31/${x.year} balances: ${srcDoc(money(a.v), x.doc, end.p)} in its ${capWord(a.sc)} column and ${srcDoc(money(end.v), x.doc, end.p)} in its ${scCol}. This site uses ${capWord(x.sc)}${ch && ch.p != null ? `, which is why ${yl(x.year)} shows ${fmtPct(ch.p, true)} from ${yl(x.year - 1)}` : ''}. ${knownLink()}`;
  }
  function resLineLabel(l, e) {
    if (l.t === 'beginning') return `Beginning balance (12/31/${l.fy})${e.measure === 'proposed' && e.year === D.newest_year ? ', proposed column' : ''}`;
    if (l.t === 'ending') return `Ending balance (12/31/${e.measure === 'actual' ? e.year : l.fy})`;
    if (l.t === 'revenues') return 'Revenues';
    if (l.t === 'expenditures') return 'Expenditures';
    if (l.t === 'surplus') return 'Operating surplus / (deficit)';
    return l.l.replace(/^\((.*)\)$/, '$1');
  }
  /* Which lines of a reserve column are the parts of its change rather than the change itself. The book states a
     column's movement twice — once as revenues and expenditures, once as the operating surplus beside its adjustment
     — so more than one run of lines can add to the draw. The parts are the run that adds to the draw and is printed
     last, next to the ending balance; found by the numbers, never by a name or an amount. The entry is left whole
     where no run adds to the draw, or where setting that run aside would leave the rest unable to carry the opening
     balance to the printed one. */
  function resComponents(e) {
    const bi = e.lines.findIndex((l) => l.t === 'beginning');
    const ei = e.lines.findIndex((l) => l.t === 'ending');
    if (bi < 0 || ei < 0 || ei <= bi) return new Set();
    const draw = e.lines[ei].v - e.lines[bi].v;
    let run = null;
    for (let s = bi + 1; s < ei; s++) {
      for (let t = s; t < ei; t++) {
        let sum = 0;
        for (let k = s; k <= t; k++) sum += e.lines[k].v;
        if (sum === draw && t > s) run = [s, t];   // two lines or more: a single line is the change, not a part of it
      }
    }
    if (!run) return new Set();
    const parts = new Set();
    for (let k = run[0]; k <= run[1]; k++) parts.add(k);
    let rest = 0;
    for (let k = bi + 1; k < ei; k++) if (!parts.has(k)) rest += e.lines[k].v;
    if (e.lines[bi].v + rest !== e.lines[ei].v) return new Set();
    return parts;
  }
  const hatch = (color) => {
    const c = document.createElement('canvas'); c.width = c.height = 10;
    const x = c.getContext('2d');
    x.globalAlpha = 0.25; x.fillStyle = color; x.fillRect(0, 0, 10, 10);
    x.globalAlpha = 1; x.strokeStyle = color; x.lineWidth = 2; x.beginPath();
    x.moveTo(0, 10); x.lineTo(10, 0); x.moveTo(-2, 2); x.lineTo(2, -2); x.moveTo(8, 12); x.lineTo(12, 8); x.stroke();
    return x.createPattern(c, 'repeat');
  };
  const resColor = (e) => (e.measure === 'proposed' ? PALETTE[0] : e.measure === 'revised' ? PALETTE[1] : SEL);
  const resSorted = () => D.reserve.entries.slice().sort((a, b) => a.year - b.year || ORDER.indexOf(a.measure) - ORDER.indexOf(b.measure));

  function reserveView() {
    if (!has('reserve_curve')) return formRes() ? formBalanceView() : countyBalanceView();
    const e = resFind(S.y, S.m) || resFind(S.y, ORDER.find((m) => resFind(S.y, m)));
    if (!e) return `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(D.reserve.name)}</h1><p class="muted">No reserve figures for ${yl(S.y)}.</p></header>${filtersHTML()}`;
    const end = resEnd(e), ch = resChange(e), name = D.reserve.name;
    document.title = pageTitle(`${name} ${resLabel(e)}`);
    const notices = [];
    if (e.alt) {
      const alts = e.alt.map((a) => `${money(a.v)} (${a.sc} column)`).join(' and ');
      const which = e.sc === 'revised' ? ", the city's corrected unaudited balance, " : ' ';
      notices.push(`${selfPos(true)} ${resBookYear(e)} budget book prints two different 12/31/${e.year} balances: ${alts} and ${money(end.v)} (${e.sc} column). The ${e.sc} figure${which}is shown.`);
    }
    // A printed column whose own lines do not add up: the printed lines stay; the note gives the gap (no box).
    const resGap = e.note ? `<p class="gap-note"><span class="gap-mark" aria-hidden="true">${GAP_SIGN}</span> ${esc(e.note)} The lines are shown as printed. ${knownLink()}</p>` : '';
    const entries = resSorted();
    // The audit report's balance sheet, where the government's audit covers a year (budget.json `audited`): one column
    // beside the book's year-end balance, a quiet note where the two differ, and the balance's components below.
    const au = auA(), balLab = au ? au.labels.balance_label : '', cols = au ? 6 : 4;
    // The audited balance's own change from the year before, side by side with the book's change and never mixed with it:
    // only where the audit prints both year-ends.
    const auChg = (x) => {
      const cur = x.measure === 'actual' ? auBalTotal(x.year) : null, prev = cur ? auBalTotal(x.year - 1) : null;
      return cur && prev ? chgHTML({ d: cur.v - prev.v, p: pctOf(cur.v - prev.v, prev.v) }) : '—';
    };
    const colorsLegend = [
      entries.some((x) => x.measure === 'actual') && `<li><i class="sw"></i>Actual</li>`,
      entries.some((x) => x.measure === 'projected') && `<li><i class="sw hatched" style="--c:${SEL}"></i>Projected</li>`,
      entries.some((x) => x.measure === 'proposed') && `<li><i class="sw hatched" style="--c:${PALETTE[0]}"></i>Proposed</li>`,
      entries.some((x) => x.measure === 'revised') && `<li><i class="sw hatched" style="--c:${PALETTE[1]}"></i>Revised</li>`,
    ].filter(Boolean).join('');
    /* A budget column's change is measured from its own opening balance. Where no row of the table ends on that balance
       (the 2027 Proposed column opens 12/31/2026 at $13,599,863, a figure the 2026 Projected row does not show), the
       cell says what it is measured from, so the change cannot be read against the row above. */
    const fromNote = (x) => {
      const b = x.measure === 'actual' ? null : x.lines.find((l) => l.t === 'beginning');
      if (!b || entries.some((z) => z !== x && z.year === b.fy && Math.abs(resEnd(z).v - b.v) <= 5)) return '';
      return `<span class="tx-sub">from ${srcDoc(money(b.v), x.doc, b.p)}, the 12/31/${b.fy} balance this column opens with</span>`;
    };
    const yrRows = entries.map((x) => {
      const xc = resChange(x), xe = resEnd(x), ab = au ? auBalTotal(x.year) : null;
      const figLab = x.measure === 'actual' && x.basis === 'unaudited' ? 'Actual (unaudited)' : LABEL[x.measure];
      const d = ab ? Math.round(xe.v - ab.v) : 0;
      const notes = [
        x.alt ? `<div class="res-note-text"><span class="res-flag">Two balances printed.</span> ${resAltNote(x)}</div>` : '',
        ab && Math.abs(d) > 5 ? `<div class="res-note-text"><span class="res-flag">${esc(balLab)}.</span> The ${esc(balLab.toLowerCase())} balance sheet puts the 12/31/${x.year} balance at ${srcDoc(money(ab.v), ab.doc, ab.p)}, ${money(Math.abs(d))} ${d > 0 ? 'below' : 'above'} the ${srcDoc(money(xe.v), x.doc, xe.p)} the ${resBookYear(x)} ${esc(bookWord())} printed as ${esc(figLab)}.</div>` : '',
      ].filter(Boolean).join('');
      const noteRow = notes ? `<tr class="res-note-row"><td colspan="${cols}">${notes}</td></tr>` : '';
      return `<tr${x === e ? ' aria-current="true"' : ''}><th scope="row"><a href="${esc(homeHash({ y: x.year, m: x.measure }))}">${yl(x.year)}</a></th><td>${esc(x.measure === 'actual' && x.basis === 'unaudited' ? 'Actual (unaudited)' : LABEL[x.measure])}</td><td class="num">${srcDoc(money(xe.v), x.doc, xe.p)}</td><td class="num">${chgHTML(xc)}${xc ? fromNote(x) : ''}</td>${au ? `<td class="num">${ab ? srcDoc(money(ab.v), ab.doc, ab.p) : '—'}</td><td class="num">${auChg(x)}</td>` : ''}</tr>${noteRow}`;
    }).join('');
    const annot = entries.filter((x) => x.alt).map((x) => `<p class="res-annot"><span class="res-flag">${resChange(x)?.p != null ? fmtPct(resChange(x).p, true) : ''}*</span> ${resAltNote(x)}</p>`).join('');
    const resParts = e.lines.length > 1 ? resComponents(e) : new Set();
    const resRow = (l, part) => `<tr${part ? ' class="res-part"' : ''}><td>${part ? 'of which: ' : ''}${esc(resLineLabel(l, e))}</td><td class="num">${srcDoc(money(l.v), e.doc, l.p)}</td></tr>`;
    const detail = e.lines.length > 1
      ? `<div class="table-scroll"><table class="table"><thead><tr><th scope="col">Line</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${e.lines.map((l, i) => (resParts.has(i) ? '' : resRow(l))).join('')}${resParts.size ? `<tr><td>Change in the balance</td><td class="num">${money(e.lines.reduce((t, l, i) => t + (resParts.has(i) ? l.v : 0), 0))}${CALC_TAG}</td></tr>${e.lines.map((l, i) => (resParts.has(i) ? resRow(l, true) : '')).join('')}` : ''}</tbody></table></div>`
      : `<p class="panel-note" style="margin:0 0 12px">For actual years the city's budget book prints only the closing balance.</p><div class="table-scroll"><table class="table"><tbody><tr><td>${esc(resLineLabel(end, e))}</td><td class="num">${srcDoc(money(end.v), e.doc, end.p)}</td></tr></tbody></table></div>`;
    // An Actual year the audit covers: the balance sheet's own components, then its total (printed, so no `calculated`).
    const auBal = au && e.measure === 'actual' ? au.balance.filter((b) => b.year === e.year).sort((a, b) => (a.total ? 1 : 0) - (b.total ? 1 : 0)) : [];
    const auBalHTML = auBal.length ? `<h3 class="wc-h3">${esc(balLab)} ${esc(au.fund)} balance at 12/31/${e.year}</h3>
      <div class="table-scroll"><table class="table"><thead><tr><th scope="col">Line</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${auBal.map((b) => `<tr><td>${esc(b.line)}</td><td class="num">${srcDoc(money(b.v), b.doc, b.p)}</td></tr>`).join('')}</tbody></table></div>` : '';
    return `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(name)}: ${esc(resLabel(e))}</h1>
        <p class="big-total"><span class="big-label">Year-end balance</span> ${srcDoc(money(end.v), e.doc, end.p)}</p>
        ${ch && ch.p != null ? `<p class="deck"><span class="${ch.d < 0 ? 'down' : ch.d > 0 ? 'up' : 'flat'}">${ch.d < 0 ? 'Down' : ch.d > 0 ? 'Up' : 'No change'} ${mny(Math.abs(ch.d))} (${fmtPct(Math.abs(ch.p))})</span> from ${esc(ch.from)}.</p>` : ''}
        ${notices.map((n) => `<div class="notice" role="note">${n}</div>`).join('')}${resGap}</header>
      ${filtersHTML()}
      <p class="hint" style="margin-top:0">The ${pfName()}'s reserve: the cash balance carried from year to year. ${knownLink()}</p>
      <section class="panel" aria-labelledby="rb-t"><h2 class="panel-title" id="rb-t">Year-End Balance, ${entries[0].year}–${entries[entries.length - 1].year}</h2>
        <ul class="trend-legend" aria-hidden="true">${colorsLegend}</ul>
        <div class="chart-box"><canvas id="res-chart" role="img" aria-label="Year-end ${pfName()} balance by year: ${esc(entries.map((x) => `${yl(x.year)} ${LABEL[x.measure]} ${money(resEnd(x).v)}`).join(', '))}. The table below has the values."></canvas></div>${annot}</section>
      <section class="panel" aria-labelledby="rd-t"><h2 class="total-label" id="rd-t">${esc(resLabel(e))}: How the Balance Changes</h2>${detail}${reserveTie(e)}${auBalHTML}</section>
      <section class="panel" aria-labelledby="ry-t"><h2 class="total-label" id="ry-t">Year-End Balance by Year</h2><div class="table-scroll"><table class="table tight">
        <thead><tr><th scope="col">Year</th><th scope="col">Figure</th><th scope="col" class="num">Year-end balance</th><th scope="col" class="num">Change</th>${au ? `<th scope="col" class="num">${esc(balLab)}</th><th scope="col" class="num">${esc(balLab)} change</th>` : ''}</tr></thead><tbody>${yrRows}</tbody></table></div></section>`;
  }
  function drawReserve() {
    if (!has('reserve_curve')) { if (formRes()) drawFormBalance(); else drawCountyBalance(); return; }
    const cv = $('res-chart');
    if (!cv || !window.Chart) return;
    const th = chartTheme(), entries = resSorted(), cur = resFind(S.y, S.m);
    const dup = (y) => entries.filter((x) => x.year === y).length > 1;
    const labels = entries.map((x) => (dup(x.year) ? `${yl(x.year)} ${LABEL[x.measure]}` : yl(x.year)));
    // Marks the year whose book prints two balances: the change (e.g. "+111.2%*") sits above the bar; the note is under the chart.
    const flag = { id: 'resFlag', afterDatasetsDraw(chart) {
      const m = chart.getDatasetMeta(0), c = chart.ctx;
      entries.forEach((x, i) => {
        if (!x.alt || !m.data[i]) return;
        const ch = resChange(x);
        c.save(); c.font = `700 13px ${Chart.defaults.font.family}`; c.fillStyle = INK; c.textAlign = 'center'; c.textBaseline = 'bottom';
        c.fillText(`${ch && ch.p != null ? fmtPct(ch.p, true) : ''}*`, m.data[i].x, m.data[i].y - 6); c.restore();
      });
    } };
    charts.push(new Chart(cv, { type: 'bar', plugins: [flag],
      data: { labels, datasets: [{ data: entries.map((x) => resEnd(x).v),
        backgroundColor: entries.map((x) => (x.measure === 'actual' ? SEL : hatch(resColor(x)))),
        borderColor: entries.map((x) => (x === cur ? INK : resColor(x))), borderWidth: entries.map((x) => (x === cur ? 3 : x.measure === 'actual' ? 0 : 1.5)), borderRadius: 0 }] },
      options: { responsive: true, maintainAspectRatio: false, layout: { padding: { top: 24 } }, animation: reduceMotion() ? false : { duration: 300 },
        onClick: (_ev, els) => { if (els.length) { const x = entries[els[0].index]; navigate(homeHash({ y: x.year, m: x.measure }), true); } },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { title: (c) => resLabel(entries[c[0].dataIndex]), label: (c) => money(c.raw) } } },
        scales: { x: { ticks: { color: INK, maxRotation: 45 }, grid: { display: false } }, y: { beginAtZero: true, ticks: { color: th.tick, callback: (n) => short(n) }, grid: { color: th.grid } } } } }));
  }

  /* ---------- County: General Fund Balance (budget.json `reserve`, scripts/build_county.py build_fund_balance) ----------
     Two measures, shown side by side and never combined. Budget entries come from the budget resolution adopted with each
   * year's budget: the General Fund balance at the start of the year, receipts, expenditures and the balance remaining, as
     printed (the planned change, receipts minus expenditures, is calculated and says so). Actual entries are the audited
     balances at December 31 from the annual financial reports (GAAP). The resolution's balances are budget estimates and
     do not tie to the audited ones; a quiet note under each Budget year gives the audited figure for the same date. */
  const cbFind = (y, m) => D.reserve.entries.find((e) => e.year === y && e.measure === m);
  // The controls' stamp on a balance page: the County's budget and audited balances, or a form's own estimates.
  const balStamp = () => (formRes() ? SENT('form_balance_stamp') : 'Budget and Actual balances');
  const cbLine = (e, t) => (e ? e.lines.find((l) => l.t === t) : null);
  const cbYears = () => [...new Set(D.reserve.entries.map((e) => e.year))].sort((a, b) => a - b);
  const cbRes = (e) => (D.reserve.sources.find((x) => x.doc === e.doc) || {}).resolution || 'the budget resolution';
  const usDate = (iso) => { const [y, m, d] = iso.split('-'); return `${+m}/${+d}/${y}`; };
  const isEst = (l) => /estimated/i.test(l.l);
  function cbFiltersHTML() {
    const ys = cbYears().slice().reverse();
    const ym = measuresFor(S.y)[0], funds = fundOptions(new Set(ym ? rows(key(S.y, ym)).map((r) => r.fund) : D.funds.map((f, i) => i)), null);
    return selField('f-y', 'y', 'Budget year', ys.map((y) => `<option value="${y}"${y === S.y ? ' selected' : ''}>${yl(y)}</option>`).join('')) + selField('f-f', 'f', 'Fund', funds);
  }
  function cbLineLabel(l) {
    const est = isEst(l) ? 'estimated, ' : '';
    if (l.t === 'beginning') return `Balance at the start (${est}${usDate(l.as_of)})`;
    if (l.t === 'encumbrances') return 'Reserve for encumbrances';
    if (l.t === 'revenues') return 'Receipts';
    if (l.t === 'expenditures') return 'Expenditures';
    if (l.t === 'commitments') return 'Prior-year commitments spent this year';
    if (l.t === 'surplus') return l.v < 0 ? 'Planned draw from the balance' : l.v > 0 ? 'Planned addition to the balance' : 'Planned change in the balance';
    if (l.t === 'ending') return `Balance remaining (${est}${usDate(l.as_of)})`;
    return l.l;
  }
  // Under a Budget year: the audited balance at each date the resolution prints, and a resolution balance that equals an
  // audited balance at another date. Worded quietly; the figures are linked, nothing is subtracted.
  function cbTieNote(e) {
    const out = [];
    for (const t of ['beginning', 'ending']) {
      const l = cbLine(e, t);
      if (!l || !l.as_of) continue;
      const y = +l.as_of.slice(0, 4), a = cbLine(cbFind(y, 'actual'), 'ending');
      const same = D.reserve.entries.filter((x) => x.measure === 'actual' && x.year !== y).map((x) => cbLine(x, 'ending')).find((x) => x && x.v === l.v);
      const what = t === 'beginning' ? 'start' : 'end';
      if (same) out.push(`${cbRes(e)} dates its ${what} balance, ${srcDoc(money(l.v), e.doc, l.p)}, ${usDate(l.as_of)}; that equals the audited balance at ${usDate(same.as_of)}.${a ? ` The audited balance at ${usDate(l.as_of)} is ${srcDoc(money(a.v), cbFind(y, 'actual').doc, a.p)}.` : ''}`);
      else if (a) out.push(`The audited balance at ${usDate(l.as_of)} is ${srcDoc(money(a.v), cbFind(y, 'actual').doc, a.p)}.`);
    }
    if (!out.length) return '';
    const ki = e.lines.some((l) => l.known_issue != null);
    return `<p class="draw-note">${out.join(' ')} Budget balances are the County's estimates on its budget basis. Audited balances are counted on its accounting basis. So the two are not expected to match.${ki ? ` ${knownLink()}` : ''}</p>`;
  }
  function countyBalanceView() {
    const name = D.reserve.name, ys = cbYears(), y = ys.includes(S.y) ? S.y : ys[ys.length - 1];
    const b = cbFind(y, 'budget'), a = cbFind(y, 'actual'), bEnd = cbLine(b, 'ending'), aEnd = cbLine(a, 'ending');
    document.title = pageTitle(`${name} ${yl(y)}`);
    const bw = (e) => (e && e.proposed ? 'proposed budget' : 'Budget');   // a resolution on record, not yet adopted
    const big = b ? `<p class="big-total"><span class="big-label">${b.proposed ? 'Proposed' : 'Budget'}: planned balance at ${usDate(bEnd.as_of)}</span> ${srcDoc(money(bEnd.v), b.doc, bEnd.p)}</p>`
      : aEnd ? `<p class="big-total"><span class="big-label">Actual: audited balance at ${usDate(aEnd.as_of)}</span> ${srcDoc(money(aEnd.v), a.doc, aEnd.p)}</p>` : '';
    let deck = '';
    if (b) {
      const sur = cbLine(b, 'surplus'), st = cbLine(b, 'beginning');
      const start = `${cbRes(b)} puts the balance at ${srcDoc(money(st.v), b.doc, st.p)} on ${usDate(st.as_of)}${isEst(st) ? ', an estimate' : ''}`;
      deck = sur.v < 0 ? `The ${yl(y)} ${bw(b)} spends ${mny(-sur.v)} more than it expects to collect and covers the gap from the ${pfName()}'s balance. ${start}.`
        : sur.v > 0 ? `The ${yl(y)} ${bw(b)} expects to collect ${mny(sur.v)} more than it spends, adding it to the ${pfName()}'s balance. ${start}.`
          : `The ${yl(y)} ${bw(b)} expects to collect what it spends. ${start}.`;
    }
    const detail = b ? `<div class="table-scroll"><table class="table"><thead><tr><th scope="col">Line</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${b.lines.map((l) => `<tr><td>${esc(cbLineLabel(l))}${l.calc ? ' <span class="calc-tag">calculated</span>' : ''}</td><td class="num">${l.calc ? money(l.v) : srcDoc(money(l.v), b.doc, l.p)}</td></tr>`).join('')}</tbody></table></div>
        ${(b.footnotes || []).map((f) => `<p class="draw-note">The resolution's footnote: “${esc(f.l.replace(/^\*+\s*/, '')).replace(money(f.v), srcDoc(money(f.v), b.doc, f.p))}”</p>`).join('')}${cbTieNote(b)}`
      : `<p class="panel-note" style="margin:0">This site does not have the budget resolution for ${yl(y)}.</p>`;
    const audited = a ? `<div class="table-scroll"><table class="table"><tbody>${a.lines.map((l) => `<tr><td>${l.t === 'ending' ? `${pfName()} balance at ${usDate(l.as_of)}` : `Of it, ${esc(l.l.toLowerCase())}`}</td><td class="num">${srcDoc(money(l.v), a.doc, l.p)}</td></tr>`).join('')}</tbody></table></div>
        <p class="draw-note">From the County's ${esc(docTitle(a.doc))}, on its accounting (modified accrual) basis. Unassigned is the part not set aside for a particular purpose.</p>`
      : `<p class="panel-note" style="margin:0">No audited balance for ${yl(y)} yet.</p>`;
    const cell = (e, t) => { const l = cbLine(e, t); return l ? (l.calc ? money(l.v) : srcDoc(money(l.v), e.doc, l.p)) : '—'; };
    /* Two estimates of one date. A budget year opens on the day the year before ends, but each figure comes from its own
       resolution, made a year apart, and the newer one re-states the older's close: the year in view then starts millions
       above the row above it, with nothing to say why. One note, under that year's row, naming both resolutions and both
       printed figures and saying the documents do not explain the difference. Neither figure is added to the other. */
    const stepNote = (x) => {
      const xb = cbFind(x, 'budget'), pb = cbFind(x - 1, 'budget');
      const st = cbLine(xb, 'beginning'), pe = cbLine(pb, 'ending');
      if (!st || !pe || !st.as_of || st.as_of !== pe.as_of) return '';
      const d = Math.round(st.v - pe.v);
      if (!d || Math.abs(d) <= 5) return '';
      const what = (e) => `${yl(e.year)} ${e.proposed ? 'proposed budget' : 'budget'}`;
      return `<tr class="res-note-row"><td colspan="5"><div class="res-note-text"><span class="res-flag">Two estimates for ${usDate(st.as_of)}.</span> ${esc(cbRes(pb))}, the ${what(pb)}, ends that year at ${srcDoc(money(pe.v), pb.doc, pe.p)}. ${esc(cbRes(xb))}, the ${what(xb)}, opens the next year at ${srcDoc(money(st.v), xb.doc, st.p)}, ${money(Math.abs(d))} ${d > 0 ? 'more' : 'less'}. Both are ${esc(V('self_possessive'))} own estimates on its budget basis. Neither resolution explains the difference. The site shows each as printed and never adds them.</div></td></tr>`;
    };
    const yrRows = ys.map((x) => { const xb = cbFind(x, 'budget'), xa = cbFind(x, 'actual'); return `<tr${x === y ? ' aria-current="true"' : ''}><th scope="row"><a href="${esc(homeHash({ y: x }))}">${x}</a></th><td class="num">${cell(xb, 'beginning')}</td><td class="num">${cell(xb, 'surplus')}</td><td class="num">${cell(xb, 'ending')}</td><td class="num">${cell(xa, 'ending')}</td></tr>${x === y ? stepNote(x) : ''}`; }).join('');
    const label = (x, m) => { const l = cbLine(cbFind(x, m), 'ending'); return l ? `${x} ${LABEL[m]} ${money(l.v)}` : null; };
    return `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(name)}: ${yl(y)}</h1>${big}
        ${deck ? `<p class="deck">${deck}</p>` : ''}</header>
      ${filtersHTML()}
      <p class="hint" style="margin-top:0">The ${pfName()}'s accumulated balance, carried from year to year. <strong>Budget</strong> figures are the County's plan. They come from the budget resolution for each year's budget (the proposed resolution until the adopted one is published). <strong>Actual</strong> figures are audited year-end balances from the County's annual financial reports. The two are counted differently. They are shown side by side, never combined. ${knownLink()}</p>
      <section class="panel" aria-labelledby="rb-t"><h2 class="panel-title" id="rb-t">Balance at Year-End, ${yl(ys[0])}–${yl(ys[ys.length - 1])}</h2>
        <ul class="trend-legend" aria-hidden="true"><li><i class="sw hatched" style="--c:${PALETTE[0]}"></i>Budget: planned</li><li><i class="sw"></i>Actual: audited</li></ul>
        <div class="chart-box"><canvas id="res-chart" role="img" aria-label="${pfName()} balance at year-end: ${esc(ys.flatMap((x) => [label(x, 'budget'), label(x, 'actual')]).filter(Boolean).join(', '))}. The table below has the values."></canvas></div></section>
      <section class="panel" aria-labelledby="rd-t"><h2 class="total-label" id="rd-t">${yl(y)} ${b.proposed ? 'Proposed' : 'Budget'}: How the Balance Changes</h2>${detail}</section>
      <section class="panel" aria-labelledby="ra-t"><h2 class="total-label" id="ra-t">${yl(y)} Actual: Audited Balance</h2>${audited}</section>
      <section class="panel" aria-labelledby="ry-t"><h2 class="total-label" id="ry-t">Balance by Year</h2><div class="table-scroll"><table class="table tight">
        <thead><tr><th scope="col">Year</th><th scope="col" class="num">Budget: at the start</th><th scope="col" class="num">Budget: planned change <span class="calc-tag">calculated</span></th><th scope="col" class="num">Budget: remaining at year-end</th><th scope="col" class="num">Actual: audited at year-end</th></tr></thead><tbody>${yrRows}</tbody></table></div>${SENT('balance_forecast_note')}</section>
      ${GB && SENT('balance_all_funds_title') ? `<section class="panel" aria-labelledby="rg-t"><h2 class="total-label" id="rg-t">${esc(SENT('balance_all_funds_title'))}</h2>${gbTableHTML()}${SENT('balance_all_funds_note') ? `<p class="draw-note">${SENT('balance_all_funds_note')}</p>` : ''}</section>` : ''}`;
  }
  function drawCountyBalance() {
    const cv = $('res-chart');
    if (!cv || !window.Chart) return;
    const th = chartTheme(), ys = cbYears();
    const end = (x, m) => cbLine(cbFind(x, m), 'ending')?.v ?? null;
    const ds = (m, label, color, solid) => ({ label, data: ys.map((x) => end(x, m)), backgroundColor: solid ? color : hatch(color),
      borderColor: ys.map((x) => (x === S.y ? INK : color)), borderWidth: ys.map((x) => (x === S.y ? 3 : solid ? 0 : 1.5)), borderRadius: 0 });
    charts.push(new Chart(cv, { type: 'bar',
      data: { labels: ys.map(yl), datasets: [ds('budget', 'Budget: planned', PALETTE[0], false), ds('actual', 'Actual: audited', SEL, true)] },
      options: { responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 },
        onClick: (_ev, els) => { if (els.length) navigate(homeHash({ y: ys[els[0].index] }), true); },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { title: (c) => `${yl(ys[c[0].dataIndex])} ${c[0].dataset.label}`, label: (c) => money(c.raw) } } },
        scales: { x: { ticks: { color: INK }, grid: { display: false } }, y: { beginAtZero: true, ticks: { color: th.tick, callback: (n) => short(n) }, grid: { color: th.grid } } } } }));
  }

  /* ---------- A state budget form's Fund Balance Summary (budget.json `reserve` with `same_date`, scripts/build_school.py) ----------
     Each year's form estimates the fund balance at the start of its year and at its end, with the year's revenues and
     expenditures between them, and prints what the ending balance is made of (`parts`). A form's ending balance and the next
     form's beginning balance for the same date are two estimates made a year apart: `same_date` sets them side by side
     with the difference (calculated). They are never joined by a line or one corrected by the other. A balance below
     zero is shown as printed, with its minus sign, in the shortfall colour. Named by the government's
     display.reserve_name; the form's page is its vocabulary.reserve_document. */
  const formRes = () => !!D.reserve && Array.isArray(D.reserve.same_date);
  const longDate = (iso) => { const [y, m, d] = iso.split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)).toLocaleDateString('en-US', { month: 'long', day: 'numeric', year: 'numeric', timeZone: 'UTC' }); };
  const balAmt = (v, d, p) => { const a = p != null ? srcDoc(money(v), d, p) : money(v); return v < 0 ? `<span class="neg">${a}</span>` : a; };
  const formWord = (y) => `${yl(y)} ${bookWord()}`;
  // The audited balance at a year-end date a form estimates (budget.json `actuals`), or null where no audit covers it.
  const auditedAt = (iso) => (iso && ((D.actuals || {}).rows || []).find((r) => r.column === 'actual' && r.line === 'ending_balance' && r.year === +iso.slice(0, 4))) || null;
  function formLineLabel(l) {
    if (l.t === 'beginning') return `Balance at the start (estimated, ${longDate(l.as_of)})`;
    if (l.t === 'revenues') return SENT('form_revenues_line');
    if (l.t === 'expenditures') return SENT('form_expenditures_line');
    if (l.t === 'surplus') return l.v < 0 ? 'Expenditures more than revenues' : 'Revenues more than expenditures';
    if (l.t === 'ending') return `Balance at the end (estimated, ${longDate(l.as_of)})`;
    return l.l;
  }
  function formBalanceView() {
    const R = D.reserve, name = R.name, ents = R.entries.slice().sort((a, b) => a.year - b.year);
    const e = ents.find((x) => x.year === S.y) || ents[ents.length - 1], y = e.year;
    const ln = (x, t) => x.lines.find((l) => l.t === t);
    const beg = ln(e, 'beginning'), end = ln(e, 'ending'), sur = ln(e, 'surplus');
    document.title = pageTitle(`${name} ${yl(y)}`);
    const endAud = end && auditedAt(end.as_of), begAud = beg && auditedAt(beg.as_of);
    const big = end ? (endAud ? `<p class="big-total"><span class="big-label">Audited balance at ${longDate(end.as_of)}</span> ${balAmt(endAud.v, endAud.doc, endAud.p)}</p>`
      : `<p class="big-total"><span class="big-label">Estimated balance at ${longDate(end.as_of)}</span> ${balAmt(end.v, e.doc, end.p)}</p>`) : '';
    // The form's figures below are estimates; where an audit has since covered one of its two dates, say what it found.
    const audSays = [[beg, begAud], [end, endAud]].filter(([, a]) => a).map(([l, a]) => `${balAmt(a.v, a.doc, a.p)} on ${longDate(l.as_of)}`);
    const audNote = audSays.length ? `<p class="deck">Those are the form's estimates. The audit found ${andList(audSays)}.</p>` : '';
    // The form's surplus line is revenues minus spending, and its revenues include the form's other financing sources.
    // Where a year has them the sentence names them (countingOther), so no borrowed or transferred money is read as
    // money the district took in; a year without them keeps the plain wording.
    const fc = countingOther(key(y, 'budget'));
    const deck = beg && end ? `<p class="deck">The ${esc(formWord(y))} puts the balance at ${balAmt(beg.v, e.doc, beg.p)} on ${longDate(beg.as_of)} and ${balAmt(end.v, e.doc, end.p)} on ${longDate(end.as_of)}${sur ? `. ${fc}${sur.v < 0 ? (fc ? `it still plans to spend ${mny(-sur.v)} more than its resources` : `It plans to spend ${mny(-sur.v)} more than it takes in`) : sur.v > 0 ? (fc ? `it plans for ${mny(sur.v)} more than it spends` : `It plans to take in ${mny(sur.v)} more than it spends`) : (fc ? 'it plans to spend what its resources come to' : 'It plans to spend what it takes in')} <span class="calc-tag">calculated</span>` : ''}.</p>` : '';
    const detail = `<div class="table-scroll"><table class="table"><thead><tr><th scope="col">Line</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${e.lines.map((l) => `<tr><td>${esc(formLineLabel(l))}${l.calc ? ' <span class="calc-tag">calculated</span>' : ''}</td><td class="num">${l.calc ? money(l.v) : l.t === 'expenditures' ? srcDoc(money(l.v), e.doc, l.p) : balAmt(l.v, e.doc, l.p)}</td></tr>`).join('')}</tbody></table></div>`;
    // A balance below zero is not cash: it is a deficit carried into the year. Say what it means where the reader meets it,
    // and what actually pays for the year's spending (a form's revenues plus its other financing sources).
    const negNote = beg && beg.v < 0 ? (() => {
      const f = formFinancing(key(y, 'budget'));
      const bits = f ? [f.borrowing > 0.5 ? `${mny(f.borrowing)} borrowed` : '', f.transfer > 0.5 ? `${mny(f.transfer)} moved in from ${esc(V('self_possessive'))} own funds` : ''].filter(Boolean) : [];
      const pays = bits.length ? ` The year's spending is paid for by its own income and by ${andList(bits)}, which this site does not count as income.` : '';
      // Where the year's resources include borrowing or transfers, the sentence says so: the figure it reads out is
      // not money the budget took in. A year without them keeps its plain sentence.
      const moves = sur && sur.v > 0 ? (fc ? `${fc}this budget adds ${mny(sur.v)} to the balance. That reduces the deficit${sur.v >= -beg.v ? ' and clears it' : ' but does not clear it'}.` : `This budget's ${mny(sur.v)} surplus reduces the deficit but does not clear it.`) : sur && sur.v < 0 ? (fc ? `${fc}this budget adds ${mny(-sur.v)} to the deficit.` : `This budget adds ${mny(-sur.v)} to the deficit.`) : 'This budget neither reduces the deficit nor adds to it.';
      return `<p class="draw-note">A balance below zero is a deficit carried into the year, not money in the bank. The district's unreserved fund balance is under zero. So earlier years spent more than they took in. ${moves}${pays}</p>`;
    })() : '';
    // What the balances are made of, as the form prints them: the start, then the end and its total with the budgetary reserve.
    const partRows = (t) => e.parts.filter((p) => p.t === t);
    const partTable = (title, list) => (list.length ? `<h3 class="wc-h3">${esc(title)}</h3><div class="table-scroll"><table class="table tight"><tbody>${list.map((p) => `<tr><td>${esc(p.l)}</td><td class="num">${balAmt(p.v, e.doc, p.p)}</td></tr>`).join('')}</tbody></table></div>` : '');
    const begParts = partRows('beginning_component'), endParts = [...partRows('ending_component'), ...partRows('ending_total')];
    const parts = begParts.length || endParts.length ? `<section class="panel" aria-labelledby="rp-t"><h2 class="total-label" id="rp-t">What the Balance Is Made Of: ${esc(formWord(y))}</h2>
        <p class="panel-note">The parts of the fund balance as the ${esc(V('reserve_document'))} lists them.</p>
        ${partTable(begParts[0] ? `At the start (${longDate(begParts[0].as_of)})` : '', begParts)}${partTable(endParts[0] ? `At the end (${longDate(endParts[0].as_of)})` : '', endParts)}</section>` : '';
    // Two estimates of the same date, side by side.
    const pairs = R.same_date.map((x) => `<tr><th scope="row">${longDate(x.as_of)}</th><td class="num">${balAmt(x.ending.v, x.ending.doc, x.ending.p)}<span class="tx-sub">${esc(formWord(x.ending.year))}: balance at the end</span></td><td class="num">${balAmt(x.beginning.v, x.beginning.doc, x.beginning.p)}<span class="tx-sub">${esc(formWord(x.beginning.year))}: balance at the start</span></td><td class="num">${x.difference < 0 ? `<span class="neg nb">${money(x.difference)}</span>` : `<span class="nb">${x.difference > 0 ? '+' : ''}${money(x.difference)}</span>`} <span class="calc-tag">calculated</span></td></tr>`).join('');
    const pairNotes = R.same_date.map((x) => `<p class="draw-note">The ${esc(formWord(x.ending.year))} estimated the balance at ${longDate(x.as_of)} at ${balAmt(x.ending.v, x.ending.doc, x.ending.p)}. The ${esc(formWord(x.beginning.year))}, made a year later, estimates the same date at ${balAmt(x.beginning.v, x.beginning.doc, x.beginning.p)}, ${mny(Math.abs(x.difference))} ${x.difference < 0 ? 'lower' : 'higher'}. These are two estimates of one date, made at different times. This site shows both. It does not join them or correct one with the other.</p>`).join('');
    const same = R.same_date.length ? `<section class="panel" aria-labelledby="rs-t"><h2 class="total-label" id="rs-t">Two Estimates for the Same Date</h2>
        <div class="table-scroll"><table class="table tight"><thead><tr><th scope="col">Date</th><th scope="col" class="num">${SENT('form_earlier')}</th><th scope="col" class="num">${SENT('form_later')}</th><th scope="col" class="num">Difference</th></tr></thead><tbody>${pairs}</tbody></table></div>${pairNotes}</section>` : '';
    const yrRows = ents.map((x) => { const b = ln(x, 'beginning'), n = ln(x, 'ending'); return `<tr${x === e ? ' aria-current="true"' : ''}><th scope="row"><a href="${esc(homeHash({ y: x.year }))}">${esc(yl(x.year))}</a></th><td class="num">${b ? balAmt(b.v, x.doc, b.p) : '—'}<span class="tx-sub">${b ? longDate(b.as_of) : ''}</span></td><td class="num">${n ? balAmt(n.v, x.doc, n.p) : '—'}<span class="tx-sub">${n ? longDate(n.as_of) : ''}</span></td></tr>`; }).join('');
    const dates = formDates();
    const debt = debtBlock(y);
    const actuals = actualsBlock();
    // Where a form's other financing shows: the intrafund transfer has one printed line (9800) and no transfer-out line,
    // so the page says so where the reader meets the parts of the balance. What the transfer is for is the government's
    // own statement, kept in its content block (`intrafund_note`), because the form prints no such split.
    const txNote = (() => {
      const R = rows(key(y, 'budget')), r98 = R.find((r) => /^98/.test(r.code) && r.v > 0.5), r93 = R.find((r) => /^9350$/.test(r.code) && r.v > 0.5);
      if (!r98) return '';
      const side = r93 ? ` ${src(money(r93.v), key(y, 'budget'), r93.d, r93.p)} more comes from ${esc(V('self_possessive'))} enterprise funds (9350).` : '';
      const said = SENT('intrafund_note');
      return `<p class="draw-note">The form counts ${src(money(r98.v), key(y, 'budget'), r98.d, r98.p)} as 9800 Intrafund Transfers In. That is its code for money moved between programs inside one fund. But the expenditure summary prints no function 5400 line for it (pages 13–17 list functions 1100 to 5100 only). So on the form the transfer adds to resources rather than netting out.${side} The audits do record transfers out in other years: $16.1M in 2022–23 and $16.6M in 2023–24, against $3.5M budgeted each year.</p>${said}`;
    })();
    return `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(name)}: ${esc(yl(y))}</h1>${big}
        ${deck}${audNote}</header>
      ${filtersHTML()}
      <p class="hint" style="margin-top:0">${SENT('form_balance_hint').replace('{fund}', pfName()).replace('{document}', esc(V('reserve_document')))} ${knownLink()}</p>
      ${negNote}
      <section class="panel" aria-labelledby="rb-t"><h2 class="panel-title" id="rb-t">Estimated Balance at Each Date</h2>
        <ul class="trend-legend" aria-hidden="true">${ents.map((x, i) => `<li><i class="sw hatched" style="--c:${PALETTE[i % PALETTE.length]}"></i>${esc(formWord(x.year))}</li>`).join('')}</ul>
        <div class="chart-box"><canvas id="res-chart" role="img" aria-label="${esc(`${pfName()} balance by date: ${dates.map((dt) => ents.map((x) => { const l = x.lines.find((q) => (q.t === 'beginning' || q.t === 'ending') && q.as_of === dt); return l ? `${longDate(dt)}, ${formWord(x.year)} ${money(l.v)}` : null; }).filter(Boolean).join(', ')).join('; ')}. The tables below have the values.`)}"></canvas></div>
        <p class="panel-note">One bar per form and date; two bars on one date are two estimates of the same balance.</p></section>
      <section class="panel" aria-labelledby="rd-t"><h2 class="total-label" id="rd-t">How the Balance Changes: ${esc(formWord(y))}</h2>${detail}</section>
      ${same}${debt}${actuals}${parts}${txNote}
      <section class="panel" aria-labelledby="ry-t"><h2 class="total-label" id="ry-t">Balance by Year</h2><div class="table-scroll"><table class="table tight">
        <thead><tr><th scope="col">Year</th><th scope="col" class="num">At the start</th><th scope="col" class="num">At the end</th></tr></thead><tbody>${yrRows}</tbody></table></div></section>`;
  }
  // Every date a form prints a balance for, in order.
  const formDates = () => [...new Set(D.reserve.entries.flatMap((x) => x.lines.filter((l) => (l.t === 'beginning' || l.t === 'ending') && l.as_of).map((l) => l.as_of)))].sort();
  /* What the district owes, from the form's Schedule of Indebtedness (budget.json `debt`, mapping/debt.csv): one column
     per 30 June, the newest form that prints the date. A second form's figure for the same date is named under the table,
     the same rule as the Fund Balance page's two estimates. */
  /* What the audits say, from the ACFR's Budgetary Comparison Statement (budget.json `actuals`, mapping/actuals.csv):
     the final budget beside the actual, per year. Only where the government keeps the file. */
  function actualsBlock() {
    const A = D.actuals, rows = (A && A.rows) || [];
    if (!rows.length) return '';
    const LAB = { revenues: 'Revenues', expenditures: 'Expenditures', transfers_in: 'Transfers in', transfers_out: 'Transfers out',
      debt_issued: 'Debt issued', net_change: 'Net change in fund balance', ending_balance: 'Fund balance at year end' };
    const order = ['revenues', 'expenditures', 'transfers_in', 'transfers_out', 'debt_issued', 'net_change', 'ending_balance'];
    const cell = (r) => (r ? srcDoc(money(r.v), r.doc, r.p) : '—');
    const body = (A.years || []).map((yr) => order.map((line, i) => {
      const b = rows.find((r) => r.year === yr && r.column === 'budget' && r.line === line);
      const a = rows.find((r) => r.year === yr && r.column === 'actual' && r.line === line);
      if (!b && !a) return '';
      const head = i === 0 ? `<th scope="rowgroup" rowspan="${order.length}">${esc(yl(yr))}</th>` : '';
      return `<tr>${head}<th scope="row">${LAB[line]}</th><td class="num">${cell(b)}</td><td class="num">${cell(a)}</td></tr>`;
    }).join('')).join('');
    // What the statement shows that the budget forms do not: transfers out, which the form groups with other financing uses.
    const tout = (A.years || []).map((yr) => {
      const a = rows.find((r) => r.year === yr && r.column === 'actual' && r.line === 'transfers_out');
      const b = rows.find((r) => r.year === yr && r.column === 'budget' && r.line === 'transfers_out');
      return a && b ? `${yl(yr)}: ${mny(-b.v)} budgeted, ${mny(-a.v)} actual` : '';
    }).filter(Boolean);
    // The audited year-end beside the budget forms' own forecasts for the same 30 June: the audit is what the year
    // left, the forms are estimates made before it closed, and the page never adds or chains the two.
    const R = (D.reserve && D.reserve.entries) || [];
    const estimates = (yr) => R.flatMap((e) => e.lines
      .filter((l) => l.fy === yr && (l.t === 'beginning' || l.t === 'ending'))
      .map((l) => ({ year: e.year, v: l.v, doc: e.doc, p: l.p })))
      .filter((x, i, all) => all.findIndex((z) => z.year === x.year && z.v === x.v) === i)
      .map((x) => `${srcDoc(money(x.v), x.doc, x.p)} (the ${formWord(x.year)})`);
    const against = (A.years || []).map((yr) => {
      const a = rows.find((r) => r.year === yr && r.column === 'actual' && r.line === 'ending_balance');
      const es = estimates(yr);
      return a && es.length ? `${yl(yr)}, ${money(a.v)}: ${andList(es)}` : '';
    }).filter(Boolean);
    return `<section class="panel" aria-labelledby="audit-t"><h2 class="panel-title" id="audit-t">What the Audits Show</h2>
      <div class="table-scroll"><table class="table tight" aria-label="Final budget and actual, by year"><thead><tr><th scope="col">Year</th><th scope="col">Line</th><th scope="col" class="num">Final budget</th><th scope="col" class="num">Actual</th></tr></thead><tbody>${body}</tbody></table></div>
      <p class="panel-note after">The audited report's own Budgetary Comparison Statement: the final budget beside the actual, in the report's lines. The auditor's opinion covers this statement, so its actual column is audited. The budget forms' figures are estimates. The report counts transfers to other funds and borrowed money as other financing, not as spending. So its spending runs lower than the budget form's. Transfers out are the difference worth watching: ${tout.length ? tout.join('; ') + '.' : ''}</p>
      ${against.length ? `<p class="draw-note">Each audited year-end beside the budget forms' forecasts for the same 30 June — audit first, then the forms' figures: ${against.join('; ')}. The audit is what the year left; the forms are estimates made before it closed. Both are shown, never added together and never used to correct one another.</p>` : ''}</section>`;
  }

  /* The audit section's copy of the same note, with no budget form beside it (a government whose forms print no debt
     schedule: `auditedDebt(null)`): the newest year-end's every printed line, in its own group (activities) with the
     four columns the report prints, the printed total last. Words come from kinds/<kind>.yaml `text.audited_debt_*`;
     a government without them (the School District, whose page shows the comparison) shows nothing here. */
  function auditedDebtNewest(rows) {
    const title = SENT('audited_debt_title');
    if (!title) return '';
    const asOf = rows.map((r) => r.as_of).sort().pop(), at = rows.filter((r) => r.as_of === asOf);
    const funds = [...new Set(at.map((r) => r.fund))], COLS = ['beginning', 'additions', 'reductions', 'ending'];
    const one = (f, ln, c) => at.find((r) => r.fund === f && r.line === ln && r.column === c) || null;
    const cell = (r) => (r ? srcDoc(money(r.v), r.doc, r.p) : '—');
    const group = (f) => `<tbody><tr><th scope="rowgroup" colspan="5">${esc(f)}</th></tr>${[...new Set(at.filter((r) => r.fund === f).map((r) => r.line))].map((ln) => {
      const end = one(f, ln, 'ending'), tot = end && end.kind === 'total';
      const wrap = (x) => (tot ? `<strong>${x}</strong>` : x);
      return `<tr><th scope="row">${wrap(esc(end.name))}</th>${COLS.map((c) => `<td class="num">${wrap(cell(one(f, ln, c)))}</td>`).join('')}</tr>`;
    }).join('')}</tbody>`;
    const heading = title.replace('{date}', () => longDate(asOf));
    return `<h3 class="wc-h3">${esc(heading)}</h3>
      <p class="panel-note">${SENT('audited_debt_note')}</p>
      <div class="table-scroll"><table class="table tight" aria-label="${esc(heading)}"><thead><tr><th scope="col">Line</th><th scope="col" class="num">Beginning balance</th><th scope="col" class="num">Additions</th><th scope="col" class="num">Reductions</th><th scope="col" class="num">${esc(longDate(asOf))}</th></tr></thead>${funds.map(group).join('')}</table></div>`;
  }

  /* The step in the debt schedule between an audited 30 June and the next 30 June the newest form prints: the newer
     form's figure for the later date sits near what the audit already reports for the earlier one, so the step is that
     earlier estimate catching up with debt the audit already reports, not a year's borrowing. One computation and one
     condition for the Fund Balance page's debt section and the Overview's note, so the two can never disagree; empty
     when the data holds no such step. */
  function debtCatchUps() {
    const A = D.audited_debt, arows = (A && A.rows) || [];
    const DBT = D.debt, drows = (DBT && DBT.rows) || [];
    if (!arows.length || !drows.length) return [];
    const newest = (d) => drows.filter((r) => r.as_of === d).reduce((a, b) => (b.doc > a.doc ? b : a)).doc;
    const formAt = (d, code) => drows.find((r) => r.as_of === d && r.doc === newest(d) && r.kind === 'line' && r.code === code) || null;
    const dates = [...new Set(drows.map((r) => r.as_of))].sort();
    return [...new Set(arows.map((r) => r.as_of))].sort().flatMap((asOf) => {
      const at = arows.filter((r) => r.as_of === asOf);
      const linked = at.find((r) => r.form_code) || null;
      if (!linked) return [];
      const goEnd = at.find((r) => r.line === linked.line && r.column === 'ending') || null;
      const laterDate = dates.find((d) => d > asOf);
      if (!goEnd || !laterDate) return [];
      const here = formAt(asOf, linked.form_code), later = formAt(laterDate, linked.form_code);
      if (!here || !later) return [];
      return [{ asOf, laterDate, audited: goEnd.v, later: later.v, gap: later.v - goEnd.v, step: later.v - here.v }];
    });
  }
  function catchUpSentence(cu) {
    return `The newest form's figure for ${longDate(cu.laterDate)} is ${money(cu.later)}, ${money(Math.abs(cu.gap))} ${cu.gap > 0 ? 'above' : 'below'} the audited ${longDate(cu.asOf)} figure. So the ${money(cu.step)} step the schedule shows between the two dates is its earlier estimate catching up with debt the audit already reports. It is not ${money(cu.step)} borrowed in the year between.`;
  }

  /* The audit's own long-term debt note (budget.json `audited_debt`, mapping/audited_debt.csv): the general-obligation
     debt the auditor reports at a year-end, how it moved over the year, and the form's line for the same date. It is a
     wider measure than the form's fund block, so its figures sit beside the form's and are never added to them; where
     the two disagree the page gives both, and where the newest form prints that line for the following 30 June it says
     whether the schedule's step is its own earlier estimate catching up or a year's borrowing. */
  function auditedDebt(form) {
    const A = D.audited_debt, rows = (A && A.rows) || [];
    if (!rows.length) return '';
    if (!form) return auditedDebtNewest(rows);
    const COLS = [['beginning', 'Beginning balance'], ['additions', 'Additions'], ['reductions', 'Reductions']];
    return [...new Set(rows.map((r) => r.as_of))].sort().reverse().map((asOf) => {
      const at = rows.filter((r) => r.as_of === asOf), keys = [...new Set(at.map((r) => r.line))];
      const one = (ln, c) => at.find((r) => r.line === ln && r.column === c) || null;
      const cell = (r) => (r ? srcDoc(money(r.v), r.doc, r.p) : '—');
      const body = keys.map((ln) => `<tr><th scope="row">${esc(one(ln, 'ending').name)}</th>${COLS.map(([c]) => `<td class="num">${cell(one(ln, c))}</td>`).join('')}<td class="num">${cell(one(ln, 'ending'))}</td></tr>`).join('');
      // The line the form prints for the same date: enough to tell a correction from borrowing without naming a fund
      // or a code in the code. The step to the 30 June after comes from debtCatchUps(), the one computation the
      // Overview's note shares, so the two can never disagree.
      const linked = at.find((r) => r.form_code) || null;
      const goEnd = linked ? one(linked.line, 'ending') : null;
      const formAt = (d) => (linked && d ? form.at(d).find((r) => r.kind === 'line' && r.code === linked.form_code) : null);
      const here = formAt(asOf);
      const added = linked ? one(linked.line, 'additions') : null, cut = linked ? one(linked.line, 'reductions') : null;
      const cmp = [];
      if (here && goEnd) {
        const diff = goEnd.v - here.v;
        cmp.push(`For the same date the form's schedule lists ${money(here.v)} of ${esc(linked.name.toLowerCase())}; the audit's figure is ${money(Math.abs(diff))} ${diff > 0 ? 'more' : 'less'}.`);
      }
      if (added && cut) {
        cmp.push(`The audit records ${money(added.v)} added and ${money(cut.v)} of reductions in the year to ${longDate(asOf)}.`);
      }
      const cu = debtCatchUps().find((x) => x.asOf === asOf);
      if (cu) cmp.push(catchUpSentence(cu));
      return `<h3 class="wc-h3">The Audit's Figure for ${esc(longDate(asOf))}</h3>
        <p class="panel-note">From the report's note on long-term liabilities. The debt is at face value. The premium and discount the report carries with it are the other two lines. The discount is carried as a negative amount. The beginning balance is at the 30 June before. Amounts printed in parentheses in the report are negative here.</p>
        <div class="table-scroll"><table class="table tight"><thead><tr><th scope="col">Line</th>${COLS.map(([, t]) => `<th scope="col" class="num">${t}</th>`).join('')}<th scope="col" class="num">${esc(longDate(asOf))}</th></tr></thead><tbody>${body}</tbody></table></div>
        <p class="draw-note">The audit's figure covers the district's whole general-obligation debt. The form's schedule covers the fund block it prints. So the two are set side by side and never added. ${cmp.join(' ')}</p>`;
    }).join('');
  }

  function debtBlock(y) {
    const DBT = D.debt, rows = (DBT && DBT.rows) || [];
    if (!rows.length) return '';
    const dates = [...new Set(rows.map((r) => r.as_of))].sort();
    const newest = (d) => rows.filter((r) => r.as_of === d).reduce((a, b) => (b.doc > a.doc ? b : a)).doc;
    const at = (d, doc = newest(d)) => rows.filter((r) => r.as_of === d && r.doc === doc);
    const find = (d, kind) => at(d).find((r) => r.kind === kind) || null;
    const codes = [...new Set(rows.filter((r) => r.kind === 'line').map((r) => r.code))].sort();
    const label = (c) => (rows.find((r) => r.code === c) || {}).name || c;
    const cell = (r) => (r ? src(money(r.v), key(y, 'budget'), r.doc, r.p) : '—');
    const lineRow = (name, f) => `<tr><th scope="row">${esc(name)}</th>${dates.map((d) => `<td class="num">${cell(f(d))}</td>`).join('')}</tr>`;
    // A date two forms disagree about: the older form's total, and which liabilities moved between them.
    const notes = dates.map((d) => {
      const all = rows.filter((r) => r.as_of === d && r.kind === 'total_indebtedness');
      if (new Set(all.map((r) => r.v)).size < 2) return '';
      const [a, b] = all.slice().sort((x, z) => x.doc - z.doc);
      const byCode = (doc) => Object.fromEntries(rows.filter((r) => r.as_of === d && r.doc === doc && r.kind === 'line').map((r) => [r.code, r.v]));
      const A = byCode(a.doc), B = byCode(b.doc);
      const why = [...new Set([...Object.keys(A), ...Object.keys(B)])].filter((c) => (A[c] || 0) !== (B[c] || 0))
        .map((c) => `${esc(label(c))} ${(B[c] || 0) - (A[c] || 0) > 0 ? 'up' : 'down'} ${money(Math.abs((B[c] || 0) - (A[c] || 0)))}`).join(', ');
      const doc = (i) => esc(docLabel(i));
      return `<p class="draw-note">Two forms estimate ${esc(longDate(d))}: ${doc(a.doc)} puts total indebtedness at ${money(a.v)}; ${doc(b.doc)}, made later, at ${money(b.v)}, ${money(Math.abs(b.v - a.v))} ${b.v > a.v ? 'higher' : 'lower'}${why ? ` (${why})` : ''}. The column shows the newer figure; the older one is named here.</p>`;
    }).join('');
    return `<section class="panel" aria-labelledby="debt-t"><h2 class="total-label" id="debt-t">What the District Owes</h2>
      <div class="table-scroll"><table class="table tight"><thead><tr><th scope="col">Line</th>${dates.map((d) => `<th scope="col" class="num">${esc(longDate(d))}</th>`).join('')}</tr></thead><tbody>
      ${codes.map((c) => lineRow(label(c), (d) => at(d).find((r) => r.code === c))).join('')}
      ${lineRow('Total long-term', (d) => find(d, 'long_term_total'))}
      ${lineRow('Short-term payables', (d) => find(d, 'short_term'))}
      ${lineRow('Total indebtedness', (d) => find(d, 'total_indebtedness'))}
      </tbody></table></div>
      <p class="panel-note after">The form's own Schedule of Indebtedness. It lists the debt on each 30 June, as the newest form printing that date sets it out. Long-term debt is the 05xx lines the form prints: bonds, extended-term financing, leases and other right-to-use arrangements, and compensated absences. Short-term payables are its cash-flow borrowing. A line the form leaves blank is left out. Amounts open the page they come from.</p>${notes}${auditedDebt({ at, dates })}</section>`;
  }

  function drawFormBalance() {
    const cv = $('res-chart');
    if (!cv || !window.Chart) return;
    const th = chartTheme(), ents = D.reserve.entries.slice().sort((a, b) => a.year - b.year), dates = formDates();
    const RED = getComputedStyle(document.documentElement).getPropertyValue('--red').trim() || PALETTE[1];
    const at = (x, dt) => x.lines.find((l) => (l.t === 'beginning' || l.t === 'ending') && l.as_of === dt);
    // One bar group per date, one bar per form: bars only, so two estimates of one date stand side by side and nothing joins them.
    const ds = ents.map((x, i) => {
      const c = PALETTE[i % PALETTE.length], vals = dates.map((dt) => at(x, dt)?.v ?? null);
      return { label: formWord(x.year), data: vals, backgroundColor: vals.map((v) => hatch(v != null && v < 0 ? RED : c)), borderColor: vals.map((v) => (v != null && v < 0 ? RED : x.year === S.y ? INK : c)),
        borderWidth: vals.map(() => (x.year === S.y ? 2.5 : 1.5)), borderRadius: 0, skipNull: true };
    });
    charts.push(new Chart(cv, { type: 'bar',
      data: { labels: dates.map(longDate), datasets: ds },
      options: { responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 }, skipNull: true,
        onClick: (_ev, els) => { if (els.length) navigate(homeHash({ y: ents[els[0].datasetIndex].year }), true); },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { title: (c) => c[0].label, label: (c) => `${c.dataset.label}: ${money(c.raw)}` } } },
        scales: { x: { ticks: { color: INK }, grid: { display: false } }, y: { ticks: { color: th.tick, callback: (n) => short(n) }, grid: { color: (c) => (c.tick && c.tick.value === 0 ? INK : th.grid) } } } } }));
  }

  /* Lines grouped by a key, each group with the total shown for it (printed or calculated). */
  function groupTotals(list, keyFn, k) {
    const m = new Map();
    for (const r of list) { const g = keyFn(r); if (!m.has(g)) m.set(g, []); m.get(g).push(r); }
    return new Map([...m].map(([g, l]) => [g, totalOf(l, k)]));
  }
  const allCalc = (ts) => ts.every((t) => !t || !t.x);

  /* Side pie: a pie to the right of a ruled list (departments, bureaus, funds). Slice i is the list's row i, and each
     row carries the slice's swatch, so the list is the pie's key. Rows past PIE_SLICES fold into one grey slice.
     items: [{ label, v, href }] in the list's order. Swatches use the CSS variables, so they follow the theme. */
  const pieVar = (i) => (i < PIE_SLICES ? `--cat-${(i % 8) + 1}` : '--cat-other');
  const pieKey = (i) => `<i class="pie-key" aria-hidden="true" style="background:var(${pieVar(i)})"></i>`;
  const piePick = {}; // canvas id -> function(row id): what a click on that pie's slice does (toggle the row's history)
  const pieTotal = (items) => items.reduce((t, x) => t + Math.max(0, x.v), 0);
  function sidePieHTML(id, caption, items) {
    const total = pieTotal(items);
    if (items.length < 2 || total <= 0) return '';
    const desc = items.filter((x) => x.v > 0).map((x) => `${x.label} ${((x.v / total) * 100).toFixed(1)}%`).join(', ');
    return `<figure class="side-pie"><div class="side-pie-box"><canvas id="${id}" role="img" aria-label="${esc(`${caption}: ${desc}. The list beside it has the amounts.`)}"></canvas></div><figcaption>${esc(caption)}</figcaption></figure>`;
  }
  function drawSidePie(id, items, fmt = money) {
    const cv = $(id);
    if (!cv || !window.Chart) return;
    const th = chartTheme(), total = pieTotal(items);
    const data = items.slice(0, PIE_SLICES).map((x, i) => ({ ...x, v: Math.max(0, x.v), c: PALETTE[i % PALETTE.length] }));
    const rest = items.slice(PIE_SLICES);
    if (rest.length) data.push({ label: `All other (${rest.length})`, v: pieTotal(rest), c: OTHER_COLOR });
    const at = (els) => (els.length ? data[els[0].index] : null);
    charts.push(new Chart(cv, {
      type: 'pie',
      data: { labels: data.map((d) => d.label), datasets: [{ data: data.map((d) => d.v), backgroundColor: data.map((d) => d.c), borderColor: BG, borderWidth: 2 }] },
      options: { responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 },
        onClick: (_ev, els) => { const x = at(els); if (x && x.href) navigate(x.href); else if (x && x.pick && piePick[id]) piePick[id](x.pick); },
        onHover: (ev, els) => { const x = at(els); ev.native.target.style.cursor = x && (x.href || x.pick) ? 'pointer' : 'default'; },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => `${c.label}: ${fmt(c.raw)} (${((c.raw / total) * 100).toFixed(1)}%)` } } } },
    }));
  }

  /* Department / bureau cards: name, share of the whole, and selected-vs-comparison bars. The whole card links.
     Each item's sel/cmp is a total from totalOf(). */
  function cardList(items, { total, k, shareOf, level, notes, keys = false }) {
    const max = Math.max(1, ...items.flatMap((i) => [Math.abs(i.sel?.v || 0), Math.abs(i.cmp?.v || 0)]));
    const bar = (t, cls, label, what) => `<div><div class="bar-label ${cls}"><span>${esc(label)}</span><span>${t ? fig(t, { notes, what }) : '<span class="missing">No figures</span>'}</span></div>
        <div class="track"><div class="fill ${cls}" style="width:${t ? Math.max(0, (t.v / max) * 100) : 0}%"></div></div></div>`;
    return items.map((it, n) => {
      const sh = total > 0 && it.sel ? (it.sel.v / total) * 100 : null;
      const share = sh == null ? '' : `<span class="share">(${sh > 0 && sh < 0.1 ? '<0.1' : sh.toFixed(1)}% of ${esc(shareOf)})</span>`;
      return `<li class="card" data-go="${esc(it.href)}"><div class="card-top"><h${level}><a href="${esc(it.href)}">${keys ? pieKey(n) : ''}${esc(it.name)}</a>${share}${it.elected ? `<span class="elected-tag">${esc(it.elected.label)}</span>` : ''}</h${level}>
        <svg class="chev" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 18 6-6-6-6"/></svg></div>
        <div class="bars">${S.c ? bar(it.cmp, 'cmp', seriesLabel(S.c), it.name) : ''}${bar(it.sel, 'sel', seriesLabel(k), it.name)}</div>${it.bta ? `<div class="card-bta">${btaMeter(it.bta)}</div>` : ''}</li>`;
    }).join('');
  }

  /* Department ledger: department, comparison, selected figure, signed change and share, as one ruled table.
     Amounts keep their PDF links; the whole row opens the department. The footer is the total shown at the top. */
  function ledgerHTML(items, { total, cmpTotal, k, notes, keys = false }) {
    // A column of departments regrouped to the 2027 org chart is usually all calculated: say so once, in its head.
    const selCalc = allCalc(items.map((i) => i.sel)), cmpCalc = allCalc(items.map((i) => i.cmp));
    const head = (label, calc) => `${esc(label)}${calc ? `<span class="calc-tag calc-head">calculated</span>` : ''}`;
    const body = items.map((i, n) => {
      const sel = i.sel?.v || 0, cmp = i.cmp?.v || 0;
      const sh = total.v > 0 && i.sel ? (sel / total.v) * 100 : null;
      const cell = (t, calc) => (t ? fig(t, { tag: !calc, notes, what: `${i.name} ${kindWordPlain().toLowerCase()}` }) : '<span class="missing">No figures</span>');
      const tog = `<button type="button" class="hist-toggle" data-hist="${i.id}" aria-expanded="false" aria-controls="dep-hist-${i.id}"><span class="sr-only">Show ${esc(i.name)} year by year</span></button>`;
      return `<tr data-go="${esc(i.href)}"><th scope="row" class="has-hist">${tog}${keys ? `<span class="keyed">${pieKey(n)}<a href="${esc(i.href)}">${esc(i.name)}</a></span>` : `<a href="${esc(i.href)}">${esc(i.name)}</a>`}</th>${S.c ? `<td class="num hide-sm">${cell(i.cmp, cmpCalc)}</td>` : ''}<td class="num">${cell(i.sel, selCalc)}</td>${S.c ? `<td class="num">${deltaHTML(sel - cmp, cmp, mny)}</td>` : ''}<td class="num hide-sm">${sh == null ? '' : (sh > 0 && sh < 0.1 ? '<0.1' : sh.toFixed(1)) + '%'}</td></tr>`;
    }).join('');
    const foot = (t) => fig(t, { notes, what: `${fn(S.f) || CFG.short} ${kindWordPlain().toLowerCase()}` });
    return `<div class="table-scroll"><table class="table ledger" aria-label="${V('department_plural')}"><thead><tr><th scope="col">${V('department')}</th>${S.c ? `<th scope="col" class="num hide-sm">${head(seriesLabel(S.c), cmpCalc)}</th>` : ''}<th scope="col" class="num">${head(seriesLabel(k), selCalc)}</th>${S.c ? '<th scope="col" class="num">Change</th>' : ''}<th scope="col" class="num hide-sm">Share</th></tr></thead>
      <tbody>${body}</tbody><tfoot><tr><th scope="row">All ${V('department_plural').toLowerCase()}</th>${S.c ? `<td class="num hide-sm">${cmpTotal ? foot(cmpTotal) : ''}</td>` : ''}<td class="num">${foot(total)}</td>${S.c ? `<td class="num">${deltaHTML(total.v - (cmpTotal?.v || 0), cmpTotal?.v || 0, mny)}</td>` : ''}<td class="num hide-sm">100%</td></tr></tfoot></table></div>`;
  }

  /* ---------- home ---------- */
  /* "▲ $5.0M (6.1%) vs 2026 Projected": says whether the total is up or down against the comparison. */
  function heroDelta(k, total, cmp) {
    if (!cmp) return '';
    const d = total.v - cmp.v, p = pctOf(d, cmp.v);
    if (!cmp.v && !total.v) return '';
    const cls = d > 0 ? 'up' : d < 0 ? 'down' : 'flat';
    const txt = Math.round(d) === 0 ? 'No change' : `${mny(Math.abs(d))}${p == null ? '' : ` (${fmtPct(Math.abs(p))})`}<span class="sr-only"> ${d > 0 ? 'higher' : 'lower'}</span>`;
    return `<p class="hero-delta"><span class="${Math.round(d) === 0 ? 'flat' : cls}">${txt}</span> vs ${esc(seriesLabel(S.c))}</p>`;
  }
  /* ---------- County: the General Fund gap, and audited actuals beside the budget ----------
   * The County's books print no General Fund balance page, so the gap is revenue minus expense of the printed totals and the
   * note says so. Actuals (budget.json `actuals`, from the audited annual reports) exist only for fund totals, General Fund
   * revenue by source and General Fund spending by function; they are shown only there, never as a variance and never
     against the ACFR's own "original budget" column. */
  function countyGapParts(k) {
    const gf = D.funds.indexOf(primFund());
    if (!has('actuals') || !isPrim(S.f) || gf < 0 || S.k !== 'expense' || !series(k)) return null;
    const ex = totalOf(rows(k).filter((r) => r.fund === gf && !isRevenue(r)), k), rv = totalOf(rows(k).filter((r) => r.fund === gf && isIncome(r)), k);
    const gap = ex.v - rv.v;
    return gap > 0 ? { ex, rv, gap, k } : null;
  }
  // What covers the gap: the year's budget resolution, shown on the General Fund Balance page (null when none is printed).
  const countyGapCover = (k) => { const rb = D.reserve && cbFind(parseKey(k).y, 'budget'); return rb && cbLine(rb, 'ending') ? rb : null; };
  /* How much of a year's gap the primary fund takes from the reserve: the draw lines the book prints as revenue (the
     City's Fund Balance Reserve) or, where the book prints none, the shortfall the year's budget resolution budgets for
     the primary fund (the County's receipts minus expenditures). 0 when the primary fund budgets a surplus: then none
     of the gap is the reserve's, and the rest comes out of the other funds' own balances. */
  const reserveGapPart = (k) => {
    const pfi = D.funds.indexOf(primFund());
    const dr = pfi >= 0 ? reserveDraw(k, pfi) : null;
    if (dr) return dr.v;
    const rb = countyGapCover(k), s = rb && cbLine(rb, 'surplus');
    return s && s.v < 0 ? -s.v : 0;
  };
  const countyGapLink = (k) => { const rb = countyGapCover(k); return rb ? ` <a class="deck-link" href="${esc(homeHash({ f: D.reserve.name, y: rb.year }))}">See the ${esc(D.reserve.name)}</a>.` : ''; };
  /* A form that prints "other financing sources" beside its revenues (the PDE-2028 form): the site's income leaves out
     borrowing and transfers, so the gap between income and spending is filled by lines the form keeps out of revenue.
     Sum those lines for one figure. The split is computed for any year (formFinancingParts); formFinancing keeps only
     the years whose income does not cover spending: null for a budget-book government, and for a year whose income
     covers it. */
  function formFinancingParts(k) {
    if (!singleBudget() || !D.not_income) return null;
    const gf = D.funds.indexOf(primFund()), cls = { borrowing: 0, transfer: 0, intrafund: 0, enterprise: 0 };
    let inc = 0, out = 0;
    for (const r of rows(k)) {
      if (gf >= 0 && r.fund !== gf) continue;
      if (!isRevenue(r)) out += r.v;
      else {
        const c = nonIncome(r.ai);
        if (!c) inc += r.v;
        else if (c in cls) {
          cls[c] += r.v;
          // 9800 is a transfer between programs of one fund; 9350 comes from an enterprise fund (the Food Service Fund).
          if (c === 'transfer') { if (/^98/.test(r.code)) cls.intrafund += r.v; else cls.enterprise += r.v; }
        }
      }
    }
    return { gap: out - inc, inc, out, borrowing: cls.borrowing, transfer: cls.transfer, intrafund: cls.intrafund, enterprise: cls.enterprise, other: cls.borrowing + cls.transfer };
  }
  function formFinancing(k) {
    const p = formFinancingParts(k);
    return p && p.gap > 0.5 && p.other > 0.5 ? p : null;
  }
  /* The words for a year's other financing sources, shared by the Fund Balance page's deck and its deficit note, so
     neither can call borrowed or transferred money "taking in" while the other names it: "Counting <amount> of
     borrowing and transfers, " where the year has them, '' where it has none. The split comes from formFinancingParts(). */
  function countingOther(k) {
    const p = formFinancingParts(k);
    if (!p || p.other <= 0.5) return '';
    const words = [p.borrowing > 0.5 ? 'borrowing' : '', p.transfer > 0.5 ? 'transfers' : ''].filter(Boolean);
    return `Counting ${mny(p.other)} of ${words.length ? listWords(words) : 'other financing sources'}, `;
  }
  /* The sentence that names what fills the gap, and what the budget does to the balance: "It takes in $282.2M, $18.7M
     less than it spends; the budget form fills that with $3.0M borrowed and $16.3M transferred in from the District's own
     funds, which this site does not count as income. The budget adds $0.6M to the Fund Balance, which ends the year at
     −$7.8M." Nothing for a government without such lines. */
  /* The parts of a form's other financing (formFinancing) and what is left after the gap, computed once for the deck
     (financingSentence) and the Income and spending chart's gap caption (mergedSectionHTML), so the two cannot split
     the same money differently. */
  function financingParts(p) {
    const bits = [];
    if (p.borrowing > 0.5) bits.push(`${mny(p.borrowing)} borrowed`);
    if (p.intrafund > 0.5) bits.push(`${mny(p.intrafund)} of intrafund transfers`);
    if (p.enterprise > 0.5) bits.push(`${mny(p.enterprise)} from ${esc(V('self_possessive'))} enterprise funds`);
    const rest = p.other - p.gap; // over the gap: added to the balance; below it: drawn from it
    const name = D.reserve ? esc(D.reserve.name) : 'fund';
    return { bits, rest, name };
  }
  // The caption's words for the same split: "covered by $19.3M of other financing — $3.0M borrowed, … — with the $600K
  // over the gap going to the Fund Balance".
  function financingCaption(p) {
    const { bits, rest, name } = financingParts(p);
    if (!bits.length) return '';
    return rest > 0.5
      ? `covered by ${mny(p.other)} of other financing sources, not income here. They are ${andList(bits)}. The ${mny(rest)} over the gap goes to the ${name}`
      : `${mny(p.other)} of it from other financing sources (${andList(bits)}), not income here${-rest > 0.5 ? `, and ${mny(-rest)} from the ${name}` : ''}`;
  }
  function financingSentence(k) {
    const p = formFinancing(k);
    if (!p) return '';
    const { bits, rest, name } = financingParts(p);
    const rb = D.reserve && cbFind(parseKey(k).y, 'budget'), beg = rb && cbLine(rb, 'beginning'), end = rb && cbLine(rb, 'ending');
    const endTxt = end ? `, which ends the year at ${balAmt(end.v, rb.doc, end.p)}` : '';
    let s = ` It takes in ${mny(p.inc)}, ${mny(p.gap)} less than it spends`;
    if (p.other > 0.5) {
      s += rest > 0.5
        ? `. That is covered by ${mny(p.other)} of other financing sources: ${andList(bits)}. This site does not count them as income. The ${mny(rest)} over the gap goes to the ${name}${endTxt}.`
        : `. ${mny(p.other)} of that gap is other financing sources: ${andList(bits)}. This site does not count them as income. ${mny(-rest)} comes out of the ${name}${endTxt}.`;
      return s;
    }
    s += '.';
    if (beg && end) {
      const ch = end.v - beg.v;
      s += ` The budget ${ch < 0 ? 'takes' : 'adds'} ${mny(Math.abs(ch))} ${ch < 0 ? 'from' : 'to'} the ${name}${endTxt}.`;
    }
    return s;
  }
  // What the gap between income and spending is made of, in the site's own terms. A chart's income bar counts money
  // coming in only, but its spending bar counts every expense line, so transfers in and charges between the
  // government's own funds show up in spending and not in income: in an all-funds view they make the gap look
  // larger than it is (the money is counted once, in the paying fund, and once as a cost in the receiving one).
  // Their total is part of the gap, and the rest is what actually has to come from somewhere else. A single fund
  // counts its own transfers as income, so its gap needs no part for them (the chart's All funds view is the case).
  function gapCover(k, gap) {
    if (!(gap > 0.5) || !D.not_income) return { internal: 0, rest: gap };
    const gf = D.funds.indexOf(S.f), allFunds = gf < 0;
    let internal = 0;
    for (const r of rows(k)) {
      if (!isRevenue(r)) continue;
      if (gf >= 0 && r.fund !== gf) continue;
      const c = nonIncome(r.ai);
      if (c === 'transfer' || (allFunds && c === 'charge')) internal += r.v;
    }
    if (internal < 0.5) return { internal: 0, rest: gap };
    return { internal, rest: Math.max(0, gap - internal) };
  }
  /* The sentence for the gap: the part that is money moved between the government's own funds (not income here) and
     the part that has to come from somewhere else. */
  function gapCoverText(internal, rest, k) {
    if (internal < 0.5) return 'not covered by income';
    if (rest <= 0.5) return `${mny(internal)} moved between the government's own funds (transfers and charges between them, not income here), which covers the gap`;
    const parts = [`${mny(internal)} moved between the government's own funds (transfers and charges between them, not income here)`];
    if (!countyGapCover(k)) return andList([...parts, `${mny(rest)} not covered by income`]);
    // Only the primary fund's own shortfall is paid from the reserve (its resolution says how much); with all funds in
    // view the rest of the gap is the other funds', out of their own balances, and with another fund in view all of it.
    const res = !S.f || isPrim(S.f) ? Math.min(rest, reserveGapPart(k)) : 0, own = rest - res;
    if (res > 0.5) parts.push(`${mny(res)} paid from the ${esc(reserveFund())}`);
    if (own > 5) parts.push(`${mny(own)} from ${S.f ? "the fund's own balance" : res > 0.5 ? "the other funds' own balances" : "the funds' own balances"}`);
    return andList(parts);
  }
  // ", spending $9.0M more than it expects to collect, covered from the General Fund's balance". The arithmetic, the
  // resolution and the audited balance are on the General Fund Balance page, which the deck links to.
  const countyGap = (k) => { const g = countyGapParts(k); return g ? `, spending ${mny(g.gap)} more than it expects to collect${countyGapCover(k) ? `, covered from the ${pfName()}'s balance` : ''}` : ''; };
  // Only when there is no comparison (so no deck): the same sentence on its own, linked to the General Fund Balance page.
  function countyGapNote(k, hasDeck) {
    const g = countyGapParts(k);
    if (!g || hasDeck) return '';
    return `<p class="draw-note">The ${esc(seriesLabel(k))} spends ${mny(g.gap)} more than it expects to collect${countyGapCover(k) ? `, covered from the ${pfName()}'s balance` : ''}.${countyGapLink(k)}</p>`;
  }
  /* County notes as shown: no page numbers, file names as plain words (the government's text `source_labels`), "Budget"
     in place of "adopted budget", no Actual-versus-Budget percentage, and nothing about the audit report's own Original
     column (it is not used). */
  const fileLabelSteps = () => (SENT('source_labels', []) || []).map((s) => [
    new RegExp(s.file.replace(/[.*+?^$()|[\]\\]/g, '\\$&').replace('{year}', '(\\d{4})'), 'g'), s.label.replace('{year}', '$1')]);
  const cleanNote = (t) => scrubPages(fileLabelSteps().reduce((x, [rx, to]) => x.replace(rx, to), t)
    .replace(/Actual revenue ran [^.]*\.\s*/g, '').replace(/adopted budget/gi, 'Budget').replace(/was adopted/g, 'was passed'));
  const noOriginal = (t) => /original/i.test(t);
  const gbHref = (r) => `${CFG.pdf_path}ACFR/${encodeURIComponent(r.doc)}#page=${r.p}`;
  const gbLink = (text, r) => `<a class="src" href="${gbHref(r)}" target="_blank" rel="noopener" title="View in the County's audited report" aria-label="${esc(text)}: open source page in the ${r.year} audited annual report">${text}</a>`;
  /* The audited balances of every governmental fund (fund_balance_gaap.json), one column per year, each figure linked to
     its page. Shown on the primary fund's balance page under Balance by Year. */
  function gbTableHTML() {
    if (!GB) return '';
    const years = [...new Set(GB.rows.map((r) => r.year))].sort((a, b) => a - b), lines = [...new Set(GB.rows.map((r) => r.line))];
    return `<div class="table-scroll"><table class="table ledger" aria-label="Fund balances of governmental funds at December 31"><thead><tr><th scope="col">At December 31</th>${years.map((y) => `<th scope="col" class="num">${yl(y)}</th>`).join('')}</tr></thead><tbody>${lines.map((ln) => `<tr><th scope="row">${esc(ln)}</th>${years.map((y) => { const r = GB.rows.find((x) => x.year === y && x.line === ln); return `<td class="num">${r ? gbLink(money(r.v), r) : '—'}</td>`; }).join('')}</tr>`).join('')}</tbody></table></div>`;
  }

  /* ---------- The audit report's own figures (budget.json `audited`) ----------
     The auditor's Budgetary Comparison Schedule prints the primary fund's spending by bureau and its income by source
     with the original budget, the final budget and the year's actual; the balance sheet gives the fund's year-end
     balance. The site's own Actual column is the budget book's and is unaudited, so where the two differ both figures
     are shown and the difference is marked, never explained (the plan's D3). Nothing here joins a trend series, the
     Budget year control, Compare with, Totals by Year, the headline or What changed: these are closed years printed
     once by the auditor. Every figure is linked to its PDF page; a sum of the site's own rows carries `calculated`. */
  const auA = () => (has('audited') ? D.audited || null : null);
  const auLab = () => auA().labels.schedule_label;
  const auJoin = (xs) => (xs.length > 1 ? `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}` : xs[0] || '');
  // The budget book's Actual for one audit line: its org codes' non-revenue rows of that year's Actual series.
  function auBook(year, line) {
    const k = key(year, 'actual'), codes = line.codes || [];
    if (!codes.length || !series(k)) return null;
    const list = rows(k).filter((r) => !isRevenue(r) && codes.includes(r.code.split('-')[0]));
    return list.length ? totalOf(list, k) : null;
  }
  // A marked difference between the book's Actual and the audit report's, in either direction (no cause stated).
  const auGapMark = (book, a) => {
    const d = Math.round(book - a);
    if (Math.abs(d) <= 5) return '';
    const t = `The budget book's Actual is ${money(Math.abs(d))} ${d > 0 ? 'more' : 'less'} than the ${auLab().toLowerCase()}`;
    return ` <span class="gap-mark" title="${esc(t)}"><span aria-hidden="true">${GAP_SIGN}</span><span class="sr-only"> (${esc(t)})</span></span>`;
  };
  const auBookCell = (year, line) => { const t = auBook(year, line); return t ? fig(t) + auGapMark(t.v, line.a) : '—'; };
  // An audit balance-sheet row's total for a year, or null where the audit does not cover that year.
  const auBalTotal = (year) => { const A = auA(); return A ? A.balance.find((b) => b.year === year && b.total) || null : null; };
  const auVal = (y, sec) => { const A = auA(); return A ? A.lines.find((r) => r.year === y && r.section === sec) || null : null; };
  // Actual against the final budget, in words. The audit's own variance is favourable-positive, so on its own the
  // sign reads backwards — an under-budget spend prints as a green plus. Actual minus final carries one direction for
  // income and spending alike; the amount is absolute and these cells carry no colour.
  const auVar = (r) => {
    const d = r.a - r.f;
    if (d === 0) return 'on budget';
    const pct = r.f ? ` (${fmtPct(Math.abs(d / r.f) * 100)})` : '';
    return `${money(Math.abs(d))} ${d < 0 ? 'under' : 'over'} budget${pct}`;
  };
  // A line the auditor printed differently from the book (or differently from itself) is marked here; the
  // explanation and the evidence are on About, which the note under the table points to.
  const auFlag = (r) => (r.flags && r.flags.length
    ? ` <span class="known-mark" title="${esc(r.flags.map((f) => D.known_issues[f.known_issue]?.note || 'a known issue in the source').join('; '))}">⚠</span>`
    : '');

  // The statement the fund in view is read from: the City's audit prints the primary fund only, while the County's
  // prints one per fund and can report several of the site's funds together (its Funds H, R and EI).
  function auSched() {
    const A = auA();
    if (!A) return null;
    const list = A.funds || [{ fund: A.fund, book_funds: [A.fund] }];
    const f = S.f || A.fund;
    return list.find((s) => (s.book_funds || [s.fund]).includes(f))
      || (!S.f || isPrim(S.f) ? list.find((s) => s.fund === A.fund) : null);
  }

  // The long-term liabilities table sits inside What the City owes wherever that panel is on the page (the merged Overview).
  const debtHere = () => (mergedHome() && owesData() ? '' : auditedDebt(null));
  function auditedHTML() {
    const A = auA(), sch = auSched();
    if (!A || !sch) return '';
    const lab = auLab(), yrs = A.years.slice().sort((a, b) => a - b);
    if (!A.years.includes(S.y)) {
      const links = yrs.map((y) => `<a href="${esc(homeHash({ y, m: 'actual' }))}">${esc(yl(y))}</a>`);
      return `<section class="panel" id="sec-audited"><p class="panel-note">${esc(lab)} figures exist for ${auJoin(links)}.</p>${debtHere()}</section>`;
    }
    const y = S.y, rowsY = A.lines.filter((r) => r.year === y && (!r.fund || r.fund === sch.fund));
    const isOut = (r) => r.section === 'transfer_out' || (r.section === 'transfer' && /\bout\b/i.test(r.line));
    const isIn = (r) => r.section === 'transfer_in' || (r.section === 'transfer' && /\bin\b/i.test(r.line));
    // A printed total row is drawn in the footer, not again among the lines above it.
    const spend = rowsY.filter((r) => (r.section === 'expenditure' || isOut(r)) && r.row_type !== 'total');
    const income = rowsY.filter((r) => (r.section === 'revenue' || isIn(r)) && r.row_type !== 'total');
    const net = rowsY.filter((r) => r.section === 'net_change');
    const tot = (sec) => rowsY.find((r) => r.row_type === 'total' && r.section === sec) || null;
    const uses = rowsY.find((r) => r.section === 'uses') || tot('expenditure'), useTr = tot('transfer');
    const sources = rowsY.find((r) => r.section === 'sources') || tot('revenue');
    const withBook = rowsY.some((r) => (r.codes || []).length); // the City's audit beside the books' own Actual
    // Each table starts a new group of headings.
    let auHeading = null;
    const span = (r, what) => esc(r[what]);
    // The heading names the department or fund the statement prints above its lines. It is the same word on
    // every line of a group, so it goes once, at the first line of the group, not on all of them.
    const label = (r) => {
      if (!r.heading) return r.line;
      if (r.heading === auHeading) return r.line;
      auHeading = r.heading;
      return `${r.heading} — ${r.line}`;
    };
    // The schedule's own department subtotals stay bold as their department's row; the lines under them are plain.
    const spendRow = (r) => (r.row_type === 'subtotal'
      ? `<tr><td><strong>${esc(label(r))}${auFlag(r)}</strong></td><td class="num">${srcDoc(money(r.o), r.doc, r.p)}</td><td class="num">${srcDoc(money(r.f), r.doc, r.p)}</td>${withBook ? '<td class="num">—</td>' : ''}<td class="num">${srcDoc(money(r.a), r.doc, r.p)}</td><td class="num">${auVar(r)}</td></tr>`
      : `<tr><td>${esc(label(r))}${auFlag(r)}</td><td class="num">${srcDoc(money(r.o), r.doc, r.p)}</td><td class="num">${srcDoc(money(r.f), r.doc, r.p)}</td>${withBook ? `<td class="num">${auBookCell(y, r)}</td>` : ''}<td class="num">${srcDoc(money(r.a), r.doc, r.p)}</td><td class="num">${auVar(r)}</td></tr>`);
    const incomeRow = (r) => (r.row_type === 'subtotal'
      ? `<tr><td><strong>${esc(label(r))}${auFlag(r)}</strong></td><td class="num">${srcDoc(money(r.o), r.doc, r.p)}</td><td class="num">${srcDoc(money(r.f), r.doc, r.p)}</td><td class="num">${srcDoc(money(r.a), r.doc, r.p)}</td><td class="num">${auVar(r)}</td></tr>`
      : `<tr><td>${esc(label(r))}${auFlag(r)}</td><td class="num">${srcDoc(money(r.o), r.doc, r.p)}</td><td class="num">${srcDoc(money(r.f), r.doc, r.p)}</td><td class="num">${srcDoc(money(r.a), r.doc, r.p)}</td><td class="num">${auVar(r)}</td></tr>`);
    // A printed total row: the schedule's own "Total revenues" / "Total expenditures" / transfers, and the net lines
    // a statement prints after them (the County's do; the City's audit instead prints labeled sources and uses totals).
    const foot = (t, book) => `<tr><td>${esc(t.line)}${auFlag(t)}</td><td class="num">${srcDoc(money(t.o), t.doc, t.p)}</td><td class="num">${srcDoc(money(t.f), t.doc, t.p)}</td>${book && withBook ? '<td class="num">—</td>' : ''}<td class="num">${srcDoc(money(t.a), t.doc, t.p)}</td><td class="num">${t.var == null ? '—' : auVar(t)}</td></tr>`;
    const over = spend.filter((r) => r.row_type === 'line' && r.var < 0)
      .map((r) => `${span(r, 'line')} (${srcDoc(money(-r.var), r.doc, r.p)} over)`);
    const overHTML = over.length ? `<p class="panel-note">Spent more than the final budget in ${esc(yl(y))}: ${auJoin(over)}.</p>` : '';
    const fundTag = sch.fund !== A.fund ? `: ${esc(fn(sch.fund))}` : '';
    const knownCount = rowsY.filter((r) => r.flags && r.flags.length).length;
    const bookNote = withBook
      ? 'The budget book\'s own Actual column is unaudited. Where the two differ, both figures are shown and the difference is marked. The site does not say why.'
      : `${esc(V('self_possessive', 'its').replace(/^./, (c) => c.toUpperCase()))} budget books print no actual column, so no book figure stands beside these.`;
    const spendHTML = `<h3 class="wc-h3">Spending</h3>
      <div class="table-scroll"><table class="table" aria-label="${esc(`Spending, ${lab}, ${yl(y)}${fundTag ? `, ${fn(sch.fund)}` : ''}`)}">
        <thead><tr><th scope="col">Line</th><th scope="col" class="num">Original budget</th><th scope="col" class="num">Final budget</th>${withBook ? '<th scope="col" class="num">Actual (budget book)</th>' : ''}<th scope="col" class="num">${esc(lab)}</th><th scope="col" class="num">Against final budget</th></tr></thead>
        <tbody>${spend.map(spendRow).join('')}</tbody>${uses || useTr ? `<tfoot>${[uses, useTr].filter(Boolean).map((t) => foot(t, true)).join('')}</tfoot>` : ''}</table></div>`;
    auHeading = null; // Income starts its own groups of headings
    const incomeHTML = `<h3 class="wc-h3">Income</h3>
      <div class="table-scroll"><table class="table" aria-label="${esc(`Income, ${lab}, ${yl(y)}${fundTag ? `, ${fn(sch.fund)}` : ''}`)}">
        <thead><tr><th scope="col">Line</th><th scope="col" class="num">Original budget</th><th scope="col" class="num">Final budget</th><th scope="col" class="num">${esc(lab)}</th><th scope="col" class="num">Against final budget</th></tr></thead>
        <tbody>${income.map(incomeRow).join('')}</tbody>${sources || net.length ? `<tfoot>${[sources, ...net].filter(Boolean).map((t) => foot(t, false)).join('')}</tfoot>` : ''}</table></div>`;
    return `<section class="panel" id="sec-audited" tabindex="-1" aria-labelledby="aud-t"><h2 class="panel-title" id="aud-t">Budget, Actual and ${esc(lab)}, ${esc(yl(y))}${fundTag}</h2>
      <p class="panel-note">The columns headed ${esc(lab)} come from the auditor's budget-to-actual statement for ${esc(y)}, printed with the original budget, the final budget and the year's actual. ${bookNote}${knownCount ? ' ⚠ marks a line whose printed figure is the subject of a known issue in the source; the explanation and its page are on About.' : ''}</p>
      <details class="values"><summary>About these figures</summary><ul>${(A.note || []).map((t) => `<li>${esc(t)}</li>`).join('')}</ul></details>
      ${spendHTML}
      ${overHTML}
      ${incomeHTML}${debtHere()}</section>`;
  }

  /* On a bureau's page: what the audit report prints for that unit, every year it covers, newest first. The book's
     Actual is built the same way as on the home section; a line the audit groups across units says so. */
  function auditedUnitHTML(ui) {
    const A = auA();
    if (!A || (S.f && S.f !== A.fund)) return '';
    const lab = auLab(), mine = A.lines.filter((l) => (l.units || []).includes(ui));
    if (!mine.length) return '';
    const years = [...new Set(mine.map((l) => l.year))].sort((a, b) => b - a);
    const body = years.map((y) => mine.filter((l) => l.year === y).map((l) =>
      `<tr><td>${esc(yl(y))}</td><td>${esc(l.line)}</td><td class="num">${srcDoc(money(l.o), l.doc, l.p)}</td><td class="num">${srcDoc(money(l.f), l.doc, l.p)}</td><td class="num">${auBookCell(y, l)}</td><td class="num">${srcDoc(money(l.a), l.doc, l.p)}</td><td class="num">${auVar(l)}</td></tr>`).join('')).join('');
    const others = [...new Map(mine.filter((l) => (l.units || []).length > 1).map((l) => [l.line, l])).values()]
      .map((l) => `<p class="panel-note">${esc(l.line)} in the ${esc(lab)} also covers ${auJoin(l.units.filter((u) => u !== ui).map((u) => esc(unitLabel(u, 'expense'))))}.</p>`).join('');
    return `<section class="panel" id="sec-audited" tabindex="-1" aria-labelledby="aud-u-t"><h2 class="panel-title" id="aud-u-t">${esc(lab)}, by year</h2>
      <p class="panel-note">Original and final budget, the audit report's actual and the budget book's own Actual for this line, as the auditor printed it. The book's Actual is unaudited and marked where it differs.</p>
      <div class="table-scroll"><table class="table" aria-label="${esc(`${lab}, by year`)}">
        <thead><tr><th scope="col">Year</th><th scope="col">Audit line</th><th scope="col" class="num">Original</th><th scope="col" class="num">Final</th><th scope="col" class="num">Actual (budget book)</th><th scope="col" class="num">${esc(lab)}</th><th scope="col" class="num">Against final budget</th></tr></thead>
        <tbody>${body}</tbody></table></div>${others}</section>`;
  }

  /* ---------- The merged overview: money in and money out on one page ----------
     Both sides of the fund on one screen: what goes out, what comes in, the gap between them, and what it
     costs a resident. It replaces the Show / Spending·Income pair on the home route. Add `&merged=0` (or
     `?merged=0`) to the address to get the old two-mode page back. Nothing here computes a figure the site
     does not already compute: the totals, the draw and the tax line come from the same helpers as before. */
  const MERGED = true;
  const mergedHome = () => MERGED && route.name === 'home' && !isReserve() && !/[?&]merged=0(&|$)/.test(location.search);
  const MV_TOP = 5; // rows named by the ledger; the rest fold into one "Other" bar segment and the disclosure

  // Money in, grouped the way the Income Sources table groups it: one row per source, named as the newest
  // book that prints it prints it, so a group the books renamed stays one row across the two figures.
  function incomeGroups(k, cmpKey, scope = null) {
    const name = new Map();
    for (const kk of [cmpKey, k].filter(Boolean)) for (const r of rows(kk)) if (isIncome(r)) name.set(`${r.code}|${r.fund}`, sourceOf(r));
    const g = new Map();
    for (const kk of [cmpKey, k].filter(Boolean)) {
      for (const r of scoped(kk, { kind: 'revenue', ...(scope || {}) })) {
        const s = name.get(`${r.code}|${r.fund}`) || sourceOf(r), sk = sourceKey(s);
        const o = g.get(sk) || { name: s, v: 0, cmp: 0, d: r.d, p: r.p, k, rows: [] };
        if (kk === k) { o.v += r.v; o.rows.push(r); if (r.p < o.p) o.p = r.p; } else o.cmp += r.v;
        g.set(sk, o);
      }
    }
    // Each group's figure is a total like any other (totalOf): printed where the book prints one for exactly its
    // lines, the line itself where it is one, else this site's sum, which links to what calculated means.
    for (const o of g.values()) if (o.rows.length) { o.t = totalOf(o.rows, k); o.v = o.t.v; }
    return [...g.values()].filter((x) => x.v || x.cmp).sort((a, b) => b.v - a.v || b.cmp - a.cmp);
  }

  const mvPct = (v, base) => (base > 0 ? (v / base) * 100 : 0);
  const mvRamp = (i) => `rv${Math.min(i + 1, 5)}`; // one ink ramp; `side` still names the bar in its label

  // The first MV_TOP groups, then one bar segment for the remainder — the bar has to add up to the total, but the
  // ledger does not: a summed "Other departments" line says less than the five it follows and the fold underneath, so
  // the ledger shows the five and then its own "Show the N other departments" (owner, 2026-12-02).
  // Re-sorted by size afterwards: the ramp says "largest share strongest", so a folded "Other" that is
  // bigger than a group it was folded after has to take its place in the order, not the palest step.
  function mvFold(all, noun) {
    const top = all.slice(0, MV_TOP), rest = all.slice(MV_TOP);
    // "Other 9" put a count where a word belongs and read like a code; the noun names the bucket and the
    // disclosure below carries the number.
    if (rest.length) top.push({ name: `Other ${noun}`, v: rest.reduce((t, x) => t + x.v, 0), cmp: rest.reduce((t, x) => t + x.cmp, 0), other: rest, d: rest[0].d, p: rest[0].p });
    return top.sort((a, b) => b.v - a.v || b.cmp - a.cmp);
  }

  /* A bar's segments are buttons: hover (or focus) reads out the name, amount and share; a click opens the
     thing the segment stands for — a department page, that source's history in Income Sources, or the
     "Other n" disclosure. They are out of the tab order and aria-hidden, exactly like a pie slice: the
     ledger below is the keyboard path, and the bar keeps one summary description for screen readers. */
  function mvBar(groups, total, axMax, side, what, tail) {
    const segs = groups.map((g, i) => {
      const tip = `${g.name} · ${money(g.v)} · ${mvPct(g.v, total).toFixed(1)}%`;
      const hook = g.href ? ` data-mvhref="${esc(g.href)}"` : g.other ? ' data-mvmore="1"' : ` data-mvsrc="${esc(g.name)}"`;
      const isTail = i >= MV_TOP;   // past the named top: a department of its own, in the rest tone
      // The largest segment names itself: at rest the bar used to be anonymous, and matching a segment to a
      // ledger row meant counting swatches from memory. Narrow segments stay unnamed; the chip has them.
      const lead = total ? (Math.max(0, g.v) / total) * 100 : 0;
      const axisShare = axMax ? (Math.max(0, g.v) / axMax) * 100 : 0;
      // Every named segment carries its name and share; fitBarLabels() writes them into the segments that have room,
      // left to right, and stops at the first that does not (the folded bucket is never named).
      const named = !g.other && axisShare >= 6 ? ` data-mvname="${esc(g.name)}" data-mvpct="${lead.toFixed(1)}%"` : '';
      return `<button type="button" class="mv-seg ${isTail ? 'rvt' : mvRamp(i)}" style="width:${(Math.max(0, g.v) / axMax * 100).toFixed(3)}%"
        tabindex="-1" aria-hidden="true" data-tip="${esc(tip)}"${hook}${named}></button>`;
    }).join('');
    const said = groups.slice(0, MV_TOP).map((g) => `${g.name} ${money(g.v)}`).join(', ');
    const more = groups.length > MV_TOP ? `, and ${groups.length - MV_TOP} more` : '';
    return `<div class="mv-bar" role="img" aria-label="${esc(what)}, ${money(total)}: ${esc(said)}${more}${tail ? `. ${esc(tail)}` : ''}">${segs}</div>`;
  }


  function mvChange(d, cmp) {
    if (cmp == null) return '';
    if (Math.round(d) === 0) return '<span class="mv-cmp">No change</span>';
    return deltaHTML(d, cmp, mny);
  }

  function mvLedgerHead(name, count, side) {
    return `<div class="mv-lhead"><h3 class="mv-lh"><b>${esc(name)}</b> <span>${count}</span></h3>
      <span class="mv-sort" role="group" aria-label="Sort ${esc(name)} by"><button type="button" class="mv-sortb" data-sort="v" data-side="${side}" aria-pressed="true">Amount</button><button type="button" class="mv-sortb" data-sort="d" data-side="${side}" aria-pressed="false">Change</button></span></div>`;
  }

  function mvLedger(groups, all, side, total, k, cmpTotal) {
    // An amount: a total (totalOf) shows as printed or as this site's sum, like everywhere else; a figure handed in
    // already marked calculated links to what that means; anything else links to its page.
    const amt = (g, calc) => (g.t ? fig(g.t, { text: money(g.v) }) : calc ? `${calcLink(money(g.v))}${CALC_TAG}` : src(money(g.v), k, g.d, g.p));
    // A name carries a chevron: its history opens under the row, in the list's shape, one at a time. A
    // spending row's chevron carries the department's index (data-hist); an income row's carries the
    // source's key (data-hist-src) — mountFlowHistory tells the two apart. The chevron's column is
    // reserved for the whole ledger once any row carries one, so a row without a history (fewer than two
    // years of figures) does not pull its name out of line with the others.
    const folded = groups.find((g) => g.other);
    const hasTog = (g) => g.hist != null || g.src != null;
    const arrows = groups.some(hasTog) || (folded ? folded.other.some(hasTog) : false);
    const tog = (g) => (g.hist != null
      ? `<button type="button" class="hist-toggle" data-hist="${g.hist}" aria-expanded="false"><span class="sr-only">Show ${esc(g.name)} year by year</span></button>`
      : g.src != null
        ? `<button type="button" class="hist-toggle" data-hist-src="${esc(g.src)}" aria-expanded="false"><span class="sr-only">Show ${esc(g.name)} year by year</span></button>`
        : '');
    const nm = `<span class="mv-nm${arrows ? ' has-hist' : ''}">`;
    // The remainder is a segment of the bar, not a row: the fold below the five carries it (mvFold).
    const rows = groups.filter((g) => !g.other).map((g, i) => {
      // An income source's name opens the Income sources page: the Overview no longer carries that table, so the
      // link is a page, keeping the selections in view. A row with its own href (a department) keeps it.
      const href = g.href || eh(`income-sources?${query()}`);
      return `<li class="mv-lrow" data-v="${g.v}" data-d="${g.v - g.cmp}"><i class="mv-sw ${mvRamp(i)}" aria-hidden="true"></i>
        ${nm}${tog(g)}<a href="${esc(href)}">${esc(g.name)}</a><span class="mv-sh">${mvPct(g.v, total.v).toFixed(1)}%</span>${g.bta ? `<span class="mv-bta">${btaMeter(g.bta)}</span>` : ''}</span>
        <span class="mv-v">${amt(g, g.calc)}</span><span class="mv-d">${mvChange(g.v - g.cmp, cmpTotal ? g.cmp : null)}</span></li>`;
    }).join('');
    const more = folded ? `<li class="mv-more"><details><summary>Show the ${folded.other.length} ${esc(one(folded.name.replace(/^Other /, 'other '), folded.other.length))}</summary><ul>
      ${folded.other.map((g) => `<li class="mv-lrow mv-sub" data-v="${g.v}" data-d="${g.v - g.cmp}">${nm}${tog(g)}${g.href ? `<a href="${esc(g.href)}">${esc(g.name)}</a>` : esc(g.name)}${g.bta ? `<span class="mv-bta">${btaMeter(g.bta)}</span>` : ''}</span>
        <span class="mv-v">${amt(g, g.calc || folded.calc)}</span><span class="mv-d">${mvChange(g.v - g.cmp, cmpTotal ? g.cmp : null)}</span></li>`).join('')}
      </ul></details></li>` : '';
    return `<ul class="mv-ledger">${rows}${more}</ul>
      <p class="mv-all"><span>All ${esc(side === 'in' ? 'income' : 'spending')}</span><span>${'calc' in total ? fig(total, { text: money(total.v) }) : src(money(total.v), k, total.d, total.p)}</span></p>`;
  }

  /* "1 department", "2 departments": the noun a count takes, singular when the count is one. */
  const one = (noun, n) => (n === 1 && /s$/.test(noun) ? noun.replace(/s$/, '') : noun);
  /* Income split by the areas that hold only income (government.yaml display.income_split: department), e.g. a school
     form's local / state / federal revenue groups: one row each with its amount (the form's own total where it prints
     one, else our sum, labelled calculated), its share and its page. Empty where the government does not ask for it. */
  function incomeSplitHTML(k) {
    if (CFG.income_split !== 'department' || !series(k)) return '';
    const list = scoped(k, { kind: 'revenue' });
    const sel = groupTotals(list, (r) => r.od, k);
    const cmp = S.c && series(S.c) ? groupTotals(scoped(S.c, { kind: 'revenue' }), (r) => r.od, S.c) : new Map();
    const ds = [...new Set([...sel.keys(), ...cmp.keys()])].filter((d) => O.departments[d]?.income === true)
      .sort((a, b) => (sel.get(b)?.v || 0) - (sel.get(a)?.v || 0));
    if (ds.length < 2) return '';
    const total = totalOf(list, k).v, notes = new Map();
    const calc = ds.every((d) => !sel.get(d) || !sel.get(d).x);
    // These rows are departments that hold only income, so the chevron opens the department's revenue
    // history — trendData read as revenue, because the page's own kind is spending (S.k is 'expense' on
    // the Overview, and the scope has to say revenue itself). Fewer than two years of figures: no
    // chevron, as in the ledgers.
    const body = ds.map((d) => {
      const t = sel.get(d), c = cmp.get(d)?.v || 0, v = t ? t.v : 0, sh = total > 0 ? (v / total) * 100 : 0;
      const yrs = new Set(trendData({ dept: d, kind: 'revenue' }).filter((p) => p.v != null).map((p) => p.y)).size;
      const tog = yrs >= 2 ? `<button type="button" class="hist-toggle" data-hist-rev="${d}" aria-expanded="false"><span class="sr-only">Show ${esc(O.departments[d].name)} year by year</span></button>` : '';
      return `<tr><th scope="row"${tog ? ' class="has-hist"' : ''}>${tog}<a href="${esc(deptHash(d, { k: 'revenue' }))}">${esc(O.departments[d].name)}</a></th><td class="num">${t ? fig(t, { tag: !calc, notes, what: O.departments[d].name }) : '<span class="missing">No figures</span>'}</td>${S.c ? `<td class="num">${deltaHTML(v - c, c, mny)}</td>` : ''}<td class="num hide-sm">${sh > 0 && sh < 0.1 ? '<0.1' : sh.toFixed(1)}%</td></tr>`;
    }).join('');
    return `<div class="mv-split" id="income-split"><h3 class="mv-lh"><b>${esc(SENT('income_split_title', 'Income by area'))}</b></h3>
      <p class="panel-note">${esc(SENT('income_split_note', ''))}</p>
      <div class="table-scroll"><table class="table ledger" aria-label="${esc(SENT('income_split_title', 'Income by area'))}"><thead><tr><th scope="col">${esc(V('department'))}</th><th scope="col" class="num">${esc(seriesLabel(k))}${calc ? '<span class="calc-tag calc-head">calculated</span>' : ''}</th>${S.c ? '<th scope="col" class="num">Change</th>' : ''}<th scope="col" class="num hide-sm">Share</th></tr></thead><tbody>${body}</tbody></table></div>${gapNotes(notes)}</div>`;
  }
  function mergedSectionHTML(k, out, outCmp, inc, incCmp, items, inGroups, drawOverride, opts = {}) {
    // A multiple of the tick step, so the last tick is the axis's end: rounding to 10M left the Out bar
    // ending past an unlabelled edge ($87.7M against ticks that stopped at $80M).
    // The step grows with the axis, so a County ($220M) axis carries 7 labels instead of 12 crowded ones.
    const axTop = Math.max(out.v, inc.v, 2e7);
    const axStep = axTop <= 1.2e8 ? 2e7 : axTop <= 2.4e8 ? 4e7 : axTop <= 6e8 ? 1e8 : 2e8;
    const axMax = Math.ceil(axTop / axStep) * axStep;
    const outAll = items.map((i) => ({ name: i.name, v: i.sel?.v || 0, cmp: i.cmp?.v || 0, href: i.href, d: i.sel?.d, p: i.sel?.p, calc: i.calc, hist: i.hist ?? i.id, t: i.sel && 'calc' in i.sel ? i.sel : null, bta: i.bta || null }));
    // The Overview's flow gives its income rows the same year-by-year chevron the spending rows carry.
    // Each row carries its source's key — the source incomeGroups() grouped its lines under, from the
    // account's own source and never from the row's position or its printed spelling — and opens the
    // shared income points (incomeSourcePoints) under it. A department page's flow has no history
    // handler on either side, so its rows carry no key. Fewer than two years of figures: no chevron,
    // there is no line to draw.
    const flowSrc = mergedHome() ? incomeSourcePoints() : null;
    const inAll = inGroups.map((g) => {
      const src = g.key != null ? g.key : flowSrc && g.rows && g.rows.length ? sourceKey(sourceOf(g.rows[0])) : null;
      const h = src != null && flowSrc ? flowSrc.pts.get(src) : null;
      const yrs = h ? new Set(h.pts.filter((p) => p.v != null).map((p) => p.y)).size : 0;
      return { name: g.name, v: g.v, cmp: g.cmp, d: g.d, p: g.p, t: g.t || null, src: yrs >= 2 ? src : null };
    });
    const spendNoun = opts.spendNoun || V('department_plural', 'departments').toLowerCase();
    const outG = mvFold(outAll, spendNoun), inG = mvFold(inAll, opts.inNoun || 'sources');
    const inAt = mvPct(inc.v, axMax), gapAt = mvPct(Math.max(0, out.v - inc.v), axMax);
    const bar = 'calc((100% - 208px) * ';
    const ticks = [];
    for (let t = 0; t <= axMax; t += axStep) ticks.push(`<span style="left:${mvPct(t, axMax).toFixed(3)}%"${t === 0 ? ' data-first' : ''}>$${t / 1e6}M</span>`);
    const gap = out.v - inc.v;
    const gf = D.funds.indexOf(DEFAULT_FUND);
    const draw = drawOverride !== undefined ? drawOverride : (gap > 0 && D.reserve && gf >= 0 && S.f === D.funds[gf] ? reserveDraw(k, gf) : null);
    // A form whose gap is filled by other financing sources (borrowing, transfers in) says so, rather than leaving the
    // reader with "not covered by income" when the form does cover it - just not with income.
    const fin = gap > 0 && !draw ? formFinancing(k) : null;
    // Where the book prints no draw line, the primary fund's own view still names the reserve for the shortfall its
    // budget resolution budgets (reserveGapPart), as the fund table does.
    const resv = gap > 0 && !draw && S.f && isPrim(S.f) ? Math.min(gap, reserveGapPart(k)) : 0;
    const finHow = fin ? andList([fin.borrowing > 0.5 ? `${mny(fin.borrowing)} borrowed` : '',
      fin.intrafund > 0.5 ? `${mny(fin.intrafund)} intrafund transfers` : '',
      fin.enterprise > 0.5 ? `${mny(fin.enterprise)} from enterprise funds` : ''].filter(Boolean)) : '';
    const finDraw = fin && fin.other < gap - 0.5 ? `${mny(gap - fin.other)} from the ${esc(reserveFund())}` : '';
    // A cross-basis gap: transfers in and charges between the government's own funds are in the spending bar and
    // not in the income bar, so they are part of the gap but are not money that has to come from the reserve.
    const gapCoverInfo = gapCover(k, gap);
    const cover = gapCoverText(gapCoverInfo.internal, gapCoverInfo.rest, k);
    // A form's other financing (borrowing and transfers in) is split exactly as the deck splits it (financingParts).
    const finCap = fin ? financingCaption(fin) : '';
    const gapWhy = finCap ? finCap : gapCoverInfo.internal > 0.5 && gapCoverInfo.internal / gap > 0.1
      ? cover
      : draw ? `paid from the ${esc(reserveFund())}`
        : resv > 0.5 ? (gap - resv > 5 ? `${mny(resv)} paid from the ${esc(reserveFund())} and ${mny(gap - resv)} not covered by income` : `paid from the ${esc(reserveFund())}`)
          : finHow ? `not covered by income — ${andList([finHow, finDraw].filter(Boolean))}` : 'not covered by income';
    const cap = `${'\u2212'}${money(gap)} ${opts.gapText || gapWhy}`;
    return `<h2 class="panel-title" id="flow-t">Income and spending</h2>
      <div class="mv-flow">
        <div class="mv-ticks" aria-hidden="true"><span></span><span class="mv-scale">${ticks.join('')}</span><span></span></div>
        <div class="mv-bars">
          <div class="mv-row"><span class="mv-who">Income</span><div class="mv-barwrap">${mvBar(inAll, inc.v, axMax, 'in', 'Income')}</div><span class="mv-amt">${money(inc.v)}</span></div>
          <div class="mv-row mv-out-row"><span class="mv-who">Spending</span><div class="mv-barwrap">${mvBar(outAll, out.v, axMax, 'out', 'Spending', gap > 0 && !opts.hideGap ? `Spending exceeds income by ${money(gap)}, ${gapWhy}` : '')}</div><span class="mv-amt">${money(out.v)}</span></div>
          <span class="mv-rule" aria-hidden="true" style="left:calc(76px + ${bar}${(inAt / 100).toFixed(5)}))"></span>
          ${gap > 0 && !opts.hideGap ? `<div class="mv-gap"><div class="mv-bracket" aria-hidden="true" style="left:calc(76px + ${bar}${(inAt / 100).toFixed(5)}));width:calc((100% - 208px) * ${(gapAt / 100).toFixed(5)})"></div><p class="mv-cap">${cap}</p></div>` : ''}
        </div>
        ${opts.hideGap ? '' : gap > 0 ? `<p class="mv-gapnote">${cap}.</p>` : `<p class="mv-gapnote">Income covers spending, with ${money(-gap)} left over.</p>`}
      </div>
      <p class="panel-note mv-note after">${opts.note || `Both bars are drawn on one scale, so their ends can be compared. The dashed rule is the fund’s income. Spending past it is ${gapWhy}.`}</p>
      ${opts.split || ''}
      <div class="mv-ledgers mv-flow">
          <section class="mv-led" aria-label="Income">${mvLedgerHead('Income', opts.inNoun ? `${inAll.length} ${one(opts.inNoun, inAll.length)}` : `${inAll.length} source${inAll.length === 1 ? '' : 's'}`, 'in')}${mvLedger(inG, inAll, 'in', inc, k, incCmp)}</section>
          <section class="mv-led" aria-label="Spending">${mvLedgerHead('Spending', `${outAll.length} ${one(spendNoun, outAll.length)}`, 'out')}${mvLedger(outG, outAll, 'out', out, k, outCmp)}</section>
      </div>`;
  }

  /* The Overview's first lines say what the page is and what is next, for a resident who landed on it from a search
     and does not know this site covers more than one government (reader review 2026-12-06).
     - overviewIntroHTML: one line above the heading, from government.yaml `text.overview_intro`; `{others}` becomes links to
       the site's other governments, each under its `overview_name`.
     - fundNoteHTML: under the fund's name, on the primary fund only, ties its spending to the all-funds total (the same
       figure the All funds view shows, linked and labelled calculated), from kinds/<kind>.yaml `text.primary_fund_note`.
     - overviewNextHTML: the soonest dated step of the budget calendar (calNextIndex, the reader's own clock) with its
       source, linking to the calendar page; nothing when the calendar has no later dated step. */
  function overviewIntroHTML() {
    const t = SENT('overview_intro');
    if (!t) return '';
    const others = govIds().filter((id) => id !== ENT && GOV(id)).map((id) => `<a href="${esc(ehFor(id))}">${GOV(id).text?.overview_name || esc(GOV(id).short)}</a>`);
    const html = others.length ? t.replace('{others}', () => andList(others)) : t.replace(/(^|[.!?]\s+)[^.!?]*\{others\}[^.!?]*[.!?]?/, '$1').trim();
    return html ? `<p class="mv-intro">${html}</p>` : '';
  }
  function fundNoteHTML(k, out, notes) {
    const t = SENT('primary_fund_note');
    if (!t || !DEFAULT_FUND || S.f !== DEFAULT_FUND) return '';
    const all = totalOf(rows(k).filter((r) => ofKind(r, 'expense', true)), k);
    if (!all.v || Math.round(all.v) === Math.round(out.v)) return ''; // one fund holds all of it: there is nothing to tie
    return `<p class="mv-fundnote">${t.replace('{fund}', () => esc(fn(S.f))).replace('{possessive}', () => esc(CFG.possessive))
      .replace('{total}', () => fig(all, { notes, what: `${CFG.short} spending, all funds` }))}</p>`;
  }
  function overviewNextHTML() {
    const B = calB();
    if (!B || !has('budget_calendar')) return '';
    // The calendar's next step is the newest budget's: on an earlier year's view it read as that year's next step.
    if (S.y !== D.newest_year) return '';
    const at = calNextIndex();
    if (at < 0) return '';
    const s = calSteps()[at], ds = s.date_source;
    const source = ds ? `<a class="src cite" href="${esc(ds.url)}" target="_blank" rel="noopener" aria-label="${esc(s.title)}: open ${esc(ds.label)}">${esc(ds.label)}</a>` : s.cite ? cite(s.cite.section) : '';
    const part = B.take_part ? ` <a class="mv-next-more" href="${esc(eh(`budget-calendar?s=${B.take_part.section}`))}">${esc(B.take_part.label)}</a>` : '';
    // The id is the calendar page's own marker for this step (`cal-next`), so a shared `/…/?s=cal-next` opens here on the
    // Overview, where the date and the link to the step are, just as it does on the calendar page.
    return `<p class="mv-next" id="cal-next" tabindex="-1"><span class="mv-next-k">Next:</span> <a href="${esc(eh('budget-calendar?s=cal-next'))}">${esc(s.title)}</a>, ${esc(s.when.replace(/^By /, 'by '))}${source ? ` <span class="cites">(${source})</span>` : ''}.${part}</p>`;
  }

  function mergedHeaderHTML(k, out, outCmp, inc, incCmp, scope) {
    const fundName = S.f ? fn(S.f) : 'All funds'; // the old header says the city's name for All funds; this one names the fund
    const notes = new Map();
    const dOut = outCmp ? out.v - outCmp.v : null, pOut = outCmp && outCmp.v ? pctOf(dOut, outCmp.v) : null;
    const dIn = incCmp ? inc.v - incCmp.v : null, pIn = incCmp && incCmp.v ? pctOf(dIn, incCmp.v) : null;
    const cmpLbl = S.c ? esc(seriesLabel(S.c)) : '';
    const gap = out.v - inc.v;
    const delta = (d, p2) => (d == null || Math.round(d) === 0 || !cmpLbl ? '' : `<span class="mv-delta"><i class="mv-arrow" aria-hidden="true">${d > 0 ? '▲' : '▼'}</i> ${d > 0 ? 'up' : 'down'} ${mny(Math.abs(d))} on ${cmpLbl}${p2 == null ? '' : ` (${fmtPct(Math.abs(p2))})`}<span class="sr-only"> ${d > 0 ? 'higher' : 'lower'}</span></span>`);
    // The verdict is the sentence the What changed block opens with, moved up: what the year does to the fund,
    // what it costs a resident, and what pays for it. headlineSentence() writes it once, so the block below no
    // longer prints it (body.mv-home hides .wc-lede-sm). A government with no changes.json keeps the plain
    // identity, so nothing here assumes one.
    const cChg = changeCmp();
    const scChg = cChg ? cChg.scopes[scopeName()] : null;
    // changes.json may hold only the newest comparison (a two-year form government); a sentence about that pair must not
    // sit under another year's totals, so the deck says what that pair says only when the pair is the one in view.
    const chgInView = !!(cChg && parseKey(cChg.to).y === S.y && parseKey(cChg.to).m === S.m && scChg);
    const thinYear = !!(D.granularity && D.granularity[k] === 'department');
    const dSp = outCmp ? out.v - outCmp.v : null, pSp = outCmp && outCmp.v ? pctOf(dSp, outCmp.v) : null;
    // The same sentence the book years open with (headlineSentence), for a report that prints totals only: what the
    // year spends, against the comparison, then what pays for the gap. No line moves exist to name here.
    const thinDeck = (() => {
      if (!thinYear || !outCmp || Math.round(dSp) === 0) return '';
      const g = countyGapParts(k), pk = parseKey(k), prior = yl(parseKey(S.c).y);
      const figure = pk.m === 'budget' ? 'budget' : `${LABEL[pk.m] || ''} budget`;
      let s = `The ${yl(pk.y)} ${figure} spends ${mny(out.v)}${S.f ? ` from the ${esc(fn(S.f))}` : ''}, `
        + `${mny(Math.abs(dSp))}${pSp == null ? '' : ` (${fmtPct(Math.abs(pSp))})`} ${dSp > 0 ? 'more' : 'less'} than ${esc(V('self_reference'))} expects to spend in ${prior}.`;
      if (g) s += ` It spends ${mny(g.gap)} more than it takes in, and draws that from the ${esc(pfName())}'s balance.${countyGapLink(k)}`;
      return s;
    })();
    const deck = (thinYear ? thinDeck : (chgInView ? headlineSentence(cChg, scChg) : ''))
      || (financingSentence(k) || '').trim()
      || `Income minus spending: ${gap < 0 ? '+' : '\u2212'}${money(Math.abs(gap))}. ${gap > 0 ? 'It spends more than it takes in.' : 'It takes in more than it spends.'}`;
    document.title = pageTitle(`${fundName}: ${seriesLabel(k)}`);
    // The heading is the fund itself: the page shows both sides, so "money in and out" was the page
    // describing its own layout. The year and the comparison sit under it, the stamp beside.
    return `<header class="page-head mv-head"><h1 id="page-h">${esc(fundName)}</h1>${fundNoteHTML(k, out, notes)}
      <p class="mv-status">${statusHTML()}</p>
      <div class="mv-spread">
        <div class="mv-side"><span class="mv-lbl">Income</span><b class="mv-fig">${fig(inc, { notes, what: `${scope} income` })}</b>${delta(dIn, pIn)}</div>
        <div class="mv-axis" aria-hidden="true"></div>
        <div class="mv-side mv-right"><span class="mv-lbl">Spending</span><b class="mv-fig mv-out">${fig(out, { notes, what: `${scope} spending` })}</b>${delta(dOut, pOut)}</div>
      </div>
      ${overviewNextHTML()}
      <p class="mv-deck">${deck}</p>
      ${gapNotes(notes)}</header>`;
  }

  /* What it costs a resident, as a ruled row under the controls: every tax tile the site has for this figure,
   * not just the property tax. The property rate holds while the earned income rate rises, which is a line on
   * a resident's bill whether or not it is a line in the budget's story. */
  function mergedCostsHTML(k) {
    const taxes = taxTiles(k);
    if (!taxes.length) return '';
    // The tile's figure is markup (an arrow span, a percent span); inline it as plain text so the line
    // cannot break between the number and its full stop.
    const plain = (s) => String(s).replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
    // "2027 Revised <a>1.30%</a>" must not break between the year and the rate: bind the space before the link.
    // "… 2027 Revised 1.30%" must not break between the year and the rate: bind the space before the
    // rate's own link, wherever it sits in the sentence.
    const bindRate = (s) => s.replace(/(\S+)\s+(<a\b[^>]*>\s*[\d.]+\s*%\s*<\/a>)/, '$1&nbsp;$2');
    // One unit per fact: "+0.20 pts (+18.2%)" said the same change twice. The points carry the change; the
    // rate step in the note carries the size.
    const oneUnit = (s) => String(s).replace(/<span class="pct">[^<]*<\/span>/g, '');
    // A percentage rate is already dollars per $1,000: one point is $10. Say the rise that way, so the block
    // answers "what does this cost me" instead of handing the reader a unit to convert. A millage rate is
    // dollars per $1,000 by definition, so it is left in mills.
    const figure = (big, meta) => {
      if (!meta) return plain(oneUnit(big));
      const d = +(meta.to - meta.from).toFixed(2);
      // A percentage rate is dollars per $1,000 of income, ten to the point; a millage is dollars per $1,000 of
      // assessed value as it stands. Both rows answer the same question in the same unit.
      if (meta.unit === '%') return `${d > 0 ? '+' : MINUS}$${Math.abs(d * 10).toFixed(2)} more per $1,000 of earned income`;
      if (meta.unit === 'mills') return `${d > 0 ? '+' : MINUS}$${Math.abs(d).toFixed(2)} more per $1,000 of assessed value`;
      return plain(oneUnit(big));
    };
    const rows = taxes.map(([label, big, sub, meta]) => `<div><dt>${label}</dt><dd><b>${figure(big, meta)}.</b> <span class="mv-why">${bindRate(sub)
      .replace(/<a [^>]*>\s*Estimate what you would pay[^<]*<\/a>/i, '')
      .replace(/^Rate unchanged from \d{4}\.\s*/, '')}</span></dd></div>`).join('');
    // A rate that is not a reassessed one says so here: the School's 2026–27 millage is levied on the 2026 assessment, so
    // its rise is a rate change, and a reader must not take it for the 2027 reassessment's rate. The year in view's own
    // rate row decides it and names the year (yl(): "2025–26", en dash). Only for a government whose reassessment-year
    // rate is itself still on the old roll (the School): the City's and the County's earlier rates need no such note.
    const R = BASE.site.tax_estimate?.reassessment_year, yv = parseKey(k).y, rv = taxRow(CFG.route, 'real_estate', yv);
    const rR = R ? taxRow(CFG.route, 'real_estate', R) : null;
    const onCurrentRoll = R && rv && rR && rR.assessed_year < R && rv.assessed_year < R
      ? `<p class="panel-note">The ${esc(govShort(CFG.route))}'s ${esc(yl(yv))} rate is levied on the ${rv.assessed_year} assessment, so this is a rate change and not a reassessed millage.</p>` : '';
    return `<section class="panel mv-panel" id="sec-costs" tabindex="-1" aria-labelledby="costs-t">
      <h2 class="panel-title" id="costs-t">What it costs you</h2>
      <dl class="mv-taxes">${rows}</dl>
      ${onCurrentRoll}
      ${/class="reassess-note"/.test(rows) ? '' : `<a class="mv-go" href="${eh('tax')}">Estimate what you would pay →</a>`}</section>`;
  }


  /* Hover and click on the money bars: one tooltip per flow block, drawn in the page's own ink, and a
     click that goes where the segment points — a department page, that source's history in Income
     Sources, or the "Other n" disclosure. Runs after the page is drawn (the toggles must exist first). */
  /* Write the segment names on a bar, left to right, until one no longer fits: a name fits when it wraps to at most
     two lines inside the segment's content box, whole words; the share is added when name + share still fit. Done after
     the browser has laid the bar out, so the words are measured, not guessed, and again on resize. */
  function fitBarLabels() {
    document.querySelectorAll('.mv-flow .mv-bar').forEach((bar) => {
      bar.querySelectorAll('.mv-lbin').forEach((n) => n.remove());
      const segs = [...bar.querySelectorAll('.mv-seg[data-mvname]')];
      if (segs.length < 2) return;   // one segment is the whole bar (a department's own page): the title says it
      // Measure with the label's own font (a probe span styled as .mv-lbin: 11.5px wide, 10.5px on a phone), on a canvas: a
      // word that cannot sit on a line stops the fill (whole words only), and a name may take at most two lines.
      const probe = document.createElement('span'); probe.className = 'mv-lbin'; segs[0].appendChild(probe);
      const ls = getComputedStyle(probe), lbFont = `${ls.fontWeight} ${parseFloat(ls.fontSize) || 11.5}px ${ls.fontFamily}`;
      // The segment carries no padding now; the label does. Read it off the probe while it is still in the page.
      const pad = (parseFloat(ls.paddingLeft) || 0) + (parseFloat(ls.paddingRight) || 0);
      probe.remove();
      const ctx = document.createElement('canvas').getContext('2d');
      ctx.font = lbFont;
      const fitsText = (text, box) => {
        if (box <= 24) return false;
        let lines = 1, line = '';
        for (const w of text.split(/\s+/)) {
          const ww = ctx.measureText(w).width;
          if (ww > box) return false;
          const t = line ? `${line} ${w}` : w;
          if (ctx.measureText(t).width <= box) line = t;
          else { lines += 1; line = w; if (lines > 2) return false; }
        }
        return true;
      };
      for (const seg of segs) {
        const box = seg.clientWidth - pad - 2;         // the label's padding, less a pixel of slack
        const name = seg.dataset.mvname, pct = seg.dataset.mvpct;
        if (!fitsText(name, box)) break;               // segments shrink left to right: nothing later fits either
        const withPct = fitsText(`${name} ${pct}`, box);
        seg.insertAdjacentHTML('afterbegin', `<span class="mv-lbin">${esc(name)}${withPct ? `<i>${esc(pct)}</i>` : ''}</span>`);
      }
    });
  }
  let barLabelTimer = null;
  const queueBarLabels = () => { clearTimeout(barLabelTimer); barLabelTimer = setTimeout(fitBarLabels, 120); };
  window.addEventListener('resize', queueBarLabels);

  function mountMergedFlow() {
    fitBarLabels();
    const flow = document.querySelector('.mv-flow');
    if (!flow) return;
    const bars = flow.querySelector('.mv-bars');
    if (!bars || !flow.querySelector('.mv-seg')) return;
    const tip = document.createElement('div');
    tip.className = 'mv-tip';
    tip.hidden = true;
    bars.appendChild(tip);
    // Sits under the pointer rather than over the row being read: a chip above an Out segment would cover
    // the In bar, which is the comparison the reader is looking at.
    const coarse = window.matchMedia('(hover: none), (pointer: coarse)');
    const show = (seg, ev) => {
      const r = seg.getBoundingClientRect(), host = bars.getBoundingClientRect();
      tip.textContent = coarse.matches ? `${seg.dataset.tip} · tap again to open` : seg.dataset.tip;
      tip.hidden = false;
      const w = tip.offsetWidth, h = tip.offsetHeight;
      const px = ev && ev.clientX ? ev.clientX : r.left + r.width / 2;
      const py = ev && ev.clientY ? ev.clientY : r.bottom;
      tip.style.left = `${Math.max(2, Math.min(host.width - w - 2, px - host.left + 12))}px`;
      tip.style.top = `${Math.max(2, Math.min(host.height - h - 2, py - host.top + 14))}px`;
    };
    const hide = () => { tip.hidden = true; };
    flow.addEventListener('pointerover', (e) => { const s = e.target.closest('.mv-seg'); if (s) show(s, e); });
    flow.addEventListener('pointerout', (e) => { const s = e.target.closest('.mv-seg'); if (s && !s.contains(e.relatedTarget)) hide(); });
    // On a coarse pointer the first tap reads a segment out and a second tap on the same one opens it:
    // a 9px sliver cannot be hit reliably, so nothing navigates by accident. The ledger rows below are the
    // equivalent full-size control, which is the exception WCAG 2.2 2.5.8 allows for.
    let armed = null, armTimer = null;
    const disarm = () => { if (armed) { armed.classList.remove('on'); armed = null; } clearTimeout(armTimer); };
    // Sort a ledger without re-rendering it: the rows carry their figures, the swatches carry the bar's
    // order, so a re-sorted list still maps onto the bar by colour.
    flow.querySelectorAll('.mv-sortb').forEach((b) => b.addEventListener('click', () => {
      const ul = b.closest('.mv-led').querySelector('.mv-ledger');
      const more = ul.querySelector('.mv-more');
      [...ul.querySelectorAll('.mv-lrow:not(.mv-sub)')].filter((r) => r.dataset.v != null)
        .sort((x, y) => (+y.dataset[b.dataset.sort]) - (+x.dataset[b.dataset.sort]))
        .forEach((li) => ul.insertBefore(li, more || null));
      b.parentElement.querySelectorAll('.mv-sortb').forEach((o) => o.setAttribute('aria-pressed', String(o === b)));
    }));
    flow.addEventListener('click', (e) => {
      const s = e.target.closest('.mv-seg');
      if (!s) return;
      if (coarse.matches && s !== armed) {
        e.preventDefault();
        disarm();
        armed = s; s.classList.add('on');
        show(s, e);
        armTimer = setTimeout(disarm, 4000);
        return;
      }
      disarm();
      if (s.dataset.mvhref) { navigate(s.dataset.mvhref); return; }
      if (s.dataset.mvmore) {
        const d = flow.querySelector('.mv-more details');
        if (d) { d.open = true; d.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth', block: 'center' }); }
        return;
      }
      if (s.dataset.mvsrc) navigate(eh(`income-sources?${query()}`)); // an income segment opens the page its row's name opens
    });
  }

  let homePies = []; // [canvas id, items] for the side pies homeView laid out; drawn after render
  let yendPts = null; // the dates, balances and debt the Overview's Fund Balance and Debt chart draws
  /* The Fund Balance and what the government owes at each 30 June, for the Overview: the printed balance and the printed
     total indebtedness, each from the newest form that prints the date, drawn as two lines on one dollar scale, with a
     link to the page that shows the forms. */
  function yearEndHTML() {
    if (!D.reserve || !D.debt || !(D.debt.rows || []).length) return '';
    const bal = new Map(); // date -> the balance one of the forms prints at it (an ending beats a beginning)
    for (const e of (resSorted() || [])) for (const l of e.lines || []) {
      if (!l.as_of || (l.t !== 'beginning' && l.t !== 'ending')) continue;
      const prev = bal.get(l.as_of);
      // The newest form wins; within one form, the closing balance beats the opening one for the same date.
      if (!prev || e.doc > prev.doc || (e.doc === prev.doc && l.t === 'ending' && prev.t === 'beginning')) {
        bal.set(l.as_of, { v: l.v, doc: e.doc, p: l.p, y: e.year, m: e.measure, t: l.t });
      }
    }
    const debtRows = D.debt.rows;
    const dates = [...new Set([...bal.keys(), ...debtRows.map((r) => r.as_of)])].sort();
    const debtAt = (d) => debtRows.filter((r) => r.as_of === d && r.kind === 'total_indebtedness').sort((a, b) => b.doc - a.doc)[0] || null;
    const pts = dates.map((d) => ({ d, b: bal.get(d) || null, a: auditedAt(d), w: debtAt(d) }));
    const aud = pts.filter((q) => q.a), lastAud = aud[aud.length - 1];
    yendPts = pts;
    const rows = pts.map(({ d, b, a, w }) => {
      const bc = b ? src(money(b.v), key(b.y, b.m), b.doc, b.p) + (b.t === 'beginning' ? ' <span class="ctx-from">start of the year</span>' : '') : '—';
      const wc = w ? src(money(w.v), key(D.newest_year, 'budget'), w.doc, w.p) : '—';
      return `<tr><th scope="row">${esc(longDate(d))}</th><td class="num">${bc}</td>${lastAud ? `<td class="num">${a ? balAmt(a.v, a.doc, a.p) : '—'}</td>` : ''}<td class="num">${wc}</td></tr>`;
    }).join('');
    // Where two forms give a balance for one date (each form estimates the date it opens with as well as the one it
    // closes), one line names the dates; the page itself prints both figures side by side.
    const dupes = dates.filter((d) => {
      const vs = new Set();
      for (const e of (resSorted() || [])) for (const l of e.lines || []) {
        if (l.as_of === d && (l.t === 'beginning' || l.t === 'ending')) vs.add(l.v);
      }
      return vs.size > 1;
    });
    const notes = !dupes.length ? '' : dupes.length === 1
      ? (() => {
        const seen = new Map();
        for (const e of (resSorted() || [])) for (const l of e.lines || []) {
          if (l.as_of === dupes[0] && (l.t === 'beginning' || l.t === 'ending') && !seen.has(l.v)) seen.set(l.v, { v: l.v, doc: e.doc, y: e.year });
        }
        const all = [...seen.values()].sort((x, z) => x.doc - z.doc);
        return `<p class="draw-note">Two estimates for ${esc(longDate(dupes[0]))}: the ${esc(yl(all[0].y))} form puts the balance at ${money(all[0].v)}; the ${esc(yl(all[1].y))} form at ${money(all[1].v)}. The line shows the newer one.</p>`;
      })()
      : `<p class="draw-note">${dupes.length} dates have two estimates: ${andList(dupes.map((d) => longDate(d)))}. That is because each form estimates the date it opens with as well as the one it closes. The line shows the newer, and the <a href="${esc(eh('fund-balance'))}">Fund balance page</a> names both.</p>`;
    // The debt line's step between an audited 30 June and the next: the same computation and the same condition as
    // the Fund Balance page's debt section (debtCatchUps), so the two notes cannot disagree. None when the data no
    // longer holds such a step.
    const catchUp = debtCatchUps()[0] || null;
    // What the panel's charts announce: each line, date by date, since the lines themselves are painted on a canvas.
    return `<section class="panel" id="sec-yearend" tabindex="-1" aria-labelledby="yend-t">
      <div class="panel-head">
      <h2 class="panel-title" id="yend-t">Fund Balance and Debt by Year</h2>
      <a class="panel-more" href="${esc(eh('fund-balance'))}">Fund balance and debt in detail →</a>
      </div>
      <div class="ye-charts">
        <figure><figcaption>Fund balance at 30 June</figcaption>
          ${lastAud ? '<ul class="trend-legend" aria-hidden="true"><li><i class="sw"></i>Budget form\'s estimate</li><li><i class="sw" style="background:var(--cmp)"></i>Audited</li></ul>' : ''}
          <div class="chart-box short"><canvas id="yend-bal" role="img" aria-label="${esc(`Fund balance at each 30 June, ${longDate(pts[0].d)} to ${longDate(pts[pts.length - 1].d)}. ${pts.map((p) => `${longDate(p.d)}: ${p.b ? money(p.b.v) : 'no figure'}${p.a ? `, audited ${money(p.a.v)}` : ''}`).join('; ')}. The values are in the table below.`)}"></canvas></div>
          <p class="trend-axis" id="yend-bal-axis"></p></figure>
        <figure><figcaption>Total indebtedness at 30 June</figcaption>
          <div class="chart-box short"><canvas id="yend-debt" role="img" aria-label="${esc(`Total indebtedness at each 30 June, ${longDate(pts[0].d)} to ${longDate(pts[pts.length - 1].d)}. ${pts.map((p) => `${longDate(p.d)}: ${p.w ? money(p.w.v) : 'no figure'}`).join('; ')}. The values are in the table below.`)}"></canvas></div>
          <p class="trend-axis" id="yend-debt-axis"></p></figure>
      </div>
      ${catchUp ? `<p class="panel-note after">The ${money(catchUp.step)} step in the debt schedule between ${esc(longDate(catchUp.asOf))} and ${esc(longDate(catchUp.laterDate))} is the newest form's earlier estimate catching up with debt the audit already reports. It is not ${money(catchUp.step)} borrowed in the year between.</p>` : ''}
      <p class="panel-note after">At each 30 June, the first chart shows the Fund Balance the budget form estimates${lastAud ? ', and the audited balance where there is one' : ''}. The second shows the total debt on the form's Schedule of Indebtedness: bonds, leases and other long-term obligations, plus short-term payables. Where two forms print the same date, the newer figure is shown.</p>
      ${lastAud ? `<p class="panel-note"><strong>The audited balance is different.</strong> At ${esc(longDate(lastAud.d))} the audit found ${balAmt(lastAud.a.v, lastAud.a.doc, lastAud.a.p)}${lastAud.b ? `. The form estimated ${balAmt(lastAud.b.v, lastAud.b.doc, lastAud.b.p)}` : ''}. Later dates have no audit yet.</p>` : ''}
      <p class="panel-note">Each line has its own scale, because the balance is much smaller than the debt. This lets both shapes be read against the years. The amounts are in the table below.</p>
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table tight" aria-label="Fund balance and total indebtedness at each 30 June"><thead><tr><th scope="col">30 June</th><th scope="col" class="num">Fund balance${lastAud ? ' (estimate)' : ''}</th>${lastAud ? '<th scope="col" class="num">Fund balance (audited)</th>' : ''}<th scope="col" class="num">Total indebtedness</th></tr></thead><tbody>${rows}</tbody></table></div></details>${notes}</section>`;
  }
  /* The Fund Balance and Debt charts: one line each over the same 30 June dates, each on its own dollar scale. The
     balance is much smaller than the debt, so a shared axis flattens it to a ribbon — the two shapes are read side by
     side instead. Each axis says where it starts, and the zero line stays in ink because the balance can cross it. */
  function drawYearEnd() {
    if (!window.Chart || !yendPts || !yendPts.length) return;
    const th = chartTheme();
    const draw = (id, axisId, label, field, color, width, radius, extra = []) => {
      const cv = $(id);
      if (!cv) return;
      let tickFmt = null, tickSource = null;
      const tickText = (n, ticks) => { if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); } return tickFmt(n); };
      const ch = new Chart(cv, { type: 'line',
        data: { labels: yendPts.map((p) => p.d.slice(0, 4)),
          datasets: [{ label, data: yendPts.map((p) => (p[field] ? p[field].v : null)), borderColor: color, backgroundColor: color,
            borderWidth: width, tension: 0, spanGaps: true, pointRadius: radius, pointHoverRadius: radius + 2, pointHitRadius: 8 }, ...extra] },
        options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
          plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: {
            title: (c) => longDate(yendPts[c[0].dataIndex].d),
            label: (c) => `${c.dataset.label}: ${money(c.raw)}`,
          } } },
          scales: { x: { offset: true, ticks: { color: INK }, grid: { color: th.grid } },
            y: { ticks: { color: th.tick, callback: (n, i, ticks) => tickText(n, ticks) }, grid: { color: (c) => (c.tick && c.tick.value === 0 ? INK : th.grid) } } } } });
      charts.push(ch);
      // A line shows movement, not size, so each axis says where it starts — above or below zero.
      const axisEl = $(axisId), min = ch.scales.y.min;
      if (axisEl) axisEl.textContent = min ? `The vertical axis starts at ${short(min)}, not zero.` : '';
    };
    const hasAud = yendPts.some((p) => p.a);
    draw('yend-bal', 'yend-bal-axis', hasAud ? 'Estimated fund balance' : 'Fund balance', 'b', SEL, 2, 4, hasAud ? [{ label: 'Audited fund balance',
      data: yendPts.map((p) => (p.a ? p.a.v : null)), borderColor: CMP, backgroundColor: CMP, borderWidth: 2, tension: 0, spanGaps: false, pointRadius: 4, pointHoverRadius: 6, pointHitRadius: 8 }] : []);
    draw('yend-debt', 'yend-debt-axis', 'Total indebtedness', 'w', CMP, 1.5, 3.5);
  }

  /* ---------- What the government owes (budget.json `audited_debt`, mapping/audited_debt.csv) ----------
     The borrowing the audit's note on long-term liabilities prints at each year-end: the lines whose `class` is
     borrowing (bonds, notes, loans), summed per activities group (`fund`), one small line chart per group on its own
     dollar scale (a group of $78M beside one of $311M would flatten to a ribbon on a shared axis), the total in the
     values table and one sentence. Premium and the other liabilities are never added to the borrowing: the newest
     year's other liabilities are one separate sentence (the printed total less borrowing and premium). The panel's
     words come from kinds/<kind>.yaml `text.owes_*` (and the government's `text.owes_rates_note`); a government
     without `owes_title` has no panel (the School District's debt has its own panel and page). Each amount opens
     the page of the audited report that prints its lines. */
  let owesPts = null; // {funds, pts: [{d, per: [{v, doc, p}|null], total}]} the charts draw
  const owesAmount = (x) => (x ? srcDoc(money(x.v), x.doc, x.p) : '—');
  function owesData() {
    const rows = ((D.audited_debt || {}).rows || []).filter((r) => r.column === 'ending');
    if (!rows.length || !SENT('owes_title')) return null;
    const bor = rows.filter((r) => r.class === 'borrowing');
    if (!bor.length) return null;
    const funds = [...new Set(bor.map((r) => r.fund))], dates = [...new Set(bor.map((r) => r.as_of))].sort();
    // A sum has one page to open only where every line it adds sits on that page.
    const place = (list) => (list.length && list.every((r) => r.doc === list[0].doc && r.p === list[0].p) ? { doc: list[0].doc, p: list[0].p } : { doc: null, p: null });
    const sumOf = (list) => (list.length ? { v: sum(list), ...place(list) } : null);
    const pts = dates.map((d) => {
      const at = bor.filter((r) => r.as_of === d);
      return { d, per: funds.map((f) => sumOf(at.filter((r) => r.fund === f))), total: sumOf(at) };
    });
    const last = dates[dates.length - 1], all = rows.filter((r) => r.as_of === last);
    const totals = all.filter((r) => r.kind === 'total'), prem = all.filter((r) => r.class === 'premium');
    const other = totals.length ? { v: sum(totals) - sum(all.filter((r) => r.class === 'borrowing')) - sum(prem), ...place(totals) } : null;
    return { funds, pts, last, other };
  }
  // withDebt: the audit's Long-term liabilities table closes this panel, where the audit panel (auditedHTML) would have printed it.
  function owesHTML(withDebt = false) {
    const O = owesData();
    owesPts = O;
    if (!O) return '';
    const many = O.funds.length > 1, newest = O.pts[O.pts.length - 1];
    const calcHead = (label) => `${esc(label)}<span class="calc-tag calc-head">calculated</span>`;
    const rowsHTML = O.pts.map((p) => `<tr><th scope="row">${esc(longDate(p.d))}</th>${p.per.map((x) => `<td class="num">${owesAmount(x)}</td>`).join('')}${many ? `<td class="num">${owesAmount(p.total)}</td>` : ''}</tr>`).join('');
    const say = (t, vars) => Object.entries(vars).reduce((h, [k, v]) => h.replace(`{${k}}`, () => v), t);
    const charts = O.funds.map((f, i) => `<figure><figcaption>${esc(say(SENT('owes_chart_caption', '{group}'), { group: f }))}</figcaption>
          <div class="chart-box short"><canvas id="owes-c${i}" role="img" aria-label="${esc(`${f}, borrowing at each year-end, ${longDate(O.pts[0].d)} to ${longDate(newest.d)}. ${O.pts.map((p) => `${longDate(p.d)}: ${p.per[i] ? money(p.per[i].v) : 'no figure'}`).join('; ')}. The values are in the table below.`)}"></canvas></div>
          <p class="trend-axis" id="owes-a${i}"></p></figure>`).join('');
    const totalLine = many && SENT('owes_total') ? `<p class="panel-note">${say(SENT('owes_total'), { date: esc(longDate(newest.d)), amount: owesAmount(newest.total) })}</p>` : '';
    const otherLine = O.other && SENT('owes_other') ? `<p class="draw-note">${say(SENT('owes_other'), { date: esc(longDate(O.last)), amount: owesAmount(O.other) })}</p>` : '';
    return `<section class="panel" id="sec-owes" tabindex="-1" aria-labelledby="owes-t">
      <h2 class="panel-title" id="owes-t">${esc(SENT('owes_title'))}</h2>
      <div class="ye-charts">${charts}</div>
      <p class="panel-note after">${SENT('owes_note')}</p>${totalLine}
      ${SENT('owes_rates_note') ? `<p class="panel-note">${SENT('owes_rates_note')}</p>` : ''}${owesPaymentsHTML()}${has('debt_schedule') ? `<div id="owes-sched">${debtScheduleHTML()}</div>` : ''}${projectOwesHTML()}
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table tight" aria-label="${esc(SENT('owes_title'))}"><thead><tr><th scope="col">${esc(SENT('owes_date_head', 'Year-end'))}</th>${O.funds.map((f) => `<th scope="col" class="num">${calcHead(f)}</th>`).join('')}${many ? `<th scope="col" class="num">${calcHead(SENT('owes_total_head', 'Total'))}</th>` : ''}</tr></thead><tbody>${rowsHTML}</tbody></table></div></details>${otherLine}${withDebt && auA() && auSched() ? auditedDebt(null) : ''}</section>`;
  }
  function drawOwes() {
    if (!window.Chart || !owesPts) return;
    const th = chartTheme(), O = owesPts;
    O.funds.forEach((f, i) => {
      const cv = $(`owes-c${i}`);
      if (!cv) return;
      const color = i ? CMP : SEL, width = i ? 1.5 : 2, radius = i ? 3.5 : 4, label = f;
      let tickFmt = null, tickSource = null;
      const tickText = (n, ticks) => { if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); } return tickFmt(n); };
      const ch = new Chart(cv, { type: 'line',
        data: { labels: O.pts.map((p) => p.d.slice(0, 4)),
          datasets: [{ label, data: O.pts.map((p) => (p.per[i] ? p.per[i].v : null)), borderColor: color, backgroundColor: color,
            borderWidth: width, tension: 0, spanGaps: true, pointRadius: radius, pointHoverRadius: radius + 2, pointHitRadius: 8 }] },
        options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
          plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: {
            title: (c) => longDate(O.pts[c[0].dataIndex].d),
            label: (c) => `${label}: ${money(c.raw)}`,
          } } },
          scales: { x: { offset: true, ticks: { color: INK }, grid: { color: th.grid } },
            y: { ticks: { color: th.tick, callback: (n, j, ticks) => tickText(n, ticks) }, grid: { color: (c) => (c.tick && c.tick.value === 0 ? INK : th.grid) } } } } });
      charts.push(ch);
      const axisEl = $(`owes-a${i}`), min = ch.scales.y.min;
      if (axisEl) axisEl.textContent = min ? `The vertical axis starts at ${short(min)}, not zero.` : '';
    });
  }

  /* The newest budget year's debt-payment lines (government.yaml `debt_service`, carried in the manifest by
     scripts/manifest.py): what that budget sets aside for principal and interest on the borrowing above, per fund.
     A code matches a line whose account code equals it or whose object code (the part after the last dash) equals
     it, so an object code picks every fund's line and a full account code picks one. The total and each fund's share
     are this site's sums, labelled calculated; a share whose lines all print on one page opens that page, and a sum
     printed on no single page links to what "calculated" means. Words: kinds/<kind>.yaml `text.owes_payments*`. */
  /* The newest budget year's lines for a list of codes (a government.yaml `debt_service` or `pension_contribution`
     key): the lines, per fund, and the sums with their links. `side` is 'expense', 'revenue' or null for either. */
  function budgetLines(codes, side = null) {
    if (!codes.length) return null;
    const y = D.newest_year, k = key(y, defaultMeasure(y));
    if (!series(k)) return null;
    const hit = rows(k).filter((r) => (side == null || isRevenue(r) === (side === 'revenue')) && (codes.includes(r.code) || codes.includes(r.code.split('-').pop())));
    if (!hit.length) return null;
    const gf = D.funds.indexOf(primFund());
    const parts = [...new Set(hit.map((r) => r.fund))].map((fi) => ({ fi, list: hit.filter((r) => r.fund === fi) }))
      .map((p) => ({ ...p, v: sum(p.list) })).filter((p) => p.v > 0)
      .sort((a, b) => (a.fi === gf ? -1 : b.fi === gf ? 1 : b.v - a.v));
    if (!parts.length) return null;
    const total = parts.reduce((t, p) => t + p.v, 0);
    const amount = (v, list) => {
      const one = list.every((r) => r.d === list[0].d && r.p === list[0].p);
      return one ? srcDoc(money(v), list[0].d, list[0].p) : calcLink(money(v));
    };
    const everyPage = hit.every((r) => r.d === hit[0].d && r.p === hit[0].p);
    const whole = everyPage ? srcDoc(money(total), hit[0].d, hit[0].p) : calcLink(money(total));
    return { y, hit, parts, total, amount, whole };
  }
  function owesPaymentsHTML() {
    const tpl = SENT('owes_payments');
    const L = tpl ? budgetLines((CFG.debt_service || {}).codes || []) : null;
    if (!L) return '';
    const say = (t, vars) => Object.entries(vars).reduce((h, [x, v]) => h.replace(`{${x}}`, () => v), t);
    // The badge follows the sentence, never sits between the figures: inline mid-clause it reads as a broken word.
    const told = (s) => `${s} ${CALC_TAG}`;
    const one = SENT('owes_payments_one_fund');
    if (L.parts.length === 1 && one) {
      return `<p class="panel-note">${told(say(one, { year: esc(yl(L.y)), amount: L.whole,
        fund: esc(fn(D.funds[L.parts[0].fi])) }))}</p>`;
    }
    const split = andList(L.parts.map((p) => `${esc(fn(D.funds[p.fi]))} ${L.amount(p.v, p.list)}`));
    return `<p class="panel-note">${told(say(tpl, { year: esc(yl(L.y)), amount: L.whole, split }))}</p>`;
  }

  /* ---------- The government's own debt schedule (web/debt.json, mapping/debt_schedule.csv) ----------
     Inside the panel above, after the newest budget year's debt-payment sentence: the bond and note schedule the
     government publishes itself, every series with the principal outstanding on its date, the payments the schedule
     lists to its last year, and the schedule's own table of each series by year. Its figures are the schedule's, not
     the audited statements' balances the panel draws above, and it says so: the two are never added. The block is
     fetched only when the government's manifest has the feature (features.debt_schedule), and it draws nothing until
     the file arrives. Words: kinds/<kind>.yaml `text.owes_schedule*`; the schedule's own footnote is a content block
     (`debt_schedule_footnote`); the document's title, address and note come from government.yaml. */
  let DEBT;     // undefined: not fetched; null: none; else debt.json
  let debtLoad; // the one fetch, so a redraw does not ask again
  function debtData() {
    if (!debtLoad) debtLoad = fetch(`${CFG.data_path}debt.json`, { cache: 'no-cache' }).then((x) => (x.ok ? x.json() : null))
      .catch(() => null).then((d) => (DEBT = d));
    return debtLoad;
  }
  async function mountDebtSchedule() {
    if (!has('debt_schedule')) return;
    if (DEBT === undefined) await debtData();
    const el = $('owes-sched');
    if (el && DEBT) el.innerHTML = debtScheduleHTML();
  }
  function debtScheduleHTML() {
    const B = DEBT, tpl = SENT('owes_schedule');
    if (!B || !tpl) return '';
    const say = (t, vars) => Object.entries(vars).reduce((h, [k, v]) => h.replace(`{${k}}`, () => v), t);
    // Every figure opens the schedule's own page (one page, `d` 0).
    const amo = (x) => `<a class="src" href="${CFG.pdf_path}${B.doc.path.split('/').map(encodeURIComponent).join('/')}#page=${x.p}" target="_blank" rel="noopener" title="View in the ${esc(B.doc.title)}" aria-label="${esc(money(x.v))}: open the ${esc(B.doc.title)}, page ${x.p}">${money(x.v)}</a>`;
    const lastYear = B.years.length ? B.years[B.years.length - 1].y : null;
    const series = [...B.series].sort((a, b) => ((b.principal ? b.principal.v : 0) - (a.principal ? a.principal.v : 0)));
    const purpose = (s) => (!s.purpose_code ? '—'
      : !s.new_money_project ? esc(s.purpose_code)
        : esc(say(SENT('owes_schedule_project', '{purpose} · {project}'), { purpose: s.purpose_code, project: s.new_money_project })));
    const bySeries = series.map((s) => `<tr><th scope="row">${esc(s.name)}</th><td>${purpose(s)}</td>
        <td>${s.call_date ? esc(longDate(s.call_date)) : '—'}</td><td class="num">${s.principal ? amo(s.principal) : '—'}</td>
        <td class="num">${s.total ? amo(s.total) : '—'}</td><td class="num">${s.last_year ? yl(s.last_year) : '—'}</td></tr>`).join('');
    const lastAll = Math.max(...series.map((s) => s.last_year || 0));
    const allRow = `<tr class="sched-all"><th scope="row">${esc(SENT('owes_schedule_all', 'All series'))}</th><td></td><td></td>
        <td class="num">${B.principal ? amo(B.principal) : '—'}</td><td class="num">${B.total ? amo(B.total) : '—'}</td>
        <td class="num">${lastAll ? yl(lastAll) : '—'}</td></tr>`;
    // The schedule itself, series by series and year by year, from the same rows: an empty cell is a year the
    // schedule prints no payment for that series.
    const pay = (s, y) => s.payments.find((x) => x.y === y);
    const head = `<tr><th scope="col">${esc(SENT('owes_schedule_year_head', 'Year'))}</th>${series.map((s) => `<th scope="col" class="num">${esc(s.name)}</th>`).join('')}<th scope="col" class="num">${esc(SENT('owes_schedule_total_head', 'Total'))}</th></tr>`;
    const body = B.years.map((y) => `<tr><th scope="row">${yl(y.y)}</th>${series.map((s) => {
      const p = pay(s, y.y);
      return `<td class="num">${p ? amo(p) : '–'}</td>`;
    }).join('')}<td class="num">${amo(y)}</td></tr>`).join('');
    const foot = `<tr><th scope="row">${esc(SENT('owes_schedule_totals', 'TOTALS'))}</th>${series.map((s) => `<td class="num">${s.total ? amo(s.total) : '–'}</td>`).join('')}<td class="num">${B.total ? amo(B.total) : '–'}</td></tr>`;
    const legend = SENT('owes_schedule_legend') ? `<p class="panel-note">${SENT('owes_schedule_legend')}</p>` : '';
    const footnote = SENT('debt_schedule_footnote') ? `<p class="draw-note">${SENT('debt_schedule_footnote')}</p>` : '';
    const basis = SENT('owes_schedule_basis') ? `<p class="panel-note">${SENT('owes_schedule_basis')}</p>` : '';
    const doc = `<p class="draw-note">${esc(B.doc.title)}${B.doc.url ? ` (<a href="${esc(B.doc.url)}" target="_blank" rel="noopener">published here</a>)` : ''}${B.doc.note ? `. ${esc(B.doc.note)}` : ''}</p>`;
    return `<p class="panel-note">${say(tpl, { date: esc(B.principal_as_of ? longDate(B.principal_as_of) : ''), year: lastYear ? yl(lastYear) : '' })}</p>
      <div class="table-scroll"><table class="table tight debt-sched" aria-label="${esc(B.doc.title)}">
        <thead><tr><th scope="col">${esc(SENT('owes_schedule_h_series', 'Series'))}</th><th scope="col">${esc(SENT('owes_schedule_h_purpose', 'Purpose'))}</th>
          <th scope="col">${esc(SENT('owes_schedule_h_call', 'Call date'))}</th><th scope="col" class="num">${esc(SENT('owes_schedule_h_principal', 'Principal outstanding'))}</th>
          <th scope="col" class="num">${esc(say(SENT('owes_schedule_h_payments', 'Payments to {year}'), { year: lastYear ? yl(lastYear) : '' }))}</th>
          <th scope="col" class="num">${esc(SENT('owes_schedule_h_last', 'Last payment'))}</th></tr></thead>
        <tbody>${bySeries}${allRow}</tbody></table></div>${legend}${basis}
      <details class="values"><summary>${esc(SENT('owes_schedule_fold', 'Show each series by year'))}</summary>
        <div class="table-scroll"><table class="table tight debt-sched-years" aria-label="${esc(`${B.doc.title}: each series by year`)}">
          <thead>${head}</thead><tbody>${body}</tbody><tfoot>${foot}</tfoot></table></div></details>
      ${footnote}${doc}`;
  }

  /* ---------- Pensions (budget.json `pensions`, mapping/pensions.csv) ----------
     The Overview's panel on the government's pension plans, from the audited report: a plan's funded percentage over the
     years the report prints (a line chart with a 100% reference line), a table of each plan's total liability, assets,
     net liability and funded percentage, and a sentence per plan for the newest year. A figure from the notes to the
     audited statements wins over the same figure from the supplementary schedule (the schedule is not audited); each
     row says which it is. A government whose rows carry a proportionate share (a school district in a statewide plan)
     gets the District's share of the plan's net liability over the years instead. Under it, the newest budget year's
     pension-contribution lines (government.yaml `pension_contribution`: codes, and aid_codes for the state's aid). Words:
     kinds/<kind>.yaml `text.pension_*`; a kind without `pension_title`, or a government with no pensions.csv, has no panel. */
  let penPts = null; // {labels, sets: [{label, color, data}], kind: 'pct'|'money'} the chart draws
  const penRows = () => (D.pensions || {}).rows || [];
  function penSeries() {
    const out = new Map();
    for (const r of penRows()) {
      if (!out.has(r.plan)) out.set(r.plan, new Map());
      const byDate = out.get(r.plan);
      if (!byDate.has(r.as_of)) byDate.set(r.as_of, {});
      const f = byDate.get(r.as_of), cur = f[r.measure];
      if (!cur || (r.basis === 'note' && cur.basis !== 'note')) f[r.measure] = r;
    }
    return [...out].map(([plan, m]) => ({ plan, pts: [...m].sort((a, b) => (a[0] < b[0] ? -1 : 1)).map(([d, f]) => ({ d, f })) }));
  }
  const penSay = (t, vars) => Object.entries(vars).reduce((h, [x, v]) => h.replace(`{${x}}`, () => v), t);
  const penBasis = (r) => (r ? SENT(r.basis === 'note' ? 'pension_basis_note' : 'pension_basis_rsi') : '');
  // A printed percentage is shown with the digits the report prints (the row's `txt`), never rounded to one decimal.
  const penPct = (r) => (r ? `${r.txt != null ? r.txt : r.v}%` : '');
  const penCell = (r, text) => (r ? srcDoc(text == null ? money(r.v) : text, r.doc, r.p) : '—');
  function pensionCostHTML() {
    const cfg = CFG.pension_contribution || {}, tpl = SENT('pension_cost');
    const L = tpl ? budgetLines(cfg.codes || [], 'expense') : null;
    if (!L) return '';
    const one = SENT('pension_cost_one_fund');
    let h = L.parts.length === 1 && one ? penSay(one, { year: esc(yl(L.y)), amount: L.whole, fund: esc(fn(D.funds[L.parts[0].fi])) })
      : penSay(tpl, { year: esc(yl(L.y)), amount: L.whole, split: andList(L.parts.map((p) => `${esc(fn(D.funds[p.fi]))} ${L.amount(p.v, p.list)}`)) });
    const aid = SENT('pension_cost_aid') ? budgetLines(cfg.aid_codes || [], 'revenue') : null;
    if (aid) h += ` ${penSay(SENT('pension_cost_aid'), { amount: aid.whole })}`;
    return `<p class="panel-note">${h} ${CALC_TAG}</p>`;
  }
  function pensionsHTML() {
    penPts = null;
    const title = SENT('pension_title');
    if (!title || !penRows().length) return '';
    return penRows().some((r) => r.measure === 'proportionate_share_npl') ? pensionShareHTML(title) : pensionPlansHTML(title);
  }
  const penLegend = (items) => `<ul class="trend-legend" aria-hidden="true">${items.join('')}</ul>`;
  function pensionPlansHTML(title) {
    const plans = penSeries().map((s) => ({ ...s, pts: s.pts.filter((q) => q.f.net_pension_liability || q.f.total_pension_liability) }))
      .filter((s) => s.pts.length);
    if (!plans.length) return '';
    const labels = [...new Set(plans.flatMap((s) => s.pts.filter((q) => q.f.funded_pct).map((q) => q.d.slice(0, 4))))].sort();
    penPts = { kind: 'pct', labels, sets: plans.map((s, i) => ({ label: s.plan, color: PALETTE[i % PALETTE.length],
      data: labels.map((y) => { const q = s.pts.find((x) => x.d.slice(0, 4) === y); return q && q.f.funded_pct ? q.f.funded_pct.v : null; }),
      txt: labels.map((y) => { const q = s.pts.find((x) => x.d.slice(0, 4) === y); return q && q.f.funded_pct ? penPct(q.f.funded_pct) : null; }) })) };
    const surplus = SENT('pension_surplus', 'surplus');
    const netCell = (r) => (r && r.v < 0 ? `${penCell(r)} <span class="nb">(${esc(surplus)})</span>` : penCell(r));
    const tables = plans.map((s) => {
      // Where every year of a plan comes from the same place, the table says so once; otherwise each row does.
      const basisOf = (q) => penBasis(q.f.net_pension_liability || q.f.total_pension_liability);
      const sameBasis = new Set(s.pts.map(basisOf)).size === 1;
      const body = s.pts.slice().reverse().map((q) => {
        const f = q.f, basis = sameBasis ? '' : basisOf(q);
        return `<tr><th scope="row">${esc(longDate(q.d))}${basis ? `<span class="tx-sub">${esc(basis)}</span>` : ''}</th>
          <td class="num">${penCell(f.total_pension_liability)}</td><td class="num">${penCell(f.fiduciary_net_position)}</td>
          <td class="num">${netCell(f.net_pension_liability)}</td><td class="num">${penCell(f.funded_pct, penPct(f.funded_pct))}</td></tr>`;
      }).join('');
      return `<details class="values"><summary>${esc(penSay(SENT('pension_values', 'Show values: {plan}'), { plan: s.plan }))}</summary>${sameBasis && basisOf(s.pts[0]) ? `<p class="panel-note">${esc(basisOf(s.pts[0]))}.</p>` : ''}<div class="table-scroll"><table class="table tight" aria-label="${esc(s.plan)}"><thead><tr>
        <th scope="col">${esc(SENT('pension_head_date', 'Measured at'))}</th><th scope="col" class="num">${esc(SENT('pension_head_total', 'Total liability'))}</th>
        <th scope="col" class="num">${esc(SENT('pension_head_assets', 'Plan assets'))}</th><th scope="col" class="num">${esc(SENT('pension_head_net', 'Net liability'))}</th>
        <th scope="col" class="num">${esc(SENT('pension_head_funded', 'Funded'))}</th></tr></thead><tbody>${body}</tbody></table></div></details>`;
    }).join('');
    const newest = plans.map((s) => {
      const q = s.pts[s.pts.length - 1], f = q.f, net = f.net_pension_liability;
      if (!net) return '';
      const tpl = SENT(net.v < 0 ? 'pension_newest_surplus' : 'pension_newest');
      const basis = penBasis(net);
      return `<p class="panel-note">${penSay(tpl, { plan: esc(s.plan), date: esc(longDate(q.d)), net: penCell(net, money(Math.abs(net.v))),
        funded: f.funded_pct ? penCell(f.funded_pct, penPct(f.funded_pct)) : '—' })}${basis ? ` ${esc(basis)}.` : ''}</p>`;
    }).join('');
    const first = labels[0], last = labels[labels.length - 1];
    const alt = `${title}: funded percentage of ${plans.map((s) => s.plan).join(', ')}, ${first} to ${last}. ${plans.map((s, i) => `${s.plan}: ${labels.map((y, j) => (penPts.sets[i].data[j] == null ? null : `${y} ${penPts.sets[i].txt[j]}`)).filter(Boolean).join(', ')}`).join('. ')}. The values are in the tables below.`;
    return `<section class="panel" id="sec-pensions" aria-labelledby="pension-t">
      <h2 class="panel-title" id="pension-t">${esc(title)}</h2>
      <div class="ye-charts"><figure><figcaption>${esc(SENT('pension_chart_caption'))}</figcaption>
        ${penLegend([...plans.map((s, i) => `<li><i class="dot" style="background:${PALETTE[i % PALETTE.length]}"></i>${esc(s.plan)}</li>`),
          `<li><i class="ln dashed" style="border-top-color:${MUTED}"></i>${esc(SENT('pension_reference', '100% funded'))}</li>`])}
        <div class="chart-box short"><canvas id="pen-c" role="img" aria-label="${esc(alt)}"></canvas></div>
        <p class="trend-axis" id="pen-a"></p></figure></div>
      <p class="panel-note after">${SENT('pension_note')}</p>
      ${newest}${pensionCostHTML()}${tables}</section>`;
  }
  function pensionShareHTML(title) {
    const by = new Map();
    for (const r of penRows()) { if (!by.has(r.as_of)) by.set(r.as_of, {}); by.get(r.as_of)[r.measure] = r; }
    const dates = [...by.keys()].sort(), shared = dates.filter((d) => by.get(d).proportionate_share_npl);
    if (!shared.length) return '';
    penPts = { kind: 'money', labels: shared.map((d) => d.slice(0, 4)),
      sets: [{ label: SENT('pension_chart_label', 'Share of net pension liability'), color: SEL, data: shared.map((d) => by.get(d).proportionate_share_npl.v) }] };
    const basisOf = (d) => penBasis(by.get(d).proportionate_share_npl || by.get(d).employer_contribution);
    const sameBasis = new Set(dates.map(basisOf)).size === 1;
    const body = dates.slice().reverse().map((d) => {
      const f = by.get(d), basis = sameBasis ? '' : basisOf(d);
      return `<tr><th scope="row">${esc(longDate(d))}${basis ? `<span class="tx-sub">${esc(basis)}</span>` : ''}</th>
        <td class="num">${penCell(f.proportion_pct, f.proportion_pct ? penPct(f.proportion_pct) : '')}</td><td class="num">${penCell(f.proportionate_share_npl)}</td>
        <td class="num">${penCell(f.funded_pct, penPct(f.funded_pct))}</td><td class="num">${penCell(f.employer_contribution)}</td></tr>`;
    }).join('');
    const nd = shared[shared.length - 1], nf = by.get(nd);
    const plan = esc((D.pensions.plans || [''])[0]);
    const newest = SENT('pension_newest_share') ? `<p class="panel-note">${penSay(SENT('pension_newest_share'), { plan, date: esc(longDate(nd)),
      net: penCell(nf.proportionate_share_npl), share: nf.proportion_pct ? penCell(nf.proportion_pct, penPct(nf.proportion_pct)) : '—',
      funded: nf.funded_pct ? penCell(nf.funded_pct, penPct(nf.funded_pct)) : '—' })} ${esc(penBasis(nf.proportionate_share_npl))}.</p>` : '';
    const alt = `${title}: the District's share of the plan's net pension liability, ${penPts.labels[0]} to ${penPts.labels[penPts.labels.length - 1]}. ${shared.map((d) => `${d.slice(0, 4)}: ${money(by.get(d).proportionate_share_npl.v)}`).join('; ')}. The values are in the table below.`;
    return `<section class="panel" id="sec-pensions" aria-labelledby="pension-t">
      <h2 class="panel-title" id="pension-t">${esc(title)}</h2>
      <div class="ye-charts"><figure><figcaption>${esc(SENT('pension_chart_caption'))}</figcaption>
        <div class="chart-box short"><canvas id="pen-c" role="img" aria-label="${esc(alt)}"></canvas></div>
        <p class="trend-axis" id="pen-a"></p></figure></div>
      <p class="panel-note after">${SENT('pension_note')}</p>
      ${newest}${SENT('pension_plan_note') ? `<p class="panel-note">${SENT('pension_plan_note')}</p>` : ''}${pensionCostHTML()}
      <details class="values"><summary>${esc(SENT('pension_values_share', 'Show values'))}</summary>${sameBasis && basisOf(dates[0]) ? `<p class="panel-note">${esc(basisOf(dates[0]))}.</p>` : ''}<div class="table-scroll"><table class="table tight" aria-label="${esc(title)}"><thead><tr>
        <th scope="col">${esc(SENT('pension_head_date', 'Measured at'))}</th><th scope="col" class="num">${esc(SENT('pension_head_proportion', "District's share of the plan"))}</th>
        <th scope="col" class="num">${esc(SENT('pension_head_share', 'Share of net liability'))}</th><th scope="col" class="num">${esc(SENT('pension_head_plan_funded', 'Whole plan funded'))}</th>
        <th scope="col" class="num">${esc(SENT('pension_head_contribution', 'Contribution'))}</th></tr></thead><tbody>${body}</tbody></table></div></details></section>`;
  }
  function drawPensions() {
    const cv = $('pen-c');
    if (!window.Chart || !penPts || !cv) return;
    const th = chartTheme(), P = penPts, pct = P.kind === 'pct', n = P.sets.length;
    let tickFmt = null, tickSource = null;
    const tickText = (v, ticks) => { if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); } return tickFmt(v); };
    const datasets = P.sets.map((x) => ({ label: x.label, data: x.data, borderColor: x.color, backgroundColor: x.color, borderWidth: 2, tension: 0,
      spanGaps: true, pointRadius: 3.5, pointHoverRadius: 5.5, pointHitRadius: 8 }));
    if (pct) datasets.push({ label: SENT('pension_reference', '100% funded'), data: P.labels.map(() => 100), borderColor: MUTED, backgroundColor: MUTED,
      borderWidth: 1.5, borderDash: [6, 4], pointRadius: 0, pointHoverRadius: 0, pointHitRadius: 0, tension: 0 });
    const ch = new Chart(cv, { type: 'line', data: { labels: P.labels, datasets },
      options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, filter: (c) => c.datasetIndex < n, callbacks: {
          label: (c) => `${c.dataset.label}: ${pct ? (P.sets[c.datasetIndex].txt[c.dataIndex]) : money(c.raw)}` } } },
        scales: { x: { offset: true, ticks: { color: INK }, grid: { color: th.grid } },
          y: { ticks: { color: th.tick, callback: (v, j, ticks) => (pct ? `${+v.toFixed(1)}%` : tickText(v, ticks)) },
            grid: { color: (c) => (c.tick && c.tick.value === (pct ? 100 : 0) ? INK : th.grid) } } } } });
    charts.push(ch);
    const axisEl = $('pen-a'), min = ch.scales.y.min;
    if (axisEl) axisEl.textContent = min ? `The vertical axis starts at ${pct ? `${+min.toFixed(1)}%` : short(min)}, not zero.` : '';
  }

  /* ---------- Per resident (budget.json `population`, mapping/population.csv) ----------
     The Overview's small table beside the headline: the newest budget year's spending from the primary fund and from
     every fund together, its income to the primary fund, and borrowing at the audit's newest year-end (one row for
     each activities group the report prints), each divided by the population of the year the
     figure is for. The population is the largest year at or before it, an estimate before a census count; a budget
     row says so when the two years differ, and a borrowing row always names its audit year. A per-resident amount is this site's own division: it is labelled calculated and
     links to what calculated means. No tax is divided here. Words: kinds/<kind>.yaml `text.per_resident_*`; a kind
     without `per_resident_title`, or a government with no population.csv, has no panel. */
  const popRows = () => (D.population || {}).rows || [];
  const popFigure = (r) => r.population.toLocaleString('en-US');
  function popFor(y) {
    const fit = popRows().filter((r) => r.year <= y);
    if (!fit.length) return null;
    const est = fit.filter((r) => r.kind === 'estimate');
    return (est.length ? est : fit).sort((a, b) => b.year - a.year)[0];
  }
  function popSource(r) {
    const fig = popFigure(r);
    return r.doc != null
      ? srcDoc(fig, r.doc, r.p)
      : `<a class="src" href="${esc(r.url)}" target="_blank" rel="noopener" title="Open the source" aria-label="${esc(`${fig} people: open the source of the population`)}">${fig}</a>`;
  }
  /* The borrowing the panel divides: the audit's newest year-end, every row whose class is borrowing, one figure per
     activities group the report prints (a City's water, sewer and stormwater debt is repaid from rates and is shown
     apart from the debt repaid from taxes; a government with one group has one figure). Each group's figure is this
     site's sum of its lines. The names are content: kinds/<kind>.yaml `text.per_resident_borrowing` for a lone group,
     `text.per_resident_borrowing_<group>` (the group's name in lower case, other characters as _) for each of several. */
  function popBorrowing() {
    const A = (D.audited_debt || {}).rows || [];
    const bor = A.filter((r) => r.column === 'ending' && r.class === 'borrowing');
    if (!bor.length) return [];
    const asOf = [...new Set(bor.map((r) => r.as_of))].sort().pop(), at = bor.filter((r) => r.as_of === asOf);
    const groups = [...new Set(at.map((r) => r.fund))];
    return groups.map((g) => {
      const list = at.filter((r) => r.fund === g);
      const one = list.every((r) => r.doc === list[0].doc && r.p === list[0].p) ? { d: list[0].doc, p: list[0].p } : {};
      const named = SENT(`per_resident_borrowing_${g.toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '')}`);
      return { name: groups.length > 1 && named ? named : SENT('per_resident_borrowing'), v: sum(list), year: +asOf.slice(0, 4), ...one };
    });
  }
  function perResidentHTML() {
    const title = SENT('per_resident_title');
    if (!title || !popRows().length) return '';
    if (S.f && S.f !== primFund()) return '';   // a fund of its own is not the government's per-resident story
    const y = D.newest_year, k = key(y, defaultMeasure(y));
    if (!series(k)) return '';
    const gf = D.funds.indexOf(primFund());
    const spend = (fi) => totalOf(rows(k).filter((r) => !isRevenue(r) && (fi == null || r.fund === fi)), k);
    const income = (fi) => printedIncome(totalOf(rows(k).filter((r) => isIncome(r) && (fi == null || r.fund === fi)), k), k, fi ?? -1);
    const gfSpend = gf >= 0 ? spend(gf) : null, allSpend = spend(null), gfInc = gf >= 0 ? income(gf) : null;
    const fund = esc(fn(primFund()));
    const items = [];
    if (gfSpend && gfSpend.v) items.push({ name: SENT('per_resident_spend_primary').replace('{fund}', () => fund), t: gfSpend, year: y, budget: true });
    // Every fund's spending only where the page shows a separate all-funds total (a single-fund government has none).
    if (allSpend && allSpend.v && (!gfSpend || Math.round(allSpend.v) !== Math.round(gfSpend.v))) {
      items.push({ name: SENT('per_resident_spend_all'), t: allSpend, year: y, budget: true });
    }
    if (gfInc && gfInc.v) items.push({ name: SENT('per_resident_income_primary').replace('{fund}', () => fund), t: gfInc, year: y, budget: true });
    popBorrowing().filter((b) => b.v).forEach((b) => items.push({ name: b.name, year: b.year, t: { v: b.v, x: null, d: b.d, p: b.p, k }, budget: false }));
    const live = items.map((i) => ({ ...i, pop: popFor(i.year) })).filter((i) => i.pop);
    if (!live.length) return '';
    const say = (t, vars) => Object.entries(vars).reduce((h, [x, v]) => h.replace(`{${x}}`, () => v), t);
    const body = live.map((i) => {
      const p = i.pop, calc = Math.round(i.t.v / p.population);
      const when = p.year === i.year && i.budget ? ''
        : say(SENT(i.budget ? 'per_resident_divide_budget' : 'per_resident_divide_year'),
          { year: i.budget ? yl(i.year) : String(i.year), population: p.year });
      return `<tr><th scope="row">${i.name}${when ? `<span class="tx-sub">${esc(when)}</span>` : ''}</th>
        <td class="num">${fig(i.t, { what: `${esc(i.name)}, ${seriesLabel(i.t.k)}` })}</td>
        <td class="num">${popSource(p)}<span class="tx-sub">${esc(say(SENT('per_resident_population'), { year: p.year }))}</span></td>
        <td class="num">${money(calc)} ${CALC_TAG}</td></tr>`;
    }).join('');
    return `<section class="panel" id="sec-perres" aria-labelledby="perres-t">
      <h2 class="panel-title" id="perres-t">${esc(title)}</h2>
      <div class="table-scroll"><table class="table tight" aria-label="${esc(title)}">
        <thead><tr><th scope="col">Figure</th><th scope="col" class="num">Amount</th><th scope="col" class="num">Population</th><th scope="col" class="num">${esc(title)}</th></tr></thead>
        <tbody>${body}</tbody></table></div>
      <p class="panel-note after">${SENT('per_resident_note')}</p></section>`;
  }


  /* Income vs. Spending by Fund: one row per fund. A government with a single fund in the year gets nothing here —
     its two rows (the fund and All funds) would be the same figures twice. Where the books print each fund's own
     total the panel is "Revenue and spending by fund" and the column is that printed revenue (see fundPrintedBasis). */
  const fundFlowPanelHTML = (k) => {
    if (new Set(rows(k).map((r) => r.fund)).size <= 1) return '';
    const printed = fundPrintedBasis(k), head = printed ? 'Revenue' : 'Income';
    return `<section class="panel" aria-labelledby="re-title"><h2 class="panel-title" id="re-title">${printed ? 'Revenue and spending by fund' : 'Income vs. Spending by Fund'}: ${esc(seriesLabel(k))}</h2>
        <div class="chart-box"><canvas id="re-chart" role="img" aria-label="${head} and spending by fund"></canvas></div>
        <div class="with-pie" id="re-wrap"><div class="table-scroll"><table class="table" id="re-table"></table></div></div></section>`;
  };

  /* ---------- Budget-to-actual progress (bta.json, scripts/build_bta.py): the Overview's panel shows what the
     newest monthly Detail Budget to Actual report prints — budget, spent-to-date, committed and available per
     department, each figure opening the page that prints it. The bar is solid for spent and hatched for
     committed; the percentage is the report's own % Used column (spent plus committed over budget). ---------- */
  let BTA; // undefined: not fetched; null: none; else bta.json
  async function loadBta() {
    if (BTA !== undefined || !has('bta_progress')) return;
    BTA = 'loading';
    fetch(`${CFG.data_path}bta.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null).then((p) => {
      BTA = p;
      onRoute(false);
    });
  }
  /* The meter for a calculated group record (bta.json groups.*, calc: true): the Overview panel's bar
     markup exactly — solid spent, hatched committed, track remaining — with the percentage linked to
     what calculated means instead of to a report page, because these sums are printed on no page.
     The segments stay aria-hidden and the value is the text beside them. The Overview's department
     rows and the department pages' folded surfaces share it, so no surface invents a second design. */
  function btaPct(g) {
    return g.pct == null ? '<span class="missing">—</span>' : calcLink(`${g.pct.toFixed(2)}%`);
  }
  function btaMeter(g, pct) {
    const sp = Math.min(g.budget ? (g.ytd / g.budget) * 100 : 0, 100);
    const en = Math.min(g.budget ? (g.enc / g.budget) * 100 : 0, Math.max(0, 100 - sp));
    return `<div class="bta-meter"><div class="bta-bar" aria-hidden="true"><span class="bta-seg bta-spent" style="width:${sp.toFixed(4)}%"></span><span class="bta-seg bta-enc" style="left:${sp.toFixed(4)}%;width:${en.toFixed(4)}%"></span></div><span class="bta-pct">${pct != null ? pct : btaPct(g)}</span></div>`;
  }
  /* The monthly report's calculated groups for one department, matched by name on the org chart: its
     total, its bureaus by unit name, its categories by category name. Names are the join because the
     reports' own department and bureau names match none of the org chart's (scripts/build_bta.py
     attributes every line by org code). Null when the government has no reports or nothing matches —
     every surface that folds these in then renders exactly as before. */
  function btaDept(name) {
    // The fold lives on the report's own year (owner ruling, 2026-12-18): a view of any other year
    // resolves nothing, and every surface that folds these in renders exactly as before.
    if (!has('bta_progress') || !(BTA && typeof BTA === 'object' && BTA.groups) || BTA.year !== S.y) return null;
    const G = BTA.groups;
    const total = (G.departments || []).find((x) => x.name === name) || null;
    const bur = new Map((G.bureaus || []).filter((x) => x.dept === name).map((x) => [x.name, x]));
    const cat = new Map((G.categories || []).filter((x) => x.dept === name).map((x) => [x.name, x]));
    if (!total && !bur.size && !cat.size) return null;
    return { year: BTA.year, doc: BTA.doc, checks: BTA.checks, total, bur, cat };
  }
  /* Year gate for the standalone section (owner ruling, 2026-12-18, fourth round): it stands in
     for the fold on the site's newest year when that year is later than the report's. On older
     view years neither the fold nor the section appears. */
  const btaStandalone = () => !!(has('bta_progress') && BTA && typeof BTA === 'object' && S.y === D.newest_year && D.newest_year !== BTA.year);
  const btaSay = (t, vars) => Object.entries(vars).reduce((h, [key, v]) => h.replace(`{${key}}`, () => v), t);
  /* A link to the page of the monthly report that prints a figure, in the Overview's link grammar
     (title and label included). Printed figures link to their document page; calculated figures
     keep their calcLink. */
  function btaSrc(text, doc, p) {
    return `<a class="src" href="${CFG.pdf_path}${doc.path.split('/').map(encodeURIComponent).join('/')}#page=${p}" target="_blank" rel="noopener" title="View in the ${esc(doc.title)}" aria-label="${esc(text)}: open the ${esc(doc.title)}, page ${p}">${text}</a>`;
  }
  /* One Line-items cell for the "{year} so far" column (owner spec, 2026-12-20): the report's
     printed year-to-date figure for the line, linked to the page that prints it. A code the
     report has no line for gets the house dash. */
  function btaSofarCell(B, code) {
    const L = B.lines[code];
    if (!L || L.ytd == null) return '<span class="missing">—</span>';
    return btaSrc(money(L.ytd), B.doc, L.page);
  }
  /* The standalone "Spending through the year ({year})" section (owner ruling, 2026-12-18): the
     Overview panel's design, scoped to one page. Department page: the department's calculated
     total and its bureaus. Bureau pages do not carry the section (owner, 2026-12-21: the
     report's figures fold into the bureau's Line items table, which carries the report's
     year-to-date column). Renders '' whenever the year rules say no or nothing matches, so
     the page renders exactly as before. */
  function btaYearSectionHTML(scope) {
    if (!btaStandalone()) return '';
    const B = BTA;
    const docLink = `<a class="src" href="${CFG.pdf_path}${B.doc.path.split('/').map(encodeURIComponent).join('/')}" target="_blank" rel="noopener">${esc(B.doc.title)}</a>`;
    const note = `<p class="panel-note after">${btaSay(SENT('bta_standalone_note'), { doc: docLink, year: B.year })}</p>`;
    const legend = `<p class="bta-legend" aria-hidden="true"><span><span class="sw sw-spent"></span>${esc(SENT('bta_legend_spent'))}</span><span><span class="sw sw-enc"></span>${esc(SENT('bta_legend_committed'))}</span><span><span class="sw sw-track"></span>${esc(SENT('bta_legend_remaining'))}</span></p>`;
    const title = esc(btaSay(SENT('bta_section_title'), { year: B.year }));
    const calcRow = (g, nm, cls) => `<tr${cls}><th scope="row">${nm}<span class="sub">Budget ${money(g.budget)} &middot; Spent ${money(g.ytd)} &middot; Committed ${money(g.enc)}</span></th><td class="bta-cell">${btaMeter(g)}</td><td class="num">${calcLink(money(g.avail))}</td></tr>`;
    let headHtml = '', bodyHtml = '', caption = '';
    if (scope.dept != null) {
      const deptName = O.departments[scope.dept].name;
      const total = (B.groups.departments || []).find((x) => x.name === deptName) || null;
      const burs = (B.groups.bureaus || []).filter((x) => x.dept === deptName);
      if (!total && !burs.length) return '';
      headHtml = `<th>${esc(btaSay(SENT('bta_dept_head'), { department: esc(V('department')) }))}</th><th class="bta-cell-h">${esc(btaSay(SENT('bta_bar_head'), { year: B.year }))}<span class="calc-tag calc-head">calculated</span></th><th class="num">${esc(SENT('bta_avail_head'))}<span class="calc-tag calc-head">calculated</span></th>`;
      bodyHtml = total ? calcRow(total, esc(deptName), ' class="bta-total"') : '';
      bodyHtml += burs.map((b) => {
        const ui = O.units.findIndex((x) => x.name === b.name);
        const nm = ui >= 0 ? `<a href="${esc(unitHash(ui))}">${esc(b.name)}</a>` : esc(b.name);
        return calcRow(b, nm, '');
      }).join('');
      caption = `${esc(B.month_label)}: the ${esc(deptName)} total and its bureaus, of the ${esc(primFund())}`;
    } else return '';
    return `<section class="panel mv-panel" id="sec-bta-year" tabindex="-1" aria-labelledby="bta-year-t"><h2 class="panel-title" id="bta-year-t">${title}</h2>
      ${legend}
      <div class="table-scroll"><table class="table bta-t">
      <caption class="sr-only">${caption}</caption>
      <thead><tr>${headHtml}</tr></thead><tbody>${bodyHtml}</tbody></table></div>
      ${note}</section>`;
  }
  function btaPanelHTML() {
    if (!has('bta_progress')) return '';
    // The report covers one fund and one year (bta.json: its grand row is the primary fund's expense
    // section). The panel stands only where the view is that fund — the primary fund, which is also the
    // page's default — and the year in view is the report's year or later. Elsewhere the section is
    // left out entirely: no panel, no loading placeholder, and no rail or contents entry, because both
    // read the sections the page draws.
    if (S.f !== primFund()) return '';
    // While bta.json loads, only the newest year's page carries the busy placeholder: it is the page the
    // panel stands on once the report lands. An older year shows nothing until the report's year is known.
    const busy = '<section class="panel mv-panel" id="sec-bta" tabindex="-1" aria-busy="true"></section>';
    if (BTA === undefined || BTA === 'loading') return S.y >= D.newest_year ? busy : '';
    if (!BTA) return '';
    if (S.y < BTA.year) return '';
    const B = BTA;
    // The heading names the fund and the report's year, from the kinds text (never typed here).
    const title = esc(btaSay(SENT('bta_overview_title'), { fund: fn(primFund()), year: B.year }));
    const href = (p) => `${CFG.pdf_path}${B.doc.path.split('/').map(encodeURIComponent).join('/')}#page=${p}`;
    // Every number links to the report page that prints it, the sub-line dollars and the percentage included.
    const link = (txt, p) => `<a class="src" href="${href(p)}" target="_blank" rel="noopener" title="View in the ${esc(B.doc.title)}" aria-label="${esc(txt)}: open the ${esc(B.doc.title)}, page ${p}">${txt}</a>`;
    const amo = (v, p) => link(money(v), p);
    const say = (t, vars) => Object.entries(vars).reduce((h, [k, v]) => h.replace(`{${k}}`, () => v), t);
    const units = esc(V('department_plural').toLowerCase());
    const lead = say(SENT('bta_lead'), { month: esc(B.month_label), units, fund: pfName(),
      ytd: amo(B.grand.ytd, B.grand.page), budget: amo(B.grand.budget, B.grand.page),
      enc: amo(B.grand.enc, B.grand.page) });
    const bar = (r) => {
      const sp = Math.min(r.budget ? (r.ytd / r.budget) * 100 : 0, 100);
      const en = Math.min((r.budget ? (r.enc / r.budget) * 100 : 0), Math.max(0, 100 - sp));
      const pct = r.pct == null ? '—' : link(`${r.pct.toFixed(2)}%`, r.page);
      return `<div class="bta-meter"><div class="bta-bar" aria-hidden="true"><span class="bta-seg bta-spent" style="width:${sp.toFixed(4)}%"></span><span class="bta-seg bta-enc" style="left:${sp.toFixed(4)}%;width:${en.toFixed(4)}%"></span></div><span class="bta-pct">${pct}</span></div>`;
    };
    const row = (r, cls) => `<tr${cls}><th scope="row">${esc(r.name)}<span class="sub">Budget ${amo(r.budget, r.page)} &middot; Spent ${amo(r.ytd, r.page)} &middot; Committed ${amo(r.enc, r.page)}</span></th><td class="bta-cell">${bar(r)}</td><td class="num">${amo(r.avail, r.page)}</td></tr>`;
    // Calculated department rows: the org chart's departments, summed from the report's detail lines
    // (owner 2026-12-18 — the report's own department groupings are not the City's org chart, so its
    // printed department totals are no longer rowed here; they stay in bta.json as the report's record).
    // The name opens the department's page; the sub-line dollars are plain muted text and the bar and
    // Available heads carry the calculated tag, because these sums are printed on no page.
    const grow = (g) => {
      const di = O.departments.findIndex((d) => d.name === g.name);
      const nm = di >= 0 ? `<a href="${esc(deptHash(di))}">${esc(g.name)}</a>` : esc(g.name);
      return `<tr><th scope="row">${nm}<span class="sub">Budget ${money(g.budget)} &middot; Spent ${money(g.ytd)} &middot; Committed ${money(g.enc)}</span></th><td class="bta-cell">${btaMeter(g)}</td><td class="num">${calcLink(money(g.avail))}</td></tr>`;
    };
    const rows = row(B.grand, ' class="bta-total"') + ((B.groups && B.groups.departments) || []).map(grow).join('');
    const note = say(SENT('bta_note'), { doc: `<a class="src" href="${CFG.pdf_path}${B.doc.path.split('/').map(encodeURIComponent).join('/')}" target="_blank" rel="noopener">${esc(B.doc.title)}</a>`,
      section: esc(`${primFund()} Expense`) });
    // The basis sentence pair (owner 2026-12-18): what the department rows are, and the printed-versus-
    // summed check from bta.json's checks block. The printed figure links to the report page that prints
    // it; the sums and the gap link to what calculated means.
    const ck = B.checks || {};
    const noteGroups = say(SENT('bta_note_groups'), {
      printed: link(money(ck.grand_printed ? ck.grand_printed.ytd : 0), B.grand.page),
      computed: calcLink(money(ck.grand_computed ? ck.grand_computed.ytd : 0)),
      gap: calcLink(money(Math.abs(ck.gap ? ck.gap.ytd : 0))),
    });
    return `<section class="panel mv-panel" id="sec-bta" tabindex="-1" aria-labelledby="bta-t"><h2 class="panel-title" id="bta-t">${title}</h2>
      <p class="panel-note">${lead}</p>
      <p class="bta-legend" aria-hidden="true"><span><span class="sw sw-spent"></span>${esc(SENT('bta_legend_spent'))}</span><span><span class="sw sw-enc"></span>${esc(SENT('bta_legend_committed'))}</span><span><span class="sw sw-track"></span>${esc(SENT('bta_legend_remaining'))}</span></p>
      <div class="table-scroll"><table class="table bta-t">
      <caption class="sr-only">${esc(B.month_label)}: budget, spent, committed, available and percent used, by ${units} of the ${esc(primFund())}</caption>
      <thead><tr><th>${esc(say(SENT('bta_dept_head'), { department: esc(V('department')) }))}</th><th class="bta-cell-h">${esc(say(SENT('bta_bar_head'), { year: B.year }))}<span class="calc-tag calc-head">calculated</span></th><th class="num">${esc(SENT('bta_avail_head'))}<span class="calc-tag calc-head">calculated</span></th></tr></thead>
      <tbody>${rows}</tbody></table></div>
      <p class="panel-note after">${note} ${noteGroups}</p></section>`;
  }

  /* ---------- The Overview's short Staff summary and the More detail list (owner 2026-12-21) ----------
     The Overview carries up to three facts about staff and one ruled list of links to the detail pages. Nothing is
     typed in here: the pay sum reads the lines the kinds file names (`pay_categories`), the position facts read the
     same schedule the What changed tile reads, the staff counts read the files the Staff section reads, and the links
     are the detail pages this government has. Every figure links to its source or carries the calculated tag. */

  // Fill a kinds-text template's {slot}s. The same shape as the `say()` the other panels define locally.
  const stSay = (t, vars) => Object.entries(vars).reduce((h, [x, v]) => h.replace(`{${x}}`, () => v), String(t ?? ''));
  // The spending categories that count as pay and benefits (kinds/<kind>.yaml `pay_categories`), as category indexes.
  const payCatIdx = () => (CFG?.pay_categories || []).map((n) => D.categories.indexOf(n)).filter((i) => i >= 0);
  /* Pay and benefits for the fund and figure in view: totalOf() over the expense lines whose category is a pay
     category, so the amount carries the calculated tag where the book prints no total for exactly these lines. Null
     where the fund has no pay lines (a utility fund), so the fact is left out entirely. */
  function payTotal(k) {
    const idx = payCatIdx();
    if (!idx.length) return null;
    const list = scoped(k, { kind: 'expense' }).filter((r) => idx.includes(r.cat));
    return list.length ? totalOf(list, k) : null;
  }
  /* The What changed positions tile's facts, extracted so the Overview's Staff summary and the tile read one
     computation and never disagree: the class, the fund's totals, the real change, the moved-in/out counts and the
     schedule's own count. Null where there is no schedule for this government or fund, so neither shows. */
  function posTileFacts(c) {
    const P = c && c.positions;
    if (!P || S.k === 'revenue') return null;
    const cls = posClass(P), tk = S.f ? String(D.funds.indexOf(S.f)) : 'all', T = P.totals[tk]?.[cls];
    if (!T) return null;
    const mv = movedPositions(P, cls, S.f), real = T.at - T.af;
    const lead = real > 0 ? `${sgn(real, fmtN)} new ${clsWord('', real !== 1)}` : real < 0 ? `${fmtN(-real)} ${clsWord('', real !== -1)} cut` : `No new ${clsWord('')}`;
    const parts = [];
    if (mv.into) parts.push(`${fmtN(mv.into)} moved in from other funds`);
    if (mv.out) parts.push(`${fmtN(mv.out)} moved out to other funds`);
    if (mv.between) parts.push(`${fmtN(mv.between)} moved between funds, no change to the total`);
    const pt = cls === 'FT' && ST ? P.totals[tk]?.PT : null;
    const withPt = pt && pt.t ? `; with ${fmtN(pt.t)} part-time, ${fmtN(T.t + pt.t)}, the count on the Staff page` : '';
    // Where the tile counts full-time positions and Staff counts every position, the note gives both, so the two counts
    // are seen to be one schedule (critique 2026-12-06). The link opens the Positions section of What changed.
    const counted = `Budgeted in the ${esc(P.to_label.replace(/ position schedule$/, ''))} schedule${withPt ? ', full-time' : ''}: ${calcLink(fmtN(T.t))} ${CALC_TAG}${withPt}. <a href="${esc(changesHash({ k: 'expense' }))}&amp;s=wc-pos-how" data-scroll="wc-pos-how">How this is counted</a>`;
    return { cls, real, lead, parts, counted };
  }
  /* The largest staffing change by department in the fund in view, from the same per-department counts the department
     pages state (changes.json `summary`), every position counted. `why` names what of it is not hiring: positions that
     moved between funds with their work, and an office one of the two books prints no schedule page for. */
  function staffLargestDept(c) {
    const by = c && c.summary?.[S.f || 'all']?.d;
    if (!by) return null;
    const [di, p] = Object.entries(by).filter(([, x]) => x.pos && Math.abs(x.pos.t - x.pos.f) > 0.001)
      .map(([d, x]) => [+d, x.pos]).sort((a, b) => Math.abs(b[1].t - b[1].f) - Math.abs(a[1].t - a[1].f))[0] || [];
    if (!p) return null;
    const why = [];
    if (p.moved_in) why.push(`${fmtN(p.moved_in)} moved in from other funds`);
    if (p.moved_out) why.push(`${fmtN(p.moved_out)} moved out to other funds`);
    const said = why.length ? [`${listWords(why)}.`] : [];
    if (p.missing) {
      // The offices are the ones the schedule comparison names (changes.json `artifacts`), by the site's own unit names.
      const side = p.missing > 0 ? 'from' : 'to';
      const units = [...new Set((c.positions?.artifacts || []).filter((a) => a.kind === 'missing_schedule' && a.side === side
        && O.units[a.unit].dept === di && (!S.f || a.fund === S.f)).map((a) => O.units[a.unit].name))];
      const where = units.length ? `the ${esc(listWords(units))}` : 'an office';
      said.push(`${why.length ? 'Another ' : ''}${fmtN(Math.abs(p.missing))} are in ${where}, which ${units.length > 1 ? 'have' : 'has'} no page in the ${esc(String(parseKey(c[side]).y))} position schedule.`);
    }
    return { name: O.departments[di].name, from: p.f, to: p.t, why: said.join(' ') };
  }
  /* The newest staff count for a government with no positions schedule: the County's staff counts (its newest year,
     from its audit report) or the School District's roles (the state's file). The count, the year or date it is from,
     and the source its Staff section prints. Null where there is none, so the fact is left out. */
  function staffNewestCount() {
    if (has('staff_counts')) {
      const yrs = SC.get(CFG.data_path)?.measures?.employees_full_time?.years || [];
      const last = yrs.length ? yrs[yrs.length - 1] : null;
      if (last && last.total) return { when: yl(last.year), html: srcDoc(fmtN(last.total), last.total_doc, last.total_page) };
    }
    if (has('roles')) {
      const R = ROLES.get(CFG.data_path);
      const last = (R?.years || []).slice().sort((a, b) => a.year - b.year).pop();
      if (last && last.people) return { when: yl(last.year), html: rolesLink(R, fmtN(last.people), last.year) };
    }
    return null;
  }
  /* General Fund spending per resident, the figure the Per resident page's first row computes: the newest budget
     year's General Fund spending over the population for that year. Null where the government has no population or
     no General Fund, so the More detail line shows without its figure. */
  function perResidentPrimary() {
    if (!SENT('per_resident_title') || !popRows().length) return null;
    const y = D.newest_year, k = key(y, defaultMeasure(y));
    if (!series(k)) return null;
    const gf = D.funds.indexOf(primFund());
    if (gf < 0) return null;
    const t = totalOf(rows(k).filter((r) => !isRevenue(r) && r.fund === gf), k);
    const p = popFor(y);
    if (!t || !t.v || !p) return null;
    return { t, p, calc: Math.round(t.v / p.population), year: y };
  }
  /* The Overview's Staff summary: up to three facts in the same ruled list shape as "What it costs you", then a link
     to the Staff page. Fact a (pay and benefits) follows the fund, year and comparison in view; fact b (full-time
     positions) shows only where the What changed tile would show it, and the Overview's tile is then dropped so the
     two never repeat; fact c is the largest staffing change by department where the budget prints a positions
     schedule, and otherwise the newest staff count with the year it is from, said plainly not to be a count for the
     budget year in view. */
  function staffSummaryHTML(k, total, cmp) {
    const rows = [];
    // a) Pay and benefits: the amount, its share of the spending in view, and the change on the comparison figure.
    const payT = payTotal(k);
    if (payT && total && total.v) {
      const share = pctOf(payT.v, total.v), notes = new Map();
      const amount = fig(payT, { notes, what: `${SENT('staff_pay_label')}, ${seriesLabel(k)}` });
      const payC = S.c && series(S.c) ? payTotal(S.c) : null, d = payC ? payT.v - payC.v : 0;
      const chg = payC && Math.round(d) ? ` ${stSay(SENT('staff_pay_change'), { change: deltaHTML(d, payC.v, mny), figure: esc(seriesLabel(S.c)) })}` : '';
      rows.push({ label: esc(SENT('staff_pay_label')),
        dd: `<b>${amount}</b> <span class="mv-why">${stSay(SENT('staff_pay_fact'), { share: fmtPct(share), scope: S.f ? `${esc(fn(S.f))} spending` : 'spending' })}${chg}</span>${gapNotes(notes)}` });
    }
    // b) Full-time positions: the same facts the What changed tile states (posTileFacts), for the newest year only, as
    // that panel is.
    const c = CH && S.y === D.newest_year ? changeCmp() : null;
    const facts = posTileFacts(c);
    if (facts) {
      rows.push({ label: esc(SENT(facts.cls === 'FT' ? 'staff_positions_label' : 'staff_positions_label_other')),
        dd: `<b>${facts.lead}.</b> <span class="mv-why">${facts.parts.length ? `${facts.parts.join('; ')}. ` : ''}${facts.counted}</span>` });
    }
    // c) The largest staffing change by department, or the newest staff count where the budget prints no schedule.
    const largest = facts ? staffLargestDept(c) : null;
    if (largest) {
      rows.push({ label: esc(SENT('staff_largest_label')),
        dd: `<b>${stSay(SENT('staff_largest_fact'), { department: esc(largest.name), from: fmtN(largest.from), to: fmtN(largest.to) })}</b>${largest.why ? ` <span class="mv-why">${largest.why}</span>` : ''}` });
    } else if (!has('staffing')) {
      const newest = staffNewestCount();
      if (newest) rows.push({ label: esc(SENT('staff_count_label')),
        dd: `<b>${newest.html}</b> <span class="mv-why">${stSay(SENT('staff_count_fact'), { when: esc(newest.when) })} ${stSay(SENT('staff_count_caveat'), { year: esc(yl(S.y)) })}</span>` });
    }
    if (!rows.length) return '';
    const body = rows.map((r) => `<div><dt>${r.label}</dt><dd>${r.dd}</dd></div>`).join('');
    return `<section class="panel" id="sec-staff-summary" tabindex="-1" aria-labelledby="sst-t">
      <h2 class="panel-title" id="sst-t">${esc(SENT('staff_summary_title'))}</h2>
      <dl class="mv-taxes">${body}</dl>
      ${staffSource() ? `<a class="mv-go" href="${esc(eh(`staff?${query()}`))}">${esc(SENT('staff_page_link'))}</a>` : ''}</section>`;
  }
  /* The Overview's More detail list: one ruled row per detail page this government has, in the agreed order, each
     with the page's title as a link and one short line saying what it holds. Three rows carry a figure a renderer
     already computes — the debt page's budget-year payments, the income page's income total in view, the per-resident
     page's General Fund spending per resident — through the shared functions those renderers use, so no second
     formula. A figure the selection does not have leaves its line without one. The School District's Fund Balance
     page is linked here while the Overview links it nowhere else. */
  function moreDetailHTML(inc) {
    const pages = detailPages();
    if (!pages.length && !CFG.fund_balance_page) return '';
    const notes = new Map();
    const bySlug = Object.fromEntries(pages.map((p) => [p.slug, p]));
    const debt = budgetLines((CFG.debt_service || {}).codes || []);
    const perres = perResidentPrimary();
    // Debt payments can sit in several funds while the figures around them are one fund's: say so.
    const debtSay = debt && debt.parts.length > 1 && SENT('more_debt_figure_funds') ? 'more_debt_figure_funds' : 'more_debt_figure';
    // A form's borrowing and transfers are not in the income total: name the ones this year has (formFinancingParts).
    const other = formFinancingParts(key(S.y, S.m));
    const left = other ? [other.borrowing > 0.5 ? 'borrowing' : '', other.transfer > 0.5 ? 'transfers' : ''].filter(Boolean) : [];
    const incSay = left.length && SENT('more_income_figure_less') ? 'more_income_figure_less' : 'more_income_figure';
    const row = (href, title, text, figure) => `<tr><th scope="row"><a href="${esc(href)}">${esc(title)}</a></th><td>${esc(text)}${figure ? ` ${figure}` : ''}</td></tr>`;
    const line = (slug, text, figure = '') => (bySlug[slug] ? row(bySlug[slug].href, bySlug[slug].title, text, figure) : '');
    const rows = [
      line('staff', SENT('more_staff')),
      line('debt-and-pensions', SENT('more_debt'), debt ? `${stSay(SENT(debtSay), { year: esc(yl(debt.y)), amount: debt.whole })} ${CALC_TAG}` : ''),
      line('funds', SENT('more_funds')),
      line('income-sources', SENT('more_income'), inc && inc.v ? stSay(SENT(incSay), { amount: fig(inc, { notes, what: SENT('detail_income_title') }), left: listWords(left) }) : ''),
      line('departments', SENT('more_departments')),
      line('spending-so-far', SENT('more_bta')),
      line('per-resident', SENT('more_perres'), perres ? `${stSay(SENT('more_perres_figure'), { amount: calcLink(money(perres.calc)), fund: esc(fn(primFund())) })} ${CALC_TAG}` : ''),
    ].filter(Boolean);
    // The School District's Fund Balance page: linked here while the Overview links it nowhere else.
    const balance = CFG.fund_balance_page ? row(balanceHash(), SENT('fund_balance_title'), SENT('more_balance')) : '';
    if (!rows.length && !balance) return '';
    return `<section class="panel" id="sec-more" tabindex="-1" aria-labelledby="more-t">
      <h2 class="panel-title" id="more-t">${esc(SENT('more_title'))}</h2>
      <table class="table more-detail" aria-labelledby="more-t"><tbody>${rows.join('')}${balance}</tbody></table>
      ${gapNotes(notes)}</section>`;
  }

  function homeView() {
    if (isReserve()) return reserveView();
    const k = key(S.y, S.m);
    const list = scoped(k);
    const total = totalOf(list, k), cmp = S.c && series(S.c) ? totalOf(scoped(S.c), S.c) : null;
    const kindWord = kindWordPlain();
    const scope = S.f ? fn(S.f) : CFG.short;
    document.title = pageTitle(`${scope} ${kindWord}: ${seriesLabel(k)}`);

    const notes = new Map(), what = `${scope} ${kindWord.toLowerCase()}`;
    const selMap = groupTotals(list, (r) => r.od, k), cmpMap = cmp ? groupTotals(scoped(S.c), (r) => r.od, S.c) : new Map();
    const keys = new Set([...selMap.keys(), ...cmpMap.keys()]);
    const items = [...keys].map((d) => ({ id: d, name: O.departments[d].name, href: deptHash(d), sel: selMap.get(d), cmp: cmpMap.get(d) }))
      .sort((a, b) => (b.sel?.v || 0) - (a.sel?.v || 0) || (b.cmp?.v || 0) - (a.cmp?.v || 0));
    const ledgerNotes = new Map();
    const depPie = items.map((i) => ({ label: i.name, v: i.sel?.v || 0, href: i.href }));
    const depPieHTML = sidePieHTML('pie-dep', `Share of ${seriesLabel(k)} ${kindWord.toLowerCase()} by ${V('department').toLowerCase()}`, depPie);
    homePies = depPieHTML ? [['pie-dep', depPie]] : [];
    const ledger = items.length ? ledgerHTML(items, { total, cmpTotal: cmp, k, notes: ledgerNotes, keys: !!depPieHTML }) : '<p class="empty">No lines for this selection.</p>';
    const totalHTML = fig(total, { notes, what });
    const flagNote = gapNotes(notes) + (total.x ? '' : missingNote(k, { fund: S.f }));
    // The deck says what a resident came to learn: up or down, by how much, and what covers it. It sits under the total.
    const deck = (() => {
      if (!cmp) return '';
      const d = total.v - cmp.v, p = pctOf(d, cmp.v);
      if (!cmp.v || Math.round(d) === 0) return '';
      // On Income the draw is not part of the total; the income note under the deck says it is left out.
      const gf = D.funds.indexOf(DEFAULT_FUND), dr = D.reserve && gf >= 0 && S.f === D.funds[gf] && S.k !== 'revenue' ? reserveDraw(k, gf) : null;
      if (singleBudget()) return `<p class="deck"><span class="${d > 0 ? 'up' : 'down'}">${fn(S.f) ? `${fn(S.f)} ` : ''}${S.k === 'revenue' ? (fn(S.f) ? 'income' : 'Income') : (fn(S.f) ? 'spending' : 'Spending')} ${d > 0 ? 'up' : 'down'} ${mny(Math.abs(d))} (${fmtPct(Math.abs(p))})<span class="sr-only"> ${d > 0 ? 'higher' : 'lower'}</span></span> from the ${esc(seriesLabel(S.c))}${countyGap(k)}.${countyGap(k) ? countyGapLink(k) : ''}</p>`;
      return `<p class="deck"><span class="${d > 0 ? 'up' : 'down'}">${d > 0 ? 'Up' : 'Down'} ${mny(Math.abs(d))} (${fmtPct(Math.abs(p))})<span class="sr-only"> ${d > 0 ? 'higher' : 'lower'}</span></span> from ${esc(seriesLabel(S.c))}${dr ? `, with ${drawParts(k, dr.v) ? drawSplit(drawParts(k, dr.v)) : `${src(millions(dr.v), k, dr.d, dr.p)} drawn from the ${esc(reserveFund())}`}. <a class="deck-link" href="${esc(homeHash({ f: D.reserve.name }))}">See the ${esc(D.reserve.name)}</a>` : '.'}</p>`;
    })();
    // Where the "What changed" panel is shown, its tiles carry the tax changes; otherwise the income highlights
    // (tax changes, largest income changes) sit under the total.
    const wc = homeChangesHTML(), hl = wc ? '' : incomeHighlights(k);
    // Without the What changed panel (an earlier year), the Income view says how that year's budget stood against the
    // 6% tax revenue limit (none before the charter's first budget).
    const tl = !wc && S.k === 'revenue' && tlScope() ? taxLimitFlag(tlTest(S.y, S.m)) : '';
    if (mergedHome()) {
      const fiv = S.f ? D.funds.indexOf(S.f) : -1; // the primary fund's income as printed, where its book prints it
      const inc = printedIncome(totalOf(scoped(k, { kind: 'revenue' }), k), k, fiv);
      const incCmp = S.c && series(S.c) ? printedIncome(totalOf(scoped(S.c, { kind: 'revenue' }), S.c), S.c, fiv) : null;
      if (D.granularity && D.granularity[k] === 'department') {
        return `${overviewIntroHTML()}${mergedHeaderHTML(k, total, cmp, inc, incCmp, scope)}
        <div class="home-flow">${filtersHTML()}
        ${mergedCostsHTML(k)}
        <div class="overview">${thinChangedHTML()}${trendHTML({}, 'Totals by Year')}</div>
        ${thinFlowHTML(k)}
        ${thinFundsHTML(k)}
        ${staffSummaryHTML(k, total, cmp)}${moreDetailHTML(inc)}</div>`;
      }
      const inGroups = incomeGroups(k, S.c);
      homePies = []; // the department pie is replaced by the flow bar; the income pie is added below
      return `${overviewIntroHTML()}${mergedHeaderHTML(k, total, cmp, inc, incCmp, scope)}
      <div class="home-flow">${filtersHTML()}${S.f ? changeSummaryHTML(noteItems('fund', S.f)) : ''}
      ${mergedCostsHTML(k)}
      <div class="overview${wc ? '' : ' overview-single'}">${wc}${trendHTML({}, 'Totals by Year')}</div>
      <section class="panel mv-panel" id="sec-flow" tabindex="-1" aria-labelledby="flow-t">${mergedSectionHTML(k, total, cmp, inc, incCmp, items, inGroups, undefined, { split: incomeSplitHTML(k) })}</section>
      ${fundFlowPanelHTML(k)}
      ${staffSummaryHTML(k, total, cmp)}${moreDetailHTML(inc)}</div>`;
    }
    return `<header class="page-head"><h1 id="page-h">${esc(scope)} ${kindWord}: ${esc(seriesLabel(k))}</h1>
        <p class="big-total"><span class="big-label">${esc(scope)} ${kindWord}</span> ${totalHTML}</p>${flagNote}
        ${deck || `${heroDelta(k, total, cmp)}${S.k === 'revenue' ? '' : drawNote(k)}`}${countyGapNote(k, !!deck)}${hl}${tl}</header>
      <div class="home-flow">${filtersHTML()}${S.f ? changeSummaryHTML(noteItems('fund', S.f)) : ''}
      <div class="overview${wc ? '' : ' overview-single'}">${wc}${trendHTML({}, 'Totals by Year')}</div>
      <section class="panel" id="sec-departments" tabindex="-1" aria-labelledby="dep-t"><h2 class="panel-title" id="dep-t">${SENT('departments_title')}</h2>
        <p class="panel-note">${SENT('departments_note')} Amounts open the source page in the ${esc(bookWord())}.</p>
        ${depPieHTML ? `<div class="with-pie">${ledger}${depPieHTML}</div>` : ledger}${gapNotes(ledgerNotes)}</section>
      ${overviewStaffHTML()}${incomeSourcesHTML()}
      ${fundFlowPanelHTML(k)}${auditedHTML()}${bondScheduleHTML()}${perResidentHTML()}</div>`;
  }


  /* ---------- County: the budget in context (budget.json `context`, data/county/context_facts.csv) ----------
     Tax rate, assessed value, bond rating, staffing, Capital Improvement Fund and agency grants. Each figure links to the
     primary page that prints it (a resolution, the budget book or the audited report); only staffing rests on the County's
     presentation, and says so. */
  const ctxFacts = () => (has('context_facts') && D.context ? D.context.facts : []);
  const ctxFact = (id) => ctxFacts().find((f) => f.id === id);
  const ctxLink = (f, text) => srcDoc(text, f.d, f.p);

  /* Whether the books print every fund's own revenue total (budget.json `printed`: the primary fund's rollup, each
     special fund's level "fund" Grand Total). Those totals include what a fund receives from the government's other
     funds, so the fund table then shows the book's revenue as printed rather than the site's narrower income sum:
     every fund reads as its own summary page prints it, the column foots, and the All funds difference is the draw on
     the reserve. A year whose books print no per-fund total keeps the income basis. */
  const fundPrintedBasis = (k) => {
    const byFund = [...new Set(rows(k).filter((r) => isRevenue(r)).map((r) => r.fund))];
    let fundTotal = false;
    const every = byFund.every((fi) => {
      const list = rows(k).filter((r) => r.fund === fi && isRevenue(r));
      const x = list.length ? printedFor(list, k) : null;
      if (x && x.level === 'fund') fundTotal = true;
      return !!x;
    });
    return every && fundTotal && byFund.length > 1;
  };

  /* The note's sentence on a fund's own balance. A fund whose budget prints no draw or borrowing line for its gap takes it
     out of its own balance; for the utility funds the audited proprietary funds statement prints that balance as net
     position (budget.json `fund_net_position`, mapping/fund_net_position.csv). Quoted at the last audited year-end
     before the budget year begins, per printed column (a column can combine several funds, and in some years funds the
     site does not show), each amount linked to its page. Without such a year-end the sentence says so. */
  function ownBalanceNote(k, fundNames) {
    const lead = 'A fund whose budget prints no draw or borrowing line for its gap takes the difference out of its own balance';
    const N = D.fund_net_position;
    if (!N || !N.rows.length) return `${lead}. The audited statements report those balances. This site does not carry them yet.`;
    const cutoff = `${parseKey(k).y - 1}-12-31`;
    const date = N.dates.filter((d) => d <= cutoff).pop();
    if (!date) return `${lead}. The audited statements report those balances. The earliest this site carries is at ${longDate(N.dates[0])}.`;
    const at = N.rows.filter((r) => r.as_of === date && r.funds.some((f) => fundNames.includes(f)));
    const cols = [...new Set(at.map((r) => r.column))];
    if (!cols.length) return `${lead}.`;
    const npFig = (r) => src(money(r.v), k, r.doc, r.p);
    const parts = cols.map((c) => {
      const L = at.filter((r) => r.column === c), tot = L.find((r) => r.kind === 'total'), unr = L.find((r) => r.line === 'unrestricted');
      const who = L[0].funds.length > 1 ? `the ${andList(L[0].funds.map((f) => esc(fn(f)).replace(/ Fund$/, '')))} funds (the statement combines them${L[0].also ? ` with a fund this site does not show, ${esc(L[0].also)}` : ''})` : `the ${esc(fn(L[0].funds[0]))}`;
      return `${who}: ${tot ? npFig(tot) : '—'}${unr ? `, of it ${npFig(unr)} unrestricted` : ''}`.replace(/^the /, 'The ');
    });
    return `${lead}. The audited statements report each utility fund's net position at ${longDate(date)}. ${parts.join('. ')}. The unrestricted part is what is left after the statement's “net investment in capital assets” and its restricted amounts.`;
  }

  function revExpAfter() {
    if (!$('re-chart') || !$('re-table')) return; // a single-fund government has no by-fund panel
    const k = key(S.y, S.m);
    const all = rows(k);
    const gross = fundPrintedBasis(k);
    /* On the income basis the table shows a fund's transfers in as their own column: money moved to it from another of
       the government's funds, which is not income but which the paying fund's spending carries. Counted on both sides,
       a transfer cancels in All funds, so the footer's difference equals the Overview bracket's "not covered by income"
       (gapCover's rest), and income + transfers in + the fund's draw add up to the revenue its book prints. On the printed
       basis (the County's per-fund Grand Totals) transfers are already inside the revenue column. */
    const pfi = D.funds.indexOf(primFund());
    const clsRows = (cls, fi) => all.filter((r) => isRevenue(r) && nonIncome(r.ai) === cls && r.v && (fi == null || r.fund === fi));
    const sumCls = (cls, fi) => clsRows(cls, fi).reduce((t, r) => t + r.v, 0);
    const trCol = !gross;
    /* What pays a fund's gap, for the cell that shows it: on the income basis, after its transfers in, a draw the book
       prints as a revenue line (the reserve when the fund is the primary fund, else its own balance), borrowing, or —
       where the book prints neither — the fund's own balance, read off the difference itself. */
    const paidFrom = (fi, gap) => {
      if (gross || Math.round(gap) >= 0) return '';
      const parts = [];
      if (sumCls('draw', fi)) parts.push(fi === pfi ? `the ${reserveFund()}` : 'its own balance');
      else if (fi === pfi && reserveGapPart(k) > 0.5) parts.push(`the ${reserveFund()}`);
      if (sumCls('borrowing', fi)) parts.push('borrowing');
      if (!parts.length) return 'its own balance';
      return andList(parts);
    };
    const data = [...new Set(all.map((r) => r.fund))].map((fi) => {
      const fr = all.filter((r) => r.fund === fi), inc = fr.filter((r) => isIncome(r)), el = fr.filter((r) => !isRevenue(r));
      const grossRows = fr.filter((r) => isRevenue(r));
      const rev = gross && grossRows.length ? totalOf(grossRows, k) : (inc.length ? printedIncome(totalOf(inc, k), k, fi) : null);
      const trl = trCol ? clsRows('transfer', fi) : [];
      const tr = trl.length ? totalOf(trl, k) : null;
      const exp = el.length ? totalOf(el, k) : null;
      const gap = (rev ? rev.v : 0) + (tr ? tr.v : 0) - (exp ? exp.v : 0);
      return { fi, raw: D.funds[fi], fund: fn(D.funds[fi]), rev, tr, exp, gap, grossRows, paid: paidFrom(fi, gap) };
    }).sort((a, b) => (b.exp?.v || 0) - (a.exp?.v || 0));
    const vo = (t) => (t ? t.v : 0);
    const th = chartTheme();
    const revHead = gross ? 'Revenue' : 'Income';
    const trHead = 'Transfers in';
    const anyTr = data.some((d) => d.tr);
    if (window.Chart) {
      // Transfers in sit on the end of the fund's income bar in the neutral color, so the bar reaches what the fund has
      // to spend while the income part stays distinct. The income part is SEL and the spending bar the slate blue
      // (--cat-6), the owner's colours where the two sides are drawn together.
      const sets = [{ label: revHead, data: data.map((d) => vo(d.rev)), backgroundColor: SEL, borderRadius: 0, stack: 'in' }];
      if (anyTr) sets.push({ label: `${trHead} (not income)`, data: data.map((d) => vo(d.tr)), backgroundColor: OTHER_COLOR, borderRadius: 0, stack: 'in' });
      sets.push({ label: 'Spending', data: data.map((d) => vo(d.exp)), backgroundColor: PALETTE[5] || CMP, borderRadius: 0, stack: 'out' });
      charts.push(new Chart($('re-chart'), {
        type: 'bar',
        data: { labels: data.map((d) => d.fund.replace(/ Fund$/, '')), datasets: sets },
        options: {
          indexAxis: 'y', responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 },
          plugins: { legend: { position: 'bottom', labels: { color: INK, boxWidth: 12, boxHeight: 12 } }, tooltip: { ...th.tip, callbacks: { label: (c) => `${c.dataset.label}: ${money(c.raw)}` } } },
          scales: { x: { stacked: anyTr, ticks: { color: th.tick, callback: (n) => short(n) }, grid: { color: th.grid } }, y: { stacked: anyTr, ticks: { color: INK }, grid: { display: false } } },
        },
      }));
    }
    const notes = new Map();
    const cell = (d, t, kind) => (t ? fig(t, { notes, what: `${d.fund} ${kind}` }) : '—');
    const dcell = (n, sub) => { const r = Math.round(n); return `<span class="${r > 0 ? 'up' : r < 0 ? 'down neg' : 'flat'}">${money(n)}</span>${sub ? `<span class="sub">${sub}</span>` : ''}`; };
    // The footer adds each column it stands under: on the printed basis, every line the funds receive (transfers between
    // them included); on the income basis, each fund's income as the rows above count it, charges between funds kept, and
    // the transfers in. The paying funds' spending carries the same money, so both cancel and the footer's difference is
    // what the funds take from the reserve and their own balances.
    const allRev = gross ? all.filter((r) => isRevenue(r)) : all.filter((r) => isIncome(r)), allExp = all.filter((r) => !isRevenue(r));
    /* A footer the book does not print is the sum of the figures shown above it, not of the lines under them: a fund
       shown at its printed total ($5,243,400 where its lines add to $5,243,399) must add up in the column, so the footer
       and the five rows cannot differ by a dollar. */
    const colSum = (t, key) => {
      if (!t || t.x) return t;
      const v = data.reduce((a, d) => a + vo(d[key]), 0);
      return Math.round(v) === Math.round(t.v) ? t : { ...t, v };
    };
    const tRev = colSum(totalOf(allRev, k), 'rev'), tExp = colSum(totalOf(allExp, k), 'exp');
    const trAll = trCol ? clsRows('transfer') : [];
    const tTr = trAll.length ? colSum(totalOf(trAll, k), 'tr') : null;
    const gapAll = tRev.v + vo(tTr) - tExp.v;
    /* The All funds gap, split the way the rows split it: what the primary fund draws from the reserve, borrowing, and the
       rest, which no page prints and comes out of the funds' own balances. Where the draw is larger than the gap, the
       other funds add to their balances, and the split says so instead of listing parts larger than the total. Each part
       is the site's own sum of lines the funds print, so each carries the calculated link. */
    const gapParts = (() => {
      if (gross || Math.round(gapAll) >= 0) return [];
      const res = reserveGapPart(k), brV = sumCls('borrowing');
      const rest = Math.abs(gapAll) - res - brV;
      const out = [];
      if (res > 0.5) out.push({ v: res, of: `from the ${reserveFund()}` });
      if (brV > 0.5) out.push({ v: brV, of: 'of borrowing' });
      // $5: the summed lines and a printed draw or resolution figure can differ by a few dollars of rounding.
      if (rest > 5) out.push({ v: rest, of: res > 0.5 ? "from the other funds' own balances" : "from the funds' own balances" });
      else if (rest < -5 && out.length) out.push({ v: -rest, of: "added to the other funds' own balances", less: true });
      return out;
    })();
    const partText = (p, linked) => `${p.less ? 'less ' : ''}${linked ? calcLink(mny(p.v)) : mny(p.v)} ${linked ? esc(p.of) : p.of}`;
    const paidAll = gapParts.map((p) => partText(p, true)).join('<br>');
    // Pie beside the fund table: each fund's share of the spending (or revenue, on the Income tab) of all the funds listed.
    const pieItems = data.map((d) => ({ label: d.fund, v: vo(S.k === 'revenue' ? d.rev : d.exp), href: homeHash({ f: d.raw }) }));
    const fundPie = sidePieHTML('pie-fund', `Share of ${seriesLabel(k)} ${S.k === 'revenue' ? (gross ? 'revenue' : 'income') : 'spending'} by fund`, pieItems);
    if (fundPie) $('re-wrap').insertAdjacentHTML('beforeend', fundPie);
    const trTh = trCol ? `<th scope="col" class="num">${trHead}<span class="sub">not income</span></th>` : '';
    const trTd = (d) => (trCol ? `<td class="num">${d.tr ? cell(d, d.tr, 'transfers in') : '—'}</td>` : '');
    const diffHead = trCol ? `${revHead} and transfers minus spending` : `${revHead} minus spending`;
    $('re-table').innerHTML = `<thead><tr><th scope="col">Fund</th><th scope="col" class="num">${revHead}</th>${trTh}<th scope="col" class="num">Spending</th><th scope="col" class="num">${diffHead}</th></tr></thead>
      <tbody>${data.map((d, n) => `<tr><th scope="row">${fundPie ? `<span class="keyed">${pieKey(n)}<span>${esc(d.fund)}</span></span>` : esc(d.fund)}</th><td class="num">${cell(d, d.rev, revHead.toLowerCase())}</td>${trTd(d)}<td class="num">${cell(d, d.exp, 'spending')}</td><td class="num">${dcell(d.gap, esc(d.paid))}</td></tr>`).join('')}</tbody>
      <tfoot><tr><td>All funds</td><td class="num">${fig(tRev)}</td>${trCol ? `<td class="num">${tTr ? fig(tTr) : '—'}</td>` : ''}<td class="num">${fig(tExp)}</td><td class="num">${dcell(gapAll, paidAll)}</td></tr></tfoot>`;
    const tr = all.filter((r) => isRevenue(r) && nonIncome(r.ai) === 'transfer' && r.v);
    const chg = all.filter((r) => isRevenue(r) && nonIncome(r.ai) === 'charge' && r.v);
    let reNote = '';
    if (gross && tr.length) {
      const byFund = new Map();
      tr.forEach((r) => byFund.set(r.fund, (byFund.get(r.fund) || 0) + r.v));
      const [bf, bv] = [...byFund].sort((a, b) => b[1] - a[1])[0];
      reNote = `<p class="panel-note" style="margin-top:12px">Each fund is shown as its own summary page prints it. A fund's revenue includes money moved to it from ${ownFunds()} other funds: ${fig(totalOf(tr, k), { text: mny(sum(tr)) })} across these funds, ${money(bv)} of it for ${esc(fn(D.funds[bf]))}. A transfer is not income, so the income figures above leave it out. The All funds row adds the funds up. Such a transfer counts once as the paying fund's spending and once as the receiving fund's revenue. The row's difference is what the budget takes out of the ${esc(reserveFund())}. <a href="${termHref('term-income')}">What counts as income</a></p>`;
    } else {
      const takes = `Its difference is what the funds ${Math.round(gapAll) >= 0 ? 'add to' : 'take from'} their own balances`;
      const base = chg.length
        ? `Each fund's income includes what it charges ${ownFunds()} other funds for services: ${fig(totalOf(chg, k), { text: mny(sum(chg)) })} in all. That money is also in the paying funds' spending, so it cancels. The All funds row adds the funds up. ${takes}.${S.f ? '' : ' The income figure at the top of the page leaves those charges out.'}`
        : `The All funds row adds the funds up. ${takes}.`;
      /* Transfers in, said in words: not income, and counted on both sides. */
      const trNote = tTr
        ? ` ${trHead} are money moved to a fund from another of ${ownFunds()} funds: ${fig(tTr, { text: mny(tTr.v), tag: false })}. That money is not income. The paying fund's spending carries the same money, so it cancels in All funds too.`
        : '';
      /* Where each gap's money comes from: a draw is a line the book prints; a fund's own balance is not. Only the
         primary fund's draw is the reserve; the citation opens its page when every line shares one document and page. */
      const dr = clsRows('draw', pfi);
      const pay = [];
      if (dr.length) {
        const same = dr.every((r) => r.d === dr[0].d && r.p === dr[0].p);
        const dv = same ? src(money(sum(dr)), k, dr[0].d, dr[0].p) : calcLink(money(sum(dr)));
        pay.push(`The ${pfName()} pays its gap out of the ${esc(reserveFund())}. The book prints that draw as a revenue line, ${esc(D.accounts[dr[0].ai][1])}, ${dv}${same && dr.length > 1 ? ` across ${dr.length} lines on that page` : ''}.`);
      }
      const rbk = !dr.length && countyGapCover(k), rbs = rbk && cbLine(rbk, 'surplus');
      if (rbs && rbs.v < -0.5) {
        pay.push(`The ${pfName()} pays its gap out of the ${esc(reserveFund())}: ${esc(cbRes(rbk))} budgets its receipts minus expenditures at ${money(rbs.v)}.${countyGapLink(k)}`);
      }
      const own = data.filter((d) => /own balance/.test(d.paid || ''));
      if (own.length) pay.push(ownBalanceNote(k, own.map((d) => d.raw)));
      if (gapParts.length) {
        const list = gapParts.map((p) => partText(p, false));
        pay.push(`Across the funds that is ${list.length > 1 ? `${list.slice(0, -1).join(', ')}${list[list.length - 1].startsWith('less ') ? ', ' : ' and '}${list[list.length - 1]}` : list[0]}.`);
      }
      /* Each fund whose income is not the revenue its book prints: income, transfers in, the draw and borrowing add up to
         that printed total. Said only where the book prints the fund's total and the parts meet it within $5. */
      const ties = data.map((d) => {
        if (!d.grossRows.length) return '';
        const book = totalOf(d.grossRows, k);
        if (!book.x || book.x.row) return '';
        const drw = sumCls('draw', d.fi), brw = sumCls('borrowing', d.fi), trv = vo(d.tr);
        if (!(drw || brw || trv) || Math.abs(vo(d.rev) + trv + drw + brw - book.v) > 5) return '';
        const parts = [`income ${money(vo(d.rev))}`];
        if (trv) parts.push(`${money(trv)} transferred in`);
        if (drw) parts.push(`${money(drw)} drawn from ${d.fi === pfi ? `the ${esc(reserveFund())}` : 'its own balance'}`);
        if (brw) parts.push(`${money(brw)} of borrowing`);
        // The sum is printed only where it is exact; a book total a dollar or two off its own lines (rounding) is
        // quoted beside the sum, never after an "=" that does not hold.
        const got = vo(d.rev) + trv + drw + brw, off = Math.round(book.v - got);
        if (!off) return `${esc(d.fund)}: ${parts.join(' + ')} = ${fig(book, { tag: false })}`;
        return `${esc(d.fund)}: ${parts.join(' + ')} = ${money(got)}, against the ${fig(book, { tag: false })} the book prints (${money(Math.abs(off))} of rounding)`;
      }).filter(Boolean);
      const tieNote = ties.length ? ` The revenue total the book prints for a fund is its income, transfers in and draw together: ${ties.join('; ')}.` : '';
      reNote = `<p class="panel-note" style="margin-top:12px">${base}${trNote}${pay.length ? ' ' + pay.join(' ') : ''}${tieNote} <a href="${termHref('term-income')}">What counts as income</a></p>`;
    }
    $('re-wrap').insertAdjacentHTML('afterend', gapNotes(notes) + reNote);
    if (fundPie) drawSidePie('pie-fund', pieItems);
  }

  /* ---------- department / bureau pages ---------- */
  function pieSection(title, groups, { clickable, note, k, secId = '' } = {}) {
    const total = groups.reduce((t, g) => t + Math.max(0, g.total), 0);
    if (!groups.length || total <= 0) return '';
    const items = groups.map((g) => {
      const body = `<span class="nm" title="${esc(g.label)}">${esc(g.label)}</span><span class="vl">${clickable ? money(g.total) : src(money(g.total), k, g.d, g.p)} (${((g.total / total) * 100).toFixed(1)}%)${g.sub ? ' · ' + esc(g.sub) : ''}</span>`;
      return `<li><i class="sw" style="background:${g.color}"></i><div class="body">${clickable && g.href ? `<a href="${esc(g.href)}">${body}</a>` : body}</div></li>`;
    }).join('');
    const id = `pie-${slug(title)}`;
    return `<section class="panel"${secId ? ` id="${secId}" tabindex="-1"` : ''} aria-labelledby="${id}-t"><h2 class="panel-title" id="${id}-t">${esc(title)}</h2>${note ? `<p class="panel-note">${esc(note)}</p>` : ''}
      <div class="pie-wrap"><div class="pie-box"><canvas id="${id}" role="img" aria-label="${esc(title)}: ${esc(groups.slice(0, 6).map((g) => `${g.label} ${money(g.total)}`).join(', '))}"></canvas></div>
      <ul class="legend-list${groups.length > 6 ? ' scroll" tabindex="0" aria-label="' + esc(title) + ' legend, scrollable' : ''}">${items}</ul></div></section>`;
  }
  /* Categories as a ruled table with an inline bar for each share, the same grammar as the department ledger.
     With `bta` — the department's calculated groups from the monthly budget-to-actual report — a progress
     column joins: the department total first, styled as the Overview panel's total row, then one bar per
     matched category, and a note saying what the sums are and how they were checked. Without it the table
     renders exactly as before. */
  function categorySection(title, groups, { k, secId = '', bta = null } = {}) {
    const total = groups.reduce((t, g) => t + Math.max(0, g.total), 0);
    if (!groups.length || total <= 0) return '';
    const id = `cat-${slug(title)}`;
    const say = (t, vars) => Object.entries(vars).reduce((h, [key, v]) => h.replace(`{${key}}`, () => v), t);
    const rows = groups.map((g) => { const sh = (Math.max(0, g.total) / total) * 100; const m = bta ? bta.cat.get(g.label) : null; return `<tr><th scope="row">${esc(g.label)}${g.sub ? `<span class="sub">${esc(g.sub)}</span>` : ''}</th><td class="num">${src(money(g.total), k, g.d, g.p)}</td><td class="num share-cell"><span class="share-bar" aria-hidden="true"><i style="width:${sh.toFixed(1)}%"></i></span><span class="share-n">${sh.toFixed(1)}%</span></td>${bta ? `<td class="bta-cell">${m ? btaMeter(m) : '<span class="missing">—</span>'}</td>` : ''}</tr>`; }).join('');
    const totRow = bta && bta.total ? `<tr class="bta-total"><th scope="row">${esc(bta.total.name)}<span class="sub">Budget ${money(bta.total.budget)} &middot; Spent ${money(bta.total.ytd)} &middot; Committed ${money(bta.total.enc)}</span></th><td class="bta-cell bta-total-cell" colspan="3">${btaMeter(bta.total)}</td></tr>` : '';
    const note = bta ? `<p class="panel-note after">${say(SENT('bta_cat_note'), { doc: `<a class="src" href="${CFG.pdf_path}${bta.doc.path.split('/').map(encodeURIComponent).join('/')}" target="_blank" rel="noopener">${esc(bta.doc.title)}</a>`, gap: calcLink(money(Math.abs(bta.checks && bta.checks.gap ? bta.checks.gap.ytd : 0))) })}</p>` : '';
    return `<section class="panel"${secId ? ` id="${secId}" tabindex="-1"` : ''} aria-labelledby="${id}-t"><h2 class="panel-title" id="${id}-t">${esc(title)}</h2>
      <div class="table-scroll"><table class="table ledger cat-table" aria-label="${esc(title)}"><thead><tr><th scope="col">Category</th><th scope="col" class="num">${esc(seriesLabel(k))}<span class="calc-tag calc-head">calculated</span></th><th scope="col" class="num">Share</th>${bta ? `<th scope="col" class="bta-cell-h">${esc(say(SENT('bta_bar_head'), { year: bta.year }))}<span class="calc-tag calc-head">calculated</span></th>` : ''}</tr></thead><tbody>${totRow}${rows}</tbody></table></div>${note}</section>`;
  }
  function drawPie(title, groups) {
    const cv = $(`pie-${slug(title)}`);
    if (!cv || !window.Chart) return;
    const th = chartTheme(), total = groups.reduce((t, g) => t + Math.max(0, g.total), 0);
    // Slices beyond the first seven fold into one grey "other" slice; the legend still lists every item.
    const shown = groups.slice(0, PIE_SLICES), rest = groups.slice(PIE_SLICES);
    const data = shown.map((g) => ({ label: g.label, v: Math.max(0, g.total), c: g.color }));
    if (rest.length) data.push({ label: `All other (${rest.length})`, v: rest.reduce((t, g) => t + Math.max(0, g.total), 0), c: OTHER_COLOR });
    charts.push(new Chart(cv, {
      type: 'pie',
      data: { labels: data.map((d) => d.label), datasets: [{ data: data.map((d) => d.v), backgroundColor: data.map((d) => d.c), borderColor: SURFACE, borderWidth: 2 }] },
      options: { responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => `${c.label}: ${money(c.raw)} (${((c.raw / total) * 100).toFixed(1)}%)` } } } },
    }));
  }

  function categoryGroups(selRows, cmpRows) {
    const by = (l) => aggregate(l, (r) => r.cat, (r) => D.categories[r.cat]);
    const s = by(selRows), c = by(cmpRows);
    return [...new Set([...s.keys(), ...c.keys()])].map((i) => ({ idx: i, label: D.categories[i], total: s.get(i)?.total || 0, cmpTotal: c.get(i)?.total || 0, color: catColor(i), d: s.get(i)?.d, p: s.get(i)?.p, cd: c.get(i)?.d, cp: c.get(i)?.p }))
      .sort((a, b) => b.total - a.total || b.cmpTotal - a.cmpTotal);
  }

  let cmpTab = 'vs'; // Compare panel: "vs" (this year against the comparison) or "time" (totals by year)
  const crumbsHTML = (items) => `<nav class="crumbs" aria-label="Breadcrumb"><ol>${items.map((c, i) => (c.href
    ? `<li><a href="${esc(c.href)}">${esc(c.label)}</a></li>`
    : `<li aria-current="page">${esc(c.label)}</li>`)).join('')}</ol></nav>`;
  /* In-page links: the page's own address with data-scroll (the click handler scrolls), not href="#id". */
  const selfHref = () => location.pathname + location.search;
  const jumpNav = (items) => `<nav class="jump" aria-label="On this page"><ul>${items.map(([id, label]) => `<li><a href="${esc(selfHref())}" data-scroll="${id}">${esc(label)}</a></li>`).join('')}</ul></nav>`;

  /* ---------- Staff: budgeted positions and salary spending by year ----------
     Positions come from each book's staffing schedule (staffing.json). The city publishes budgeted positions only,
     never actual headcount, so every year is "budgeted"; the newest book prints Proposed and Revised schedules.
     Salaries are the "Salaries & Wages" budget lines (salaries, overtime, temporary wages) and follow the site's
     one-figure-per-year rule: Actual, Projected, then Proposed and Revised, then the city's projections (muted). Positions are placed in org-chart
     bureaus by org code (O.codes), the same way as the budget lines. */
  let ST = null;
  // Staff charts: staffPts maps a row id ('scope', 'u<unit>' or 'd<dept>' for positions, 's<unit>' for a bureau's salaries) to
  // { name, pts, money }, filled while the Staff HTML is built and read by mountStaff(); staffChart is the one open bureau or
  // department chart in the Staff section, kept apart from the page's charts.
  let staffPts = new Map(), staffChart = null, staffPies = []; // staffPies: [canvas id, items, number format] for the side pies the Staff HTML laid out
  function closeStaffChart() { if (staffChart) { staffChart.destroy(); staffChart = null; } }
  function closeInlineRows(sec) {
    sec.querySelectorAll('tr.li-hist').forEach((r) => r.remove());
    sec.querySelectorAll('.li-toggle[aria-expanded="true"], .staff-toggle[aria-expanded="true"]').forEach((x) => x.setAttribute('aria-expanded', 'false'));
  }
  // A Staff history opens in a row under the clicked name, like a line item's history.
  function openInlineRow(btn, id, inner) {
    const tr = btn.closest('tr');
    tr.insertAdjacentHTML('afterend', `<tr class="li-hist" id="${id}"><td colspan="${tr.cells.length}">${inner}</td></tr>`);
    btn.setAttribute('aria-controls', id);
    btn.setAttribute('aria-expanded', 'true');
    return tr.nextElementSibling;
  }
  const staffCols = () => ST.books.map((b) => ({ k: `${b.year}|${b.measure}`, label: b.measure === 'budgeted' ? yl(b.year) : `${yl(b.year)} ${LABEL[b.measure]}`, b }));
  // One point per schedule for trendChart: 2022–2026 Budgeted (the line), the newest year's Proposed and Revised (the marks).
  const staffPoints = (pcols, cellOf) => pcols.map((c) => { const cell = cellOf(c.k); return { y: c.b.year, m: c.b.measure, v: cell ? cell.n : null, t: cell || null }; });
  // Which staffing schedule a series key stands for: the newest year's Revised and Proposed are their own schedules; any other
  // figure (Actual, Projected, Budget, Adopted, Amended) is that year's budgeted positions; null when the books print none.
  function posSched(k) {
    if (!k || !ST) return null;
    const { y, m } = parseKey(k), newest = Math.max(...ST.books.map((b) => b.year));
    const want = y === newest && (m === 'revised' || m === 'proposed') ? m : 'budgeted';
    const b = ST.books.find((x) => x.year === y && x.measure === want);
    return b ? `${b.year}|${b.measure}` : null;
  }
  const noSched = (k) => `<span class="missing" title="No staffing schedule for ${esc(seriesLabel(k))}">—</span>`;
  // One Staff ledger, the Income Sources format: Name | comparison | selected | Change | Share, with a side pie keyed by the rows.
  // o: { aria, head, rows: [{ id (toggle id or ''), label, name, sel, cmp, selHtml, cmpHtml }], selOk, cmpOk, fmt, all: { sel, cmp, selHtml, cmpHtml } | null,
  //      pieId, pieCaption } — sel/cmp are numbers (null: no figure); selOk/cmpOk: the figure exists at all (positions: a schedule exists).
  function staffLedger(o) {
    const sk = key(S.y, S.m), multi = o.rows.length > 1;
    if (!o.rows.length) return `<p class="panel-note">The books print no staffing schedule for ${esc(seriesLabel(sk))}${S.c ? ` or ${esc(seriesLabel(S.c))}` : ''}, so there is nothing to compare.</p>`;
    const items = o.rows.map((r) => ({ label: r.label, v: r.sel || 0, pick: r.id || undefined }));
    const pie = o.selOk && multi ? sidePieHTML(o.pieId, o.pieCaption, items) : '';
    if (pie) staffPies.push([o.pieId, items, o.fmt === fmtN ? fmtN : money]);
    const base = o.all && o.all.sel != null ? o.all.sel : items.reduce((t, x) => t + Math.max(0, x.v), 0);
    const shareCell = (sh) => (sh == null ? '' : `<span class="share-bar" aria-hidden="true"><i style="width:${sh.toFixed(1)}%"></i></span><span class="share-n">${sh > 0 && sh < 0.1 ? '<0.1' : sh.toFixed(1)}%</span>`);
    const chg = (sel, cmp) => (S.c && o.selOk && o.cmpOk ? deltaHTML(sel - cmp, cmp, o.fmt) : '');
    const head = `<tr><th scope="col">${esc(o.head)}</th>${S.c ? `<th scope="col" class="num hide-sm">${esc(seriesLabel(S.c))}</th>` : ''}<th scope="col" class="num">${esc(seriesLabel(sk))}</th>${S.c ? '<th scope="col" class="num">Change</th>' : ''}${multi ? '<th scope="col" class="num hide-sm">Share</th>' : ''}</tr>`;
    const body = o.rows.map((r, i) => {
      // A row with its own page (a department on Home, a bureau on a department page) works like the money ledger: the
      // name is a link, the whole row opens the page, and the year-by-year history has its own chevron before the name.
      const go = r.href && multi && r.id;
      const nm = go ? `<a href="${esc(r.href)}">${esc(r.label)}</a>`
        : multi && r.id ? `<button type="button" class="li-toggle staff-toggle" data-st="${r.id}" aria-expanded="false">${esc(r.label)}</button>` : r.name;
      const tog = go ? `<button type="button" class="hist-toggle staff-toggle" data-st="${r.id}" aria-expanded="false"><span class="sr-only">Show ${esc(r.label)} year by year</span></button>` : '';
      const sh = o.selOk && base > 0 ? (Math.max(0, r.sel || 0) / base) * 100 : null;
      return `<tr${go ? ` data-go="${esc(r.href)}"` : ''}><th scope="row"${go ? ' class="has-hist"' : ''}>${tog}${pie ? `<span class="keyed">${pieKey(i)}${nm}</span>` : nm}</th>${S.c ? `<td class="num hide-sm">${r.cmpHtml}</td>` : ''}<td class="num">${r.selHtml}</td>${S.c ? `<td class="num">${chg(r.sel || 0, r.cmp || 0)}</td>` : ''}${multi ? `<td class="num share-cell hide-sm">${shareCell(sh)}</td>` : ''}</tr>`;
    }).join('');
    const a = o.all;
    const foot = multi && a ? `<tfoot><tr><th scope="row">${esc(a.label || 'All')}</th>${S.c ? `<td class="num hide-sm">${a.cmpHtml}</td>` : ''}<td class="num">${a.selHtml}</td>${S.c ? `<td class="num">${chg(a.sel || 0, a.cmp || 0)}</td>` : ''}<td class="num hide-sm">${o.selOk && a.sel ? '100%' : ''}</td></tr></tfoot>` : '';
    return `${pie ? '<div class="with-pie">' : ''}<div class="table-scroll"><table class="table ledger" aria-label="${esc(o.aria)}"><thead>${head}</thead><tbody>${body}</tbody>${foot}</table></div>${pie ? `${pie}</div>` : ''}`
      + (!o.selOk ? `<p class="panel-note">The books print no staffing schedule for ${esc(seriesLabel(sk))}, so there is no figure or share to show for it.</p>` : '');
  }
  // The unfolded chart and values for one row (or the page's total when `id` is given, for the always-open chart).
  function staffHistoryHTML(name, pts, id = '') {
    const link = (p) => (p.t && p.t.d != null && p.t.d >= 0 ? `<a class="src" href="${pdfHref(p.t.d, p.t.p)}" target="_blank" rel="noopener" title="View in budget book">${fmtN(p.v)}</a>` : fmtN(p.v));
    const rowsHtml = pts.map((p) => `<tr><th scope="row">${yl(p.y)}</th><td>${LABEL[p.m]}</td><td class="num">${p.v != null ? link(p) : '—'}</td></tr>`).join('');
    const pv = pts.find((p) => p.m === 'proposed' && p.v != null), rv = pts.find((p) => p.m === 'revised' && p.v != null);
    const revision = pv && rv && pv.v !== rv.v ? `<p class="trend-revision">${yl(rv.y)}: Proposed ${fmtN(pv.v)} → Revised ${fmtN(rv.v)} positions</p>` : '';
    return `<div class="li-hist-body" role="group" aria-label="Budgeted positions, ${esc(name)}">
      ${trendLegend(pts)}${revision}
      <div class="chart-box short"><canvas${id ? ` id="${id}"` : ''} role="img" aria-label="Budgeted positions, ${esc(name)}, ${yl(pts[0].y)} to ${yl(pts[pts.length - 1].y)}. Solid line: budgeted. Hollow diamond: proposed. Solid dot: revised. The table below has the values."></canvas></div>
      <p class="trend-axis"></p>
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table"><thead><tr><th scope="col">Year</th><th scope="col">Figure</th><th scope="col" class="num">Positions</th></tr></thead><tbody>${rowsHtml}</tbody></table></div></details></div>`;
  }
  // A bureau's Salaries and wages by year, unfolded under the salaries table: the same chart and values as a line item's history.
  function salHistoryHTML(name, pts, what = 'Salaries and wages') {
    const rowsHtml = pts.map((p) => `<tr${p.m === 'projection' ? ' class="proj-row"' : ''}><th scope="row">${yl(p.y)}</th><td>${LABEL[p.m]}</td><td class="num">${p.t ? ('calc' in p.t ? fig(p.t, { text: money(p.v) }) : src(money(p.v), p.t.k, p.t.d, p.t.p)) : '—'}</td></tr>`).join('');
    return `<div class="li-hist-body" role="group" aria-label="${esc(what)}, ${esc(name)}">
      ${trendLegend(pts)}
      <div class="chart-box short"><canvas role="img" aria-label="${esc(what)}, ${esc(name)}, by year, ${yl(pts[0].y)} to ${yl(pts[pts.length - 1].y)}. Solid line: actual. Dashed line: projected. Hollow diamond: proposed. Solid dot: revised. The table below has the values."></canvas></div>
      <p class="trend-axis"></p>
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table"><thead><tr><th scope="col">Year</th><th scope="col">Figure</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${rowsHtml}</tbody></table></div></details></div>`;
  }
  // After a page with a Staff section is drawn: the always-open chart, then the bureau or department toggles. A toggle opens its
  // chart in the box its aria-controls names (under the positions or the salaries table); one chart is open in the section at a time.
  function mountStaff() {
    const sec = $('sec-staff');
    if (!sec) return;
    const cv = $('staff-chart'), sc = staffPts.get('scope');
    if (cv && sc && window.Chart) charts.push(trendChart(cv, sc.pts, cv.closest('.li-hist-body').querySelector('.trend-axis'), true));
    staffPies.forEach(([id, items, f]) => {
      drawSidePie(id, items, f);
      piePick[id] = (st) => { // a pie slice: toggle that row's history, and bring it into view when it opens
        const b = sec.querySelector(`.staff-toggle[data-st="${st}"]`);
        if (!b) return;
        b.click();
        const row = $(`st-row-${st}`);
        if (row) row.scrollIntoView({ block: 'nearest', behavior: reduceMotion() ? 'auto' : 'smooth' });
      };
    });
    sec.querySelectorAll('.staff-toggle').forEach((b) => b.addEventListener('click', () => {
      const wasOpen = b.getAttribute('aria-expanded') === 'true';
      closeStaffChart();
      closeInlineRows(sec);
      if (wasOpen) return;
      const h = staffPts.get(b.dataset.st);
      if (!h || !h.pts.some((p) => p.v != null)) return;
      const box = openInlineRow(b, `st-row-${b.dataset.st}`, h.money ? salHistoryHTML(h.name, h.pts) : staffHistoryHTML(h.name, h.pts));
      if (window.Chart) staffChart = trendChart(box.querySelector('canvas'), h.pts, box.querySelector('.trend-axis'), !h.money);
    }));
  }
  function staffHTML(scope) {
    staffPts = new Map(); staffPies = [];
    if (!ST || S.k === 'revenue') return '';
    const inScope = (u) => (scope.unit != null ? u === scope.unit : O.units[u].dept === scope.dept);
    const fsel = scope.unit == null && S.f ? S.f : null; // a bureau page shows all of its funds, as elsewhere
    // Positions: unit -> column -> { n, d, p }
    const pcols = staffCols();
    const pos = new Map();
    for (const c of pcols) {
      const d = D.docs.indexOf(c.b.doc);
      for (const x of c.b.positions) {
        const u = O.codes[x[2]];
        if (u == null || !inScope(u) || (fsel && ST.units[x[0]][0] !== fsel)) continue;
        if (!pos.has(u)) pos.set(u, new Map());
        const cell = pos.get(u).get(c.k) || { n: 0, d, p: x[6] };
        cell.n += x[4]; cell.p = Math.min(cell.p, x[6]);
        pos.get(u).set(c.k, cell);
      }
    }
    // Salaries & wages: unit -> series key -> { v, d, p }
    const cat = D.categories.indexOf('Salaries & Wages');
    const scols = [];
    for (const y of years().slice().sort((a, b) => a - b)) for (const m of ORDER) if (series(key(y, m))) scols.push(key(y, m));
    for (const y of projectionYears()) scols.push(key(y, 'projection')); // the city's projections, after the newest year
    const sal = new Map();
    const sk = key(S.y, S.m), shown = [...new Set([...scols, sk, ...(S.c ? [S.c] : [])])]; // the table shows the selected and comparison figures; the history unfolds every year
    for (const k of shown) {
      for (const r of scoped(k, { ...scope, kind: 'expense' })) {
        if (r.cat !== cat || !inScope(r.unit)) continue;
        if (!sal.has(r.unit)) sal.set(r.unit, new Map());
        const cell = sal.get(r.unit).get(k) || { v: 0, d: r.d, p: r.p };
        cell.v += r.v; if (r.d === cell.d && r.p < cell.p) cell.p = r.p;
        sal.get(r.unit).set(k, cell);
      }
    }
    const ids = [...new Set([...pos.keys(), ...sal.keys()])];
    if (!ids.length) return '';
    const last = pcols[pcols.length - 1]?.k;
    ids.sort((a, b) => (pos.get(b)?.get(last)?.n || 0) - (pos.get(a)?.get(last)?.n || 0) || (O.units[a].name < O.units[b].name ? -1 : 1));
    const multi = scope.unit == null && ids.length > 1;
    const rowHead = (u) => (scope.unit == null && O.departments[O.units[u].dept].bureaus ? `<a href="${esc(unitHash(u))}">${esc(unitLabel(u, 'expense'))}</a>` : esc(unitLabel(u, 'expense')));
    const pdfLink = (text, d, p) => (d >= 0 && d != null ? `<a class="src" href="${pdfHref(d, p)}" target="_blank" rel="noopener" title="View in budget book">${text}</a>` : text);
    const sumCol = (m, k, f) => { let t = 0, any = false; for (const u of ids) { const c = m.get(u)?.get(k); if (c) { t += f(c); any = true; } } return any ? t : null; };
    // Chart points: each bureau with positions, and the page's total (the same sum as the table's All row).
    for (const u of pos.keys()) staffPts.set(`u${u}`, { name: unitLabel(u, 'expense'), pts: staffPoints(pcols, (k) => pos.get(u).get(k)) });
    const scopeName = scope.unit != null ? unitLabel(scope.unit, 'expense') : O.departments[scope.dept].name;
    if (pos.size) staffPts.set('scope', { name: scopeName, pts: staffPoints(pcols, (k) => { const t = sumCol(pos, k, (c) => c.n); return t == null ? null : { n: t }; }) });
    for (const u of sal.keys()) staffPts.set(`s${u}`, { name: unitLabel(u, 'expense'), money: true, pts: scols.map((k) => { const c = sal.get(u).get(k), { y, m } = parseKey(k); return { y, m, v: c ? c.v : null, t: c ? { k, d: c.d, p: c.p } : null }; }) });
    // Ledgers: the selected and comparison figures, change and share (like Income Sources). Positions come from the staffing
    // schedule each series key stands for; salaries are budget lines and use the series keys directly.
    const csch = S.c ? posSched(S.c) : null, sch = posSched(sk);
    const posOf = (u, k) => (k ? pos.get(u)?.get(k) : undefined), salOf = (u, k) => sal.get(u)?.get(k);
    const pdfN = (c) => pdfLink(fmtN(c.n), c.d, c.p);
    const dash = '<span class="missing" title="Not in this year\'s schedule">—</span>';
    const none = '<span class="missing">No figures</span>';
    const posCell = (u, k, sc) => (!sc ? noSched(k) : posOf(u, sc) ? pdfN(posOf(u, sc)) : dash);
    const salCell = (u, k) => (salOf(u, k) ? src(money(salOf(u, k).v), k, salOf(u, k).d, salOf(u, k).p) : none);
    const byName = (a, b) => (O.units[a].name < O.units[b].name ? -1 : 1);
    const posIds = ids.filter((u) => posOf(u, sch) || posOf(u, csch))
      .sort((a, b) => (posOf(b, sch)?.n || 0) - (posOf(a, sch)?.n || 0) || (posOf(b, csch)?.n || 0) - (posOf(a, csch)?.n || 0) || byName(a, b));
    const salIds = ids.filter((u) => salOf(u, sk) || (S.c && salOf(u, S.c)))
      .sort((a, b) => (salOf(b, sk)?.v || 0) - (salOf(a, sk)?.v || 0) || (salOf(b, S.c)?.v || 0) - (salOf(a, S.c)?.v || 0) || byName(a, b));
    const unitRow = (u, pre, sel, cmp, selHtml, cmpHtml) => ({ id: `${pre}${u}`, label: unitLabel(u, 'expense'), name: rowHead(u), sel, cmp, selHtml, cmpHtml,
      href: scope.unit == null && O.departments[O.units[u].dept].bureaus ? unitHash(u) : null });
    const pTot = (k) => (k ? sumCol(pos, k, (c) => c.n) : null), sTot = (k) => sumCol(sal, k, (c) => c.v);
    const posTable = posIds.length ? staffLedger({
      aria: 'Budgeted positions by bureau', head: 'Bureau', pieId: 'pie-st-pos', fmt: fmtN, selOk: !!sch, cmpOk: !!csch,
      pieCaption: `Share of ${seriesLabel(sk)} positions by bureau`,
      rows: posIds.map((u) => unitRow(u, 'u', posOf(u, sch)?.n ?? null, posOf(u, csch)?.n ?? null, posCell(u, sk, sch), S.c ? posCell(u, S.c, csch) : '')),
      all: multi ? { sel: pTot(sch), cmp: pTot(csch), selHtml: pTot(sch) == null ? noSched(sk) : fmtN(pTot(sch)), cmpHtml: S.c ? (pTot(csch) == null ? noSched(S.c) : fmtN(pTot(csch))) : '' } : null,
    }) : '';
    const salTable = salIds.length ? staffLedger({
      aria: 'Salaries and wages by bureau', head: 'Bureau', pieId: 'pie-st-sal', fmt: mny, selOk: true, cmpOk: true,
      pieCaption: `Share of ${seriesLabel(sk)} salaries and wages by bureau`,
      rows: salIds.map((u) => unitRow(u, 's', salOf(u, sk)?.v ?? null, salOf(u, S.c)?.v ?? null, salCell(u, sk), S.c ? salCell(u, S.c) : '')),
      all: multi ? { sel: sTot(sk), cmp: S.c ? sTot(S.c) : null, selHtml: sTot(sk) == null ? none : money(sTot(sk)), cmpHtml: S.c ? (sTot(S.c) == null ? none : money(sTot(S.c))) : '' } : null,
    }) : '';
    const where = fsel ? ` in the ${esc(fsel)}` : '';
    return `<section class="panel" id="sec-staff" tabindex="-1" aria-labelledby="st-t"><h2 class="panel-title" id="st-t">Staff</h2>
      <h3 class="wc-h3">Budgeted positions${where}</h3>
      ${staffPts.has('scope') ? staffHistoryHTML(scopeName, staffPts.get('scope').pts, 'staff-chart') : ''}
      ${multi && posIds.length > 1 ? '<p class="hint li-hint">Select a bureau to open its page. Select the arrow beside it to see its positions year by year.</p>' : ''}
      ${posTable}
      <p class="panel-note after">From each year's staffing schedule. The city publishes budgeted positions, not how many people were actually employed. A fraction is a position shared with other bureaus or funds. For an Actual or Projected year, the figure is that year's budgeted positions. The books print no actual headcount. Counts open the schedule page in the budget book.</p>
      <h3 class="wc-h3">Salaries and wages${where}</h3>
      ${multi && salIds.length > 1 ? '<p class="hint li-hint">Select a bureau to open its page. Select the arrow beside it to see its salaries and wages year by year.</p>' : ''}
      ${salTable}
      <p class="panel-note after">These are the “Salaries &amp; Wages” budget lines: salaries, overtime and temporary wages. Benefits are separate. Figures are Actual through ${yl(D.newest_year - 2)}, Projected for ${yl(D.newest_year - 1)}, Proposed and Revised for ${yl(D.newest_year)}${projectionYears().length ? `, then the city's projections for ${projectionYears().join(' and ')}` : ''}.</p></section>`;
  }
  /* Home page Staff panel: budgeted positions by department and year, city-wide (or in the selected fund), with a chart
     of the total and a toggle on each department. Positions whose account number in that year's book matches no office
     on the current organizational chart are shown on their own row, so the total is every position in the schedules. */
  function homeStaffHTML() {
    staffPts = new Map(); staffPies = [];
    if (!ST || !has('staffing') || S.k === 'revenue') return '';
    const pcols = staffCols(), pos = new Map(), off = new Map();
    for (const c of pcols) {
      for (const x of c.b.positions) {
        if (S.f && ST.units[x[0]][0] !== S.f) continue;
        const u = O.codes[x[2]];
        if (u == null) { off.set(c.k, { n: (off.get(c.k)?.n || 0) + x[4] }); continue; }
        const dp = O.units[u].dept;
        if (!pos.has(dp)) pos.set(dp, new Map());
        const cell = pos.get(dp).get(c.k) || { n: 0 };
        cell.n += x[4];
        pos.get(dp).set(c.k, cell);
      }
    }
    if (!pos.size) return '';
    const sk = key(S.y, S.m), sch = posSched(sk), csch = S.c ? posSched(S.c) : null;
    const nOf = (d, k) => (k ? pos.get(d).get(k)?.n : undefined);
    const total = (k) => { if (!k) return null; let t = 0, any = false; for (const d of pos.keys()) { const c = pos.get(d).get(k); if (c) { t += c.n; any = true; } } if (off.get(k)) { t += off.get(k).n; any = true; } return any ? { n: t } : null; };
    const ids = [...pos.keys()].filter((d) => nOf(d, sch) != null || nOf(d, csch) != null)
      .sort((a, b) => (nOf(b, sch) || 0) - (nOf(a, sch) || 0) || (nOf(b, csch) || 0) - (nOf(a, csch) || 0) || (O.departments[a].name < O.departments[b].name ? -1 : 1));
    for (const d of pos.keys()) staffPts.set(`d${d}`, { name: O.departments[d].name, pts: staffPoints(pcols, (k) => pos.get(d).get(k)) });
    const scopeName = S.f ? fn(S.f) : CFG.short;
    staffPts.set('scope', { name: scopeName, pts: staffPoints(pcols, (k) => total(k)) });
    const dash = '<span class="missing" title="Not in this year\'s schedule">—</span>';
    const pcell = (n, k, sc) => (!sc ? noSched(k) : n == null ? dash : fmtN(n));
    const rows = ids.map((d) => ({ id: `d${d}`, label: O.departments[d].name, name: esc(O.departments[d].name), href: deptHash(d), sel: nOf(d, sch) ?? null, cmp: nOf(d, csch) ?? null, selHtml: pcell(nOf(d, sch), sk, sch), cmpHtml: S.c ? pcell(nOf(d, csch), S.c, csch) : '' }));
    const offSel = sch ? off.get(sch)?.n : undefined, offCmp = csch ? off.get(csch)?.n : undefined;
    if (offSel != null || offCmp != null) rows.push({ id: '', label: 'Not placed in a department', name: 'Not placed in a department', sel: offSel ?? null, cmp: offCmp ?? null, selHtml: pcell(offSel, sk, sch), cmpHtml: S.c ? pcell(offCmp, S.c, csch) : '' });
    const tS = total(sch), tC = total(csch);
    // The All row adds every class the schedules mark; where that includes part-time, the row says so (the Overview's
    // positions tile counts full-time only). The totals are this site's sums, linked to what calculated means.
    const hasPT = (k) => !!k && pcols.some((c) => c.k === k && c.b.positions.some((x) => x[1] === 'PT' && x[4] && (!S.f || ST.units[x[0]][0] === S.f)));
    const tCell = (t, k) => (t ? calcLink(fmtN(t.n)) : noSched(k));
    const table = staffLedger({
      aria: 'Budgeted positions by department', head: 'Department', pieId: 'pie-st-home', fmt: fmtN, selOk: !!sch, cmpOk: !!csch,
      pieCaption: `Share of ${seriesLabel(sk)} positions by department`, rows,
      all: { label: hasPT(sch) || hasPT(csch) ? 'All, full- and part-time' : 'All', sel: tS ? tS.n : null, cmp: tC ? tC.n : null, selHtml: tCell(tS, sk), cmpHtml: S.c ? tCell(tC, S.c) : '' },
    });
    const where = S.f ? ` in the ${esc(fn(S.f))}` : '';
    return `<section class="panel" id="sec-staff" tabindex="-1" aria-labelledby="st-t"><h2 class="panel-title" id="st-t">Staff</h2>
      <h3 class="wc-h3">Budgeted positions${where}</h3>
      ${staffHistoryHTML(scopeName, staffPts.get('scope').pts, 'staff-chart')}
      ${rows.length > 1 ? '<p class="hint li-hint">Select a department to open its page. Select the arrow beside it to see its positions year by year.</p>' : ''}
      ${table}
      <p class="panel-note after">From each year's staffing schedule. The city publishes budgeted positions, not how many people were actually employed. Every year groups departments by the ${CFG.org_as_of} org chart. A fraction is a position shared with other bureaus or funds. For an Actual or Projected year, the figure is that year's budgeted positions. The books print no actual headcount. The totals are this site's sums of the schedules' lines.</p>
      ${off.size ? `<p class="panel-note">“Not placed in a department”: positions in that year\'s book whose account number matches no office on the ${CFG.org_as_of} org chart.</p>` : ''}
      <p class="panel-note">Where a book's schedule pages are missing or printed twice, the note is under <a href="${eh('about?s=about-issues')}">Known problems in the source books</a>.</p>${rolesLinkHTML()}</section>`;
  }
  /* The Overview's one Staff slot. A government can hold more than one staff source, so the order is explicit rather
     than an `||` chain of builders that each decide for themselves: its budgeted-positions staffing schedule (the City's
     detail pages hook), then the staff counts module (the County's), then the roles page's small section (the School
     District's). Exactly one renders; each builder checks its own manifest feature besides. */
  function overviewStaffHTML() {
    if (has('staffing')) return homeStaffHTML();
    if (has('staff_counts')) return staffCountsHTML();
    if (has('roles')) return rolesStaffHTML();
    return '';
  }


  /* ---------- Income Sources: income by source, year by year (home page, Income view) ----------
     A line's source: the name data/income_sources.csv gives its account (budget.json `income_sources`: the taxes one by one,
     grants and reimbursements); else the book's own name for the group a charge line sits in, or the kind's words for a
     charge where the book prints no group name (kinds/<kind>.yaml text.charges_source_name); else the group the book prints
     it under (the bureau). Draws and transfers are not income and never appear. The rows are the same lines the home
     page's total uses (scoped()), so the All row is that total for every column. */
  let srcPts = new Map(), srcChart = null;
  function closeSrcChart() { if (srcChart) { srcChart.destroy(); srcChart = null; } }
  // The books print their own name over the group a line sits in, and rename that group from one edition to the next
  // ("Charges County Agencies", "Charges to County Agencies"): the site shows the newest edition's name, matched on the
  // group's words, so a government keeps its own words for what it prints.
  const groupWords = (s) => s.toLowerCase().replace(/&/g, 'and').replace(/\bto\b/g, ' ')
    .replace(/[^a-z0-9]+/g, ' ').trim().replace(/s$/, '');
  let bookGroupNames = null;
  function bookGroupName(bureau) {
    if (!bookGroupNames) {
      bookGroupNames = new Map(); // the group's words -> the newest printed spelling
      for (const x of D.printed || []) {
        if (x.level !== 'account_group' || x.kind !== 'revenue' || !x.name) continue;
        const ys = Object.keys(x.values || {}).map((k) => parseKey(k).y), y = ys.length ? Math.max(...ys) : 0;
        const o = bookGroupNames.get(groupWords(x.name));
        if (!o || y > o.y) bookGroupNames.set(groupWords(x.name), { name: x.name, y });
      }
    }
    const n = bookGroupNames.get(groupWords(D.bureaus[bureau]));
    return n ? n.name : '';
  }
  function sourceOf(r) {
    const IS = D.income_sources, n = IS && IS.a ? IS.a[r.ai] : null;
    if (n != null) return IS.names[n];
    if (nonIncome(r.ai) === 'charge') return bookGroupName(r.bureau) || SENT('charges_source_name', plainName(D.bureaus[r.bureau]));
    return plainName(D.bureaus[r.bureau]);
  }
  // The books rename a group from year to year ("Water Revenues", "Water Revenue"; "&" and "and"; a hyphen added): one row for them.
  const sourceKey = (s) => s.toLowerCase().replace(/&/g, 'and').replace(/[^a-z0-9]+/g, ' ').trim().replace(/s$/, '');
  /* Every income source's year-by-year figures, in one place: the Income Sources table's rows and the
     Overview's income chevrons read this, so a row's figure and the history under it are one computation,
     never a second one. A book year groups the series' revenue lines by the same sourceOf()/sourceKey()
     incomeGroups() groups them by — a line's source in every year is the one it has in the newest budget
     that prints it — and totals each source the way the table does: the printed total where the book prints
     one for exactly its lines, the line itself where it is one, else this site's sum. A year its reports
     print only at department level has no series to group: its points are the reports' own account groups
     (thinIncomeHist), keyed by the group's words. It reads budget.json and the Fund selector directly —
     never the Income Sources panel's markup — so it works with that panel off the page, which it is about
     to be. */
  function incomeSourcePoints() {
    if (D.granularity && D.granularity[key(S.y, S.m)] === 'department') {
      // A department-level year: the reports' own account groups, as the thin Income Sources table reads them.
      const pts = new Map();
      for (const [nk, h] of thinIncomeHist()) pts.set(nk, { name: h.name, money: true, pts: [...h.pts.values()].sort((a, b) => a.y - b.y) });
      return { thin: true, scols: [], bySrc: new Map(), label: new Map(), totals: new Map(), pts };
    }
    const scols = [];
    for (const y of years().slice().sort((a, b) => a - b)) for (const m of ORDER) if (series(key(y, m))) scols.push(key(y, m));
    for (const y of projectionYears()) scols.push(key(y, 'projection')); // the city's projections, after the newest year
    const bySrc = new Map(), totals = new Map(), label = new Map();
    // A line's source in every year is the one it has in the newest budget that prints it (same account, same fund): the books
    // rename their groups over the years ("Public Safety Revenues" became "Public Safety - Police Fees") and the projections
    // book prints one group, "Revenue", so grouping each year by its own printed name would break a source's trend.
    const newestSrc = new Map();
    for (const k of scols) if (!isProjKey(k)) for (const r of rows(k)) if (isIncome(r)) newestSrc.set(`${r.code}|${r.fund}`, sourceOf(r));
    const sk = key(S.y, S.m); // the selected figure and the comparison figure: the two the table shows (the history unfolds every year)
    for (const k of [...new Set([...scols, sk, ...(S.c ? [S.c] : [])])]) {
      const list = scoped(k, mergedHome() ? { kind: 'revenue' } : {});
      // The All row is the income total at the top of the page: the primary fund's printed Revenues where its book prints one.
      if (list.length) totals.set(k, printedIncome(totalOf(list, k), k, S.f ? D.funds.indexOf(S.f) : -1));
      const groups = new Map();
      for (const r of list) {
        const s = newestSrc.get(`${r.code}|${r.fund}`) || sourceOf(r);
        const g = sourceKey(s);
        if (!label.has(g)) label.set(g, s);
        if (!groups.has(g)) groups.set(g, []);
        groups.get(g).push(r);
      }
      for (const [s, l] of groups) {
        if (!bySrc.has(s)) bySrc.set(s, new Map());
        // A source's figure: the printed total where the book prints one for exactly its lines, the line itself where it
        // is one line, else this site's sum (calculated, linked to what that means; each line keeps its page).
        const t = totalOf(l, k);
        bySrc.get(s).set(k, { v: t.v, k, d: t.d, p: t.p, t });
      }
    }
    // The year-by-year points: the chart's and the Income Sources fold's, keyed by the source.
    const pts = new Map();
    for (const [s, cells] of bySrc) pts.set(s, { name: label.get(s), money: true, pts: scols.map((k) => { const c = cells.get(k), { y, m } = parseKey(k); return { y, m, v: c ? c.v : null, t: c ? c.t : null }; }) });
    return { thin: false, scols, bySrc, label, totals, pts };
  }
  function incomeSourcesHTML() {
    srcPts = new Map();
    if ((S.k !== 'revenue' && !mergedHome()) || isReserve()) return '';
    // The year-by-year figures live in the shared function (incomeSourcePoints): the Overview's income
    // chevrons open the same points, by the same keys, with the panel off the page.
    const { bySrc, label, totals, pts } = incomeSourcePoints();
    if (!bySrc.size) return '';
    const sk = key(S.y, S.m); // the selected figure and the comparison figure: the two the table shows (the history unfolds every year)
    const notes = new Map();
    // Same columns as the line items and the Departments ledger: comparison, selected figure, signed change, share. A source with
    // nothing in either shown figure is left out (its history says nothing about this comparison).
    const val = (s, k) => bySrc.get(s).get(k)?.v || 0;
    const names = [...bySrc.keys()].filter((s) => val(s, sk) || (S.c && val(s, S.c))).sort((a, b) => val(b, sk) - val(a, sk) || (label.get(a) < label.get(b) ? -1 : 1));
    if (!names.length) return '';
    const selTotal = totals.get(sk), cmpTotal = S.c ? totals.get(S.c) : null;
    const shareBase = selTotal ? selTotal.v : names.reduce((t, s) => t + Math.max(0, val(s, sk)), 0);
    const multi = names.length > 1;
    names.forEach((s, i) => srcPts.set(`i${i}`, pts.get(s)));
    // A source the books print in one of the two years shown only: the other year is blank (the site's dash for a
    // figure that is not there), never "No figures" — the row has a figure, just not in that year.
    const none = '<span class="missing">—</span>';
    // Side pie: each source's share of the selected figure, the rows are its key; a slice opens that source's history row.
    const pieItems = names.map((s, i) => ({ label: label.get(s), v: val(s, sk), pick: `i${i}` }));
    const pie = sidePieHTML('pie-src', `Share of ${seriesLabel(sk)} income by source`, pieItems);
    if (pie) homePies.push(['pie-src', pieItems]);
    const cell = (s, k) => { const c = bySrc.get(s).get(k); return c ? fig(c.t, { notes, what: label.get(s) }) : none; };
    // The change on the comparison figure: a source with nothing there and something now is new, the reverse has ended;
    // a percentage against nothing would read −100% (or +∞) where nothing fell or rose.
    const change = (s) => {
      const a = S.c ? val(s, S.c) : 0, b = val(s, sk);
      if (!a && b) return '<span class="up">new</span>';
      if (a && !b) return '<span class="down">ended</span>';
      return deltaHTML(b - a, a, mny);
    };
    const head = `<tr><th scope="col">Source</th>${S.c ? `<th scope="col" class="num hide-sm">${esc(seriesLabel(S.c))}</th>` : ''}<th scope="col" class="num">${esc(seriesLabel(sk))}</th>${S.c ? '<th scope="col" class="num">Change</th>' : ''}<th scope="col" class="num hide-sm">Share</th></tr>`;
    const body = names.map((s, i) => {
      const sel = val(s, sk), sh = shareBase > 0 ? (Math.max(0, sel) / shareBase) * 100 : 0;
      const nm = multi ? `<button type="button" class="li-toggle is-toggle" data-is="i${i}" aria-expanded="false">${esc(label.get(s))}</button>` : esc(label.get(s));
      // A source with no figure in the selected year has no share of it: the site's missing mark, not "0.0%", which
      // reads as almost nothing rather than nothing at all. The row keeps its figure in the comparison year and its
      // `ended` change; the pie (drawn from the selected figure) and the history row are unchanged.
      const shr = bySrc.get(s).get(sk) ? `<span class="share-bar" aria-hidden="true"><i style="width:${sh.toFixed(1)}%"></i></span><span class="share-n">${sh > 0 && sh < 0.1 ? '<0.1' : sh.toFixed(1)}%</span>` : none;
      return `<tr><th scope="row">${pie ? `<span class="keyed">${pieKey(i)}${nm}</span>` : nm}</th>${S.c ? `<td class="num hide-sm">${cell(s, S.c)}</td>` : ''}<td class="num">${cell(s, sk)}</td>${S.c ? `<td class="num">${change(s)}</td>` : ''}<td class="num share-cell hide-sm">${shr}</td></tr>`;
    }).join('');
    const ft = (t) => fig(t, { notes, what: 'Income' });
    const foot = `<tr><th scope="row">All</th>${S.c ? `<td class="num hide-sm">${cmpTotal ? ft(cmpTotal) : ''}</td>` : ''}<td class="num">${selTotal ? ft(selTotal) : ''}</td>${S.c ? `<td class="num">${deltaHTML((selTotal?.v || 0) - (cmpTotal?.v || 0), cmpTotal?.v || 0, mny)}</td>` : ''}<td class="num hide-sm">100%</td></tr>`;
    const where = S.f ? ` in the ${esc(fn(S.f))}` : '';
    const allFunds = !S.f;
    // The kind's sentence describes grouping by the printed revenue groups, which is what an unmapped government shows
    // (`income_sources` empty); a government that names its sources gets the account-number sentence, as the City does.
    const srcDefault = `Sources follow the ${bookWord()}s' account numbers. Each tax has its own row. Other lines are grouped as the newest ${bookWord()} that prints them does. A group renamed over the years stays one row.`;
    const srcNote = D.income_sources && D.income_sources.names && D.income_sources.names.length ? srcDefault : SENT('income_sources_note', srcDefault);
    // Borrowing is only named where the government has it: a book that lists money it borrowed (the school form's
    // other financing sources) says so, and every one of them leaves it out of income.
    const borrowed = Object.values(D.not_income || {}).some((c) => c === 'borrowing');
    return `<section class="panel" id="sec-income-sources" tabindex="-1" aria-labelledby="is-t"><h2 class="panel-title" id="is-t">Income Sources</h2>
      ${multi ? '<p class="hint li-hint">Select a source\'s name to see it year by year.</p>' : ''}
      ${pie ? '<div class="with-pie">' : ''}<div class="table-scroll"><table class="table ledger" aria-label="Income by source">
        <thead>${head}</thead><tbody>${body}</tbody><tfoot>${foot}</tfoot></table></div>${pie ? `${pie}</div>` : ''}
      ${gapNotes(notes)}
      <p class="panel-note after">Income${where}, by source. The columns match the line items: the budget year, the year it is compared with, the change and each source's share. ${srcNote} Draws from the ${esc(reserveFund())}${borrowed ? ', borrowing' : ''} and transfers between funds are not income. They are left out.${allFunds ? ' In All funds, charges to other funds are left out too.' : ''} The All row is the income total shown at the top of the page. <a href="${termHref('term-income')}">What counts as income</a></p></section>`;
  }
  // After the page is drawn: a source's name opens its chart and values under the table; one is open at a time.
  function mountIncomeSources() {
    const sec = $('sec-income-sources');
    if (!sec) return;
    piePick['pie-src'] = (id) => { // a pie slice: toggle that source's history row, and bring it into view when it opens
      const b = sec.querySelector(`.is-toggle[data-is="${id}"]`);
      if (!b) return;
      b.click();
      const row = $(`is-row-${id}`);
      if (row) row.scrollIntoView({ block: 'nearest', behavior: reduceMotion() ? 'auto' : 'smooth' });
    };
    sec.querySelectorAll('.is-toggle').forEach((b) => b.addEventListener('click', () => {
      const wasOpen = b.getAttribute('aria-expanded') === 'true';
      closeSrcChart();
      sec.querySelectorAll('tr.li-hist').forEach((r) => r.remove());
      sec.querySelectorAll('.li-toggle[aria-expanded="true"]').forEach((x) => x.setAttribute('aria-expanded', 'false'));
      if (wasOpen) return;
      const h = srcPts.get(b.dataset.is);
      if (!h || !h.pts.some((p) => p.v != null)) return;
      const tr = b.closest('tr'), id = `is-row-${b.dataset.is}`;
      tr.insertAdjacentHTML('afterend', `<tr class="li-hist" id="${id}"><td colspan="${tr.cells.length}">${salHistoryHTML(h.name, h.pts, 'Income')}</td></tr>`);
      b.setAttribute('aria-controls', id);
      b.setAttribute('aria-expanded', 'true');
      const box = tr.nextElementSibling;
      if (window.Chart) srcChart = trendChart(box.querySelector('canvas'), h.pts, box.querySelector('.trend-axis'));
    }));
  }

  const bdWord = () => (S.k === 'revenue' ? 'Revenue' : SENT('department_figure_word', 'Budget')); // "Total Budget" on a City department page; the County's figure is already called Budget
  function entityView({ title, subtitle, selRows, cmpRows, crumbs, bureauList = '', changes = '', scope, about = '', both = null, audit = '' }) {
    const k = key(S.y, S.m), kindWord = bdWord();
    bothPage = !!both;
    // An old link's ?k= chose the side; now it chooses the line table's chip, so the link lands on the same rows.
    const qk = new URLSearchParams(location.search).get('k');
    if (both && (qk === 'revenue' || qk === 'expense')) T.kind = qk;
    // A year printed only at department level (the Revenue and Expense Summary reports): the breakdown and the
    // line items are not in the government's document, and the page says so instead of implying there are none.
    const thin = !!(D.granularity && D.granularity[k] === 'department');
    const ND = SENT('proposed_no_detail', 'The proposed budget does not reveal this information.');
    const notRevealed = (id, label) => `<section class="panel" id="${id}" tabindex="-1" aria-labelledby="${id}-t">`
      + `<h2 class="total-label" id="${id}-t">${esc(label)}</h2><p class="panel-note">${esc(ND)}</p></section>`;
    const selT = totalOf(selRows, k), cmpT = S.c ? totalOf(cmpRows, S.c) : null;
    const total = selT.v, cmpTotal = cmpT ? cmpT.v : 0;
    const notes = new Map(), what = trendWhat(scope);
    const totalLink = fig(selT, { notes, what }), cmpLink = cmpT ? fig(cmpT, { notes, what }) : '';
    const headNotes = gapNotes(notes) + (selT.x ? '' : missingNote(k, { fund: scope.unit == null ? S.f : '', ...scope }));
    const cats = categoryGroups(both ? both.allSel.filter((r) => !isRevenue(r)) : selRows, both && S.c ? both.allCmp.filter((r) => !isRevenue(r)) : cmpRows);
    const withColor = (g, i) => ({ ...g, color: g.color || (i < PIE_SLICES ? PALETTE[i] : OTHER_COLOR) });
    const chg = (a, b) => { const d = a - b, p = pctOf(d, b); return `<span class="${d > 0 ? 'up' : d < 0 ? 'down' : 'flat'}">${money(d)}${p == null ? '' : `<span class="pct"> (${fmtPct(p)})</span>`}</span>`; };

    let html = crumbsHTML(crumbs);
    if (both) {
      // The merged home's header shape, at department scope: both sides, each with its change, and one sentence saying
      // what the year does. A department that collects as well as spends no longer hides half its story behind a switch.
      const what = trendWhat(scope), cmpLbl = S.c ? esc(seriesLabel(S.c)) : '';
      const dSp = both.outCmp ? both.out.v - both.outCmp.v : null, dIn = both.incCmp ? both.inc.v - both.incCmp.v : null;
      const pSp = both.outCmp && both.outCmp.v ? pctOf(dSp, both.outCmp.v) : null, pIn = both.incCmp && both.incCmp.v ? pctOf(dIn, both.incCmp.v) : null;
      const dd = (d, p2) => (d == null || Math.round(d) === 0 || !cmpLbl ? '' : `<span class="mv-delta"><i class="mv-arrow" aria-hidden="true">${d > 0 ? '▲' : '▼'}</i> ${d > 0 ? 'up' : 'down'} ${mny(Math.abs(d))} on ${cmpLbl}${p2 == null ? '' : ` (${fmtPct(Math.abs(p2))})`}<span class="sr-only"> ${d > 0 ? 'higher' : 'lower'}</span></span>`);
      const clause = (d, p2, noun) => `${mny(Math.abs(d))}${p2 == null ? '' : ` (${fmtPct(Math.abs(p2))})`} ${d > 0 ? 'more' : 'less'} on ${noun}`;
      const deck = both.outCmp && both.incCmp && dSp != null && Math.round(dSp) !== 0
        ? `In ${esc(seriesLabel(k))}, ${esc(title)} spends ${money(both.out.v)} and takes in ${money(both.inc.v)}. That is ${clause(dSp, pSp, 'spending')} and ${clause(dIn, pIn, 'income')} than in ${cmpLbl}.`
        : '';
      html += `<header class="page-head mv-head"><h1 class="dept-name" id="page-h" tabindex="-1">${esc(title)}</h1>
        <p class="mv-status dept-sub">${subtitle}</p>
        <div class="mv-spread">
          <div class="mv-side"><span class="mv-lbl">Income</span><b class="mv-fig">${fig(both.inc, { notes, what: `${title} income` })}</b>${dd(dIn, pIn)}</div>
          <div class="mv-axis" aria-hidden="true"></div>
          <div class="mv-side mv-right"><span class="mv-lbl">Spending</span><b class="mv-fig mv-out">${fig(both.out, { notes, what: `${title} spending` })}</b>${dd(dSp, pSp)}</div>
        </div>
        ${deck ? `<p class="mv-deck">${deck}</p>` : ''}${headNotes}</header>${about}`;
    } else {
      html += `<header><h1 class="dept-name" id="page-h" tabindex="-1">${esc(title)}</h1>
      <p class="dept-total">Total ${kindWord}: <strong class="figure">${totalLink}</strong></p>${headNotes}${incomeHighlights(k, scope)}<p class="dept-sub">${subtitle}</p></header>${about}`;
    }

    // One Compare panel holds what used to be five: the two totals, the change, the category bars and the totals by year.
    let compare = '';
    if (thin) {
      compare = `<section class="panel compare" id="sec-compare" tabindex="-1" aria-labelledby="cmp-t">`
        + `<h2 class="panel-title" id="cmp-t">Over time</h2><div class="cmp-pane">${trendHTML(scope, '', { bare: true })}</div></section>`;
    }
    if (cats.length && !thin) {
      const vsLabel = S.c ? 'This year vs. comparison' : 'By category';
      const tabBtn = (id, label) => `<button type="button" role="tab" id="cmp-tab-${id}" aria-selected="${cmpTab === id}" aria-controls="cmp-pane-${id}" tabindex="${cmpTab === id ? 0 : -1}" data-pane-tab="${id}">${label}</button>`;
      // With both sides in the header (each figure with its change, then the deck) the two totals and the change are
      // already on screen, so the pane opens on the category bars (critique 2026-12-06: the total was printed four times).
      const stats = both ? '' : `<dl class="cmp-stats">${S.c ? `<div><dt>${esc(seriesLabel(S.c))}</dt><dd>${cmpLink}</dd></div>` : ''}<div><dt>${esc(seriesLabel(k))}</dt><dd>${totalLink}</dd></div>${S.c ? `<div><dt>Change</dt><dd>${chg(total, cmpTotal)}</dd></div>` : ''}</dl>`;
      const table = `<details class="values"><summary>Show as a table</summary><div class="table-scroll"><table class="table tight">
        <thead><tr><th scope="col">Category</th>${S.c ? `<th scope="col" class="num">${esc(seriesLabel(S.c))}<span class="calc-tag calc-head">calculated</span></th>` : ''}<th scope="col" class="num">${esc(seriesLabel(k))}<span class="calc-tag calc-head">calculated</span></th>${S.c ? '<th scope="col" class="num">Change</th>' : ''}</tr></thead>
        <tbody>${cats.map((g) => `<tr><td>${esc(g.label)}</td>${S.c ? `<td class="num">${src(money(g.cmpTotal), S.c, g.cd, g.cp)}</td>` : ''}<td class="num">${src(money(g.total), k, g.d, g.p)}</td>${S.c ? `<td class="num">${chg(g.total, g.cmpTotal)}</td>` : ''}</tr>`).join('')}</tbody></table></div></details>`;
      compare = `<section class="panel compare" id="sec-compare" tabindex="-1" aria-labelledby="cmp-t"><h2 class="panel-title" id="cmp-t">Compare</h2>
        <div class="cmp-tabs" role="tablist" aria-label="Compare view">${tabBtn('vs', vsLabel)}${tabBtn('time', 'Over time')}</div>
        <div class="cmp-pane" id="cmp-pane-vs" role="tabpanel" aria-labelledby="cmp-tab-vs"${cmpTab === 'vs' ? '' : ' hidden'}>${stats}
          <div class="chart-scroll"><div class="chart-box"><canvas id="yoy-chart" role="img" aria-label="${esc(title)} by category, ${esc(S.c ? seriesLabel(S.c) + ' compared with ' : '')}${esc(seriesLabel(k))}"></canvas></div></div>${table}</div>
        <div class="cmp-pane" id="cmp-pane-time" role="tabpanel" aria-labelledby="cmp-tab-time"${cmpTab === 'time' ? '' : ' hidden'}>${trendHTML(scope, '', { bare: true })}</div></section>`;
    }
    const hasChanges = changes.includes('id="sec-changes"'), hasBureaus = bureauList.includes('id="sec-bureaus"');
    const staff = staffHTML(scope);
    // The flow needs parts to list; a bureau page shows both totals and the chips, and nothing below them to split.
    const hasFlow = !!(both && both.items && both.items.length);
    // The standalone report section (owner ruling, 2026-12-18): on the newest year, when that year
    // is later than the report's, it stands in for the fold; on every other year it is ''.
    const btaYear = thin ? '' : btaYearSectionHTML(scope);
    const nav = thin
      ? [hasChanges && ['sec-changes', 'What changed'], hasFlow && ['sec-flow', 'Income and spending'], ['sec-compare', 'Over time']].filter(Boolean)
      : [hasChanges && ['sec-changes', 'What changed'], hasFlow && ['sec-flow', 'Income and spending'], cats.length && ['sec-compare', 'Compare'], hasBureaus && ['sec-bureaus', V('unit_plural')], cats.length && ['sec-categories', both ? 'Spending breakdown' : 'Categories'], btaYear && ['sec-bta-year', SENT('bta_title')], staff && ['sec-staff', 'Staff'], ['sec-lines', 'Line items'], audit && ['sec-audited', 'Audit report']].filter(Boolean);
    html += jumpNav(nav);
    const flow = hasFlow ? `<section class="panel mv-panel" id="sec-flow" tabindex="-1" aria-labelledby="flow-t">${mergedSectionHTML(k, both.out, both.outCmp, both.inc, both.incCmp, both.items, both.inGroups, null, { hideGap: true, spendNoun: V('unit_plural', 'departments').toLowerCase(), inNoun: both.byUnit ? V('unit_plural', 'departments').toLowerCase() : undefined, note: 'Both bars are drawn on one scale, so their ends can be compared. A department’s income is what the books record under it, not money it keeps.' })}</section>` : '';
    // What changed before Income and spending, the order the Overview uses (verdict, then what moved, then the shape).
    // The report's calculated groups join the category table on department pages that show expense
    // categories: the Spending breakdown on a both-sided page, the budget breakdown on a one-sided
    // one. Null everywhere else — a bureau page, a revenue view, a government without the monthly
    // reports, a department with no match — and the table renders exactly as before.
    const btaCat = scope.dept != null && (both || S.k !== 'revenue') ? btaDept(O.departments[scope.dept].name) : null;
    const categories = thin
      ? notRevealed('sec-categories', `${title} ${seriesLabel(k)} ${kindWord} Breakdown`)
      : categorySection(`${title} ${seriesLabel(k)} ${both ? 'Spending' : kindWord} Breakdown`, cats.map(withColor), { k, secId: 'sec-categories', bta: btaCat });
    const lines = thin
      ? notRevealed('sec-lines', 'Line Items')
      : `<section class="panel" id="sec-lines" tabindex="-1" aria-labelledby="li-t"><h2 class="total-label" id="li-t">Line Items</h2><div id="li-holder"></div></section>`;
    // Page order: what changed, the flow, Compare, the bureaus, the breakdown, the report's
    // progress section under it (owner, 2026-12-20), Staff, the line items, and the audit report last.
    html += `<div class="entity-flow">${filtersHTML({ fund: scope != null && scope.dept != null, scope })}${changes}${flow}${compare}${bureauList}${categories}${btaYear}${staff}${lines}${audit}`;
    html += '</div>';
    return { html, cats };
  }

  const alpha = (hex, a) => { const m = /^#([0-9a-f]{6})$/i.exec(hex); if (!m) return hex; const n = parseInt(m[1], 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; };
  function entityCharts(selRows, cmpRows, cats) {
    const k = key(S.y, S.m), th = chartTheme();
    if (cats.length) drawPie(`${$('page-h').textContent} ${seriesLabel(k)} ${bdWord()} Breakdown`, cats);
    drawTrend();
    mountStaff();
    const yoy = $('yoy-chart');
    if (yoy && window.Chart) {
      const ds = [];
      // The comparison bar is lighter than the selected one, so the amber never outweighs the blue.
      if (S.c) ds.push({ label: seriesLabel(S.c), data: cats.map((g) => g.cmpTotal), backgroundColor: alpha(CMP, 0.8), borderColor: CMP, borderWidth: 1, borderRadius: 0 });
      ds.push({ label: seriesLabel(k), data: cats.map((g) => g.total), backgroundColor: SEL, borderRadius: 0 });
      // On phones the categories run down the side, so every one is visible without sideways scrolling.
      const narrow = matchMedia('(max-width: 767px)').matches;
      if (narrow) yoy.parentElement.style.height = `${Math.max(240, cats.length * (S.c ? 76 : 48) + 72)}px`;
      const valAxis = { ticks: { color: th.tick, font: { size: 13 }, callback: (n) => short(n) }, grid: { color: th.grid } };
      const catAxis = { ticks: { color: INK, font: { size: 13 } }, grid: narrow ? { display: false } : { color: th.grid } };
      // Long category names wrap onto lines of about 16 characters so none is cut off at the left edge.
      const wrap = (t) => t.split(' ').reduce((ls, w) => { const l = ls[ls.length - 1]; if (l && (l + ' ' + w).length <= 16) ls[ls.length - 1] = l + ' ' + w; else ls.push(w); return ls; }, []);
      charts.push(new Chart(yoy, { type: 'bar', data: { labels: cats.map((g) => (narrow ? wrap(g.label) : g.label)), datasets: ds },
        options: { indexAxis: narrow ? 'y' : 'x', responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 },
          plugins: { legend: { position: 'bottom', align: 'end', labels: { color: INK, boxWidth: 12, boxHeight: 12, font: { size: 13 } } }, tooltip: { ...th.tip, callbacks: { label: (c) => `${c.dataset.label}: ${money(c.raw)}` } } },
          scales: narrow ? { x: valAxis, y: catAxis } : { x: catAxis, y: valAxis } } }));
    }
  }

  /* line-item table (sortable, searchable) */
  /* One entry per budget line, whichever year(s) it appears in. The header and the table both count these. */
  function mergeLines(selRows, cmpRows) {
    const map = new Map(), seen = { sel: new Map(), cmp: new Map() };
    const put = (r, slot) => {
      const base = `${r.code}::${r.fund}`, n = seen[slot].get(base) || 0;
      seen[slot].set(base, n + 1);
      const id = `${base}::${n}`;
      let e = map.get(id);
      if (!e) { e = { code: r.code, name: r.name, fund: r.fund, bureau: r.bureau, cat: r.cat }; map.set(id, e); }
      if (slot === 'sel') { e.name = r.name; e.bureau = r.bureau; e.cat = r.cat; }
      e[slot] = r;
    };
    cmpRows.forEach((r) => put(r, 'cmp')); selRows.forEach((r) => put(r, 'sel'));
    return [...map.values()];
  }
  // "97 line items (1 only in 2026 Projected)": every line in the table, and how many exist only in the comparison year.
  function lineCountText(selRows, cmpRows, all = mergeLines(selRows, cmpRows)) {
    const only = S.c ? all.filter((e) => !e.sel).length : 0;
    return `${all.length.toLocaleString()} line item${all.length === 1 ? '' : 's'}${only ? ` (${only.toLocaleString()} only in ${seriesLabel(S.c)})` : ''}`;
  }
  let lastList = [];
  function lineTable(selRows, cmpRows, showBureau) {
    const k = key(S.y, S.m);
    const all = mergeLines(selRows, cmpRows);
    // A department page that shows both sides lists both kinds of line in one table, split by chips (default All);
    // the two sides no longer need separate tables, searches or exports. The Kind column itself is gone
    // (owner, 2026-12-21): the kinds are not exposed to the viewer as a column; the chips remain the control.
    const kindOf = (e) => (isRevenue(e.sel || e.cmp) ? 'revenue' : 'expense');
    const mixed = all.some((e) => kindOf(e) === 'revenue') && all.some((e) => kindOf(e) === 'expense');
    if (!mixed) T.kind = 'all';
    let list = mixed && T.kind !== 'all' ? all.filter((e) => kindOf(e) === T.kind) : all;
    const q = T.q.trim().toLowerCase();
    if (q) list = list.filter((e) => `${e.code} ${e.name} ${bureauName(e.bureau)} ${fn(D.funds[e.fund])} ${D.categories[e.cat]}`.toLowerCase().includes(q));
    const val = (e, s) => (e[s] ? e[s].v : 0);
    // The report's printed year-to-date figure joins the table whenever the government has the
    // report (owner spec, 2026-12-20): a "{year} so far" column, the head carrying the report's
    // own year through a kinds slot, with the house dash where the report has no line. Whatever
    // the selected budget year, the column shows the report's figure for the same account.
    const bt = has('bta_progress') && BTA && typeof BTA === 'object' && BTA.lines ? BTA : null;
    // The report is expense-only (owner, 2026-12-21): on a view whose lines are all income the
    // column would be a column of dashes, so it is omitted there; the dash note covers mixed pages.
    const sofarCol = !!bt && all.some((e) => kindOf(e) === 'expense');
    const sorters = { code: (e) => e.code, name: (e) => e.name.toLowerCase(), cat: (e) => D.categories[e.cat], sel: (e) => val(e, 'sel'), cmp: (e) => val(e, 'cmp'), chg: (e) => val(e, 'sel') - val(e, 'cmp'), sofar: (e) => (bt && bt.lines[e.code] && bt.lines[e.code].ytd != null ? bt.lines[e.code].ytd : -1) };
    const f = sorters[T.sort] || sorters.sel;
    list.sort((a, b) => { const x = f(a), y = f(b); return (x < y ? -1 : x > y ? 1 : 0) * T.dir; });
    const th = (id, label, cls = '') => `<th scope="col" class="${cls}" aria-sort="${T.sort === id ? (T.dir > 0 ? 'ascending' : 'descending') : 'none'}"><button type="button" data-sort="${id}">${label}</button></th>`;
    const body = list.slice(0, T.shown).map((e, i) => {
      const d = val(e, 'sel') - val(e, 'cmp');
      const sub = [e.code, showBureau ? bureauName(e.bureau) : ''].filter(Boolean).map(esc).join(' · ');
      const draw = drawCodes().has(e.code) ? `<span class="sub">${esc(drawLineLabel(e.sel ? k : S.c, (e.sel || e.cmp).v))}</span>` : lineTag(e.ai) ? `<span class="sub line-tag">${esc(lineTag(e.ai))}</span>` : '';
      return `<tr><td><button type="button" class="li-toggle" data-li="${i}" aria-expanded="false" aria-controls="li-hist-${i}">${esc(e.name)}</button><span class="sub">${sub}</span>${draw}</td><td class="hide-sm">${esc(D.categories[e.cat])}</td>${sofarCol ? `<td class="num">${btaSofarCell(bt, e.code)}</td>` : ''}
        ${S.c ? `<td class="num">${e.cmp ? src(money(e.cmp.v), S.c, e.cmp.d, e.cmp.p) : '—'}</td>` : ''}<td class="num">${e.sel ? src(money(e.sel.v), k, e.sel.d, e.sel.p) : '—'}${S.c && d !== 0 ? `<span class="chg-sm ${d > 0 ? 'up' : 'down'}" aria-label="Change from ${esc(seriesLabel(S.c))}: ${money(d)}">${money(d)}</span>` : ''}</td>
        ${S.c ? `<td class="num hide-sm"><span class="${d > 0 ? 'up' : d < 0 ? 'down' : 'flat'}">${d === 0 ? '—' : money(d)}</span></td>` : ''}</tr>`;
    }).join('');
    // Footer: the page's total (printed where the book prints one) unless a search narrows the lines. A table that
    // holds both kinds gives each side its own row: income and spending do not add up to anything.
    const ft = (rowsIn, kk) => (q ? { v: rowsIn.reduce((t, r) => t + r.v, 0), x: null, k: kk, d: null } : totalOf(rowsIn, kk));
    const sumOf = (rows, kk) => ({ v: rows.reduce((t, r) => t + r.v, 0), x: null, k: kk, d: null });
    const rowOf = (label, rows, force) => {
      const s = (force ? sumOf : ft)(rows.filter((e) => e.sel).map((e) => e.sel), k);
      const c = S.c ? (force ? sumOf : ft)(rows.filter((e) => e.cmp).map((e) => e.cmp), S.c) : null;
      return `<tr><td>${esc(label)}${q ? ' (matching)' : ''}</td><td class="hide-sm"></td>${sofarCol ? '<td></td>' : ''}${S.c ? `<td class="num">${fig(c)}</td>` : ''}<td class="num">${fig(s)}</td>${S.c ? `<td class="num hide-sm">${money(s.v - (c ? c.v : 0))}</td>` : ''}</tr>`;
    };
    // "All income" is income by the page's own rule (isIncome): transfers in and the other revenue-book lines that are not
    // income get their own rows, so the footer agrees with the income figure in the page header.
    const allFundsIn = D.funds.indexOf(S.f) < 0;
    const incRows = (revs) => {
      const isInc = (e) => isIncome(e.sel || e.cmp, allFundsIn);
      const tr = revs.filter((e) => !isInc(e) && nonIncome((e.sel || e.cmp).ai) === 'transfer'), other = revs.filter((e) => !isInc(e) && !tr.includes(e));
      return rowOf('All income', revs.filter(isInc), false) + (tr.length ? rowOf('Transfers in (not income)', tr, true) : '') + (other.length ? rowOf('Other money in (not income)', other, true) : '');
    };
    const footRows = mixed
      ? (T.kind === 'all'
        ? rowOf('All spending', list.filter((e) => kindOf(e) === 'expense'), false) + incRows(list.filter((e) => kindOf(e) === 'revenue'))
        : T.kind === 'revenue' ? incRows(list) : rowOf('All spending', list, false))
      : rowOf('Total', list, !!q);
    const left = list.length - T.shown;
    lastList = list;
    return `${mixed ? `<div class="kind-chips" role="group" aria-label="Lines shown"><button type="button" aria-pressed="${T.kind === 'all'}" data-kind="all">All</button><button type="button" aria-pressed="${T.kind === 'expense'}" data-kind="expense">Spending</button><button type="button" aria-pressed="${T.kind === 'revenue'}" data-kind="revenue">Income</button></div>` : ''}<div class="table-tools"><label class="sr-only" for="li-search">Search line items</label>
        <input type="search" id="li-search" placeholder="Search line items, account numbers…" value="${esc(T.q)}" autocomplete="off">
        <button type="button" class="btn btn-outline export-btn" data-export>Export this view (CSV)</button>
        <span class="count" aria-live="polite">${q ? `${list.length.toLocaleString()} matching of ${all.length.toLocaleString()} line items` : lineCountText(selRows, cmpRows, mixed && T.kind !== 'all' ? list : all)}</span></div>
      <p class="hint li-hint">Select a line's name to see it year by year.</p>
      ${sofarCol ? `<p class="hint li-hint">${esc(SENT('bta_dash_note'))}</p>` : ''}
      <div class="table-scroll"><table class="table"><thead><tr>${th('name', 'Line item and account')}${th('cat', 'Category', 'hide-sm')}${sofarCol ? th('sofar', esc(btaSay(SENT('bta_sofar_head'), { year: bt.year })), 'num') : ''}${S.c ? th('cmp', esc(seriesLabel(S.c)), 'num') : ''}${th('sel', esc(seriesLabel(k)), 'num')}${S.c ? th('chg', 'Change', 'num hide-sm') : ''}</tr></thead>
        <tbody>${body || `<tr><td colspan="${3 + (sofarCol ? 1 : 0) + (S.c ? 2 : 0)}" class="empty">No matching line items.</td></tr>`}</tbody>
        <tfoot>${footRows}</tfoot></table></div>
      ${left > 0 ? `<button type="button" class="btn btn-outline more" data-more>Show ${Math.min(PAGE_SIZE, left)} more</button>` : ''}`;
  }
  /* ---------- A line item's history, unfolded under its name in the line-item table ----------
     The same line (account code in the same fund) in every year: one figure per year by the site's own rules (Actual,
     then Projected, then Proposed and Revised, then the city's projections), summed where the book prints the line
     more than once. Drawn like Totals by Year (trendChart), with the values and their PDF pages in a table. */
  function lineHistoryPoints(e) {
    // The line's own kind, not the page's: the table can hold both sides on a department page.
    const rev = isRevenue(e.sel || e.cmp), kindOk = (r) => isRevenue(r) === rev;
    const at = (y, m) => {
      const kk = key(y, m), l = rows(kk).filter((r) => r.code === e.code && r.fund === e.fund && kindOk(r));
      return { y, m, v: l.length ? sum(l) : null, t: l.length ? { v: sum(l), k: kk, ...firstPage(l) } : null };
    };
    const pts = [];
    for (const y of years().slice().sort((a, b) => a - b)) for (const m of ORDER) if (series(key(y, m))) pts.push(at(y, m));
    for (const y of projectionYears()) pts.push(at(y, 'projection'));
    return pts;
  }
  // The years a history can show: every year it has a point for, oldest first (the City's run on into the projections book).
  const histYears = (pts) => [...new Set(pts.map((p) => p.y))].sort((a, b) => a - b);
  // The points inside a span, by year: 2027 is one year, so it keeps both its Proposed and its Revised point.
  const histWindow = (pts, from, to) => pts.filter((p) => p.y >= from && p.y <= to);
  // What the books say about this line: the "stands out" sentence for a year it towers over its neighbours, and any line
  // note. `vis` is the span on screen: a note for a year outside it is left out with the year, so nothing names a point
  // the reader has trimmed away.
  function lineHistoryNotes(e, vis) {
    const rev = isRevenue(e.sel || e.cmp), shown = vis ? new Set(vis.map((p) => p.y)) : null;
    const spikes = lineSpikes(rev ? 'revenue' : 'expense').filter((s) => s.code === e.code && s.fund === e.fund && (!shown || shown.has(parseKey(s.k).y)));
    const seen = new Set(spikes.map((s) => s.k));
    const out = spikes.map((s) => `<p class="trend-spike"><strong>${esc(yl(parseKey(s.k).y))} stands out:</strong> ${spikeSentence(s, rev ? 'revenue' : 'expense')}.${spikeContext(s)}</p>`);
    for (const n of CH?.line_notes || []) {
      if (n.account !== e.code || seen.has(key(n.year, n.figure)) || (shown && !shown.has(n.year))) continue;
      out.push(`<p class="trend-spike"><strong>${esc(String(n.year))}:</strong> ${esc(n.text)} <span class="wc-srcnote">${srcDoc('Budget book', n.d, n.p)}</span></p>`);
    }
    return out.join('');
  }
  // The two year selects above a history's chart: every year the history has, the same list the chart draws from.
  function histRangeHTML(years, from, to) {
    if (years.length < 3) return ''; // fewer than three years: nothing to choose between
    const opts = (sel) => years.map((y) => `<option value="${y}"${y === sel ? ' selected' : ''}>${yl(y)}</option>`).join('');
    return `<div class="hist-range" role="group" aria-label="Years the history shows"><label>From <select data-hfrom>${opts(from)}</select></label><label>To <select data-hto>${opts(to)}</select></label></div>`;
  }
  // The unfolded history (a line item's, a department's or a flow row's): the year span, legend, chart, notes, and a
  // "Show values" table whose amounts link to their pages. `range` is { years, from, to } — the span shown, if trimmable.
  function histBodyHTML(name, pts, notesHTML, cell, range) {
    const rowsHtml = pts.map((p) => `<tr${p.m === 'projection' ? ' class="proj-row"' : ''}><th scope="row">${yl(p.y)}</th><td>${LABEL[p.m]}</td><td class="num">${p.t ? cell(p) : '—'}</td></tr>`).join('');
    // The spoken description names only the marks this span draws: trimming the years can take the proposed, revised or projection point away.
    const ms = new Set(pts.map((p) => p.m));
    const marks = [ms.has('actual') && 'Solid line: actual.', ms.has('budget') && 'Solid line: budget.', ms.has('projected') && 'Dashed line: projected.',
      ms.has('proposed') && 'Hollow diamond: proposed.', ms.has('revised') && 'Solid dot: revised.',
      ms.has('projection') && 'Dotted gray line with hollow points, on a shaded band: the projection.'].filter(Boolean).join(' ');
    return `<div class="li-hist-body" role="group" aria-label="History of ${esc(name)}">
      ${range ? histRangeHTML(range.years, range.from, range.to) : ''}
      ${trendLegend(pts)}
      <div class="chart-box short"><canvas role="img" aria-label="${esc(name)} by year, ${yl(pts[0].y)} to ${yl(pts[pts.length - 1].y)}. ${marks} The table below has the values."></canvas></div>
      <p class="trend-axis"></p>${notesHTML}
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table"><thead><tr><th scope="col">Year</th><th scope="col">Figure</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${rowsHtml}</tbody></table></div></details></div>`;
  }
  /* One open history, painted from a span of years: the body goes into `box`, the chart is drawn from the same points,
     and the From/To selects repaint it in place. The three histories — a line item's, a department's in the home ledger,
     a department's in the flow list — share this loop; only their points, notes and cell differ.
     o.notesHTML(visible) builds the notes for the span, o.cell(p) one amount, o.reset() clears what the cell collects
     (the department histories' gap-note map), and o.tail() is the HTML that follows the body. */
  function openHist(box, o) {
    const years = histYears(o.pts), state = { from: years[0], to: years[years.length - 1] };
    const paint = (focusSel) => {
      closeHist();
      const vis = histWindow(o.pts, state.from, state.to);
      o.reset?.();
      const top = box.getBoundingClientRect().top;
      box.innerHTML = histBodyHTML(o.name, vis, o.notesHTML(vis), o.cell, { years, ...state }) + (o.tail ? o.tail() : '');
      if (window.Chart) histChart = trendChart(box.querySelector('canvas'), vis, box.querySelector('.trend-axis'));
      // The body's own height changes above the charts and tables below it; keep the history where it was on screen.
      const moved = box.getBoundingClientRect().top - top;
      if (moved) window.scrollBy(0, moved);
      const from = box.querySelector('[data-hfrom]'), to = box.querySelector('[data-hto]');
      const onChange = (ev) => {
        const isFrom = ev.target.matches('[data-hfrom]');
        if (isFrom) state.from = +ev.target.value; else state.to = +ev.target.value;
        if (state.from > state.to) { if (isFrom) state.to = state.from; else state.from = state.to; }
        paint(isFrom ? 'hfrom' : 'hto');
      };
      [from, to].forEach((s) => s && s.addEventListener('change', onChange));
      if (focusSel) box.querySelector(`[data-${focusSel}]`)?.focus();
    };
    paint();
  }
  /* A department's (County: a group's) history, unfolded under its row in the home ledger: the same totals its own page
     charts under "Over time" (trendData with the department in scope), printed totals linked to their page, calculated ones tagged. */
  function mountDeptHistory() {
    const sec = $('sec-departments');
    if (!sec) return;
    sec.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.hist-toggle');
      if (!btn) return;
      const wasOpen = btn.getAttribute('aria-expanded') === 'true';
      closeHist();
      sec.querySelectorAll('tr.li-hist').forEach((r) => r.remove());
      sec.querySelectorAll('.hist-toggle[aria-expanded="true"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
      if (wasOpen) return;
      const d = +btn.dataset.hist, scope = { dept: d }, pts = trendData(scope);
      if (!pts.some((p) => p.v != null)) return;
      const notes = new Map(), what = trendWhat(scope);
      const tr = btn.closest('tr');
      tr.insertAdjacentHTML('afterend', `<tr class="li-hist" id="dep-hist-${d}"><td colspan="${tr.cells.length}"></td></tr>`);
      btn.setAttribute('aria-expanded', 'true');
      openHist(tr.nextElementSibling.firstElementChild, {
        name: O.departments[d].name, pts,
        notesHTML: (vis) => spikeNotes(scope, S.k, new Set(vis.map((p) => p.y))),
        cell: (p) => fig(p.t, { notes, what }),
        reset: () => notes.clear(),
        tail: () => gapNotes(notes),
      });
    });
  }
  /* After the home's flow panel is drawn: a name in either ledger opens its history under the row, in the
     list's shape, one at a time — the spending rows show the department's history, the same content the
     table home folds into a row, scoped to the department the line names. Three rows open from here, told
     apart by the attribute the chevron carries: a spending department (data-hist, its index in
     O.departments), an income source (data-hist-src, its source key) and an income-only department of the
     Income by area table (data-hist-rev, its index, read as revenue). */
  function mountFlowHistory() {
    const sec = $('sec-flow');
    if (!sec) return;
    sec.addEventListener('click', (ev) => {
      const btn = ev.target.closest('.hist-toggle');
      if (!btn) return;
      const wasOpen = btn.getAttribute('aria-expanded') === 'true';
      closeHist();
      sec.querySelectorAll('li.mv-hist').forEach((r) => r.remove());
      sec.querySelectorAll('tr.li-hist').forEach((r) => r.remove());
      sec.querySelectorAll('.hist-toggle[aria-expanded="true"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
      if (wasOpen) return;
      if (btn.dataset.histSrc != null) { openSourceHistory(btn); return; }
      if (btn.dataset.histRev != null) { openSplitHistory(btn); return; }
      const d = +btn.dataset.hist, scope = { dept: d }, pts = trendData(scope);
      if (!pts.some((p) => p.v != null)) return;
      const notes = new Map(), what = trendWhat(scope);
      const li = btn.closest('li'), id = `mv-hist-${d}`;
      li.insertAdjacentHTML('afterend', `<li class="mv-hist" id="${id}"></li>`);
      btn.setAttribute('aria-expanded', 'true');
      openHist(li.nextElementSibling, {
        name: O.departments[d].name, pts,
        notesHTML: (vis) => spikeNotes(scope, S.k, new Set(vis.map((p) => p.y))),
        cell: (p) => fig(p.t, { notes, what }),
        reset: () => notes.clear(),
        tail: () => gapNotes(notes),
      });
    });
  }
  /* An income source's history under its row in the flow's ledger: the same year-by-year points the Income
     Sources table charts for that source (incomeSourcePoints), matched by the source's key — the one the
     row carries, never its position or its printed spelling. Labelled as income: the page's own kind is
     spending, so nothing here may borrow the spending wording. */
  function openSourceHistory(btn) {
    const h = incomeSourcePoints().pts.get(btn.dataset.histSrc);
    if (!h || !h.pts.some((p) => p.v != null)) return;
    const notes = new Map(), what = h.name;
    const li = btn.closest('li'), id = `mv-hist-src-${btn.dataset.histSrc.replace(/[^a-z0-9]+/gi, '-')}`;
    li.insertAdjacentHTML('afterend', `<li class="mv-hist" id="${id}"></li>`);
    btn.setAttribute('aria-expanded', 'true');
    openHist(li.nextElementSibling, {
      name: `${h.name} income`, pts: h.pts,
      notesHTML: () => '',
      cell: (p) => ('calc' in p.t ? fig(p.t, { notes, what }) : src(money(p.v), p.t.k, p.t.d, p.t.p)),
      reset: () => notes.clear(),
      tail: () => gapNotes(notes),
    });
  }
  /* The Income by area table's rows are departments that hold only income: the chevron opens the department's
     revenue history under its row, in the table's shape. The Overview's kind is spending (S.k is 'expense'
     there), so the scope says revenue itself — trendData read at the page's kind would chart the
     department's spending, which these departments do not have. */
  function openSplitHistory(btn) {
    const d = +btn.dataset.histRev, scope = { dept: d, kind: 'revenue' }, pts = trendData(scope);
    if (!pts.some((p) => p.v != null)) return;
    const notes = new Map(), name = O.departments[d].name;
    const tr = btn.closest('tr'), id = `mv-hist-rev-${d}`;
    tr.insertAdjacentHTML('afterend', `<tr class="li-hist" id="${id}"><td colspan="${tr.cells.length}"></td></tr>`);
    btn.setAttribute('aria-expanded', 'true');
    openHist(tr.nextElementSibling.firstElementChild, {
      name, pts,
      notesHTML: (vis) => spikeNotes(scope, 'revenue', new Set(vis.map((p) => p.y))),
      cell: (p) => fig(p.t, { notes, what: name }),
      reset: () => notes.clear(),
      tail: () => gapNotes(notes),
    });
  }
  function closeLineHistory(holder) {
    closeHist();
    holder.querySelectorAll('tr.li-hist').forEach((r) => r.remove());
    holder.querySelectorAll('.li-toggle[aria-expanded="true"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
  }
  // Open (or, on a second click, close) the history of the line in the toggle's row; one is open at a time and focus stays on the toggle.
  function toggleLineHistory(holder, btn, e) {
    const wasOpen = btn.getAttribute('aria-expanded') === 'true';
    closeLineHistory(holder);
    if (wasOpen) return;
    const tr = btn.closest('tr'), pts = lineHistoryPoints(e);
    if (!pts.some((p) => p.v != null)) return;
    tr.insertAdjacentHTML('afterend', `<tr class="li-hist" id="li-hist-${btn.dataset.li}"><td colspan="${tr.cells.length}"></td></tr>`);
    btn.setAttribute('aria-expanded', 'true');
    openHist(tr.nextElementSibling.firstElementChild, {
      name: e.name, pts,
      notesHTML: (vis) => lineHistoryNotes(e, vis),
      cell: (p) => src(money(p.v), p.t.k, p.t.d, p.t.p),
    });
  }
  /* CSV of the line items matching the search (every row, in the table's order), built in the browser. Plain
     ASCII minus signs, so spreadsheets read the numbers; source pages are the budget-book PDF pages. */
  function exportCSV() {
    const k = key(S.y, S.m), v = (e, sl) => (e[sl] ? e[sl].v : '');
    const cell = (x) => { let t = x == null ? '' : String(x); if (/^[=+\-@]/.test(t) && Number.isNaN(Number(t))) t = `'${t}`; return /[",\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t; };
    const bt = has('bta_progress') && BTA && typeof BTA === 'object' && BTA.lines && lastList.some((e) => !isRevenue(e.sel || e.cmp)) ? BTA : null;
    const head = ['Account', 'Line item', 'Department', 'Budget group', 'Fund', 'Category', bt ? `So far (${bt.year})` : '', S.c ? seriesLabel(S.c) : '', seriesLabel(k), S.c ? 'Change' : '', bt ? `Source page (BTA ${bt.year})` : '', `Source book (${seriesLabel(k)})`, `Source page (${seriesLabel(k)})`, S.c ? `Source book (${seriesLabel(S.c)})` : '', S.c ? `Source page (${seriesLabel(S.c)})` : ''];
    const lines = lastList.map((e) => {
      const u = O.codes[e.code.split('-')[0]];
      return [e.code, e.name, O.departments[O.units[u].dept].name, bureauName(e.bureau), fn(D.funds[e.fund]), D.categories[e.cat], bt ? (bt.lines[e.code] && bt.lines[e.code].ytd != null ? bt.lines[e.code].ytd : '') : '', S.c ? v(e, 'cmp') : '', v(e, 'sel'), S.c ? (e.sel ? e.sel.v : 0) - (e.cmp ? e.cmp.v : 0) : '',
        bt ? (bt.lines[e.code] ? bt.lines[e.code].page : '') : '', e.sel ? D.docs[e.sel.d] : '', e.sel ? e.sel.p : '', S.c && e.cmp ? D.docs[e.cmp.d] : '', S.c && e.cmp ? e.cmp.p : ''];
    });
    const csv = [head, ...lines].map((r) => r.map(cell).join(',')).join('\r\n');
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['\ufeff' + csv], { type: 'text/csv;charset=utf-8' }));
    a.download = `${slug($('page-h')?.textContent || 'line-items')}-${S.y}-${S.m}-line-items.csv`;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  function mountLines(selRows, cmpRows, showBureau) {
    const holder = $('li-holder');
    if (!holder) return;
    const paint = (focus) => {
      closeLineHistory(holder); // a new table closes the open history (and frees its chart)
      holder.innerHTML = lineTable(selRows, cmpRows, showBureau);
      const s = $('li-search');
      const shown = lastList.slice(0, T.shown);
      holder.querySelectorAll('.li-toggle').forEach((b) => b.addEventListener('click', () => toggleLineHistory(holder, b, shown[+b.dataset.li])));
      s.addEventListener('input', (e) => { T.q = e.target.value; T.shown = PAGE_SIZE; paint(true); });
      holder.querySelectorAll('[data-sort]').forEach((b) => b.addEventListener('click', () => {
        const id = b.dataset.sort;
        T.dir = T.sort === id ? -T.dir : (['code', 'name', 'cat'].includes(id) ? 1 : -1); T.sort = id;
        paint(false); holder.querySelector(`[data-sort="${id}"]`)?.focus();
      }));
      holder.querySelector('[data-export]')?.addEventListener('click', exportCSV);
      holder.querySelectorAll('[data-kind]').forEach((b) => b.addEventListener('click', () => {
        T.kind = b.dataset.kind; T.shown = PAGE_SIZE; paint(false);
        holder.querySelector(`[data-kind="${b.dataset.kind}"]`)?.focus();
      }));
      holder.querySelector('[data-more]')?.addEventListener('click', () => { T.shown += PAGE_SIZE; paint(false); });
      if (focus) { s.focus(); s.setSelectionRange(s.value.length, s.value.length); }
    };
    paint(false);
  }

  const notFound = (what) => (document.title = pageTitle(`${what} not found`), { html: `<p class="back-link"><a href="${esc(homeHash())}">‹ ${esc(SENT('all_departments', 'All departments'))}</a></p><header class="page-head"><h1 id="page-h" tabindex="-1">${esc(what)} not found</h1><p class="muted">That link doesn't match anything in the current data.</p></header>` });

  /* ---------- org chart: departments, bureaus and "what does it do" text ---------- */
  const findDept = (sl) => O.departments.findIndex((d) => d.slug === sl || d.aliases.includes(sl));
  /* Whether a department belongs in a list of the kind in view. A build that knows marks each department `income: true`
     (made only of revenue lines) or `income: false` (spending): the first is left out of spending lists and the second out
     of income lists. A department without the mark is listed on both, as before. */
  const kindDept = (d, kind = S.k) => (kind === 'revenue' ? d.income !== false : d.income !== true);
  const unitsOf = (di) => O.units.map((u, i) => ({ ...u, i })).filter((u) => u.dept === di);
  // A department-wide group is not a bureau: budget lines the department manages (city-wide costs, fee revenue).
  const unitLabel = (ui, kind = S.k) => (O.units[ui].kind === 'department-wide'
    ? (kind === 'revenue' ? 'Department revenue (not a bureau)' : 'Department-wide costs (not a bureau)') : O.units[ui].name);
  const descHref = (p) => `${CFG.pdf_path}${encodeURIComponent(O.desc_doc)}#page=${p}`;
  function descBody(text) {
    // Paragraphs are separated by blank lines; "• " starts a bullet, "### " a printed subheading.
    let html = '', list = [];
    const flush = () => { if (list.length) { html += `<ul>${list.map((t) => `<li>${esc(t)}</li>`).join('')}</ul>`; list = []; } };
    for (const para of text.split(/\n\n+/)) {
      if (para.startsWith('• ')) { list.push(para.slice(2)); continue; }
      flush();
      html += para.startsWith('### ') ? `<h3 class="org-sub">${esc(para.slice(4))}</h3>` : `<p>${esc(para)}</p>`;
    }
    flush();
    return html;
  }
  function aboutHTML(question, entries, extra = '') {
    if (!entries.length && !extra) return '';
    const asOf = CFG.org_as_of ? ` ${esc(CFG.org_as_of)}` : ''; // a government with no dated org chart says no year
    const body = entries.map((e) => `<div class="org-entry">${e.h ? `<h2 class="org-h">${esc(e.h)}</h2>` : ''}${descBody(e.t)}
        <a class="org-src" href="${esc(descHref(e.p))}" target="_blank" rel="noopener" aria-label="${esc(e.h || question.replace(/\?$/, ''))}: open in ${selfPos()}${asOf} organization descriptions (PDF)" title="Open in ${selfPos()}${asOf} organization descriptions">Source document ↗</a></div>`).join('');
    return `<details class="org-about"${aboutOpen ? ' open' : ''}><summary>${esc(question)}</summary><div class="org-about-body">${extra}${body}</div></details>`;
  }
  /* Old bureau links named a fund and a printed budget group ("general-fund--accounting-expense").
     Find that group in any year and return the org unit its lines belong to. */
  function legacyUnit(bureauPart) {
    for (const kk of Object.keys(D.series)) {
      const hit = rows(kk).find((r) => bureauSlug(r.fund, r.bureau) === bureauPart);
      if (hit) return hit.unit;
    }
    return -1;
  }

  /* Income grouped by the unit the books record it under: the only split a department-level year prints (its Revenue and
     Expense Summary gives each department one revenue row), so the flow's income side can still name who brings it in. */
  function unitIncomeGroups(rowsIn, cmpIn) {
    const m = new Map();
    const put = (r, slot) => {
      if (r.unit == null || !O.units[r.unit]) return;
      const o = m.get(r.unit) || { name: unitLabel(r.unit, 'revenue'), v: 0, cmp: 0, d: r.d, p: r.p };
      o[slot] += r.v; if (slot === 'cmp' && r.p < o.p) o.p = r.p;
      m.set(r.unit, o);
    };
    rowsIn.forEach((r) => put(r, 'v')); cmpIn.forEach((r) => put(r, 'cmp'));
    return [...m.values()].filter((x) => x.v || x.cmp).sort((a, b) => b.v - a.v || b.cmp - a.cmp);
  }
  /* The spending side of a department's flow: its units as the bureau cards list them, each with its amount and its
     comparison, so the ledger and the cards name the same things. */
  function flowItems(selRows, cmpRows, k) {
    const a = groupTotals(selRows, (r) => r.unit, k), b = cmpRows.length ? groupTotals(cmpRows, (r) => r.unit, S.c) : new Map();
    return [...new Set([...a.keys(), ...b.keys()])]
      .map((u) => ({ u, name: unitLabel(u), href: unitHash(u), sel: a.get(u), cmp: b.get(u) }))
      .sort((x, y) => (y.sel?.v || 0) - (x.sel?.v || 0) || (y.cmp?.v || 0) - (x.cmp?.v || 0));
  }
  /* An income page whose every line the income rules keep out of income (the School District's "Other financing":
     borrowing and transfers between its own funds): say what the form prints and why the page counts none of it,
     instead of $0 and "no lines". Words: kinds/<kind>.yaml `text.income_excluded`; null where it has none. */
  function excludedIncomeText(di, k) {
    const tpl = SENT('income_excluded');
    if (!tpl || S.k !== 'revenue') return null;
    const held = scoped(k, { dept: di, any: true }).filter((r) => isRevenue(r) && nonIncome(r.ai));
    if (!held.length) return null;
    const byAcct = new Map();
    for (const r of held) { const o = byAcct.get(r.ai) || { name: D.accounts[r.ai][1], v: 0, d: r.d, p: r.p }; o.v += r.v; byAcct.set(r.ai, o); }
    const parts = [...byAcct.values()].filter((o) => o.v).map((o) => `${esc(o.name)} ${srcDoc(money(o.v), o.d, o.p)}`);
    return penSay(tpl, { year: esc(seriesLabel(k)), amount: fig(totalOf(held, k)), lines: andList(parts) });
  }
  function deptPage() {
    const di = findDept(route.dept);
    if (di < 0) return notFound(SENT('department_label', 'Department'));
    if (O.departments[di].slug !== route.dept) return { redirect: deptHash(di) };
    route.deptIdx = di;
    const dept = O.departments[di];
    // A department made only of income lines (org `income: true`) opens on Income, one with only spending lines on Spending.
    if (!kindDept(dept)) return { redirect: deptHash(di, { k: S.k === 'revenue' ? 'expense' : 'revenue' }) };
    // An address with no `f=` (an old link, a bookmark, the department picker) opens on the fund this department spends
    // most from, not the government's default fund where it may have no lines at all.
    if (!new URLSearchParams(location.search).has('f') && S.f && !scoped(key(S.y, S.m), { dept: di, any: true }).length) {
      const tot = new Map();
      for (const r of rows(key(S.y, S.m))) if (r.od === di) tot.set(r.fund, (tot.get(r.fund) || 0) + (isRevenue(r) ? 0 : r.v));
      const best = [...tot.entries()].sort((a, b) => b[1] - a[1])[0];
      if (best && D.funds[best[0]] !== S.f) return { redirect: deptHash(di, { f: D.funds[best[0]] }) };
    }
    const k = key(S.y, S.m), name = dept.name;
    // The monthly report's calculated groups for this department, matched by org-chart name: they fold
    // into the bureau rows the page already renders (cards on a one-sided page, the flow's spending
    // ledger on a both-sided one) and into the category table. Null without reports or a match, and
    // every surface then renders exactly as before. Expense side only: the report covers the expense
    // section, so a revenue view never carries them.
    const bd = S.k === 'revenue' ? null : btaDept(name);
    const burOf = (u) => (bd ? bd.bur.get(O.units[u].name) || null : null);
    const selRows = scoped(k, { dept: di }), cmpRows = S.c ? scoped(S.c, { dept: di }) : [];
    const funds = new Set(selRows.map((r) => r.fund));
    const units = groupTotals(selRows, (r) => r.unit, k);
    const nBureaus = [...units.keys()].filter((u) => O.units[u].kind === 'bureau').length;
    const UW = V('unit', 'unit').toLowerCase();
    // A one-level government (County) has no bureau list at all: its departments are the report's own, so the header
    // says nothing about units rather than "No bureaus". A department of income lines has no children either.
    const count = O.flat || dept.income ? '' : !dept.bureaus ? `No ${UW}s` : nBureaus ? `${nBureaus} ${UW}${nBureaus === 1 ? '' : 's'}` : '';
    // Bureau list: only for departments that have bureaus on the org chart. Several budget groups can make up one
    // bureau; budget groups that are not a bureau form one "department-wide" card, listed last.
    let bureauList = '', bureauPie = [], bureauPieHTML = '';
    const cardNotes = new Map();
    if (dept.bureaus) {
      const cmpUnits = S.c ? groupTotals(cmpRows, (r) => r.unit, S.c) : new Map();
      const ids = [...new Set([...units.keys(), ...cmpUnits.keys()])];
      const items = ids.map((u) => ({ id: u, name: unitLabel(u), href: unitHash(u), elected: has('elected_units') ? O.units[u].elected : null, sel: units.get(u), cmp: cmpUnits.get(u), bta: burOf(u) }))
        .sort((a, b) => (O.units[a.id].kind === 'department-wide') - (O.units[b.id].kind === 'department-wide') || (b.sel?.v || 0) - (a.sel?.v || 0) || (b.cmp?.v || 0) - (a.cmp?.v || 0));
      const hasWide = ids.some((u) => O.units[u].kind === 'department-wide');
      if (items.length > 1) {
        bureauPie = items.map((i) => ({ label: i.name, v: i.sel?.v || 0, href: i.href }));
        bureauPieHTML = sidePieHTML('pie-bureau', `Share of ${name} ${seriesLabel(k)} ${S.k === 'revenue' ? 'income' : 'spending'} by ${V('unit').toLowerCase()}`, bureauPie);
        const note = SENT('units_note')
          + (hasWide ? ` “${unitLabel(ids.find((u) => O.units[u].kind === 'department-wide'))}” collects budget groups that are not a bureau.` : '');
        bureauList = `<section class="bureau-list" id="sec-bureaus" tabindex="-1" aria-labelledby="bl-t"><h2 class="list-title" id="bl-t">${S.k === 'revenue' ? 'Income by' : 'Spending by'} ${V('unit')}</h2><p class="hint hint-top">${esc(note)} Amounts open the source page in the ${esc(bookWord())}.</p>
          ${bureauPieHTML ? '<div class="with-pie">' : ''}<ul class="cards" aria-labelledby="bl-t">${cardList(items, { total: totalOf(selRows, k).v, k, shareOf: `${name} ${S.k === 'revenue' ? 'revenue' : 'spending'}`, level: 3, notes: cardNotes, keys: !!bureauPieHTML })}</ul>${bureauPieHTML ? `${bureauPieHTML}</div>` : ''}${gapNotes(cardNotes)}</section>`;
      }
    }
    document.title = pageTitle(`${name} ${seriesLabel(k)}`);
    // A one-level department is its own unit, so an elected office says so here (its bureau page is this page).
    const soloUnit = O.flat ? O.units.find((u) => u.dept === di) : null;
    const about = (soloUnit ? electedLineHTML(soloUnit) : '') + aboutHTML('What does this department do?', dept.desc) + projectDeptHTML(dept.code); // a project page that names this department (projects.yaml links.departments)
    const thin = !!(D.granularity && D.granularity[key(S.y, S.m)] === 'department');
    // A department that both takes in and spends shows both sides at once (E1): both totals in the header, one flow,
    // and the spending side's ledger in place of the bureau cards, which would list the same units again.
    const side = (kk, kind) => (S.k === kind ? (kk === k ? selRows : cmpRows) : scoped(kk, { dept: di, kind }));
    const outRows = side(k, 'expense'), incRows = side(k, 'revenue');
    const outT = totalOf(outRows, k), incT = totalOf(incRows, k);
    const incCmpRows = S.c ? side(S.c, 'revenue') : [], outCmpRows = S.c ? side(S.c, 'expense') : [];
    const both = outT.v > 0 && incT.v > 0 ? {
      out: outT, outCmp: S.c ? totalOf(outCmpRows, S.c) : null,
      inc: incT, incCmp: S.c ? totalOf(incCmpRows, S.c) : null,
      items: flowItems(outRows, outCmpRows, k),
      // A book year groups income by source; a department-level year prints one revenue row per department, so its
      // income side is grouped by unit instead — every figure still a printed one.
      inGroups: thin ? unitIncomeGroups(incRows, incCmpRows) : incomeGroups(k, S.c, { dept: di }),
      byUnit: thin,
      allSel: scoped(k, { dept: di, any: true }), allCmp: S.c ? scoped(S.c, { dept: di, any: true }) : [],
    } : null;
    if (both && bd) both.items.forEach((it) => { it.bta = burOf(it.u); });
    // The header counts the lines the table lists: when the page shows both sides the table holds every line of the department.
    const subtitle = selRows.length
      ? [count, [...funds].map((f) => esc(fn(D.funds[f]))).join(', '), lineCountText(both ? both.allSel : selRows, both ? both.allCmp : cmpRows)].filter(Boolean).join(' · ')
      : excludedIncomeText(di, k) || `No ${S.k === 'revenue' ? 'revenue' : 'expense'} lines for this department in ${esc(seriesLabel(k))}.`;
    const v = entityView({ title: name, subtitle, selRows, cmpRows, crumbs: [{ label: 'Home', href: homeHash() }, { label: name }], bureauList: both ? '' : bureauList, both, changes: thin ? thinDeptChangesHTML(di) : deptChangesHTML(di), scope: { dept: di }, about });
    return { ...v, after: () => { entityCharts(selRows, cmpRows, v.cats); mountMergedFlow(); if (bureauPieHTML && !both) drawSidePie('pie-bureau', bureauPie); if (!thin) mountLines(both ? both.allSel : selRows, both ? both.allCmp : cmpRows, true); loadBta(); } };
  }

  /* County: a department headed by (or serving) elected officials, from data/county/elected_offices.csv. The sentence links
     to the page that says so; the other pages that say it (organizational chart, budget book) are listed on About. */
  const electedLineHTML = (u) => (u.elected
    ? `<p class="elected-line"><span class="elected-label">${esc(u.elected.label)}</span> <a class="src" href="${pdfHref(u.elected.d, u.elected.p)}" target="_blank" rel="noopener">${esc(u.elected.line)}</a>.</p>`
    : '');

  function bureauPage() {
    const di = findDept(route.dept);
    let ui = di < 0 ? -1 : unitsOf(di).find((u) => u.slug === route.bureau)?.i ?? -1;
    if (ui < 0) {
      // Old link, renamed department or a unit that moved: go to the unit if it has a page, else its department.
      const lu = legacyUnit(route.bureau);
      if (lu >= 0) return { redirect: O.departments[O.units[lu].dept].bureaus ? unitHash(lu) : deptHash(O.units[lu].dept) };
      return notFound(V('unit', 'Bureau')); // a bureau that does not exist says so, as a bad department does
    }
    const unit = O.units[ui];
    if (!O.departments[di].bureaus) return { redirect: deptHash(di) }; // no bureau pages for departments without bureaus
    if (O.departments[di].slug !== route.dept) return { redirect: unitHash(ui) };
    route.deptIdx = di; route.unitIdx = ui;
    // A unit whose shown figure holds only one side opens on that side, as a department does (deptPage's `income` flag):
    // the City's department-wide groups hold fee revenue and no costs in 2027, and the page opened on an empty Spending
    // view. Both sides present keeps the merged page.
    const sideRows = (kind) => scoped(key(S.y, S.m), { unit: ui, kind }).length;
    if (!sideRows(S.k) && sideRows(S.k === 'revenue' ? 'expense' : 'revenue')) return { redirect: unitHash(ui, { k: S.k === 'revenue' ? 'expense' : 'revenue' }) };
    const k = key(S.y, S.m), name = unitLabel(ui);
    const selRows = scoped(k, { unit: ui }), cmpRows = S.c ? scoped(S.c, { unit: ui }) : [];
    const scope = { unit: ui };
    const funds = [...new Set([...selRows, ...cmpRows].map((r) => r.fund))].map((f) => esc(fn(D.funds[f])));
    document.title = pageTitle(`${name} ${seriesLabel(k)}`);
    let about;
    if (unit.kind === 'department-wide') {
      const groupsShown = [...new Set([...selRows, ...cmpRows].map((r) => bureauName(r.bureau)))].sort();
      about = aboutHTML('What is this?', [], `<p>These budget lines are not a bureau on ${selfPos()}${CFG.org_as_of ? ` ${esc(CFG.org_as_of)}` : ''} org chart. They are budget groups the ${esc(O.departments[di].name)} department manages${groupsShown.length ? `, printed in the budget book as: ${esc(groupsShown.join('; '))}` : ''}.</p>`);
    } else {
      const q = /^Bureau\b/.test(unit.name) ? 'What does this bureau do?' : /^Office\b/.test(unit.name) ? 'What does this office do?' : `What does ${unit.name} do?`;
      about = aboutHTML(q, unit.desc);
    }
    const thin = !!(D.granularity && D.granularity[key(S.y, S.m)] === 'department');
    // A bureau that both takes in and spends (the City's utility bureaus, most County departments) shows both totals,
    // and its line table splits them with the chips; it has no parts of its own for a flow to list.
    const side = (kk, kind) => (S.k === kind ? (kk === k ? selRows : cmpRows) : scoped(kk, { unit: ui, kind }));
    const incCmpRows = S.c ? side(S.c, 'revenue') : [], outCmpRows = S.c ? side(S.c, 'expense') : [];
    const outT = totalOf(side(k, 'expense'), k), incT = totalOf(side(k, 'revenue'), k);
    const both = outT.v > 0 && incT.v > 0 ? {
      out: outT, outCmp: S.c ? totalOf(outCmpRows, S.c) : null,
      inc: incT, incCmp: S.c ? totalOf(incCmpRows, S.c) : null,
      items: [], inGroups: [],
      allSel: scoped(k, { unit: ui, any: true }), allCmp: S.c ? scoped(S.c, { unit: ui, any: true }) : [],
    } : null;
    const sub = [esc(O.departments[di].name), unit.division ? `${esc(unit.division)}${esc(V('division_suffix'))}` : '', ...funds, lineCountText(both ? both.allSel : selRows, both ? both.allCmp : cmpRows)].filter(Boolean).join(' · ');
    const v = entityView({ title: name, subtitle: thin ? SENT('proposed_total_only', 'The proposed report prints this department total only.') : sub, selRows, cmpRows, crumbs: [{ label: 'Home', href: homeHash() }, { label: O.departments[di].name, href: deptHash(di) }, { label: name }], changes: thin ? thinDeptChangesHTML(di, ui) : deptChangesHTML(di, ui), scope, about: electedLineHTML(unit) + about, both, audit: auditedUnitHTML(ui) });
    return { ...v, after: () => { entityCharts(selRows, cmpRows, v.cats); mountMergedFlow(); if (!thin) mountLines(both ? both.allSel : selRows, both ? both.allCmp : cmpRows, true); loadBta(); } };
  }

  /* ---------- What changed (/<route>/changes) ----------
     Reads <paths.data>changes.json (scripts/changes.py): per comparison (newest Revised or Proposed against the
     prior year's Projected, the latest Actual, or the Proposal), totals by fund, category, department and bureau,
     every changed line, shifts between funds found in the city's line notes, and position counts per bureau with
     the artifacts that make printed schedules differ. Every amount links to its page in the budget book. */
  let CH = null;
  const changesHash = (over) => eh(`changes?${query(over)}`);
  const WC_TOP = 10;
  const vOf = (x) => (x ? x.v : 0);
  /* Short money for sentences and tiles: $87.8M, $1.25M (a second decimal when one would be more than 2.5% off), $148K. */
  const mny = (n) => {
    const a = Math.abs(n), sg = n < 0 ? MINUS : '';
    if (a >= 1e6) { const one = +(a / 1e6).toFixed(1); return `${sg}$${Math.abs(one * 1e6 - a) / a > 0.025 ? (a / 1e6).toFixed(2) : one.toFixed(1)}M`; }
    if (a >= 1e3) return `${sg}$${Math.round(a / 1e3)}K`;
    return `${sg}$${Math.round(a)}`;
  };
  const sgn = (n, f) => (n > 0 ? '+' : n < 0 ? '−' : '') + f(Math.abs(n));
  const fmtN = (n) => (Math.round(n * 100) / 100).toLocaleString('en-US', { maximumFractionDigits: 2 });
  const lnk = (x, text) => (x && x.d != null ? srcDoc(text ?? money(x.v), x.d, x.p) : (text ?? money(vOf(x))));
  // A percent that rounds to 0.0 carries no sign: "−$22K (−0.0%)" read as a cut of nothing. It prints "(0.0%)", as fmtPct does.
  const sgnPct = (p) => (Math.abs(p) < 0.05 ? '0.0' : sgn(p, (x) => x.toFixed(1)));
  const deltaHTML = (d, base, f = money) => { const p = base ? (d / Math.abs(base)) * 100 : null; return `<span class="${d > 0 ? 'up' : d < 0 ? 'down' : 'flat'}">${d === 0 ? 'No change' : sgn(d, f)}${p == null || d === 0 ? '' : `<span class="pct"> (${sgnPct(p)}%)</span>`}</span>`; };
  const nDelta = (d) => `<span class="${d > 0 ? 'up' : d < 0 ? 'down' : 'flat'}">${Math.abs(d) < 0.005 ? '0' : sgn(d, fmtN)}</span>`;

  /* Which comparison: <Budget year>~<Compare with>, any two figures the site has. changes.json's precomputed comparisons
     (which also carry positions, department summaries and shifts between funds) are used where they exist; any other
     pair is built here by buildComparison(). With no comparison chosen, the usual default (defaultCompare), else the
     nearest other figure. The County keeps its precomputed comparisons only. */
  function changeCmp() {
    if (!CH) return null;
    if (!has('changes_any_pair')) {
      const to = key(D.newest_year, S.m);
      let id = `${to}~${S.c}`;
      if (!CH.comparisons[id]) id = Object.keys(CH.comparisons).find((x) => x.startsWith(`${to}~`)) || CH.default;
      return CH.comparisons[id] ? { id, ...CH.comparisons[id] } : null;
    }
    const to = key(S.y, S.m);
    if (!D.series[to]) return null;
    const from = compareOk(to, S.c) ? S.c : wcDefaultFrom(to);
    if (!from) return null;
    const id = `${to}~${from}`;
    if (CH.comparisons[id]) return { id, ...CH.comparisons[id] };
    const c = { id, ...buildComparison(to, from), ...pairPositions(to, from) };
    c.summary = cmpSummary(c);
    return c;
  }

  /* Positions for a pair changes.json doesn't hold: positions.json (scripts/changes.py build_positions) has the same
     positions block for every pair of position schedules. It is fetched the first time What changed is drawn (never on
     the other pages), then the page is drawn again. seriesSchedule(k): the newest year's figure uses its own column of
   * the newest book's schedule ("<newest year>|revised"); any other year's figure (Actual, Amended, Projected…) that year's
   * book's schedule ("<year>"). pairPositions() returns { positions } or a one-line { posNote }, or { posLoading }. */
  let POS; // undefined: not asked for yet; 'loading'; null: none for this entity (or it failed); else positions.json
  const seriesSchedule = (k) => { const { y } = parseKey(k); return y === D.newest_year ? k : String(y); };
  function loadPositions() {
    if (POS !== undefined) return;
    const ent = ENT, has = (CFG.lazy_files || []).includes('positions');
    const done = (p) => {
      ENTCACHE[ent].POS = p;
      if (ENT !== ent) return;
      POS = p;
      if (!$('view').querySelector(route.name === 'changes' ? 'section[aria-busy="true"]' : route.name === 'dept' || route.name === 'bureau' ? 'section[data-pos-wait]' : 'none')) return; // only a page waiting for it
      const want = parseHash().q.get('s'), missing = want && !$(want);
      onRoute(false);
      if (missing && $(want)) { $(want).scrollIntoView(); $(want).focus({ preventScroll: true }); } // e.g. "How this is counted" opened from a link
    };
    if (!has) { POS = ENTCACHE[ent].POS = null; return; }
    POS = ENTCACHE[ent].POS = 'loading';
    fetch(`${CFG.data_path}positions.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null).then(done);
  }
  function pairPositions(to, from) {
    if (POS === undefined || POS === 'loading') return (CFG.lazy_files || []).includes('positions') ? { posLoading: true } : {};
    if (!POS) return {};
    const ts = seriesSchedule(to), fs = seriesSchedule(from);
    const none = [...new Set([to, from].filter((k, i) => !POS.schedules[[ts, fs][i]]).map((k) => parseKey(k).y))];
    if (none.length) return { posNote: `There is no position schedule for ${none.join(' or ')}.` };
    if (ts === fs) return { posNote: `Both figures use the ${esc(yl(parseKey(to).y))} position schedule, so the count of positions is the same.` };
    const P = POS.pairs[`${ts}~${fs}`];
    return P ? { positions: P } : {};
  }
  function wcDefaultFrom(to) {
    const { y, m } = parseKey(to);
    return defaultCompare(y, m) || compareKeys(to).find((k) => k !== to) || '';
  }

  /* buildComparison(toKey, fromKey): scripts/changes.py compare() in the browser, with the same shape as a changes.json
     comparison: { to, from, same_kind, lines, scopes }. Lines are matched by (account code, nth occurrence) in each
     series; a line row is [account, from v, d, p, to v, d, p] (nulls where absent). Per scope ("all" and each fund) and
     kind: total, by_dept, by_unit, by_cat (spending) or by_group and draw (income), up / down (top 10 by change, lines in
     both, draw lines left out), new / removed. Income membership is incomeAcct(), as wcTotal()'s ofKind() uses. */
  const cmpCache = new Map();
  const clean2 = (n) => Math.round(n * 100) / 100;
  function cmpLines(k) {
    const s = series(k), out = new Map(), seen = new Map();
    s.a.forEach((a, i) => {
      const code = D.accounts[a][0], nth = seen.get(code) || 0;
      seen.set(code, nth + 1);
      out.set(`${code}|${nth}`, { code, nth, e: [a, s.v[i], Array.isArray(s.doc) ? s.doc[i] : s.doc, s.p[i]] });
    });
    return out;
  }
  function cmpLink(entries) {
    const es = entries.filter(Boolean);
    if (!es.length) return null;
    const d = es[0][2];
    let p = Infinity;
    for (const e of es) if (e[2] === d && e[3] < p) p = e[3];
    return { v: clean2(es.reduce((t, e) => t + e[1], 0)), d, p };
  }
  function cmpTotalLink(scope, kind, k, entries) {
    const lk = cmpLink(entries);
    if (!lk || scope === 'all') return lk;
    const cands = D.printed.filter((x) => x.fund === scope && x.kind === kind && k in x.values);
    if (!cands.length) return lk;
    let best = cands[0];
    for (const x of cands) if (Math.abs(x.values[k] - lk.v) < Math.abs(best.values[k] - lk.v)) best = x;
    return { ...lk, d: best.doc, p: best.page };
  }
  function buildComparison(to, from) {
    const id = `${ENT}:${to}~${from}`;
    if (cmpCache.has(id)) return cmpCache.get(id);
    const F = cmpLines(from), T = cmpLines(to), revCat = D.categories.indexOf('Revenue');
    const keys = [...new Map([...F, ...T].map(([k, x]) => [k, x])).values()]
      .sort((a, b) => (a.code < b.code ? -1 : a.code > b.code ? 1 : a.nth - b.nth)).map((x) => `${x.code}|${x.nth}`);
    const lines = [], meta = [], every = [];
    for (const k of keys) {
      const f = F.get(k)?.e || null, t = T.get(k)?.e || null, a = (t || f)[0];
      const [code, name, fund, , bureau, cat] = D.accounts[a];
      const unit = O.codes[code.split('-')[0]];
      const info = { a, fund, cat, unit, dept: O.units[unit].dept, rev: cat === revCat, bureau, f, t,
        draw: drawCodes().has(code), delta: (t ? t[1] : 0) - (f ? f[1] : 0) };
      every.push(info);
      if (f && t && f[1] === t[1]) continue;
      info.i = lines.length;
      lines.push([a, ...(f ? f.slice(1) : [null, null, null]), ...(t ? t.slice(1) : [null, null, null])]);
      meta.push(info);
    }
    const scopes = {};
    for (const scope of ['all', ...[...new Set(every.map((e) => D.funds[e.fund]))].sort()]) {
      const fi = scope === 'all' ? null : D.funds.indexOf(scope);
      const inscope = every.filter((e) => fi == null || e.fund === fi), out = {};
      for (const kind of ['expense', 'revenue']) {
        // Income leaves out draws and transfers, and in All funds also charges to the City's own funds (incomeAcct).
        const ks = inscope.filter((e) => e.rev === (kind === 'revenue') && (!e.rev || incomeAcct(e.a, scope === 'all')));
        if (!ks.length) continue;
        const block = { total: { f: cmpTotalLink(scope, kind, from, ks.map((e) => e.f)), t: cmpTotalLink(scope, kind, to, ks.map((e) => e.t)) } };
        const group = (fn) => {
          const g = new Map();
          for (const e of ks) { const gk = fn(e); if (!g.has(gk)) g.set(gk, []); g.get(gk).push(e); }
          return [...g].map(([gk, es]) => [gk, cmpLink(es.map((e) => e.f)), cmpLink(es.map((e) => e.t))])
            .sort((x, y) => Math.abs(vOf(y[2]) - vOf(y[1])) - Math.abs(vOf(x[2]) - vOf(x[1])));
        };
        block.by_dept = group((e) => e.dept);
        block.by_unit = group((e) => e.unit);
        if (kind === 'expense') block.by_cat = group((e) => e.cat);
        else {
          // The book's printed revenue group (budget.json `bureaus`), or the income source when the government's
          // government.yaml sets display.income_group_by: source (CFG.income_group_by). Source names are strings;
          // `by_group_of` says which the rows are.
          if (CFG.income_group_by === 'source' && D.income_sources && (D.income_sources.names || []).length) {
            block.by_group = group((e) => sourceOf({ ai: e.a, bureau: e.bureau }));
            block.by_group_of = 'source';
          } else block.by_group = group((e) => e.bureau);
          const dl = inscope.filter((e) => e.rev && e.draw);
          if (dl.length) block.draw = { f: cmpLink(dl.map((e) => e.f)), t: cmpLink(dl.map((e) => e.t)) };
        }
        const inKs = new Set(ks), changed = meta.filter((m) => inKs.has(m));
        const both = changed.filter((m) => m.f && m.t && !m.draw);
        block.up = both.filter((m) => m.delta > 0).sort((x, y) => y.delta - x.delta).slice(0, WC_TOP).map((m) => m.i);
        block.down = both.filter((m) => m.delta < 0).sort((x, y) => x.delta - y.delta).slice(0, WC_TOP).map((m) => m.i);
        const nw = changed.filter((m) => !m.f).sort((x, y) => y.delta - x.delta), gone = changed.filter((m) => !m.t).sort((x, y) => x.delta - y.delta);
        block.new = { n: nw.length, v: clean2(nw.reduce((s, m) => s + m.delta, 0)), i: nw.map((m) => m.i) };
        block.removed = { n: gone.length, v: clean2(gone.reduce((s, m) => s - m.delta, 0)), i: gone.map((m) => m.i) };
        out[kind] = block;
      }
      scopes[scope] = out;
    }
    const pt = parseKey(to), pf = parseKey(from);
    const c = { to, from, same_kind: pt.m === pf.m || pt.y === pf.y, lines, scopes };
    cmpCache.set(id, c);
    return c;
  }

  /* cmpSummary(c): scripts/changes.py summaries() in the browser, for a comparison built here (changes.json's own carry
     `summary`). Same shape: summary[scope].d|u[<index>] = { net, drivers | cat_drivers, opp, cat_opp, pos, shifts } with
     line indexes into c.lines, scopes "all" plus each fund (bureaus only under "all"). The positions part reads c.positions,
     which arrives after positions.json loads, so the result is cached per comparison and per whether positions are in. */
  const SUM_SHARE = 0.15, SUM_COVER = 0.5; // changes.py DRIVER_SHARE, DRIVER_COVER
  const sumCache = new Map();
  function cmpSummary(c) {
    const ck = `${ENT}:${c.id}${c.positions ? ':p' : ''}`;
    if (sumCache.has(ck)) return sumCache.get(ck);
    const P = c.positions, revCat = D.categories.indexOf('Revenue'), gf = D.funds[0] || '';
    const infos = c.lines.map((ln) => { const a = D.accounts[ln[0]]; return { f: a[2], u: O.codes[a[0].split('-')[0]], cat: a[5] }; });
    const delta = (i) => (c.lines[i][4] || 0) - (c.lines[i][1] || 0);
    const sumD = (l) => l.reduce((t, i) => t + delta(i), 0);
    const topOf = (l) => l.reduce((b, i) => (Math.abs(delta(i)) > Math.abs(delta(b)) ? i : b), l[0]);
    const catRow = (cat, dv, l) => { const ln = c.lines[topOf(l)]; return ln[5] != null ? [cat, clean2(dv), ln[5], ln[6]] : [cat, clean2(dv), ln[2], ln[3]]; };
    const crossY = parseKey(c.from).y !== parseKey(c.to).y;
    const out = {};
    for (const scope of ['all', ...Object.keys(c.scopes).filter((x) => x !== 'all')]) {
      const fi = scope === 'all' ? null : D.funds.indexOf(scope);
      const groups = O.departments.map((_, g) => ['d', g]);
      if (scope === 'all') O.units.forEach((_, g) => groups.push(['u', g]));
      const block = { d: {}, u: {} };
      for (const [kind, g] of groups) {
        const inGroup = (u) => u != null && (kind === 'd' ? O.units[u].dept === g : u === g);
        const inFund = (f) => fi == null || f === fi;
        const idx = infos.map((x, i) => i).filter((i) => infos[i].cat !== revCat && inFund(infos[i].f) && inGroup(infos[i].u));
        const net = clean2(sumD(idx)), r = { net };
        if (net) {
          const sign = net > 0 ? 1 : -1;
          const ranked = idx.filter((i) => delta(i) * sign > 0).sort((x, y) => -delta(x) * sign - -delta(y) * sign);
          r.drivers = ranked.slice(0, 3).filter((i, n) => n === 0 || Math.abs(delta(i)) >= SUM_SHARE * Math.abs(net));
          r.opp = idx.filter((i) => delta(i) * sign < 0).sort((x, y) => delta(x) * sign - delta(y) * sign).slice(0, 2);
          if (sumD(r.drivers) * sign < SUM_COVER * Math.abs(net)) {
            const byCat = new Map();
            for (const i of idx) { const k = infos[i].cat; if (!byCat.has(k)) byCat.set(k, []); byCat.get(k).push(i); }
            const cs = [...byCat].map(([k, l]) => [k, sumD(l), l]);
            r.cat_drivers = [...cs].sort((x, y) => -x[1] * sign - -y[1] * sign).slice(0, 3)
              .filter((x, n) => x[1] * sign > 0 && (n === 0 || Math.abs(x[1]) >= SUM_SHARE * Math.abs(net))).map(([k, dv, l]) => catRow(k, dv, l));
            r.cat_opp = [...cs].sort((x, y) => x[1] * sign - y[1] * sign).filter((x) => x[1] * sign < 0).slice(0, 2).map(([k, dv, l]) => catRow(k, dv, l));
            delete r.drivers;
          }
        }
        if (P) {
          const rows = P.rows.filter((x) => (fi == null || x[0] === fi) && inGroup(x[1]));
          if (rows.length) {
            const tot = (i, cls = null) => clean2(rows.filter((x) => cls == null || x[2] === cls).reduce((t, x) => t + x[i], 0));
            const pos = { f: tot(3), t: tot(4), af: tot(5), at: tot(6), by_cls: {} };
            for (const cls of P.classes) if (rows.some((x) => x[2] === cls)) pos.by_cls[cls] = [tot(3, cls), tot(4, cls)];
            let mi = 0, mo = 0, miss = 0;
            for (const a of P.artifacts) {
              if (a.kind === 'moved') {
                const n = Object.values(a.n).reduce((t, x) => t + x, 0);
                const destIn = inGroup(a.unit) && (fi == null || D.funds[fi] === a.fund), srcIn = inGroup(a.from_unit) && (fi == null || D.funds[fi] === a.from_fund);
                if (destIn && !srcIn) mi += n; else if (srcIn && !destIn) mo += n;
              } else if (a.kind === 'missing_schedule' && inGroup(a.unit) && (fi == null || D.funds[fi] === a.fund)) miss += a.side === 'from' ? a.n_other : -a.n_other;
            }
            r.pos = { ...pos, moved_in: clean2(mi), moved_out: clean2(mo), missing: clean2(miss) };
          }
        }
        if (crossY && CH.shifts) {
          const sh = CH.shifts.map((x, j) => j).filter((j) => { const x = CH.shifts[j]; return (x.from_fund === gf || x.to_fund === gf) && (fi == null || [x.from_fund, x.to_fund].includes(D.funds[fi])) && (inGroup(x.from.unit) || (x.to && inGroup(x.to.unit))); });
          if (sh.length) r.shifts = sh;
        }
        if (Object.keys(r).length > 1 || net) block[kind][String(g)] = r;
      }
      out[scope] = block;
    }
    sumCache.set(ck, out);
    return out;
  }
  const revisionCmp = () => (CH ? CH.comparisons[`${D.newest_year}|revised~${D.newest_year}|proposed`] || null : null);
  const kindOf = (k) => parseKey(k).m;
  const crossYear = (c) => parseKey(c.from).y !== parseKey(c.to).y;
  const bud = (k) => (kindOf(k) === 'budget' ? `${yl(parseKey(k).y)} budget` : `${seriesLabel(k)} budget`); // "<year> budget" (a plain Budget figure is already called Budget)
  const labelIsBudget = (k) => /budget$/i.test(seriesLabel(k)); // the series' own label already ends in "budget"
  function fromPhrase(c, spend = true) {
    const { y, m } = parseKey(c.from);
    if (m === 'projected') return `${esc(V('self_reference'))} expects to ${spend ? 'spend' : 'collect'} in ${yl(y)}`;
    if (m === 'actual') return `${esc(V('self_reference'))} ${spend ? 'spent' : 'collected'} in ${yl(y)}`;
    return `the ${bud(c.from)}`;
  }
  /* The start of the headline: what the Budget year's figure spends or takes in. An Actual or Projected figure is what the
     city spent or expects to spend, not a budget. */
  function toSubject(c, t, where, spend = true) {
    const { y, m } = parseKey(c.to), amt = t ? fig(t, { text: mny(t.v) }) : money(0);
    if (m === 'actual') return `In ${yl(y)} the city ${spend ? 'spent' : 'collected'} ${amt} ${where}`;
    if (m === 'projected') return `In ${yl(y)} the city expects to ${spend ? 'spend' : 'collect'} ${amt} ${where}`;
    if (spend) return `The ${esc(bud(c.to))} spends ${amt} ${where}`;
    return `The ${esc(seriesLabel(c.to))}${labelIsBudget(c.to) ? '' : ' budget'} takes in ${amt} ${where}`;
  }
  const scopeName = () => S.f || 'all';
  const fundWords = () => (S.f ? `from the ${esc(fn(S.f))}` : 'across all funds');
  const acctOf = (ln) => D.accounts[ln[0]];
  const unitOfLine = (ln) => O.codes[acctOf(ln)[0].split('-')[0]];
  const lineF = (ln) => (ln[1] == null ? null : { v: ln[1], d: ln[2], p: ln[3] });
  const lineT = (ln) => (ln[4] == null ? null : { v: ln[4], d: ln[5], p: ln[6] });
  const lineD = (ln) => (ln[4] || 0) - (ln[1] || 0);
  /* Totals on What changed come from the same lines and the same printed-total rule as the rest of the site
     (changes.json supplies which groups exist; the amounts shown are totalOf()). */
  function wcTotal(k, kind, fund = S.f, filter = null) {
    const fi = fund ? D.funds.indexOf(fund) : -1;
    const l = rows(k).filter((r) => ofKind(r, kind, fi < 0) && (fi < 0 || r.fund === fi) && (!filter || filter(r)));
    return l.length ? totalOf(l, k) : null;
  }
  const wcWhat = (kind, fund = S.f) => `${fn(fund) || 'All funds'} ${kind === 'revenue' ? 'income' : 'spending'}`;

  /* Shifts between funds that touch this scope (fund, and optionally one department). changes.json sums each shift only
     for the figures of its precomputed comparisons, so another pair shows none. */
  /* A shift belongs to a pair only where the move has happened between its two figures: the work had money in the old
     fund in the earlier figure, and the later figure has it in the new fund (its lines there, or the bill back where the
     new fund shows no separate lines). The City's 2027 moves are on the 2027 pairs only: 2025 Actual → 2026 Projected has
     every figure on the old fund's side and none on the new, so no card there says "Now: $0". */
  function shiftApplies(s, c) {
    if (!(c.from in s.from.values) || !vOf(s.from.values[c.from])) return false;
    const now = s.to?.values || s.billed?.values;
    if (now) return c.to in now && !!vOf(now[c.to]);
    return c.to in s.from.values && vOf(s.from.values[c.to]) < vOf(s.from.values[c.from]);
  }
  function shiftsFor(c, fund, dept = null, unit = null) {
    if (!CH || !crossYear(c)) return [];
    const inDept = (u) => u != null && O.units[u].dept === dept;
    return CH.shifts.filter((s) => shiftApplies(s, c) && (!fund || s.from_fund === fund || s.to_fund === fund) && (dept == null || inDept(s.from.unit) || inDept(s.to?.unit))
      && (unit == null || s.from.unit === unit || s.to?.unit === unit));
  }
  /* Positions that moved between funds with their work. For one fund: moved in / out of it. For all funds a move
     changes no total (it leaves one fund and arrives in another), so into/out stay 0 and `between` counts them. */
  function movedPositions(P, cls, fund) {
    let into = 0, out = 0, between = 0;
    for (const a of (P?.artifacts || [])) {
      if (a.kind !== 'moved') continue;
      const n = a.n[cls] || 0;
      if (!fund) between += n;
      else {
        if (a.fund === fund) into += n;
        if (a.from_fund === fund) out += n;
      }
    }
    return { into, out, between };
  }
  const posClass = (P) => (P.classes.includes('FT') ? 'FT' : 'ALL');
  const clsWord = (cls, plural = true) => (cls === 'FT' ? `full-time position${plural ? 's' : ''}` : cls === 'PT' ? `part-time position${plural ? 's' : ''}` : `position${plural ? 's' : ''}`);

  function headlineSentence(c, sc) {
    const ex = sc.expense; if (!ex) return '';
    const t = wcTotal(c.to, 'expense'), f = wcTotal(c.from, 'expense'), d = vOf(t) - vOf(f), p = vOf(f) ? Math.abs(d / vOf(f)) * 100 : null;
    let s = `${toSubject(c, t, fundWords())}, `
      + (d === 0 ? `the same as ${fromPhrase(c)}.` : `${mny(Math.abs(d))}${p == null ? '' : ` (${p.toFixed(1)}%)`} ${d > 0 ? 'more' : 'less'} than ${fromPhrase(c)}.`);
    if (S.f) {
      const ins = shiftsFor(c, S.f).filter((x) => x.to_fund === S.f && x.to?.values);
      const amt = ins.reduce((a, x) => a + vOf(x.to.values[c.to]), 0);
      if (amt > 0) {
        const from = [...new Set(ins.map((x) => x.from_fund))];
        const what = ins.map((x) => esc(x.to.label || x.from.label));
        s += ` ${d > 0 && amt <= d ? `${mny(amt)} of that is` : `That includes ${mny(amt)} of`} ${what.length > 1 ? what.slice(0, -1).join(', ') + ' and ' + what[what.length - 1] : what[0]} work moved from the ${from.length === 1 ? esc(from[0]) : 'other funds'}.`;
      }
    }
    const dr = sc.revenue?.draw;
    if (dr && vOf(dr.t) > 0) {
      const P = drawParts(c.to, vOf(dr.t));
      const dc = P ? ` ${drawDC(P, mny)}` : '';
      const amt = P ? srcDoc(mny(P.res.v + P.dc.v), P.res.d, P.res.p) : lnk(dr.t, mny(vOf(dr.t)));
      s += ` ${S.f ? `It\'s paid for by drawing ${amt} from the ${esc(reserveFund())}` : `The ${pfName()}\'s gap is paid for by drawing ${amt} from the ${esc(reserveFund())}`}${dc}.`;
    } else {
      // No reserve-draw figure to read: where the year's resolution states the balance it spends down (the
      // County), say the same thing from the resolution, so a rise never ends without naming what pays for it.
      // A form that prints other financing sources beside its revenues (the School District) says what fills the
      // gap there: borrowing and transfers in, which the site does not count as income.
      const g = countyGapParts(c.to);
      if (g && countyGapCover(c.to)) s += ` It spends ${mny(g.gap)} more than it takes in, and draws that from the ${esc(pfName())}\'s balance.${countyGapLink(c.to)}`;
      else s += financingSentence(c.to);
    }
    // The last thing said is what it does to a resident's bill: the paragraph's closing fact, not a clause in
    // the middle of the accounting. One sentence, from the same rows the tax tiles read.
    s += taxSentence(c.to);
    return s;
  }

  /* The Income view's headline: what the newest budget takes in, against the comparison. The tax changes behind it are
     tiles below it (taxTiles); never the draw, which is not income. */
  function incomeSentence(c) {
    const t = wcTotal(c.to, 'revenue'), f = wcTotal(c.from, 'revenue'), d = vOf(t) - vOf(f), p = vOf(f) ? Math.abs(d / vOf(f)) * 100 : null;
    return `${toSubject(c, t, S.f ? `in the ${esc(S.f)}` : 'across all funds', false)}, `
      + (d === 0 ? `the same as ${fromPhrase(c, false)}.` : `${mny(Math.abs(d))}${p == null ? '' : ` (${p.toFixed(1)}%)`} ${d > 0 ? 'more' : 'less'} than ${fromPhrase(c, false)}.`);
  }
  // The lede follows what the scope holds, not a switch: a fund with only income lines (the City's General Revenue) is
  // described in income, every other scope in spending, with income in its own section below.
  const ledeFor = (c, sc) => (!sc.expense && sc.revenue ? incomeSentence(c) : headlineSentence(c, sc));

  /* A line far above the years either side of it (lineSpikes) in either budget being compared: the generated note, and
     how much of the change it accounts for ("Leaving that line out, income rises rather than falling"). */
  function spikeWCNote(c, kind, { brief = false } = {}) {
    const word = kind === 'revenue' ? 'income' : 'spending';
    return [c.from, c.to].flatMap((k) => spikesIn(kind, {}, k)).map((s) => {
      const other = s.k === c.from ? c.to : c.from;
      const ol = rows(other).filter((r) => r.fund === s.fund && r.code === s.code), ov = sum(ol);
      const d = vOf(wcTotal(c.to, kind)) - vOf(wcTotal(c.from, kind));
      const rest = d - (s.k === c.from ? ov - s.v : s.v - ov);
      const there = ol.length ? `${esc(seriesLabel(other))} has ${src(mny(ov), other, ol[0].d, ol[0].p)}` : `${esc(seriesLabel(other))} has no such line`;
      const moves = (x, ing) => (Math.round(x) === 0 ? (ing ? 'staying the same' : 'stays the same') : `${x > 0 ? (ing ? 'rising' : 'rises') : (ing ? 'falling' : 'falls')} ${mny(Math.abs(x))}`);
      // Brief beside Totals by Year (which carries the full note): only what the line does to this comparison.
      if (brief) return `<p class="wc-spike">Leaving out ${esc(s.name)}, which stands out in ${esc(seriesLabel(s.k))} (${src(mny(s.v), s.k, s.d, s.p)}), ${word} ${moves(rest, false)} rather than ${moves(d, true)}.</p>`;
      return `<p class="wc-spike"><strong>${esc(yl(parseKey(s.k).y))} stands out:</strong> ${spikeSentence(s, kind)}; ${there}. Leaving that line out, ${word} ${moves(rest, false)} rather than ${moves(d, true)}.${spikeContext(s)}</p>`;
    }).join('');
  }

  /* The draw's label and its parts in a comparison (see drawParts). */
  const drawLabel = (c, dr) => (drawParts(c.to, vOf(dr.t)) || drawParts(c.from, vOf(dr.f)) ? `Drawn from the ${esc(reserveFund())} (the ${drawQuoted()} lines)` : `Drawn from the ${esc(reserveFund())} (the ${drawQuoted()} line)`);
  function drawSplitNote(c, dr) {
    const parts = [[c.from, dr.f], [c.to, dr.t]].map(([k, x]) => [k, drawParts(k, vOf(x))]).filter(([, P]) => P);
    return parts.length ? ` (${parts.map(([k, P]) => `${esc(seriesLabel(k))}: ${srcDoc(money(P.dc.v), P.dc.d, P.dc.p)} of it from ${dcSource()}`).join('; ')})` : '';
  }

  /* Two different kinds of figure in different years (e.g. a proposal against actual spending): say so, and offer the
     other usual comparison where the site has one (a year-end estimate ↔ the latest actual before the Budget year). */
  const figureWhat = (m, y) => (y != null && adoptionOf(y, m) ? 'an adopted budget' : null) || ({ proposed: 'a proposal', revised: 'a proposal', projected: 'a year-end estimate', amended: 'an amended budget', adopted: 'an adopted budget', budget: 'a budget', projection: 'a projection' }[m]
    || (m === 'actual' ? (isReserve() ? 'an actual year-end balance' : S.k === 'revenue' ? 'actual income' : 'actual spending') : LABEL[m].toLowerCase()));
  function badgeHTML(c) {
    if (c.same_kind) return '';
    const fm = kindOf(c.from), ty = parseKey(c.to).y, tw = has('changes_any_pair') ? figureWhat(kindOf(c.to), ty) : 'a proposal', fw = figureWhat(fm, parseKey(c.from).y);
    if (tw === fw) return '';
    // Where every pair is listed (changes_any_pair) the alternative comes from the years the site has; otherwise
    // from the pairs the government's changes data holds.
    const altK = has('changes_any_pair')
      ? fm === 'projected' ? Object.keys(D.series).filter((k) => kindOf(k) === 'actual' && parseKey(k).y < ty).sort((a, b) => parseKey(b).y - parseKey(a).y)[0]
      : fm === 'actual' ? [key(ty - 1, 'projected')].find((k) => D.series[k]) : null
      : Object.keys(CH.comparisons).filter((x) => x.startsWith(`${c.to}~`) && x !== c.id && crossYear(CH.comparisons[x])).map((x) => x.split('~')[1]).find((k) => kindOf(k) === (fm === 'projected' ? 'actual' : 'projected'));
    const sw = altK && altK !== c.to && altK !== c.from ? ` <a class="wc-switch" href="${esc(currentHash()({ c: altK }))}">Compare with ${esc(seriesLabel(altK))} instead</a>` : '';
    return `<p class="wc-badge"><span class="wc-badge-tag">Comparing ${tw} with ${fw}</span>${sw}</p>`;
  }

  function tilesHTML(c, sc, { foot = true, home = false } = {}) {
    const tiles = [];
    const ex = sc.expense, notes = new Map();
    const fx = (t, kind) => (t ? fig(t, { notes, what: wcWhat(kind) }) : money(0));
    if (ex && S.k !== 'revenue') {
      const up = largestDeptTile(c, sc, 'up');
      if (up) tiles.push([...up, 'pair']);
      const down = largestDeptTile(c, sc, 'down');
      if (down) tiles.push([...down, 'pair']);
    }
    // On the Overview the tax tile is dropped where "What it costs you" is on the page: it would say the same rates.
    // The positions tile is dropped where the Staff summary carries fact b: the same schedule, the same wording
    // (posTileFacts). The What changed page keeps both.
    const ttl = home && taxTiles(key(S.y, S.m)).length ? null : taxChangeTile(c.to);
    if (ttl) tiles.push(ttl);
    // Lead with the real change (new positions, cut or none), then what moved between funds with its work, then the
    // schedule's own count: the gross change (real change plus moves) reads as hiring, which it is not.
    const pos = home ? null : posTileFacts(c);
    if (pos) tiles.push([pos.cls === 'FT' ? 'Full-time positions' : 'Positions', nDelta(pos.real), `${pos.lead}${pos.parts.length ? `; ${pos.parts.join('; ')}` : ''}. ${pos.counted}`]);
    const rc = parseKey(c.to).y === D.newest_year ? revisionCmp() : null; // the newest year's proposal and its revision
    const rk = S.k === 'revenue' && rc?.scopes[scopeName()]?.revenue ? 'revenue' : 'expense';
    if (rc?.scopes[scopeName()]?.[rk]) {
      const pf = wcTotal(rc.from, rk), pt = wcTotal(rc.to, rk);
      tiles.push(['Revision vs. proposal', deltaHTML(vOf(pt) - vOf(pf), vOf(pf), mny), `Proposed ${fx(pf, rk)} → Revised ${fx(pt, rk)}`]);
    }
    // The 6% tax revenue limit for the figure being read (Proposed or Revised), General Fund or All funds.
    const tl = tlScope() ? taxLimitFlag(tlTest(parseKey(c.to).y, parseKey(c.to).m)) : '';
    return `${tileListHTML(tiles)}${tl}${foot ? gapNotes(notes) : ''}`;
  }

  function shiftCard(s, c) {
    const fv = s.from.values[c.from], tv = s.to?.values?.[c.to], pos = s.positions?.[c.id];
    const unitName = (u) => (u == null ? '' : esc(O.units[u].name));
    const posTxt = pos ? Object.entries(pos).map(([cls, n]) => `${fmtN(n)} ${clsWord(cls, n !== 1)}`).join(' and ') : '';
    const notes = s.evidence.map((e) => `<li><q>${esc(e.t)}</q> ${srcDoc('City\'s note', e.d, e.p)}${e.n > 1 ? `<span class="muted"> (on ${e.n} lines)</span>` : ''}</li>`).join('');
    let to = '';
    if (s.to?.values) to = `<p><strong>Now:</strong> ${lnk(tv)} in ${esc(seriesLabel(c.to))}, ${esc(s.to_fund)}, ${unitName(s.to.unit)}${s.to.orgs.length ? ` (org ${s.to.orgs.join(', ')})` : ''}.</p>`;
    else if (s.to) to = `<p><strong>Now:</strong> done by the ${unitName(s.to.unit)} in the ${esc(s.to_fund)}. Its cost there is not on separate lines.</p>`;
    const billed = s.billed ? `<p>The ${esc(s.from_fund)} now pays it back: ${lnk(s.billed.values[c.to])} in ${esc(seriesLabel(c.to))}${s.billed.reimb ? `, received by the ${esc(s.to_fund)} as “${esc(s.billed.reimb.name)}” (${lnk(s.billed.reimb.values[c.to])})` : ''}.</p>` : '';
    const left = s.from.values[c.to] && vOf(s.from.values[c.to]) ? ` ${lnk(s.from.values[c.to])} stays there in ${esc(seriesLabel(c.to))}.` : '';
    const mism = s.note_org_mismatch ? `<p class="muted">The city's note names org ${esc(s.note_orgs.join(', '))}; the matching new lines are in org ${esc(s.to.orgs.join(', '))}.</p>` : '';
    return `<li class="wc-shift"><h3>${esc(s.from.label)}: ${esc(s.from_fund)} → ${esc(s.to_fund)}</h3>
      <p><strong>Before:</strong> ${lnk(fv)} in ${esc(seriesLabel(c.from))}, ${esc(s.from_fund)}, ${unitName(s.from.unit)} (org ${esc(s.from.orgs.join(', '))}).${left}</p>
      ${to}${billed}${posTxt ? `<p><strong>Positions:</strong> ${posTxt} moved with the work.</p>` : ''}${mism}
      <details class="wc-ev"><summary>The city's notes</summary><ul>${notes}</ul></details></li>`;
  }
  function shiftsHTML(c, dept = null, unit = null, fund = S.f) {
    const list = shiftsFor(c, fund, dept, unit);
    if (!list.length) return '';
    const into = fund ? list.filter((s) => s.to_fund === fund) : [], out = fund ? list.filter((s) => s.from_fund === fund) : [];
    const block = (title, l, id) => (l.length ? `<section class="panel wc-moved" aria-labelledby="${id}"><h2 class="total-label" id="${id}">${title}</h2>
      ${fund === DEFAULT_FUND || !fund ? defineMoved() : ''}${id === 'wc-in' || id === 'wc-out' ? shiftFlowHTML(l, c, fund, id === 'wc-in') : ''}<ul class="wc-shifts">${l.map((s) => shiftCard(s, c)).join('')}</ul></section>` : '');
    if (!fund) return block('Moved between funds', list, 'wc-mv');
    return block(`Moved into the ${esc(fund)}`, into, 'wc-in') + block(`Moved out of the ${esc(fund)}`, out, 'wc-out');
  }
  /* The moves above the cards as one ruled line each: the fund the work came from, the count that moved with it (linked to
     the position schedule that prints it) over an arrow with the work's name under it, and the fund it went to. A move the
     pair names no positions for is drawn in dollars, with a dashed arrow, rather than as a count of nought. The total is
     this site's own sum of the counts in view. The cards keep the dollars, the org numbers and the notes they quote. */
  function shiftFlowHTML(list, c, fund, inOut) {
    const arts = (c.positions?.artifacts || []).filter((a) => a.kind === 'moved');
    const lines = [], counts = [], classes = new Set();
    for (const s of list) {
      const pos = s.positions?.[c.id] || null;
      if (pos) {
        const cls = pos.FT != null ? 'FT' : Object.keys(pos)[0], n = pos[cls];
        // The same book page the cards' "Positions" line comes from: matched by unit and fund, since one note prints its
        // org number with a digit too many.
        const a = arts.find((x) => x.from_unit === s.from.unit && x.from_fund === s.from_fund && (!s.to_fund || x.fund === s.to_fund));
        counts.push(n); classes.add(cls);
        lines.push(`<li class="fl-line"><span class="fl-fund">${esc(s.from_fund)}</span>
          <span class="fl-mid"><span class="fl-count">${a ? srcDoc(fmtN(n), a.d, a.p) : fmtN(n)}<small> ${clsWord(cls)}</small></span><span class="fl-arrow" aria-hidden="true"></span><span class="fl-work">${esc(s.from.label)}</span></span>
          <span class="fl-fund to">${esc(s.to_fund)}</span></li>`);
      } else {
        const fv = s.from.values?.[c.from], tv = s.to?.values?.[c.to];
        if (!fv && !tv) continue;
        lines.push(`<li class="fl-line"><span class="fl-fund">${esc(s.from_fund)}</span>
          <span class="fl-mid"><span class="fl-count fl-money">${lnk(fv)} → ${lnk(tv)}</span><span class="fl-arrow dash" aria-hidden="true"></span><span class="fl-work">${esc(s.from.label)} · dollars, no positions named</span></span>
          <span class="fl-fund to fl-out">${esc(s.to_fund)}</span></li>`);
      }
    }
    if (!lines.length) return '';
    const cls = classes.has('FT') ? 'FT' : [...classes][0] || 'FT', tot = counts.reduce((a, b) => a + b, 0);
    const head = `${clsWord(cls)} moved ${inOut ? 'into' : 'out of'} the ${fund}, ${seriesLabel(c.to)} against ${seriesLabel(c.from)}`;
    return `<ul class="fl-lines" aria-label="${esc(head)}">${lines.join('')}</ul>
      ${counts.length ? `<p class="fl-sum"><b>${fmtN(tot)}</b> ${clsWord(cls, tot !== 1)} moved ${inOut ? 'in' : 'out'} ${CALC_TAG}: ${counts.map(fmtN).join(' + ')}.</p>` : ''}`;
  }
  const defineMoved = () => (SENT('moved_definition') ? `<details class="define"><summary>Why this matters</summary><p>${SENT('moved_definition').replace(/\{primary\}/g, () => pfName())}</p><p class="define-more"><a href="${termHref('terms-funds')}">Every fund, and which are paid for by taxes →</a></p></details>` : '');

  /* Diverging bars: one row per group, the bar grows right for an increase and left for a decrease. */
  function divBars(rows, c, id, { title, note = '' }) {
    const items = rows.map((r) => ({ ...r, d: vOf(r.t) - vOf(r.f) })).filter((r) => r.d !== 0).sort((a, b) => b.d - a.d);
    if (!items.length) return '';
    const max = Math.max(...items.map((r) => Math.abs(r.d)));
    const bars = items.map((r) => {
      const w = (Math.abs(r.d) / max) * 100;
      const label = r.href ? `<a href="${esc(r.href)}">${esc(r.label)}</a>` : esc(r.label);
      return `<li><span class="wc-bl">${label}</span><span class="wc-track" aria-hidden="true"><span class="wc-half wc-neg">${r.d < 0 ? `<i style="width:${w}%"></i>` : ''}</span><span class="wc-half wc-pos">${r.d > 0 ? `<i style="width:${w}%"></i>` : ''}</span></span><span class="wc-bv">${deltaHTML(r.d, null, mny)}</span></li>`;
    }).join('');
    const unchanged = rows.length - items.length;
    // Each figure is a total from totalOf(): printed where the book prints one for exactly that group, else calculated.
    const fCalc = allCalc(rows.map((r) => r.f)), tCalc = allCalc(rows.map((r) => r.t)), notes = new Map();
    const head = (label, calc) => `${esc(label)}${calc ? '<span class="calc-tag calc-head">calculated</span>' : ''}`;
    const cell = (x, calc, r) => (x ? fig(x, { tag: !calc, notes, what: r.label }) : '—');
    const table = `<details class="values"><summary>Show as a table</summary><div class="table-scroll"><table class="table tight"><thead><tr><th scope="col">${esc(title)}</th><th scope="col" class="num">${head(seriesLabel(c.from), fCalc)}</th><th scope="col" class="num">${head(seriesLabel(c.to), tCalc)}</th><th scope="col" class="num">Change</th></tr></thead>
      <tbody>${rows.map((r) => ({ ...r, d: vOf(r.t) - vOf(r.f) })).sort((a, b) => b.d - a.d).map((r) => `<tr><td>${esc(r.label)}</td><td class="num">${cell(r.f, fCalc, r)}</td><td class="num">${cell(r.t, tCalc, r)}</td><td class="num">${deltaHTML(r.d, vOf(r.f))}</td></tr>`).join('')}</tbody></table></div>${gapNotes(notes)}</details>`;
    return `<div class="wc-div" id="${id}">${note ? `<p class="wc-note">${note}</p>` : ''}<ul class="wc-bars">${bars}</ul>${unchanged ? `<p class="wc-note">${unchanged} unchanged.</p>` : ''}${table}</div>`;
  }

  /* County: where the book folded accounts together, say so under the line (changes.json `merges`; the evidence is in `account_changes`). */
  const mergeNote = (c, i) => {
    const m = (c.merges || []).find((x) => x.line === i);
    if (!m) return '';
    const codes = (l) => [...new Set(l.map((x) => (D.accounts[x[0]][0].split('-')[1] || '')))].join(', ');
    return `<span class="sub">Accounts merged: ${yl(parseKey(c.from).y)} ${esc(codes(m.f))} → ${yl(parseKey(c.to).y)} ${esc(codes(m.t))}; shown as one line in both years. <a class="known-link" href="${esc(eh('about?s=about-merges'))}">Details</a></span>`;
  };
  function lineTableHTML(c, idx, { caption, showFund = !S.f, empty = '' } = {}) {
    if (!idx.length) return empty;
    const body = idx.map((i) => {
      const ln = c.lines[i], a = acctOf(ln), u = unitOfLine(ln), d = lineD(ln);
      const sub = [a[0], unitLabel(u, D.categories[a[5]] === 'Revenue' ? 'revenue' : 'expense'), showFund ? fn(D.funds[a[2]]) : ''].filter(Boolean).map(esc).join(' · ');
      const drawNoteTxt = drawCodes().has(a[0]) ? `<span class="sub">${esc(ln[4] != null ? drawLineLabel(c.to, ln[4]) : drawLineLabel(c.from, ln[1]))}</span>` : lineTag(ln[0]) ? `<span class="sub line-tag">${esc(lineTag(ln[0]))}</span>` : '';
      return `<tr><td>${esc(a[1])}<span class="sub">${sub}</span>${drawNoteTxt}${mergeNote(c, i)}</td><td class="num hide-sm">${ln[1] == null ? '—' : lnk(lineF(ln))}</td><td class="num">${ln[4] == null ? '—' : lnk(lineT(ln))}<span class="wc-sm ${d > 0 ? 'up' : d < 0 ? 'down' : 'flat'}">${sgn(d, money)}</span></td><td class="num hide-sm">${deltaHTML(d, ln[1])}</td></tr>`;
    }).join('');
    return `<div class="table-scroll"><table class="table tight wc-lines">${caption ? `<caption>${caption}</caption>` : ''}<thead><tr><th scope="col">Line item</th><th scope="col" class="num hide-sm">${esc(seriesLabel(c.from))}</th><th scope="col" class="num">${esc(seriesLabel(c.to))}</th><th scope="col" class="num hide-sm">Change</th></tr></thead><tbody>${body}</tbody></table></div>`;
  }

  function positionsHTML(c, { dept = null, unit = null, compact = false, fund = S.f } = {}) {
    const P = c.positions;
    if (!P) return '';
    const fi = fund ? D.funds.indexOf(fund) : null;
    const rows = P.rows.filter((r) => (fi == null || r[0] === fi) && (dept == null || O.units[r[1]].dept === dept) && (unit == null || r[1] === unit));
    if (!rows.length) return '';
    const used = new Map();
    const ref = (i) => { if (!used.has(i)) used.set(i, used.size + 1); return used.get(i); };
    const tables = P.classes.map((cls) => {
      const rs = rows.filter((r) => r[2] === cls && (r[3] || r[4] || r[5] || r[6]));
      // Positions under org codes the org chart doesn't have (older books): no bureau, but in the city-wide total.
      const up = fi == null && dept == null && unit == null ? P.artifacts.map((a, i) => [a, i]).filter(([a]) => a.kind === 'unplaced' && a.n[cls]) : [];
      const upN = (side) => up.filter(([a]) => a.side === side).reduce((t, [a]) => t + a.n[cls], 0);
      const uf = upN('from'), ut = upN('to');
      if (!rs.length && !up.length) return '';
      // Only bureaus whose count changed (schedule change or real change); the total still covers every bureau.
      const show = rs.filter((r) => r[3] !== r[4] || r[5] !== r[6]);
      if (!show.length && !up.length) return compact ? '' : `<p class="wc-note">${cls === 'PT' ? 'Part-time p' : 'P'}ositions: no bureau changed (${fmtN(rs.reduce((t, r) => t + r[4], 0))} in all).</p>`;
      const same = rs.length - show.length;
      const body = show.map((r) => {
        const notes = r[9].map((i) => `<a class="wc-ref" href="#wc-note-${ref(i)}" aria-label="Note ${ref(i)}">${ref(i)}</a>`).join('');
        const fl = r[7] != null ? srcDoc(fmtN(r[3]), P.from_doc, r[7]) : fmtN(r[3]);
        const tl = r[8] != null ? srcDoc(fmtN(r[4]), P.to_doc, r[8]) : fmtN(r[4]);
        const nm = unitLabel(r[1]) + (fi == null ? ` · ${fn(D.funds[r[0]])}` : '');
        const href = O.departments[O.units[r[1]].dept].bureaus && O.units[r[1]].kind === 'bureau' ? unitHash(r[1]) : deptHash(O.units[r[1]].dept);
        return `<tr><td><a href="${esc(href)}">${esc(nm)}</a>${notes ? `<sup class="wc-refs">${notes}</sup>` : ''}<span class="sub">${esc(O.departments[O.units[r[1]].dept].name)}</span><span class="wc-sm">${fl} → ${tl}</span></td><td class="num hide-sm">${fl}</td><td class="num hide-sm">${tl}</td><td class="num">${nDelta(r[4] - r[3])}</td><td class="num">${nDelta(r[6] - r[5])}</td></tr>`;
      }).join('');
      const upCell = (side, n) => { const a = up.find(([x]) => x.side === side)?.[0]; return a ? srcDoc(fmtN(n), a.d, a.p) : fmtN(n); };
      const upRow = up.length ? `<tr><td>Not placed in a bureau<sup class="wc-refs">${up.map(([, i]) => `<a class="wc-ref" href="#wc-note-${ref(i)}" aria-label="Note ${ref(i)}">${ref(i)}</a>`).join('')}</sup><span class="sub">Org codes the org chart doesn't have</span><span class="wc-sm">${upCell('from', uf)} → ${upCell('to', ut)}</span></td><td class="num hide-sm">${upCell('from', uf)}</td><td class="num hide-sm">${upCell('to', ut)}</td><td class="num">${nDelta(ut - uf)}</td><td class="num">${nDelta(ut - uf)}</td></tr>` : '';
      const T = rs.reduce((t, r) => ({ f: t.f + r[3], t: t.t + r[4], af: t.af + r[5], at: t.at + r[6] }), { f: uf, t: ut, af: uf, at: ut });
      const head = cls === 'ALL' ? 'Positions' : cls === 'FT' ? 'Full-time positions' : 'Part-time positions';
      const colLabel = (l) => esc(l.replace(/ position schedule$/, '').replace(/ budget book's$/, ' book'));
      return `<div class="table-scroll"><table class="table tight wc-pos"><caption>${head}</caption><thead><tr><th scope="col">Bureau</th><th scope="col" class="num hide-sm">${colLabel(P.from_label)}</th><th scope="col" class="num hide-sm">${colLabel(P.to_label)}</th><th scope="col" class="num">Schedule change</th><th scope="col" class="num">Real change</th></tr></thead>
        <tbody>${body}${upRow}</tbody>${compact ? '' : `<tfoot><tr><td>Total${same ? `<span class="sub">including ${same} bureau${same === 1 ? '' : 's'} with no change</span>` : ''}<span class="wc-sm">${fmtN(T.f)} → ${fmtN(T.t)}</span></td><td class="num hide-sm">${fmtN(T.f)}</td><td class="num hide-sm">${fmtN(T.t)}</td><td class="num">${nDelta(T.t - T.f)}</td><td class="num">${nDelta(T.at - T.af)}</td></tr></tfoot>`}</table></div>`;
    }).join('');
    if (!tables) return '';
    const notes = [...used.entries()].sort((a, b) => a[1] - b[1]).map(([i, n]) => {
      const a = P.artifacts[i];
      return `<li id="wc-note-${n}" value="${n}">${esc(a.text)}${a.p ? ` ${srcDoc('Source page', a.d, a.p)}` : ''}</li>`;
    }).join('');
    // The page's own explanation (the "How this is counted" link lands here): the count first, then how it is made.
    let explain = '';
    if (!compact) {
      const T = P.totals[fi == null ? 'all' : String(fi)];
      const pg = (i) => { const ps = rows.map((r) => r[i]).filter((x) => x != null); return ps.length ? Math.min(...ps) : null; };
      const lbl = (l) => esc(l.replace(/ budget book's position schedule$/, ' budget book').replace(/ position schedule$/, ''));
      const schedName = (l) => (/ budget book's position schedule$/.test(l) ? lbl(l) : `${lbl(l)} schedule`); // "<year> budget book", "<year> Revised schedule"
      // A count of more than one office is this site's sum of the schedules (no page prints it); one office's count
      // links to its schedule page.
      const offices = new Set(rows.map((r) => r[1])).size;
      const n = (v, doc, page) => (offices > 1 ? `${calcLink(fmtN(v))} ${CALC_TAG}` : page != null ? srcDoc(fmtN(v), doc, page) : fmtN(v));
      const count = (cls) => { const x = T?.[cls]; return x ? `${n(x.t, P.to_doc, pg(8))} in the ${schedName(P.to_label)}, against ${n(x.f, P.from_doc, pg(7))} in the ${lbl(P.from_label)}` : ''; };
      const main = posClass(P), mv = movedPositions(P, main, fund);
      const moved = [mv.into && `${fmtN(mv.into)} moved in from other funds with their work`, mv.out && `${fmtN(mv.out)} moved out to other funds`].filter(Boolean);
      const between = mv.between ? ` ${fmtN(mv.between)} moved between funds with their work, which changes no total across all funds.` : '';
      explain = `<p class="wc-pos-count" id="wc-pos-how" tabindex="-1"><strong>${main === 'FT' ? 'Full-time positions' : 'Positions'} budgeted${fund ? `, ${esc(fund)}` : ', all funds'}:</strong> ${count(main)}.${moved.length ? ` Of the change, ${listWords(moved)}.` : ''}${between}${P.classes.includes('PT') && (T?.PT?.t || T?.PT?.f) ? ` Part-time: ${fmtN(T.PT.t)}, against ${fmtN(T.PT.f)}.` : ''}</p>
        <p class="wc-note"><strong>How positions are counted.</strong> Each budget book has a position schedule. It is a set of pages listing every job title the budget pays for, office by office. Each line counts as one position, or as the share of one paid from that office's budget. A job split between two offices or funds counts as part of a position in each (for example 0.5). Full-time and part-time are as the schedule marks them. These are positions the budget pays for, not a count of people employed.</p>
        <p class="wc-note">“Schedule change” is the difference between the two schedules, line for line. “Real change” leaves out three things that are not a real change. One: positions that moved between funds with their work (counted as moved, not added in one fund and cut in the other). Two: positions marked full-time in one book and part-time in the other. Three: offices a book has no schedule page for. Each is listed in the notes under the table.</p>`;
    }
    return `${tables}${notes ? `<ol class="wc-notes">${notes}</ol>` : ''}${explain}`;
  }

  function benefitsLine(c, sc) {
    const b = sc.expense?.by_cat?.find((r) => D.categories[r[0]] === 'Benefits');
    if (!b) return '';
    return `<p class="wc-benefits"><strong>Benefits</strong> (health insurance, pensions and other costs on top of pay): ${lnk(b[1])} in ${esc(seriesLabel(c.from))} → ${lnk(b[2])} in ${esc(seriesLabel(c.to))}, ${deltaHTML(vOf(b[2]) - vOf(b[1]), vOf(b[1]))}.</p>`;
  }

  function revisionHTML(c) {
    const rc = revisionCmp();
    if (!rc) return '';
    const rcc = { ...rc, id: `${D.newest_year}|revised~${D.newest_year}|proposed` };
    const sc = rc.scopes[scopeName()];
    const parts = [];
    const fact = (label, kind) => { const f = wcTotal(rc.from, kind), t = wcTotal(rc.to, kind); return `<li>${label}: ${f ? fig(f) : money(0)} → ${t ? fig(t) : money(0)}, ${deltaHTML(vOf(t) - vOf(f), vOf(f))}</li>`; };
    if (sc?.expense) parts.push(fact('Spending', 'expense'));
    if (sc?.revenue) parts.push(fact('Income', 'revenue'));
    if (sc?.revenue?.draw && S.k !== 'revenue') parts.push(`<li>${drawLabel(rc, sc.revenue.draw)}: ${lnk(sc.revenue.draw.f)} → ${lnk(sc.revenue.draw.t)}${drawSplitNote(rc, sc.revenue.draw)}</li>`);
    const P = rc.positions, tk = S.f ? String(D.funds.indexOf(S.f)) : 'all';
    if (P?.totals[tk]) parts.push(`<li>Positions: ${P.classes.map((cls) => { const d = P.totals[tk][cls].t - P.totals[tk][cls].f; return `${nDelta(d)} ${clsWord(cls, Math.abs(d) !== 1)}`; }).join(', ')}</li>`);
    const fi = S.f ? D.funds.indexOf(S.f) : null;
    const idx = rc.lines.map((ln, i) => i).filter((i) => fi == null || acctOf(rc.lines[i])[2] === fi).sort((a, b) => Math.abs(lineD(rc.lines[b])) - Math.abs(lineD(rc.lines[a])));
    const n = idx.length;
    return `<section class="panel" aria-labelledby="wc-rev"><h2 class="total-label" id="wc-rev">What the revision changed</h2>
      <p class="wc-note">From the ${esc(seriesLabel(rc.from))} budget to the ${esc(seriesLabel(rc.to))} budget${S.f ? `, ${esc(fn(S.f))}` : ''}. ${n} line${n === 1 ? '' : 's'} changed.</p>
      ${lineTableHTML(rcc, idx.slice(0, WC_TOP), { caption: `Largest changes, ${esc(seriesLabel(rc.from))} → ${esc(seriesLabel(rc.to))}` })}
      ${n > WC_TOP ? `<details class="values"><summary>All ${n} changed lines</summary>${lineTableHTML(rcc, idx)}</details>` : ''}
      <ul class="wc-facts">${parts.join('')}</ul>
      ${policyHTML(c)}</section>`;
  }

  /* Tax-policy facts that are not in the budget tables (data/policy_notes.csv), next to the budget line they affect. */
  function policyHTML(c) {
    const notes = (CH.policy || []).filter((p) => p.year === D.newest_year);
    if (!notes.length || (S.f && S.f !== DEFAULT_FUND)) return '';
    const items = [...new Set(notes.map((p) => p.item))];
    const fromK = crossYear(c) && kindOf(c.from) === 'projected' ? c.from : key(D.newest_year - 1, 'projected');
    const fig = (k, code) => { const l = rows(k).filter((r) => r.code === code); return l.length ? { v: sum(l), d: l[0].d, p: l[0].p, k } : null; };
    const blocks = items.map((it) => {
      const ns = notes.filter((p) => p.item === it);
      const code = ns.find((p) => p.account)?.account;
      let traj = '';
      if (code) {
        const pts = [fig(fromK, code), fig(key(D.newest_year, 'proposed'), code), fig(key(D.newest_year, 'revised'), code)].filter(Boolean);
        const base = pts[0];
        traj = `<p class="wc-traj">${esc(rows(base?.k || fromK).find((r) => r.code === code)?.name || code)}: ${pts.map((x, i) => `${esc(seriesLabel(x.k))} ${src(money(x.v), x.k, x.d, x.p)}${i && base ? ` <span class="muted">(${fmtPct(((x.v - base.v) / base.v) * 100, true)} vs. ${esc(seriesLabel(base.k))})</span>` : ''}`).join(' → ')}</p>`;
      }
      // One bullet per figure: a second note for the same figure (the Revised book's tax line restating the revised
      // rate) adds its source link to the first rather than saying the fact again.
      const srcOf = (p, i) => (p.d != null ? srcDoc(i ? 'also in the book' : 'Budget book', p.d, p.p) : /^user-provided/i.test(p.source) ? 'From the city\'s proposal; not printed in the budget book.' : `Source: ${esc(p.source)}`);
      const li = [...new Set(ns.map((p) => p.figure))].map((fg) => {
        const same = ns.filter((p) => p.figure === fg), p = same.find((q) => q.rate_to != null || q.change_pct != null) || same[0];
        const srcs = [p, ...same.filter((q) => q !== p)].map((q, i) => srcOf(q, i)).filter((x, i, a) => a.indexOf(x) === i).join(' · ');
        return `<li><span class="wc-fig">${esc(LABEL[fg] || fg)}:</span> ${esc(p.text)} <span class="wc-srcnote">${srcs}</span></li>`;
      }).join('');
      return `<div class="wc-policy"><h3>${esc(it)}</h3>${traj}<ul>${li}</ul>${code ? taxLinkHTML(CFG.route, null, code, 'p') : ''}</div>`;
    }).join('');
    return `<div class="wc-policies"><p class="wc-note">Tax rates are not printed in the budget tables. These notes say what the proposal and the revision did to them, next to the revenue line each one affects.</p>${blocks}</div>`;
  }

  /* What changed for the reserve fund: the year-end balance in the newest figure against the comparison's, and the lines of
       the reserve page that move it (beginning balance, revenues, expenditures, the operating deficit, the dedicated
       revenue where the page prints one, ending balance), side by side where both figures print them. Every amount links to
       its page; the draw is worded as everywhere else (see drawSplit). */
  function reserveChangesPage(c) {
    const name = D.reserve.name, to = resFind(parseKey(c.to).y, parseKey(c.to).m), from = resFind(parseKey(c.from).y, parseKey(c.from).m);
    document.title = pageTitle(`What changed: ${seriesLabel(c.to)} · ${name}`);
    const h1 = `<h1 id="page-h" tabindex="-1">${wcTitle(c)}</h1>`;
    if (!to || !from) {
      return { html: `<header class="page-head wc-head">${h1}<p class="wc-lede">The ${esc(name)} has no ${esc(V('reserve_document'))} figures for ${esc(seriesLabel(to ? c.from : c.to))}, so there is nothing to compare.</p></header>${changesFiltersHTML(c)}` };
    }
    const te = resEnd(to), fe = resEnd(from), d = te.v - fe.v, p = fe.v ? Math.abs(d / fe.v) * 100 : null;
    const endWord = (e) => (e.measure === 'actual' ? `the city ended ${yl(e.year)} with` : e.measure === 'projected' ? `the city expects at the end of ${yl(e.year)}` : `the ${esc(resLabel(e))} budget leaves`);
    const gf = D.funds.indexOf(DEFAULT_FUND), dr = reserveDraw(c.to, gf), P = dr ? drawParts(c.to, dr.v) : null;
    let lede = `The ${esc(seriesLabel(c.to))} budget leaves ${srcDoc(mny(te.v), to.doc, te.p)} in the ${esc(name)} at the end of ${yl(to.year)}, `
      + (Math.round(d) === 0 ? `the same as ${endWord(from)}.` : `${mny(Math.abs(d))}${p == null ? '' : ` (${p.toFixed(1)}%)`} ${d > 0 ? 'more' : 'less'} than the ${srcDoc(mny(fe.v), from.doc, fe.p)} ${endWord(from)}.`);
    if (dr) lede += ` The ${esc(DEFAULT_FUND)} budget is balanced by ${P ? drawSplit(P, mny) : `${src(mny(dr.v), c.to, dr.d, dr.p)} drawn from the ${esc(reserveFund())}`}.`;
    // The newest column's own starting balance can differ from where the comparison ends (the book prints two 12/31/2025 balances).
    const tb = to.lines.find((l) => l.t === 'beginning');
    const start = tb && Math.abs(tb.v - fe.v) > 5 && tb.fy === from.year
      ? `<p class="hint wc-fundnote">The ${esc(resLabel(to))} column starts ${yl(to.year)} from ${srcDoc(money(tb.v), to.doc, tb.p)}, not the ${srcDoc(money(fe.v), from.doc, fe.p)} that ${esc(resLabel(from))} ends with. The city's book prints two different balances for the start of the year. ${knownLink()}</p>` : '';
    // Lines matched by kind (adjustments in the order printed); the label is the newest figure's own.
    const kinds = ['beginning', 'revenues', 'expenditures', 'surplus'];
    const pick = (e, t, i = 0) => e.lines.filter((l) => l.t === t)[i];
    const adjN = Math.max(...[to, from].map((e) => e.lines.filter((l) => l.t === 'adjustment').length));
    const rowsSpec = [...kinds.map((t) => [t, 0]), ...Array.from({ length: adjN }, (_, i) => ['adjustment', i]), ['ending', 0]];
    const both = from.lines.length > 1;
    const amt = (e, l) => (l ? srcDoc(money(l.v), e.doc, l.p) : '—');
    const body = rowsSpec.map(([t, i]) => {
      const a = pick(from, t, i), b = pick(to, t, i);
      if (!a && !b) return '';
      const lbl = t === 'beginning' ? 'Beginning balance' : t === 'ending' ? 'Ending balance' : resLineLabel(b || a, b ? to : from);
      return `<tr><td>${esc(lbl)}</td>${both ? `<td class="num">${amt(from, a)}</td>` : ''}<td class="num">${amt(to, b)}</td>${both ? `<td class="num">${a && b ? deltaHTML(b.v - a.v, a.v) : '—'}</td>` : ''}</tr>`;
    }).join('');
    const only = both ? '' : `<p class="wc-note">For ${esc(resLabel(from))} the ${esc(V('reserve_document'))} prints only the closing balance (${srcDoc(money(fe.v), from.doc, fe.p)}), so there are no lines to compare. The table shows the ${esc(resLabel(to))} lines.</p>`;
    const table = `<section class="panel" aria-labelledby="wc-res"><h2 class="total-label" id="wc-res">What moves the balance</h2>${only}
      <div class="table-scroll"><table class="table tight"><thead><tr><th scope="col">${esc(V('reserve_document'))} line</th>${both ? `<th scope="col" class="num">${esc(resLabel(from))}</th>` : ''}<th scope="col" class="num">${esc(resLabel(to))}</th>${both ? '<th scope="col" class="num">Effect on the balance</th>' : ''}</tr></thead><tbody>${body}</tbody></table></div>
      <p class="wc-note wc-after">The ${esc(DEFAULT_FUND)}'s budget book lists the money drawn from the ${esc(reserveFund())} as revenue (its ${drawQuoted()} lines). Like the rest of this site, this page does not count it as income: it shows it as the deficit${dcLine() ? ` and the ${dcLine()}` : ''}. <a href="${esc(homeHash({ f: name, y: to.year, m: to.measure }))}">See the ${esc(name)}</a></p></section>`;
    const tiles = `<ul class="wc-tiles"><li class="wc-tile"><h2 class="wc-tile-h">Balance change</h2><p class="wc-tile-v">${deltaHTML(d, fe.v, mny)}</p><p class="wc-tile-s">${esc(resLabel(from))} ${srcDoc(money(fe.v), from.doc, fe.p)} → ${esc(resLabel(to))} ${srcDoc(money(te.v), to.doc, te.p)}</p></li>${dr ? `<li class="wc-tile"><h2 class="wc-tile-h">Drawn from the ${esc(reserveFund())}</h2><p class="wc-tile-v"><span>${src(mny(dr.v), c.to, dr.d, dr.p)}</span></p><p class="wc-tile-s">${P ? `Of it, ${srcDoc(mny(P.dc.v), P.dc.d, P.dc.p)} from ${dcSource()} (${esc(V('reserve_document'))}).` : `The budget's ${drawQuoted()} lines.`}</p></li>` : ''}</ul>`;
    return { html: `<header class="page-head wc-head">${h1}<p class="wc-lede">${lede}</p>${badgeHTML(c)}${start}</header>${changesFiltersHTML(c)}${tiles}${table}` };
  }

  /* What changed compares any two budgets: Budget year lists every year and figure the site has (as the main view does),
     and Compare with every other one. The County lists only the comparisons its changes.json holds, for its newest year. */
  /* The years What changed can draw: every year a government that builds any pair has, otherwise the years of the comparisons
     its changes.json holds (the County's and the School District's: the newest year only). One line, from the kind's words
     (`changes_years_note`, with {years}), says so wherever a year outside them was asked for. */
  const changeYears = () => (has('changes_any_pair') ? years() : [...new Set(Object.keys(CH?.comparisons || {}).map((id) => parseKey(id.split('~')[0]).y))]).sort((a, b) => a - b);
  const changeYearsNote = () => {
    const ys = changeYears();
    return SENT('changes_years_note', 'What changed covers {years} only.').replace('{years}', ys.length > 2 ? rangeText(ys) : listWords(ys.map(yl)));
  };
  let wcYearFell = false; // the address asked for a year What changed cannot draw: the page says which years it can
  function changesFiltersHTML(c) {
    const all = figureKeys(), cty = has('changes_any_pair') ? null : Object.keys(CH.comparisons); // every pair, or only the pairs the data holds
    const toList = cty ? all.filter((k) => cty.some((x) => x.startsWith(`${k}~`))) : all;
    const fromList = cty ? all.filter((k) => cty.includes(`${c.to}~${k}`)) : compareKeys(c.to).filter((x) => x !== c.to);
    const present = new Set(Object.keys(c.scopes).filter((x) => x !== 'all').map((f) => D.funds.indexOf(f)));
    const funds = fundOptions(present, null);
    const fields = selField('f-y', 'ym', 'Budget year', figureOptions(toList, c.to), cty ? changeYearsNote() : '')
      + selField('f-c', 'c', 'Compare with', figureOptions(fromList, c.from))
      + selField('f-f', 'f', 'Fund', funds);
    return controlsWrap(fields, statusHTML(), explainHTML({ shown: [mOf(c.to)], comparing: [mOf(c.from)], funds: fundChoices(present, null).map(([v]) => v) }));
  }

  function changesPage() {
    if (D.granularity && D.granularity[key(S.y, S.m)] === 'department') return thinChangesPage();
    if (!CH) return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">What changed</h1><p class="muted">The comparison data (changes.json) could not be loaded.</p></header>` };
    loadPositions(); // first visit: fetch positions.json, then draw the page again
    const c = changeCmp();
    if (!c) return notFound('Comparison');
    if (c.from !== S.c) S.c = c.from;
    if (isReserve()) return reserveChangesPage(c);
    const sc = c.scopes[scopeName()];
    document.title = pageTitle(`What changed: ${seriesLabel(c.to)}${S.f ? ' · ' + fn(S.f) : ''}`);
    const head = `<header class="page-head wc-head"><h1 id="page-h" tabindex="-1">${wcTitle(c)}</h1>
      ${sc ? `<p class="wc-lede">${ledeFor(c, sc)}</p>` : ''}${badgeHTML(c)}</header>`;
    if (!sc) {
      // A fund with no lines in either budget being compared (e.g. one the city has since folded into another).
      const others = D.funds.filter((f) => c.scopes[f]).map((f) => `<a href="${esc(changesHash({ f }))}">${esc(fn(f))}</a>`);
      return { html: `${head}${changesFiltersHTML(c)}<p class="hint wc-fundnote">The ${esc(fn(S.f))} has no lines in the ${esc(seriesLabel(c.to))} budget or in ${esc(seriesLabel(c.from))}, so there is nothing to compare. What changed covers ${listWords(others)}, or <a href="${esc(changesHash({ f: '' }))}">all funds</a>.</p>` };
    }
    const k = 'expense', ex = sc.expense, rv = sc.revenue;
    const grp = (kind, test) => ({ f: wcTotal(c.from, kind, S.f, test), t: wcTotal(c.to, kind, S.f, test) });
    const deptRows = (b, kind) => b.by_dept.map(([d]) => ({ label: O.departments[d].name, ...grp(kind, (r) => r.od === d), href: deptHash(d, { k: kind }) }));
    let html = head + changesFiltersHTML(c) + tilesHTML(c, sc) + changeSummaryHTML([...tileNoteItems(c, sc), ...noteItems('changes', '', { hideTax: taxTileShown(c.to) })]) + shiftsHTML(c);
    let spend = '', income = '';
    if (ex) {
      spend += `<section class="panel" aria-labelledby="wc-cat"><h2 class="total-label" id="wc-cat">Spending by category</h2>${spikeWCNote(c, 'expense')}
        ${divBars(ex.by_cat.map(([i]) => ({ label: D.categories[i], ...grp('expense', (r) => r.cat === i) })), c, 'wc-cat-b', { title: 'Category' })}</section>
        <section class="panel" aria-labelledby="wc-dep"><h2 class="total-label" id="wc-dep">Spending by ${V('department').toLowerCase()}</h2>
        ${divBars(deptRows(ex, k), c, 'wc-dep-b', { title: V('department'), note: `Select ${aWord(V('department').toLowerCase())} to see its ${O.departments.some((d) => d.bureaus) ? `${V('unit_plural').toLowerCase()} and ` : ''}lines.` })}</section>`;
    }
    const pos = positionsHTML(c);
    const posMsg = pos ? '' : c.positions ? '<p class="wc-note">No position schedule for this comparison.</p>' : c.posNote ? `<p class="wc-note">${c.posNote}</p>` : '';
    // While positions.json loads the section keeps its place, empty (it is drawn again when the file arrives).
    if (pos || (ex && (posMsg || c.posLoading))) spend += `<section class="panel" aria-labelledby="wc-pos"${c.posLoading ? ' aria-busy="true"' : ''}><h2 class="total-label" id="wc-pos">Positions</h2>${pos || posMsg}${benefitsLine(c, sc)}</section>`;
    if (ex) {
      spend += `<section class="panel" aria-labelledby="wc-top"><h2 class="total-label" id="wc-top">Largest line-item changes</h2>
        <p class="wc-note">Lines in both budgets. New and removed lines are listed below.</p>
        ${lineTableHTML(c, ex.up, { caption: 'Increases', empty: '<p class="wc-note">No increases.</p>' })}${lineTableHTML(c, ex.down, { caption: 'Decreases', empty: '<p class="wc-note">No decreases.</p>' })}</section>`;
      const nw = ex.new, rm = ex.removed;
      spend += `<section class="panel" aria-labelledby="wc-new"><h2 class="total-label" id="wc-new">New and removed lines</h2>
        <p class="wc-facts-line"><strong>${nw.n}</strong> new line${nw.n === 1 ? '' : 's'} (${mny(nw.v)}) · <strong>${rm.n}</strong> removed (${mny(rm.v)})</p>
        ${nw.n ? `<details class="values"><summary>New lines</summary>${lineTableHTML(c, nw.i)}</details>` : ''}
        ${rm.n ? `<details class="values"><summary>Removed lines</summary>${lineTableHTML(c, rm.i)}</details>` : ''}</section>`;
    }
    if (rv) {
      income += `<section class="panel" aria-labelledby="wc-inc"><h2 class="total-label" id="wc-inc">How it's paid for</h2>
        <ul class="wc-facts">${(() => { const { f, t } = grp('revenue', null), notes = new Map(); return `<li>Income: ${f ? fig(f, { notes, what: wcWhat('revenue') }) : money(0)} → ${t ? fig(t, { notes, what: wcWhat('revenue') }) : money(0)}, ${deltaHTML(vOf(t) - vOf(f), vOf(f))}${gapNotes(notes)}</li>`; })()}
</ul>
        ${spikeWCNote(c, 'revenue')}
        ${divBars(rv.by_group.map(([g]) => ({ label: rv.by_group_of === 'source' ? g : plainName(D.bureaus[g]), ...grp('revenue', rv.by_group_of === 'source' ? (r) => sourceOf(r) === g : (r) => r.bureau === g) })), c, 'wc-inc-b', { title: 'Income source' })}
        ${lineTableHTML(c, rv.up, { caption: 'Largest increases' })}${lineTableHTML(c, rv.down, { caption: 'Largest decreases' })}
        ${rv.new.n || rv.removed.n ? `<p class="wc-facts-line">${rv.new.n} new income line${rv.new.n === 1 ? '' : 's'} (${mny(rv.new.v)}) · ${rv.removed.n} removed (${mny(rv.removed.v)})</p>
        ${rv.new.n ? `<details class="values"><summary>New income lines</summary>${lineTableHTML(c, rv.new.i)}</details>` : ''}${rv.removed.n ? `<details class="values"><summary>Removed income lines</summary>${lineTableHTML(c, rv.removed.i)}</details>` : ''}` : ''}</section>`;
    }
    html += spend + income; // one view: spending first, then what paid for it — no Spending/Income switch
    if (crossYear(c) && parseKey(c.to).y === D.newest_year) html += revisionHTML(c); // with the tax notes: the newest year only
    return { html };
  }
  /* The page heading follows the pair: "What changed in 2024", or for an older Budget year against a newer comparison,
     both figures by name. */
  const wcTitle = (c) => (parseKey(c.from).y <= parseKey(c.to).y ? `What changed in ${yl(parseKey(c.to).y)}` : `${esc(seriesLabel(c.to))} against ${esc(seriesLabel(c.from))}`);

  /* "What changed" summary at the top of the home page, beside Totals by Year: the headline sentence and the
     key numbers for the newest year, linking to the full page. Newest year only; the Income view leads with income
     and links to "How it's paid for". */
  function homeChangesHTML() {
    if (!CH) return '';
    // The panel describes the newest year, so another year's view does not carry it. A form government has one comparison
    // and two years, so it keeps the panel (with a line naming the year it is about) rather than losing the way in.
    const other = S.y !== D.newest_year;
    if (other && !singleBudget()) return '';
    const c = changeCmp();
    const sc = c?.scopes[scopeName()];
    const inc = S.k === 'revenue';
    if (!(inc ? sc?.revenue : sc?.expense)) return '';
    const note = other ? `<p class="wc-note">The year in view is ${esc(yl(S.y))}; this panel describes the newest budget, ${esc(yl(D.newest_year))}.</p>` : '';
    return `<section class="panel wc-home" aria-labelledby="wch-t"><h2 class="panel-title" id="wch-t">What changed in ${yl(D.newest_year)}</h2>
      <p class="wc-lede-sm">${ledeFor(c, sc)}</p>${badgeHTML(c)}${note}${tilesHTML(c, sc, { foot: false, home: true })}${changeSummaryHTML([...(inc ? [] : tileNoteItems(c, sc)), ...noteItems('home', '', { hideTax: taxTileShown(c.to) })])}${inc ? spikeWCNote(c, 'revenue', { brief: true }) : ''}
      ${other && !changeYears().includes(S.y) ? `<p class="wc-note">${esc(changeYearsNote())}</p>` : `<p class="wc-home-more"><a class="btn btn-primary" href="${esc(changesHash())}${inc ? '&amp;s=wc-inc' : ''}">See everything that changed →</a></p>`}</section>`;
  }

  /* The short summary under a department's or bureau's headline, from changes.json `summary` (scripts/changes.py
     summaries()): budgeted positions in the two schedules, the lines (or categories) that add most to the change,
   * and money moved into or out of the General Fund. Facts only; every amount links to its page. */
  const listWords = (a) => (a.length > 1 ? `${a.slice(0, -1).join(', ')} and ${a[a.length - 1]}` : a[0] || '');
  function deptSummaryHTML(c, di, ui, fund, extra = []) {
    const unitPage = ui != null;
    const s = c.summary?.[unitPage ? 'all' : (fund || 'all')]?.[unitPage ? 'u' : 'd']?.[String(unitPage ? ui : di)];
    if (!s) return extra.length ? `<ul class="wc-sum">${extra.join('')}</ul>` : '';
    const items = [];
    const P = c.positions, p = s.pos;
    if (P && p && (p.f || p.t)) {
      const fi = fund ? D.funds.indexOf(fund) : null;
      const rs = P.rows.filter((r) => (fi == null || r[0] === fi) && (unitPage ? r[1] === ui : O.units[r[1]].dept === di));
      const pg = (i) => { const ps = rs.map((r) => r[i]).filter((x) => x != null); return ps.length ? Math.min(...ps) : null; };
      // A department's count of more than one office is this site's sum of the schedules (no page prints it).
      const n = (v, doc, page) => (v && new Set(rs.map((r) => r[1])).size > 1 ? `${calcLink(fmtN(v))} ${CALC_TAG}` : v && page != null ? srcDoc(fmtN(v), doc, page) : fmtN(v));
      const fy = parseKey(c.from).y, d = p.t - p.f;
      const cls = p.by_cls || {}, pt = cls.PT && (cls.PT[0] || cls.PT[1]);
      let t = `<strong>Budgeted positions:</strong> ${d ? `${n(p.f, P.from_doc, pg(7))} in the ${fy} schedule, ${n(p.t, P.to_doc, pg(8))} in the ${esc(seriesLabel(c.to))} schedule (${sgn(d, fmtN)})` : `${n(p.t, P.to_doc, pg(8))} in both the ${fy} and the ${esc(seriesLabel(c.to))} schedules`}${pt ? `, including ${fmtN(cls.PT[1])} part-time` : ''}.`;
      const why = [];
      if (p.moved_in) why.push(`${fmtN(p.moved_in)} moved in from other funds with their work`);
      if (p.moved_out) why.push(`${fmtN(p.moved_out)} moved out to other funds with their work`);
      if (p.missing > 0) why.push(`${fmtN(p.missing)} are in an office the ${fy} book prints no schedule page for`);
      if (p.missing < 0) why.push(`${fmtN(-p.missing)} are in an office the ${esc(seriesLabel(c.to))} book prints no schedule page for`);
      if (why.length) t += ` ${listWords(why)}; without those, the change is ${sgn(p.at - p.af, fmtN) || '0'}.`;
      items.push(t);
    }
    const up = s.net > 0, dir = up ? 'increases' : 'decreases', opp = up ? 'decreases' : 'increases';
    // Whichever the summary used for the main direction — lines, or categories when no few lines explain it —
    // the other direction is shown too: a rise almost always hides a cut, and the reader wants both.
    const lineEntry = (i, list) => {
      const ln = c.lines[i], a = acctOf(ln), grp = unitLabel(unitOfLine(ln), 'expense');
      // Name the bureau only where the department has bureaus (and, on a bureau page, never).
      // Two lines with one name in one place also get the book's own group name (e.g. "Parks Maintenance").
      const showGrp = !unitPage && O.departments[di].bureaus && O.units[unitOfLine(ln)].kind !== 'whole-department';
      const where = showGrp ? (O.units[unitOfLine(ln)].kind === 'department-wide' ? 'department-wide' : grp) : '';
      const twin = list.some((j) => j !== i && acctOf(c.lines[j])[1] === a[1] && unitOfLine(c.lines[j]) === unitOfLine(ln));
      const tag = [where, twin ? plainName(D.bureaus[a[4]] || '') : ''].filter(Boolean).join(', ');
      const nm = `${esc(a[1])}${tag ? ` <span class="muted">(${esc(tag)})</span>` : ''}`;
      if (ln[1] == null) return `${nm}, new at ${lnk(lineT(ln), mny(ln[4]))}`;
      if (ln[4] == null) return `${nm}, <span class="nb">${lnk(lineF(ln), mny(ln[1]))} → not budgeted</span>`;
      return `${nm}, <span class="nb">${lnk(lineF(ln), mny(ln[1]))} → ${lnk(lineT(ln), mny(ln[4]))}</span>`;
    };
    const byCat = !s.drivers?.length && !!s.cat_drivers?.length;
    if (byCat) {
      const cats = (list) => list.map(([ci, v, d, pg]) => `${esc(D.categories[ci])} ${srcDoc(sgn(v, mny), d, pg)}`).join(', ');
      items.push(`<strong>Largest ${dir}, by category:</strong> ${cats(s.cat_drivers)}.`);
      if (s.cat_opp?.length) items.push(`<strong>Largest ${opp}, by category:</strong> ${cats(s.cat_opp)}.`);
      else if (s.opp?.length) items.push(`<strong>Largest ${opp}:</strong> ${s.opp.map((i) => lineEntry(i, s.opp)).join('; ')}.`);
    } else if (s.drivers?.length || s.opp?.length) {
      if (s.drivers?.length) items.push(`<strong>Largest ${dir}:</strong> ${s.drivers.map((i) => lineEntry(i, s.drivers)).join('; ')}.`);
      if (s.opp?.length) items.push(`<strong>Largest ${opp}:</strong> ${s.opp.map((i) => lineEntry(i, s.opp)).join('; ')}.`);
    }
    if (s.shifts?.length) {
      const gf = DEFAULT_FUND || D.funds[0];
      const sh = s.shifts.map((j) => CH.shifts[j]).filter((x) => shiftApplies(x, c)); // a built pair has no figures for them; a pair before the move none in the new fund
      const into = sh.filter((x) => x.to_fund === gf), out = sh.filter((x) => x.from_fund === gf);
      // The amount where it is now (in the newer budget); where the new fund shows no separate lines for it, the amount it had before.
      const amt = (x, side) => {
        const now = side === 'to' ? x.to?.values?.[c.to] : null, was = x.from.values[c.from];
        if (now && vOf(now)) return ` (${lnk(now, mny(vOf(now)))})`;
        return was && vOf(was) ? ` (${lnk(was, mny(vOf(was)))} in ${esc(seriesLabel(c.from))})` : '';
      };
      const byFund = (l, key, side, word) => [...new Set(l.map((x) => x[key]))].map((f) => `${listWords(l.filter((x) => x[key] === f).map((x) => `${esc(x.from.label)}${amt(x, side)}`))} ${word} the ${esc(f)}`);
      const t = [];
      if (into.length) t.push(`<strong>Moved into the ${esc(gf)}:</strong> ${listWords(byFund(into, 'from_fund', 'to', 'from'))}`);
      if (out.length) t.push(`<strong>Moved out of the ${esc(gf)}:</strong> ${listWords(byFund(out, 'to_fund', 'from', 'to'))}`);
      if (t.length) items.push(`${t.join('. ')}.`);
    }
    return (items.length || extra.length) ? `<ul class="wc-sum">${items.map((x) => `<li>${x}</li>`).join('')}${extra.join('')}</ul>` : '';
  }

  function deptNoteItems(di, ui = null) {
    const target = ui == null ? O.departments[di].slug : `${O.departments[di].slug}/${O.units[ui].slug}`;
    return noteItems(ui == null ? 'department' : 'bureau', target);
  }
  /* What changed on a department or bureau page for a year its reports print at department level only (the County's
     2027 proposal). The City's panel shape, from the figures that are printed: the lede (this page's total against the
     year before, summed from the department rows), then whatever can be said — the hand-written notes — then the note
     that the report prints totals only, and the link to What changed. No bars, positions or line changes exist. */
  /* The department a report row belongs to, by its org code (the way the page header resolves it), never by the code's
     first letter: with no group above the departments (`org.flat`) a letter is shared by many departments. -1 when the
     code is not in the org tree. */
  const thinRowDept = (d) => { const u = O.codes[d.code]; return u == null ? -1 : O.units[u].dept; };
  function thinDeptChangesHTML(di, ui = null) {
    const nt = deptNoteItems(di, ui), t = thinChangeData(), P = t && t.P;
    let lede = '', found = false;
    if (t && P) {
      const f = t.f, doc = f.doc, word = S.k === 'revenue' ? 'takes in' : 'spends';
      const cols = S.k === 'revenue' ? 'income' : 'spending';
      const slug = (n) => String(n).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
      const u = ui == null ? null : O.units[ui];
      const rows2 = (f.depts || []).filter((d) => (ui == null ? thinRowDept(d) === di
        : (slug(d.name) === u.slug || d.name === (u.printed || u.name))) && (d[cols][0] || d[cols][1]));
      found = rows2.length > 0;
      if (found) {
        const a = rows2.reduce((n, d) => n + d[cols][0], 0), b = rows2.reduce((n, d) => n + d[cols][1], 0);
        const d = b - a, p = a ? Math.abs(d / a) * 100 : null, from = key(P.year_before, 'budget');
        // A single printed row (a bureau) links to its report page; a summed department total names no one page.
        const show = (v) => (rows2.length === 1 ? srcDoc(mny(v), doc, rows2[0].page) : mny(v));
        const name = u ? u.name : O.departments[di].name;
        lede = `In the ${esc(bud(key(P.year, 'proposed')))}, ${esc(name)} ${word} ${show(b)}${S.f ? ` from the ${esc(fn(S.f))}` : ''}, ${d === 0 ? 'the same as' : `${mny(Math.abs(d))}${p == null ? '' : ` (${p.toFixed(1)}%)`} ${d > 0 ? 'more' : 'less'} than`} ${labelIsBudget(from) ? `the ${esc(bud(from))}` : esc(seriesLabel(from))}.`;
      }
    }
    // Where the City shows "Largest line changes", the County shows its bureaux: the report prints this department as
    // one row per bureau, so those rows are the finest change the panel can draw. (Until a year's line items exist,
    // "bureau" is the level the figures live at.)
    let units = [];
    // One level (County): the department is the finest figure the report prints, so there is no list under it — the lede
    // above already carries its change, and naming the department as its own bureau would say nothing.
    if (t && P && ui == null && !O.flat) {
      const from = key(P.year_before, 'budget'), to = key(P.year, 'proposed'), doc = t.f.doc;
      const slug = (n) => String(n).toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
      const cols = S.k === 'revenue' ? 'income' : 'spending';
      units = O.units.map((u, i) => i).filter((i) => O.units[i].dept === di).map((i) => {
        const ur = (t.f.depts || []).filter((d) => (slug(d.name) === O.units[i].slug || d.name === (O.units[i].printed || O.units[i].name)) && (d[cols][0] || d[cols][1]));
        if (!ur.length) return null;
        const a2 = ur.reduce((n, d) => n + d[cols][0], 0), b2 = ur.reduce((n, d) => n + d[cols][1], 0);
        return { label: O.units[i].name, d: b2 - a2, f: { v: a2, d: doc, p: ur[0].page, k: from, x: ur.length === 1 ? 1 : undefined }, t: { v: b2, d: doc, p: ur[0].page, k: to, x: ur.length === 1 ? 1 : undefined }, href: O.departments[di].bureaus ? unitHash(i) : null };
      }).filter(Boolean);
    }
    // The City's generated bullets, grouped at the finest level this report prints: "Largest increases, by bureau" and
    // "Largest decreases, by bureau" stand in for the City's line and category bullets until the County's 2027 line
    // items exist (owner, 2026-12-02).
    const byDir = (sign) => units.filter((u) => (sign > 0 ? u.d > 0 : u.d < 0))
      .sort((a, b) => (sign > 0 ? b.d - a.d : a.d - b.d)).slice(0, 3)
      .map((u) => `${u.href ? `<a href="${esc(u.href)}">${esc(u.label)}</a>` : esc(u.label)} ${deltaHTML(u.d, null, mny).trim()}`).join(', ');
    const gen = [];
    if (units.some((u) => u.d > 0)) gen.push(`<strong>Largest increases, by bureau:</strong> ${byDir(1)}.`);
    if (units.some((u) => u.d < 0)) gen.push(`<strong>Largest decreases, by bureau:</strong> ${byDir(-1)}.`);
    const sum = (gen.length || nt.length) ? `<ul class="wc-sum">${gen.map((x) => `<li>${x}</li>`).join('')}${nt.join('')}</ul>` : '';
    if (!lede && !sum) return '';
    const bars = units.length > 1 ? `<details class="values wc-lines-d"><summary>Change by bureau</summary>${divBars(units, { from: key(P.year_before, 'budget'), to: key(P.year, 'proposed') }, 'wc-du', { title: 'Bureau' })}</details>` : '';
    const only = found ? '' : `<p class="wc-totals-only muted">${esc(SENT('proposed_total_only', "The proposed report prints this department's total only."))}</p>`;
    return `<section class="panel wc-dept" id="sec-changes" tabindex="-1" aria-labelledby="wc-d"><h2 class="panel-title" id="wc-d">What changed in ${yl(D.newest_year)}</h2>
      ${lede ? `<p class="wc-lede-sm">${lede}</p>` : ''}${sum}${only}${bars}
      <p><a class="btn btn-outline wc-more" href="${esc(changesHash({ y: P ? P.year : D.newest_year, m: 'proposed' }))}">See everything that changed →</a></p></section>`;
  }

  /* Compact "What changed" on a department or bureau page: headline, bureaus, positions, largest lines, shifts.
     A bureau page (ui given) covers all of the bureau's funds, like the rest of that page. */
  function deptChangesHTML(di, ui = null) {
    // Any-pair governments build the comparison for the year in view; the rest only hold the newest year's.
    const anyPair = has('changes_any_pair'), yr = anyPair ? S.y : D.newest_year;
    const link = (txt) => `<a class="btn btn-outline wc-more" href="${esc(changesHash(anyPair ? { y: S.y, m: S.m, c: S.c } : { y: D.newest_year }))}">${txt}</a>`;
    if (!CH || (!anyPair && S.y !== D.newest_year)) return `<p class="wc-deptlink sec-changes-link">${link(`What changed in ${yl(D.newest_year)} →`)}</p>`;
    const c = changeCmp();
    if (!c) return '';
    if (c.posLoading) loadPositions(); // a pair changes.json doesn't hold: fetch positions.json, then this page is drawn again
    const unitPage = ui != null, fund = unitPage ? '' : S.f;
    const sc = c.scopes[unitPage ? 'all' : scopeName()], b = sc?.[S.k];
    const hasRow = unitPage ? b?.by_unit.find((r) => r[0] === ui) : b?.by_dept.find((r) => r[0] === di);
    // The same lines (and so the same total) as the page's own header.
    const inScope = (r) => (unitPage ? r.unit === ui : r.od === di);
    const dr = hasRow && [null, wcTotal(c.from, S.k, fund, inScope), wcTotal(c.to, S.k, fund, inScope)];
    if (!dr) return `<p class="wc-deptlink sec-changes-link">${link(`What changed across ${V('self_reference', 'this government')} →`)}</p>`;
    const name = unitPage ? unitLabel(ui) : O.departments[di].name, word = S.k === 'revenue' ? 'takes in' : 'spends';
    const d = vOf(dr[2]) - vOf(dr[1]), p = vOf(dr[1]) ? Math.abs(d / vOf(dr[1])) * 100 : null;
    // An Actual or Projected figure is not a budget: "In 2025, … spent", "In 2026, … expects to spend"; the fund reads as its own
    // name ("from the General Fund", "from Children & Youth (Fund Y)").
    const tm = parseKey(c.to).m, verb = tm === 'actual' ? (S.k === 'revenue' ? 'took in' : 'spent') : tm === 'projected' ? (S.k === 'revenue' ? 'expects to take in' : 'expects to spend') : word;
    const inWhat = tm === 'actual' || tm === 'projected' ? esc(yl(parseKey(c.to).y)) : `the ${esc(bud(c.to))}`;
    const lede = `In ${inWhat}, ${esc(name)} ${verb} ${dr[2] ? fig(dr[2], { text: mny(dr[2].v) }) : money(0)}${fund ? ` from ${/\bfund$/i.test(fn(fund)) ? 'the ' : ''}${esc(fn(fund))}` : ''}, ${d === 0 ? 'the same as' : `${mny(Math.abs(d))}${p == null ? '' : ` (${p.toFixed(1)}%)`} ${d > 0 ? 'more' : 'less'} than`} ${labelIsBudget(c.from) ? `the ${esc(bud(c.from))}` : esc(seriesLabel(c.from))}.`;
    const units = unitPage ? [] : b.by_unit.filter((r) => O.units[r[0]].dept === di).map(([u]) => ({ label: unitLabel(u), f: wcTotal(c.from, S.k, fund, (r) => r.unit === u), t: wcTotal(c.to, S.k, fund, (r) => r.unit === u), href: O.departments[di].bureaus ? unitHash(u) : null }));
    const fi = fund ? D.funds.indexOf(fund) : null;
    const mine = c.lines.map((ln, i) => i).filter((i) => { const ln = c.lines[i], a = acctOf(ln); return O.units[unitOfLine(ln)].dept === di && (!unitPage || unitOfLine(ln) === ui) && (fi == null || a[2] === fi) && acctKindOk(ln[0], S.k, fi == null); })
      .sort((x, y) => Math.abs(lineD(c.lines[y])) - Math.abs(lineD(c.lines[x])));
    const pos = S.k === 'expense' ? positionsHTML(c, { dept: di, unit: ui, compact: true, fund }) : '';
    const nt = deptNoteItems(di, ui);
    const summary = S.k === 'expense' ? deptSummaryHTML(c, di, ui, fund, nt) : changeSummaryHTML(nt);
    return `<section class="panel wc-dept" id="sec-changes" tabindex="-1" aria-labelledby="wc-d"${c.posLoading ? ' data-pos-wait="1"' : ''}><h2 class="panel-title" id="wc-d">What changed in ${yl(yr)}</h2>
      <p class="wc-lede-sm">${lede}</p>${badgeHTML(c)}${summary}
      ${units.length > 1 ? `<details class="values wc-lines-d"><summary>Change by ${V('unit').toLowerCase()}</summary>${divBars(units, c, 'wc-du', { title: V('unit') })}</details>` : ''}
      ${pos ? `<details class="values wc-lines-d"><summary>Positions</summary>${pos}</details>` : ''}
      ${mine.length ? `<details class="values wc-lines-d"><summary>Largest line changes (${Math.min(6, mine.length)})</summary>${lineTableHTML(c, mine.slice(0, 6))}</details>` : ''}
      ${S.k === 'expense' ? shiftsHTML(c, di, ui, fund) : ''}
      <p>${link('See everything that changed →')}</p></section>`;
  }

  /* ---------- contents rail: where you are, and the sections of this page ---------- */
  let railScroll = null;
  let railOpen = false; // the left menu's On this page fold: closed until the reader opens it, then kept as left from page to page
  function renderRail(here, onUnit) {
    document.querySelectorAll('#site-nav .rail-host, #site-nav .rail-sub, #view .phone-toc').forEach((n) => n.remove());
    if (railScroll) { window.removeEventListener('scroll', railScroll); railScroll = null; }
    // The outline hangs under the page you are on, never under another page.
    // A page with no entry of its own in the header (the School District's Fund balance: the owner has not decided on one) gets
    // its outline as a closing entry of the list, with no link of its own.
    // The pages the Overview's More detail list links hang under Overview (owner, 2026-12-22), on the Overview and on each
    // of them, the one in view marked. The School District's Fund Balance page is one of them.
    const onBalance = here === 'balance', more = !onUnit && (here === 'home' || onBalance) ? moreDetailLinks() : [];
    const navHost = document.querySelector(`#site-nav a[data-nav="${onBalance && more.length ? 'home' : here}"]`)?.closest('li');
    const secs = [...document.querySelectorAll('#view section.panel')].map((sec) => {
      if (more.length && sec.id === 'sec-more') return null; // its links are the group itself
      const h = sec.querySelector(':scope > h2, :scope > .compare > h2, :scope > h2.panel-title');
      // The BTA section's rail entry carries the yearless label (owner, 2026-12-21); the
      // section's own title keeps the year.
      const t = sec.id === 'sec-bta-year' ? SENT('bta_title') : (h?.textContent.trim().replace(/:.*$/, '').replace(/^.* (Budget|Spending|Revenue|Income) Breakdown$/i, '$1 breakdown'));
      if (!t) return null;
      if (!sec.id) { sec.id = `sec-r${Math.random().toString(36).slice(2, 7)}`; sec.tabIndex = -1; }
      return { id: sec.id, label: t.length > 34 ? `${t.slice(0, 32)}…` : t, el: sec };
    }).filter(Boolean);
    const trail = [];
    if (onUnit) {
      [...document.querySelectorAll('.crumbs a')].filter((a) => !/^home$/i.test(a.textContent.trim()))
        .forEach((a) => trail.push(`<li><a href="${esc(a.getAttribute('href'))}">${esc(a.textContent.trim())}</a></li>`));
      const cur = document.getElementById('page-h')?.textContent.trim();
      if (cur) trail.push(`<li><a href="${esc(selfHref())}" aria-current="page">${esc(cur)}</a></li>`);
    }
    if (!trail.length && !secs.length && !more.length) return;
    const moreList = more.map((x) => `<li><a href="${esc(x.href)}"${x.on ? ' aria-current="page"' : ''}>${esc(x.title)}</a></li>`).join('');
    // A section that is hidden (the Tax page's Earned income tax change, until a rate gives it something to say) is no entry in
    // the outline and is never "current"; the entry is kept, hidden, so it comes back when the section does.
    const li = (x) => `<li${x.el.hidden ? ' hidden' : ''}><a href="${esc(selfHref())}" data-scroll="${x.id}">${esc(x.label)}</a></li>`;
    const list = more.length && secs.length < 2 ? '' : secs.map(li).join(''); // one section under its own page's name says nothing twice
    const ul = document.createElement('ul'); ul.className = 'rail-sub';
    ul.innerHTML = `${trail.join('')}${list ? `<li class="rail-sections"><details class="rail-fold"${railOpen ? ' open' : ''}><summary class="rail-h">On this page</summary><ul>${list}</ul></details></li>` : ''}${moreList ? `<li class="rail-sections"><span class="rail-h">${esc(SENT('more_title'))}</span><ul>${moreList}</ul></li>` : ''}`;
    ul.querySelector('.rail-fold')?.addEventListener('toggle', (e) => { railOpen = e.target.open; });
    if (navHost) navHost.appendChild(ul);
    else { const li = document.createElement('li'); li.className = 'rail-host'; li.appendChild(ul); $('site-nav').appendChild(li); }
    // Phones and narrow windows have no rail: the same outline and links sit under the page heading, closed.
    if (list || moreList) {
      const pageHead = document.querySelector('#view .page-head, #view header');
      const d = document.createElement('details'); d.className = 'phone-toc';
      d.innerHTML = `<summary>On this page</summary>${list ? `<ul>${list}</ul>` : ''}${moreList ? `<span class="rail-h">${esc(SENT('more_title'))}</span><ul>${moreList}</ul>` : ''}`;
      pageHead?.insertAdjacentElement('afterend', d);
    }
    if (secs.length) {
      // Current section: the last one whose top has passed about a third of the way down the window.
      railScroll = () => {
        let cur = null;
        for (const x of secs) if (!x.el.hidden && x.el.getBoundingClientRect().top <= window.innerHeight * 0.35) cur = x;
        // Follow the sections that show now: one that hid or came back since the page was drawn.
        document.querySelectorAll('#site-nav .rail-sub [data-scroll], #view .phone-toc [data-scroll]').forEach((a) => { const x = secs.find((y) => y.id === a.dataset.scroll); if (x) a.closest('li').hidden = x.el.hidden; });
        ul.querySelectorAll('[data-scroll]').forEach((a) => { if (cur && a.dataset.scroll === cur.id) a.setAttribute('aria-current', 'location'); else a.removeAttribute('aria-current'); });
      };
      window.addEventListener('scroll', railScroll, { passive: true });
      railScroll();
    }
  }
  /* On a phone the header menu is one row that scrolls sideways (the CSS's doing). This keeps the current page's
     entry from hiding off the right edge: it sets the list's scrollLeft so the entry is fully visible, clear of the
     fade at the right edge. scrollLeft only — scrollIntoView could move the page itself — and no animation. Nothing
     at all when the list fits (tablet and desktop) or the page has no entry of its own in the menu (a department or
     bureau, where onRoute marks none current). Run after onRoute marks the entry; applyChrome has already shown or
     hidden the entries this government has, before the first onRoute and on every one after. */
  const NAV_FADE = 28; // the fade at the list's right edge the current entry stays clear of
  function scrollNavCurrent() {
    const list = $('site-nav');
    if (!list || list.scrollWidth <= list.clientWidth) return;
    const a = list.querySelector(':scope > li > a[aria-current="page"]');
    if (!a) return;
    const lr = list.getBoundingClientRect(), ar = a.getBoundingClientRect();
    const want = ar.right - lr.left + list.scrollLeft - (list.clientWidth - NAV_FADE);
    list.scrollLeft = Math.max(0, Math.min(want, list.scrollWidth - list.clientWidth));
  }

  /* ---------- Detail pages: the Overview's long sections on pages of their own ----------
     One table drives all of them: each entry is an address (/<route>/<slug>/), the page's title, the controls its
     sections actually read, whether this government has it, the renderers it calls, and what to mount after. The
     Overview itself is untouched; these pages reuse the Overview's own section renderers, so for a fund, year, figure
     and comparison a section shows exactly the figures it shows there. scripts/build_pages.py writes an address only
     where `exists` holds, deciding from the same data (the manifest and budget.json), so an address the build writes
     is a page this file draws, and any other address opens the site's "Page not found", never an empty page. */
  const DETAIL_SLUGS = ['staff', 'debt-and-pensions', 'funds', 'income-sources', 'departments', 'spending-so-far', 'per-resident'];
  // The sections these pages took from the Overview, by element id: an old `?s=` link to one still finds it (onRoute).
  const MOVED_SECTIONS = { 'sec-staff': 'staff', 'sec-owes': 'debt-and-pensions', 'sec-pensions': 'debt-and-pensions', 'sec-yearend': 'debt-and-pensions', 'sec-audited': 'funds', 'sec-income-sources': 'income-sources', 'sec-departments': 'departments', 'sec-bta': 'spending-so-far', 'sec-perres': 'per-resident' };
  // Whether a page's sections have content for the government in view. Each test is the same gate its renderers use,
  // read from the same data they read (D and CFG), so the build and this file cannot disagree.
  const staffSource = () => has('staffing') || has('staff_counts') || has('roles');
  const debtPensionsSource = () => {
    const owes = !!SENT('owes_title') && ((((D.audited_debt || {}).rows) || []).some((r) => r.column === 'ending' && r.class === 'borrowing'));
    const bond = has('bond_schedule') && !!SENT('bs_title');
    const pensions = !!SENT('pension_title') && ((((D.pensions || {}).rows) || []).length > 0);
    const yearEnd = !!D.reserve && !!D.debt && (((D.debt || {}).rows) || []).length > 0;
    return owes || bond || pensions || yearEnd;
  };
  const fundsSource = () => has('audited') || D.funds.length > 1;
  const incomeSourcesSource = () => has('income_sources');
  const departmentsSource = () => !!O.flat;
  const perResidentSource = () => !!SENT('per_resident_title') && ((((D.population || {}).rows) || []).length > 0);
  const DETAIL_PAGES = [
    { slug: 'staff', title: () => SENT('detail_staff_title'), kind: 'expense', exists: staffSource,
      // The City's budgeted-positions section reads Budget year, Compare with and Fund; the County's staff counts take no
      // part in any of them (its years are the documents' own); the School's roles section reads Budget year only.
      controls: () => (has('staffing') ? ['ym', 'c', 'f'] : has('staff_counts') ? [] : has('roles') ? ['ym'] : []),
      sections: () => overviewStaffHTML(),
      after: () => { mountStaff(); mountStaffCounts(); mountRolesStaff(); } },
    { slug: 'debt-and-pensions', title: () => SENT('detail_debt_title'), kind: 'expense', exists: debtPensionsSource,
      // None of these panels reads a control: they show every year the audit and the forms print.
      controls: () => [],
      // The same order and arguments the merged Overview uses for this government and year.
      sections: () => { const k = key(S.y, S.m); return (D.granularity && D.granularity[k] === 'department') ? `${owesHTML()}${pensionsHTML()}` : `${yearEndHTML()}${bondScheduleHTML()}${owesHTML(true)}${pensionsHTML()}`; },
      after: () => { drawYearEnd(); drawOwes(); mountDebtSchedule(); drawBondSchedule(); drawPensions(); } },
    { slug: 'funds', title: () => SENT('detail_funds_title'), kind: 'expense', exists: fundsSource,
      // The fund table reads Budget year (and the audit statement reads Budget year and Fund); Compare with changes neither.
      controls: () => ['ym', 'f'],
      sections: () => { const k = key(S.y, S.m); return (D.granularity && D.granularity[k] === 'department') ? thinFundsHTML(k) : `${fundFlowPanelHTML(k)}${auditedHTML()}`; },
      after: () => { revExpAfter(); } },
    { slug: 'income-sources', title: () => SENT('detail_income_title'), kind: 'revenue', exists: incomeSourcesSource,
      controls: () => ['ym', 'c', 'f'],
      // incomeSourcesHTML() reads the revenue side; the page forces it, as the merged Overview does for its own copy.
      sections: () => { const k = key(S.y, S.m); return (D.granularity && D.granularity[k] === 'department') ? thinIncomeSourcesHTML() : incomeSourcesHTML(); },
      after: () => { mountIncomeSources(); homePies.forEach(([id, items]) => drawSidePie(id, items)); } },
    { slug: 'departments', title: () => V('department_plural'), kind: 'expense', exists: departmentsSource,
      controls: () => ['ym', 'c', 'f'],
      sections: () => departmentsPanelHTML(key(S.y, S.m)),
      after: () => { mountDeptHistory(); } },
    { slug: 'spending-so-far', title: () => SENT('bta_title'), kind: 'expense', exists: () => has('bta_progress'),
      // The monthly report has no controls of its own: it is the primary fund's, for the report's own year. The page
      // draws it at the primary fund and the newest year whatever the address carried, then puts the reader's
      // selections back, so the link home keeps them. loadBta() fetches the report and redraws when it arrives.
      controls: () => [],
      sections: () => { const keep = { f: S.f, y: S.y, m: S.m }; S.f = primFund(); S.y = D.newest_year; S.m = defaultMeasure(D.newest_year); const html = btaPanelHTML(); S.f = keep.f; S.y = keep.y; S.m = keep.m; return html; },
      after: () => { loadBta(); } },
    { slug: 'per-resident', title: () => SENT('per_resident_title'), kind: 'expense', exists: perResidentSource,
      // The figures are the government's newest-year figures over its population, for the primary fund and all funds
      // together: no control changes them.
      controls: () => [],
      sections: () => perResidentHTML(),
      after: () => {} },
  ];
  const detailPageEntry = (slug) => DETAIL_PAGES.find((p) => p.slug === slug) || null;
  // The same decision scripts/build_pages.py makes, for a government whose data file this page has not loaded (the
  // switch): from the manifest alone — its features, its text and its fund list.
  function detailPageInManifest(g, slug) {
    const feats = g.features || {}, txt = g.text || {};
    if (slug === 'staff') return !!(feats.staffing || feats.staff_counts || feats.roles);
    if (slug === 'debt-and-pensions') return !!(txt.owes_title || (feats.bond_schedule && txt.bs_title) || txt.pension_title || g.fund_balance_page);
    if (slug === 'funds') return !!(feats.audited || (g.funds || []).length > 1);
    if (slug === 'income-sources') return !!feats.income_sources;
    if (slug === 'departments') return false; // org.flat is not in the manifest; only the government in view can confirm it
    if (slug === 'spending-so-far') return !!feats.bta_progress; // the monthly Detail Budget to Actual report: the City only, where the build wrote bta.json
    if (slug === 'per-resident') return !!txt.per_resident_title;
    return false;
  }
  function detailPageExistsFor(govId, slug) { const e = detailPageEntry(slug); return govId === ENT ? !!(e && e.exists()) : detailPageInManifest(GOV(govId), slug); }
  // The fund list a detail page's Fund control offers: All funds and the funds the figure has lines in, never the
  // Reserve Fund — these pages have no reserve view, and an address naming it resets to the default fund, as on the
  // other non-home pages.
  function detailFundChoices() {
    const present = new Set(rows(key(S.y, S.m)).map((r) => r.fund));
    return [['', 'All funds'], ...D.funds.filter((f, i) => present.has(i) || f === S.f).map((f) => [f, fn(f)])];
  }
  // The controls bar with only the controls this page's sections read; a control the page does not use is left out
  // rather than shown dead. The stamp sits in the page head (as on the merged Overview), so the bar carries none.
  function detailControlsHTML(active) {
    if (!active.length) return '';
    const k = key(S.y, S.m);
    let fields = '';
    if (active.includes('ym')) fields += selField('f-y', 'ym', 'Budget year', figureOptions(figureKeys(), k));
    if (active.includes('c')) {
      const thinYear = !!(D.granularity && D.granularity[k] === 'department');
      const cmpKeys = thinYear && D.proposed ? [k, key(D.proposed.year_before, 'budget')].filter(Boolean) : compareKeys(k);
      fields += selField('f-c', 'c', 'Compare with', figureOptions(cmpKeys, S.c, { none: true, off: k, offWhy: 'the budget year shown' }));
    }
    const fundList = [];
    if (active.includes('f')) {
      const choices = detailFundChoices();
      choices.forEach(([v]) => fundList.push(v));
      fields += selField('f-f', 'f', 'Fund', choices.map(([v, label]) => `<option value="${esc(v)}"${v === S.f ? ' selected' : ''}>${esc(label)}</option>`).join(''));
    }
    return controlsWrap(fields, '', explainHTML({ shown: active.includes('ym') ? [S.m] : [], comparing: active.includes('c') ? [mOf(S.c)] : [], funds: active.includes('f') ? fundList : [] }));
  }
  // One detail page: a plain link back to the Overview that keeps the selections, the heading with the year and figure
  // in view and the site's status stamp, the controls the page uses, and the sections. An address the government has
  // no content for is the site's "Page not found", never an empty page.
  function detailPage(slug) {
    const entry = detailPageEntry(slug);
    if (!entry || !entry.exists()) return notFound('Page');
    S.k = entry.kind; // the sections read the side the merged Overview forces; Income sources reads the revenue side
    homePies = []; // the page's own pies, filled by its sections and drawn after
    // A section that is silent for the fund in the address (a utility fund has no per-resident story) is drawn for the
    // primary fund instead, so a link that carries the Overview's selections never opens a page with nothing on it. A
    // year with nothing to show keeps the controls and says so.
    let body = entry.sections();
    if (!body.trim() && S.f !== DEFAULT_FUND) { S.f = DEFAULT_FUND; homePies = []; body = entry.sections(); }
    if (!body.trim()) body = `<p class="empty">${esc(SENT('detail_empty'))}</p>`;
    // The stamp names the budget year in view, so it stands only where the page has a Budget year to choose: over
    // audited balances or a staff count of other years it would date them wrongly.
    const active = entry.controls(), stamp = active.includes('ym') ? `<p class="mv-status">${statusHTML()}</p>` : '';
    const title = entry.title();
    document.title = pageTitle(title);
    const back = `<p class="back-link"><a href="${esc(homeHash())}">&#8249; ${esc(SENT('detail_back'))}</a></p>`;
    return {
      html: `${back}<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(title)}</h1>${stamp}</header>${detailControlsHTML(active)}${body}`,
      after: () => entry.after(),
    };
  }
  // The pages this government has, for the job that shortens the Overview to link them: { slug, title, href }, the
  // href keeping the current selections. Nothing on the Overview links it yet.
  function detailPages() { return DETAIL_PAGES.filter((p) => p.exists()).map((p) => ({ slug: p.slug, title: p.title(), href: eh(`${p.slug}?${query()}`) })); }

  /* The links of the menu's More detail group: the pages above in the Overview's order, then the Fund Balance page where
     the government has one, as moreDetailHTML() lists them. `on` marks the page in view. */
  function moreDetailLinks() {
    if (!MERGED) return []; // not mergedHome(): that is true on the Overview alone, and the group stays on the pages it links
    const out = detailPages().map((p) => ({ ...p, on: route.name === 'detail' && route.slug === p.slug }));
    if (CFG.fund_balance_page) out.push({ slug: 'fund-balance', title: SENT('fund_balance_title'), href: balanceHash(), on: route.name === 'balance' });
    return out;
  }

  /* ---------- render / events ---------- */
  async function onRoute(scroll = true) { // true: a new page (top, or a `?s=` section); false: a redraw in place; null: the first paint (honour `?s=`, leave a reload's scroll alone)
    if (!D) return;
    drawnAt = selfHref();
    const { r, q, ent } = parseHash();
    if (ent !== ENT) { if (await loadEntity(ent)) onRoute(true); return; } // the other entity: load it, then draw this address
    route = r;
    if (scroll) { aboutOpen = false; explainOpen = false; controlsOpen = false; const ls = $('view-status'); if (ls) ls.textContent = ''; } // a new page: the last control announcement no longer applies
    if (q.get('c') === 'none') { applyQuery(q); S.c = ''; } else applyQuery(q);
    const askedY = q.get('y');
    // /fund-balance only exists for a government whose forms print the page (manifest `fund_balance_page`): elsewhere an old
    // link or bookmark opens that government's reserve view, where the balance is shown.
    if (route.name === 'balance' && !CFG.fund_balance_page) { navigate(homeHash(D.reserve ? { f: D.reserve.name } : { f: DEFAULT_FUND }), true); return; }
    if (route.name !== 'home' && route.name !== 'balance' && (route.name !== 'changes' || !has('changes_any_pair')) && isReserve()) S.f = DEFAULT_FUND; // the reserve has no departments or bureaus
    if (route.name === 'changes' && !has('changes_any_pair') && S.y !== D.newest_year) { S.y = D.newest_year; S.m = defaultMeasure(S.y); S.c = defaultCompare(S.y, S.m); } // only the pairs the data holds are shown
    wcYearFell = route.name === 'changes' && askedY != null && +askedY !== S.y; // any year What changed cannot draw opens the newest, and says so
    // A year its reports print only at department level: the report prints the year before beside it and nothing else at
    // that level, so Compare with is that year or none -- never a year the reports do not print.
    if (D.granularity && D.granularity[key(S.y, S.m)] === 'department') {
      const printedCmp = key(D.proposed.year_before, 'budget');
      if (S.c && S.c !== printedCmp) S.c = printedCmp;
    }
    // A government with a Fund balance page (manifest `fund_balance_page`): its Fund list entry opens that page, so the
    // balance is not drawn twice (the Overview keeps the Fund Balance and debt by year panel).
    if (route.name === 'home' && CFG.fund_balance_page && D.reserve && S.f === D.reserve.name) { navigate(eh(`fund-balance?${query()}`), true); return; }
    // A link to a section that left the Overview for a page of its own opens that page at the section, selections kept.
    const movedTo = route.name === 'home' && mergedHome() ? MOVED_SECTIONS[q.get('s')] : null;
    if (movedTo && detailPageEntry(movedTo).exists()) { navigate(eh(`${movedTo}?${query()}&s=${q.get('s')}`), true); return; }
    if (mergedHome()) S.k = 'expense'; // money in is drawn from the revenue lines whatever the address said
    // A redraw in place (a control changed) keeps what the reader typed in the line-items search; a new page starts from `?q=`.
    const keepQ = scroll === false && !q.has('q') && (route.name === 'dept' || route.name === 'bureau') && drawnRoute === route.name + ':' + (route.dept || '') + '/' + (route.bureau || '');
    T.sort = 'sel'; T.dir = -1; T.q = route.name === 'dept' || route.name === 'bureau' ? (keepQ ? T.q : q.get('q') || '') : ''; T.shown = PAGE_SIZE;
    drawnRoute = route.name + ':' + (route.dept || '') + '/' + (route.bureau || '');
    if (controlsOpen) { controlsOpenedAt = window.scrollY; controlsIgnoreUntil = Date.now() + 300; } // a redraw resizes the page: that is not the reader scrolling the open bar away
    destroyCharts();
    bothPage = false;
    T.kind = 'all'; // a new page starts on All; an old ?k= sets it again below
    notesShown = new Set();
    const detailSlug = route.name === 'detail' ? route.slug : '';
    if ((route.name === 'home' || detailSlug === 'staff') && has('roles')) await loadRoles(); // the Overview's Staff section quotes the newest state file
    if ((route.name === 'home' || detailSlug === 'staff') && has('staff_counts')) await loadStaffCounts(); // the Overview's Staff section reads the government's staff counts
    if (has('meeting_refs')) await loadMeetings(); // change notes, project decisions and the Overview's statements link a moment (once per government)
    // Totals by Year's projection years for a government whose books print none, from the forecast it presented at a
    // recorded meeting, and the audit's bond schedule: each file is read only where the build wrote one.
    if (route.name === 'home' && has('presented_projection')) await loadPresentedForecast();
    if (((route.name === 'home' && !mergedHome()) || detailSlug === 'debt-and-pensions') && SENT('bs_title')) await loadBondSchedule();
    let page;
    if (route.name === 'home') page = { html: homeView(), after: () => { if (isReserve()) drawReserve(); else { drawTrend(); drawBondSchedule(); revExpAfter(); homePies.forEach(([id, items]) => drawSidePie(id, items)); mountDeptHistory(); mountFlowHistory(); mountStaff(); mountStaffCounts(); mountRolesStaff(); mountIncomeSources(); mountMergedFlow(); } } };
    else if (route.name === 'changes') page = changesPage();
    else if (route.name === 'dept') page = deptPage();
    else if (route.name === 'about') page = { html: '<header class="page-head"><h1 id="page-h" tabindex="-1">About the data</h1></header>' };
    else if (route.name === 'terms') page = termsPage(q);
    else if (route.name === 'corrections') page = correctionsPage();
    else if (route.name === 'calendar' || route.name === 'home-rule') page = calendarPage(route);
    else if (route.name === 'tax') page = taxPage();
    else if (route.name === 'capital') page = await capitalPage();
    else if (route.name === 'project') page = await projectPage(route);
    else if (route.name === 'projection') page = await projectionPage();
    else if (route.name === 'staff-roles') page = await staffRolesPage();
    else if (route.name === 'detail') page = detailPage(route.slug);
    else if (route.name === 'balance') page = { html: formBalanceView(), after: () => drawFormBalance() };
    else if (route.name === 'missing') page = notFound('Page');
    else page = bureauPage();
    if (page.redirect) { navigate(page.redirect, true); return; }
    if (wcYearFell && page.html) page.html = page.html.replace('</header>', `</header><p class="hint wc-yearnote" role="status">${esc(changeYearsNote())}</p>`);
    if (route.name === 'about') document.title = pageTitle('About the data');
    else if (route.name === 'missing') document.title = pageTitle('Page not found');
    $('view').innerHTML = page.html;
    addEyebrow();
    $('about').hidden = route.name !== 'about';
    document.body.classList.toggle('mv-home', route.name === 'home' && mergedHome());
    document.body.classList.toggle('about-page', route.name === 'about');
    document.body.classList.toggle('terms-page', route.name === 'terms');
    document.body.classList.toggle('calendar-page', route.name === 'calendar' || route.name === 'home-rule');
    page.after?.();
    // Every page's overflowing tables get the sideways-scroll hint once the page's HTML is in #view and its after hook
    // has run (new pages and redraws in place alike); the observer picks up tables inserted after this.
    tableScrollHints();
    watchTableScrolls();
    // Mark where the reader is in the contents.
    const here = route.name === 'changes' ? 'changes' : route.name === 'about' || route.name === 'corrections' ? 'about' : route.name === 'terms' ? 'terms' : route.name === 'capital' ? 'capital' : route.name === 'project' ? 'project' : route.name === 'projection' ? 'projection' : route.name === 'calendar' ? 'calendar' : route.name === 'home-rule' ? 'home-rule' : route.name === 'tax' ? 'tax' : route.name === 'balance' ? 'balance' : route.name === 'staff-roles' ? 'staff-roles' : 'home'; // the reserve view (a fund view on the Overview) marks Overview; the Fund balance page marks its own header entry
    const onUnit = route.name === 'dept' || route.name === 'bureau';
    document.querySelectorAll('#site-nav a').forEach((a) => { if (a.dataset.nav === here && !onUnit && route.name !== 'detail') a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    scrollNavCurrent(); // the phone's one-row menu: the current entry never hides off the right edge
    pinControls();
    renderRail(here, onUnit);
    renderSwitch();
    // The rail's "What changed" link keeps the fund (the Reserve Fund included: that page says it shows the General Fund),
    // the figure and the comparison, and Spending / Income; from an earlier year it opens the newest year's defaults.
    const wcLink = document.querySelector('#site-nav a[data-nav="changes"]');
    if (wcLink && route.name !== 'changes') {
      const nm = defaultMeasure(D.newest_year);
      wcLink.setAttribute('href', changesHash(S.y === D.newest_year ? {} : { y: D.newest_year, m: nm, c: defaultCompare(D.newest_year, nm) }));
    }
    // A `?s=` link opens at its section on any page: the element the address names, if this page has one. A closed
    // disclosure is opened first, so the section it holds is where the reader lands. Every route is allowed, because a
    // link carries a section only when the page it names has one, and one that does not is simply no jump.
    const jumpTo = q.get('s') ? $(q.get('s')) : null; // e.g. "How this is counted" from the Overview
    // A `?s=` deep link opens at its section — on a new page (scroll) and on the first paint (scroll === null, from
    // boot), so a shared or bookmarked link lands where it points. A redraw passes false and leaves the reader put.
    if (jumpTo && scroll !== false) {
      if (jumpTo.tagName === 'DETAILS') jumpTo.open = true;
      jumpTo.scrollIntoView();
      jumpTo.focus({ preventScroll: true });
    } else if (scroll) {
      window.scrollTo({ top: 0 });
      $('page-h')?.focus({ preventScroll: true });
      if (T.q && $('sec-lines')) $('sec-lines').scrollIntoView(); // arrived from "Jump to…" with a line item: show the table
    }
  }

  /* Every page heading says which budget the page is about: a quiet eyebrow above the h1 with the entity's name from
     config.json (`entities.<id>.entity.short`). The h1 is described by it, so a screen reader announces both. */
  function addEyebrow() {
    const h = $('page-h'); if (!h || h.previousElementSibling?.id === 'page-eyebrow') return;
    const p = document.createElement('p'); p.className = 'eyebrow'; p.id = 'page-eyebrow'; p.textContent = CFG.name || CFG.short; // the full name, state and all: "County of Lancaster, Pennsylvania"
    h.before(p); h.setAttribute('aria-describedby', 'page-eyebrow');
  }

  /* The pinned controls bar. --pin-h on <html> is how much of the bar stays on screen once pinned (0 where a page has no
     controls); html's scroll-padding-top uses it, so in-page jumps and keyboard focus land below the bar. On phones the
     status stamp scrolls away and the controls under it stay (top: -stamp height). A ResizeObserver keeps the numbers
     right when the bar wraps or the window changes; .is-stuck draws the ink rule under the bar once it is pinned. */
  let pinObserver = null, pinScroll = null, pinMeasure = null;
  function pinControls() {
    pinObserver?.disconnect(); pinObserver = null;
    if (pinScroll) { window.removeEventListener('scroll', pinScroll); pinScroll = null; }
    const root = document.documentElement, bar = $('controls');
    if (!bar) { root.style.setProperty('--pin-h', '0px'); pinMeasure = null; return; }
    const measure = () => {
      const stamp = bar.querySelector('.controls-stamp');
      bar.style.setProperty('--stamp-h', `${stamp ? stamp.offsetHeight + parseFloat(getComputedStyle(stamp).marginBottom) : 0}px`);
      const top = parseFloat(getComputedStyle(bar).top) || 0;
      root.style.setProperty('--pin-h', `${Math.ceil(bar.offsetHeight + top)}px`);
      pinScroll?.();
    };
    pinMeasure = measure;
    pinScroll = () => {
      const top = parseFloat(getComputedStyle(bar).top) || 0;
      bar.classList.toggle('is-stuck', window.scrollY > 0 && bar.getBoundingClientRect().top <= top + 1);
      // On phones the open fields close again once the reader scrolls, leaving only the selected values pinned.
      if (controlsOpen && Date.now() > controlsIgnoreUntil && Math.abs(window.scrollY - controlsOpenedAt) > 8) setControls(false);
    };
    window.addEventListener('scroll', pinScroll, { passive: true });
    pinObserver = new ResizeObserver(measure);
    pinObserver.observe(bar);
    measure();
  }
  function setControls(open) {
    const bar = $('controls'), btn = $('controls-compact');
    if (!bar || !btn) return;
    // Opening or closing the sticky bar changes the page's height and the browser shifts the scroll position. Keep
    // the reader's place and ignore that internal shift, so it isn't mistaken for a scroll that closes the fields.
    const y = window.scrollY;
    controlsOpen = open; controlsOpenedAt = y;
    if (open) controlsIgnoreUntil = Date.now() + 300;
    bar.classList.toggle('is-open', open);
    btn.setAttribute('aria-expanded', String(open));
    if (!open && explainOpen) setExplain(false);
    const restore = () => { if (window.scrollY !== y) window.scrollTo(0, y); pinMeasure?.(); };
    if (window.scrollY !== y) window.scrollTo(0, y);
    requestAnimationFrame(restore);
  }
  /* A choice made in the open fields leaves them open: the reader often changes two (Budget year, then Compare
     with), and the bar closes only by the bar's own button, Escape, or scrolling away from where it was opened. */
  function setExplain(open, focusToggle = false) {
    explainOpen = open;
    const t = $('explain-toggle'), p = $('explain'); if (!t || !p) return;
    t.setAttribute('aria-expanded', String(open)); p.hidden = !open;
    if (open) p.scrollTop = 0;
    if (focusToggle) t.focus();
  }

  /* Compare panel: switch between "this year vs. comparison" and "over time" without re-rendering. */
  function setPane(id) {
    cmpTab = id;
    document.querySelectorAll('[data-pane-tab]').forEach((b) => { const on = b.dataset.paneTab === id; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; });
    document.querySelectorAll('.cmp-pane').forEach((p) => { p.hidden = p.id !== `cmp-pane-${id}`; });
    charts.forEach((c) => c.resize());
  }

  function wire() {
    // Back and forward redraw the page they land on; a move to a #note on the same page (a footnote link) is only a scroll.
    window.addEventListener('popstate', () => { if (selfHref() !== drawnAt) onRoute(true); });
    // Links to the site's own pages are drawn in place (navigate) instead of loading the page again; an old #/… link
    // (content files still carry some) goes to its path. Handlers that already acted (in-page jumps) come first.
    document.addEventListener('click', (e) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const a = e.target.closest('a[href]');
      if (!a || (a.target && a.target !== '_self') || a.hasAttribute('download')) return;
      const h = a.getAttribute('href');
      if (h.startsWith('#/')) { e.preventDefault(); navigate(oldHashPath(h)); return; }
      if (h.startsWith('#')) return;
      const u = new URL(a.href);
      if (!isAppPath(u)) return;
      e.preventDefault();
      navigate(u.pathname + u.search);
    });
    // "Skip to content" moves focus to the main area without changing the page's address.
    // Rail links to this page's sections scroll like the in-page jumps do.
    $('site-nav')?.addEventListener('click', (e) => {
      const j = e.target.closest('[data-scroll]'); const t = j && $(j.dataset.scroll);
      if (!t) return;
      e.preventDefault(); t.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth' }); t.focus({ preventScroll: true });
    });
    $('skip-link')?.addEventListener('click', (e) => { e.preventDefault(); $('main').focus(); $('main').scrollIntoView(); });
    const view = $('view');
    view.addEventListener('change', (e) => {
      const sel = e.target.closest('select');
      if (!sel) return;
      if (sel.dataset.sel) onFilter(sel.dataset.sel, sel.value);
    });
    view.addEventListener('click', (e) => {
      if (e.target.closest('#controls-compact')) { setControls(!controlsOpen); return; }
      if (e.target.closest('#explain-toggle')) { setExplain(!explainOpen); return; }
      // In-page jump (e.g. "How this is counted"): scroll if the target is on this page, else follow the link.
      const jump = e.target.closest('[data-scroll]');
      if (jump && $(jump.dataset.scroll) && !$(jump.dataset.scroll).closest('#about')) {
        e.preventDefault();
        const tgt = $(jump.dataset.scroll);
        if (tgt.tagName === 'DETAILS') tgt.open = true;
        tgt.scrollIntoView({ behavior: reduceMotion() ? 'auto' : 'smooth' });
        tgt.focus({ preventScroll: true });
        return;
      }
      const pt = e.target.closest('[data-pane-tab]');
      if (pt) { setPane(pt.dataset.paneTab); return; }
      const tab = e.target.closest('[data-tab]');
      if (tab) { onFilter(tab.dataset.tab, tab.dataset.v); return; }
      const card = e.target.closest('[data-go]');
      if (card && !e.target.closest('a, button')) navigate(card.dataset.go);
    });
    view.addEventListener('toggle', (e) => { if (e.target.classList?.contains('org-about')) aboutOpen = e.target.open; }, true);
    // "What do these mean?": Escape closes it and returns focus to its toggle; so does leaving the controls (by Tab or a
    // click elsewhere), so the open panel never covers the part of the page in use.
    document.addEventListener('keydown', (e) => {
      if (e.key !== 'Escape' || e.defaultPrevented) return;
      if (explainOpen) { e.preventDefault(); setExplain(false, true); }
      else if (controlsOpen) { e.preventDefault(); setControls(false); $('controls-compact')?.focus(); }
    });
    view.addEventListener('focusout', (e) => { if (explainOpen && e.target.closest('#controls') && e.relatedTarget && !e.relatedTarget.closest('#controls')) setExplain(false); });
    document.addEventListener('pointerdown', (e) => { if (explainOpen && !e.target.closest('#controls')) setExplain(false); });
    // Name every data table and give sideways-scrolling regions a keyboard stop and a label.
    let a11yQueued = false;
    const a11yPass = () => {
      a11yQueued = false;
      document.querySelectorAll('#view table').forEach((t) => {
        if (t.querySelector('caption') || t.hasAttribute('aria-label') || t.hasAttribute('aria-labelledby')) return;
        const head = t.closest('section')?.querySelector('h1, h2')?.textContent.trim() || document.getElementById('page-h')?.textContent.trim() || '';
        const what = t.closest('details')?.querySelector('summary')?.textContent.trim().replace(/^Show (as a )?/i, '') || '';
        t.setAttribute('aria-label', [head, /^(table|values)$/i.test(what) ? 'data table' : what].filter(Boolean).join(', '));
      });
      document.querySelectorAll('#view .table-scroll, #view .chart-scroll').forEach((el) => {
        const over = el.scrollWidth > el.clientWidth + 1;
        if (over && !el.hasAttribute('tabindex')) {
          const n = el.querySelector('table')?.getAttribute('aria-label') || el.closest('section')?.querySelector('h2')?.textContent.trim() || 'Content';
          el.setAttribute('tabindex', '0'); el.setAttribute('role', 'region'); el.setAttribute('aria-label', `${n}, scrolls sideways`); el.dataset.a11y = '1';
        } else if (!over && el.dataset.a11y) {
          ['tabindex', 'role', 'aria-label', 'data-a11y'].forEach((a) => el.removeAttribute(a));
        }
      });
    };
    const queueA11y = () => { if (!a11yQueued) { a11yQueued = true; setTimeout(a11yPass, 50); } };
    new MutationObserver(queueA11y).observe(view, { childList: true, subtree: true });
    view.addEventListener('toggle', queueA11y, true);
    window.addEventListener('resize', queueA11y);
    view.addEventListener('keydown', (e) => {
      const pb = e.target.closest('[data-pane-tab]');
      if (pb && ['ArrowLeft', 'ArrowRight'].includes(e.key)) {
        e.preventDefault();
        const o = [...pb.parentElement.querySelectorAll('[data-pane-tab]')].find((x) => x !== pb);
        if (o) { setPane(o.dataset.paneTab); o.focus(); }
        return;
      }
      // Spending / Income (a radio group): arrow keys move the choice, Home / End go to the first / last.
      const b = e.target.closest('[data-tab]');
      if (!b || !['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown', 'Home', 'End'].includes(e.key)) return;
      const btns = [...b.parentElement.querySelectorAll('button')], i = btns.indexOf(b);
      const n = e.key === 'Home' ? btns[0] : e.key === 'End' ? btns[btns.length - 1]
        : btns[(i + (e.key === 'ArrowRight' || e.key === 'ArrowDown' ? 1 : -1) + btns.length) % btns.length];
      e.preventDefault(); if (n === b) return; onFilter(n.dataset.tab, n.dataset.v);
      requestAnimationFrame(() => $('view').querySelector(`[data-tab="${n.dataset.tab}"][data-v="${n.dataset.v}"]`)?.focus());
    });
  }

  /* ---------- Search: pages, funds, terms, departments, bureaus and line items ----------
     A combobox with a listbox: arrow keys move, Enter opens, Escape closes. A line item opens its bureau (or
     department) page with the line-item search pre-filled (the q= parameter). */
  let jumpIndex = null;
  const JT = () => V('levels', ['Department', 'Unit', 'Line item']);
  function buildJumpIndex() {
    const JT_ = JT(); // eslint-disable-line

    const out = [];
    O.departments.forEach((d, i) => out.push({ t: JT_[0], name: d.name, sub: '', href: deptHash(i, { f: DEFAULT_FUND, ...(d.income === true ? { k: 'revenue' } : d.income === false ? { k: 'expense' } : {}) }), hay: d.name.toLowerCase(), rank: 0 }));
    O.units.forEach((u, i) => { if (u.kind === 'bureau' && O.departments[u.dept].bureaus) out.push({ t: JT_[1], name: u.name, sub: O.departments[u.dept].name, href: unitHash(i), hay: `${u.name} ${O.departments[u.dept].name}`.toLowerCase(), rank: 1 }); });
    const seen = new Set();
    D.accounts.forEach((a) => {
      const id = `${a[0]}|${a[1]}`; if (seen.has(id)) return; seen.add(id);
      const u = O.codes[a[0].split('-')[0]]; if (u == null) return;
      const unit = O.units[u], dept = O.departments[unit.dept];
      const over = { k: D.categories[a[5]] === 'Revenue' ? 'revenue' : 'expense', f: D.funds[a[2]] };
      const base = dept.bureaus && unit.kind !== 'whole-department' ? unitHash(u, over) : deptHash(unit.dept, over);
      out.push({ t: JT_[2], name: a[1], sub: `${a[0]} · ${unit.kind === 'bureau' ? unit.name : dept.name}`, href: `${base}&q=${encodeURIComponent(a[0])}`, hay: `${a[0]} ${a[1]} ${unit.name}`.toLowerCase(), rank: 2 });
    });
    return out;
  }
  /* The site's own pages, funds and defined words, ahead of the budget's lines in a typed search. Read from the menu and
     the pages this government has, so a page it lacks is never offered. `key` is what kinds/<kind>.yaml `search_words`
     names a page by. Built per search, not cached: the addresses carry the selections in view. */
  function searchPages() {
    const plain = (h) => { const x = document.createElement('i'); x.innerHTML = h; return x.textContent.trim(); };
    const row = (t, rank, key, name, href) => ({ t, rank, key, name, sub: '', href, hay: name.toLowerCase() });
    const P = SENT('search_page'), out = [];
    document.querySelectorAll('#site-nav > li:not([hidden]) > a[data-nav][href]').forEach((a) => out.push(row(P, -3, a.dataset.nav, a.textContent.trim(), a.getAttribute('href'))));
    detailPages().forEach((p) => out.push(row(P, -3, p.slug, plain(p.title), p.href)));
    if (CFG.fund_balance_page) out.push(row(P, -3, 'fund-balance', plain(SENT('fund_balance_title')), balanceHash()));
    if (has('roles')) out.push(row(P, -3, 'staff-roles', 'Staff roles', eh('staff-roles')));
    out.push(row(P, -3, 'corrections', plain(AT('corrections_title')), eh('corrections')));
    if (D.reserve && !CFG.fund_balance_page) out.push(row(P, -3, 'reserve', D.reserve.name, homeHash({ f: D.reserve.name })));
    if (D.funds.length > 1) D.funds.forEach((f) => out.push(row(SENT('search_fund'), -2, '', fn(f), homeHash({ f }))));
    [...figureWords(), ...otherWords(), ...fundingWords()].forEach(([id, name]) => out.push(row(SENT('search_term'), -1, '', plain(name), termHref(`term-${id}`))));
    return out;
  }
  /* Everyday words for what the books call something else (kinds/<kind>.yaml `search_words`): the entries a search
     matches, by the whole phrase or by its first three letters or more. */
  const searchWords = (q) => (CFG.search_words || []).filter((e) => e.words.some((w) => w === q || (q.length >= 3 && w.startsWith(q)) || q.startsWith(`${w} `)));
  function initJump() {
    const input = $('jump-input'), list = $('jump-list'), status = $('jump-status');
    if (!input || !list) return;
    let items = [], active = -1;
    const close = () => { list.hidden = true; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); active = -1; };
    // The results sit directly under the field, at least 360px wide (or the field's width, if wider) so a name is not one
    // word per line in the narrow rail, and no taller than the room left in the window; the list scrolls inside that.
    // It is fixed to the window, because the rail clips anything that overflows it. When the field sits so low that less
    // than 220px is left under it (the bottom of the rail), the list opens above the field instead, in the larger room.
    const place = () => {
      if (list.hidden) return;
      const r = input.getBoundingClientRect(), vw = document.documentElement.clientWidth, vh = window.innerHeight, pad = 8;
      // In the rail (1100px and up) the list keeps to the field's width instead of the 360px floor, so it never
      // spills past the panel into the page; the rows stack their chip over the name (.jump-narrow) to stay readable.
      const width = vw >= 1100 ? r.width : Math.min(Math.max(360, r.width), vw - 2 * pad);
      const left = Math.max(pad, Math.min(r.left, vw - pad - width));
      list.classList.toggle('jump-narrow', width < 300);
      const below = vh - r.bottom - 4 - pad, above = r.top - 4 - pad, up = below < 220 && above > below;
      Object.assign(list.style, { position: 'fixed', left: `${left}px`, width: `${width}px`, right: 'auto', maxHeight: `${Math.max(120, up ? above : below)}px`,
        top: up ? 'auto' : `${r.bottom + 4}px`, bottom: up ? `${vh - r.top + 4}px` : 'auto' });
    };
    window.addEventListener('resize', place);
    document.addEventListener('scroll', place, true);
    const setActive = (i) => {
      active = i;
      list.querySelectorAll('[role=option]').forEach((o, n) => { o.setAttribute('aria-selected', String(n === i)); if (n === i) o.scrollIntoView({ block: 'nearest' }); });
      if (i >= 0) input.setAttribute('aria-activedescendant', `jump-opt-${i}`); else input.removeAttribute('aria-activedescendant');
    };
    const go = (it) => { close(); input.value = ''; status.textContent = ''; navigate(it.href); };
    function render() {
      const q = input.value.trim().toLowerCase();
      if (!q) { close(); status.textContent = ''; return; }
      jumpIndex = jumpIndex || buildJumpIndex();
      const has_ = (x, words) => words.split(/\s+/).every((t) => x.hay.includes(t));
      const pages = searchPages(), also = searchWords(q), keys = also.flatMap((e) => e.pages || []), lines = also.map((e) => e.lines).filter(Boolean);
      const hits = [...pages.filter((x) => has_(x, q) || keys.includes(x.key)),
        ...jumpIndex.filter((x) => has_(x, q) || (x.rank === 2 && lines.some((l) => x.name.toLowerCase().includes(l))))];
      // Pages an everyday word points at come in the word list's order (Tax Calculator first for "property tax").
      const listed = (x) => { const i = x.key && !has_(x, q) ? keys.indexOf(x.key) : -1; return i < 0 ? 0 : i + 1; };
      hits.sort((a, b) => a.rank - b.rank || (b.hay.startsWith(q) - a.hay.startsWith(q)) || listed(a) - listed(b) || a.name.localeCompare(b.name));
      const take = (t, n) => hits.filter((x) => x.t === t).slice(0, n);
      // A government with no middle level names two levels alike (County: Department, Department, Line item): the
      // repeated name is one group, so no department is listed twice.
      const jt = [SENT('search_page'), SENT('search_fund'), SENT('search_term'), ...JT()], cap = [5, 3, 3, 4, 6, 8];
      items = jt.flatMap((t, i) => (jt.indexOf(t) === i ? take(t, cap[i]) : []));
      // Nothing found: say what the search covers and offer the pages most questions end at. None is preselected, so
      // Enter never opens a page the reader did not choose.
      const none = !items.length;
      if (none) items = ['tax', 'changes', 'terms'].map((k) => pages.find((x) => x.key === k)).filter(Boolean);
      list.innerHTML = (none ? `<li class="jump-none" role="presentation">${esc(SENT('search_none'))}</li>` : '')
        + items.map((it, i) => `<li role="option" id="jump-opt-${i}" aria-selected="false" data-i="${i}"><span class="jt">${esc(it.t)}</span><span class="jn">${esc(it.name)}</span>${it.sub ? `<span class="js">${esc(it.sub)}</span>` : ''}</li>`).join('');
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
      place();
      setActive(none || !items.length ? -1 : 0);
      status.textContent = none ? SENT('search_none') : items.length ? `${items.length} result${items.length === 1 ? '' : 's'}${hits.length > items.length ? ` shown of ${hits.length}` : ''}. Use the up and down arrow keys, then Enter.` : 'No matches.';
    }
    /* The browse list: the whole roster rather than a search — every department of this government, grouped under
       letter headings where the org data carries letters (the County's account-code prefixes), and the second level
       (bureaus, functions) nested under its department with the kind's own level words as the row chips. Line items
       are not browsed — they stay reachable by typing. Rows navigate exactly like the typed index's own department
       and unit rows, so fund, year and comparison behave the same either way. */
    function browse() {
      if (!O || !(O.departments || []).length) { close(); status.textContent = ''; return; }
      const jt = JT();
      // The roster reads as a directory: departments in alphabetical order. The County's account-code
      // letters are an accounting artifact, not a heading a reader can use, so they group nothing here.
      const order = O.departments.map((d, i) => i)
        .sort((a, b) => String(O.departments[a].name).localeCompare(String(O.departments[b].name), undefined, { sensitivity: 'base' }) || a - b);
      items = [];
      const opt = (it, cls) => {
        const i = items.length;
        items.push(it);
        return `<li role="option" id="jump-opt-${i}" aria-selected="false" data-i="${i}"${cls ? ` class="${cls}"` : ''}><span class="jt">${esc(it.t)}</span><span class="jn">${esc(it.name)}</span>${it.sub ? `<span class="js">${esc(it.sub)}</span>` : ''}</li>`;
      };
      const html = [];
      for (const di of order) {
        const d = O.departments[di];
        html.push(opt({ t: jt[0], name: d.name, sub: '', href: deptHash(di, { f: DEFAULT_FUND, ...(d.income === true ? { k: 'revenue' } : d.income === false ? { k: 'expense' } : {}) }) }));
        if (d.bureaus) for (let ui = 0; ui < O.units.length; ui++) {
          const u = O.units[ui];
          if (u.dept === di && u.kind === 'bureau') html.push(opt({ t: jt[1], name: u.name, sub: '', href: unitHash(ui) }, 'jump-bureau'));
        }
      }
      const nUnit = items.length - order.length;
      list.innerHTML = html.join('');
      list.hidden = false; input.setAttribute('aria-expanded', 'true');
      place();
      setActive(items.length ? 0 : -1);
      status.textContent = `Browse list: ${order.length} ${jt[0].toLowerCase()}${order.length === 1 ? '' : 's'}${nUnit ? ` and ${nUnit} ${jt[1].toLowerCase()}${nUnit === 1 ? '' : 's'}` : ''}. Use the up and down arrow keys, then Enter.`;
    }
    input.addEventListener('input', () => { if (input.value.trim()) render(); else browse(); });
    input.addEventListener('focus', () => { if (input.value.trim()) render(); else browse(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (list.hidden) { if (input.value.trim()) render(); else browse(); return; }
        if (items.length) setActive(active < 0 ? (e.key === 'ArrowDown' ? 0 : items.length - 1) : (active + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length);
      } else if (e.key === 'Enter') { if (!list.hidden && items[active]) { e.preventDefault(); go(items[active]); } }
      else if (e.key === 'Escape') { if (!list.hidden) { e.preventDefault(); close(); } else input.value = ''; }
    });
    list.addEventListener('mousedown', (e) => { const li = e.target.closest('[data-i]'); if (li) { e.preventDefault(); go(items[+li.dataset.i]); } });
    input.addEventListener('blur', () => setTimeout(close, 120));
  }

  /* ---------- What changed for a year printed only at department level ----------
     The Revenue and Expense Summary reports print department totals and account groups, not the line items behind
     them, so the change against the year before is shown at those two levels and says so. */
  /* The report names a department as it prints it ("Department of Public Safety"); the site may shorten that name (`org.departments[].printed` keeps it)
     (`org.departments[].printed`), so any name that comes from a report's rows goes through this before it shows. */
  const siteDeptName = (n) => (O.departments.find((d) => (d.printed || d.name) === n) || {}).name || n;
  function thinChangeData() {
    const P = D.proposed;
    if (!P) return null;
    const f = P.funds.find((x) => x.fund === S.f) || P.funds.find((x) => x.fund === primFund()) || P.funds[0];
    const row = (label, v, extra) => ({ label, a: v[0], b: v[1], ...extra });
    const depts = (f.depts || []).map((d) => ({ ...row(siteDeptName(d.name), d.spending), code: d.code, page: d.page })).filter((r) => r.a || r.b)
      .sort((x, z) => Math.abs(z.b - z.a) - Math.abs(x.b - x.a));
    const groups = (f.categories.expense || []).map(([n, v, pg]) => row(n, v, { page: pg })).sort((x, z) => Math.abs(z.b - z.a) - Math.abs(x.b - x.a));
    const income = (f.categories.revenue || []).map(([n, v, pg]) => row(n, v, { page: pg })).sort((x, z) => Math.abs(z.b - z.a) - Math.abs(x.b - x.a));
    return { P, f, depts, groups, income };
  }
  const thinTable = (rows, what) => {
    const t = thinChangeData() || {}, k = t.P ? key(t.P.year, 'proposed') : null, doc = t.f ? t.f.doc : null;
    const cell = (r, v) => src(money(v), k, doc, r.page);
    return `<div class="table-scroll"><table class="table ledger" aria-label="${esc(what)}, ${esc(t.f ? fn(t.f.fund) : '')}">
    <thead><tr><th scope="col">${esc(what)}</th><th scope="col" class="num">${yl(D.proposed.year_before)}</th><th scope="col" class="num">${yl(D.proposed.year)}</th>
    <th scope="col" class="num">Change</th></tr></thead><tbody>${rows.map((r) => `<tr><th scope="row">${esc(r.label)}</th>
      <td class="num">${cell(r, r.a)}</td><td class="num">${cell(r, r.b)}</td><td class="num${r.b < r.a ? ' neg' : ''}">${money(r.b - r.a)}</td></tr>`).join('')}</tbody></table></div>`;
  };
  /* The home page's compact panel: the largest department moves, then the whole comparison on What changed. */
  /* ---------- A year its reports print only at department and account-group level (the 2027 proposal) ----------
     The reports print each fund twice: revenue and expense by department (totals only), then by object account for
     the fund as a whole (no department). Both lists are in budget.json `proposed`, so the page can still show income
     by source, spending by the County's departments, and every fund's income and spending -- the sections a book year
     gets -- while the line-item sections say what the reports do not print (text.proposed_no_detail). No figure here
     is one the reports do not print. */
  // The County's departments are the letters on its org chart (General Government, Courts and Row Offices, …); every
  // department code (A1111, C1200) starts with one. The flow names those, as a book year's page does.
  function thinSpendingGroups(gf, doc) {
    const m = new Map();
    // The report names a department as it prints it ("Department of Public Safety"); the site may shorten that name,
    // so both spellings resolve to the same department.
    const byName = new Map(O.departments.flatMap((x, i) => [[x.name, i], [x.printed || x.name, i]]));
    for (const d of gf.depts) {
      // The report names the department it prints a total for: with no group above the departments (County, `org.flat`)
      // that name is a department on the site; otherwise the code's letter names the group it belongs to.
      const dc = thinRowDept(d);
      const di = dc >= 0 ? dc : byName.has(d.name) ? byName.get(d.name) : O.departments.findIndex((x) => x.letter === (d.code || ' ')[0]);
      const id = di >= 0 ? `d${di}` : `L${(d.code || ' ')[0]}`;
      const o = m.get(id) || { name: di >= 0 ? O.departments[di].name : (d.code || ' ')[0], v: 0, cmp: 0, id: di,
                               href: di >= 0 ? deptHash(di) : null, d: doc, p: d.page, n: 0 };
      o.v += d.spending[1]; o.cmp += d.spending[0]; o.p = Math.min(o.p, d.page); o.n += 1;
      m.set(id, o);
    }
    // One printed row is that row as printed (linked to its page); more than one is this site's sum (calculated).
    for (const o of m.values()) o.calc = o.n > 1;
    return [...m.values()].sort((a, b) => b.v - a.v);
  }
  function thinFlowHTML(k) {
    const t = thinChangeData();
    if (!t) return '';
    const { P, f: gf } = t, doc = gf.doc;
    // The All funds view draws every fund together, as its headline totals do (calculated sums of the funds' printed
    // totals, linked to the first page that carries them); a fund's own view draws that fund alone.
    const fl = S.f ? [gf] : P.funds, sumAt = (g, i) => fl.reduce((a, f) => a + g(f)[i], 0);
    const out = { v: sumAt((f) => f.spending, 1), d: doc, p: gf.spending_page || gf.page, k }, outCmp = { v: sumAt((f) => f.spending, 0) };
    const inc = { v: sumAt((f) => f.income, 1), d: doc, p: gf.income_page || gf.page, k }, incCmp = { v: sumAt((f) => f.income, 0) };
    const groups = new Map();
    for (const f of fl) for (const g of thinSpendingGroups(f, f.doc)) {
      const o = groups.get(g.name);
      if (!o) groups.set(g.name, { ...g }); else { o.v += g.v; o.cmp += g.cmp; }
    }
    const items = [...groups.values()].sort((a, b) => b.v - a.v).map((g) => ({ name: g.name, href: g.href, calc: g.calc, hist: g.id, sel: { v: g.v, d: g.d, p: g.p }, cmp: { v: g.cmp } }));
    const sources = new Map();
    for (const f of fl) for (const [n, v, p] of f.categories.revenue) {
      // The report's own name for the group, as printed: the County's 2027 reports print "Charges to County Agencies".
      const name = n, o = sources.get(name);
      if (!o) sources.set(name, { name, v: v[1], cmp: v[0], d: f.doc, p }); else { o.v += v[1]; o.cmp += v[0]; }
    }
    // The key each row's chevron opens by: the group's words, the same normalisation thinIncomeHist keys
    // its points by, so the flow and the Income Sources panel open the same history for the same group.
    const inGroups = [...sources.values()].map((o) => ({ ...o, key: groupWords(o.name) }));
    const gap = out.v - inc.v;
    return `<section class="panel mv-panel" id="sec-flow" tabindex="-1" aria-labelledby="flow-t">${mergedSectionHTML(
      k, out, outCmp, inc, incCmp, items, inGroups, gap > 0 && D.reserve ? { v: gap } : null)}</section>`;
  }
  /* The fund page's department list, for a government with one level (County): every department in the scope, not the
     four the flow's ledger names before folding, and the change bars the retired group pages carried (PLAN.md D1).
     A department's name opens its page; its row opens the source page in the book, as the old home's ledger did. */
  function departmentsPanelHTML(k) {
    if (!O.flat) return '';
    const sel = groupTotals(scoped(k), (r) => r.od, k);
    const cmp = S.c ? groupTotals(scoped(S.c), (r) => r.od, S.c) : new Map();
    const ids = [...new Set([...sel.keys(), ...cmp.keys()])]
      .sort((a, b) => (sel.get(b)?.v || 0) - (sel.get(a)?.v || 0));
    if (!ids.length) return '';
    const items = ids.map((d) => ({ id: d, name: O.departments[d].name, href: deptHash(d), sel: sel.get(d), cmp: cmp.get(d) }));
    const notes = new Map();
    const total = totalOf(scoped(k), k), cmpTotal = S.c ? totalOf(scoped(S.c), S.c) : null;
    const ledger = ledgerHTML(items, { total, cmpTotal, k, notes });
    const bars = S.c ? divBars(items.filter((i) => i.sel && i.cmp).map((i) => ({ label: i.name, href: i.href, f: i.cmp, t: i.sel })),
      { from: S.c, to: k }, 'wc-div-dept', { title: V('department') }) : '';
    return `<section class="panel" id="sec-departments" tabindex="-1" aria-labelledby="dep-t"><h2 class="panel-title" id="dep-t">${SENT('departments_title')}</h2>
      ${ledger}${gapNotes(notes)}
      <p class="panel-note after">${SENT('departments_note')} Amounts open the source page in the ${esc(bookWord())}.</p>
      ${bars ? `<details class="values wc-lines-d"><summary>Change by ${esc(V('department').toLowerCase())}</summary>${bars}</details>` : ''}</section>`;
  }
  // What changed, in the site's What changed block: a lede, then the spending change, income change and the draw.
  function thinChangedHTML() {
    const t = thinChangeData();
    if (!t) return '';
    const { P, f: gf } = t, y = yl(P.year), yb = yl(P.year_before);
    const doc = gf.doc, pk = key(P.year, 'proposed');
    const spPage = gf.spending_page || gf.page, inPage = gf.income_page || gf.page;
    const ds = gf.spending[1] - gf.spending[0], ps = pctOf(ds, gf.spending[0]);
    const di = gf.income[1] - gf.income[0], pi = pctOf(di, gf.income[0]);
    const gap = gf.spending[1] - gf.income[1];
    const at = (v, page, text = money(v)) => src(text, pk, doc, page) || text;
    return `<section class="panel wc-home" aria-labelledby="wch-t"><h2 class="panel-title" id="wch-t">What changed in ${y}</h2>
      <p class="wc-lede-sm">The ${y} proposed budget spends ${at(gf.spending[1], spPage)} from the ${esc(fn(D.funds[0]))}, ${mny(Math.abs(ds))} (${fmtPct(Math.abs(ps))}) ${ds > 0 ? 'more' : 'less'} than the ${esc(seriesLabel(key(P.year_before, 'budget')))}. It expects ${at(gf.income[1], inPage)} of income, ${mny(Math.abs(di))} (${fmtPct(Math.abs(pi))}) ${di > 0 ? 'more' : 'less'}, and draws ${at(gap, spPage)} from the ${esc(D.reserve ? D.reserve.name : 'fund balance')}.</p>
      ${tileListHTML(thinTiles())}
      ${changeSummaryHTML(noteItems('home', '', { hideTax: taxTileShown(pk) }))}
      <p class="wc-home-more"><a class="btn btn-primary" href="${esc(changesHash())}">See everything that changed →</a></p></section>`;
  }
  /* A printed source's year-by-year totals: the account-group totals every book prints on its Revenue Summary, and the
     2027 report's own two columns for the years since. The books rename a group ("Charges County Agencies", "Charges to
     County Agencies"), so the names match on their words, not their punctuation. */
  function thinIncomeHist() {
    const t = thinChangeData();
    if (!t) return new Map();
    const { P, f: gf } = t, doc = gf.doc, pk = key(P.year, 'proposed'), yb = P.year_before;
    const at = new Map(); // the group's words -> { name, pts: Map(year -> point) }
    const slot = (n) => {
      const k = groupWords(n);
      if (!at.has(k)) at.set(k, { name: n, pts: new Map() });
      return at.get(k);
    };
    for (const x of D.printed || []) {
      if (x.level !== 'account_group' || x.kind !== 'revenue' || x.group !== gf.fund) continue;
      const g = slot(x.name);
      for (const [k, v] of Object.entries(x.values)) g.pts.set(parseKey(k).y, { y: parseKey(k).y, m: 'budget', v, t: { k, d: x.doc, p: x.page } });
    }
    for (const [n, v, p] of gf.categories.revenue || []) {
      const g = slot(n);
      g.pts.set(yb, { y: yb, m: 'budget', v: v[0], t: { k: pk, d: doc, p } });
      g.pts.set(P.year, { y: P.year, m: 'proposed', v: v[1], t: { k: pk, d: doc, p } });
    }
    return at;
  }
  // Income Sources, in the table a book year gets: the year's amount by source and the change from the year before.
  // A source the books have printed for longer opens its history, in the same fold the book years' panel uses.
  function thinIncomeSourcesHTML() {
    const t = thinChangeData();
    if (!t) return '';
    const { P, f: gf } = t, y = yl(P.year), yb = yl(P.year_before);
    const doc = gf.doc, pk = key(P.year, 'proposed'), hist = thinIncomeHist();
    srcPts = new Map();
    const rows = gf.categories.revenue.map(([n, v, p], i) => {
      const h = hist.get(groupWords(n)), pts = h ? [...h.pts.values()].sort((a, b) => a.y - b.y) : [];
      const name = n;
      const withHist = pts.filter((x) => x.v != null).length > 2;
      if (withHist) srcPts.set(`t${i}`, { name, money: true, pts });
      return { name, v: v[1], cmp: v[0], p, id: `t${i}`, withHist };
    });
    const all = { name: 'All', v: gf.income[1], cmp: gf.income[0], p: gf.income_page };
    const row = (r) => `<tr><th scope="row">${r.withHist ? `<button type="button" class="li-toggle is-toggle" data-is="${r.id}" aria-expanded="false">${esc(r.name)}</button>` : esc(r.name)}</th>
      <td class="num">${src(money(r.v), pk, doc, r.p || 1)}</td>
      <td class="num">${r.v - r.cmp === 0 ? 'No change' : deltaHTML(r.v - r.cmp, r.cmp, mny)}</td></tr>`;
    const anyHist = rows.some((r) => r.withHist);
    return `<section class="panel" id="sec-income-sources" tabindex="-1" aria-labelledby="is-t"><h2 class="panel-title" id="is-t">Income Sources${S.f ? '' : `: ${esc(fn(gf.fund))} only`}</h2>
      <div class="table-scroll"><table class="table"><thead><tr><th scope="col">Source</th><th scope="col" class="num">${y} Proposed</th><th scope="col" class="num">Change on ${yb}</th></tr></thead>
      <tbody>${rows.map((r) => row(r)).join('')}</tbody>
      <tfoot>${row(all)}</tfoot></table></div>
      <p class="panel-note after">Income in the ${esc(fn(gf.fund))} by source, as the ${y} reports print it. The rows are the account groups the report prints. The columns match the line items: the year, the year before and the change. Draws from the ${esc(reserveFund())} and transfers between funds are not income. They are left out. Every figure is on the ${y} report.${anyHist ? ' A source the books have printed for longer opens its history.' : ''}${S.f ? '' : ' The other funds\' income is in Income vs. Spending by Fund below; the Income and spending section above adds all the funds together.'}</p></section>`;
  }
  // Income vs. Spending by Fund: the section a book year gets, filled by revExpAfter() from the same series. The
  // proposed year's per-fund totals are printed entries (budget.json `printed`, level "proposed"), so no fund is
  // labelled calculated and no sum of the site's own stands in for a printed figure.
  function thinFundsHTML(k) {
    if (!thinChangeData()) return '';
    return `<section class="panel" aria-labelledby="re-title"><h2 class="panel-title" id="re-title">Income vs. Spending by Fund: ${esc(seriesLabel(k))}</h2>
      <div class="chart-box"><canvas id="re-chart" role="img" aria-label="Income and spending by fund"></canvas></div>
      <div class="with-pie" id="re-wrap"><div class="table-scroll"><table class="table" id="re-table"></table></div></div></section>`;
  }
  function thinChangesPage() {
    const t = thinChangeData();
    if (!t) return notFound('Comparison');
    const P = t.P, y = yl(P.year), yb = yl(P.year_before);
    const d = t.f.spending[1] - t.f.spending[0], p = pctOf(d, t.f.spending[0]);
    const pk = key(P.year, 'proposed'), page = t.f.spending_page || t.f.page;
    document.title = pageTitle(`What changed: ${y}${S.f ? ' · ' + fn(S.f) : ''}`);
    return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">What changed in ${y}</h1>
      <p class="wc-lede">Spending ${d > 0 ? 'up' : d < 0 ? 'down' : 'flat'} ${mny(Math.abs(d))}${p == null ? '' : ` (${fmtPct(Math.abs(p))})`} on the ${esc(seriesLabel(key(P.year_before, 'budget')))}${S.c && S.c !== key(P.year_before, 'budget') ? ` (compared with ${esc(seriesLabel(S.c))})` : ''}, from ${src(money(t.f.spending[0]), pk, t.f.doc, page)} to ${src(money(t.f.spending[1]), pk, t.f.doc, page)}.</p>
      <p class="panel-note">The proposed reports print department totals and account groups. The line items behind them are not in the reports. So the ${y} budget can be compared with ${yb} at these levels only. Every figure links to its report page.</p></header>
      ${filtersHTML()}
      ${tileListHTML(thinTiles())}
      ${changeSummaryHTML(noteItems('changes', '', { hideTax: taxTileShown(pk) }))}
      <section class="panel"><h2 class="panel-title">Spending by department</h2>${thinTable(t.depts, 'Department')}</section>
      <section class="panel"><h2 class="panel-title">Spending by account group</h2>${thinTable(t.groups, 'Group')}</section>
      <section class="panel"><h2 class="panel-title">Income by account group</h2>${thinTable(t.income, 'Group')}</section>` };
  }

  /* ---------- about ---------- */
  /* Notes quote source page numbers; the site does not show page references. Each reference is removed whole, with the
     words that introduce it ("on", "as on", "see") and any brackets it leaves empty, so the sentence still reads. A
     reference that opens a sentence ("p133 sits where…") becomes "That page" / "Those pages". */
  function scrubPages(text) {
    const lone = String.raw`(?:\d{4}\s+)?(?:\b(?:pp\.?|pages)\s*\d+(?:\s*(?:[-–/,]|and|&|or)\s*\d+)*|\b(?:p\.?|page)\s*\d+(?:\s*[-–/]\s*\d+)?)`;
    const list = String.raw`${lone}(?:\s*(?:,|and|&|or|/)\s*${lone})*`;
    const has = new RegExp(list, 'i'), strip = new RegExp(String.raw`(?:,?\s*\bas(?: on| in)?\s+|\s*\b(?:on|from|at|in|for)\s+)?${list}`, 'gi');
    const filler = String.raw`(?:see|also|and|or|as|on|from|at|in|for|the)`;
    const bare = (t) => !/[A-Za-z0-9]/.test(t.replace(new RegExp(String.raw`\b${filler}\b`, 'gi'), ''));
    let t = text.replace(/(\s*)\(([^()]*)\)/g, (m, sp, inner) => {
      if (!has.test(inner)) return m;
      let s = inner.replace(strip, '');
      for (let prev = null; prev !== s;) { prev = s; s = s.replace(/^\s*[,;:]\s*/, '').replace(new RegExp(String.raw`(?:^|[\s,;])${filler}\s*$`, 'i'), '').replace(/\s*[,;:]\s*$/, ''); }
      return bare(s) ? '' : `${sp}(${s.trim()})`;
    });
    t = t.replace(new RegExp(String.raw`(^|[.!?:;]\s+)(${list})(?=\s*,?\s*[a-z])`, 'gi'), (m, lead, refs) => {
      const w = /[-–/,&]|\b(?:and|or)\b|\bpp|\bpages/i.test(refs) ? 'those pages' : 'that page';
      return lead + (/;/.test(lead) ? w : w.charAt(0).toUpperCase() + w.slice(1));
    });
    return t.replace(strip, '').replace(/\(\s*\)/g, '').replace(/,\s*,/g, ',').replace(/\s+([,.;:)])/g, '$1').replace(/\s{2,}/g, ' ').trim();
  }
  /* Group each heading with what follows it, so wide screens can lay the sections out as a grid. */
  function groupAbout() {
    const ab = $('about-body'), secs = [];
    [...ab.childNodes].forEach((n) => {
      if (n.nodeType === 1 && n.classList.contains('about-h')) { secs.push(document.createElement('section')); secs[secs.length - 1].className = 'about-sec'; }
      if (secs.length) secs[secs.length - 1].appendChild(n);
    });
    secs.forEach((x) => { if (x.querySelector('details, .about-wide') || new RegExp(`Known problems|Get the data|${fn(primFund()).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')} balance|Actual figures`).test(x.firstChild.textContent)) x.classList.add('about-sec-wide'); ab.appendChild(x); });
    $('generated').textContent = `Data built ${D.generated.slice(0, 10)}.`;
  }
  /* The page's words come from governments/<id>/content/about.yaml (manifest `about.text`); {0}, {1} … are filled from
     the values passed in order — links and counts built from the data. A missing key shows nothing (never a placeholder);
     check_dataset.py fails the build when a section the layout lists, or the calendar note, has no words. */
  const AT = (k, v = []) => {
    const t = (CFG.about && CFG.about.text || {})[k];
    return t == null ? '' : String(t).replace(/\{(\d+)\}/g, (m, i) => (v[+i] != null ? v[+i] : m));
  };
  /* "The 2026 Budget was adopted Dec 24, 2025 (Resolution 79 of 2025).": government.yaml `adopted` names the one year
     it belongs to; no other year carries it. Empty for a government with none. */
  const adoptedSentence = () => (CFG.adopted ? `The ${yl(CFG.adopted.year)} Budget was ${esc(CFG.adopted.text)}.` : '');
  /* The government's own words for itself, from its vocabulary (kinds/*.yaml `self_reference` / `self_possessive`:
     "the city" / "the City's" for the City, "the County" / "the County's" for the County). */
  const selfWord = (k, cap) => { const w = V(k); return esc(cap ? w.charAt(0).toUpperCase() + w.slice(1) : w); };
  const selfRef = (cap) => selfWord('self_reference', cap), selfPos = (cap) => selfWord('self_possessive', cap);
  /* Corrections to the site itself (notes/site_corrections.csv -> manifest about.corrections, newest first): what was wrong,
     then what it says now. About keeps one short section (the count, the newest date, a link); the list is the page at
     /<route>/corrections. All words are content/about.yaml `text.corrections*`. */
  const correctionRows = () => CFG.about?.corrections || [];
  function correctionsSummary() {
    const rows = correctionRows();
    if (!rows.length) return AT('corrections_none');
    const newest = rows.map((c) => c.date).sort().pop();
    return AT(rows.length === 1 ? 'corrections_one' : 'corrections', [rows.length, esc(longDate(newest)), eh('corrections')]);
  }
  function correctionsPage() {
    document.title = pageTitle(AT('corrections_title'));
    const items = correctionRows().map((c) => `<li><strong>${esc(longDate(c.date))}${c.page ? `, ${esc(c.page)}` : ''}.</strong> ${esc(c.what_was_wrong)} <em>Now:</em> ${esc(c.what_changed)}</li>`).join('');
    return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(AT('corrections_title'))}</h1></header>
      <div class="about corrections-page">${AT('corrections_page', [items ? `<ul>${items}</ul>` : AT('corrections_empty'), eh('about')])}</div>` };
  }
  /* The About page: one body for every government. The sections shown, and their order, are the government's own
     `layout` in content/about.yaml (manifest `about.layout`); each section's words are its `text`. A section's slot
     values come from the data, and a section whose data the government lacks renders as nothing. */
  function renderAbout() {
    const A = D.actuals, ac = CFG.adopted, P = D.projection, pdf = (rel) => `${CFG.pdf_path}${rel.split('/').map(encodeURIComponent).join('/')}`;
    const RS = D.reserve?.sources || [];
    const prime = esc(fn(CFG.primary_fund)), primePos = `${prime}'s`, resv = esc(CFG.reserve_name || '');
    const yrsOf = (m) => Object.values(D.series).filter((x) => x.measure === m).map((x) => x.year).sort((a, b) => a - b);
    const actualYears = yrsOf('actual'), projYears = yrsOf('projected'), am = yrsOf('amended'), ad = yrsOf('adopted');
    const figs = (b) => Object.values(D.series).filter((s) => s.year + D.rule[s.measure].book_offset === b.year && D.docs[Array.isArray(s.doc) ? s.doc[0] : s.doc] === b.doc)
      .sort((a, c) => a.year - c.year || PICK_ORDER.indexOf(c.measure) - PICK_ORDER.indexOf(a.measure)).map((s) => `${yl(s.year)} ${LABEL[s.measure].toLowerCase()}`);
    // A book that lists the years it supplies (`figures`) is named and described by those; one that does not is described from the series.
    const bookName = (b) => (b.figures ? `${yl(b.year)} ${bookWord().replace(/\b\w/g, (c) => c.toUpperCase())}` : `${yl(b.year)} ${/revised|proposed/i.test(b.doc) ? 'Revised Proposed Budget' : 'Adopted Budget'}`);
    const nameOf = Object.fromEntries([...D.books.map((b) => [b.doc, bookName(b)]), ...(A?.sources || []).map((x) => [x.file, `${yl(x.year)} audited annual report`]), ...RS.map((x) => [x.file, x.resolution])]);
    const books = D.books.filter((b) => b.used).map((b) => {
      const f = b.figures ? [] : figs(b);
      const supplies = b.figures ? `supplies ${b.figures.map((y) => `${yl(y)} Budget`).join(' and ')}` : (f.length ? 'supplies ' + f.join(', ') : 'no figures under the selection rule');
      return `<li><a href="${pdf(b.doc)}" target="_blank" rel="noopener">${esc(nameOf[b.doc])}</a> (<a href="${pdf(b.doc)}" download>download PDF</a>): ${supplies}.</li>`;
    }).join('');
    // The newest year's own book, for a sentence that names that year's book (the County's "2027 budget book prints these departments").
    const newestBook = D.books.find((b) => b.used && b.year === D.newest_year), newestBookHref = newestBook ? pdf(newestBook.doc) : (O.chart_doc ? pdf(O.chart_doc) : '');
    const projBookLi = P ? (() => {
      const href = `${CFG.pdf_path}${encodeURIComponent(D.docs[P.doc])}`;
      return `<li><a href="${href}" target="_blank" rel="noopener">${esc(P.years.join('–'))} Budget Projections</a> (<a href="${href}" download>download PDF</a>): supplies ${P.years.map((y) => `${yl(y)} projection`).join(', ')}.</li>`;
    })() : '';
    const cal = calB();
    const resols = RS.map((x) => `<li><a href="${pdf(`Resolutions/${x.file}`)}" target="_blank" rel="noopener">${esc(x.resolution)}</a> (<a href="${pdf(`Resolutions/${x.file}`)}" download>download PDF</a>; <a href="${esc(x.url)}" target="_blank" rel="noopener">County page</a>): the ${yl(x.budget_year)} budget.</li>`).join('');
    const acfrs = (A?.sources || []).map((x) => `<li><a href="${pdf(`ACFR/${x.file}`)}" target="_blank" rel="noopener">${esc(nameOf[x.file])}</a> (<a href="${pdf(`ACFR/${x.file}`)}" download>download PDF</a>; <a href="${esc(x.url)}" target="_blank" rel="noopener">County archive page</a>).</li>`).join('');
    // Notes that quote the audited reports (a government with `actuals`) are cleaned of page numbers and file names, and the ones about the audit's own "original" column are counted rather than listed; other notes only lose their page numbers.
    const tidy = A ? cleanNote : scrubPages;
    const shownIssues = A ? D.known_issues.filter((i) => !noOriginal(i.note)) : D.known_issues, nOrig = D.known_issues.length - shownIssues.length;
    const issues = shownIssues.map((i) => `<li>${esc(nameOf[i.source_doc] || i.source_doc.replace(/\.pdf$/i, ''))}: ${esc(tidy(i.note))}</li>`).join('') + (nOrig ? `<li>${nOrig} further notes compare the audited report's own “original budget” column with the budget books. That column is not used on this site, so they are kept in the project <a href="${CFG.repository}">repository</a> and not listed here.</li>` : '');
    // One level (County): the departments as printed, no letter beside them; the letter is an account-code prefix, not a heading.
    // A government whose departments carry no letter (the School District's areas) shows the plain name.
    const groups = (O.departments || []).map((g) => (O.flat || !g.letter ? esc(g.name) : `${esc(g.name)} (${g.letter})`)).join(', ');
    const fundList = (CFG.fund_names || []).filter(([k]) => D.funds.includes(k)).map(([k, v]) => `<li>${esc(v)}</li>`).join('');
    const PR = D.context?.presentation;
    const merges = (CH?.account_changes || []).map((m) => `<li>${esc(m.from.join(' and '))} → ${esc(m.to)} ${esc(m.to_name)}: ${esc(m.evidence)}</li>`).join('');
    const part = {
      sources: () => AT('sources', [esc(CFG.possessive), `${yl(actualYears[0])}–${yl(actualYears[actualYears.length - 1])}`,
        projYears.length ? AT('sources_projected', [projYears.map(yl).join(', '), selfPos(), projYears.length > 1 ? 'these years is' : 'this year is']) : '',
        yl(D.newest_year),
        projectionYears().length ? AT('sources_projection', [projectionYears().map(yl).join(' and '), selfPos(), yl(P.after_year), srcDoc(esc(projBook()), P.doc, 1), yl(D.newest_year)]) : '',
        am.length || ad.length ? AT('sources_budget_figure', [am.length ? ` (${rangeText(am)})` : '', ad.length ? ` (${rangeText(ad)})` : '']) : '',
        ac && ac.year === D.newest_year ? `, ${esc(ac.text)}` : '', years().filter((y) => y < D.newest_year).sort((a, b) => a - b).map(yl).join(', '), books,
        adoptedSentence(), CFG.adoption ? ` ${esc(CFG.adoption.note)} (${adoptionSource(CFG.adoption)})` : '']),
      projections: () => (P ? AT('projections', [srcDoc(esc(projBook()), P.doc, 1), prime, P.years.map(yl).join(' and '),
        (P.assumptions[0] || {}).p ? srcDoc('assumptions', P.doc, P.assumptions[0].p) : 'assumptions', prime, selfRef(true), resv, yl(D.newest_year)]) : ''),
      reserve: () => (D.reserve ? AT('reserve', [resv, prime]) : ''),
      books: () => AT('books', [books, projBookLi, eh('terms'),
        cal ? AT('calendar_note', [eh('budget-calendar'), esc(cal.title), selfPos(), esc((cal.documents || {}).charter?.title || '')]) : '']),
      actuals: () => (A ? AT('actuals', [eh('terms'), yl(A.years[0]), yl(A.years[A.years.length - 1]), selfPos(),
        D.actuals_note.map((t) => cleanNote(t)).filter(Boolean).map((t) => `<li>${esc(t)}</li>`).join(''), acfrs]) : ''),
      context: () => {
        if (!PR) return '';
        const ctxRes = RS.find((x) => x.budget_year === D.context.year);
        return AT('context', [yl(D.context.year), pdf(`Resolutions/${ctxRes?.file || ''}`), esc(ctxRes?.resolution || 'the budget resolution'),
          yl(A.years[A.years.length - 1]), selfPos(), selfPos(true), pdf(PR.file), esc(PR.url)]);
      },
      departments: () => AT('departments', [selfPos(), O.chart_doc ? pdf(O.chart_doc) : '', yl(D.newest_year), O.desc_doc ? pdf(O.desc_doc) : '', esc(CFG.org_as_of || ''), groups, selfRef(true), newestBookHref]),
      elected: () => (O.elected_chart ? AT('elected', [selfRef(), esc(V('governing_body')), selfPos(true), pdfHref(O.elected_chart.d, O.elected_chart.p),
        yl(D.context?.year || D.newest_year), O.elected_chart.p, pdfHref(O.elected_list.d, O.elected_list.p)]) : ''),
      funds: () => AT('funds', [selfPos(true), selfPos(), fundList]),
      balance: () => (D.reserve ? AT('balance', [esc(D.reserve.name), primePos, esc(V('governing_body')), selfRef(), selfPos(), selfPos(true), resols, prime])
        : AT('balance_absent', [prime, selfPos(true), selfPos()])),
      validation: () => AT('validation', [D.conflict_count]),
      merges: () => AT('merges', [selfRef(), merges || '<li>None recorded.</li>']),
      totals: () => AT('totals', [selfRef(), selfPos(), GAP_SIGN]),
      income: () => AT('income', [ownFunds(), termHref('term-income'), resv]),
      known: () => AT('known', [selfPos(), shownIssues.length + (nOrig ? 1 : 0), issues || '<li>None recorded.</li>']),
      corrections: () => correctionsSummary(),
      limits: () => AT('limits'),
      who: () => (CFG.contact_email ? AT('who', [esc(CFG.contact_email)]) : ''),
      data: () => AT('data', [CFG.data_path, P ? ', with the projections in its <code>projection</code> block' : '', yl(D.newest_year), CFG.repository]),
      contact: () => (CFG.contact_email ? AT('contact', [esc(CFG.contact_email)]) : ''),
    };
    const L = CFG.about?.layout || { columns: [], after: [] }, show = (k) => (part[k] ? part[k]() : '');
    $('about-body').innerHTML = `
      <div class="about-grid">
${L.columns.map((keys) => `        <div class="about-col">
          ${keys.map(show).join('\n          ')}
        </div>`).join('\n')}
      </div>${(L.after || []).map((k) => `\n      ${show(k)}`).join('')}`;
    groupAbout();
  }

  /* ---------- Funds and terms: the reference page (/<route>/terms) ----------
     What each fund is paid for with (taxes or something else) and what every figure word on the site means. One page per
     entity; the fund rows follow D.funds, so a fund the data does not have is not listed. Opened from the "What do these
     mean?" panel under the controls, from the status stamp, from About and from the contents. */
  /* What each fund is paid for with and what it is: mapping/funds.csv (`paid_short`, `long_description`), carried in
     the manifest. A fund the government's file does not describe keeps the fallback below. */
  const fundInfo = (f) => {
    const x = (CFG?.funds || []).find((y) => y.name === f) || {};
    return [x.paid_short || x.paid_by || 'See the books', x.about || 'The books do not describe this fund.'];
  };
  // "2022–2027"; years shown by a label that has its own dash read "2025–26 to 2026–27".
  const rangeText = (ys) => (ys.length === 1 ? yl(ys[0]) : `${yl(ys[0])}${CFG?.fiscal_year ? ' to ' : '–'}${yl(ys[ys.length - 1])}`);
  // Which figures a fund has in the data. A fund with the same figures (measure and year) as the government's other
  // funds reads as one range of years; a fund whose figures differ (a fund the newest book no longer prints an
  // actual for) names each figure and its years, so a range never implies a figure the data does not have.
  function fundYears(i) {
    const all = Object.values(D.series), mine = all.filter((x) => x.funds.includes(i));
    const key = (x) => `${x.measure}|${x.year}`, have = new Set(mine.map(key));
    // The fullest fund's figures are the government's common set.
    const full = Math.max(...D.funds.map((_, f) => new Set(all.filter((x) => x.funds.includes(f)).map(key)).size));
    if (have.size >= full) return rangeText([...new Set(mine.map((x) => x.year))].sort((a, b) => a - b));
    const by = new Map();
    for (const x of mine) by.set(x.measure, [...(by.get(x.measure) || []), x.year]);
    const runs = (ys) => { const out = []; [...new Set(ys)].sort((a, b) => a - b).forEach((y) => { const l = out[out.length - 1]; if (l && y === l[1] + 1) l[1] = y; else out.push([y, y]); }); return out.map(([f, t]) => rangeText(f === t ? [f] : [f, t])); };
    return [...by.entries()].map(([m, ys]) => `${LABEL[m] || m} ${runs(ys).join(', ')}`).join('; ');
  }
  const termDl = (items, cls = '') => `<dl class="terms-dl${cls}">${items.map(([id, t, d]) => `<dt id="term-${id}" tabindex="-1">${t}</dt><dd>${d}</dd>`).join('')}</dl>`;
  /* The wording shared by this page and the controls' "What do these mean?" panel (explainHTML): one copy of each.
     The last sentence follows the primary fund's own paid_short label from mapping/funds.csv (carried in the
     manifest, the same words its row here shows), so it says what the data says wherever the label is: a fund the
     file does not label gets no sentence rather than a claim, and a government with one fund has no "only" to make. */
  const FUND_INTRO = () => {
    const funds = CFG?.funds || [];
    const pf = funds.find((y) => y.name === primFund()) || {};
    const label = (pf.paid_short || pf.paid_by || '').trim();
    const tail = funds.length > 1 && label ? ` The ${esc(primFund())}'s money is ${esc(label.toLowerCase())}.` : '';
    return `A fund is a separate account kept for a purpose. Money in one fund is not mixed with another. So a fund paid for by fees can only be spent on its own service.${tail}`;
  };
  /* The government's own sentences about its figures and its main fund's balance: content/terms.yaml, converted from
     Markdown at build time and carried in the manifest. {{slots}} are filled here with values only the page knows. */
  const fill = (html, vars) => String(html == null ? '' : html).replace(/\{\{(\w+)\}\}/g, (m, k) => (k in vars ? vars[k] : m));
  // [id, name, definition] for the balance, or null where the data has none.
  function balanceWord() {
    if (!D.reserve) return null;
    const open = `<a href="${eh(`?f=${encodeURIComponent(D.reserve.name)}`)}">Open the ${esc(D.reserve.name)}</a>.`;
    const text = CFG.terms?.balance;
    return text ? ['balance', esc(D.reserve.name), fill(text, { open })] : null;
  }
  // Every figure word: [id, label, definition], in the government's order. The page lists them all; the controls' panel
  // the ones its entity uses.
  function figureWords() {
    const yrsOf = (m) => Object.values(D.series).filter((x) => x.measure === m).map((x) => x.year).sort((a, b) => a - b);
    const yr = (m) => (yrsOf(m).length ? rangeText(yrsOf(m)) : '');
    const vars = {
      newest_year: yl(D.newest_year),
      adopted_text: CFG.adopted && CFG.adopted.year === D.newest_year ? `, ${esc(CFG.adopted.text)}` : '',
      adopted_sentence: adoptedSentence(),
      repository: CFG.repository,
      adopted_years: yr('adopted') ? ` It is the budget figure for ${yr('adopted')}, where the books print no Amended figure.` : '',
      actuals_years: D.actuals ? rangeText(D.actuals.years) : 'some years',
      totals_link: `<a href="${eh('about?s=about-totals')}">Printed and calculated totals</a>`,
      // The note a government writes about a budget it adopted before its adopted book is out
      // (government.yaml text.adoption), filled into the {{adoption_note}} slot of the figure the
      // note describes; nothing where the government has none, so no stray space or braces is left.
      adoption_note: CFG.adoption && CFG.adoption.note ? ` ${esc(CFG.adoption.note)} (${adoptionSource(CFG.adoption)})` : '',
    };
    return (CFG.terms?.figures || []).map((f) => [f.id, f.id === 'calculated' ? '<span class="calc-tag">calculated</span>' : esc(f.title || LABEL[f.id] || f.id), fill(f.text, f.id === CFG.adoption?.measure ? vars : { ...vars, adoption_note: '' })]);
  }
  // The ways a capital project is paid for (bond, grant, a state loan): content/terms.yaml `funding`. They are not figure
  // words, so they get a panel of their own, and the capital page links each one here by `termHref('term-' + id)`.
  const fundingWords = () => (CFG.terms?.funding || []).map((f) => [f.id, esc(f.title), fill(f.text, {})]);
  // Words the pages use that are not figure words (a mill, a bureau): content/terms.yaml `words`, in the government's order.
  const otherWords = () => (CFG.terms?.words || []).map((f) => [f.id, esc(f.title), fill(f.text, { repository: CFG.repository })]);
  function termsPage(q) {
    document.title = pageTitle('Funds and terms');
    const fundRows = D.funds.map((f, i) => {
      const [paid, text] = fundInfo(f);
      const label = esc(fn(f));
      return `<tr><th scope="row">${label}<span class="ctx-note">In the data: ${fundYears(i)}</span></th><td><strong>${esc(paid)}</strong></td><td>${esc(text)}</td></tr>`;
    }).join('');
    const bal = balanceWord();
    const ns = CFG.terms?.not_shown;
    const notShown = ns ? `<dt id="term-${ns.id}" tabindex="-1">${esc(ns.title)}</dt><dd>${fill(ns.text, { newest_year: yl(D.newest_year), adopted_text: CFG.adopted && CFG.adopted.year === D.newest_year ? ` (${esc(CFG.adopted.text)})` : '', adopted_sentence: adoptedSentence(), adopted_years: '' })}</dd>` : '';
    const html = `<header class="page-head"><h1 id="page-h" tabindex="-1">Funds and terms</h1>
        <p class="lede-sm">This page shows which of ${esc(CFG.possessive)} funds are paid for by taxes and which are not. It also says what each figure word on this site means.</p></header>
      <section class="panel" id="terms-funds" tabindex="-1" aria-labelledby="tf-t"><h2 class="panel-title" id="tf-t">Funds</h2>
        <p class="hint" style="margin-top:0">${FUND_INTRO()}</p>
        <div class="table-scroll"><table class="table terms-table"><thead><tr><th scope="col">Fund</th><th scope="col">Paid for by</th><th scope="col">What it is</th></tr></thead><tbody>${fundRows}</tbody></table></div>
        ${bal ? termDl([bal], ' terms-after') : ''}</section>
      ${figureWords().length || notShown ? `<section class="panel" id="terms-figures" tabindex="-1" aria-labelledby="tw-t"><h2 class="panel-title" id="tw-t">Figure words</h2>
        <p class="hint" style="margin-top:0">${SENT('figures_note')} The figure in view is named in the stamp above the controls.</p>
        ${termDl(figureWords())}<dl class="terms-dl">${notShown}</dl></section>` : ''}
      ${otherWords().length ? `<section class="panel" id="terms-words" tabindex="-1" aria-labelledby="tov-t"><h2 class="panel-title" id="tov-t">Other words</h2>
        <p class="hint" style="margin-top:0">Words the pages use without explaining each time.</p>
        ${termDl(otherWords())}</section>` : ''}
      ${fundingWords().length ? `<section class="panel" id="terms-funding" tabindex="-1" aria-labelledby="tfund-t"><h2 class="panel-title" id="tfund-t">Types of funding</h2>
        <p class="hint" style="margin-top:0">${SENT('funding_note')}</p>
        ${termDl(fundingWords())}</section>` : ''}
      <p class="hint">${govIds().filter((o) => o !== ENT).map((o) => `Looking for the ${esc(GOV(o).label)}? <a href="${ehFor(o, 'terms')}">See the ${esc(GOV(o).short)} funds and terms</a>. `).join('')}Sources and how the figures are checked: <a href="${eh('about')}">About the data</a>.</p>`;
    return { html };
  }
  const termHref = (id) => eh(`terms?s=${id}`);

  /* ---------- The budget calendar (/<route>/budget-calendar) ----------
     Every government's page lives in governments/<id>/content/calendar.yaml: the documents it cites with the page that
     prints each section, the timeline's steps, and the panels' markup. This code only fills in the data-driven parts
     ({{timeline}}, {{limit_test}}, {{projections_note}}, the old-rules links and the [[section]] citations). A government
     without that file gets a one-line note instead, and no nav link. */
  const calB = () => CFG.calendar || null;
  const calDoc = (s) => {
    const bare = String(s).replace(/\(.*$/, ''), docs = Object.values(calB()?.documents || {});
    return docs.find((d) => ((d.section_pages || {})[s] ?? (d.section_pages || {})[bare]) != null) || null;
  };
  const charterPage = (s) => { const p = (calDoc(s) || {}).section_pages || {}; return p[s] ?? p[String(s).replace(/\(.*$/, '')]; };
  // A citation: the section number is the link, quiet like every source link, opening the document at its page.
  const cite = (s, text) => {
    const d = calDoc(s) || {}, label = text || `\u00a7 ${s}`;
    return `<a class="src cite" href="${esc(d.url)}#page=${charterPage(s)}" target="_blank" rel="noopener" title="Read it in the ${esc(d.title)}" aria-label="${esc(label)}: open the ${esc(d.title)} at that page">${esc(label).replace(/^\u00a7 /, '\u00a7&nbsp;')}</a>`;
  };
  const cites = (...ss) => `<span class="cites">(${ss.map((s) => cite(s)).join(', ')})</span>`;
  /* The timeline's steps, in time order. month: the band label (Jan–Dec, shown only when it changes from the step before;
     null for a step the charter ties to another step rather than a date); deadline: a date the charter requires;
     when: the date or timing in words; who: who acts; missed: what the charter says happens otherwise. */
  const calSteps = () => calB()?.steps || []; // content/calendar.yaml `steps`, in time order
  /* The step the calendar reaches next, from the reader's own clock: the soonest dated step on or after
     today. A step's `date` is MM-DD for a day the rules fix, which repeats every year (rolling into next
     year once this year's has passed), or YYYY-MM-DD for one year's date only — a date a government posts
     for a single cycle (a County's December dates) — which stops being marked once that day has passed
     rather than reappearing a year later as if it were still the posted date.
     A step tied to a notice, a meeting or another step has no date and is never named here: guessing one
     would put a deadline on the page that the rules do not set. */
  function calNextIndex() {
    const now = new Date(), y = now.getFullYear();
    const today = y * 10000 + (now.getMonth() + 1) * 100 + now.getDate();
    let at = -1, best = Infinity;
    calSteps().forEach((s, i) => {
      const m0 = String(s.date || '').match(/^(?:(\d{4})-)?(\d{2})-(\d{2})$/);
      if (!m0) return;
      const m = Number(m0[2]), d = Number(m0[3]);
      if (!(m >= 1 && m <= 12) || !(d >= 1 && d <= 31)) return;
      let key;
      if (m0[1]) {
        key = Number(m0[1]) * 10000 + m * 100 + d; // one year's date: no rolling on into the next year
        if (key < today) return;                   // that cycle's date has passed: never mark it again
      } else {
        key = y * 10000 + m * 100 + d;
        if (key < today) key += 10000; // this year's date has passed: the next one is a year on
      }
      if (s.done && Math.floor(key / 10000) === s.done.year) return; // that cycle's step has happened (calendar.yaml `done`)
      if (key < best) { best = key; at = i; }
    });
    return at;
  }
  const WHO_TAG = (w) => `<span class="cal-who-tag">${esc(w)}</span>`;
  /* The who-acts colour: content/calendar.yaml `actors` maps each name in a step's `who` to exec, board or public
     (the --who-* tokens); a name it leaves out is drawn neutral. The strip and the list colour a step by its first name. */
  const calWho = (w) => { const g = (calB()?.actors || {})[w]; return g ? `w-${g}` : 'w-none'; };
  const CAL_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const CAL_MONTH = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  /* The strip's month columns: from the first step's month, in time order. A month that comes round again once the
     cycle has moved past it (the County's January revision, the School District's September report) opens a 13th
     column instead of doubling up on the first. `col[i]` is step i's column, null for a step tied to another step. */
  function calAxis(steps) {
    const first = steps.find((s) => s.month);
    if (!first) return null;
    const start = CAL_MON.indexOf(first.month);
    let last = -1;
    const col = steps.map((s) => {
      if (!s.month) return null;
      let r = (CAL_MON.indexOf(s.month) - start + 12) % 12;
      while (r < last) r += 12;
      last = r;
      return r;
    });
    const n = Math.max(12, last + 1), ny = steps.findIndex((s) => s.new_year);
    return { cols: Array.from({ length: n }, (_, k) => (start + k) % 12), col, newYear: ny >= 0 ? col[ny] : -1 };
  }
  /* The step the strip, the list and the "Next:" line share. A step's id is `cal-s-N`, except the one the calendar
     reaches next: `cal-next`, the marker `?s=cal-next` (the Overview's "Next:" line) opens on. */
  const calStepId = (i, nextAt) => (i === nextAt ? 'cal-next' : `cal-s-${i + 1}`);
  /* The reader's own clock, read the way calNextIndex() reads it, and what it says about one step: 'next' (the step
     the calendar reaches next), 'done' (calendar.yaml `done`, in its own year), 'passed' (a date that names a year, once
     it is behind the clock: a repeating MM-DD date never passes) or ''. */
  function calClock() { const now = new Date(); return { y: now.getFullYear(), m0: now.getMonth(), d0: now.getDate(), today: now.getFullYear() * 10000 + (now.getMonth() + 1) * 100 + now.getDate() }; }
  function calKind(s, i, nextAt, clk) {
    if (i === nextAt) return 'next';
    if (s.done && s.done.year === clk.y) return 'done';
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s.date || ''));
    return m && Number(m[1]) * 10000 + Number(m[2]) * 100 + Number(m[3]) < clk.today ? 'passed' : '';
  }
  function calTimeline() {
    const steps = calSteps(), nextAt = calNextIndex(), ax = calAxis(steps);
    if (!steps.length || !ax) return '';
    const clk = calClock(), { y, m0, d0 } = clk;
    const swatch = (s, i) => `<span class="cal-sw ${calWho(s.who[0])}${s.month ? '' : ' is-tied'}" aria-hidden="true">${i + 1}</span>`;
    const flag = (k) => (k === 'next' ? '<span class="cal-chip-flag">Next</span>' : k === 'done' ? '<span class="cal-chip-flag is-o">Done</span>' : k === 'passed' ? '<span class="cal-chip-flag is-o">Date passed</span>' : '');
    const chip = (s, i) => {
      const k = calKind(s, i, nextAt, clk);
      return `<a class="cal-chip${s.deadline ? ' is-deadline' : ''}${k === 'next' ? ' is-next' : ''}${k === 'done' || k === 'passed' ? ' is-past' : ''}" href="${esc(selfHref())}" data-scroll="${calStepId(i, nextAt)}" title="${esc(s.when)}: ${esc(s.title)} (${esc(s.who.join(', '))})">${swatch(s, i)}<span class="cal-chip-tx">${flag(k)}<span class="cal-chip-t">${esc(s.short || s.title)}</span></span></a>`;
    };
    // Today's column: the current month's; where the month comes round twice, the one the next step is in or before.
    const nextCol = nextAt >= 0 ? ax.col[nextAt] : null;
    const hits = ax.cols.map((mi, k) => (mi === m0 ? k : -1)).filter((k) => k >= 0);
    const todayCol = hits.length ? (nextCol != null ? hits.filter((k) => k <= nextCol).pop() ?? hits[0] : hits[0]) : -1;
    const todayText = `Today, ${CAL_MONTH[m0]} ${d0}`;
    // The phone view draws today as a divider before the first step in that month not dated earlier than today.
    const earlier = (s) => { const m = /(\d{2})-(\d{2})$/.exec(String(s.date || '')); return !!m && Number(m[1]) === m0 + 1 && Number(m[2]) < d0; };
    const cells = ax.cols.map(() => []), tied = [];
    let divided = false;
    steps.forEach((s, i) => {
      const k = ax.col[i];
      if (k == null) { tied.push(chip(s, i)); return; }
      if (k === todayCol && !divided && !earlier(s)) { cells[k].push(`<span class="cal-today-div" aria-hidden="true">${todayText}</span>`); divided = true; }
      cells[k].push(chip(s, i));
    });
    if (todayCol >= 0 && !divided) cells[todayCol].push(`<span class="cal-today-div" aria-hidden="true">${todayText}</span>`);
    if (todayCol >= 0) cells[todayCol].unshift(`<span class="cal-today-mark" style="--frac:${((d0 - 0.5) / new Date(y, m0 + 1, 0).getDate()).toFixed(3)}" aria-hidden="true"><span class="cal-today-tab">Today</span></span>`);
    // A month with several steps gets a wider column; one with none, a narrow one.
    const used = cells.map((c, k) => steps.some((s, i) => ax.col[i] === k));
    const weight = (k) => { const c = steps.filter((s, i) => ax.col[i] === k).length; return c ? `minmax(80px, ${(1 + 0.3 * (c - 1)).toFixed(2)}fr)` : 'minmax(28px, .24fr)'; };
    const cols = `${ax.cols.map((mi, k) => weight(k)).join(' ')} minmax(110px, 1.2fr)`;
    const head = ax.cols.map((mi, k) => `<div class="cal-mh${k === ax.newYear ? ' is-new-year' : ''}${used[k] ? '' : ' is-empty'}" aria-hidden="true"><span>${CAL_MON[mi]}</span></div>`).join('') + '<div class="cal-mh cal-mh-tied" aria-hidden="true"><span>No fixed month</span></div>';
    const body = cells.map((c, k) => `<div class="cal-month${k === ax.newYear ? ' is-new-year' : ''}${used[k] ? '' : ' is-empty'}${k === todayCol ? ' has-today' : ''}" data-m="${CAL_MON[ax.cols[k]]}">${c.join('')}</div>`).join('') + `<div class="cal-month cal-month-tied">${tied.join('')}</div>`;
    const strip = `<div class="cal-strip" role="group" aria-label="The year at a glance: ${steps.length} steps" style="--n:${ax.cols.length};--cols:${cols}"><div class="cal-strip-grid">${head}<div class="cal-band" aria-hidden="true"></div>${body}</div></div>`;
    // "Next: …", the same step and the same wording as the Overview's line (overviewNextHTML).
    let lead = '';
    if (nextAt >= 0) {
      const s = steps[nextAt], ds = s.date_source;
      const source = ds ? `<a class="src cite" href="${esc(ds.url)}" target="_blank" rel="noopener" aria-label="${esc(s.title)}: open ${esc(ds.label)}">${esc(ds.label)}</a>` : s.cite ? cite(s.cite.section) : '';
      lead = `<p class="cal-next-line"><span class="cal-next-tag">Next</span> <a href="${esc(selfHref())}" data-scroll="cal-next">${esc(s.title)}</a>, ${esc(s.when.replace(/^By /, 'by '))}${source ? ` <span class="cites">(${source})</span>` : ''}.</p>`;
    }
    return `${lead}${strip}`;
  }
  /* The step list under the strip: the date and its tags, the title and who acts, one plain line (`plain`), and the
     rules text (`body`, `missed`) folded under "What the rules say". A step with no `plain` shows its text open. */
  function calStepList() {
    const steps = calSteps(), nextAt = calNextIndex(), clk = calClock();
    const items = steps.map((s, i) => {
      const k = calKind(s, i, nextAt, clk), isNext = k === 'next', isPassed = k === 'passed';
      const done = s.done && s.done.year === clk.y ? s.done : null; // shown in its own year only (a Done step that is also next cannot be: calNextIndex skips it)
      const cls = ['cal-step', s.deadline ? 'is-deadline' : '', isNext ? 'is-next' : '', done || isPassed ? 'is-past' : ''].filter(Boolean).join(' ');
      const rules = `${s.body ? `<p class="cal-body">${s.body}</p>` : ''}${s.missed ? `<p class="cal-missed"><strong>${esc(s.missed_label || 'If it is missed')}:</strong> ${s.missed}</p>` : ''}`;
      return `<li id="${calStepId(i, nextAt)}" tabindex="-1" class="${cls}">
        <p class="cal-when">${isNext ? '<span class="cal-next-tag">Next</span>' : ''}${done ? '<span class="cal-done-tag">Done</span>' : ''}${isPassed ? '<span class="cal-passed-tag">Date passed</span>' : ''}${s.deadline ? '<span class="cal-deadline-tag">Deadline</span>' : ''}<span class="cal-when-text">${esc(s.when)}</span>${s.cite ? ` ${cite(s.cite.section)}` : ''}</p>
        <div class="cal-in">
        <div class="cal-head"><span class="cal-sw ${calWho(s.who[0])}${s.month ? '' : ' is-tied'}" aria-hidden="true">${i + 1}</span><h3 class="cal-title">${esc(s.title)}</h3>
        <p class="cal-who"><span class="sr-only">Who acts: </span>${s.who.map(WHO_TAG).join(' ')}</p></div>
        ${s.plain ? `<p class="cal-plain">${esc(s.plain)}</p>` : ''}
        ${done ? `<p class="cal-done"><strong>Done:</strong> ${done.text} (<a class="src" href="${esc(done.source.url)}" target="_blank" rel="noopener">${esc(done.source.label)}</a>)</p>` : ''}
        ${s.plain ? `<details class="cal-rules"${isNext ? ' open' : ''}><summary>What the rules say</summary>${rules}</details>` : rules}
        </div>
      </li>`;
    }).join('');
    return `<ol class="cal-steps" aria-label="The budget calendar, in time order">${items}</ol>`;
  }
  // On paper the folded rules text is part of the page: open it for printing, then fold it again.
  let calPrintOpened = [];
  window.addEventListener('beforeprint', () => { calPrintOpened = [...document.querySelectorAll('details.cal-rules:not([open])')]; calPrintOpened.forEach((d) => { d.open = true; }); });
  window.addEventListener('afterprint', () => { calPrintOpened.forEach((d) => { d.open = false; }); calPrintOpened = []; });
  /* The 6% test's own sums as a picture: one bar per budget, from $0 — the year before, the growth the limit allows, and
     either the part over the limit (ink hatching) or the room left (outlined), with a tick where the limit falls. The
     dollars are in each bar's header and its own sums under it; the bar itself is the link to the book page that prints
     the lines, and says its budget, change and status in words. The table below stays as the text equivalent. */
  function limitBarsHTML(T) {
    const tests = T.tests.slice().sort((a, b) => a.year - b.year || ORDER.indexOf(a.measure) - ORDER.indexOf(b.measure));
    const top = Math.max(...tests.map((t) => Math.max(t.value, t.limit)));
    const step = [1, 2, 2.5, 5, 10].map((s) => s * 10 ** Math.floor(Math.log10(top / 4))).find((s) => s >= top / 4) || top;
    const mx = Math.ceil(top / step) * step;
    const pc = (v) => +((v / mx) * 100).toFixed(3);
    const ticks = [];
    for (let v = 0; v <= mx + step / 2; v += step) ticks.push(v);
    const rows = tests.map((t) => {
      const base = t.base.value, grow = Math.min(t.value, t.limit) - base, over = t.value - t.limit;
      const status = t.over ? '<span class="tl-sign" aria-hidden="true">▲</span> <strong>Exceeds</strong>: needs a waiver' : 'Within';
      const tail = t.over ? `Above the limit by ${money(over)}` : `Room left under the limit: ${money(-over)}`;
      const parts = `<i class="lm-base" style="width:${pc(base)}%"></i><i class="lm-allow" style="width:${pc(grow)}%"></i>`
        + (t.over ? `<i class="lm-over" style="width:${pc(over)}%"></i>` : `<i class="lm-room" style="width:${pc(-over)}%"></i>`);
      const say = `${tlLabel(t)}: tax revenue ${money(t.value)}, ${money(base)} the year before, ${fmtPct(t.change_pct, true)} — ${t.over ? `over the ${T.limit_pct}% limit, so it needs a waiver` : `within the ${T.limit_pct}% limit`}. Opens the source page in the ${docTitle(t.doc)}.`;
      return `<div class="lm-trow">
        <div class="lm-t-h"><span><b>${esc(tlLabel(t))}</b> · ${money(t.value)}</span><span class="lm-t-s"><b>${fmtPct(t.change_pct, true)}</b> · ${status}</span></div>
        <a class="lm-link" href="${pdfHref(t.doc, Math.min(...t.lines.map((l) => l[3])))}" target="_blank" rel="noopener" aria-label="${esc(say)}"><span class="lm-track" aria-hidden="true">${parts}<span class="lm-tick" style="left:${pc(t.limit)}%"></span></span></a>
        <p class="lm-n">${esc(tlBase(t))} ${money(base)} · limit with +${T.limit_pct}%: ${money(t.limit)} ${CALC_TAG} · ${esc(tail)}</p></div>`;
    }).join('');
    const scale = ticks.map((v) => `<span style="left:${pc(v)}%">$${(v / 1e6).toLocaleString('en-US')}M</span>`).join('');
    return `<div class="lm-test" role="group" aria-label="Each budget's tax revenue against the year before and the ${T.limit_pct}% limit">
        <p class="lm-cap">Tax revenue against the limit ${CALC_TAG}</p>
        <div class="lm-scale" aria-hidden="true">${scale}</div>
        ${rows}
        <ul class="lm-lg">
          <li><i class="lm-base" aria-hidden="true"></i>Year before</li><li><i class="lm-allow" aria-hidden="true"></i>Growth within ${T.limit_pct}%</li>
          <li><i class="lm-over" aria-hidden="true"></i>Growth above ${T.limit_pct}%</li><li><i class="lm-room" aria-hidden="true"></i>Room left</li>
          <li><i class="lm-tick" aria-hidden="true"></i>The limit (year before + ${T.limit_pct}%)</li>
        </ul>
        <p class="lm-note-p">Each bar opens the ${esc(bookWord())} page that prints the tax lines; the table below has the dollars. Bars start at $0, so a ${T.limit_pct}% allowance is a short stretch of the bar.</p>
      </div>`;
  }
  /* The 6% test for each City budget made under the charter (budget.json `tax_limit`, scripts/tax_limit.py): the budget
   * and its General Fund tax revenue, the same book's figure for the year before, the change and the status. The sums
     are this site's own (calculated); each links to the book page that prints its lines. */
  function calLimitTest() {
    const T = TLIM();
    if (!T || !T.tests.length) return '';
    const amt = (x) => `${srcDoc(money(x.value), x.doc, Math.min(...x.lines.map((l) => l[3])))}`;
    const rowsH = T.tests.slice().sort((a, b) => a.year - b.year || ORDER.indexOf(a.measure) - ORDER.indexOf(b.measure)).map((t) => `<tr${t.over ? ' class="tl-row-over"' : ''}>
        <th scope="row">${esc(tlLabel(t))}</th><td class="num" data-label="Tax revenue, calculated"><span>${amt(t)}</span></td><td class="num" data-label="Year before, calculated"><span><span class="tl-base-l">${esc(tlBase(t))}</span> ${amt(t.base)}</span></td>
        <td class="num" data-label="Change"><span>${fmtPct(t.change_pct, true)}</span></td>
        <td data-label="Against the limit"><span>${t.over ? `<span class="tl-sign" aria-hidden="true">▲</span> <strong>Exceeds</strong>: needs a waiver` : 'Within'}</span></td></tr>`).join('');
    const counted = T.lines.filter((l) => l[2]), left = T.lines.filter((l) => !l[2]);
    const yrs = rangeText([...new Set(T.tests.map((t) => t.year))]);
    return `<div class="tl-test" id="cal-limit-test" tabindex="-1">
        <h3 class="cal-h3">The City's budgets against the limit</h3>
        ${limitBarsHTML(T)}
        <div class="table-scroll" tabindex="0" role="region" aria-label="The City's budgets against the 6% limit, scrollable"><table class="table tl-table" aria-label="The City's budgets against the ${T.limit_pct}% tax revenue limit">
          <thead><tr><th scope="col">Budget</th><th scope="col" class="num">Tax revenue<span class="calc-tag calc-head">calculated</span></th><th scope="col" class="num">Year before<span class="calc-tag calc-head">calculated</span></th><th scope="col" class="num">Change</th><th scope="col">Against the ${T.limit_pct}% limit</th></tr></thead>
          <tbody>${rowsH}</tbody></table></div>
        <p>This tests each budget made under the charter (${yrs}). It compares its ${pfName()} tax revenue with the year before, as printed in the same budget book. The taxes are ${counted.length === 4 ? 'the four' : 'the'} taxes the City levies: ${andList(counted.map((l) => esc(l[1])))}.</p>
        <p class="cal-note">Year before: the same book's Projected figure for that year (its revised projection where it prints one). This site compares a new budget with that figure. Amounts open the page of the budget book that prints the lines.${T.calendar_note ? ` ${tlFill(T.calendar_note, { cite: cites(T.section) })}` : ''}${T.transition ? ` For ${rangeText(T.transition.budget_years)}, see § ${esc(T.transition.section)} below.` : ''} Budgets before ${T.first_year} were made before the charter and are not tested.</p>
        <details class="values tl-lines"><summary>Which lines count</summary><ul>${counted.map((l) => `<li><strong>${esc(l[1])}</strong> (${esc(l[0])}): counted. ${esc(l[3])}</li>`).join('')}${left.map((l) => `<li><strong>${esc(l[1])}</strong> (${esc(l[0])}): not counted. ${esc(l[3])}</li>`).join('')}</ul></details>
      </div>`;
  }
  /* The made-up example in the limit section, drawn as one anatomy bar in the parts the real tests use: last year, the
     allowance, and the part a waiver adds. The five-line list stays as the words and the numbers — the bar takes its
     figures from that list and marks which part each line names — so the page reads the same without JavaScript and a
     screen reader has the whole example. Nothing is drawn unless the list is the chain it describes (last year + the
     limit = the most without a waiver; a waiver adds what is left out above it). */
  function mountLimitExample() {
    const T = TLIM();
    if (!T) return;
    document.querySelectorAll('dl.cal-example').forEach((dl) => {
      const rows = [...dl.querySelectorAll('dt')].map((dt) => {
        const dd = dt.parentElement.querySelector('dd'), m = /^\$([\d.]+)M$/.exec((dd?.textContent || '').trim());
        return dd && m ? { dt, v: Number(m[1]) } : null;
      });
      if (rows.length !== 5 || rows.some((r) => !r)) return;
      const v = rows.map((r) => r.v), [last, allow, most, waived, left] = v;
      if (Math.abs(last + allow - most) > 0.05 || Math.abs(waived - most - left) > 0.05 || Math.abs(allow - (last * T.limit_pct) / 100) > 0.05) return;
      const mx = waived || most, pc = (x) => +((x / mx) * 100).toFixed(3);
      const bar = document.createElement('div');
      bar.className = 'lm-ex';
      bar.setAttribute('aria-hidden', 'true');  // the list under it is the text: every figure and every label
      bar.innerHTML = `<span class="lm-track lm-ex-track"><i class="lm-base" style="width:${pc(last)}%"></i><i class="lm-allow" style="width:${pc(allow)}%"></i><i class="lm-over" style="width:${pc(left)}%"></i><span class="lm-tick" style="left:${pc(most)}%"></span></span>`;
      dl.parentElement.insertBefore(bar, dl);
      // Each line of the list names its part of the bar: last year, the allowance, the limit (sic), a waiver (the whole bar), what is left out.
      ['lm-base', 'lm-allow', 'lm-tick', '', 'lm-over'].forEach((k, i) => {
        if (k) rows[i].dt.insertAdjacentHTML('afterbegin', `<i class="lm-key ${k}" aria-hidden="true"></i>`);
      });
    });
  }
  /* ---------- What would you pay? (/<route>/tax) ----------
     This year against next year: a reader's City and County taxes this year (config.json `tax_estimate.this_year`) and
   * next year (`next_year`) under the newest budget's latest figure (the newest year's Revised; the Proposal is not shown), from web/data/tax_rates.json
     (data/tax_rates.csv and the budget's tax changes in data/policy_notes.csv, via scripts/tax_rates.py). A tax with no
     rate yet for next year (the County's, on the reassessed values) shows this year only. In the header ("Tax Calculator", in place
   * of the Reserve Fund, which stays in every Fund list), and linked from the property and earned income tax notes on
     What changed (taxLinkHTML). What is typed stays in this page (TX). */
  const TAX_NAME = { real_estate: 'Property tax', earned_income: 'Earned income tax' };
  // What the tax page can add up, and which grouping each government opens on: site.yaml `tax_estimate`.
  const TAX_WHO = () => (BASE.site.tax_estimate?.combinations || []).map((c) => [c.id, c.label, c.governments.map((g) => GOV(g).route)]);
  const TAX_DEFAULT = (route) => (BASE.site.tax_estimate?.default || {})[govIds().find((g) => GOV(g).route === route)] || (TAX_WHO()[0] || [])[0];
  const TX = { who: null, av: {}, inc: '' };
  const taxYears = () => ({ now: BASE.site.tax_estimate?.this_year, next: BASE.site.tax_estimate?.next_year });
  /* Whether a stored tax year has begun, from the government in view's fiscal year (government.yaml `fiscal_year`,
     carried in the manifest): a year stored as Y begins in its start month of Y, or of the year before when the
     government's year does not start in January (a July–June year stored as its end year begins in the summer before).
     A government with no fiscal_year keeps a calendar year. Never the government's name. */
  const taxYearStarted = (y) => {
    const n = Number(y), m = CFG?.fiscal_year?.start_month || 1;
    if (!Number.isInteger(n)) return false;
    return new Date((m === 1 ? n : n - 1), m - 1, 1) <= new Date();
  };
  const taxRow = (gov, tax, year) => (TAXR?.rates || []).find((r) => r.gov === gov && r.tax === tax && r.year === year) || null;
  // The governments (their route ids, in the manifest's order) that have a rate row matching `pred` in the tax data.
  const taxRateGovs = (pred = () => true) => govIds().map((id) => GOV(id).route).filter((g) => (TAXR?.rates || []).some((r) => r.gov === g && pred(r)));
  const taxKinds = (gov) => [...new Set((TAXR?.rates || []).filter((r) => r.gov === gov).map((r) => r.tax))].sort((x, y) => (x === 'real_estate' ? -1 : y === 'real_estate' ? 1 : 0));
  // Next year's column for the governments shown: the newest budget's latest figure (the City's 2027 Revised; the
  // Proposal is not shown), or one "next year" column (the County alone: the City's budget does not apply to it).
  function taxNextCols(govs = taxRateGovs((r) => r.year === taxYears().next)) {
    const { next } = taxYears();
    const steps = (TAXR?.rates || []).filter((x) => x.year === next && govs.includes(x.gov) && x.steps?.length).map((x) => x.steps[x.steps.length - 1]);
    const last = steps.reduce((m, s) => (!m || ['proposed', 'revised'].indexOf(s.figure) > ['proposed', 'revised'].indexOf(m.figure) ? s : m), null);
    return [last ? { figure: last.figure, label: last.label } : { figure: null, label: String(next) }];
  }
  /* The tax page's two year headings, as the government shows a year (`yl`): under a July–June year the columns read
     "2025–26" and "2026–27", like every other page and the rates themselves. A column that carries a figure word (the
     City's "2027 Revised") keeps it after the shown year. */
  const taxColHead = (y, col = null) => (col?.figure ? yl(y) + col.label.slice(String(y).length) : yl(y));
  // The rate a tax has next year under one column: its step for that figure, else the year's own rate, else none.
  function taxNextRate(gov, tax, figure) {
    const r = taxRow(gov, tax, taxYears().next);
    if (!r) return null;
    return (r.steps || []).find((s) => s.figure === figure) || (r.steps?.length ? r.steps[r.steps.length - 1] : { ...r, figure: null });
  }
  // "Estimate what you would pay →" under a tax note, when the page has a rate for that tax (City: by budget line).
  function taxLinkHTML(gov, tax, account = null, wrap = 'br') {
    const has = (TAXR?.rates || []).some((r) => r.gov === gov && (tax ? r.tax === tax : account && r.account === account));
    if (!has) return '';
    const a = `<a class="tax-link" href="${esc(eh('tax'))}">Estimate what you would pay →</a>`;
    return wrap === 'p' ? `<p class="tax-link-p">${a}</p>` : `<br>${a}`;
  }
  const govByRoute = (r) => GOV(govIds().find((id) => GOV(id).route === r) || '');
  const govName = (g) => govByRoute(g)?.short || g;
  const govShort = (g) => govByRoute(g)?.label || g; // the government's switch label ("City", "County"), from text.switch_label
  // Whether a school district is one of the governments this site publishes (its own tax rows then name it).
  const schoolRatesListed = () => govIds().some((id) => GOV(id).kind === 'school_district');
  const rateNum = (n) => String(+n.toFixed(4));
  const rateText = (r) => (r.unit === '%' ? `${rateNum(r.rate)}%` : `${rateNum(r.rate)} mills`);
  // A rate, linked to its source. A calculated rate says so, and a rate the budget book does not print says where it is
  // from; the notes under the table explain both.
  function rateHTML(r, unit = r.unit) {
    const t = rateText({ rate: r.rate, unit });
    if (r.calculated) return `${esc(t)} (calculated)`;
    // `href` is a path from the site's root (pdfs/county/…): the tax page is two folders deep, so a bare relative link
    // would resolve under /<route>/<page>/ and 404.
    if (r.href) return `<a class="src" href="${esc(rootPath(r.href))}" target="_blank" rel="noopener" aria-label="${esc(t)}: open the source">${esc(t)}</a>`;
    return `${esc(t)} (not in the budget book)`;
  }
  /* A dollar amount as a reader types it: "60000", "60,000", "$60,000.50", "60k", "1.2m". null for an empty box or
     for anything else ("60k abc"), which taxBad() reports under the field instead of reading part of it as a number. */
  function taxParse(s) {
    const t = String(s ?? '').trim().toLowerCase().replace(/^\$\s*/, '');
    if (!t) return { n: null, bad: false };
    const m = /^(\d{1,3}(?:,\d{3})+|\d+)?(\.\d+)?\s*([km])?$/.exec(t);
    if (!m || (!m[1] && !m[2])) return { n: null, bad: true };
    const n = Number((m[1] || '0').replace(/,/g, '') + (m[2] || '')) * (m[3] === 'k' ? 1e3 : m[3] === 'm' ? 1e6 : 1);
    return { n, bad: false };
  }
  const taxNum = (s) => taxParse(s).n;
  const taxGovs = () => ((TAX_WHO().find((w) => w[0] === TX.who) || TAX_WHO()[0]) || [])[2] || [];
  // What the estimator leaves out, worded for the combination chosen: first the governments on the site with tax rates
  // that are not in it (the School's, on a City-only page), then what no budget document supplies at all.
  // The City's own municipal levies (township and borough taxes, and the Local Services Tax) are named only when
  // the City is in the combination: on a County-only page the City's taxes are already named among the
  // governments left out, and "outside the City" would read as if the reader's municipality had been counted
  // (it has not: the County covers every township and borough in it).
  function taxNotIncludedHTML(govs) {
    const left = govIds().map((id) => GOV(id))
      .filter((g) => (TAXR?.rates || []).some((r) => r.gov === g.route) && !govs.includes(g.route))
      .map((g) => `the ${esc(g.label)}'s taxes`);
    // A site with no school district listed still owes the reader the disclaimer: name school district taxes, but no rate.
    if (!schoolRatesListed()) left.unshift('school district taxes');
    const cityIn = govs.some((g) => govByRoute(g)?.kind === 'city');
    const municipal = cityIn ? "your township's or borough's taxes outside the City" : "your township's or borough's taxes";
    const items = [...left, municipal, ...(cityIn ? ['the Local Services Tax for people who work in the City'] : [])];
    return `${andList(items)}. Also not included: homestead and farmstead exclusions, and discounts and penalties`;
  }
  // The governments among `govs` whose next-year rate sits on the reassessed roll: the next row names an assessment year
  // at or past the reassessment, the current row one before it. A rate still levied on the current assessment — the
  // School's 2026-27 millage, 26.6749 over the 2026 roll — is not one of them.
  function taxRevalGovs(govs) {
    const R = BASE.site.tax_estimate?.reassessment_year;
    if (!R) return [];
    const { now, next } = taxYears();
    return govs.filter((g) => {
      const a = taxRow(g, 'real_estate', now), b = taxRow(g, 'real_estate', next);
      return a && b && b.assessed_year >= R && a.assessed_year < R;
    });
  }
  // The property tax note, worded for the combination: a reassessment gives two values and two fields; without one the
  // same value carries both years, and the change is the rate alone. The sum itself is in the table above (taxTableHTML).
  function taxPropNoteHTML(govs) {
    const { now, next } = taxYears(), R = BASE.site.tax_estimate?.reassessment_year;
    const reval = taxRevalGovs(govs), mill = BASE.site.tax_estimate?.mill_note, head = `<strong>Property tax.</strong>${mill ? ` ${esc(mill)}` : ''}`;
    if (!reval.length) return `${head} The same assessed value is used for both years. The rate applies to your current assessment, so the change shows only the rate.`;
    const who = andList(reval.map((g) => `the ${esc(govShort(g))}`));
    return `${head} The ${esc(yl(now))} year uses your ${now} value. The ${esc(yl(next))} year uses your ${R || next} value for ${who}, because every property was reassessed for ${R || next}. A government whose rate still applies to your current assessment uses the ${now} value again.`;
  }
  // One "Assessed value, {year}" field per year of value a shown property rate applies to (2026 this year; 2027, the
  // reassessed value, next year), with the governments that use it.
  function taxValueYears() {
    const { now, next } = taxYears(), ys = new Map();
    for (const g of taxRateGovs((r) => r.tax === 'real_estate')) for (const y of [now, next]) {
      const r = taxRow(g, 'real_estate', y);
      if (r && !(ys.get(r.assessed_year) || []).includes(g)) ys.set(r.assessed_year, [...(ys.get(r.assessed_year) || []), g]);
    }
    return [...ys.entries()].sort((a, b) => a[0] - b[0]);
  }
  const signMoney = (n) => (Math.round(n) === 0 ? money(0) : `${n > 0 ? '+' : MINUS}${money(Math.abs(n))}`);
  const signPct = (d, base) => (base ? ` (${d >= 0 ? '+' : MINUS}${Math.abs((d / base) * 100).toFixed(1)}%)` : '');
  // A sentence from site.yaml `tax_estimate` with {now} (this year) and {year} (the reassessment year) filled in.
  const taxFill = (s) => esc(s || '').replace(/\{now\}/g, esc(String(taxYears().now))).replace(/\{year\}/g, esc(String(BASE.site.tax_estimate?.reassessment_year || taxYears().next)));
  // The same for the lede's sentence about a newer year that has already begun: {next} is the newer year as the
  // government shows it (yl), the way every column heading on the page names it.
  const taxNextFill = (s) => esc(s || '').replace(/\{next\}/g, () => esc(yl(taxYears().next)));
  /* What a rate change means at different incomes: this year's earned income rate against next year's, applied to round
   * incomes. This site's arithmetic (rate × income), not a figure any document prints, so the note says so; a government
   * whose rate does not change gets no table. */
  const TAX_INCOMES = [20000, 40000, 60000, 80000, 100000];
  function taxByIncomeHTML(govs) {
    const { now } = taxYears(), col = taxNextCols()[0], changing = [];
    for (const g of govs) {
      const rn = taxRow(g, 'earned_income', now), rx = taxNextRate(g, 'earned_income', col.figure);
      if (rn && rx && Math.abs(rx.rate - rn.rate) > 1e-9) changing.push([g, rn, rx]);
    }
    if (!changing.length) return { on: false, html: '' };
    const tables = changing.map(([g, rn, rx]) => {
      const rows = TAX_INCOMES.map((inc) => {
        const tax = (inc * rx.rate) / 100, d = (inc * (rx.rate - rn.rate)) / 100;
        return `<tr><th scope="row" class="num">${money(inc)}</th><td class="num" data-label="Tax a year">${money(tax)}</td><td class="num" data-label="Increase a year">${signMoney(d)}</td></tr>`;
      }).join('');
      const name = changing.length > 1 ? `<h3 class="cal-h3">${esc(govShort(g))}</h3>` : '';
      return `${name}<div class="table-scroll"><table class="table"><caption class="sr-only">The ${esc(govShort(g))} earned income tax rate change at different incomes</caption>
        <thead><tr><th scope="col" class="num">Earned income</th><th scope="col" class="num">Tax a year (${esc(rateText({ rate: rx.rate, unit: rn.unit }))})</th><th scope="col" class="num">Increase a year</th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
    }).join('');
    const rates = changing.map(([g, rn, rx]) => `${esc(govShort(g))} ${rateText(rn)} → ${rateText({ rate: rx.rate, unit: rn.unit })}`).join('; ');
    return { on: true, html: `${tables}<p class="draw-note">This is this site's arithmetic: the rate change applied to each income. No document prints this figure. It counts earned income only. The rates: ${esc(rates)}.</p>` };
  }

  function taxPage() {
    document.title = pageTitle('What would you pay?');
    // A government whose tax_estimate feature is off has no page of its own: it says so and points to the governments that do.
    if (!has('tax_estimate')) {
      const others = govIds().filter((o) => o !== ENT && GOV(o).features?.tax_estimate);
      return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">What would you pay?</h1>
        <p class="lede-sm">This site does not estimate ${esc(CFG.possessive)} taxes yet.${others.length ? ` ${others.map((o) => `<a href="${ehFor(o, 'tax')}">Estimate ${esc(GOV(o).short)} taxes</a>`).join(' · ')}.` : ''}</p></header>` };
    }
    const { now, next } = taxYears();
    // The years are named as the government shows them (yl), never as "this year" and "next year": the School
    // District's 2026-27 year began in July, so its newer year is the one in force. Whether it has begun comes from
    // the government's fiscal year (taxYearStarted), never from its name.
    const startedNote = taxYearStarted(next) && BASE.site.tax_estimate?.started_year_note ? taxNextFill(BASE.site.tax_estimate.started_year_note) : '';
    const head = `<header class="page-head"><h1 id="page-h" tabindex="-1">What would you pay?</h1>
      <p class="lede-sm">Your property taxes in ${esc(yl(now))}, and what they would be in ${esc(yl(next))} under the newest budget each government published.${startedNote ? ` ${startedNote}` : ''} An estimate, not a tax bill: choose which governments to add up under Your details.</p></header>`;
    if (!TAXR?.rates?.length || !now || !next) return { html: `${head}<p class="muted">The tax rates could not be loaded.</p>` };
    if (!TX.who) TX.who = TAX_DEFAULT(CFG.route);
    const R = BASE.site.tax_estimate?.reassessment_year;
    const fld = (id, label, note, value, govs) => `<div class="field tx-field" data-govs="${govs.join(' ')}"><label class="field-label" for="${id}">${label}</label>
      <div class="tx-input"><span aria-hidden="true">$</span><input id="${id}" type="text" inputmode="decimal" autocomplete="off" value="${esc(value)}" aria-describedby="${id}-note"></div>
      <p class="field-note" id="${id}-note">${note}</p><p class="field-error" id="${id}-err" hidden></p></div>`;
    const vals = taxValueYears().map(([y, govs]) => fld(`tx-av-${y}`, `Assessed value, ${y}`,
      R && y >= R ? 'The value on your reassessment notice, not your current bill.' : `The value on your ${y} tax bill.`, TX.av[y] || '', govs)).join('');
    // Every government that sets an earned income rate this year shares one income field: the reader types it once and
    // each government shown applies its own rate. The field names all of them, so the selector hides it only when none
    // of them is included (Slice B: the School's 0.5% was missing under "School only" while the City's owned the field).
    const eitGovs = taxRateGovs((r) => r.tax === 'earned_income' && r.year === now);
    const eitNow = eitGovs.length ? taxRow(eitGovs[0], 'earned_income', now) : null;
    const inc = eitNow ? fld('tx-inc', 'Earned income', 'Wages and business profits, as on your PA tax return. The same income is used for both years, and each government you include applies its own rate.', TX.inc, eitGovs) : '';
    const html = `${head}
      ${taxFindHTML()}
      <section class="panel" id="tx-in" tabindex="-1" aria-labelledby="tx-in-t"><h2 class="panel-title" id="tx-in-t">Your details</h2>
        <form class="tx-form" id="tx-form" novalidate>
          <p class="panel-note tx-two-intro" id="tx-two-intro"${taxRevalGovs(taxGovs()).length ? '' : ' hidden'}>${taxFill(BASE.site.tax_estimate?.two_values_intro)}</p>          <div class="field tx-field"><label class="field-label" for="tx-who">Taxes to include</label>
            <select id="tx-who">${TAX_WHO().map(([v, l]) => `<option value="${v}"${v === TX.who ? ' selected' : ''}>${l}</option>`).join('')}</select></div>
          ${vals}${inc}
        </form>
        <p class="panel-note tx-privacy">Your assessed values and income stay in this page: they are not sent anywhere or saved in the address.</p>
      </section>
      <section class="panel" id="tx-out" tabindex="-1" aria-labelledby="tx-out-t"><h2 class="panel-title" id="tx-out-t">${esc(yl(now))} and ${esc(yl(next))}</h2>
        ${changeSummaryHTML(noteItems('tax'))}
        <div id="tx-result"></div>
      </section>
      ${(() => { const b = taxByIncomeHTML(taxGovs()); return `<section class="panel" id="tx-byinc" tabindex="-1" aria-labelledby="tx-byinc-t"${b.on ? '' : ' hidden'}><h2 class="panel-title" id="tx-byinc-t">Earned income tax change</h2><div id="tx-byinc-body">${b.html}</div></section>`; })()}
      <section class="panel" id="tx-how" tabindex="-1" aria-labelledby="tx-how-t"><h2 class="panel-title" id="tx-how-t">How this is worked out</h2>
        <ul class="tx-notes">
          <li id="tx-note-prop">${taxPropNoteHTML(taxGovs())}</li>
          <li id="tx-note-two"${taxRevalGovs(taxGovs()).length ? '' : ' hidden'}><strong>Two values, two years.</strong> The ${now} field is the value on your current tax bill. The ${R || next} field is the value on your reassessment notice. If you enter the same value in both, the page shows no total. The comparison would then show the rate change only, not your bill. That reads as a cut when your new value is in fact higher.</li>
          ${eitNow ? `<li><strong>Earned income tax</strong> is your earned income × the rate of each government you include that sets one. The same income is used for both years, so the change shows only the rate.</li>` : ''}
          <li><strong>${esc(yl(next))}</strong> uses the tax rate in each government's newest budget. A tax with no rate set yet for ${esc(yl(next))} shows ${esc(yl(now))} only.</li>
          <li><strong>Not included:</strong> <span id="tx-notincluded">${taxNotIncludedHTML(taxGovs())}</span>.</li>
        </ul>
      </section>`;
    return { html, after: mountTax };
  }
  /* Find your assessed values: a hand-off to the County's property search (config.json `tax_estimate.lookup`, one
     site per year of value). The reader's own browser posts the address or parcel number to the County's search in a
     new tab; this site sends nothing and sees nothing. No proxy: the County's sites send no CORS headers and ask
     robots not to fetch parcel pages. */
  const taxLookups = () => (BASE.site.tax_estimate?.lookup || []).filter((l) => l.search && taxValueYears().some(([y]) => y === l.assessed_year));
  function taxFindHTML() {
    const L = taxLookups();
    if (!L.length) return '';
    const fld = (id, label, note, attrs = '') => `<div class="field tx-find-field"><label class="field-label" for="${id}">${label}</label><input class="tx-text" id="${id}" type="text" autocomplete="off"${attrs}${note ? ` aria-describedby="${id}-note"` : ''}>${note ? `<p class="field-note" id="${id}-note">${note}</p>` : ''}</div>`;
    return `<section class="panel tx-find" id="tx-find" tabindex="-1" aria-labelledby="tx-find-t"><h2 class="panel-title" id="tx-find-t">Find your assessed values</h2>
      <p class="tx-find-lede">Don't have your assessment notice? Search the County's property records by address or parcel number. Each button opens the County's site in a new tab. Only the address or parcel number goes to the County. This site does not see it.</p>
      <div class="tx-find-fields">
        ${fld('tx-f-num', 'House number', '', ' inputmode="numeric"')}
        ${fld('tx-f-street', 'Street name', 'With its direction, like S Duke or E James.', ' autocapitalize="characters"')}
        <p class="tx-find-or" aria-hidden="true">or</p>
        ${fld('tx-f-parcel', 'Parcel number', 'From your tax bill or notice, like 332-32083-0-0000.')}
      </div>
      <div class="tx-find-btns">${L.map((l) => `<button type="button" class="btn btn-outline tx-find-btn" data-year="${l.assessed_year}">Look up your ${l.assessed_year} value<span class="sr-only"> (opens the County's ${esc(l.name)} in a new tab)</span><span aria-hidden="true"> ↗</span></button>`).join('')}</div>
      <p class="tx-find-msg" id="tx-find-msg" aria-live="polite"></p>
      <p class="field-note tx-find-how">On the County's page, open your property and find <strong>Assessments</strong>. Use the <strong>Total</strong> in the <strong>Non-Exempt</strong> row (or <strong>Pref. Total</strong> if it is above zero), and type it into the matching Assessed value field below.</p>
    </section>`;
  }
  // The County's search matches "S DUKE" or "S DUKE ST" but not "SOUTH DUKE" or "DUKE STREET": directions become their
  // letter, and a spelled-out street type at the end is dropped.
  const TAX_DIR = { NORTH: 'N', SOUTH: 'S', EAST: 'E', WEST: 'W' };
  const TAX_SUFFIX = /\s+(STREET|AVENUE|ROAD|LANE|DRIVE|PLACE|COURT|BOULEVARD|TERRACE|CIRCLE|ALLEY)$/;
  const taxStreet = (s) => String(s || '').toUpperCase().replace(/\./g, ' ').replace(/\s+/g, ' ').trim()
    .replace(/^(NORTH|SOUTH|EAST|WEST)\s/, (m, d) => `${TAX_DIR[d]} `).replace(TAX_SUFFIX, '');
  // Post the search to the County's site in a new tab: by parcel number, or by house number and street.
  function taxFindGo(year) {
    const l = taxLookups().find((x) => x.assessed_year === year); if (!l) return;
    const num = $('tx-f-num').value.replace(/[^0-9]/g, ''), street = taxStreet($('tx-f-street').value), parcel = $('tx-f-parcel').value.trim();
    const msg = $('tx-find-msg');
    if (!parcel && !street) { msg.textContent = 'Type a street name, or a parcel number, first.'; $('tx-f-street').focus(); return; }
    msg.textContent = `Opened the County's ${l.name} in a new tab.`;
    const f = document.createElement('form');
    f.method = 'post'; f.action = l.search; f.target = '_blank'; f.rel = 'noopener noreferrer'; f.hidden = true;
    const fields = parcel ? [['property_key', parcel]] : [['house_number_min', num], ['house_number_max', num], ['street_name', street]];
    for (const [k, v] of fields) { const i = document.createElement('input'); i.type = 'hidden'; i.name = k; i.value = v; f.appendChild(i); }
    document.body.appendChild(f); f.submit(); f.remove();
  }
  function mountTax() {
    const form = $('tx-form'); if (!form) return;
    document.querySelectorAll('.tx-find-btn').forEach((b) => b.addEventListener('click', () => taxFindGo(+b.dataset.year)));
    $('tx-find')?.addEventListener('keydown', (e) => { if (e.key === 'Enter' && e.target.matches('input')) { e.preventDefault(); const b = [...document.querySelectorAll('.tx-find-btn')].find((x) => !x.hidden); if (b) taxFindGo(+b.dataset.year); } });
    const sync = () => {
      TX.who = $('tx-who').value;
      for (const [y] of taxValueYears()) TX.av[y] = $(`tx-av-${y}`)?.value || '';
      TX.inc = $('tx-inc')?.value || '';
      const govs = taxGovs();
      const ni = $('tx-notincluded'); if (ni) ni.innerHTML = taxNotIncludedHTML(govs);
      const np = $('tx-note-prop'); if (np) np.innerHTML = taxPropNoteHTML(govs);
      const n2 = $('tx-note-two'); if (n2) n2.hidden = !taxRevalGovs(govs).length;
      const n3 = $('tx-two-intro'); if (n3) n3.hidden = !taxRevalGovs(govs).length;
      form.querySelectorAll('[data-govs]').forEach((f) => { f.hidden = !f.dataset.govs.split(' ').some((g) => govs.includes(g)); });
      // A lookup button only for a year of value the chosen taxes use.
      document.querySelectorAll('.tx-find-btn').forEach((b) => { b.hidden = !!$(`tx-av-${b.dataset.year}`)?.closest('.tx-field')?.hidden; });
      const M = taxModel(govs);
      const notIncluded = $('tx-notincluded');
      if (notIncluded) notIncluded.innerHTML = taxNotIncludedHTML(govs);
      const eitNote = $('tx-note-eit');
      if (eitNote) eitNote.hidden = !govs.some((g) => taxRow(g, 'earned_income', taxYears().now));
      // A box whose text is not an amount says so under itself and counts as empty, so the estimate never uses a guess.
      form.querySelectorAll('.tx-input input').forEach((el) => {
        const bad = taxParse(el.value).bad, err = $(`${el.id}-err`);
        if (bad) el.setAttribute('aria-invalid', 'true'); else el.removeAttribute('aria-invalid');
        el.setAttribute('aria-describedby', bad ? `${el.id}-err ${el.id}-note` : `${el.id}-note`);
        if (err) { err.hidden = !bad; err.textContent = bad ? 'Type a dollar amount, such as 185000, 185,000 or 185k.' : ''; }
      });
      $('tx-result').innerHTML = taxTableHTML(M);
      const bi = taxByIncomeHTML(govs);
      if ($('tx-byinc')) { $('tx-byinc').hidden = !bi.on; railScroll?.(); } // the rail lists it only while it shows
      if ($('tx-byinc-body')) $('tx-byinc-body').innerHTML = bi.html;
    };
    form.addEventListener('input', sync);
    form.addEventListener('change', sync);
    form.addEventListener('submit', (e) => e.preventDefault());
    // Commas once the reader leaves a field, so a long number reads back as typed; text that is not an amount is left as
    // typed, with its error under it.
    form.querySelectorAll('.tx-input input').forEach((el) => el.addEventListener('blur', () => { const { n, bad } = taxParse(el.value); if (!bad) el.value = n == null ? '' : n.toLocaleString('en-US', { maximumFractionDigits: 2 }); sync(); }));
    sync();
  }
  // One tax in one year: the amount (null when an input is missing) and what it is applied to.
  function taxCell(r, tax, assessedYear) {
    if (tax === 'real_estate') {
      const v = taxNum(TX.av[assessedYear]);
      return { amt: v == null ? null : (v / 1000) * r.rate, base: v };
    }
    const v = taxNum(TX.inc);
    return { amt: v == null ? null : (v * r.rate) / 100, base: v };
  }
  /* Every shown tax this year and next year (the newest budget's latest figure), and the totals:
     { col, lines: [{ g, tax, rn, rx, cn, cx, d }], govs: {g: {now, next, ok, set}}, all }. `rx` is null where next year's
     rate is not set yet (the County today); `d` is next − this year where both amounts are known. */
  function taxModel(govs) {
    const { now, next } = taxYears(), col = taxNextCols(govs)[0], lines = [], G = {}, reval = taxRevalGovs(govs);
    for (const g of govs) {
      G[g] = { now: 0, next: 0, nowOk: true, nextOk: true, set: true, n: 0 };
      for (const tax of taxKinds(g)) {
        const rn = taxRow(g, tax, now);
        if (!rn) continue;
        const rx = taxNextRate(g, tax, col.figure);
        const cn = taxCell(rn, tax, rn.assessed_year);
        let cx = rx ? taxCell(rx, tax, taxRow(g, tax, next)?.assessed_year ?? rn.assessed_year) : null;
        // The same value typed for both years of a reassessed rate would compare the old rate with the new one on one
        // value: that is the rate change alone, not the reader's bill, so no amount is shown for it.
        const same = !!cx && tax === 'real_estate' && reval.includes(g) && cn.base != null && cx.base === cn.base;
        if (same) cx = { amt: null, base: cx.base };
        const d = cx && cx.amt != null && cn.amt != null ? cx.amt - cn.amt : null;
        // The year(s) of assessed value a reassessed-roll property line still waits for (a line with a next-year rate only).
        const needs = [];
        if (tax === 'real_estate' && rx && !same) {
          const ya = rn.assessed_year, yb = taxRow(g, tax, next)?.assessed_year ?? ya;
          if (cn.base == null) needs.push(ya);
          if (yb !== ya && cx.base == null) needs.push(yb);
        }
        lines.push({ g, tax, rn, rx, cn, cx, d, same, needs });
        G[g].n += 1;
        if (cn.amt == null) G[g].nowOk = false; else G[g].now += cn.amt;
        if (!rx) G[g].set = false; else if (cx.amt == null) G[g].nextOk = false; else G[g].next += cx.amt;
      }
      if (!G[g].n) delete G[g];
    }
    const gs = Object.keys(G), withNext = gs.filter((g) => G[g].set);
    // The total adds the taxes whose inputs are both known (property tax alone before an income is typed); `missing`
    // are the taxes with a next-year rate still waiting for an input, and `same` means no total at all (see above).
    const done = (L) => L.rx && L.cn.amt != null && L.cx.amt != null;
    const counted = lines.filter(done), missing = lines.filter((L) => L.rx && !L.same && !done(L));
    const all = { now: gs.reduce((s, g) => s + G[g].now, 0), nowOk: gs.every((g) => G[g].nowOk),
      // The change covers the governments with next year's rates; the others show this year only.
      from: counted.reduce((s, L) => s + L.cn.amt, 0), to: counted.reduce((s, L) => s + L.cx.amt, 0),
      ok: counted.length > 0 && !lines.some((L) => L.same), same: lines.some((L) => L.same), counted, missing,
      // A property tax line missing a value: no total at all, since it would be built from one side of the change.
      needsValue: lines.some((L) => L.needs.length),
      withNext, unset: gs.filter((g) => !G[g].set) };
    return { now, next, col, lines, G, gs, all };
  }
  const taxLineName = (L, M) => `${M.gs.length > 1 ? `${govShort(L.g)} ` : ''}${TAX_NAME[L.tax].toLowerCase()}`.replace(/^./, (c) => c.toUpperCase());
  // A change that rounds to $0 reads "No change", the words the rest of the site uses, with no percentage.
  const taxChgHTML = (d, base) => (Math.round(d) === 0 ? '<span>No change</span>'
    : `<span class="${d > 0.5 ? 'up' : d < -0.5 ? 'down' : ''}">${signMoney(d)}</span>${base ? `<span class="tx-pct">${signPct(d, base)}</span>` : ''}`);
  /* The answer, in one sentence, in the deck directly above the table: the grand-total row's own values
     (all.from, all.to — never added up a second way), worded from site.yaml `tax_estimate`. {change} carries the
     sign's colour; a change that rounds to zero says it does not change; when only some taxes are counted, {taxes}
     names them, as the total row does. */
  function taxAnswerHTML(M) {
    const T = BASE.site.tax_estimate || {}, all = M.all;
    const d = all.to - all.from, zero = Math.round(d) === 0;
    const tpl = zero ? T.total_answer_none : d > 0 ? T.total_answer_up : T.total_answer_down;
    if (!tpl) return '';
    const change = zero ? '' : `<span class="${d > 0 ? 'up' : 'down'}">${money(Math.abs(d))}</span>`;
    let s = esc(tpl).replace(/\{change\}/g, () => change).replace(/\{from\}/g, () => money(all.from)).replace(/\{to\}/g, () => money(all.to));
    if (all.missing.length && T.total_answer_counted) {
      const taxes = andList([...new Set(all.counted.map((L) => TAX_NAME[L.tax]))]);
      s += ` ${esc(T.total_answer_counted).replace(/\{taxes\}/g, () => esc(taxes))}`;
    }
    return `<p class="tx-deck" role="status">${s}</p>`;
  }
  // This year and next year: one table, and every bill in it written as the sum it is. Each tax a row, its rate beside
  // the value it applies to (this year's rate on this year's value, next year's on next year's — never across bases), the
  // bill closing the sum, and the change in a column of its own. Then each government's total and one total of them all,
  // then the notes on the reassessment. The same table is the page's text equivalent and its printed copy, so nothing here
  // depends on CSS to be read.
  function taxTableHTML(M) {
    const { now, next, col, G, gs, all } = M, R = BASE.site.tax_estimate?.reassessment_year;
    const hNow = taxColHead(now), hNext = taxColHead(next, col);
    const nextAy = (L) => taxRow(L.g, L.tax, next)?.assessed_year ?? L.rn.assessed_year;
    // A term: the number, and under it what the number is (the year of the value, the unit of the rate, the bill).
    const term = (n, cap, cls = '') => `<span class="gx-t${cls}"><b class="gx-n">${n}</b><i class="gx-c">${cap}</i></span>`;
    // A rate alone, linked to the page that prints it, or marked calculated. A millage prints as the book prints it
    // (mills under it); any other unit carries its % sign with the number — inside the source link when there is one,
    // exactly once — so the sum never reads "$60,000 × 1.1 = $660" where 1.1 is a rate.
    const rateTerm = (r, unit) => {
      const t = esc(unit === 'mills' ? rateNum(r.rate) : `${rateNum(r.rate)}%`), lab = esc(rateText({ rate: r.rate, unit }));
      const n = r.calculated ? `${t}${CALC_TAG}`
        : r.href ? `<a class="src" href="${esc(rootPath(r.href))}" target="_blank" rel="noopener" aria-label="${lab}: open the source">${t}</a>`
          : `${t}<span class="gx-unc">not in the budget book</span>`;
      return `<span class="gx-t"><span class="gx-n">${n}</span><i class="gx-c">${unit === 'mills' ? 'mills' : 'rate'}</i></span>`;
    };
    // One side of a row: value ÷ 1,000 × rate = bill, or income × rate = bill.
    const eq = (L, which) => {
      const isProp = L.tax === 'real_estate', c = which === 'now' ? L.cn : L.cx, r = which === 'now' ? L.rn : L.rx;
      if (!c) return `<span class="gx-eq">${term('—', 'not in this budget', 'gx-empty')}</span>`;
      // The value's caption is the assessment year as the data gives it (assessed_year), never run through yl():
      // the School's 2026-27 rate still applies to the 2026 assessment roll, and that roll is not a school year.
      const val = term(c.base != null ? money(c.base) : '—', isProp ? `${esc(String(which === 'now' ? L.rn.assessed_year : nextAy(L)))} value` : 'earned income', c.base == null ? ' gx-empty' : '');
      if (!r) return `<span class="gx-eq">${val}<span class="gx-op">=</span>${term('—', `${esc(taxColHead(next))} rate not set yet`, 'gx-empty')}</span>`;
      const bill = term(c.amt != null ? money(c.amt) : '—', c.amt != null ? `tax a year ${CALC_TAG}` : 'not worked out', c.amt != null ? ' gx-bill' : ' gx-empty');
      return `<span class="gx-eq">${val}<span class="gx-op">${isProp ? '÷ 1,000 ×' : '×'}</span>${rateTerm(r, L.rn.unit)}<span class="gx-op">=</span>${bill}</span>`;
    };
    const body = [];
    for (const g of gs) {
      body.push(`<tr class="tx-gov"><th colspan="4" scope="colgroup">${esc(govName(g))}</th></tr>`);
      for (const L of M.lines.filter((x) => x.g === g)) {
        body.push(`<tr><th scope="row">${TAX_NAME[L.tax]}<span class="tx-sub">${L.tax === 'earned_income' ? 'On your earned income' : 'On your assessed value'}</span></th>
          <td class="num tx-eqc" data-label="${esc(hNow)}">${eq(L, 'now')}</td>
          <td class="num tx-eqc" data-label="${esc(hNext)}">${eq(L, 'next')}</td>
          <td class="num" data-label="Change">${L.d == null ? '—' : `<span class="tx-chgv">${taxChgHTML(L.d, L.cn.amt)}</span>`}</td></tr>`);
      }
    }
    // A total is a sum of bills, not an equation: the money, with the calculated tag, and its own change in the Change column.
    const tot = (v, ok) => (ok && v != null ? `${money(v)}${CALC_TAG}` : '—');
    const foot = [];
    const totRow = (name, nowV, nowOk, nextV, nextOk, set, cls = '') => `<tr${cls}><th scope="row">${name}</th>
      <td class="num" data-label="${esc(hNow)}">${tot(nowV, nowOk)}</td>
      <td class="num" data-label="${esc(hNext)}">${tot(nextV, set && nextOk)}</td>
      <td class="num" data-label="Change">${set && nowOk && nextOk ? `<span class="tx-chgv">${taxChgHTML(nextV - nowV, nowV)}</span>` : '—'}</td></tr>`;
    if (gs.length > 1) for (const g of gs) foot.push(totRow(`${esc(govShort(g))} total`, G[g].now, G[g].nowOk, G[g].next, G[g].nextOk, G[g].set));
    const grandName = gs.length > 1 ? 'Total' : `${esc(govShort(gs[0]))} total`;
    // The grand total adds the taxes whose inputs are known, like the summary above it, and names what is still missing.
    if (!all.same && !all.needsValue && all.counted.length && !all.unset.length) foot.push(totRow(`${grandName}${all.missing.length ? ` <span class="tx-sub">${esc(andList([...new Set(all.counted.map((L) => TAX_NAME[L.tax].toLowerCase()))]))} only</span>` : ''}`, all.from, true, all.to, true, true, ' class="tx-grand"'));
    else foot.push(totRow(grandName, all.now, all.nowOk, gs.reduce((s, g) => s + G[g].next, 0), gs.every((g) => G[g].nextOk), gs.every((g) => G[g].set), ' class="tx-grand"'));

    // The answer, or the page's own message for the states in which no total may be shown: nothing typed yet, the
    // same value in both years, a government with no next-year rate, a tax still waiting for a value. The deck sits
    // directly above the table, in the place the answer belongs, and it is the page's one role="status" region, so a
    // screen reader hears the answer once.
    const T = BASE.site.tax_estimate || {};
    const typed = M.lines.some((L) => L.cn.amt != null || L.cx?.amt != null);
    const empty = M.lines.every((L) => L.cn.amt == null);
    let deck = '';
    if (all.same) deck = `<p class="tx-deck tx-same" role="status">${taxFill(T.same_value_prompt)}</p>`;
    else if (empty) deck = '<p class="tx-deck" role="status">Type in your values above to see what each tax comes to.</p>';
    else if (all.needsValue && typed) {
      const part = all.counted.map((L) => {
        const dd = L.d, nm = taxLineName(L, M);
        return Math.round(dd) === 0 ? `${nm} does not change, at ${money(L.cn.amt)}` : `${nm} goes ${dd > 0 ? 'up' : 'down'} by ${money(Math.abs(dd))} a year, from ${money(L.cn.amt)} to ${money(L.cx.amt)}`;
      });
      deck = `<p class="tx-deck tx-partial" role="status">${part.length ? `${esc(part.join('. '))}. ` : ''}${taxFill(T.no_total_note)}</p>`;
    } else if (all.unset.length) {
      deck = `<p class="tx-deck" role="status">${andList(all.unset.map((g) => `The ${esc(govShort(g))}`))} has not set its ${taxColHead(M.next)} rate yet${all.withNext.length ? `, so ${all.unset.length > 1 ? 'they are' : 'it is'} not in the total` : ''}.</p>`;
    } else if (all.counted.length) deck = taxAnswerHTML(M);
    const miss = all.needsValue ? all.missing.filter((L) => !L.needs.length) : all.missing;
    const missNote = !all.same && !empty && miss.length ? `<p class="panel-note tx-sum-note">Not in the total yet: ${andList([...new Set(miss.map((L) => TAX_NAME[L.tax].toLowerCase()))])}, until you type in ${andList([...new Set(miss.map((L) => (L.tax === 'earned_income' ? 'your earned income' : 'the property value')))])}.</p>` : '';
    // Notes: why each reassessed government's property tax rate is lower next year, and rates with no page to link to.
    const notes = [];
    const rs = BASE.site.tax_estimate?.reassessment_source;
    const law = rs ? `<a href="${esc(rs)}" target="_blank" rel="noopener">state law</a>` : 'state law';
    for (const g of taxRevalGovs(gs)) {
      const cn = taxRow(g, 'real_estate', now), nx = taxRow(g, 'real_estate', next);
      notes.push(`<strong>Why the ${govShort(g)}'s property tax rate is lower in ${esc(yl(next))}:</strong> every property was reassessed for ${R}. Under ${law}, a reassessment by itself cannot raise a government's property tax revenue. So the ${govShort(g)}'s rate was reset from ${rateHTML(cn)} on the old values to ${rateHTML(nx)} on the new ones. That is the revenue-neutral rate: the rate that brings in the same tax money as ${esc(yl(now))} did. Your property tax may go up or down. That depends on how your value changed compared with other properties, and on any rate change in the budget.`);
      // The levy the source prints for both rolls (tax_rates.csv `levied` and `prior_levied`): revenue-neutral in dollars.
      if (nx?.levied && nx?.prior_levied) {
        const gap = Math.abs(nx.levied - nx.prior_levied);
        notes.push(`<strong>Revenue-neutral in dollars:</strong> ${rateText(nx)} on the ${R || next} roll levies ${money(nx.levied)}. That is ${gap ? `within ${money(gap)} of` : 'the same as'} the ${money(nx.prior_levied)} that ${rateText(cn)} levied on the ${now} roll. Both are the tax levied, before the share that goes uncollected.`);
      }
    }
    const calcL = M.lines.find((L) => L.rx?.calculated), calc = calcL?.rx;
    if (calc) notes.push(`The ${esc(calc.label)} ${TAX_NAME[calc.tax].toLowerCase()} rate is calculated: ${calc.change_pct > 0 ? '+' : ''}${calc.change_pct}% on the rate before, as the ${esc(govShort(calcL.g))}'s budget described. The budget book does not print it.`);
    const unprinted = [];
    for (const L of M.lines) for (const r of [L.rn, L.rx]) {
      if (!r || !r.user_provided || r.calculated) continue;
      const t = `${TAX_NAME[L.tax].toLowerCase()} rate ${rateText({ rate: r.rate, unit: L.rn.unit })} (${r.label})`;
      if (!unprinted.includes(t)) unprinted.push(t);
    }
    if (unprinted.length) notes.push(`Not printed in the budget book, so not linked: the ${esc(andList(unprinted))}.`);
    return `${deck}<div class="table-scroll"><table class="table tx-table"><caption class="sr-only">Your taxes in ${esc(hNow)} and ${esc(hNext)}</caption>
        <thead><tr><th scope="col">Tax</th><th scope="col" class="num">${esc(hNow)}</th><th scope="col" class="num">${esc(hNext)}</th><th scope="col" class="num">Change</th></tr></thead>
        <tbody>${body.join('')}</tbody>
        <tfoot>${foot.join('')}</tfoot></table></div>
      ${missNote}${notes.map((n) => `<p class="draw-note">${n}</p>`).join('')}`;
  }

  /* One file, one or two pages: `calendar` is the date panels, `home-rule` the panels marked page: home-rule (what the
     rules require — a charter's budget contents, a tax limit, a capital program). Both share this page shell, the
     citation filling and the documents; the second page exists only where calendar.yaml has a `home_rule` block. */
  /* ---------- The capital plan (/<route>/capital) ----------
     A capital plan is a second table shape, not an operating measure: projects, one cost column per plan year and
     printed section totals, with no Proposed/Actual series and no Compare with. The page reads capital.json
     (scripts/build_capital.py), which is fetched once and kept; a government whose build wrote none has no page. Every
     amount links to the page of the plan that prints it, from the plan's own document list (P.docs), never from the
     operating book list. */
  let CAP;                                     // undefined: not fetched; null: none; else capital.json
  const capSrc = (P, text, ref) => {
    const rel = P.docs[ref.d] || '';
    const href = `${CFG.pdf_path}${rel.split('/').map(encodeURIComponent).join('/')}#page=${ref.p}`;
    return `<a class="src" href="${href}" target="_blank" rel="noopener" title="View in the capital plan" aria-label="${esc(text)}: open the capital plan, page ${ref.p}">${text}</a>`;
  };
  /* A committed DPW quarterly document (a deck or workbook the City delivered under right-to-know
     26-722). These are PPTX/XLSX, not pages of a plan PDF, so the link opens the committed file with
     no #page anchor; the slide or sheet is named in words beside it. */
  const capDoc = (doc) => `${CFG.pdf_path}${encodeURIComponent(doc)}`;
  const capDocSrc = (text, doc, what) => `<a class="src" href="${capDoc(doc)}" target="_blank" rel="noopener" title="Open the ${esc(doc)}" aria-label="${esc(text)}: open the ${esc(what || 'DPW quarterly report')}">${text}</a>`;
  async function capitalPage() {
    const T = CFG.text || {};
    if (CAP === undefined) {
      CAP = await fetch(`${CFG.data_path}capital.json`, { cache: 'no-cache' })
        .then((r) => (r.ok ? r.json() : null)).catch(() => null);
    }
    const P = CAP;
    if (!P) {
      return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">Capital Plan</h1></header>
        <p class="lede-sm">${T.capital_missing || `This site has no capital plan for ${esc(CFG.label)} yet.`}</p>` };
    }
    const years = P.plan.years, first = years[0], last = years[years.length - 1];
    /* DPW's quarterly reports (right-to-know 26-722), when this government has them. The lookups are
       by project id; a project the builder could not match to a plan title simply has no entry. */
    const Q = P.quarterly || null;
    const qStatus = Q && Q.statuses ? Object.fromEntries(Q.statuses.map((s) => [s.id, s])) : {};
    const qDates = Q && Q.dates ? Object.fromEntries(Q.dates.map((d) => [d.id, d])) : {};
    const qBasis = Q && Q.basis && Q.basis.projects ? Object.fromEntries(Q.basis.projects.map((b) => [b.id, b])) : {};
    /* The Q2/Q3 workbook columns are a second basis beside the plan's own funding: labelled with the
       workbook and quarter, carrying their own change column, never computed across the two bases. */
    const basisCell = (p, key) => {
      const b = qBasis[p.id], v = b ? b[key] : null;
      return v != null ? money(v) : '<span class="cap-zero">–</span>';
    };
    const basisChange = (p) => {
      const b = qBasis[p.id];
      return b && b.change != null ? deltaHTML(b.change, null, money) : '<span class="cap-zero">–</span>';
    };
    const q = new URLSearchParams(location.search);
    const fund = P.funds.find((f) => f.name === q.get('cf')) || P.funds[0];
    const rows = P.projects.filter((p) => !fund || p.fund === fund.name);
    const deptOf = (p) => p.department || '';
    const byDept = rows.some((p) => deptOf(p));
    const total = P.plan.total != null ? capSrc(P, money(P.plan.total), P.plan.source) : '';
    document.title = pageTitle('Capital Plan');
    const zero = (p) => p.amounts.every((a) => !a.v);
    const yearCell = (a) => `<td class="num">${a.v ? capSrc(P, money(a.v), a) : '<span class="cap-zero">–</span>'}</td>`;
    const proj = (p, i, cells = '', cols = 2) => {
      const yearsHTML = `<table class="cap-years-t" aria-label="${esc(p.title)}, ${yl(first)} to ${yl(last)}">
        <thead><tr>${years.map((y) => `<th scope="col" class="num">${yl(y)}</th>`).join('')}</tr></thead>
        <tbody><tr>${p.amounts.map(yearCell).join('')}</tr></tbody></table>`;
      const name = p.truncated
        ? `${esc(p.title)}<span class="cap-cut" title="The printed title is cut by the column"> …</span>`
        : esc(p.title);
      /* What the plans say about this project, when the plan itself says nothing else. No status: the City
         publishes none, so the row says so rather than guessing from a year. */
      const paid = p.amounts.map((a, k) => (a.v ? k : -1)).filter((k) => k >= 0);
      const facts = [];
      if (paid.length) facts.push(`Money first in ${yl(years[paid[0]])}${paid.length > 1 ? `, over ${paid.length} years to ${yl(years[paid[paid.length - 1]])}` : ''}.`);
      if (P.previous && p.previous) {
        const diff = p.total - p.previous.total;
        facts.push(`In the ${yl(P.previous.plan.years[0])}–${yl(P.previous.plan.years[P.previous.plan.years.length - 1])} plan at ${money(p.previous.total)}, ${diff === 0 ? 'unchanged' : `${diff > 0 ? 'up' : 'down'} ${money(Math.abs(diff))}`} now.`);
        if (p.previous.title) facts.push(`That plan calls it "${esc(p.previous.title.replace(/\$$/, '…'))}". This site matched the two by hand.`);
      } else if (P.previous) {
        facts.push(`Not matched to the ${yl(P.previous.plan.years[0])}–${yl(P.previous.plan.years[P.previous.plan.years.length - 1])} plan.`); /* titles change between plans; say what was done, not what is true */
      }
      /* DPW's quarterly reports (right-to-know 26-722): the status a delivered deck reported and the
         Q1 workbook's dates. The City reports status quarterly; a project no delivered deck named has
         no status line — the Progress reports panel and the limits say so, rather than the row guessing
         from a year or claiming the City publishes none. */
      const st = qStatus[p.id];
      const statusHTML = st ? `<p class="cap-status"><span class="cap-stage">${esc(st.stage)}</span> — reported in the ${esc(st.quarter)} report (presented ${st.on ? longDate(st.on) : 'a date not printed'})${st.verdict ? `: ${esc(st.verdict)}` : ''}. ${capDocSrc(`${st.quarter} report, ${st.ref}`, st.deck)}</p>` : '';
      const dt = qDates[p.id];
      if (dt) {
        const when = [dt.start ? `starts ${longDate(dt.start)}` : '', dt.completion ? `completes ${longDate(dt.completion)}` : ''].filter(Boolean).join(', ');
        if (when) facts.push(`The Q1 workbook has it ${when}.`);
        if (dt.note) facts.push(`DPW's schedule note: "${esc(dt.note)}".`);
      }
      /* The plan prints no amount for this row, but the row is not money-less: it was funded in the
         earlier plan or DPW's workbook carries funding for it. Say so, so "no amount" never reads as
         "no funding" beside funded columns. */
      const fundedElsewhere = (p.previous && p.previous.funded > 0) || (qBasis[p.id] && qBasis[p.id].funded > 0);
      return `<tr class="cap-row"><th scope="row">${zero(p) ? `<span class="cap-nil">${name}</span><span class="cap-none">${fundedElsewhere ? "no amount in this plan's five years; funded in the earlier plan or DPW's workbook" : "no amount in the five years shown"}</span>` : `<button type="button" class="li-toggle cap-toggle" data-cap="${i}" aria-expanded="false" aria-controls="cap-y-${i}">${name}</button>`}</th>
        ${cells || `<td class="num">${capSrc(P, money(p.total), p.print)}</td>`}</tr>
        <tr class="li-hist cap-years" id="cap-y-${i}" hidden><td colspan="${cols}">${statusHTML}${yearsHTML}<p class="cap-facts">${facts.join(' ')}</p></td></tr>`;
    };
    let body = '', lastDept = null, i = 0;
    for (const p of rows) {
      if (byDept && deptOf(p) !== lastDept) {
        lastDept = deptOf(p);
        body += `<tr class="cap-dept"><th colspan="2" scope="colgroup">${esc(lastDept || fund.name)}</th></tr>`;
      }
      body += proj(p, i++);
    }
    const fundRow = (f) => {
      const cells = f.years.map((a) => `<td class="num">${a.v ? capSrc(P, money(a.v), a) : '<span class="cap-zero">–</span>'}</td>`).join('');
      return `<tr><th scope="row">${esc(f.name)}${f.paid_by ? `<span class="cap-paid">${esc(f.paid_by)}</span>` : ''}<span class="cap-n">${f.projects} projects</span></th>${cells}<td class="num">${capSrc(P, money(f.total), f.years[0])}</td></tr>`;
    };
    const options = P.funds.map((f) => `<option value="${esc(f.name)}"${fund && f.name === fund.name ? ' selected' : ''}>${esc(f.name)}</option>`).join('');
    const html = `
      <header class="page-head"><h1 id="page-h" tabindex="-1">Capital Plan</h1></header>
      <div class="lede-sm">${T.capital_lede || ''}</div>
      <p class="cap-fact">${T.capital_adopted ? `${T.capital_adopted} ` : ''}<strong>${total}</strong> over ${yl(first)}–${yl(last)}${P.plan.adopted_on ? `, adopted ${esc(P.plan.adopted_on)}` : ''}.</p>
      <section class="panel" id="sec-cap-years" tabindex="-1" aria-labelledby="cap-years-t">
        <h2 class="panel-title" id="cap-years-t">The plan by year and by fund</h2>
        <div class="table-scroll"><table class="table ledger cap-summary" aria-label="Capital Plan by fund and year">
          <thead><tr><th scope="col">Fund</th>${years.map((y) => `<th scope="col" class="num">${yl(y)}</th>`).join('')}<th scope="col" class="num">${yl(first)}–${yl(last)}</th></tr></thead>
          <tbody>${P.funds.map(fundRow).join('')}</tbody></table></div>
        <div class="panel-note after">${T.capital_years || ''}</div>
      </section>
      ${Q ? `<section class="panel" id="sec-cap-progress" tabindex="-1" aria-labelledby="cap-progress-t">
        <h2 class="panel-title" id="cap-progress-t">Progress reports</h2>
        <p class="cap-fact">Progress reporting through ${esc(Q.as_of)}${Q.as_of_on ? ` (presented ${longDate(Q.as_of_on)})` : ''}${Q.next ? `; the next report is ${esc(Q.next.quarter)}` : ''}.</p>
        <div class="panel-note after">${T.capital_progress || ''}</div>
        <div class="table-scroll"><table class="table ledger cap-progress-t" aria-label="DPW's quarterly capital reports: the documents the City delivered for each quarter">
          <thead><tr><th scope="col">Quarter</th><th scope="col">Presented</th><th scope="col">Presentation deck</th><th scope="col">Funding workbook</th><th scope="col" class="num">Workbook's own total</th></tr></thead>
          <tbody>${Q.reports.map((r) => `<tr>
            <th scope="row">${esc(r.quarter)}</th>
            <td>${r.on ? longDate(r.on) : '<span class="cap-zero">—</span>'}</td>
            <td>${r.deck ? capDocSrc(`${r.quarter} report`, r.deck) : (r.deck == null && r.workbook == null ? '<span class="cap-zero">not yet due</span>' : '<span class="cap-zero">not delivered</span>')}</td>
            <td>${r.workbook ? capDocSrc(`${r.quarter} workbook`, r.workbook) : '<span class="cap-zero">—</span>'}</td>
            <td class="num">${r.printed_total != null ? money(r.printed_total) : '<span class="cap-zero">—</span>'}</td>
          </tr>`).join('')}</tbody>
        </table></div>
        <div class="panel-note">${T.capital_progress_note || ''}</div>
      </section>` : ''}
      ${P.financing && P.financing.length ? `<section class="panel" id="sec-cap-paid" tabindex="-1" aria-labelledby="cap-paid-t">
        <h2 class="panel-title" id="cap-paid-t">How it is paid for</h2>
        <div class="table-scroll"><table class="table ledger cap-fin" aria-label="How the capital plan is paid for">
          <thead><tr><th scope="col">Source</th><th scope="col" class="num">Amount</th><th scope="col" class="num">Share</th></tr></thead>
          <tbody>${P.financing.map((f) => `<tr${f.label === 'Unfunded' ? ' class="cap-unfunded"' : ''}><th scope="row">${f.term ? `<a href="${termHref(`term-${f.term}`)}">${esc(f.label)}</a>` : esc(f.label)}</th><td class="num">${capSrc(P, money(f.v), f)}</td><td class="num">${f.share}%</td></tr>${f.note ? `<tr class="cap-fin-note${f.label === 'Unfunded' ? ' cap-unfunded' : ''}"><td colspan="3"><span class="cap-paid-note">${esc(f.note)}</span></td></tr>` : ''}`).join('')}</tbody>
          <tfoot><tr><th scope="row">The categories added up</th><td class="num">${money(P.financing.reduce((a, f) => a + f.v, 0))} ${CALC_TAG}</td><td class="num">100%</td></tr></tfoot>
        </table></div>
        <div class="panel-note after">${T.capital_financing || ''}</div>
        ${P.bonds && P.bonds.length ? `<h3 class="wc-h3">The bond issues behind it</h3>
        <div class="table-scroll"><table class="table ledger cap-fin cap-bonds" aria-label="The bond issues behind the capital plan">
          <thead><tr><th scope="col">Issue</th><th scope="col" class="num">Principal</th><th scope="col" class="num">In this plan</th><th scope="col">Adopted</th><th scope="col">Interest rate</th><th scope="col">Matures</th></tr></thead>
          <tbody>${P.bonds.map((b) => {
            const note = [b.ordinance ? `Ordinance ${b.ordinance}` : '', b.purpose, b.notes].filter(Boolean).join('. ').replace(/\.+$/, '');
            return `<tr>
              <th scope="row">${esc(b.series)} Bond${note ? `<span class="cap-paid-note">${esc(note)}.</span>` : ''}</th>
              <td class="num"><a class="src" href="${esc(b.url)}" target="_blank" rel="noopener" title="Read the public notice of sale" aria-label="${esc(b.series)} bond, principal ${esc(money(b.principal))}: open the public notice of sale">${b.principal_note ? `${esc(b.principal_note)} ` : ''}${money(b.principal)}</a></td>
              <td class="num">${b.plan_v != null ? capSrc(P, money(b.plan_v), b) : '<span class="cap-zero">–</span>'}</td>
              <td>${b.decided_on ? longDate(b.decided_on) : '<span class="cap-zero">–</span>'}</td>
              <td>${b.interest_range ? esc(b.interest_range) : '<span class="cap-zero">–</span>'}${b.yield_range ? `<span class="cap-paid-note">yield ${esc(b.yield_range)}</span>` : ''}</td>
              <td>${b.maturities ? esc(b.maturities) : '<span class="cap-zero">–</span>'}</td></tr>`;
          }).join('')}</tbody>
        </table></div>
        <div class="panel-note after">${T.capital_bonds || ''}</div>` : ''}
        ${P.pennvest && P.pennvest.length ? `<h3 class="wc-h3">What PENNVEST has awarded</h3>
        <div class="table-scroll"><table class="table ledger cap-fin cap-awards" aria-label="What PENNVEST has awarded the City">
          <thead><tr><th scope="col">Awarded</th><th scope="col">Project</th><th scope="col" class="num">Loan</th><th scope="col" class="num">Principal forgiveness</th><th scope="col">Fund</th></tr></thead>
          <tbody>${P.pennvest.map((a) => `<tr>
              <th scope="row"><a class="src" href="${esc(a.url)}" target="_blank" rel="noopener" title="Read the award at its source" aria-label="Award of ${esc(money(a.loan + a.forgiveness))} voted ${esc(longDate(a.awarded_on))}: open the source">${esc(longDate(a.awarded_on))}</a></th>
              <td>${esc(a.project)}${a.kind === 'increase' ? ' <span class="cap-tag">increase</span>' : ''}${a.note ? `<span class="cap-paid-note">${esc(a.note)}</span>` : ''}</td>
              <td class="num">${a.loan ? money(a.loan) : '<span class="cap-zero">–</span>'}</td>
              <td class="num">${a.forgiveness ? money(a.forgiveness) : '<span class="cap-zero">–</span>'}</td>
              <td>${esc(a.fund)}</td></tr>`).join('')}</tbody>
          <tfoot><tr><th scope="row" colspan="2">Awards to date</th><td class="num">${money(P.pennvest.reduce((s, a) => s + a.loan, 0))} ${CALC_TAG}</td><td class="num">${money(P.pennvest.reduce((s, a) => s + a.forgiveness, 0))} ${CALC_TAG}</td><td></td></tr></tfoot>
        </table></div>
        <div class="panel-note after">${T.capital_awards || ''}</div>` : ''}
      </section>` : ''}
      ${P.previous ? `<section class="panel" id="sec-cap-funded" tabindex="-1" aria-labelledby="cap-funded-t">
        <h2 class="panel-title" id="cap-funded-t">Funded</h2>
        ${(() => {
          const prev = P.previous, py = prev.plan.years, pyLabel = `${yl(py[0])}–${yl(py[py.length - 1])}`;
          const ref = (p) => ({ d: 0, p: p.print.p });
          const known = P.projects.filter((p) => p.previous);
          const full = known.filter((p) => p.previous.unfunded === 0);
          const unf = known.filter((p) => p.previous.unfunded > 0).sort((a, b) => b.previous.unfunded - a.previous.unfunded);
          const fresh = P.projects.filter((p) => !p.previous);
          const sum = (list, get) => list.reduce((t, p) => t + get(p), 0);
          const changed = (p) => p.total !== p.previous.total;
          const thenCell = (p, v) => capSrc(prev, money(v), { d: 0, p: p.previous.page });
          const nowCell = (p) => capSrc(P, money(p.total), p.print);
          /* The DPW workbook's per-project funding is a second basis beside the plan's: labelled with
             the workbook and quarter, its own change column, never computed across the two. */
          const bq = Q && Q.basis ? Q.basis.quarter : null;
          const bp = Q && Q.basis ? Q.basis.prior : null;
          const basisTh = bq ? `<th scope="col" class="num">${esc(bq)} funded</th><th scope="col" class="num">${esc(bq)} unfunded</th><th scope="col" class="num">vs ${esc(bp || 'prior')}</th>` : '';
          const basisTd = (p) => bq ? `<td class="num">${basisCell(p, 'funded')}</td><td class="num">${basisCell(p, 'unfunded')}</td><td class="num">${basisChange(p)}</td>` : '';
          const basisCols = bq ? 3 : 0;
          return `<p class="cap-fact">${full.length} projects — as the ${pyLabel} plan funded them</p>
          <div class="table-scroll"><table class="table ledger cap-table" aria-label="Projects funded in the ${pyLabel} plan, with DPW's ${bq || 'quarterly'} workbook funding beside them">
            <thead><tr><th scope="col">Project</th><th scope="col">Fund</th><th scope="col" class="num">Funded then, ${pyLabel}</th><th scope="col" class="num">This plan</th>${basisTh}</tr></thead>
            <tbody>${full.map((p, m) => proj(p, `f${m}`, `<td>${esc(p.fund)}</td><td class="num">${thenCell(p, p.previous.funded)}</td><td class="num">${nowCell(p)}</td>${basisTd(p)}`, 4 + basisCols)).join('')}</tbody>
          </table></div>
          <div class="panel-note after">${T.capital_funding_states || ''}</div>
          ${bq ? `<p class="draw-note">${T.capital_basis || ''}</p>` : ''}
          <p class="panel-note">These projects appear in both plans and the ${pyLabel} plan had a source for all of them, ${money(sum(full, (p) => p.previous.funded))} then. The numbers here are this plan's; where the two differ, the change is shown.</p>

          </section>
        <section class="panel" id="sec-cap-unfunded" tabindex="-1" aria-labelledby="cap-unfunded-t">
        <h2 class="panel-title" id="cap-unfunded-t">Unfunded</h2>
        <p class="cap-fact">${unf.length} projects — as the ${pyLabel} plan left them</p>
          <div class="table-scroll"><table class="table ledger cap-table" aria-label="Projects with no funding source in the ${pyLabel} plan, with DPW's ${bq || 'quarterly'} workbook funding beside them">
            <thead><tr><th scope="col">Project</th><th scope="col">Fund</th><th scope="col" class="num">Funded then</th><th scope="col" class="num">No source then</th><th scope="col" class="num">This plan</th>${basisTh}</tr></thead>
            <tbody>${unf.map((p, m) => proj(p, `u${m}`, `<td>${esc(p.fund)}</td><td class="num">${p.previous.funded ? thenCell(p, p.previous.funded) : '<span class="cap-zero">–</span>'}</td><td class="num">${thenCell(p, p.previous.unfunded)}</td><td class="num">${nowCell(p)}</td>${basisTd(p)}`, 5 + basisCols)).join('')}</tbody>
          </table></div>
          <p class="panel-note after">These appear in both plans, and the ${pyLabel} plan had a source for only part of them: ${money(sum(unf, (p) => p.previous.funded))} funded, ${money(sum(unf, (p) => p.previous.unfunded))} with no source. ${T.capital_unfunded || ''}</p>
          ${bq ? `<p class="draw-note">${T.capital_basis || ''}</p>` : ''}
          ${bq && unf.some((p) => qBasis[p.id] && qBasis[p.id].funded > 0) ? `<p class="draw-note">Some have been funded since. DPW's ${bq} workbook shows funding for ${unf.filter((p) => qBasis[p.id] && qBasis[p.id].funded > 0).length} of these ${unf.length} projects; the columns above give each one's current figure.</p>` : ''}
          <p class="draw-note">The ${pyLabel} plan's own unfunded total was ${money(prev.funding.unfunded)} across its ${prev.projects.length} projects; ${money(sum(unf, (p) => p.previous.unfunded))} of it is on projects this plan also lists. The rest is on projects not matched to this plan.</p>

          </section>
        <section class="panel" id="sec-cap-unknown" tabindex="-1" aria-labelledby="cap-unknown-t">
        <h2 class="panel-title" id="cap-unknown-t">Unknown funding</h2>
        <p class="cap-fact">${fresh.length} projects — not matched to the ${pyLabel} plan</p>
          <div class="table-scroll"><table class="table ledger cap-table" aria-label="Projects not matched to the ${pyLabel} plan, with DPW's ${bq || 'quarterly'} workbook funding beside them">
            <thead><tr><th scope="col">Project</th><th scope="col">Fund</th><th scope="col" class="num">This plan</th>${basisTh}</tr></thead>
            <tbody>${fresh.map((p, m) => proj(p, `n${m}`, `<td>${esc(p.fund)}</td><td class="num">${nowCell(p)}</td>${basisTd(p)}`, 3 + basisCols)).join('')}</tbody>
          </table></div>
          ${bq && fresh.some((p) => qBasis[p.id] && qBasis[p.id].funded > 0) ? `<p class="draw-note">DPW's ${bq} workbook shows funding for ${fresh.filter((p) => qBasis[p.id] && qBasis[p.id].funded > 0).length} of these ${fresh.length} projects; the columns above give each one's current figure.</p>` : ''}
          <div class="panel-note after">${T.capital_unknown || ''}</div>
          <p class="draw-note">${T.capital_record || ''}</p>`;
        })()}
      </section>` : ''}
      ${P.previous ? `<section class="panel" id="sec-cap-prev" tabindex="-1" aria-labelledby="cap-prev-t">
        <h2 class="panel-title" id="cap-prev-t">The plan before this one</h2>
        <div class="table-scroll"><table class="table ledger cap-summary" aria-label="The plan before this one, by fund">
          <thead><tr><th scope="col">Fund</th><th scope="col" class="num">${yl(P.previous.plan.years[0])}–${yl(P.previous.plan.years[P.previous.plan.years.length - 1])} plan</th><th scope="col" class="num">This plan</th><th scope="col" class="num">Difference</th></tr></thead>
          <tbody>${P.previous.funds.map((f) => {
            const now = P.funds.find((x) => x.name === f.name);
            const diff = now ? now.total - f.total : null;
            return `<tr><th scope="row">${esc(f.name)}<span class="cap-n">${f.projects} projects</span></th>
              <td class="num">${capSrc(P.previous, money(f.total), { d: f.years[0].d, p: f.years[0].p })}</td>
              <td class="num">${now ? capSrc(P, money(now.total), now.years[0]) : '–'}</td>
              <td class="num">${diff == null ? '–' : (diff > 0 ? '+' : '') + money(diff)}</td></tr>`;
          }).join('')}</tbody>
          <tfoot><tr><th scope="row">All funds</th>
            <td class="num">${capSrc(P.previous, money(P.previous.plan.total), P.previous.plan.source)}</td>
            <td class="num">${total}</td>
            <td class="num">${P.plan.total != null && P.previous.plan.total != null ? (P.plan.total - P.previous.plan.total > 0 ? '+' : '') + money(P.plan.total - P.previous.plan.total) : '–'}</td></tr></tfoot>
        </table></div>
        <div class="panel-note after">${T.capital_previous || ''}</div>
        <p class="cap-fact">${(() => {
          const both = P.projects.filter((p) => p.previous);
          const sum = both.reduce((t, p) => t + p.total, 0);
          return `${both.length} of this plan's ${P.projects.length} projects (${sum ? money(sum) : '$0'} of ${money(P.plan.total)}) are also in that plan, ${both.filter((p) => p.total !== p.previous.total).length} of them at a different amount.${both.some((p) => p.previous.title) ? ` This site matched ${both.filter((p) => p.previous.title).length} of them by hand, because the plans shorten, reword or cut off their names.` : ''}`;
        })()}</p>
        <p class="draw-note">That plan printed how each project was paid for: ${money(P.previous.funding.funded)} funded and ${money(P.previous.funding.unfunded)} with no source identified, across ${P.previous.projects.length} projects. This plan prints no funding per project.</p>
        <details class="values"><summary>Show the ${P.previous.projects.length} projects, and what that plan funded</summary>
          <div class="table-scroll"><table class="table ledger cap-table" aria-label="Projects in the ${yl(P.previous.plan.years[0])}–${yl(P.previous.plan.years[P.previous.plan.years.length - 1])} plan, with what it funded">
            <thead><tr><th scope="col">Project</th><th scope="col" class="num">Total</th><th scope="col" class="num">Funded</th><th scope="col" class="num">No source</th></tr></thead>
            <tbody>${P.previous.projects.map((p) => {
              const ref = { d: 0, p: p.page };
              return `<tr><th scope="row">${esc(p.title)}<span class="cap-n">${esc(p.fund)}</span></th>
                <td class="num">${capSrc(P.previous, money(p.total), ref)}</td>
                <td class="num">${capSrc(P.previous, money(p.funded), ref)}</td>
                <td class="num">${p.unfunded ? capSrc(P.previous, money(p.unfunded), ref) : '–'}</td></tr>`;
            }).join('')}</tbody>
          </table></div>
        </details>
      </section>` : ''}
      <section class="panel" id="sec-cap-limits" tabindex="-1" aria-labelledby="cap-limits-t">
        <h2 class="panel-title" id="cap-limits-t">What this page does not show</h2>
        ${T.capital_limits || ''}
      </section>`;
    return {
      html,
      after: () => {
        const table = $('view');
        if (table) table.addEventListener('click', (e) => {
          const b = e.target.closest('.cap-toggle');
          if (!b) return;
          const row = $(b.getAttribute('aria-controls'));
          const open = b.getAttribute('aria-expanded') === 'true';
          table.querySelectorAll('.cap-toggle[aria-expanded="true"]').forEach((x) => {
            x.setAttribute('aria-expanded', 'false');
            const r = $(x.getAttribute('aria-controls'));
            if (r) r.hidden = true;
          });
          b.setAttribute('aria-expanded', open ? 'false' : 'true');
          if (row) row.hidden = open;
        });
      },
    };
  }

  /* ---------- Project pages (/<route>/project/<slug>) ----------
     One undertaking the budget books only touch (a new building and the borrowing for it), from projects.json
     (scripts/build_projects.py): the government's content/projects.yaml text and its hand-kept project CSVs. Every
     figure links to its page through the file's own document list (P.docs), never the operating books'; a sum or a
     ratio the page makes itself carries CALC_TAG. A scenario's years are never budget years: they appear only here.
     Linked from the Overview's debt panel and from the department pages projects.yaml names (manifest `projects`),
     never from the header. The file is fetched once, when a project page first opens. */
  let PRJ;                                     // undefined: not fetched; null: none; else projects.json
  const prjHref = (P, ref) => `${CFG.pdf_path}${P.docs[ref.d].path.split('/').map(encodeURIComponent).join('/')}#page=${ref.p}`;
  const prjSrc = (P, text, ref, cls = '') => {
    const t = P.docs[ref.d].title;
    return `<a class="src${cls}" href="${prjHref(P, ref)}" target="_blank" rel="noopener" title="View in the ${esc(t)}" aria-label="${esc(String(text).replace(/<[^>]*>/g, ''))}: open the ${esc(t)}, page ${ref.p}">${text}</a>`;
  };
  // Reader text from projects.yaml: its doc links ([text](doc:key#page)) open their page, underlined dotted and free to
  // wrap as prose (a.src.cite.prj-c), unlike an amount; outside links open a new tab.
  const prjText = (P, html) => String(html || '')
    .replace(/<a class="src" data-doc="(\d+)" data-page="(\d+)">([\s\S]*?)<\/a>/g, (m, d, p, t) => prjSrc(P, t, { d: +d, p: +p }, ' cite prj-c'))
    .replace(/<a href="(https?:[^"]+)">/g, '<a href="$1" target="_blank" rel="noopener">');
  // One colour per scenario line, from the :root palette (no red, no orange); the existing schedule's bars are CMP.
  const prjColors = () => [PALETTE[0], PALETTE[5], PALETTE[2], SEL, PALETTE[4], PALETTE[7]];
  const prjAddr = (slug) => eh(`project/${slug}`);
  // A link sentence (manifest `projects[].links`): {href} is the project page's address.
  const prjLink = (p, html) => `<p class="panel-note prj-link">${String(html).replace(/\{href\}/g, esc(prjAddr(p.slug)))}</p>`;
  const projectOwesHTML = () => (has('projects') ? (CFG.projects || []).filter((p) => p.links?.overview).map((p) => prjLink(p, p.links.overview)).join('') : '');
  const projectDeptHTML = (code) => (has('projects') ? (CFG.projects || []).flatMap((p) => (p.links?.departments || []).filter((x) => x.code === code).map((x) => prjLink(p, x.text))).join('') : '');
  async function projectPage(r) {
    if (PRJ === undefined) {
      PRJ = await fetch(`${CFG.data_path}projects.json`, { cache: 'no-cache' }).then((x) => (x.ok ? x.json() : null)).catch(() => null);
    }
    const P = PRJ, p = P && P.projects.find((x) => x.slug === r.slug);
    if (!p) return notFound('Page');
    document.title = pageTitle(p.title);
    const T = (h) => prjText(P, h), N = p.panels, D2 = p.financing ? P.debt : null, E = p.financing ? P.equivalents : null;
    const scen = p.financing ? P.scenarios || [] : [], pub = scen.filter((s) => s.published);
    const yes = (b) => (b == null ? '–' : b ? 'Yes' : 'No');
    const panel = (id, title, body) => `<section class="panel" id="sec-prj-${id}" tabindex="-1" aria-labelledby="prj-${id}-t">
        <h2 class="panel-title" id="prj-${id}-t">${esc(title)}</h2>${body}</section>`;
    const note = (h) => (h ? `<p class="panel-note">${T(h)}</p>` : '');
    const calcHead = (label) => `${esc(label)}<span class="calc-tag calc-head">calculated</span>`;

    const glance = `<div class="table-scroll"><table class="table prj-t" aria-label="${esc(N.glance.title)}"><tbody>
        ${p.facts.map((f) => `<tr><th scope="row">${esc(f.label)}</th><td>${T(f.text)}</td></tr>`).join('')}</tbody></table></div>`;

    // Two columns, so a phone needs no sideways swipe: the vote (or "Presentation") sits under the date it belongs to.
    const decisions = `${note(N.decisions.note)}<div class="table-scroll"><table class="table prj-t prj-dec" aria-label="${esc(N.decisions.title)}">
        <thead><tr><th scope="col">Date</th><th scope="col">What happened</th></tr></thead>
        <tbody>${p.milestones.map((m) => `<tr><th scope="row">${m.d != null ? prjSrc(P, esc(longDate(m.date)), m) : esc(longDate(m.date))}<span class="cap-paid-note">${esc(m.vote ? (N.decisions.vote || '{vote}').replace('{vote}', m.vote) : m.kind === 'decision' ? (N.decisions.decision || '') : (N.decisions.presentation || ''))}</span></th>
          <td>${esc(m.event)}${m.source_ref && mtNote(m.source_ref) ? ` ${mtNote(m.source_ref)}` : ''}${m.url ? ` <a class="prj-origin" href="${esc(m.url)}" target="_blank" rel="noopener">Posted by the ${esc(V('self_reference', 'government').replace(/^the /i, ''))}</a>` : ''}</td></tr>`).join('')}</tbody></table></div>`;

    const estimates = `<div class="table-scroll"><table class="table prj-t" aria-label="${esc(N.estimates.title)}">
        <thead><tr><th scope="col">Estimate</th><th scope="col" class="num">Amount</th></tr></thead>
        <tbody>${p.estimates.map((x) => `<tr><th scope="row">${esc(x.estimator)}<span class="cap-paid-note">${esc(longDate(x.as_of))}${x.scope ? `. ${esc(x.scope)}` : ''}</span></th>
          <td class="num">${x.low === x.high ? prjSrc(P, money(x.low), x) : `${prjSrc(P, money(x.low), x)} to ${prjSrc(P, money(x.high), x)}`}</td></tr>`).join('')}</tbody></table></div>${note(N.estimates.note)}`;

    // In the budget year: the operating budget's debt-service lines, the existing schedule's total and every published
    // scenario's bar for the year, side by side and never reconciled.
    const by = E ? E.year : D.newest_year;
    const L = budgetLines((CFG.debt_service || {}).codes || []);
    const sideRows = [];
    if (L) sideRows.push(`<tr><th scope="row">${esc(`${yl(L.y)} budget: ${andList([...new Set(L.hit.map((x) => x.name))])}`)}</th><td class="num">${L.whole}${L.hit.length > 1 ? ` ${CALC_TAG}` : ''}</td></tr>`);
    const dy = D2 ? D2.years.find((y) => y.y === by) : null;
    if (dy) sideRows.push(`<tr><th scope="row">${esc(`Existing debt schedule, ${yl(by)} total`)}</th><td class="num">${prjSrc(P, money(dy.v), dy)}</td></tr>`);
    for (const s of pub) {
      const a = s.years.find((y) => y.y === by);
      if (a) sideRows.push(`<tr><th scope="row">${esc(`Scenario ${s.n}, ${yl(by)}`)}</th><td class="num">${prjSrc(P, money(a.v), a)}</td></tr>`);
    }
    // The lead says the comparison in words: the budget's figure, the existing schedule's, and the scenarios' figures for
    // the year grouped by amount ("$18,000,000 (Scenarios 2, 3 and 4) or $41,000,000 (Scenario 1)"), each linked.
    const byAmt = new Map();
    for (const s of pub) { const a = s.years.find((y) => y.y === by); if (a) { if (!byAmt.has(a.v)) byAmt.set(a.v, { a, ns: [] }); byAmt.get(a.v).ns.push(s.n); } }
    const scenWords = [...byAmt.values()].sort((x, y) => x.a.v - y.a.v)
      .map(({ a, ns }) => `${prjSrc(P, money(a.v), a)} (${ns.length > 1 ? `Scenarios ${andList(ns.map(String))}` : `Scenario ${ns[0]}`})`);
    const lead = N.budget.lead && L && dy && scenWords.length
      ? `<p class="panel-note">${T(N.budget.lead).replace(/\{year\}/g, yl(by)).replace('{budget}', L.whole)
        .replace('{existing}', prjSrc(P, money(dy.v), dy)).replace('{scenarios}', scenWords.join(' or '))}</p>`
      : note(N.budget.note);
    const kindWord = { revenue: 'Revenue', new_expense: 'Expense', rollover_expense: 'Expense carried over' };
    const sideTable = sideRows.length ? `<div class="table-scroll"><table class="table prj-t" aria-label="${esc(`Debt service in ${yl(by)}`)}">
        <thead><tr><th scope="col">Debt service in ${esc(yl(by))}</th><th scope="col" class="num">Amount</th></tr></thead><tbody>${sideRows.join('')}</tbody></table></div>` : '';
    const budget = `${sideTable}${lead}
      ${p.budget_lines.length ? `${note(N.budget.lines_note)}<div class="table-scroll"><table class="table prj-t prj-wide" aria-label="${esc(N.budget.lines_note ? N.budget.lines_note.replace(/<[^>]*>/g, '') : 'Budget lines')}">
        <thead><tr><th scope="col">Line</th><th scope="col">Fund</th><th scope="col">Kind</th><th scope="col" class="num">Amount</th></tr></thead>
        <tbody>${p.budget_lines.map((b) => `<tr><th scope="row">${esc(b.line)}${b.note ? `<span class="cap-paid-note">${esc(b.note)}</span>` : ''}</th><td>${esc(b.fund)}</td><td>${esc(kindWord[b.kind] || b.kind)}</td><td class="num">${prjSrc(P, money(b.v), b)}</td></tr>`).join('')}</tbody></table></div>` : ''}`;

    const debtYears = D2 ? D2.years : [];
    const debt = D2 ? `<figure class="prj-fig"><div class="chart-box short"><canvas id="prj-debt-c" role="img" aria-label="${esc(`${P.debt_text?.title || ''}: debt service by year, ${yl(debtYears[0].y)} to ${yl(debtYears[debtYears.length - 1].y)}. ${debtYears.map((y) => `${yl(y.y)}: ${money(y.v)}`).join('; ')}.`)}"></canvas></div></figure>
      ${note(P.debt_text?.note)}
      ${D2.principal ? `<p class="cap-fact">${selfRef(true)} owed ${prjSrc(P, money(D2.principal.v), D2.principal)} of principal on ${esc(longDate(D2.principal.as_of))}.${D2.total ? ` Its schedule of ${esc(longDate(D2.total.as_of))} shows ${prjSrc(P, money(D2.total.v), D2.total)} in payments, principal and interest, from ${yl(debtYears[0].y)} through ${yl(debtYears[debtYears.length - 1].y)}.` : ''}</p>` : ''}
      <details class="values"><summary>Show the ${debtYears.length} years</summary><div class="table-scroll"><table class="table tight" aria-label="${esc(P.debt_text?.title || 'Debt service by year')}">
        <thead><tr><th scope="col">Year</th><th scope="col" class="num">Debt service</th></tr></thead>
        <tbody>${debtYears.map((y) => `<tr><th scope="row">${yl(y.y)}</th><td class="num">${prjSrc(P, money(y.v), y)}</td></tr>`).join('')}</tbody></table></div></details>
      <p class="draw-note">${esc(P.docs[debtYears[0].d].title)}${P.docs[debtYears[0].d].url ? ` (<a href="${esc(P.docs[debtYears[0].d].url)}" target="_blank" rel="noopener">published here</a>)` : ''}${P.docs[debtYears[0].d].note ? `. ${esc(P.docs[debtYears[0].d].note)}` : ''}</p>` : '';

    const chartYears = [...new Set(pub.flatMap((s) => s.years.map((y) => y.y)))].sort((a, b) => a - b);
    const deck = pub.length ? P.docs[pub[0].d] : null;
    // A column every published scenario shares (the amount financed, the final maturity) is said once over the table.
    const same = (k) => pub.length > 1 && pub.every((s) => s[k] != null && s[k] === pub[0][k]);
    const oneFinanced = same('project_financed'), oneMaturity = same('final_maturity');
    const constant = oneFinanced && oneMaturity && N.financing.constant_note
      ? `<p class="panel-note">${T(N.financing.constant_note).replace('{financed}', prjSrc(P, money(pub[0].project_financed), pub[0])).replace('{maturity}', prjSrc(P, yl(pub[0].final_maturity), pub[0]))}</p>` : '';
    const showFinanced = !(constant && oneFinanced), showMaturity = !(constant && oneMaturity);
    const nCols = 7 + (showFinanced ? 1 : 0) + (showMaturity ? 1 : 0);
    const scenRow = (s) => (s.published
      ? `<tr><th scope="row">${prjSrc(P, esc(`Scenario ${s.n}: ${s.title}`), s)}</th>
          <td class="num">${s.total_cost != null ? prjSrc(P, money(s.total_cost), s) : '–'}${s.total_cost_includes ? `<span class="cap-paid-note">${esc(s.total_cost_includes)}</span>` : ''}</td>
          <td class="num">${s.financings ?? '–'}</td><td class="num">${s.phase_in_years ?? '–'}</td>
          <td class="num">${s.level_from ? `${yl(s.level_from)}–${yl(s.level_to)}` : '–'}</td>${showMaturity ? `<td class="num">${s.final_maturity ? yl(s.final_maturity) : '–'}</td>` : ''}
          <td>${yes(s.restructuring)}</td><td>${yes(s.capitalized_interest)}</td><td>${yes(s.reserves)}</td>
          ${showFinanced ? `<td class="num">${s.project_financed != null ? prjSrc(P, money(s.project_financed), s) : '–'}</td>` : ''}</tr>`
      : `<tr><th scope="row">${esc(`Scenario ${s.n}: ${s.title}`)}</th><td colspan="${nCols - 1}">${prjSrc(P, esc(N.financing.unpublished_row.replace('{date}', longDate(s.presented_on))), s)}</td></tr>`);
    const maturity = pub.length && oneMaturity ? yl(pub[0].final_maturity) : '';
    const chartEnd = N.financing.chart_end && maturity ? `${T(N.financing.chart_end).replace('{maturity}', maturity)} ` : '';
    const financing = scen.length ? `${pub.length ? `<figure class="prj-fig"><div class="chart-box"><canvas id="prj-fin-c" role="img" aria-label="${esc(`Total debt service by year, ${yl(chartYears[0])} to ${yl(chartYears[chartYears.length - 1])}: the existing schedule as bars and each scenario as a line. ${pub.map((s) => `Scenario ${s.n}: ${s.years.map((y) => `${yl(y.y)} ${money(y.v)}`).join(', ')}`).join('. ')}. The values are in the tables on this page.`)}"></canvas></div>
        <ul class="trend-legend prj-legend">${pub.map((s, i) => `<li><i class="ln" style="border-top-color:${prjColors()[i % prjColors().length]}"></i>${esc(`Scenario ${s.n}: ${s.title}`)}</li>`).join('')}${D2 ? `<li><i class="sw" style="background:${CMP}"></i>${esc(P.debt_text?.title || '')}</li>` : ''}</ul>
        <figcaption class="draw-note">${chartEnd}${T(N.financing.caption)}${deck ? ` ${esc(deck.title)}${deck.note ? `: ${esc(deck.note)}` : ''}${deck.url ? ` <a href="${esc(deck.url)}" target="_blank" rel="noopener">The published copy</a>.` : ''}` : ''}</figcaption></figure>` : ''}
      ${N.financing.scroll_hint ? `<p class="prj-scroll-hint draw-note">${esc(N.financing.scroll_hint)}</p>` : ''}<div class="table-scroll"><table class="table prj-t prj-scen" aria-label="${esc(N.financing.title)}">
        <thead><tr><th scope="col">Scenario</th><th scope="col" class="num">Estimated total cost</th><th scope="col" class="num">Financings</th><th scope="col" class="num">Phase-in years</th><th scope="col" class="num">Level payments</th>${showMaturity ? '<th scope="col" class="num">Final maturity</th>' : ''}<th scope="col">Restructuring</th><th scope="col">Capitalized interest</th><th scope="col">Use of reserves</th>${showFinanced ? '<th scope="col" class="num">Total financed</th>' : ''}</tr></thead>
        <tbody>${scen.map(scenRow).join('')}</tbody></table></div>
      ${note(N.financing.note)}${constant}${note(N.financing.cost_note)}${note(N.financing.preferences)}` : '';

    // The equivalents: each published scenario year from the budget year on, in that year's terms. Computed here and
    // labelled calculated; the inputs link to their pages. Never a tax estimate: the words come from projects.yaml.
    let equiv = '';
    if (E && pub.length) {
      const mill = E.tax_line.v / E.rate.v;
      const fund = fn(primFund());
      const rowsE = [];
      // One row per scenario for the summary: its first year and the year its payments level off, each as the change
      // from the actual year and that change per $100,000 of assessed value (the full grid is in the fold below).
      const sumRows = [];
      const cell = (y, base) => { const ch = y.v - base.v; return `${calcLink(money(ch))}<span class="cap-paid-note">${calcLink(`$${((ch / mill) * 100).toFixed(2)}`)} per $100,000</span>`; };
      for (const s of pub) {
        const base = s.years.find((y) => y.basis === 'actual');
        if (!base) continue;
        const ys = s.years.filter((y) => y.y >= E.year);
        rowsE.push(`<tr class="cap-dept"><th colspan="6" scope="colgroup">${esc(`Scenario ${s.n}`)}</th></tr>`);
        for (const y of ys) {
          const ch = y.v - base.v, mills = ch / mill;
          rowsE.push(`<tr><th scope="row">${yl(y.y)}</th><td class="num">${prjSrc(P, money(y.v), y)}</td><td class="num">${calcLink(money(ch))}</td>
            <td class="num">${calcLink(fmtPct((ch / E.spending.v) * 100))}</td><td class="num">${calcLink(mills.toFixed(4))}</td><td class="num">${calcLink(`$${(mills * 100).toFixed(2)}`)}</td></tr>`); // the site's own arithmetic: each links to what calculated means
        }
        const first = ys[0], lvl = ys.find((y) => y.y === s.level_from) || null;
        if (first) sumRows.push(`<tr><th scope="row">${esc(`Scenario ${s.n}`)}</th><td class="num">${cell(first, base)}</td>
          <td class="num">${lvl ? `${yl(lvl.y)}: ${cell(lvl, base)}` : '–'}</td></tr>`);
      }
      const base0 = pub[0].years.find((y) => y.basis === 'actual');
      const nYears = rowsE.filter((r) => !r.startsWith('<tr class="cap-dept"')).length;
      equiv = `<div class="table-scroll"><table class="table prj-t prj-eqs" aria-label="${esc(N.equivalents.heading)}"><caption class="prj-cap">${esc(N.equivalents.heading)}</caption>
          <thead><tr><th scope="col">Scenario</th><th scope="col" class="num">${calcHead(`Change in ${yl(E.year)}`)}</th><th scope="col" class="num">${calcHead(N.equivalents.level_head || 'When payments level off')}</th></tr></thead>
          <tbody>${sumRows.join('')}</tbody></table></div>
        ${note(N.equivalents.note)}
        ${N.equivalents.summary_note ? `<p class="panel-note">${T(N.equivalents.summary_note).replace('{base_year}', yl(base0.y)).replace('{base}', prjSrc(P, money(base0.v), base0))}</p>` : ''}
        <details class="values"><summary>${esc((N.equivalents.fold || 'Show all {n} years').replace('{n}', nYears))}</summary>
        <div class="table-scroll"><table class="table prj-t prj-eq" aria-label="${esc(N.equivalents.heading)}">
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">Total debt service</th><th scope="col" class="num">${calcHead(`Change from ${yl(base0.y)}`)}</th>
            <th scope="col" class="num">${calcHead(`Share of ${yl(E.year)} ${fund} spending`)}</th><th scope="col" class="num">${calcHead('Mill equivalent')}</th><th scope="col" class="num">${calcHead('Per $100,000 of assessed value')}</th></tr></thead>
          <tbody>${rowsE.join('')}</tbody></table></div>
        <p class="draw-note">Share: the change divided by ${esc(fund)} spending in the ${yl(E.year)} budget, ${prjSrc(P, money(E.spending.v), E.spending)} (${esc(E.spending.label)}). Mill equivalent: the change divided by ${calcLink(money(mill))} ${CALC_TAG}. That is what one mill raised in ${yl(E.year)} (the budget's ${prjSrc(P, money(E.tax_line.v), E.tax_line)} ${esc(E.tax_line.label)} line at ${prjSrc(P, `${E.rate.v} ${esc(E.rate.unit)}`, E.rate)}). Per $100,000 of assessed value: the mill equivalent times 100.</p></details>`;
    }

    const unpublished = `<ul class="prj-list">${p.not_published.map((x) => `<li>${T(x)}</li>`).join('')}</ul>${p.closing ? `<p class="panel-note">${T(p.closing)}</p>` : ''}
      <details class="values prj-docs-fold"><summary>${esc((N.unpublished.docs_fold || 'The {n} documents on this page').replace('{n}', P.docs.length))}</summary>
      <ul class="prj-list prj-docs">${P.docs.map((d, i) => `<li>${prjSrc(P, esc(d.title), { d: i, p: 1 }, ' cite prj-c')}${d.url ? ` (<a href="${esc(d.url)}" target="_blank" rel="noopener">published here</a>)` : ''}${d.note ? `. ${esc(d.note)}` : ''}</li>`).join('')}</ul></details>`;

    // Section order: what it is, what has been decided, what it costs, the debt the County already carries, the options
    // for borrowing, then the budget year against those options (it names the scenarios, so they come first).
    const html = `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(p.title)}</h1>
        <p class="lede-sm">${T(p.description)}</p><p class="lede-sm prj-status">${T(p.status)}</p></header>
      ${panel('glance', N.glance.title, glance)}
      ${p.milestones.length ? panel('decisions', N.decisions.title, decisions) : ''}
      ${p.estimates.length ? panel('estimates', N.estimates.title, estimates) : ''}
      ${D2 ? panel('debt', P.debt_text?.title || '', debt) : ''}
      ${scen.length ? panel('financing', N.financing.title, financing) : ''}
      ${sideRows.length || p.budget_lines.length ? panel('budget', N.budget.title, budget) : ''}
      ${equiv ? panel('equivalents', N.equivalents.title, equiv) : ''}
      ${panel('unpublished', N.unpublished.title, unpublished)}`;
    return { html, after: () => drawProject(P, D2, pub, chartYears) };
  }
  function drawProject(P, D2, pub, chartYears) {
    if (!window.Chart) return;
    const th = chartTheme();
    let tickFmt = null, tickSource = null;
    const tickText = (n, ticks) => { if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); } return tickFmt(n); };
    const scales = { x: { ticks: { color: INK }, grid: { display: false } }, y: { beginAtZero: true, ticks: { color: th.tick, callback: (n, j, ticks) => tickText(n, ticks) }, grid: { color: th.grid } } };
    const anim = reduceMotion() ? false : { duration: 300 };
    const dc = $('prj-debt-c');
    if (dc && D2) {
      charts.push(new Chart(dc, { type: 'bar',
        data: { labels: D2.years.map((y) => yl(y.y)), datasets: [{ label: P.debt_text?.title || '', data: D2.years.map((y) => y.v), backgroundColor: CMP, borderWidth: 0, borderRadius: 0 }] },
        options: { responsive: true, maintainAspectRatio: false, animation: anim,
          plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => money(c.raw) } } }, scales } }));
    }
    const fc = $('prj-fin-c');
    if (fc && pub.length) {
      const colors = prjColors();
      const bars = D2 ? chartYears.map((y) => D2.years.find((x) => x.y === y)?.v ?? null) : [];
      const sets = pub.map((s, i) => ({ type: 'line', label: `Scenario ${s.n}: ${s.title}`, data: chartYears.map((y) => s.years.find((x) => x.y === y)?.v ?? null),
        borderColor: colors[i % colors.length], backgroundColor: colors[i % colors.length], borderWidth: 2, tension: 0, spanGaps: false, pointRadius: 3, pointHoverRadius: 5, pointHitRadius: 8, order: 0 }));
      if (D2) sets.push({ type: 'bar', label: P.debt_text?.title || '', data: bars, backgroundColor: CMP, borderWidth: 0, borderRadius: 0, order: 1 });
      charts.push(new Chart(fc, { type: 'bar', data: { labels: chartYears.map(yl), datasets: sets },
        options: { responsive: true, maintainAspectRatio: false, animation: anim,
          plugins: { legend: { display: false }, // the legend is the list above the chart: it wraps on a phone
            tooltip: { ...th.tip, callbacks: { label: (c) => `${c.dataset.label}: ${money(c.raw)}` } } }, scales } }));
    }
  }

  /* ---------- Budget Projection (/<route>/budget-projection) ----------
     This site's five-year model of the primary fund, from projection.json (scripts/build_projections.py): the newest
     budget carried forward at forecast prices, the property tax on assessed value growing as it has, other income on its
     own history, and (where content/projection.yaml names one) a debt scenario. The page computes no model figure (only the show-the-work fold's department subtotals); every model
     column carries a "model" tag (modelHead) and every input links to its page or its published source. Its years are never budget
     years: no other page reads the file. In the header above the budget calendar (manifest `projection.nav`). */
  let PJN;                                     // data_path -> projection.json (null: none)
  const PJN_CACHE = new Map();
  const modelHead = (label) => `${esc(label)}<span class="calc-tag calc-head">model</span>`;
  async function projectionPage() {
    if (!PJN_CACHE.has(CFG.data_path)) {
      PJN_CACHE.set(CFG.data_path, await fetch(`${CFG.data_path}projection.json`, { cache: 'no-cache' }).then((x) => (x.ok ? x.json() : null)).catch(() => null));
    }
    PJN = PJN_CACHE.get(CFG.data_path);
    const P = PJN;
    if (!P) return notFound('Page');
    document.title = pageTitle(P.title);
    const X = P.text, B = P.base, ys = P.years, rows = P.projection;
    const out = (url, text) => `<a href="${esc(url)}" target="_blank" rel="noopener">${text}</a>`;
    const pct = (x, d = 2) => `${x < 0 ? MINUS : ''}${Math.abs(x * 100).toFixed(d)}%`;
    const pctS = (x, d = 2) => `${x < 0 ? MINUS : '+'}${Math.abs(x * 100).toFixed(d)}%`;
    const start = P.starting_balance;
    // A base-year figure a document prints: link the page it is printed on. A sum of printed lines keeps the house
    // "calculated" link (calcLink), which is what that link means.
    const bs = (k, text) => (B.printed && B.printed[k] ? prjSrc(P, text, B.printed[k]) : calcLink(text));
    const slots = {
      first: yl(ys[0]), last: yl(ys[ys.length - 1]), base: yl(P.base_year), stage: P.stage || '',
      spending: prjSrc(P, money(Math.abs(B.printed.expenditures.v)), B.printed.expenditures),
      recurring: calcLink(money(B.recurring)), gap: calcLink(money(B.gap)),
      financing: bs('financing', money(B.financing)), charges: bs('charges', money(B.charges || 0)),
      draw: calcLink(money(B.draw)), reserve: esc(CFG.reserve_name || 'fund balance'),
      balance: prjSrc(P, money(start.v), start), runs_out: P.runs_out ? yl(P.runs_out) : '',
      rate: prjSrc(P, String(P.rate.mills), P.rate),
      scenario: P.debt ? String(P.debt.use.n) : '', scenario_title: P.debt ? esc(P.debt.use.title) : '',
      act1_year: P.act1 ? yl(P.act1.year) : '', act1: P.act1 ? out(P.act1.source_url, `${P.act1.index_pct.toFixed(1)}%`) : '',
      r_year: P.reassess ? yl(P.reassess.year) : '', r_prev: P.reassess ? yl(P.reassess.prev) : '',
      r_rate: P.reassess ? String(P.reassess.rate) : '', r_rate_prev: P.reassess ? String(P.reassess.rate_prev) : '',
      r_av_now: P.reassess ? money(P.reassess.av_now) : '', r_av_pct: P.reassess ? pct(P.reassess.av_pct) : '',
      r_levy: P.reassess ? money(P.reassess.levy) : '',
      r_levy_prev: P.reassess ? money(P.reassess.levy_prev) : '',
      r_growth: P.reassess ? money(P.reassess.growth) : '',
      r_av_factor: P.reassess ? money(100000 * (P.reassess.av_now / P.reassess.av_prev)) : '',
    };
    const fill = (t) => esc(t || '').replace(/\{(\w+)\}/g, (m, k) => (k in slots ? slots[k] : m));
    const panel = (id, title, body) => `<section class="panel" id="sec-pjn-${id}" tabindex="-1" aria-labelledby="pjn-${id}-t">
        <h2 class="panel-title" id="pjn-${id}-t">${esc(title)}</h2>${body}</section>`;
    const note = (h) => `<p class="panel-note">${h}</p>`;
    const showBal = start.v > 0;
    // The government's own forecast, where it presented one at a meeting: the lede's sentence that it prints no
    // multi-year projection of its own is qualified by a link to that moment, and only once the moment is checked (the
    // file holds it). `forecast_ref`, `forecast_note` and `forecast_link` are the content file's own words; with no
    // moment, no `features.meeting_refs` or no keys, the lede stands as written.
    let forecast = '';
    if (X.forecast_ref && X.forecast_note && X.forecast_link && has('meeting_refs')) {
      await loadMeetings();
      if (mtRef(X.forecast_ref)) forecast = `<p class="lede-sm prj-status">${esc(X.forecast_note)} ${mtLink(esc(X.forecast_link), X.forecast_ref)}.</p>`;
    }

    // Where it starts: the newest budget's printed totals and the gap the model carries forward.
    const balText = start.v <= 0 ? X.balance_none : P.runs_out ? X.balance : X.balance_lasts;
    const startP = `${note(fill(X.base))}${note(fill(balText))}`;

    // The five years: spending, income by kind, shortfall and the balance after each year's draw.
    const chartLabel = `General Fund income and spending, budget ${yl(P.history[0].y)} to ${yl(P.base_year)} and this site's model ${yl(ys[0])} to ${yl(ys[ys.length - 1])}. ${rows.map((r) => `${yl(r.y)}: spending ${money(r.spending)}, income ${money(r.prop + r.other + r.interest + (r.charge || 0))}`).join('; ')}.`;
    const hasChg = !!B.charges;
    // A past year's line the shown book leaves out, added from the book that prints it: say so under the chart.
    const histNotes = (P.history_lines || []).map((h) => ` ${esc(h.note).replace(/\{(year|value)\}/g, (m, k) => (k === 'year' ? esc(yl(h.y)) : prjSrc(P, money(h.v), h)))}`).join('');
    const table = `<figure class="prj-fig"><ul class="trend-legend prj-legend"><li><i class="ln" style="border-top-color:${PALETTE[5] || CMP}"></i>Spending</li><li><i class="ln" style="border-top-color:${SEL}"></i>Recurring income</li><li><i class="ln dashed pjn-dash"></i>After ${esc(yl(P.base_year))}: this site's model</li></ul>
        <div class="chart-box"><canvas id="pjn-c" role="img" aria-label="${esc(chartLabel)}"></canvas></div><p class="trend-axis" id="pjn-axis"></p>
        <figcaption class="draw-note">Budget years are each year's budget, ${esc(fn(primFund()))} only, without transfers or borrowing. The table below starts at the ${esc(yl(P.base_year))} budget; each earlier year's budget is on that year's Overview.${histNotes}</figcaption></figure>
      <div class="table-scroll"><table class="table prj-t pjn-t" aria-label="The next five years">
        <thead><tr><th scope="col">Year</th><th scope="col" class="num">${modelHead('Spending')}</th><th scope="col" class="num">${modelHead('Property tax')}</th><th scope="col" class="num">${modelHead('Other income')}</th><th scope="col" class="num">${P.interest_balance ? modelHead('Interest') : 'Interest'}</th>${hasChg ? `<th scope="col" class="num">${modelHead('From other funds')}</th>` : ''}<th scope="col" class="num">${modelHead('Shortfall')}</th>${showBal ? `<th scope="col" class="num">${modelHead(`${CFG.reserve_name || 'Balance'} after the draw`)}</th>` : ''}</tr></thead>
        <tbody><tr class="pjn-base"><th scope="row">${esc(yl(P.base_year))}${P.stage ? ' proposed' : ' budget'}</th><td class="num">${prjSrc(P, money(B.spending), B.printed.expenditures)}${B.debt ? `<span class="cap-paid-note">debt ${bs('debt', money(B.debt))}</span>` : ''}</td><td class="num">${bs('property_tax', money(B.property_tax))}</td><td class="num">${calcLink(money(B.other))}</td><td class="num">${bs('interest', money(B.interest))}</td>${hasChg ? `<td class="num">${bs('charges', money(B.charges))}</td>` : ''}<td class="num">${calcLink(money(B.gap))}</td>${showBal ? `<td class="num">${prjSrc(P, money(start.v), start)}</td>` : ''}</tr>
        ${rows.map((r) => `<tr><th scope="row">${esc(yl(r.y))}</th><td class="num">${money(r.spending)}${r.debt ? `<span class="cap-paid-note">debt ${money(r.debt)}</span>` : ''}</td><td class="num">${money(r.prop)}</td><td class="num">${money(r.other)}</td><td class="num">${money(r.interest)}</td>${hasChg ? `<td class="num">${money(r.charge)}</td>` : ''}<td class="num">${money(r.shortfall)}</td>${showBal ? `<td class="num${r.balance < 0 ? ' neg' : ''}">${money(r.balance)}</td>` : ''}</tr>`).join('')}</tbody></table></div>`;

    // Show the work: each model line year by year with the rule that moves it, then the base budget's own lines behind
    // each starting figure, every one linked to its page (projection.json `parts`: positions in budget.json's series).
    const work = projectionWork(P, { bs, pctS, pct });
    // Interest earned on pooled cash falls as the fund's balance is spent: say so where the numbers are.
    const IB = P.interest_balance, lastR = rows[rows.length - 1];
    const interestNote = IB ? `<p class="pjn-callout"><strong>Interest falls as the balance is spent.</strong> Interest earnings go from ${bs('interest', money(B.interest))} in ${esc(yl(P.base_year))} to ${money(lastR.interest)} in ${esc(yl(lastR.y))} in this model. That is because part of the cash they are earned on is the ${esc(fn(primFund()))} balance the shortfalls draw down. The rate is this site's estimate worked back from the ${esc(yl(P.base_year))} budget, not a published one. How the projection is made explains it.</p>` : '';

    // Where the money would come from: the rate rise that closes each year's shortfall from the property tax alone.
    const rateCols = P.rate_shown;
    const tax = `<div class="table-scroll"><table class="table prj-t pjn-t" aria-label="Rate rise to close each year's shortfall">
        <thead><tr><th scope="col">Year</th><th scope="col" class="num">${modelHead('Shortfall')}</th><th scope="col" class="num">${modelHead('Rate rise to close it')}</th>${rateCols ? `<th scope="col" class="num">${modelHead('Rate, in mills')}</th><th scope="col" class="num">${modelHead('Added tax per $100,000')}</th>` : ''}</tr></thead>
        <tbody>${rows.map((r) => `<tr><th scope="row">${esc(yl(r.y))}</th><td class="num">${money(r.shortfall)}</td><td class="num">${pctS(r.rise)}${P.act1 && r.y === P.act1.year && r.rise * 100 > P.act1.index_pct ? `<span class="cap-paid-note">above the ${esc(P.act1.index_pct.toFixed(1))}% index</span>` : ''}</td>${rateCols ? `<td class="num">${r.mills.toFixed(4)}</td><td class="num">$${r.per_100k.toFixed(2)}</td>` : ''}</tr>`).join('')}</tbody></table></div>
      ${note(fill(X.tax))}${note(fill(X.per_value))}${P.reassess && X.reassessment ? note(fill(X.reassessment)) : ''}`;

    // The debt the projection carries, beside the other published options.
    let debt = '';
    if (P.debt) {
      const S = [P.debt.use, ...P.debt.compare];
      debt += `<div class="table-scroll"><table class="table prj-t pjn-t" aria-label="Debt service by option">
        <thead><tr><th scope="col">Year</th>${S.map((s, i) => `<th scope="col" class="num">Option ${s.n}${i === 0 ? '<span class="cap-paid-note">in the projection</span>' : '<span class="cap-paid-note">not modelled</span>'}</th>`).join('')}</tr></thead>
        <tbody>${ys.map((y, k) => `<tr><th scope="row">${esc(yl(y))}</th>${S.map((s) => `<td class="num">${prjSrc(P, money(s.years[k].v), s.years[k])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
    }
    debt += note(fill(X.debt));

    // How it is made: each assumption with the figures it rests on.
    const av = P.assessed_value, og = P.other_growth, inf = P.inflation, cg = P.charge_growth;
    const infList = andList(inf.map((x) => `${(x.pct * 100).toFixed(2)}% in ${yl(x.y)}`));
    const fcSrc = inf[0];
    const method = `<ul class="prj-list">
        <li>Spending other than debt starts at the ${esc(yl(P.base_year))} budget. It rises by forecast inflation: ${esc(infList)}. The forecast is from ${out(fcSrc.url, 'Federal Reserve Bank of Philadelphia, Survey of Professional Forecasters')}, published ${esc(longDate(fcSrc.released))}${inf.some((x) => x.basis === 'ten_year_average') ? `. After ${esc(yl(inf.filter((x) => x.basis !== 'ten_year_average').slice(-1)[0]?.y ?? ys[0]))} the survey prints only its ten-year average. That average is used for each later year` : ''}.</li>
        <li>${P.debt ? `Debt service follows option ${P.debt.use.n} above. It replaces the budget's own debt-service lines.` : 'Debt service is inside spending and grows with it.'}</li>
        <li>Property tax stays at today's rate. It grows at the rate taxable assessed value grew: ${calcLink(pct(av.growth, 3))} a year on average. The yearly changes used are ${av.steps.map(([a, c]) => `${yl(a)} to ${yl(c)}`).join(', ')}${av.years.some((v) => v.reassessment) ? '. The reassessment year is not counted' : ''}.</li>
        <li>Other income is everything except the property tax${cg ? ', interest and charges paid by other funds' : ' and interest'}. It grew ${calcLink(pctS(og.nominal))} a year on average over the ${og.n} yearly changes from ${esc(yl(og.first - 1))} to ${esc(yl(og.last))}. The projection keeps that rate whatever prices do. How firm is this? shows the result if it instead kept its past gap to prices. Interest earnings stay at the ${esc(yl(P.base_year))} budget's ${bs('interest', money(B.interest))}.</li>
        ${cg ? `<li>Charges the ${esc(fn(primFund()))} receives from the government's other funds are counted as its income, as the rest of this site counts them. They grew ${calcLink(pctS(cg.nominal))} a year on average over the ${cg.n} yearly changes from ${esc(yl(cg.first - 1))} to ${esc(yl(cg.last))}, and the projection keeps that rate.</li>` : ''}
        ${IB ? `<li>Interest is earned on cash pooled from most of the government's funds and booked to the ${esc(fn(primFund()))} (${prjSrc(P, 'audited report', IB.note)}). On ${esc(longDate(IB.as_of))}, the ${esc(fn(primFund()))} held ${prjSrc(P, money(IB.fund_cash.v), IB.fund_cash)} of the ${prjSrc(P, money(IB.pooled_cash.v), IB.pooled_cash)} in pooled operating cash, ${calcLink(pct(IB.share))}. Worked back from the ${esc(yl(P.base_year))} budget: ${bs('interest', money(B.interest))} of interest on a beginning balance of ${prjSrc(P, money(IB.begin.v), IB.begin)}. With that share, that works out to ${calcLink(pct(IB.rate))} a year on all the pooled cash. The projection keeps that rate and the other funds' cash. It moves the ${esc(fn(primFund()))}'s part with its balance at the start of each year. That part stops at zero once the balance is gone. How firm is this? shows interest held at the budget's amount, and interest following the ${esc(fn(primFund()))} balance alone.</li>` : ''}
        <li>Transfers, borrowing and draws on the ${esc(CFG.reserve_name || 'fund balance')} are not counted as income in any projected year.</li></ul>
      <details class="values"><summary>The figures behind these</summary>
        <div class="table-scroll"><table class="table prj-t" aria-label="Taxable assessed value"><caption class="prj-cap">Taxable assessed value, as printed</caption>
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">Assessed value</th></tr></thead>
          <tbody>${av.years.map((v) => `<tr><th scope="row">${esc(yl(v.y))}${v.reassessment ? '<span class="cap-paid-note">reassessment: not counted</span>' : ''}</th><td class="num">${prjSrc(P, money(v.v), v)}</td></tr>`).join('')}</tbody></table></div>
        <div class="table-scroll"><table class="table prj-t" aria-label="Other income growth"><caption class="prj-cap">Other recurring income, year to year</caption>
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">${modelHead('Budget change')}</th><th scope="col" class="num">Consumer prices</th><th scope="col" class="num">${modelHead('After inflation')}</th></tr></thead>
          <tbody>${og.years.map((r) => `<tr><th scope="row">${esc(yl(r.y))}</th><td class="num">${pctS(r.nominal)}</td><td class="num">${r.cpi == null ? '–' : `${pctS(r.cpi)}${r.cpi_months < 12 ? `<span class="cap-paid-note">${r.cpi_months} months</span>` : ''}`}</td><td class="num">${r.real == null ? '–' : pctS(r.real)}</td></tr>`).join('')}</tbody></table></div>
        ${cg ? `<div class="table-scroll"><table class="table prj-t" aria-label="Charges from other funds, year to year"><caption class="prj-cap">Charges paid by other funds, year to year</caption>
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">${modelHead('Budget change')}</th></tr></thead>
          <tbody>${cg.years.map((r) => `<tr><th scope="row">${esc(yl(r.y))}</th><td class="num">${pctS(r.nominal)}</td></tr>`).join('')}</tbody></table></div>` : ''}
        <p class="draw-note">The projection uses the budget change. The change after inflation is used in one row of the next section and nowhere else. Consumer prices: the annual average of the ${P.cpi.url ? out(P.cpi.url, esc(P.cpi.series)) : esc(P.cpi.series)}. In a year the Bureau did not publish every month, the figure is the average of the months it did.</p>
      </details>`;

    // How firm: one assumption changed at a time.
    const firm = `<div class="table-scroll"><table class="table prj-t pjn-t" aria-label="How firm is this?">
        <thead><tr><th scope="col">Assumption changed</th><th scope="col" class="num">${modelHead(`Shortfall, ${yl(ys[0])}`)}</th><th scope="col" class="num">${modelHead(`Shortfall, ${yl(ys[ys.length - 1])}`)}</th></tr></thead>
        <tbody><tr class="pjn-base"><th scope="row">None: the projection above</th><td class="num">${money(rows[0].shortfall)}<span class="cap-paid-note">${pctS(rows[0].rise, 1)} rate</span></td><td class="num">${money(rows[rows.length - 1].shortfall)}<span class="cap-paid-note">${pctS(rows[rows.length - 1].rise, 1)} rate</span></td></tr>
        ${P.sensitivity.map((s) => `<tr><th scope="row">${esc(s.label)}</th><td class="num">${money(s.first.shortfall)}<span class="cap-paid-note">${pctS(s.first.rise, 1)} rate</span></td><td class="num">${money(s.last.shortfall)}<span class="cap-paid-note">${pctS(s.last.rise, 1)} rate</span></td></tr>`).join('')}</tbody></table></div>`;

    const limits = `<ul class="prj-list">${X.limits.map((x) => `<li>${esc(x)}</li>`).join('')}</ul>
      <details class="values prj-docs-fold"><summary>The ${P.docs.length} documents on this page</summary>
      <ul class="prj-list prj-docs">${P.docs.map((d, i) => `<li>${prjSrc(P, esc(d.title), { d: i, p: 1 }, ' cite prj-c')}${d.url ? ` (${out(d.url, 'published here')})` : ''}${d.note ? `. ${esc(d.note)}` : ''}</li>`).join('')}</ul></details>`;

    const html = `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(P.title)}</h1>
        <p class="lede-sm">${fill(X.lede)}</p>${forecast}${P.stage && X.stage_note ? `<p class="lede-sm prj-status">${fill(X.stage_note)}</p>` : ''}</header>
      ${panel('start', 'Where it starts', startP)}
      ${panel('next', 'The next five years', table + interestNote + work)}
      ${panel('tax', 'If the tax closed the gap', tax)}
      ${panel('debt', P.debt ? 'The prison debt in the projection' : 'Debt in the projection', debt)}
      ${panel('method', 'How the projection is made', method)}
      ${panel('firm', 'How firm is this?', `${note('Each row changes one assumption and leaves the rest as above.')}${firm}`)}
      ${panel('limits', 'What this does not do', limits)}`;
    return { html, after: () => { drawProjection(P); tableScrollHints(); } };
  }
  /* The Budget Projection's "show the work" fold: the arithmetic line by line, then the budget lines it starts from. */
  function projectionWork(P, { bs, pctS, pct }) {
    const B = P.base, R = P.projection, ys = P.years, k = P.parts && P.parts.key;
    if (!k || !series(k)) return '';
    const all = rows(k);
    const G = P.parts.groups;
    const sum = (g) => ({ spend: B.spending - B.debt, debt: B.debt, prop: B.property_tax, other: B.other, interest: B.interest, charge: B.charges || 0, fin: B.financing }[g]);
    const og = P.other_growth, cg = P.charge_growth, av = P.assessed_value;
    const head = `<tr><th scope="col">Line</th><th scope="col">How it moves</th><th scope="col" class="num">${esc(yl(P.base_year))}</th>${ys.map((y) => `<th scope="col" class="num">${modelHead(yl(y))}</th>`).join('')}</tr>`;
    const line = (name, rule, base, vals, cls = '') => `<tr${cls ? ` class="${cls}"` : ''}><th scope="row">${name}</th><td>${rule}</td><td class="num">${base}</td>${vals.map((v) => `<td class="num">${money(v)}</td>`).join('')}</tr>`;
    const spendNd = R.map((r) => r.spending - r.debt);
    const inc = R.map((r) => r.prop + r.other + r.interest + (r.charge || 0));
    const steps = [
      B.debt ? line('Spending other than debt', 'Rises by forecast inflation each year', calcLink(money(B.spending - B.debt)), spendNd) : '',
      B.debt ? line('Debt service', P.debt ? `Option ${P.debt.use.n}'s totals` : 'Grows with spending', bs('debt', money(B.debt)), R.map((r) => r.debt)) : '',
      B.debt ? line('Spending', 'The two lines above', prjSrc(P, money(B.spending), B.printed.expenditures), R.map((r) => r.spending), 'pjn-sum')
        : line('Spending', 'Rises by forecast inflation each year; debt service is inside it', prjSrc(P, money(B.spending), B.printed.expenditures), R.map((r) => r.spending), 'pjn-sum'),
      line('Property tax', `${calcLink(pctS(av.growth, 3))} a year, as assessed value grew`, bs('property_tax', money(B.property_tax)), R.map((r) => r.prop)),
      line('Other income', `${calcLink(pctS(og.nominal))} a year, its own history`, calcLink(money(B.other)), R.map((r) => r.other)),
      line('Interest', P.interest_balance ? `${calcLink(pct(P.interest_balance.rate))} on pooled cash; the ${esc(fn(primFund()))}'s ${calcLink(pct(P.interest_balance.share))} moves with its balance` : 'Held', bs('interest', money(B.interest)), R.map((r) => r.interest)),
      cg ? line('From other funds', `${calcLink(pctS(cg.nominal))} a year, its own history`, bs('charges', money(B.charges)), R.map((r) => r.charge)) : '',
      line('Recurring income', 'The lines above', calcLink(money(B.recurring)), inc, 'pjn-sum'),
      line('Shortfall', 'Spending less recurring income', calcLink(money(B.gap)), R.map((r) => r.shortfall), 'pjn-sum'),
    ].join('');
    const lineRow = (r) => `<tr><th scope="row">${esc(r.name)} <span class="pjn-code">${esc(r.code)}</span></th><td class="num">${src(money(r.v), k, r.d, r.p)}</td></tr>`;
    const list = (idx) => idx.map((i) => all[i]).sort((a, b) => b.v - a.v);
    const fold = (title, body) => `<details class="values pjn-lines"><summary>${title}</summary>${body}</details>`;
    const table = (label, body) => `<div class="table-scroll"><table class="table prj-t" aria-label="${esc(label)}"><thead><tr><th scope="col">Budget line</th><th scope="col" class="num">${esc(yl(P.base_year))}</th></tr></thead><tbody>${body}</tbody></table></div>`;
    const group = (g, name, note) => {
      const idx = G[g] || [];
      if (!idx.length) return '';
      return fold(`${esc(name)}: ${idx.length} line${idx.length === 1 ? '' : 's'}, ${money(sum(g))}${note ? ` <span class="pjn-fold-note">${esc(note)}</span>` : ''}`,
        table(name, list(idx).map(lineRow).join('')));
    };
    // Spending by department, each opening its own lines.
    const byDept = new Map();
    for (const i of G.spend || []) { const r = all[i]; if (!byDept.has(r.od)) byDept.set(r.od, []); byDept.get(r.od).push(i); }
    const depts = [...byDept.entries()].map(([d, idx]) => ({ d, idx, v: idx.reduce((s, i) => s + all[i].v, 0) })).sort((a, b) => b.v - a.v);
    const spendFold = (G.spend || []).length ? fold(`${B.debt ? 'Spending other than debt' : 'Spending'}: ${(G.spend || []).length} lines in ${depts.length} departments, ${money(sum('spend'))}`,
      depts.map((x) => fold(`${esc(O.departments[x.d] ? O.departments[x.d].name : '')}: ${x.idx.length} line${x.idx.length === 1 ? '' : 's'}, ${money(x.v)}`,
        table(O.departments[x.d] ? O.departments[x.d].name : '', list(x.idx).map(lineRow).join('')))).join('')) : '';
    return `<details class="values pjn-work"><summary>Show the work, line by line</summary>
      <p class="draw-note">Each line of the table above, year by year, with the rule that moves it. The ${esc(yl(P.base_year))} column is the budget; the years after it are this site's model.</p>
      <div class="table-scroll"><table class="table prj-t pjn-t" aria-label="The projection, line by line">
        <thead>${head}</thead><tbody>${steps}</tbody></table></div>
      <p class="draw-note">The ${esc(yl(P.base_year))} budget lines behind each starting figure, largest first, each linked to its page:</p>
      ${spendFold}${group('debt', 'Debt service')}${group('prop', 'Property tax')}${group('other', 'Other income')}${group('interest', 'Interest')}${group('charge', 'From other funds')}${group('fin', 'Transfers in and borrowing', 'not carried into the projected years')}
    </details>`;
  }
  /* A table wider than its box says so — on a phone a table loses its columns off the right edge and nothing told the
     reader to swipe. Shown only while there is more to see, and gone once the reader reaches the end. onRoute runs it
     after every page is in #view; watchTableScrolls below runs it again for tables inserted later. A box inside a
     closed <details> is hinted while hidden and the ResizeObserver re-checks it when the disclosure opens. */
  function tableScrollHints() {
    document.querySelectorAll('#view .table-scroll').forEach((box) => {
      if (box.dataset.hinted) return;
      // A table that carries its own hint (the project pages' .prj-scroll-hint above it) is left alone.
      if (box.previousElementSibling?.classList?.contains('prj-scroll-hint')) return;
      box.dataset.hinted = '1';
      const hint = document.createElement('p');
      hint.className = 'scroll-hint';
      hint.textContent = 'Scroll sideways to see every column.';
      // A .table-scroll that is a flex item of .with-pie must not gain a sibling flex column: the hint goes after the
      // .with-pie container instead, where the row's layout does not shift.
      const pie = box.parentElement?.classList?.contains('with-pie') ? box.parentElement : null;
      (pie || box).after(hint);
      const sync = () => { hint.hidden = box.scrollWidth <= box.clientWidth + 2; };
      sync();
      if (window.ResizeObserver) new ResizeObserver(sync).observe(box);
      box.addEventListener('scroll', () => {
        if (box.scrollLeft + box.clientWidth >= box.scrollWidth - 4) hint.hidden = true;
      }, { passive: true });
    });
  }
  // Tables inserted after a page is drawn — an expanded history row, a re-rendered #re-table, a re-sorted list — get
  // their hint too. One MutationObserver on #view, debounced with a frame, covers every such insert without touching
  // each of them. It cannot loop on its own work: the hint it inserts is a mutation, but the next pass skips every
  // hinted box and changes nothing, so the chain ends; only childList is observed, so the hinted flag itself is quiet.
  let hintWatch = null, hintFrame = 0;
  function watchTableScrolls() {
    if (hintWatch || !window.MutationObserver) return;
    const view = $('view');
    if (!view) return;
    hintWatch = new MutationObserver(() => {
      if (hintFrame) return;
      hintFrame = requestAnimationFrame(() => { hintFrame = 0; tableScrollHints(); });
    });
    hintWatch.observe(view, { childList: true, subtree: true });
  }
  function drawProjection(P) {
    if (!window.Chart) return;
    const c = $('pjn-c');
    if (!c) return;
    const th = chartTheme();
    let tickFmt = null, tickSource = null;
    const tickText = (n, ticks) => { if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); } return tickFmt(n); };
    const H = P.history, R = P.projection;
    const labels = [...H.map((h) => yl(h.y)), ...R.map((r) => yl(r.y))];
    const cut = H.length - 1;   // the last budget year: the line is dashed after it
    const spend = [...H.map((h) => h.spend), ...R.map((r) => r.spending)];
    const income = [...H.map((h) => h.prop + h.other + h.interest + (h.charge || 0)), ...R.map((r) => r.prop + r.other + r.interest + (r.charge || 0))];
    const seg = { borderDash: (ctx) => (ctx.p0DataIndex >= cut ? [6, 4] : undefined) };
    const line = (label, data, color) => ({ label, data, borderColor: color, backgroundColor: color, borderWidth: 2, tension: 0, segment: seg,
      pointRadius: (ctx) => (ctx.dataIndex > cut ? 2 : 3), pointHoverRadius: 5, pointHitRadius: 8 });
    const ch = new Chart(c, { type: 'line', data: { labels, datasets: [line('Spending', spend, PALETTE[5] || CMP), line('Recurring income', income, SEL)] },
      options: { responsive: true, maintainAspectRatio: false, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (x) => `${x.dataset.label}${x.dataIndex > cut ? ' (model)' : ''}: ${money(x.raw)}` } } },
        scales: { x: { ticks: { color: INK }, grid: { display: false } }, y: { ticks: { color: th.tick, callback: (n, j, ticks) => tickText(n, ticks) }, grid: { color: th.grid } } } } });
    charts.push(ch);
    // A line shows movement, not size, so the axis says where it starts.
    const axisEl = $('pjn-axis'), min = ch.scales.y.min;
    if (axisEl) axisEl.textContent = min ? `The vertical axis starts at ${short(min)}, not zero.` : '';
  }

  /* ---------- Staff roles (/<route>/staff-roles) ----------
     A role-transparency page: every professional role a government reports to the state, with its people, its pay as a
     median and a range, and where the people work. It owns its file (roles.json, scripts/build_roles.py), fetched once per
     government and kept, and has no names, no person IDs and no per-person rows. Every figure links to the state's file for
     its year (roles.json `years[].url`), never to the budget books. The year is the site's Budget year; a year the state
     has not published shows the nearest year it has, and says so. The Overview links here from its Staff section, or draws
     a small one where the government has no staffing schedule. Text: content/*.md `roles_*` blocks. */
  const ROLES = new Map();                     // data_path -> roles.json, or null when the build wrote none
  async function loadRoles() {
    const p = CFG.data_path;
    if (!ROLES.has(p)) ROLES.set(p, await fetch(`${p}roles.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    return ROLES.get(p);
  }
  const rolesText = (k, slots = {}) => SENT(k).replace(/^\s*<p>([\s\S]*?)<\/p>\s*$/, '$1').replace(/\{\{(\w+)\}\}/g, (m, n) => (slots[n] != null ? slots[n] : ''));
  // The state's file for the Budget year on screen, or the nearest year it has (the newest earlier one; the oldest when none is earlier).
  function rolesPick(R) {
    const ys = R.years.map((y) => y.year).sort((a, b) => a - b);
    const use = ys.filter((y) => y <= S.y).pop() ?? ys[0];
    return { use, asked: S.y, row: R.years.find((y) => y.year === use) };
  }
  // A figure as a link to a state file (the year's individual file by default; `href` for the state's summary report).
  const rolesLink = (R, text, y, href = null) => {
    const to = href || R.years.find((x) => x.year === y)?.url;
    return to ? `<a class="src" href="${esc(to)}" target="_blank" rel="noopener" title="Open the state's file" aria-label="${esc(String(text))}: open the state's file for ${esc(yl(y))}">${text}</a>` : String(text);
  };
  const rolesRange = (d) => (d.salary_people ? (d.min === d.max ? money(d.min) : `${money(d.min)}–${money(d.max)}`) : '—');
  const rolesHref = () => eh(`staff-roles?y=${S.y}&m=${S.m}`);
  const rolesLinkHTML = () => (has('roles') ? `<p class="roles-link"><a href="${esc(rolesHref())}">${rolesText('roles_link')}</a></p>` : '');
  // The Overview's small Staff section where the government has no staffing schedule of its own to hang the link on.
  // Two collections, never one headcount: professional staff from the state's individual staff report and support staff
  // from its Public School Support Personnel file (roles.json `years[].support`). They carry their own snapshot dates and
  // counting rules, so the chart draws two lines and the ledger groups them under a subtotal each; the total of the two is
  // this site's own sum and says calculated. A year the state has not published falls back to the newest year it has and
  // says so (T.roles_not_yet); a year with no support block shows — for support and says why. Text: content/*.md `roles_*`.
  let rolesPts = [];                           // [{ y, prof, sup }] for the Overview's chart, filled by rolesStaffHTML()
  const rolesChg = (n, p) => (p == null ? '<span class="missing">—</span>' : `${n - p > 0 ? '+' : n - p < 0 ? '−' : ''}${fmtN(Math.abs(n - p))}`);
  // A content label as the plain words a chart tooltip and an aria-label need (no markup).
  const rolesPlain = (h) => String(h).replace(/<[^>]+>/g, '').trim();
  /* Two lines on one axis: professional staff (green, solid) and support staff (PALETTE[0], dashed), people on the state's
     fall snapshot dates, through the years roles.json covers. Same axis rules as trendChart(): a count axis, and the note
     under the chart when it does not start at zero. Animation off under reduced motion. */
  function rolesTrendChart(cv, pts, axisEl) {
    const th = chartTheme();
    const vals = pts.flatMap((p) => [p.prof, p.sup]).filter((v) => v != null && v > 0);
    let yMin = 0;
    if (vals.length) { const lo = Math.min(...vals) * 0.7, pow = 10 ** Math.floor(Math.log10(lo)); yMin = lo < 10 ? 0 : Math.floor(lo / pow) * pow; }
    if (axisEl) axisEl.textContent = yMin > 0 ? `The vertical axis starts at ${fmtN(yMin)} people, not zero.` : '';
    const line = (label, key, color, dash) => ({ label, data: pts.map((p) => p[key]), borderColor: color, backgroundColor: color, borderWidth: 2, borderDash: dash, tension: 0, spanGaps: true, pointRadius: 4, pointHoverRadius: 6, pointHitRadius: 12, pointBorderColor: color, pointBackgroundColor: color });
    return new Chart(cv, { type: 'line', data: { labels: pts.map((p) => yl(p.y)), datasets: [
      line(rolesPlain(rolesText('roles_staff_prof')), 'prof', SEL),
      line(rolesPlain(rolesText('roles_staff_sup')), 'sup', PALETTE[0], [6, 4]),
    ] },
      options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => `${c.dataset.label}: ${c.raw == null ? '—' : `${fmtN(c.raw)} people`}` } } },
        scales: { x: { offset: true, grid: { color: th.grid }, ticks: { color: INK } },
          y: { beginAtZero: yMin === 0, min: yMin || undefined, grid: { color: th.grid }, ticks: { color: th.tick, precision: 0, callback: (n) => fmtN(n) },
            title: { display: true, text: 'People', color: MUTED, font: { size: 12, weight: 600 } } } } } });
  }
  /* The Overview's staff ledger: Role/group | People | Change from the year before | Share of its group, in two groups
     (professional, support) with a subtotal each. Built here rather than by staffLedger(): that one's comparison and share
     columns encode the City's budgeted positions, so a second data source would silently invent a comparison. There is no
     combined total row: the professional and support files are separate state collections with their own counting rules, and
     this site does not add them into one headcount. Each row's share divides by its own group's subtotal (`r.den`). */
  function rolesStaffLedger(o) {
    const share = (n, den) => {
      if (n == null || !(den > 0)) return '';
      const p = (Math.max(0, n) / den) * 100;
      return `<span class="share-bar" aria-hidden="true"><i style="width:${p.toFixed(1)}%"></i></span><span class="share-n">${p > 0 && p < 0.1 ? '<0.1' : p.toFixed(1)}%</span>`;
    };
    const rowHTML = (cls, name, n, cell, change, den) => `<tr${cls}><th scope="row">${name}</th><td class="num">${cell}</td><td class="num">${change}</td><td class="num hide-sm share-cell">${share(n, den)}</td></tr>`;
    const body = o.groups.map((g) => `<tbody>
      ${g.rows.map((r) => `${rowHTML(' class="roles-grow"', `<button type="button" class="li-toggle roles-toggle" aria-expanded="false" aria-controls="${r.id}">${esc(r.label)}</button>`, r.n, r.cell, r.change, g.sub.n)}
        <tr class="li-hist roles-hist" id="${r.id}" hidden><td colspan="4">${r.hist}</td></tr>`).join('')}
      ${rowHTML(' class="roles-subtot"', `${esc(g.sub.label)} ${CALC_TAG}`, g.sub.n, g.sub.cell, g.sub.change, null)}
    </tbody>`).join('');
    return `<div class="table-scroll"><table class="table ledger roles-ledger" aria-label="${esc(o.aria)}">
      <thead><tr><th scope="col">Role/group</th><th scope="col" class="num">People</th><th scope="col" class="num">Change from year before</th><th scope="col" class="num hide-sm">${esc(o.shareHead)}</th></tr></thead>
      ${body}</table></div>`;
  }
  function rolesStaffHTML() {
    if (!has('roles') || has('staffing')) return '';
    const R = ROLES.get(CFG.data_path);
    rolesPts = [];
    let sentence = '', fallback = '', body = '';
    if (R && R.years.length) {
      const yrs = R.years.slice().sort((a, b) => a.year - b.year);
      const { use, asked, row } = rolesPick(R);
      const U = String(use), prev = yrs.filter((y) => y.year < use).pop() || null, sup = row.support || null;
      sentence = rolesText('roles_staff', { year: yl(row.year), date: longDate(row.snapshot), people: rolesLink(R, fmtN(row.people), row.year) });
      fallback = asked === use ? '' : `<p class="hint roles-fallback" role="status">${rolesText(asked > use ? 'roles_not_yet' : 'roles_too_early', { asked: yl(asked), shown: yl(use) })}</p>`;
      // The chart: every year roles.json covers, each series where its own file has a figure (support is null before its file starts).
      rolesPts = yrs.map((y) => ({ y: y.year, prof: y.people, sup: y.support ? y.support.people : null }));
      const miss = '<span class="missing" title="Not in that year\'s file">—</span>';
      const chart = `<h3 class="wc-h3">${rolesText('roles_staff_time')}</h3>
        <ul class="trend-legend" aria-hidden="true"><li><i class="ln" style="border-top-color:${SEL}"></i>${rolesText('roles_staff_prof')}</li><li><i class="ln dashed" style="border-top-color:${PALETTE[0]}"></i>${rolesText('roles_staff_sup')}</li></ul>
        <div class="chart-box short"><canvas id="roles-staff-chart" role="img" aria-label="${esc(`${rolesPlain(rolesText('roles_staff_time'))}, ${yl(yrs[0].year)} to ${yl(yrs[yrs.length - 1].year)}. Solid line: ${rolesPlain(rolesText('roles_staff_prof'))}. Dashed line: ${rolesPlain(rolesText('roles_staff_sup'))}. The table below has the values.`)}"></canvas></div>
        <p class="trend-axis" id="roles-staff-axis"></p>
        <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table" aria-label="${esc(`${rolesPlain(rolesText('roles_staff_time'))}, values`)}">
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">${rolesText('roles_staff_prof')}</th><th scope="col" class="num">${rolesText('roles_staff_sup')}</th></tr></thead>
          <tbody>${yrs.map((y) => `<tr${y.year === use ? ' class="roles-now"' : ''}><th scope="row">${yl(y.year)}</th><td class="num">${rolesLink(R, fmtN(y.people), y.year)}</td><td class="num">${y.support ? rolesLink(R, fmtN(y.support.people), y.year, y.support.url) : miss}</td></tr>`).join('')}</tbody></table></div></details>`;
      // Professional: the state's categories, each the sum of the roles it lists for the year, most people first (never by pay).
      const allCats = [...new Set(R.roles.map((r) => r.category))];
      const catN = (c, y) => R.roles.filter((r) => r.category === c).reduce((t, r) => t + (r.by_year[String(y)]?.people || 0), 0);
      const catHas = (c, y) => R.roles.some((r) => r.category === c && r.by_year[String(y)]);
      const cats = allCats.filter((c) => catHas(c, use)).sort((a, b) => catN(b, use) - catN(a, use) || a.localeCompare(b));
      const profRows = cats.map((c, i) => {
        const n = catN(c, use), id = `roles-g-${i}`, vals = yrs.map((y) => (catHas(c, y.year) ? catN(c, y.year) : null));
        const inRoles = R.roles.filter((r) => r.category === c && r.by_year[U]).sort((a, b) => b.by_year[U].people - a.by_year[U].people || a.role.localeCompare(b.role));
        const hist = `<div class="roles-fold"><h3 class="wc-h3">${esc(c)}, year by year</h3>
          <div class="table-scroll"><table class="table roles-sub" aria-label="${esc(`${c}, people by year`)}"><thead><tr><th scope="col">Year</th><th scope="col" class="num">People</th><th scope="col" class="num">Change</th></tr></thead><tbody>
            ${vals.map((v, j) => { const pv = j ? vals[j - 1] : null;
              return `<tr${yrs[j].year === use ? ' class="roles-now"' : ''}><th scope="row" class="roles-yr">${yl(yrs[j].year)}</th><td class="num">${v == null ? '<span class="missing">—</span>' : rolesLink(R, fmtN(v), yrs[j].year)}</td><td class="num">${v == null ? '' : rolesChg(v, pv)}</td></tr>`; }).join('')}
          </tbody></table></div>
          <h3 class="wc-h3">Roles in ${yl(use)}</h3>
          <div class="table-scroll"><table class="table roles-sub" aria-label="${esc(`${c}, roles in ${yl(use)}`)}"><thead><tr><th scope="col">Role</th><th scope="col" class="num">People</th></tr></thead><tbody>
            ${inRoles.map((r) => `<tr><th scope="row">${esc(r.role)}</th><td class="num">${rolesLink(R, fmtN(r.by_year[U].people), use)}</td></tr>`).join('')}
          </tbody></table></div></div>`;
        return { id, label: c, n, cell: rolesLink(R, fmtN(n), use), change: rolesChg(n, prev && catHas(c, prev.year) ? catN(c, prev.year) : null), hist };
      });
      // Support: the file's own groups. Its categories keep their names across the years, so each row folds out its five counts;
      // a year the support file does not cover reads —, and the rows still stand so the reader sees what is missing.
      const named = sup || yrs.filter((y) => y.support).pop()?.support || null;
      const supN = (name, y) => { const c = R.years.find((x) => x.year === y)?.support?.categories.find((x) => x.category === name); return c ? c.people : null; };
      const supRows = (named ? named.categories.slice() : []).sort((a, b) => (b.people || 0) - (a.people || 0) || a.category.localeCompare(b.category)).map((c, i) => {
        const id = `roles-su-${i}`, n = sup ? supN(c.category, use) : null, vals = yrs.map((y) => supN(c.category, y.year));
        const hist = `<div class="roles-fold"><h3 class="wc-h3">${esc(c.category)}, year by year</h3><div class="table-scroll"><table class="table roles-sub" aria-label="${esc(`${c.category}, people by year`)}"><thead><tr><th scope="col">Year</th><th scope="col" class="num">People</th><th scope="col" class="num">Change</th></tr></thead><tbody>
          ${vals.map((v, j) => { const pv = j ? vals[j - 1] : null;
            return `<tr${yrs[j].year === use ? ' class="roles-now"' : ''}><th scope="row" class="roles-yr">${yl(yrs[j].year)}</th><td class="num">${v == null ? '<span class="missing">—</span>' : rolesLink(R, fmtN(v), yrs[j].year, R.years.find((x) => x.year === yrs[j].year)?.support?.url)}</td><td class="num">${v == null ? '' : rolesChg(v, pv)}</td></tr>`; }).join('')}
        </tbody></table></div></div>`;
        return { id, label: c.category, n, cell: n == null ? '<span class="missing">—</span>' : rolesLink(R, fmtN(n), use, sup.url),
          change: n == null ? '<span class="missing">—</span>' : rolesChg(n, prev && prev.support ? supN(c.category, prev.year) : null), hist };
      });
      const profN = allCats.reduce((t, c) => t + (catHas(c, use) ? catN(c, use) : 0), 0);
      const prevN = prev ? allCats.reduce((t, c) => t + (catHas(c, prev.year) ? catN(c, prev.year) : 0), 0) : null;
      const supNall = sup ? sup.people : null;
      const ledger = rolesStaffLedger({
        aria: `${rolesPlain(rolesText('roles_staff_ledger'))}, ${yl(use)}`, shareHead: rolesPlain(rolesText('roles_staff_share')),
        groups: [
          { rows: profRows, sub: { label: rolesPlain(rolesText('roles_staff_prof_sub')), n: profN, cell: calcLink(fmtN(profN)), change: rolesChg(profN, prevN) } },
          { rows: supRows, sub: { label: rolesPlain(rolesText('roles_staff_sup_sub')), n: supNall, cell: supNall == null ? '<span class="missing">—</span>' : calcLink(fmtN(supNall)), change: supNall == null ? '<span class="missing">—</span>' : rolesChg(supNall, prev && prev.support ? prev.support.people : null) } },
        ],
      });
      body = `${chart}
        <div class="panel-note after">${rolesText('roles_staff_time_note')}</div>
        ${sentence ? `<p class="panel-note">${sentence}</p>` : ''}${fallback}
        <h3 class="wc-h3">${rolesText('roles_staff_ledger')}</h3>
        ${sup ? '' : `<p class="hint roles-fallback" role="status">${rolesText('roles_staff_support_absent', { year: yl(use) })}</p>`}
        <p class="hint li-hint">${rolesText('roles_staff_hint')}</p>
        ${ledger}
        <div class="panel-note after">${rolesText('roles_staff_notes')}</div>`;
    }
    return `<section class="panel" id="sec-staff" tabindex="-1" aria-labelledby="st-t"><h2 class="panel-title" id="st-t">Staff</h2>
      ${body}${rolesLinkHTML()}</section>`;
  }
  // After the Overview is drawn: the section's two-line chart (the site's shared Chart, so a theme flip re-renders it) and
  // the group toggles, one history open in the section at a time, the same contract as the roles table on the page itself.
  function mountRolesStaff() {
    const sec = $('sec-staff');
    if (!sec || !rolesPts.length) return;
    const cv = $('roles-staff-chart');
    if (cv && window.Chart) charts.push(rolesTrendChart(cv, rolesPts, $('roles-staff-axis')));
    sec.querySelectorAll('.roles-toggle').forEach((b) => b.addEventListener('click', () => {
      const open = b.getAttribute('aria-expanded') === 'true';
      sec.querySelectorAll('.roles-toggle[aria-expanded="true"]').forEach((x) => { x.setAttribute('aria-expanded', 'false'); const r = $(x.getAttribute('aria-controls')); if (r) r.hidden = true; });
      b.setAttribute('aria-expanded', String(!open));
      const row = $(b.getAttribute('aria-controls')); if (row) row.hidden = open;
    }));
  }
  async function staffRolesPage() {
    document.title = pageTitle('Staff roles');
    const R = await loadRoles();
    const head = '<header class="page-head"><h1 id="page-h" tabindex="-1">Staff roles</h1></header>';
    if (!R || !R.years.length) return { html: `${head}<div class="lede-sm">${SENT('roles_missing')}</div>` };
    const { use, asked, row } = rolesPick(R), Y = String(use);
    const L = (text, y = use) => rolesLink(R, text, y);
    const yrs = R.years.slice().sort((a, b) => a.year - b.year);
    const k = key(S.y, S.m);
    const controls = controlsWrap(selField('f-y', 'ym', 'Budget year', figureOptions(figureKeys(), k)));
    const slots = { asked: yl(asked), shown: yl(use) };
    const fallback = asked === use ? '' : `<p class="hint roles-fallback" role="status">${rolesText(asked > use ? 'roles_not_yet' : 'roles_too_early', slots)}</p>`;
    const asOf = rolesText('roles_asof', { date: longDate(row.snapshot), publisher: esc(R.source.publisher), file: L(yl(use)) });
    const unpaid = row.salary_people < row.people ? ` ${rolesText('roles_unpaid', { paid: fmtN(row.salary_people), people: fmtN(row.people) })}` : '';
    const fact = `<p class="roles-fact"><strong>${L(fmtN(row.people))}</strong> people · <strong>${L(money(row.salary_total))}</strong> ${CALC_TAG} total annual salary${row.median != null ? ` · median pay <strong>${L(money(row.median))}</strong>` : ''}</p>`;

    // Roles, grouped by the state's categories; most people first (never by pay).
    const now = R.roles.filter((r) => r.by_year[Y]);
    const cats = [...new Set(now.map((r) => r.category))].map((c) => {
      const rs = now.filter((r) => r.category === c).sort((a, b) => b.by_year[Y].people - a.by_year[Y].people || a.role.localeCompare(b.role));
      return { c, rs, n: rs.reduce((t, r) => t + r.by_year[Y].people, 0) };
    }).sort((a, b) => b.n - a.n || a.c.localeCompare(b.c));
    const pay = (d, y) => (d.salary_people ? L(money(d.median), y) : '<span class="missing">—</span>');
    const rng = (d, y) => (d.salary_people ? L(rolesRange(d), y) : '<span class="missing">—</span>');
    const noYear = '<td class="num"><span class="missing" title="Not in this year\'s file">—</span></td>';
    let i = 0;
    const roleRows = cats.map(({ c, rs, n }) => `<tr class="roles-cat"><th colspan="5" scope="colgroup">${esc(c)}<span class="roles-cat-n">${L(fmtN(n))} ${n === 1 ? 'person' : 'people'} ${CALC_TAG}</span></th></tr>`
      + rs.map((r) => {
        const d = r.by_year[Y], id = `roles-r-${i++}`;
        const hist = yrs.map((y) => { const x = r.by_year[String(y.year)]; return `<tr${y.year === use ? ' class="roles-now"' : ''}><th scope="row" class="roles-yr">${yl(y.year)}</th>${x ? `<td class="num">${L(fmtN(x.people), y.year)}</td><td class="num">${pay(x, y.year)}</td><td class="num">${rng(x, y.year)}</td>` : noYear.repeat(3)}</tr>`; }).join('');
        const asg = (R.assignments[r.role] || []).filter((a) => a.by_year[Y]).sort((a, b) => b.by_year[Y].people - a.by_year[Y].people || a.assignment.localeCompare(b.assignment));
        const asgTable = asg.length ? `<h3 class="wc-h3">Assignments, ${yl(use)}</h3><div class="table-scroll"><table class="table roles-sub" aria-label="${esc(r.role)}, assignments in ${esc(yl(use))}"><thead><tr><th scope="col">Assignment</th><th scope="col" class="num">People</th><th scope="col" class="num">Median pay</th></tr></thead><tbody>${asg.map((a) => `<tr><th scope="row">${esc(a.assignment)}</th><td class="num">${L(fmtN(a.by_year[Y].people))}</td><td class="num">${a.by_year[Y].median != null ? L(money(a.by_year[Y].median)) : '<span class="missing">—</span>'}</td></tr>`).join('')}</tbody></table></div>` : '';
        return `<tr class="roles-row"><th scope="row"><button type="button" class="li-toggle roles-toggle" aria-expanded="false" aria-controls="${id}">${esc(r.role)}</button></th>
          <td class="num">${L(fmtN(d.people))}</td><td class="num hide-sm">${d.full_time} / ${d.part_time}</td><td class="num">${pay(d, use)}</td><td class="num">${rng(d, use)}</td></tr>
          <tr class="li-hist roles-hist" id="${id}" hidden><td colspan="5"><div class="roles-fold"><h3 class="wc-h3">${esc(r.role)}, year by year</h3>
            <p class="cap-facts">${yl(use)}: ${fmtN(d.full_time)} full-time and ${fmtN(d.part_time)} part-time.</p>
            <div class="table-scroll"><table class="table roles-sub" aria-label="${esc(r.role)}, people and pay by year"><thead><tr><th scope="col">Year</th><th scope="col" class="num">People</th><th scope="col" class="num">Median pay</th><th scope="col" class="num">Pay range</th></tr></thead><tbody>${hist}</tbody></table></div>${asgTable}</div></td></tr>`;
      }).join('')).join('');

    // Schools, alphabetical; a name opens the roles of the people placed there.
    const schools = R.schools.filter((s) => s.by_year[Y]).sort((a, b) => a.school.localeCompare(b.school));
    const schoolRows = schools.map((s, j) => {
      const d = s.by_year[Y], id = `roles-s-${j}`;
      const rl = Object.entries(d.roles).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
      return `<tr class="roles-row"><th scope="row"><button type="button" class="li-toggle roles-toggle" aria-expanded="false" aria-controls="${id}">${esc(s.school)}</button></th>
        <td class="num">${L(fmtN(d.people))}</td><td class="num">${L(money(d.salary_total))}</td></tr>
        <tr class="li-hist roles-hist" id="${id}" hidden><td colspan="3"><div class="roles-fold"><h3 class="wc-h3">${esc(s.school)}, ${yl(use)}</h3>
          <div class="table-scroll"><table class="table roles-sub" aria-label="${esc(s.school)}, people by role in ${esc(yl(use))}"><thead><tr><th scope="col">Role</th><th scope="col" class="num">People</th></tr></thead><tbody>${rl.map(([n, c]) => `<tr><th scope="row">${esc(n)}</th><td class="num">${L(fmtN(c))}</td></tr>`).join('')}</tbody></table></div></div></td></tr>`;
    }).join('');

    // Over time: the state's file for each year, against the state's own summary headcount.
    const timeRows = yrs.map((y) => {
      const diff = y.summary_people == null ? null : y.people - y.summary_people;
      const note = diff == null ? '' : ` <span class="roles-match">${diff === 0 ? rolesText('roles_match') : rolesText('roles_differs', { n: fmtN(Math.abs(diff)) })}</span>`;
      return `<tr${y.year === use ? ' class="roles-now"' : ''}><th scope="row">${yl(y.year)}</th><td class="num">${L(fmtN(y.people), y.year)}</td><td class="num">${L(money(y.salary_total), y.year)}</td>
        <td class="num">${y.summary_people == null ? '<span class="missing">—</span>' : `${rolesLink(R, fmtN(y.summary_people), y.year, y.summary_url)}${note}`}</td></tr>`;
    }).join('');

    const html = `${head}
      <div class="lede-sm">${SENT('roles_lede')}</div>
      ${controls}
      ${fallback}
      <div class="roles-asof">${asOf}</div>
      ${fact}
      <div class="panel-note roles-scope">${SENT('roles_scope')}${unpaid ? `<p>${unpaid.trim()}</p>` : ''}${SENT('roles_pay')}<p>${rolesText('roles_sum_note')}</p></div>
      <section class="panel" id="sec-roles" tabindex="-1" aria-labelledby="roles-t">
        <h2 class="panel-title" id="roles-t">Roles</h2>
        <p class="hint li-hint">${rolesText('roles_roles_hint')}</p>
        <div class="table-scroll"><table class="table ledger roles-table" aria-label="Roles, ${esc(yl(use))}">
          <thead><tr><th scope="col">Role</th><th scope="col" class="num">People</th><th scope="col" class="num hide-sm">Full-time / part-time</th><th scope="col" class="num">Median pay</th><th scope="col" class="num">Pay range</th></tr></thead>
          <tbody>${roleRows}</tbody></table></div>
        <div class="panel-note after">${SENT('roles_roles_note')}</div>
      </section>
      <section class="panel" id="sec-roles-schools" tabindex="-1" aria-labelledby="roles-s-t">
        <h2 class="panel-title" id="roles-s-t">Schools</h2>
        <p class="hint li-hint">${rolesText('roles_schools_hint')}</p>
        <div class="table-scroll"><table class="table ledger roles-table roles-schools" aria-label="Schools, ${esc(yl(use))}">
          <thead><tr><th scope="col">School</th><th scope="col" class="num">People</th><th scope="col" class="num">Total salary ${CALC_TAG}</th></tr></thead>
          <tbody>${schoolRows}</tbody></table></div>
        <div class="panel-note after">${SENT('roles_schools_note')}</div>
      </section>
      <section class="panel" id="sec-roles-years" tabindex="-1" aria-labelledby="roles-y-t">
        <h2 class="panel-title" id="roles-y-t">Over time</h2>
        <div class="table-scroll"><table class="table ledger roles-table roles-years" aria-label="People and salary by year">
          <thead><tr><th scope="col">Year</th><th scope="col" class="num">People</th><th scope="col" class="num">Total salary ${CALC_TAG}</th><th scope="col" class="num">State's summary count</th></tr></thead>
          <tbody>${timeRows}</tbody></table></div>
        <div class="panel-note after">${SENT('roles_years_note')}</div>
      </section>`;
    return {
      html,
      after: () => {
        $('view').querySelectorAll('.roles-toggle').forEach((b) => b.addEventListener('click', () => {
          const row = $(b.getAttribute('aria-controls')), open = b.getAttribute('aria-expanded') === 'true';
          const table = b.closest('table');
          table.querySelectorAll('.roles-toggle[aria-expanded="true"]').forEach((x) => { x.setAttribute('aria-expanded', 'false'); $(x.getAttribute('aria-controls')).hidden = true; }); // one open row per table
          b.setAttribute('aria-expanded', String(!open));
          row.hidden = open;
        }));
      },
    };
  }

  /* ---------- Meeting moments (a statement in a recorded meeting, linked at the second it is said) ----------
     meetings.json (scripts/build_meetings.py; written only where the government has cited moments) holds `meetings`,
     `videos` and `refs`. mtLink() turns a ref_id into a link to the platform at that moment, the way src() turns a
     document and page into a PDF link; a ref the file does not hold, or a video on a platform not listed here, is plain
     text. The link opens the platform in a new tab (no embedded player); the time is in the tooltip, never in the text.
     Words: kinds/<kind>.yaml `text.meeting_*`. A page that shows a moment awaits loadMeetings() before it renders. */
  const MT = new Map();                       // data_path -> meetings.json, or null when the build wrote none
  async function loadMeetings() {
    const p = CFG.data_path;
    if (!MT.has(p)) MT.set(p, await fetch(`${p}meetings.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    return MT.get(p);
  }
  const MT_LINKS = {                          // the two platform deep-link templates; {id} the video, {t} the start second
    youtube: 'https://www.youtube.com/watch?v={id}&t={t}s',
    vimeo: 'https://vimeo.com/{id}#t={t}s' };
  const mtClock = (s) => { const n = Math.max(0, Math.floor(Number(s) || 0)), p2 = (x) => String(x).padStart(2, '0'); return `${Math.floor(n / 3600)}:${p2(Math.floor((n % 3600) / 60))}:${p2(n % 60)}`; };
  // A ref's meeting, video and deep link, or null when any is missing.
  function mtRef(refId) {
    const M = MT.get(CFG.data_path), ref = M && M.refs && M.refs[refId];
    if (!ref) return null;
    const meeting = M.meetings && M.meetings[ref.meeting], vid = M.videos && M.videos[ref.video];
    const tpl = vid && MT_LINKS[vid.platform];
    if (!meeting || !tpl || !Number.isFinite(Number(ref.start))) return null;
    const parts = Object.values(M.videos).filter((v) => v.meeting === ref.meeting).length;   // more than one video: the tooltip names the part
    return { ref, meeting, part: parts > 1 ? vid.part : null, href: tpl.replace('{id}', encodeURIComponent(ref.video)).replace('{t}', String(Math.floor(Number(ref.start)))) };
  }
  // Template words (HTML from kinds/content) with {{slot}} values filled; `raw` slots are HTML, the rest are escaped text.
  const mtFill = (k, slots, raw = []) => SENT(k).replace(/^\s*<p>([\s\S]*?)<\/p>\s*$/, '$1')
    .replace(/\{\{(\w+)\}\}/g, (m, n) => (slots[n] == null ? '' : raw.includes(n) ? String(slots[n]) : esc(slots[n])));
  const mtPlainFill = (k, slots) => SENT(k).replace(/<[^>]+>/g, '').replace(/\{\{(\w+)\}\}/g, (m, n) => (slots[n] == null ? '' : String(slots[n])));
  function mtLink(text, refId, titleKey = '') {
    const r = mtRef(refId);
    if (!r) return text;
    const date = longDate(r.meeting.date), plain = String(text).replace(/<[^>]+>/g, '');
    const slots = { time: mtClock(r.ref.start), meeting: r.meeting.title + (r.part != null ? `, ${mtPlainFill('meeting_part', { part: r.part })}` : ''), date, text: plain };
    // a link whose text is the date already says it: the dated accessible name leaves the date out
    const aria = mtPlainFill(plain === date ? 'meeting_watch_aria_dated' : 'meeting_watch_aria', slots);
    // `titleKey` names a variant tooltip (content), for a link whose text is not a date or a moment but a figure; the
    // house tooltip stays for every caller that passes none.
    const title = (titleKey && mtPlainFill(titleKey, slots)) || mtPlainFill('meeting_watch_title', slots);
    return `<a class="src src-video" href="${esc(r.href)}" target="_blank" rel="noopener" title="${esc(title)}" aria-label="${esc(aria)}">${text}</a>`;
  }
  // The small link a change note or a project decision carries for a moment it cites (source_ref): the kind's words
  // (`meeting_link_word`) as the link text, the time in the tooltip. '' when the file does not hold the moment, so a
  // government with no checked moment shows nothing extra.
  function mtNote(refId) {
    const word = mtPlainFill('meeting_link_word', {});
    return word && mtRef(refId) ? mtLink(esc(word), refId) : '';
  }
  /* ---------- The government's own forecast, as it presented it at a recorded meeting ----------
     presented_projection.json holds the forecast a government presented at a recorded meeting, year by year (built from
     the government's own presented figures): {"source_ref", "years": [{"y", "revenue", "expenditures", "net"}]}. A
     government whose books print no projections reads it as Totals by Year's projection years (trendData/trendIncome,
     presentedRows): the government's own money out and money in, each figure opening the moment it was presented at
     (no document page exists for it) and a note under the chart saying where the years come from. Nothing renders
     without the file, and only a government whose build wrote one ever fetches it. */
  const PPF = new Map();                      // data_path -> presented_projection.json, or null when there is none
  async function loadPresentedForecast() {
    const p = CFG.data_path;
    if (!PPF.has(p)) PPF.set(p, await fetch(`${p}presented_projection.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    return PPF.get(p);
  }
  const ppHead = (k) => esc(mtPlainFill(k, {}));
  /* ---------- The debt schedule the audit prints (Overview) ----------
     bond_schedule.json holds the annual debt-service schedule an audit prints: {"source_doc", "source_page",
     "years": [{"period", "principal", "interest", "total"}], "total": {..., "sinking"}}. A period is printed as the audit
     prints it (a year, or a span of years), so it is never re-labelled through yl(). A bar per printed period carries
     that period's total service; the table under the bars carries the principal-and-interest split and the report's own
     TOTAL row, and every figure links its audit page. The sinking-fund line the report prints under the TOTAL is a
     separate figure, held to repay bonds and never added to the schedule. Nothing renders without the file, and only
     where the government's content names the panel's title. Words: content/*.md `bs_*`; CSS `.bond-fig`, `.bond-sched`. */
  const BSF = new Map();                      // data_path -> bond_schedule.json, or null when there is none
  async function loadBondSchedule() {
    const p = CFG.data_path;
    if (!BSF.has(p)) BSF.set(p, await fetch(`${p}bond_schedule.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    return BSF.get(p);
  }
  function bondScheduleHTML() {
    const B = BSF.get(CFG.data_path);
    if (!B || !B.years || !B.years.length) return '';
    const doc = String(B.source_doc || ''), page = B.source_page;
    const href = (p) => `${CFG.pdf_path}${doc.split('/').map(encodeURIComponent).join('/')}#page=${encodeURIComponent(p)}`;
    const link = (v, p = page) => `<a class="src" href="${esc(href(p))}" target="_blank" rel="noopener" title="${esc(mtPlainFill('bs_link_title', { document: doc }))}" aria-label="${esc(mtPlainFill('bs_link_aria', { text: money(v), document: doc }))}">${money(v)}</a>`;
    const row = (x, tag = '') => `<tr${tag}><th scope="row">${esc(x.period)}</th><td class="num">${link(x.principal)}</td><td class="num">${link(x.interest)}</td><td class="num">${link(x.total)}</td></tr>`;
    const tot = B.total || {};
    const first = B.years[0].period, last = B.years[B.years.length - 1].period;
    // The one sentence over the bars: the schedule's own total, and the last period it prints.
    const lead = tot.total != null
      ? `<p class="panel-note">${mtFill('bs_lead', { total: link(tot.total), through: last }, ['total'])}</p>` : '';
    // The bars' alternative text names every period and its figure, and points at the table for the split.
    const values = B.years.map((x) => `${x.period} ${money(x.total)}`).join('; ');
    const aria = mtPlainFill('bs_chart_aria', { title: mtPlainFill('bs_title', {}), first, last, values });
    const sink = tot.sinking != null ? tot.sinking : null;
    const sinking = sink != null
      ? `<p class="panel-note after">${mtFill('bs_sinking_amount', { sinking: link(sink) }, ['sinking'])}</p>`
      : B.total ? `<p class="panel-note after">${mtFill('bs_sinking', {})}</p>` : '';
    return `<section class="panel" id="sec-bonds" tabindex="-1" aria-labelledby="bonds-t">
      <h2 class="panel-title" id="bonds-t">${ppHead('bs_title')}</h2>${lead}
      <figure class="bond-fig"><div class="chart-box short"><canvas id="bond-sched-c" role="img" aria-label="${esc(aria)}"></canvas></div></figure>
      <div class="table-scroll"><table class="table bond-sched" aria-label="${ppHead('bs_title')}">
        <thead><tr><th scope="col">${ppHead('bs_head_period')}</th><th scope="col" class="num">${ppHead('bs_head_principal')}</th><th scope="col" class="num">${ppHead('bs_head_interest')}</th><th scope="col" class="num">${ppHead('bs_head_total')}</th></tr></thead>
        <tbody>${B.years.map((x) => row(x)).join('')}</tbody>
        ${B.total ? `<tfoot>${row({ ...tot, period: mtPlainFill('bs_total_label', {}) })}</tfoot>` : ''}</table></div>
      <p class="panel-note">${mtFill('bs_note', {})}</p>${sinking}</section>`;
  }
  /* The bars over that table: one per printed period, its total service on a money axis from zero, the period labels as
     printed (a span of years is one bar). No label is ever skipped (`autoSkip: false`): under 640px they stand upright so
     every period stays named, and a window narrowed across that breakpoint re-fits them. The table under the chart
     carries the principal and interest split and the audit page links. */
  function drawBondSchedule() {
    const B = BSF.get(CFG.data_path), cv = $('bond-sched-c');
    if (!window.Chart || !cv || !B || !B.years || !B.years.length) return;
    const th = chartTheme();
    let tickFmt = null, tickSource = null;
    const tickText = (n, ticks) => { if (tickSource !== ticks) { tickSource = ticks; tickFmt = moneyTicks(ticks); } return tickFmt(n); };
    const ch = new Chart(cv, { type: 'bar',
      data: { labels: B.years.map((x) => x.period), datasets: [{ label: mtPlainFill('bs_title', {}), data: B.years.map((x) => x.total),
        backgroundColor: CMP, borderWidth: 0, borderRadius: 0 }] },
      options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => money(c.raw) } } },
        scales: { x: { grid: { display: false }, ticks: { color: INK, autoSkip: false, maxRotation: 90, minRotation: 0 } },
          y: { beginAtZero: true, ticks: { color: th.tick, callback: (n, i, ticks) => tickText(n, ticks) }, grid: { color: th.grid } } } } });
    charts.push(ch);
    const mq = matchMedia('(max-width: 639px)');
    const turn = () => {
      if (!charts.includes(ch)) return;
      const r = mq.matches ? 90 : 0, t = ch.options.scales.x.ticks;
      if (t.minRotation !== r || t.maxRotation !== r) { t.minRotation = r; t.maxRotation = r; ch.update('none'); }
    };
    turn();
    mq.addEventListener?.('change', turn);
  }

  /* ---------- Staff counts (the Overview's Staff section where a government prints staff as counts) ----------
     staff_counts.json holds measures from different documents: full-time employees by function at fiscal year end (the
     audit's statistical table), employees by department at December 31 and funded positions (the budget presentation).
     They count different things over different periods, so each gets its own table and its own figures, and they are
     never added together or drawn on one axis. The section takes no part in Budget year or Compare with: its years are
     the documents' own. Every figure links to its page; a figure whose document the build could not resolve (doc < 0,
     as in the test fixture) shows without a link. Text: content/*.md `staff_counts_*` blocks. */
  const SC = new Map();                       // data_path -> staff_counts.json, or null when the build wrote none
  async function loadStaffCounts() {
    const p = CFG.data_path;
    if (!SC.has(p)) SC.set(p, await fetch(`${p}staff_counts.json`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null));
    return SC.get(p);
  }
  const scText = (k, slots = {}) => SENT(k).replace(/^\s*<p>([\s\S]*?)<\/p>\s*$/, '$1').replace(/\{\{(\w+)\}\}/g, (m, n) => (slots[n] != null ? slots[n] : ''));
  const scPlain = (h) => String(h).replace(/<[^>]+>/g, '').trim();
  // A figure's page in the document the measure came from. A page the build has no document for (doc < 0) leaves the
  // figure as plain text, so a fixture or a build without the PDFs still renders.
  const scDocOk = (d) => d != null && d >= 0 && typeof D.docs[d] === 'string';
  const scLink = (text, d, p) => (scDocOk(d)
    ? `<a class="src" href="${pdfHref(d, p)}" target="_blank" rel="noopener" title="View the page in its source document" aria-label="${esc(text)}: open the page in its source document">${text}</a>`
    : String(text));
  const scFig = (v, d, p) => (v == null ? '—' : scLink(fmtN(v), d, p));
  const scUnit = (u) => scPlain(scText(`staff_counts_${u}`)) || u;
  /* One count line: people (or positions) on the vertical axis, one point a year. Same axis rules as trendChart() — the
     note under the chart when it does not start at zero — and no animation under reduced motion. A single series, so it
     carries no legend of point kinds; the legend above it names the series. */
  function staffCountsChart(cv, pts, axisEl, unit = 'people') {
    const th = chartTheme();
    const vals = pts.map((p) => p.v).filter((v) => v != null && v > 0);
    let yMin = 0;
    if (vals.length) { const lo = Math.min(...vals) * 0.7, pow = 10 ** Math.floor(Math.log10(lo)); yMin = lo < 10 ? 0 : Math.floor(lo / pow) * pow; }
    if (axisEl) axisEl.textContent = yMin > 0 ? scText('staff_counts_axis', { n: fmtN(yMin), unit: scUnit(unit) }) : '';
    return new Chart(cv, { type: 'line', data: { labels: pts.map((p) => yl(p.y)), datasets: [{
      label: scPlain(scText('staff_counts_series')), data: pts.map((p) => p.v), borderColor: SEL, backgroundColor: SEL,
      borderWidth: 2, tension: 0, spanGaps: true, pointRadius: 4, pointHoverRadius: 6, pointHitRadius: 12,
      pointBorderColor: SEL, pointBackgroundColor: SEL }] },
      options: { responsive: true, maintainAspectRatio: false, layout: { padding: { right: 8 } }, animation: reduceMotion() ? false : { duration: 300 },
        plugins: { legend: { display: false }, tooltip: { ...th.tip, callbacks: { label: (c) => `${fmtN(c.raw)} ${scUnit(unit)}` } } },
        scales: { x: { offset: true, grid: { color: th.grid }, ticks: { color: INK } },
          y: { beginAtZero: yMin === 0, min: yMin || undefined, grid: { color: th.grid }, ticks: { color: th.tick, precision: 0, callback: (n) => fmtN(n) },
            title: { display: true, text: scPlain(scText(`staff_counts_${unit}_head`)), color: MUTED, font: { size: 12, weight: 600 } } } } } });
  }
  /* The chart and its "Show values" for one series: the year total on its own (`id` names the always-open chart) or one
     function's ten years unfolded under its name. The same block a Staff history uses, one column of counts. */
  function staffCountsSeriesHTML(name, pts, id = '', unit = 'people') {
    const rows = pts.map((p) => `<tr><th scope="row">${yl(p.y)}</th><td class="num">${scFig(p.v, p.d, p.p)}</td></tr>`).join('');
    const first = yl(pts[0].y), last = yl(pts[pts.length - 1].y);
    return `<div class="li-hist-body" role="group" aria-label="${esc(name)}">
      <ul class="trend-legend" aria-hidden="true"><li><i class="ln"></i>${scText('staff_counts_series')}</li></ul>
      <div class="chart-box short"><canvas${id ? ` id="${id}"` : ''} role="img" aria-label="${esc(`${name}, ${first} to ${last}. One line: ${scPlain(scText('staff_counts_series'))}. The table below has the values.`)}"></canvas></div>
      <p class="trend-axis"></p>
      <details class="values"><summary>Show values</summary><div class="table-scroll"><table class="table roles-sub" aria-label="${esc(`${name}, ${first} to ${last}`)}"><thead><tr><th scope="col">${esc(scPlain(scText('staff_counts_year')))}</th><th scope="col" class="num">${esc(scPlain(scText(`staff_counts_${unit}_head`)))}</th></tr></thead><tbody>${rows}</tbody></table></div></details></div>`;
  }
  /* The newest year's ledger by function: Function | People | Change from the year before | Share, with the report's
     printed total as the foot row. Shaped like rolesStaffLedger() rather than staffLedger(): there is no comparison column
     from Budget year, the share divides by the printed total, and each name is its own toggle (mountStaffCounts), opening
     a li-hist row under it. */
  function staffCountsLedger(o) {
    const share = (n) => {
      if (n == null || !(o.total.n > 0)) return '';
      const p = (Math.max(0, n) / o.total.n) * 100;
      return `<span class="share-bar" aria-hidden="true"><i style="width:${p.toFixed(1)}%"></i></span><span class="share-n">${p > 0 && p < 0.1 ? '<0.1' : p.toFixed(1)}%</span>`;
    };
    const body = o.rows.map((r) => `<tr><th scope="row"><button type="button" class="li-toggle staff-counts-toggle" data-sc="${r.id}" aria-expanded="false">${esc(r.label)}</button></th><td class="num">${r.cell}</td><td class="num">${r.change || '<span class="missing">—</span>'}</td><td class="num hide-sm share-cell">${share(r.n)}</td></tr>`).join('');
    return `<div class="table-scroll"><table class="table ledger staff-counts-ledger" aria-label="${esc(o.aria)}">
      <thead><tr><th scope="col">${esc(scPlain(scText('staff_counts_function')))}</th><th scope="col" class="num">${esc(scPlain(scText('staff_counts_people_head')))}</th><th scope="col" class="num">${esc(scPlain(scText('staff_counts_change')))}</th><th scope="col" class="num hide-sm">${esc(scPlain(scText('staff_counts_share')))}</th></tr></thead>
      <tbody>${body}</tbody>
      <tfoot><tr><th scope="row">${esc(o.total.label)}</th><td class="num">${o.total.cell}</td><td class="num">${o.total.change || '<span class="missing">—</span>'}</td><td class="num hide-sm share-cell">${o.total.n > 0 ? '100%' : ''}</td></tr></tfoot></table></div>`;
  }
  let staffCountsHist = new Map(), staffCountsPts = [], staffCountsOpen = null;
  function closeStaffCountsChart() { if (staffCountsOpen) { staffCountsOpen.destroy(); staffCountsOpen = null; } }
  function staffCountsHTML() {
    if (!has('staff_counts')) return '';
    const SD = SC.get(CFG.data_path);
    if (!SD || !SD.measures) return '';
    staffCountsHist = new Map(); staffCountsPts = [];
    const M = SD.measures;
    const yrs = (m) => (m && m.years ? m.years.slice().sort((a, b) => a.year - b.year) : []);
    // 1. Full-time employees by function, the audit's statistical table: the total over every year it prints.
    const ft = M.employees_full_time, ftY = yrs(ft);
    let ftBlock = '';
    if (ft && ftY.length) {
      staffCountsPts = ftY.map((y) => ({ y: y.year, v: y.total, d: y.total_doc, p: y.total_page }));
      ftBlock = `<h3 class="wc-h3">${scText('staff_counts_time')}</h3>
        ${staffCountsSeriesHTML(scPlain(scText('staff_counts_series')), staffCountsPts, 'staff-counts-chart')}
        <div class="panel-note after">${scText('staff_counts_time_note')}</div>`;
    }
    // 2. The newest year's ledger by function, in the table's printed order, each function's ten years under its name.
    const last = ftY[ftY.length - 1], prev = ftY.length > 1 ? ftY[ftY.length - 2] : null;
    const cellOf = (y, g) => (y && y.values ? y.values[g] : null) || null;
    let ledBlock = '';
    if (last && ft.groups && ft.groups.length) {
      const sum = ft.groups.reduce((t, g) => t + (cellOf(last, g)?.value || 0), 0);
      const rows = ft.groups.map((g, i) => {
        const id = `ft-${i}`, c = cellOf(last, g), pc = cellOf(prev, g);
        const pts = ftY.map((y) => { const x = cellOf(y, g); return { y: y.year, v: x ? x.value : null, d: x ? x.doc : null, p: x ? x.page : null }; });
        staffCountsHist.set(id, { pts, html: staffCountsSeriesHTML(g, pts) });
        return { id, label: g, n: c ? c.value : null, cell: c ? scLink(fmtN(c.value), c.doc, c.page) : '—',
          change: c && pc ? deltaHTML(c.value - pc.value, pc.value, fmtN) : '' };
      });
      const total = { label: scPlain(scText('staff_counts_all')), n: last.total, cell: scLink(fmtN(last.total), last.total_doc, last.total_page),
        change: prev && last.total != null && prev.total != null ? deltaHTML(last.total - prev.total, prev.total, fmtN) : '' };
      ledBlock = `<h3 class="wc-h3">${scText('staff_counts_ledger', { year: yl(last.year) })}</h3>
        <p class="hint li-hint">${scText('staff_counts_hint')}</p>
        ${staffCountsLedger({ aria: scPlain(scText('staff_counts_ledger', { year: yl(last.year) })), rows, total })}
        <div class="panel-note after">${scText('staff_counts_ledger_note', { year: yl(last.year) })}</div>
        ${sum === last.total
          ? `<p class="panel-note staff-counts-say">${scText('staff_counts_sum_match', { count: String(ft.groups.length), n: fmtN(sum) })}</p>`
          : `<p class="hint" role="status">${scText('staff_counts_gap', { ours: fmtN(sum), printed: fmtN(last.total), gap: fmtN(Math.abs(sum - last.total)) })}</p>`}`;
    }
    // 3. Employees by department: the presentation's own three columns, one row per department, plus its printed Grand
    // Total. The two employee counts and the funded positions are different measures, so no change column across them.
    const emp = M.employees_all_funds, pos = M.positions_funded, empY = yrs(emp), posY = yrs(pos);
    const empA = empY.length > 1 ? empY[empY.length - 2] : null, empB = empY.length ? empY[empY.length - 1] : null;
    const posA = posY.find((y) => y.values && Object.keys(y.values).length) || null; // the year printed by department
    let depBlock = '';
    if (empA && empB && posA) {
      const names = [...new Set([...Object.keys(posA.values), ...Object.keys(empB.values || {}), ...Object.keys(empA.values || {})])];
      const rows = names.map((g) => ({ g, a: cellOf(empA, g), b: cellOf(empB, g), p: cellOf(posA, g) }))
        .sort((x, y) => (y.p?.value || 0) - (x.p?.value || 0) || (y.b?.value || 0) - (x.b?.value || 0) || (y.a?.value || 0) - (x.a?.value || 0) || String(x.g).localeCompare(String(y.g)));
      const ym = (iso) => { const [y, m] = String(iso).split('-'); return `${m}/${y}`; };
      const cells = (c) => `<td class="num">${c ? scLink(fmtN(c.value), c.doc, c.page) : '<span class="missing">—</span>'}</td>`;
      const head = `<tr><th scope="col">${esc(scPlain(scText('staff_counts_department')))}</th>
        <th scope="col" class="num">${scText('staff_counts_dept_col', { date: ym(empA.as_of) })}</th>
        <th scope="col" class="num">${scText('staff_counts_dept_col', { date: ym(empB.as_of) })}</th>
        <th scope="col" class="num">${scText('staff_counts_dept_col_funded', { year: String(posA.year) })}</th></tr>`;
      const foot = `<tr><th scope="row">${esc(scPlain(scText('staff_counts_dept_total')))}</th>
        <td class="num">${scFig(empA.total, empA.total_doc, empA.total_page)}</td>
        <td class="num">${scFig(empB.total, empB.total_doc, empB.total_page)}</td>
        <td class="num">${scFig(posA.total, posA.total_doc, posA.total_page)}</td></tr>`;
      depBlock = `<h3 class="wc-h3">${scText('staff_counts_dept')}</h3>
        <div class="table-scroll"><table class="table staff-counts-dept" aria-label="${esc(scPlain(scText('staff_counts_dept')))}">
          <thead>${head}</thead><tbody>${rows.map((r) => `<tr><th scope="row">${esc(r.g)}</th>${cells(r.a)}${cells(r.b)}${cells(r.p)}</tr>`).join('')}</tbody><tfoot>${foot}</tfoot></table></div>
        <div class="panel-note after">${scText('staff_counts_dept_note', { year: String(posA.year) })}</div>`;
    }
    // 4. Funded positions, the budget's own count for each year it prints. A year whose presentation states something
    // about its positions carries that sentence in content under its year (`staff_counts_funded_<year>`), with the figure
    // linked to that year's page.
    let posBlock = '';
    if (pos && posY.length) {
      const rows = posY.map((y) => `<tr><td>${yl(y.year)}</td><td class="num">${scFig(y.total, y.total_doc, y.total_page)}</td></tr>`).join('');
      const stated = posY.map((y) => {
        // A year's presentation can say something about its positions: the sentence lives in content as
        // `staff_counts_funded_<year>`, closed with `{{source}}`, a link to the page that prints it. No figure sits in code.
        const say = scText(`staff_counts_funded_${y.year}`, { source: scLink(scPlain(scText('staff_counts_source_link')), y.total_doc, y.total_page) });
        return say ? `<p class="panel-note staff-counts-say">${say}</p>` : '';
      }).join('');
      posBlock = `<h3 class="wc-h3">${scText('staff_counts_funded')}</h3>
        <div class="table-scroll"><table class="table roles-sub" aria-label="${esc(scPlain(scText('staff_counts_funded')))}">
          <thead><tr><th scope="col">${esc(scPlain(scText('staff_counts_year')))}</th><th scope="col" class="num">${esc(scPlain(scText('staff_counts_positions_head')))}</th></tr></thead>
          <tbody>${rows}</tbody></table></div>
        <div class="panel-note after">${scText('staff_counts_funded_note')}</div>${stated}`;
    }
    // 5. The notes: three measures, never combined; the years this site covers; what the County does not print.
    const first = years().length ? Math.min(...years()) : ftY.length ? ftY[0].year : null;
    return `<section class="panel" id="sec-staff" tabindex="-1" aria-labelledby="st-t"><h2 class="panel-title" id="st-t">Staff</h2>
      ${ftBlock}<p class="panel-note">${scText('staff_counts_lede')}</p>
      ${ledBlock}${depBlock}${posBlock}
      <div class="panel-note">${scText('staff_counts_notes', { first: first == null ? '' : yl(first), oldest: ftY.length ? yl(ftY[0].year) : '' })}</div>${rolesLinkHTML()}</section>`;
  }
  // After the Overview is drawn: the always-open chart, then each function's toggle, one history open in the section at a
  // time (the same contract as mountStaff, kept apart from it so the two never remove each other's open row).
  function mountStaffCounts() {
    const sec = $('sec-staff');
    if (!sec) return;
    const cv = $('staff-counts-chart');
    if (cv && window.Chart && staffCountsPts.length) charts.push(staffCountsChart(cv, staffCountsPts, cv.closest('.li-hist-body').querySelector('.trend-axis')));
    sec.querySelectorAll('.staff-counts-toggle').forEach((b) => b.addEventListener('click', () => {
      const wasOpen = b.getAttribute('aria-expanded') === 'true';
      closeStaffCountsChart();
      sec.querySelectorAll('tr.li-hist').forEach((r) => r.remove());
      sec.querySelectorAll('.staff-counts-toggle').forEach((x) => x.setAttribute('aria-expanded', 'false'));
      if (wasOpen) return;
      const h = staffCountsHist.get(b.dataset.sc);
      if (!h || !h.pts.some((p) => p.v != null)) return;
      const box = openInlineRow(b, `sc-row-${b.dataset.sc}`, h.html);
      if (window.Chart) staffCountsOpen = staffCountsChart(box.querySelector('canvas'), h.pts, box.querySelector('.trend-axis'));
    }));
  }


  function calendarPage(route = { name: 'calendar' }) {
    const B = calB();
    const H = B && route.name === 'home-rule' ? B.home_rule : null;
    const which = H ? 'home-rule' : 'calendar';
    const meta = H || B;
    document.title = pageTitle(B ? meta.title : 'Budget calendar');
    if (!B) {
      const other = govIds().filter((o) => o !== ENT && GOV(o) && GOV(o).calendar)[0];
      return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">Budget calendar</h1></header>
        <p class="lede-sm">${CFG.text?.calendar_missing || `This site has no budget calendar for ${esc(GOV(ENT).label)} yet.`}${other ? ` <a href="${ehFor(other, 'budget-calendar')}">See the ${esc(GOV(other).short)}'s budget calendar</a>.` : ''}</p>` };
    }
    const doc = (k) => (B.documents || {})[k] || {};
    const oldLink = (text, section) => {
      const d = doc('old_rules'), page = (d.section_pages || {})[section], owner = `${esc(V('self_possessive'))} ${esc(d.title)}`;
      return `<a class="src cite" href="${esc(d.url)}#page=${page}" target="_blank" rel="noopener" title="Read it in the ${owner}" aria-label="${esc(text)}: open the ${owner} at that page">${text}</a>`;
    };
    const proj = projectionYears();
    const slots = {
      timeline: () => calTimeline(),
      timeline_steps: () => calStepList(),
      limit_test: () => calLimitTest(),
      projections_note: () => (proj.length ? ` This site shows ${esc(V('self_possessive'))} ${rangeText(proj)} estimates as <a href="${termHref('term-projection')}">Projection</a> at the end of its multi-year charts and tables.` : ''),
      cite: (s) => cite(s),
      old_link: (k) => (k === 'government' ? oldLink(`${esc(doc('old_rules').link_text || doc('old_rules').title)}`, 'government') : k === 'budget' ? oldLink('the same statements', 'budget') : ''),
    };
    /* The page's markup is written in content/calendar.yaml with its data-driven parts marked:
       [[8.05(e)]] a citation, [[8.05(e)|link text]] with its own text, {charter_title} / {old_rules_title} a document's
       title, {{timeline}} (the "Next:" line and the year strip), {{timeline_steps}} (the step list), {{limit_test}}, {{projections_note}}, {{old_link:government}}, {{old_link:budget}}. */
    const fill = (html) => html
      .replace(/\{\{(\w+)(?::([\w.()]+))?\}\}/g, (m, k, arg) => (slots[k] ? slots[k](arg) : ''))
      .replace(/\{(\w+)_title\}/g, (m, k) => (doc(k) && doc(k).title ? esc(doc(k).title) : m))
      .replace(/\[\[([^\]]+)\]\]/g, (m, inner) => {
        const [secs, text] = inner.split('|');
        return text ? cite(secs.trim(), esc(text)) : cites(...secs.split(',').map((x) => x.trim()).filter(Boolean));
      });
    const panels = (B.sections || []).filter((x) => (x.page || 'calendar') === which);
    const body = panels.map((x) => fill(x.html)).join('\n      ');
    return { html: `<header class="page-head"><h1 id="page-h" tabindex="-1">${esc(meta.title)}</h1>
        <p class="lede-sm">${fill(meta.intro || '')}</p></header>
      ${body}${meta.footer ? '\n' + fill(meta.footer) : ''}`, after: mountLimitExample };
  }


  /* Theme: follows the device until the visitor clicks the toggle; then an explicit choice is saved and set as
     data-theme on <html> (the CSS and the inline script in index.html's <head> use it). Storage may be blocked. */
  const isDark = () => matchMedia('(prefers-color-scheme: dark)').matches;
  const currentTheme = () => document.documentElement.dataset.theme || (isDark() ? 'dark' : 'light');
  let appliedTheme = currentTheme();
  function applyTheme(redraw = true) {
    const t = currentTheme();
    appliedTheme = t;
    document.querySelector('meta[name=color-scheme]')?.setAttribute('content', document.documentElement.dataset.theme || 'light dark');
    const next = t === 'dark' ? 'light' : 'dark';
    $('theme-toggle')?.setAttribute('aria-label', `Switch to ${next} theme`);
    $('theme-toggle')?.setAttribute('title', `Switch to ${next} theme`);
    if ($('theme-label')) $('theme-label').textContent = next === 'dark' ? 'Dark' : 'Light';
    loadTokens();
    if (window.Chart) Chart.defaults.color = MUTED;
    if (redraw) onRoute(false);
  }
  /* The OS can flip the theme while this tab is in the background, and a resumed tab can miss the matchMedia
     change event: the CSS has already switched, so re-read the tokens when the tab becomes visible or is restored. */
  const reapplyTheme = () => { if (currentTheme() !== appliedTheme) applyTheme(); };
  document.addEventListener('visibilitychange', () => { if (!document.hidden) reapplyTheme(); });
  window.addEventListener('pageshow', () => reapplyTheme());
  /* Phones fold the jump search behind #search-toggle (styles.css shows the button below 768px only). Opening it puts the
     cursor in the field; Escape in an empty field, or the button again, folds it and returns focus to the button. */
  function initSearchToggle() {
    const btn = $('search-toggle'), box = $('jump-search'), input = $('jump-input');
    if (!btn || !box || !input) return;
    const set = (open) => { box.classList.toggle('is-open', open); btn.setAttribute('aria-expanded', String(open)); };
    btn.addEventListener('click', () => {
      const open = btn.getAttribute('aria-expanded') !== 'true';
      set(open);
      if (open) input.focus(); else btn.focus();
    });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && !input.value && getComputedStyle(btn).display !== 'none') { set(false); btn.focus(); }
    });
  }
  function initThemeToggle() {
    $('theme-toggle')?.addEventListener('click', () => {
      const next = currentTheme() === 'dark' ? 'light' : 'dark';
      document.documentElement.dataset.theme = next;
      try { localStorage.setItem('theme', next); } catch (e) { /* storage blocked: the choice lasts for this visit */ }
      applyTheme();
    });
    applyTheme(false);
  }

  /* ---------- governments ----------
     web/data/manifest.json (scripts/manifest.py) lists each government with data: name, wording, funds, features and data/PDF
     paths. Each is loaded once, on first visit, and kept; switching swaps D, O, CH, ST and the caches, then re-renders the route. */
  const ENTCACHE = {};
  async function loadEntity(id) {
    const e = GOV(id);
    if (!e) return false;
    try {
      if (!ENTCACHE[id]) {
        const get = (f) => fetch(`${e.data_path}${f}`, { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
        // changes.json feeds "What changed", staffing.json the Staff section, fund_balance_gaap.json the audited balances;
        // each is optional (a government lists the ones it has under government.yaml `data_files.eager`).
        const has = (f) => e.files.includes(f);
        const [ch, st, gb] = await Promise.all([has('changes') ? get('changes.json') : null, has('staffing') ? get('staffing.json') : null, has('fund_balance_gaap') ? get('fund_balance_gaap.json') : null]);
        const res = await fetch(`${e.data_path}budget.json`, { cache: 'no-cache' });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const d = await res.json();
        // The projections book's printed section and fund totals join the others, so totalOf() shows them as printed.
        if (d.projection) d.printed = d.printed.concat(d.projection.printed);
        ENTCACHE[id] = { D: d, O: d.org, CH: ch, ST: st, GB: gb, rowCache: new Map(), memberCache: new Map() };
      }
    } catch (err) {
      $('view').innerHTML = `<header class="page-head"><h1>Could not load the budget data</h1><p class="muted">budget data: ${esc(err.message)}. If you opened index.html from disk, serve the folder over HTTP instead.</p></header>`;
      return false;
    }
    const c = ENTCACHE[id];
    ENT = id; D = c.D; O = c.O; CH = c.CH; ST = c.ST; GB = c.GB; POS = c.POS; rowCache = c.rowCache; memberCache = c.memberCache; jumpIndex = null; bookGroupNames = null; BTA = undefined; // the next government fetches its own monthly reports
    const { site } = BASE;
    CFG = { ...e, contact_email: site.contact_email, repository: site.repository, site_title: SITE + (e.title_suffix || ''),
      fund_label: Object.fromEntries(e.fund_names) };
    DEFAULT_FUND = D.funds.includes(CFG.primary_fund) ? CFG.primary_fund : '';
    try { localStorage.setItem('entity', e.route); } catch (err) { /* the choice lasts for this visit */ }
    applyChrome();
    renderAbout();
    return true;
  }
  /* The name, disclaimer, footer and contents links follow the government. */
  function applyChrome() {
    document.documentElement.setAttribute('data-entity', CFG.route);
    document.title = pageTitle('Overview');
    $('wordmark').textContent = SITE; $('wordmark').setAttribute('href', eh(''));
    document.querySelector('meta[name=description]')?.setAttribute('content', CFG.description || BASE.site.description || '');
    $('footer-text').textContent = CFG.footer;
    if (CFG.tagline) $('tagline').textContent = CFG.tagline;
    if (CFG.contact_email) $('footer-contact').innerHTML = `Questions or corrections: <a href="mailto:${esc(CFG.contact_email)}">${esc(CFG.contact_email)}</a>`;
    // A government with exactly one project page (manifest `projects`, from scripts/build_projects.py) lists it in the
    // header, under its own project's name; two projects would need a page that lists them first, so the entry stays hidden.
    const oneProject = (CFG.projects || []).length === 1 ? CFG.projects[0] : null;
    const nav = { home: eh(''), changes: eh('changes'), capital: eh('capital'), tax: eh('tax'), about: eh('about'), terms: eh('terms'), projection: eh('budget-projection'), calendar: eh('budget-calendar'), 'home-rule': eh('home-rule'), balance: eh('fund-balance'), project: oneProject ? eh(`project/${oneProject.slug}`) : eh('') };
    document.querySelectorAll('#site-nav a[data-nav]').forEach((a) => {
      a.setAttribute('href', nav[a.dataset.nav]);
      if (a.dataset.nav === 'calendar') { // only a government with a budget calendar, under the name its calendar gives itself
        a.closest('li').hidden = !has('budget_calendar');
        a.textContent = CFG.calendar?.nav_label || '';
      }
      if (a.dataset.nav === 'projection') { // only a government whose build wrote projection.json, under content/projection.yaml `nav`
        a.closest('li').hidden = !has('budget_projection');
        a.textContent = CFG.projection?.nav || '';
      }
      if (a.dataset.nav === 'home-rule') { // only a calendar file that has the second page; under the name it gives itself
        a.closest('li').hidden = !CFG.calendar?.home_rule;
        a.textContent = CFG.calendar?.home_rule?.nav_label || '';
      }
      if (a.dataset.nav === 'balance') a.closest('li').hidden = !CFG.fund_balance_page; // a government whose forms print a Fund Balance and a debt schedule has the page
      if (a.dataset.nav === 'capital') { // only a government whose build wrote capital.json (manifest features.capital)
        a.closest('li').hidden = !has('capital');
        a.textContent = CFG.text?.capital_nav || 'Capital Plan';
      }
      if (a.dataset.nav === 'project') { // only a government with exactly one project page, under the name its government gives it
        a.closest('li').hidden = !oneProject;
        a.textContent = oneProject ? (CFG.text?.project_nav || oneProject.title) : '';
      }
      if (a.dataset.nav === 'tax') a.closest('li').hidden = !TAXR?.rates?.length || !has('tax_estimate'); // What would you pay? needs web/data/tax_rates.json and the government's tax_estimate feature
      // An entry this government has no page for stays hidden and carries no address: `hidden` alone leaves a link in the
      // page for screen readers, crawlers and "find links" tools, and it opens "Page not found" (reader review B2).
      if (a.closest('li').hidden) a.removeAttribute('href');
    });
    // The Jump to… box names the government's own levels where its words give a sentence (kinds/<kind>.yaml text
    // `jump_label`, `jump_placeholder`); otherwise index.html's own words stay.
    const ji = $('jump-input'), jl = document.querySelector('label[for="jump-input"]');
    if (ji) { ji.dataset.ph = ji.dataset.ph || ji.placeholder; ji.placeholder = SENT('jump_placeholder') || ji.dataset.ph; }
    if (jl) { jl.dataset.t = jl.dataset.t || jl.textContent; jl.textContent = SENT('jump_label') || jl.dataset.t; }
    const st = $('search-toggle'); // the phone's search button is named after the field it opens
    if (st && jl) { st.setAttribute('aria-label', jl.textContent); st.setAttribute('title', jl.textContent); }
    jumpIndexReset();
  }
  const jumpIndexReset = () => { jumpIndex = null; const i = $('jump-input'); if (i) i.value = ''; };
  /* The government switch (one tab per government with data, in site.yaml order; none with one government): each tab opens
     the same kind of page in that government (the overview, What changed, About…). */
  function buildSwitch() {
    const sw = $('entity-switch'), ids = govIds();
    if (ids.length < 2) { sw.remove(); return; } // one government: no switch
    sw.innerHTML = ids.map((id) => `<a href="${ehFor(id)}" data-entity="${esc(GOV(id).route)}">${esc(GOV(id).label)}</a>`).join('');
  }
  function renderSwitch() {
    const tail = route.name === 'changes' ? 'changes' : route.name === 'about' ? 'about' : route.name === 'corrections' ? 'corrections' : route.name === 'terms' ? 'terms' : route.name === 'capital' ? 'capital' : route.name === 'staff-roles' ? 'staff-roles' : route.name === 'calendar' ? 'budget-calendar' : route.name === 'home-rule' ? 'home-rule' : route.name === 'balance' ? 'fund-balance' : route.name === 'tax' ? 'tax' : route.name === 'project' ? `project/${route.slug}` : route.name === 'detail' ? route.slug : '';
    document.querySelectorAll('#entity-switch a').forEach((a) => {
      const id = govIds().find((g) => GOV(g).route === a.dataset.entity);
      // A page the other government has no counterpart for: the School's Fund balance page maps to the other government's
      // reserve view (its Fund list entry), as that government's own address for the page would send the reader.
      const toReserve = tail === 'fund-balance' && !GOV(id).fund_balance_page && GOV(id).reserve_name;
      // A page the other government does not have lands on its Overview, not on "Page not found" (the same tests the
      // routes and the header nav use: its features, its calendar block, its tax rates).
      const g = GOV(id), feats = g.features || {};
      const lacks = (tail === 'capital' && !feats.capital) || (tail === 'staff-roles' && !feats.roles) || (tail === 'home-rule' && !g.calendar?.home_rule) || (tail === 'budget-calendar' && !feats.budget_calendar)
        || (tail === 'tax' && !(feats.tax_estimate && TAXR?.rates?.length)) || (route.name === 'project' && !(g.projects || []).some((p) => `project/${p.slug}` === tail))
        || (route.name === 'detail' && !detailPageExistsFor(id, tail)); // a detail page the other government does not have: its Overview, not "Page not found"
      a.setAttribute('href', ehFor(id, toReserve ? `?f=${encodeURIComponent(GOV(id).reserve_name)}` : lacks ? '' : tail));
      if (id === ENT) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
    });
  }

  async function boot() {
    try {
      BASE = await (await fetch('/data/manifest.json', { cache: 'no-cache' })).json();
    } catch (err) {
      $('view').innerHTML = `<header class="page-head"><h1>Could not load the budget data</h1><p class="muted">manifest: ${esc(err.message)}. If you opened index.html from disk, serve the folder over HTTP instead.</p></header>`;
      return;
    }
    SITE = BASE.site.title;
    // Data and PDF paths from the site's root: every address (/<route>/department/…/) is the same page at another depth.
    Object.values(BASE.governments).forEach((g) => { g.data_path = rootPath(g.data_path); g.pdf_path = rootPath(g.pdf_path); });
    // An old #/… address opens the same view at its path (replacing the entry, so Back does not return to the hash).
    if (location.hash.startsWith('#/')) history.replaceState(null, '', oldHashPath(location.hash));
    buildSwitch();
    // The tax estimate page's rates (a few hundred bytes, shared by every government): optional, so a missing file
    // only hides the page's links.
    const TE = BASE.site.tax_estimate;
    if (TE?.rates) TAXR = await fetch(rootPath(TE.rates), { cache: 'no-cache' }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
    // An older build remembered the fold as `controlsOpen` in storage; the bar now always starts folded, so drop the key.
    try { localStorage.removeItem('controlsOpen'); } catch (e) { /* no storage */ }
    // The bare address (/) opens the government the visitor last chose (saved by its route); any /<route>/... address
    // says which one it means.
    if (location.pathname === '/') {
      let saved = null;
      try { saved = localStorage.getItem('entity'); } catch (e) { /* no storage */ }
      const id = govIds().find((g) => GOV(g).route === saved);
      if (id && id !== BASE.site.default_government) history.replaceState(null, '', ehFor(id) + location.search);
    }
    if (!(await loadEntity(parseHash().ent))) return;
    loadTokens();
    if (window.Chart) { Chart.defaults.font.family = getComputedStyle(document.documentElement).getPropertyValue('--font').trim(); Chart.defaults.font.size = 13; Chart.defaults.color = MUTED; }
    // Charts are drawn on canvas, so wait for the web font before the first draw (but never more than 1.5s).
    await Promise.race([document.fonts?.ready, new Promise((r) => setTimeout(r, 1500))]);
    // Light/dark follows the device; redraw the charts in the new colors when it changes.
    matchMedia('(prefers-color-scheme: dark)').addEventListener?.('change', () => applyTheme());
    initThemeToggle();
    initSearchToggle();
    wire();
    initJump();
    $('site-footer').hidden = false; // shown only once there is something to show; About appears on its own page
    // The first paint is a new page when the address carries a `?s=` section link: it opens at that section (see
    // onRoute). Without one it is `null`: a page the reader reloaded mid-scroll stays where they were.
    onRoute(new URLSearchParams(location.search).has('s') ? true : null);
  }
  boot();
})();
