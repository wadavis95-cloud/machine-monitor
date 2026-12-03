import pytest

from onboarding import PlanError, convert
from test_onboarding_plan import match, plan, recipe


def joined():
    tables = {
        "jobs": [
            {"who": "A", "todo": "Grease"},
            {"who": "A", "todo": "Inspect"},
            {"who": "Z", "todo": "Test"},
        ],
        "assets": [
            {"tag": "A", "label": "007", "note": "West"},
            {"tag": "B", "label": "008", "note": "East"},
        ],
    }
    join = {
        "op": "join_tables",
        "table": "assets",
        "left": "who",
        "right": "tag",
        "fields": {"label": "asset"},
    }
    proposal = plan(
        recipe(
            "jobs",
            "schedule",
            match("asset", "machine"),
            match("todo", "task"),
            steps=[join],
        )
    )
    return tables, proposal


def test_shared_lookup_and_unmatched_rows_count_once():
    tables, proposal = joined()
    result = convert(tables, proposal)
    first, second = result["records"]
    assert [r["source_ref"] for r in (first, second)] == [
        [["assets", 1], ["jobs", 1]],
        [["assets", 1], ["jobs", 2]],
    ]
    assert (first["machine"], first["task"], second["task"]) == (
        "007",
        "Grease",
        "Inspect",
    )
    assert first["due_date"] is first["interval"] is first["usage_trigger"] is None
    assert (
        first["extras"]
        == second["extras"]
        == [{"source_ref": ["assets", 1], "fields": {"note": "West"}}]
    )
    report = result["report"]
    assert report["rows"] == {"source": 5, "converted": 3, "rejected": 2}
    assert report["cells"] == {"source": 12, "matched": 6, "extras": 1, "reported": 5}
    assert report["fields"] == {"source": 5, "matched": 4, "extras": 1, "reported": 0}
    assert [f["source_ref"] for f in report["failures"]] == [
        [["assets", 2]],
        [["jobs", 3]],
    ]
    assert "0 matches for 'Z'" in report["failures"][1]["reason"]


def test_nonunique_join_never_selects_an_arbitrary_lookup():
    tables, proposal = joined()
    tables["assets"][1]["tag"] = "A"
    result = convert(tables, proposal)
    assert result["records"] == []
    assert result["report"]["rows"] == {"source": 5, "converted": 0, "rejected": 5}
    assert any("2 matches for 'A'" in f["reason"] for f in result["report"]["failures"])


@pytest.mark.parametrize(
    "edits",
    [
        {"right": "absent"},
        {"left": "absent"},
        {"table": "absent"},
        {"fields": {"missing": "asset"}},
        {"fields": {"label": "todo"}},
    ],
)
def test_invalid_join_fields_rejected(edits):
    tables, proposal = joined()
    proposal["records"][0]["steps"][0].update(edits)
    with pytest.raises(PlanError):
        convert(tables, proposal)


def pivoted():
    tables = {
        "tags": [
            {"asset": "007", "key": "title", "entry": "Mill", "note": "first"},
            {"asset": "007", "key": "bay", "entry": "North", "note": "second"},
            {"asset": "007", "key": "x-vendor", "entry": 0, "note": None},
            {"asset": "010", "key": "title", "entry": "Press"},
        ]
    }
    pivot = {
        "op": "rows_to_columns",
        "group_by": ["asset"],
        "key": "key",
        "value": "entry",
        "columns": {"title": "label", "bay": "location"},
    }
    return tables, plan(
        recipe(
            "tags",
            "machine",
            match("asset", "id"),
            match("label", "name"),
            match("location", "location"),
            steps=[pivot],
        )
    )


def test_pivot_keeps_unmapped_keys_and_all_source_rows():
    tables, proposal = pivoted()
    result = convert(tables, proposal)
    mill, press = result["records"]
    assert (mill["id"], mill["name"], mill["location"]) == ("007", "Mill", "North")
    assert mill["source_ref"] == [["tags", 1], ["tags", 2], ["tags", 3]]
    assert mill["extras"] == [
        {"source_ref": ["tags", 1], "fields": {"note": "first"}},
        {"source_ref": ["tags", 2], "fields": {"note": "second"}},
        {
            "source_ref": ["tags", 3],
            "fields": {"key": "x-vendor", "entry": 0, "note": None},
        },
    ]
    assert press["location"] is None
    report = result["report"]
    assert report["rows"] == {"source": 4, "converted": 4, "rejected": 0}
    assert report["fields"] == {"source": 4, "matched": 3, "extras": 1, "reported": 0}
    assert report["cells"] == {"source": 15, "matched": 10, "extras": 5, "reported": 0}


def test_pivot_collision_reports_whole_group():
    tables, proposal = pivoted()
    tables["tags"][1]["key"] = "title"
    result = convert(tables, proposal)
    assert len(result["records"]) == 1
    assert result["report"]["failures"] == [
        {
            "source_ref": [["tags", 1], ["tags", 2], ["tags", 3]],
            "reason": "duplicate pivot key 'title'",
        }
    ]
    assert result["report"]["rows"] == {"source": 4, "converted": 1, "rejected": 3}


def test_join_after_pivot_preserves_both_sets_of_rows():
    tables, proposal = pivoted()
    tables["directory"] = [
        {"key": "007", "parent": "001"},
        {"key": "010", "parent": "002"},
    ]
    rule = proposal["records"][0]
    rule["steps"].append(
        {
            "op": "join_tables",
            "table": "directory",
            "left": "asset",
            "right": "key",
            "fields": {"parent": "parent_id"},
        }
    )
    rule["matches"].append(match("parent_id", "parent"))
    result = convert(tables, proposal)
    assert [r["parent"] for r in result["records"]] == ["001", "002"]
    assert result["report"]["rows"] == {"source": 6, "converted": 6, "rejected": 0}
    assert result["report"]["cells"] == {
        "source": 19,
        "matched": 14,
        "extras": 5,
        "reported": 0,
    }


def test_late_fields_and_unmapped_tables_are_accounted_for():
    tables = {
        "parts": [
            {"key": 1, "label": "Nut"},
            {"key": 2, "label": "Bolt", "later": False},
        ],
        "notes": [{"legacy": "Loose note"}],
    }
    proposal = plan(recipe("parts", "part", match("key", "id"), match("label", "name")))
    result = convert(tables, proposal)
    assert result["records"][1]["extras"] == [
        {"source_ref": ["parts", 2], "fields": {"later": False}}
    ]
    assert result["report"]["fields"] == {
        "source": 4,
        "matched": 2,
        "extras": 1,
        "reported": 1,
    }
    assert result["report"]["rows"] == {"source": 3, "converted": 2, "rejected": 1}
    assert result["report"]["failures"][0]["source_ref"] == [["notes", 1]]


def test_join_alias_is_not_source_unit_evidence():
    tables = {
        "log": [{"tag": "P", "kind": "pressure", "time": "2026-12-01"}],
        "gauges": [{"id": "P", "dial": 2.5}],
    }
    join = {
        "op": "join_tables",
        "left": "tag",
        "right": "id",
        "table": "gauges",
        "fields": {"dial": "pressure_bar"},
    }
    proposal = plan(
        recipe(
            "log",
            "reading",
            match("tag", "machine"),
            match("kind", "measurement"),
            match("time", "time"),
            match(
                "pressure_bar",
                "value",
                {"op": "convert_unit", "from": "bar", "to": "Pa"},
            ),
            steps=[join],
        )
    )
    with pytest.raises(PlanError, match="does not confirm unit"):
        convert(tables, proposal)


def test_malformed_row_and_fields_found_only_on_rejections_are_reported():
    tables = {
        "jobs": [
            None,
            {"tag": None, "task": "Oil", "legacy": 16},
            {"tag": "A", "task": "Read"},
        ]
    }
    proposal = plan(
        recipe("jobs", "schedule", match("tag", "machine"), match("task", "task"))
    )
    result = convert(tables, proposal)
    assert result["report"]["reported_fields"] == [["jobs", "legacy"]]
    assert result["report"]["rows"] == {"source": 3, "converted": 1, "rejected": 2}
    assert result["report"]["failures"] == [
        {"source_ref": [["jobs", 1]], "reason": "expected a source row object"},
        {"source_ref": [["jobs", 2]], "reason": "machine: required value is blank"},
    ]


def test_accounting_detects_a_missing_root_row():
    from onboarding.accounting import reconcile

    with pytest.raises(AssertionError, match="unaccounted source rows"):
        reconcile({"jobs": [{}]}, {"jobs"}, [], set(), [])
