"""Cheap shortcut baselines on the masked dataset. NO CodeBERT, no GPU.
Purpose: how much of the label can be predicted from things that are NOT
real understanding of the code (tool counts, lengths, rule names, template wording)?
Anything a model trained on these does well, CodeBERT could also learn as a shortcut.

Usage: python3 scripts/baselines.py --csv ~/sifting-noise/work/dataset.csv
Needs: pip install scikit-learn pandas numpy
Metrics are out-of-fold (every case is scored by a model that never saw it).
Sections A and B set the threshold on the pooled test scores (optimistic).
Section C uses the same per-category split and validation-slice threshold as train_codebert.py.
"""
import argparse
import numpy as np
import pandas as pd
from scipy.sparse import hstack, csr_matrix
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.model_selection import StratifiedKFold, GroupKFold
from sklearn.metrics import roc_auc_score, accuracy_score

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True)
ap.add_argument("--folds", type=int, default=5)
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--keep-tp", type=float, default=0.7775,
                help="TP retention for the matched operating point (SWE-agent+Claude kept 77.75%%)")
ap.add_argument("--val-frac", type=float, default=0.1,
                help="validation slice of the training side for section C (same as train_codebert.py)")
ap.add_argument("--detail", nargs="*", default=["alert + code", "gb features"],
                help="feature sets to print per category in section C")
a = ap.parse_args()

df = pd.read_csv(a.csv, keep_default_na=False)
df = df[df["has_code"].astype(str).str.lower() == "true"].reset_index(drop=True)
y = (df["label"] == "TP").astype(int).values
print(f"{len(df)} cases, {y.sum()} TP, {(1-y).sum()} FP, chance accuracy {max(y.mean(),1-y.mean()):.3f}\n")

# ---- feature builders (each returns train/test matrices; fit on train only) ----
TOOLS = ["CodeQL", "Semgrep", "Joern", "Sonarqube"]
def numeric(d, with_len):
    cols = {t: d["tools"].str.contains(t).astype(float) for t in TOOLS}
    cols["n_tools"] = d["n_tools"].astype(float)
    if with_len:
        cols["n_findings"] = d["n_findings"].astype(float)
        cols["n_code_lines"] = d["n_code_lines"].astype(float)
        cols["n_window_lines"] = d["n_window_lines"].astype(float)
        cols["alert_chars"] = d["alert_text"].str.len().astype(float)
        cols["window_chars"] = d["code_window"].str.len().astype(float)
    X = pd.DataFrame(cols).values
    return X

def make(kind):
    def f(tr, te):
        if kind == "gb features":
            # word counts (top 1500 per field, fit on train) + tool/length numbers, dense for boosting
            parts_tr, parts_te = [], []
            for c in ["alert_text", "code_window"]:
                v = CountVectorizer(token_pattern=r"[A-Za-z_][A-Za-z0-9_]+", min_df=5,
                                    max_features=1500, lowercase=False)
                parts_tr.append(v.fit_transform(tr[c])); parts_te.append(v.transform(te[c]))
            parts_tr.append(csr_matrix(numeric(tr, True))); parts_te.append(csr_matrix(numeric(te, True)))
            return (hstack(parts_tr).toarray().astype(np.float32),
                    hstack(parts_te).toarray().astype(np.float32))
        if kind in ("tools", "tools+lengths"):
            Xtr, Xte = numeric(tr, kind == "tools+lengths"), numeric(te, kind == "tools+lengths")
            mu, sd = Xtr.mean(0), Xtr.std(0) + 1e-9
            return (Xtr - mu) / sd, (Xte - mu) / sd
        txt = {"alert text": "alert_text", "code window": "code_window"}
        parts_tr, parts_te = [], []
        cols = ["alert_text", "code_window"] if kind == "alert + code" else [txt[kind]]
        for c in cols:
            v = TfidfVectorizer(token_pattern=r"[A-Za-z_][A-Za-z0-9_]+", ngram_range=(1, 2),
                                min_df=3, sublinear_tf=True)
            parts_tr.append(v.fit_transform(tr[c])); parts_te.append(v.transform(te[c]))
        return hstack(parts_tr).tocsr(), hstack(parts_te).tocsr()
    return f

def op_point(y_true, score, keep_tp):
    """Residual FP pass-through when the threshold keeps `keep_tp` of the TPs."""
    thr = np.quantile(score[y_true == 1], 1 - keep_tp)
    passed = (score[y_true == 0] >= thr).mean()
    return passed

def run(kind, splitter, groups=None):
    oof = np.zeros(len(df))
    for tr_i, te_i in splitter.split(df, y, groups):
        tr, te = df.iloc[tr_i], df.iloc[te_i]
        Xtr, Xte = make(kind)(tr, te)
        if kind == "gb features":   # fixed settings, no tuning on test folds
            m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=4,
                                               l2_regularization=1.0, random_state=a.seed)
        else:
            m = LogisticRegression(max_iter=2000, C=1.0)
        m.fit(Xtr, y[tr_i]); oof[te_i] = m.predict_proba(Xte)[:, 1]
    return oof

kinds = ["tools", "tools+lengths", "alert text", "code window", "alert + code", "gb features"]
skf = StratifiedKFold(a.folds, shuffle=True, random_state=a.seed)
print("A) random 5-fold (test cases have look-alike siblings in training)")
print(f"{'features':16s} {'AUC':>6s} {'acc':>6s}  FP pass-through at {a.keep_tp:.1%} TP kept")
for k in kinds:
    o = run(k, skf)
    print(f"{k:16s} {roc_auc_score(y,o):6.3f} {accuracy_score(y,o>=.5):6.3f}  {op_point(y,o,a.keep_tp):.3f}")

print("\nB) leave-one-category-out (whole CWE family unseen in training)")
g = df["category"].values
gkf = GroupKFold(n_splits=len(set(g)))
print(f"{'features':16s} {'AUC':>6s} {'acc':>6s}  FP pass-through at {a.keep_tp:.1%} TP kept")
for k in kinds:
    o = run(k, gkf, g)
    print(f"{k:16s} {roc_auc_score(y,o):6.3f} {accuracy_score(y,o>=.5):6.3f}  {op_point(y,o,a.keep_tp):.3f}")

# ---- C) same protocol as train_codebert.py / evaluate_runs.py ----
# Per held-out category: carve the validation slice EXACTLY as train_codebert.py does
# (RandomState(seed), val_frac of each label from the training side), fit on the rest,
# set the threshold on validation TP scores, apply it to the held-out category.
# Same train/val/test cases as the CodeBERT run for that category, so rows are comparable.
def val_slice(tr_idx):
    rs_v = np.random.RandomState(a.seed)
    v = []
    for lab in (0, 1):
        pool = tr_idx[y[tr_idx] == lab]
        v.extend(rs_v.choice(pool, int(round(len(pool) * a.val_frac)), replace=False))
    val_idx = np.array(sorted(v), dtype=int)
    return np.setdiff1d(tr_idx, val_idx), val_idx

def fit_score(kind, tr_i, sc_i):
    Xtr, Xsc = make(kind)(df.iloc[tr_i], df.iloc[sc_i])
    if kind == "gb features":
        m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=4,
                                           l2_regularization=1.0, random_state=a.seed)
    else:
        m = LogisticRegression(max_iter=2000, C=1.0)
    m.fit(Xtr, y[tr_i]); return m.predict_proba(Xsc)[:, 1]

print(f"\nC) leave-one-category-out, threshold from a {a.val_frac:.0%} validation slice of the training side")
print("   (same split and threshold rule as train_codebert.py; aim: keep "
      f"{a.keep_tp:.1%} of TPs; 'kept'/'passed' are what was ACHIEVED on the held-out category)")
cats = sorted(df["category"].unique())
summary = []
for k in kinds:
    rows, tot = [], np.zeros(4, dtype=int)  # tp_kept, tp, fp_pass, fp
    for c in cats:
        te_i = np.where(df["category"] == c)[0]
        tr_i, va_i = val_slice(np.where(df["category"] != c)[0])
        s = fit_score(k, tr_i, np.concatenate([te_i, va_i]))
        st, sv = s[:len(te_i)], s[len(te_i):]
        yt, yv = y[te_i], y[va_i]
        thr = np.quantile(sv[yv == 1], 1 - a.keep_tp)
        tp_kept, fp_pass = int((st[yt == 1] >= thr).sum()), int((st[yt == 0] >= thr).sum())
        tot += [tp_kept, (yt == 1).sum(), fp_pass, (yt == 0).sum()]
        rows.append((c, len(te_i), roc_auc_score(yt, st), op_point(yt, st, a.keep_tp),
                     tp_kept / (yt == 1).sum(), fp_pass / (yt == 0).sum()))
    summary.append((k, np.mean([r[2] for r in rows]), tot))
    if k in a.detail:
        print(f"\n  {k}")
        print(f"  {'category':13s} {'n':>4s} {'AUC':>6s}  {'pass@oracle':>11s}  {'TPs kept':>8s} {'FPs passed':>10s}")
        for c, n, auc, orc, kept, passed in rows:
            print(f"  {c:13s} {n:4d} {auc:6.3f}  {orc:11.3f}  {kept:8.3f} {passed:10.3f}")
print(f"\n  summary over all {len(cats)} categories ('oracle' = threshold set on the category's own test scores)")
print(f"  {'features':16s} {'mean cat AUC':>12s}  {'TPs kept (pooled counts)':>26s}  {'FPs passed (pooled counts)':>27s}")
for k, mauc, (tk, tp, fpp, fp) in summary:
    print(f"  {k:16s} {mauc:12.3f}  {tk/tp:8.3f} ({tk:4d}/{tp:4d})        {fpp/fp:8.3f} ({fpp:4d}/{fp:4d})")

print("\nReference (base paper, SWE-agent + Claude Sonnet 4): FP pass-through about 0.064 "
      "(83 of 1,303) with 77.75% of TPs kept.")
print("These baselines are shortcut checks, not the comparison. Read AUC first: near 0.5 = no shortcut signal.")
