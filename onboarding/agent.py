"""Draft per table, integrate links, and share two validator-guided repairs per export."""

import json
from copy import deepcopy
from time import perf_counter

from .agent_fields import field_predictions
from .agent_prompt import system_prompt
from .plan_format import plan_format
from .profile import profile
from .readers import field_names, finite_float, unique_keys
from .review import inspect_matches
from .schema import PlanError


def checked_reply(raw, tables):
    if not isinstance(raw, dict) or not isinstance(raw.get("message"), dict):
        raise PlanError("expected an Ollama chat message")
    message = raw["message"]
    if message.get("tool_calls") or message.get("role") != "assistant":
        raise PlanError("expected an assistant message containing only a plan")
    plan = json.loads(
        message["content"],
        object_pairs_hook=unique_keys,
        parse_constant=finite_float,
        parse_float=finite_float,
    )
    findings = inspect_matches(tables, plan)
    if plan["approved"] or any(
        m["approved"] for r in plan["records"] for m in r["matches"]
    ):
        raise PlanError("only a person can approve a plan or match")
    decisions = field_predictions(tables, plan, findings)["fields"]
    missing = {
        name: sorted(set(field_names(rows)) - decisions.get(name, {}).keys())
        for name, rows in tables.items()
    }
    if any(missing.values()):
        raise PlanError(f"missing source-field decisions: {missing}")
    return plan, findings


def mark_doubts(plan, findings):
    plan = deepcopy(plan)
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
    """Return an unsigned, trial-checked plan. Log each request before inference."""
    description = profile(tables)
    repairs = 2

    def stage(payload, inputs, final):
        nonlocal repairs
        schema = plan_format(
            {name: list(description["tables"][name]["fields"]) for name in inputs}
        )
        data = payload.copy()
        last_valid = None
        while True:
            messages = [
                {"role": "system", "content": system_prompt()},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ]
            log({"event": "request", "messages": messages, "format": schema})
            start = perf_counter()
            try:
                raw = model.reply(messages, schema)
            except Exception as exc:
                log(
                    {
                        "event": "model_error",
                        "error": str(exc),
                        "seconds": perf_counter() - start,
                    }
                )
                raise
            log({"event": "reply", "raw": raw, "seconds": perf_counter() - start})
            try:
                plan, findings = checked_reply(raw, inputs)
            except (
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                RecursionError,
                OverflowError,
            ) as exc:
                feedback = {"error": str(exc)}
                previous = (
                    raw.get("message", {}).get("content")
                    if isinstance(raw, dict) and isinstance(raw.get("message"), dict)
                    else None
                )
            else:
                feedback = {
                    "issues": findings["issues"],
                    "failures": findings["failures"],
                }
                previous = plan
                candidate = mark_doubts(plan, findings)
                unchanged = candidate == last_valid
                last_valid = candidate
                log({"event": "validation", **feedback})
                if not final or unchanged or not any(feedback.values()):
                    return candidate
            if "error" in feedback:
                log({"event": "validation", **feedback})
            if repairs == 0:
                if last_valid is not None:
                    return last_valid
                raise PlanError(f"no checked plan after repair budget: {feedback}")
            repairs -= 1
            data = {**payload, "previous_reply": previous, "validator": feedback}

    drafts = []
    summaries = description["tables"]
    if not summaries:
        raise PlanError("source contains no tables")
    for name, summary in summaries.items():
        plan = stage(
            {"phase": "table", "table": name, "profile": summary},
            {name: tables[name]},
            len(summaries) == 1,
        )
        drafts.extend(plan["records"])
    if len(summaries) == 1:
        return plan
    return stage(
        {
            "phase": "links",
            "links": description["links"],
            "columns": {n: list(t["fields"]) for n, t in summaries.items()},
            "drafts": drafts,
        },
        tables,
        True,
    )
