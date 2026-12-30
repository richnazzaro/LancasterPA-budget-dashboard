import argparse
import asyncio
import json
import os
import tempfile
import time
import urllib.parse
from collections import deque
from pathlib import Path
from playwright.async_api import async_playwright

BASE = 'https://budget.nazwel.net'
ROOT = Path(__file__).resolve().parent.parent
OUT = Path(os.environ.get('TMPDIR') or tempfile.gettempdir()) / 'lancaster-calculated-figures'
OUT.mkdir(parents=True, exist_ok=True)

GOVS = {
    'City': {'id': 'lancaster-city', 'route': 'city', 'budget': 'web/data/budget.json'},
    'County': {'id': 'lancaster-county', 'route': 'county', 'budget': 'web/data/county/budget.json'},
    'School': {'id': 'lancaster-sd', 'route': 'school', 'budget': 'web/data/lancaster-sd/budget.json'},
}
DETAIL_SLUGS = ['staff', 'debt-and-pensions', 'funds', 'income-sources', 'departments', 'spending-so-far', 'per-resident']

EXTRACT_JS = r'''() => {
  const root = document.querySelector('#view');
  const clean = (s) => (s || '').replace(/\s+/g, ' ').trim();
  const hasNumber = (s) => /\d/.test(s || '');
  const isYearLabel = (s) => /^\d{4}([–-]\d{2,4})?\s*(Budget|Actual|Projected|Revised|Proposed|Amended|Adopted)?$/i.test((s || '').trim());
  const labelFor = (el) => {
    const row = el.closest('tr');
    if (row) {
      const table = row.closest('table');
      const cells = [...row.children];
      const cell = el.closest('td,th');
      const idx = cell ? cells.indexOf(cell) : -1;
      const rowLabel = clean(row.querySelector('th[scope="row"]')?.textContent || cells[0]?.textContent || '');
      const headRow = table?.querySelector('thead tr');
      const colLabel = headRow && idx >= 0 ? clean(headRow.children[idx]?.textContent) : '';
      const panel = el.closest('.panel, section');
      const heading = clean(panel?.querySelector('h1,h2,h3,.panel-title')?.textContent).slice(0, 120);
      const caption = clean(table?.querySelector('caption')?.textContent).slice(0, 120);
      const rowKind = row.classList.contains('bta-total') ? 'total' : (row.querySelector('th[scope="row"] a') ? 'bureau' : '');
      const rowLink = row.querySelector('th[scope="row"] a')?.href || '';
      const after = clean(el.nextSibling?.textContent).slice(0, 100);
      const label = [heading, caption, rowKind, rowLink, rowLabel, colLabel, after].filter(Boolean).join(' — ');
      return label || clean(row.textContent).slice(0, 300) || '(row label unavailable)';
    }
    const panel = el.closest('.panel, section, header');
    const heading = panel?.querySelector('h1,h2,h3,.panel-title,.total-label')?.textContent;
    const container = el.closest('p,li,td,th,div');
    const text = clean(container?.textContent).slice(0, 400);
    const after = clean(el.nextSibling?.textContent).slice(0, 100);
    return [clean(heading), text, after].filter(Boolean).join(' — ') || clean(el.textContent).slice(0, 200) || '(label unavailable)';
  };
  const contextFor = (el) => {
    const row = el.closest('tr');
    const base = clean((row || el.closest('p,li,td,th'))?.textContent);
    if (!row) {
      const parent = clean(el.parentElement?.textContent);
      const after = clean(el.nextSibling?.textContent).slice(0, 100);
      const before = clean(el.previousSibling?.textContent).slice(0, 100);
      return [parent, before, after].filter(Boolean).join(' | ').slice(0, 600);
    }
    const rowKind = row.classList.contains('bta-total') ? 'total' : (row.querySelector('th[scope="row"] a') ? 'bureau' : '');
    const rowLink = row.querySelector('th[scope="row"] a')?.href || '';
    const meta = [rowKind, rowLink].filter(Boolean).join(' | ');
    const sources = [...row.querySelectorAll('a.src')].map(a => a.href).filter(Boolean).join(' | ');
    const parent = clean(el.parentElement?.textContent);
    const after = clean(el.nextSibling?.textContent).slice(0, 100);
    const before = clean(el.previousSibling?.textContent).slice(0, 100);
    return (base + (meta ? ' | ' + meta : '') + (sources ? ' | ' + sources : '') + ' | ' + [parent, before, after].filter(Boolean).join(' | ')).slice(0, 1000);
  };
  const rows = [];
  const skipped = [];
  const pairedLinks = new Set();
  const handledCells = new Set();
  const add = (el, link, type) => {
    if (el.closest('.explain-item, .explain-panel, .controls, nav, footer')) return;
    const cell = el.closest('td,th');
    if (cell) handledCells.add(cell);
    let shown = link ? clean(link.textContent) : '';
    let source = link ? link.href : '(none on page)';
    if (!link) {
      let prev = el.previousSibling;
      while (prev && prev.nodeType === 3 && !prev.textContent.trim()) prev = prev.previousSibling;
      if (prev) {
        if (prev.nodeType === 1) {
          if (prev.matches('a.src')) { shown = clean(prev.textContent); source = prev.href; }
          else shown = clean(prev.textContent);
        } else if (prev.nodeType === 3) {
          shown = clean(prev.textContent);
        }
      }
      if (!shown) shown = clean(el.parentElement?.textContent).replace(/calculated$/i, '').trim();
    }
    if (!hasNumber(shown) || isYearLabel(shown)) {
      skipped.push({type, shown, context: clean(el.parentElement?.textContent).slice(0, 200)});
      return;
    }
    rows.push({
      figure_label: labelFor(el),
      figure_shown: shown,
      source_link: source || '(none on page)',
      marker_type: type,
      context: contextFor(el)
    });
  };
  for (const tag of root.querySelectorAll('.calc-tag')) {
    if (tag.classList.contains('calc-head') || tag.closest('th[scope="col"], thead')) continue;
    let prev = tag.previousSibling;
    while (prev && prev.nodeType === 3 && !prev.textContent.trim()) prev = prev.previousSibling;
    let calculatedLink = null;
    if (prev && prev.nodeType === 1) {
      if (prev.matches('a.src[href*="term-calculated"]')) calculatedLink = prev;
      else calculatedLink = prev.querySelector('a.src[href*="term-calculated"]');
    }
    if (calculatedLink) {
      pairedLinks.add(calculatedLink);
      add(calculatedLink, calculatedLink, 'calculated link+tag');
    } else {
      let sourceLink = null;
      let p = tag.previousSibling;
      while (p) {
        if (p.nodeType === 1) {
          if (p.matches('a.src')) { sourceLink = p; break; }
          const nested = p.querySelector('a.src');
          if (nested) { sourceLink = nested; break; }
        }
        p = p.previousSibling;
      }
      if (sourceLink && sourceLink.matches('a.src[href*="term-calculated"]')) {
        pairedLinks.add(sourceLink);
        add(sourceLink, sourceLink, 'calculated link+tag');
      } else {
        add(tag, sourceLink, 'calculated tag');
      }
    }
  }
  for (const link of root.querySelectorAll('a.src[href*="term-calculated"]')) {
    if (!pairedLinks.has(link)) add(link, link, 'calculated link');
  }
  for (const tag of root.querySelectorAll('.calc-tag.calc-head')) {
    const th = tag.closest('th');
    const table = th?.closest('table');
    const headRow = table?.querySelector('thead tr');
    if (!th || !table || !headRow) continue;
    let idx = 0;
    for (const h of headRow.children) {
      if (h === th) break;
      idx += h.colSpan || 1;
    }
    const bodyRows = table.querySelectorAll('tbody tr');
    const scanRows = bodyRows.length ? [...bodyRows] : [...table.querySelectorAll('tr')].filter(r => !r.closest('thead'));
    for (const row of scanRows) {
      let col = 0, cell = null;
      for (const c of row.children) {
        const span = c.colSpan || 1;
        if (col <= idx && col + span > idx) { cell = c; break; }
        col += span;
      }
      if (!cell || handledCells.has(cell) || (cell.colSpan || 1) > 1) continue;
      handledCells.add(cell);
      const shown = clean(cell.textContent).replace(/calculated$/i, '').trim();
      if (!hasNumber(shown) || isYearLabel(shown)) continue;
      const source = cell.querySelector('a.src')?.href || '(none on page)';
      rows.push({
        figure_label: labelFor(cell),
        figure_shown: shown,
        source_link: source,
        marker_type: 'calculated column',
        context: contextFor(cell)
      });
    }
  }
  const selects = [...document.querySelectorAll('select[data-sel]')].map(sel => ({
    sel: sel.dataset.sel,
    value: sel.value,
    options: [...sel.options].map(o => ({value: o.value, disabled: o.disabled}))
  }));
  const viewText = clean(root?.textContent).slice(0, 500);
  return {title: document.title, url: location.href, path: location.pathname, viewText, notFound: /Page not found/i.test(viewText), selects, rows, skipped};
}'''


def select_by(selects, name):
    return next((s for s in selects if s['sel'] == name), None)


def normalize_path(path: str) -> str:
    if path != '/' and not path.endswith('/'):
        return path + '/'
    return path


def state_key(path: str, selects):
    path = normalize_path(path)
    ym = select_by(selects, 'ym')
    y = select_by(selects, 'y')
    m = select_by(selects, 'm')
    f = select_by(selects, 'f')
    k = select_by(selects, 'k')
    parts = [path]
    if ym:
        parts.append(ym['value'])
    elif y:
        parts.append('y=' + y['value'])
        if m:
            parts.append('m=' + m['value'])
    if f:
        parts.append('f=' + (f['value'] or 'all'))
    if k:
        parts.append('k=' + k['value'])
    return '|'.join(parts)


def make_url(path, y=None, m=None, f=None, k=None, year=None):
    path = normalize_path(path)
    q = {}
    if year is not None:
        q['y'] = year
    if y is not None:
        q['y'] = y
    if m is not None:
        q['m'] = m
    if f is not None:
        q['f'] = 'all' if f == '' else f
    if k is not None:
        q['k'] = k
    qs = urllib.parse.urlencode(q)
    return BASE + path + ('?' + qs if qs else '')


def neighbors(path, selects):
    path = normalize_path(path)
    out = []
    ym = select_by(selects, 'ym')
    ysel = select_by(selects, 'y')
    msel = select_by(selects, 'm')
    fsel = select_by(selects, 'f')
    ksel = select_by(selects, 'k')
    current_f = fsel['value'] if fsel else None
    current_k = ksel['value'] if ksel else None
    if ym:
        current = ym['value'].split('|', 1)
        for opt in ym['options']:
            if opt['disabled']:
                continue
            yy, mm = opt['value'].split('|', 1)
            out.append(make_url(path, y=yy, m=mm, f=current_f, k=current_k))
        if fsel:
            for opt in fsel['options']:
                if opt['disabled']:
                    continue
                out.append(make_url(path, y=current[0], m=current[1], f=opt['value'], k=current_k))
    elif ysel:
        for opt in ysel['options']:
            if opt['disabled']:
                continue
            out.append(make_url(path, year=opt['value'], m=msel['value'] if msel else None, f=current_f, k=current_k))
        if fsel:
            for opt in fsel['options']:
                if opt['disabled']:
                    continue
                out.append(make_url(path, year=ysel['value'], m=msel['value'] if msel else None, f=opt['value'], k=current_k))
    elif fsel:
        for opt in fsel['options']:
            if opt['disabled']:
                continue
            out.append(make_url(path, f=opt['value'], k=current_k))
    if msel:
        for opt in msel['options']:
            if opt['disabled']:
                continue
            out.append(make_url(path, year=ysel['value'] if ysel else None, m=opt['value'], f=current_f, k=current_k))
    if ksel:
        for opt in ksel['options']:
            if opt['disabled']:
                continue
            out.append(make_url(path, year=ysel['value'] if ysel else None, m=ym['value'].split('|', 1)[1] if ym else (msel['value'] if msel else None), f=current_f, k=opt['value']))
    return out


def seed_urls(gov, seed):
    cfg = GOVS[gov]
    route = cfg['route']
    budget = json.loads((ROOT / cfg['budget']).read_text())
    manifest = json.loads((ROOT / 'web/data/manifest.json').read_text())
    g = manifest['governments'][cfg['id']]
    features = g.get('features', {})
    urls = []
    if seed in ('all', 'main', 'home'):
        urls.append(BASE + f'/{route}/')
    if seed in ('all', 'main'):
        urls.append(BASE + f'/{route}/changes/')
        urls.extend(BASE + f'/{route}/{slug}/' for slug in DETAIL_SLUGS)
    if seed in ('all', 'dept'):
        for dept in budget['org']['departments']:
            urls.append(BASE + f'/{route}/department/{dept["slug"]}/')
    if seed in ('all', 'bureau'):
        for unit in budget['org']['units']:
            dept_slug = budget['org']['departments'][unit['dept']]['slug']
            urls.append(BASE + f'/{route}/department/{dept_slug}/bureau/{unit["slug"]}/')
    if seed in ('all', 'special'):
        urls.extend([BASE + f'/{route}/fund-balance/', BASE + f'/{route}/tax/'])
        if features.get('capital'):
            urls.append(BASE + f'/{route}/capital/')
        if features.get('budget_projection'):
            urls.append(BASE + f'/{route}/budget-projection/')
        if features.get('roles'):
            urls.append(BASE + f'/{route}/staff-roles/')
        for project in g.get('projects', []):
            urls.append(BASE + f'/{route}/project/{project["slug"]}/')
    return list(dict.fromkeys(urls))


async def worker(page, url):
    try:
        await page.goto(url, wait_until='domcontentloaded', timeout=30000)
        try:
            await page.wait_for_load_state('networkidle', timeout=10000)
        except Exception:
            pass
        await page.wait_for_timeout(150)
        data = await page.evaluate(EXTRACT_JS)
        return {'url': url, 'data': data}
    except Exception as e:
        return {'url': url, 'error': repr(e)}


async def crawl(gov, seed, concurrency, max_pages, output, resume=False):
    seeds = seed_urls(gov, seed)
    output.parent.mkdir(parents=True, exist_ok=True)
    row_output = output.with_suffix('.rows.jsonl')
    queue = deque()
    queued = set()
    visited = set()
    skipped = set()
    errors = []
    page_log = []
    row_count = 0
    if resume and output.exists():
        with output.open(encoding='utf-8') as f:
            for line in f:
                entry = json.loads(line)
                page_log.append(entry)
                if entry.get('status') == 'ok':
                    visited.add(entry['key'])
                    for nxt in neighbors(entry['path'], entry['selects']):
                        if nxt not in queued:
                            queued.add(nxt)
                            queue.append(nxt)
                elif entry.get('status') == 'not found':
                    skipped.add(entry['key'])
                elif entry.get('status') == 'error':
                    errors.append(entry)
        if row_output.exists():
            with row_output.open(encoding='utf-8') as rf:
                row_count = sum(1 for _ in rf)
        for url in seeds:
            if url not in queued:
                queued.add(url)
                queue.append(url)
        mode = 'a'
    else:
        for url in seeds:
            queued.add(url)
            queue.append(url)
        output.write_text('')
        row_output.write_text('')
        mode = 'w'
    start = time.time()
    with output.open(mode, encoding='utf-8') as f:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context()
            pages = [await context.new_page() for _ in range(concurrency)]
            free_pages = deque(pages)
            pending = set()
            task_pages = {}
            while queue or pending:
                while queue and free_pages and (max_pages is None or len(visited) < max_pages):
                    url = queue.popleft()
                    page = free_pages.popleft()
                    task = asyncio.create_task(worker(page, url))
                    pending.add(task)
                    task_pages[task] = page
                if not pending:
                    break
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    page = task_pages.pop(task)
                    free_pages.append(page)
                    result = task.result()
                    url = result['url']
                    if 'error' in result:
                        errors.append({'url': url, 'error': result['error']})
                        page_log.append({'url': url, 'status': 'error', 'error': result['error']})
                        f.write(json.dumps(page_log[-1], ensure_ascii=False) + '\n')
                        f.flush()
                        continue
                    data = result['data']
                    key = state_key(data['path'], data['selects'])
                    if key in visited or key in skipped:
                        continue
                    if data['notFound']:
                        skipped.add(key)
                        entry = {'url': url, 'key': key, 'status': 'not found', 'title': data['title']}
                        page_log.append(entry)
                        f.write(json.dumps(entry, ensure_ascii=False) + '\n')
                        f.flush()
                        continue
                    visited.add(key)
                    row_count += len(data['rows'])
                    entry = {
                        'url': url,
                        'final_url': data['url'],
                        'key': key,
                        'status': 'ok',
                        'title': data['title'],
                        'path': data['path'],
                        'selects': data['selects'],
                        'rows': len(data['rows']),
                        'skipped_markers': len(data['skipped']),
                    }
                    page_log.append(entry)
                    f.write(json.dumps(entry, ensure_ascii=False) + '\n')
                    f.flush()
                    # Rows are also stored in a separate JSONL file for assembly.
                    with row_output.open('a', encoding='utf-8') as rf:
                        for i, row in enumerate(data['rows']):
                            row.update({'page_url': data['url'], 'title': data['title'], 'state_key': key, 'occurrence': i})
                            rf.write(json.dumps(row, ensure_ascii=False) + '\n')
                    for nxt in neighbors(data['path'], data['selects']):
                        if nxt not in queued:
                            queued.add(nxt)
                            queue.append(nxt)
                    if len(visited) % 50 == 0:
                        print(gov, seed, 'states', len(visited), 'rows', row_count, 'queue', len(queue), 'elapsed', round(time.time() - start, 1), flush=True)
                    if max_pages is not None and len(visited) >= max_pages:
                        while queue:
                            queue.popleft()
                        break
            await browser.close()
    summary = {
        'gov': gov,
        'seed': seed,
        'states': len(visited),
        'skipped': len(skipped),
        'rows': row_count,
        'errors': len(errors),
        'queue_remaining': len(queue),
        'duration_seconds': round(time.time() - start, 1),
        'output': str(output),
        'rows_output': str(row_output),
    }
    output.with_suffix('.summary.json').write_text(json.dumps(summary, indent=2))
    print('SUMMARY', json.dumps(summary), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--gov', choices=list(GOVS), required=True)
    parser.add_argument('--seed', choices=['all', 'main', 'home', 'dept', 'bureau', 'special'], default='all')
    parser.add_argument('--concurrency', type=int, default=4)
    parser.add_argument('--max-pages', type=int)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    output = args.output or OUT / f'{args.gov.lower()}-{args.seed}.jsonl'
    asyncio.run(crawl(args.gov, args.seed, args.concurrency, args.max_pages, output, args.resume))


if __name__ == '__main__':
    main()
