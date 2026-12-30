#!/usr/bin/env python3
"""Regenerate or check the calculated-figure inventory from generated web/data.

CI runs this script without --write and fails when the committed CSV is stale.
The owner can regenerate it locally with --write; this script never commits.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

FIELDS = ['government', 'category', 'metric', 'value', 'value_type', 'method']
GOVS = ['City', 'County', 'School District']
BUDGET_PATHS = {
    'City': 'web/data/budget.json',
    'County': 'web/data/county/budget.json',
    'School District': 'web/data/lancaster-sd/budget.json',
}
CHANGE_PATHS = {
    'City': 'web/data/changes.json',
    'County': 'web/data/county/changes.json',
    'School District': 'web/data/lancaster-sd/changes.json',
}
MANIFEST_IDS = {'City': 'lancaster-city', 'County': 'lancaster-county', 'School District': 'lancaster-sd'}


def read_json(path: Path):
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def read_samples(path: Path) -> list[dict[str, str]]:
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def calc_for(samples: list[dict[str, str]], gov: str, page: str) -> float:
    vals = [int(s['calculated_total']) for s in samples if s['government'] == gov and s['page'] == page]
    if not vals:
        raise ValueError(f'Missing browser sample for {gov} {page}')
    return sum(vals) / len(vals)


def series_of(budget: dict) -> dict:
    series = dict(budget['series'])
    if budget.get('projection'):
        series.update(budget['projection'].get('series', {}))
    return series


def budget_views(budget: dict) -> tuple[int, int, int, int, int]:
    accounts = budget['accounts']
    org = budget['org']
    units = org['units']
    deps = org['departments']
    codes = org['codes']
    series = series_of(budget)
    main_per_route = 0
    dept_views = 0
    bureau_views = 0
    for key, s in series.items():
        rows = []
        for ai in s['a']:
            a = accounts[ai]
            unit = codes[a[0].split('-')[0]]
            rows.append({'fund': a[2], 'unit': unit, 'od': units[unit]['dept']})
        main_per_route += 1 + len(s.get('funds', [])) + (1 if budget.get('reserve') else 0)
        for dept in range(len(deps)):
            dept_views += len({r['fund'] for r in rows if r['od'] == dept})
        for unit in range(len(units)):
            if deps[units[unit]['dept']].get('bureaus') and any(r['unit'] == unit for r in rows):
                bureau_views += 1
    newest_key = max(series.keys())
    newest_funds = series[newest_key].get('funds', [])
    fund_options = len(newest_funds) + 2
    reserve = budget.get('reserve') or {}
    entries = reserve.get('entries', [])
    reserve_years = len({e['year'] for e in entries})
    if budget.get('reserve') and entries and 'entity' not in reserve:
        fund_balance_views = len(entries) * fund_options
    elif budget.get('reserve'):
        fund_balance_views = reserve_years * fund_options
    else:
        fund_balance_views = 0
    return main_per_route, dept_views, bureau_views, fund_balance_views, reserve_years


def compute_gov(gov: str, budget: dict, manifest: dict, samples: list[dict[str, str]]) -> dict:
    main_per_route, dept_views, bureau_views, fund_balance_views, reserve_years = budget_views(budget)
    gov_samples = [s for s in samples if s['government'] == gov]
    main_samples = [s for s in gov_samples if s['page_type'] == 'main']
    route_pages = sorted({s['page'] for s in main_samples})
    route_avgs = []
    for page in route_pages:
        vals = [int(s['calculated_total']) for s in main_samples if s['page'] == page]
        route_avgs.append(sum(vals) / len(vals))
    main_view_count = len(route_pages) * main_per_route
    main_calc = main_per_route * sum(route_avgs)

    dept_samples = [s for s in gov_samples if s['page_type'] == 'department']
    dept_avg = sum(int(s['calculated_total']) for s in dept_samples) / len(dept_samples) if dept_samples else 0
    dept_calc = dept_views * dept_avg

    bureau_samples = [s for s in gov_samples if s['page_type'] == 'bureau']
    bureau_avg = sum(int(s['calculated_total']) for s in bureau_samples) / len(bureau_samples) if bureau_samples else 0
    bureau_calc = bureau_views * bureau_avg

    features = manifest['governments'][MANIFEST_IDS[gov]].get('features', {})
    if gov == 'City':
        static_views = 1 + (1 if features.get('capital') else 0)
        special_view_count = fund_balance_views + static_views
        special_calc = fund_balance_views * calc_for(samples, gov, '/city/fund-balance/') + calc_for(samples, gov, '/city/tax/')
        if features.get('capital'):
            special_calc += calc_for(samples, gov, '/city/capital/')
    elif gov == 'County':
        static_views = 1
        if features.get('budget_projection'):
            static_views += 1
        projects = manifest['governments'][MANIFEST_IDS[gov]].get('projects', [])
        if projects:
            static_views += 1
        special_view_count = fund_balance_views + static_views
        special_calc = fund_balance_views * calc_for(samples, gov, '/county/fund-balance/') + calc_for(samples, gov, '/county/tax/')
        if features.get('budget_projection'):
            special_calc += calc_for(samples, gov, '/county/budget-projection/')
        if projects:
            special_calc += calc_for(samples, gov, '/county/project/lccf/')
    else:
        school_fund_balance_views = fund_balance_views * 3
        staff_roles_views = reserve_years if features.get('roles') else 0
        special_view_count = school_fund_balance_views + staff_roles_views + 1
        special_calc = school_fund_balance_views * calc_for(samples, gov, '/school/fund-balance/') + calc_for(samples, gov, '/school/tax/')
        if features.get('roles'):
            special_calc += staff_roles_views * calc_for(samples, gov, '/school/staff-roles/')
    total_calc = main_calc + dept_calc + bureau_calc + special_calc
    return {
        'main_view_count': main_view_count,
        'main_calc': main_calc,
        'dept_view_count': dept_views,
        'dept_calc': dept_calc,
        'bureau_view_count': bureau_views,
        'bureau_calc': bureau_calc,
        'special_view_count': special_view_count,
        'special_calc': special_calc,
        'total_calc': total_calc,
    }


def compute_aux(changes: dict, staffing: dict | None = None) -> dict:
    comparisons = changes.get('comparisons', {})
    out = {
        'comparisons': len(comparisons),
        'change_lines': sum(len(c.get('lines', [])) for c in comparisons.values()),
    }
    if staffing is not None:
        out.update({
            'staffing_books': len(staffing.get('books', [])),
            'staffing_units': len(staffing.get('units', [])),
            'staffing_position_rows': sum(len(b.get('positions', [])) for b in staffing.get('books', [])),
        })
    return out


def fmt(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(round(value, 1)) if isinstance(value, float) else str(value)


def build_rows(current: dict) -> list[dict[str, str]]:
    rows = []
    for gov in GOVS:
        c = current[gov]
        aux = current[gov]['aux']

        def add(category: str, metric: str, value, value_type: str, method: str):
            text = str(round(float(value), 1)) if metric == 'estimated_marked_calculated' and category != 'special pages' and float(value) != 0 else fmt(value)
            rows.append({'government': gov, 'category': category, 'metric': metric, 'value': text, 'value_type': value_type, 'method': method})

        add('standard main routes', 'view_count', c['main_view_count'], 'measured', 'valid routes × JSON series/fund views')
        add('standard main routes', 'estimated_marked_calculated', round(c['main_calc'], 1), 'estimate', 'route sample averages × JSON series/fund views')
        add('department routes', 'view_count', c['dept_view_count'], 'measured', 'JSON nonempty department/series/fund views')
        add('department routes', 'estimated_marked_calculated', round(c['dept_calc'], 1), 'estimate', 'department sample average × department views')
        add('bureau routes', 'view_count', c['bureau_view_count'], 'measured', 'JSON nonempty valid bureau/series views')
        add('bureau routes', 'estimated_marked_calculated', round(c['bureau_calc'], 1), 'estimate', 'bureau sample average × valid bureau views')
        add('special pages', 'view_count', c['special_view_count'], 'measured', 'selector options measured plus static pages')
        add('special pages', 'estimated_marked_calculated', round(c['special_calc'], 1), 'estimate', 'special-page samples × measured selector views')
        add('total', 'estimated_marked_calculated', round(c['total_calc'], 1), 'estimate', 'sum of category estimates')
        for key, value in aux.items():
            add('auxiliary data', key, value, 'measured', 'precomputed changes.json or staffing.json')
    rows.append({'government': 'All', 'category': 'total', 'metric': 'estimated_marked_calculated', 'value': str(round(sum(current[g]['total_calc'] for g in GOVS), 1)), 'value_type': 'estimate', 'method': 'sum of government estimates'})
    rows.append({'government': 'All', 'category': 'auxiliary data', 'metric': 'change_lines', 'value': fmt(sum(current[g]['aux']['change_lines'] for g in GOVS)), 'value_type': 'measured', 'method': 'precomputed changes.json default comparisons'})
    return rows


def validate_rows(rows: list[dict[str, str]], samples: list[dict[str, str]]) -> None:
    for r in samples:
        assert int(r['calculated_total']) == int(r['calc_links']) + int(r['calc_tags']) - int(r['paired']), r
        assert 'Page not found' not in r['title'], r
    gov_totals = [float(r['value']) for r in rows if r['government'] in GOVS and r['category'] == 'total' and r['metric'] == 'estimated_marked_calculated']
    all_total = [float(r['value']) for r in rows if r['government'] == 'All' and r['category'] == 'total' and r['metric'] == 'estimated_marked_calculated']
    assert len(gov_totals) == 3 and len(all_total) == 1
    assert abs(sum(gov_totals) - all_total[0]) < 1e-9, (gov_totals, all_total)


def diff_rows(old_rows: list[dict[str, str]], new_rows: list[dict[str, str]]) -> list[str]:
    old_by_key = {(r['government'], r['category'], r['metric']): r['value'] for r in old_rows}
    new_by_key = {(r['government'], r['category'], r['metric']): r['value'] for r in new_rows}
    lines = []
    for key, value in new_by_key.items():
        old = old_by_key.get(key)
        if old != value:
            lines.append(f'{key[0]} | {key[1]} | {key[2]}: {old} -> {value}')
    for key in old_by_key.keys() - new_by_key.keys():
        lines.append(f'{key[0]} | {key[1]} | {key[2]}: removed')
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--write', action='store_true', help='regenerate the committed CSV locally; CI does not use this flag')
    args = parser.parse_args()
    root = args.root.resolve()
    manifest = read_json(root / 'web/data/manifest.json')
    samples = read_samples(root / 'docs/history/calculated-figure-inventory-samples.csv')
    current = {}
    for gov in GOVS:
        budget = read_json(root / BUDGET_PATHS[gov])
        changes = read_json(root / CHANGE_PATHS[gov])
        staffing = read_json(root / 'web/data/staffing.json') if gov == 'City' else None
        c = compute_gov(gov, budget, manifest, samples)
        c['aux'] = compute_aux(changes, staffing)
        current[gov] = c
    new_rows = build_rows(current)
    validate_rows(new_rows, samples)
    summary_path = root / 'docs/history/calculated-figure-inventory.csv'
    with summary_path.open(newline='', encoding='utf-8') as f:
        old_rows = list(csv.DictReader(f))
    if old_rows == new_rows:
        print('Calculated-figure inventory is current.')
        return 0
    if args.write:
        with summary_path.open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS, lineterminator='\n')
            writer.writeheader()
            writer.writerows(new_rows)
        print(f'Regenerated {summary_path}')
        return 0
    print('Calculated-figure inventory is stale. Regenerate locally with: python scripts/check_calculated_inventory.py --write')
    lines = diff_rows(old_rows, new_rows)
    for line in lines[:24]:
        print(line)
    if len(lines) > 24:
        print(f'{len(lines) - 24} further changed values omitted')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
