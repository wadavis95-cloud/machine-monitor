"""Small response forms for individual planning decisions."""

from .schema import OPTIONAL, REQUIRED


def obj(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def enum(values):
    return {"enum": list(values)}


def optional(form):
    return {"anyOf": [{"type": "null"}, form]}


def selection(names):
    return {"type": "array", "items": enum(names), "minItems": 1, "uniqueItems": True}


def mapping_form(kind, columns):
    # One required property per input, with the same short form for every decision.
    target = enum([None, *sorted(REQUIRED[kind] | OPTIONAL[kind])])
    schema = obj({name: {"$ref": "#/$defs/decision"} for name in columns})
    schema["$defs"] = {
        "decision": obj(
            {
                "target": target,
                "confidence": enum(["sure", "unsure", "no match"]),
                "evidence": {"type": "string", "minLength": 1},
            }
        )
    }
    return schema
