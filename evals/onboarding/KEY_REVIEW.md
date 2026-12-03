# Development key review (2026-12-03, before any baseline or agent run)

A fresh Codex session rebuilt all six keys from the raw files, source cards and key format, in a folder without the saved keys. It was told not to open other folders; nothing technically prevented it. The source cards explain some field meanings and the publishers' dictionaries were not available to it, so this check is not fully independent.

Converted values matched for solar, stores and tag log. Differences and how each was settled:

- Fleet status: saved key translates CLOSED to closed (and so on); the rebuild kept the raw label. Kept the saved key, because the spec translates status codes and the converter requires a codebook for other labels.
- Service cards due date: saved key targets schedule.due_date, requires review, and leaves the value blank; the rebuild reported the field instead and produced no records. Kept the saved key. Both agree that no date may be read confidently.
- Tag log memo: the rebuild also listed an extra use on K and V. Kept the saved key, because the format does not allow extra beside another use. The memo is kept as an extra in both.
- Press archive samples: the rebuild marked the field critical because times and force units are missing. Accepted; added to critical_fields. It also asked for review. Not adopted, because the correct decision is already to report it.
- Extra dates, parent and cross-reference IDs in fleet and solar: saved key marks them critical; the rebuild did not. Kept the stricter saved key.
- The rebuild used another layout for source references and extras. Contents matched.
