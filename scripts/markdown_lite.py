#!/usr/bin/env python3
"""A small Markdown-to-HTML converter for the governments' content files (docs/portable/PLAN.md decision D5).

Standard library only. The subset:

  Blocks   paragraphs (separated by a blank line); headings `#` to `######`; lists (`- item` or `1. item`, one line
           per item, continuation lines indented); a line starting with `<` begins a raw HTML block, kept as written
           up to the next blank line.
  Inline   **bold**, *italic*, `code`, [text](address). HTML written inline (a <span class="calc-tag">, an <a> with
           target="_blank") is kept as written. Text is not escaped: write &amp; for a literal ampersand before a
           letter, as in HTML.
  Classes  a block may end with an attribute list on its last line, `{.class #id key="value"}`, as in Pandoc and
           kramdown: `## Known issues {.about-h #about-issues tabindex="-1"}`. On a list, put it on its own line
           right after the list.
  Slots    `{{name}}` is left as it is; the website fills it at display time with a value only it knows (a figure, a
           link to a page, a year from the data).

Several blocks in one file: `<!-- block: name -->` on a line of its own starts a block called `name`; blocks() returns
them by name. A file without markers is one block named after the file.
"""
from __future__ import annotations

import re

ATTRS_RE = re.compile(r"\s*\{((?:[.#][\w-]+|[\w-]+=\"[^\"]*\"|[\w-]+=[\w-]+)(?:\s+(?:[.#][\w-]+|[\w-]+=\"[^\"]*\"|[\w-]+=[\w-]+))*)\}\s*$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
UL_RE = re.compile(r"^[-*]\s+(.*)$")
OL_RE = re.compile(r"^\d+[.)]\s+(.*)$")
BLOCK_RE = re.compile(r"^<!--\s*block:\s*([\w.-]+)\s*-->\s*$")


def _attrs(spec: str) -> str:
    """'.a .b #x k="v"' -> ' class="a b" id="x" k="v"' (class first, then id, then the rest, as written)."""
    classes, ident, rest = [], None, []
    for tok in re.findall(r'[.#][\w-]+|[\w-]+="[^"]*"|[\w-]+=[\w-]+', spec):
        if tok.startswith("."):
            classes.append(tok[1:])
        elif tok.startswith("#"):
            ident = tok[1:]
        else:
            k, v = tok.split("=", 1)
            rest.append(f'{k}="{v.strip(chr(34))}"')
    out = ""
    if classes:
        out += f' class="{" ".join(classes)}"'
    if ident:
        out += f' id="{ident}"'
    for r in rest:
        out += " " + r
    return out


def _split_attrs(text: str) -> tuple[str, str]:
    m = ATTRS_RE.search(text)
    if not m:
        return text, ""
    return text[:m.start()], _attrs(m.group(1))


def inline(text: str) -> str:
    """Inline Markdown in one string: code, links, bold, italic. HTML tags and {{slots}} pass through."""
    parts = re.split(r"(`[^`]+`|<[^>]+>)", text)
    out = []
    for p in parts:
        if p.startswith("`") and p.endswith("`") and len(p) > 1:
            out.append(f"<code>{p[1:-1]}</code>")
        elif p.startswith("<") and p.endswith(">"):
            out.append(p)
        else:
            p = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', p)
            p = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", p)
            p = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", p)
            out.append(p)
    return "".join(out)


def convert(text: str) -> str:
    """Block Markdown -> HTML, one block element per line."""
    lines = text.replace("\r\n", "\n").split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.lstrip().startswith("<"):
            block = []
            while i < len(lines) and lines[i].strip():
                block.append(lines[i])
                i += 1
            out.append("\n".join(block))
            continue
        m = HEADING_RE.match(line)
        if m:
            body, attrs = _split_attrs(m.group(2).strip())
            n = len(m.group(1))
            out.append(f"<h{n}{attrs}>{inline(body.strip())}</h{n}>")
            i += 1
            continue
        if UL_RE.match(line) or OL_RE.match(line):
            ordered = bool(OL_RE.match(line))
            item_re = OL_RE if ordered else UL_RE
            items = []
            while i < len(lines) and lines[i].strip():
                m = item_re.match(lines[i])
                if m:
                    items.append(m.group(1).strip())
                elif lines[i].startswith((" ", "\t")) and items:
                    items[-1] += " " + lines[i].strip()
                else:
                    break
                i += 1
            attrs = ""
            if i < len(lines) and ATTRS_RE.fullmatch(lines[i].strip() if lines[i].strip().startswith("{") else "x"):
                attrs = _split_attrs(lines[i].strip())[1]
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}{attrs}>" + "".join(f"<li>{inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not HEADING_RE.match(lines[i]) \
                and not (para and (UL_RE.match(lines[i]) or OL_RE.match(lines[i]))) and not lines[i].lstrip().startswith("<!--"):
            para.append(lines[i].strip())
            i += 1
        body, attrs = _split_attrs(" ".join(para))
        out.append(f"<p{attrs}>{inline(body.strip())}</p>")
    return "\n".join(out)


def blocks(text: str, default: str) -> dict[str, str]:
    """A content file's blocks: {name: HTML}. Without `<!-- block: name -->` markers the whole file is one block."""
    found, name, buf = {}, None, []
    for line in text.replace("\r\n", "\n").split("\n"):
        m = BLOCK_RE.match(line)
        if m:
            if name is not None:
                found[name] = convert("\n".join(buf))
            name, buf = m.group(1), []
        else:
            buf.append(line)
    if name is None:
        return {default: convert(text)}
    found[name] = convert("\n".join(buf))
    return found


def convert_tree(data, skip: set[str] = frozenset(), key: str | None = None):
    """Convert every string in a YAML tree: a string with a blank line in it as blocks, any other inline. Keys in
    `skip` (and everything under them) are kept as written."""
    if isinstance(data, dict):
        return {k: (v if k in skip else convert_tree(v, skip, k)) for k, v in data.items()}
    if isinstance(data, list):
        return [convert_tree(v, skip, key) for v in data]
    if isinstance(data, str):
        return convert(data) if "\n\n" in data.strip() else inline(data.strip())
    return data
