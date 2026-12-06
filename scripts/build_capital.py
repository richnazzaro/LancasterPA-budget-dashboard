"""Build a government's capital plan as site JSON (web/<data_path>/capital.json).

Reads what the capital reader wrote (`data/processed/capital_projects_<doc>.csv` and `capital_totals_<doc>.csv`) for
every book whose YAML names `layout_family: capital_matrix`, takes the newest plan, and writes one JSON the site's
capital page reads. A government with no capital book writes nothing, and its pages render exactly as before. The plan's
own funding, the bond issues behind it and what PENNVEST has awarded the government come from three hand-kept tables
(`mapping/capital_financing.csv`, `mapping/capital_bonds.csv`, `mapping/pennvest_awards.csv`) that carry the document
that prints each figure.

The printed totals are carried, not recomputed: fund and department figures are the rows the book printed, and a project
line's total is its printed five-year total. `scripts/check_dataset.py` recomputes both against the CSV.

One shape serves a one-year plan and a five-year plan: `years` is the length of a project's `amounts`.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import govconfig

CAPITAL_FAMILY = "capital_matrix"


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _norm(title: str) -> str:
    """A project title reduced to its words, for matching one plan's project against the other's."""
    return re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "project"


def _paid_by(gov) -> dict[str, str]:
    """Fund name -> the short words its money comes from (mapping/funds.csv `paid_short`, else `paid_by`)."""
    out = {}
    for r in _rows(gov.mapping / "funds.csv"):
        val = (r.get("paid_short") or r.get("paid_by") or "").strip()
        if r.get("name") and val:
            out[r["name"]] = val
    return out


def books(gov) -> list[dict]:
    """Every capital-plan book of this government, newest plan first."""
    found = [cfg for cfg in govconfig.load_books(gov.id).values() if cfg.get("layout_family") == CAPITAL_FAMILY]
    return sorted(found, key=lambda c: int(c.get("book_year") or 0), reverse=True)


def build(processed: Path, gov) -> dict | None:
    """The newest capital plan as the site's JSON, or None when the government has no capital book."""
    plans = books(gov)
    if not plans:
        return None
    cfg = plans[0]
    doc = cfg["source_doc"]
    stem = Path(doc).stem
    projects_csv = processed / f"capital_projects_{stem}.csv"
    totals_csv = processed / f"capital_totals_{stem}.csv"
    project_rows = _rows(projects_csv)
    total_rows = _rows(totals_csv)
    if not project_rows:
        return None
    years = [int(y) for y in cfg.get("years") or []]
    plan_year = int(cfg["book_year"])
    docs = [doc]
    paid = _paid_by(gov)

    def link(page) -> dict:
        return {"d": 0, "p": int(page)}

    # Projects, in printed order: one record per (fund, department, line) with an amount per plan year.
    by_line: dict[tuple, dict] = {}
    for r in project_rows:
        key = (r["fund"], r["department"], int(r["line"]))
        p = by_line.setdefault(key, {"title": r["title"], "title_printed": r["title_printed"],
                                     "truncated": r["truncated"] == "true", "fund": r["fund"],
                                     "department": r["department"], "line": int(r["line"]),
                                     "printed_total": float(r["printed_total"] or 0),
                                     "amounts": {}, "page": int(r["source_page"])})
        p["amounts"][int(r["fiscal_year"])] = float(r["amount"] or 0)
    seen: dict[str, int] = {}
    projects = []
    for key in sorted(by_line, key=lambda k: (k[2], k[0], k[1])):
        p = by_line[key]
        base = "/".join([_slug(p["fund"]), _slug(p["department"]) if p["department"] else "", _slug(p["title"])])
        seen[base] = seen.get(base, 0) + 1
        pid = base if seen[base] == 1 else f"{base}-{seen[base]}"
        projects.append({
            "id": pid, "title": p["title"], "title_printed": p["title_printed"], "truncated": p["truncated"],
            "fund": p["fund"], "department": p["department"] or None,
            "amounts": [{"y": y, "v": p["amounts"].get(y), **link(p["page"])} for y in years],
            "total": p["printed_total"],
            "print": {"line": p["line"], **link(p["page"])},
        })

    def block(level: str) -> list[dict]:
        out, index = [], {}
        for r in total_rows:
            if r["level"] != level:
                continue
            key = (r["label"], r["fund"], r["department"])
            b = index.get(key)
            if b is None:
                b = index[key] = {"name": (r["fund"] if level == "fund" else r["label"]) or r["label"],
                                  "fund": r["fund"] or None,
                                  "department": r["department"] or None,
                                  "projects": int(r["project_count"] or 0), "amounts": {}, "page": int(r["source_page"]),
                                  "total": float(r["printed_total"] or 0)}
                out.append(b)
            b["amounts"][int(r["fiscal_year"])] = float(r["amount"] or 0)
        for b in out:
            b["years"] = [{"y": y, "v": b["amounts"].get(y), **link(b["page"])} for y in years]
            del b["amounts"]
            if level == "fund":
                b["paid_by"] = paid.get(b["name"], "")
        return out

    funds = block("fund")
    departments = block("department")
    # How the plan is paid for, at plan level only (mapping/capital_financing.csv, a chart on a slide): the plan itself
    # prints no funding, so this is the only per-category answer and it is never attached to a project.
    financing = []
    fin_rows = _rows(gov.mapping / "capital_financing.csv")
    if fin_rows:
        for r in fin_rows:
            if r["source_doc"] not in docs:
                docs.append(r["source_doc"])
            financing.append({"label": r["label"], "v": float(r["amount"] or 0),
                              "share": int(r["share"] or 0), "basis": r.get("basis") or "printed",
                              "term": (r.get("term") or "").strip() or None,
                              "note": (r.get("note") or "").strip(),
                              "d": docs.index(r["source_doc"]), "p": int(r["source_page"])})
    plan_total = next((r for r in total_rows if r["level"] == "plan"), None)
    # The bond issues behind the plan (mapping/capital_bonds.csv, typed from the published notices with their
    # addresses): what each series borrowed, and the financing category its slice of THIS plan is printed under. An
    # issue is not a plan — it pays for projects across several plans and years — so `plan_v` is that slice of it, never
    # the principal, and the page says so.
    bonds = []
    fin_by_label = {f["label"]: f for f in financing}
    for r in _rows(gov.mapping / "capital_bonds.csv"):
        lbl = (r.get("plan_label") or "").strip()
        cut = fin_by_label.get(lbl)
        bonds.append({
            "series": r["series"],
            "principal": float(r["principal"] or 0),
            "principal_note": (r.get("principal_note") or "").strip(),
            "decided_on": (r.get("decided_on") or "").strip() or None,
            "ordinance": (r.get("ordinance") or "").strip() or None,
            "interest_range": (r.get("interest_range") or "").strip() or None,
            "yield_range": (r.get("yield_range") or "").strip() or None,
            "maturities": (r.get("maturities") or "").strip() or None,
            "purpose": (r.get("purpose") or "").strip(),
            "notes": (r.get("notes") or "").strip(),
            "url": (r.get("notice_url") or "").strip(),
            "published_on": (r.get("notice_published_on") or "").strip() or None,
            "plan_label": cut["label"] if cut else None,
            "plan_v": cut["v"] if cut else None,
            "d": cut["d"] if cut else None,
            "p": cut["p"] if cut else None,
        })
    # What PENNVEST has awarded the government (mapping/pennvest_awards.csv, typed from the Authority's releases and
    # board minutes with the address of each): money already voted on, so it sits beside the bond issues and is never
    # added to the plan's own categories, which are what the plan expects to draw.
    awards = []
    for r in _rows(gov.mapping / "pennvest_awards.csv"):
        awards.append({
            "awarded_on": r["awarded_on"],
            "project": r["project"],
            "kind": r.get("kind") or "award",
            "loan": float(r["loan"] or 0),
            "forgiveness": float(r.get("principal_forgiveness") or 0),
            "fund": r.get("fund") or "",
            "note": (r.get("note") or "").strip(),
            "url": (r.get("source_url") or "").strip(),
        })
    awards.sort(key=lambda a: (a["awarded_on"], -a["loan"]))
    out = {
        "plan": {
            "title": (cfg.get("capital") or {}).get("plan_title") or cfg.get("title") or doc,
            "doc_type": (cfg.get("capital") or {}).get("doc_type")
            or ("adopted" if (cfg.get("capital") or {}).get("adopted_on") else "plan"),
            "adopted_on": (cfg.get("capital") or {}).get("adopted_on"),
            "years": years,
            "source": link(plan_total["source_page"] if plan_total else 1),
            "total": float(plan_total["printed_total"]) if plan_total else None,
        },
        "docs": docs,
        "funds": funds,
        "departments": departments,
        "projects": projects,
        "balances": None,
        "financing": financing or None,
        "bonds": bonds or None,
        "pennvest": awards or None,
        "previous": previous_plan(processed, gov, doc),
        "notes": [],
    }
    prev = out["previous"]
    if prev:
        by_title = {}
        for q in prev["projects"]:
            by_title.setdefault(_norm(q["title"]), q)
        for p in out["projects"]:
            m = by_title.get(_norm(p["title"]))
            p["previous"] = ({"total": m["total"], "page": m["page"], "funded": m["funded"],
                              "unfunded": m["unfunded"]} if m else None)
    return out


def previous_plan(processed: Path, gov, skip_doc: str) -> dict | None:
    """The plan before the newest one, as much as the page compares: its printed fund totals, its project count and
    how much of it the plan showed as funded. None when the government has only one plan."""
    for cfg in books(gov):
        if cfg["source_doc"] == skip_doc:
            continue
        stem = Path(cfg["source_doc"]).stem
        proj = _rows(processed / f"capital_projects_{stem}.csv")
        if not proj:
            return None
        years = [int(y) for y in cfg["years"]]
        funds, index = [], {}
        for r in _rows(processed / f"capital_totals_{stem}.csv"):
            if r["level"] != "fund":
                continue
            b = index.get(r["fund"])
            if b is None:
                b = index[r["fund"]] = {"name": r["fund"], "total": float(r["printed_total"] or 0),
                                        "projects": int(r["project_count"] or 0),
                                        "years": [{"y": y, "v": 0.0, "d": 0, "p": int(r["source_page"])}
                                                  for y in years]}
                funds.append(b)
            i = years.index(int(r["fiscal_year"]))
            b["years"][i]["v"] = float(r["amount"] or 0)
        lines = {}
        for r in proj:
            lines.setdefault(int(r["line"]), {"title": r["title"], "fund": r["fund"],
                                              "department": r["department"] or None,
                                              "total": float(r["printed_total"] or 0),
                                              "funded": float(r["funded"] or 0),
                                              "unfunded": float(r["unfunded"] or 0),
                                              "page": int(r["source_page"])})
        sources = {}
        for r in _rows(processed / f"capital_funding_{stem}.csv"):
            key = (r["kind"], r["label"])
            sources[key] = sources.get(key, 0.0) + float(r["amount"] or 0)
            lines[int(r["line"])].setdefault("sources", []).append(
                {"label": r["label"], "kind": r["kind"], "v": float(r["amount"] or 0)})
        plan_row = next((r for r in _rows(processed / f"capital_totals_{stem}.csv") if r["level"] == "plan"), None)
        return {
            "plan": {"title": (cfg.get("capital") or {}).get("plan_title") or cfg["source_doc"],
                     "doc_type": (cfg.get("capital") or {}).get("doc_type") or "adopted",
                     "adopted_on": (cfg.get("capital") or {}).get("adopted_on"),
                     "years": years,
                     "total": float(plan_row["printed_total"]) if plan_row else None,
                     "source": {"d": 0, "p": int(plan_row["source_page"]) if plan_row else 1}},
            "docs": [cfg["source_doc"]],
            "funds": funds,
            "projects": [p for _, p in sorted(lines.items())],
            "sources": [{"label": k[1], "kind": k[0], "v": v}
                        for k, v in sorted(sources.items(), key=lambda x: -x[1])],
            "funding": {"funded": sum(v["funded"] for v in lines.values()),
                        "unfunded": sum(v["unfunded"] for v in lines.values())},
        }
    return None


def write(processed: Path, gov, out_dir: Path) -> dict | None:
    data = build(processed, gov)
    if data is None:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "capital.json").write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    return data
