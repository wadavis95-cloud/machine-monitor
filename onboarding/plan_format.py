"""Ollama's output grammar for the tables visible in a single planning call."""

from .schema import OPTIONAL, REQUIRED
from .steps import UNITS

TEXT = {"type": "string", "minLength": 1}
UNSIGNED = {"const": False}


def obj(properties, optional=()):
    return {
        "type": "object",
        "properties": properties,
        "required": [name for name in properties if name not in optional],
        "additionalProperties": False,
    }


def array(items, minimum=0):
    return {"type": "array", "items": items, "minItems": minimum}


def ref(name):
    return {"$ref": f"#/$defs/{name}"}


def operation(name, **args):
    return obj({"op": {"const": name}, **args}, optional=("index", "unit_field"))


def field_steps(source):
    return {
        "anyOf": [
            operation("rename"),
            operation("change_type", to={"enum": ["text", "integer", "number"]}),
            operation("read_date", format={"enum": ["iso", "dmy", "mdy"]}),
            operation(
                "translate_code",
                codes={
                    "type": "object",
                    "minProperties": 1,
                    "additionalProperties": TEXT,
                },
            ),
            operation(
                "convert_unit",
                **{"from": ref("units"), "to": ref("units"), "unit_field": source},
            ),
            operation(
                "split_combine", separator=TEXT, index={"type": "integer", "minimum": 0}
            ),
        ]
    }


def matches_for(source, targets, steps, columns):
    properties = {
        "source": source,
        "target": targets,
        "steps": array(steps),
        "evidence": TEXT,
        "confidence": {"enum": ["sure", "unsure", "no match"]},
        "approved": UNSIGNED,
    }
    combine = operation("split_combine", separator=TEXT)
    combined = obj(
        properties
        | {
            "source": array(source, 1),
            "steps": array(steps, 1) | {"prefixItems": [combine]},
        }
    )
    item = {"anyOf": [obj(properties), combined]}
    result = array(item)
    if columns:
        # The prefix gives even an unknown field a slot. Extra items allow a
        # split or a combine to contribute another target in the same recipe.
        result.update(
            minItems=len(columns),
            prefixItems=[
                obj(properties | {"source": {"const": name}}) for name in columns
            ],
        )
        # A multi-source match can account for several columns at once. Keep
        # compact combined plans expressible; validate their physical coverage.
        return {
            "anyOf": [
                result,
                {
                    "type": "array",
                    "minItems": 1,
                    "prefixItems": [combined],
                    "items": item,
                },
            ]
        }
    return result


def layout_steps(source, lookups):
    joins = [operation("join_tables", left=source, **lookup) for lookup in lookups]
    pivot = operation(
        "rows_to_columns",
        group_by=array(source, 1),
        key=source,
        value=source,
        columns={
            "type": "object",
            "minProperties": 1,
            "additionalProperties": ref("alias"),
        },
    )
    return {"anyOf": [pivot, *joins]}


def plan_format(columns):
    """Keep physical identifiers in enum values. Reference names are generated locally."""
    defs = {"units": {"enum": sorted(UNITS)}}
    kinds = {kind: sorted(REQUIRED[kind] | OPTIONAL[kind]) for kind in REQUIRED}
    visible = {col for cols in columns.values() for col in cols}
    # A layout may introduce a name during the reply. Offer known names and a
    # fresh alias convention. The validator resolves declarations in step order.
    defs["alias"] = {
        "anyOf": [
            {"enum": sorted(visible.union(*kinds.values()))},
            {"type": "string", "pattern": "^derived_[0-9]+$"},
        ]
    }
    lookups = []
    for i, (table, cols) in enumerate(columns.items()):
        if not cols:
            continue
        defs[f"cols{i}"] = {"enum": sorted(cols)}
        defs[f"lookupFields{i}"] = {
            **obj({c: ref("alias") for c in cols}, optional=cols),
            "minProperties": 1,
        }
        lookups.append(
            {
                "table": {"const": table},
                "right": ref(f"cols{i}"),
                "fields": ref(f"lookupFields{i}"),
            }
        )
    defs["layout"] = layout_steps(ref("alias"), lookups)
    defs["layoutFieldStep"] = field_steps(ref("alias"))

    recipes = []
    for kind, targets in kinds.items():
        defs[f"target{kind}"] = {"enum": [*targets, None]}
    for i, (table, cols) in enumerate(columns.items()):
        if cols:
            defs[f"firstLayout{i}"] = layout_steps(ref(f"cols{i}"), lookups)
            defs[f"fieldStep{i}"] = field_steps(ref(f"cols{i}"))
        for kind in kinds:
            header = {"table": {"const": table}, "kind": {"const": kind}}
            for layout in (False, True) if cols else (False,):
                steps = (
                    array(ref("layout"), 1) | {"prefixItems": [ref(f"firstLayout{i}")]}
                    if layout
                    else {"const": []}
                )
                matches = {"const": []}
                if cols:
                    source = ref("alias") if layout else ref(f"cols{i}")
                    matches = matches_for(
                        source,
                        ref(f"target{kind}"),
                        ref("layoutFieldStep" if layout else f"fieldStep{i}"),
                        None if layout else cols,
                    )
                recipes.append(
                    obj(
                        {**header, "steps": steps, "matches": matches},
                        optional=() if layout else ("steps",),
                    )
                )
    return {
        **obj({"approved": UNSIGNED, "records": array({"anyOf": recipes}, 1)}),
        "$defs": defs,
    }
