"""Audit: how much of the label sits in lexical markers that are SHARED across categories?

Why. Leave-one-category-out removes category-specific templates, but the OWASP Benchmark is generated
from helper patterns that (as far as I know, UNVERIFIED) are shared by all categories. If a few tokens that
appear in many categories almost always go with one label, a word-count model can transfer across categories
by reading those markers, without understanding the code. This script measures that, descriptively.

Part 1: tokens that occur (>= 5 cases) in many categories with the same label direction.
Part 2: a trivial marker rule, built per held-out category from the OTHER categories only:
        a token is a marker if it occurs in >= --min-present training cases, in >= --min-cats training
        categories (>= 5 cases each), and the share of TP among its cases is >= --purity (TP marker)
        or <= 1 - --purity (FP marker). A test case is decided if it has markers of one kind only;
        otherwise the rule abstains. Parameters are fixed defaults, not tuned.
Reads: alert_text + code_window (the same fields the word-count baselines use).

Usage:
  python3 scripts/marker_audit.py --csv ~/sifting-noise/work/dataset.csv
"""
import argparse
import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import CountVectorizer

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True)
ap.add_argument("--min-present", type=int, default=30)
ap.add_argument("--min-cats", type=int, default=5)
ap.add_argument("--purity", type=float, default=0.95)
ap.add_argument("--top", type=int, default=15)
a = ap.parse_args()

df = pd.read_csv(a.csv, keep_default_na=False)
df = df[df["has_code"].astype(str).str.lower() == "true"].reset_index(drop=True)
y = (df["label"] == "TP").astype(int).values
cat = df["category"].values
cats = sorted(set(cat))
text = df["alert_text"] + "\n" + df["code_window"]
cv = CountVectorizer(token_pattern=r"[A-Za-z_][A-Za-z0-9_]+", binary=True, min_df=a.min_present, lowercase=False)
X = cv.fit_transform(text).toarray().astype(np.int32)
vocab = cv.get_feature_names_out()
print(f"{len(df)} cases, {len(vocab)} tokens present in >= {a.min_present} cases\n")

pres = np.stack([X[cat == c].sum(0) for c in cats])               # (categories, tokens): cases containing the token
tpc = np.stack([X[(cat == c) & (y == 1)].sum(0) for c in cats])   # of which TP
purity = tpc / np.maximum(pres, 1)
big = pres >= 5
tp_cats = ((purity >= 0.9) & big).sum(0)
fp_cats = ((purity <= 0.1) & big).sum(0)
n_cats = big.sum(0)
total = pres.sum(0)
overall = tpc.sum(0) / np.maximum(total, 1)
order = np.lexsort((-total, -np.maximum(tp_cats, fp_cats)))

print(f"PART 1: tokens with the most consistent label direction across categories (>= 5 cases per category)")
print(f"{'token':34s} {'cats':>4s} {'TP>=.9':>6s} {'FP>=.9':>6s} {'cases':>6s} {'share TP':>8s}")
for j in order[:a.top]:
    print(f"{vocab[j][:34]:34s} {n_cats[j]:4d} {tp_cats[j]:6d} {fp_cats[j]:6d} {total[j]:6d} {overall[j]:8.2f}")

print(f"\nPART 2: marker rule built from the other categories only "
      f"(min present {a.min_present}, min categories {a.min_cats}, purity {a.purity})")
print(f"{'held-out':13s} {'n':>4s} {'TP markers':>10s} {'FP markers':>10s} {'coverage':>9s} {'accuracy on decided':>20s}")
tn = td = tc = 0
for ci, c in enumerate(cats):
    te = cat == c
    present_T = pres.sum(0) - pres[ci]
    tp_T = tpc.sum(0) - tpc[ci]
    ncat_T = (np.delete(pres, ci, axis=0) >= 5).sum(0)
    pur_T = tp_T / np.maximum(present_T, 1)
    ok = (present_T >= a.min_present) & (ncat_T >= a.min_cats)
    tpm, fpm = ok & (pur_T >= a.purity), ok & (pur_T <= 1 - a.purity)
    Xt = X[te]
    has_tp, has_fp = Xt[:, tpm].sum(1) > 0, Xt[:, fpm].sum(1) > 0
    pred = np.where(has_tp & ~has_fp, 1, np.where(has_fp & ~has_tp, 0, -1))
    dec = pred >= 0
    correct = int((pred[dec] == y[te][dec]).sum())
    tn += int(te.sum()); td += int(dec.sum()); tc += correct
    print(f"{c:13s} {int(te.sum()):4d} {int(tpm.sum()):10d} {int(fpm.sum()):10d} {dec.mean():9.3f} "
          f"{(correct / dec.sum() if dec.sum() else float('nan')):20.3f}")
print(f"{'POOLED':13s} {tn:4d} {'':10s} {'':10s} {td / tn:9.3f} {tc / td:20.3f}   ({tc}/{td} decided cases correct)")
print("coverage = share of held-out cases the rule decides; accuracy is over decided cases only.")
