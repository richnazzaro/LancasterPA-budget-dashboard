#!/usr/bin/env python3
"""Write web/data/manifest.json: everything the website needs to know about the site and each government
(the site build).

The website (web/app.js) names no government. It reads this file at start-up and takes from it the site's title and
contact, the government switch, each government's route, names, words, figure labels, funds, data and PDF paths,
which optional sections it has (features) and its reader-facing text. Everything here comes from:

  site.yaml                                   title, contact, repository, default government, order, tax estimate
  kinds/<kind>.yaml                           default words for the kind (vocabulary, figure labels)
  governments/<id>/government.yaml            names, route, text, display rules, features, data files
  governments/<id>/mapping/funds.csv          the fund list: role, who pays for it, what it is
  governments/<id>/content/*.md               reader-facing text blocks (Markdown, converted here)
  governments/<id>/content/calendar.yaml      the budget calendar page, when the government has one
  web/<data_path>budget.json (built first)    to resolve each `auto` feature: shown when its data exists

A government appears only when its budget.json exists (the switch lists governments with data). The file is
deterministic: keys sorted, no build time, so a rebuild with no change writes the same bytes.

Usage:
    python scripts/manifest.py            write web/data/manifest.json (build_dataset.py calls write() after building)
    python scripts/manifest.py --check    exit 1 when web/data/manifest.json is not what the files say now
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

import govconfig
import markdown_lite

ROOT = govconfig.ROOT
OUT = ROOT / "web" / "data" / "manifest.json"
WEB = ROOT / "web"

# The order figure words are listed in the controls' "What do these mean?" panel: a generic order of every figure kind,
# filtered to the ones a government defines under display.measures (the engine's own list, not a fact about anyone).
FIGURE_ORDER = ["budget", "actual", "projected", "proposed", "revised", "amended", "adopted", "projection"]
# government.yaml `text` keys that are one sentence each, carried into the manifest's `text` (schemas/government.schema.json).
GOVERNMENT_SENTENCES = ("moved_definition", "data_center_line", "data_center_source", "proposed_no_detail", "proposed_total_only",
                        "overview_intro", "overview_name", "owes_rates_note")
# The generated data files the website knows how to read besides budget.json (web/app.js loadEntity, loadPositions).
# A government.yaml without `data_files` loads the ones its build wrote: these, in this order, when they exist.
DATA_FILES = {"eager": ("changes", "staffing", "fund_balance_gaap"), "lazy": ("positions",)}


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def _funds(gov: govconfig.Gov) -> list[dict]:
    """mapping/funds.csv as the site shows it, in file order."""
    path = gov.mapping / "funds.csv"
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        out.append({
            "name": r["name"],
            "role": r["role"],
            "paid_by": r["paid_by"],
            "paid_short": (r.get("paid_short") or "").strip(),
            # Funds and terms shows `long_description` where a government keeps `description` as a short name.
            "about": (r.get("long_description") or "").strip() or r["description"],
        })
    return out


def _corrections(gov: govconfig.Gov) -> list[dict] | None:
    """notes/site_corrections.csv (corrections to the site itself), newest first; None when the government keeps no
    such file. Rows with the same date keep the file's order."""
    path = gov.notes / "site_corrections.csv"
    if not path.exists():
        return None
    with path.open(newline="", encoding="utf-8") as f:
        rows = [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]
    return sorted(rows, key=lambda r: r["date"], reverse=True)


def _feature(mode, present: bool) -> bool:
    if mode is True or mode == "on":
        return True
    if mode is False or mode == "off":
        return False
    return bool(present)


def _features(gov: govconfig.Gov, budget: dict, tax_rows: list) -> dict:
    """Each feature resolved to true/false: `on`/`off` as set, `auto` = its data or file exists."""
    data = gov.web_data
    changes = _read_json(data / "changes.json") or {}
    present = {
        "reserve": bool(budget.get("reserve")),
        # A reserve shown as a projection curve (proposed/revised/projected figures) or as budget-and-actual balances:
        # the shape of the government's own reserve data decides, not its kind.
        "reserve_curve": any(e.get("measure") in ("proposed", "revised", "projected", "projection")
                             for e in (budget.get("reserve") or {}).get("entries") or []),
        "elected_units": any((u or {}).get("elected") for u in (budget.get("org") or {}).get("units") or []),
        "staffing": (data / "staffing.json").exists(),
        "actuals": bool(budget.get("actuals")),
        "audited": bool(budget.get("audited")),
        "projections": bool(budget.get("projection")),
        "tax_limit": bool(budget.get("tax_limit")),
        "tax_estimate": any(r.get("gov") == gov["route"] for r in tax_rows),
        "budget_calendar": (gov.content / "calendar.yaml").exists() or bool(gov["text"].get("budget_calendar_links")),
        "context_facts": bool(budget.get("context")),
        "unit_descriptions": bool((budget.get("org") or {}).get("desc_doc")),
        "income_sources": "income_sources" in budget,
        # A capital plan is its own file (scripts/build_capital.py): the page shows where the build wrote one.
        "capital": (data / "capital.json").exists(),
        # Project pages are their own file (scripts/build_projects.py): a page per project where the build wrote one.
        "projects": (data / "projects.json").exists(),
        # The Budget Projection page is its own file (scripts/build_projections.py): shown where the build wrote one.
        "budget_projection": (data / "projection.json").exists(),
        # The government's own debt schedule (scripts/build_debt.py): the Overview's debt panel shows it where written.
        "debt_schedule": (data / "debt.json").exists(),
        # Staff roles are their own file (scripts/build_roles.py): the page shows where the build wrote one.
        "roles": (data / "roles.json").exists(),
        # Staff counts are their own file (scripts/build_staff_counts.py): the section shows where the build wrote one.
        "staff_counts": (data / "staff_counts.json").exists(),
        # The Detail Budget to Actual progress panel (scripts/build_bta.py): the Overview shows it where the build wrote one.
        "bta_progress": (data / "bta.json").exists(),
        # The meetings and cited moments are their own file (scripts/build_meetings.py): every source link that points
        # into a recording reads it, and with no file each stays plain text.
        "meeting_refs": (data / "meetings.json").exists(),
        # The government's own forecast as presented at a meeting (scripts/build_presented_projection.py): the
        # Overview's panel shows it where the build wrote one, beside this site's model and never mixed with it.
        "presented_projection": (data / "presented_projection.json").exists(),
        # Its audited bond schedule (scripts/build_bond_schedule.py): the Overview's debt panel shows it where written.
        "bond_schedule": (data / "bond_schedule.json").exists(),
        # The What changed page either offers every pair of figures the site has (more than one comparison in the
        # changes data) or only the pairs the government's data holds.
        "changes_any_pair": len(changes.get("comparisons") or {}) > 1,
    }
    return {name: _feature(mode, present.get(name, False)) for name, mode in gov["features"].items()}


def _text(gov: govconfig.Gov, kind: dict) -> dict:
    """The government's reader-facing text: {name: HTML}. The kind's `text` sentences (inline Markdown) first, then every
    content/*.md block of this government (block Markdown; the website takes a one-paragraph block inline where a sentence
    is needed). A file holds one block, or several under `<!-- block: name -->` markers (markdown_lite.blocks)."""
    out = {k: markdown_lite.inline(v) for k, v in (kind.get("text") or {}).items()}
    # The government's own sentences from government.yaml `text` (the moved-work definition, the dedicated-revenue names):
    # inline Markdown, under the same names. source_labels is data, not a sentence: it is carried as written.
    for k in GOVERNMENT_SENTENCES:
        if gov["text"].get(k):
            out[k] = markdown_lite.inline(gov["text"][k])
    if gov["text"].get("source_labels"):
        out["source_labels"] = gov["text"]["source_labels"]
    if gov["text"].get("project_nav"):
        out["project_nav"] = gov["text"]["project_nav"]  # a name, not a sentence: carried as written
    seen = set()
    for path in sorted(gov.content.glob("*.md")):
        for name, html in markdown_lite.blocks(path.read_text(encoding="utf-8"), default=path.stem).items():
            if name in seen:
                raise govconfig.ConfigError(f"{govconfig.rel(path)}: block {name!r} is defined twice")
            seen.add(name)
            out[name] = html
    return out


def _doc_folders(gov: govconfig.Gov) -> dict:
    """{PDF file name: subfolder of sources/} for books saved in a subfolder (book YAML `folder`), so the website links
    them at <pdf_path><folder>/<file>."""
    return {cfg["source_doc"]: cfg["folder"] for cfg in govconfig.load_books(gov.id).values() if cfg.get("folder")}


def _inline(html: str) -> str:
    """A definition sits inside a <dd> as it always has: a single paragraph loses its <p> wrapper."""
    m = re.fullmatch(r"<p>(.*)</p>", html.strip(), re.S)
    return m.group(1) if m and "<p>" not in m.group(1) else html


TERMS_SKIP = {"id"}
SLOT_KEYS = {"balance"}   # top-level strings that are Markdown with {{slots}}


def _terms(gov: govconfig.Gov) -> dict | None:
    """content/terms.yaml with every definition converted from Markdown; {{slots}} are left for the site."""
    path = gov.content / "terms.yaml"
    if not path.exists():
        return None
    data = govconfig.read_yaml(path)

    def term(t: dict) -> dict:
        out = {"id": t["id"], "text": _inline(markdown_lite.convert(t["text"]))}
        if t.get("title"):
            out["title"] = t["title"]
        return out

    out: dict = {"figures": [term(f) for f in data["figures"]]}
    if data.get("funding"):
        out["funding"] = [term(t) for t in data["funding"]]
    if data.get("words"):
        out["words"] = [term(t) for t in data["words"]]
    if data.get("balance"):
        out["balance"] = _inline(markdown_lite.convert(data["balance"]))
    if data.get("not_shown"):
        out["not_shown"] = {k: (_inline(markdown_lite.convert(v)) if k == "text" else v) for k, v in data["not_shown"].items()}
    return out


def _calendar(gov: govconfig.Gov) -> dict | None:
    cal = govconfig.calendar(gov.id)
    if cal is None:
        return None
    return markdown_lite.convert_tree(cal, skip={"documents", "month", "who", "deadline", "new_year", "cite",
                                                  "when", "title", "nav_label", "missed_label", "id", "section_pages",
                                                  "html"})  # `sections[].html` is markup, not markdown: it is passed through as written


def government_entry(gov: govconfig.Gov, site: dict, tax_rows: list) -> dict | None:
    budget = _read_json(gov.web_data / "budget.json")
    if budget is None:
        return None
    kind = govconfig.load_kind(gov.kind)
    words = govconfig.vocabulary(gov.data)
    text = gov["text"]
    measures = gov["display"]["measures"]
    files = gov.get("data_files")
    if files is None:   # not listed: every file the site reads that the build wrote for this government
        files = {when: [n for n in names if (gov.web_data / f"{n}.json").exists()] for when, names in DATA_FILES.items()}
    entry = {
        "id": gov.id,
        "route": gov["route"],
        "kind": gov.kind,
        "kind_name": kind["name"],
        "label": text["switch_label"],
        "name": gov["name"],
        "short": gov["short_name"],
        "possessive": text["possessive"],
        "description": text["description"],
        "tagline": text["tagline"],
        "footer": text["footer"],
        "vocabulary": words,
        "figures": {m: {"label": govconfig.figure_label(gov.data, m), **({"status": v["status"]} if v.get("status") else {})}
                    for m, v in measures.items()},
        "figure_labels": {**kind.get("figure_labels", {}), **{m: govconfig.figure_label(gov.data, m) for m in measures}},
        "explain_figures": [m for m in FIGURE_ORDER if m in measures],
        "primary_fund": gov.primary_fund,
        "funds": _funds(gov),
        # government.yaml display.fund_names, in its order: the funds whose shown name differs from the book's
        "fund_names": [[k, v] for k, v in gov["display"].get("fund_names", {}).items()],
        # government.yaml display.income_group_by: "group" (the book's printed revenue groups) or "source"
        # (mapping/income_sources.csv names). app.js re-groups income for other year pairs by the same rule.
        "income_group_by": gov["display"].get("income_group_by", "group"),
        # government.yaml display.income_split: "department" shows the Overview's income by income-only area
        "income_split": gov["display"].get("income_split", "none"),
        "data_path": gov["data_path"],
        "pdf_path": gov["pdf_path"],
        "files": list(files.get("eager", [])),
        "lazy_files": list(files.get("lazy", [])),
        "features": _features(gov, budget, tax_rows),
        "terms": _terms(gov),
        "text": _text(gov, kind),
        "doc_folders": _doc_folders(gov),
    }
    # The spending categories that count as pay and benefits (kinds/<kind>.yaml `pay_categories`), for the Overview's
    # Staff summary (web/app.js payTotal). scripts/check_dataset.py checks each name is a category the budget prints.
    if kind.get("pay_categories"):
        entry["pay_categories"] = list(kind["pay_categories"])
    # Everyday words the search box understands (kinds/<kind>.yaml `search_words`, web/app.js searchWords).
    if kind.get("search_words"):
        entry["search_words"] = [dict(x) for x in kind["search_words"]]
    # A year that does not start in January is shown by its label (a July-June year stored as 2027 shows as "2026–27",
    # decision D1); a calendar year needs nothing, and the site shows the stored year as it is.
    if gov["fiscal_year"]["start_month"] != 1:
        entry["fiscal_year"] = {"start_month": gov["fiscal_year"]["start_month"], "label": gov["fiscal_year"]["label"]}
    if (gov.get("org") or {}).get("as_of"):
        entry["org_as_of"] = gov["org"]["as_of"]
    if gov["display"].get("reserve_name"):
        entry["reserve_name"] = gov["display"]["reserve_name"]
    # A form that prints a Fund Balance and a Schedule of Indebtedness gets a page of its own for them: one column per
    # 30 June, the balance beside what the district owes (web/app.js renders it at /<route>/fund-balance/).
    if budget.get("reserve") and budget.get("debt"):
        entry["fund_balance_page"] = True
    if text.get("title_suffix"):
        entry["title_suffix"] = text["title_suffix"]
    # government.yaml `debt_service`: the budget lines that pay debt, so the Overview's debt panel can say what the
    # newest budget year sets aside for principal and interest (web/app.js owesPaymentsHTML).
    if gov.get("debt_service"):
        entry["debt_service"] = gov["debt_service"]
    # government.yaml `pension_contribution`: the budget lines that pay into the pension plans (web/app.js pensionCostHTML).
    if gov.get("pension_contribution"):
        entry["pension_contribution"] = gov["pension_contribution"]
    if text.get("adopted"):
        entry["adopted"] = text["adopted"]
    # government.yaml `text.adoption`: a proposal adopted before its adopted book is out (web/app.js adoptionOf).
    if text.get("adoption"):
        entry["adoption"] = text["adoption"]
    cal = _calendar(gov)
    if cal is not None:
        entry["calendar"] = cal
    ab = govconfig.about(gov.id)
    if ab is not None:
        entry["about"] = ab
        corrections = _corrections(gov)
        if corrections is not None:
            entry["about"] = {**ab, "corrections": corrections}
    # The project pages' addresses and the sentences that link to them (the Overview's debt panel, named department
    # pages), from projects.json (scripts/build_projects.py); the page itself loads the file only when opened.
    if entry["features"].get("projects"):
        pj = _read_json(gov.web_data / "projects.json") or {}
        entry["projects"] = [{"slug": p["slug"], "title": p["title"], "links": p.get("links") or {}}
                             for p in pj.get("projects") or []]
    # The Budget Projection page's header label and title (content/projection.yaml); the page loads its file when opened.
    if entry["features"].get("budget_projection"):
        pr = _read_json(gov.web_data / "projection.json") or {}
        entry["projection"] = {"nav": pr.get("nav") or pr.get("title"), "title": pr.get("title") or pr.get("nav")}
    return entry


def build() -> dict:
    site = govconfig.load_site()
    tax = site.get("tax_estimate")
    tax_rows = ((_read_json(WEB / tax["rates"]) or {}).get("rates", [])) if tax else []
    govs = {}
    for gid in site["governments"]:
        e = government_entry(govconfig.government(gid), site, tax_rows)
        if e is not None:
            govs[gid] = e
    if site["default_government"] not in govs:
        raise govconfig.ConfigError(f"site.yaml, field default_government: {site['default_government']!r} has no "
                                    f"built data (web/<data_path>budget.json); build it first")
    out_site = {
        "title": site["title"],
        "contact_email": site["contact_email"],
        "repository": site["repository"],
        "default_government": site["default_government"],
        "governments": [g for g in site["governments"] if g in govs],
    }
    if site.get("description"):
        out_site["description"] = site["description"]
    if site.get("url"):
        out_site["url"] = site["url"]   # the site's own address: build_pages writes sitemap.xml and robots.txt from it
    if tax:
        out_site["tax_estimate"] = tax
    return {"site": out_site, "governments": govs}


def render(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1) + "\n"


def write(path: Path = OUT) -> Path:
    path.write_text(render(build()), encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description="Write web/data/manifest.json from site.yaml, kinds/ and governments/.")
    ap.add_argument("--check", action="store_true", help="exit 1 when the written manifest is out of date")
    a = ap.parse_args()
    if a.check:
        now = render(build())
        old = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if now != old:
            print(f"{govconfig.rel(OUT)} is out of date: run python scripts/manifest.py")
            return 1
        print(f"{govconfig.rel(OUT)} is up to date")
        return 0
    p = write()
    print(f"Manifest: {govconfig.rel(p)} ({p.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
