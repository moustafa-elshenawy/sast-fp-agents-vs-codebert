"""Pilot-routed filter: per CWE, choose between the agent and the cheap arms using a small labelled pilot.
POST-HOC extension (added after the planned CodeBERT arm lost). Nothing here is tuned on results.

Idea. The agent is strong in most categories and weak in a few. A team can label a small pilot of alerts
per CWE, measure each arm on the pilot, and use the best arm for that CWE's remaining alerts.
Simulated here with random pilots.

Input: hybrid_scores.csv from hybrid_eval.py. Its decisions for the cheap arms were made with thresholds
set on out-of-category training data only, so they never saw the held-out category's labels.
Arms: agent (binary verdict), model_tag (gradient boosting alone), hybrid_tag (agent + gradient boosting).
Both cheap arms use the "TAG" rule (match the agent's own TP retention on the training side).

Protocol, fixed before running:
  - Pilot of k cases per category: k/2 TP and k/2 FP, each capped at half of that class in the category.
  - Chosen arm = highest Youden J (TPR - FPR) on the pilot; ties go to agent, then model, then hybrid.
  - The chosen arm and the agent are both scored on the category's NON-pilot cases, pooled by counts.
  - 2,000 random pilots per k. Headline k = 20 (fixed in advance); k = 10 and 40 are reported too.
  - "Beats the agent" (fixed in advance), at k = 20: mean paired TPs-kept difference > 0 AND mean paired
    FPs-passed difference < 0 AND, in at least 90% of pilots, TPs kept is not lower and FPs passed is not higher.
The spread shown is over random pilots only. It does not cover which cases exist, training randomness,
or the choice of categories.

Usage:
  python3 scripts/pilot_routing.py --scores ~/sifting-noise/work/hybrid_scores.csv
"""
import argparse
import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--scores", required=True, help="hybrid_scores.csv written by hybrid_eval.py --out")
ap.add_argument("--reps", type=int, default=2000)
ap.add_argument("--ks", type=int, nargs="+", default=[10, 20, 40])
ap.add_argument("--headline-k", type=int, default=20)
ap.add_argument("--seed", type=int, default=0)
a = ap.parse_args()

o = pd.read_csv(a.scores)
ARMS = ["agent", "model_tag", "hybrid_tag"]
cats = sorted(o["category"].unique())
data = {}
for c in cats:
    g = o[o["category"] == c]
    data[c] = (g["y"].values, {m: g[m].values.astype(float) for m in ARMS})
rng = np.random.RandomState(a.seed)


def pct(x):
    return np.percentile(x, 2.5), np.percentile(x, 97.5)


for k in a.ks:
    r_tp, r_fp, a_tp, a_fp = [], [], [], []
    chosen = {c: dict.fromkeys(ARMS, 0) for c in cats}
    for _ in range(a.reps):
        tot_r, tot_a = np.zeros(4), np.zeros(4)
        for c in cats:
            y, dec = data[c]
            ip, ineg = np.where(y == 1)[0], np.where(y == 0)[0]
            pt = rng.choice(ip, min(k // 2, len(ip) // 2), replace=False)
            pf = rng.choice(ineg, min(k // 2, len(ineg) // 2), replace=False)
            J = [dec[m][pt].mean() - dec[m][pf].mean() for m in ARMS]
            best = ARMS[int(np.argmax(J))]          # argmax takes the first maximum: ties -> agent, model, hybrid
            chosen[c][best] += 1
            rest = np.ones(len(y), bool)
            rest[pt] = False; rest[pf] = False
            yr = y[rest]
            for tot, m in ((tot_r, best), (tot_a, "agent")):
                d = dec[m][rest]
                tot += [d[yr == 1].sum(), (yr == 1).sum(), d[yr == 0].sum(), (yr == 0).sum()]
        r_tp.append(tot_r[0] / tot_r[1]); r_fp.append(tot_r[2] / tot_r[3])
        a_tp.append(tot_a[0] / tot_a[1]); a_fp.append(tot_a[2] / tot_a[3])
    r_tp, r_fp, a_tp, a_fp = map(np.array, (r_tp, r_fp, a_tp, a_fp))
    d_tp, d_fp = (r_tp - a_tp) * 100, (r_fp - a_fp) * 100
    not_worse = np.mean((d_tp >= 0) & (d_fp <= 0))
    strictly = np.mean((d_tp > 0) & (d_fp < 0))
    print(f"\n=== pilot size k = {k} ({a.reps} random pilots; pilot cases excluded from scoring) ===")
    print(f"  agent on the same non-pilot cases : TPs kept {a_tp.mean():.3f}   FPs passed {a_fp.mean():.3f}")
    print(f"  pilot-routed system               : TPs kept {r_tp.mean():.3f} [{pct(r_tp)[0]:.3f}, {pct(r_tp)[1]:.3f}]"
          f"   FPs passed {r_fp.mean():.3f} [{pct(r_fp)[0]:.3f}, {pct(r_fp)[1]:.3f}]")
    print(f"  paired difference (pp)            : TPs kept {d_tp.mean():+.1f} [{pct(d_tp)[0]:+.1f}, {pct(d_tp)[1]:+.1f}]"
          f"   FPs passed {d_fp.mean():+.1f} [{pct(d_fp)[0]:+.1f}, {pct(d_fp)[1]:+.1f}]")
    print(f"  pilots where routed is not worse on both: {not_worse:.1%}; strictly better on both: {strictly:.1%}")
    if k == a.headline_k:
        met = d_tp.mean() > 0 and d_fp.mean() < 0 and not_worse >= 0.90
        print(f"  PRE-REGISTERED CRITERION at k = {k}: {'MET' if met else 'NOT MET'}")
        print("  arm chosen per category (share of pilots):")
        for c in cats:
            print(f"    {c:13s} " + "  ".join(f"{m} {chosen[c][m] / a.reps:5.1%}" for m in ARMS))
