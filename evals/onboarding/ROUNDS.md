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

**Scores.** Pending Claude's three development runs with `make eval-onboarding`.

**Decision.** Pending. Compare checked-plan counts, field scores and individual unflagged critical errors against round 0. Keep a change only if it improves development results and no critical match gets worse.
