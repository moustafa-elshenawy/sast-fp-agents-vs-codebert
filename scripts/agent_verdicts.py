"""Read the released agent verdicts (SWE-agent + Claude Sonnet 4) from the artifact and
score them per category on the same cases as the CodeBERT runs.

Usage:
  python3 scripts/agent_verdicts.py \
      --data-dir ~/sifting-noise/data/artifact-data/shared \
      --csv ~/sifting-noise/work/dataset.csv \
      --out ~/sifting-noise/work/agent_verdicts.csv

Source (checked against the files, 2026-12-01): one JSON per case at
  owasp_{fp,tp}/runs/claude-sonnet-4-20250514/swe-agent/<case>/agent-swe-agent-triage-result.json
with keys label ("TP"/"FP"), confidence, confidence_score, reason, evidence, agent, case_id.
Expected totals (base paper): FP pool 83 of 1,303 judged TP; TP pool 314 of 1,411 judged FP.

"passed" = an FP case the agent called TP (a false alarm that still reaches the analyst).
"kept"   = a TP case the agent called TP (a real vulnerability still reported).
The verdict is binary; the AUC column uses a derived score (confidence if the verdict is TP,
1 - confidence if FP). confidence_score is coarse (mostly 0.9 / 0.95), so that AUC is close to
what the binary verdict alone gives. Treat it as secondary.
"""
import argparse, glob, json, os
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

ap = argparse.ArgumentParser()
ap.add_argument("--data-dir", required=True, help="the artifact's 'shared' folder")
ap.add_argument("--csv", required=True, help="dataset.csv from build_dataset.py")
ap.add_argument("--out", default=None, help="optional per-case CSV (keep it outside the repo)")
ap.add_argument("--run", default="claude-sonnet-4-20250514/swe-agent")
a = ap.parse_args()

rows = []
for pool in ("owasp_fp", "owasp_tp"):
    for f in sorted(glob.glob(os.path.join(a.data_dir, pool, "runs", a.run, "*",
                                           "agent-swe-agent-triage-result.json"))):
        j = json.load(open(f))
        case = os.path.basename(os.path.dirname(f))
        if j.get("case_id") != case:
            raise SystemExit(f"case_id mismatch in {f}")
        if j.get("label") not in ("TP", "FP"):
            raise SystemExit(f"unexpected verdict {j.get('label')!r} in {f}")
        rows.append({"case_id": case, "pool": pool[6:], "verdict": j["label"],
                     "confidence_score": float(j["confidence_score"])})
ag = pd.DataFrame(rows)
if ag["case_id"].duplicated().any():
    raise SystemExit("a case appears in both pools")

df = pd.read_csv(a.csv, keep_default_na=False)
df = df[df["has_code"].astype(str).str.lower() == "true"][["case_id", "label", "category", "cwe"]]
m = df.merge(ag, on="case_id", how="outer", indicator=True)
only_ds, only_ag = (m["_merge"] == "left_only").sum(), (m["_merge"] == "right_only").sum()
print(f"verdicts {len(ag)}, dataset cases {len(df)}, matched {(m['_merge'] == 'both').sum()}, "
      f"dataset-only {only_ds}, verdict-only {only_ag}")
if only_ds or only_ag:
    print("WARNING: case sets differ; scores below use matched cases only")
m = m[m["_merge"] == "both"].drop(columns="_merge")
m["score"] = np.where(m["verdict"] == "TP", m["confidence_score"], 1 - m["confidence_score"])
m["y"] = (m["label"] == "TP").astype(int)
m["called_tp"] = (m["verdict"] == "TP").astype(int)

def line(name, g):
    fp, tp = g[g.y == 0], g[g.y == 1]
    auc = roc_auc_score(g.y, g.score) if g.y.nunique() == 2 else float("nan")
    return (f"{name:13s} {len(g):5d}  {int(fp.called_tp.sum()):4d}/{len(fp):<5d} {fp.called_tp.mean():6.3f}   "
            f"{int(tp.called_tp.sum()):4d}/{len(tp):<5d} {tp.called_tp.mean():6.3f}   {auc:6.3f}")

print(f"\nSWE-agent + Claude Sonnet 4 ({a.run}), verdicts as released")
print(f"{'category':13s} {'n':>5s}  {'FPs passed':>17s}   {'TPs kept':>17s}   {'AUC*':>6s}")
for c, g in m.groupby("category"):
    print(line(c, g))
print(line("ALL", m))
print("\nFP pass-through above uses the 1,303 alerted FP cases as denominator "
      "(the base paper reports 83/1,325 = 6.3% over all non-vulnerable cases).")
print("* AUC from a derived score (verdict x confidence); confidence is coarse, so this is secondary.")

if a.out:
    m[["case_id", "label", "category", "cwe", "verdict", "confidence_score", "score"]].to_csv(a.out, index=False)
    print("saved", a.out)
