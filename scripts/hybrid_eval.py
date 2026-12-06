"""Hybrid filter = released agent verdict + a cheap text model (gradient boosting on word counts),
evaluated leave-one-category-out with full nesting. POST-HOC extension, not part of the planned design.

For each held-out category c (the TEST category, used only for the final scoring):
  training side T = the 10 other categories, minus the same 10% validation slice as baselines.py / train_codebert.py.
  1. outer model: gradient boosting trained on T, scores the test category.
  2. inner scores: for every training category c2, a model trained on T without c2 scores c2's cases.
     So every training-side case has an OUT-OF-CATEGORY score, which mimics the situation at test time.
  3. stacker: logistic regression on [agent called TP, agent confidence score, model logit,
     called x logit], fitted on the training-side cases with their inner scores.
     The agent needs no training: its verdicts are fixed by the released artifact.
  4. two operating rules, both computed on training-side out-of-category scores only:
       T77: keep 77.75% of the TP cases (the agent's overall retention in the base paper);
       TAG: keep as many TP cases as the AGENT itself keeps on the training-side cases ("match the agent").
     These two rules were fixed before the second one was run. NO further variants will be tried:
     more variants would amount to tuning on the test categories.
Reported: achieved TP retention and FP pass-through, per category and pooled by counts, plus a paired
bootstrap over cases for the differences from the agent (case sampling only: it does not cover
training randomness or the choice of the 11 categories).

Usage:
  python3 scripts/hybrid_eval.py --csv ~/sifting-noise/work/dataset.csv \
      --agent ~/sifting-noise/work/agent_verdicts.csv --runs ~/sifting-noise/work/runs \
      --out ~/sifting-noise/work/hybrid_scores.csv
Stress test (pre-specified on 2026-12-06, see docs/log.md): add  --drop-markers 6  to remove the tokens that
point the same way in 6 or more categories from the word-count features, and write to a different --out file.
"""
import argparse, os, time
import numpy as np
import pandas as pd
from scipy.sparse import hstack, csr_matrix
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.feature_extraction.text import CountVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.preprocessing import StandardScaler

ap = argparse.ArgumentParser()
ap.add_argument("--csv", required=True)
ap.add_argument("--agent", required=True, help="agent_verdicts.csv written by agent_verdicts.py --out")
ap.add_argument("--runs", default=None, help="folder with preds_both_loco_*.csv, only to check the validation slices")
ap.add_argument("--out", default=None, help="optional per-case file (keep it outside the repo)")
ap.add_argument("--seed", type=int, default=0)
ap.add_argument("--val-frac", type=float, default=0.1)
ap.add_argument("--keep-tp", type=float, default=0.7775)
ap.add_argument("--boot", type=int, default=2000)
ap.add_argument("--drop-markers", type=int, default=0,
                help="stress test: remove from the word-count features every token that points the same way "
                     "in at least this many categories (0 = off)")
a = ap.parse_args()

df = pd.read_csv(a.csv, keep_default_na=False)
df = df[df["has_code"].astype(str).str.lower() == "true"].reset_index(drop=True)
ag = pd.read_csv(a.agent)[["case_id", "verdict", "confidence_score"]]
df = df.merge(ag, on="case_id", how="left")
if df["verdict"].isna().any():
    raise SystemExit("some cases have no agent verdict")
y = (df["label"] == "TP").astype(int).values
called = (df["verdict"] == "TP").astype(float).values
agent_score = np.where(called == 1, df["confidence_score"].values, 1 - df["confidence_score"].values)
catv = df["category"].values
cats = sorted(set(catv))
TOKEN = r"[A-Za-z_][A-Za-z0-9_]+"


def find_markers(min_cats, min_present=30, min_cat_cases=5, purity=0.9):
    """Tokens that point the same way (TP share >= purity or <= 1 - purity, with >= min_cat_cases cases)
    in at least min_cats categories. Same definition as marker_audit.py part 1, computed on all cases."""
    cv = CountVectorizer(token_pattern=TOKEN, binary=True, min_df=min_present, lowercase=False)
    X = cv.fit_transform(df["alert_text"] + "\n" + df["code_window"]).toarray().astype(np.int32)
    pres = np.stack([X[catv == c].sum(0) for c in cats])
    tpc = np.stack([X[(catv == c) & (y == 1)].sum(0) for c in cats])
    pur = tpc / np.maximum(pres, 1)
    big = pres >= min_cat_cases
    n_dir = np.maximum(((pur >= purity) & big).sum(0), ((pur <= 1 - purity) & big).sum(0))
    return sorted(cv.get_feature_names_out()[n_dir >= min_cats])


DROP = find_markers(a.drop_markers) if a.drop_markers else []
if DROP:
    print(f"MARKER-REMOVAL STRESS TEST: dropping {len(DROP)} tokens that point the same way in >= "
          f"{a.drop_markers} categories:\n  " + ", ".join(DROP), flush=True)

TOOLS = ["CodeQL", "Semgrep", "Joern", "Sonarqube"]


def numeric(d):
    cols = {t: d["tools"].str.contains(t).astype(float) for t in TOOLS}
    for k in ("n_tools", "n_findings", "n_code_lines", "n_window_lines"):
        cols[k] = d[k].astype(float)
    cols["alert_chars"] = d["alert_text"].str.len().astype(float)
    cols["window_chars"] = d["code_window"].str.len().astype(float)
    return pd.DataFrame(cols).values


def gb_scores(train_i, score_i):
    """Same features and fixed settings as the 'gb features' row of baselines.py."""
    tr, sc = df.iloc[train_i], df.iloc[score_i]
    ptr, psc = [], []
    for c in ["alert_text", "code_window"]:
        v = CountVectorizer(token_pattern=TOKEN, min_df=5, max_features=1500, lowercase=False,
                            stop_words=DROP or None)
        ptr.append(v.fit_transform(tr[c])); psc.append(v.transform(sc[c]))
    ptr.append(csr_matrix(numeric(tr))); psc.append(csr_matrix(numeric(sc)))
    m = HistGradientBoostingClassifier(max_iter=200, learning_rate=0.05, max_depth=4,
                                       l2_regularization=1.0, random_state=a.seed)
    m.fit(hstack(ptr).toarray().astype(np.float32), y[train_i])
    return m.predict_proba(hstack(psc).toarray().astype(np.float32))[:, 1]


def val_slice(tr_idx):
    """Identical to baselines.py / train_codebert.py."""
    rs_v = np.random.RandomState(a.seed)
    v = []
    for lab in (0, 1):
        pool = tr_idx[y[tr_idx] == lab]
        v.extend(rs_v.choice(pool, int(round(len(pool) * a.val_frac)), replace=False))
    val_idx = np.array(sorted(v), dtype=int)
    return np.setdiff1d(tr_idx, val_idx), val_idx


def logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def feats(idx, p):
    lg = logit(p)
    return np.c_[called[idx], agent_score[idx], lg, called[idx] * lg]


def frac(n, d):
    return n / d if d else float("nan")


rows, coefs = [], []
t0 = time.time()
for c in cats:
    te = np.where(catv == c)[0]
    T = np.where(catv != c)[0]
    tr, va = val_slice(T)
    if a.runs:
        p = pd.read_csv(os.path.join(a.runs, f"preds_both_loco_{c}.csv"))
        if set(p[p["role"] == "val"]["case_id"]) != set(df["case_id"].values[va]):
            raise SystemExit(f"validation slice for {c} differs from the CodeBERT run")
    s_te = gb_scores(tr, te)
    inner = np.full(len(df), np.nan)
    for c2 in sorted(set(catv[T])):
        fit_i = tr[catv[tr] != c2]
        sc_i = np.concatenate([tr[catv[tr] == c2], va[catv[va] == c2]])
        inner[sc_i] = gb_scores(fit_i, sc_i)
    cal = np.concatenate([tr, va])
    assert not np.isnan(inner[cal]).any()
    ycal = y[cal]
    keep_ag = called[cal][ycal == 1].mean()          # the agent's own TP retention on the training side
    Xc = feats(cal, inner[cal])
    scl = StandardScaler().fit(Xc)
    st = LogisticRegression(C=1.0, max_iter=2000).fit(scl.transform(Xc), ycal)
    coefs.append(st.coef_[0])
    h_cal = st.predict_proba(scl.transform(Xc))[:, 1]
    h_te = st.predict_proba(scl.transform(feats(te, s_te)))[:, 1]
    q = lambda s, k: np.quantile(s[ycal == 1], 1 - k)
    thr = {"model_t77": q(inner[cal], a.keep_tp), "model_tag": q(inner[cal], keep_ag),
           "hybrid_t77": q(h_cal, a.keep_tp), "hybrid_tag": q(h_cal, keep_ag)}
    for i, ci in enumerate(te):
        rows.append({"case_id": df["case_id"].iat[ci], "category": c, "label": df["label"].iat[ci], "y": y[ci],
                     "agent": int(called[ci]), "agent_score": agent_score[ci], "gb": s_te[i], "hybrid": h_te[i],
                     "model_t77": int(s_te[i] >= thr["model_t77"]), "model_tag": int(s_te[i] >= thr["model_tag"]),
                     "hybrid_t77": int(h_te[i] >= thr["hybrid_t77"]), "hybrid_tag": int(h_te[i] >= thr["hybrid_tag"]),
                     "keep_ag_train": keep_ag})
    print(f"  {c:13s} done  agent retention on training side {keep_ag:.3f}  [{time.time() - t0:.0f}s]", flush=True)

o = pd.DataFrame(rows)
yy = o["y"].values


def cnt(g, col):
    t, f = g[g["y"] == 1], g[g["y"] == 0]
    return np.array([t[col].sum(), len(t), f[col].sum(), len(f)])


def table(title, arms):
    print(f"\n{title}\n(each cell: TPs kept / FPs passed on the held-out category)")
    print(f"{'held-out':13s} {'n':>4s} | " + " | ".join(f"{n:^15s}" for n, _ in arms))
    tot = {col: np.zeros(4, int) for _, col in arms}
    for cat in cats:
        g = o[o["category"] == cat]
        cells = []
        for n, col in arms:
            r = cnt(g, col); tot[col] += r
            cells.append(f"{frac(r[0], r[1]):.3f} / {frac(r[2], r[3]):.3f}".center(15))
        print(f"{cat:13s} {len(g):4d} | " + " | ".join(cells))
    print("POOLED BY COUNTS")
    for n, col in arms:
        r = tot[col]
        print(f"  {n:36s} TPs kept {frac(r[0], r[1]):.3f} ({r[0]}/{r[1]})   FPs passed {frac(r[2], r[3]):.3f} ({r[2]}/{r[3]})")


table(f"RULE T77: threshold keeps {a.keep_tp:.2%} of training-side TPs (out-of-category scores)",
      [("agent verdict", "agent"), ("model alone", "model_t77"), ("agent + model (hybrid)", "hybrid_t77")])
table("RULE TAG: threshold keeps as many training-side TPs as the agent does",
      [("agent verdict", "agent"), ("model alone", "model_tag"), ("agent + model (hybrid)", "hybrid_tag")])

auc = np.array([[roc_auc_score(g["y"], g[s]) for s in ("agent_score", "gb", "hybrid")]
                for _, g in o.groupby("category")])
print(f"\nmean per-category AUC: agent {auc[:, 0].mean():.3f}  model {auc[:, 1].mean():.3f}  hybrid {auc[:, 2].mean():.3f}"
      "   (agent AUC is derived from a coarse confidence score)")
for col in ("hybrid_t77", "hybrid_tag"):
    veto, resc = (o["agent"] == 1) & (o[col] == 0), (o["agent"] == 0) & (o[col] == 1)
    print(f"{col}: vs the agent's verdicts, vetoed {int((veto & (yy == 0)).sum())} FP + {int((veto & (yy == 1)).sum())} TP; "
          f"rescued {int((resc & (yy == 1)).sum())} TP + {int((resc & (yy == 0)).sum())} FP")
print("mean standardized stacker weights [called, agent score, logit, called x logit]: "
      + " ".join(f"{w:.2f}" for w in np.mean(coefs, axis=0)))

rng = np.random.RandomState(0)
n = len(o)
idx = rng.randint(0, n, size=(a.boot, n))


def rates(col):
    d, yb = o[col].values[idx], yy[idx]
    return (d * (yb == 1)).sum(1) / (yb == 1).sum(1), (d * (yb == 0)).sum(1) / (yb == 0).sum(1)


b_tp, b_fp = rates("agent")
print(f"\nPAIRED BOOTSTRAP vs the agent ({a.boot} resamples of cases; percentage points, mean [95% interval])")
for name, col in [("model alone, T77", "model_t77"), ("hybrid, T77", "hybrid_t77"),
                  ("model alone, TAG", "model_tag"), ("hybrid, TAG", "hybrid_tag")]:
    tp, fp = rates(col)
    dt, df_ = (tp - b_tp) * 100, (fp - b_fp) * 100
    print(f"  {name:20s} change in TPs kept {dt.mean():+5.1f} [{np.percentile(dt, 2.5):+5.1f}, {np.percentile(dt, 97.5):+5.1f}]   "
          f"change in FPs passed {df_.mean():+5.1f} [{np.percentile(df_, 2.5):+5.1f}, {np.percentile(df_, 97.5):+5.1f}]")

thr_or = np.quantile(o["hybrid"].values[yy == 1], 1 - a.keep_tp)
r = np.array([(o["hybrid"].values[yy == 1] >= thr_or).sum(), (yy == 1).sum(), (o["hybrid"].values[yy == 0] >= thr_or).sum(), (yy == 0).sum()])
print(f"\nREFERENCE ONLY (oracle, threshold set on pooled TEST scores, not deployable): hybrid keeps "
      f"{frac(r[0], r[1]):.3f} of TPs and passes {frac(r[2], r[3]):.3f} of FPs ({r[2]}/{r[3]})")
if a.out:
    o.to_csv(a.out, index=False)
    print("saved", a.out)
print("DONE")
