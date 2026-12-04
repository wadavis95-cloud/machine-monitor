"""Review a plan on the full input, then materialize approved records."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .accounting import extras_for, reconcile, source_refs
from .layout import Row, prepare_rows
from .plan import check_plan
from .schema import OPTIONAL, REQUIRED, UNIT_QUANTITY, PlanError, Unsure, blank, typed
from .steps import (
    UNITS,
    canonical_unit,
    header_units,
    source_cells,
    source_names,
    transform,
)


@dataclass
class Candidate:
    row: Row
    record: dict
    used: set
    errors: list = field(default_factory=list)


def review_match(kind, match, candidates, quantity, *, narrow=False):
    """Trial one mapping on every row so one example cannot hide a conflict."""
    target = match["target"]
    kind_of_value = (REQUIRED[kind] | OPTIONAL[kind])[target]
    observations, doubts, review = set(), set(), set()
    results = []
    if match["confidence"] != "sure":
        review.add(match["confidence"])
    if not match["approved"]:
        review.add("match is unapproved")
    ops = [s["op"] for s in match["steps"]]
    for candidate in candidates:
        try:
            value, cells = transform(match, candidate.row, observations)
            if blank(value):
                if target in REQUIRED[kind]:
                    raise ValueError("required value is blank")
                results.append((None, set(), None))
                continue
            if (
                target == "status"
                and "translate_code" not in ops
                and value not in ("open", "closed")
            ):
                raise Unsure(f"status {value!r} requires an explicit codebook")
            value = typed(value, kind_of_value)
            if target == "unit":
                value = canonical_unit(value)
            if target == "unit" and value not in UNITS and "translate_code" not in ops:
                raise Unsure(f"unrecognized unit {value!r} needs a reviewed codebook")
            if target == "unit" and quantity:
                quantity_cells = source_cells(candidate.row, source_names(quantity))
                if header_units(quantity_cells) - {value}:
                    raise Unsure("unit label contradicts the quantity header")
            results.append((value, cells, None))
        except Unsure as exc:
            doubts.add(str(exc))
        except (ValueError, TypeError, OverflowError) as exc:
            results.append((None, set(), f"{target}: {exc}"))
    if "ambiguous date" in observations and "decisive date" not in observations:
        doubts.add("all informative slash dates are ambiguous")
    # Still trial required values awaiting approval, including duplicate ID checks.
    if doubts or (review and target not in REQUIRED[kind]):
        return [{"reason": ", ".join(sorted(doubts | review))}]

    issues = [{"reason": ", ".join(sorted(review))}] if review else []

    for candidate, (value, cells, error) in zip(candidates, results, strict=True):
        if error:
            if target in REQUIRED[kind]:
                candidate.errors.append(error)
            if narrow or target not in REQUIRED[kind]:
                issues.append(
                    {"source_ref": source_refs(candidate.row.refs), "reason": error}
                )
            continue
        candidate.record[target] = value
        candidate.used.update(cells)
        if target == UNIT_QUANTITY.get(kind) and value is not None:
            for step in match["steps"]:
                if step["op"] == "convert_unit":
                    candidate.record["unit"] = canonical_unit(step["to"])
    return issues


def trial(tables, plan, *, layout_issues=None):
    check_plan(tables, plan)
    issues, outputs = [], []
    failures = [
        ({(table, n)}, "expected a source row object")
        for table, rows in tables.items()
        for n, row in enumerate(rows, 1)
        if not isinstance(row, dict)
    ]
    machine_ids = Counter()
    id_tables = defaultdict(set)
    narrow = layout_issues is not None
    for recipe in plan["records"]:
        kind, table = recipe["kind"], recipe["table"]
        required = REQUIRED[kind]
        failed_steps = []
        rows = prepare_rows(tables, recipe, failures, failed_steps if narrow else None)
        if narrow:
            layout_issues.extend(
                {"table": table, "kind": kind, "step": i} for i in failed_steps
            )
        fields = dict.fromkeys(required | OPTIONAL[kind])
        candidates = [
            Candidate(row, {"kind": kind, **fields}, set(row.keys)) for row in rows
        ]
        matches = {m["target"]: m for m in recipe["matches"] if m["target"] is not None}
        quantity = matches.get(UNIT_QUANTITY.get(kind))
        for target in dict.fromkeys([*required, *matches]):
            findings = (
                review_match(kind, matches[target], candidates, quantity, narrow=narrow)
                if target in matches
                else [{"reason": "missing required match"}]
            )
            for finding in findings:
                issues.append(
                    {
                        "table": table,
                        "kind": kind,
                        "target": target,
                        "confidence": "unsure",
                        "required": target in required,
                        **finding,
                    }
                )
        if kind == "machine":
            for c in candidates:
                if (id_ := c.record["id"]) is not None:
                    machine_ids[id_] += 1
                    if narrow:
                        id_tables[id_].add(table)
        outputs.extend(candidates)
    for id_, count in machine_ids.items():
        if count > 1:
            for table in sorted(id_tables[id_]) if narrow else [None]:
                issues.append(
                    {
                        **({"table": table} if table is not None else {}),
                        "kind": "machine",
                        "target": "id",
                        "confidence": "unsure",
                        "required": True,
                        "reason": f"duplicate machine ID {id_!r}",
                    }
                )
    for candidate in outputs:
        if candidate.errors:
            failures.append((candidate.row.refs, ", ".join(candidate.errors)))
    return issues, failures, outputs


def validate_plan(tables, plan, *, narrow=False):
    """Raise PlanError for malformed JSON plans. Otherwise return the trial findings."""
    layout_issues = [] if narrow else None
    issues, failures, _ = trial(tables, plan, layout_issues=layout_issues)
    return {
        "approved": plan["approved"],
        "issues": issues,
        **({"layout_issues": layout_issues} if narrow else {}),
        "failures": [
            {"source_ref": source_refs(refs), "reason": reason}
            for refs, reason in failures
        ],
    }


def convert(tables, plan):
    """Return JSON-compatible records and a report. References use 1-based source rows."""
    issues, failures, outputs = trial(tables, plan)
    if not plan["approved"]:
        raise PlanError("plan is unapproved")
    blockers = [
        f"{issue['kind']}.{issue['target']}: {issue['reason']}"
        for issue in issues
        if issue["required"]
    ]
    if blockers:
        raise PlanError(" / ".join(blockers))
    records, matched = [], set()
    for candidate in outputs:
        if candidate.errors:
            continue
        refs = candidate.row.refs
        records.append(
            {
                **candidate.record,
                "source_ref": source_refs(refs),
                "extras": extras_for(tables, refs, candidate.used),
            }
        )
        matched.update(candidate.used)
    roots = {recipe["table"] for recipe in plan["records"]}
    report = reconcile(tables, roots, records, matched, failures)
    return {"records": records, "report": {**report, "issues": issues}}
