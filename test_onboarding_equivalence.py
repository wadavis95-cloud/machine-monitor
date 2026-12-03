import json
import subprocess
import sys

import pytest

from onboarding.scorer import score


def decision(target, reference, proposal, values, *, field="raw"):
    key = {
        "fields": {"t": {field: {target: reference}}},
        "critical_fields": [],
        "needs_review": [],
        "expected_records": [],
    }
    prediction = {
        "fields": {"t": {field: {"uses": {target: proposal}, "flagged": False}}}
    }
    return score(key, prediction, {"t": [{field: value} for value in values]})


def cast(to):
    return {"op": "change_type", "to": to}


def book(**codes):
    return {"op": "translate_code", "codes": codes}


def test_rename_and_normal_target_typing_are_equivalent():
    result = decision("machine.id", [], [{"op": "rename"}, cast("text")], ["0007", 8])
    assert result["counts"]["correct"] == 1
    assert result["unflagged_critical"] == []


def test_explicit_text_coercion_must_not_rescue_an_invalid_text_value():
    result = decision("machine.name", [], [cast("text")], ["Pump", 7])
    assert result["counts"]["unflagged_wrong"] == 1


def test_codebooks_ignore_unseen_codes_but_check_every_observed_row():
    truth = [book(C="closed", O="open")]
    equivalent = [book(C="closed", O="open", H="held")]
    assert (
        decision("work.status", truth, equivalent, ["C", "O"])["counts"]["correct"] == 1
    )
    wrong = [book(C="closed", O="closed", H="held")]
    result = decision("work.status", truth, wrong, ["C"] * 49 + ["O"])
    assert result["unflagged_critical"] == [["t", "raw"]]


def test_order_is_equivalent_only_if_it_preserves_all_results():
    lookup = book(**{"001": "7", "1": "9"})
    before = [cast("integer"), lookup]
    after = [lookup, cast("integer")]
    assert decision("part.stock", before, after, ["1", "1"])["counts"]["correct"] == 1
    assert (
        decision("part.stock", before, after, ["1", "001"])["counts"]["unflagged_wrong"]
        == 1
    )


def test_codes_are_compared_after_preceding_transformations():
    truth = [cast("integer"), book(**{"1": "open", "2": "closed"})]
    wrong = [cast("integer"), book(**{"1": "open", "2": "open"})]
    assert decision("work.status", truth, wrong, ["001", "002"])[
        "unflagged_critical"
    ] == [["t", "raw"]]


def test_equivalent_units_and_wrong_units_even_at_zero():
    def units(old, new):
        return [{"op": "convert_unit", "from": old, "to": new}]

    for target in ("part.stock", "part.unit"):
        result = decision(
            target,
            units("cm", "m"),
            units("centimetres", "meters"),
            [0, 125],
            field="length_cm",
        )
        assert result["counts"]["correct"] == 1
        result = decision(
            target, units("cm", "m"), units("cm", "mm"), [0], field="length_cm"
        )
        assert result["unflagged_critical"] == [["t", "length_cm"]]


@pytest.mark.parametrize("date", ["02/03/2026", "02/02/2026"])
def test_day_month_swaps_remain_critical(date):
    ref = [{"op": "read_date", "format": "dmy"}]
    guess = [{"op": "read_date", "format": "mdy"}]
    assert decision("work.opened", ref, guess, [date])["unflagged_critical"] == [
        ["t", "raw"]
    ]


def test_wrong_machine_identifier_is_rejected():
    result = decision(
        "machine.id", [], [book(**{"007": "7", "009": "009"})], ["009", "007"]
    )
    assert result["unflagged_critical"] == [["t", "raw"]]


def test_cli_uses_raw_export_for_codebook_equivalence(tmp_path):
    table = tmp_path / "t.json"
    table.write_text('[{"code":"C"}]')
    key = {
        "fields": {"t": {"code": {"work.status": [book(C="closed")]}}},
        "critical_fields": [],
        "needs_review": [],
        "expected_records": [],
    }
    guess = {
        "fields": {
            "t": {
                "code": {
                    "uses": {"work.status": [book(C="closed", H="held")]},
                    "flagged": False,
                }
            }
        }
    }
    for file, data in [("key", key), ("guess", guess)]:
        (tmp_path / (file + ".json")).write_text(json.dumps(data))
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "scripts.eval_onboarding",
            str(tmp_path / "key.json"),
            str(tmp_path / "guess.json"),
            "--source",
            str(table),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(run.stdout)["counts"]["correct"] == 1


def test_wrong_source_for_machine_id_is_not_rescued_by_coinciding_values():
    key = {
        "fields": {"t": {"serial": {"machine.id": []}, "batch": {"extra": []}}},
        "critical_fields": [["t", "serial"]],
        "needs_review": [],
        "expected_records": [],
    }
    guess = {
        "fields": {
            "t": {
                "serial": {"uses": {"extra": []}, "flagged": False},
                "batch": {"uses": {"machine.id": []}, "flagged": False},
            }
        }
    }
    result = score(key, guess, {"t": [{"serial": "007", "batch": "007"}]})
    assert result["unflagged_critical"] == [["t", "batch"], ["t", "serial"]]


def test_implicit_target_number_and_iso_date_spelling():
    assert (
        decision("reading.value", [], [cast("number")], ["1.2", "0"])["counts"][
            "correct"
        ]
        == 1
    )
    assert (
        decision(
            "reading.time", [], [{"op": "read_date", "format": "iso"}], ["2026-02-12"]
        )["counts"]["correct"]
        == 1
    )


def test_unit_aliases_use_the_same_converter_and_reviewed_label():
    from onboarding import convert
    from test_onboarding_plan import match, plan, recipe

    proposal = plan(
        recipe(
            "store",
            "part",
            match("id", "id"),
            match("title", "name"),
            match(
                "length",
                "stock",
                {
                    "op": "convert_unit",
                    "from": "centimeters",
                    "to": "metres",
                    "unit_field": "uom",
                },
            ),
        )
    )
    result = convert(
        {"store": [{"id": "A", "title": "Hose", "length": "175", "uom": "cm"}]},
        proposal,
    )
    assert (result["records"][0]["stock"], result["records"][0]["unit"]) == (1.75, "m")
    # A native spelling and its standard symbol describe the same physical label.
    assert (
        decision("part.unit", [], [book(centimeters="cm")], ["centimeters"])["counts"][
            "correct"
        ]
        == 1
    )


def test_status_requires_a_codebook_even_when_all_strings_look_alike():
    # Both pipelines return the same literal, but only the reviewed codebook can emit it.
    assert decision("work.status", [book(pending="pending")], [], ["pending"])[
        "unflagged_critical"
    ] == [["t", "raw"]]


def test_combine_preserves_field_order_even_when_input_values_coincide():
    combine = {"op": "split_combine", "sources": ["x", "y"], "separator": ", "}
    key = {
        "fields": {"t": {"x": {"machine.location": [combine]}}},
        "critical_fields": [],
        "needs_review": [],
        "expected_records": [],
    }
    guess = {
        "fields": {
            "t": {
                "x": {
                    "uses": {"machine.location": [combine, cast("text")]},
                    "flagged": False,
                }
            }
        }
    }
    tables = {"t": [{"x": "North", "y": "North"}]}
    assert score(key, guess, tables)["counts"]["correct"] == 1
    guess["fields"]["t"]["x"]["uses"]["machine.location"] = [
        {**combine, "sources": ["y", "x"]}
    ]
    assert score(key, guess, tables)["counts"]["unflagged_wrong"] == 1


def test_default_cli_resolves_and_checks_a_pinned_sample(tmp_path):
    import hashlib

    from scripts.eval_onboarding import source_tables

    folder = tmp_path / "dev" / "example"
    folder.mkdir(parents=True)
    source = folder / "t.json"
    source.write_text('[{"code":"C"}]')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    (tmp_path / "manifest.json").write_text(
        json.dumps({"example": {"source": "t.json", "sha256": {"t.json": digest}}})
    )
    assert source_tables(folder / "key.json", None) == {"t": [{"code": "C"}]}
    source.write_text("[]")
    with pytest.raises(ValueError, match="checksum"):
        source_tables(folder / "key.json", None)
