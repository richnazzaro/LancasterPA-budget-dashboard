#!/usr/bin/env python3
"""Check that every meeting video is still online, and still as long as the CSV says it is.

A video can be taken down, made private or trimmed after it is listed, and a trim moves every time mark
in notes/meeting_refs.csv. CI runs offline, so this check is run with a connection: by hand, or by the
Monday cron. Neither run_gates.sh nor check_dataset.py calls it.

  mapping/meeting_videos.csv   one row per video of a meeting (scripts/check_meeting_refs.py checks it
                               against the meetings and the cited moments; this checks it against the
                               platform that hosts the video)
    1. the platform's oEmbed endpoint answers 200, so the video is still online. 401, 403 and 404 mean it
       is gone, except YouTube's 401, which means the owner turned embedding off: the video is online and
       plays at its address, so it is reported "ok (embedding disabled)" (the site never embeds);
    2. the length the platform reports must equal duration_s: a video that has been edited is shorter or
       longer than the length recorded on the checked date. Vimeo's oEmbed carries the length; YouTube's
       does not, so a YouTube length is read with yt-dlp. This project does not depend on yt-dlp: pass
       --yt-dlp PATH, or have yt-dlp on PATH, or the length is not checked;
    3. a video that is gone or has changed length gets a to-do list of the cited moments on it, because
       their time marks are wrong or can no longer be played.

Nothing here writes a file: a person plays the moment and updates the CSV. Requests are one a second,
with a 10-second timeout.

One line per video (ok, ok (embedding disabled), GONE, LENGTH <csv> -> <live>, ERROR <reason>), then the to-do list. Exits 0
unless --strict, which exits 1 when a video is gone or its length has changed. A network error (ERROR)
is not a verdict about the video, so it never fails --strict.

Usage:
    python scripts/check_meeting_links.py --all
    python scripts/check_meeting_links.py --gov <id>
    python scripts/check_meeting_links.py --all --yt-dlp "/path/to/yt-dlp" --strict
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import govconfig

VIDEOS, REFS = "meeting_videos.csv", "meeting_refs.csv"
TIMEOUT_S = 10
YT_DLP_TIMEOUT_S = 120
PAUSE_S = 1.0
USER_AGENT = "budget-dashboard-link-checker (+https://budget.nazwel.net)"
GONE_STATUS = (401, 403, 404)

# The platform's oEmbed endpoint, by the platform word mapping/meeting_videos.csv uses. No video id lives here.
OEMBED = {
    "vimeo": "https://vimeo.com/api/oembed.json?url=https://vimeo.com/{id}",
    "youtube": "https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={id}&format=json",
}
VIDEO_URL = {
    "vimeo": "https://vimeo.com/{id}",
    "youtube": "https://www.youtube.com/watch?v={id}",
}

_last_request = 0.0


def read(path: Path) -> list[dict]:
    """The rows of a CSV, blank lines dropped; [] when the file is not there."""
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        return [r for r in csv.DictReader(f) if any((v or "").strip() for v in r.values())]


def pause() -> None:
    """Space the network calls out: at most one a second."""
    global _last_request
    wait = PAUSE_S - (time.monotonic() - _last_request)
    if wait > 0:
        time.sleep(wait)
    _last_request = time.monotonic()


def describe(reason) -> str:
    """A network failure as a person reads it."""
    if isinstance(reason, TimeoutError):
        return f"no answer within {TIMEOUT_S} seconds"
    return str(reason) or "the connection failed"


def oembed(url: str) -> tuple[int | None, dict, str]:
    """(HTTP status, the JSON body, why it failed). The status is None when no answer came back at all."""
    pause()
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as e:
        return e.code, {}, f"HTTP {e.code} {e.reason}"
    except urllib.error.URLError as e:
        return None, {}, describe(e.reason)
    except TimeoutError:
        return None, {}, f"no answer within {TIMEOUT_S} seconds"
    except OSError as e:
        return None, {}, describe(e.strerror or e)
    try:
        body = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return status, {}, f"answered {status} but not with JSON"
    return status, body if isinstance(body, dict) else {}, ""


def yt_dlp_length(yt_dlp: str, video_url: str) -> tuple[int | None, str]:
    """The video's length in seconds through yt-dlp, or (None, why not)."""
    pause()
    try:
        done = subprocess.run([yt_dlp, "--skip-download", "--print", "%(duration)s", video_url],
                              capture_output=True, text=True, timeout=YT_DLP_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return None, f"yt-dlp gave no answer within {YT_DLP_TIMEOUT_S} seconds"
    except OSError as e:
        return None, f"yt-dlp would not run ({e.strerror or e})"
    for line in reversed((done.stdout or "").splitlines()):    # the last line it printed is the video's
        line = line.strip()
        if not line or line.upper() == "NA":
            continue
        try:
            return int(float(line)), ""
        except ValueError:
            continue
    printed = (done.stderr or "").strip().splitlines()
    return None, "yt-dlp reported no length" + (f": {printed[-1]}" if printed else f" (exit {done.returncode})")


def check(gov, yt_dlp: str | None) -> dict[str, int]:
    """Check one government's videos; return the counts. Prints a line per video, then what is left to do."""
    counts = {"ok": 0, "gone": 0, "length": 0, "error": 0}
    videos = read(gov.mapping / VIDEOS)
    if not videos:
        print("ok   no meeting videos")
        return counts
    refs = read(gov.notes / REFS)
    todos: list[tuple[str, str, str]] = []          # (the video as shown, its id, why it needs a person)

    def mark(kind: str) -> None:
        counts[kind] += 1

    for row in videos:
        platform, vid = row["platform"], row["video_id"]
        where = f"{platform} {vid} ({row['meeting_id']} part {row['part']})"
        template = OEMBED.get(platform)
        if template is None:
            print(f"ERROR {where}: no oEmbed check for platform {platform!r}")
            mark("error")
            continue
        status, body, why = oembed(template.format(id=vid))
        if status is None:
            print(f"ERROR {where}: {why}")
            mark("error")
            continue
        embed_off = platform == "youtube" and status == 401   # embedding off: the video is online, the site only links it
        if status in GONE_STATUS and not embed_off:
            print(f"GONE  {where}: oEmbed answered {status}, so the video is not online")
            mark("gone")
            todos.append((where, vid, f"video no longer online (oEmbed answered {status})"))
            continue
        tag = " (embedding disabled)" if embed_off else ""
        if status != 200 and not embed_off:
            print(f"ERROR {where}: oEmbed answered {status}")
            mark("error")
            continue
        # 2. the length: Vimeo's oEmbed prints it, YouTube's does not
        if platform == "vimeo":
            raw = body.get("duration")
            live = int(raw) if isinstance(raw, (int, float)) else None
            if live is None:
                print(f"ERROR {where}: oEmbed answered 200 without a duration")
                mark("error")
                continue
        elif yt_dlp is None:                       # a YouTube row: its oEmbed carries no length
            print(f"ok{tag}    {where}: online, length not checked (no yt-dlp)")
            mark("ok")
            continue
        else:
            live, why = yt_dlp_length(yt_dlp, VIDEO_URL[platform].format(id=vid))
            if live is None:
                print(f"ERROR {where}: online, but {why}")
                mark("error")
                continue
        try:
            recorded = int(row["duration_s"])
        except (TypeError, ValueError):
            print(f"ERROR {where}: duration_s {row['duration_s']!r} is not whole seconds")
            mark("error")
            continue
        if recorded == live:
            print(f"ok{tag}    {where}: {live}s, matches the CSV")
            mark("ok")
        else:
            print(f"LENGTH {recorded} -> {live}  {where}")
            mark("length")
            todos.append((where, vid, f"the CSV says {recorded}s and the video is {live}s: "
                                      f"re-check the time marks"))

    print(f"     {len(videos)} video{'' if len(videos) == 1 else 's'}: "
          + ", ".join(f"{n} {kind}" for kind, n in counts.items() if n))
    # 3. what a person has to do about it
    if todos:
        print()
        print("to do:")
        for where, vid, why in todos:
            print(f"  {where}: {why}")
            cited = [r for r in refs if r.get("video_id") == vid]
            if not cited:
                print("    no cited moments on this video")
            for r in cited:
                print(f"    {r['ref_id']}: {r['start_s']}s-{r['end_s']}s, {r['relation'] or 'no relation'}, "
                      f"{r['speaker_kind'] or 'no speaker'}")
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Check that the meeting videos are still online and still the length "
                                             "mapping/meeting_videos.csv says.")
    group = ap.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="check every government in site.yaml")
    group.add_argument("--gov", help="government id")
    ap.add_argument("--yt-dlp", metavar="PATH", help="yt-dlp to read a YouTube length with (default: the one on PATH)")
    ap.add_argument("--strict", action="store_true", help="exit 1 when a video is gone or its length has changed")
    args = ap.parse_args(argv)

    yt_dlp = args.yt_dlp
    if yt_dlp:
        found = yt_dlp if Path(yt_dlp).is_file() else shutil.which(yt_dlp)
        if not found:
            print(f"no yt-dlp at {yt_dlp} (run without --yt-dlp to check only whether the videos are online)",
                  file=sys.stderr)
            return 2
        yt_dlp = found
    else:
        yt_dlp = shutil.which("yt-dlp")

    if args.all:
        ids = govconfig.published_governments()
        attention = []
        for gid in ids:
            print(f"== {gid}")
            counts = check(govconfig.government(gid), yt_dlp)
            if counts["gone"] or counts["length"]:
                attention.append(gid)
        print(f"--all: {len(ids)} government(s) checked"
              + (f"; gone or changed length: {', '.join(attention)}" if attention
                 else "; no video gone, no length changed"))
        return 1 if args.strict and attention else 0
    counts = check(govconfig.resolve_government(args.gov), yt_dlp)
    return 1 if args.strict and (counts["gone"] or counts["length"]) else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except govconfig.ConfigError as e:
        sys.exit(f"configuration error: {e}")
