"""Trace a checked plan back to the physical columns the field scorer grades."""

from .agent_layout import disputed_columns
from .readers import field_names
from .schema import UNIT_QUANTITY
from .steps import source_names


def field_predictions(tables, plan, findings):
    fields = {}
    layout_issues = findings.get("layout_issues", [])
    disputed_fields = (
        disputed_columns(plan["records"], layout_issues, {}) if layout_issues else {}
    )

    def record(origins, role, steps, unsure=False):
        for (table, column), prefix in origins:
            item = fields.setdefault(table, {}).setdefault(
                column, {"uses": {}, "flagged": False}
            )
            uses = item["uses"]
            item["flagged"] |= unsure
            if role == "extra" and uses:
                continue
            if role != "extra":
                uses.pop("extra", None)
            chain = [] if role == "extra" else prefix + steps
            if role in uses and uses[role] != chain:
                # The scorer has one chain per destination. Competing meanings need review.
                item["flagged"] = True
            else:
                uses[role] = chain

    for recipe in plan["records"]:
        table, kind = recipe["table"], recipe["kind"]
        origins = {name: [((table, name), [])] for name in field_names(tables[table])}
        # Trace arguments also use original names, so changing a local alias
        # does not change the proposed meaning of a combine, join or conversion.
        physical_names = {name: name for name in origins}
        failed_steps = {
            i["step"] for i in layout_issues if (i["table"], i["kind"]) == (table, kind)
        }
        for index, step in enumerate(recipe.get("steps", [])):
            disputed = index in failed_steps
            if step["op"] == "join_tables":
                lookup, right = step["table"], step["right"]
                trace = {k: v for k, v in step.items() if k != "fields"}
                trace["left"] = physical_names[step["left"]]
                record(origins[step["left"]], "join", [trace], disputed)
                record([((lookup, right), [])], "join", [trace], disputed)
                for name, alias in step["fields"].items():
                    origins[alias] = [((lookup, name), [trace])]
                    physical_names[alias] = name
                for name in (
                    set(field_names(tables[lookup])) - step["fields"].keys() - {right}
                ):
                    record([((lookup, name), [])], "extra", [])
            else:
                by, key, value = step["group_by"], step["key"], step["value"]
                trace = {k: v for k, v in step.items() if k != "columns"}
                trace.update(
                    group_by=[physical_names[n] for n in by],
                    key=physical_names[key],
                    value=physical_names[value],
                )
                new_names = {name: physical_names[name] for name in by}
                for name in by:
                    record(origins[name], "group", [trace], disputed)
                reshaped = {name: origins[name] for name in by}
                for label, alias in step["columns"].items():
                    selected = trace | {"select": label}
                    new_names[alias] = label
                    reshaped[alias] = [
                        (ref, chain + [selected])
                        for ref, chain in origins[key] + origins[value]
                    ]
                for name in origins.keys() - set(by) - {key, value}:
                    record(origins[name], "extra", [])
                origins = reshaped
                physical_names = new_names

        doubts = {
            i["target"]
            for i in findings["issues"]
            if i["kind"] == kind and i.get("table", table) == table
        }
        for match in recipe["matches"]:
            sources = source_names(match)
            lineage = [entry for name in sources for entry in origins[name]]
            target, steps = match["target"], match["steps"]
            unsure = (
                match["confidence"] == "unsure"
                or (target is not None and target in doubts)
                or any(name in disputed_fields.get(table, ()) for name in sources)
            )
            if target is None:
                record(lineage, "extra", [], unsure)
                continue
            if isinstance(match["source"], list):
                steps = [
                    steps[0] | {"sources": [physical_names[n] for n in sources]},
                    *steps[1:],
                ]
            for step in steps:
                if step["op"] == "convert_unit" and "unit_field" in step:
                    lineage += origins[step["unit_field"]]
            steps = [
                s | {"unit_field": physical_names[s["unit_field"]]}
                if "unit_field" in s
                else s
                for s in steps
            ]
            record(lineage, f"{kind}.{target}", steps, unsure)
            if target == UNIT_QUANTITY.get(kind) and any(
                s["op"] == "convert_unit" for s in steps
            ):
                record(lineage, f"{kind}.unit", steps, unsure)
    return {"fields": fields}
