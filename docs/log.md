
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
