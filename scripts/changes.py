#!/usr/bin/env python3
""""What changed" data for the newest budget year: web/data/changes.json.

Called by build_dataset.py after budget.json is built, so it reads the same series the site shows
(one kind of figure per year) and the same `org` block. Nothing here is typed in by hand except
notes/policy_notes.csv (tax-policy facts that are not in the budget tables).

Comparisons (to <- from), for the newest year N:
  N Revised  <- N-1 Projected   (default)          N Proposed <- N-1 Projected
  N Revised  <- latest Actual                       N Proposed <- latest Actual
  N Revised  <- N Proposed      (what the revision changed)

For each comparison:
  lines    every budget line whose amount differs: [account, from v, d, p, to v, d, p]
           (account indexes budget.json `accounts`; d indexes budget.json `docs`; p is the PDF page;
           v/d/p are null where the line is absent, i.e. $0)
  scopes   "all" and each fund: totals, by category, department, org-chart bureau (unit) and
           revenue group, for spending and income; top increases/decreases; new and removed lines;
           the reserve draw. Every amount carries the doc and page of its first line (fund totals:
           the page where the city prints the fund roll-up).
  positions  position counts per org-chart bureau from the staffing schedules, raw and adjusted,
           with an explicit list of artifacts (missing schedules from known_issues.csv, full-/part-time
           relabels, org-code moves, positions moved between funds).
Shifts between funds are detected from the city's own line notes ("Budget has been moved to the
General Fund ...", "... being transferred from Property Maintenance to Solid Waste ...") plus the
matching zero-outs, new lines, and direct-bill reimbursements. See detect_shifts().

build_positions() makes web/data/positions.json: the same positions block for every ordered pair of
position schedules (the newest book's Proposed and Revised, each earlier book's own year), so What
changed can show positions for any two figures. The page loads it only when What changed opens.

Standard library only.
"""
from __future__ import annotations

import copy
import csv
import re
from collections import Counter, defaultdict
from pathlib import Path

import income_rules

TOP_N = 10
TOP_N = 10
MOVE_RE = re.compile(r"\b(?:moved|transferr(?:ed|ing))\b", re.I)
DIRECT_BILL_RE = re.compile(r"\bdirect(?:ly)?[ -]?(?:bill|billed|invoice)", re.I)
ORG_RE = re.compile(r"\bOrg\.?\s*(\d{6,9})\b", re.I)
STOP = {"bureau", "of", "the", "and", "public", "office", "department", "fund", "services", "division", "&"}


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def num(text) -> float:
    text = (text or "").strip()
    return float(text) if text else 0.0


def clean(n: float):
    """Whole numbers as int, fractional position counts rounded to 2 places."""
    n = round(n, 2)
    return int(n) if n == int(n) else n


# ---------------------------------------------------------------------------------------------
# Series access
# ---------------------------------------------------------------------------------------------
class Series:
    """One shown figure (e.g. 2026|projected) as lines keyed by (account_code, nth occurrence)."""

    def __init__(self, budget: dict, key: str):
        s = budget["series"][key]
        self.key = key
        n = len(s["a"])
        docs = s["doc"] if isinstance(s["doc"], list) else [s["doc"]] * n
        seen = Counter()
        self.lines = {}
        for a, v, p, d in zip(s["a"], s["v"], s["p"], docs):
            code = budget["accounts"][a][0]
            self.lines[(code, seen[code])] = (a, v, d, p)
            seen[code] += 1

    def get(self, code_nth):
        return self.lines.get(code_nth)


def link(entries) -> dict | None:
    """{v, d, p} for a sum of (a, v, d, p) entries: the first page, in the first entry's book."""
    entries = [e for e in entries if e]
    if not entries:
        return None
    d = entries[0][2]
    p = min(e[3] for e in entries if e[2] == d)
    return {"v": clean(sum(e[1] for e in entries)), "d": d, "p": p}


# ---------------------------------------------------------------------------------------------
# Line-level comparison and scoped totals
# ---------------------------------------------------------------------------------------------
def compare(budget: dict, frm: Series, to: Series, ctx: dict, gov=None) -> dict:
    acc, cats = budget["accounts"], budget["categories"]
    codes = budget["org"]["codes"]
    units = budget["org"]["units"]
    rev_cat = cats.index("Revenue") if "Revenue" in cats else -1
    fund_names = budget["funds"]
    classify = income_rules.classifier(income_rules.load(gov))  # draw / transfer / charge; '' is income
    keys = sorted(set(frm.lines) | set(to.lines))
    lines, meta = [], []  # meta: per line (fund, cat, unit, dept, is_rev, delta, is_draw, bureau)
    every = []            # every key with its from/to entry, for scope totals
    for k in keys:
        f, t = frm.get(k), to.get(k)
        a = (t or f)[0]
        code, name, fund, _dept, bureau, cat = acc[a]
        unit = codes[code.split("-")[0]]
        info = {"a": a, "fund": fund, "cat": cat, "unit": unit, "dept": units[unit]["dept"], "rev": cat == rev_cat,
                "bureau": bureau, "draw": cat == rev_cat and classify(code, fund_names[fund]) == "draw",
                "cls": classify(code, fund_names[fund]) if cat == rev_cat else "",
                "f": f, "t": t, "delta": (t[1] if t else 0) - (f[1] if f else 0)}
        every.append(info)
        if f and t and f[1] == t[1]:
            continue
        info["i"] = len(lines)
        lines.append([a, *(f[1:] if f else (None, None, None)), *(t[1:] if t else (None, None, None))])
        meta.append(info)

    scopes = {}
    for scope in ["all"] + sorted({fund_names[e["fund"]] for e in every}):
        fi = None if scope == "all" else fund_names.index(scope)
        inscope = [e for e in every if fi is None or e["fund"] == fi]
        out = {}
        for kind in ("expense", "revenue"):
            # Income leaves out draws and transfers, and in the All-funds scope also charges to the government's own
            # funds (the paying fund's income already counts that money). Spending is every expense line.
            ks = [e for e in inscope if e["rev"] == (kind == "revenue") and counts_as_income(e, scope)]
            if not ks:
                continue
            block: dict = {"total": {"f": total_link(budget, ctx, scope, kind, frm.key, ks, "f"),
                               "t": total_link(budget, ctx, scope, kind, to.key, ks, "t")}}

            def group(keyfn):
                g = defaultdict(list)
                for e in ks:
                    g[keyfn(e)].append(e)
                rows = []
                for gk, es in g.items():
                    fl, tl = link([e["f"] for e in es]), link([e["t"] for e in es])
                    rows.append([gk, fl, tl])
                rows.sort(key=lambda r: -abs((r[2] or {"v": 0})["v"] - (r[1] or {"v": 0})["v"]))
                return rows

            block["by_dept"] = group(lambda e: e["dept"])
            block["by_unit"] = group(lambda e: e["unit"])
            if kind == "expense":
                block["by_cat"] = group(lambda e: e["cat"])
            else:
                # The printed revenue group (budget.json `bureaus`), or - where government.yaml display.income_group_by
                # says so - the source name mapping/income_sources.csv gives the line. Source names are strings, so a
                # line with no source falls back to its group's name; `by_group_of` tells the page which it is.
                src = budget.get("income_sources") or {}
                if (gov or {}).get("display", {}).get("income_group_by") == "source" and src.get("names"):
                    names = src["names"]
                    amap = {int(k): v for k, v in (src.get("a") or {}).items()}

                    def source_of(e):
                        n = amap.get(e["a"])
                        return names[n] if n is not None else budget["bureaus"][e["bureau"]]

                    block["by_group"] = group(source_of)
                    block["by_group_of"] = "source"
                else:
                    block["by_group"] = group(lambda e: e["bureau"])
                dl = [e for e in inscope if e["rev"] and e["draw"]]
                if dl:
                    block["draw"] = {"f": link([e["f"] for e in dl]), "t": link([e["t"] for e in dl])}
            ids = {id(e) for e in ks}
            changed = [m for m in meta if id(m) in ids]
            both = [m for m in changed if m["f"] and m["t"] and not m["draw"]]
            block["up"] = [m["i"] for m in sorted((m for m in both if m["delta"] > 0), key=lambda m: -m["delta"])[:TOP_N]]
            block["down"] = [m["i"] for m in sorted((m for m in both if m["delta"] < 0), key=lambda m: m["delta"])[:TOP_N]]
            new = sorted((m for m in changed if not m["f"]), key=lambda m: -m["delta"])
            gone = sorted((m for m in changed if not m["t"]), key=lambda m: m["delta"])
            block["new"] = {"n": len(new), "v": clean(sum(m["delta"] for m in new)), "i": [m["i"] for m in new]}
            block["removed"] = {"n": len(gone), "v": clean(sum(-m["delta"] for m in gone)), "i": [m["i"] for m in gone]}
            out[kind] = block
        scopes[scope] = out
    return {"lines": lines, "scopes": scopes}


def counts_as_income(e: dict, scope: str) -> bool:
    """An expense line, or a revenue line the site counts as income in this scope (see income_rules.py)."""
    if not e["rev"]:
        return True
    return e["cls"] not in ("draw", "transfer", "borrowing") and not (scope == "all" and e["cls"] == "charge")


def total_link(budget, ctx, scope, kind, key, entries, side):
    """Fund totals link to the page where the city prints the fund roll-up (closest occurrence to the
    line sum, as in app.js printedFund); other totals to their first line."""
    lk = link([e[side] for e in entries])
    if lk is None or scope == "all":
        return lk
    cands = [p for p in budget["printed"] if p.get("fund") == scope and p.get("kind") == kind and key in p["values"]]
    if cands:
        best = min(cands, key=lambda p: abs(p["values"][key] - lk["v"]))
        lk = {**lk, "d": best["doc"], "p": best["page"]}
    return lk


# ---------------------------------------------------------------------------------------------
# Shifts between funds, from the city's line notes
# ---------------------------------------------------------------------------------------------
def fund_in(text: str, aliases: dict) -> str | None:
    low = text.lower()
    hits = [(low.find(k), f) for k, f in aliases.items() if k in low]
    return min(hits)[1] if hits else None


def words(text: str) -> set:
    return {w for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP and len(w) > 2}


def detect_shifts(budget: dict, newest_items: list[dict], doc_idx: int, series: dict, aliases: dict) -> list[dict]:
    """A shift is a group of lines in one fund and org whose city note says the budget moved to
    another fund. Its destination is, in order of preference:
      1. lines in the destination fund carrying the same note;
      2. an org in the destination fund that is new this year (no prior amounts) and holds the same
         kinds of lines (object codes; best overlap of at least half);
      3. a new income line in the destination fund equal to what the source org now pays back through
         new "direct bill" lines (the work moved, and is billed back).
    Values are summed from the shown series, so they match the rest of the site."""
    funds = budget["funds"]
    codes, units = budget["org"]["codes"], budget["org"]["units"]
    prior_cols = [c for c in newest_items[0].keys() if re.match(r"(actual|adopted|amended|projected)", c)]
    new_cols = [c for c in newest_items[0].keys() if c.startswith("proposed")]
    seen = Counter()
    items = []
    for r in newest_items:
        nth = seen[r["account_code"]]
        seen[r["account_code"]] += 1
        r = dict(r, nth=nth, is_new=all(num(r[c]) == 0 for c in prior_cols) and any(num(r[c]) for c in new_cols),
                 had=any(num(r[c]) for c in prior_cols))
        items.append(r)

    def values(rs):
        """Summed per shown series: {key: {v, d, p}}."""
        out = {}
        for key, s in series.items():
            lk = link([s.get((r["account_code"], r["nth"])) for r in rs])
            out[key] = lk or {"v": 0}
        return out

    def ev(rs):
        notes = Counter((r["description"].strip(), r["source_page"]) for r in rs)
        return [{"t": t, "d": doc_idx, "p": int(p), "n": n} for (t, p), n in notes.items()]

    groups = defaultdict(list)
    same_note_to = defaultdict(list)
    for r in items:
        text = r["description"]
        m = MOVE_RE.search(text)
        if not m or not r["fund"] in funds:
            continue
        dest = fund_in(text[m.end():], aliases)
        if not dest or dest not in funds:
            continue  # a move inside a fund (e.g. phone charges moved to IT)
        if dest == r["fund"]:
            same_note_to[(dest, re.sub(r"\W+", " ", text).strip().lower())].append(r)
        elif r["had"]:
            groups[(r["fund"], r["org_code"], dest)].append(r)

    by_org = defaultdict(list)
    for r in items:
        by_org[(r["fund"], r["org_code"])].append(r)
    new_orgs = {k: rs for k, rs in by_org.items()
                if all(not x["had"] for x in rs) and any(x["is_new"] for x in rs)}

    shifts = []
    for (src_fund, org, dest), rs in sorted(groups.items()):
        unit = codes[org]
        note_orgs = sorted({o for r in rs for o in ORG_RE.findall(r["description"])})
        shift = {"from_fund": src_fund, "to_fund": dest,
                 "from": {"orgs": [org], "unit": unit, "label": plain(rs[0]["bureau"]), "n_lines": len(rs),
                          "values": values(rs)},
                 "evidence": ev(rs)}
        if len(rs) == 1:
            shift["from"]["label"] = rs[0]["account_name"].strip()
        to_rows, how = [], ""
        key = re.sub(r"\W+", " ", rs[0]["description"]).strip().lower()
        if same_note_to.get((dest, key)):
            to_rows, how = same_note_to[(dest, key)], "same note"
            shift["evidence"] += ev(to_rows)
        else:
            objs = {r["object_code"] for r in rs}
            best, score = None, 0.0
            for (f, o), nrs in new_orgs.items():
                if f != dest:
                    continue
                other = {r["object_code"] for r in nrs if r["is_new"]}
                j = len(objs & other) / len(objs | other)
                if j > score:
                    best, score = (f, o), j
            if best and score >= 0.5:
                to_rows = [r for r in new_orgs[best] if r["is_new"]]
                how = f"new org with the same kinds of lines ({round(score * 100)}% of object codes match)"
        if to_rows:
            to_orgs = sorted({r["org_code"] for r in to_rows})
            shift["to"] = {"orgs": to_orgs, "unit": codes[to_orgs[0]], "label": plain(to_rows[0]["bureau"]),
                           "n_lines": len(to_rows), "values": values(to_rows), "how": how}
        else:
            billed = [r for r in by_org[(src_fund, org)] if r["is_new"] and DIRECT_BILL_RE.search(r["description"])]
            if billed:
                bv = values(billed)
                reimb = None
                for r in items:
                    if r["fund"] == dest and r["is_new"] and r["category"] == "Revenue":
                        rv = values([r])
                        if any(abs(rv[k]["v"] - bv[k]["v"]) <= 1 and bv[k]["v"] for k in bv):
                            reimb = r
                            break
                shift["billed"] = {"n_lines": len(billed), "values": bv}
                shift["evidence"] += ev(billed)
                if reimb:
                    shift["billed"]["reimb"] = {"code": reimb["account_code"], "name": reimb["account_name"].strip(),
                                                "values": values([reimb])}
                    shift["evidence"] += ev([reimb])
                # Where the work went: the destination-fund bureau named in the note.
                note_words = words(rs[0]["description"])
                cand = sorted({codes[o] for o, u in codes.items() if o in {x["org_code"] for x in items if x["fund"] == dest}
                               and units[u]["kind"] == "bureau" and units[u]["dept"] == units[unit]["dept"]},
                              key=lambda u: -len(words(units[u]["name"]) & note_words))
                if cand and words(units[cand[0]]["name"]) & note_words:
                    shift["to"] = {"orgs": [], "unit": cand[0], "label": units[cand[0]]["name"], "values": None,
                                   "how": "named in the note; the cost is not shown on separate lines"}
        if note_orgs:
            shift["note_orgs"] = note_orgs
            if shift.get("to") and shift["to"]["orgs"] and not set(note_orgs) & set(shift["to"]["orgs"]):
                shift["note_org_mismatch"] = True
        shifts.append(shift)
    return shifts


def plain(name: str) -> str:
    return re.sub(r"\s+Exp(?:ense)?$", "", name.strip(), flags=re.I)


# ---------------------------------------------------------------------------------------------
# Positions
# ---------------------------------------------------------------------------------------------
def load_schedule(path: Path, fiscal_year: int, figure: str, doc_idx: int, org_fund: dict, codes: dict,
                  strict: bool = True) -> dict | None:
    """One position schedule, per (org, class): the rows of staffing_<stem>.csv (long) for one fiscal_year and figure.
    strict (changes.json): an org code the org chart doesn't have stops the build. Lenient (positions.json, which also
    uses older books): its positions go to `unplaced` instead, so the schedule's total still counts them. Positions
    are counted per org (bureau); the title printed on a row is not read."""
    rows = [r for r in read_csv(path) if r["fiscal_year"] == str(fiscal_year) and r["figure"] == figure]
    if not rows:
        return None
    has_ftpt = any(r.get("ft_pt") in ("FT", "PT") for r in rows)
    by = defaultdict(lambda: {"n": 0.0, "p": None})
    remapped, unplaced = [], []
    for r in rows:
        n = num(r["count"])
        if not n:
            continue
        org = r["org_code"]
        cls = r["ft_pt"] if has_ftpt and r["ft_pt"] in ("FT", "PT") else ("FT" if has_ftpt else "ALL")
        if org not in codes:
            # A misprinted org code (e.g. 56188001 for 56188000): use the one mapped code it differs from in the last digit.
            near = [c for c in codes if len(c) == len(org) and c[:-1] == org[:-1]]
            if len(near) != 1:
                if strict:
                    raise SystemExit(f"staffing org {org} ({path.name}) is not in mapping/org_structure.csv")
                unplaced.append({"org": org, "cls": cls, "n": n, "p": int(r["source_page"])})
                continue
            remapped.append({"printed": org, "used": near[0], "n": n, "p": int(r["source_page"])})
            org = near[0]
        e = by[(org, cls)]
        e["n"] += n
        p = int(r["source_page"])
        e["p"] = p if e["p"] is None else min(e["p"], p)
    return {"doc": doc_idx, "column": f"{fiscal_year}_{figure}", "ftpt": has_ftpt, "orgs": dict(by), "remapped": remapped,
            "unplaced": unplaced, "fund": {o: org_fund[o] for o, _ in by}}


def staff_org(budget_org: str, schedule_orgs) -> str | None:
    """Budget and staffing pages can print one org with 8 or 9 digits (560888000 / 56088800)."""
    if budget_org in schedule_orgs:
        return budget_org
    alt = budget_org[:-1] if budget_org.endswith("0") and len(budget_org) == 9 else None
    return alt if alt in schedule_orgs else None


def compare_positions(budget, frm, to, codes, units, known_issues, shifts, ctx) -> dict:
    cls_list = ["FT", "PT"] if frm["ftpt"] and to["ftpt"] else ["ALL"]

    def collapse(sched):
        out = defaultdict(lambda: {"n": 0.0, "p": None})
        for (org, cls), e in sched["orgs"].items():
            c = cls if cls_list != ["ALL"] else "ALL"
            x = out[(org, c)]
            x["n"] += e["n"]
            x["p"] = e["p"] if x["p"] is None else min(x["p"], e["p"])
        return out

    F, T = collapse(frm), collapse(to)
    funds = budget["funds"]
    org_fund = {**frm["fund"], **to["fund"]}
    artifacts = []
    # adjusted counts start as raw, per (org, cls)
    adjF = {k: v["n"] for k, v in F.items()}
    adjT = {k: v["n"] for k, v in T.items()}
    orgs = sorted({o for o, _ in F} | {o for o, _ in T})
    tot = lambda S, o: sum(v["n"] for (oo, _), v in S.items() if oo == o)

    # 1. Schedules the source book leaves out (reviewed notes in known_issues.csv).
    for side, sched, other in (("from", frm, T), ("to", to, F)):
        doc = budget["docs"][sched["doc"]]
        for i in known_issues:
            if i["source_doc"] != doc:
                continue
            for name, org in re.findall(r"no staffing schedule for (.+?) \(org (\d+)\)", i["note"]):
                there = tot(other, org)
                if not there:
                    continue  # missing on both sides (same book): nothing to adjust
                for k in list(adjF):
                    if k[0] == org:
                        adjF[k] = 0.0
                for k in list(adjT):
                    if k[0] == org:
                        adjT[k] = 0.0
                n_issue = re.search(r"(?:Gap of|of) ([\d.]+) positions", i["note"])
                artifacts.append({"kind": "missing_schedule", "orgs": [org], "unit": codes[org], "fund": org_fund.get(org, ""),
                                  "side": side, "n_other": clean(there), "n_note": float(n_issue.group(1)) if n_issue else None,
                                  "d": sched["doc"], "p": int(i["source_page"]),
                                  "text": f"The {ctx[side + '_label']} has no page for {name} (org {org}); its "
                                          f"{clean(there)} position{'s' if there != 1 else ''} in the {ctx[('to' if side == 'from' else 'from') + '_label']} "
                                          f"are left out of the adjusted count." +
                                          (f" The city's position summary lists {n_issue.group(1)}." if n_issue else "")})

    # 2. Full-time / part-time relabels: an org's full-time count falls by exactly what its part-time count
    #    gains (or the reverse), so the org's total does not change.
    if cls_list == ["FT", "PT"]:
        for o in orgs:
            fF, fP, tF, tP = (S.get((o, c), {"n": 0}) for S, c in ((F, "FT"), (F, "PT"), (T, "FT"), (T, "PT")))
            for a, b, c, d, label in ((fF, tP, "FT", "PT", "full-time → part-time"), (fP, tF, "PT", "FT", "part-time → full-time")):
                drop = a["n"] - S_get(T, o, c)
                gain = b["n"] - S_get(F, o, d)
                if drop > 0 and abs(drop - gain) < 1e-6:
                    adjF[(o, c)] = adjF.get((o, c), 0) - drop
                    adjF[(o, d)] = adjF.get((o, d), 0) + drop
                    artifacts.append({"kind": "relabel", "orgs": [o], "unit": codes[o], "fund": org_fund[o], "n": clean(drop),
                                      "d": to["doc"], "p": T[(o, d)]["p"],
                                      "text": f"{clean(drop)} position{'s' if drop != 1 else ''} are marked {label} "
                                              f"(org {o}). Counted as relabelled, not cut or added."})

    # 3. Positions moved between funds with a detected shift.
    for s in shifts:
        so = staff_org(s["from"]["orgs"][0], {o for o, _ in F})
        if not so or not s.get("to"):
            continue
        moved = {c: S_get(F, so, c) - S_get(T, so, c) for c in cls_list}
        if not any(v > 0 for v in moved.values()):
            continue
        dest_unit = s["to"]["unit"]
        s.setdefault("positions", {})[ctx["id"]] = {c: clean(v) for c, v in moved.items() if v}
        for c, v in moved.items():
            if v <= 0:
                continue
            adjF[(so, c)] = adjF.get((so, c), 0) - v
            ghost = (f"moved:{s['to_fund']}:{dest_unit}", c)
            adjF[ghost] = adjF.get(ghost, 0) + v
        artifacts.append({"kind": "moved", "orgs": [so], "unit": dest_unit, "from_unit": codes[s["from"]["orgs"][0]],
                          "fund": s["to_fund"], "from_fund": s["from_fund"], "n": {c: clean(v) for c, v in moved.items() if v},
                          "d": frm["doc"], "p": F[(so, cls_list[0])]["p"] if (so, cls_list[0]) in F else None,
                          "text": f"{fmt_n(sum(moved.values()))} position{'s' if sum(moved.values()) != 1 else ''} in {s['from']['label']} "
                                  f"({s['from_fund']}, org {so}) in the {ctx['from_label']} moved with the work to the {s['to_fund']} "
                                  f"({units[dest_unit]['name']}). Counted as moved, not added."})

    # Misprinted org codes in a schedule (counted under the nearest mapped code).
    for side, sched in (("from", frm), ("to", to)):
        for m in sched["remapped"]:
            artifacts.append({"kind": "org_typo", "orgs": [m["printed"], m["used"]], "unit": codes[m["used"]], "fund": org_fund[m["used"]],
                              "n": clean(m["n"]), "d": sched["doc"], "p": m["p"],
                              "text": f"The {ctx[side + '_label']} prints org {m['printed']}, which is not a budget org, for "
                                      f"{fmt_n(m['n'])} position. Counted under org {m['used']}."})

    # 4. Org-code moves inside one bureau (no adjustment is needed at bureau level): an org whose positions are all
    #    gone from the older schedule, in a bureau where another org gained at least as many.
    moved_orgs = {o for a in artifacts if a["kind"] == "moved" for o in a["orgs"]}
    by_unit_orgs = defaultdict(set)
    for o in orgs:
        by_unit_orgs[(org_fund[o], codes[o])].add(o)
    for (fund, u), os_ in by_unit_orgs.items():
        gone = [o for o in sorted(os_) if tot(F, o) and not tot(T, o) and o not in moved_orgs]   # sorted: not set order,
        came = [o for o in sorted(os_) if tot(T, o) > tot(F, o)]                                 # which follows PYTHONHASHSEED
        for g in gone:
            for c in came:
                if tot(T, c) - tot(F, c) >= tot(F, g) - 1e-6 \
                        and not any(a.get("kind") == "missing_schedule" and g in a["orgs"] for a in artifacts):
                    artifacts.append({"kind": "org_move", "orgs": [g, c], "unit": u, "fund": fund, "n": clean(tot(F, g)),
                                      "d": to["doc"], "p": min(e["p"] for (o, _), e in T.items() if o == c),
                                      "text": f"Org {g}'s {fmt_n(tot(F, g))} positions are printed under org {c} in the {ctx['to_label']}, "
                                              f"in the same bureau. No change is counted for the move."})

    # 5. Positions under org codes the org chart doesn't have (older books' misread codes; lenient schedules only):
    #    counted in the all-funds totals, raw and adjusted alike (they are real positions in that schedule, and the
    #    other schedule counts their counterparts in some bureau), but in no bureau row.
    unplaced = {}
    for side, sched in (("from", frm), ("to", to)):
        up = sched.get("unplaced") or []
        if not up:
            continue
        n_cls = defaultdict(float)
        for m in up:
            n_cls[m["cls"] if cls_list != ["ALL"] else "ALL"] += m["n"]
        unplaced[side] = n_cls
        n = sum(n_cls.values())
        orgs_up = list(dict.fromkeys(m["org"] for m in up))
        artifacts.append({"kind": "unplaced", "side": side, "orgs": orgs_up, "unit": None, "fund": "",
                          "n": {c: clean(v) for c, v in n_cls.items()}, "d": sched["doc"], "p": min(m["p"] for m in up),
                          "pages": sorted({m["p"] for m in up}),
                          "text": f"{fmt_n(n)} position{'s' if n != 1 else ''} in the {ctx[side + '_label']} "
                                  f"{'are' if n != 1 else 'is'} under org codes the {ctx.get('org_chart', 'org chart')} doesn't have "
                                  f"({', '.join(orgs_up)}); they are counted in the total but not in a bureau."})

    # Rows per (fund, unit, cls)
    agg = defaultdict(lambda: {"f": 0.0, "t": 0.0, "af": 0.0, "at": 0.0, "fp": None, "tp": None})
    def put(key, field, n, p=None, pf=None):
        e = agg[key]
        e[field] += n
        if p is not None and pf:
            e[pf] = p if e[pf] is None else min(e[pf], p)
    for (o, c), e in F.items():
        put((org_fund[o], codes[o], c), "f", e["n"], e["p"], "fp")
    for (o, c), e in T.items():
        put((org_fund[o], codes[o], c), "t", e["n"], e["p"], "tp")
    for (o, c), n in adjF.items():
        if o.startswith("moved:"):
            _, fund, u = o.split(":")
            put((fund, int(u), c), "af", n)
        else:
            put((org_fund[o], codes[o], c), "af", n)
    for (o, c), n in adjT.items():
        put((org_fund[o], codes[o], c), "at", n)
    rows = []
    for (fund, u, c), e in sorted(agg.items(), key=lambda kv: (kv[0][0], units[kv[0][1]]["dept"], kv[0][1], kv[0][2])):
        if not any(abs(e[x]) > 1e-9 for x in ("f", "t", "af", "at")):
            continue
        notes = [i for i, a in enumerate(artifacts) if a["fund"] == fund and a["unit"] == u
                 or a.get("kind") == "moved" and a["from_fund"] == fund and a["from_unit"] == u]
        rows.append([funds.index(fund), u, c, clean(e["f"]), clean(e["t"]), clean(e["af"]), clean(e["at"]),
                     e["fp"], e["tp"], notes])
    totals = {}
    for scope in ["all"] + sorted({r[0] for r in rows}):
        for c in cls_list:
            rs = [r for r in rows if r[2] == c and (scope == "all" or r[0] == scope)]
            totals.setdefault(str(scope), {})[c] = {k: clean(sum(r[i] for r in rs)) for k, i in (("f", 3), ("t", 4), ("af", 5), ("at", 6))}
    for side, n_cls in unplaced.items():
        for c, v in n_cls.items():
            for k in (("f", "af") if side == "from" else ("t", "at")):
                totals["all"][c][k] = clean(totals["all"][c][k] + v)
    return {"from_label": ctx["from_label"], "to_label": ctx["to_label"], "from_doc": frm["doc"], "to_doc": to["doc"],
            "classes": cls_list, "rows": rows, "totals": totals, "artifacts": artifacts}


def S_get(S, org, cls):
    return S.get((org, cls), {"n": 0.0})["n"]


def fmt_n(n):
    n = round(n, 2)
    return str(int(n)) if n == int(n) else f"{n:g}"


# ---------------------------------------------------------------------------------------------
# Department and bureau summaries
# ---------------------------------------------------------------------------------------------
DRIVER_SHARE = 0.15  # a line is a driver when it is at least this share of the net change (the largest always is)
DRIVER_COVER = 0.5   # below this share of the net change, the summary names categories instead of lines


def summaries(budget: dict, comp: dict, shifts: list, codes: dict, units: list) -> dict:
    """Per department ("d") and org-chart bureau ("u"), per fund scope ("all" and each fund; bureaus
    "all" only, as bureau pages cover all their funds), what a short summary needs beyond the total:
      net      the change summed from the comparison's changed lines (spending)
      drivers  up to 3 changed lines, indexes into comp["lines"], that add most to the net change
      pos      positions in both schedules (all classes): f, t, adjusted af, at, and why they differ:
               moved_in / moved_out (positions moved between funds with their work) and missing
               (positions on an org one book has no schedule page for: + when only the newer has it)
      shifts   indexes into the shifts list that move money into or out of the General Fund"""
    acc, cats, funds = budget["accounts"], budget["categories"], budget["funds"]
    rev_cat = cats.index("Revenue") if "Revenue" in cats else -1
    P = comp.get("positions")
    gf = funds[0] if funds else ""

    def line_info(ln):
        code, _name, fund, _d, _b, cat = acc[ln[0]]
        u = codes[code.split("-")[0]]
        return fund, u, cat

    infos = [line_info(ln) for ln in comp["lines"]]

    out = {}
    scope_names = ["all"] + [s for s in comp["scopes"] if s != "all"]
    for scope in scope_names:
        fi = None if scope == "all" else funds.index(scope)
        groups = [("d", d) for d in range(len(budget["org"]["departments"]))]
        if scope == "all":
            groups += [("u", u) for u in range(len(units))]
        block = {"d": {}, "u": {}}
        for kind, g in groups:
            in_group = (lambda u: units[u]["dept"] == g) if kind == "d" else (lambda u: u == g)
            in_fund = lambda f: fi is None or f == fi
            idx = [i for i, (f, u, cat) in enumerate(infos) if cat != rev_cat and in_fund(f) and in_group(u)]
            delta = lambda i: (comp["lines"][i][4] or 0) - (comp["lines"][i][1] or 0)
            net = clean(sum(delta(i) for i in idx))
            s: dict = {"net": net}
            if net:
                sign = 1 if net > 0 else -1
                ranked = sorted((i for i in idx if delta(i) * sign > 0), key=lambda i: -delta(i) * sign)
                s["drivers"] = [i for n, i in enumerate(ranked[:3]) if n == 0 or abs(delta(i)) >= DRIVER_SHARE * abs(net)]
                # The other direction, for the summary's second bullet: a rise almost always hides a cut (and the
                # other way round). No share threshold — these are context, not the explanation of the net.
                s["opp"] = sorted((i for i in idx if delta(i) * sign < 0), key=lambda i: delta(i) * sign)[:2]
                # When no few lines explain at least half the change, the categories say it better:
                # [category, change, d, p of the category's largest changed line in the newer book].
                if sum(delta(i) for i in s["drivers"]) * sign < DRIVER_COVER * abs(net):
                    by_cat = defaultdict(list)
                    for i in idx:
                        by_cat[infos[i][2]].append(i)
                    cs = sorted(((c, sum(delta(i) for i in l), l) for c, l in by_cat.items()), key=lambda x: -x[1] * sign)
                    cs = [x for n, x in enumerate(cs[:3]) if x[1] * sign > 0 and (n == 0 or abs(x[1]) >= DRIVER_SHARE * abs(net))]
                    s["cat_drivers"] = []
                    for c, dv, l in cs:
                        top = max(l, key=lambda i: abs(delta(i)))
                        ln = comp["lines"][top]
                        d, p = (ln[5], ln[6]) if ln[5] is not None else (ln[2], ln[3])
                        s["cat_drivers"].append([c, clean(dv), d, p])
                    oppc = sorted(((c, sum(delta(i) for i in l), l) for c, l in by_cat.items()), key=lambda x: x[1] * sign)
                    s["cat_opp"] = []
                    # The same materiality as the drivers: a category move under DRIVER_SHARE of the net change is not
                    # led with (the Bureau of Police's "Debt, Transfers & Allocations −$445" beside $1.1M of increases);
                    # with none left, the page names the lines that fell instead.
                    for c, dv, l in [x for x in oppc if x[1] * sign < 0 and abs(x[1]) >= DRIVER_SHARE * abs(net)][:2]:
                        top = max(l, key=lambda i: abs(delta(i)))
                        ln = comp["lines"][top]
                        d, p = (ln[5], ln[6]) if ln[5] is not None else (ln[2], ln[3])
                        s["cat_opp"].append([c, clean(dv), d, p])
                    del s["drivers"]
            # positions
            if P:
                rows = [r for r in P["rows"] if (fi is None or r[0] == fi) and in_group(r[1])]
                if rows:
                    pos = {k: clean(sum(r[i] for r in rows)) for k, i in (("f", 3), ("t", 4), ("af", 5), ("at", 6))}
                    pos["by_cls"] = {c: [clean(sum(r[3] for r in rows if r[2] == c)), clean(sum(r[4] for r in rows if r[2] == c))]
                                     for c in P["classes"] if any(r[2] == c for r in rows)}
                    mi = mo = miss = 0.0
                    for a in P["artifacts"]:
                        if a["kind"] == "moved":
                            n = sum(a["n"].values())
                            dest_in = in_group(a["unit"]) and (fi is None or funds[fi] == a["fund"])
                            src_in = in_group(a["from_unit"]) and (fi is None or funds[fi] == a["from_fund"])
                            if dest_in and not src_in:
                                mi += n
                            elif src_in and not dest_in:
                                mo += n
                        elif a["kind"] == "missing_schedule" and in_group(a["unit"]) and (fi is None or funds[fi] == a["fund"]):
                            miss += a["n_other"] if a["side"] == "from" else -a["n_other"]
                    pos |= {"moved_in": clean(mi), "moved_out": clean(mo), "missing": clean(miss)}
                    s["pos"] = pos
            # shifts into or out of the General Fund that touch this group
            if parse_year(comp["from"]) != parse_year(comp["to"]):
                sh = [j for j, x in enumerate(shifts) if gf in (x["from_fund"], x["to_fund"])
                      and (fi is None or funds[fi] in (x["from_fund"], x["to_fund"]))
                      and (in_group(x["from"]["unit"]) or (x.get("to") and in_group(x["to"]["unit"])))]
                if sh:
                    s["shifts"] = sh
            if len(s) > 1 or net:
                block[kind][str(g)] = s
        out[scope] = block
    return out


def parse_year(k: str) -> str:
    return k.split("|")[0]


# ---------------------------------------------------------------------------------------------
# Policy notes
# ---------------------------------------------------------------------------------------------
def policy_notes(docs: list, gov=None) -> list:
    import govconfig
    gov = govconfig.resolve_government(gov)
    f = gov.notes / "policy_notes.csv"
    if not f.exists():
        return []
    out = []
    for r in read_csv(f):
        e = {"year": int(r["year"]), "figure": r["figure"].strip(), "item": r["item"].strip(), "text": r["text"].strip(),
             "source": r["source"].strip(), "account": (r.get("account") or "").strip()}
        m = re.match(r"(.+\.pdf)#page=(\d+)$", e["source"], re.I)
        if m:
            if m.group(1) not in docs:
                raise SystemExit(f"{govconfig.rel(f)}: unknown source document {m.group(1)}")
            e["d"], e["p"] = docs.index(m.group(1)), int(m.group(2))
        # A tax-change tile on the Income view: the rate before and after (rate_from, rate_to, unit), or, where the
        # rate itself is not printed, only the change in percent (change_pct; 0 = no change).
        for k in ("rate_from", "rate_to", "change_pct"):
            v = (r.get(k) or "").strip()
            if v:
                e[k] = float(v)
        if "rate_from" in e or "rate_to" in e:
            if not ("rate_from" in e and "rate_to" in e and (r.get("unit") or "").strip()):
                raise SystemExit(f"{govconfig.rel(f)}: {e['year']} {e['item']}: rate_from, rate_to and unit go together")
            e["unit"] = r["unit"].strip()
        out.append(e)
    return out


def change_notes(docs: list, gov=None) -> list:
    """Hand-kept notes about one pair of figures (notes/change_notes.csv): the pair (to/from year and figure),
    the page (placement) and target (department slug, department/bureau slug, or fund name), a kind and label for
    its style, the text, and the source page. The site shows each note on its one page for the pair in view."""
    import govconfig
    gov = govconfig.resolve_government(gov)
    f = gov.notes / "change_notes.csv"
    if not f.exists():
        return []
    out = []
    for r in read_csv(f):
        e = {"to_year": int(r["to_year"]), "from_year": int(r["from_year"]),
             "to_figure": (r.get("to_figure") or "").strip(), "from_figure": (r.get("from_figure") or "").strip(),
             "placement": r["placement"].strip(), "target": (r.get("target") or "").strip(),
             "kind": (r.get("kind") or "").strip() or "general", "label": (r.get("label") or "").strip(),
             "text": r["text"].strip()}
        source = (r.get("source") or "").strip()
        if (r.get("source_ref") or "").strip():   # a cited moment in a meeting video (check_dataset.py: it must be a checked ref)
            e["ref"] = r["source_ref"].strip()
        if (r.get("change_pct") or "").strip():
            e["change_pct"] = float(r["change_pct"])
        m = re.match(r"(.+\.pdf)#page=(\d+)$", source, re.I)
        if m:   # blank source: commentary, shown without a link
            if m.group(1) not in docs:
                raise SystemExit(f"{govconfig.rel(f)}: unknown source document {m.group(1)}")
            e["d"], e["p"] = docs.index(m.group(1)), int(m.group(2))
        out.append(e)
    return out


def line_notes(docs: list, gov=None) -> list:
    """Hand-kept, sourced context for one line in one year (notes/line_notes.csv): year, figure, account, text, source.
    The site shows it beside the generated note for a line far above the years either side of it."""
    import govconfig
    gov = govconfig.resolve_government(gov)
    f = gov.notes / "line_notes.csv"
    if not f.exists():
        return []
    out = []
    for r in read_csv(f):
        e = {"year": int(r["year"]), "figure": r["figure"].strip(), "account": r["account"].strip(), "text": r["text"].strip()}
        m = re.match(r"(.+\.pdf)#page=(\d+)$", r["source"].strip(), re.I)
        if not m or m.group(1) not in docs:
            raise SystemExit(f"{govconfig.rel(f)}: source must be <budget book pdf>#page=N, got {r['source']!r}")
        e["d"], e["p"] = docs.index(m.group(1)), int(m.group(2))
        out.append(e)
    return out


# ---------------------------------------------------------------------------------------------
def build_changes(budget: dict, processed: Path, designated: dict, newest: int, aliases: dict, gov=None) -> dict:
    docs = budget["docs"]
    newest_book = designated[newest]
    items_path = processed / f"line_items_{newest_book['stem']}.csv"
    newest_items = read_csv(items_path) if items_path.exists() else []
    newest_doc = docs.index(newest_book["doc"])
    keys = budget["series"]
    to_keys = [k for k in (f"{newest}|revised", f"{newest}|proposed") if k in keys]
    actual_years = sorted(int(k.split("|")[0]) for k in keys if k.endswith("|actual"))
    from_keys = [k for k in (f"{newest - 1}|projected",) if k in keys]
    if actual_years:
        from_keys.append(f"{actual_years[-1]}|actual")
    pairs = [(t, f) for t in to_keys for f in from_keys]
    if len(to_keys) == 2:
        pairs.append((to_keys[0], to_keys[1]))  # what the revision changed
    series = {k: Series(budget, k) for k in set(to_keys + from_keys)}
    label = lambda k: f"{k.split('|')[0]} {k.split('|')[1].capitalize()}"

    org_rows = read_csv(gov.path(gov["org"]["codes"])) if (gov.get("org") or {}).get("codes") else []
    org_fund = {r["org_code"]: r["fund"] for r in org_rows}
    codes, units = budget["org"]["codes"], budget["org"]["units"]
    known = budget.get("known_issues", [])

    # Staffing schedules: the newest book's proposed / revised figures, and each earlier book's own-year figure.
    schedules = {}
    for k in to_keys:
        figure = "proposed_revised" if k.endswith("revised") else "proposed"
        path = processed / f"staffing_{newest_book['stem']}.csv"
        if path.exists():
            sc = load_schedule(path, newest, figure, newest_doc, org_fund, codes)
            if sc:
                schedules[k] = sc | {"label": f"{label(k)} position schedule"}
    for k in from_keys:
        y = int(k.split("|")[0])
        book = designated.get(y)
        path = processed / f"staffing_{book['stem']}.csv" if book else None
        if path and path.exists():
            sc = load_schedule(path, y, "proposed", docs.index(book["doc"]), org_fund, codes)
            if sc:
                schedules[k] = sc | {"label": f"{y} budget book's position schedule"}

    shifts = detect_shifts(budget, newest_items, newest_doc, series, aliases) if newest_items else []

    comparisons = {}
    for t, f in pairs:
        cid = f"{t}~{f}"
        ctx = {"id": cid, "from_label": schedules.get(f, {}).get("label", label(f)), "to_label": schedules.get(t, {}).get("label", label(t))}
        comp = {"to": t, "from": f, "same_kind": t.split("|")[1] == f.split("|")[1] or f.split("|")[0] == t.split("|")[0]}
        comp |= compare(budget, series[f], series[t], ctx, gov)
        if t in schedules and f in schedules:
            comp["positions"] = compare_positions(budget, schedules[f], schedules[t], codes, units, known,
                                                  shifts if f.split("|")[0] != t.split("|")[0] else [], ctx)
        comparisons[cid] = comp
    for cid, comp in comparisons.items():
        t, f = comp["to"], comp["from"]
        if comp.get("positions"):
            comp["summary"] = summaries(budget, comp, shifts, codes, units)
        else:
            comp["summary"] = summaries(budget, comp, shifts, codes, units)
    for s in shifts:
        s.setdefault("positions", {})
    return {
        "year": newest,
        "default": f"{to_keys[0]}~{from_keys[0]}" if to_keys and from_keys else None,
        "note": "Indexes: account -> budget.json accounts; d -> budget.json docs; unit -> budget.json org.units; "
                "dept -> org.departments; cat -> categories; by_group key -> bureaus (printed revenue group).",
        "comparisons": comparisons,
        "shifts": shifts,
        "policy": policy_notes(docs),
        "line_notes": line_notes(docs),
    }


def build_positions(budget: dict, processed: Path, designated: dict, newest: int, shifts: list, gov=None) -> dict:
    """web/data/positions.json: compare_positions() for every ordered pair of distinct position schedules.
    Schedules: "<newest>|proposed" and "<newest>|revised" (the newest book's two columns) and "<y>" for each earlier
    designated book's own-year column. A series maps to one (see seriesSchedule() in web/app.js): the newest year's
    figure to its column, any other year's figure to that year's book. Schedules are read leniently: positions under
    org codes the org chart doesn't have are counted in the totals as `unplaced`. `shifts` (changes.json's) apply
    only from an earlier year to the newest; they are copied, so changes.json's own shifts are not touched."""
    docs = budget["docs"]
    org_rows = read_csv(gov.path(gov["org"]["codes"])) if (gov.get("org") or {}).get("codes") else []
    org_fund = {r["org_code"]: r["fund"] for r in org_rows}
    codes, units = budget["org"]["codes"], budget["org"]["units"]
    known = budget.get("known_issues", [])
    scheds = {}
    nb = designated[newest]
    path = processed / f"staffing_{nb['stem']}.csv"
    for m, figure in (("proposed", "proposed"), ("revised", "proposed_revised")):
        sc = load_schedule(path, newest, figure, docs.index(nb["doc"]), org_fund, codes, strict=False) if path.exists() else None
        if sc:
            scheds[f"{newest}|{m}"] = sc | {"label": f"{newest} {m.capitalize()} position schedule", "year": newest}
    for y in sorted(designated, reverse=True):
        if y >= newest:
            continue
        book = designated[y]
        path = processed / f"staffing_{book['stem']}.csv"
        sc = load_schedule(path, y, "proposed", docs.index(book["doc"]), org_fund, codes, strict=False) if path.exists() else None
        if sc:
            scheds[str(y)] = sc | {"label": f"{y} budget book's position schedule", "year": y}
    pairs = {}
    for t, T in scheds.items():
        for f, F in scheds.items():
            if t == f:
                continue
            ctx = {"id": f"{t}~{f}", "from_label": F["label"], "to_label": T["label"], "org_chart": f"{newest} org chart"}
            sh = copy.deepcopy(shifts) if T["year"] == newest and F["year"] < newest else []
            pairs[f"{t}~{f}"] = compare_positions(budget, F, T, codes, units, known, sh, ctx)
    return {
        "note": "schedules: id -> label and doc (budget.json docs). pairs: '<to schedule>~<from schedule>' -> the same "
                "positions block as changes.json comparisons[*].positions.",
        "schedules": {k: {"label": s["label"], "doc": s["doc"]} for k, s in scheds.items()},
        "pairs": pairs,
    }
