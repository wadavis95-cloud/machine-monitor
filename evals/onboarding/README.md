# Onboarding development keys

There are six cases in `dev/`. The manifest gives each input path relative to its case, its origin, license and SHA-256 for every input file. The fleet and solar source cards give the publisher's attribution, rights, download date, sampling procedure and field documentation. The four shop examples were authored for this project and have no separate license. The real samples contain 50 rows each. The fleet sample gives each status/job-type pair a turn, so its status frequencies reflect that sampling rule. The fixtures exercise particular structures. They do not estimate how common those structures are.

## Rebuilding a key

Start with the manifest, raw file(s), `SOURCE.md`, the publisher dictionary if applicable, and the core format in `onboarding/schema.py`. Write down the field decisions and expected records before looking at the saved key or running the converter. Compare your independent key with the saved one afterward. For the two real cases, `python3 evals/onboarding/generate_real_records.py` checks the saved record and rejection lists against a separate standard-library implementation of the publisher definitions. Add `--write` to regenerate those two lists from the pinned samples. The predictor receives the profile and target format only. Keep the source cards, keys, reference plans and expected records out of its input.

* **fields** maps each physical table name to each original column name, including sparse columns. A decision maps every use of that column to an ordered list of operations. For example, `{"machine.id":[]}` means the original value supplies the asset ID under normal target typing. Use `{"extra":[]}` for data retained without a fixed meaning, including undocumented columns. Use `{"report":[]}` for a known limitation that must be reported. Every physical column contributes one vote.
* **Operations** record the transformations that affect the match. A direct rename and the target's ordinary typing are implicit. Codebooks include their source-to-target labels. Unit and date conversions include their parameters. For a combine, add the ordered original `sources` to the separator. Internal aliases have no significance.
* **Structure** is traced back to physical fields. Give both join keys a `join` use with the operation, lookup table, left and right fields. The fetched field's target includes the same join step. Each group key also has a `group` use with the pivot operation, group_by, key and value. For each destination supplied by a pivot label/value pair, include those pivot parameters and `select` with the original attribute label. Include both the stock and unit destinations when a stock conversion produces both.
* **critical_fields** lists original `[table, field]` addresses where a wrong decision risks a machine ID, date, unit or status error. **needs_review** identifies inputs for which a confident answer would be unsafe, even when the target name is known. Examples include conflicting slash dates and a serial shared by two distinct machines.
* **expected_records** contains the complete ordered output, with explicit null optionals, original extras and one-based source references. Write the expected values from the source itself. Include each used lookup row and each contributing pivot row. **expected_rejections** lists rejected references and reasons for expressible plans.
* **plan** is a separately written step-1 conversion plan. Use null when no correct plan can represent the case. Give the reason in **limitations** and leave expected records empty. An unexpressible case still has field decisions to grade.

CSV folder tables use filename stems and preserve every cell as text. JSON accepts a root array (filename stem) or a named object of table arrays. Nested objects and arrays stay inside their original cells. SQLite uses physical tables, opens with `mode=ro`, skips views and rejects unsupported virtual tables or binary cell values. Row numbering follows rowid or the declared primary key for WITHOUT ROWID tables. The profile uses all rows for types, blank and nonblank distinct counts, unique keys and cross-table inclusion checks. A likely key needs at least two rows, all distinct and nonblank. A referencing field can repeat one key across many rows. Only example values are sampled.

## Scoring a saved proposal

Run `python -m scripts.eval_onboarding KEY.json PREDICTION.json` from the repository root. For a development key the CLI verifies the manifest and loads the pinned export. For an ad hoc key, pass `--source EXPORT` to enable row trials. Library callers pass `score(key, prediction, tables)`. The scorer takes saved field decisions. It does not generate them. For example, this prediction handles two original columns and requests review on the second.

```json
{"fields":{"line":{"tag":{"uses":{"machine.id":[]},"flagged":false},"day":{"flagged":true}}}}
```

Supply `flagged` from the pre-approval review outcome. A flagged field may omit its uses. A missing field is one with no entry. Extra input addresses are rejected. Accuracy is the number of correct unflagged decisions divided by all keyed fields. Flagged share and field coverage use that same denominator. Coverage includes explicit decisions and flags. A flagged decision earns no automatic-match credit, even when the candidate proposed the right target. A wrong, confident assignment to a critical target counts as a critical error even if the source was expected to be an extra.

### What a reviewer must check

Each dataset, origin and overall row reports the number of physical fields a person must **check**. This equals **right but flagged** plus **caught**. Right but flagged means the proposed uses agree with the key under the same target, step and value comparison used for accuracy. It includes a matching candidate on a field that requires human review. Caught counts flagged fields with wrong or absent uses. For example, if eight fields need review and four candidates match the key, four decisions need correction.

**Slipped** counts wrong unflagged decisions, including a confident proposal on a field that requires review. **Critical slips** is the subset that fails the existing critical checks. Missing decisions count against coverage and accuracy and are outside these workload counts. These are counts of fields, not an estimate of minutes. Pass marks still use the original rules.

`make verify-onboarding` prints the workload beside accuracy and flagged share for both baselines and every saved development repetition. It replays the recorded decisions and cross-checks the right-but-flagged count by grading the flagged candidates' uses in isolation. Historical figures describe the decisions recorded at the time. New measurements also store the counts for verification.

### What counts as the same match

Source address, destination, combine operands, lookup keys, selected pivot attribute, slash-date convention and unit endpoints must agree. A coincidental zero cannot establish a unit conversion. An explicit rename is harmless, and known unit spellings use the same symbol in validation, scoring and conversion (for example, centimetres and cm). Symbol case remains significant. Pivot group keys may be listed in either order.

For different scalar chains on the same source and target, the scorer uses the converter's field checks on **every source row**, including blanks and rows rejected for another field. It compares typed results, derived units, consumed cells, and failures. A lookup field can be checked on its physical rows and a selected pivot value on its contributing rows. Reordering steps earns credit only when both original orders give identical outcomes on the supplied inputs. Extra codebook entries for unused codes therefore have no effect. A cast to text that turns an invalid numeric name into a valid string changes the outcome. A trial needs a usable value and no unresolved whole-field ambiguity. More complex layouts retain a structural comparison. The claim covers the pinned sample.

Without raw rows the scorer recognizes literal renames, unit aliases, group-key order, and direct repetition of implicit numeric or ISO-date typing. Supply the export for evidence-dependent comparisons.

Supply optional `records` to measure converted records separately. Exact comparison ignores JSON object key order and preserves row order and scalar representation. A null score means record conversion was not measured. On an unexpressible case, an empty output leaves that metric null and any emitted records score false. The per-field grades support inspection and aggregation without rerunning a predictor.

To verify the frozen samples, complete source-field coverage, expected records and refusals, run `.venv/bin/python -m pytest -q test_onboarding_datasets.py`.

## Reviewing a name match in the terminal

With Python 3.14, run `python3.14 -m onboarding.review EXPORT review.json`. Use a local CSV folder, JSON export or SQLite file. The command creates a draft on the first visit. Later visits read your edits. The summary shows each match, its evidence and approval, followed by validation findings and failed rows.

Edit the JSON to correct the record kind, source, target or steps. Check the evidence for each match. Set reviewed matches to `"confidence": "sure"` and `"approved": true`, then set the plan's top-level `"approved": true`. A null target with `"confidence": "no match"` keeps the original field as an extra. Rerun the summary to see remaining issues. Run `python3.14 -m onboarding.review EXPORT review.json --convert` to print records and the reconciliation report.

## Reproducing the development baselines

`make eval-onboarding` runs **exact names** and **name parts** on the same exports. Each produces an unsigned plan for the same validator and scorer. The exact-names matcher sees table and column names from the profile. It folds case and punctuation and recognizes target field names, kind-prefixed names and ID suffixes on references. It prefers a table named for a record kind (singular or plural), then the kind with the most required names matched, then the most names matched overall. For a tie it uses schema order to supply an editable recipe and flags the affected fields. Competing columns also receive a flag. A name with no candidate is proposed as an extra. The baseline proposes direct matches only.

A pre-approval validation trial on the full export checks optional fields as well as required ones. Pending signatures are displayed separately from uncertainty. A field is flagged for an unsure proposal or a validator finding about its target. Row failures are retained with their reasons. The conversion command enforces the approvals in the actual file.

The original exact-names measurement is saved in `results/baseline.json` (SHA-256 `1d9e455c8d33c035479f2fefaff00c4223114fdfaf66dd6302d3aa98131db3bc`). It contains the base commit, hashes of the measured Python files (including worktree changes), UTC start time, elapsed profile-plus-proposal seconds per case, raw-file and key hashes, plans, validation, field decisions, scores and reference conversion receipts. Subsequent evaluations compare deterministic results with the saved measurement and preserve the original timings.

`make verify-onboarding` replays the saved plans, checks the raw bytes and key hashes, regrades every field and recomputes the summaries. For each expressible reference plan it converts twice, compares complete records and rejections with the key, and reconciles physical field, cell and row counts. A reused lookup or pivot group contributes its original row references once each. A case without an expressible reference plan retains its source counts and shows reference exactness as N/A.

Marks use all physical fields as the denominator, including across datasets. They cover at least 80% correct, zero unflagged critical errors, 100% coverage and exact output for applicable reference plans. Flagged share is reported separately. Successful commands indicate a reproducible measurement. The table shows which quality marks the baseline reached on development data.

### Name-parts rules fixed before measurement

The builder had seen all six development datasets. The following rules were specified before measuring name parts. They use the target schema and common identifier conventions. Only table names, column names and observed type labels enter the matcher. The matcher makes direct assignments with no conversion steps. The hypothesis is that whole words inside longer names will recover some of the mappings exact names missed. We keep the first run regardless of its score.

1. Split names on punctuation, underscores and whitespace. Split ASCII camel case at lowercase-or-digit to uppercase transitions and before the last capital in an acronym followed by lowercase. Fold case, ignore word order and count each word once. This lets common identifier styles share a spelling while keeping complete words distinct.
2. For each target, look for all its words within the column name. A reference with target type ID can also spell out the word “id”. Each spelling can include its record kind as a qualifier (singular or with a trailing “s”). Prefer an exact word-set match, then the spelling with more words. This gives a qualified reference more evidence than the word “id” alone. Use only spellings derived from the schema.
3. Apply the type veto to the strongest lexical candidates. Ignore nulls and require at least one remaining type. Every remaining type must be accepted by the target's direct conversion. Text and dates accept strings, IDs accept strings or integers, numbers accept strings, integers or numbers, lists accept arrays, and objects accept objects. Strings can carry numbers or dates in text exports. The common validator checks the actual values. Flag an incompatible match or equally strong compatible targets for review. A weaker spelling cannot take over after a veto.
4. Choose one kind per table. First prefer a kind word in the table name, accepting its simple plural. Then prefer more distinct required targets with a single compatible choice, then more distinct targets overall, then more such columns containing the kind word. These tie-breakers favor required coverage and explicit kind evidence. For a remaining tie use schema order for the editable draft and flag every column with a lexical candidate in any tied kind.
5. Within the chosen kind, a target can be assigned once. Keep the uniquely strongest column for it and flag weaker competing columns. If the strongest columns tie, flag them all. This avoids breaking a semantic tie by column order. A column with no candidate stays an extra. Every match starts unapproved. Both methods use the same validator flags and row-failure reporting.

### Mapped-field recall and precision

On the real exports, exact names proposed every field as an extra. The key agreed on 51 of 62 fields, yielding 82.3% accuracy with zero recovered mappings. Accuracy gives each correct extra the same credit as a correct mapping.

Both new rates count each physical field once. A mapped field has a target or structural use such as a join, pivot or grouping key. The shared numerator counts fully correct, unflagged mappings. Recall divides by all mapped fields in the key, including missing and flagged proposals. Precision divides by all confident mapped proposals, including wrong assignments on fields keyed as extra or report. Extra-only and report-only decisions earn no mapping credit. A zero denominator is shown as N/A. Origin and overall rates use summed counts. These diagnostics leave all four pass marks intact.

`results/baseline_name_parts.json` contains the name-parts measurement and the exact-names mapped-field supplement indexed by dataset and group. The supplement identifies the original file by checksum. Evaluation and verification reproduce both methods' rates, including numerator and denominators. Verification uses saved plans.

## Running the local agent

With the repository environment installed, start Ollama with the model for the test available locally. From the repository root, each command reruns both baselines and measures the agent three times on the same development manifest. [Development tuning rounds and test scores](ROUNDS.md)

| Command | Target instructions | Thinking | Local model |
|---|---|---|---|
| `make eval-onboarding` | Round 2 field names and types | Off | `qwen3:8b` |
| `make eval-onboarding ONBOARDING_TEST=A` | Adds a meaning for each kind and field, plus one invented mapping | Off | `qwen3:8b` |
| `make eval-onboarding ONBOARDING_TEST=B` | Same as A | On | `qwen3:8b` |
| `make eval-onboarding ONBOARDING_TEST=C` | Same as A | On | `qwen3:14b` |
| `make eval-onboarding ONBOARDING_TEST=E` | Same as C, with field-specific review flags | On | `qwen3:14b` |

E uses C's prompt, model and decoding settings. The checker identifies the target responsible for a row failure, keeps duplicate-ID findings with the affected tables, and traces a disputed layout to its participating columns. Competing claims still flag every claimant. A confident extra outside a conflict keeps its original decision. A missing required destination remains a blocking validator finding even when no source column claims it.

Each named test writes to its own fresh `results/development/round-<test>-*` directory. The measurement records the test letter and the installed model's digest. With thinking enabled, the case journal preserves Ollama's raw `message.thinking` alongside `message.content`, including on failed answers. The agent validates the final content against the question's JSON Schema. Use `make eval-onboarding-baselines` for the two name matchers and `make verify-onboarding` to regrade saved results offline.

The local model first chooses a record kind from the target format, then gives a target or null, confidence and evidence for every column of that table. Each question has its own short JSON Schema. Code supplies the source column, empty steps and unsigned approvals. If multiple columns claim a target, each keeps its evidence and goes to review as `unsure` with the disputed target named. The system instructions are fixed for each test. Source data, drafts and validator feedback travel in the JSON user message. Calls use temperature zero and no tools.

The profile determines which further questions can be asked. Every optional question accepts null.

- **Value change.** A slash date allows a date-order question. A numeric sample mapped to text allows a cast. A complete set of recognizable open/closed labels allows case or whitespace normalization. Consistent delimiters in multiple text samples allow a split. A recognized unit in the physical header or a mapped unit column allows compatible unit conversions. Code offers concrete operations supported by these observations. Ordinary target typing needs no operation. Opaque codes and combinations of columns whose meaning the profile cannot establish stay for human review.
- **Pivot.** The table needs a repeating group candidate, a different repeating text label whose distinct values are all visible in the profile, and a value column. A confirmed pivot gets fresh aliases and a new mapping question for the projected columns, with samples from the reshaped rows.
- **Join.** After the individual tables, only a cross-table link found by the profiler can prompt a lookup. The model can decline it or select lookup fields and say whether the lookup deserves a separate record. Code binds both keys to the observed link, creates collision-free aliases and asks for the imported mappings.

A proposed layout is retained only when at least one new column maps to a target. The complete unsigned plan goes through the existing full-data validator. All questions share two repairs per dataset, including repairs of individual disputed mappings after the trial. A malformed required answer can exhaust the budget and fail the case. If an optional layout or value answer exhausts it, the earlier direct mapping remains available. Unresolved validator doubts appear on the matches sent for human review.

Each invocation creates a fresh directory under `results/development/`. Its measurement file holds the commit, worktree implementation hashes, prompt, model, digest and settings. Each repetition references that metadata and records its start time. The numbered case journal saves each request and its output schema before calling Ollama, then its raw response, timing and validation or error. The adjacent case JSON holds source and key checksums, the checked plan, physical-field predictions, scores, reference conversion check and elapsed time. Copy the case JSON's `plan` object into a review file to use the terminal review command. A missing checked plan earns missing-field grades. A source or key error prevents aggregation for that repetition. Completed receipts survive an interrupted process. A completed development evaluation prints the failed dataset names and repetition numbers and exits successfully even when cases failed. A model setup or digest failure still signals an unsuccessful measurement.

The terminal and `summary.json` show how many distinct reply sequences, plans, field decisions and scores appeared across the three repetitions, along with changed fields relative to the first. Reply comparisons use message contents, including any reasoning or tool requests, and exclude server timings. The scorer traces joins, pivoted values, combined fields and unit conversions to their physical columns. Columns that a layout retains as extras receive that disposition. An omitted decision on a direct input counts as missing.

### One held-out run after the code freeze

The later command is `.venv/bin/python -m scripts.eval_onboarding heldout DATA_FOLDER`. Supply the folder containing `manifest.json`. Source, key and manifest checksum paths are relative to that folder. An omitted key path defaults to `CASE/key.json`. Before inference, the command checks Git status including staged changes and untracked files. It skips `__pycache__` directories and `.DS_Store` files under the same rule used when recording the fingerprints. It copies the remaining input to a temporary snapshot and compares the complete multiset of path-plus-NUL-plus-content hashes with the committed fingerprints. Evaluation reads that verified snapshot. It reserves `results/heldout/` exclusively and measures the agent once plus both baselines. The reservation survives a crash and prevents a second invocation. Development verification uses only development data.
