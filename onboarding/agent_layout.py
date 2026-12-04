"""Ask about a layout only when the profile contains possible operands for it."""

from collections import Counter

from .plan import require
from .plan_format import enum, obj, optional, selection


def disputed_columns(records, layout_issues, rejected):
    """Carry disputes on physical columns through the aliases used by the final plan."""
    failed = {(i["table"], i["kind"], i["step"]) for i in layout_issues}
    physical = {table: set(names) for table, names in rejected.items()}
    for recipe in records:
        for i, step in enumerate(recipe.get("steps", [])):
            disputed = (recipe["table"], recipe["kind"], i) in failed
            if disputed and step["op"] == "join_tables":
                physical.setdefault(step["table"], set()).update(
                    [step["right"], *step["fields"]]
                )

    result = {}
    for recipe in records:
        table = recipe["table"]
        columns = set(physical.get(table, ()))
        for i, step in enumerate(recipe.get("steps", [])):
            disputed = (table, recipe["kind"], i) in failed
            if step["op"] == "join_tables":
                if disputed:
                    columns.add(step["left"])
                columns.update(
                    alias
                    for field, alias in step["fields"].items()
                    if field in physical.get(step["table"], ())
                )
            else:
                value_disputed = disputed or bool(
                    {step["key"], step["value"]} & columns
                )
                columns.intersection_update(step["group_by"])
                if disputed:
                    columns.update(step["group_by"])
                if value_disputed:
                    columns.update(step["columns"].values())
        result[table] = columns
    return result


def aliases(names, occupied):
    used = set(occupied)
    result = {}
    for name in names:
        alias = name
        serial = 1
        while alias in used:
            serial += 1
            alias = f"{name}_{serial}"
        used.add(alias)
        result[name] = alias
    return result


def ask_pivot(questions, table, summary, recipe, rejected):
    fields = summary["fields"]
    groups = [
        name
        for name, info in fields.items()
        if set(info["types"]) <= {"integer", "string"}
        and 0 < info["distinct"] < summary["row_count"]
        and not info["blank"]
    ]
    labels = [
        name
        for name in groups
        if fields[name]["types"] == ["string"]
        and 2 <= fields[name]["distinct"] == len(fields[name]["samples"])
    ]
    values = [name for name, info in fields.items() if info["samples"]]
    if not labels or len(groups) < 2 or len(values) < 3:
        return None
    form = obj(
        {"group_by": selection(groups), "key": enum(labels), "value": enum(values)}
    )

    conflicts = set()
    fallback = {"pivot": None}

    def distinct(reply):
        if choice := reply["pivot"]:
            operands = [*choice["group_by"], choice["key"], choice["value"]]
            duplicates = {
                name for name, count in Counter(operands).items() if count > 1
            }
            conflicts.update(duplicates)
            require(not duplicates, "pivot inputs must be distinct")

    reply = questions.ask(
        "pivot",
        {"table": table, "profile": summary, "draft": recipe},
        obj({"pivot": optional(form)}),
        distinct,
        fallback=fallback,
    )
    if reply is fallback:
        rejected.update(conflicts)
    if answer := reply["pivot"]:
        columns = aliases(fields[answer["key"]]["samples"], answer["group_by"])
        return {"op": "rows_to_columns", **answer, "columns": columns}
    return None


def ask_join(questions, link, recipe, lookup, lookup_fields, occupied):
    # Profile links already require a different table and a unique, type-matching right key.
    (_, left), (table, right) = link["from"], link["to"]
    names = [name for name in lookup_fields if name != right]
    groupings = [
        s["group_by"] for s in recipe.get("steps", []) if s["op"] == "rows_to_columns"
    ]
    if not names or left not in occupied or any(left not in by for by in groupings):
        return None, False
    # A receiving table with an earlier accepted join may already account for another lookup.
    can_drop = not any(s["op"] == "join_tables" for s in lookup.get("steps", []))
    form = obj(
        {
            "fields": selection(names),
            "lookup_only": enum([False, True] if can_drop else [False]),
        }
    )
    answer = questions.ask(
        "join",
        {
            "link": link,
            "receiving_draft": recipe,
            "lookup_draft": lookup,
            "lookup_fields": lookup_fields,
        },
        obj({"join": optional(form)}),
        fallback={"join": None},
    )["join"]
    if not answer:
        return None, False
    step = {
        "op": "join_tables",
        "left": left,
        "right": right,
        "table": table,
        "fields": aliases(answer["fields"], occupied),
    }
    return step, answer["lookup_only"]
