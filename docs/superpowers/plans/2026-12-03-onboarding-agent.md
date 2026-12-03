# Onboarding agent: build plan

Spec: `docs/superpowers/specs/2026-12-03-onboarding-agent-design.md`.
"Begin" from the user approves the spec and this whole plan. Run steps 1-3 without check-ins.

## Claude's loop (each step)
1. `git switch main && git pull --ff-only`, then branch `feat/onboarding-<step>`. Step 1's branch also carries the spec and this plan.
2. Send the step below to Codex with `codex-run` (workspace-write, background). Fresh Codex session for step 1 only; the held-out run is separate, see below.
3. Check: status done, `make check` passes with exact lines, diff inside "Touch", spec followed.
4. Wrong? Send a correction. Up to 3 rounds per problem.
5. Good? Commit, push, PR, wait for CI, squash merge. Tell the user one line. Start the next step.
6. Update `.collab/handoff.md` after every merge with the current step.

Stop only for: the same problem failing 3 rounds, a design choice the spec does not settle, a new dependency, anything destructive, spending money, or the end. Pick sensible defaults for everything else and record them.
Weak AI scores are a result, not a blocker: finish the allowed rounds, then report.

## Step 1: format, plan checker, converter
Build the target format, the eight conversion steps, plan validator, and converter. No AI.
Tests use hand-written plans: every step, ambiguous dates, units, unknown codes, duplicate IDs, bad rows reported, extras kept, unapproved plan refused, same input gives same output.
Touch: new `onboarding/`, new `test_onboarding_*.py`, `LEARNING.md`, `flashcards.txt`.
Done: `make check` passes; one hand-written plan converts a small messy sample exactly.

## Step 2: readers, test data, scorer, baseline
Build CSV, JSON, and read-only SQLite readers; profile; six development datasets with answer keys; scorer; name-matching baseline without AI; terminal review file.
Touch: step 1 paths, new `evals/onboarding/`, new `scripts/eval_onboarding.py`, `Makefile` (`eval-onboarding`, `verify-onboarding`).
Done: `make check` passes; baseline scored on all six; scorer tests cover unflagged wrong, flagged, and missing fields.

### Held-out data
Use a new Codex session that has not seen the builder's work, given only the spec's target format and evaluation section. It writes four datasets with answer keys. Claude moves them to `~/ai-shared/holdout/machine-monitor-onboarding/` without reading them, restores the builder's `.collab/session-id`, and records checksums. The builder is told never to open that folder. Check only that the files load and the keys are valid.

### Real data
The ten datasets include at least three real ones from different industries: two development, one held out. Do this before the first baseline run.
- Leads: Petrobras 3W (real instances only), MetroPT-3, CARE wind farms, NIST Nestor excavator records, the Hodkiewicz anonymized work orders. Other sources are fine, and factory, water, or food data is wanted.
- The builder's Codex session vets and prepares the two development sets. The held-out session picks its own from a different industry and source, and does not tell the builder. Claude gives it only the two names to avoid.
- Run downloads with Codex network access on. Use small samples, never run downloaded code, and inspect files as untrusted data.
- Record for each: source link, license text and link, download date, checksum, what is real or simulated, and sampling method. Follow attribution and share-alike terms. If redistribution is not allowed or unclear, do not commit the data; commit a download script and checksum only if use is allowed.
- Do not change the source's names, layout, or values, except to take a sample. Answer keys use the publisher's documentation; an undocumented field is keyed as an extra, not guessed.
- Never use the user's employer's data.
- If three usable real sets cannot be found after a reasonable search, or no work orders check out, continue with what exists and say so prominently in the report. This is not a reason to stop.
- If real held-out data has to stay out of the repo, replace its commit with the download script and checksum.

## Step 3: agent and measurement
Build the local-model agent that returns a checked plan, with at most two repair tries.
Claude runs the eval if Codex's sandbox cannot reach Ollama.
Loop on development data only: run, find the largest failure, make one change, rerun. Max 5 rounds. Stop early when pass marks are met, or after two rounds with no gain. Keep a change only if it helps and no critical match gets worse.
Then freeze the code and prompt, commit, and run held-out data ONCE. No tuning after that.
Save results in `reports/onboarding_eval.md`: AI and baseline, every pass mark, share flagged, failures by structure, and what the format could not hold.
Touch: earlier paths, `evals/onboarding/results/`, `reports/onboarding_eval.md`, `README.md` (short section).
Done: `make check` passes; report exists and states pass or fail plainly.

## Never touch in this plan
`app.py`, `templates/`, `assistant/`, `rul/`, `mock_hexagon/`, existing evals, `data/`.

## Final report to the user
Short paragraphs: did it work, what it got wrong, what must change in our format, next move.

## Verification (required for every step)
A claim without evidence that can be rerun counts as not done.
- **Claude reruns it.** Codex's word is not proof. Before each merge, Claude runs `make check` and the step's demo command, and saves both outputs in `.collab/evidence/step-N/` with the commit ID.
- **Tests must be able to fail.** For each critical check (IDs, dates, units, status, lost fields, unapproved plans), break the code on purpose, confirm a test fails, restore it, and record the result.
- **Answer keys come first.** Development keys are committed before the first baseline or agent run. Held-out checksums are committed before step 3 starts and checked again just before the held-out run.
- **Keys are checked.** A separate fresh Codex session rebuilds each key from the raw data and compares. Disagreements are settled and recorded before scoring; held-out disagreements are settled by the held-out sessions only.
- **Count every field.** Code asserts matched + extras + reported = all source fields, and converted + rejected rows = all source rows.
- **Runs can be repeated.** Save the commit, model name and digest, prompt, settings, dataset checksums, raw AI replies, plan, scores, and time. Run development data three times and report any differences. Conversion twice from one plan must give identical output.
- **Report from files.** A script generates every number in `reports/onboarding_eval.md` from saved results. A test checks that the report matches. Results needed to regenerate it are committed; held-out raw data stays outside the repo until the final run, then is committed so anyone can check it.
- **All attempts are kept.** Log every tuning round, including failures. If the held-out run crashes before any score is seen, fix only the crash, record it, and rerun. Otherwise it is never rerun.
- **One command for the user.** `make verify-onboarding` checks checksums, field and row counts, repeatability, and report numbers without calling the AI. `make eval-onboarding` reruns the AI. Both work from a clean checkout.
- **Limits stated.** The report shows real and made-up results separately, notes that the AI may have seen public data in training, and separates what was measured from what was not tested, including real plants.
