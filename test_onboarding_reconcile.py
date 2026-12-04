from onboarding.agent_fields import field_predictions
from onboarding.converter import convert
from onboarding.review import inspect_matches
from test_onboarding_agent import KIND, ask, decision


def test_conflicting_claims_recover_a_supported_id_and_preserve_disproved_extras():
    tables = {
        "machines": [
            {
                "machine_id": "003",
                "badge": "12",
                "name": "Mixer",
                "fee": "12",
                "bill": 8,
            }
        ]
    }
    suggestions = {
        k: decision(v)
        for k, v in {
            "machine_id": "id",
            "badge": "id",
            "name": "name",
            "fee": "usage_counters",
            "bill": "usage_counters",
        }.items()
    }
    (recipe,), calls, journal = ask(tables, KIND, suggestions)
    assert [c["phase"] for c in calls] == ["kind", "mapping"]
    assert journal[-1]["stage"] == "independent field check"
    matches = {m["source"]: m for m in recipe["matches"]}
    assert (matches["machine_id"]["target"], matches["machine_id"]["confidence"]) == (
        "id",
        "sure",
    )
    assert matches["badge"]["confidence"] == "unsure"
    assert all(
        matches[x]["confidence"] == "no match" and matches[x]["target"] is None
        for x in ("fee", "bill")
    )
    assert all(not m["approved"] for m in matches.values())
    for m in matches.values():
        m["approved"] = True
    result = convert(tables, {"approved": True, "records": [recipe]})
    assert result["records"][0]["id"] == "003"
    assert result["report"]["fields"]["source"] == 5


def test_confident_direct_claims_on_contradicted_rows_need_independent_evidence():
    tables = {
        "observations": [
            {"a": "m", "b": "flow", "c": v, "d": "2025-09-04"} for v in (2, 5, 7, "bad")
        ]
    }
    suggestion = {
        k: decision(v)
        for k, v in zip(
            "abcd", ["machine", "measurement", "value", "time"], strict=True
        )
    }
    kinds = {"kind": "reading"}
    (recipe,), calls, _ = ask(tables, kinds, suggestion, suggestion)
    assert calls[-1]["validator"]["failures"]
    assert all(m["confidence"] == "unsure" for m in recipe["matches"])
    assert all(not m["approved"] for m in recipe["matches"])


def test_incomplete_join_restores_physical_lookup_and_leaves_independent_table_alone():
    tables = {
        "jobs": [{"asset": "x", "key": 1}, {"asset": "y", "key": 1}],
        "lookup": [{"ref": 1, "text": "Pipe"}, {"ref": 2, "text": "Valve"}],
        "untouched": [{"z": "001", "label": "Lathe"}],
    }
    root = {"asset": decision("id"), "key": decision(None)}
    lookup = {"ref": decision("id"), "text": decision("name")}
    intact = {"z": decision("id"), "label": decision("name")}
    recipes, _, _ = ask(
        tables,
        KIND,
        root,
        KIND,
        lookup,
        KIND,
        intact,
        {"join": {"fields": ["text"], "lookup_only": True}},
        {"text": decision("location")},
    )
    by_table = {r["table"]: r for r in recipes}
    assert set(by_table) == set(tables)
    assert all(not r.get("steps") for r in recipes)
    assert all(m["confidence"] == "sure" for m in by_table["untouched"]["matches"])
    plan = {"approved": False, "records": recipes}
    physical = field_predictions(tables, plan, inspect_matches(tables, plan))["fields"]
    assert all(set(physical[t]) == set(rows[0]) for t, rows in tables.items())
    assert physical["lookup"]["text"]["flagged"]


def test_recovered_targets_must_pass_types_and_id_checks_on_all_rows():
    tables = {
        "machines": [
            {
                "machine_id": ident,
                "alias": str(i),
                "parent": owner,
                "alternate": str(i),
                "name": "Press",
            }
            for i, (ident, owner) in enumerate(
                [("01", "a"), ("02", "b"), ("03", "c"), ("01", ["nested"])]
            )
        ]
    }
    claims = {
        k: decision(v)
        for k, v in {
            "machine_id": "id",
            "alias": "id",
            "parent": "parent",
            "alternate": "parent",
            "name": "name",
        }.items()
    }
    (recipe,), _, journal = ask(tables, KIND, claims, {"pivot": None})
    by_source = {m["source"]: m for m in recipe["matches"]}
    assert by_source["name"]["confidence"] == "sure"
    assert by_source["machine_id"]["confidence"] == "unsure"
    assert any(
        "duplicate machine ID" in issue["reason"] for issue in journal[-1]["issues"]
    )
    assert by_source["parent"]["confidence"] == "unsure"


def test_direct_type_check_reads_past_the_profile_samples():
    from onboarding.agent_reconcile import fits_directly

    rows = [{"amount": value} for value in ("10", "20", "30", "not numeric")]
    assert fits_directly(rows[:3], "amount", "part", "cost")
    assert not fits_directly(rows, "amount", "part", "cost")
    assert not fits_directly([{"amount": None}], "amount", "part", "cost")
