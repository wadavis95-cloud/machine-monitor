"""Offer a field operation only when the observed representation gives a reason."""

import re

from .plan_format import enum, obj
from .schema import OPTIONAL, REQUIRED, UNIT_QUANTITY
from .steps import UNITS, canonical_unit, header_units


def value_options(match, kind, info, unit_match, fields):
    source, target = match["source"], match["target"]
    samples = info["samples"]
    if not target or not samples:
        return []
    target_type = (REQUIRED[kind] | OPTIONAL[kind])[target]
    options = []
    if target_type == "date" and any(
        re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", str(s)) for s in samples
    ):
        options += [{"op": "read_date", "format": order} for order in ("dmy", "mdy")]
    if target_type == "text" and set(info["types"]) & {"integer", "number"}:
        options.append({"op": "change_type", "to": "text"})
    if target == "status" and info["distinct"] == len(samples):
        codes = {str(s): str(s).strip().lower() for s in samples}
        if set(codes.values()) <= {"open", "closed"} and any(
            k != v for k, v in codes.items()
        ):
            options.append({"op": "translate_code", "codes": codes})
    if (
        target_type == "text"
        and len(samples) >= 2
        and all(isinstance(s, str) for s in samples)
    ):
        for sep in ("|", ";", ","):
            widths = {len(s.split(sep)) for s in samples}
            if len(widths) == 1 and min(widths) > 1:
                options.extend(
                    {"op": "split_combine", "separator": sep, "index": i}
                    for i in range(min(widths))
                )
    if target_type != "number":
        return options
    unit_args = {}
    # A generated alias cannot establish a unit. Use its original source header.
    units = header_units([(None, None, info.get("original", source))])
    if unit_match and target == UNIT_QUANTITY.get(kind):
        if unit_match["confidence"] != "sure":
            return options
        unit_source = unit_match["source"]
        labels = fields[unit_source]["samples"]
        observed = {canonical_unit(s) for s in labels if isinstance(s, str)}
        if (
            len(observed) != 1
            or observed - UNITS.keys()
            or units - observed
            or fields[unit_source]["distinct"] != len(labels)
            or not all(isinstance(s, str) for s in labels)
        ):
            return options
        units = observed
        unit_args = {"unit_field": unit_source}
    if len(units) == 1:
        old = next(iter(units))
        options.extend(
            {"op": "convert_unit", "from": old, "to": new, **unit_args}
            for new in UNITS
            if new != old and UNITS[new][0] == UNITS[old][0]
        )
    return options


def ask_values(questions, recipe, fields):
    matches, kind = recipe["matches"], recipe["kind"]
    unit = next((m for m in matches if m["target"] == "unit"), None)
    for m in matches:
        options = value_options(m, kind, fields[m["source"]], unit, fields)
        if not options:
            continue
        choices = {str(i): op for i, op in enumerate(options, 1)}
        payload = {
            "table": recipe["table"],
            "kind": kind,
            "match": m,
            "profile": fields[m["source"]],
            "operations": choices,
        }
        if unit:
            payload["unit_profile"] = fields[unit["source"]]
        selected = questions.ask(
            "value",
            payload,
            obj({"choice": enum([None, *choices])}),
            fallback={"choice": None},
        )["choice"]
        if selected is not None:
            step = choices[selected]
            m["steps"] = [step]
            if "unit_field" in step:
                # The quantity now supplies the output unit. Its lineage includes this column.
                unit.update(
                    target=None,
                    confidence="no match",
                    steps=[],
                    evidence=f"Supplies the unit for {m['source']!r}.",
                )
