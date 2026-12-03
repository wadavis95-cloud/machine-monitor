# Onboarding agent: design

Status: draft, awaiting the user's approval. Nothing is built.

## Intent
Plants structure maintenance data differently. An agent should look at an unfamiliar
system's data and work out how it translates into our format, so the product can connect
to most plants without a hand-written adapter. This first project answers: can it do that,
and where does our format fail?

Terms used here: a *plan* is the list of conversion steps. A *profile* is a summary of the
source data. *Extras* are source fields kept with a record but not given a fixed meaning.

## Goals
- Handle most structures, not a fixed list of systems.
- The AI proposes a plan. A person approves it. Ordinary code runs it.
- The same plan and data always give the same result.
- Every source field ends up matched, saved as an extra, or reported.
- Measure quality on datasets the agent and prompt were not tuned on.

## Non-goals (this project)
- Connecting results to the dashboard or assistant.
- Writing back to a plant's system, live data, or failure prediction for new machines.
- A polished review screen.

## Anti-goals
- Confident wrong matches on machine IDs, dates, units, or status.
- The AI changing or inventing record values.
- Running AI-written code.
- Sending plant data to a cloud service.

## Approaches
1. AI converts every record: flexible, but slow, not repeatable, and may invent values.
2. AI writes code per plant: handles odd structures, but needs review and is risky to run.
3. **AI writes a plan from tested steps (user's choice, 2026-12-03).** Limited to what the
   steps can express, but repeatable, checkable, and explainable.

## Flow
    source -> reader -> profile -> agent -> plan -> validator -> person -> converter -> records + report
                                     ^                  |
                                     +-- errors (max 2) +

- **Readers** open a source without interpreting it. First: CSV folder, JSON, SQLite
  (opened read-only). These need no new dependency. Excel and APIs come later.
- **Profile** lists tables, fields, types, blank and distinct counts, sample values,
  likely keys, and likely links between tables. Code computes it from the full source.
- **Agent** (local `qwen3:8b` first) gets the profile and target format, one table at a
  time, then links between tables. Each match has a source, target, steps, evidence, and
  `sure`, `unsure`, or `no match`. Its own confidence is not trusted alone.
- **Validator** rejects unknown fields or steps and trial-runs the plan. Code marks a
  match `unsure` when data does not settle it, such as all-ambiguous dates, units with no
  evidence, unknown status codes, or non-unique machine IDs.
- **Person** approves or corrects matches in a plain file plus a terminal summary.
  Conversion refuses to run while a required match is `unsure` or unapproved.
- **Converter** is ordinary code. It never calls the AI. Failed rows are reported with
  the reason, never dropped silently.

## Steps
rename, change type, read date, convert unit, translate code, join tables,
split/combine fields, rows to columns. If these cannot express a structure, the agent
reports what is missing. Adding a step is a reviewed code change.

## Target format
A strict core with open edges, defined beside the current contract so the app is unchanged:
- machine: source ID as text (any style), name; optional location, parent, usage counters
- work: ID, machine, type, status, summary; optional dates, people, parts, codes
- part: ID, name; optional unit, stock, lead time, cost
- schedule: machine, task; optional due date, interval, usage trigger
- reading: machine, measurement, value, time; optional unit
- every record: source reference and extras

Optional means unknown stays blank. It is never guessed.

## Untrusted data
Source names and values may contain instructions. They are passed as data. The agent has
no tools and can only return a plan, which the validator checks. Extras stay untrusted.

## Evaluation
Ten varied datasets with the correct matches written before any agent run: six for
development, four held out and not inspected until the final run. Codex creates them, but
they must not all be renamed copies of our format. Include flat exports, several related
tables, nested JSON, key/value rows, cryptic names, mixed dates, missing fields, duplicate
IDs, injected instructions, and one structure the steps cannot express. At least
three of the ten must be real data from different industries: two for development and one
held out. Include real work orders if a suitable set checks out. Report real and made-up
results separately.

Pass marks, on held-out data:
- At least 80% of fields correctly handled before a person helps.
- Zero unflagged wrong matches on machine IDs, dates, units, or status.
- 100% of source fields accounted for.
- Converted values from the correct plan match expected records exactly.
- Also report the share of fields flagged, so flagging everything cannot look like success.

Compare against a simple baseline that matches names without AI. If the AI does not beat
it, say so. Synthetic results do not prove real-plant performance.

## Build order
1. Target format, steps, validator, and converter, tested with hand-written plans.
2. Readers, profile, datasets, scorer, and no-AI baseline.
3. Agent, development runs, then one held-out run and a report.

Stop after each if it shows the design is wrong.

## Builder's choices
File layout, plan file syntax, prompt wording, and profile sample size.
Claude's calls, open to correction: source types, terminal review, ten datasets,
two retries, and the local model first.
