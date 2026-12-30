#!/usr/bin/env python3
"""Validate the per-row calculated-figure inventory and its source hashes.

CI runs this script without writing and fails when the committed CSV or its
metadata is stale. Regenerate locally with scripts/crawl_calculated_figures.py
and scripts/assemble_calculated_figures.py; this script never writes.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

FIELDS = [
    'government', 'page_url', 'page_type', 'year', 'measure', 'fund', 'kind',
    'marker_type', 'figure_label', 'figure_shown', 'source_link', 'context',
    'source_page_text_excerpt', 'recomputed', 'verdict', 'note', 'checked',
]
CSV_PATH = Path('docs/history/calculated-figures.csv')
META_PATH = Path('docs/history/calculated-figures.meta.json')
SOURCE_FILES = [
    'web/app.js',
    'web/data/manifest.json',
    'web/data/budget.json',
    'web/data/county/budget.json',
    'web/data/lancaster-sd/budget.json',
    'scripts/crawl_calculated_figures.py',
    'scripts/assemble_calculated_figures.py',
]
GOVS = ['City', 'County', 'School District']
REQUIRED = ['government', 'page_url', 'page_type', 'figure_label', 'figure_shown', 'source_link', 'marker_type', 'verdict']


def sha256(path: Path) -> str:
    if path.suffix == '.json':
        data = json.loads(path.read_text(encoding='utf-8'))
        if isinstance(data, dict):
            data.pop('generated', None)
        payload = json.dumps(data, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        return hashlib.sha256(payload).hexdigest()
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    root = args.root.resolve()
    csv_path = root / CSV_PATH
    meta_path = root / META_PATH
    if not csv_path.exists():
        print(f'Missing {CSV_PATH}; generate it with the per-row crawler and assembler.')
        return 1
    if not meta_path.exists():
        print(f'Missing {META_PATH}; regenerate the inventory metadata.')
        return 1
    with csv_path.open(newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        rows = list(reader)
        fieldnames = reader.fieldnames
    if fieldnames != FIELDS:
        print(f'Unexpected CSV header: {fieldnames}')
        print(f'Expected: {FIELDS}')
        return 1
    if not rows:
        print('Calculated-figure inventory is empty.')
        return 1
    for line, row in enumerate(rows, 2):
        for field in REQUIRED:
            if not row[field]:
                print(f'{CSV_PATH}:{line}: missing {field}')
                return 1
        if row['checked'] not in ('', 'checked'):
            print(f'{CSV_PATH}:{line}: checked must be blank or checked')
            return 1
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    problems = []
    recorded_hashes = meta.get('source_sha256', {})
    for name in SOURCE_FILES:
        current = sha256(root / name)
        if recorded_hashes.get(name) != current:
            problems.append(f'{name} changed since the inventory was generated')
    if meta.get('row_count') != len(rows):
        problems.append(f"metadata row_count is {meta.get('row_count')}, CSV has {len(rows)}")
    counts = Counter(row['government'] for row in rows)
    if dict(counts) != meta.get('rows_by_government'):
        problems.append('rows_by_government in metadata does not match the CSV')
    for gov in GOVS:
        if not counts[gov]:
            problems.append(f'no rows for {gov}')
    if problems:
        print('Calculated-figure inventory is stale. Regenerate locally with:')
        print('  python scripts/crawl_calculated_figures.py --gov City')
        print('  python scripts/crawl_calculated_figures.py --gov County')
        print('  python scripts/crawl_calculated_figures.py --gov School')
        print('  python scripts/assemble_calculated_figures.py')
        for problem in problems:
            print(problem)
        return 1
    summary = ', '.join(f'{gov} {counts[gov]}' for gov in GOVS)
    print(f'Calculated-figure inventory is current: {len(rows)} rows ({summary}).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
