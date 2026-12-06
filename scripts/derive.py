#!/usr/bin/env python3
"""Drafters: fill hand-kept CSVs from the committed documents' output, and tell the person what is left to do.

A hand file (for example mapping/tax_rates.csv) stays what the build reads. A drafter proposes its rows; this script
writes the proposal to data/processed/.../derived/<name>.csv (committed, so a reviewer sees what the documents say) and,
with --write, drafts into the hand file: it appends rows whose key is missing and fills cells that are blank, and it
NEVER overwrites a cell a person wrote. What it could not do is printed as a to-do list.

Module protocol: a drafter is scripts/derive_<name>.py exposing
    CLAIMS            the hand file it fills, as a path inside governments/<id>/ (e.g. "mapping/tax_rates.csv")
    KEY               tuple of the columns that identify a row
    COLUMNS           every column of the hand file, in the hand file's order
    applies(gov)      True when the drafter covers this government; decided from config or data, never an id
    generate(gov)     list of dicts keyed by COLUMNS; a cell it cannot fill is ""
    OPTIONAL          (optional) columns a person may leave blank: a blank cell there is not listed under "fill manually"
    hand_only(row)    (optional) True for a hand row the drafter never produces by design (a person's own row, outside what
                      the documents prove); such a row is not listed under "not produced"
    agrees(col, hand, draft)
                      (optional) True when a non-blank hand cell and the drafted cell say the same thing in the hand file's
                      own wording (a person's note added after the drafted text); such a pair is not listed under "differs"
    hints(gov)        (optional) lines of advice printed after the to-do list; never printed by --check, and never part of
                      the proposal
A drafter reads only data/processed/** and config (never a PDF), so CI can run it. Several drafters may claim the same
file for different governments; at most one may apply to a given government (an error otherwise).

Usage:
  python scripts/derive.py --gov <id> | --all [--name N] [--write] [--check]

Every run (except --check) writes <processed_dir>/derived/<name>.csv (rows sorted by KEY) and
<processed_dir>/derived/<name>.todo.txt (git-ignored), and prints the to-do list:
  added            rows --write appended to the hand file
  fill manually    <file>, row <key>, column <col>: a blank cell the drafter could not fill in a row it added (a blank
                   cell in a row a person already keeps is that person's decision, and is not listed)
  filled           blank hand cells --write filled from the documents
  differs          a hand cell that is not blank and not what the documents say: keep or update (never changed)
  not produced     hand rows whose key the drafter no longer produces
Hand rows of a government the drafter does not apply to are not listed. A drafter's proposal depends on data/processed and
config only, never on the hand file it fills (so an ordinary hand edit cannot make --check fail), and drafters restore
rows and cells by key, in key order, not in the order the hand file had. --write keeps the hand file's line terminator and
every untouched row's bytes: it appends rows at the end and rewrites only the rows it fills. --check regenerates in memory and exits 1 when
a committed derived/ file is stale or missing for a government a drafter applies to; a hand-vs-draft difference never
fails it. Needs PyYAML (requirements-build.txt).
"""
from __future__ import annotations

import argparse
import csv
import importlib
import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import govconfig  # noqa: E402
from govconfig import ConfigError, rel  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
DERIVED = "derived"


def drafters() -> dict[str, object]:
    """Every scripts/derive_<name>.py, keyed by <name>, checked against the protocol."""
    out = {}
    for p in sorted(SCRIPTS.glob("derive_*.py")):
        name = p.stem.removeprefix("derive_")
        mod = importlib.import_module(p.stem)
        missing = [a for a in ("CLAIMS", "KEY", "COLUMNS", "applies", "generate") if not hasattr(mod, a)]
        if missing:
            raise ConfigError(f"{rel(p)}: not a drafter, missing {', '.join(missing)} (protocol: scripts/derive.py)")
        if not set(mod.KEY) <= set(mod.COLUMNS):
            raise ConfigError(f"{rel(p)}: KEY {tuple(mod.KEY)} names a column that is not in COLUMNS")
        out[name] = mod
    return out


def applying(gov, mods: dict[str, object], only: str | None) -> dict[str, object]:
    """The drafters that apply to this government (all of them, or the one named); two claiming one file is an error."""
    got = {n: m for n, m in mods.items() if (only is None or n == only) and m.applies(gov)}
    claims: dict[str, str] = {}
    for n, m in got.items():
        if m.CLAIMS in claims:
            raise ConfigError(f"{gov.id}: drafters {claims[m.CLAIMS]} and {n} both apply and both claim {m.CLAIMS}")
        claims[m.CLAIMS] = n
    return got


def key_of(mod, row: dict) -> tuple:
    return tuple(str(row.get(k, "")).strip() for k in mod.KEY)


def draft(mod, gov) -> list[dict]:
    """The drafter's rows, every column present, sorted by key; a duplicate key is an error."""
    rows = [{c: str(r.get(c, "") if r.get(c) is not None else "") for c in mod.COLUMNS} for r in mod.generate(gov)]
    rows.sort(key=lambda r: key_of(mod, r))
    keys = [key_of(mod, r) for r in rows]
    dupes = sorted({k for k in keys if keys.count(k) > 1})
    if dupes:
        raise ConfigError(f"{gov.id}: the drafter produced the key {dupes[0]} twice")
    return rows


def render(columns, rows, eol: str = "\n") -> str:
    buf = io.StringIO(newline="")
    w = csv.DictWriter(buf, fieldnames=list(columns), lineterminator=eol)
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def derived_path(gov, name: str, ext: str = "csv") -> Path:
    return gov.processed / DERIVED / f"{name}.{ext}"


def read_hand(path: Path, mod) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != list(mod.COLUMNS):
            raise ConfigError(f"{rel(path)}: columns {reader.fieldnames} are not the drafter's {list(mod.COLUMNS)}")
        return list(reader)


def show(key: tuple) -> str:
    return "/".join(key)


def plan(mod, gov, rows: list[dict], hand: list[dict]) -> dict:
    """What a --write would do and what is left for a person, from the drafted rows and the hand rows."""
    file = rel(gov.path(mod.CLAIMS))
    hand_by = {key_of(mod, r): r for r in hand}
    draft_by = {key_of(mod, r): r for r in rows}
    p = {"added": [], "fill": [], "filled": [], "differs": [], "gone": [], "file": file}
    optional = set(getattr(mod, "OPTIONAL", ()))
    hand_only = getattr(mod, "hand_only", lambda row: False)
    agrees = getattr(mod, "agrees", lambda col, hand, draft: False)
    for k, d in draft_by.items():
        h = hand_by.get(k)
        if h is None:
            p["added"].append(k)
            p["fill"] += [(k, c) for c in mod.COLUMNS if not d[c].strip() and c not in optional]
            continue
        for c in mod.COLUMNS:
            if c in mod.KEY:
                continue
            hv, dv = h[c].strip(), d[c].strip()
            if not hv and dv:
                p["filled"].append((k, c))
            elif hv and dv and hv != dv and not agrees(c, hv, dv):
                p["differs"].append((k, c, h[c], d[c]))
    p["gone"] = [k for k, h in hand_by.items() if k not in draft_by and not hand_only(h)]
    return p


def todo_text(name: str, gov, p: dict, written: bool) -> str:
    f = p["file"]
    out = [f"{gov.id}: {name} ({f})" + ("" if written else " [dry run: nothing written to the hand file]")]
    out.append(f"  added: {len(p['added'])}")
    out += [f"    row {show(k)}" for k in p["added"]]
    out.append(f"  fill manually: {len(p['fill'])}")
    out += [f"    {f}, row {show(k)}, column {c}" for k, c in p["fill"]]
    out.append(f"  filled from the documents: {len(p['filled'])}")
    out += [f"    {f}, row {show(k)}, column {c}" for k, c in p["filled"]]
    out.append(f"  differs: {len(p['differs'])}")
    out += [f"    {f}, row {show(k)}, column {c}: hand says {h!r}, the documents say {d!r}: keep or update"
            for k, c, h, d in p["differs"]]
    out.append(f"  not produced: {len(p['gone'])}")
    out += [f"    {f}, row {show(k)}: the documents no longer produce it" for k in p["gone"]]
    return "\n".join(out) + "\n"


def records(text: str) -> list[tuple[int, int, list[str]]]:
    """The CSV records of `text` (read with newline=""), each as (start, end, cells): the character span of its raw
    bytes, line terminator included. A blank line is skipped, as csv.DictReader skips it."""
    f = io.StringIO(text, newline="")
    reader = csv.reader(f)
    out = []
    start = 0
    while True:
        try:
            cells = next(reader)
        except StopIteration:
            return out
        end = f.tell()
        if cells:
            out.append((start, end, cells))
        start = end


def terminator(text: str) -> str:
    """The line terminator the file uses (its first one), LF when it has none."""
    i = text.find("\n")
    return "\r\n" if i > 0 and text[i - 1] == "\r" else "\n"


def write_hand(mod, gov, rows: list[dict], hand: list[dict], p: dict) -> None:
    """Append the missing rows and fill blank cells; a non-blank hand cell is never touched. The file keeps its line
    terminator and its untouched rows' bytes: only a row that gets a filled cell is re-rendered, in place."""
    path = gov.path(mod.CLAIMS)
    by = {key_of(mod, r): r for r in rows}
    new = [by[k] for k in p["added"]]
    fills = {(k, c) for k, c in p["filled"]}
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render(mod.COLUMNS, new), encoding="utf-8", newline="")
        return
    if not fills and not new:
        return
    with path.open(encoding="utf-8", newline="") as f:           # the raw text: a BOM and every terminator kept
        text = f.read()
    eol = terminator(text)
    recs = records(text)[1:]                                      # without the header
    if len(recs) != len(hand):
        raise ConfigError(f"{rel(path)}: read {len(recs)} records but {len(hand)} rows")
    out, at = [], 0
    for (start, end, _cells), r in zip(recs, hand):
        k = key_of(mod, r)
        if not any((k, c) in fills for c in mod.COLUMNS):
            continue
        filled = {c: (by[k][c] if (k, c) in fills else r[c]) for c in mod.COLUMNS}
        raw = text[start:end]
        tail = raw[len(raw.rstrip("\r\n")):]
        out += [text[at:start], render(mod.COLUMNS, [filled], eol).split(eol, 1)[1].removesuffix(eol) + tail]
        at = end
    out.append(text[at:])
    body = "".join(out)
    if new:
        if body and not body.endswith(("\n", "\r")):
            body += eol
        body += render(mod.COLUMNS, new, eol).split(eol, 1)[1]    # the rows without a second header
    path.write_text(body, encoding="utf-8", newline="")
    back = read_hand(path, mod)
    if len(back) != len(hand) + len(new):
        raise ConfigError(f"{rel(path)}: expected {len(hand) + len(new)} rows after writing, read back {len(back)}")


def run(args) -> int:
    mods = drafters()
    if args.name and args.name not in mods:
        raise ConfigError(f"no drafter named {args.name!r} (have: {', '.join(mods) or 'none'})")
    ids = govconfig.published_governments() if args.all else [args.gov]
    stale = []
    for gid in ids:
        gov = govconfig.government(gid)
        got = applying(gov, mods, args.name)
        for n in mods:
            if (args.name in (None, n)) and n not in got:
                print(f"{gov.id}: {n}: not applicable")
        for name, mod in got.items():
            rows = draft(mod, gov)
            text = render(mod.COLUMNS, rows)
            out = derived_path(gov, name)
            if args.check:
                if not out.exists():
                    stale.append(f"{rel(out)}: missing (run python scripts/derive.py --gov {gov.id} --name {name})")
                elif out.read_bytes() != text.encode("utf-8"):
                    stale.append(f"{rel(out)}: out of date (run python scripts/derive.py --gov {gov.id} --name {name})")
                else:
                    print(f"{gov.id}: {name}: {rel(out)} is current ({len(rows)} rows)")
                continue
            hand = read_hand(gov.path(mod.CLAIMS), mod)
            p = plan(mod, gov, rows, hand)
            if args.write:
                write_hand(mod, gov, rows, hand, p)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8", newline="")
            todo = todo_text(name, gov, p, args.write)
            derived_path(gov, name, "todo.txt").write_text(todo, encoding="utf-8", newline="")
            print(f"{gov.id}: {name}: wrote {rel(out)} ({len(rows)} rows)")
            print(todo, end="")
            for line in getattr(mod, "hints", lambda g: [])(gov):
                print(line)
    if stale:
        print("\n".join(stale))
        print(f"derive --check: {len(stale)} derived file(s) stale")
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--gov", help="government id")
    ap.add_argument("--all", action="store_true", help="every government in site.yaml")
    ap.add_argument("--name", help="only this drafter (scripts/derive_<name>.py)")
    ap.add_argument("--write", action="store_true", help="draft into the hand file (append rows, fill blank cells)")
    ap.add_argument("--check", action="store_true", help="exit 1 when a committed derived/ file is stale; writes nothing")
    args = ap.parse_args(argv)
    if bool(args.gov) == args.all:
        ap.error("give --gov <id> or --all")
    if args.check and args.write:
        ap.error("--check writes nothing; leave out --write")
    try:
        return run(args)
    except ConfigError as e:
        print("\n".join(e.problems) if getattr(e, "problems", None) else str(e), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())