"""Create an editable plan, inspect it, or convert with the approvals it contains."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from .baseline import propose
from .converter import convert, validate_plan
from .plan import check_plan
from .profile import profile
from .readers import load_json, read_source


def inspect_matches(tables, plan, *, narrow=False):
    # A trial needs to see optional values too. Ignore pending signatures only in
    # this validation copy. Conversion always checks the actual file's approvals.
    check_plan(tables, plan)
    trial = deepcopy(plan)
    for recipe in trial["records"]:
        for match in recipe["matches"]:
            match["approved"] = True
    return validate_plan(tables, trial, narrow=narrow)


def field_decisions(plan, findings):
    """Project direct baseline matches and validator doubts onto physical fields."""
    fields = {}
    for recipe in plan["records"]:
        table, kind = recipe["table"], recipe["kind"]
        if recipe.get("steps") or table in fields:
            raise ValueError("expected one direct baseline recipe per table")
        fields[table] = {}
        doubts = {
            issue["target"]
            for issue in findings["issues"]
            if issue["kind"] == kind and issue.get("table", table) == table
        }
        for match in recipe["matches"]:
            source, target = match["source"], match["target"]
            if not isinstance(source, str) or source in fields[table]:
                raise ValueError("expected one direct baseline decision per field")
            uses = {f"{kind}.{target}": match["steps"]} if target else {"extra": []}
            fields[table][source] = {
                "uses": uses,
                "flagged": match["confidence"] == "unsure"
                or (target is not None and target in doubts),
            }
    return {"fields": fields}


def summary(plan, findings):
    lines = [f"Plan approved: {plan['approved']}"]
    for recipe in plan["records"]:
        lines.append(f"{recipe['table']!r} -> {recipe['kind']}")
        for match in recipe["matches"]:
            approval = "approved" if match["approved"] else "pending"
            lines.append(
                f"  {match['source']!r} -> {match['target'] or 'extra'}"
                f" [{match['confidence']}, {approval}] {match['evidence']!r}"
            )
    for issue in findings["issues"]:
        lines.append(
            f"Review {issue.get('table', '*')!r} {issue['kind']}.{issue['target']}: "
            f"{issue['reason']!r}"
        )
    for failure in findings["failures"]:
        lines.append(f"Row {failure['source_ref']!r}: {failure['reason']!r}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument(
        "--convert",
        action="store_true",
        help="emit approved records and report as JSON",
    )
    args = parser.parse_args(argv)
    try:
        tables = read_source(args.source)
        if args.plan.exists() or args.convert:
            plan = load_json(args.plan)
        else:
            plan = propose(profile(tables))
            with args.plan.open("x", encoding="utf-8") as stream:
                stream.write(json.dumps(plan, indent=2, ensure_ascii=False) + "\n")
        if args.convert:
            print(json.dumps(convert(tables, plan), indent=2, ensure_ascii=False))
        else:
            print(summary(plan, inspect_matches(tables, plan, narrow=True)))
    except (OSError, ValueError) as exc:
        parser.exit(2, f"cannot review: {exc}\n")


if __name__ == "__main__":
    main()
