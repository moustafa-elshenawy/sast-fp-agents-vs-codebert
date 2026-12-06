"""Failure audit. DESCRIPTIVE and POST-HOC: where do the agent and the cheap models go wrong, and what do the
alerts and the agent's own stated reasons say about why? Nothing here is tuned, and nothing feeds a headline number.

Part A  Scanner rules by category. Each alert line is "tool | rule | message | lines"; the key is tool:rule.
        For every category, the rules that best separate TP from FP cases are listed (J = share of TP cases with
        the rule minus share of FP cases with the rule). The rule is chosen on the category's own labels, so J is an
        upper bound on what one rule can do there, NOT a deployable filter. The agent's own J (TP rate minus FP
        rate of its verdict) is shown for comparison.
Part B  The rules that fire in most FP cases (generic scanner noise) and how often they also fire in TP cases.
Part C  The agent's free-text "reason" for the TP cases it dismissed, and for those it kept: simple keyword
        counts (regular expressions below), not a manual review. Spot-check printed examples before quoting.
Part D  Looks for tokens that point one way in the other ten categories and the opposite way in the held-out one
        ("reversal tokens"), for the two largest AUC reversals in the CodeBERT controls (weakrand code-only,
        hash alert-only). RESULT (2026-12-06): no simple token-level cause was found; the tokens that rank first
        carry no strong direction elsewhere. Kept for the record; the reversals are reported as unexplained.

Usage:
  python3 scripts/failure_audit.py --csv ~/sifting-noise/work/dataset.csv \
      --agent ~/sifting-noise/work/agent_verdicts.csv \
      --data-dir ~/sifting-noise/data/artifact-data/shared
"""
import argparse, glob, json, os, re
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import CountVectorizer

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True)
ap.add_argument("--agent", required=True, help="agent_verdicts.csv from agent_verdicts.py --out")
ap.add_argument("--data-dir", required=True, help="the artifact's 'shared' folder (for the agent's reason text)")
ap.add_argument("--run", default="claude-sonnet-4-20250514/swe-agent")
ap.add_argument("--min-cat", type=int, default=5, help="a rule must fire in at least this many cases of the category")
ap.add_argument("--top", type=int, default=3)
ap.add_argument("--examples", type=int, default=6, help="reasons to print per group for the manual spot-check")
ap.add_argument("--seed", type=int, default=0)
a = ap.parse_args()

TOOLS = ("CodeQL", "Semgrep", "Sonarqube", "Joern")
TOKEN = r"[A-Za-z_][A-Za-z0-9_]+"

df = pd.read_csv(a.csv, keep_default_na=False)
df = df[df["has_code"].astype(str).str.lower() == "true"].reset_index(drop=True)
df = df.merge(pd.read_csv(a.agent)[["case_id", "verdict"]], on="case_id", how="left")
if df["verdict"].isna().any():
    raise SystemExit("some cases have no agent verdict")
y = (df["label"] == "TP").astype(int).values
called = (df["verdict"] == "TP").astype(int).values
cat = df["category"].values
cats = sorted(set(cat))
print(f"{len(df)} cases ({int(y.sum())} TP, {int((1 - y).sum())} FP)\n")


def rule_keys(alert):
    keys = set()
    for line in alert.split("\n"):
        p = [s.strip() for s in line.split(" | ")]
        if len(p) >= 3 and p[0] in TOOLS:
            keys.add(f"{p[0]}:{p[1]}")
    return keys


K = [rule_keys(t) for t in df["alert_text"]]
keys = sorted(set().union(*K))
M = np.array([[k in s for k in keys] for s in K], dtype=bool)
print(f"{len(keys)} distinct tool:rule keys; mean {M.sum(1).mean():.1f} per case\n")

# ---------------------------------------------------------------- Part A
print("PART A: best single scanner rule per category (chosen on the category's own labels: an upper bound, not a filter)")
print(f"{'category':13s} {'n':>4s}  {'agent J':>8s}  best rules by |J|  (share of TP cases with it / share of FP cases with it / J)")
for c in cats:
    m = cat == c
    tp, fp = m & (y == 1), m & (y == 0)
    nt, nf = tp.sum(), fp.sum()
    tpr, fpr = M[tp].sum(0) / nt, M[fp].sum(0) / nf
    J = tpr - fpr
    ok = M[m].sum(0) >= a.min_cat
    order = [j for j in np.argsort(-np.abs(np.where(ok, J, 0))) if ok[j]][:a.top]
    agJ = called[tp].mean() - called[fp].mean()
    print(f"{c:13s} {m.sum():4d}  {agJ:+8.3f}  " +
          "   ".join(f"{keys[j]} ({tpr[j]:.2f}/{fpr[j]:.2f}/{J[j]:+.2f})" for j in order))

# ---------------------------------------------------------------- Part B
print("\nPART B: generic rules, ranked by the share of FP cases they fire in (all categories pooled)")
fp_all, tp_all = (y == 0), (y == 1)
sh_fp, sh_tp = M[fp_all].mean(0), M[tp_all].mean(0)
print(f"{'rule':58s} {'FP cases':>9s} {'TP cases':>9s}")
for j in np.argsort(-sh_fp)[:8]:
    print(f"{keys[j]:58s} {sh_fp[j]:9.3f} {sh_tp[j]:9.3f}")

# ---------------------------------------------------------------- Part C
rows = []
for pool in ("owasp_fp", "owasp_tp"):
    for f in sorted(glob.glob(os.path.join(a.data_dir, pool, "runs", a.run, "*", "agent-swe-agent-triage-result.json"))):
        j = json.load(open(f))
        rows.append({"case_id": j["case_id"], "reason": str(j.get("reason", ""))})
rs = pd.DataFrame(rows)
d = df[["case_id", "category", "label", "verdict"]].merge(rs, on="case_id", how="left")
if d["reason"].isna().any():
    raise SystemExit("missing reason text for some cases")
XSS = re.compile(r"xss|cross[- ]site|encodeforhtml|esapi|html[- ]?(?:en)?cod|escapehtml|html[- ]escap", re.I)
OWN = {
    "hash": re.compile(r"md5|sha-?1\b|sha-?256|sha-?512|\bhash|digest", re.I),
    "crypto": re.compile(r"crypto|cipher|encrypt|decrypt|\bdes(?:ede)?\b|\baes\b|\becb\b|algorithm", re.I),
    "trustbound": re.compile(r"trust[- ]boundar|setattribute|putvalue|session", re.I),
}
print("\nPART C: what the agent's reason text talks about (keyword counts; reason field only)")
print("  'XSS words' = " + XSS.pattern)
for c, rx in OWN.items():
    print(f"  '{c} words' = " + rx.pattern)
print(f"{'group':34s} {'n':>4s} {'XSS words':>10s} {'own-issue words':>16s} {'both':>6s} {'neither':>8s}")
rng = np.random.RandomState(a.seed)


def group(name, g, rx):
    if len(g) == 0:
        return
    x = g["reason"].str.contains(XSS).values
    o = g["reason"].str.contains(rx).values
    print(f"{name:34s} {len(g):4d} {int(x.sum()):4d} {x.mean():5.0%} {int(o.sum()):6d} {o.mean():8.0%} "
          f"{int((x & o).sum()):6d} {int((~x & ~o).sum()):8d}")


comb_x, comb_o = [], []
for c, rx in OWN.items():
    dis = d[(d["category"] == c) & (d["label"] == "TP") & (d["verdict"] == "FP")]
    kept = d[(d["category"] == c) & (d["label"] == "TP") & (d["verdict"] == "TP")]
    fpd = d[(d["category"] == c) & (d["label"] == "FP") & (d["verdict"] == "FP")]
    group(f"{c}: TP dismissed", dis, rx)
    group(f"{c}: TP kept", kept, rx)
    group(f"{c}: FP dismissed", fpd, rx)
    comb_x.append(dis["reason"].str.contains(XSS).values); comb_o.append(dis["reason"].str.contains(rx).values)
cx, co = np.concatenate(comb_x), np.concatenate(comb_o)
print(f"{'three categories: TP dismissed':34s} {len(cx):4d} {int(cx.sum()):4d} {cx.mean():5.0%} {int(co.sum()):6d} {co.mean():8.0%} "
      f"{int((cx & co).sum()):6d} {int((~cx & ~co).sum()):8d}")
print("\n  Spot-check sample of dismissed TPs (first 260 characters of each reason):")
for c in OWN:
    dis = d[(d["category"] == c) & (d["label"] == "TP") & (d["verdict"] == "FP")]
    pick = dis.iloc[rng.choice(len(dis), min(a.examples, len(dis)), replace=False)] if len(dis) else dis
    for _, r in pick.iterrows():
        print(f"    [{c} {r['case_id']}] " + r["reason"].replace("\n", " ")[:260])

BENCH = re.compile(r"benchmark|test suite|deliberately vulnerable", re.I)
print("\n  Reasons that mention the test-suite context (regex: " + BENCH.pattern + "), by agent verdict and label")
print(f"  {'group':34s} {'n':>5s} {'mention':>8s}")
tot_k = 0
for lab, ver, name in (("TP", "FP", "TP dismissed"), ("TP", "TP", "TP kept"), ("FP", "FP", "FP dismissed"), ("FP", "TP", "FP passed")):
    g = d[(d["label"] == lab) & (d["verdict"] == ver)]
    k = int(g["reason"].str.contains(BENCH).sum())
    tot_k += k
    print(f"  {name:34s} {len(g):5d} {k:5d} {k / len(g):6.1%}")
print(f"  {'ALL cases':34s} {len(d):5d} {tot_k:5d} {tot_k / len(d):6.1%}")

# ---------------------------------------------------------------- Part D
print("\nPART D: reversal tokens. Eligible: >= 30 cases in the other ten categories and >= 20 cases in the held-out one.")
print("  Ranked by (cases here) x (TP share elsewhere - TP share here). wrong-TP: large positive (points to TP elsewhere,")
print("  sits mostly in FP cases here). wrong-FP: large negative. First pass used purity cut-offs (0.8 / 0.3) and found")
print("  no token; the ranking below replaced them. Descriptive only.")
for c, field in (("weakrand", "code_window"), ("hash", "alert_text")):
    cv = CountVectorizer(token_pattern=TOKEN, binary=True, min_df=10, lowercase=False)
    X = cv.fit_transform(df[field]).tocsr()
    vocab = cv.get_feature_names_out()
    m = cat == c
    cnt = lambda mask: np.asarray(X[mask].sum(0)).ravel()
    n_c, tp_c, n_t, tp_t = cnt(m), cnt(m & (y == 1)), cnt(~m), cnt(~m & (y == 1))
    p_c, p_t = tp_c / np.maximum(n_c, 1), tp_t / np.maximum(n_t, 1)
    ok = (n_c >= 20) & (n_t >= 30)
    force = np.where(ok, n_c * (p_t - p_c), 0.0)
    print(f"\n  {c} / {field}: {int(ok.sum())} eligible tokens; base TP share here {y[m].mean():.2f}, elsewhere {y[~m].mean():.2f}")
    for tag, order in (("wrong-TP", np.argsort(-force)), ("wrong-FP", np.argsort(force))):
        print(f"    {tag}")
        print(f"      {'token':28s} {'cases here':>10s} {'TP share here':>14s} {'cases elsewhere':>16s} {'TP share elsewhere':>19s}")
        for j in order[:8]:
            if force[j] == 0:
                break
            print(f"      {vocab[j][:28]:28s} {n_c[j]:10d} {p_c[j]:14.2f} {n_t[j]:16d} {p_t[j]:19.2f}")
print("\nDONE")
