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

**Rerun and decision.** All three repetitions produced checked plans for 6/6 datasets. Each scored 20/78 correct, 1/24 mapped recall, 1/10 mapped precision, 78/78 field coverage and 47/78 flagged (60.3%). Unflagged critical errors rose from two per repetition in round 0 to five. Round 2 therefore failed the tuning keep rule. Its crash-fixed code is the control for the three tests below. [Rerun scores](results/development/round-up829fe3/run-1/groups.json) · [Differences across repetitions](results/development/round-up829fe3/summary.json)

## Round 3 — shelved

Round 3 was set aside untested on `shelf/onboarding-round3`. The following development tests replace tuning rounds 3–5.

## Cumulative development tests

Compare A with the round 2 rerun to see whether explaining the destination fields and showing one mapping helps. Compare B with A to measure the effect of enabling reasoning. Compare C with B to measure the effect of moving from eight to fourteen billion parameters in the same model family. Each comparison uses the same data, scoring, question schemas and three repetitions.

Enter the three overall scores in run order in each cell after measurement.

| Test | Checked plans | Accuracy | Mapped recall | Mapped precision | Field coverage | Flagged share | Unflagged critical errors |
|---|---:|---:|---:|---:|---:|---:|---:|
| A · field descriptions | | | | | | | |
| B · A plus thinking | | | | | | | |
| C · B with `qwen3:14b` | | | | | | | |
