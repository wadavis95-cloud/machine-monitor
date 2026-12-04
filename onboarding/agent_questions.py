"""Journal each local question and share two validator-guided repairs across an export."""

import json
from time import perf_counter

from .agent_prompt import system_prompt
from .plan import require
from .readers import finite_float, unique_keys
from .schema import PlanError


def decode(raw):
    message = raw.get("message") if isinstance(raw, dict) else None
    require(
        isinstance(message, dict)
        and message.get("role") == "assistant"
        and not message.get("tool_calls"),
        "expected a tool-free assistant reply",
    )
    return json.loads(
        message["content"],
        object_pairs_hook=unique_keys,
        parse_constant=finite_float,
        parse_float=finite_float,
    )


class Questions:
    def __init__(self, model, log, prompt=None):
        self.model = model
        self.log = log
        self.prompt = system_prompt() if prompt is None else prompt
        self.repairs = 2

    def ask(self, phase, payload, schema, check=None, *, fallback=None):
        # The installed MCP dependency supplies jsonschema. Offline replay needs no AI stack.
        from jsonschema import Draft202012Validator

        data = {"phase": phase, **payload}
        while True:
            messages = [
                {"role": "system", "content": self.prompt},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
            ]
            self.log({"event": "request", "messages": messages, "format": schema})
            started = perf_counter()
            try:
                raw = self.model.reply(messages, schema)
            except Exception as exc:
                self.log(
                    {
                        "event": "model_error",
                        "error": str(exc),
                        "seconds": perf_counter() - started,
                    }
                )
                raise
            self.log(
                {"event": "reply", "raw": raw, "seconds": perf_counter() - started}
            )
            try:
                reply = decode(raw)
                error = next(Draft202012Validator(schema).iter_errors(reply), None)
                if error:
                    raise PlanError(f"{error.json_path}: {error.message}")
                if check:
                    check(reply)
                return reply
            except (
                ValueError,
                TypeError,
                KeyError,
                RecursionError,
                OverflowError,
            ) as exc:
                self.log({"event": "validation", "error": str(exc)})
                if not self.repairs:
                    if fallback is not None:
                        self.log(
                            {"event": "declined", "phase": phase, "reason": str(exc)}
                        )
                        return fallback
                    raise PlanError(
                        f"no checked answer after repair budget: {exc}"
                    ) from exc
                self.repairs -= 1
                previous = raw.get("message") if isinstance(raw, dict) else raw
                if isinstance(previous, dict) and "thinking" in previous:
                    previous = {k: v for k, v in previous.items() if k != "thinking"}
                data = {
                    **data,
                    "previous_reply": previous,
                    "validator": {"error": str(exc)},
                }
