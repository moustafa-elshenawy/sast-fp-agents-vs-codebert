"""Regenerate every table of Sections III and IV from saved results, so no number is typed by hand.

Recomputed from per-case files: agent counts, CodeBERT per-category AUC and the three threshold protocols,
gradient-boosting / hybrid counts, paired bootstrap (same resamples as hybrid_eval.py), stress test, training time.
Parsed from the saved text outputs of the other scripts: logistic-regression and gradient-boosting baselines
(baselines.py), pilot routing (pilot_routing.py), marker audit (marker_audit.py), failure audit (failure_audit.py).
A "REPRODUCTION CHECK" block compares recomputed numbers with the values logged earlier in docs/log.md.

Threshold protocols for CodeBERT arms (aim: keep 77.75% of TPs, the agent's retention in the base paper):
  P1  planned     threshold from the 10% validation slice of the training side.
  P2  post-hoc    threshold from the TEST scores of the other ten folds (scores of categories the scoring model
                  never saw; those ten models did see the held-out category's labels: approximate nesting).
  ORACLE          one threshold on the pooled test scores of all 11 folds (reference only, not deployable).

Usage:
  python3 scripts/make_tables.py --csv ~/sifting-noise/work/dataset.csv --runs ~/sifting-noise/work/runs \
      --agent ~/sifting-noise/work/agent_verdicts.csv --hybrid ~/sifting-noise/work/hybrid_scores.csv \
      --hybrid-nm ~/sifting-noise/work/hybrid_scores_nomarkers.csv --baselines-dir ~/sifting-noise/work/baselines \
      --out ~/sifting-noise/work/tables_generated.md
"""
import argparse, glob, json, os, re
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True)
ap.add_argument("--runs", required=True)
ap.add_argument("--agent", required=True)
ap.add_argument("--hybrid", required=True, help="hybrid_scores.csv")
ap.add_argument("--hybrid-nm", required=True, help="hybrid_scores_nomarkers.csv")
ap.add_argument("--baselines-dir", required=True)
ap.add_argument("--shortcut", default="baselines_gb_2026-12-01.txt")
ap.add_argument("--valthr", default="baselines_valthr_2026-12-01.txt")
ap.add_argument("--pilot", default="pilot_routing_2026-12-05.txt")
ap.add_argument("--pilot-nm", default="pilot_routing_nomarkers_2026-12-06.txt")
ap.add_argument("--markers", default="marker_audit_2026-12-05.txt")
ap.add_argument("--audit", default="failure_audit_2026-12-06.txt")
ap.add_argument("--hybrid-nm-text", default="hybrid_eval_nomarkers_2026-12-06.txt")
ap.add_argument("--hybrid-text", default="hybrid_eval_v2_2026-12-05.txt")
ap.add_argument("--cost", default="agent_cost_2026-12-06.txt")
ap.add_argument("--out", default=None)
ap.add_argument("--keep-tp", type=float, default=0.7775)
ap.add_argument("--boot", type=int, default=2000)
a = ap.parse_args()

OUT = []


def emit(s=""):
    OUT.append(s)
    print(s)


def n_(x):
    return f"{int(x):,}"


def pct(k, n, d=1):
    return f"{100 * k / n:.{d}f}%"


def cell(k, n):
    return f"{pct(k, n)} ({n_(k)}/{n_(n)})"


def md(title, header, rows, note=None):
    emit(f"### {title}")
    emit()
    emit("| " + " | ".join(header) + " |")
    emit("|" + "|".join("---" for _ in header) + "|")
    for r in rows:
        emit("| " + " | ".join(str(x) for x in r) + " |")
    if note:
        emit()
        emit(note)
    emit()


def read(name):
    return open(os.path.join(a.baselines_dir, name)).read()


# ------------------------------------------------------------------ data
ds = pd.read_csv(a.csv, keep_default_na=False)
ds = ds[ds["has_code"].astype(str).str.lower() == "true"]
ag = pd.read_csv(a.agent)
o = pd.read_csv(a.hybrid)
onm = pd.read_csv(a.hybrid_nm)
assert list(o["case_id"]) == list(onm["case_id"]), "the two hybrid files must have the same case order"
cats = sorted(o["category"].unique())
ids = o["case_id"].values
y = o["y"].values
cat = o["category"].values
NP, NN = int((y == 1).sum()), int((y == 0).sum())
ag_i = ag.set_index("case_id").loc[ids]
assert ((ag_i["verdict"] == "TP").astype(int).values == o["agent"].values).all(), "agent column disagrees with verdicts"
agent_dec = o["agent"].values.astype(int)


def counts(dec, mask=None):
    m = np.ones(len(y), bool) if mask is None else mask
    dec = np.asarray(dec).astype(int)
    return (int(dec[m & (y == 1)].sum()), int((m & (y == 1)).sum()), int(dec[m & (y == 0)].sum()), int((m & (y == 0)).sum()))


def thr_q(scores, yy):
    return np.quantile(scores[yy == 1], 1 - a.keep_tp)


# CodeBERT arms
CB = {}
for inp in ("both", "code", "alert"):
    files = sorted(glob.glob(os.path.join(a.runs, f"preds_{inp}_loco_*.csv")))
    assert len(files) == 11, f"{inp}: {len(files)} runs"
    d = pd.concat([pd.read_csv(f).assign(run=os.path.basename(f)[len(f"preds_{inp}_loco_"):-4]) for f in files],
                  ignore_index=True)
    d["y"] = (d["label"] == "TP").astype(int)
    t = d[d["role"] == "test"].set_index("case_id").loc[ids]
    assert (t["y"].values == y).all() and (t["run"].values == cat).all() and (t["category"].values == cat).all()
    s = t["score"].values
    dec = {k: np.zeros(len(y), int) for k in ("P1", "P2", "ORACLE")}
    dec["ORACLE"] = (s >= thr_q(s, y)).astype(int)          # one threshold on the pooled test scores
    for c in cats:
        m = cat == c
        v = d[(d["role"] == "val") & (d["run"] == c)]
        dec["P1"][m] = s[m] >= thr_q(v["score"].values, v["y"].values)
        dec["P2"][m] = s[m] >= thr_q(s[~m], y[~m])
    auc = {c: roc_auc_score(y[cat == c], s[cat == c]) for c in cats}
    acc = float(((s >= 0.5).astype(int) == y).mean())
    secs = [json.load(open(f))["train_secs"] for f in sorted(glob.glob(os.path.join(a.runs, f"info_{inp}_loco_*.json")))]
    CB[inp] = {"score": s, "dec": dec, "auc": auc, "acc": acc, "secs": secs}

# baselines.py text (logistic regression and gradient boosting)
FEATS = ["tools", "tools+lengths", "alert text", "code window", "alert + code", "gb features"]
short = {"A": {}, "B": {}}
sec = None
for line in read(a.shortcut).splitlines():
    if line.startswith("A)"):
        sec = "A"
    elif line.startswith("B)"):
        sec = "B"
    m = re.match(r"^(tools\+lengths|tools|alert text|code window|alert \+ code|gb features)\s+(\d\.\d{3})\s+(\d\.\d{3})\s+(\d\.\d{3})\s*$", line)
    if m and sec:
        short[sec][m.group(1)] = tuple(float(m.group(i)) for i in (2, 3, 4))
assert all(len(short[k]) == 6 for k in "AB"), short

valC, valsum = {}, {}
block, in_c = None, False
for line in read(a.valthr).splitlines():
    if line.startswith("C)"):
        in_c = True
    if not in_c:
        continue
    st = line.strip()
    if st in FEATS:
        block = st
        continue
    m = re.match(r"^\s+(\w+)\s+(\d+)\s+(\d\.\d{3})\s+(\d\.\d{3})\s+(\d\.\d{3})\s+(\d\.\d{3})\s*$", line)
    if m and block:
        valC.setdefault(block, {})[m.group(1)] = dict(n=int(m.group(2)), auc=float(m.group(3)), orc=float(m.group(4)))
    m = re.match(r"^\s+(tools\+lengths|tools|alert text|code window|alert \+ code|gb features)\s+(\d\.\d{3})\s+(\d\.\d{3}) \(\s*(\d+)/(\d+)\)\s+(\d\.\d{3}) \(\s*(\d+)/(\d+)\)", line)
    if m:
        valsum[m.group(1)] = dict(mauc=float(m.group(2)), kept=int(m.group(4)), tp=int(m.group(5)),
                                  passed=int(m.group(7)), fp=int(m.group(8)))
assert set(valsum) == set(FEATS) and set(valC) >= {"alert + code", "gb features"}, (valsum.keys(), valC.keys())

# ------------------------------------------------------------------ bootstrap (same draws as hybrid_eval.py)
rng = np.random.RandomState(0)
idx = rng.randint(0, len(y), size=(a.boot, len(y)))
yb = y[idx]
ntp_b, nfp_b = (yb == 1).sum(1), (yb == 0).sum(1)


def rates(dec):
    d = np.asarray(dec)[idx]
    return (d * (yb == 1)).sum(1) / ntp_b, (d * (yb == 0)).sum(1) / nfp_b


b_tp, b_fp = rates(agent_dec)


def delta(dec):
    tp, fp = rates(dec)
    dt, df_ = (tp - b_tp) * 100, (fp - b_fp) * 100
    f = lambda x: f"{x.mean():+.1f} [{np.percentile(x, 2.5):+.1f}, {np.percentile(x, 97.5):+.1f}]"
    return f(dt), f(df_)


# ------------------------------------------------------------------ REPRODUCTION CHECK
emit("## REPRODUCTION CHECK (recomputed here vs values logged earlier in docs/log.md)")
emit()
logged = {("both", "P1"): (526, 215), ("code", "P1"): (799, 698), ("alert", "P1"): (512, 176),
          ("both", "P2"): (1051, 678), ("code", "P2"): (1101, 833), ("alert", "P2"): (989, 507)}
ok_all = True
for (inp, pr), (kt, fq) in logged.items():
    r = counts(CB[inp]["dec"][pr])
    ok = (r[0], r[2]) == (kt, fq)
    ok_all &= ok
    emit(f"- CodeBERT {inp} {pr}: kept {r[0]}, passed {r[2]}; logged {kt}, {fq}: {'OK' if ok else 'MISMATCH'}")
for name, col, want in (("hybrid T77", "hybrid_t77", ("-5.2 [-6.6, -3.8]", "-4.2 [-5.4, -3.2]")),
                        ("hybrid TAG", "hybrid_tag", ("-3.0 [-4.8, -1.4]", "-2.3 [-3.3, -1.4]")),
                        ("model T77", "model_t77", ("+0.8 [-2.2, +3.8]", "+2.0 [+0.2, +3.8]")),
                        ("model TAG", "model_tag", ("-2.7 [-5.8, +0.5]", "+1.9 [+0.0, +3.6]"))):
    got = delta(o[col].values)
    ok = got == want
    ok_all &= ok
    emit(f"- paired bootstrap {name}: {got[0]} / {got[1]}; logged {want[0]} / {want[1]}: {'OK' if ok else 'MISMATCH'}")
r = counts(agent_dec)
ok = (r[0], r[1], r[2], r[3]) == (1097, 1411, 83, 1303)
ok_all &= ok
emit(f"- agent: {r[0]}/{r[1]} kept, {r[2]}/{r[3]} passed: {'OK' if ok else 'MISMATCH'}")
gb_auc = {c: roc_auc_score(y[cat == c], o["gb"].values[cat == c]) for c in cats}
dev = max(abs(gb_auc[c] - valC["gb features"][c]["auc"]) for c in cats)
ok = dev < 0.0006
ok_all &= ok
emit(f"- gradient-boosting AUC per category, hybrid_eval vs baselines.py: max difference {dev:.4f}: {'OK' if ok else 'MISMATCH'}")
emit(f"- **overall: {'ALL CHECKS PASSED' if ok_all else 'SOME CHECKS FAILED, DO NOT USE THE TABLES'}**")
emit()

# ------------------------------------------------------------------ Table III
rows = []
for c in cats:
    g = ds[ds["category"] == c]
    rows.append([c, g["cwe"].iloc[0], int((g["label"] == "FP").sum()), int((g["label"] == "TP").sum()), len(g)])
rows.append(["**Total**", "", f"**{n_(NN)}**", f"**{n_(NP)}**", f"**{n_(NN + NP)}**"])
md("T_cases: usable cases by category (Table III of Section III)", ["Category", "CWE", "FP", "TP", "Total"], rows)

# ------------------------------------------------------------------ agent per category
rows = []
for c in cats:
    r = counts(agent_dec, cat == c)
    rows.append([c, cell(r[2], r[3]), cell(r[0], r[1])])
r = counts(agent_dec)
rows.append(["**All**", f"**{cell(r[2], r[3])}**", f"**{cell(r[0], r[1])}**"])
md("T_agent: released agent verdicts by category (SWE-agent + Claude Sonnet 4)",
   ["Category", "FPs passed (FP cases called TP)", "TPs kept (TP cases called TP)"], rows,
   "FP denominators are the 1,303 alerted FP cases; the base paper reports 83 of 1,325 = 6.3% over all non-vulnerable cases.")

# ------------------------------------------------------------------ shortcut baselines
rows = []
names = {"tools": "Tools", "tools+lengths": "Tools + lengths", "alert text": "Alert text", "code window": "Code window",
         "alert + code": "Alert + code (logistic regression)", "gb features": "Gradient boosting"}
for f in FEATS:
    A, B = short["A"][f], short["B"][f]
    rows.append([names[f], f"{A[0]:.3f}", f"{100 * A[2]:.1f}%", f"{B[0]:.3f}", f"{100 * B[2]:.1f}%"])
md("T_shortcut: shortcut baselines, random 5-fold vs leave-one-category-out",
   ["Features", "Random AUC", "Random FPs passed", "LOCO AUC", "LOCO FPs passed"], rows,
   "FPs passed is measured where 77.8% of TPs are kept, with the threshold set on the pooled test scores (optimistic). "
   "AUC is pooled over folds. Models are trained on the whole training side (no validation slice).")

# ------------------------------------------------------------------ per-category AUC
agent_auc = {c: roc_auc_score(y[cat == c], o["agent_score"].values[cat == c]) for c in cats}
hyb_auc = {c: roc_auc_score(y[cat == c], o["hybrid"].values[cat == c]) for c in cats}
cols = [("Agent*", agent_auc), ("CodeBERT alert + code", CB["both"]["auc"]), ("CodeBERT code only", CB["code"]["auc"]),
        ("CodeBERT alert only", CB["alert"]["auc"]),
        ("Logistic regression", {c: valC["alert + code"][c]["auc"] for c in cats}),
        ("Gradient boosting", {c: valC["gb features"][c]["auc"] for c in cats}), ("Hybrid", hyb_auc)]
rows = [[c] + [f"{d[c]:.3f}" for _, d in cols] for c in cats]
rows.append(["**Mean**"] + [f"**{np.mean([d[c] for c in cats]):.3f}**" for _, d in cols])
md("T_auc: per-category AUC, leave-one-category-out", ["Held-out category"] + [n for n, _ in cols], rows,
   "*Agent AUC uses a derived score (confidence if the verdict is TP, 1 - confidence otherwise); confidence is coarse, "
   "so this is close to what the binary verdict gives. Hybrid is post-hoc.")

# ------------------------------------------------------------------ pooled operating points
rows = []


def add(label, proto, r, extra=""):
    rows.append([label, proto, cell(r[0], r[1]), cell(r[2], r[3]), extra])


add("Agent (released verdicts)", "binary verdict", counts(agent_dec))
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    add(nm, "P1 (planned)", counts(CB[inp]["dec"]["P1"]))
for f, nm in (("alert + code", "Logistic regression alert + code"), ("gb features", "Gradient boosting")):
    s_ = valsum[f]
    add(nm, "P1 (planned)", (s_["kept"], s_["tp"], s_["passed"], s_["fp"]))
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    add(nm, "P2 (post-hoc)", counts(CB[inp]["dec"]["P2"]))
add("Gradient boosting", "nested, T77 (post-hoc)", counts(o["model_t77"].values))
add("Gradient boosting", "nested, TAG (post-hoc)", counts(o["model_tag"].values))
add("Hybrid: agent + gradient boosting", "nested, T77 (post-hoc)", counts(o["hybrid_t77"].values))
add("Hybrid: agent + gradient boosting", "nested, TAG (post-hoc)", counts(o["hybrid_tag"].values))
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    add(nm, "pooled oracle (reference only)", counts(CB[inp]["dec"]["ORACLE"]))
add("Gradient boosting", "pooled oracle (reference only)", counts((o["gb"].values >= thr_q(o["gb"].values, y)).astype(int)))
add("Hybrid: agent + gradient boosting", "pooled oracle (reference only)",
    counts((o["hybrid"].values >= thr_q(o["hybrid"].values, y)).astype(int)))
md("T_pooled: pooled operating points, leave-one-category-out (counts summed over the 11 held-out categories)",
   ["Arm", "Threshold", "TPs kept", "FPs passed", ""], rows,
   "Aim for every threshold rule: keep about 77.75% of TPs. P1: threshold from the validation slice of the training side "
   "(planned). P2 and nested T77: threshold from out-of-category scores (post-hoc). TAG: keep as many training-side TPs as "
   "the agent itself keeps on the training side. Pooled oracle: one threshold on the pooled test scores of all 11 folds, "
   "chosen with test labels so that 77.75% of all TPs are kept (optimistic: not deployable). "
   "Logistic regression has no P2 or oracle row here; its pooled-oracle figure is in T_shortcut.")

# ------------------------------------------------------------------ P1 achieved retention by category
rows = []
rng_ = {}
for c in cats:
    m = cat == c
    row = [c]
    for inp in ("both", "code", "alert"):
        r = counts(CB[inp]["dec"]["P1"], m)
        row.append(f"{100 * r[0] / r[1]:.1f} / {100 * r[2] / r[3]:.1f}")
        rng_.setdefault(inp, []).append(r[0] / r[1])
    rows.append(row)
rows.append(["**Range of TPs kept**"] + [f"{100 * min(rng_[i]):.1f} to {100 * max(rng_[i]):.1f}" for i in ("both", "code", "alert")])
md("T_p1: planned threshold (P1), TPs kept / FPs passed (%) achieved on each held-out category",
   ["Held-out category", "CodeBERT alert + code", "CodeBERT code only", "CodeBERT alert only"], rows,
   "The threshold was meant to keep 77.75% of TPs. The validation slice shares its categories with the training data.")

# ------------------------------------------------------------------ per-category operating points
pil = None


def parse_pilot(txt):
    res, k = {}, None
    for line in txt.splitlines():
        m = re.match(r"=== pilot size k = (\d+)", line)
        if m:
            k = int(m.group(1)); res[k] = {"arms": {}}
            continue
        if k is None:
            continue
        m = re.search(r"agent on the same non-pilot cases : TPs kept ([\d.]+)\s+FPs passed ([\d.]+)", line)
        if m: res[k]["agent"] = (float(m.group(1)), float(m.group(2)))
        m = re.search(r"pilot-routed system\s+: TPs kept ([\d.]+) \[([\d.]+), ([\d.]+)\]\s+FPs passed ([\d.]+) \[([\d.]+), ([\d.]+)\]", line)
        if m: res[k]["routed"] = tuple(float(m.group(i)) for i in range(1, 7))
        m = re.search(r"paired difference \(pp\)\s+: TPs kept (\S+) \[(\S+), (\S+)\]\s+FPs passed (\S+) \[(\S+), (\S+)\]", line)
        if m: res[k]["diff"] = m.groups()
        m = re.search(r"not worse on both: ([\d.]+)%; strictly better on both: ([\d.]+)%", line)
        if m: res[k]["better"] = (float(m.group(1)), float(m.group(2)))
        m = re.search(r"PRE-REGISTERED CRITERION at k = (\d+): (MET|NOT MET)", line)
        if m: res[k]["criterion"] = m.group(2)
        m = re.match(r"\s+(\w+)\s+agent\s+([\d.]+)%\s+model_tag\s+([\d.]+)%\s+hybrid_tag\s+([\d.]+)%", line)
        if m: res[k]["arms"][m.group(1)] = (float(m.group(2)), float(m.group(3)), float(m.group(4)))
    return res


pil, pil_nm = parse_pilot(read(a.pilot)), parse_pilot(read(a.pilot_nm))
arm_names = ["agent", "gradient boosting", "hybrid"]
rows = []
for c in cats:
    m = cat == c
    cells = []
    for dec in (agent_dec, CB["both"]["dec"]["P2"], o["model_tag"].values, o["hybrid_tag"].values):
        r = counts(dec, m)
        cells.append(f"{100 * r[0] / r[1]:.1f} / {100 * r[2] / r[3]:.1f}")
    sh = pil[20]["arms"][c]
    j = int(np.argmax(sh))
    rows.append([c, int(m.sum())] + cells + [f"{arm_names[j]} ({sh[j]:.1f}%)"])
tot = []
for dec in (agent_dec, CB["both"]["dec"]["P2"], o["model_tag"].values, o["hybrid_tag"].values):
    r = counts(dec)
    tot.append(f"**{100 * r[0] / r[1]:.1f} / {100 * r[2] / r[3]:.1f}**")
rows.append(["**Pooled**", f"**{n_(len(y))}**"] + tot + [""])
md("T_percat: TPs kept / FPs passed (%) by held-out category",
   ["Category", "n", "Agent", "CodeBERT alert + code (P2)", "Gradient boosting (TAG)", "Hybrid (TAG)",
    "Arm chosen most often by pilot routing, k = 20"], rows,
   "Cells are TPs kept / FPs passed in percent. Agent, CodeBERT P2, gradient boosting and hybrid are as in T_pooled. "
   "Last column: the arm pilot routing picked most often at k = 20 (share of 2,000 random pilots).")

# ------------------------------------------------------------------ bootstrap
rows = []
for nm, dec in (("CodeBERT alert + code, P2", CB["both"]["dec"]["P2"]), ("CodeBERT code only, P2", CB["code"]["dec"]["P2"]),
                ("CodeBERT alert only, P2", CB["alert"]["dec"]["P2"]),
                ("Gradient boosting, T77", o["model_t77"].values), ("Gradient boosting, TAG", o["model_tag"].values),
                ("Hybrid, T77", o["hybrid_t77"].values), ("Hybrid, TAG", o["hybrid_tag"].values)):
    dt, df_ = delta(dec)
    rows.append([nm, dt, df_])
md("T_boot: change from the agent's operating point (percentage points, paired bootstrap over cases)",
   ["Arm (threshold rule)", "TPs kept", "FPs passed"], rows,
   f"Mean and 95% percentile interval over {a.boot} resamples of the {n_(len(y))} cases. The interval covers case sampling "
   "only, not training randomness (one seed) or the choice of categories. Agent: "
   f"{100 * counts(agent_dec)[0] / NP:.1f}% TPs kept, {100 * counts(agent_dec)[2] / NN:.1f}% FPs passed. "
   "For TPs kept a positive change is better; for FPs passed a negative change is better.")

# ------------------------------------------------------------------ pilot routing
rows = []
for var, res in (("with all tokens", pil), ("12 shared tokens removed", pil_nm)):
    for k in (10, 20, 40):
        r = res[k]
        rows.append([var, k, f"{100 * r['agent'][0]:.1f} / {100 * r['agent'][1]:.1f}",
                     f"{100 * r['routed'][0]:.1f} [{100 * r['routed'][1]:.1f}, {100 * r['routed'][2]:.1f}] / "
                     f"{100 * r['routed'][3]:.1f} [{100 * r['routed'][4]:.1f}, {100 * r['routed'][5]:.1f}]",
                     f"{r['diff'][0]} [{r['diff'][1]}, {r['diff'][2]}]", f"{r['diff'][3]} [{r['diff'][4]}, {r['diff'][5]}]",
                     f"{r['better'][1]:.1f}%"])
md("T_routing: pilot routing (post-hoc), 2,000 random pilots per size",
   ["Features", "Pilot size k", "Agent: TPs kept / FPs passed (%)", "Routed: TPs kept / FPs passed (%) [2.5%, 97.5%]",
    "Change in TPs kept (pp)", "Change in FPs passed (pp)", "Pilots strictly better on both"], rows,
   "Pilot cases are excluded from scoring; agent and routed system are scored on the same remaining cases. "
   f"Pre-registered criterion at k = 20 (headline): {pil[20]['criterion']} with all tokens, {pil_nm[20]['criterion']} "
   "with the 12 tokens removed. The spread is over random pilots only.")

# ------------------------------------------------------------------ stress test
txt = read(a.hybrid_nm_text)
toks = re.search(r"tokens that point the same way in >= (\d+) categories:\s*\n\s+(.+)", txt)
rows = []
for nm, col in (("Gradient boosting, TAG", "model_tag"), ("Gradient boosting, T77", "model_t77"),
                ("Hybrid, TAG", "hybrid_tag"), ("Hybrid, T77", "hybrid_t77")):
    r1, r2 = counts(o[col].values), counts(onm[col].values)
    rows.append([nm, cell(r1[0], r1[1]), cell(r1[2], r1[3]), cell(r2[0], r2[1]), cell(r2[2], r2[3])])
for nm, col in (("Gradient boosting", "gb"), ("Hybrid", "hybrid")):
    m1 = np.mean([roc_auc_score(y[cat == c], o[col].values[cat == c]) for c in cats])
    m2 = np.mean([roc_auc_score(y[cat == c], onm[col].values[cat == c]) for c in cats])
    rows.append([f"{nm}, mean per-category AUC", f"{m1:.3f}", "", f"{m2:.3f}", ""])
md("T_stress: marker-removal stress test (post-hoc)",
   ["Arm", "TPs kept, all tokens", "FPs passed, all tokens", "TPs kept, 12 tokens removed", "FPs passed, 12 tokens removed"],
   rows, (f"Tokens removed from the word-count features ({len(toks.group(2).split(', '))}): {toks.group(2)}. " if toks else "") +
   "Rule fixed on 2026-12-06 before the run: a token is removed if it points the same way (TP share >= 0.9 or <= 0.1, "
   "at least 5 cases) in six or more categories.")

# ------------------------------------------------------------------ markers
mk = read(a.markers)
rows, part = [], 0
for line in mk.splitlines():
    if line.startswith("PART 1"):
        part = 1
    elif line.startswith("PART 2"):
        part = 2
    m = re.match(r"^(\S+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d\.\d\d)$", line)
    if m and part == 1:
        rows.append([m.group(1), m.group(2), m.group(3), m.group(4), n_(m.group(5)), m.group(6)])
pooled = re.search(r"POOLED\s+\d+\s+(\d\.\d{3})\s+(\d\.\d{3})\s+\((\d+)/(\d+)", mk)
md("T_markers: tokens that point the same way in many categories (top 15)",
   ["Token", "Categories (>= 5 cases)", "TP share >= 0.9 in", "FP share >= 0.9 in", "Cases", "TP share overall"], rows,
   f"Strict marker rule built from the other ten categories only: decides {pct(int(pooled.group(4)), len(y))} of cases "
   f"({pooled.group(4)}/{n_(len(y))}), {pooled.group(3)} of them correct ({pct(int(pooled.group(3)), int(pooled.group(4)))})." if pooled else None)

# ------------------------------------------------------------------ failure audit
au = read(a.audit)
rows = []
for line in au.splitlines():
    m = re.match(r"^(\w+)\s+(\d+)\s+([+-]\d\.\d{3})\s+(\S+) \((\d\.\d\d)/(\d\.\d\d)/([+-]\d\.\d\d)\)", line)
    if m and m.group(1) in cats:
        rows.append([m.group(1), m.group(2), m.group(4), m.group(5), m.group(6), m.group(7), m.group(3)])
md("T_rules: best single scanner rule per category (chosen on the category's own labels: upper bound, not a filter)",
   ["Category", "n", "Rule", "TP cases with it", "FP cases with it", "J = TP share - FP share", "Agent J"], rows,
   "Agent J = share of TP cases called TP minus share of FP cases called TP.")
rows = []
for line in au.splitlines():
    m = re.match(r"^(hash|crypto|trustbound|three categories): (TP dismissed|TP kept|FP dismissed)\s+(\d+)\s+(\d+)\s+(\d+)%\s+(\d+)\s+(\d+)%\s+(\d+)\s+(\d+)\s*$", line)
    if m:
        rows.append([f"{m.group(1)}: {m.group(2)}", m.group(3), f"{m.group(4)} ({m.group(5)}%)", f"{m.group(6)} ({m.group(7)}%)",
                     m.group(8), m.group(9)])
kept3 = [r for r in rows if r[0].endswith(": TP kept")]
if len(kept3) == 3:
    f_ = lambda r, i: int(re.match(r"(\d+)", r[i]).group(1))
    rows.append(["three categories: TP kept", sum(int(r[1]) for r in kept3), sum(f_(r, 2) for r in kept3), sum(f_(r, 3) for r in kept3),
                 sum(int(r[4]) for r in kept3), sum(int(r[5]) for r in kept3)])
    rows[-1][2] = f"{rows[-1][2]} ({100 * rows[-1][2] / rows[-1][1]:.0f}%)"
    rows[-1][3] = f"{rows[-1][3]} ({100 * rows[-1][3] / rows[-1][1]:.0f}%)"
md("T_reasons: what the agent's reason text mentions (keyword counts, not a manual review)",
   ["Group", "n", "Mentions XSS or HTML encoding", "Mentions the category's own issue", "Both", "Neither"], rows,
   "Own-issue keywords: hash = md5, sha1, hash, digest; crypto = cipher, encrypt, DES, AES, ECB, algorithm; "
   "trustbound = trust boundary, session, setAttribute.")

# ------------------------------------------------------------------ tables as pasted into Section IV
mean_auc = {nm: float(np.mean([d_[c] for c in cats])) for nm, d_ in cols}
rows = [["Agent (released verdicts)", "binary verdict", cell(*counts(agent_dec)[:2]), cell(*counts(agent_dec)[2:]), f"{mean_auc['Agent*']:.3f}*"]]
for inp, nm, key in (("both", "CodeBERT alert + code", "CodeBERT alert + code"), ("code", "CodeBERT code only", "CodeBERT code only"),
                     ("alert", "CodeBERT alert only", "CodeBERT alert only")):
    r = counts(CB[inp]["dec"]["P1"])
    rows.append([nm, "P1", cell(r[0], r[1]), cell(r[2], r[3]), f"{mean_auc[key]:.3f}"])
for f, nm, key in (("alert + code", "Logistic regression alert + code", "Logistic regression"), ("gb features", "Gradient boosting", "Gradient boosting")):
    s_ = valsum[f]
    rows.append([nm, "P1", cell(s_["kept"], s_["tp"]), cell(s_["passed"], s_["fp"]), f"{mean_auc[key]:.3f}"])
md("T_main: planned comparison, pooled over the 11 held-out categories (Table V)",
   ["Arm", "Threshold", "TPs kept", "FPs passed", "Mean per-category AUC"], rows,
   "P1: threshold from the validation slice of the training side, aiming at 77.75% of TPs kept. "
   "*Derived from the agent's verdict and a coarse confidence score.")

rows = [["Agent (released verdicts)", "binary verdict", cell(*counts(agent_dec)[:2]), cell(*counts(agent_dec)[2:]), "", ""]]
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    dt, df_ = delta(CB[inp]["dec"]["P2"])
    r = counts(CB[inp]["dec"]["P2"])
    rows.append([nm, "P2", cell(r[0], r[1]), cell(r[2], r[3]), dt, df_])
for nm, col, lab in (("Gradient boosting", "model_t77", "T77"), ("Gradient boosting", "model_tag", "TAG"),
                     ("Hybrid: agent + gradient boosting", "hybrid_t77", "T77"), ("Hybrid: agent + gradient boosting", "hybrid_tag", "TAG")):
    dt, df_ = delta(o[col].values)
    r = counts(o[col].values)
    rows.append([nm, f"nested {lab}", cell(r[0], r[1]), cell(r[2], r[3]), dt, df_])
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    r = counts(CB[inp]["dec"]["ORACLE"])
    rows.append([nm, "pooled oracle", cell(r[0], r[1]), cell(r[2], r[3]), "", ""])
r = counts((o["gb"].values >= thr_q(o["gb"].values, y)).astype(int))
rows.append(["Gradient boosting", "pooled oracle", cell(r[0], r[1]), cell(r[2], r[3]), "", ""])
r = counts((o["hybrid"].values >= thr_q(o["hybrid"].values, y)).astype(int))
rows.append(["Hybrid: agent + gradient boosting", "pooled oracle", cell(r[0], r[1]), cell(r[2], r[3]), "", ""])
md("T_posthoc: post-hoc thresholds and extensions, pooled over the 11 held-out categories (Table VII)",
   ["Arm", "Threshold", "TPs kept", "FPs passed", "Change in TPs kept vs agent (pp)", "Change in FPs passed vs agent (pp)"], rows,
   "All rows except the agent are post-hoc. Change: mean and 95% percentile interval of a paired bootstrap over cases "
   f"({a.boot} resamples); case sampling only. Pooled oracle: one threshold on the pooled test scores, set with test labels "
   "(reference only, not deployable).")

# ------------------------------------------------------------------ derived facts quoted in the text
emit("### T_facts: derived counts quoted in the text")
emit()
agc = {c: counts(agent_dec, cat == c) for c in cats}
strong = [c for c in cats if agc[c][0] / agc[c][1] >= 0.90 and agc[c][2] / agc[c][3] <= 0.05]
emit(f"- agent strong categories (TPs kept >= 90% and FPs passed <= 5%): {len(strong)} of {len(cats)}: {', '.join(strong)}")
miss = {c: agc[c][1] - agc[c][0] for c in cats}
tot_miss = sum(miss.values())
three = sum(miss[c] for c in ("crypto", "hash", "trustbound"))
emit(f"- dismissed TPs: {tot_miss} in total; crypto {miss['crypto']}, hash {miss['hash']}, trustbound {miss['trustbound']} = {three} ({pct(three, tot_miss)})")
cb_gt = [c for c in cats if CB["both"]["auc"][c] > agent_auc[c]]
emit(f"- categories where CodeBERT alert + code has a higher AUC than the agent: {len(cb_gt)} of {len(cats)}: {', '.join(cb_gt)}")
below = [c for c in cats if CB["both"]["auc"][c] < max(CB["code"]["auc"][c], CB["alert"]["auc"][c])]
emit(f"- categories where alert + code is below the better single-input AUC: {len(below)} of {len(cats)}: {', '.join(below)}")
hy = {c: counts(o["hybrid_tag"].values, cat == c) for c in cats}
both_better = [c for c in cats if hy[c][0] / hy[c][1] >= agc[c][0] / agc[c][1] and hy[c][2] / hy[c][3] <= agc[c][2] / agc[c][3]
               and (hy[c][0] / hy[c][1] > agc[c][0] / agc[c][1] or hy[c][2] / hy[c][3] < agc[c][2] / agc[c][3])]
fewer_tp = [c for c in cats if hy[c][0] < agc[c][0]]
same = [c for c in cats if hy[c][0] == agc[c][0] and hy[c][2] == agc[c][2]]
emit(f"- hybrid (TAG) vs agent per category: at least as good on both and better on one: {', '.join(both_better)}; "
     f"identical: {', '.join(same) or 'none'}; fewer TPs kept: {', '.join(fewer_tp)}")
fp_ag = counts(agent_dec)[2] / NN
cb_fp = [counts(CB[i]["dec"][k])[2] / NN for i in CB for k in ("P2", "ORACLE")]
emit(f"- CodeBERT FPs passed under P2 and pooled oracle (retention 70% to 78%): {100 * min(cb_fp):.1f}% to {100 * max(cb_fp):.1f}%; "
     f"{min(cb_fp) / fp_ag:.1f} to {max(cb_fp) / fp_ag:.1f} times the agent's {100 * fp_ag:.1f}%")
emit(f"- CodeBERT TPs kept under P2 and pooled oracle: {100 * min(counts(CB[i]['dec'][k])[0] / NP for i in CB for k in ('P2', 'ORACLE')):.1f}% to "
     f"{100 * max(counts(CB[i]['dec'][k])[0] / NP for i in CB for k in ('P2', 'ORACLE')):.1f}%")
emit(f"- training-side agent retention (rule TAG), min to max over the 11 splits: {100 * o['keep_ag_train'].min():.1f}% to {100 * o['keep_ag_train'].max():.1f}%")
emit()

# ------------------------------------------------------------------ accuracy and cost
acc_rows = [["Agent (verdict)", f"{100 * float((agent_dec == y).mean()):.1f}%"]]
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    acc_rows.append([nm + " (score >= 0.5)", f"{100 * CB[inp]['acc']:.1f}%"])
acc_rows.append(["Logistic regression alert + code (score >= 0.5)", f"{100 * short['B']['alert + code'][1]:.1f}%"])
acc_rows.append(["Gradient boosting (score >= 0.5)", f"{100 * short['B']['gb features'][1]:.1f}%"])
acc_rows.append(["Always answer TP", f"{100 * NP / (NP + NN):.1f}%"])
md("T_accuracy: accuracy at each arm's default cut, leave-one-category-out", ["Arm", "Accuracy"], acc_rows,
   "Accuracy depends on the cut and on the class mix, so it is a side view; the operating-point tables are primary.")
rows = []
for inp, nm in (("both", "CodeBERT alert + code"), ("code", "CodeBERT code only"), ("alert", "CodeBERT alert only")):
    s_ = np.array(CB[inp]["secs"]) / 60
    rows.append([nm, len(s_), f"{np.median(s_):.0f}", f"{s_.min():.0f} to {s_.max():.0f}", f"{s_.sum() / 60:.1f}"])
ht = re.findall(r"^\s+(\w+)\s+done .*\[(\d+)s\]", read(a.hybrid_text), flags=re.M)
gb_secs = int(ht[-1][1]) if len(ht) == 11 else None
md("T_time: CodeBERT training time per leave-one-category-out run (Apple M1, 8 GB)",
   ["Arm", "Runs", "Median (min)", "Range (min)", "Total (h)"], rows,
   "Wall-clock times include any time the laptop slept during a run; the median is the safer figure." +
   (f" For comparison, the whole nested gradient-boosting and stacker evaluation (11 held-out categories, 121 gradient-boosting "
    f"fits, CPU only) took {gb_secs} s in total." if gb_secs else ""))

cm = re.search(r"^ALL\s+n=\s*(\d+)\s+cost per case: mean \$([\d.]+)\s+median \$([\d.]+)\s+min \$([\d.]+)\s+max \$([\d.]+)\s+total \$(\d+)\s+mean tokens sent ([\d,]+)\s+received ([\d,]+)\s+mean API calls ([\d.]+)",
               read(a.cost), flags=re.M)
if cm:
    tot_h = sum(sum(CB[i]["secs"]) for i in CB) / 3600
    md("T_cost: what each arm costs to produce its decisions",
       ["Arm", "Cost"],
       [["Agent (released runs, per case)", f"mean ${cm.group(2)}, median ${cm.group(3)}, range ${cm.group(4)} to ${cm.group(5)}; "
                                             f"{cm.group(9)} model calls and {cm.group(7)} input tokens on average"],
        [f"Agent (all {n_(int(cm.group(1)))} cases)", f"${cm.group(6)} in total"],
        ["CodeBERT, 33 fine-tuning runs", f"{tot_h:.1f} h of laptop time in total (includes one run during which the laptop slept)"],
        ["Gradient boosting + stacker, nested evaluation", f"{gb_secs} s in total" if gb_secs else "n/a"]],
       "Agent cost is the instance_cost logged by SWE-agent at run time. Inference time of the fine-tuned model was not measured.")

if a.out:
    open(a.out, "w").write("\n".join(OUT) + "\n")
    print("saved", a.out)
