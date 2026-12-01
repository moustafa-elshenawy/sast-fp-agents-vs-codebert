<!--
DRAFT 1 of Section III for the IEEE template. Plain markdown, unnumbered headings (the template numbers them).
Written 2026-12-01 from the code in scripts/ at commit 8df616d. Every number below was taken from
the code, the dataset build, or the run logs; nothing here is a result claim.

Notes for the author (delete before moving into Word):
- Reference numbers continue from Section II ([1]-[16]). [17]-[19] are new and come from memory:
  check authors, venue and pages before submission ([VERIFY]).
- "We" is used to match the Section II draft. If you prefer "I" for a single-author paper, change both.
- [TODO] marks places that need a number or a decision that does not exist yet.
- Fig. 1 is a placeholder: a simple left-to-right pipeline diagram.
- Section IV (results) will need: per-category agent verdicts extracted from the artifact (no script yet).
-->

## Proposed Design

### Overview

The study is a controlled comparison on fixed alerts. The alerts, ground-truth labels and agent verdicts all come from the released artifact of Xiong and Zhang [1], [2]. To these we add one new arm: a CodeBERT model [17] fine-tuned to decide, from a scanner alert and its code, whether the alert is a true positive (TP) or a false positive (FP). Because the OWASP Benchmark is generated from templates [3], the design also contains shortcut baselines that do not read the code as a program, and an evaluation split that holds out whole vulnerability categories. Fig. 1 shows the pipeline.

Fig. 1. [TODO: diagram] Artifact (alerts, labels, code) → case table with masking → input builder (token budgets) → {CodeBERT, shortcut baselines} → leave-one-category-out evaluation → comparison with released agent verdicts at a matched true-positive retention.

### Data and Unit of Analysis

The unit of analysis is the *case*: one OWASP Benchmark test file together with all SAST findings raised on it. This matches the unit of the agent runs in [1], where each agent task is one test case. The case table is built from three parts of the artifact [2]:

1. labels and CWE categories from the benchmark's `expectedresults-1.2.csv` file;
2. the findings of the four tools (CodeQL, Semgrep, SonarQube and Joern) from the per-case task files;
3. the Java source of each case, taken from the task description given to the SWE-agent + Claude Sonnet 4 configuration.

The FP pool contains the 1,303 non-vulnerable cases flagged by at least one tool. The TP pool contains the 1,415 vulnerable cases. Four TP cases (three crypto, one xss) have no saved source code in the artifact and are excluded, leaving 2,714 usable cases (1,411 TP, 1,303 FP). The four excluded cases are exactly those with no saved SWE-agent + Claude Sonnet 4 run in the artifact, which holds 1,411 TP run folders, matching the 1,411 completed TP runs reported in [1]. Both arms are therefore scored on the same 1,411 TP cases and 1,303 FP cases. Table II gives the distribution by category.

Three consistency checks were run on the table. No case label disagrees with the pool folder it came from. None of the 30,571 flagged line numbers points at a blank line, which indicates that the scanner line numbers match the saved source. And 2,710 of the 2,714 masked files are unique; the four shared files are each shared by two cases with the same label. Near-duplicates are not removed. Because the benchmark is template-generated, near-duplicates are expected, and the split design below is meant to limit their effect.

TABLE II. USABLE CASES BY CATEGORY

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
| **Total** | | **1,303** | **1,411** | **2,714** |

<!-- Counts and CWE numbers from dataset.csv (has_code = True), checked 2026-12-01.
     The 4 excluded TP cases: BenchmarkTest00119, 01480, 02018 (crypto) and 02588 (xss). -->

### Masking

OWASP Benchmark files carry information that reveals the answer without any code understanding. The test name (`BenchmarkTestNNNNN`) is replaced by `BenchmarkTestXXXXX`. The `@WebServlet` annotation, whose path names the category, is replaced by a fixed path. Resource paths that contain a category folder (for example `/pathtraver-00/`) are replaced by `/MASKED/`. The license header at the top of each file is removed. The same masking is applied to the alert text.

Rule identifiers and messages from the tools are kept, because a human analyst triaging the alert sees them too. They reveal the *type* of the suspected vulnerability, not whether it is real.

### Alert and Code Text

For each case, the findings are grouped by (tool, rule, message). Each group becomes one line of the form `tool | rule | message | lines`, with at most 12 groups per case. For CodeQL path findings, the start and end lines of the data flow are added when they differ. Two code views are stored:

- the whole masked file;
- a *window*: each flagged line with four lines of context on each side, narrowed to two, one and then zero lines of context if the window would exceed 70 lines.

### Input Representation for CodeBERT

CodeBERT accepts at most 512 tokens. Measured with its tokenizer, the median alert-plus-window input is 1,057 tokens, and 87.5% of cases exceed 512 tokens. They exceed it more often for TP cases (92.9%) than for FP cases (81.6%). Cutting the input at 512 tokens would therefore remove content from TP cases more often than from FP cases, and the amount removed could itself act as a label signal.

To avoid this, each input is built under fixed token budgets that are always checked with the real tokenizer on the final joined text:

- **Alert part (120 tokens).** A header line lists the tools and the number of findings. One line follows per (tool, rule) group: the message is shortened to 10 words, and repeated findings are merged with a count (for example `x3`). Whole lines are dropped from the end until the part fits.
- **Code part (370 tokens), built from the whole masked file.** Flagged lines are taken first, then their neighbours, widening outwards one line at a time. The largest set of lines that fits is found by binary search. Indentation is removed, and skipped regions are marked with `// ...`.
- The two parts are passed to the model as a text pair (alert first, code second).

After this step no case exceeds 512 tokens. Some asymmetry remains, and we report it rather than hide it. Across all 2,714 cases, some alert lines are dropped in 65.7% of TP cases and 32.9% of FP cases. At least one flagged line is lost in 3.3% of TP cases and 1.3% of FP cases. The two single-input controls described under Controls address this.

### Model and Training

We fine-tune `microsoft/codebert-base` [17] end to end as a binary sequence classifier (TP = 1). The score of a case is the softmax probability of the TP class. The training recipe was fixed before any test result was seen, and it is identical for every split (Table III).

TABLE III. FINE-TUNING SETTINGS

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

The small batch with gradient accumulation and gradient checkpointing is needed to fit training in 8 GB of memory. Neither changes what the model learns beyond floating-point effects. One training run takes about 45 to 55 minutes, depending on the size of the training side.

### Shortcut Baselines

Every CodeBERT result is compared with baselines that cannot understand code as a program. If these baselines score as well as CodeBERT, the benchmark rewards surface regularities, and a good CodeBERT score cannot be taken as evidence of code understanding. All baselines are trained with scikit-learn [19] on the same cases:

1. **Tools:** which of the four tools flagged the case, and how many.
2. **Tools + lengths:** the above plus number of findings, file length, window length and character lengths of the alert and window.
3. **Alert text:** TF-IDF of identifier-like tokens (single tokens and pairs) from the alert text.
4. **Code window:** the same, from the code window.
5. **Alert + code:** both TF-IDF blocks together.
6. **Gradient boosting:** plain token counts (the 1,500 most frequent tokens per field) plus the ten numeric features of row 2, fed to a histogram gradient-boosting classifier with fixed settings: 200 iterations, learning rate 0.05, maximum depth 4, L2 regularization 1.0.

Rows 1 to 5 use logistic regression (C = 1.0). All vocabularies and scalings are fit on the training side only. No setting is tuned.

The baselines read the 70-line code window, while CodeBERT reads a 370-token selection from the whole file. The windows are often longer than 370 tokens (median window alone: 861 tokens), so on many cases the baselines see more code text than CodeBERT. This works against CodeBERT and is stated as a limitation of the comparison.

### Controls

Two single-input CodeBERT variants use the same recipe. The *alert-only* variant gets 500 tokens of alert and no code. The *code-only* variant gets 500 tokens of code and no alert. If the alert-only model matches the full model, the code adds little. If the code-only model matches it, the alert text and its truncation pattern are not what drives the result.

### Evaluation Splits

**Leave-one-category-out (headline).** Each of the 11 categories is held out in turn. The model is trained on the other ten and tested on the held-out category, giving 11 runs per model. A held-out category shares no template with the training data, so template memorization cannot help. This split also matches the realistic case of a filter facing a kind of vulnerability it was not trained on.

**Random stratified 5-fold (in-distribution reference).** Cases are split at random, stratified by label. Here near-identical template siblings fall on both sides of the split, so results are reported as an in-distribution reference only and never as the main result. In preliminary runs a logistic regression on alert and code text reached AUC 0.987 on this split, against 0.843 with categories held out.

In both splits, the validation slice is drawn from the training side only, with a fixed random seed, and is never trained on. The baselines use exactly the same training, validation and test cases as the CodeBERT run for each held-out category. This was checked case by case against the saved CodeBERT predictions.

### Operating Point and Threshold Rule

The best agent configuration in [1] (SWE-agent with Claude Sonnet 4) keeps 1,097 of 1,411 completed TP runs, a retention of 77.75%. It passes 83 FPs, which is 6.4% of the 1,303 alerted FP cases (6.3% of all 1,325 non-vulnerable cases, the denominator used in [1]). We compare at this TP retention. Two threshold rules are used:

- **Deployable rule.** The threshold is set so that 77.75% of the TP cases in the validation slice score at or above it, and is then applied unchanged to the test cases. We report the TP retention and FP pass-through actually achieved on the test cases. These may differ from 77.75%, and the size of that difference is itself a finding: it shows how well a threshold learned on some categories transfers to a new one.
- **Oracle rule (upper bound).** The threshold is set on the test cases' own TP scores so that exactly 77.75% are kept. This shows the best a model could do at the agent's retention, but it cannot be used in practice and is labelled as an upper bound wherever it is reported.

### Metrics

For each run we report:

1. **AUC**, which does not depend on a threshold;
2. **FP pass-through**: the share of FP cases scoring at or above the threshold, i.e. false alarms that would still reach an analyst;
3. **TP retention**: the share of TP cases at or above the threshold, i.e. real vulnerabilities that would still be reported.

FP pass-through is always given together with TP retention, because a filter that removes real vulnerabilities is not a good filter even when it removes many false alarms. Results are reported per held-out category as well as pooled. Pooled AUC mixes scores from 11 models with different calibration, so the per-category values are the primary ones. Pooled pass-through and retention under the deployable rule are computed from summed counts.

Three categories are small (xpathi 35 cases, ldapi 59, securecookie 67), so their per-category numbers are noisy. Each configuration is trained with one seed, and we do not report confidence intervals. [TODO: decide whether to add bootstrap intervals over cases; cheap, but not yet implemented.]

### Comparison with the Agent Verdicts

The agent arm is not re-run. Its verdicts are read from the released predictions [2] for the same cases and scored with the same metrics, overall and per category. [TODO: per-category extraction script not written yet.] The two arms differ in ways that the comparison cannot remove, and every table that sets them side by side states these differences:

- **Context.** The agent can browse the whole code base through its tools. The fine-tuned model sees a masked, token-limited view of one file.
- **Training.** The agent uses no training labels. The fine-tuned model is trained on labelled cases from the other categories.
- **Threshold.** The agent gives a yes/no verdict, while the fine-tuned model gives a score. Matching the agent's TP retention therefore needs a threshold, as described under Operating Point and Threshold Rule.
- **Cost.** The agent costs about \$0.003 to \$0.19 per task in [1]. The fine-tuned model costs one training run per split on a laptop, plus inference. [TODO: measure inference time per case.]

The result is therefore a comparison of two practical filtering strategies on identical alerts, not a comparison of model capability under equal conditions.

## References (new in this section; continue the Section II list)

[17] Z. Feng et al., "CodeBERT: A pre-trained model for programming and natural languages," in *Findings Assoc. Comput. Linguistics: EMNLP 2020*, 2020, pp. 1536–1547. [VERIFY]

[18] I. Loshchilov and F. Hutter, "Decoupled weight decay regularization," in *Proc. Int. Conf. Learn. Represent. (ICLR)*, 2019. [VERIFY]

[19] F. Pedregosa et al., "Scikit-learn: Machine learning in Python," *J. Mach. Learn. Res.*, vol. 12, pp. 2825–2830, 2011. [VERIFY]
