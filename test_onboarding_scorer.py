import pytest

from onboarding.scorer import score


def test_wrong_flagged_and_missing_are_distinct():
    key = {
        "fields": {
            "T": {
                "id": {"machine.id": []},
                "day": {"work.opened": [{"op": "read_date", "format": "dmy"}]},
                "notes": {"extra": []},
                "name": {"machine.name": []},
            }
        },
        "critical_fields": [["T", "id"], ["T", "day"]],
        "needs_review": [],
        "expected_records": [],
    }
    prediction = {
        "fields": {
            "T": {
                "id": {"uses": {"machine.id": []}, "flagged": False},
                "day": {
                    "uses": {"work.opened": [{"op": "read_date", "format": "mdy"}]},
                    "flagged": False,
                },
                "notes": {"uses": {"machine.id": []}, "flagged": True},
            }
        }
    }
    result = score(key, prediction)
    assert result["counts"] == {
        "source": 4,
        "correct": 1,
        "unflagged_wrong": 1,
        "flagged": 1,
        "missing": 1,
    }
    assert result["unflagged_critical"] == [["T", "day"]]
    assert result["accuracy"] == result["flagged_share"] == 0.25
    assert result["field_coverage"] == 0.75
    assert result["records_exact"] is None


def test_false_critical_assignment_and_required_review():
    key = {
        "fields": {"t": {"notes": {"extra": []}, "id": {"machine.id": []}}},
        "critical_fields": [["t", "id"]],
        "needs_review": [["t", "id"]],
        "expected_records": [],
    }
    fields = {
        "t": {
            k: {"uses": {"machine.id": []}, "flagged": False} for k in ("id", "notes")
        }
    }
    result = score(key, {"fields": fields, "records": []})
    assert result["unflagged_critical"] == [["t", "id"], ["t", "notes"]]
    assert result["counts"]["unflagged_wrong"] == 2
    fields["t"]["new"] = {"flagged": True}
    with pytest.raises(ValueError, match="unknown source"):
        score(key, {"fields": fields})


def test_records_compared_without_python_boolean_coercion():
    key = {
        "fields": {"x": {"a": {"extra": []}}},
        "critical_fields": [],
        "needs_review": [],
        "expected_records": [{"x": 1}],
    }
    guess = {
        "fields": {"x": {"a": {"uses": {"extra": []}, "flagged": False}}},
        "records": [{"x": True}],
    }
    assert score(key, guess)["records_exact"] is False
    guess["records"] = [{"x": 1}]
    assert score(key, guess)["records_exact"] is True


def test_unexpressible_case_does_not_get_credit_for_empty_conversion():
    key = {
        "fields": {"x": {"a": {"report": []}}},
        "critical_fields": [],
        "needs_review": [],
        "plan": None,
        "expected_records": [],
    }
    assert score(key, {"fields": {}, "records": []})["records_exact"] is None
    assert (
        score(key, {"fields": {}, "records": [{"made_up": 1}]})["records_exact"]
        is False
    )


def test_scorer_cli_grades_a_saved_proposal(tmp_path):
    import json
    import subprocess
    import sys

    key = {
        "fields": {"x": {"a": {"extra": []}}},
        "critical_fields": [],
        "needs_review": [],
        "expected_records": [],
    }
    (tmp_path / "key.json").write_text(json.dumps(key))
    (tmp_path / "guess.json").write_text('{"fields":{"x":{"a":{"flagged":true}}}}')
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.eval_onboarding",
            str(tmp_path / "key.json"),
            str(tmp_path / "guess.json"),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(run.stdout)["counts"] == {
        "source": 1,
        "correct": 0,
        "flagged": 1,
        "missing": 0,
        "unflagged_wrong": 0,
    }


def test_only_the_changed_use_can_make_a_multi_target_field_critically_wrong():
    key = {
        "fields": {"t": {"label": {"machine.id": [], "machine.name": []}}},
        "critical_fields": [["t", "label"]],
        "needs_review": [],
        "expected_records": [],
    }
    guess = {"fields": {"t": {"label": {"flagged": False, "uses": {"machine.id": []}}}}}
    result = score(key, guess)
    assert result["counts"]["unflagged_wrong"] == 1
    assert result["unflagged_critical"] == []


def test_omitting_a_unit_conversion_is_a_critical_error():
    key = {
        "fields": {
            "t": {
                "duration": {
                    "part.lead_time": [{"op": "convert_unit", "from": "min", "to": "h"}]
                }
            }
        },
        "critical_fields": [],
        "needs_review": [],
        "expected_records": [],
    }
    guess = {
        "fields": {
            "t": {"duration": {"flagged": False, "uses": {"part.lead_time": []}}}
        }
    }
    assert score(key, guess)["unflagged_critical"] == [["t", "duration"]]
