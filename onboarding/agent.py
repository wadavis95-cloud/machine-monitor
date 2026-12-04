"""Build an unsigned plan from separate, profile-grounded questions."""

from collections import Counter
from copy import deepcopy

from .accounting import source_refs
from .agent_layout import ask_join, ask_pivot
from .agent_questions import Questions
from .agent_reconcile import reconcile_proposal
from .agent_values import ask_values
from .layout import prepare_rows
from .plan import require
from .plan_format import enum, mapping_form, obj
from .profile import profile
from .review import inspect_matches
from .schema import REQUIRED, PlanError


def mappings(questions, table, kind, fields, **context):
    if not fields:
        return []

    def consistent(decisions):
        for decision in decisions.values():
            confidence = decision["confidence"]
            require(
                confidence == "unsure"
                or (confidence == "sure") == (decision["target"] is not None),
                "a sure match needs a target and a no match needs null",
            )
            require(decision["evidence"].strip(), "missing match evidence")

    reply = questions.ask(
        "mapping",
        {"table": table, "kind": kind, "fields": fields, **context},
        mapping_form(kind, fields),
        consistent,
    )
    return [
        {"source": name, **reply[name], "steps": [], "approved": False}
        for name in fields
    ]


def flag_conflicts(matches):
    counts = Counter(m["target"] for m in matches if m["target"] is not None)
    for m in matches:
        target = m["target"]
        if counts[target] > 1:
            m.update(
                target=None,
                confidence="unsure",
                steps=[],
                evidence=f"Multiple columns proposed {target!r}. {m['evidence']}",
            )


def draft_table(questions, table, summary):
    kind = questions.ask(
        "kind", {"table": table, "profile": summary}, obj({"kind": enum(REQUIRED)})
    )["kind"]
    return {
        "table": table,
        "kind": kind,
        "matches": mappings(questions, table, kind, summary["fields"]),
    }


def try_pivot(questions, recipe, summary, tables):
    table, kind = recipe["table"], recipe["kind"]
    fields = dict(summary["fields"])
    pivot = ask_pivot(questions, table, summary, recipe)
    if pivot:
        reshaped = {**recipe, "steps": [pivot]}
        failures = []
        rows = prepare_rows(tables, reshaped, failures)
        if not rows:
            questions.log(
                {
                    "event": "validation",
                    "error": "pivot produced no groups",
                    "failures": [
                        (source_refs(refs), reason) for refs, reason in failures
                    ],
                }
            )
            return recipe, fields
        # Profile the projection so each label gets its own sample values.
        projection = profile({table: [r.values for r in rows]})["tables"][table][
            "fields"
        ]
        by = pivot["group_by"]
        added = {
            alias: {**projection[alias], "label": label, "original": pivot["value"]}
            for label, alias in pivot["columns"].items()
            if alias in projection
        }
        kept = [m for m in recipe["matches"] if m["source"] in by]
        try:
            derived = mappings(questions, table, kind, added, pivot=pivot)
        except PlanError:
            return recipe, fields  # The direct answers are still usable.
        if not any(m["target"] for m in derived):
            questions.log(
                {
                    "event": "declined",
                    "phase": "pivot",
                    "reason": "no projected label maps to a target",
                }
            )
            return recipe, fields
        reshaped["matches"] = kept + derived
        return reshaped, {**{name: fields[name] for name in by}, **added}
    return recipe, fields


def checked_plan(questions, tables, plan, fields, summaries, drafts):
    """Repair a disputed mapping in its own scope. Keep the last checked draft."""
    findings = inspect_matches(tables, plan)
    questions.log({"event": "validation", **findings})
    for recipe in plan["records"]:
        table, kind = recipe["table"], recipe["kind"]
        issues = [
            i
            for i in findings["issues"]
            if i["kind"] == kind and i.get("table", table) == table
        ]
        failures = [
            f
            for f in findings["failures"]
            if any(name == table for name, _ in f["source_ref"])
        ]
        disputed = {i["target"] for i in issues}
        affected = [
            m
            for m in recipe["matches"]
            if m["target"] is not None and (m["target"] in disputed or failures)
        ]
        if not affected or not questions.repairs:
            continue
        questions.repairs -= 1
        try:
            replacements = mappings(
                questions,
                table,
                kind,
                {m["source"]: fields[table][m["source"]] for m in affected},
                previous_reply=affected,
                validator={"issues": issues, "failures": failures},
            )
            candidate = deepcopy(recipe)
            changes = {m["source"]: m for m in replacements}
            for i, old in enumerate(candidate["matches"]):
                if new := changes.get(old["source"]):
                    if new["target"] == old["target"]:
                        new["steps"] = old["steps"]
                    candidate["matches"][i] = new
            flag_conflicts(candidate["matches"])
            revised = {
                "approved": False,
                "records": [candidate if r is recipe else r for r in plan["records"]],
            }
            updated = inspect_matches(tables, revised)
        except PlanError as exc:
            questions.log({"event": "validation", "error": str(exc)})
            continue
        recipe.update(candidate)
        findings = updated
        questions.log({"event": "validation", **findings})
    recovered = reconcile_proposal(plan, findings, tables, summaries, drafts)
    if recovered is not plan:
        plan = recovered
        findings = inspect_matches(tables, plan)
        questions.log(
            {"event": "validation", "stage": "independent field check", **findings}
        )
    for recipe in plan["records"]:
        doubtful = {
            i["target"]
            for i in findings["issues"]
            if i["kind"] == recipe["kind"]
            and i.get("table", recipe["table"]) == recipe["table"]
        }
        for match in recipe["matches"]:
            if match["target"] in doubtful:
                match["confidence"] = "unsure"
    return plan


def propose(tables, model, log):
    description = profile(tables)
    require(tables, "source contains no tables")
    questions = Questions(model, log)
    recipes, fields, drafts = {}, {}, {}
    summaries = description["tables"]
    for table, summary in summaries.items():
        drafts[table] = draft_table(questions, table, summary)
        recipes[table], fields[table] = try_pivot(
            questions, deepcopy(drafts[table]), summary, tables
        )
    lookup_only = set()
    for link in description["links"]:
        table, lookup = link["from"][0], link["to"][0]
        if table in lookup_only:
            continue
        recipe = recipes[table]
        physical = summaries[lookup]["fields"]
        step, omit = ask_join(
            questions, link, recipe, recipes[lookup], physical, fields[table]
        )
        if step:
            added = {
                alias: {**physical[name], "original": name}
                for name, alias in step["fields"].items()
            }
            try:
                imported = mappings(questions, table, recipe["kind"], added, link=link)
            except PlanError:
                continue  # Adopt the join only after its imported columns have decisions.
            if not any(m["target"] for m in imported):
                questions.log(
                    {
                        "event": "declined",
                        "phase": "join",
                        "reason": "no lookup field maps to a target",
                    }
                )
                continue
            recipe.setdefault("steps", []).append(step)
            recipe["matches"].extend(imported)
            fields[table].update(added)
            if omit:
                lookup_only.add(lookup)
    records = [r for name, r in recipes.items() if name not in lookup_only]
    for recipe in records:
        flag_conflicts(recipe["matches"])
        ask_values(questions, recipe, fields[recipe["table"]])
    return checked_plan(
        questions,
        tables,
        {"approved": False, "records": records},
        fields,
        summaries,
        drafts,
    )
