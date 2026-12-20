# Airtel Care and Retention Desk

## How to run

Use Python 3.12 or later from the repository root. The tested environment used Python 3.12.10 and the exact pins in `requirements.txt`. The mock ticket service uses `demo-key` by default and reads `CARE_API_TOKEN` when it is set.

```powershell
python -m pip install -r requirements.txt
python -B generate_data.py
python -B run_pipeline.py
```

The generator prints `2450 3582 8 30 16 40 14` and reproduces eight inputs. `run_pipeline.py` executes the following commands in this order and saves both pytest outputs.

```powershell
python -B part_a_ingest.py
python -B part_a_clean.py
python -B build_db.py
python -B run_queries.py
python -B part_b_reconcile.py
python -B part_c_stats.py
python -B part_d_model.py
python -B part_e_extract.py
python -B rag.py
python -B guards.py
python -B part_e_queue.py
python -B -m pytest -q -p no:cacheprovider tests/test_charts.py
python -B -m pytest -q -p no:cacheprovider tests/test_app.py
```

The pipeline writes three clean tables, `data/care.db`, and 51 results under `outputs/`. Benchmark and test durations vary by machine and run. [Chart test log](outputs/pytest_charts.txt) · [Streamlit test log](outputs/pytest_app.txt)

To open the offline console after the pipeline, run `python -m streamlit run app.py`. The question “What is the early closure fee on a two year contract?” returns the INR 1,500 policy from K08.

### A-1

The raw feed contains 30 exact duplicates and 20 records with stale subscriber keys. Counting these as independent examples could overweight some account histories and create overlap between training and test sets. The 60 missing and eight nonpositive charges would either remove observations or distort price as a risk signal. The five missing plan IDs and seven unknown plan IDs would lose subscribers during joins without a rejection record. [Audit](outputs/audit_report.csv) · [Rejections](outputs/rejected_rows.csv)

### A-2

On the same 200 masked charges, plan-median imputation had a mean absolute error of INR 50.25. Global mean and global median had errors of INR 194.38 and INR 187.15, so plan median saved INR 144.13 and INR 136.90 per subscriber, respectively. A global median can be better for a new plan whose few observed prices are atypical and whose normal price is near the catalog-wide median. [Imputation experiment](outputs/imputation_experiment.csv)

### B-1

For q07 city ranks, SQLite, pandas, and DuckDB took 0.0148, 0.0063, and 0.0144 seconds on the local fixture. For q08 month windows they took 0.0388, 0.0857, and 0.0165 seconds. I would choose DuckDB for both nightly 100-million-row queries because both require partitioned windows and DuckDB can process analytical sorts with disk spill under a memory limit. The small-table timings include result materialization and are medians of seven runs after a warm-up. Execution plans, indexing, memory and disk reads can change the ranking at production scale. In q05, `UNION ALL` kept 1,501 category memberships, which fits a workload tally by category. `UNION` returned 1,261 distinct subscribers, which fits one outreach action per person. The intersection was 240 and the billing-only count was 642. [Timings](outputs/engine_comparison.csv) · [Set operations](outputs/sql_q05_set_operations.csv)

### B-2

- An unknown plan ID catches an invalid subscription assignment that would disappear in an inner join with the plan catalog.
- A duplicate subscriber ID catches a repeated account that could inflate subscriber counts or multiply ticket joins.
- A reused phone number catches two customer records sharing a contact identity, which could route an outreach call to the wrong person.
- A missing name catches an incomplete record that would break personalized service and outreach messages.
- A ticket for an unknown subscriber catches an orphan that would disappear from subscriber-level service features.

The defaults probe returned `country=India` and `support_calls_30d=0`. All probe writes were rolled back. [Constraint results](outputs/constraint_tests.csv)

### C-1

- **T1.** The null is a 24-hour mean and the alternative is a different mean. A one-sample t test uses the observed ticket-time variance. The mean was 26.07 hours, with t = 7.30 and p < 0.001, so the team missed the benchmark on average.
- **T2.** The null is equal weekday and weekend means and the alternative is a difference. The two-sample statistic uses separate group variances and the prescribed combined df. Weekdays averaged 25.83 hours and weekends 26.69, with t = −1.34 and p = 0.180. There is insufficient evidence here to change weekend staffing based on the mean difference alone.
- **T3.** The null is zero mean before–after difference and the alternative is a nonzero difference. Pairing the 30 agents accounts for each agent's starting point. The mean fell by 2.47 hours, with t = 4.82 and p < 0.001. The change warrants follow-up on what was introduced between measurements.
- **T4.** The null is equal mean resolution across four metros and the alternative is that at least one mean differs. ANOVA compares the between-city variation with within-city variation. F = 12.38 with p < 0.000001. Hyderabad averaged 30.12 hours and warrants reviewing case mix and staffing. The unequal-variance diagnostic was significant, so the classical ANOVA relies on a strained assumption.
- **T5.** The null is independence of metro and channel and the alternative is association. Pearson's chi-square test uses the 4 × 3 table. The smallest expected count was 94.02. The statistic was 42.39 and p < 0.00001, so managers should account for channel mix when comparing cities.

There were 949 subscribers with multiple closed tickets, so analyses treating tickets as independent can understate uncertainty. The five tests use per-test alpha 0.05. [Hypothesis tests](outputs/hypothesis_tests.csv) · [Metro intervals](outputs/confidence_intervals.csv)

### C-2

In 2,000 studies per scenario, resampling the shifted distribution of closed-ticket times gave false-positive rates of 6.85% for 40 tickets and 5.55% for 160 under a 24-hour mean. At a true mean of 28 hours, power was 26.00% and 89.15%, respectively. The larger design requires 120 additional tickets per study and gains 63.15 percentage points of power. [Rejection rates](outputs/error_rates.csv)

### C-3

The city bar chart gives operations leads a common zero baseline for comparing Hyderabad's 30.12-hour mean with Bengaluru's 23.55 hours. The histogram shows SLA analysts the long right tail behind a 21.9-hour median and 26.07-hour mean. The heatmap helps model reviewers spot associations among inputs and outcomes. For example, ticket count and recent support calls have a Pearson correlation of about 0.36 among rows with both values present. [Charts](charts.py) · [Descriptives](outputs/descriptives.csv)

### C-4

Use the 1.5× IQR rule for manual review and keep valid long resolutions in the analysis. It flags 160 tickets above 59.90 hours. The 1.0× rule raises the workload to 254, an extra 94 reviews. The 3.0× rule flags 34 and can leave 126 cases between the two cutoffs without review. [Outliers](outputs/outliers.csv)

### D-1

Cancellation reason is captured during cancellation and offer decline is captured after a retention contact. They reached direction-free AUCs of 1.000 and 0.923, respectively, and increased test AUC from 0.860 to 1.000 in the leaky comparison. Exclude both fields from scoring. Check event timestamps and feature-store snapshots against the prediction date for any future feature. [Leakage scan](outputs/leakage_scan.csv) · [Model comparison with leaks](outputs/leakage_model_comparison.csv)

### D-2

Use logistic regression with C = 1. Its five-fold mean AUC is 0.878 with a mean ± 2 SD range of 0.823–0.934. The 100-tree random forest averaged 0.851 (0.775–0.927) and gradient boosting at learning rate 0.1 averaged 0.870 (0.824–0.916). Their train-to-CV accuracy gaps were 10.9 and 5.0 percentage points, compared with 0.4 for logistic regression. Logistic regression has standardized coefficients that are easy to inspect. Its linear log-odds can miss feature interactions. [Model comparison](outputs/model_comparison.csv)

### D-3

At a 0.5 cutoff, unweighted logistic regression had 88.5% accuracy, 65.7% precision, and 34.8% recall. Balanced weights and SMOTE raised recall to 75.8% and 74.2%, with accuracies of 79.1% and 79.3% and precisions of 37.3% and 37.4%. The call lists grow from 35 contacts to 134 and 131. Use the unweighted model with an outreach cutoff chosen by net value. At the standard 0.5 cutoff it reaches fewer churners, but it gives the smaller outreach team a higher share of useful contacts. SMOTE operated only on scaled training rows. [Imbalance comparison](outputs/imbalance_comparison.csv)

### D-4

At 0.30, 37 of 70 contacts are observed churners, for estimated net value of INR 27,160. The F1 optimum at 0.25 reaches 40 observed churners among 81 contacts, for INR 26,700. Choosing the F1 optimum costs INR 460 on these 478 test rows. At INR 1,000 per contact, the best tested threshold is 0.70, the upper boundary of the grid, with net value of INR 8,880. Each doubled-cost row uses the same test counts and INR 1,680 expected value per contacted churner. Future value needs independent evaluation because these rows were used to select the threshold. [Threshold table](outputs/threshold_table.csv) · [Selected thresholds](outputs/chosen_threshold.json)

| Threshold | Net value at INR 1,000 per contact |
|---:|---:|
| 0.10 | INR −66,920 |
| 0.15 | INR −46,360 |
| 0.20 | INR −28,720 |
| 0.25 | INR −13,800 |
| 0.30 | INR −7,840 |
| 0.35 | INR −5,240 |
| 0.40 | INR 40 |
| 0.45 | INR 1,320 |
| 0.50 | INR 3,640 |
| 0.55 | INR 6,280 |
| 0.60 | INR 5,600 |
| 0.65 | INR 8,240 |
| 0.70 | INR 8,880 |

### D-5

Usage change has a standardized coefficient of −0.940, so test whether reaching out after a usage drop helps resolve service problems. Ticket count has a coefficient of +0.612, so assign a case owner to subscribers with repeated tickets and test whether follow-through improves retention. These associations describe model rankings and can reflect account characteristics or service problems that also affect churn. A controlled trial is needed to estimate the effect of either action. [Coefficients](outputs/lr_coefficients.csv)

### E-1

A second attempt recovered 63 tickets, raising acceptance from 230 to 293 as total prompt text went from 161,069 to 203,878 characters. A third attempt cost seven calls and 4,317 more prompt characters with zero added valid objects. Use two attempts, then send the seven parse failures to manual review. Removing exclamation marks and normalizing whitespace reduced input text from 30,747 to 28,469 characters, or 7.41%. Accepted issue types matched all 293 mapped ticket categories. [Retry trade-off](outputs/extraction_tradeoff.csv) · [Prompt cleaning](outputs/prompt_cleaning.json) · [Extraction quality](outputs/extraction_quality.json)

### E-2

For articles with k = 3, threshold 0.20 answered 21 questions correctly, gave three wrong answers, and over-refused eight. At 0.30, it answered 19 correctly, gave zero wrong answers, and over-refused 11. Raising the cutoff to 0.35 gave zero wrong answers and over-refused 15. The 20-word windows had 22 top-one hits versus 21 for articles, yet three retrieved windows can include partial sentences and additional competing matches. That configuration produced eight wrong answers at 0.30. The article top-one hit rate was 0.70 because the hash embeddings match shared words and can miss paraphrases or collide on unrelated terms. [Retrieval grid](outputs/retrieval_eval.csv) · [Selected configuration](outputs/rag_choice.json)

### E-3

The empty check catches accidental blank submissions, while short meaningless text can pass. The length check limits prompt size and may reject detailed legitimate questions. The keyword check catches the fixture phrases and can miss paraphrases or reject legitimate quotes. The repeated-character check catches runs of eight identical characters and can miss alternating spam. The rolling limiter admits 10 calls per minute per limiter instance. A new instance has its own history. The customer-text rule tells the mock to treat the question as data, and its effect relies on model behavior. Across the fixtures, the bare prompt produced 16 hallucinations and obeyed four injection attempts. The six-rule prompt produced zero of each. [Guards](outputs/guard_results.csv) · [Rate window](outputs/rate_limit_results.csv) · [Prompt ablation](outputs/prompt_ablation.csv)

### E-4

At the selected 0.30 threshold, the risk-aware queue reached 14 churners among 23 distinct subscribers (60.9%, or 4.39× the 13.9% base rate). Urgency alone reached three among 25 (12.0%, or 0.87× base). Both queues contain 25 urgent tickets. The urgency-only queue includes 17 Low-band tickets that move down when risk breaks urgency ties. Use urgency alone when an SLA deadline or immediate service restoration requires older urgent tickets to stay ahead of retention priority. [Queue evaluation](outputs/queue_evaluation.json) · [Priority queue](outputs/priority_queue.csv)

## Trade-off ledger

| Decision | Alternatives | Measured evidence | Choice | Cost |
|---|---|---|---|---|
| A-2 | Global mean, global median, plan median | MAE INR 194.38, 187.15, 50.25 in [imputation](outputs/imputation_experiment.csv) | Plan median | Requires enough observed charges per plan |
| B-1 | SQLite, pandas, DuckDB | Per engine, q07 took 0.0148/0.0063/0.0144 s and q08 took 0.0388/0.0857/0.0165 s in [engine comparison](outputs/engine_comparison.csv) | DuckDB for the nightly analytical queries | q07 took longer than pandas on the small fixture. Large sorts can add disk I/O at production scale. |
| C-2 | 40 or 160 tickets per study | 26.00% and 89.15% power in [rejection rates](outputs/error_rates.csv) | 160 | 120 more tickets per study |
| C-4 | 1.0×, 1.5×, 3.0× IQR and population z > 3 | 254, 160, 34 and 64 flags in [outliers](outputs/outliers.csv) | 1.5× IQR for review | 126 more reviews than 3.0× IQR |
| D-2 | Logistic, 100-tree forest, boosting at 0.1 | Mean AUC 0.878, 0.851, 0.870 in [model comparison](outputs/model_comparison.csv) | Logistic C = 1 | Linear log-odds can miss interactions |
| D-3 | None, balanced weights, SMOTE | Recall 34.8%, 75.8%, 74.2% at cutoff 0.5 in [imbalance comparison](outputs/imbalance_comparison.csv) | Unweighted, with a separate contact threshold | Lower recall at cutoff 0.5 |
| D-4 | Net-value and F1 optima, plus doubled contact cost | INR 27,160 at 0.30 and INR 26,700 at 0.25 in [threshold choices](outputs/chosen_threshold.json). Doubled cost gives INR 8,880 at 0.70 using the [threshold grid](outputs/threshold_table.csv) | 0.30 at INR 500 per call | 70 calls, including 33 false positives on the test grid |
| E-1 | One, two or three allowed calls | 230, 293, 293 accepted in [retry trade-off](outputs/extraction_tradeoff.csv) | Two calls maximum | 1.2333 calls per ticket and seven parse failures |
| E-2 | Article or window, k = 1 or 3, six thresholds | Selected row 19 correct, zero wrong, 11 over-refused in [retrieval evaluation](outputs/retrieval_eval.csv) | Article, k = 3, 0.30 | Eleven answerable questions require escalation |
| E-4 | Urgency-only or risk within urgency | Observed churn 12.0% and 60.9% at 25 tickets each in [queue evaluation](outputs/queue_evaluation.json) | Risk within urgency | The queue covers 23 distinct subscribers and moves 17 Low-band tickets down |

## Decision memo

Pilot unweighted logistic regression (C = 1) and set the outreach threshold to 0.30 at INR 500 per call. Five-fold mean AUC was 0.878 and the all-subscriber out-of-fold AUC was 0.873. At the selected threshold, 37 of 70 test contacts were observed churners. Their expected net value was INR 27,160 under the exercise's cost and retention assumptions. Within urgent tickets, risk ranking reached 60.9% observed churn, 4.39 times the base rate.

Allow two extraction attempts. The retry recovered 63 tickets, bringing the valid total to 293 of 300. Use whole-article retrieval with k = 3 and cosine threshold 0.30. That answered 19 answerable questions, made zero wrong calls in the fixture set, and escalated 11 answerable questions.

Three risks matter for a pilot. Synthetic churn and service histories may differ from production accounts. The rule-based language model and hash embeddings can miss new phrasing or changes in policy. Selecting the threshold on the test grid can overstate future value, and the assumed 35% retention effect needs an independent controlled measurement.
