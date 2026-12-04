"""Exercise the same JSON writer and HTTP encoder used during a measurement."""

import json

import httpx
import ollama
import pytest

from onboarding.agent import propose
from onboarding.agent_runs import append_event
from onboarding.converter import validate_plan
from onboarding.local_model import LocalModel
from test_onboarding_agent import KIND, Scripted, answer, decision


def test_all_pivot_groups_rejected_journals_sorted_rows_and_resumes(tmp_path):
    rows = [
        {"batch": group, "attr": tag, "day": f"{day}/03/2025", "memo": "misc"}
        for day, (group, tag) in enumerate(
            [("X", "a"), ("Y", "b"), ("Y", "b"), ("X", "a")], 13
        )
    ]
    physical = {
        "batch": decision("machine"),
        "attr": decision("task"),
        "day": decision("due_date"),
        "memo": decision(None),
    }
    pivot = {"pivot": {"group_by": ["batch"], "key": "attr", "value": "day"}}
    journal = tmp_path / "case.jsonl"
    model = Scripted(
        *map(answer, [{"kind": "schedule"}, physical, pivot, {"choice": "1"}])
    )
    plan = propose({"events": rows}, model, lambda e: append_event(journal, e))
    events = [json.loads(line) for line in journal.read_text().splitlines()]
    assert [
        json.loads(e["messages"][1]["content"])["phase"]
        for e in events
        if e["event"] == "request"
    ] == ["kind", "mapping", "pivot", "value"]
    failure = next(e for e in events if e.get("error") == "pivot produced no groups")
    assert failure["failures"] == [
        [[["events", 1], ["events", 4]], "duplicate pivot key 'a'"],
        [[["events", 2], ["events", 3]], "duplicate pivot key 'b'"],
    ]
    assert not plan["records"][0].get("steps")
    matches = plan["records"][0]["matches"]
    assert {m["source"] for m in matches if m["confidence"] == "unsure"} == {
        "batch",
        "attr",
        "day",
    }
    assert next(m for m in matches if m["source"] == "memo")["confidence"] == "no match"
    assert next(m for m in plan["records"][0]["matches"] if m["source"] == "day")[
        "steps"
    ] == [{"op": "read_date", "format": "dmy"}]


@pytest.mark.parametrize("operation", ["join_tables", "rows_to_columns"])
def test_layout_validator_failures_can_be_journaled(operation, tmp_path):
    tables = {
        "jobs": [{"key": None}, {"key": "X"}],
        "lookup": [{"ref": None, "info": 1}],
    }
    if operation == "join_tables":
        step = {
            "op": operation,
            "table": "lookup",
            "left": "key",
            "right": "ref",
            "fields": {"info": "note"},
        }
        expected = [["lookup", 1], ["jobs", 1], ["jobs", 2]]
    else:
        step = {
            "op": operation,
            "group_by": ["key"],
            "key": "label",
            "value": "val",
            "columns": {"a": "first"},
        }
        expected = [["jobs", 1]]
    plan = {
        "approved": False,
        "records": [
            {"table": "jobs", "kind": "machine", "matches": [], "steps": [step]}
        ],
    }
    if operation == "rows_to_columns":
        for row in tables["jobs"]:
            row.update(label="a", val=1)
    journal = tmp_path / "case.jsonl"
    append_event(journal, {"event": "validation", **validate_plan(tables, plan)})
    failures = json.loads(journal.read_text())["failures"]
    assert [f["source_ref"] for f in failures] == [[ref] for ref in expected]
    assert all(f["reason"] for f in failures)


def test_every_question_and_repair_goes_through_http_json_and_journal(
    monkeypatch, tmp_path
):
    tables = {
        "entries": [
            {"asset": asset, "attribute": attr, "datum": value}
            for asset, task, due in (
                ("A", "Oil", "15/07/2026"),
                ("B", "Wax", "18/07/2026"),
            )
            for attr, value in (("action", task), ("date", due))
        ],
        "owners": [
            {"code": "A", "cadence": "weekly"},
            {"code": "B", "cadence": "monthly"},
        ],
    }
    script = [
        ("kind", {"kind": "invalid"}),
        ("kind", {"kind": "schedule"}),
        (
            "mapping",
            {
                "asset": decision("machine"),
                "attribute": decision(None),
                "datum": decision(None),
            },
        ),
        (
            "pivot",
            {"pivot": {"group_by": ["asset"], "key": "attribute", "value": "datum"}},
        ),
        ("mapping", {"action": decision("task"), "date": decision("due_date")}),
        ("kind", KIND),
        ("mapping", {"code": decision("id"), "cadence": decision("name")}),
        ("join", {"join": {"fields": ["cadence"], "lookup_only": True}}),
        ("mapping", {"cadence": decision("interval")}),
        ("value", {"choice": "1"}),
    ]
    requests = []

    def capture(request):
        body = json.loads(request.content)
        phase, reply = script[len(requests)]
        assert json.loads(body["messages"][1]["content"])["phase"] == phase
        requests.append(body)
        return httpx.Response(200, json=answer(reply))

    original = ollama.Client
    monkeypatch.setattr(
        ollama,
        "Client",
        lambda **kw: original(**kw, transport=httpx.MockTransport(capture)),
    )
    journal = tmp_path / "case.jsonl"
    plan = propose(tables, LocalModel(), lambda e: append_event(journal, e))
    events = [json.loads(line) for line in journal.read_text().splitlines()]
    logged = [e for e in events if e["event"] == "request"]
    assert len(logged) == len(requests) == len(script)
    for event, body in zip(logged, requests, strict=True):
        assert (
            event["messages"] == body["messages"] and event["format"] == body["format"]
        )
    assert json.loads(requests[1]["messages"][1]["content"])["validator"]["error"]
    (recipe,) = plan["records"]
    assert [s["op"] for s in recipe["steps"]] == ["rows_to_columns", "join_tables"]
    assert events[-1]["event"] == "validation" and not events[-1]["failures"]
