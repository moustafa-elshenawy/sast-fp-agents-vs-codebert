"""Cost and effort of the released agent runs (SWE-agent + Claude Sonnet 4), read from the saved trajectories.

Each case folder holds trajectories/<...>/<id>.traj, a JSON file whose info.model_stats has instance_cost (US dollars,
as logged by SWE-agent at run time with its own price table), tokens_sent, tokens_received and api_calls.
Nothing is re-run. Used only for the cost remark in Section III; wall-clock time is not recorded here.

Usage:
  python3 scripts/agent_cost.py --data-dir ~/sifting-noise/data/artifact-data/shared
"""
import argparse, glob, json, os
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("--data-dir", required=True, help="the artifact's 'shared' folder")
ap.add_argument("--run", default="claude-sonnet-4-20250514/swe-agent")
a = ap.parse_args()

rows = {"FP": [], "TP": []}
missing = 0
for pool, lab in (("owasp_fp", "FP"), ("owasp_tp", "TP")):
    for case in sorted(glob.glob(os.path.join(a.data_dir, pool, "runs", a.run, "*"))):
        trajs = glob.glob(os.path.join(case, "trajectories", "**", "*.traj"), recursive=True)
        if len(trajs) != 1:
            missing += 1
            continue
        st = json.load(open(trajs[0])).get("info", {}).get("model_stats", {})
        if "instance_cost" not in st:
            missing += 1
            continue
        rows[lab].append((st["instance_cost"], st["tokens_sent"], st["tokens_received"], st["api_calls"]))


def line(name, r):
    r = np.array(r, dtype=float)
    return (f"{name:10s} n={len(r):5d}  cost per case: mean ${r[:, 0].mean():.3f}  median ${np.median(r[:, 0]):.3f}  "
            f"min ${r[:, 0].min():.3f}  max ${r[:, 0].max():.3f}  total ${r[:, 0].sum():.0f}   "
            f"mean tokens sent {r[:, 1].mean():,.0f}  received {r[:, 2].mean():,.0f}  mean API calls {r[:, 3].mean():.1f}")


print(f"cases without readable cost: {missing}")
print(line("FP cases", rows["FP"]))
print(line("TP cases", rows["TP"]))
print(line("ALL", rows["FP"] + rows["TP"]))
