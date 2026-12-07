<!--
DRAFT 3 of Section II for the IEEE template. Plain markdown, unnumbered headings (the template numbers them).
This file is new. Draft 1 (section2_related_work.md) is untouched.

Notes for the author (delete before moving into Word):
- No [VERIFY] tags remain. Each tag from draft 1 was cleared only after the paper's arXiv page, full text, Crossref record or repository record was opened in this pass. Claims about [6], [11], [14] and [15] were checked against their arXiv versions, and the venue data against Crossref; the published versions were not read. The statement that [9]–[13] are not compared with a fine-tuned model was checked in their arXiv HTML (the claim is not made for [8], which was read at abstract level). Claims about [26] rest on its arXiv abstract, and about [4], [5], [7], [8], [9], [10], [16], [20] on abstracts or record pages. The hand-over note in the shared notes folder lists what was and was not checked.
- Numbering: [1]-[16] keep their positions. New references start at [20] because Section III already uses [17] (CodeBERT), [18] (AdamW) and [19] (scikit-learn). Renumber all sections together, by order of first appearance, when you assemble the paper. The Word file docs/paper/sections_II-IV.docx (python3 scripts/make_docx.py, command in docs/log.md) renumbers the references by first citation; these markdown files keep the old numbers, so edit them and rebuild rather than editing the Word file.
- Preprints are labelled "preprint" in the text and "arXiv preprint" in the list: [9], [10], [12], [13], [20], [22], [24], [25], [26]. Facts about the base paper [1] were re-checked in this pass against its arXiv version (arXiv:2601.22952 v3, which lists the ISSTA 2026 DOI used in [1]).
- "Case" in this paper means one OWASP test file with all findings from the four tools. Sun et al. [22] use "case" for one request-response pair, which is finer. The text says so.
- Sentences that begin "In the literature I reviewed" describe the searches done for this pass. They are not proof that nothing else exists. Delete the one in "Combining Cheap Models and LLMs" and the one in "Positioning" if you prefer to make no absence statement at all.
- The "This work" row of Table I describes the design in Sections III and IV, including the two post-hoc parts. Update it if those sections change.
-->

## Background and Related Work

### Static Analysis Alerts and False Positives

Static application security testing (SAST) tools search source code for patterns and data flows that may indicate vulnerabilities. They raise many alerts that do not correspond to real vulnerabilities, and each alert must be triaged by a person. The OWASP Benchmark v1.2 is a Java test suite built to measure the speed and accuracy of vulnerability detection tools; the vulnerabilities it deliberately includes are meant to be exploitable [3]. Its expected-results file lists 2,740 servlet test cases in 11 CWE categories, of which 1,415 are labelled vulnerable and 1,325 are not [3]. Xiong and Zhang report that the union of four SAST tools (CodeQL, Semgrep, SonarQube and Joern) flags 1,303 of the 1,325 non-vulnerable cases, a baseline false-positive rate of 98.3% [1].

### Learning-Based Alert Filtering

A long line of work treats alert filtering as supervised classification, often called actionable warning identification (AWI). A survey gathers 51 primary studies of machine learning for this task, published up to September 2023 [4]. Kharkar et al. trained transformer-based models to identify false-positive warnings from a static analyzer and report a 17.5% improvement in the precision of static analysis, across null-dereference and resource-leak warnings [5]. A feasibility study fine-tuned five pre-trained code models, CodeBERT among them, on more than 10,000 SpotBugs warnings from ten open-source projects [6]. All five beat the earlier machine-learning approach, code from the method containing a warning worked better than code from its line numbers, and the cross-project setting was harder than the within-project one [6]. Xue et al. argue that common ways of collecting "actionable" labels admit many invalid warnings, and propose a weakly supervised, two-stage recommender built on UniXcoder [7]. A fine-tuned CodeBERT filter, and a test on held-out projects, are therefore not new in themselves [6]. These studies cover general bug warnings, not security alerts pooled from several tools.

### LLM-Based Alert Filtering

Wen et al. proposed LLM4SA, which extracts the code relevant to a warning by program-dependence traversal and queries an LLM with customized questions; they report 81.13% precision and 94.64% recall on 9,547 warnings from Juliet and 11 C/C++ projects [8]. LLM4FPM (preprint) supplies line-level slices from an extended code property graph and the files related to a warning, and evaluates on Juliet, D2A and real C/C++ projects [9]. LLM4PFA (preprint) checks path feasibility with LLM-generated constraints [10]. On the OWASP Benchmark, Wagner et al. prompted LLMs while trying to keep every true positive, so treating true-positive retention as a requirement is not new [11]. They also report that combining detections from different LLMs would lift the share of false positives found without missing genuine weaknesses from about 62.5% to about 78.9% [11]. ZeroFalse (preprint) gives the model CodeQL data-flow traces and CWE-specific rubrics, and evaluates on 1,974 OWASP cases that CodeQL alerted on [12]. QASecClaw (preprint) is a multi-agent system that filters Semgrep findings and reports that false positives fell from 560 to 64 while 40 of 1,273 true positives were lost [13]. In the texts I read, [9]–[13] are compared with the raw analyzer or with other LLM methods, not with a model fine-tuned on the filtering task.

### Agentic Filtering: The Base Study

Xiong and Zhang compare three agent frameworks (Aider, OpenHands and SWE-agent) with three backbone models (Claude Sonnet 4, GPT-5 and DeepSeek Chat) on one task: given a SAST alert and access to the code base, decide whether the alert is a true vulnerability or a false alarm [1]. The best configuration, SWE-agent with Claude Sonnet 4, lowers the residual false-positive rate on OWASP from 98.3% to 6.3%, a drop of 92.1 percentage points (the rates shown are rounded). The cost is that it labels 314 of 1,411 completed true-vulnerability runs (22.25%) as false alarms. These misses are concentrated in a few CWEs, including CWE-327 (77.17%), CWE-328 (84.50%) and CWE-501 (77.11%) [1]. Cost per task ranges from about $0.003 to about $0.19 across configurations [1]. The authors release the saved predictions and trajectories [2]. They list CWE-aware, cost-adaptive agent strategies and human-in-the-loop auditing as future work [1].

### Learned Models Versus LLMs

A few studies compare learned models with LLMs, and some report that cheap models can match them. Ni et al. triage taint flows reported by a dynamic analyzer for Node.js packages, and compare classical machine learning, a graph neural network (GNN), a GNN–LLM hybrid, zero-shot LLMs and fine-tuned LLMs [14]. Supervised models matched or exceeded zero-shot LLMs, and a gradient-boosting model came within about one F1 point of the best model at much lower compute [14]. Du et al. evaluate LLM-based filtering on alarms from an industrial analyzer; their learning-based baselines were applied without fine-tuning on the filtering task and performed poorly [15]. A TU Delft master's thesis reports that an optimized Random Forest gave better predictions and calibration than Claude 4.x models on a Java warning dataset, which made the LLMs' computational overhead unnecessary [16]. Deshapriya et al. (preprint) test LLMs with debate and self-consistency patterns on four manually annotated warning datasets; the best F1 ranged from 0.52 to 0.96 across datasets, and the patterns did not help in most scenarios [20]. None of these compares a fine-tuned model with tool-using LLM agents on the same SAST alerts. The classical models in [14] and [16] also rely on provenance or metadata features. My baselines mostly read word tokens of the alert text and a code window (gradient boosting also uses tool flags and length counts), and my CodeBERT arm reads the alert text and a token-limited selection of the file.

### Combining Cheap Models and LLMs

Lin's AdaTaint trains logistic regression or gradient-boosted trees on LLM code embeddings and static features to filter taint alerts [21]. A gradient-boosted alert filter over LLM-derived features therefore exists, although it uses embeddings, not an agent's verdict, and was evaluated on Juliet, C benchmarks and three real-world projects, not on the OWASP Benchmark [21]. Ni et al. likewise combine learned and LLM representations in a GNN–LLM hybrid [14]. Sun et al. (preprint) study a scanner–LLM cascade for dynamic scanning on DVWA and WebGoat [22]. They argue that when one decision covers several detections grouped into an alert, removing a false positive also removes the true positives grouped with it, and they state as a proposition that every trade-off reachable with alert-level decisions is also reachable with case-level decisions [22]. On their small sample (21 false positives), deciding per case removed one more false positive, a 4.7-point higher reduction rate than the best alert-level operating point, which the authors describe as sample-dependent [22].

This bears on my setting. I use "case" for one OWASP test file with all findings the four tools report on it, which is coarser than their "case" (one request–response pair), and the agent gives one verdict per file. In their terms that is a group-level decision, so some of the true-positive losses analysed in Section IV may reflect the aggregation effect they describe. In the literature I reviewed, I did not find a study that stacks a gradient-boosting model on released agent verdicts or routes by category from a small labelled pilot.

### Shortcuts and Held-Out Evaluation

Several papers report detectors that score well for the wrong reasons. Khurana et al. (workshop paper) report that deep-learning detectors exceeding 97% validation accuracy can fail on real-world secure code that uses security APIs, call this keyword bias, and add a 50-dimensional security feature vector to CodeBERT, with adversarial fine-tuning, to reduce it [23]. They train on CVE-derived Java samples, not on the OWASP Benchmark, and detect vulnerabilities rather than filter alerts [23]. Chen et al. (preprint) fine-tuned 8B-parameter LLMs on C/C++ Juliet cases and tested them on the OWASP Benchmark [24]. Text fine-tuning raised the false-positive rate (Qwen3-8B: 0.763 zero-shot, 1.000 at full scale) while F1 stayed stable, and the authors attribute this to memorised surface cues [24]. Surface cues on OWASP data have therefore been reported; their design is cross-language transfer, not held-out categories.

Held-out groups appear elsewhere. JavaVulBench (preprint) ships a split that holds out whole CWE families, under which the F1 of its fine-tuned CodeBERT fell from 0.422 on a random split to 0.118; its harness also compares encoder classifiers with API-served LLMs, including Claude Sonnet 4, on Java CVE methods [25].

### Positioning of This Work

Table I summarizes the closest works. This study is a controlled comparison on the alerts, labels and agent verdicts of [1], which I keep fixed. It adds three parts. Part (a) is a CodeBERT model fine-tuned to decide, from an alert and its code, whether the alert is a true vulnerability, with code-only and alert-only controls, scored on the same alerts. Part (b) is a gradient-boosting stacker over the agent's verdict and a per-category routing rule chosen from a small labelled pilot; both were designed after seeing per-category results and are therefore post-hoc. Part (c) is a set of shortcut checks (word-count baselines and a marker audit) and leave-one-category-out evaluation. Each ingredient has precedent: a fine-tuned encoder filter and a held-out-project test [6], learned-versus-LLM comparisons [14]–[16], a gradient-boosted filter on LLM features [21], surface-cue effects [23], [24] and a held-out CWE-family split [25]. In the literature I reviewed, I found no study that combines them against released agent verdicts on the same OWASP alerts.

TABLE I. COMPARISON WITH CLOSEST RELATED WORK

| Work | Uses OWASP Benchmark | (a) Fine-tuned model vs. LLM, same alerts | (b) Cheap model combined with LLM | (c) Held-out groups, leakage or shortcut check |
|---|---|---|---|---|
| Xiong and Zhang [1] | Yes | No | No | Part |
| Wagner et al. [11] | Yes (subset) | No | No | Part |
| ZeroFalse [12], QASecClaw [13] | Yes | No | No | No |
| Ni et al. [14] | No (Node.js) | Part | Part | No |
| Du et al. [15] | No (industrial) | Part | No | No |
| Ning thesis [16] | No (Java warnings) | Part | No | ? |
| Ge et al. [6] | No (SpotBugs) | No | No | Part |
| Lin [21] | No | No | Part | No |
| Sun et al. [22] | No (DAST) | No | Part | No |
| Khurana et al. [23] | No | No | No | Part |
| Chen et al. [24] | Yes (as test data) | No | No | Part |
| Szolnoki and Antal [25] | No (CVE methods) | Part | No | Yes |
| This work | Yes | Yes | Yes (post-hoc) | Yes |

Key: Yes = done in the paper. Part = a related but different form, described in the text. No = not found in the paper as I read it. ? = not checked.

### Evaluation Caveats

Four caveats shape how results should be read. (1) The OWASP Benchmark is synthetic: its test cases are deliberately constructed and labelled by design [3], so a model can do well by learning regularities of the suite itself, as the surface-cue reports above suggest [23], [24]. I therefore add code-only, alert-only and token-based baselines and a leave-one-category-out split. (2) Public suites may be known to LLMs. Wagner et al. note that they cannot know whether the OWASP Benchmark was in an LLM's training data [11], and Klieber et al. (preprint) found that o4-mini could often reconstruct the original identities of sanitized Juliet test cases [26]. Xiong and Zhang address leakage with a separate post-cutoff C/C++ pool from OSS-Fuzz, where the agent identifies 95.5% of false positives [1]; my comparison uses the OWASP alerts only, and I cannot rule out that the agent, which reads the unmasked files, recognizes them. (3) Alert pools differ across studies. The pool in [1] has 1,303 false positives from four tools, while [12] starts from 525 CodeQL-alerted false positives and [13] from 560 Semgrep false positives, so their numbers cannot be compared directly. (4) Labels are not always reliable [7]. Here the OWASP ground truth is taken as given; it belongs to the intended weakness of a test file, not to every finding reported on it, and file-level scoring cannot always show whether the intended instance was the one reported [13].

## References (draft, IEEE style)

[1] Y. Xiong and T. Zhang, "Sifting the noise: A comparative study of LLM agents in vulnerability false positive filtering," *Proc. ACM Softw. Eng.*, ISSTA, 2026, doi: 10.1145/3832100.

[2] "ISSTA 2026 artifact package for Sifting the Noise: A comparative study of LLM agents in vulnerability false positive filtering," Zenodo, 2026, doi: 10.5281/zenodo.21282004.

[3] OWASP Foundation, "OWASP Benchmark Project," version 1.2. [Online]. Available: https://owasp.org/www-project-benchmark/. Test cases and expected results: https://github.com/OWASP-Benchmark/BenchmarkJava (accessed Dec. 6, 2026).

[4] X. Ge et al., "Machine learning for actionable warning identification: A comprehensive survey," *ACM Comput. Surv.*, vol. 57, no. 2, pp. 1–35, 2024, doi: 10.1145/3696352.

[5] A. Kharkar et al., "Learning to reduce false positives in analytic bug detectors," in *Proc. 44th Int. Conf. Softw. Eng. (ICSE)*, 2022, pp. 1307–1316, doi: 10.1145/3510003.3510153.

[6] X. Ge et al., "Pre-trained model-based actionable warning identification: A feasibility study," *ACM Trans. Softw. Eng. Methodol.*, vol. 35, no. 8, pp. 1–29, 2026, doi: 10.1145/3777369. (Also arXiv:2403.02716.)

[7] Z. Xue et al., "Actionable warning is not enough: Recommending valid actionable warnings with weak supervision," in *Proc. IEEE/ACM 48th Int. Conf. Softw. Eng. (ICSE)*, Rio de Janeiro, Brazil, 2026, pp. 2198–2210, doi: 10.1145/3744916.3773133.

[8] C. Wen et al., "Automatically inspecting thousands of static bug warnings with large language model: How far are we?," *ACM Trans. Knowl. Discov. Data*, vol. 18, no. 7, pp. 1–34, 2024, doi: 10.1145/3653718.

[9] J. Chen et al., "Utilizing precise and complete code context to guide LLM in automatic false positive mitigation," arXiv preprint arXiv:2411.03079, 2024.

[10] X. Du et al., "Minimizing false positives in static bug detection via LLM-enhanced path feasibility analysis," arXiv preprint arXiv:2506.10322, 2025.

[11] J. Wagner, S. Müller, C. Näther, J.-P. Steghöfer, and A. Both, "Towards effective complementary security analysis using large language models," in *Proc. IEEE Int. Conf. Intell. Secur. Informat. (ISI)*, 2025, pp. 21–28, doi: 10.1109/ISI65680.2025.11201186. (Also arXiv:2506.16899.)

[12] M. Iranmanesh et al., "ZeroFalse: Improving precision in static analysis with LLMs," arXiv preprint arXiv:2510.02534, 2025.

[13] M. R. Ameen, M. T. U. Alam, and A. Islam, "QASecClaw: A multi-agent LLM approach for false positive reduction in static application security testing," arXiv preprint arXiv:2605.01885, 2026.

[14] R. Ni et al., "Learning to triage vulnerability reports from program analysis: An empirical study in Node.js," in *Proc. 41st IEEE/ACM Int. Conf. Autom. Softw. Eng. (ASE)*, Munich, Germany, 2026, pp. 2626–2638, doi: 10.1145/3832783.3837503. (Also arXiv:2510.20739.)

[15] X. Du et al., "Reducing false positives in static bug detection with LLMs: An empirical study in industry," in *Proc. IEEE/ACM 48th Int. Conf. Softw. Eng.: Softw. Eng. Pract. (ICSE-SEIP)*, 2026, pp. 716–727, doi: 10.1145/3786583.3786910. (Also arXiv:2601.18844.)

[16] V. Y. Ning, "Beyond the noise: Leveraging machine learning vs LLMs to prioritize ASAT warnings based on actionability probability," M.Sc. thesis, Delft Univ. Technol., Delft, The Netherlands, 2026. [Online]. Available: https://repository.tudelft.nl/record/uuid:bd449323-7b85-4e05-8239-c4e218dc73a8

[20] L. Deshapriya, S. A. Licorish, B. J. Woodford, and G. Dick, "Beyond benchmarks: Evaluating large language models and agentic patterns for static code analysis warning classification," arXiv preprint arXiv:2611.19086, 2026.

[21] S. Lin, "LLM-driven adaptive source–sink identification and false positive mitigation for static analysis," in *Proc. 8th Int. Conf. Comput. Inf. Sci. Artif. Intell. (CISAI)*, Wuhan, China, 2025, pp. 281–285, doi: 10.1145/3773365.3773410. (Also arXiv:2511.04023.)

[22] H. Sun, Y. Yao, C. Xie, and Y. Lin, "Case-level verification in scanner–LLM cascades: Overcoming the alert aggregation bottleneck to expand the FRR–TPR trade-off space," arXiv preprint arXiv:2610.08406, 2026.

[23] A. Khurana, T. Farasat, J. Posegga, and F. Lemmerich, "Mitigating keyword bias in Java vulnerability detection through dual-stream CodeBERT with security feature engineering," in *Proc. Generative Code Intelligence Workshop (GeCoIn'26), IJCAI-ECAI 2026*, Bremen, Germany, Aug. 2026, CEUR Workshop Proc., vol. 4238, paper 1. [Online]. Available: https://ceur-ws.org/Vol-4238/paper1.pdf

[24] M. Chen, L. Wang, Y. Qin, Y. Wang, B. Wu, and D. Liu, "How code representation shapes false-positive dynamics in cross-language LLM vulnerability detection," arXiv preprint arXiv:2604.27714, 2026.

[25] N. S. Szolnoki and G. Antal, "JavaVulBench: A Java vulnerability benchmark with realistic splits, a unified multi-backend harness, and a leakage-aware evaluation mode," arXiv preprint arXiv:2607.02825, 2026.

[26] W. Klieber, D. Svoboda, L. Flynn, and R. Martins, "Using LLMs to adjudicate static-analysis alerts with error reduction techniques," arXiv preprint arXiv:2607.09979, 2026.
