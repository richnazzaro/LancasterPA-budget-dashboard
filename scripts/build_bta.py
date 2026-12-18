#!/usr/bin/env python3
"""Build a government's budget-progress JSON (web/<data_path>/bta.json) from the
Detail Budget to Actual CSVs that scripts/bta.py writes (data/processed/<gov>/bta-*.csv).

The Overview's spending-progress panel reads it: budget, spent-to-date, committed and
available per department, as the newest monthly report prints them, each row linked to
the page that prints it. The panel's section is the primary fund's expense section
(`<primary fund> Expense`, from the government's own config — never a literal here).
A government with no bta-*.csv gets no file and no panel (manifest feature
bta_progress, auto). Bond expenditure schedules are not read: a separate later run.
"""
import calendar
import csv
import glob
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _num(s):
    s = (s or "").strip()
    return float(s) if s else None


def _attributions(gov):
    """org code -> (department, unit) from the government's org-structure mapping: the join
    between the reports' line items and the site's org chart, by code and never by name."""
    path = gov.path("mapping/org_structure.csv")
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            out[r["org_code"]] = (r["department"], r["unit"])
    return out


def _org_key(org, attr):
    """A 6-digit org in the reports is a 7-digit org missing its last digit (a known print
    artifact, Apr-Oct); pad it only where the padded code is the one the mapping holds."""
    if org in attr:
        return org
    padded = org + "0"
    return padded if padded in attr else None


def _categories(processed: Path, year: int, gov) -> dict:
    """account code -> category name, from the year's adopted book (the site's own grouping
    of object codes), globbed so no source file is named here."""
    out = {}
    for path in sorted(processed.glob("budget_long_*.csv")):
        with open(path, newline="", encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["doc_type"] == "adopted" and r["fiscal_year"] == str(year) \
                        and r["fund"] == gov.primary_fund:
                    out[r["account_code"]] = r["category"]
    return out


def _sum_group(rows, attr, cats, dept_key=None):
    """Sum the report's detail rows into one group; avail is the sum of the printed column
    (the identity holds on every row of every month but January's sign flip), and the percent
    is the report's own semantics computed over the sum: (spent + committed) / budget."""
    b = y = e = a = 0.0
    n = 0
    for r in rows:
        org = _org_key(r["org_code"], attr)
        if org is None:
            continue
        dept, unit = attr[org]
        if dept_key and dept != dept_key:
            continue
        b += _num(r["budget_2026"]) or 0.0
        y += _num(r["ytd_actual"]) or 0.0
        e += _num(r["encumbrance"]) or 0.0
        a += _num(r["available_2026"]) or 0.0
        n += 1
    if not n:
        return None
    return {"budget": round(b, 2), "ytd": round(y, 2), "enc": round(e, 2),
            "avail": round(a, 2), "pct": round((y + e) / b * 100, 2) if b else None,
            "calc": True}


def build(processed: Path, gov) -> dict | None:
    files = sorted(glob.glob(str(processed / "bta-*.csv")))
    if not files:
        return None
    latest = files[-1]
    month = os.path.basename(latest)[len("bta-"):-len(".csv")]  # e.g. 2026-10
    year, mon = month.split("-")
    rows = list(csv.DictReader(open(latest, newline="", encoding="utf-8-sig")))
    docs = sorted({(r.get("source_doc") or "").strip() for r in rows} - {""})
    if len(docs) != 1:
        raise ValueError(f"{latest}: the rows cite {len(docs)} reports "
                         f"({', '.join(docs) or 'none'}); one report prints the panel")
    doc = docs[0]
    section = f"{gov.primary_fund} Expense"
    gf = [r for r in rows if r["section"] == section]

    def row(r, name=None):
        return {"name": name or r["description"],
                "budget": _num(r["budget_2026"]), "ytd": _num(r["ytd_actual"]),
                "enc": _num(r["encumbrance"]), "avail": _num(r["available_2026"]),
                "pct": _num(r["pct_used"]), "page": int(r["page"])}

    grand = [row(r) for r in gf if r["row_type"] == "grand_total"]
    prefix = "Department Total - "
    depts = [row(r, r["description"][len(prefix):] if r["description"].startswith(prefix)
                 else r["description"])
             for r in gf if r["row_type"] == "dept_total"]
    if not grand or not depts:
        return None
    month_label = f"{calendar.month_name[int(mon)]} {year}"

    # The calculated groups: the report's detail rows summed by the site's own org chart and
    # categories, attributed by org code through mapping/org_structure.csv — never by name,
    # because the reports' department and bureau names match none of the org chart's.
    attr = _attributions(gov)
    cats = _categories(processed, int(year), gov)
    details = [r for r in gf if r["row_type"] == "detail"]
    fields = ("budget", "ytd", "enc", "avail")
    col = {"budget": "budget_2026", "ytd": "ytd_actual", "enc": "encumbrance", "avail": "available_2026"}

    def accumulate(store, key, r):
        g = store.setdefault(key, {f: 0.0 for f in fields})
        for f in fields:
            g[f] += _num(r[col[f]]) or 0.0

    dept_rows, bur_rows, cat_rows = {}, {}, {}
    attributed = 0
    for r in details:
        org = _org_key(r["org_code"], attr)
        if org is None:
            continue
        attributed += 1
        dept, unit = attr[org]
        accumulate(dept_rows, dept, r)
        accumulate(bur_rows, (dept, unit), r)
        cat = cats.get(f"{org}-{r['object_code']}")
        if cat:
            accumulate(cat_rows, (dept, cat), r)

    def finish(g, name, dept=None):
        b = g["budget"]
        return {"name": name, **({"dept": dept} if dept else {}),
                "budget": round(g["budget"], 2), "ytd": round(g["ytd"], 2),
                "enc": round(g["enc"], 2), "avail": round(g["avail"], 2),
                "pct": round((g["ytd"] + g["enc"]) / b * 100, 2) if b else None,
                "calc": True}

    groups = {
        "departments": sorted((finish(g, d) for d, g in dept_rows.items()), key=lambda x: -x["budget"]),
        "bureaus": sorted((finish(g, u, d) for (d, u), g in bur_rows.items()), key=lambda x: -x["budget"]),
        "categories": sorted((finish(g, c, d) for (d, c), g in cat_rows.items()), key=lambda x: -x["budget"]),
    }

    # The check: the attributed detail rows added together against the report's printed grand
    # total. A gap is the rows the attribution or the padding could not carry, named in the note.
    computed = {f: round(sum(_num(r[col[f]]) or 0.0 for r in details
                             if _org_key(r["org_code"], attr) is not None), 2) for f in fields}
    checks = {"attributed_rows": attributed, "detail_rows": len(details),
              "grand_printed": {f: grand[0][f] for f in fields},
              "grand_computed": computed,
              "gap": {f: round(grand[0][f] - computed[f], 2) for f in fields}}

    # Line-level entries for the line-item join: one per report detail row, keyed by the
    # account code the site rows carry (the padded org where the reports print six digits).
    # Every figure is the report's own, printed, with its page; the percent is quoted as printed.
    lines = {}
    for r in details:
        org = _org_key(r["org_code"], attr) or r["org_code"]
        lines[f"{org}-{r['object_code']}"] = {
            "name": r["description"],
            "budget": _num(r["budget_2026"]), "ytd": _num(r["ytd_actual"]),
            "enc": _num(r["encumbrance"]), "avail": _num(r["available_2026"]),
            "pct": _num(r["pct_used"]), "page": int(r["page"])}

    return {"as_of": month, "year": int(year), "month_label": month_label,
            "doc": {"path": doc, "title": f"Detail Budget to Actual Report, {month_label}"},
            "grand": grand[0], "departments": depts,
            "groups": groups, "checks": checks, "lines": lines}


def write(processed: Path, gov, out_dir: Path) -> dict | None:
    data = build(processed, gov)
    if data is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bta.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n",
                                      encoding="utf-8")
    return data