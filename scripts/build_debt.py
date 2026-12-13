#!/usr/bin/env python3
"""Debt, in two pieces: the audited note shared by every government, and a government's own debt schedule.

`build_audited_debt(gov, docs)` reads `governments/<id>/mapping/audited_debt.csv`, an audited report's note on
long-term liabilities kept by hand (schema `schemas/csv/audited_debt.schema.json`), into budget.json `audited_debt`:
`{"rows": [{as_of, fund, line, kind, class, name, form_code, column, v, doc, p}], "dates": [...]}`, or None when the
government keeps no such file. One row per printed line per column (beginning, additions, reductions, ending), so the
page can show the audit's year-end figure and `check_debt.py` can re-add each line's change to its printed ending and
the lines to the printed total. `class` (borrowing / premium / other, blank allowed) lets the Overview draw
borrowing apart from the other liabilities the note prints.

Called by build_dataset.py (City), build_county.py (County) and build_school.py (School District).

`build(gov)` reads `governments/<id>/mapping/debt_schedule.csv` (schema `schemas/csv/debt_schedule.schema.json`), the
government's own bond-and-note schedule kept by hand: one row per payment, per printed year total, per series total and
per principal outstanding, every row carrying the document and page that print it. It writes `web/<data_path>/debt.json`
for the Overview's debt panel: `{"doc", "series", "years", "total", "principal", "principal_as_of", "payments_from"}`,
one page for the whole schedule (`d` 0, `p` 1). Every figure is the CSV's; nothing is recomputed. The document's
title, address and note are in government.yaml `debt_schedule.document`, never in this module. A government with no
such CSV writes nothing, and its Overview renders exactly as before. scripts/check_dataset.py (check_debt) re-adds the
payments to each printed total and compares the JSON with the CSV.

  python scripts/build_debt.py --gov <id or route>
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

SCHEDULE = "debt_schedule"


def build_audited_debt(gov, docs) -> dict | None:
    """The government's audited long-term debt note, or None. `docs` is the builder's document interner."""
    from build_dataset import parse_amount, read_csv   # deferred: build_dataset imports this module
    path = gov.mapping / "audited_debt.csv"
    if not path.exists():
        return None
    rows = read_csv(path)
    if not rows:
        return None
    out = [{"as_of": r["as_of"], "fund": r["fund"], "line": r["line"], "kind": r["kind"],
            "class": r.get("class", ""), "name": r["name"], "form_code": r.get("form_code", ""),
            "column": r["column"], "v": int(parse_amount(r["amount"])),
            "doc": docs(r["source_doc"]), "p": int(r["source_page"])} for r in rows]
    return {"rows": out, "dates": sorted({r["as_of"] for r in out})}


def rows(gov, name: str) -> list[dict]:
    """A hand-kept CSV in mapping/, every cell stripped; [] when the government keeps no such file."""
    path = gov.mapping / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def doc_path(gov, name: str) -> str:
    """A source document as a path inside the government's sources/ folder ("Projects/x.pdf"): a bare file name is
    found where the government keeps it."""
    p = gov.source_path(name) if "/" not in name else gov.sources / name
    try:
        return p.relative_to(gov.sources).as_posix()
    except ValueError:
        return name


def build(gov) -> dict | None:
    """The government's debt schedule as the site's JSON, or None when it keeps no mapping/debt_schedule.csv."""
    import govconfig
    rs = rows(gov, SCHEDULE)
    if not rs:
        return None
    where = govconfig.rel(gov.mapping / f"{SCHEDULE}.csv")
    cfg = (gov.get("debt_schedule") or {}).get("document") or {}
    missing = [k for k in ("path", "title") if not cfg.get(k)]
    if missing:
        raise govconfig.ConfigError(f"{where}: government.yaml `debt_schedule.document` needs {', '.join(missing)} "
                                    f"(the document the schedule's figures open)")
    doc = {"path": doc_path(gov, cfg["path"]), "title": cfg["title"],
           "url": cfg.get("url") or None, "note": cfg.get("note") or None}

    def ref(r: dict) -> dict:
        """One page for the whole schedule; a row whose own document or page differs is a mistake in the file."""
        if doc_path(gov, r["source_doc"]) != doc["path"]:
            raise govconfig.ConfigError(f"{where}: a row cites {r['source_doc']!r}, but government.yaml "
                                        f"`debt_schedule.document.path` is {doc['path']!r}")
        return {"d": 0, "p": int(r["source_page"])}

    totals = sorted({r["series"] for r in rs if r["kind"] == "year_total"})
    if len(totals) != 1:
        raise govconfig.ConfigError(f"{where}: the year_total rows name {len(totals)} series; they must share one name")
    total_name = totals[0]

    series: dict[str, dict] = {}
    for r in rs:
        if r["series"] == total_name:
            continue
        s = series.setdefault(r["series"], {"name": r["series"], "purpose_code": None, "new_money_project": None,
                                            "call_date": None, "principal": None, "total": None, "payments": []})
        if r["kind"] == "payment":
            s["payments"].append({"y": int(r["year"]), "v": float(r["amount"]), **ref(r)})
        elif r["kind"] == "series_total":
            s["total"] = {"v": float(r["amount"]), **ref(r)}
            s["purpose_code"] = r["purpose_code"] or None
            s["new_money_project"] = r["new_money_project"] or None
            s["call_date"] = r["call_date"] or None
        elif r["kind"] == "principal":
            s["principal"] = {"v": float(r["amount"]), **ref(r)}
    for s in series.values():
        s["payments"].sort(key=lambda x: x["y"])
        s["first_year"] = s["payments"][0]["y"] if s["payments"] else None
        s["last_year"] = s["payments"][-1]["y"] if s["payments"] else None

    def one(kind: str) -> dict | None:
        return next(({"v": float(r["amount"]), **ref(r)} for r in rs if r["series"] == total_name and r["kind"] == kind),
                    None)

    principal_rows = [r for r in rs if r["kind"] == "principal"]
    as_of = sorted({r["as_of"] for r in principal_rows})
    if len(as_of) > 1:
        raise govconfig.ConfigError(f"{where}: the principal rows are as of {len(as_of)} dates "
                                    f"({', '.join(as_of)}); the schedule states one")
    years = sorted(({"y": int(r["year"]), "v": float(r["amount"]), **ref(r)}
                    for r in rs if r["series"] == total_name and r["kind"] == "year_total"), key=lambda x: x["y"])
    pay_years = [int(r["year"]) for r in rs if r["kind"] == "payment"]
    return {"doc": doc, "series": list(series.values()), "years": years, "total": one("series_total"),
            "principal": one("principal"), "principal_as_of": as_of[0] if as_of else None,
            "payments_from": min(pay_years) if pay_years else None}


def write(gov, out_dir: Path) -> dict | None:
    """Write the schedule's JSON; a government that dropped its CSV loses the block with it."""
    data = build(gov)
    path = out_dir / "debt.json"
    if data is None:
        if path.exists():
            path.unlink()
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main() -> int:
    import argparse

    import govconfig
    ap = argparse.ArgumentParser(description="Build a government's debt schedule as site JSON (web/<data_path>/debt.json).")
    ap.add_argument("--gov", required=True, help="government id or route (the id in governments/, or its address)")
    args = ap.parse_args()
    gov = govconfig.government(args.gov) if args.gov in govconfig.list_governments() \
        else govconfig.government_by_route(args.gov)
    data = write(gov, gov.web_data)
    if data is None:
        print(f"{gov.id}: no mapping/{SCHEDULE}.csv: nothing written")
        return 0
    print(f"{govconfig.rel(gov.web_data / 'debt.json')}: {len(data['series'])} series, {len(data['years'])} years")
    return 0


if __name__ == "__main__":
    import sys

    import govconfig
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:   # a configuration mistake: say what and where, without a traceback
        sys.exit(f"configuration error: {e}")
