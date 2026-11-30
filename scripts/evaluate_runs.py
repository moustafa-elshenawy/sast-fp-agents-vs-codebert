"""Combine saved predictions from train_codebert.py and print the headline numbers.
Usage: python3 scripts/evaluate_runs.py --runs ~/sifting-noise/work/runs
Groups files preds_<inputs>_<random|loco>_*.csv. Pooled numbers mix folds
(different calibration), so per-fold / per-category AUC is printed too."""
import argparse, glob, os, re
import numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score
ap = argparse.ArgumentParser()
ap.add_argument("--runs", required=True)
ap.add_argument("--keep-tp", type=float, default=0.7775)
a = ap.parse_args()

def passthrough(y, s, keep):
    thr = np.quantile(s[y == 1], 1 - keep)
    return float((s[y == 0] >= thr).mean())

groups = {}
for p in sorted(glob.glob(os.path.join(a.runs, "preds_*.csv"))):
    m = re.match(r"preds_(both|alert|code)_(random|loco)", os.path.basename(p))
    if m:
        groups.setdefault((m.group(1), m.group(2)), []).append(p)
if not groups:
    raise SystemExit("no prediction files found")
for (inp, fam), files in groups.items():
    d_all = pd.concat([pd.read_csv(f).assign(run=os.path.basename(f)[6:-4]) for f in files])
    if "role" not in d_all.columns:
        d_all["role"] = "test"
    d = d_all[d_all["role"] == "test"]
    y = (d["label"] == "TP").astype(int).values; s = d["score"].values
    print(f"\n=== inputs={inp}  split={fam}  runs={len(files)}  cases={len(d)} ===")
    print("pooled: AUC %.3f  acc %.3f  FP pass-through at %.1f%% TP kept: %.3f" %
          (roc_auc_score(y, s), ((s >= .5) == y).mean(), a.keep_tp * 100, passthrough(y, s, a.keep_tp)))
    rows = []
    for run, g in d.groupby("run"):
        yy = (g["label"] == "TP").astype(int).values
        if len(set(yy)) == 2:
            rows.append((run, len(g), roc_auc_score(yy, g["score"]), ((g["score"] >= .5) == yy).mean()))
    for run, n, auc, acc in rows:
        print(f"  {run:32s} n={n:4d}  AUC {auc:.3f}  acc {acc:.3f}")
    if rows:
        print("  mean per-run AUC %.3f" % np.mean([r[2] for r in rows]))
    # deployable protocol: threshold chosen on validation cases from the TRAINING side
    # (never on test cases), aiming at keep_tp of the true positives. Report what was achieved.
    tot = {"tp": 0, "tp_kept": 0, "fp": 0, "fp_pass": 0}
    print("  threshold from validation cases (aim: keep %.1f%% of TPs):" % (a.keep_tp * 100))
    for run, g in d_all.groupby("run"):
        v, t = g[g["role"] == "val"], g[g["role"] == "test"]
        if len(v) == 0 or (v["label"] == "TP").sum() < 5:
            continue
        thr = np.quantile(v.loc[v["label"] == "TP", "score"], 1 - a.keep_tp)
        tp, fp = t[t["label"] == "TP"]["score"], t[t["label"] == "FP"]["score"]
        tot["tp"] += len(tp); tot["tp_kept"] += int((tp >= thr).sum())
        tot["fp"] += len(fp); tot["fp_pass"] += int((fp >= thr).sum())
        print(f"    {run:30s} TPs kept {np.mean(tp >= thr) if len(tp) else float('nan'):.3f}   FPs passed {np.mean(fp >= thr) if len(fp) else float('nan'):.3f}")
    if tot["tp"] and tot["fp"]:
        print("  pooled by counts: TPs kept %.3f (%d/%d)   FPs passed %.3f (%d/%d)" %
              (tot["tp_kept"] / tot["tp"], tot["tp_kept"], tot["tp"], tot["fp_pass"] / tot["fp"], tot["fp_pass"], tot["fp"]))
print("\nBaseline to beat: the word-count models in scripts/baselines.py; agent reference ~0.064 pass-through.")
