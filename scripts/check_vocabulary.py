#!/usr/bin/env python3
"""Check that every word web/app.js reads with no fallback is defined for every government.

`V('key')` in web/app.js (no second argument) prints an empty string when a government's merged
vocabulary lacks `key`. This reads the keys from app.js and each government's `vocabulary` from
web/data/manifest.json (written by scripts/manifest.py), and fails on any gap.

    python scripts/check_vocabulary.py

Standard library only. Exit 0 when every word is defined, 1 otherwise.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "web" / "app.js"
MANIFEST = ROOT / "web" / "data" / "manifest.json"

# V('key') or V("key") with nothing after the key: no fallback.
CALL = re.compile(r"""\bV\(\s*(['"])([A-Za-z_][A-Za-z0-9_]*)\1\s*\)""")
# A word whose correct value can be empty: what follows a unit's division name is empty
# when a government's books print the name as it is. It must still be present, as a string.
MAY_BE_EMPTY = {"division_suffix"}


def required_words(text: str) -> dict[str, int]:
    """key -> first line in app.js that reads it with no fallback."""
    found: dict[str, int] = {}
    for m in CALL.finditer(text):
        found.setdefault(m.group(2), text.count("\n", 0, m.start()) + 1)
    return found


def main() -> int:
    words = required_words(APP.read_text(encoding="utf-8"))
    governments = json.loads(MANIFEST.read_text(encoding="utf-8")).get("governments", {})
    failures = 0
    for gid, gov in governments.items():
        vocab = gov.get("vocabulary") or {}
        for key, line in sorted(words.items(), key=lambda kv: (kv[1], kv[0])):
            value = vocab.get(key)
            ok = isinstance(value, str) and (value.strip() != "" or key in MAY_BE_EMPTY)
            if not ok:
                failures += 1
                print(f"FAIL {gid}: vocabulary.{key} used by web/app.js l.{line} is not defined")
    if failures:
        print(f"{failures} gap(s) in required vocabulary. Add the word to kinds/<kind>.yaml, run scripts/manifest.py.")
        return 1
    print(f"OK: {len(words)} required words defined for {len(governments)} governments")
    return 0


if __name__ == "__main__":
    sys.exit(main())
