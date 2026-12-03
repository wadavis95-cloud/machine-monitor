import pytest

from onboarding.agent_fields import field_predictions
from onboarding.benchmark import ROOT, pinned_source
from onboarding.readers import load_json
from onboarding.review import inspect_matches
from onboarding.scorer import score


@pytest.mark.parametrize("case", ["stores", "tag_log"])
def test_structural_and_scalar_plans_score_against_physical_fields(case):
    # Exercise only the deterministic translator on reference data, without a predictor.
    folder = ROOT / "dev" / case
    info = load_json(ROOT / "manifest.json")[case]
    key = load_json(folder / "key.json")
    tables = pinned_source(folder, info)
    predictions = field_predictions(
        tables, key["plan"], inspect_matches(tables, key["plan"])
    )
    result = score(key, predictions, tables)
    for table, cols in key["fields"].items():
        for col in cols:
            assert result["grades"][table][col] == (
                "flagged" if [table, col] in key["needs_review"] else "correct"
            )


def test_omitted_column_is_missing_and_explicit_extra_is_graded():
    tables = {"items": [{"keep": "note", "left_out": "more"}]}
    recipe = {
        "kind": "machine",
        "table": "items",
        "matches": [
            {
                "target": None,
                "source": "keep",
                "confidence": "no match",
                "steps": [],
                "evidence": "spare",
                "approved": False,
            }
        ],
    }
    plan = {"records": [recipe], "approved": False}
    result = field_predictions(tables, plan, inspect_matches(tables, plan))
    assert result == {
        "fields": {"items": {"keep": {"uses": {"extra": []}, "flagged": False}}}
    }


def test_join_aliases_in_combine_are_traced_to_the_original_columns():
    from test_onboarding_agent import match

    tables = {"a": [{"lookup": 1, "first": "L"}], "b": [{"code": 1, "last": "R"}]}

    def proposal(alias):
        combined = match(["first", alias], "name")
        combined["steps"] = [{"op": "split_combine", "separator": " "}]
        plan = {
            "approved": False,
            "records": [
                {
                    "table": "a",
                    "kind": "machine",
                    "matches": [combined],
                    "steps": [
                        {
                            "op": "join_tables",
                            "table": "b",
                            "left": "lookup",
                            "right": "code",
                            "fields": {"last": alias},
                        }
                    ],
                }
            ],
        }
        return field_predictions(tables, plan, inspect_matches(tables, plan))

    first = proposal("imported")
    assert first == proposal("other")
    assert first["fields"]["b"]["last"]["uses"]["machine.name"][-1]["sources"] == [
        "first",
        "last",
    ]
