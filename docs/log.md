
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
