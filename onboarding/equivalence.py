"""Compare field decisions on the original rows of a frozen export."""

import json

from .converter import Candidate, review_match
from .layout import source_row
from .plan import check_match
from .readers import field_names
from .schema import OPTIONAL, REQUIRED, UNIT_QUANTITY, PlanError
from .steps import canonical_unit

LAYOUT = {"join_tables", "rows_to_columns"}


def canonical(value):
    return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))


def normalized(steps):
    result = []
    for step in steps:
        if step == {"op": "rename"}:
            continue
        step = step.copy()
        if step["op"] == "convert_unit":
            for name in ("from", "to"):
                if name in step:
                    step[name] = canonical_unit(step[name])
        if (
            step["op"] == "rows_to_columns"
            and isinstance(step.get("group_by"), list)
            and all(isinstance(name, str) for name in step["group_by"])
        ):
            step["group_by"] = sorted(step["group_by"])
        result.append(step)
    return result


def physical_meaning(steps):
    """Endpoint units, date convention and source selection cannot be inferred from equal numbers."""
    return [
        step
        for step in steps
        if step["op"] in LAYOUT | {"convert_unit"}
        or "sources" in step
        or (step["op"] == "read_date" and step.get("format") != "iso")
    ]


def trial_values(ref, target, steps, rows):
    kind, field = target.split(".")
    table, source = ref
    # A field-use trace can start on the lookup side or a selected pivot cell.
    if steps and steps[0]["op"] in LAYOUT:
        layout, *steps = steps
        if layout["op"] == "join_tables" and layout.get("table") != table:
            return None
        if layout["op"] == "rows_to_columns":
            if not {"select", "key", "value"} <= layout.keys():
                return None
            source = layout["value"]
            rows = [
                r
                for r in rows
                if isinstance(r, dict) and r.get(layout["key"]) == layout["select"]
            ]
    if steps and "sources" in steps[0] and steps[0]["op"] == "split_combine":
        first = steps[0].copy()
        source = first.pop("sources")
        if not isinstance(source, list) or ref[1] not in source:
            return None
        steps = [first, *steps[1:]]
    if field == "unit" and any(s["op"] == "convert_unit" for s in steps):
        # The converter emits the quantity and its unit together.
        field = UNIT_QUANTITY[kind]
    match = {
        "source": source,
        "target": field,
        "steps": steps,
        "evidence": "Field trial",
        "approved": True,
        "confidence": "sure",
    }
    try:
        check_match(match, field_names(rows), REQUIRED[kind] | OPTIONAL[kind])
    except PlanError:
        return None
    candidates = [
        Candidate(source_row(table, n, r), {}, set())
        for n, r in enumerate(rows, 1)
        if isinstance(r, dict)
    ]
    findings = review_match(kind, match, candidates, None)
    if any("source_ref" not in finding for finding in findings):
        return None  # A whole-field ambiguity cannot establish equivalence.
    if not any(c.record.get(field) is not None for c in candidates):
        return None
    return canonical(
        [[(c.record, c.errors, sorted(c.used)) for c in candidates], findings]
    )


def equivalent(ref, target, reference, proposal, tables):
    left, right = normalized(reference), normalized(proposal)
    if canonical(left) == canonical(right):
        return True
    if "." not in target or canonical(physical_meaning(left)) != canonical(
        physical_meaning(right)
    ):
        return False
    if tables is None:
        # Direct numeric and ISO date casts repeat the target's ordinary typing.
        # Text coercion can rescue invalid inputs, so it needs real evidence.
        kind, field = target.split(".")
        dtype = (REQUIRED[kind] | OPTIONAL[kind])[field]
        implicit = {
            "number": {"op": "change_type", "to": "number"},
            "date": {"op": "read_date", "format": "iso"},
        }
        return dtype in implicit and (
            not left
            and right == [implicit[dtype]]
            or not right
            and left == [implicit[dtype]]
        )
    rows = tables[ref[0]]
    expected = trial_values(ref, target, left, rows)
    return expected is not None and expected == trial_values(ref, target, right, rows)
