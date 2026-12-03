from copy import deepcopy

import pytest

from onboarding import PlanError, convert, validate_plan


def match(source, target, *steps, confidence="sure", approved=True):
    return {
        "source": source,
        "target": target,
        "steps": list(steps),
        "evidence": "Checked against the hand-written example.",
        "confidence": confidence,
        "approved": approved,
    }


def recipe(table, kind, *matches, steps=()):
    return {
        "table": table,
        "kind": kind,
        "matches": list(matches),
        "steps": list(steps),
    }


def plan(*recipes):
    return {"records": list(recipes), "approved": True}


def machines():
    return {"tags": [{"tag": "007", "title": "Pump", "bay": "N"}]}, plan(
        recipe("tags", "machine", match("tag", "id"), match("title", "name"))
    )


def test_unapproved_plan_refused():
    tables, proposal = machines()
    proposal["approved"] = False
    assert validate_plan(tables, proposal) == {
        "approved": False,
        "issues": [],
        "failures": [],
    }
    with pytest.raises(PlanError, match="plan is unapproved"):
        convert(tables, proposal)


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"confidence": "unsure"}, "unsure"),
        ({"approved": False}, "unapproved"),
        ({"confidence": "no match"}, "no match"),
    ],
)
def test_required_match_needs_confidence_and_approval(change, reason):
    tables, proposal = machines()
    proposal["records"][0]["matches"][0].update(change)
    with pytest.raises(PlanError, match=reason):
        convert(tables, proposal)
    assert validate_plan(tables, proposal)["issues"][0]["required"]


def test_missing_required_match_refused():
    tables, proposal = machines()
    proposal["records"][0]["matches"].pop()
    with pytest.raises(PlanError, match=r"machine.name: missing required match"):
        convert(tables, proposal)


@pytest.mark.parametrize(
    "change",
    [{"confidence": "unsure"}, {"approved": False}, {"confidence": "no match"}],
)
def test_optional_unknown_stays_blank_and_raw_value_is_kept(change):
    tables, proposal = machines()
    location = match("bay", "location")
    location.update(change)
    proposal["records"][0]["matches"].append(location)
    result = convert(tables, proposal)
    record = result["records"][0]
    assert record["location"] is None
    assert record["extras"] == [{"source_ref": ["tags", 1], "fields": {"bay": "N"}}]
    assert result["report"]["issues"][0]["target"] == "location"


def test_duplicate_machine_ids_require_review_across_all_recipes():
    tables, proposal = machines()
    tables["legacy"] = [{"tag": "007", "title": "Mixer"}]
    other = deepcopy(proposal["records"][0])
    other["table"] = "legacy"
    proposal["records"].append(other)
    (issue,) = validate_plan(tables, proposal)["issues"]
    assert (issue["target"], issue["confidence"]) == ("id", "unsure")
    with pytest.raises(PlanError, match="duplicate machine ID '007'"):
        convert(tables, proposal)


def test_duplicate_machine_ids_after_conversion_require_review():
    tables, proposal = machines()
    tables["tags"] = [{"tag": 7, "title": "Pump"}, {"tag": "7", "title": "Mixer"}]
    with pytest.raises(PlanError, match="duplicate machine ID"):
        convert(tables, proposal)


@pytest.mark.parametrize(
    "path,value",
    [
        (("typo",), True),
        (("records", 0, "other"), []),
        (("records", 0, "table"), "missing"),
        (("records", 0, "kind"), "robot"),
        (("records", 0, "approved"), True),
        (("records", 0, "matches", 0, "source"), "bogus"),
        (("records", 0, "matches", 0, "target"), "source_ref"),
        (("records", 0, "matches", 0, "target"), "bogus"),
        (("records", 0, "matches", 0, "approved"), "true"),
        (("records", 0, "matches", 0, "confidence"), "certain"),
        (("records", 0, "matches", 0, "steps"), [{"op": "eval", "code": "print(123)"}]),
        (
            ("records", 0, "matches", 0, "steps"),
            [{"op": "rename", "code": "print(123)"}],
        ),
        (
            ("records", 0, "matches", 0, "steps"),
            [{"op": "change_type", "to": "integer"}],
        ),
        (("records", 0, "steps"), [{"op": "inline_python"}]),
        (("approved",), 1),
    ],
)
def test_malformed_plans_rejected_before_conversion(path, value):
    tables, proposal = machines()
    obj = proposal
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    with pytest.raises(PlanError):
        validate_plan(tables, proposal)
    with pytest.raises(PlanError):
        convert(tables, proposal)


def test_rejects_duplicate_target_and_preserves_explicit_no_match():
    tables, proposal = machines()
    matches = proposal["records"][0]["matches"]
    matches.append(match("bay", None, confidence="no match"))
    assert convert(tables, proposal)["records"][0]["extras"][0]["fields"] == {
        "bay": "N"
    }
    matches.append(match("bay", "name"))
    with pytest.raises(PlanError, match="duplicate target"):
        convert(tables, proposal)


def test_review_detects_data_problems_before_a_person_approves():
    tables, proposal = machines()
    tables["tags"].append({**tables["tags"][0], "title": "Second pump"})
    proposal["approved"] = proposal["records"][0]["matches"][0]["approved"] = False
    issues = validate_plan(tables, proposal)["issues"]
    assert any("duplicate machine ID" in issue["reason"] for issue in issues)
    assert any("unapproved" in issue["reason"] for issue in issues)
