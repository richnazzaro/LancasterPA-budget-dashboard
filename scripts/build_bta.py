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
    return {"as_of": month, "year": int(year), "month_label": month_label,
            "doc": {"path": doc, "title": f"Detail Budget to Actual Report, {month_label}"},
            "grand": grand[0], "departments": depts}


def write(processed: Path, gov, out_dir: Path) -> dict | None:
    data = build(processed, gov)
    if data is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bta.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n",
                                      encoding="utf-8")
    return data