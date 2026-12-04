# Development tuning rounds

## Round 0 — untuned agent

**Change and reason.** The first agent used Ollama JSON mode and two validator-guided repair attempts to establish the starting measurement. The measured code was commit `6d9b1d0`. [Saved measurement](results/development/round-aemovk96/measurement.json)

| Run | Checked plans | Accuracy | Mapped recall | Mapped precision | Field coverage | Flagged share | Unflagged critical errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2/6 | 1.3% | 4.2% | 50% | 7.7% | 2.6% | 2 |
| 2 | 3/6 | 10.3% | 12.5% | 75% | 16.7% | 2.6% | 2 |
| 3 | 2/6 | 1.3% | 4.2% | 50% | 7.7% | 2.6% | 2 |

Each run covered 78 fields, including 24 keyed mappings. All five expressible reference plans matched their expected records. Both unflagged critical errors in each run were in tag_log. Real-data accuracy was 0%, 11.3% and 0%. Made-up accuracy was 6.25% in all three runs. [Run 1](results/development/round-aemovk96/run-1/groups.json) · [Run 2](results/development/round-aemovk96/run-2/groups.json) · [Run 3](results/development/round-aemovk96/run-3/groups.json)

**Diagnosis.** Eleven of 18 dataset attempts exhausted their repairs. Fleet used the destination `id` as a lookup key that did not exist in the source. Service cards used the literal `table` as a kind. Stores used the source table name as a kind. Solar proposed duplicate targets and used `time` on a work record. Repeated replies often preserved the invalid names. [Fleet replies](results/development/round-aemovk96/run-1/1.jsonl) · [Service cards](results/development/round-aemovk96/run-1/3.jsonl) · [Solar](results/development/round-aemovk96/run-1/4.jsonl) · [Stores](results/development/round-aemovk96/run-1/5.jsonl)

**Decision.** Kept as the untuned reference. It missed the accuracy, coverage and critical-error marks.

## Round 1 — per-call plan schema

**Change and reason.** Constrain model output to a plan schema generated from the visible source profile and target format. Bind target names to their kind, lookup keys to their table and operators to their allowed positions. Flat mappings have a slot for each input. For combined fields, joins and pivots, the agent traces decisions back to physical inputs and asks for repair if any are missing. This directly addresses the name and coverage failures in round 0.

**Scores.** All three repetitions of commit `9d48d13` produced the same grades. Each returned 2/6 checked plans. Accuracy was 0/78, mapped recall 0/24, mapped precision 0/4, field coverage 8/78 (10.3%) and flagged share 2/78 (2.6%). Each repetition had three unflagged critical errors, two in press_archive and one in stores. Real and made-up accuracy were both 0%. All five expressible reference conversions still matched. [Run 1](results/development/round-m9ke_pu9/run-1/groups.json) · [Run 2](results/development/round-m9ke_pu9/run-2/groups.json) · [Run 3](results/development/round-m9ke_pu9/run-3/groups.json)

**Decision.** Dropped. Twelve of 18 attempts failed, mapped recall fell to zero and unflagged critical errors rose from two to three per repetition. In the first repetition all six opening replies proposed self-joins. Fleet and service cards reused existing names as aliases, solar mapped two columns to `id`, and tag_log tried to join on a destination field. Repairs repeated these errors. [Fleet replies](results/development/round-m9ke_pu9/run-1/1.jsonl) · [Service cards](results/development/round-m9ke_pu9/run-1/3.jsonl) · [Solar](results/development/round-m9ke_pu9/run-1/4.jsonl) · [Tag log](results/development/round-m9ke_pu9/run-1/6.jsonl)

## Round 2 — separate planning questions

**Change and reason.** Starting from round 0, replace whole-plan generation with small questions. Ask for a kind, then a mapping for each column. Only evidence in the profile opens a separate question about a value change, pivot or cross-table join. Code assembles the answers, assigns aliases and flags every claimant to a duplicate target. This keeps an unnecessary layout out of an otherwise usable direct mapping. The full-plan grammar and coverage rejection from round 1 were removed. The scorer, full-data trial, model settings and shared budget of two repair attempts carry over from round 0.

**First measurement — lost to a code crash, rerun needed.** In all three repetitions of commit `8b73926`, fleet and tag_log proposed pivots with duplicate labels in every group. The JSON journal could not encode the set of source rows in the rejection record. Both cases stopped before the agent could resume its direct mapping. Four of six datasets returned checked plans in each repetition. [Saved measurement](results/development/round-pn8eogwc/measurement.json) · [Failed cases](results/development/round-pn8eogwc/summary.json)

Each repetition recorded 20/78 correct fields (25.6%), mapped recall of 1/24 (4.2%), mapped precision of 1/6 (16.7%), coverage of 38/78 (48.7%), 11/78 flagged (14.1%) and three unflagged critical errors. Real-data accuracy was 19/62 (30.6%) with one critical error. Made-up accuracy was 1/16 (6.25%) with two. All five expressible reference plans matched their expected records. [Run 1](results/development/round-pn8eogwc/run-1/groups.json) · [Run 2](results/development/round-pn8eogwc/run-2/groups.json) · [Run 3](results/development/round-pn8eogwc/run-3/groups.json)

**Rerun.** All three repetitions of commit `78d6a94` yielded identical decisions. Six of six datasets had checked plans and all 78 fields were accounted for. Accuracy was 20/78 (25.6%), mapped recall 1/24 (4.2%), mapped precision 1/10 (10%) and flagged share 47/78 (60.3%). Five critical errors went unflagged in every run. Real-data accuracy was 19/62 (30.6%) with 41/62 flagged. Made-up accuracy was 1/16 (6.25%) with 6/16 flagged. All five expressible reference conversions matched. [Run 1](results/development/round-up829fe3/run-1/groups.json) · [Run 2](results/development/round-up829fe3/run-2/groups.json) · [Run 3](results/development/round-up829fe3/run-3/groups.json)

**Decision. Round 2 NOT kept.** Coverage and overall accuracy improved over round 0, but correctly mapped fields were at the bottom of round 0’s 1–3 range. Unflagged critical errors rose from two to five. Solar contributed one, stores two and tag_log two.

**Where the 58 uncredited fields went.** Counts below assign each physical field once, including justified review flags. No fields were missing.

- **36 fleet.** The model assigned 17 columns to `parts`, ten to `closed` and nine to `machine`, all as sure. The trial rejected every proposed pivot group and returned to the flat plan. The three duplicate destinations caused all 36 flags. [Replies](results/development/round-up829fe3/run-1/1.jsonl) · [Final plan and grades](results/development/round-up829fe3/run-1/1.json)
- **9 across two wrong record kinds.** Service cards became work records, losing four fields (three flagged). Stores joined into a reading recipe without a time, losing five fields (one flagged). Its plausible-looking machine and value assignments introduced two unflagged critical errors. [Service cards replies](results/development/round-up829fe3/run-1/3.jsonl) · [Stores replies](results/development/round-up829fe3/run-1/5.jsonl)
- **7 solar.** The agent kept a part recipe pivoted on a confidence rating. Nine groups covering 23 rows failed. Five fields were flagged, while the identifier and name became unflagged extras. Nineteen other extras scored correctly. [Replies](results/development/round-up829fe3/run-1/4.jsonl) · [Grades](results/development/round-up829fe3/run-1/4.json)
- **4 tag_log.** Grouping on one column repeated a label, so the pivot was discarded. The flat reading recipe then rejected three values. The repair repeated all four sure decisions. Machine and time were critical errors. [Replies](results/development/round-up829fe3/run-1/6.jsonl)
- **2 press_archive.** The validator flagged a duplicate machine identifier. The array of nested measurements also remained unsure. Both review flags count against automatic accuracy. [Final plan and findings](results/development/round-up829fe3/run-1/2.json)

## Round 3 — check failed recipes against independent field evidence

**Change and reason.** Start from the round 2 implementation and judge the entire round 3 method against round 0. A recipe with a missing required target or a rejected row now gets one deterministic check of its original physical columns. The existing name-parts matcher supplies an independent candidate for each column. A unique, type-compatible candidate can resolve a collision after checking the actual rows. Unsupported claims go to review. This targets fleet’s blanket collision flags and also catches confident mappings from a recipe the data contradicts. The round uses the same model questions and repair budget. [Reconciliation rules](README.md#independent-field-check)

**Offline replay of round 2 replies.** After fixing the rule, we replayed each of the 18 saved reply sequences, checking every request and schema against the journal, and scored the resulting plans against the frozen development keys. Each repetition had 32/78 correct (41.0%), 3/24 mapped recall (12.5%), 3/3 mapped precision (100%), full coverage, 45/78 flagged (57.7%) and zero unflagged critical errors. Fleet recovered 15 correct fields, including two mappings. Real data had 31/62 correct and 30/62 flagged. Made-up data had 1/16 correct and 15/16 flagged. The one remaining unflagged error was noncritical. These measurements reuse round 2 inference. [Source journals](results/development/round-up829fe3)

**Decision.** Pending three fresh development repetitions. Compare accuracy, mapped recall and precision, coverage, flagged share and each unflagged critical error with round 0. The ceiling is two unflagged critical errors per repetition, with no new critical regression on an individual field.
