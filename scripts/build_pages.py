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
  /<route>/home-rule                         the panels of that calendar file marked page: home-rule (the City's
                                              Home Rule page); an address only where the file has a `home_rule` block
  /<route>/department/<slug>                  every department in budget.json org.departments
  /<route>/project/<slug>                     every project in projects.json (scripts/build_projects.py), where built
  /<route>/department/<slug>/bureau/<slug>    every unit in budget.json org.units

The department and unit slugs are the ones budget.json carries (the site's links use them); each must already be in
the form slug() gives (the same rule as slug() in web/app.js), so every address is a plain path.

It also writes the site's two address files, from the same list and site.yaml `url` (the manifest carries it):
web/sitemap.xml lists every address page above as an absolute <loc>, with no <lastmod> (the build knows no date it
could vouch for), and web/robots.txt allows everything and points at the sitemap. A site.yaml with no `url` writes
neither: a sitemap needs absolute addresses, and the build does not invent one.

Usage:
    python scripts/build_pages.py            write the pages (build_dataset.py calls write() after the manifest)
    python scripts/build_pages.py --check    exit 1 listing any page that is missing, stale or no longer an address,
                                             or any sitemap/robots.txt problem
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote

import govconfig

ROOT = govconfig.ROOT
SITEMAP_NS = "http://www.sitemaps.org/schemas/sitemap/0.9"
WEB = ROOT / "web"
MANIFEST = WEB / "data" / "manifest.json"
TEMPLATE = WEB / "index.html"
NOT_FOUND = WEB / "404.html"
SITEMAP = WEB / "sitemap.xml"
ROBOTS = WEB / "robots.txt"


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


def detail_pages(entry: dict, budget: dict) -> list[str]:
    """The detail-page addresses of one government: the Overview's long sections that have content here.

    Each test is the same gate web/app.js's detail pages draw by, read from the same data (the manifest entry and
    budget.json), so an address written here is a page the site draws and an address not written here opens the
    site's "Page not found" — the build and the site cannot disagree about where a page exists."""
    feats = entry.get("features") or {}
    txt = entry.get("text") or {}
    rows_of = lambda block: (budget.get(block) or {}).get("rows") or []   # noqa: E731 - a block's rows, or none
    out: list[str] = []
    # Staff: the Overview's one Staff slot — a budgeted-positions schedule, the staff counts, or the state's roles.
    if feats.get("staffing") or feats.get("staff_counts") or feats.get("roles"):
        out.append("staff")
    # Debt and pensions: what the government owes, the audit's bond schedule, the pension plans, the fund balance and debt.
    owes = bool(txt.get("owes_title")) and any(
        r.get("column") == "ending" and r.get("class") == "borrowing" for r in rows_of("audited_debt"))
    bond = bool(feats.get("bond_schedule")) and bool(txt.get("bs_title"))
    pensions = bool(txt.get("pension_title")) and len(rows_of("pensions")) > 0
    year_end = bool(budget.get("reserve")) and bool(budget.get("debt")) and len(rows_of("debt")) > 0
    if owes or bond or pensions or year_end:
        out.append("debt-and-pensions")
    # Funds: the by-fund panel needs more than one fund; the audit statement needs the audited feature.
    if feats.get("audited") or len(budget.get("funds") or []) > 1:
        out.append("funds")
    # Income sources: the government maps its income sources.
    if feats.get("income_sources"):
        out.append("income-sources")
    # Departments: the flat org chart's department panel (the County today).
    if (budget.get("org") or {}).get("flat"):
        out.append("departments")
    # Spending through the year: the monthly Detail Budget to Actual report, a page of its own (the City only: the
    # government whose build wrote bta.json, manifest features.bta_progress).
    if feats.get("bta_progress"):
        out.append("spending-so-far")
    # Per resident: the population panel.
    if txt.get("per_resident_title") and len(rows_of("population")) > 0:
        out.append("per-resident")
    return out


def government_pages(entry: dict) -> list[str]:
    """Every address of one government, as page paths under /<route>/ ('' = the overview)."""
    # budget-calendar is an address for every government: the switch link on a calendar page points at another
    # government's calendar, and one without the feature draws its "no calendar yet" view (renderCalendar), so the
    # address must exist for that direct open to work.
    pages = ["", "changes", "about", "corrections", "terms", "tax", "budget-calendar"]   # corrections: the list moved off About; linked from About, never the header
    # The Home Rule page is a second page from the same calendar file (its `home_rule` block): only a government whose
    # file has one gets the address.
    if (entry.get("calendar") or {}).get("home_rule"):
        pages.append("home-rule")
    budget = _read_json(WEB / entry["data_path"] / "budget.json")
    # The Fund Balance and debt page exists where the forms print both a Fund Balance Summary and a debt schedule
    # (manifest.py sets `fund_balance_page` on the same rule).
    if budget.get("reserve") and budget.get("debt"):
        pages.append("fund-balance")
    # The capital plan page exists where the government's build wrote capital.json (manifest features.capital).
    if (entry.get("features") or {}).get("capital"):
        pages.append("capital")
    # A page per project where the build wrote projects.json (manifest features.projects and its `projects` list).
    if (entry.get("features") or {}).get("projects"):
        pages += [f"project/{p['slug']}" for p in entry.get("projects") or []]
    # The Budget Projection page exists where the build wrote projection.json (manifest features.budget_projection).
    if (entry.get("features") or {}).get("budget_projection"):
        pages.append("budget-projection")
    # The staff roles page exists where the government's build wrote roles.json (manifest features.roles).
    if (entry.get("features") or {}).get("roles"):
        pages.append("staff-roles")
    # The detail pages: the Overview's long sections that have content here, decided by the same tests web/app.js
    # draws them by (detail_pages), from the same data.
    pages += detail_pages(entry, budget)
    org = budget.get("org") or {}
    depts = org.get("departments") or []
    for d in depts:
        pages.append(f"department/{_path_slug(d['slug'], entry)}")
    for u in org.get("units") or []:
        if not depts[u["dept"]].get("bureaus", True):
            continue   # a department without bureaux has no bureau addresses: its own page is every unit's page
        pages.append(f"department/{_path_slug(depts[u['dept']]['slug'], entry)}/bureau/{_path_slug(u['slug'], entry)}")
    return pages


REDIRECT_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex">
<link rel="canonical" href="{href}">
<meta http-equiv="refresh" content="0; url={href}">
<title>Moved</title>
</head>
<body><p>This page moved to <a href="{href}">{href}</a>.</p></body>
</html>
"""


def government_redirects(entry: dict) -> dict[str, str]:
    """{old address (page path under /<route>/): the address it now lives at} from budget.json `redirects`.

    A government writes the list when an address changes (an old page address, a group that became a page); the site
    keeps the old link working with a small stub, because GitHub Pages has no rewrites. Each `to` is written the way
    the site addresses its own pages: a page path, optionally a query and a fragment, under the same government
    ("?f=General Fund#sec-flow")."""
    budget = _read_json(WEB / entry["data_path"] / "budget.json")
    pages = government_pages(entry)
    out: dict[str, str] = {}
    for r in budget.get("redirects") or []:
        frm = str(r.get("from") or "").strip("/")
        to = str(r.get("to") or "").strip()
        if not frm or not to:
            raise govconfig.ConfigError(f"{govconfig.rel(WEB / entry['data_path'] / 'budget.json')}: a redirect needs "
                                        f"both 'from' and 'to' ({r!r})")
        if frm in pages:
            raise govconfig.ConfigError(f"{govconfig.rel(WEB / entry['data_path'] / 'budget.json')}: redirect from "
                                        f"{frm!r}, which is still a page of this government")
        if any(not seg or slug(seg) != seg for seg in frm.split("/")):
            raise govconfig.ConfigError(f"{govconfig.rel(WEB / entry['data_path'] / 'budget.json')}: redirect from "
                                        f"{frm!r} is not a plain path (segments like \"department/general-government\")")
        if frm in out:
            raise govconfig.ConfigError(f"{govconfig.rel(WEB / entry['data_path'] / 'budget.json')}: redirect from "
                                        f"{frm!r} listed twice")
        path, _, frag = to.partition("#")
        page, _, query = path.partition("?")
        page = page.strip("/")
        if page not in pages:
            raise govconfig.ConfigError(f"{govconfig.rel(WEB / entry['data_path'] / 'budget.json')}: redirect to "
                                        f"{to!r} does not name an address of this government ({page!r})")
        href = f"/{entry['route']}/" + (f"{page}/" if page else "")
        if query:
            href += "?" + quote(query, safe="=&")
        if frag:
            href += "#" + frag
        out[frm] = href
    return out


def _redirect_path(route: str, page: str) -> Path:
    return WEB / route / page / "index.html" if page else WEB / route / "index.html"


def _redirect_stub(href: str) -> str:
    return REDIRECT_TEMPLATE.format(href=html.escape(href, quote=True))


def expected_redirects(manifest: dict | None = None) -> dict[Path, str]:
    """{file to write: the href it sends to} — a stub, never the site's page."""
    manifest = manifest or _read_json(MANIFEST)
    out: dict[Path, str] = {}
    for gid in manifest["site"]["governments"]:
        entry = manifest["governments"][gid]
        for page, href in government_redirects(entry).items():
            out[_redirect_path(entry["route"], page)] = href
    return out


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


def _site_url(manifest: dict) -> str | None:
    """The site's own address (site.yaml `url`, carried by the manifest) without its trailing slash: the base of an
    absolute link, so a caller appends a path that starts with '/'. None when the site sets no address."""
    url = str((manifest["site"].get("url") or "")).strip().rstrip("/")
    return url or None


def _address_of(path: Path) -> str:
    """The address a page file answers: web/city/terms/index.html -> '/city/terms/'."""
    rel = path.relative_to(WEB).as_posix()
    return "/" + rel[: -len("index.html")]


def site_addresses(manifest: dict | None = None) -> list[str]:
    """Every address the build answers under the site's root, in the order the pages are written. '/' is not one: the
    root page draws the default government's overview, which is that government's own address (/city/ and so on)."""
    manifest = manifest or _read_json(MANIFEST)
    return [_address_of(p) for p in expected(manifest) if p != NOT_FOUND]


def expected_sitemap(manifest: dict | None = None) -> str | None:
    """sitemap.xml: one <loc> for every address page the build writes, under the site's own address (site.yaml `url`).
    Only <loc>: the build knows no date it could vouch for, and it does not guess one. None when site.yaml sets no url,
    which is the only case where the build writes no sitemap."""
    manifest = manifest or _read_json(MANIFEST)
    base = _site_url(manifest)
    if not base:
        return None
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    lines += [f"  <url>\n    <loc>{html.escape(base + a, quote=False)}</loc>\n  </url>" for a in site_addresses(manifest)]
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


def expected_robots(manifest: dict | None = None) -> str | None:
    """robots.txt: the whole site is public, and the sitemap is where the crawlers are told to find it."""
    manifest = manifest or _read_json(MANIFEST)
    base = _site_url(manifest)
    return None if not base else f"User-agent: *\nAllow: /\n\nSitemap: {base}/sitemap.xml\n"


def write() -> int:
    """Write every page, the sitemap and robots.txt; remove pages for addresses that no longer exist. Returns the
    number of pages (the 404 page counts as one)."""
    manifest = _read_json(MANIFEST)
    want = expected(manifest)
    redirects = expected_redirects(manifest)
    clash = set(redirects) & set(want)
    if clash:
        raise govconfig.ConfigError("redirect from an address that is also a page: "
                                    + ", ".join(govconfig.rel(p) for p in sorted(clash)))
    page = stamp(TEMPLATE.read_text(encoding="utf-8"), manifest)
    if TEMPLATE.read_text(encoding="utf-8") != page:
        TEMPLATE.write_text(page, encoding="utf-8")
    for path in want:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists() or path.read_text(encoding="utf-8") != page:
            path.write_text(page, encoding="utf-8")
    for path, href in redirects.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        stub = _redirect_stub(href)
        if not path.exists() or path.read_text(encoding="utf-8") != stub:
            path.write_text(stub, encoding="utf-8")
    # The site's own address files, from the same manifest: a sitemap of every address written above, and robots.txt
    # pointing at it. A site with no `url` in site.yaml writes neither (a sitemap needs absolute addresses).
    sitemap, robots = expected_sitemap(manifest), expected_robots(manifest)
    for path, text in ((SITEMAP, sitemap), (ROBOTS, robots)):
        if text is None:
            if path.exists():
                path.unlink()
        elif not path.exists() or path.read_text(encoding="utf-8") != text:
            path.write_text(text, encoding="utf-8")
    for path in _generated(manifest):
        if path not in want and path not in redirects:
            path.unlink()
            d = path.parent
            while d != WEB and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
    return len(want) + len(redirects)


def check_sitemap(manifest: dict) -> int:
    """Print one line per problem with sitemap.xml / robots.txt and return how many there are. The sitemap must list
    every address page the build writes and nothing else; a `<loc>` that is not one of those addresses is a failure,
    not a warning, because a sitemap tells search engines what the site has."""
    sitemap, robots = expected_sitemap(manifest), expected_robots(manifest)
    if sitemap is None:   # the site sets no url: it writes no sitemap, so there is none to check
        if not SITEMAP.exists():
            return 0
        print(f"FAIL {govconfig.rel(SITEMAP)} is there but site.yaml sets no `url`: without the site's own address "
              f"the build writes no sitemap")
        return 1
    if not SITEMAP.exists():
        print(f"FAIL sitemap missing: {govconfig.rel(SITEMAP)} (run python scripts/build_pages.py)")
        return 1
    base = _site_url(manifest) or ""
    text = SITEMAP.read_text(encoding="utf-8")
    try:
        found = [e.text or "" for e in ET.fromstring(text).iter(f"{{{SITEMAP_NS}}}loc")]
    except ET.ParseError as e:
        print(f"FAIL {govconfig.rel(SITEMAP)} is not XML: {e}")
        return 1
    want = {_address_of(p) for p in expected(manifest) if p != NOT_FOUND}
    bad = 0
    stale = [u for u in found if not u.startswith(base) or u[len(base):] not in want]
    if stale:
        print(f"FAIL {govconfig.rel(SITEMAP)} lists a <loc> that is not one of the site's addresses: "
              + ", ".join(stale[:5]) + (" …" if len(stale) > 5 else ""))
        bad += 1
    seen = set(found)
    missing = sorted(a for a in want if base + a not in seen)
    if missing:
        print(f"FAIL {govconfig.rel(SITEMAP)} leaves out {len(missing)} address page(s) the build writes, e.g. "
              + ", ".join(base + a for a in missing[:3]))
        bad += 1
    if not bad and text != sitemap:
        print(f"FAIL {govconfig.rel(SITEMAP)} is out of date (run python scripts/build_pages.py)")
        bad += 1
    if robots is not None:
        if not ROBOTS.exists():
            print(f"FAIL robots.txt missing: {govconfig.rel(ROBOTS)} (run python scripts/build_pages.py)")
            bad += 1
        elif ROBOTS.read_text(encoding="utf-8") != robots:
            print(f"FAIL {govconfig.rel(ROBOTS)} is out of date (run python scripts/build_pages.py)")
            bad += 1
    return bad


def check(gov_id: str | None = None) -> int:
    """Print one line per problem (or one ok line) and return the number of problems. With a government id, check that
    government's pages, plus the site-wide 404 page for the default government."""
    manifest = _read_json(MANIFEST)
    want = expected(manifest)
    redirects = expected_redirects(manifest)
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
    for path, href in redirects.items():
        if not path.exists():
            print(f"FAIL redirect missing: {govconfig.rel(path)}")
            bad += 1
        elif path.read_text(encoding="utf-8") != _redirect_stub(href):
            print(f"FAIL redirect stale: {govconfig.rel(path)}")
            bad += 1
    routes = {manifest["governments"][g]["route"] for g in (scope or manifest["governments"])
              if g and g in manifest["governments"]}   # a government site.yaml does not list has no pages
    for path in _generated(manifest):
        if path not in want and path not in redirects and path.relative_to(WEB).parts[0] in routes:
            print(f"FAIL page for an address the site no longer has: {govconfig.rel(path)}")
            bad += 1
    # The sitemap is site-wide (one file for every government's addresses), so it is checked whatever the scope: a
    # sitemap that leaves an address out or lists one the site does not have misleads the search engines whichever
    # government's build ran.
    bad += check_sitemap(manifest)
    if not bad:
        extra = f" and {len(redirects)} redirect{'s' if len(redirects) != 1 else ''}" if redirects else ""
        print(f"ok   pages: {len(mine)} address pages{'' if gov_id is None else f' for {gov_id}'} match web/index.html{extra}")
        smap = expected_sitemap(manifest)
        if smap is not None:
            print(f"ok   sitemap: {len(site_addresses(manifest))} addresses in {govconfig.rel(SITEMAP)}, "
                  f"{govconfig.rel(ROBOTS)} points at it")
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
    smap = expected_sitemap()
    if smap is None:
        print(f"Sitemap: none (site.yaml sets no `url`, so there is no absolute address to write one from)")
    else:
        print(f"Sitemap: {len(site_addresses())} addresses in {govconfig.rel(SITEMAP)}; {govconfig.rel(ROBOTS)} points at it")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
