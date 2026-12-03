"""Check a decoded JSON plan against real source fields before interpreting it."""

from .readers import field_names
from .schema import OPTIONAL, REQUIRED, UNIT_QUANTITY, PlanError
from .steps import UNITS, canonical_unit


def require(condition, message):
    if not condition:
        raise PlanError(message)


def keys(obj, required, optional=()):
    require(isinstance(obj, dict), "expected a JSON object")
    missing = set(required) - obj.keys()
    unknown = obj.keys() - set(required) - set(optional)
    require(
        not missing and not unknown,
        f"missing keys {sorted(missing)}, unknown keys {sorted(unknown)}",
    )


def names(value):
    return (
        isinstance(value, list)
        and bool(value)
        and all(isinstance(v, str) and v for v in value)
    )


def mapping(value):
    return (
        isinstance(value, dict) and names(list(value)) and names(list(value.values()))
    )


def known(name, choices):
    require(isinstance(name, str) and name in choices, f"unknown name {name!r}")


def layout_fields(tables, table, steps):
    fields = set(tables[table])
    require(isinstance(steps, list), "expected a list of table steps")
    for step in steps:
        op = step.get("op") if isinstance(step, dict) else None
        if op == "join_tables":
            keys(step, ("op", "table", "left", "right", "fields"))
            known(step["table"], tables)
            lookup = tables[step["table"]]
            known(step["left"], fields)
            known(step["right"], lookup)
            aliases = step["fields"]
            require(mapping(aliases), "expected lookup field to alias mapping")
            for name in aliases:
                known(name, lookup)
        elif op == "rows_to_columns":
            keys(step, ("op", "group_by", "key", "value", "columns"))
            by = step["group_by"]
            require(names(by), "expected group_by fields")
            inputs = [*by, step["key"], step["value"]]
            for name in inputs:
                known(name, fields)
            require(len(set(inputs)) == len(inputs), "duplicate pivot input")
            fields = set(by)
            aliases = step["columns"]
            require(mapping(aliases), "expected pivot key to column mapping")
        else:
            raise PlanError(f"unknown table step {op!r}")
        added = set(aliases.values())
        require(
            len(added) == len(aliases) and fields.isdisjoint(added),
            "field alias collision",
        )
        fields.update(added)
    return fields


def check_match(match, fields, targets):
    keys(match, ("source", "target", "steps", "evidence", "confidence", "approved"))
    source, target = match["source"], match["target"]
    multiple = isinstance(source, list)
    sources = source if multiple else [source]
    require(names(sources), "expected source field names")
    for name in sources:
        known(name, fields)
    known(match["confidence"], ("sure", "unsure", "no match"))
    require(type(match["approved"]) is bool, "match approval must be boolean")
    require(
        isinstance(match["evidence"], str) and match["evidence"].strip(),
        "missing match evidence",
    )
    if target is not None or match["confidence"] != "no match":
        known(target, targets)
    steps = match["steps"]
    require(isinstance(steps, list), "expected a list of field steps")
    for step in steps:
        check_step(step, targets.get(target), fields)
    if multiple:
        require(
            steps and steps[0]["op"] == "split_combine" and "index" not in steps[0],
            "multiple sources require a combine step first",
        )
    conversions = [s for s in steps if s["op"] == "convert_unit"]
    require(len(conversions) <= 1, "use one unit conversion per match")


def check_step(step, target_type, fields):
    op = step.get("op") if isinstance(step, dict) else None
    if op == "rename":
        keys(step, ("op",))
    elif op == "change_type":
        keys(step, ("op", "to"))
        known(step["to"], ("text", "integer", "number"))
        require(
            target_type != "id" or step["to"] == "text",
            "numeric conversion could change an ID",
        )
    elif op == "read_date":
        keys(step, ("op", "format"))
        known(step["format"], ("iso", "dmy", "mdy"))
    elif op == "translate_code":
        keys(step, ("op", "codes"))
        require(mapping(step["codes"]), "expected a nonempty text codebook")
    elif op == "convert_unit":
        keys(step, ("op", "from", "to"), ("unit_field",))
        for name in ("from", "to"):
            known(canonical_unit(step[name]), UNITS)
        require(
            target_type == "number"
            and UNITS[canonical_unit(step["from"])][0]
            == UNITS[canonical_unit(step["to"])][0],
            "incompatible unit conversion",
        )
        if "unit_field" in step:
            known(step["unit_field"], fields)
    elif op == "split_combine":
        keys(step, ("op", "separator"), ("index",))
        require(
            isinstance(step["separator"], str) and step["separator"],
            "expected a separator",
        )
        if "index" in step:
            require(
                type(step["index"]) is int and step["index"] >= 0,
                "expected nonnegative split index",
            )
    else:
        raise PlanError(f"unknown field step {op!r}")


def check_plan(tables, plan):
    keys(plan, ("approved", "records"))
    require(type(plan["approved"]) is bool, "plan approval must be boolean")
    require(
        isinstance(plan["records"], list) and plan["records"], "expected record recipes"
    )
    columns = {table: field_names(rows) for table, rows in tables.items()}
    for recipe in plan["records"]:
        keys(recipe, ("table", "kind", "matches"), ("steps",))
        table, kind = recipe["table"], recipe["kind"]
        known(table, columns)
        known(kind, REQUIRED)
        fields = layout_fields(columns, table, recipe.get("steps", []))
        targets = REQUIRED[kind] | OPTIONAL[kind]
        seen = set()
        require(isinstance(recipe["matches"], list), "expected matches")
        for match in recipe["matches"]:
            check_match(match, fields, targets)
            target = match["target"]
            if target is not None:
                require(target not in seen, f"duplicate target {target!r}")
                seen.add(target)
            if (
                target is not None
                and target == UNIT_QUANTITY.get(kind)
                and any(s["op"] == "convert_unit" for s in match["steps"])
            ):
                require(
                    "unit" not in seen, "the converted value already supplies its unit"
                )
                seen.add("unit")
