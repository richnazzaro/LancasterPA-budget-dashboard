"""Build a government's project pages as site JSON (web/<data_path>/projects.json).

A project page (/<route>/project/<slug>) follows one undertaking the budget books only touch: a new building and the
borrowing for it. Its reader text and the documents it cites are in content/projects.yaml; its figures are hand-kept
CSVs in mapping/, each row carrying the document and page that print it:

  project_estimates.csv         cost estimates (an opinion of probable cost, an advisor's planning figure)
  project_milestones.csv        decisions and presentations, from the minutes and budget books
  project_budget_lines.csv      the project's lines in a budget book (a capital reserve fund's revenue and expenses)
  debt_schedule.csv             the government's existing debt service by series and year, with the printed totals
  financing_scenarios.csv       the financing options an advisor presented, one row per scenario
  financing_scenario_years.csv  each published scenario's total debt service per year, as the bars print it

The debt schedule and the scenarios belong to the one project whose entry sets `financing: true`. The equivalents
table's inputs (the newest budget's primary-fund spending total, its property-tax line and its rate) are read from
data the build already has, named by projects.yaml `equivalents`; the page computes the rows in the browser.

Every figure carries {"d": index into `docs`, "p": page}; `docs` is this file's own list (path inside sources/,
title, origin address, note), never the operating books' list. A government with no content/projects.yaml writes
nothing, and its pages render exactly as before. scripts/check_dataset.py (check_projects) recomputes the JSON
against the CSVs and the documents.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import govconfig
import markdown_lite

CSV_FILES = ("project_estimates", "project_milestones", "project_budget_lines", "debt_schedule",
             "financing_scenarios", "financing_scenario_years")
DOC_LINK = re.compile(r"\[([^\]]+)\]\(doc:([\w-]+)#(\d+)\)")


def rows(gov, name: str) -> list[dict]:
    path = gov.mapping / f"{name}.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def doc_path(gov, name: str) -> str:
    """A source document as a path inside the government's sources/ folder ("Projects/x.pdf"): a bare file name is
    found where the government keeps it (its book YAML folder, else anywhere under sources/)."""
    p = gov.source_path(name) if "/" not in name else gov.sources / name
    try:
        return p.relative_to(gov.sources).as_posix()
    except ValueError:
        return name


def _num(s: str) -> float | None:
    return float(s) if s not in ("", None) else None


def _int(s: str) -> int | None:
    return int(s) if s not in ("", None) else None


def _flag(s: str) -> bool | None:
    return {"yes": True, "no": False}.get(s)


def build(gov) -> dict | None:
    """The government's projects as the site's JSON, or None when it has no content/projects.yaml."""
    text = govconfig.projects(gov.id)
    if text is None:
        return None
    where = govconfig.rel(gov.content / "projects.yaml")
    keys, docs, by_path = list(text["documents"]), [], {}
    for k in keys:
        d = text["documents"][k]
        path = doc_path(gov, d["path"])
        by_path[path] = len(docs)
        docs.append({"path": path, "title": d["title"], "url": d.get("url") or None, "note": d.get("note") or None})

    def ref(source_doc: str, page: str, what: str) -> dict:
        path = doc_path(gov, source_doc)
        if path not in by_path:
            raise govconfig.ConfigError(f"{what}: source_doc {source_doc!r} is not listed under `documents` in {where}")
        return {"d": by_path[path], "p": int(page)}

    def md(s: str | None) -> str | None:
        """Inline Markdown; [text](doc:<key>#<page>) becomes a link the page points at that document's page."""
        if not s:
            return None

        def link(m):
            if m.group(2) not in text["documents"]:
                raise govconfig.ConfigError(f"{where}: doc:{m.group(2)} is not a key under `documents`")
            return f'<a class="src" data-doc="{keys.index(m.group(2))}" data-page="{m.group(3)}">{m.group(1)}</a>'
        return markdown_lite.inline(DOC_LINK.sub(link, s))

    ids = [p["id"] for p in text["projects"]]
    for name in ("project_estimates", "project_milestones", "project_budget_lines"):
        for r in rows(gov, name):
            if r["project"] not in ids:
                raise govconfig.ConfigError(f"mapping/{name}.csv: project {r['project']!r} is not an id in {where}")
    if sum(1 for p in text["projects"] if p.get("financing")) > 1:
        raise govconfig.ConfigError(f"{where}: more than one project sets `financing: true`")

    projects = []
    for p in text["projects"]:
        pid = p["id"]
        panels = {k: {kk: (vv if kk in ("title", "heading", "unpublished_row", "vote", "presentation", "decision", "level_head", "fold", "docs_fold", "scroll_hint") else md(vv)) for kk, vv in v.items()}
                  for k, v in p["panels"].items()}
        links = p.get("links") or {}
        projects.append({
            "id": pid, "slug": p["slug"], "title": p["title"],
            "description": md(p["description"]), "status": md(p["status"]),
            "facts": [{"label": f["label"], "text": md(f["text"])} for f in p["facts"]],
            "financing": bool(p.get("financing")),
            "panels": panels,
            "not_published": [md(x) for x in p["not_published"]],
            "closing": md(p.get("closing")),
            "links": {"overview": md(links.get("overview")),
                      "departments": [{"code": x["code"], "text": md(x["text"])} for x in links.get("departments") or []]},
            "estimates": [{"as_of": r["as_of"], "estimator": r["estimator"], "low": float(r["low"]),
                           "high": float(r["high"]), "scope": r.get("scope") or None,
                           "url": r.get("source_url") or None, **ref(r["source_doc"], r["source_page"], "project_estimates.csv")}
                          for r in rows(gov, "project_estimates") if r["project"] == pid],
            "milestones": [{"date": r["date"], "event": r["event"], "kind": r["kind"], "amount": _num(r.get("amount", "")),
                            "vote": r.get("vote") or None, "url": r.get("source_url") or None,
                            "source_ref": r.get("source_ref") or None,
                            **(ref(r["source_doc"], r["source_page"], "project_milestones.csv") if r.get("source_doc") else {})}
                           for r in sorted(rows(gov, "project_milestones"), key=lambda r: r["date"]) if r["project"] == pid],
            "budget_lines": [{"year": int(r["budget_year"]), "fund": r["fund"], "line": r["line"], "kind": r["kind"],
                              "v": float(r["amount"]), "note": r.get("note") or None,
                              **ref(r["source_doc"], r["source_page"], "project_budget_lines.csv")}
                             for r in rows(gov, "project_budget_lines") if r["project"] == pid],
        })

    out = {"docs": docs, "projects": projects, "debt": None, "scenarios": None, "equivalents": None,
           "debt_text": {k: md(v) if k == "note" else v for k, v in (text.get("debt") or {}).items()} or None}
    if any(p["financing"] for p in projects):
        out["debt"] = debt(gov, ref)
        out["scenarios"] = scenarios(gov, ref)
        out["equivalents"] = equivalents(gov, text.get("equivalents"), ref, where)
    return out


def debt(gov, ref) -> dict | None:
    """mapping/debt_schedule.csv as the page draws it: the printed year totals, each series' payments and printed
    total, the principal outstanding. Totals are carried as printed; the check adds the cells up."""
    rs = rows(gov, "debt_schedule")
    if not rs:
        return None
    w = "debt_schedule.csv"
    totals = sorted({r["series"] for r in rs if r["kind"] == "year_total"})
    if len(totals) != 1:
        raise govconfig.ConfigError(f"mapping/{w}: the year_total rows name {len(totals)} series; they must share one name")
    total_name = totals[0]
    series: dict[str, dict] = {}
    for r in rs:
        if r["series"] == total_name:
            continue
        s = series.setdefault(r["series"], {"name": r["series"], "payments": [], "total": None, "principal": None})
        if r["kind"] == "payment":
            s["payments"].append({"y": int(r["year"]), "v": float(r["amount"]), **ref(r["source_doc"], r["source_page"], w)})
        elif r["kind"] == "series_total":
            s["total"] = {"v": float(r["amount"]), **ref(r["source_doc"], r["source_page"], w)}
        elif r["kind"] == "principal":
            s["principal"] = {"v": float(r["amount"]), "as_of": r["as_of"], **ref(r["source_doc"], r["source_page"], w)}
    tot = [r for r in rs if r["series"] == total_name]
    one = lambda kind: next(({"v": float(r["amount"]), "as_of": r["as_of"], **ref(r["source_doc"], r["source_page"], w)}
                             for r in tot if r["kind"] == kind), None)
    years = sorted(({"y": int(r["year"]), "v": float(r["amount"]), **ref(r["source_doc"], r["source_page"], w)}
                    for r in tot if r["kind"] == "year_total"), key=lambda x: x["y"])
    pay_dates = sorted({r["as_of"] for r in rs if r["kind"] in ("payment", "year_total", "series_total")})
    return {"total_name": total_name, "as_of": pay_dates[0] if len(pay_dates) == 1 else None,
            "years": years, "series": list(series.values()), "total": one("series_total"), "principal": one("principal")}


def scenarios(gov, ref) -> list | None:
    rs = rows(gov, "financing_scenarios")
    if not rs:
        return None
    by_n: dict[int, list] = {}
    for r in rows(gov, "financing_scenario_years"):
        by_n.setdefault(int(r["scenario"]), []).append(
            {"y": int(r["year"]), "v": float(r["total_debt_service"]), "basis": r["basis"],
             **ref(r["source_doc"], r["source_page"], "financing_scenario_years.csv")})
    out = []
    for r in rs:
        n = int(r["scenario"])
        out.append({"n": n, "title": r["title"], "presented_on": r["presented_on"],
                    "published": r["figures_published"] == "yes",
                    "financings": _int(r.get("financings", "")), "phase_in_years": _int(r.get("phase_in_years", "")),
                    "level_from": _int(r.get("level_from", "")), "level_to": _int(r.get("level_to", "")),
                    "final_maturity": _int(r.get("final_maturity", "")),
                    "restructuring": _flag(r.get("restructuring", "")),
                    "capitalized_interest": _flag(r.get("capitalized_interest", "")),
                    "reserves": _flag(r.get("reserves", "")),
                    "project_financed": _num(r.get("project_financed", "")), "total_cost": _num(r.get("total_cost", "")),
                    "total_cost_includes": r.get("total_cost_includes") or None,
                    **ref(r["source_doc"], r["source_page"], "financing_scenarios.csv"),
                    "years": sorted(by_n.get(n, []), key=lambda x: x["y"])})
    return out


def equivalents(gov, cfg: dict | None, ref, where: str) -> dict | None:
    """The equivalents table's three inputs for one budget year, each with its document and page: the primary fund's
    spending total and the property-tax line from the processed budget resolutions, and the rate from
    mapping/tax_rates.csv. projects.yaml `equivalents` names the rows; nothing here names a fund or a tax."""
    if not cfg:
        return None
    year = str(cfg["year"])
    res = []
    for path in sorted(gov.processed.glob(cfg["source"])):
        with path.open(newline="", encoding="utf-8") as f:
            res += [r for r in csv.DictReader(f) if r.get("budget_year") == year]

    def pick(spec: dict, label: str) -> dict:
        hit = [r for r in res if r["role"] == spec["role"] and r["column"] == spec["column"]
               and (not spec.get("line") or re.search(spec["line"], r["line"]))]
        if len(hit) != 1:
            raise govconfig.ConfigError(f"{where}, equivalents.{label}: {len(hit)} resolution rows for {year} match "
                                        f"{spec} (one expected)")
        r = hit[0]
        return {"v": float(r["amount"]), "label": r["line"], "source": r.get("resolution") or None,
                **ref(r["source_doc"], r["source_page"], f"equivalents.{label}")}

    rate_rows = [r for r in rows(gov, "tax_rates") if r["tax"] == cfg["rate"]["tax"] and r["year"] == year]
    if len(rate_rows) != 1:
        raise govconfig.ConfigError(f"{where}, equivalents.rate: {len(rate_rows)} rows in mapping/tax_rates.csv for "
                                    f"{cfg['rate']['tax']} {year} (one expected)")
    rr = rate_rows[0]
    doc, _, page = rr["source"].partition("#page=")
    return {"year": int(year), "spending": pick(cfg["spending"], "spending"), "tax_line": pick(cfg["tax_line"], "tax_line"),
            "rate": {"v": float(rr["rate"]), "unit": rr["unit"], "label": rr.get("label") or None,
                     **ref(doc, page or "1", "equivalents.rate")},
            "checks": cfg.get("checks") or []}


def write(gov, out_dir: Path) -> dict | None:
    data = build(gov)
    path = out_dir / "projects.json"
    if data is None:
        if path.exists():
            path.unlink()   # a government that dropped its projects file loses the page with it
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data
