#!/usr/bin/env python3
"""Write a page for every address of the site, so each real path (/<route>/, /<route>/changes, ...) opens the site.

The site is one page (web/index.html) that draws every view in the browser from the address. GitHub Pages has no
server rewrites, so an address works only when a file sits at that path: this script copies web/index.html, byte for
byte, to web/<route>/<page>/index.html for every address the site has. The page's asset links are root-absolute
(/styles.css, /app.js), so one file serves every depth. web/index.html itself stays the root page (/), which opens the
default government; web/404.html (the same page) lets GitHub Pages hand any other path to the site, which shows its
"Page not found" view.

Addresses per government, all from web/data/manifest.json and the government's web/<data_path>budget.json:

  /<route>/                                   the overview
  /<route>/changes, about, terms, tax         the government's pages
  /<route>/budget-calendar                    every government: one without the feature shows its "no calendar yet" view
  /<route>/department/<slug>                  every department in budget.json org.departments
  /<route>/department/<slug>/bureau/<slug>    every unit in budget.json org.units

The department and unit slugs are the ones budget.json carries (the site's links use them); each must already be in
the form slug() gives (the same rule as slug() in web/app.js), so every address is a plain path.

Usage:
    python scripts/build_pages.py            write the pages (build_dataset.py calls write() after the manifest)
    python scripts/build_pages.py --check    exit 1 listing any page that is missing, stale or no longer an address
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

import govconfig

ROOT = govconfig.ROOT
WEB = ROOT / "web"
MANIFEST = WEB / "data" / "manifest.json"
TEMPLATE = WEB / "index.html"
NOT_FOUND = WEB / "404.html"


def slug(s: str) -> str:
    """slug() in web/app.js: lowercase, '&' -> ' and ', every run of other characters -> '-', no '-' at either end."""
    return re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", str(s).lower().replace("&", " and ")))


_META = re.compile(r'(<meta name="description" content=")[^"]*(">)')
_TITLE = re.compile(r"(<title>)[^<]*(</title>)")


def stamp(page: str, manifest: dict) -> str:
    """web/index.html with the site's title and description (site.yaml, via the manifest) in its tags, so the browser
    tab, link previews and crawlers that do not run app.js read them; app.js still replaces the description with the
    open government's own."""
    title = html.escape(manifest["site"].get("title") or "", quote=False)
    stamped, n = _TITLE.subn(lambda m: m.group(1) + title + m.group(2), page, count=1)
    if n != 1:
        raise govconfig.ConfigError(f"{govconfig.rel(TEMPLATE)} has no <title>…</title> tag to fill")
    text = html.escape(manifest["site"].get("description") or "", quote=True)
    stamped, n = _META.subn(lambda m: m.group(1) + text + m.group(2), stamped, count=1)
    if n != 1:
        raise govconfig.ConfigError(f"{govconfig.rel(TEMPLATE)} has no <meta name=\"description\" content=\"...\"> tag to fill")
    return stamped


def _read_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise govconfig.ConfigError(f"{govconfig.rel(path)} is missing: build the data first (build_dataset.py)")


def government_pages(entry: dict) -> list[str]:
    """Every address of one government, as page paths under /<route>/ ('' = the overview)."""
    # budget-calendar is an address for every government: the switch link on a calendar page points at another
    # government's calendar, and one without the feature draws its "no calendar yet" view (renderCalendar), so the
    # address must exist for that direct open to work.
    pages = ["", "changes", "about", "terms", "tax", "budget-calendar"]
    budget = _read_json(WEB / entry["data_path"] / "budget.json")
    if budget.get("proposed"):
        pages.append("proposed")   # the newest year's Revenue and Expense Summary reports (app.js proposedPage)
    org = budget.get("org") or {}
    depts = org.get("departments") or []
    for d in depts:
        pages.append(f"department/{_path_slug(d['slug'], entry)}")
    for u in org.get("units") or []:
        pages.append(f"department/{_path_slug(depts[u['dept']]['slug'], entry)}/bureau/{_path_slug(u['slug'], entry)}")
    return pages


def _path_slug(s: str, entry: dict) -> str:
    if not s or slug(s) != s:
        raise govconfig.ConfigError(f"{govconfig.rel(WEB / entry['data_path'] / 'budget.json')}: org slug {s!r} is not "
                                    f"in slug form ({slug(s)!r}); it cannot be an address")
    return s


def _reserved(manifest: dict) -> set[str]:
    """Top-level names under web/ the site's own files use (data/, pdfs/, ...): no route may take one."""
    names = {p.name for p in WEB.iterdir() if p.name != "index.html"}
    routes = {e["route"] for e in manifest["governments"].values()}
    return names - routes


def expected(manifest: dict | None = None) -> dict[Path, str | None]:
    """{file to write: government id it belongs to (None for the site-wide 404 page)}."""
    manifest = manifest or _read_json(MANIFEST)
    reserved = _reserved(manifest)
    out: dict[Path, str | None] = {NOT_FOUND: None}
    for gid in manifest["site"]["governments"]:
        entry = manifest["governments"][gid]
        route = entry["route"]
        if not route or slug(route) != route or route in reserved:
            raise govconfig.ConfigError(f"government {gid}: route {route!r} cannot be a top-level address under web/")
        for page in government_pages(entry):
            out[WEB / route / page / "index.html" if page else WEB / route / "index.html"] = gid
    return out


def _generated(manifest: dict) -> list[Path]:
    """Every index.html now under a government's route folder (all of them are this script's output)."""
    found = []
    for entry in manifest["governments"].values():
        folder = WEB / entry["route"]
        if folder.is_dir():
            found += sorted(folder.rglob("index.html"))
    return found


def write() -> int:
    """Write every page; remove pages for addresses that no longer exist. Returns the number of pages."""
    manifest = _read_json(MANIFEST)
    want = expected(manifest)
    page = stamp(TEMPLATE.read_text(encoding="utf-8"), manifest)
    if TEMPLATE.read_text(encoding="utf-8") != page:
        TEMPLATE.write_text(page, encoding="utf-8")
    for path in want:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != page:
            path.write_text(page, encoding="utf-8")
    for path in _generated(manifest):
        if path not in want:
            path.unlink()
            d = path.parent
            while d != WEB and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
    return len(want)


def check(gov_id: str | None = None) -> int:
    """Print one line per problem (or one ok line) and return the number of problems. With a government id, check that
    government's pages, plus the site-wide 404 page for the default government."""
    manifest = _read_json(MANIFEST)
    want = expected(manifest)
    default = manifest["site"]["default_government"]
    scope = None if gov_id is None else {gov_id} | ({None} if gov_id == default else set())
    page = TEMPLATE.read_text(encoding="utf-8")
    bad = 0
    if stamp(page, manifest) != page:
        print(f"FAIL {govconfig.rel(TEMPLATE)}: the title or meta description is not the site's in site.yaml")
        bad += 1
    mine = [p for p, g in want.items() if scope is None or g in scope]
    for path in mine:
        if not path.exists():
            print(f"FAIL page missing: {govconfig.rel(path)}")
            bad += 1
        elif path.read_text(encoding="utf-8") != page:
            print(f"FAIL page stale (differs from web/index.html): {govconfig.rel(path)}")
            bad += 1
    routes = {manifest["governments"][g]["route"] for g in (scope or manifest["governments"])
              if g and g in manifest["governments"]}   # a government site.yaml does not list has no pages
    for path in _generated(manifest):
        if path not in want and path.relative_to(WEB).parts[0] in routes:
            print(f"FAIL page for an address the site no longer has: {govconfig.rel(path)}")
            bad += 1
    if not bad:
        print(f"ok   pages: {len(mine)} address pages{'' if gov_id is None else f' for {gov_id}'} match web/index.html")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser(description="Write web/<route>/.../index.html for every address of the site.")
    ap.add_argument("--check", action="store_true", help="exit 1 when a page is missing, stale or not an address")
    a = ap.parse_args()
    if a.check:
        bad = check()
        if bad:
            print(f"{bad} page(s) out of date: run python scripts/build_pages.py")
        return 1 if bad else 0
    n = write()
    print(f"Pages: {n - 1} address pages + web/404.html under web/ (from {govconfig.rel(TEMPLATE)})")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
