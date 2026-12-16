#!/usr/bin/env python3
"""Check a government's meeting references: every cited moment resolves to a meeting, a video and a real time.

Tests the three hand-kept files behind the site's links into meeting videos (scripts/validate_config.py has already
checked each value against its schema; this checks the files against each other and against the documents):

  mapping/meetings.csv        one row per meeting
    1. meeting_id unique and starting with <date>-<board>; a date not in the future;
    2. minutes_doc, when set, is a PDF under sources/ and minutes_page is one of its pages;
  mapping/meeting_videos.csv  one row per video of a meeting
    3. the meeting exists; (meeting, part) and the video id are each listed once; checked not in the future;
  notes/meeting_refs.csv      one row per cited moment
    4. ref_id unique; the meeting exists and the video is one of that meeting's videos;
    5. 0 <= start_s < end_s <= the video's duration_s, and the moment is at most 120 seconds long;
    6. every document named (confirm_doc, about_doc) is under sources/ and its page exists; a still is a file
       under sources/Meetings/;
    7. the printed record comes first. relation `questions` may question only a document with a recorded date, dated
       before the meeting: about_doc must be a book whose YAML sets dated_on and about_dated must equal it (a
       statement may question only a document with a recorded date); one dated on the meeting day or later wins, and
       the row is refused (use `context`). `context` may name any document; when it is a book whose YAML sets
       dated_on, about_dated must equal it;
    8. a resident's statement is cited only when a staff or official row of the same meeting confirms it
       (`confirms`), and only a staff or official row may confirm, and only a resident's statement;
    9. checked (when set) is not in the future and not before the meeting. A row with no checked date is a draft (its
       quote may be drafted from captions, basis captions): counted and listed, never a failure, and never shown.
   10. the site's file (web/<data_path>/meetings.json, written by scripts/build_meetings.py) lists every meeting
       and every video row once and exactly the checked moments, carries what the CSVs do (meeting titles and dates,
       video platforms, parts and lengths, and each moment's times, quote, role, kind, relation and document), and
       holds no key named like a person's. A government whose feature is off has no file to check.

Returns the failure count; prints "no meeting references" and returns 0 for a government that keeps none of the
files. Needs pypdfium2 (the build's own dependency) for the page checks.

Usage:
    python scripts/check_meeting_refs.py --all        every government in site.yaml (check_dataset.py calls it)
    python scripts/check_meeting_refs.py --gov <id>
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import re
import sys
from collections import Counter
from pathlib import Path

import govconfig

MEETINGS, VIDEOS, REFS = "meetings.csv", "meeting_videos.csv", "meeting_refs.csv"
MAX_WINDOW_S = 120
SPEAKERS_WHO_CONFIRM = ("staff", "official")
# The site's file and the feature that writes it (scripts/build_meetings.py).
SITE_FILE = "meetings.json"
FEATURE = "meeting_refs"
# A key named like one of these is a person's detail, which no file the site reads may carry. Copied from
# check_staff_counts.py on purpose: the two modules check the same thing and neither should break with the other.
PERSONAL = ("name", "firstname", "lastname", "fullname", "middlename", "publicid", "personid", "employeeid",
            "gender", "sex", "race", "ethnicity", "age", "birthdate", "dateofbirth", "dob", "address", "street",
            "email", "phone", "ssn", "salary")

_pages: dict = {}


def mark(ok: bool) -> str:
    return "ok  " if ok else "FAIL"


def read(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def norm(name: str) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower())


def personal_keys(node, path: str = "") -> list[str]:
    """Every JSON key under `node` that is named like a person's, with where it sits."""
    out = []
    if isinstance(node, dict):
        for k, v in node.items():
            here = f"{path}.{k}" if path else k
            if norm(k) in PERSONAL:
                out.append(f"{here} (key {k!r})")
            elif isinstance(v, (dict, list)):
                out += personal_keys(v, here)
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out += personal_keys(v, f"{path}[{i}]")
    return out


def describe(ids: list[str]) -> str:
    """A list of ids for a failure message: how many, and which when there are few."""
    shown = ", ".join(ids[:6]) + (", …" if len(ids) > 6 else "")
    return f"{len(ids)} ({shown})" if ids else "0"


def page_count(gov, doc: str) -> int | None:
    """How many pages a PDF under the government's sources/ has; None when the file is not there."""
    if doc not in _pages:
        path = gov.source_path(doc)
        if not path.exists():
            _pages[doc] = None
        else:
            import pypdfium2 as pdfium   # deferred: only a cited document needs it
            with pdfium.PdfDocument(str(path)) as pdf:
                _pages[doc] = len(pdf)
    return _pages[doc]


def book_dates(gov) -> dict[str, str]:
    """source_doc -> dated_on, for every book YAML that sets one."""
    out = {}
    for p in govconfig.book_files(gov.id):
        data = govconfig.read_yaml(p) or {}
        if data.get("dated_on"):
            out[data["source_doc"]] = str(data["dated_on"])
    return out


def as_date(text: str) -> datetime.date | None:
    try:
        return datetime.date.fromisoformat(text)
    except (TypeError, ValueError):
        return None


def check(gov) -> int:
    meetings = read(gov.mapping / MEETINGS)
    videos = read(gov.mapping / VIDEOS)
    refs = read(gov.notes / REFS)
    if not (gov.mapping / MEETINGS).exists() and not (gov.mapping / VIDEOS).exists() and not (gov.notes / REFS).exists():
        print("ok   no meeting references")
        return 0
    bad = 0
    today = datetime.date.today()

    def fail(msg: str) -> None:
        nonlocal bad
        bad += 1
        print(f"FAIL {msg}")

    def doc_page(where: str, doc: str, page: str) -> None:
        n = page_count(gov, doc)
        if n is None:
            fail(f"{where}: {doc} is not under {govconfig.rel(gov.sources)}")
        elif not page or not 1 <= int(page) <= n:
            fail(f"{where}: page {page or '(none)'} is not a page of {doc} ({n} pages)")

    # 1-2. meetings
    by_id: dict[str, dict] = {}
    for i, r in enumerate(meetings, start=2):
        where = f"mapping/{MEETINGS} line {i}"
        mid = r["meeting_id"]
        if mid in by_id:
            fail(f"{where}: meeting_id {mid!r} is listed twice")
        by_id[mid] = r
        if not mid.startswith(f"{r['date']}-{r['board']}"):
            fail(f"{where}: meeting_id {mid!r} does not start with its date and board ({r['date']}-{r['board']})")
        d = as_date(r["date"])
        if d and d > today:
            fail(f"{where}: {r['date']} is in the future")
        if r.get("minutes_doc"):
            doc_page(where, r["minutes_doc"], r.get("minutes_page", ""))

    # 3. videos
    video_of: dict[str, dict] = {}
    for key, n in Counter((r["meeting_id"], r["part"]) for r in videos).items():
        if n > 1:
            fail(f"mapping/{VIDEOS}: {key[0]} part {key[1]} is listed {n} times")
    for i, r in enumerate(videos, start=2):
        where = f"mapping/{VIDEOS} line {i}"
        if r["meeting_id"] not in by_id:
            fail(f"{where}: meeting {r['meeting_id']!r} is not in mapping/{MEETINGS}")
        if r["video_id"] in video_of:
            fail(f"{where}: video {r['video_id']} is listed twice")
        video_of[r["video_id"]] = r
        d = as_date(r["checked"])
        if d and d > today:
            fail(f"{where}: checked {r['checked']} is in the future")

    # 4-9. refs
    dated = book_dates(gov)
    ref_of: dict[str, dict] = {}
    for i, r in enumerate(refs, start=2):
        if r["ref_id"] in ref_of:
            fail(f"notes/{REFS} line {i}: ref_id {r['ref_id']!r} is listed twice")
        ref_of[r["ref_id"]] = r
    drafts = []
    for i, r in enumerate(refs, start=2):
        where = f"notes/{REFS} line {i} ({r['ref_id']})"
        m = by_id.get(r["meeting_id"])
        v = video_of.get(r["video_id"])
        if m is None:
            fail(f"{where}: meeting {r['meeting_id']!r} is not in mapping/{MEETINGS}")
        if v is None:
            fail(f"{where}: video {r['video_id']!r} is not in mapping/{VIDEOS}")
        elif v["meeting_id"] != r["meeting_id"]:
            fail(f"{where}: video {r['video_id']} belongs to {v['meeting_id']}, not {r['meeting_id']}")
        start, end = int(r["start_s"]), int(r["end_s"])
        if not start < end:
            fail(f"{where}: start_s {start} is not before end_s {end}")
        if end - start > MAX_WINDOW_S:
            fail(f"{where}: the moment runs {end - start} seconds (at most {MAX_WINDOW_S})")
        if v is not None and end > int(v["duration_s"]):
            fail(f"{where}: end_s {end} is past the end of video {v['video_id']} ({v['duration_s']} seconds)")
        if r.get("confirm_doc"):
            doc_page(where, r["confirm_doc"], r.get("confirm_page", ""))
        if r.get("still") and not (gov.sources / r["still"]).is_file():
            fail(f"{where}: still {r['still']} is not under {govconfig.rel(gov.sources)}")
        # 7. the printed record comes first
        meeting_day = as_date(m["date"]) if m else None
        if r["relation"] in ("context", "questions"):
            doc_page(where, r["about_doc"], r.get("about_page", ""))
            printed = Path(r["about_doc"]).name
            if r["relation"] == "questions" and printed not in dated:
                fail(f"{where}: questions {printed}, but a statement may question only a document with a recorded "
                     f"date: {printed} is not a book whose YAML sets dated_on (use context, or record the date there)")
            if printed in dated and dated[printed] != r["about_dated"]:
                fail(f"{where}: about_dated {r['about_dated']} but the book YAML of {printed} says dated_on "
                     f"{dated[printed]}")
            about_day = as_date(r["about_dated"])
            if r["relation"] == "questions" and meeting_day and about_day and about_day >= meeting_day:
                fail(f"{where}: questions {printed}, dated {about_day}, on or after the meeting ({meeting_day}); "
                     f"a document dated on or after a statement wins, so the moment can only be context")
        # 8. residents only through a staff or official confirmation
        if r.get("confirms"):
            target = ref_of.get(r["confirms"])
            if r.get("speaker_kind") not in SPEAKERS_WHO_CONFIRM:
                fail(f"{where}: only a staff or official row may confirm another (this one is "
                     f"{r.get('speaker_kind') or 'no speaker'})")
            if target is None:
                fail(f"{where}: confirms {r['confirms']!r}, which is not a ref_id")
            elif target.get("speaker_kind") != "resident":
                fail(f"{where}: confirms {r['confirms']}, which is not a resident's statement")
            elif target["meeting_id"] != r["meeting_id"]:
                fail(f"{where}: confirms {r['confirms']} from another meeting ({target['meeting_id']})")
        if r.get("speaker_kind") == "resident":
            if not any(o.get("confirms") == r["ref_id"] and o.get("speaker_kind") in SPEAKERS_WHO_CONFIRM
                       for o in refs):
                fail(f"{where}: a resident's statement with no staff or official row confirming it")
        # 9. checked
        if not r["checked"]:
            drafts.append(r["ref_id"])
            continue
        c = as_date(r["checked"])
        if c and c > today:
            fail(f"{where}: checked {r['checked']} is in the future")
        if c and meeting_day and c < meeting_day:
            fail(f"{where}: checked {r['checked']} is before the meeting ({meeting_day})")

    # 10. the site's file (scripts/build_meetings.py): every meeting and video row once, exactly the checked
    # moments, the times and dates the CSVs carry, and no key named like a person's.
    mode = (gov["features"] or {}).get(FEATURE) or "off"
    site = gov.web_data / SITE_FILE
    if mode == "off":
        if site.exists():
            fail(f"{govconfig.rel(site)}: exists, but features.{FEATURE} is off (the build writes no file)")
    elif not site.exists():
        fail(f"{govconfig.rel(site)}: no file, but features.{FEATURE} is {mode}; the build writes it")
    else:
        try:
            built = json.loads(site.read_text(encoding="utf-8"))
        except ValueError as e:
            built = None
            fail(f"{govconfig.rel(site)}: not valid JSON ({e})")
        if built is not None and not isinstance(built, dict):
            fail(f"{govconfig.rel(site)}: not a JSON object")
        elif isinstance(built, dict):
            missing = [k for k in ("meetings", "videos", "refs") if not isinstance(built.get(k), dict)]
            if missing:
                fail(f"{govconfig.rel(site)}: no {', '.join(missing)} object (the file holds meetings, videos and refs)")
            else:
                listed = sorted(built["meetings"])
                hand = sorted((r.get("meeting_id") or "").strip() for r in meetings)
                if listed != hand:
                    fail(f"{govconfig.rel(site)}: lists meetings {describe(listed)}, but "
                         f"{govconfig.rel(gov.mapping / MEETINGS)} has {describe(hand)}")
                for r in meetings:
                    e = built["meetings"].get((r.get("meeting_id") or "").strip())
                    if e is not None and str(e.get("date") or "") != (r.get("date") or "").strip():
                        fail(f"{govconfig.rel(site)}: meeting {r.get('meeting_id')} is dated {e.get('date')!r}, but "
                             f"{govconfig.rel(gov.mapping / MEETINGS)} says {(r.get('date') or '').strip()!r} "
                             f"(the file was built before the CSV changed)")
                    if e is not None and str(e.get("title") or "") != (r.get("title") or "").strip():
                        fail(f"{govconfig.rel(site)}: meeting {r.get('meeting_id')} is titled {e.get('title')!r}, but "
                             f"{govconfig.rel(gov.mapping / MEETINGS)} says {(r.get('title') or '').strip()!r}")
                listed = sorted(built["videos"])
                hand = sorted((r.get("video_id") or "").strip() for r in videos)
                if listed != hand:
                    fail(f"{govconfig.rel(site)}: lists videos {describe(listed)}, but "
                         f"{govconfig.rel(gov.mapping / VIDEOS)} has {describe(hand)}")
                for r in videos:
                    vid = (r.get("video_id") or "").strip()
                    e = built["videos"].get(vid)
                    if e is None:
                        continue
                    for field, column in (("meeting", "meeting_id"), ("part", "part"),
                                          ("duration_s", "duration_s"), ("platform", "platform")):
                        if str(e.get(field) or "") != (r.get(column) or "").strip():
                            fail(f"{govconfig.rel(site)}: video {vid} {field} {e.get(field)!r}, but "
                                 f"{govconfig.rel(gov.mapping / VIDEOS)} says {(r.get(column) or '').strip()!r}")
                checked = [r for r in refs if (r.get("checked") or "").strip()]
                listed = sorted(built["refs"])
                hand = sorted((r.get("ref_id") or "").strip() for r in checked)
                if listed != hand:
                    fail(f"{govconfig.rel(site)}: holds {describe(listed)} cited moments, but "
                         f"{govconfig.rel(gov.notes / REFS)} has {describe(hand)} checked ones "
                         f"(drafts are never written)")
                for r in checked:
                    rid = (r.get("ref_id") or "").strip()
                    e = built["refs"].get(rid)
                    if e is None:
                        continue
                    for field, column in (("meeting", "meeting_id"), ("video", "video_id"),
                                          ("start", "start_s"), ("end", "end_s"), ("kind", "kind"),
                                          ("role", "speaker_role"), ("quote", "quote")):
                        if str(e.get(field) if e.get(field) is not None else "") != (r.get(column) or "").strip():
                            fail(f"{govconfig.rel(site)}: moment {rid} {field} {e.get(field)!r}, but "
                                 f"{govconfig.rel(gov.notes / REFS)} says {(r.get(column) or '').strip()!r}")
                    relation = (r.get("relation") or "").strip()
                    if (e.get("relation") or "") != relation:
                        fail(f"{govconfig.rel(site)}: moment {rid} is a {e.get('relation')!r} moment, but "
                             f"{govconfig.rel(gov.notes / REFS)} says {relation!r}")
                    elif (e.get("about") is None) != (relation == "standalone"):
                        fail(f"{govconfig.rel(site)}: moment {rid} holds about {e.get('about')!r} for a "
                             f"{relation} moment (only a standalone statement has no document)")
                    elif e.get("about") is not None:
                        for field, column in (("path", "about_doc"), ("page", "about_page"), ("dated", "about_dated")):
                            if str(e["about"].get(field) if e["about"].get(field) is not None else "") != (r.get(column) or "").strip():
                                fail(f"{govconfig.rel(site)}: moment {rid} about.{field} {e['about'].get(field)!r}, but "
                                     f"{govconfig.rel(gov.notes / REFS)} says {(r.get(column) or '').strip()!r}")
                for where_key in personal_keys(built):
                    fail(f"{govconfig.rel(site)}: {where_key} is named like a person's detail")

    print(f"{mark(not bad)} {len(meetings)} meetings, {len(videos)} videos, {len(refs)} cited moments "
          f"({len(refs) - len(drafts)} checked, {len(drafts)} drafts)")
    cap = [r["ref_id"] for r in refs if not r["checked"] and r.get("basis") == "captions"]
    plain = [i for i in drafts if i not in cap]
    if plain:
        print(f"     drafts (play the moment, type the quote, set checked): {', '.join(plain)}")
    if cap:
        print(f"     caption drafts (confirm the caption quote: play the moment, edit it, set basis listened, checked): {', '.join(cap)}")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check a government's meeting references against each other and the "
                                             "documents.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="check every government in site.yaml")
    group.add_argument("--gov", help="government id")
    args = ap.parse_args(argv)
    if args.all:
        failed = []
        for gid in govconfig.published_governments():
            print(f"== {gid}")
            if check(govconfig.government(gid)):
                failed.append(gid)
        print(f"--all: {len(govconfig.published_governments()) - len(failed)} government(s) passed"
              + (f"; FAILED: {', '.join(failed)}" if failed else ""))
        return 1 if failed else 0
    return 1 if check(govconfig.resolve_government(args.gov)) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
