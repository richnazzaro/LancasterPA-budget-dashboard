#!/usr/bin/env python3
"""Check every configuration file and hand-kept CSV against its schema.

What it checks:
  site.yaml, kinds/*.yaml, governments/*/government.yaml, and when present governments/*/books/*.yaml,
  governments/*/content/terms.yaml, calendar.yaml and rules/*.yaml;
  every government's hand-kept CSVs (mapping/, notes/, content/) against schemas/csv/: required columns, unknown
  columns, and every value (types, allowed values, forms such as page numbers and account codes). Which schema checks
  a CSV follows from its place in the government's folder (GOVERNMENT_CSV below); a CSV there that no schema covers
  is reported.

Exit status 0 when everything is valid; 1 with one readable line per problem (file, field or row/column, what was
expected).

Usage:
  python scripts/validate_config.py                  check everything
  python scripts/validate_config.py --file PATH      check one file (its schema is picked from its name and folder;
                                                     add --schema NAME to choose, e.g. --schema government)
  python scripts/validate_config.py --list           list each file with the schema that checks it

Needs PyYAML and jsonschema (requirements-build.txt).
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import govconfig  # noqa: E402
from govconfig import ROOT, ConfigError, rel  # noqa: E402

# Each hand-kept CSV a government may have (its path inside governments/<id>/) and the schema that checks it
# (schemas/csv/<name>.schema.json). Every government's files are found through this one table.
GOVERNMENT_CSV = {
    "mapping/funds.csv": "funds",
    "mapping/income_rules.csv": "income_rules",
    "mapping/income_sources.csv": "income_sources",
    "mapping/audit_lines.csv": "audit_lines",
    "mapping/tax_rates.csv": "tax_rates",
    "mapping/inflation.csv": "inflation",
    "mapping/inflation_forecast.csv": "inflation_forecast",
    "mapping/assessed_values.csv": "assessed_values",
    "mapping/debt.csv": "debt",
    "mapping/audited_debt.csv": "audited_debt",
    "mapping/fund_net_position.csv": "fund_net_position",
    "mapping/population.csv": "population",
    "mapping/pensions.csv": "pensions",
    "mapping/staff_counts.csv": "staff_counts",
    "mapping/capital_financing.csv": "capital_financing",
    "mapping/capital_bonds.csv": "capital_bonds",
    "mapping/capital_matches.csv": "capital_matches",
    "mapping/capital_quarterly_funding.csv": "capital_quarterly_funding",
    "mapping/capital_quarterly_status.csv": "capital_quarterly_status",
    "mapping/capital_quarterly_reports.csv": "capital_quarterly_reports",
    "mapping/pennvest_awards.csv": "pennvest_awards",
    "mapping/debt_schedule.csv": "debt_schedule",
    "mapping/financing_scenarios.csv": "financing_scenarios",
    "mapping/financing_scenario_years.csv": "financing_scenario_years",
    "mapping/project_estimates.csv": "project_estimates",
    "mapping/project_milestones.csv": "project_milestones",
    "mapping/project_budget_lines.csv": "project_budget_lines",
    "mapping/meetings.csv": "meetings",
    "mapping/meeting_videos.csv": "meeting_videos",
    "mapping/actuals.csv": "actuals",
    "mapping/org_structure.csv": "org_structure",
    "mapping/units.csv": "org_units",
    "mapping/departments.csv": "departments",
    "mapping/account_changes.csv": "account_changes",
    "notes/change_notes.csv": "change_notes",
    "notes/known_issues.csv": "known_issues",
    "notes/site_corrections.csv": "site_corrections",
    "notes/line_notes.csv": "line_notes",
    "notes/policy_notes.csv": "policy_notes",
    "notes/ocr_corrections.csv": "ocr_corrections",
    "notes/sign_corrections.csv": "sign_corrections",
    "notes/staffing_corrections.csv": "staffing_corrections",
    "notes/context_facts.csv": "context_facts",
    "notes/presented_projection.csv": "presented_projection",
    "notes/bond_schedule.csv": "bond_schedule",
    "notes/meeting_refs.csv": "meeting_refs",
    "content/org_descriptions.csv": "org_descriptions",
    "content/elected_offices.csv": "elected_offices",
    "content/rules/tax_limit_lines.csv": "tax_limit_lines",
}
# Each kind-level default table (its path inside kinds/) and its schema. A kind's rows are defaults a government's own
# hand file adds to; the file may hold only its header until a drafter fills it.
KIND_CSV = {
    "school_district/pde2028_units.csv": "pde2028_units",
    "school_district/pde2028_income_sources.csv": "pde2028_income_sources",
}
CSV_SCHEMAS = sorted(set(GOVERNMENT_CSV.values()) | set(KIND_CSV.values()))
HAND_KEPT = ("mapping", "notes", "content")   # the folders whose CSVs are hand-kept (not sources/, data/, review/)


def csv_targets() -> list[tuple[Path, str | None]]:
    """Every hand-kept CSV of every government and every kind-level table, with its schema name (None: no schema
    covers it)."""
    out = []
    for g in sorted(govconfig.GOVERNMENTS_DIR.glob("*/")):
        for folder in HAND_KEPT:
            for p in sorted((g / folder).rglob("*.csv")):
                out.append((p, GOVERNMENT_CSV.get(p.relative_to(g).as_posix())))
    for p in sorted(govconfig.KINDS_DIR.rglob("*.csv")):
        out.append((p, KIND_CSV.get(p.relative_to(govconfig.KINDS_DIR).as_posix())))
    return out


def yaml_targets() -> list[tuple[Path, str]]:
    """Every portable YAML file that exists, with its schema kind."""
    out = [(govconfig.SITE_FILE, "site")]
    out += [(p, "kind") for p in sorted(govconfig.KINDS_DIR.glob("*.yaml"))]
    for g in sorted(govconfig.GOVERNMENTS_DIR.glob("*/")):
        out.append((g / "government.yaml", "government"))
        out += [(p, "book") for p in sorted((g / "books").glob("*.yaml"))]
        if (g / "mapping" / "state_staff.yaml").exists():
            out.append((g / "mapping" / "state_staff.yaml", "state_staff"))
        if (g / "content" / "calendar.yaml").exists():
            out.append((g / "content" / "calendar.yaml", "calendar"))
        if (g / "content" / "about.yaml").exists():
            out.append((g / "content" / "about.yaml", "about"))
        if (g / "content" / "terms.yaml").exists():
            out.append((g / "content" / "terms.yaml", "terms"))
        if (g / "content" / "projects.yaml").exists():
            out.append((g / "content" / "projects.yaml", "projects"))
        if (g / "content" / "projection.yaml").exists():
            out.append((g / "content" / "projection.yaml", "projection"))
        out += [(p, "tax_limit") for p in sorted((g / "content" / "rules").glob("tax_limit.yaml"))]
        out += [(p, "rule?") for p in sorted((g / "content" / "rules").glob("*.yaml")) if p.name != "tax_limit.yaml"]
    return out


def csv_schema_for(path: Path) -> str | None:
    """The schema of a CSV inside a government's folder, from its path there."""
    try:
        inside = path.resolve().relative_to(govconfig.KINDS_DIR.resolve())
        return KIND_CSV.get(inside.as_posix())
    except ValueError:
        pass
    try:
        inside = path.resolve().relative_to(govconfig.GOVERNMENTS_DIR.resolve())
    except ValueError:
        return None
    return GOVERNMENT_CSV.get(Path(*inside.parts[1:]).as_posix())


def check_csv(path: Path, schema_name: str) -> list[str]:
    """Header and every value of one CSV against schemas/csv/<schema_name>.schema.json."""
    label = rel(path)
    try:
        schema = govconfig.load_schema(f"csv/{schema_name}.schema.json")
    except ConfigError as e:
        return e.problems
    props, required = schema["properties"], schema.get("required", [])
    try:
        with path.open(newline="", encoding="utf-8-sig") as f:
            rows = list(csv.reader(f))
    except FileNotFoundError:
        return [f"{label}: file not found"]
    except UnicodeDecodeError:
        return [f"{label}: not a UTF-8 text file"]
    if not rows:
        return [f"{label}: the file is empty (it needs at least the header row)"]
    header, out = rows[0], []
    missing = [c for c in required if c not in header]
    unknown = [c for c in header if c not in props]
    if missing:
        out.append(f"{label}, header: missing column{'s' if len(missing) > 1 else ''} "
                   + ", ".join(repr(c) for c in missing))
    if unknown:
        out.append(f"{label}, header: unknown column{'s' if len(unknown) > 1 else ''} "
                   + ", ".join(repr(c) for c in unknown) + f" (allowed: {', '.join(props)})")
    dupes = sorted({c for c in header if header.count(c) > 1})
    if dupes:
        out.append(f"{label}, header: column{'s' if len(dupes) > 1 else ''} listed twice: "
                   + ", ".join(repr(c) for c in dupes))
    if out:
        return out
    from jsonschema import Draft202012Validator
    validators = {c: Draft202012Validator(props[c]) for c in header}
    # Cross-column rules live in the schema's top-level allOf (if/then on another column, e.g. a target that depends on
    # placement); the per-column validators above cannot see them.
    cross = [Draft202012Validator(sub) for sub in schema.get("allOf", [])]
    for n, row in enumerate(rows[1:], start=2):           # n = line number in the file (header is line 1)
        if not any(cell.strip() for cell in row):
            continue                                       # blank line
        if len(row) != len(header):
            out.append(f"{label}, line {n}: has {len(row)} values but the header has {len(header)} columns "
                       f"(check for an unquoted comma)")
            continue
        for c, value in zip(header, row):
            for err in validators[c].iter_errors(value):
                out.append(f"{label}, line {n}, column {c!r}: {govconfig.explain(err)}")
        if cross:
            record = dict(zip(header, row))
            for sub in cross:
                for err in sub.iter_errors(record):
                    out.append(f"{label}, line {n}: {govconfig.explain(err)}")
    return out


def guess_kind(path: Path) -> str | None:
    """The schema kind for a file, from its name and folder."""
    if path.suffix == ".csv":
        return "csv"
    name, parent = path.name, path.parent.name
    if name == "site.yaml":
        return "site"
    if "government" in name and path.suffix in (".yaml", ".yml"):
        return "government"
    if parent == "kinds":
        return "kind"
    if name.startswith("terms"):
        return "terms"
    if name.startswith("projects"):
        return "projects"
    if name.startswith("projection"):
        return "projection"
    if name.startswith("calendar"):
        return "calendar"
    if name.startswith("about"):
        return "about"
    if name.startswith("tax_limit"):
        return "tax_limit"
    if parent == "books":
        return "book"
    return None


def run_one(path: Path, kind: str | None, csv_schema: str | None) -> list[str]:
    if not path.exists():
        return [f"{rel(path)}: file not found"]
    kind = kind or guess_kind(path)
    if kind == "csv" or path.suffix == ".csv":
        name = csv_schema or csv_schema_for(path)
        if not name:
            return [f"{rel(path)}: no CSV schema is mapped to this file; add --csv-schema NAME "
                    f"(one of: {', '.join(CSV_SCHEMAS)})"]
        return check_csv(path, name) + unfilled(path)
    if kind not in govconfig.SCHEMA_FOR:
        return [f"{rel(path)}: cannot tell which schema checks this file; add --schema "
                f"(one of: {', '.join(govconfig.SCHEMA_FOR)})"]
    found = govconfig.check_file(path, kind)[1]
    return found + (calendar_caps(path) if kind == "calendar" and not found else []) + unfilled(path)


SHORT_WORDS, PLAIN_WORDS = 6, 15  # the year strip's label and the plain line above a step's rules text


def calendar_caps(path: Path) -> list[str]:
    """A calendar step's `short` is at most 6 words and its `plain` at most 15. The schema cannot count words, and
    without this the caps drift: the strip's chips and the one-line summaries stop fitting."""
    import yaml
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = []
    for i, step in enumerate(data.get("steps") or [], 1):
        for key, cap in (("short", SHORT_WORDS), ("plain", PLAIN_WORDS)):
            n = len(str(step.get(key) or "").split())
            if n > cap:
                out.append(f"{rel(path)}: steps[{i}] `{key}` has {n} words; the limit is {cap}: {step[key]}")
    return out


FILL = re.compile(r"<FILL:[^>]*>")


def unfilled(path: Path) -> list[str]:
    """A template marker (`<FILL: ...>`) left in a value: the schema accepts it as text, but it would show on the site.
    Looks at the parsed values (every YAML scalar, every CSV cell), so comments are skipped, a marker after a quoted
    ` #` or inside a block scalar is found, and a `#page=3` in a URL is not mistaken for a comment."""
    import yaml
    out = []
    text = path.read_text(encoding="utf-8")

    def report(line: int, value: str) -> None:
        for m in FILL.finditer(value):
            out.append(f"{rel(path)}, line {line}: template marker {m.group(0)!r} not filled in")

    if path.suffix == ".csv":
        reader = csv.reader(text.splitlines(keepends=True))
        for row in reader:
            for cell in row:
                report(reader.line_num, cell)
        return out

    def walk(node) -> None:
        if isinstance(node, yaml.ScalarNode):
            literal = node.style in ("|", ">")
            for m in FILL.finditer(node.value):
                # a block scalar's text starts on the line after its `|` / `>` header
                line = node.start_mark.line + 1 + (1 + node.value.count("\n", 0, m.start()) if literal else 0)
                out.append(f"{rel(path)}, line {line}: template marker {m.group(0)!r} not filled in")
        elif isinstance(node, yaml.SequenceNode):
            for child in node.value:
                walk(child)
        elif isinstance(node, yaml.MappingNode):
            for _key, child in node.value:      # a key is a name, not a value the site shows
                walk(child)

    try:
        docs = list(yaml.compose_all(text))
    except yaml.YAMLError:
        return out                               # the schema check reports a file that does not parse
    for d in docs:
        if d is not None:
            walk(d)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--file", type=Path, help="check only this file")
    ap.add_argument("--schema", choices=sorted(govconfig.SCHEMA_FOR), help="schema for --file (default: from its name)")
    ap.add_argument("--csv-schema", choices=CSV_SCHEMAS, help="CSV schema for --file")
    ap.add_argument("--list", action="store_true", help="list each file and its schema, then stop")
    a = ap.parse_args()

    if a.file:
        problems = run_one(a.file.resolve(), a.schema, a.csv_schema)
        for p in problems:
            print(p)
        print(f"{rel(a.file)}: {'OK' if not problems else f'{len(problems)} problem(s)'}")
        return 1 if problems else 0

    targets = [(p, k, None) for p, k in yaml_targets()]
    targets += [(p, "csv" if name else "csv?", name) for p, name in csv_targets()]
    if a.list:
        for p, k, name in targets:
            schema = f"csv/{name}.schema.json" if name else govconfig.SCHEMA_FOR.get(k, "?")
            print(f"{rel(p):60} {schema}")
        return 0

    problems, bad_files = [], 0
    for p, k, name in targets:
        if k == "rule?":
            got = [f"{rel(p)}: no schema for this rule file yet (only tax_limit.yaml has one)"]
        elif k == "csv?":
            got = [f"{rel(p)}: no CSV schema covers this file; hand-kept CSVs are "
                   + ", ".join(GOVERNMENT_CSV) + " (scripts/validate_config.py GOVERNMENT_CSV)"]
        else:
            got = run_one(p, k, name)
        if got:
            bad_files += 1
            problems += got
    for line in problems:
        print(line)
    if problems:
        print(f"{len(problems)} problem(s) in {bad_files} of {len(targets)} files")
        return 1
    print(f"OK: {len(targets)} files valid "
          f"({sum(1 for _, k, _ in targets if k.startswith('csv'))} CSVs, "
          f"{sum(1 for _, k, _ in targets if not k.startswith('csv'))} YAML/JSON)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
