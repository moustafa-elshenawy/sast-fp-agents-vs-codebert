"""Threshold calibration for the CodeBERT arms. POST-HOC protocol: added after the planned
validation-slice threshold (evaluate_runs.py) failed to transfer to unseen categories.

P1 (planned): threshold from the 10% validation slice of the training side. That slice shares its
   categories with the training data, so its scores are more confident than scores on an unseen
   category, and the achieved TP retention swings from 0.000 to 1.000 across categories.
P2 (post-hoc): for held-out category c, the threshold keeps `keep_tp` of the TP cases among the TEST
   rows of the other ten folds, i.e. scores of cases whose category the scoring model never saw.
   Caveat: those ten models were trained with category c's labels, which the model for c never saw.
   Only one scalar crosses over, but this is not a perfectly clean nesting. Report it as exploratory.
   (hybrid_eval.py uses a fully nested version for the cheap models.)

Usage:
  python3 scripts/calibration_eval.py --runs ~/sifting-noise/work/runs \
      --agent ~/sifting-noise/work/agent_verdicts.csv
"""
import argparse, glob, os
import numpy as np
import pandas as pd

ap = argparse.ArgumentParser()
ap.add_argument("--runs", required=True)
ap.add_argument("--agent", default=None, help="agent_verdicts.csv, for the reference row")
ap.add_argument("--keep-tp", type=float, default=0.7775)
a = ap.parse_args()


def thr_from(scores, y):
    return np.quantile(scores[y == 1], 1 - a.keep_tp)


def achieved(scores, y, thr):
    tp, fp = scores[y == 1], scores[y == 0]
    return np.array([(tp >= thr).sum(), len(tp), (fp >= thr).sum(), len(fp)])


def frac(n, d):
    return n / d if d else float("nan")


if a.agent:
    ag = pd.read_csv(a.agent)
    yy, cc = (ag["label"] == "TP").astype(int).values, (ag["verdict"] == "TP").astype(int).values
    r = np.array([cc[yy == 1].sum(), (yy == 1).sum(), cc[yy == 0].sum(), (yy == 0).sum()])
    print(f"agent (binary verdict): TPs kept {frac(r[0], r[1]):.3f} ({r[0]}/{r[1]})   "
          f"FPs passed {frac(r[2], r[3]):.3f} ({r[2]}/{r[3]})\n")

for inp in ("both", "code", "alert"):
    prefix = f"preds_{inp}_loco_"
    files = sorted(glob.glob(os.path.join(a.runs, prefix + "*.csv")))
    if len(files) < 11:
        print(f"inputs={inp}: {len(files)} of 11 runs, skipped\n")
        continue
    d = pd.concat([pd.read_csv(f).assign(run=os.path.basename(f)[len(prefix):-4]) for f in files],
                  ignore_index=True)
    d["y"] = (d["label"] == "TP").astype(int)
    test, val = d[d["role"] == "test"], d[d["role"] == "val"]
    print(f"=== CodeBERT inputs={inp} (aim: keep {a.keep_tp:.2%} of TPs) ===")
    print(f"{'held-out':13s} {'P1 kept':>8s} {'P1 passed':>10s}   {'P2 kept':>8s} {'P2 passed':>10s}")
    t1, t2 = np.zeros(4, int), np.zeros(4, int)
    for c in sorted(test["category"].unique()):
        t, v, o = test[test["category"] == c], val[val["run"] == c], test[test["category"] != c]
        r1 = achieved(t["score"].values, t["y"].values, thr_from(v["score"].values, v["y"].values))
        r2 = achieved(t["score"].values, t["y"].values, thr_from(o["score"].values, o["y"].values))
        t1 += r1; t2 += r2
        print(f"{c:13s} {frac(r1[0], r1[1]):8.3f} {frac(r1[2], r1[3]):10.3f}   "
              f"{frac(r2[0], r2[1]):8.3f} {frac(r2[2], r2[3]):10.3f}")
    print(f"{'POOLED':13s} {frac(t1[0], t1[1]):8.3f} {frac(t1[2], t1[3]):10.3f}   "
          f"{frac(t2[0], t2[1]):8.3f} {frac(t2[2], t2[3]):10.3f}   "
          f"(P2 counts: TPs {t2[0]}/{t2[1]}, FPs {t2[2]}/{t2[3]})\n")
print("P1 = planned validation-slice threshold. P2 = post-hoc out-of-category calibration (exploratory).")
