"""Reconcile physical input rows and fields against the emitted records and failures."""


def source_refs(refs):
    return [[table, row] for table, row in sorted(refs)]


def extras_for(tables, refs, used):
    extras = []
    for table, row in sorted(refs):
        original = tables[table][row - 1]
        fields = {k: v for k, v in original.items() if (table, row, k) not in used}
        if fields:
            extras.append({"source_ref": [table, row], "fields": fields})
    return extras


def counts(all_fields, matched, extras, reported):
    # A shared lookup field can have multiple receipts. Count each address once,
    # giving a successful match precedence over an extra or a rejection.
    extras = extras - matched
    reported = reported - matched - extras
    if matched | extras | reported != all_fields or len(matched) + len(extras) + len(
        reported
    ) != len(all_fields):
        raise AssertionError("unaccounted source fields")
    return {
        "source": len(all_fields),
        "matched": len(matched),
        "extras": len(extras),
        "reported": len(reported),
    }


def reconcile(tables, roots, records, matched, failures):
    originals = {
        (t, n): row.keys() if isinstance(row, dict) else ()
        for t, rows in tables.items()
        for n, row in enumerate(rows, 1)
    }
    converted = {tuple(ref) for record in records for ref in record["source_ref"]}
    failed = {ref for refs, _ in failures for ref in refs}
    # A lookup can be unused even when every driving row converted successfully.
    for ref in originals.keys() - converted - failed:
        if ref[0] not in roots:
            failures.append(
                ({ref}, "source row has no output recipe or matching record")
            )
            failed.add(ref)
    rejected = failed - converted
    if converted | rejected != originals.keys() or len(converted) + len(
        rejected
    ) != len(originals):
        raise AssertionError("unaccounted source rows")

    cells = {(*ref, name) for ref, row in originals.items() for name in row}
    extras = {
        (*extra["source_ref"], k)
        for record in records
        for extra in record["extras"]
        for k in extra["fields"]
    }
    reported = {(*ref, k) for ref in rejected for k in originals[ref]}
    cell_counts = counts(cells, matched, extras, reported)

    def columns(addresses):
        return {(table, name) for table, _, name in addresses}

    # A header-only export has named fields but no individual cells.
    declared = {
        (t, f) for t, rows in tables.items() for f in getattr(rows, "columns", ())
    }
    empty_columns = declared - columns(cells)
    reported_only = (
        (columns(reported) | empty_columns) - columns(matched) - columns(extras)
    )
    return {
        "fields": counts(
            columns(cells) | declared,
            columns(matched),
            columns(extras),
            columns(reported) | empty_columns,
        ),
        "reported_fields": [list(field) for field in sorted(reported_only)],
        "cells": cell_counts,
        "rows": {
            "source": len(originals),
            "converted": len(converted),
            "rejected": len(rejected),
        },
        "failures": [
            {"source_ref": source_refs(refs), "reason": reason}
            for refs, reason in sorted(failures, key=lambda f: (sorted(f[0]), f[1]))
        ],
    }
