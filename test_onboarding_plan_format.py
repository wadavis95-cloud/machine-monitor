import json

import httpx
import ollama
import pytest
from jsonschema import Draft202012Validator

from onboarding.agent import propose
from onboarding.local_model import LocalModel
from onboarding.plan_format import mapping_form
from test_onboarding_agent import KIND, MAPPING, TABLE, answer, ask, decision


def test_mapping_form_only_accepts_complete_kind_specific_decisions():
    schema = mapping_form("machine", TABLE["inventory"][0])
    Draft202012Validator.check_schema(schema)
    validate = Draft202012Validator(schema).is_valid
    assert validate(MAPPING)
    for wrong in (
        {"code": decision("id")},
        {**MAPPING, "steps": []},
        {**MAPPING, "code": decision("cost")},
        {**MAPPING, "title": {**decision("name"), "approved": True}},
    ):
        assert not validate(wrong)


def test_installed_ollama_client_sends_small_phase_specific_schemas(monkeypatch):
    seen = []
    replies = iter([KIND, MAPPING])

    def capture(request):
        assert request.url.host == "127.0.0.1" and request.url.port == 11434
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=answer(next(replies)) | {"eval_count": 17})

    original = ollama.Client
    monkeypatch.setattr(
        ollama,
        "Client",
        lambda **kw: original(**kw, transport=httpx.MockTransport(capture)),
    )
    journal = []
    plan = propose(TABLE, LocalModel(), journal.append)
    assert plan["records"][0]["kind"] == "machine"
    assert [r["format"] for r in seen] == [
        e["format"] for e in journal if e["event"] == "request"
    ]
    assert all(e["raw"]["eval_count"] == 17 for e in journal if e["event"] == "reply")
    assert list(seen[0]["format"]["properties"]) == ["kind"]
    assert seen[1]["format"] == mapping_form("machine", MAPPING)
    assert all(not r.get("tools") and r["model"] == "qwen3:8b" for r in seen)


def test_link_question_only_for_profile_link_after_table_questions():
    tables = {
        "assets": [
            {"asset": "a", "foreign": "1"},
            {"asset": "b", "foreign": "2"},
            {"asset": "c", "foreign": "2"},
        ],
        "reference": [{"key": "1", "asset": "Left"}, {"key": "2", "asset": "Right"}],
    }
    mapping = {"asset": decision("id"), "foreign": decision(None)}
    lookup = {"key": decision("id"), "asset": decision("name")}
    (recipe,), calls, _ = ask(
        tables,
        KIND,
        mapping,
        KIND,
        lookup,
        {"join": {"fields": ["asset"], "lookup_only": True}},
        {"asset_2": decision("name")},
    )
    assert [c["phase"] for c in calls] == [
        "kind",
        "mapping",
        "kind",
        "mapping",
        "join",
        "mapping",
    ]
    assert calls[0]["profile"]["fields"]["asset"]["samples"] == ["a", "b", "c"]
    assert "Left" not in str(calls[:2])
    step = recipe["steps"][0]
    assert step == {
        "op": "join_tables",
        "table": "reference",
        "left": "foreign",
        "right": "key",
        "fields": {"asset": "asset_2"},
    }
    from onboarding.converter import convert

    for m in recipe["matches"]:
        m["approved"] = True
    result = convert(tables, {"approved": True, "records": [recipe]})
    assert [r["name"] for r in result["records"]] == ["Left", "Right", "Right"]


def test_unlinked_tables_do_not_prompt_for_a_join():
    tables = {"a": [{"code": "1", "title": "A"}], "b": [{"code": "2", "title": "B"}]}
    records, calls, _ = ask(tables, KIND, MAPPING, KIND, MAPPING)
    assert len(records) == 2 and all(c["phase"] != "join" for c in calls)


def test_pivot_choice_and_derived_column_mapping_are_separate():
    rows = [
        {"batch": g, "attr": a, "datum": v}
        for g, n in (("1", "Red"), ("2", "Blue"))
        for a, v in (("label", n), ("place", "North"))
    ]
    tables = {"events": rows}
    physical = {
        "batch": decision("id"),
        "attr": decision(None),
        "datum": decision(None),
    }
    layout = {"pivot": {"group_by": ["batch"], "key": "attr", "value": "datum"}}
    (recipe,), calls, _ = ask(
        tables,
        KIND,
        physical,
        layout,
        {"label": decision("name"), "place": decision("location")},
    )
    assert [c["phase"] for c in calls] == ["kind", "mapping", "pivot", "mapping"]
    assert calls[-1]["fields"]["label"]["samples"] == ["Red", "Blue"]
    assert recipe["steps"][0]["columns"] == {"label": "label", "place": "place"}
    from onboarding.converter import convert

    for m in recipe["matches"]:
        m["approved"] = True
    result = convert(tables, {"records": [recipe], "approved": True})
    assert [(r["id"], r["name"]) for r in result["records"]] == [
        ("1", "Red"),
        ("2", "Blue"),
    ]


@pytest.mark.parametrize(
    "day, value_replies, expected",
    [
        ("2026-05-15", [], []),
        ("15/05/2026", [{"choice": "1"}], [{"op": "read_date", "format": "dmy"}]),
        ("15/05/2026", [{"choice": None}, {"when": decision("due_date")}], []),
    ],
)
def test_value_question_requires_profile_reason_and_allows_no_step(
    day, value_replies, expected
):
    tables = {"events": [{"who": "a", "task": "inspect", "when": day}]}
    proposed = {
        "who": decision("machine"),
        "task": decision("task"),
        "when": decision("due_date"),
    }
    (recipe,), calls, _ = ask(tables, {"kind": "schedule"}, proposed, *value_replies)
    assert (
        next(m for m in recipe["matches"] if m["source"] == "when")["steps"] == expected
    )
    assert ("value" in [c["phase"] for c in calls]) == ("/" in day)


def test_invalid_optional_shape_uses_shared_repairs_then_keeps_direct_plan():
    rows = [
        {"batch": g, "attr": a, "datum": v}
        for g, v in (("1", "Red"), ("2", "Blue"))
        for a in ("label", "place")
    ]
    physical = {
        "batch": decision(None),
        "attr": decision("name"),
        "datum": decision(None),
    }
    bad = {"pivot": {"key": "attr", "group_by": ["attr"], "value": "datum"}}
    (recipe,), calls, journal = ask({"events": rows}, KIND, physical, bad, bad, bad)
    assert not recipe.get("steps") and recipe["matches"][0]["target"] == "name"
    assert [c["phase"] for c in calls] == ["kind", "mapping", "pivot", "pivot", "pivot"]
    assert calls[-1]["validator"]["error"] == "pivot inputs must be distinct"
    assert {m["source"] for m in recipe["matches"] if m["confidence"] == "unsure"} == {
        "attr"
    }
    assert any(e["event"] == "declined" and e["phase"] == "pivot" for e in journal)


def test_units_must_be_observed_before_an_operation_is_offered():
    tables = {"objects": [{"key": "a", "caption": "bolt", "distance_mm": 20}]}
    proposed = {
        "key": decision("id"),
        "caption": decision("name"),
        "distance_mm": decision("stock"),
    }
    (recipe,), calls, _ = ask(tables, {"kind": "part"}, proposed, {"choice": "1"})
    step = next(m for m in recipe["matches"] if m["target"] == "stock")["steps"][0]
    assert step == {"op": "convert_unit", "from": "mm", "to": "cm"}
    assert {s["to"] for s in calls[-1]["operations"].values()} == {"cm", "m"}
    tables["objects"][0]["distance"] = tables["objects"][0].pop("distance_mm")
    proposed["distance"] = proposed.pop("distance_mm")
    _, calls, _ = ask(tables, {"kind": "part"}, proposed)
    assert [c["phase"] for c in calls] == ["kind", "mapping"]


def test_lookup_only_needs_a_usable_import_before_dropping_its_record():
    tables = {
        "entries": [
            {"id": "e", "title": "Fan", "ref": 1},
            {"id": "f", "title": "Pump", "ref": 2},
        ],
        "lookup": [{"key": 1, "title": "North"}, {"key": 2, "title": "South"}],
    }
    # The second directional link is declined. Neither lookup owns the other table.
    entries = {"id": decision("id"), "title": decision("name"), "ref": decision(None)}
    labels = {"key": decision("id"), "title": decision("name")}
    recipes, _, journal = ask(
        tables,
        KIND,
        entries,
        KIND,
        labels,
        {"join": {"fields": ["title"], "lookup_only": True}},
        {"title_2": decision(None)},
        {"join": None},
    )
    assert [r["table"] for r in recipes] == ["entries", "lookup"]
    assert all(not r.get("steps") for r in recipes)
    assert {
        (r["table"], m["source"])
        for r in recipes
        for m in r["matches"]
        if m["confidence"] == "unsure"
    } == {("entries", "ref"), ("lookup", "key"), ("lookup", "title")}
    assert any(e["event"] == "declined" and e["phase"] == "join" for e in journal)
