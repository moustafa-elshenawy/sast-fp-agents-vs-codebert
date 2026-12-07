
## 2026-11-15: dataset built, token lengths, shortcut baselines

**Done**
- `scripts/build_dataset.py` reads the artifact (labels from `expectedresults-1.2.csv`, alerts from the task JSONs, code from the SWE-agent+Claude `task.md` files) and writes one table, with test names and category folders masked.
- Result: 2,718 cases = 1,303 in the FP pool (all non-vulnerable) + 1,415 in the TP pool (all vulnerable). No label disagrees with its pool folder. 0 of 30,571 flagged lines point at a blank line, so scanner line numbers match the code.
- 4 TP-pool cases have no saved run folder and therefore no code: BenchmarkTest00119, 01480, 02018, 02588. Excluded from modelling. 2,714 usable (1,411 TP, 1,303 FP).
- Exact-duplicate check: 2,710 unique masked files out of 2,714; 4 files shared by two cases, none with mixed labels.

**Token lengths (microsoft/codebert-base tokenizer, `scripts/token_stats.py`)**
- alert text: median 179 tokens (0.4% over 512). Code window: median 861 (76.6% over 512). Whole file: median 1,469 (98.8% over 512). Alert + window: median 1,057; 87.5% over 512 (FP 81.6%, TP 92.9%).
- Consequence: a plain cut at 512 would hit TP cases more often than FP cases. Input is built with fixed token budgets instead (alert about 120, code about 370, flagged lines first). Share of cases losing content is reported by label by `train_codebert.py`.

**Shortcut baselines (`scripts/baselines.py`, logistic regression, out-of-fold, seed 0, untuned)**

| features | random 5-fold AUC | FP pass-through at 77.75% TP kept | leave-one-category-out AUC | pass-through |
|---|---|---|---|---|
| tool flags + count | 0.670 | 0.582 | 0.581 | 0.592 |
| + lengths and counts | 0.796 | 0.316 | 0.739 | 0.373 |
| alert text (word counts) | 0.910 | 0.166 | 0.774 | 0.287 |
| code window (word counts) | 0.978 | 0.018 | 0.770 | 0.452 |
| alert + code | 0.987 | 0.005 | 0.843 | 0.190 |

Reference: base paper best agent (SWE-agent + Claude Sonnet 4) about 0.064 pass-through (83 of 1,303) at 77.75% of TPs kept (not the same evaluation setup).

**Decisions**
- Random split results are reported as in-distribution only. The headline test is leave-one-category-out, with Vul4J (50 alerts) as the outside-the-benchmark check.
- Every CodeBERT result is compared with the word-count baselines, not only with the agents. Code-only and alert-only CodeBERT runs are kept as shortcut controls.
- Recipe is fixed in advance (3 epochs, lr 2e-5, effective batch 16) so nothing is tuned on test data.

**Next**: rebuild dataset with `flag_lines` and `header_offset` columns, timing test of `scripts/train_codebert.py` on the M1, then decide how many folds are affordable (fallback: CodeBERT embeddings + logistic regression).

## 2026-12-01: gradient-boosting baseline, LOCO status check

**Done**
- `scripts/baselines.py` now includes the `gb features` row: histogram gradient boosting (200 iterations, learning rate 0.05, max depth 4, L2 1.0; fixed, not tuned) on plain word counts (top 1,500 tokens per field, min_df 5, fit on the training side) plus tool flags and length features. The earlier commit `0d3b58f` named this baseline but did not include the file; this entry adds it.
- Ran on the real data (2,714 cases). The five earlier rows reproduced exactly. Output saved outside the repo at `work/baselines/baselines_gb_2026-12-01.txt`.

| features | random 5-fold AUC | FP pass-through at 77.75% TP kept | leave-one-category-out AUC | pass-through |
|---|---|---|---|---|
| gb features | 0.997 | 0.001 | 0.914 | 0.075 |

- Correction to the 2026-11-15 table: the logistic-regression text rows use TF-IDF on single words and word pairs, not plain word counts. Only `gb features` uses plain counts.

**Caveats (PRELIMINARY: one seed, untuned)**
- The threshold for the pass-through column is set on the pooled out-of-fold test scores, which is optimistic. CodeBERT is scored with a threshold from a training-side validation slice, so the two columns are not yet comparable.
- The pooled LOCO number mixes calibrations across the 11 held-out categories; per-category numbers are not printed yet.
- Do not set 0.075 next to the agent's 0.064 (83 of 1,303): different threshold rule, and the agent saw the whole code base while this model sees a masked window.
- Reading: a model that reads word counts, not program meaning, reaches AUC 0.914 on whole unseen categories. Much of the label is predictable from surface wording even across categories.

**CodeBERT LOCO status (`--inputs both`)**
- Done (all Nov 16): xpathi, ldapi, securecookie, trustbound, pathtraver, cmdi (cmdi was restarted once and finished cleanly). crypto started but was stopped before finishing. Remaining: crypto, hash, xss, sqli, weakrand.
- On the 6 done: pooled AUC 0.737, mean per-category AUC 0.770 (securecookie lowest at 0.595).
- The validation-slice threshold did not transfer to held-out categories: cmdi and trustbound kept 0% of TPs (every alert rejected), securecookie kept 25%. Pooled by counts: 126/420 TPs kept (0.300), 45/382 FPs passed (0.118). This calibration shift is a result to report, not to hide.

**Next**
- Give `baselines.py` per-category output and the same validation-slice threshold rule as `train_codebert.py`, so both arms are scored the same way.
- Finish the 5 remaining LOCO runs, then rerun `evaluate_runs.py`.

## 2026-12-01 (later): baselines scored with the CodeBERT protocol

**Done**
- `scripts/baselines.py` section C: per held-out category, the validation slice is carved exactly as in `train_codebert.py` (RandomState(seed), 10% of each label from the training side). The model is fit on the rest, the threshold is set at the 22.25% quantile of validation TP scores, and it is applied to the held-out category. Validation case IDs were checked against the saved CodeBERT predictions for all 6 finished categories: identical.
- Sections A and B reproduced exactly. Output saved outside the repo at `work/baselines/baselines_valthr_2026-12-01.txt`.

**Results (PRELIMINARY: one seed, untuned)**

Validation-slice threshold, pooled by counts over all 11 categories (aim: keep 77.75% of TPs):

| features | mean per-category AUC | TPs kept | FPs passed |
|---|---|---|---|
| alert + code (LR, TF-IDF) | 0.874 | 0.511 (721/1411) | 0.052 (68/1303) |
| gb features | 0.932 | 0.393 (554/1411) | 0.023 (30/1303) |

Per-category AUC on the 6 categories CodeBERT has finished:

| category | CodeBERT (both) | LR alert + code | gb features |
|---|---|---|---|
| cmdi | 0.736 | 0.826 | 0.882 |
| ldapi | 0.825 | 0.986 | 0.991 |
| pathtraver | 0.811 | 0.989 | 0.997 |
| securecookie | 0.595 | 0.663 | 1.000 |
| trustbound | 0.723 | 0.961 | 0.960 |
| xpathi | 0.930 | 1.000 | 1.000 |

**Reading**
- The threshold-transfer failure is not specific to CodeBERT: every model is miscalibrated on an unseen category (gb kept 0% of TPs on weakrand, 2% on trustbound, 100% on securecookie). The low FP pass rates come with large TP losses, so none of these rows can be set next to the agent's 0.064 at 77.75% TPs kept.
- On the 6 finished categories, both word-count baselines have higher AUC than CodeBERT on every category. Five categories are still missing; do not state this as a final result.
- AUCs of 1.000 (securecookie, xpathi) and near 1.000 (sqli, pathtraver) point to template wording that still reveals the label after masking. To be investigated, not reported as a success.

**Next**
- Finish the 5 remaining CodeBERT LOCO runs (crypto, hash, xss, sqli, weakrand), then compare per category.
- Optional: inspect which gb features drive the near-perfect categories.

## 2026-12-01 (later): released agent verdicts per category

**Done**
- `scripts/agent_verdicts.py` reads `agent-swe-agent-triage-result.json` for every case (keys: label, confidence, confidence_score, reason, evidence, agent, case_id; checked against the files) and joins it to `dataset.csv`. All 2,714 cases matched, none missing on either side. Per-case output saved outside the repo at `work/agent_verdicts.csv`.
- The 4 excluded TP cases (BenchmarkTest00119, 01480, 02018 crypto; 02588 xss) are exactly the 4 with no SWE-agent + Claude run folder, so both arms use the same 1,411 TP and 1,303 FP cases.
- Totals reproduce the base paper: FPs passed 83/1,303 (0.064; the paper's 6.3% uses 1,325), TPs kept 1,097/1,411 (0.7775). Per-CWE miss rates reproduce the paper exactly: crypto 98/127 = 77.17%, hash 109/129 = 84.50%, trustbound 64/83 = 77.11%.

| category | FPs passed | TPs kept | AUC* |
|---|---|---|---|
| cmdi | 2/123 (0.016) | 123/126 (0.976) | 0.996 |
| crypto | 47/116 (0.405) | 29/127 (0.228) | 0.422 |
| hash | 2/107 (0.019) | 20/129 (0.155) | 0.552 |
| ldapi | 1/32 (0.031) | 27/27 (1.000) | 0.974 |
| pathtraver | 3/133 (0.023) | 125/133 (0.940) | 0.965 |
| securecookie | 10/31 (0.323) | 18/36 (0.500) | 0.624 |
| sqli | 2/232 (0.009) | 269/272 (0.989) | 0.993 |
| trustbound | 0/43 (0.000) | 19/83 (0.229) | 0.840 |
| weakrand | 11/275 (0.040) | 208/218 (0.954) | 0.972 |
| xpathi | 0/20 (0.000) | 15/15 (1.000) | 1.000 |
| xss | 5/191 (0.026) | 244/245 (0.996) | 0.989 |
| ALL | 83/1,303 (0.064) | 1,097/1,411 (0.777) | 0.904 |

\* AUC from a derived score (confidence if verdict TP, 1 - confidence if FP). confidence_score is coarse (2,571 of 2,714 are 0.9 or 0.95), so this AUC is secondary; the verdict counts are the primary agent numbers.

**Reading (hypothesis, not a result)**
- The agent is near-perfect on the injection categories and weak on crypto, hash, trustbound and securecookie. On the finished categories the word-count baselines are strongest exactly there (gb AUC: securecookie 1.000, crypto 0.872, hash 0.864). In these categories the vulnerability often hinges on a single token (algorithm name, `setSecure(true)`), which word counts can capture legitimately. To be checked with feature inspection and the full CodeBERT LOCO runs before any claim.

**Next**
- Finish CodeBERT LOCO (crypto, hash, xss, sqli, weakrand running), then build the per-category three-arm table for Section IV.

## 2026-12-01 (later): CodeBERT leave-one-category-out complete (11 of 11)

**Done**
- Remaining runs finished cleanly (crypto, hash, xss, sqli, weakrand; "TEST" and "saved" present for each, no errors). The Mac slept overnight with the lid closed (`caffeinate -i` does not prevent lid sleep); training paused and resumed, so the logged wall-clock times for xss include sleep. Results are unaffected.
- `evaluate_runs.py` over all 11: pooled AUC 0.722, mean per-category AUC 0.766. Validation-slice threshold, pooled by counts: TPs kept 526/1,411 (0.373), FPs passed 215/1,303 (0.165).

**Three-arm comparison, per held-out category (PRELIMINARY: one seed, untuned)**

| category | agent FPs passed / TPs kept | agent AUC* | CodeBERT AUC | LR alert+code AUC | gb AUC |
|---|---|---|---|---|---|
| cmdi | 0.016 / 0.976 | 0.996 | 0.736 | 0.826 | 0.882 |
| crypto | 0.405 / 0.228 | 0.422 | 0.660 | 0.802 | 0.872 |
| hash | 0.019 / 0.155 | 0.552 | 0.671 | 0.623 | 0.864 |
| ldapi | 0.031 / 1.000 | 0.974 | 0.825 | 0.986 | 0.991 |
| pathtraver | 0.023 / 0.940 | 0.965 | 0.811 | 0.989 | 0.997 |
| securecookie | 0.323 / 0.500 | 0.624 | 0.595 | 0.663 | 1.000 |
| sqli | 0.009 / 0.989 | 0.993 | 0.848 | 0.991 | 0.998 |
| trustbound | 0.000 / 0.229 | 0.840 | 0.723 | 0.961 | 0.960 |
| weakrand | 0.040 / 0.954 | 0.972 | 0.950 | 0.899 | 0.772 |
| xpathi | 0.000 / 1.000 | 1.000 | 0.930 | 1.000 | 1.000 |
| xss | 0.026 / 0.996 | 0.989 | 0.675 | 0.870 | 0.914 |
| mean | | 0.848 | 0.766 | 0.874 | 0.932 |

\* derived from coarse confidence; secondary.

Validation-slice threshold, pooled by counts: agent (binary verdict) 0.777 kept / 0.064 passed; CodeBERT 0.373 / 0.165; gb 0.393 / 0.023; LR alert+code 0.511 / 0.052.

**Reading**
- Fine-tuned CodeBERT does not beat the agent overall: fewer TPs kept and more FPs passed. It has higher AUC than the agent only on crypto, hash and (narrowly) securecookie.
- CodeBERT is the weakest of the trained arms: LR or gb has higher AUC on 10 of 11 categories (exception: weakrand, CodeBERT 0.950 vs gb 0.772). This is a negative result for CodeBERT and is reported as such.
- gb is strongest where the agent is weakest (crypto, hash, securecookie). Hypothesis (unchecked): there the label hinges on a single token (algorithm name, `setSecure`), which word counts capture.
- No trained arm's threshold transfers to an unseen category (CodeBERT achieved TP retention ranges from 0.000 to 1.000).

**Caveats**: one seed; untuned; CodeBERT sees a 370-token code selection while the baselines see the 70-line window (median 861 tokens), a handicap that may explain part of the gap; small categories (xpathi 35, ldapi 59, securecookie 67) are noisy; the agent sees the whole code base.

**Next**
- Code-only CodeBERT control (500 code tokens): tests whether the input budget is the handicap.
- Alert-only control; feature inspection for gb on crypto/hash/securecookie.

## 2026-12-02: code-only CodeBERT control (leave-one-category-out, 11 of 11)

**Done**
- `train_codebert.py --inputs code` (500 code tokens, no alert), same recipe and splits as the full model. All 11 runs finished cleanly (log: `work/loco_code.log`). With 500 code tokens, flagged lines are lost in 0.6% of TP cases and 0% of FP cases (full model: 3.3% / 1.3%).

**Results (PRELIMINARY: one seed, untuned), AUC per held-out category**

| category | full (alert + 370 code) | code only (500 code) |
|---|---|---|
| cmdi | 0.736 | 0.938 |
| crypto | 0.660 | 0.536 |
| hash | 0.671 | 0.552 |
| ldapi | 0.825 | 0.688 |
| pathtraver | 0.811 | 0.800 |
| securecookie | 0.595 | 0.578 |
| sqli | 0.848 | 0.594 |
| trustbound | 0.723 | 0.918 |
| weakrand | 0.950 | 0.115 |
| xpathi | 0.930 | 0.500 |
| xss | 0.675 | 0.659 |
| mean | 0.766 | 0.625 |

Pooled AUC 0.581. Validation-slice threshold, pooled by counts: TPs kept 799/1,411 (0.566), FPs passed 698/1,303 (0.536).

**Reading**
- The 370-token code budget is not the main handicap: with 500 code tokens CodeBERT improves on 2 categories (cmdi, trustbound) and drops on 7; mean AUC falls from 0.766 to 0.625.
- Most of the signal the full model uses comes from the alert text. Without it the model is at chance on xpathi (0.500) and near chance on crypto, hash and sqli.
- Code-only CodeBERT (mean 0.625) is below logistic regression on the code window (mean per-category AUC 0.778, `baselines.py` section C). In this setup, fine-tuning on about 2,200 template-generated files did not teach CodeBERT to separate vulnerable from safe code in an unseen category.
- weakrand AUC 0.115: the ranking is almost fully inverted (flipped it would be about 0.885). A pattern learned on the other categories points the wrong way here. Candidate case for the failure analysis.

**Next**
- Alert-only control.
- Inspect weakrand code-only scores (which tokens drive the inversion) and gb features on crypto/hash/securecookie.
- Draft Section IV.

## 2026-12-05: alert-only CodeBERT control (leave-one-category-out, 11 of 11)

**Done**
- `train_codebert.py --inputs alert` (500 alert tokens, no code), same recipe and splits. All 11 runs finished cleanly (log: `work/loco_alert.log`). Mean input 130 tokens; no alert lines dropped for either label, so the alert-truncation asymmetry of the full model does not apply here. About 25 minutes per category.

**Results (PRELIMINARY: one seed, untuned), AUC per held-out category**

| category | full | code only | alert only |
|---|---|---|---|
| cmdi | 0.736 | 0.938 | 0.702 |
| crypto | 0.660 | 0.536 | 0.820 |
| hash | 0.671 | 0.552 | 0.410 |
| ldapi | 0.825 | 0.688 | 0.838 |
| pathtraver | 0.811 | 0.800 | 0.774 |
| securecookie | 0.595 | 0.578 | 0.882 |
| sqli | 0.848 | 0.594 | 0.826 |
| trustbound | 0.723 | 0.918 | 0.699 |
| weakrand | 0.950 | 0.115 | 1.000 |
| xpathi | 0.930 | 0.500 | 0.855 |
| xss | 0.675 | 0.659 | 0.654 |
| mean | 0.766 | 0.625 | 0.769 |

Alert only: pooled AUC 0.708. Validation-slice threshold, pooled by counts: TPs kept 512/1,411 (0.363), FPs passed 176/1,303 (0.135). On weakrand (AUC 1.000) that threshold kept 0 TPs.

**Weakrand check (from dataset.csv)**
- All 493 weakrand cases are flagged by CodeQL, Semgrep and SonarQube. Every case carries CodeQL `java/xss`, Semgrep `cookie-missing-samesite` and SonarQube `java:S1989`, whatever the label.
- CodeQL `java/insecure-randomness` fires on 218/218 TP cases and 0/275 FP cases. The label is fully determined by whether that one rule fired.
- So the weakrand FP-pool cases are flagged only by rules for other vulnerability types. The base paper's FP pool counts a case if any tool flags it for any rule.

**Reading**
- Alert alone matches alert + code on average (0.769 vs 0.766); the code adds nothing on average to CodeBERT in this setup.
- Part of the filtering task on this benchmark may be solved by asking whether a rule matching the case's category fired. This bears on how all arms, including the agent, should be read. Not yet tested beyond weakrand.
- hash alert-only 0.410 is below chance (partly inverted ranking), while crypto alert-only is 0.820; worth inspecting in the failure analysis.

**Open decision**
- Whether to add a "category-matching rule fired" baseline (keep a case only if a rule for its own CWE fired). Not added; needs the author's decision.

## 2026-12-05/06: post-hoc extensions after the planned comparison

**Order of events (keep this order in the paper).** The planned comparison finished first. Fine-tuned CodeBERT (alert + code, alert only, code only) did not match the released agent verdicts, and its validation-slice thresholds did not transfer to unseen categories. Everything in this entry was added AFTER seeing that, so it is post-hoc and exploratory. The planned results remain the primary result. Stopping rule: two hybrid operating rules (T77, TAG) and no further hybrid variants, because more would amount to tuning on the 11 categories.

### 1. Threshold calibration (`scripts/calibration_eval.py`)
- P1 (planned): threshold from the 10% validation slice of the training side. That slice shares its categories with the training data, so its scores are over-confident next to an unseen category.
- P2 (post-hoc): for held-out category c, the threshold keeps 77.75% of the TPs among the test rows of the other ten folds. Approximate nesting: those ten models were trained with c's labels.

| CodeBERT inputs | P1 kept / passed | P2 kept / passed |
|---|---|---|
| alert + code | 0.373 / 0.165 | 0.745 / 0.520 |
| code only | 0.566 / 0.536 | 0.780 / 0.639 |
| alert only | 0.363 / 0.135 | 0.701 / 0.389 |

Agent reference: 0.777 kept / 0.064 passed. Reading: P2 repairs the retention and exposes the real gap. At 70-78% retention CodeBERT still passes 39-64% of false alarms. The earlier collapse was partly the P1 protocol.

### 2. Agent verdict + gradient boosting (`scripts/hybrid_eval.py`)
Fully nested leave-one-category-out. Gradient boosting uses the same features and fixed settings as the `gb features` baseline. Every training-side case gets an out-of-category score (a model trained without its category). A logistic-regression stacker uses [agent called TP, agent confidence score, model logit, called x logit]. Thresholds come from training-side out-of-category scores only. Validation slices were checked identical to the CodeBERT runs. Two rules, fixed before the second one ran: T77 keeps 77.75% of training-side TPs; TAG keeps as many training-side TPs as the agent does.

| arm (pooled by counts) | T77 kept / passed | TAG kept / passed |
|---|---|---|
| agent verdict | 0.777 (1097/1411) / 0.064 (83/1303) | same |
| gradient boosting alone | 0.785 (1108) / 0.084 (109) | 0.751 (1059) / 0.082 (107) |
| agent + gradient boosting | 0.726 (1024) / 0.021 (28) | 0.747 (1054) / 0.041 (53) |

Paired bootstrap vs the agent (2,000 resamples of cases, pp, [95% interval]; case sampling only):
- model alone, T77: TPs kept +0.8 [-2.2, +3.8], FPs passed +2.0 [+0.2, +3.8].
- hybrid, T77: TPs kept -5.2 [-6.6, -3.8], FPs passed -4.2 [-5.4, -3.2].
- hybrid, TAG: TPs kept -3.0 [-4.8, -1.4], FPs passed -2.3 [-3.3, -1.4].

Hybrid (TAG) vs agent per category: strictly better in crypto, ldapi, pathtraver, securecookie, sqli, xss; equal in xpathi; loses TPs in cmdi, hash, trustbound, weakrand. Overall it is a different trade-off (about 1.4 real vulnerabilities dismissed per false alarm removed), not a strict win. Mean per-category AUC: agent 0.848 (derived from coarse confidence), model 0.932, hybrid 0.942.

### 3. Routing upper bound (SUPERSEDED, do not cite)
Computed with an inline snippet that was not saved as a script. Routing the base paper's three weak CWEs (crypto, hash, trustbound) to gradient boosting and the rest to the agent gave 0.913 kept (1288/1411) and 0.048 passed (63/1303). The routing choice came from the base paper's failure table on the same data, so it is not nested. Replaced by section 4.

### 4. Pilot routing (`scripts/pilot_routing.py`)
Per category, a random labelled pilot (k/2 TP + k/2 FP, capped at half of each class) picks the arm with the highest TPR - FPR among agent, gradient boosting alone (TAG) and hybrid (TAG). The chosen arm and the agent are scored on the non-pilot cases. 2,000 random pilots per k. Success criterion written in the script docstring BEFORE the run: at k = 20, mean paired TPs-kept difference > 0, mean paired FPs-passed difference < 0, and not worse on both in at least 90% of pilots.

| k | agent kept / passed | routed kept / passed | difference (pp) | strictly better on both |
|---|---|---|---|---|
| 10 | 0.780 / 0.063 | 0.915 / 0.048 | +13.5 [+8.7, +15.2] / -1.5 [-2.2, -0.1] | 97.7% |
| 20 | 0.783 / 0.062 | 0.921 / 0.047 | +13.9 [+10.7, +15.0] / -1.5 [-2.3, -1.0] | 99.0% |
| 40 | 0.790 / 0.061 | 0.926 / 0.045 | +13.6 [+10.4, +14.7] / -1.5 [-2.2, -0.9] | 99.8% |

Criterion at k = 20: MET. Arm chosen at k = 20: crypto, hash, trustbound mostly gradient boosting; securecookie hybrid; cmdi, weakrand, xpathi, xss mostly the agent; ldapi, pathtraver, sqli mixed. The spread is over random pilots only. Those three CWEs hold 271 of the agent's 314 dismissed TPs.

### 5. Shared-marker audit (`scripts/marker_audit.py`)
- The tokens that point the same way across the most categories look like the benchmark's helper idioms (inferred from the tokens, not yet from reading the code): happen / never / should (TP direction in 8 of 10 categories), Base64 / encodeBase64 / codec (TP in 7 of 9), L47 and getTheValue (FP direction in 6 of 9).
- Strict one-token marker rule built from the other categories only: decides 190 of 2,714 cases (7.0%), 89.5% correct (170/190); per-category accuracy ranges from 0.0 to 1.0 on small coverage.
- Reading: the cheap model is not a simple lookup on single tokens, but shared helper cues exist, and the audit cannot show that the model understands code.

### Prior-work leads (listing-level only, nothing opened; UNVERIFIED)
- Case-Level Verification in Scanner-LLM Cascades (arXiv 2610.08406).
- LLM-Driven Adaptive Source-Sink Identification and False Positive Mitigation for Static Analysis (arXiv 2511.04023).
- How Code Representation Shapes False-Positive Dynamics in Cross-Language LLM Vulnerability Detection (arXiv 2604.27714): reports lexical priors on OWASP.
- Keyword bias in Java vulnerability detection (CEUR-WS Vol-4238, paper1); JavaVulBench (holds out CWE families).
- Do not claim "first". Wording: "in the literature I reviewed", and read these before updating Section II.

### Caveats to carry into the paper
- Post-hoc direction: routing was chosen after seeing where the agent fails. The pre-registered criterion covers only the pilot-routing step.
- Synthetic template-generated benchmark with shared helper idioms; nothing tested on real code.
- One seed; the same 11 categories were used for design and evaluation; intervals cover case sampling (bootstrap) or pilot draws only, not training randomness.
- The agent uses no labels and sees the whole code base; our arms use labels from the other categories (and the pilot for routing) and see a masked window.
- Agent AUC is derived from a coarse confidence score: secondary.

### Pre-specified next step (written before it was run): marker-removal stress test
Remove every token that points the same way (TP share >= 0.9 or <= 0.1, with >= 5 cases) in 6 or more categories, using the marker_audit Part 1 definition computed on all cases, from the alert and code vocabularies. Rerun `hybrid_eval.py` and `pilot_routing.py`. Same pass/fail rule as section 4. Markers are defined on all categories, which is deliberately harsher on the model, not a tuning step. Limitation: it removes single-token cues only; combinations of other tokens can remain.

## 2026-12-06: marker-removal stress test (rule written in the 2026-12-05/06 entry before the run)

**Done**
- `hybrid_eval.py` gained `--drop-markers N` (default off, so the logged results are unchanged). With N = 6 it removes from the word-count features every token that points the same way (TP share >= 0.9 or <= 0.1, >= 5 cases) in >= 6 categories. 12 tokens were dropped: Base64, L47, another, binary, codec, decodeBase64, encodeBase64, getBytes, getTheValue, happen, never, should.
- Outputs saved outside the repo: `work/hybrid_scores_nomarkers.csv`, `work/baselines/hybrid_eval_nomarkers_2026-12-06.txt`, `work/baselines/pilot_routing_nomarkers_2026-12-06.txt`.

**Results (PRELIMINARY: one seed)**

| | with the 12 tokens | without them |
|---|---|---|
| gradient boosting alone, TAG: kept / passed | 0.751 (1059) / 0.082 (107) | 0.752 (1061) / 0.084 (109) |
| gradient boosting alone, T77: kept / passed | 0.785 (1108) / 0.084 (109) | 0.762 (1075) / 0.084 (110) |
| hybrid, TAG: kept / passed | 0.747 (1054) / 0.041 (53) | 0.744 (1050) / 0.045 (59) |
| hybrid, T77: kept / passed | 0.726 (1024) / 0.021 (28) | 0.721 (1018) / 0.024 (31) |
| mean per-category AUC, gradient boosting / hybrid | 0.932 / 0.942 | 0.930 / 0.937 |
| pilot routing, k = 20, difference vs agent (pp) | TPs +13.9 [+10.7, +15.0], FPs -1.5 [-2.3, -1.0] | TPs +13.9 [+10.8, +15.0], FPs -1.5 [-2.2, -0.9] |
| strictly better on both (k = 10 / 20 / 40) | 97.7% / 99.0% / 99.8% | 97.2% / 99.0% / 99.8% |

Pre-specified criterion (k = 20): MET. At k = 10 the FPs-passed interval now touches zero (-1.5 [-2.2, +0.0]); use k = 20 as the headline pilot size.

**Reading**: the routed gain does not hinge on those 12 single-token cues. Not shown: that no other shared cue remains (combinations of other tokens can), or that the model understands code.

**Open (untested)**: the gain in crypto, hash and trustbound may come mostly from the scanners' rule output in the alert text (as in weakrand, where one rule separates the labels), not from the code. Earlier alert-only CodeBERT results (mean AUC 0.769 vs 0.766 for alert + code) point the same way. A descriptive rule audit by category is planned for the failure analysis.

## 2026-12-06 (later): failure audit, table generator, agent cost, drafts of Sections III and IV

**Done**
- `scripts/failure_audit.py` (descriptive, post-hoc): best scanner rule per category, generic rules, keyword counts on the agent's reasons, token-level reversal search. Output: `work/baselines/failure_audit_2026-12-06.txt`.
- `scripts/agent_cost.py`: cost and effort of the released runs from `info.model_stats` in the saved trajectories. Output: `work/baselines/agent_cost_2026-12-06.txt`.
- `scripts/make_tables.py`: regenerates every table of Sections III and IV from saved per-case files (recomputed) and saved text outputs (parsed). It starts with a reproduction check against values logged earlier; all 12 checks pass. Output: `work/tables_generated.md`.
- `scripts/fill_tables.py` and `scripts/check_draft_numbers.py`: fill table placeholders in the Section IV template with the generated tables (verbatim), and list every result-like number in a draft that does not occur in any saved output.
- `docs/paper/section3_design_draft2.md`, `docs/paper/section4_results_template.md` (edit this one) and `docs/paper/section4_results_draft1.md` (generated from the template).
- Re-checked from raw data: 1,415 TP rows, 30,571 flagged lines (none blank), 2,710 unique masked files, token statistics (median alert + window 1,057 tokens, 87.5% over 512), input losses (info JSONs), budgets 120 + 370 / 500 (cb_inputs.py).

**Findings (all descriptive, one seed, post-hoc)**
- One scanner rule separates the labels perfectly in three categories (TP share 1.00, FP share 0.00): crypto (Semgrep desede-is-deprecated and des-is-deprecated), securecookie (CodeQL insecure-cookie), weakrand (CodeQL insecure-randomness). Hash: use-of-sha1 fires in 47% of TP cases and no FP case. In the other seven categories the best rule also fires in 24% to 56% of FP cases. The agent's J (TP rate minus FP rate): crypto -0.177, securecookie +0.177, weakrand +0.914, hash +0.136; above 0.90 in six of the seven others; trustbound 0.229.
- The agent's prompt (all 2,714 task files) asks for one verdict on "one or more SAST findings", with a rule to be conservative about TP, and shows the unmasked file: the package `org.owasp.benchmark.testcode` and the servlet path naming the category are in every task file. All verdicts are TP or FP (none UNKNOWN).
- Reasons for the 271 dismissed TPs in crypto, hash and trustbound: 244 (90%) mention XSS or HTML encoding, 136 (50%) mention the category's own issue, 118 both, 9 neither. For the 68 TPs it keeps there: 67 (99%) mention the own issue, 17 (25%) XSS. Hand-read random sample of 18 (6 per category, seed 0): 16 centre on the XSS finding. These are keyword counts plus one reading by the assistant; the author should read the sample too.
- The agent names the benchmark or test suite in 94 of 2,714 reasons (3.5%): 37 of 314 dismissed TPs (11.8%), 41 of 1,097 kept TPs (3.7%), 15 of 1,220 dismissed FPs, 1 of 83 passed FPs.
- Token-level reversal search (weakrand code-only AUC 0.115, hash alert-only 0.410): NEGATIVE. The first pass with purity cut-offs found no token; the ranked version found tokens with no strong direction elsewhere. Report both reversals as unexplained.
- Agent cost per case (SWE-agent log): mean $0.154, median $0.136, range $0.044 to $0.663, $418 in total, 10.5 model calls and 132,888 input tokens on average. CodeBERT training: median 52 min (alert + code), 62 (code only), 23 (alert only), 29.0 h in total (one run includes laptop sleep). Nested gradient boosting + stacker: 188 s for the whole evaluation. Inference time of CodeBERT not measured.
- The oracle in `make_tables.py` is now the POOLED oracle (one threshold on pooled test scores). The earlier per-category oracle is not a bound for pooled results, because the agent's retention differs by category (22.8% to 100%). Pooled oracle FPs passed at about 77.7% kept: CodeBERT alert + code 49.6%, code only 63.9%, alert only 38.9%, gradient boosting 8.1%, hybrid 4.9%.
- P1 achieved TPs kept by category ranged from 0.0% to 100.0% (alert + code), 0.0% to 99.6% (code only), 0.0% to 100.0% (alert only).

**Open for the author**
- Read the 18 sampled reasons (run `failure_audit.py`, look at the spot-check block) before keeping the sentence "16 of 18".
- Section II must be updated after reading the closest prior work (cascades, hybrids, lexical-prior papers in `docs/prior_work.md` and the leads in the log); do not claim novelty for the hybrid or the routing.
- Decide "we" or "I", whether the repository will be public, the exact Week 11 date, and whether to tell Dr. Maher about the labelled extension.
- Fig. 1 is still a placeholder; a TPs-kept against FPs-passed figure needs matplotlib (not installed).

## 2026-12-07: closest-prior-work check and wording corrections

**Done**
- `docs/paper/section2_related_work_v3.md` (new, written by a separate research session): Section II rewritten with seven added references ([20]-[26]) and a comparison table; draft 1 is untouched. No `[VERIFY]` tags are left. The base-paper numbers in it match our data: 314 of 1,411 TPs dismissed (22.25%), and miss rates in crypto, hash and trustbound of 77.17%, 84.50% and 77.11% (our 98/127, 109/129, 64/83).
- Section III: removed the unsupported claim that the benchmark is "generated from templates [3]" (no source says so). Reworded the leave-one-category-out rationale: holding a category out removes near-duplicates, but shared helper code still carries signal (AUC 0.843 and 0.914 for the cheap baselines). Added precedent for held-out groups ([6], [25]). Matching TP retention is no longer presented as new ([1], [11]). "Case" is defined against the finer use in [22]. The "template siblings" and "template-generated" wordings were replaced. References [17]-[19] were checked against the ACL Anthology, OpenReview and JMLR records, and their `[VERIFY]` tags removed.
- Section IV template (regenerated draft: 80 table rows verbatim, 0 unmatched numbers): "because the generator reuses helper code" is now an inference; the limits read "A synthetic dataset with shared helper code" and a new "OWASP alerts only"; the aggregation effect of [22] is cited as untested; leakage context from [11], [26] and the post-cutoff pool of [1] was added; the author note on related work was updated.
- `docs/claims.md` C1: the "generated from templates" reason was replaced.
- Section II v3: the sentence on our features now matches Section III (baselines read word tokens of the alert text and a 70-line window, gradient boosting also uses tool flags and length counts, CodeBERT reads a token-limited selection of the file).
- Older entries above still say "template-generated" or "template wording". They are kept as written (this log is a record) and are superseded by this entry.
- `scripts/make_figures.py` (new): draws Fig. 1 (pipeline) and Fig. 2 (TPs kept against FPs passed for 14 arms, with an enlarged view near the agent) as SVG and PNG, with no plotting library. Fig. 2 reads every point from `work/tables_generated.md`; Fig. 1 reads the case counts. Output in `docs/paper/figures/`; Section III and the Section IV template now carry the figures and their captions.
- Tables renumbered by order of first citation (IEEE rule). Section III: II arms, III cases, IV fine-tuning settings. Section IV: V main, VI AUC, VII post-hoc, VIII per category, IX routing, X shortcut baselines, XI scanner rules. Table XI had no citation before; the early citation of the per-category table was removed. Earlier log entries use the old numbers. `scripts/check_numbering.py` (new) checks the order of tables and figures across the section files: OK for Sections II v3, III and IV.

**Findings (closest prior work; searches of arXiv, Crossref and publisher pages, not a full database search)**
- No paper was found that does all three parts together (fine-tuned model against agent verdicts on the same alerts; a cheap model combined with the agent; held-out categories and shortcut checks). Each part has a precedent: held-out CWE families [25], a fine-tuned CodeBERT alert filter and held-out projects [6], gradient boosting on LLM features as an alert filter [21], surface cues on OWASP [24], keeping every TP on OWASP [11], and the aggregation effect of one verdict per alert group [22].
- The paper is therefore a controlled comparison on one fixed set of released verdicts. No novelty claim for the hybrid, the routing, the held-out split or TP-matched reporting.

**Rules for the Abstract and Introduction (Week 13)**
- No "new" claim for a fine-tuned CodeBERT filter, a learned-against-LLM comparison, gradient boosting on LLM features, or a held-out-category split.
- Use "in the literature we reviewed", never "first".
- [1] is not OWASP-only (it also has a post-cutoff OSS-Fuzz pool). Say "OWASP alerts only" for our comparison.

**Not verified**
- The published versions of [6], [11], [14] and [15] (arXiv versions and Crossref records were used; the ACM site blocked automated reading). Abstract-level reads only: [4], [5], [7], [8], [16], [20], [26]. No search was run directly in Google Scholar, IEEE Xplore or ACM DL. No source was found that says the OWASP Benchmark is generated from templates.
- `docs/prior_work.md` has a wrong arXiv ID for LLM4SA (the right record is doi 10.1145/3653718) and a "ZeroFalse lists JACM" statement that could not be reproduced.

**Open for the author**
- Read the 18 sampled reasons; decide "we" or "I"; decide whether the repository will be public; confirm the Week 11 date; tell Dr. Maher about the labelled extension.
- Check Fig. 1 and Fig. 2 against the text when you place them in the IEEE template (both are one column wide; the SVG files can be edited).
- Before submission: read the published versions of [6], [11], [14] and [15]; renumber the references across all sections by order of first citation.

## 2026-12-07 (later): first person singular, Week 11 date, Word file

**Done**
- The author asked for "I" ("yes, use I") and said the submission is tomorrow (2026-12-08, not about 2026-12-15 as assumed before). Sections II v3, III and IV now use "I" and "my" in the text (42 replacements; "we", "our" and "us" no longer appear outside the old log entries). One sentence was reworded by hand ("On the 2,714 cases I use, ..."). The author notes at the top of each file were rewritten for the new voice.
- Re-checked after the change: Section IV 80 table rows verbatim and 0 unmatched numbers (265 seen); Section III 33 rows / 17 not verbatim and 11 unmatched design constants, the same as before the edit; numbering OK (Tables I to XI, Figs. 1 and 2 in order of first citation). The Section IV draft was regenerated from the template with `fill_tables.py`.
- The author replied "i have read it" when asked to read the 18 sampled agent reasons and raised no change to "16 of 18". I took this to mean the sample; the reply could also have meant the draft. The sentence "I also read 18 dismissed-TP reasons ..." in Section IV is now in the author's own voice, so it must be true of the author. The note at the top of the Section IV template says so.
- `scripts/make_docx.py` (new, Python standard library only; nothing was installed) builds `docs/paper/sections_II-IV.docx` from the three section files: A4, two columns, Times New Roman 10 pt, numbered headings (II, III, IV; A, B, ...), table captions above and figure captions below, the nine wide tables across both columns, Figs. 1 and 2 embedded, author notes removed, one reference list. The references are renumbered by first citation across II, III and IV (26 references, all cited; old to new: 3 to 1, 1 to 2, 4 to 3, ..., 2 to 13, 17-19 to 24-26). The `[TODO: link if made public]` placeholder in the Reproducibility paragraph is left in the text, highlighted yellow. Command: `python3 scripts/make_docx.py docs/paper/section2_related_work_v3.md docs/paper/section3_design_draft2.md docs/paper/section4_results_draft1.md --out docs/paper/sections_II-IV.docx`.
- Checks on the Word file: the XSD validator of the docx skill passed; the text read back with macOS `textutil` has 9,580 words, the same as the markdown (0 differences in order); all 94 citation groups match the markdown through the reference TEXT (not the builder's map); first citations run 1 to 26 in order. A macOS QuickLook preview showed headings, tables, figures, lists and the reference list correctly, but QuickLook draws one column, so the two-column layout, the section breaks around wide tables and the page count were NOT checked here (Word is installed on this Mac but was not driven). Estimated length 12 to 14 pages in two columns (not measured).
- Spelling is mixed UK and US in the text (labelled x14, favour, centre, analysed against analyzer, artifact, recognizes, summarizes, optimized). IEEE uses US spelling. Not changed.

**Rules for the Abstract, Introduction and Conclusion (Week 13), replacing the "we" wording in the 2026-12-07 entry above**
- Write in first person singular ("I", "my"). Say "in the literature I reviewed", never "first". Say "my comparison uses the OWASP alerts only".

**Open for the author**
- Open `docs/paper/sections_II-IV.docx` in Word and look at page 1, a page with a wide table and a page with a figure (columns and page count were not checked here).
- Replace or delete the highlighted `[TODO: link if made public]` in Section III; tell Dr. Maher about the labelled extension; decide whether the repository will be public.
- Check Fig. 1 and Fig. 2 against the text when placing them in the IEEE template (both are one column wide).
- Before final submission: read the published versions of [6], [11], [14] and [15].

## 2026-12-07 (later still): US spelling, Word check, table fixes, last checks

**Done**
- US spelling (IEEE style): 19 words changed in the text of Sections II v3, III and IV: labelled to labeled (14), analysed, centre, favour, memorised, neighbours. Words inside the author-note comments were left as they were. This replaces "Spelling is mixed UK and US ... Not changed" in the entry above. A dictionary scan of the body text found no misspelled words.
- Word check of the file built in the entry above, in Microsoft Word itself (a copy outside the repository, opened and read through the computer-use tools): 11 pages (Word counts 9,412 words); two columns correct; the nine wide tables across both columns with their header rows repeated; Figs. 1 and 2 in one column with their captions; page numbers in the footer; the placeholder highlighted yellow; no compatibility mode. This replaces "Estimated length 12 to 14 pages (not measured)" in the entry above: measured 11 pages.
- Three layout faults seen in Word, fixed in `scripts/make_docx.py`: (1) header words of Table VI broke in the middle ("Agen t*", "Hybri d"): the width estimate (75 twips per character) was too small for bold text, and the star of "Agent*" was dropped when measuring; it now uses Times New Roman letter widths (bold 7% wider) and keeps the star. (2) Table VII left one row alone at the top of the next page. (3) Table IV was split across the two columns. Small tables are now kept whole; long tables keep the header with the first data row and keep the last three rows together (keep-with-next on those rows).
- `docs/paper/sections_II-IV.docx` rebuilt with these fixes. Checks passed: XSD validator; text read back with `textutil` 9,580 words, 0 differences from the markdown; 94 of 94 citation groups; first citations 1 to 26 in order; Section IV 80 table rows verbatim and 0 unmatched numbers (265 seen); numbering OK.
- New check of the table widths against the real font files (Times New Roman and Courier New from macOS, and Word's own Times New Roman): in all 11 tables no word is wider than its cell. Tightest: "Hybrid" in the Table VI header, 49 twips (2.4 pt) to spare. Command: `python3 -I scripts/check_table_widths.py docs/paper/sections_II-IV.docx`.
- Word check of the rebuilt file after the fixes (Microsoft Word for Mac, a copy outside the repository, read page by page at full size once the screen was unlocked): Word shows 11 pages and 9,412 words, the same as before the fixes. Table IV sits in one column (page 4). The header of Table VI shows "Agent*" and "Hybrid" whole, on page 6 and again in the repeated header on page 7; its last three rows are on page 7. Table VII is split after 10 rows on page 7 (header included), with 4 rows and a repeated header on page 8, so no row is left alone. Tables VIII and IX are whole on page 8, Tables X and XI whole on page 9. Fig. 1 is on page 3 and Fig. 2 on page 7. The placeholder is highlighted yellow on page 6. No page is half empty. Word draws red and blue wavy underlines under CodeBERT, the category names, tool names and some author names; they are proofing marks drawn on screen, not part of the file.
- The two check scripts now live in `scripts/`: `check_docx.py` (text, citations and reference list against the markdown; it was `verify_docx.py` in my scratch folder) and `check_table_widths.py`.
- Scan of the final text: no "we", "our" or "us"; "the authors" appears three times and always means the authors of a cited paper; "benchmark" appears only as the dataset name, as an identifier, or in the description of a cited paper; no "first" or "new" claim for my own work (the "not new" sentences deny novelty); no "state-of-the-art", "significant" or "demonstrate".
- Repository visibility: an unauthenticated `git ls-remote` of the GitHub remote returned the main branch, so the repository is PUBLIC now. Anything pushed (drafts, this log) can be read by anyone. The placeholder in Section III is still open for that reason.
- The 18 sampled reasons: `failure_audit.py` re-run with seed 0 and unchanged code. The sample is 6 per category (hash, crypto, trustbound). My count of the printed excerpts: 16 of 18 center on the XSS finding; the two that do not are hash BenchmarkTest02118 and crypto BenchmarkTest02291. This matches the sentence in Section IV, but "I also read ..." is a claim about the author, so the author must have read them (or delete the sentence).

**Not verified**
- The layout was checked in Word for Mac only (not Word for Windows, Pages or Google Docs), and I read the layout, not every line, in Word; the text itself is checked against the markdown by `check_docx.py`.

**Open for the author**
- Read the final file once in Word before submitting (the layout is checked; a read for sense is yours).
- The placeholder `[TODO: link if made public]` in Section III: the repository is public now. Keep it public and put the URL in, or make it private and write "available from me on request".
- Confirm that "I also read 18 dismissed-TP reasons ..." is true of you, or delete the sentence.
- Tell Dr. Maher about the post-hoc part.
- Before final submission: read the published versions of [6], [11], [14] and [15] in the markdown numbering (they are [5], [10], [14] and [15] in the Word file).
- Week 13: Abstract and Introduction, Conclusion.

## 2026-12-07 (evening): official IEEE conference Word template

**Done**
- The author answered "Yes, official template" and the file is `Desktop/Master/conference-template-a4 (1).docx` (read only; it stays outside the repository, unchanged: SHA-256 57e2125b0a04860e103fd634c2b5fd19a7ea571fa59ac577bd97afc73ad99482). `docs/paper/sections_II-IV.docx` is now built in that template's own styles and page layout. The earlier hand-built layout is still available: without `--template` the script gives the same file as before (every part identical to the committed version except the creation time).
- The template is saved in Strict OOXML (purl.oclc.org namespaces, measures such as "11.40pt", start/end instead of left/right). `scripts/make_docx.py` converts its `styles.xml` and `numbering.xml` text-level to the Transitional schema (`strict_to_transitional`) and uses the real template styles: `papertitle`, `Author`, `Heading1`, `Heading2`, `Heading5` (the "References" heading), `BodyText`, `bulletlist`, `tablehead`, `tablecolhead`, `tablecopy`, `figurecaption`, `references`.
- Word now numbers the headings (II., A., B.), the table captions (TABLE I.), the figure captions (Fig. 1.) and the reference list ([1]) itself, as the template does. So the labels in the markdown must equal the document order; the builder stops with an error if they do not. The heading list starts at II through a start override, because Section I (Introduction) is not written yet. The four findings in Section IV keep an automatic "1." to "4." list.
- Page layout as in the template: A4, two columns 18 pt apart, 45.35 pt side margins, 54 pt top and 72 pt bottom margins; the title block and one author in single-column sections (the template's three-column author block is for three authors); the nine wide tables across both columns in continuous one-column sections, with a full grid, caption above (small capitals, from the style), notes under a table in the 8 pt `tablecopy` style. Text under a wide table that has no note now has a 6 pt gap (it was 1 pt, and Word drew the text against the table border).
- Not taken from the template: its guidance text, the sample copyright line in the footer, and the abstract, keywords and introduction (not written yet). The template has no page numbers, so the file has none; the hand-built file had page numbers in the footer.
- Title block: it holds yellow placeholders because the repository does not contain the author's name, department, organization, city or e-mail address (and I did not put them there). The title is the repository's working title, highlighted until the author confirms it. They can be typed in Word, or given to the builder: `--paper-title`, `--author`, `--department`, `--organization`, `--place`, `--email`.
- Command: `python3 scripts/make_docx.py docs/paper/section2_related_work_v3.md docs/paper/section3_design_draft2.md docs/paper/section4_results_draft1.md --out docs/paper/sections_II-IV.docx --template "$HOME/Desktop/Master/conference-template-a4 (1).docx"` (the template path is where the author saved the file; adjust it on another machine).
- Checks on the final file: the XSD validator of the docx skill passed; `python3 scripts/check_docx.py ... --auto-labels` (new flag: also reads the automatic labels from `document.xml`): 9,554 words in the same order as the markdown, 0 differences; 94 of 94 citation groups; 26 references, numbered 1 to 26, first citations in order; table captions I to XI, figures 1 and 2, headings II to IV in order. `python3 -I scripts/check_table_widths.py ... --fonts word` (it now reads bold and size from the styles): no word wider than its cell in the 11 tables; tightest "Hybrid" in Table VI, 49 twips (2.4 pt) to spare.
- Word check (Microsoft Word for Mac, a copy outside the repository, exported by Word itself to PDF with "Best for printing" and read page by page at full size): 11 pages, Word counts 9,441 words, no repair prompt and no compatibility mode. Headings show II., III., IV. in small capitals and A., B. in italics; two justified columns; the nine wide tables across both columns; automatic captions ("TABLE I." to "TABLE XI.", "Fig. 1.", "Fig. 2."); the placeholder in Section III highlighted yellow; references [1] to [26] on page 11 (finding 4 of the summary is at the top of it). Wide tables that cross a page keep their header row and never leave one row alone: Table VI 4 + 8 rows (pages 6 and 7), Table VII 6 + 7 (7 and 8), Table IX 3 + 3 (8 and 9), Table XI 3 + 8 (9 and 10). Tables III and IV are whole in one column. Fig. 1 is on page 3 and Fig. 2 on page 7. The first look (previous build) showed one fault to fix, the tight spacing under wide tables (gap above); the final file was exported and read again, all 11 pages.
- Doing the PDF export needed the save sheet of Word, which cannot be driven in the background (the Word window was on another Space). Full-screen control of the Mac was requested and approved for this step only; Word came to the front. Afterwards the scratch copy was closed without saving, Word was quit, the control was released and the Claude app was brought back.

**Not verified**
- Word for Windows, Pages and Google Docs were not tried. Page breaks can move when the title block is filled in or the Introduction is added; on page 7 the left column has white space under paragraph D, because Fig. 2 (one column wide) does not fit below it and Word puts it in the right column before the wide Table VII. This is how Word lays out a one-column figure without floating; it was left as it is.
- Whether the course or the venue asks for an abstract, keywords, page numbers or a different author block is not known to me.
- The text of the paper is unchanged by this step (the markdown files were not edited); only the packaging and layout changed.

**Open for the author**
- Fill in the title block in Word (confirm the title; name, department, organization, city and country, e-mail), or send me the values and I rebuild.
- If page numbers are required, add them in Word (Insert, Page Number); the official template has none.
- Read the file once in Word before submitting; the layout is checked, a read for sense is yours.
- The placeholder `[TODO: link if made public]` in Section III (the repository is public; keep it and put the URL in, or make it private and write "available from me on request").
- Confirm that "I also read 18 dismissed-TP reasons ..." is true of you, or delete the sentence.
- Tell Dr. Maher about the post-hoc part.
- Before final submission: read the published versions of [6], [11], [14] and [15] in the markdown numbering (they are [5], [10], [14] and [15] in the Word file).
- Week 13: Abstract and Introduction, Conclusion.
