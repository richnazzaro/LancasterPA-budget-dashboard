import csv
import hashlib
import json
import os
import re
import tempfile
import urllib.parse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRATCH = Path(os.environ.get('TMPDIR') or tempfile.gettempdir()) / 'lancaster-calculated-figures'
OUT = ROOT / 'docs/history/calculated-figures.csv'
META_OUT = ROOT / 'docs/history/calculated-figures.meta.json'
DETAIL_SLUGS = ['staff', 'debt-and-pensions', 'funds', 'income-sources', 'departments', 'spending-so-far', 'per-resident']
SPECIAL_SLUGS = ['fund-balance', 'tax', 'capital', 'budget-projection', 'staff-roles']
GOVS = {
    'City': ('city-all.rows.jsonl', 'city'),
    'County': ('county-all.rows.jsonl', 'county'),
    'School District': ('school-all.rows.jsonl', 'school'),
}
FIELDS = [
    'government', 'page_url', 'page_type', 'year', 'measure', 'fund', 'kind',
    'marker_type', 'figure_label', 'figure_shown', 'source_link', 'context',
    'source_page_text_excerpt', 'recomputed', 'verdict', 'note', 'checked',
]


def normalize_path(path: str) -> str:
    if path != '/' and not path.endswith('/'):
        return path + '/'
    return path


def normalize_state_key(state_key: str) -> str:
    parts = state_key.split('|')
    return '|'.join([normalize_path(parts[0])] + parts[1:])


def canonical_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    path = normalize_path(parsed.path)
    return urllib.parse.urlunparse((parsed.scheme, parsed.netloc, path, parsed.params, parsed.query, parsed.fragment))


def page_type(path: str, route: str) -> str:
    path = normalize_path(path)
    if path in (f'/{route}/', f'/{route}') or path.endswith('/changes/'):
        return 'main'
    if any(path.endswith(f'/{slug}/') for slug in DETAIL_SLUGS):
        return 'main'
    if '/bureau/' in path:
        return 'bureau'
    if '/department/' in path:
        return 'department'
    if '/project/' in path or any(path.endswith(f'/{slug}/') for slug in SPECIAL_SLUGS):
        return 'special'
    return 'other'


def parse_state(state_key: str) -> tuple[str, str, str, str]:
    parts = state_key.split('|')
    rest = parts[1:]
    year = measure = fund = kind = ''
    i = 0
    if rest and re.fullmatch(r'\d{4}', rest[0] or ''):
        year = rest[0]
        i = 1
        if len(rest) > i and not rest[i].startswith(('f=', 'k=', 'y=', 'm=')):
            measure = rest[i]
            i += 1
    for part in rest[i:]:
        if part.startswith('y='):
            year = part[2:]
        elif part.startswith('m='):
            measure = part[2:]
        elif part.startswith('f='):
            fund = part[2:]
        elif part.startswith('k='):
            kind = part[2:]
    if fund == 'all':
        fund = 'All funds'
    return year, measure, fund, kind


def clean_label(value: str) -> str:
    value = re.sub(r'\s*calculated\b', '', value or '', flags=re.I)
    return re.sub(r'\s+', ' ', value).strip()


def sha256(path: Path) -> str:
    if path.suffix == '.json':
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            data.pop('generated', None)
        payload = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        return hashlib.sha256(payload).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    rows = []
    duplicates = []
    seen = set()
    for gov, (filename, route) in GOVS.items():
        path = SCRATCH / filename
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            normalized_state = normalize_state_key(r['state_key'])
            fingerprint = (r['figure_label'], r['figure_shown'], r['source_link'], r['marker_type'], r.get('context', ''))
            key = (gov, normalized_state, fingerprint)
            if key in seen:
                duplicates.append(key)
                continue
            seen.add(key)
            year, measure, fund, kind = parse_state(r['state_key'])
            canonical = canonical_url(r['page_url'])
            url_path = urllib.parse.urlparse(canonical).path
            rows.append({
                'government': gov,
                'page_url': canonical,
                'page_type': page_type(url_path, route),
                'year': year,
                'measure': measure,
                'fund': fund,
                'kind': kind,
                'marker_type': r['marker_type'],
                'figure_label': clean_label(r['figure_label']),
                'figure_shown': re.sub(r'\s*calculated\s*$', '', r['figure_shown'] or '', flags=re.I).strip(),
                'source_link': r['source_link'],
                'context': r.get('context', ''),
                'source_page_text_excerpt': '',
                'recomputed': '',
                'verdict': 'unverified',
                'note': 'numeric cell in a column labelled calculated' if r['marker_type'] == 'calculated column' else 'live DOM enumeration; source verification pending',
                'checked': '',
            })
    for r in rows:
        for field in ('government', 'page_url', 'figure_label', 'figure_shown', 'marker_type', 'verdict'):
            if not r[field]:
                raise ValueError(f'Missing {field}: {r}')
        if re.fullmatch(r'\d{4}([–-]\d{2,4})?\s*(Budget|Actual|Projected|Revised|Proposed|Amended|Adopted)?', r['figure_shown'], flags=re.I):
            raise ValueError(f'Year label treated as figure: {r}')
    with OUT.open('w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    source_files = [
        'web/app.js',
        'web/data/manifest.json',
        'web/data/budget.json',
        'web/data/county/budget.json',
        'web/data/lancaster-sd/budget.json',
        'scripts/crawl_calculated_figures.py',
        'scripts/assemble_calculated_figures.py',
    ]
    meta = {
        'crawl_utc': datetime.now(timezone.utc).isoformat(),
        'source_sha256': {name: sha256(ROOT / name) for name in source_files},
        'row_count': len(rows),
        'rows_by_government': dict(Counter(r['government'] for r in rows)),
        'rows_by_page_type': dict(Counter(r['page_type'] for r in rows)),
        'rows_by_marker_type': dict(Counter(r['marker_type'] for r in rows)),
        'duplicates_skipped': len(duplicates),
    }
    META_OUT.write_text(json.dumps(meta, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(meta, indent=2))
    print('CSV', OUT)
    print('META', META_OUT)


if __name__ == '__main__':
    main()
