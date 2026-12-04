"""Grade explicit source-field decisions against a separately authored answer key."""

from .equivalence import canonical, equivalent
from .metrics import mapped_fields, review_counts
from .schema import OPTIONAL, REQUIRED

TARGETS = {
    f"{kind}.{field}" for kind in REQUIRED for field in REQUIRED[kind] | OPTIONAL[kind]
}
ROLES = {"extra", "report", "join", "pivot", "group"}
CRITICAL = {
    f"{kind}.{field}"
    for kind in REQUIRED
    for field, dtype in (REQUIRED[kind] | OPTIONAL[kind]).items()
    if dtype == "date"
    or field in {"machine", "parent", "unit", "status"}
    or (kind, field) == ("machine", "id")
}


def flatten(tables):
    if not isinstance(tables, dict) or not all(
        isinstance(cols, dict) for cols in tables.values()
    ):
        raise ValueError("fields must be an object of table and column names")
    return {(t, f): value for t, cols in tables.items() for f, value in cols.items()}


def validate_uses(uses):
    if not isinstance(uses, dict) or not uses or uses.keys() - (TARGETS | ROLES):
        raise ValueError("expected known targets or handling roles")
    if uses.keys() & {"extra", "report"} and len(uses) != 1:
        raise ValueError("extra and report are exclusive dispositions")
    for steps in uses.values():
        if not isinstance(steps, list) or not all(
            isinstance(s, dict) and isinstance(s.get("op"), str) for s in steps
        ):
            raise ValueError("target steps must be an ordered list of operations")


def addresses(key, name, fields):
    pairs = key[name]
    if not isinstance(pairs, list) or not all(
        isinstance(p, list) and len(p) == 2 and all(isinstance(n, str) for n in p)
        for p in pairs
    ):
        raise ValueError(f"{name} must list [table, field] pairs")
    refs = set(map(tuple, pairs))
    if len(refs) != len(pairs) or refs - fields.keys():
        raise ValueError(f"duplicate or unknown source in {name}")
    return refs


def critical_uses(uses):
    return {
        target: steps
        for target, steps in uses.items()
        if target in CRITICAL
        or any(s["op"] in {"convert_unit", "read_date"} for s in steps)
    }


def wrong_critical_use(truth, uses, changed, marked_critical, needs_review):
    expected, proposed = critical_uses(truth), critical_uses(uses)
    if changed & (expected.keys() | proposed.keys()):
        return True
    if needs_review and (marked_critical or expected):
        return True
    # For a sensitive source keyed only as an extra/report, any wrong use counts.
    # A structural key can also change which asset or date a record belongs to.
    return marked_critical and (
        not expected or bool(changed & {"group", "join", "pivot"})
    )


def score(key, prediction, tables=None):
    """Every known source field gets exactly one grade, including omitted fields."""
    expected = flatten(key["fields"])
    if not expected:
        raise ValueError("cannot score a key with zero source fields")
    for uses in expected.values():
        validate_uses(uses)
    critical = addresses(key, "critical_fields", expected)
    needs_review = addresses(key, "needs_review", expected)
    proposed = flatten(prediction["fields"])
    if unknown := proposed.keys() - expected.keys():
        raise ValueError(f"unknown source fields: {sorted(unknown)}")
    counts = dict.fromkeys(("correct", "unflagged_wrong", "flagged", "missing"), 0)
    mapped_expected = mapped_proposed = mapped_correct = 0
    right_but_flagged = 0
    errors, grades = [], {}
    for ref, truth in sorted(expected.items()):
        has_mapping = truth.keys().isdisjoint({"extra", "report"})
        mapped_expected += has_mapping
        if ref not in proposed:
            grade = "missing"
        else:
            item = proposed[ref]
            if not isinstance(item, dict) or type(item.get("flagged")) is not bool:
                raise ValueError(f"{ref}: expected a boolean flagged decision")
            uses = item.get("uses")
            if uses is not None or not item["flagged"]:
                validate_uses(uses)
            candidate = uses or {}
            changed = truth.keys() ^ candidate.keys()
            for target in truth.keys() & candidate.keys():
                if not equivalent(
                    ref, target, truth[target], candidate[target], tables
                ):
                    changed.add(target)
            if item["flagged"]:
                grade = "flagged"
                right_but_flagged += not changed
            else:
                mapped_proposed += uses.keys().isdisjoint({"extra", "report"})
                if not changed and ref not in needs_review:
                    grade = "correct"
                    mapped_correct += has_mapping
                else:
                    grade = "unflagged_wrong"
                    if wrong_critical_use(
                        truth, uses, changed, ref in critical, ref in needs_review
                    ):
                        errors.append(list(ref))
        grades.setdefault(ref[0], {})[ref[1]] = grade
        counts[grade] += 1
    total = len(expected)
    records = prediction.get("records")
    if records is not None and not isinstance(records, list):
        raise ValueError("records must be a list when supplied")
    exact = None
    if records is not None:
        if "plan" in key and key["plan"] is None:
            # Empty is the expected refusal; there is no conversion to measure.
            if records:
                exact = False
        else:
            exact = canonical(records) == canonical(key["expected_records"])
    return {
        "counts": {"source": total, **counts},
        "review": review_counts(counts, right_but_flagged, len(errors)),
        "mapped_fields": mapped_fields(
            mapped_correct, mapped_expected, mapped_proposed
        ),
        "accuracy": counts["correct"] / total,
        "field_coverage": (total - counts["missing"]) / total,
        "flagged_share": counts["flagged"] / total,
        "unflagged_critical": errors,
        "records_exact": exact,
        "grades": grades,
    }
