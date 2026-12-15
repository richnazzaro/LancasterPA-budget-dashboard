#!/usr/bin/env python3
"""Build a government's meeting references as site JSON (web/<data_path>/meetings.json).

Reads the government's three hand-kept CSVs — `mapping/meetings.csv`, `mapping/meeting_videos.csv` and
`notes/meeting_refs.csv` — and writes the one file the site reads:

    meetings   one entry per meeting, keyed by its meeting_id: its date, board, the title as the government
               publishes it, and the address of its minutes (`null` when none is published yet).
    videos     one entry per video, keyed by the video's id: the meeting it carries, its part, its platform and
               its length in whole seconds. The site builds a moment's address from the platform, the id and the
               start; it never hosts the video.
    refs       one entry per cited moment a person has checked, keyed by its ref_id: the meeting and the video,
               the start and end in whole seconds, the kind (`said` or `shown`), the speaker's title (`""` for a
               slide, which has no speaker, and never a name), the quote, how the moment stands against the
               printed record, the printed figure it is about (`about`: the document's path under the
               government's sources folder, its page and its date; `null` for a standalone statement), the screen
               still (`null` when the moment has none) and the date it was checked.

A row with no `checked` date is a draft: it is never written, so nothing on the site renders from it. Every path
in the file is relative to the government's sources folder, and every count and time is an integer (the CSVs keep
them as text so a person can edit them).

The government's `features.meeting_refs` decides whether there is a file: `off` writes none, `auto` writes one
where the government keeps a `mapping/meetings.csv`, and `on` fails the build when that file is missing. A file
left from an earlier build is removed when there is nothing to write, so the site never links to a meeting the
files no longer hold.

Usage:
    python scripts/build_meetings.py --gov <id> [--out <dir>]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import govconfig

FEATURE = "meeting_refs"
OUT = "meetings.json"
MEETINGS, VIDEOS, REFS = "meetings.csv", "meeting_videos.csv", "meeting_refs.csv"
RELATIONS = ("standalone", "context", "questions")


def read(path: Path) -> list[dict]:
    """A CSV's rows with every cell stripped; blank lines are not rows."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [{k: (v or "").strip() for k, v in r.items()}
                for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def whole(value: str, where: str, column: str) -> int:
    """A CSV cell as a whole number, or a configuration error naming the row and the column."""
    try:
        return int(value)
    except (TypeError, ValueError):
        raise govconfig.ConfigError([f"{where}: {column} {value!r} is not a whole number"]) from None


def writes_file(gov) -> bool:
    """True when the build writes this government's meetings.json: the feature is not off and mapping/meetings.csv
    exists. Without the file the site renders every source_ref as plain text, so a hand file may not cite one."""
    mode = (gov["features"] or {}).get(FEATURE) or "off"
    return mode != "off" and (gov.mapping / MEETINGS).exists()


def build(gov) -> dict | None:
    """The government's meeting references JSON, or None when its feature is off or it keeps no meetings file."""
    mode = (gov["features"] or {}).get(FEATURE) or "off"
    if mode == "off":
        return None
    source = gov.mapping / MEETINGS
    if not source.exists():
        if mode == "on":
            raise govconfig.ConfigError([f"features.{FEATURE} is on, but {govconfig.rel(source)} does not exist"])
        return None

    problems: list[str] = []
    meetings: dict[str, dict] = {}
    for line, r in enumerate(read(source), start=2):
        where = f"{govconfig.rel(source)} line {line}"
        mid = r.get("meeting_id") or ""
        if not mid:
            problems.append(f"{where}: no meeting_id")
            continue
        if mid in meetings:
            problems.append(f"{where}: meeting_id {mid!r} is listed twice")
            continue
        meetings[mid] = {"date": r.get("date") or "", "board": r.get("board") or "",
                         "title": r.get("title") or "", "minutes_url": r.get("minutes_url") or None}

    video_file = gov.mapping / VIDEOS
    videos: dict[str, dict] = {}
    for line, r in enumerate(read(video_file), start=2):
        where = f"{govconfig.rel(video_file)} line {line}"
        vid = r.get("video_id") or ""
        mid = r.get("meeting_id") or ""
        if not vid:
            problems.append(f"{where}: no video_id")
            continue
        if vid in videos:
            problems.append(f"{where}: video {vid} is listed twice")
            continue
        if mid not in meetings:
            problems.append(f"{where}: meeting {mid!r} is not in {govconfig.rel(source)}")
            continue
        videos[vid] = {"meeting": mid, "platform": r.get("platform") or "",
                       "part": whole(r.get("part", ""), where, "part"),
                       "duration_s": whole(r.get("duration_s", ""), where, "duration_s")}

    ref_file = gov.notes / REFS
    refs: dict[str, dict] = {}
    seen: set[str] = set()
    for line, r in enumerate(read(ref_file), start=2):
        where = f"{govconfig.rel(ref_file)} line {line}"
        rid = r.get("ref_id") or ""
        if not rid:
            problems.append(f"{where}: no ref_id")
            continue
        if rid in seen:
            problems.append(f"{where}: ref_id {rid!r} is listed twice")
            continue
        seen.add(rid)
        if not r.get("checked"):
            continue                      # a draft: a model may draft one, a person types the quote and checks it
        mid, vid = r.get("meeting_id") or "", r.get("video_id") or ""
        if mid not in meetings:
            problems.append(f"{where}: meeting {mid!r} is not in {govconfig.rel(source)}")
            continue
        video = videos.get(vid)
        if video is None:
            problems.append(f"{where}: video {vid!r} is not in {govconfig.rel(video_file)}")
            continue
        if video["meeting"] != mid:
            problems.append(f"{where}: video {vid} belongs to {video['meeting']}, not {mid}")
            continue
        relation = r.get("relation") or ""
        if relation not in RELATIONS:
            problems.append(f"{where}: relation {relation!r} is not one of {', '.join(RELATIONS)}")
            continue
        about = None
        if relation != "standalone":
            about = {"path": r.get("about_doc") or "",
                     "page": whole(r.get("about_page", ""), where, "about_page"),
                     "dated": r.get("about_dated") or ""}
        refs[rid] = {"meeting": mid, "video": vid,
                     "start": whole(r.get("start_s", ""), where, "start_s"),
                     "end": whole(r.get("end_s", ""), where, "end_s"),
                     "kind": r.get("kind") or "", "role": r.get("speaker_role") or "",
                     "quote": r.get("quote") or "", "relation": relation, "about": about,
                     "still": r.get("still") or None, "checked": r["checked"]}
    if problems:
        raise govconfig.ConfigError(problems)

    # Sorted so the file is stable: meetings by the date they were held, videos by meeting and part, moments by the
    # meeting they were said at and the point in it. The site reads them in this order.
    def meeting_key(mid: str) -> tuple[str, str]:
        return meetings[mid]["date"], mid

    return {
        "meetings": {mid: meetings[mid] for mid in sorted(meetings, key=meeting_key)},
        "videos": {vid: videos[vid] for vid in sorted(videos, key=lambda v: (meeting_key(videos[v]["meeting"]),
                                                                            videos[v]["part"], v))},
        "refs": {rid: refs[rid] for rid in sorted(refs, key=lambda k: (meeting_key(refs[k]["meeting"]),
                                                                       refs[k]["start"], k))},
    }


def write(gov, out_dir: Path) -> dict | None:
    """Write web/<data_path>/meetings.json; None (and no file) when the government has nothing to cite."""
    data = build(gov)
    path = Path(out_dir) / OUT
    if data is None:
        if path.exists():
            path.unlink()       # a government that dropped its meetings loses the file, and the site its links
        return None
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False) + "\n", encoding="utf-8")
    return data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Write a government's meetings.json from its meeting CSVs.")
    ap.add_argument("--gov", required=True)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    gov = govconfig.resolve_government(a.gov)
    data = write(gov, a.out or gov.web_data)
    if data is None:
        print(f"{gov.id}: no meetings.json (features.{FEATURE} is off, or there is no "
              f"{govconfig.rel(gov.mapping / MEETINGS)})")
        return 0
    print(f"  {len(data['meetings'])} meeting(s), {len(data['videos'])} video(s), "
          f"{len(data['refs'])} checked moment(s)")
    for mid, m in data["meetings"].items():
        print(f"    {mid:44s} {m['date']}  {m['title']}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
