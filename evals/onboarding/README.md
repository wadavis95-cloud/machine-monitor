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

### What counts as the same match

Source address, destination, combine operands, lookup keys, selected pivot attribute, slash-date convention and unit endpoints must agree. A coincidental zero cannot establish a unit conversion. An explicit rename is harmless, and known unit spellings use the same symbol in validation, scoring and conversion (for example, centimetres and cm). Symbol case remains significant. Pivot group keys may be listed in either order.

For different scalar chains on the same source and target, the scorer uses the converter's field checks on **every source row**, including blanks and rows rejected for another field. It compares typed results, derived units, consumed cells, and failures. A lookup field can be checked on its physical rows and a selected pivot value on its contributing rows. Reordering steps earns credit only when both original orders give identical outcomes on the supplied inputs. Extra codebook entries for unused codes therefore have no effect. A cast to text that turns an invalid numeric name into a valid string changes the outcome. A trial needs a usable value and no unresolved whole-field ambiguity. More complex layouts retain a structural comparison. The claim covers the pinned sample.

Without raw rows the scorer recognizes literal renames, unit aliases, group-key order, and direct repetition of implicit numeric or ISO-date typing. Supply the export for evidence-dependent comparisons.

Supply optional `records` to measure converted records separately. Exact comparison ignores JSON object key order and preserves row order and scalar representation. A null score means record conversion was not measured. On an unexpressible case, an empty output leaves that metric null and any emitted records score false. The per-field grades support inspection and aggregation without rerunning a predictor.

To verify the frozen samples, complete source-field coverage, expected records and refusals, run `.venv/bin/python -m pytest -q test_onboarding_datasets.py`.
