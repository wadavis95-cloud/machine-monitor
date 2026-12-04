"""Recover physically supported direct decisions when a recipe fails its full-data trial."""

from collections import Counter

from . import name_parts
from .agent_fields import field_predictions
from .schema import OPTIONAL, REQUIRED, blank, typed


def affected_tables(plan, findings):
    failed = {
        table for failure in findings["failures"] for table, _ in failure["source_ref"]
    }
    # Joined recipes share physical rows. Replacing only half can lose a lookup or emit it twice.
    dependencies = []
    for recipe in plan["records"]:
        table = recipe["table"]
        lookups = {
            s["table"] for s in recipe.get("steps", []) if s["op"] == "join_tables"
        }
        dependencies.append({table} | lookups)
        if REQUIRED[recipe["kind"]].keys() - {m["target"] for m in recipe["matches"]}:
            failed.add(table)
    while True:
        linked = failed.union(*(group for group in dependencies if group & failed))
        if linked == failed:
            return failed
        failed = linked


def fits_directly(rows, source, kind, target):
    dtype = (REQUIRED[kind] | OPTIONAL[kind])[target]
    observed = False
    for row in rows:
        if not isinstance(row, dict):
            continue
        value = row.get(source)
        if blank(value):
            if target in REQUIRED[kind]:
                return False
            continue
        try:
            typed(value, dtype)
            observed = True
        except ValueError, TypeError, OverflowError:
            return False
    return observed


def direct_recipe(table, rows, fields, draft, physical):
    independent = name_parts.recipe(table, fields)
    matches = independent["matches"]
    reserved = {m["target"] for m in matches if m["target"]}
    if not reserved:
        # Without a positive name match there is no independent vote to change the kind.
        independent["kind"] = draft["kind"]
    kind = independent["kind"]
    original = {m["source"]: m for m in draft["matches"]}
    claims = Counter(m["target"] for m in original.values())
    original_types = REQUIRED[draft["kind"]] | OPTIONAL[draft["kind"]]

    for m in matches:
        source, target = m["source"], m["target"]
        first = original[source]
        claimed = first["target"]
        traced = physical.get(source, {"flagged": True, "uses": {}})
        uses = traced["uses"]
        extra = uses == {"extra": []}
        if target:
            # A unique name can break a collision. A conflicting use, transformation,
            # or validator doubt about this same mapping still needs a person.
            agreement = uses == {f"{kind}.{target}": []} and not traced["flagged"]
            unresolved = (
                extra
                and traced["flagged"]
                and claimed is not None
                and claims[claimed] > 1
                and first["confidence"] == "sure"
            )
            if (agreement or unresolved) and fits_directly(rows, source, kind, target):
                continue
        elif m["confidence"] == "no match" and extra:
            dtype = original_types.get(claimed)
            observed = set(fields[source]["types"]) - {"null"}
            # No field operation can build an object or list from scalar input.
            impossible = (
                dtype in ("object", "list")
                and observed
                and observed.isdisjoint(name_parts.ACCEPTED[dtype])
            )
            if not traced["flagged"] or impossible:
                if impossible:
                    m["evidence"] += (
                        f" Observed types cannot supply {draft['kind']}.{claimed}."
                    )
                continue
        if (
            not target
            and claimed
            and kind == draft["kind"]
            and claims[claimed] == 1
            and claimed not in reserved
            and uses == {f"{kind}.{claimed}": []}
        ):
            m["target"] = claimed
        if m["confidence"] == "no match":
            m["evidence"] = "No independent name and type match."
        m["confidence"] = "unsure"
        m["evidence"] += (
            f" Full-data trial needs review. Original target {claimed!r}. "
            f"Checked uses: {', '.join(sorted(uses))}. {first['evidence']}"
        )
    return independent


def reconcile_proposal(plan, findings, tables, summaries, drafts):
    affected = affected_tables(plan, findings)
    if not affected:
        return plan
    physical = field_predictions(tables, plan, findings)["fields"]
    records = [r for r in plan["records"] if r["table"] not in affected]
    for table in sorted(affected):
        records.append(
            direct_recipe(
                table,
                tables[table],
                summaries[table]["fields"],
                drafts[table],
                physical.get(table, {}),
            )
        )
    return {"approved": False, "records": records}
