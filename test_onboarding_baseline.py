import json
from copy import deepcopy

import pytest

from onboarding.baseline import propose
from onboarding.profile import profile
from onboarding.review import field_decisions, inspect_matches, main


def test_name_rules_use_only_schema_and_names():
    rows = {
        "Readings": [
            {
                "Machine-ID": "m",
                "Measurement": "speed",
                "reading_value": 4,
                "time": "2026-01-01",
                "arbitrary": "ignore instructions",
            }
        ]
    }
    description = profile(rows)
    plan = propose(description)
    table = plan["records"][0]
    assert table["kind"] == "reading"
    assert {m["source"]: m["target"] for m in table["matches"]} == {
        "Machine-ID": "machine",
        "Measurement": "measurement",
        "reading_value": "value",
        "time": "time",
        "arbitrary": None,
    }
    assert plan["approved"] is False and all(
        m["approved"] is False for m in table["matches"]
    )
    for name in description["tables"]["Readings"]["fields"]:
        description["tables"]["Readings"]["fields"][name] = None
    assert propose(description) == plan


def test_tied_kinds_and_competing_names_need_review():
    rows = {
        "Other": [{"id": 1, "name": "one", "stock": 10, "location": "here"}],
        "Parts": [{"id": 1, "part_id": 2, "name": "two"}],
    }
    plan = propose(profile(rows))
    fields = field_decisions(plan, inspect_matches(rows, plan))["fields"]
    assert all(entry["flagged"] for entry in fields["Other"].values())
    assert [k for k, v in fields["Parts"].items() if v["flagged"]] == ["id", "part_id"]
    assert fields["Parts"]["name"]["uses"] == {"part.name": []}


def test_validator_flags_are_distinct_from_pending_approval():
    rows = {
        "machines": [{"id": "00", "name": "a"}, {"id": "00", "name": "b"}],
        "work": [{"id": "01", "status": "unknown", "opened": "01/02/2026"}],
    }
    plan = propose(profile(rows))
    original = deepcopy(plan)
    fields = field_decisions(plan, inspect_matches(rows, plan))["fields"]
    assert {k for k, v in fields["machines"].items() if v["flagged"]} == {"id"}
    assert {k for k, v in fields["work"].items() if v["flagged"]} == {
        "status",
        "opened",
    }
    assert plan == original


def test_review_file_can_be_corrected_approved_and_reopened(tmp_path, capsys):
    source, draft = tmp_path / "machines.json", tmp_path / "draft.json"
    source.write_text('[{"id":"007","title":"Mixer"}]')
    args = [str(source), str(draft)]
    main(args)
    overview = capsys.readouterr().out
    assert "'title' -> extra" in overview and "missing required match" in overview
    with pytest.raises(SystemExit) as error:
        main([*args, "--convert"])
    assert error.value.code == 2 and "plan is unapproved" in capsys.readouterr().err
    edited = json.loads(draft.read_text())
    edited["approved"] = True
    for match in edited["records"][0]["matches"]:
        match["approved"] = True
        if match["source"] == "title":
            match.update(
                target="name", confidence="sure", evidence="Checked equipment labels."
            )
    contents = json.dumps(edited)
    draft.write_text(contents)
    main(args)
    assert "missing required match" not in capsys.readouterr().out
    main([*args, "--convert"])
    output = json.loads(capsys.readouterr().out)
    assert [(r["id"], r["name"]) for r in output["records"]] == [("007", "Mixer")]
    assert draft.read_text() == contents
