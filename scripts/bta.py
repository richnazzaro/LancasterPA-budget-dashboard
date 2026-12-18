#!/usr/bin/env python3
"""RTKL 26-721 Detail Budget to Actual PDFs -> vault (v2).

Fixes over v1:
- line grouping by vertical overlap (the $ / description glyphs sit on
  slightly different baselines; round(top/3) split single lines)
- per-page column zones derived from each page's own header row anchors
  (layouts differ across PDFs AND within a PDF: Mar @170, Jun @107,
  May/Jul/Aug/Sep/Oct switch from @194 to @159 after p2)
- 7-8 digit org codes (enterprise funds) and the '.00' code-render artifact
- row types: detail / total (bureau) / dept_total / grand_total / rollup,
  plus the bond schedules (separate schema -> separate CSVs)
- hierarchy-aware subtotal checks and the available-column identity
"""
import pdfplumber, os, re, glob, csv, json, sys
from collections import OrderedDict, defaultdict

# Repo port of the vault conversion script (RTKL 26-721, received 2026-12-18): same parsing and
# the same per-page header-anchor column detection; writes the processed CSVs the site build
# reads. The vault record (verbatim text, verification report, bond CSVs) stays in the vault.
# Bond expenditure schedules are a separate later run (owner, 2026-12-18), so they are not
# written here.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import govconfig

_args = sys.argv[1:]
_gov_id = _args[_args.index("--gov") + 1] if "--gov" in _args else (_args[0] if _args else None)
if not _gov_id:
    raise SystemExit("usage: scripts/bta.py --gov <government id>")
GOV = govconfig.resolve_government(_gov_id)
SRC = str(GOV.sources)
OUT = str(GOV.processed)  # the government's own processed_dir (the City's is the flat data/processed)
os.makedirs(OUT, exist_ok=True)

MONTHS = {m: i + 1 for i, m in enumerate(
    ["January", "February", "March", "April", "May", "June",
     "July", "August", "September", "October", "November", "December"])}
MONTH_RE = re.compile(r"(January|February|March|April|May|June|July|August|September|October|November|December)")

ORG_RE = re.compile(r"^\d{6,8}(?:\.0+)?$")  # 6-digit orgs exist: '140000 734000 Postage' (Apr+), a
# source render artifact — kept, flagged, not dropped
OBJ_RE = re.compile(r"^\d{6}(?:\.0+)?$")
ACCT_RE = re.compile(r"^[\d]+(?:-[\dA-Za-z]+)+$")

def clean_code(t):
    return t.split(".")[0]

def clean_money(tokens):
    s = "".join(tokens).replace("$", "").replace(",", "").replace(" ", "")
    if s == "":
        return ""
    if s == "-":
        return "0"
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    try:
        v = float(s)
    except ValueError:
        return None
    return f"{-v:.2f}" if neg else f"{v:.2f}"

def parse_num(s):
    return float(s) if s not in ("", None) else None

def cluster_lines(words):
    """Group words into visual lines by vertical-range overlap (handles
    baseline differences between $, digits and description fonts)."""
    words = sorted(words, key=lambda w: (w["top"], w["x0"]))
    lines = []
    for w in words:
        placed = False
        for L in reversed(lines[-4:]):
            if w["top"] < L["bottom"] - 1.0 and w["bottom"] > L["top"] + 1.0:
                L["words"].append(w)
                L["bottom"] = max(L["bottom"], w["bottom"])
                L["top"] = min(L["top"], w["top"])
                placed = True
                break
        if not placed:
            lines.append({"top": w["top"], "bottom": w["bottom"], "words": [w]})
    lines.sort(key=lambda L: L["top"])
    for L in lines:
        L["words"].sort(key=lambda w: w["x0"])
    return lines

def header_anchors(ws):
    """First-occurrence x0 of each header keyword."""
    keys = [("Org", "org"), ("Object", "obj"), ("Description", "desc"),
            ("2025", "c1"), ("2026", "c2"), ("YTD", "c3"),
            ("Encumbrance", "c4"), ("Available", "c5"), ("%", "c6")]
    a = {}
    for w in ws:
        for kw, name in keys:
            if w["text"] == kw and name not in a:
                a[name] = w["x0"]
    return a

def bond_anchors(ws):
    keys = [("Account", "acct"), ("Description", "desc"), ("Amended", "amend"),
            ("Expended", "exp"), ("Available", "avail"), ("%", "pct")]
    a = {}
    for w in ws:
        for kw, name in keys:
            if w["text"] == kw and name not in a:
                a[name] = w["x0"]
    return a

def op_zones(a):
    """Column x-boundaries from header anchors, calibrated on the template
    (Jan: org=194 obj=224 desc=273 c1=336 c2=384 c3=435 c4=481 c5=528 c6=590).
    Verified against the four observed geometries (Jan/Apr, Mar, Jun, May-p3)."""
    return dict(
        org_end=a["obj"] - 8,
        desc_start=a["obj"] + 20,
        b1=a["c1"] - 14, b2=a["c2"] - 9, b3=a["c3"] - 11,
        b4=a["c4"] - 8, b5=a["c5"] - 7, b6=a["c6"] - 8,
    )

def bond_zones(a):
    return dict(
        b_amend=a["amend"] - 10,
        b_exp=a["exp"] - 9,
        b_avail=a["avail"] - 9,
        b_pct=a["pct"] - 8,
    )

def op_col(x0, z):
    if x0 >= z["b6"]:
        return "c6"
    if x0 >= z["b5"]:
        return "c5"
    if x0 >= z["b4"]:
        return "c4"
    if x0 >= z["b3"]:
        return "c3"
    if x0 >= z["b2"]:
        return "c2"
    if x0 >= z["b1"]:
        return "c1"
    return None

results = OrderedDict()
all_op_rows = []
all_bond_rows = []
anomalies = []
identity_viol = []
rollups = defaultdict(list)     # month -> [(page, ytd_value, label)]
neg_enc = defaultdict(list)     # month -> [(org, obj, enc_value)]
sign_flip = []          # (month, section-kind) counters for available sign
subtotal_checks = []    # (ok, month, page, kind, label, col, printed, computed)
static2025 = defaultdict(dict)   # (org,obj) -> {month: value}
static2026 = defaultdict(dict)
pdf_meta = {}

def note_anom(month_file, page, msg):
    anomalies.append((month_file, page, msg))

for path in sorted(glob.glob(os.path.join(SRC, "Detail Budget to Actual*.pdf")),
                   key=lambda p: MONTHS.get(MONTH_RE.search(os.path.basename(p)).group(1), 99)):
    base = os.path.basename(path)
    month_name = None
    report_title = None
    txt_parts = []
    op_rows = []
    bond_rows = []
    sections_seen = []
    cur_section = None
    cur_bond_section = None
    zones = None
    bond_z = None
    is_bond_page = False
    last_row = None
    # hierarchy accumulators
    det_acc = None        # details since last total/dept_total/grand_total
    bur_acc = None        # bureau totals since last dept_total/grand_total
    dept_in_section = []  # dept totals in current section
    gt_sum_bur = None     # bureau totals since last grand_total
    gt_sum_dept = None    # dept totals since last grand_total
    stats = defaultdict(int)

    # PDF metadata (producer / dates) for provenance
    with open(path, "rb") as f:
        head = f.read(4096)
    m = re.search(rb"/Producer\s*\((.*?)\)", head)
    producer = m.group(1).decode("latin-1") if m else "?"
    m = re.search(rb"/CreationDate\s*\(D:(\d{8})", head)
    created = m.group(1).decode() if m else "?"

    with pdfplumber.open(path) as pdf:
        npages = len(pdf.pages)
        for pi, page in enumerate(pdf.pages, 1):
            words = page.extract_words()
            txt = page.extract_text() or ""
            txt_parts.append(f"===== PAGE {pi} =====\n{txt}\n")
            for L in cluster_lines(words):
                ws = L["words"]
                if not ws:
                    continue
                text = " ".join(w["text"] for w in ws).strip()
                first_x = ws[0]["x0"]
                first_t = ws[0]["text"]

                # -- page title
                if "Detail Budget to Actual Report" in text:
                    report_title = text
                    mm = re.search(r"- (\w+) (\d{4})$", text)
                    if mm:
                        month_name = f"{mm.group(2)}-{MONTHS[mm.group(1)]:02d}"
                    stats["skipped"] += 1
                    continue

                # -- operating column header
                if "Org" in [w["text"] for w in ws[:4]] and "Encumbrance" in [w["text"] for w in ws]:
                    a = header_anchors(ws)
                    missing = [k for k in ("org", "obj", "desc", "c1", "c2", "c3", "c4", "c5", "c6") if k not in a]
                    if missing:
                        note_anom(base, pi, f"operating header missing anchors {missing}")
                    else:
                        zones = op_zones(a)
                        is_bond_page = False
                    stats["skipped"] += 1
                    last_row = None
                    continue

                # -- bond column header
                if ws[0]["text"] == "Account" and len(ws) > 1 and ws[1]["text"] == "No.":
                    a = bond_anchors(ws)
                    missing = [k for k in ("acct", "desc", "amend", "exp", "avail", "pct") if k not in a]
                    if missing:
                        note_anom(base, pi, f"bond header missing anchors {missing}")
                    else:
                        bond_z = bond_zones(a)
                        is_bond_page = True
                    stats["skipped"] += 1
                    last_row = None
                    continue

                # -- bond section header (e.g. '2016A Bond - General Fund')
                if re.match(r"^\d{4}[A-Z]? Bond - ", text) and "$" not in [w["text"] for w in ws]:
                    cur_bond_section = text
                    if text not in sections_seen:
                        sections_seen.append(text)
                    stats["bond_section"] += 1
                    last_row = None
                    continue

                # -- operating section header
                stripped = text.strip()
                if (stripped.endswith(" Revenue") or stripped.endswith(" Expense")) \
                        and not re.search(r"[\d]", stripped) \
                        and len(stripped.split()) <= 5 \
                        and not stripped.startswith(("Total", "Grand", "Department", "Rollup", "Subtotal")):
                    if stripped == cur_section:
                        # the same section header repeats at the top of every
                        # continuation page — keep the accumulators
                        last_row = None
                        continue
                    cur_section = stripped
                    if stripped not in sections_seen:
                        sections_seen.append(stripped)
                    stats["section"] += 1
                    # a new section resets the hierarchy accumulators
                    det_acc = bur_acc = None
                    dept_in_section = []
                    gt_sum_bur = gt_sum_dept = None
                    last_row = None
                    continue

                # ================= BOND pages =================
                if is_bond_page and bond_z:
                    money_words = [w for w in ws if w["x0"] >= bond_z["b_amend"]]
                    label_words = [w for w in ws if w["x0"] < bond_z["b_amend"]]
                    label = " ".join(w["text"] for w in label_words).strip()
                    cols = defaultdict(list)
                    for w in money_words:
                        x = w["x0"]
                        if x >= bond_z["b_pct"]:
                            cols["pct"].append(w["text"])
                        elif x >= bond_z["b_avail"]:
                            cols["avail"].append(w["text"])
                        elif x >= bond_z["b_exp"]:
                            cols["exp"].append(w["text"])
                        else:
                            cols["amend"].append(w["text"])
                    vals = {}
                    bad = False
                    for c in ("amend", "exp", "avail"):
                        v = clean_money(cols[c]) if cols[c] else ""
                        if v is None:
                            bad = True
                            note_anom(base, pi, f"bond unparseable {c}: {' '.join(cols[c])!r} ({label[:50]})")
                        vals[c] = v
                    pct = ""
                    if cols["pct"]:
                        p = "".join(cols["pct"]).replace("%", "").replace(" ", "")
                        try:
                            pct = f"{float(p):.2f}"
                        except ValueError:
                            bad = True
                            note_anom(base, pi, f"bond unparseable pct: {' '.join(cols['pct'])!r} ({label[:50]})")
                    if label.startswith("Total "):
                        row_type = "bond_total"
                    elif label.startswith("Subtotal "):
                        row_type = "bond_subtotal"
                    elif ACCT_RE.match(first_t):
                        row_type = "bond_detail"
                    elif not money_words:
                        row_type = "bond_category"
                    else:
                        row_type = "bond_detail"  # e.g. 'Capitalized Interest' with amounts, no account no
                    acct = first_t if (row_type == "bond_detail" and ACCT_RE.match(first_t)) else ""
                    desc_words = [w["text"] for w in label_words if not ACCT_RE.match(w["text"]) or w is not ws[0]]
                    if acct:
                        desc_words = [w["text"] for w in label_words[1:]] if ws[0]["text"] == acct else [w["text"] for w in label_words]
                    desc = " ".join(desc_words).strip()
                    if row_type == "bond_total":
                        desc = label
                    elif row_type == "bond_subtotal":
                        desc = label
                    row = dict(page=pi, bond_section=cur_bond_section, row_type=row_type,
                               acct=acct, desc=desc, amend=vals["amend"], exp=vals["exp"],
                               avail=vals["avail"], pct=pct)
                    bond_rows.append(row)
                    stats[row_type] += 1
                    if bad:
                        stats["bond_bad"] += 1
                    last_row = row
                    continue

                # ================= OPERATING pages =================
                if zones is None:
                    note_anom(base, pi, f"no header zones yet; line: {text[:60]!r}")
                    stats["skipped"] += 1
                    continue

                # detail row?
                if ORG_RE.match(first_t) and len(ws) > 1 and OBJ_RE.match(ws[1]["text"]):
                    org, obj = clean_code(first_t), clean_code(ws[1]["text"])
                    if first_t != org or ws[1]["text"] != obj:
                        note_anom(base, pi, f"code render artifact: {first_t!r} {ws[1]['text']!r} -> {org}/{obj}")
                    cols = defaultdict(list)
                    desc_words = []
                    stray = []
                    for w in ws[2:]:
                        x = w["x0"]
                        if x < zones["desc_start"]:
                            stray.append(w["text"])
                        elif x < zones["b1"]:
                            desc_words.append(w["text"])
                        else:
                            c = op_col(x, zones)
                            if c:
                                cols[c].append(w["text"])
                            else:
                                stray.append(w["text"])
                    if stray:
                        note_anom(base, pi, f"stray tokens on detail row: {stray} (org {org} obj {obj})")
                    desc = " ".join(desc_words)
                    vals = {}
                    bad = False
                    for c in ("c1", "c2", "c3", "c4", "c5"):
                        v = clean_money(cols[c]) if cols[c] else ""
                        if v is None:
                            bad = True
                            note_anom(base, pi, f"unparseable {c}: {' '.join(cols[c])!r} (org {org} obj {obj}: {desc})")
                        vals[c] = v
                    pct = ""
                    if cols["c6"]:
                        p = "".join(cols["c6"]).replace("%", "").replace(" ", "")
                        try:
                            pct = f"{float(p):.2f}"
                        except ValueError:
                            bad = True
                            note_anom(base, pi, f"unparseable pct: {' '.join(cols['c6'])!r} (org {org} obj {obj})")
                    row = dict(page=pi, section=cur_section, row_type="detail", org=org, obj=obj,
                               desc=desc, c1=vals["c1"], c2=vals["c2"], c3=vals["c3"],
                               c4=vals["c4"], c5=vals["c5"], pct=pct)
                    op_rows.append(row)
                    stats["detail"] += 1
                    if bad:
                        stats["detail_bad"] += 1
                    # accumulators
                    if det_acc is None:
                        det_acc = {c: 0.0 for c in ("c1", "c2", "c3", "c4", "c5")}
                    for c in ("c1", "c2", "c3", "c4", "c5"):
                        det_acc[c] += parse_num(vals[c]) or 0.0
                    # identity: avail = budget - ytd - enc
                    b, y, e, av = (parse_num(vals[c]) for c in ("c2", "c3", "c4", "c5"))
                    if av is not None:
                        rhs = (b or 0) - (y or 0) - (e or 0)
                        if abs(av - rhs) > 0.011:
                            identity_viol.append((month_name, pi, org, obj, desc[:40], b, y, e, av, round(av - rhs, 2)))
                            if av < 0 and rhs > 0 and abs(av + rhs) < 0.011:
                                sign_flip.append((month_name, "flipped"))
                    ev = parse_num(vals["c4"])
                    if ev is not None and ev < 0:
                        neg_enc[month_name].append((org, obj, ev))
                    static2025[(org, obj)][month_name] = vals["c1"]
                    static2026[(org, obj)][month_name] = vals["c2"]
                    last_row = row
                    continue

                # label rows
                label_words = [w["text"] for w in ws if w["x0"] < zones["b1"]]
                label = " ".join(label_words).strip()
                money_words = [w for w in ws if w["x0"] >= zones["b1"]]

                if label.startswith("Grand Total"):
                    row_type = "grand_total"
                elif label.startswith("Department Total"):
                    row_type = "dept_total"
                elif label.startswith("Total -") or label == "Total -":
                    row_type = "total"
                elif label.startswith("Rollup -"):
                    row_type = "rollup"
                else:
                    row_type = None

                if row_type:
                    cols = defaultdict(list)
                    for w in money_words:
                        c = op_col(w["x0"], zones)
                        if c:
                            cols[c].append(w["text"])
                    vals = {}
                    for c in ("c1", "c2", "c3", "c4", "c5"):
                        vals[c] = clean_money(cols[c]) if cols[c] else ""
                    pct = ""
                    if cols["c6"]:
                        p = "".join(cols["c6"]).replace("%", "").replace(" ", "")
                        try:
                            pct = f"{float(p):.2f}"
                        except ValueError:
                            note_anom(base, pi, f"unparseable pct on {row_type}: {' '.join(cols['c6'])!r}")
                    row = dict(page=pi, section=cur_section, row_type=row_type, org="", obj="",
                               desc=label, c1=vals["c1"], c2=vals["c2"], c3=vals["c3"],
                               c4=vals["c4"], c5=vals["c5"], pct=pct)
                    op_rows.append(row)
                    stats[row_type] += 1

                    def cmp_row(printed, computed, kind):
                        if printed is None:
                            return
                        gap = printed - computed
                        ok = abs(gap) <= 0.02
                        subtotal_checks.append((ok, month_name, pi, kind, label, printed, round(computed, 2), round(gap, 2)))

                    if row_type == "total":
                        if label == "Total -":
                            note_anom(base, pi, f"bare 'Total -' line (label/amounts may be split at a page break): {text[:80]!r}")
                        if det_acc:
                            for c, name in (("c1", "2025"), ("c2", "budget"), ("c3", "ytd"), ("c4", "enc"), ("c5", "avail")):
                                pv = parse_num(vals[c])
                                if pv is not None:
                                    cmp_row(pv, det_acc[c], f"total[{name}]")
                        if bur_acc is None:
                            bur_acc = {c: 0.0 for c in ("c1", "c2", "c3", "c4", "c5")}
                        for c in ("c1", "c2", "c3", "c4", "c5"):
                            pv = parse_num(vals[c])
                            if pv is not None:
                                bur_acc[c] += pv
                        det_acc = {c: 0.0 for c in ("c1", "c2", "c3", "c4", "c5")}
                    elif row_type == "dept_total":
                        for c, name in (("c1", "2025"), ("c2", "budget"), ("c3", "ytd"), ("c4", "enc"), ("c5", "avail")):
                            pv = parse_num(vals[c])
                            if pv is not None and bur_acc:
                                cmp_row(pv, bur_acc[c], f"dept[{name}]")
                        dept_in_section.append(vals)
                        if bur_acc is None:
                            bur_acc = {c: 0.0 for c in ("c1", "c2", "c3", "c4", "c5")}
                        for c in ("c1", "c2", "c3", "c4", "c5"):
                            pv = parse_num(vals[c])
                            if pv is not None:
                                bur_acc[c] += pv
                        det_acc = {c: 0.0 for c in ("c1", "c2", "c3", "c4", "c5")}
                        bur_acc = {c: 0.0 for c in ("c1", "c2", "c3", "c4", "c5")}
                    elif row_type == "grand_total":
                        # compare against dept totals if the section has any, else bureau totals
                        ref = None
                        ref_kind = None
                        if dept_in_section:
                            ref = {c: sum(parse_num(v[c]) or 0.0 for v in dept_in_section) for c in ("c1", "c2", "c3", "c4", "c5")}
                            ref_kind = "sum of dept totals"
                        elif bur_acc:
                            ref = dict(bur_acc)
                            ref_kind = "sum of bureau totals"
                        if ref:
                            for c, name in (("c1", "2025"), ("c2", "budget"), ("c3", "ytd"), ("c4", "enc"), ("c5", "avail")):
                                pv = parse_num(vals[c])
                                if pv is not None:
                                    cmp_row(pv, ref[c], f"grand[{name} vs {ref_kind}]")
                        dept_in_section = []
                        det_acc = bur_acc = None
                    elif row_type == "rollup":
                        rv = parse_num(vals["c3"])
                        if rv is not None:
                            rollups[month_name].append((pi, rv, label))
                    last_row = row
                    continue

                # description continuation
                desc_x = ws[0]["x0"]
                if last_row is not None and last_row["row_type"] == "detail" \
                        and zones["desc_start"] - 4 <= desc_x < zones["b1"] \
                        and not re.search(r"[\d]", text):
                    last_row["desc"] = (last_row["desc"] + " " + text).strip()
                    stats["cont"] += 1
                    continue

                note_anom(base, pi, f"unclassified line: {text[:90]!r} @x0={int(desc_x)}")
                stats["unclassified"] += 1

        # ---- write this PDF's outputs (the vault record keeps the verbatim text)
        def write_csv(rows, path, header):
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(header)
                for r in rows:
                    w.writerow(r)

        # source_doc: the report each row was read from, as a path inside the government's
        # sources/ folder (the debt-schedule pattern: every row names its document).
        op_header = ["report_month", "page", "section", "row_type", "org_code", "object_code",
                     "description", "actual_2025", "budget_2026", "ytd_actual", "encumbrance",
                     "available_2026", "pct_used", "source_doc"]
        write_csv([[month_name, r["page"], r["section"], r["row_type"], r["org"], r["obj"], r["desc"],
                    r["c1"], r["c2"], r["c3"], r["c4"], r["c5"], r["pct"], base] for r in op_rows],
                  os.path.join(OUT, f"bta-{month_name}.csv"), op_header)
        # Bond expenditure schedules: parsed above, not written (separate later run, owner 2026-12-18).

        all_op_rows.extend([[month_name, r["page"], r["section"], r["row_type"], r["org"], r["obj"], r["desc"],
                             r["c1"], r["c2"], r["c3"], r["c4"], r["c5"], r["pct"]] for r in op_rows])
        all_bond_rows.extend([[month_name, r["page"], r["bond_section"], r["row_type"], r["acct"], r["desc"],
                               r["amend"], r["exp"], r["avail"], r["pct"]] for r in bond_rows])
        results[month_name] = dict(file=base, pages=npages, stats=dict(stats),
                                   sections=sections_seen, op=len(op_rows), bond=len(bond_rows),
                                   producer=producer, created=created)
        print(f"{month_name}: {npages}p op={len(op_rows)} bond={len(bond_rows)} "
              f"detail={stats['detail']} total={stats['total']} dept={stats['dept_total']} "
              f"grand={stats['grand_total']} rollup={stats['rollup']} bond_det={stats['bond_detail']} "
              f"unclassified={stats['unclassified']} anomalies={sum(1 for a in anomalies if a[0]==base)}")

# ---- summary (the vault record keeps the combined CSVs and the verification report)
print(f"months: {sorted(results)} | operating rows: {sum(r['op'] for r in results.values())}")
