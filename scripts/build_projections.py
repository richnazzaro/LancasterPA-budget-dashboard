#!/usr/bin/env python3
"""The Budget Projection page's data: web/<data_path>/projection.json, a five-year model of the primary fund.

This is this site's arithmetic on a government's published figures, never a budget figure. The page shows it as a
model, apart from every printed number, and nothing else on the site reads the file.

The model ("current services, current law"), for each year after the newest budget:

  spending other than debt  = the newest budget's, grown by the forecast price change for the year
                              (mapping/inflation_forecast.csv, one published figure per year); a comparison
                              row grows it at its own CAGR over every budget year the site holds instead
  debt service              = the scenario content/projection.yaml names (mapping/financing_scenario_years.csv); with no
                              scenario, debt stays inside spending and grows with it
  property tax              = the newest budget's real-estate line, grown only by the mean yearly growth of the printed
                              taxable assessed value (mapping/assessed_values.csv), never across a reassessment
  other recurring income    = the newest budget's, grown by its own mean yearly change over every budget year the
                              site holds (its history alone: fees, grants and state payments are set in dollars, not
                              repriced with inflation); its growth after inflation (mapping/inflation.csv) plus the
                              forecast price change is a comparison row
  interest earnings         = held at the newest budget's line; or, with `model.interest_balance`, earned on pooled
                              cash: the fund's share of that cash (an audited balance sheet's operating cash, fund ÷ all)
                              moves with the fund's balance at the start of each year, the rest is held, at the rate the
                              newest budget implies (its interest ÷ (its beginning balance ÷ the share)); the fund's part
                              stops at zero once the balance is gone
  charges from other funds  = budget.json `not_income` kind `charge` (the site counts them as the paid fund's income):
                              the newest budget's, grown by their own mean yearly change over every budget year
  transfers, borrowing and draws (the other `not_income` kinds) = none forward
  shortfall                 = spending + debt - property tax - other income - interest - charges
  rate rise to close it     = shortfall / the projected real-estate line

Inputs: budget.json (the built budget: its series, accounts, not_income and reserve), content/projection.yaml (which
lines are the tax, the interest and the debt service; the scenario; the page's words), the CSVs above and
mapping/tax_rates.csv (the newest rate). Every input figure carries its document and page into the file.

Refuses to write rather than guess: the newest budget's own receipts and expenditures (the reserve chain's printed
lines) must equal the sums the model starts from to the dollar; a year without a forecast, a scenario without a year,
a missing rate or an unknown text slot stops the build.

  python scripts/build_projections.py --gov <id>
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import govconfig  # noqa: E402
from build_projects import doc_path  # noqa: E402

REVENUE = "Revenue"   # the category app.js and the builders read as income (build_county.py / build_school.py REVENUE)
NOT_RECURRING = ("transfer", "draw", "borrowing")   # budget.json `not_income` kinds: never carried forward
CHARGE = "charge"   # a charge between the government's own funds: the paid fund's income (AGENTS.md), carried forward
SLOTS = {"first", "last", "base", "spending", "recurring", "gap", "financing", "charges", "draw", "reserve", "balance",
         "runs_out", "rate", "scenario", "scenario_title", "act1_year", "act1",
         "stage", "r_year", "r_prev", "r_rate", "r_rate_prev", "r_av_now", "r_av_pct", "r_levy", "r_levy_prev",
         "r_growth", "r_av_factor"}
TOLERANCE = 1.0       # dollars: the model's base against the printed totals (rounding of cents only)


class ProjectionError(Exception):
    pass


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return [{k: (v or "").strip() for k, v in r.items()} for r in csv.DictReader(f)]


def _num(s: str) -> float:
    return float(str(s).replace(",", "").replace("$", ""))


def _src(s: str) -> tuple[str, int]:
    """'file.pdf#page=3' -> ('file.pdf', 3)."""
    f, _, p = s.partition("#page=")
    return f, int(p or 1)


def load(gov) -> dict | None:
    """content/projection.yaml, or None when the government has no projection."""
    p = gov.content / "projection.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None


def _cpi_change(gov) -> dict[int, dict]:
    """Annual-average CPI change by year from the monthly index, with how many months each average holds."""
    months: dict[int, list[float]] = {}
    for r in _rows(gov.mapping / "inflation.csv"):
        months.setdefault(int(r["month"][:4]), []).append(float(r["cpi_u"]))
    avg = {y: (sum(v) / len(v), len(v)) for y, v in months.items()}
    return {y: {"pct": avg[y][0] / avg[y - 1][0] - 1, "months": avg[y][1], "months_before": avg[y - 1][1]}
            for y in avg if y - 1 in avg}


def build(gov, data_dir: Path | None = None) -> dict | None:
    cfg = load(gov)
    if cfg is None:
        return None
    where = govconfig.rel(gov.content / "projection.yaml")
    m = cfg["model"]
    B = json.loads(((data_dir or gov.web_data) / "budget.json").read_text(encoding="utf-8"))
    acc, cats, funds, ni = B["accounts"], B["categories"], B["funds"], B.get("not_income") or {}
    fund = gov.primary_fund
    prop_codes, int_codes, debt_codes = set(m["property_tax"]), set(m.get("interest") or []), set(m.get("debt_service") or [])

    # Every text slot must be one the page fills.
    def slots(x):
        if isinstance(x, str):
            return set(re.findall(r"\{(\w+)\}", x))
        if isinstance(x, list):
            return set().union(*map(slots, x)) if x else set()
        if isinstance(x, dict):
            return set().union(*map(slots, x.values())) if x else set()
        return set()
    unknown = slots(cfg["text"]) - SLOTS
    if unknown:
        raise ProjectionError(f"{where}: unknown text slot(s) {sorted(unknown)}; the page fills {sorted(SLOTS)}")

    # The documents the page links: each one content/projection.yaml lists, by its path inside sources/.
    docs, doc_ix = [], {}

    def ref(name: str, page: int) -> dict:
        path = doc_path(gov, name)
        if path not in doc_ix:
            meta = next((v for k, v in (cfg.get("documents") or {}).items() if doc_path(gov, k) == path), None)
            if meta is None:
                raise ProjectionError(f"{where}: a figure cites {name!r}; list it under `documents:` with its title")
            doc_ix[path] = len(docs)
            docs.append({"path": path, "title": meta["title"], "url": meta.get("url"), "note": meta.get("note")})
        return {"d": doc_ix[path], "p": int(page)}

    # The primary fund's budget, by year: property tax, other recurring income, interest, one-time sources, spending, debt.
    hist: dict[int, dict] = {}
    for key, s in B["series"].items():
        y, measure = key.split("|")
        if measure != "budget":
            continue
        r = dict(prop=0.0, other=0.0, interest=0.0, charge=0.0, fin=0.0, spend=0.0, debt=0.0)
        for i, ai in enumerate(s["a"]):
            a, v = acc[ai], s["v"][i]
            if not v or funds[a[2]] != fund:
                continue
            if cats[a[5]] == REVENUE:
                if ni.get(str(ai)) == CHARGE:
                    r["charge"] += v
                elif ni.get(str(ai)) in NOT_RECURRING:
                    r["fin"] += v
                elif a[0] in prop_codes:
                    r["prop"] += v
                elif a[0] in int_codes:
                    r["interest"] += v
                else:
                    r["other"] += v
            else:
                r["spend"] += v
                if a[0] in debt_codes:
                    r["debt"] += v
        hist[int(y)] = r
    hist = dict(sorted(hist.items()))
    base_y = int(B["newest_year"])

    # A line the book the site shows for a past year leaves out, taken from another book that prints it for the same
    # year (content/projection.yaml `history_lines`). Never typed in on trust: the line must be absent from the shown
    # year (or it would count twice) and present, at that value, in that book's processed rows on that page.
    fills = []
    slot_key = {"property_tax": ("prop", prop_codes), "interest": ("interest", int_codes), "other": ("other", None)}
    for h in cfg.get("history_lines") or []:
        y, code, val = int(h["year"]), str(h["account"]), float(h["value"])
        key, codes = slot_key[h["slot"]]
        if codes is not None and code not in codes:
            raise ProjectionError(f"{where}: history_lines {y} {code} is not one of the model's {h['slot']} lines {sorted(codes)}")
        if y not in hist or y == base_y:
            raise ProjectionError(f"{where}: history_lines {y} is not a past budget year in budget.json")
        s = B["series"][f"{y}|budget"]
        if any(acc[ai][0] == code and funds[acc[ai][2]] == fund and v for ai, v in zip(s["a"], s["v"])):
            raise ProjectionError(f"{where}: history_lines {y} {code} is already in the {y} budget; remove the entry")
        src_name = doc_path(gov, h["doc"]).split("/")[-1]
        found = [r for r in _rows(gov.processed / f"budget_long_{Path(src_name).stem}.csv")
                 if r["source_doc"] == src_name and r["fiscal_year"] == str(y)
                 and r["account_code"] == code and r["fund"] == fund and r["source_page"] == str(h["page"])]
        if not any(abs(_num(r["amount"]) - val) <= TOLERANCE for r in found):
            raise ProjectionError(f"{where}: history_lines {y} {code} {val:,.2f} is not printed on {h['doc']} p. {h['page']} "
                                  f"(processed rows there: {[r['amount'] for r in found] or 'none'}); fix the entry, not the check")
        hist[y][key] += val
        bad = set(re.findall(r"\{(\w+)\}", h["note"])) - {"year", "value"}
        if bad:
            raise ProjectionError(f"{where}: history_lines {y} note has unknown slot(s) {sorted(bad)}; it fills year, value")
        fills.append({"y": y, "slot": h["slot"], "v": val, "note": h["note"], "doc": h["doc"], "page": int(h["page"])})
    b = hist[base_y]
    if not b["prop"]:
        raise ProjectionError(f"{where}: no {fund} line {sorted(prop_codes)} in the {base_y} budget")

    # The base year's budget lines behind each figure, as positions in budget.json's series, so the page can list them
    # with their own pages (the "show the work" fold). The groups must add up to the figures the model starts from.
    base_key = f"{base_y}|budget"
    parts = {g: [] for g in ("spend", "debt", "prop", "other", "interest", "charge", "fin")}
    sb = B["series"][base_key]
    for i, (ai, v) in enumerate(zip(sb["a"], sb["v"])):
        a = acc[ai]
        if not v or funds[a[2]] != fund:
            continue
        if cats[a[5]] == REVENUE:
            kind = ni.get(str(ai))
            g = ("charge" if kind == CHARGE else "fin" if kind in NOT_RECURRING else "prop" if a[0] in prop_codes
                 else "interest" if a[0] in int_codes else "other")
        else:
            g = "debt" if a[0] in debt_codes else "spend"
        parts[g].append(i)
    want = {"spend": b["spend"] - b["debt"], "debt": b["debt"], "prop": b["prop"], "other": b["other"],
            "interest": b["interest"], "charge": b["charge"], "fin": b["fin"]}
    for g, idx in parts.items():
        got = sum(sb["v"][i] for i in idx)
        if abs(got - want[g]) > TOLERANCE:
            raise ProjectionError(f"{gov.id}: the {base_y} {g} lines add to {got:,.2f}, not the model's {want[g]:,.2f}")

    # The base must be the government's own printed totals: its reserve chain for the newest year.
    entry = next((e for e in (B.get("reserve") or {}).get("entries") or []
                  if int(e["year"]) == base_y and e.get("measure") == "budget"), None)
    if entry is None:
        raise ProjectionError(f"budget.json has no {base_y} budget entry in its reserve chain to check the base against")
    line = {ln["t"]: ln for ln in entry["lines"]}
    rdoc = B["docs"][entry["doc"]]
    rdoc = rdoc if isinstance(rdoc, str) else rdoc.get("file")

    # Figures the base year's documents print as one line: cite them instead of calling them calculated, and never
    # take the content file's word for the value — the build compares it with the figure it read.
    computed = {"property_tax": b["prop"], "interest": b["interest"], "debt": b["debt"], "financing": b["fin"],
                "charges": b["charge"]}
    printed = {}
    for slot, spec in (cfg.get("base_printed") or {}).items():
        if slot not in computed:
            raise ProjectionError(f"{where}: base_printed has no slot {slot!r}; it fills {sorted(computed)}")
        if abs(float(spec["value"]) - computed[slot]) > TOLERANCE:
            raise ProjectionError(f"{gov.id}: base_printed.{slot} says {float(spec['value']):,.2f} but the {base_y} "
                                  f"budget reads {computed[slot]:,.2f}; fix the figure or its page, not the check")
        printed[slot] = {"v": float(spec["value"]), **ref(spec["doc"], spec["page"])}
    income_all = b["prop"] + b["other"] + b["interest"] + b["charge"] + b["fin"]
    for t, ours in (("revenues", income_all), ("expenditures", -b["spend"])):
        if abs(line[t]["v"] - ours) > TOLERANCE:
            raise ProjectionError(f"{gov.id}: the model's {base_y} {t} {ours:,.2f} do not equal the printed "
                                  f"{line[t]['v']:,.2f} ({rdoc} p. {line[t]['p']}); fix the inputs, not the check")

    # Taxable assessed value: mean yearly growth, never across a reassessment.
    av = [{"y": int(r["year"]), "v": _num(r["assessed_value"]), "reassessment": r["reassessment"] == "yes",
           **ref(r["source_doc"], r["source_page"])} for r in _rows(gov.mapping / "assessed_values.csv")]
    av.sort(key=lambda x: x["y"])
    steps = [(a, c) for a, c in zip(av, av[1:]) if not c["reassessment"]]
    if not steps:
        raise ProjectionError(f"{gov.id}: mapping/assessed_values.csv needs two years on one valuation base")
    g_av = statistics.mean(c["v"] / a["v"] - 1 for a, c in steps)

    # Other recurring income: its mean yearly change over every year the site holds. Its growth after inflation, over
    # the years the CPI covers, is kept for the comparison row.
    cpi = _cpi_change(gov)
    ys = sorted(hist)
    other_rows = []
    for a, c in zip(ys, ys[1:]):
        nom = hist[c]["other"] / hist[a]["other"] - 1
        pi = cpi.get(c)
        other_rows.append({"y": c, "nominal": nom, "cpi": pi["pct"] if pi else None,
                           "cpi_months": pi["months"] if pi else None,
                           "real": (1 + nom) / (1 + pi["pct"]) - 1 if pi else None})
    if not other_rows:
        raise ProjectionError(f"{gov.id}: the projection needs at least two budget years to measure other income's growth")
    used = [r for r in other_rows if r["real"] is not None]
    r_nom = statistics.mean(r["nominal"] for r in other_rows)

    # Charges from the government's other funds: their own mean yearly change over every year both budgets carry them.
    charge_rows = [{"y": c, "nominal": hist[c]["charge"] / hist[a]["charge"] - 1}
                   for a, c in zip(ys, ys[1:]) if hist[a]["charge"] and hist[c]["charge"]]
    if b["charge"] and not charge_rows:
        raise ProjectionError(f"{gov.id}: the {base_y} budget has charges from other funds but no earlier year to grow them from")
    r_chg = statistics.mean(r["nominal"] for r in charge_rows) if b["charge"] else 0.0
    r_real = statistics.mean(r["real"] for r in used) if used else None

    # Spending other than debt: its own CAGR over every budget year the site holds. Only the comparison row uses
    # it; the main line grows spending by the forecast price change.
    nd_hist = [hist[y]["spend"] - hist[y]["debt"] for y in ys]
    g_spend = (nd_hist[-1] / nd_hist[0]) ** (1 / (ys[-1] - ys[0])) - 1 if nd_hist[0] > 0 else None

    # The forecast price change, one published figure per projected year.
    years = list(range(base_y + 1, base_y + 1 + int(m["horizon"])))
    fc = {int(r["year"]): r for r in _rows(gov.mapping / "inflation_forecast.csv")}
    missing = [y for y in years if y not in fc]
    if missing:
        raise ProjectionError(f"{gov.id}: mapping/inflation_forecast.csv has no row for {missing}")
    infl = [{"y": y, "pct": float(fc[y]["cpi_change_pct"]) / 100, "basis": fc[y]["basis"],
             "released": fc[y]["released"], "url": fc[y]["source_url"], "evidence": fc[y]["evidence"]} for y in years]

    # Debt: the named scenario's published totals.
    scen_rows = _rows(gov.mapping / "financing_scenario_years.csv")
    titles = {int(r["scenario"]): r["title"] for r in _rows(gov.mapping / "financing_scenarios.csv")}

    def scenario(n: int) -> dict:
        got = {int(r["year"]): r for r in scen_rows if int(r["scenario"]) == n}
        gap = [y for y in years if y not in got]
        if gap:
            raise ProjectionError(f"{gov.id}: financing_scenario_years.csv has no option {n} figure for {gap}")
        return {"n": n, "title": titles.get(n, ""),
                "years": [{"y": y, "v": _num(got[y]["total_debt_service"]), **ref(got[y]["source_doc"], got[y]["source_page"])}
                          for y in years]}
    debt = None
    if m.get("debt_scenario"):
        if not debt_codes or not b["debt"]:
            raise ProjectionError(f"{where}: a debt scenario needs the budget's debt-service lines (`debt_service:`)")
        debt = {"use": scenario(int(m["debt_scenario"])), "compare": [scenario(int(n)) for n in m.get("compare_scenarios") or []]}

    # The newest rate, from the same tax_rates.csv the tax page reads.
    rate_row = next((r for r in _rows(gov.mapping / "tax_rates.csv")
                     if r["tax"] == "real_estate" and int(r["year"]) == base_y), None)
    if rate_row is None:
        raise ProjectionError(f"{gov.id}: mapping/tax_rates.csv has no real_estate rate for {base_y}")
    rate = {"mills": float(rate_row["rate"]), **ref(*_src(rate_row["source"]))}

    # The newest year is a reassessment year: its rate stands on values the year before's did not, so the page says so
    # rather than letting a projected rate be read against the rate before it.
    reassess = None
    if av[-1]["reassessment"] and bool(m.get("rate_shown")):
        prev = av[-2]
        prev_y = int(prev["y"])
        prev_rate_row = next((r for r in _rows(gov.mapping / "tax_rates.csv")
                              if r["tax"] == "real_estate" and int(r["year"]) == prev_y), None)
        reassess = {"year": base_y, "prev": prev_y, "rate": rate["mills"],
                    "rate_prev": float(prev_rate_row["rate"]) if prev_rate_row else None,
                    "av_now": av[-1]["v"], "av_prev": prev["v"], "av_pct": av[-1]["v"] / prev["v"] - 1,
                    "levy_prev": round(hist[prev_y]["prop"]), "levy": round(b["prop"]),
                    "growth": round(b["prop"] - hist[prev_y]["prop"])}
    used_r = {s for s in slots(cfg["text"]) if s.startswith("r_")}
    if used_r and not reassess:
        raise ProjectionError(f"{where}: the text uses {sorted(used_r)}, but {base_y} is not a reassessment year "
                              "with a rate on the same valuation base")
    if reassess and reassess["rate_prev"] is None:
        raise ProjectionError(f"{gov.id}: the text describes a reassessment, but mapping/tax_rates.csv has no "
                              f"{reassess['prev']} real_estate rate to contrast it with")

    # The newest budget's stage, from budget.json: a proposal the page must say is not adopted yet.
    prop_doc = B.get("proposed") or {}
    stage = "proposed " if prop_doc.get("proposal") is True and int(prop_doc.get("year", -1)) == base_y else ""

    # Interest on pooled cash (model.interest_balance): back-solve the rate from the newest budget, then let the fund's
    # share move with its balance at the start of each projected year.
    ib = m.get("interest_balance")
    ib_out = None
    if ib:
        fc, pc = float(ib["fund_cash"]["value"]), float(ib["pooled_cash"]["value"])
        if not 0 < fc <= pc:
            raise ProjectionError(f"{where}: interest_balance needs 0 < fund_cash <= pooled_cash")
        b0 = (line.get("beginning") or {}).get("v")
        if not b0 or b0 <= 0:
            raise ProjectionError(f"{gov.id}: interest_balance needs a positive {base_y} beginning balance in the reserve chain")
        share = fc / pc
        ib_out = {"share": share, "begin": {"v": b0, **ref(rdoc, line["beginning"]["p"])},
                  "fund_cash": {"v": fc, **ref(ib["fund_cash"]["doc"], ib["fund_cash"]["page"])},
                  "pooled_cash": {"v": pc, **ref(ib["pooled_cash"]["doc"], ib["pooled_cash"]["page"])},
                  "note": ref(ib["note"]["doc"], ib["note"]["page"]),
                  "as_of": ib["as_of"], "rate": b["interest"] * share / b0}

    def run(shift=0.0, other_rule="nominal", interest_rule=None, charges=True, share=None, debt_years=None,
            spend_growth=None):
        interest_rule = interest_rule or ("balance" if ib else "held")
        s = ib_out["share"] if share is None and ib else share
        nd, prop, oth = b["spend"] - b["debt"], b["prop"], b["other"]
        intr, chg = b["interest"], b["charge"] if charges else 0.0
        bal = line["ending"]["v"]
        out = []
        for k, y in enumerate(years):
            pi = infl[k]["pct"] + shift
            nd *= 1 + (pi if spend_growth is None else spend_growth)
            prop *= 1 + g_av
            step = (1 + r_real) * (1 + pi) if other_rule == "real" else (1 + r_nom)
            oth *= step
            if interest_rule == "trend":
                intr *= step
            elif interest_rule == "balance":
                intr = b["interest"] * ((1 - s) + s * max(0.0, bal) / ib_out["begin"]["v"])
            chg *= 1 + r_chg
            d = (debt_years or debt["use"]["years"])[k]["v"] if debt else 0.0
            short = nd + d - prop - oth - intr - chg
            bal -= short
            out.append({"y": y, "inflation": pi, "spending": nd + d, "debt": d, "prop": prop, "other": oth,
                        "interest": intr, "charge": chg, "shortfall": short, "rise": short / prop})
        return out

    proj = run()
    balance = line["ending"]["v"]
    runs_out = None
    for p in proj:
        balance -= p["shortfall"]
        p["balance"] = balance
        if balance < 0 and runs_out is None and line["ending"]["v"] > 0:
            runs_out = p["y"]
        if m.get("rate_shown"):
            p["mills"] = rate["mills"] * (1 + p["rise"])
            p["per_100k"] = rate["mills"] * p["rise"] * 100   # mills x $100,000 / 1,000

    def sens(label, rows):
        return {"label": label, "first": {"shortfall": rows[0]["shortfall"], "rise": rows[0]["rise"]},
                "last": {"shortfall": rows[-1]["shortfall"], "rise": rows[-1]["rise"]}}
    sensitivity = [sens("Inflation 1 point lower each year (spending only)", run(shift=-0.01)),
                   sens("Inflation 1 point higher each year (spending only)", run(shift=0.01)),
                   *([sens(f"Spending keeps its past growth rate ({'+' if g_spend >= 0 else '−'}{abs(g_spend) * 100:.2f}% a year "
                            f"over the {len(ys) - 1} yearly changes from {ys[0]} to {ys[-1]}) instead of the inflation forecast",
                            run(spend_growth=g_spend))] if g_spend is not None else []),
                   *([sens(f"Other income keeps its past gap to prices ({'+' if r_real >= 0 else '−'}{abs(r_real) * 100:.2f}% a year "
                                "after inflation) while prices rise as forecast",
                                run(other_rule="real"))] if used else []),
                   *([sens("Interest held at the budget's amount", run(interest_rule="held")),
                      sens(f"Interest follows the {fund} balance alone (no other funds' cash)", run(share=1.0))]
                     if ib else [sens("Interest earnings grow with other income", run(interest_rule="trend"))]),
                   *([sens("Charges paid by other funds stop after the budget year", run(charges=False))]
                     if b["charge"] else [])]
    if debt:
        for s in debt["compare"]:
            alt = run(debt_years=s["years"])
            sensitivity.append(sens(f"Debt follows option {s['n']} instead", alt))

    rnd = lambda x: round(x)  # noqa: E731  whole dollars on the page
    return {
        "generated_from": {"budget_year": base_y, "fund": fund},
        "nav": cfg.get("nav"), "title": cfg.get("title"),
        "docs": docs, "base_year": base_y, "years": years,
        "base": {"spending": rnd(b["spend"]), "debt": rnd(b["debt"]), "property_tax": rnd(b["prop"]),
                 "other": rnd(b["other"]), "interest": rnd(b["interest"]), "charges": rnd(b["charge"]),
                 "financing": rnd(b["fin"]),
                 "recurring": rnd(b["prop"] + b["other"] + b["interest"] + b["charge"]),
                 "gap": rnd(b["spend"] - b["prop"] - b["other"] - b["interest"] - b["charge"]),
                 "printed": {t: {"v": line[t]["v"], **ref(rdoc, line[t]["p"])} for t in ("revenues", "expenditures", "ending")}
                            | printed,
                 "draw": rnd(-line["surplus"]["v"]) if line["surplus"]["v"] < 0 else 0},
        "history": [{"y": y, **{k: rnd(v) for k, v in r.items()}} for y, r in hist.items()],
        "parts": {"key": base_key, "groups": parts},
        "history_lines": [{"y": f["y"], "slot": f["slot"], "v": rnd(f["v"]), "note": f["note"], **ref(f["doc"], f["page"])}
                          for f in fills],
        "inflation": infl,
        "cpi": {"url": (_rows(gov.mapping / "inflation.csv") or [{}])[0].get("source_url"),
                "series": "CPI-U, U.S. city average, all items (BLS CUUR0000SA0)"},
        "assessed_value": {"years": av, "growth": g_av, "steps": [[a["y"], c["y"]] for a, c in steps]},
        "other_growth": {"years": other_rows, "nominal": r_nom, "n": len(other_rows),
                         "first": other_rows[0]["y"], "last": other_rows[-1]["y"],
                         "real": r_real, "n_real": len(used)},
        "charge_growth": ({"years": charge_rows, "nominal": r_chg, "n": len(charge_rows),
                           "first": charge_rows[0]["y"], "last": charge_rows[-1]["y"]} if b["charge"] else None),
        "interest_balance": ib_out,
        "rate": rate, "rate_shown": bool(m.get("rate_shown")), "act1": m.get("act1"),
        "stage": stage, "reassess": reassess,
        "debt": debt,
        "projection": [{**p, **{k: rnd(p[k]) for k in ("spending", "debt", "prop", "other", "interest", "charge", "shortfall", "balance")}}
                       for p in proj],
        "starting_balance": {"v": line["ending"]["v"], **ref(rdoc, line["ending"]["p"])},
        "runs_out": runs_out,
        "sensitivity": [{**s, "first": {**s["first"], "shortfall": rnd(s["first"]["shortfall"])},
                         "last": {**s["last"], "shortfall": rnd(s["last"]["shortfall"])}} for s in sensitivity],
        "text": cfg["text"],
    }


def write(gov, out_dir: Path) -> dict | None:
    """Write projection.json; a government without content/projection.yaml loses the file and the page."""
    path = out_dir / "projection.json"
    data = build(gov, out_dir)
    if data is None:
        if path.exists():
            path.unlink()
        return None
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return data


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--gov", required=True)
    gov = govconfig.resolve_government(ap.parse_args().gov)
    try:
        d = write(gov, gov.web_data)
    except ProjectionError as e:
        sys.exit(f"projection: {e}")
    if d is None:
        print(f"{gov.id}: no content/projection.yaml, no projection")
        return
    print(f"{gov.id}: base {d['base_year']} gap {d['base']['gap']:,}")
    for p in d["projection"]:
        extra = f" mills {p['mills']:.4f} +${p['per_100k']:.2f}/100k" if "mills" in p else ""
        print(f"  {p['y']} infl {p['inflation']*100:.2f}% spend {p['spending']:>13,} debt {p['debt']:>11,} prop {p['prop']:>13,} "
              f"other {p['other']:>13,} short {p['shortfall']:>12,} rise {p['rise']*100:+.2f}%{extra} bal {p['balance']:>13,}")
    for s in d["sensitivity"]:
        print(f"  [{s['label']}] {s['first']['shortfall']:,} ({s['first']['rise']*100:+.1f}%) .. {s['last']['shortfall']:,} ({s['last']['rise']*100:+.1f}%)")


if __name__ == "__main__":
    main()
