<!--
DRAFT 2 of Section III (IEEE template). Plain markdown, unnumbered headings (the template numbers them).
Written 2026-12-06. Replaces draft 1. Changes: post-hoc extensions added and labelled; threshold rules rewritten
(P1 planned, P2 and nested post-hoc, pooled oracle); per-category agent extraction and cost now done; Table II added.
Wording corrected 2026-12-07 after the closest-prior-work check (see docs/log.md): the unsupported claim that the benchmark is
generated from templates was removed, the held-out-category rationale was reworded, and TP-retention matching is no longer
presented as new.

Notes for the author (delete before moving into Word):
- Numbers: every figure in this section was taken from a script output or a data file (see "Reproducibility").
  Re-checked on 2026-12-06: Table III (make_tables.py), token statistics (token_stats.py), input losses (info_*.json),
  agent prompt facts (all 2,714 task.md files), training times and cost (make_tables.py, agent_cost.py).
  Also re-checked today from dataset.csv: 1,415 TP rows, 30,571 flagged lines (none blank), 2,710 unique masked files;
  token budgets from cb_inputs.py (120 + 370 tokens, 500 for the single-input controls).
- First person singular ("I", "my") is used in Sections II, III and IV because the paper has one author (decided 2026-12-07).
- Reference numbers continue from Section II v3 ([1]-[16] and [20]-[26]). [17]-[19] were checked on 2026-12-07 against the ACL Anthology, OpenReview and JMLR records (authors, venue, pages). Renumber all sections together, by order of first citation, when you assemble the paper. The Word file docs/paper/sections_II-IV.docx (python3 scripts/make_docx.py, command in docs/log.md) renumbers the references by first citation; these markdown files keep the old numbers, so edit them and rebuild rather than editing the Word file.
- Fig. 1 is drawn by scripts/make_figures.py (docs/paper/figures/fig1_pipeline.svg and .png, 3.5 in wide, one column). Insert the PNG
  (or the SVG in a recent Word) and keep the caption below it. The case counts in the figure come from the generated tables.
- Tables were renumbered on 2026-12-07 to follow the order of first citation: this section has Tables II (arms), III (cases) and IV
  (fine-tuning settings); Section IV has Tables V to XI.
- If space is tight, cut in this order: Reproducibility paragraph, the second half of "What the Comparison Does Not
  Control", the stress-test paragraph, the controls paragraph.
- Wording rules kept: "controlled comparison" for my own work; never "first"; the extensions are always called post-hoc.
-->

## Proposed Design

### Overview

The study is a controlled comparison on fixed alerts. The alerts, ground-truth labels and agent verdicts come from the released artifact of Xiong and Zhang [1], [2]; the agent is not re-run. I add one planned arm: a CodeBERT model [17], fine-tuned to decide, from a scanner alert and its code, whether the alert is a true positive (TP) or a false positive (FP). The OWASP Benchmark is a synthetic suite of deliberately constructed test cases [3], so a model may score well by learning regularities of the suite itself, not by understanding the code. The design therefore also includes shortcut baselines that do not read code as a program, two single-input controls, and an evaluation split that holds out whole vulnerability categories.

The planned comparison was fixed before any CodeBERT result was seen. It did not favour the fine-tuned model (Section IV). I then added analyses to find out why, and to test whether a cheap model can complement the agent. These extensions were designed after seeing results, so they are labelled *post-hoc* wherever they appear and never replace the planned comparison. Table II lists every arm and its status. Fig. 1 shows the pipeline.

![Fig. 1](figures/fig1_pipeline.png)

Fig. 1. Study pipeline. The released artifact [1], [2] supplies alerts, labels, code and the agent's verdicts; the agent is not re-run. Solid boxes were planned; the dashed box was designed after seeing results, as were the thresholds P2, T77 and TAG in the evaluation box.

TABLE II. ARMS COMPARED, WHAT THEY READ AND THEIR STATUS

| Arm | Reads | Learns from | Threshold | Status |
|---|---|---|---|---|
| Agent: SWE-agent + Claude Sonnet 4 | unmasked file, raw findings of all four tools, read-only repository access | no training labels | none (binary verdict) | released [1], [2] |
| CodeBERT: alert + code, code only, alert only | masked alert text and/or code, at most 512 tokens | other ten categories | P1; P2 | P1 planned; P2 post-hoc |
| Logistic regression (five feature sets), gradient boosting | word tokens of the masked alert text and code window | other ten categories | P1; nested T77 and TAG (gradient boosting) | baselines planned; nested rules post-hoc |
| Hybrid: agent + gradient boosting | agent verdict and confidence, gradient-boosting score | other ten categories (stacker) | nested T77 and TAG | post-hoc |
| Pilot routing | per category, chooses agent, gradient boosting or hybrid | k labelled cases of the new category | inherited from the chosen arm | post-hoc |

### Data and Unit of Analysis

The unit of analysis is the *case*: one OWASP Benchmark test file together with all SAST findings raised on it. This matches the unit of the agent runs in [1]. The word is used here for a whole test file; [22] use it for a finer unit, one request–response pair. The case table is built from three parts of the artifact [2]: the labels and CWE categories from `expectedresults-1.2.csv`; the findings of the four tools (CodeQL, Semgrep, SonarQube, Joern) from the per-case task files; and the Java source of each case, taken from the task description given to SWE-agent with Claude Sonnet 4.

The FP pool holds the 1,303 non-vulnerable cases flagged by at least one tool. The TP pool holds 1,415 vulnerable cases. Four TP cases (three crypto, one xss) have no saved source code and are excluded. They are exactly the four cases with no saved agent run, so both arms are scored on the same 1,411 TP and 1,303 FP cases, 2,714 in all (Table III).

TABLE III. USABLE CASES BY CATEGORY

| Category | CWE | FP | TP | Total |
|---|---|---|---|---|
| cmdi | 78 | 123 | 126 | 249 |
| crypto | 327 | 116 | 127 | 243 |
| hash | 328 | 107 | 129 | 236 |
| ldapi | 90 | 32 | 27 | 59 |
| pathtraver | 22 | 133 | 133 | 266 |
| securecookie | 614 | 31 | 36 | 67 |
| sqli | 89 | 232 | 272 | 504 |
| trustbound | 501 | 43 | 83 | 126 |
| weakrand | 330 | 275 | 218 | 493 |
| xpathi | 643 | 20 | 15 | 35 |
| xss | 79 | 191 | 245 | 436 |
| **Total** |  | **1,303** | **1,411** | **2,714** |

Three consistency checks were run. No case label disagrees with the pool folder it came from. None of the 30,571 flagged line numbers points at a blank line, so the scanner line numbers match the saved source. And 2,710 of the 2,714 masked files are unique; the four shared files are each shared by two cases with the same label. Near-duplicates are not removed. In a synthetic suite of constructed cases some are to be expected, and the split below is meant to limit their effect.

### Masking and Input Construction

OWASP Benchmark files carry information that reveals the answer without any code understanding. The test name is replaced by `BenchmarkTestXXXXX`, the `@WebServlet` path (which names the category) by a fixed path, resource paths containing a category folder (for example `/pathtraver-00/`) by `/MASKED/`, and the license header is removed. The same masking is applied to the alert text. Rule identifiers and messages from the tools are kept, because an analyst triaging the alert sees them too. They reveal the *type* of the suspected vulnerability, not whether it is real.

For each case, findings are grouped by (tool, rule, message) into lines of the form `tool | rule | message | lines`, at most 12 per case. Two code views are stored: the whole masked file, and a *window* made of each flagged line with four lines of context on each side (narrowed to two, one and then zero lines if the window would exceed 70 lines).

CodeBERT accepts at most 512 tokens. Measured with its tokenizer, the median alert-plus-window input has 1,057 tokens and 87.5% of cases exceed 512, more often for TP cases (92.9%) than for FP cases (81.6%). Cutting at 512 would therefore remove content from TP cases more often, and the amount removed could itself leak the label. I build each input under fixed token budgets, always checked with the real tokenizer on the final text. The *alert part* (120 tokens) has a header with the tools and the number of findings, then one line per (tool, rule) group with the message cut to 10 words and repeats merged with a count; whole lines are dropped from the end until it fits. The *code part* (370 tokens) is built from the whole masked file: flagged lines first, then their neighbours, widening one line at a time, with the largest set that fits found by binary search; indentation is removed and skipped regions are marked `// ...`. The two parts are passed as a text pair. No case then exceeds 512 tokens.

Some asymmetry remains and I report it. Some alert lines are dropped in 65.7% of TP cases and 32.9% of FP cases, and at least one flagged line is lost in 3.3% of TP and 1.3% of FP cases. The two single-input controls below address this.

### Model and Training

I fine-tune `microsoft/codebert-base` [17] end to end as a binary sequence classifier (TP = 1); the score of a case is the softmax probability of the TP class. The recipe was fixed before any test result was seen and is identical for every split (Table IV). Leave-one-category-out evaluation needs 11 runs per input variant, 33 in all. Training took a median of 52 minutes per run for alert + code, 62 for code only and 23 for alert only, about 29 hours of laptop time in total.

TABLE IV. FINE-TUNING SETTINGS

| Setting | Value |
|---|---|
| Pre-trained model | microsoft/codebert-base (RoBERTa architecture, about 125M parameters) |
| Maximum input length | 512 tokens |
| Optimizer | AdamW [18], weight decay 0.01 |
| Learning rate | 2 × 10⁻⁵, linear decay, 10% warm-up |
| Epochs | 3 |
| Effective batch size | 16 (batch 1 × gradient accumulation 16) |
| Gradient clipping | 1.0 |
| Validation slice | 10% of the training side, stratified by label |
| Seed | 0 (one seed per split) |
| Hardware | Apple M1, 8 GB unified memory, MPS backend, gradient checkpointing |

The small batch with gradient accumulation and gradient checkpointing is needed to fit training in 8 GB; neither changes what the model learns beyond floating-point effects.

### Shortcut Baselines and Controls

Every CodeBERT result is read against baselines that cannot understand code as a program. If they score as well as CodeBERT, the dataset rewards surface regularities and a good CodeBERT score is not evidence of code understanding. All are trained with scikit-learn [19] on the same cases: (1) which of the four tools flagged the case and how many; (2) the above plus number of findings, file and window lengths, and character lengths of alert and window; (3) TF-IDF of identifier-like tokens (single tokens and pairs) from the alert text; (4) the same from the code window; (5) both blocks together, all with logistic regression (C = 1.0); and (6) gradient boosting on plain token counts (the 1,500 most frequent tokens per field) plus the numeric features of (2), with fixed settings (histogram gradient boosting, 200 iterations, learning rate 0.05, depth 4, L2 1.0). Vocabularies and scalings are fit on the training side only and no setting is tuned. The baselines read a 70-line window, while CodeBERT reads a 370-token selection of the whole file. The window is often longer (median 861 tokens), so on many cases the baselines see more code text than CodeBERT. This works against CodeBERT and is a limitation of the comparison.

Two single-input CodeBERT variants use the same recipe: *alert-only* (500 tokens of alert, no code) and *code-only* (500 tokens of code, no alert). If alert-only matches the full model, the code adds little; if code-only matches it, the alert text and its truncation pattern are not what drives the result.

### Evaluation Splits

**Leave-one-category-out (LOCO, headline).** Each of the 11 categories is held out in turn; the model is trained on the other ten and tested on the held-out one. Holding out a category removes its near-duplicates from the training data, but shared helper code can still carry signal across categories (Section IV), so this split is a stricter test than a random one, not a guarantee against shortcuts. It also matches a filter meeting a kind of vulnerability it was not trained on, and held-out groups have been used before: projects in [6] and CWE families in [25]. **Random stratified 5-fold (in-distribution reference).** Similar cases can fall on both sides, so it is run only for the token baselines and reported only as a reference. I did not train CodeBERT on it. In both splits the validation slice is drawn from the training side with a fixed seed and is never trained on. The baselines use exactly the same training, validation and test cases as the CodeBERT run for each category, checked case by case against the saved predictions.

### Operating Point and Threshold Rules

The best agent configuration in [1] keeps 1,097 of 1,411 completed TP runs (77.7%) and passes 83 FPs, 6.4% of the 1,303 alerted FP cases (6.3% of the 1,325 non-vulnerable cases used in [1]). I compare at this TP retention, so every threshold rule aims at keeping 77.75% of TPs. Matching TP retention is not new here: Xiong and Zhang [1] report the agent's TP retention, and Wagner et al. [11] make keeping every true positive their goal on the OWASP Benchmark. Because the agent gives a yes/no verdict and the others give scores, a threshold has to be chosen without looking at the held-out category.

- **P1 (planned).** The threshold keeps 77.75% of the TPs in the validation slice. I report the TP retention and FP pass-through actually achieved on the held-out category; they can differ from 77.75%, and how much they differ shows how well a threshold learned on some categories transfers to a new one.
- **P2 (post-hoc, CodeBERT arms).** P1 turned out to transfer badly (Section IV), because the validation slice shares its categories with the training data. P2 takes the threshold from the TP *test* scores of the other ten folds, that is, scores of categories the scoring model never saw. This is only approximately nested: those ten models were trained with the held-out category's labels, which the model under test never saw. Only one scalar crosses over.
- **Nested rules (post-hoc, cheap models).** For gradient boosting and the hybrid, every training category is scored by a model trained without it, so each training case has an out-of-category score. Rule *T77* keeps 77.75% of the training-side TPs; rule *TAG* keeps as many training-side TPs as the agent itself keeps on the training side (72.7% to 84.0% across the 11 splits). T77 was run first. TAG was added after T77 left the hybrid below the agent's TP retention, and it was fixed before it was run. No third rule was tried, since more variants would amount to tuning on the test categories.
- **Pooled oracle (reference only).** One threshold on the pooled test scores of all 11 folds, chosen with test labels so that 77.75% of all TPs are kept. It is optimistic and not deployable.

### Post-hoc Extensions

*Hybrid.* A logistic-regression stacker (C = 1.0) takes four inputs: the agent's verdict, its confidence score, the gradient-boosting logit, and their product. It is fitted on the training-side cases with their out-of-category scores. The agent needs no training, since its verdicts are fixed by the artifact.

*Pilot routing.* A team labels a small pilot of k alerts of a new category (k/2 TP and k/2 FP, each capped at half of that class), measures the agent, gradient boosting (TAG) and the hybrid (TAG) on it, and uses the arm with the highest Youden J (TP rate minus FP rate) for the rest; ties go to the agent, then gradient boosting, then the hybrid. The chosen arm and the agent are scored on the same non-pilot cases. I simulate 2,000 random pilots per k, with headline k = 20 and k = 10 and 40 reported. The criterion for "exceeds the agent" was written into the script before the run: mean paired gain in TPs kept above zero, mean paired change in FPs passed below zero, and routed not worse than the agent on both measures in at least 90% of pilots. This is a criterion fixed in advance, not an external registration.

*Marker audit and stress test.* A token can point the same way in many categories because the generator reuses helper code. I list tokens with a TP share of at least 0.9 or at most 0.1 (with at least 5 cases) in several categories. As a stress test, fixed before it was run, I remove every token that does so in six or more categories (12 tokens) from the word-count features and repeat the gradient-boosting, hybrid and routing runs. This removes known single-token cues only; it cannot show that no shared cue remains.

*Failure audit.* A descriptive pass, not a result in itself. For each category it lists the scanner rules (tool and rule name) that best separate TP from FP cases, with J = share of TP cases with the rule minus share of FP cases with it. The rule is chosen on the category's own labels, so J is an upper bound on what one rule can do, not a filter. It also counts keywords in the agent's free-text reason for the cases it dismissed (a regular expression, not a manual review), and reads a random sample of those reasons by hand.

### Metrics and Statistics

I report AUC, TPs kept (the share of TP cases at or above the threshold, real vulnerabilities still reported) and FPs passed (the share of FP cases at or above it, false alarms that still reach an analyst). FPs passed is always given with TPs kept, since a filter that removes real vulnerabilities is not a good filter however many false alarms it removes. Because pooled AUC mixes scores from 11 models with different calibration, per-category AUC and its mean over categories are primary. Pooled TPs kept and FPs passed are computed from summed counts. Differences from the agent are given with a paired bootstrap over cases (2,000 resamples, 95% percentile interval, the same resamples for every arm). The interval covers case sampling only. It does not cover training randomness (one seed per configuration) or the choice of categories, and three categories are small (xpathi 35 cases, ldapi 59, securecookie 67).

### What the Comparison Does Not Control

The two arms differ in ways the design cannot remove, and every table that sets them side by side states this.

- **Input.** The agent sees the unmasked file and the raw findings of all four tools, and can browse the repository. In all 2,714 task files the package name (`org.owasp.benchmark.testcode`) and the servlet path naming the category are visible. My models see a masked, token-limited view.
- **Training.** The agent uses no training labels. The other arms learn from labelled cases of ten categories, and pilot routing also uses labelled cases of the new one.
- **Verdict.** The agent is asked for one verdict on "one or more SAST findings" per case, with a rule to be conservative about TP, and returns TP or FP for every case (none UNKNOWN). The ground-truth label belongs to the case, that is, to the weakness the test case was written to contain. The other arms are trained on that case-level label directly.
- **Cost.** From the saved runs, the agent used on average 10.5 model calls and 132,888 input tokens per case, $0.154 (median $0.136) per case and $418 for the 2,714 cases, as logged by SWE-agent. CodeBERT fine-tuning took about 29 hours of laptop time; the nested gradient-boosting and stacker evaluation took 188 seconds. Inference time of the fine-tuned model was not measured.

The result is therefore a comparison of practical filtering strategies on identical alerts, not of model capability under equal conditions.

### Reproducibility

The pipeline is a set of scripts (`build_dataset.py`, `train_codebert.py`, `baselines.py`, `agent_verdicts.py`, `calibration_eval.py`, `hybrid_eval.py`, `pilot_routing.py`, `marker_audit.py`, `failure_audit.py`, `agent_cost.py`, `make_tables.py`) in the project repository [TODO: link if made public]. `make_tables.py` regenerates every table of Section IV from saved per-case results and checks them against earlier logged values. The OWASP Benchmark data and the case table are not redistributed; they come from the artifact [2].

## References (new in this section; continue the Section II list)

[17] Z. Feng et al., "CodeBERT: A pre-trained model for programming and natural languages," in *Findings Assoc. Comput. Linguistics: EMNLP 2020*, 2020, pp. 1536–1547, doi: 10.18653/v1/2020.findings-emnlp.139.

[18] I. Loshchilov and F. Hutter, "Decoupled weight decay regularization," in *Proc. Int. Conf. Learn. Represent. (ICLR)*, 2019. [Online]. Available: https://openreview.net/forum?id=Bkg6RiCqY7

[19] F. Pedregosa et al., "Scikit-learn: Machine learning in Python," *J. Mach. Learn. Res.*, vol. 12, pp. 2825–2830, 2011.
