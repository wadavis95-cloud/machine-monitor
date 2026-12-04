import json
from copy import deepcopy

import pytest

from onboarding import benchmark as bench
from onboarding import verification
from onboarding.metrics import groups, metrics
from onboarding.readers import load_json


def write(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def export(tmp_path):
    folder = tmp_path / "dev" / "example"
    folder.mkdir(parents=True)
    source = folder / "machines.json"
    write(source, [{"id": "001", "name": "Mixer"}])
    recipe = {
        "kind": "machine",
        "table": "machines",
        "matches": [
            {
                "source": name,
                "target": name,
                "approved": True,
                "confidence": "sure",
                "steps": [],
                "evidence": "Checked inventory.",
            }
            for name in ("id", "name")
        ],
    }
    write(
        folder / "key.json",
        {
            "plan": {"approved": True, "records": [recipe]},
            "fields": {
                "machines": {"id": {"machine.id": []}, "name": {"machine.name": []}}
            },
            "critical_fields": [["machines", "id"]],
            "needs_review": [],
            "expected_records": [
                {
                    "kind": "machine",
                    "id": "001",
                    "name": "Mixer",
                    "parent": None,
                    "location": None,
                    "usage_counters": None,
                    "extras": [],
                    "source_ref": [["machines", 1]],
                }
            ],
            "expected_rejections": [],
        },
    )
    write(
        tmp_path / "manifest.json",
        {
            "example": {
                "source": source.name,
                "origin": "made-up",
                "sha256": {source.name: bench.sha256(source)},
            }
        },
    )
    return tmp_path


def test_verify_loads_saved_plans_and_rerun_preserves_original(export, monkeypatch):
    first = bench.benchmark("run", export)
    file = export / bench.RESULT
    original = file.read_bytes()
    assert first["cases"]["example"]["metrics"]["accuracy"] == 1
    assert bench.benchmark("run", export) == first

    def forbidden(*args):
        pytest.fail("verify must not call the matcher")

    monkeypatch.setattr(bench, "propose", forbidden)
    assert bench.benchmark("verify", export) == first
    assert file.read_bytes() == original


def test_verify_refuses_changed_source_bytes(export):
    bench.benchmark("run", export)
    source = export / "dev/example/machines.json"
    source.write_text(source.read_text() + "\n")
    with pytest.raises(ValueError, match="source checksum mismatch"):
        bench.benchmark("verify", export)


@pytest.mark.parametrize(
    ("path", "message"),
    [
        (("cases", "example", "score", "accuracy"), "example saved results"),
        (("groups", "overall", "flagged_share"), "saved group scores"),
        (("cases", "example", "key_sha256"), "example saved results"),
    ],
)
def test_verify_regrades_stored_results(export, path, message):
    saved = bench.benchmark("run", export)
    obj = saved
    for name in path[:-1]:
        obj = obj[name]
    obj[path[-1]] = "tampered"
    write(export / bench.RESULT, saved)
    with pytest.raises(ValueError, match=message):
        bench.benchmark("verify", export)


@pytest.mark.parametrize(
    ("group", "label"),
    [("fields", "fields counts"), ("rows", "row counts"), ("cells", "cells counts")],
)
def test_verifier_checks_counts_against_physical_input(
    export, monkeypatch, group, label
):
    folder = export / "dev/example"
    key = load_json(folder / "key.json")
    tables = {"machines": load_json(folder / "machines.json")}
    output = verification.convert(tables, key["plan"])
    counts = output["report"][group]
    counts["source"] += 1
    counts[next(n for n in counts if n != "source")] += 1
    monkeypatch.setattr(verification, "convert", lambda *args: output)
    with pytest.raises(ValueError, match=label):
        verification.verify_reference(tables, key)


def test_verify_rejects_difference_only_on_second_conversion(export, monkeypatch):
    folder = export / "dev/example"
    key = load_json(folder / "key.json")
    tables = {"machines": load_json(folder / "machines.json")}
    first = verification.convert(tables, key["plan"])
    second = deepcopy(first)
    second["report"]["issues"].append({"reason": "unstable"})
    outputs = iter([first, second])
    monkeypatch.setattr(verification, "convert", lambda *args: next(outputs))
    with pytest.raises(ValueError, match="repeat conversion"):
        verification.verify_reference(tables, key)


def test_pass_marks_weight_fields_and_separate_origins():
    def example(origin, correct, flagged, critical, exact):
        return {
            "origin": origin,
            "score": {
                "review": {
                    "to_check": flagged,
                    "right_but_flagged": 0,
                    "caught": flagged,
                    "slipped": critical,
                    "critical_slips": critical,
                },
                "counts": {
                    "source": correct + flagged + critical,
                    "correct": correct,
                    "flagged": flagged,
                    "missing": 0,
                },
                "unflagged_critical": [1] * critical,
                "mapped_fields": {
                    "expected": correct + flagged + critical,
                    "proposed": correct + critical,
                    "correct": correct,
                },
            },
            "reference": {"records_exact": exact},
        }

    a = example("real", 4, 1, 0, True)
    b = example("made-up", 0, 0, 1, None)
    totals = groups({"a": a, "b": b})
    assert totals["real"] == metrics([a])
    assert totals["real"]["marks"]["accuracy_at_least_80pct"]
    assert totals["made-up"]["marks"]["correct_plan_exact"] is None
    assert totals["overall"]["accuracy"] == 4 / 6
    assert totals["overall"]["mapped_fields"] == {
        "correct": 4,
        "expected": 6,
        "proposed": 5,
        "recall": 4 / 6,
        "precision": 4 / 5,
    }
    assert totals["overall"]["flagged_share"] == 1 / 6
    assert totals["overall"]["review"] == {
        "to_check": 1,
        "right_but_flagged": 0,
        "caught": 1,
        "slipped": 1,
        "critical_slips": 1,
    }
    assert totals["overall"]["marks"] == {
        "accuracy_at_least_80pct": False,
        "zero_unflagged_critical": False,
        "all_fields_accounted": True,
        "correct_plan_exact": True,
    }


@pytest.mark.parametrize(
    ("field", "message"),
    [
        ("expected_records", "reference records"),
        ("expected_rejections", "reference rejections"),
    ],
)
def test_verify_checks_reference_against_key(export, field, message):
    folder = export / "dev/example"
    key = load_json(folder / "key.json")
    key[field].append({"unexpected": True})
    with pytest.raises(ValueError, match=message):
        verification.verify_reference(
            {"machines": load_json(folder / "machines.json")}, key
        )


def test_both_methods_replay_without_predictors_and_preserve_files(export, monkeypatch):
    bench.benchmark("run", export)
    first = bench.compare_methods("run", export)
    original = {
        name: (export / path).read_bytes() for name, path in bench.RESULT_FILES.items()
    }
    assert bench.compare_methods("run", export) == first

    def forbidden(*args):
        pytest.fail("verification called a predictor")

    monkeypatch.setattr(bench, "propose", forbidden)
    monkeypatch.setattr(bench.name_parts, "propose", forbidden)
    exact, parts = bench.compare_methods("verify", export)
    assert [exact["method"], parts["method"]] == ["exact names", "name parts"]
    assert parts["exact_names_supplement"]["datasets"]["example"]["recall"] == 1
    assert parts["groups"]["overall"]["mapped_fields"]["precision"] == 1
    assert all(
        (export / path).read_bytes() == original[name]
        for name, path in bench.RESULT_FILES.items()
    )


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        (
            ("cases", "example", "metrics", "mapped_fields", "precision"),
            "saved results",
        ),
        (("groups", "made-up", "mapped_fields", "recall"), "saved group scores"),
        (("groups", "made-up", "review", "caught"), "saved group scores"),
        (("cases", "example", "metrics", "review", "slipped"), "saved results"),
        (
            ("exact_names_supplement", "datasets", "example", "precision"),
            "exact names mapped metrics",
        ),
        (
            ("exact_names_supplement", "groups", "overall", "recall"),
            "exact names mapped metrics",
        ),
    ],
)
def test_verify_rejects_altered_mapped_metrics(export, address, reason):
    bench.benchmark("run", export)
    _, measurement = bench.compare_methods("run", export)
    obj = measurement
    for key in address[:-1]:
        obj = obj[key]
    obj[address[-1]] = 0.875
    write(export / bench.RESULT_FILES["name parts"], measurement)
    with pytest.raises(ValueError, match=reason):
        bench.compare_methods("verify", export)
