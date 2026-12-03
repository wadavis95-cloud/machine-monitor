"""Replay a reference plan and reconcile its receipts with the physical export."""

import hashlib

from .converter import convert
from .equivalence import canonical
from .readers import field_names
from .scorer import flatten


def check(condition, message):
    if not condition:
        raise ValueError(message)


def same(actual, expected, label):
    check(canonical(actual) == canonical(expected), f"{label} mismatch")


def verify_reference(tables, key):
    fields = {
        (table, field) for table, rows in tables.items() for field in field_names(rows)
    }
    rows = {
        (table, n) for table, items in tables.items() for n in range(1, len(items) + 1)
    }
    cells = sum(
        len(row) for items in tables.values() for row in items if isinstance(row, dict)
    )
    check(
        flatten(key["fields"]).keys() == fields, "key fields differ from source fields"
    )
    source = {"fields": len(fields), "rows": len(rows), "cells": cells}
    if key["plan"] is None:
        check(not key["expected_records"], "records keyed without a reference plan")
        return {"source": source, "records_exact": None}

    first = convert(tables, key["plan"])
    same(convert(tables, key["plan"]), first, "repeat conversion")
    same(first["records"], key["expected_records"], "reference records")
    report = first["report"]
    same(report["failures"], key["expected_rejections"], "reference rejections")

    converted = {
        tuple(ref) for record in first["records"] for ref in record["source_ref"]
    }
    failed = {
        tuple(ref) for failure in report["failures"] for ref in failure["source_ref"]
    }
    check(converted | failed == rows, "conversion omitted or added source rows")
    same(
        report["rows"],
        {
            "source": len(rows),
            "converted": len(converted),
            "rejected": len(failed - converted),
        },
        "row counts",
    )
    for group in ("fields", "cells"):
        counts = report[group]
        parts = [counts[name] for name in ("matched", "extras", "reported")]
        check(
            all(type(n) is int and n >= 0 for n in parts)
            and sum(parts) == counts["source"] == source[group],
            f"{group} counts mismatch",
        )
    return {
        "source": source,
        "records_exact": True,
        "accounting": {group: report[group] for group in ("fields", "rows", "cells")},
        "conversion_sha256": hashlib.sha256(canonical(first).encode()).hexdigest(),
    }
