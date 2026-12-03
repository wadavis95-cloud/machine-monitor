import copy
import json

import httpx
import ollama
import pytest
from jsonschema import Draft202012Validator

from onboarding.agent import propose
from onboarding.local_model import LocalModel
from onboarding.plan_format import plan_format
from onboarding.schema import PlanError
from test_onboarding_agent import Scripted, answer, draft, match


def validator(columns):
    schema = plan_format(columns)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def test_direct_recipe_binds_each_column_kind_and_target():
    v = validator({"inventory": ["code", "title"]})
    good = draft()
    assert v.is_valid(good)
    for key, invalid in (
        ("target", "stock"),
        ("source", "id"),
        ("steps", [{"op": "join_tables"}]),
        ("confidence", "maybe"),
        ("approved", True),
    ):
        plan = copy.deepcopy(good)
        plan["records"][0]["matches"][0][key] = invalid
        assert not v.is_valid(plan), (key, invalid)
    for key, value in (
        ("table", "other"),
        ("kind", "inventory"),
        ("steps", [{"op": "convert_unit", "from": "s", "to": "min"}]),
    ):
        plan = copy.deepcopy(good)
        plan["records"][0][key] = value
        assert not v.is_valid(plan)
    for matches in (
        good["records"][0]["matches"][:1],
        [match("code", "id"), match("code", "name")],
    ):
        plan = copy.deepcopy(good)
        plan["records"][0]["matches"] = matches
        assert not v.is_valid(plan)


def test_compound_and_layout_recipes_keep_real_operands_and_lookup_scope():
    cols = {"inventory": ["code", "title"], "labels": ["label", "ref"]}
    v = validator(cols)
    combined = draft()
    combined["records"][0]["matches"] = [match(["code", "title"], "name")]
    assert not v.is_valid(combined)
    combined["records"][0]["matches"][0]["steps"] = [
        {"op": "split_combine", "separator": " "}
    ]
    assert v.is_valid(combined)
    plan = draft()
    lookup = {
        "op": "join_tables",
        "table": "labels",
        "left": "code",
        "right": "ref",
        "fields": {"label": "derived_1"},
    }
    plan["records"][0]["steps"] = [lookup]
    plan["records"][0]["matches"].append(match("derived_1", "location"))
    assert v.is_valid(plan)
    for key, value in (
        ("left", "label"),
        ("right", "title"),
        ("fields", {"title": "derived_1"}),
        ("table", "absent"),
    ):
        wrong = copy.deepcopy(plan)
        wrong["records"][0]["steps"][0][key] = value
        assert not v.is_valid(wrong)
    pivot = {
        "op": "rows_to_columns",
        "group_by": ["code"],
        "key": "title",
        "value": "code",
        "columns": {"arbitrary": "derived_2"},
    }
    plan["records"][0]["steps"] = [pivot]
    plan["records"][0]["matches"] = [match("code", "id"), match("derived_2", "name")]
    assert v.is_valid(plan)


def test_coverage_checked_on_real_fields_even_if_transport_ignores_schema():
    plan = draft()
    del plan["records"][0]["matches"][-1]
    model = Scripted(*[answer(plan)] * 3)
    with pytest.raises(PlanError, match="missing source-field decisions.*title"):
        propose({"inventory": [{"code": 1, "title": "Spare"}]}, model, lambda e: None)
    assert len(model.requests) == 3


def test_actual_installed_ollama_client_serializes_per_call_schema(monkeypatch):
    seen = []

    def capture(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json=answer(draft()))

    original = ollama.Client
    monkeypatch.setattr(
        ollama,
        "Client",
        lambda **kw: original(**kw, transport=httpx.MockTransport(capture)),
    )
    journal = []
    assert (
        propose(
            {"inventory": [{"code": "1", "title": "Motor"}]},
            LocalModel(),
            journal.append,
        )
        == draft()
    )
    (request,) = seen
    assert (
        request["format"]
        == journal[0]["format"]
        == plan_format({"inventory": ["code", "title"]})
    )
    assert not request.get("tools")
