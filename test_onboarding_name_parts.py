import pytest

from onboarding import name_parts
from onboarding.profile import profile


def draft(table, fields):
    plan = name_parts.propose(
        {
            "tables": {
                table: {
                    "fields": {name: {"types": types} for name, types in fields.items()}
                }
            }
        }
    )
    assert plan["approved"] is False
    (recipe,) = plan["records"]
    assert all(m["approved"] is False and m["steps"] == [] for m in recipe["matches"])
    return recipe["kind"], {
        m["source"]: (m["target"], m["confidence"]) for m in recipe["matches"]
    }


@pytest.mark.parametrize(
    "name",
    [
        "batch_dry_value",
        "batch-dry-value",
        "batch dry value",
        "batchDryValue",
        "HTTPBatch2Value",
    ],
)
def test_whole_tokens_recognize_qualified_names(name):
    kind, matches = draft(
        "Old Reading List", {name: ["integer"], "valued": ["integer"]}
    )
    assert kind == "reading"
    assert matches == {name: ("value", "sure"), "valued": (None, "no match")}


def test_kind_and_reference_tokens_disambiguate_ids():
    kind, matches = draft(
        "WorkEntries",
        {"old_machineID": ["integer"], "workID": ["string"], "unitPrice": ["number"]},
    )
    assert kind == "work"
    assert matches == {
        "old_machineID": ("machine", "sure"),
        "workID": ("id", "sure"),
        "unitPrice": (None, "no match"),
    }


@pytest.mark.parametrize(
    ("name", "types", "accepted"),
    [
        ("id", ["integer", "string", "null"], True),
        ("id", ["string", "number"], False),
        ("name", ["boolean"], False),
        ("name", ["null"], False),
        ("name", [], False),
        ("usageCounters", ["object"], True),
        ("usageCounters", ["array"], False),
    ],
)
def test_profile_types_veto_incompatible_proposals(name, types, accepted):
    _, matches = draft("Machines", {name: types})
    assert matches[name][1] == ("sure" if accepted else "unsure")
    assert (matches[name][0] is not None) == accepted


def test_type_veto_cannot_promote_a_weaker_target():
    # An array could fill work.parts, but the stronger work.machine ID spelling vetoes it.
    _, matches = draft("Work", {"work_machine_id_parts": ["array"]})
    assert matches["work_machine_id_parts"] == (None, "unsure")


def test_competing_columns_and_equal_targets_require_review():
    _, matches = draft(
        "readingJournal",
        {
            "value": ["string"],
            "formerValue": ["string"],
            "timeOld": ["string"],
            "timeNew": ["string"],
            "unit measurement": ["string"],
        },
    )
    assert matches == {
        "value": ("value", "sure"),
        "formerValue": (None, "unsure"),
        "timeOld": (None, "unsure"),
        "timeNew": (None, "unsure"),
        "unit measurement": (None, "unsure"),
    }


def test_required_coverage_then_kind_qualifier_break_table_ties():
    assert (
        draft("catalog", {"fullName": ["string"], "machineId": ["integer"]})[0]
        == "machine"
    )
    kind, matches = draft("catalog", {"fullName": ["string"], "entryId": ["integer"]})
    assert kind == "machine"
    assert all(m == (None, "unsure") for m in matches.values())


def test_only_profile_labels_are_needed_and_the_draft_is_repeatable():
    tables = {
        "productionSchedules": [
            {
                "machineID": "004",
                "shift-task": "Inspection",
                "due date": "2026-05-10",
                "usageTrigger": {},
            }
        ]
    }
    description = profile(tables)
    expected = name_parts.propose(description)
    for info in description["tables"].values():
        for field in info["fields"].values():
            info_only = {"types": field["types"]}
            field.clear()
            field.update(info_only)
    assert name_parts.propose(description) == expected
