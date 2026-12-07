
## C1 (preliminary): the OWASP Benchmark can be largely solved by word counts on a random split

**Statement.** On the 2,714 usable cases, a logistic regression on word counts of the scanner alert plus the masked code window reaches AUC 0.987 and lets 0.5% of false positives through at 77.75% of true positives kept, under random 5-fold cross-validation. With a whole CWE family held out, the same model reaches AUC 0.843 and 19.0% pass-through.

**Status.** Preliminary. From my own run of `scripts/baselines.py` (seed 0, default settings, 2026-11-15). Not independently checked.

**Why it matters.** The benchmark is a synthetic suite of deliberately constructed test cases, and the word-count result suggests that similar cases land in both training and test under a random split. A fine-tuned model beating the agents on a random split could therefore reflect learning of the suite's regularities, not understanding. The headline comparison uses leave-one-category-out, which removes near-duplicates but not all shared signal (word counts still reach AUC 0.843 there). Wording corrected 2026-12-07: an earlier version said the cases are generated from templates, which no source supports.

**Caveats (do not drop these when quoting).**
- Untuned baseline, one seed.
- Pooled out-of-fold scores mix folds with different calibration; the threshold is chosen on the same scores (slightly optimistic).
- The 0.064 pass-through of the best agent comes from the base paper's own evaluation, not from this setup. The agents also see the whole code base, not a masked window.
- Exact duplicates are ruled out (2,710 unique files of 2,714); near-duplicates are not.

## C2 (preliminary): counts alone carry label signal

Tool flags and counts only give AUC 0.670 (random) and 0.581 (leave-category-out). Adding finding counts and lengths gives 0.796 and 0.739. Cases with more findings are more often true positives. Status and caveats as C1.

## C3 (preliminary): length differs by label, so naive truncation is unsafe

Alert + code window exceeds 512 CodeBERT tokens in 81.6% of FP cases and 92.9% of TP cases (87.5% overall). A hard cut at 512 would therefore remove content from TP cases more often. Whether this becomes a usable shortcut is not yet tested; the code-only and alert-only CodeBERT controls address it.

## C4 (preliminary, planned comparison): a fine-tuned CodeBERT does not reach the agent's operating point

**Statement.** On the 2,714 usable cases, leave-one-category-out, one seed: with thresholds taken from out-of-category scores (P2) or one pooled oracle threshold, CodeBERT keeps 70.1% to 78.0% of TPs and passes 38.9% to 63.9% of FPs, against 77.7% kept and 6.4% passed for the released agent verdicts (6.1 to 10.0 times as many FPs). The planned validation-slice threshold (P1) did not transfer: achieved TPs kept ranged from 0.0% to 100.0% across categories. Mean per-category AUC: CodeBERT 0.766 (alert + code), 0.625 (code only), 0.769 (alert only); agent 0.848 (derived from verdict and coarse confidence).

**Status.** Preliminary. `make_tables.py` reproduction check passed on 2026-12-06. The attribution of the P1 failure to the validation slice sharing categories with the training data is a diagnosis, not a separate experiment.

**Caveats.** One seed; the agent sees the unmasked file and all findings and uses no training labels; CodeBERT reads a masked, token-limited view; P2 is approximately nested; the pooled oracle uses test labels.

## C5 (preliminary): the code adds little for CodeBERT, and token models beat it under the same split

Alert-only CodeBERT (mean AUC 0.769) matches alert + code (0.766) and passes fewer FPs at the pooled oracle (38.9% against 49.6%). Logistic regression (mean AUC 0.874) and gradient boosting (0.932) beat CodeBERT by AUC, and pass 19.0% and 7.5% of FPs at 77.8% kept with a pooled oracle threshold. A marker rule from tokens shared across categories decides 7.0% of cases with 89.5% accuracy. Caveats as C1; the shared-helper-code explanation is inferred from tokens and not checked against the generator.

## C6 (post-hoc, descriptive): the agent's missed TPs are concentrated and its reasons mostly concern the XSS finding

271 of 314 dismissed TPs are in crypto, hash and trustbound; in those, 244 of 271 reasons (90%) mention XSS or HTML encoding, against 17 of 68 (25%) for the TPs it keeps. The prompt asks for one verdict on one or more findings; the label belongs to the intended weakness. Caveats: keyword counts; 16 of 18 hand-read reasons centre on XSS (read by the assistant, to be re-read by the author); we cannot tell whether another prompt would change this; the agent names the test suite in 3.5% of reasons.

## C7 (post-hoc, preliminary): in simulation, pilot routing exceeds the agent on both measures

At k = 20 labelled alerts per category, the routed system keeps 92.1% of TPs and passes 4.7% of FPs against 78.3% and 6.2% for the agent on the same non-pilot cases (+13.9 pp [+10.7, +15.0] and -1.5 pp [-2.3, -1.0]; strictly better in 99.0% of 2,000 random pilots; criterion fixed in advance: met; also met with 12 shared tokens removed). Caveats: designed after seeing per-category results and evaluated on the same 11 categories; needs labelled pilots, which the agent does not; synthetic dataset; the gain comes from four categories (crypto, hash, trustbound, securecookie); one seed. Not an external registration.
