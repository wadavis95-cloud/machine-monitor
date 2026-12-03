import sqlite3
import subprocess
import sys
from contextlib import closing

import pytest

from onboarding.profile import profile
from onboarding.readers import read_source


def test_csv_preserves_opaque_values_and_empty_header(tmp_path):
    (tmp_path / "z.csv").write_bytes(b'code,note\r\n001,"one,\ntwo"\r\n')
    (tmp_path / "a.csv").write_text("unused\n")
    tables = read_source(tmp_path)
    assert list(tables) == ["a", "z"]
    assert tables["z"] == [{"code": "001", "note": "one,\ntwo"}]
    assert profile(tables)["tables"]["a"]["fields"]["unused"]["distinct"] == 0


@pytest.mark.parametrize("contents", ["a,a\n1,2", "a,b\n1", "a\n1,2"])
def test_csv_rejects_ambiguous_or_ragged_records(tmp_path, contents):
    (tmp_path / "x.csv").write_text(contents)
    with pytest.raises(ValueError, match="x.csv"):
        read_source(tmp_path)


def test_json_keeps_nesting_and_rejects_duplicate_keys(tmp_path):
    path = tmp_path / "events.json"
    path.write_text('[{"key":"004","details":[{"note":"run this"}]}]')
    assert read_source(path) == {
        "events": [{"key": "004", "details": [{"note": "run this"}]}]
    }
    path.write_text('{"events":[{"x":1,"x":2}]}')
    with pytest.raises(ValueError, match="duplicate"):
        read_source(path)


def test_sqlite_readonly_quotes_names_and_preserves_types(tmp_path):
    path = tmp_path / "db ?#.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.execute(
            'CREATE TABLE "odd"" name"(n TEXT PRIMARY KEY, v INTEGER) WITHOUT ROWID'
        )
        db.executemany(
            'INSERT INTO "odd"" name" VALUES (?,?)', [("02", None), ("01", 0)]
        )
        db.execute("CREATE VIEW derived AS SELECT 1")
        db.commit()
    before = path.read_bytes()
    assert read_source(path) == {
        'odd" name': [{"n": "01", "v": 0}, {"n": "02", "v": None}]
    }
    assert before == path.read_bytes()
    missing = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        read_source(missing)
    assert not missing.exists()


def test_profile_counts_full_input_and_proposes_typed_links():
    tables = {
        "items": [{"pk": "01"}, {"pk": "02"}],
        "jobs": [
            {"ref": "01", "note": {"x": 3}},
            {"ref": "01", "note": {}},
            {"ref": "02"},
            {"ref": " "},
        ],
        "ints": [{"key": 1}, {"key": 2}],
    }
    result = profile(tables, sample_size=1)
    ref = result["tables"]["jobs"]["fields"]["ref"]
    assert ref == {"types": ["string"], "blank": 1, "distinct": 2, "samples": ["01"]}
    assert result["tables"]["jobs"]["fields"]["note"]["blank"] == 2
    assert result["tables"]["items"]["likely_keys"] == ["pk"]
    assert result["links"] == [{"from": ["jobs", "ref"], "to": ["items", "pk"]}]


def test_accounting_still_checks_with_optimization():
    code = "from onboarding.accounting import counts; counts({'lost'}, set(), set(), set())"
    result = subprocess.run(
        [sys.executable, "-O", "-c", code], check=False, capture_output=True, text=True
    )
    assert result.returncode != 0
    assert "unaccounted source fields" in result.stderr


def test_sqlite_connection_refuses_writes_to_existing_file(tmp_path, monkeypatch):
    path = tmp_path / "fleet.sqlite"
    connect = sqlite3.connect
    with closing(connect(path)) as db:
        db.execute("CREATE TABLE units(code TEXT)")

    def probe(*args, **kwargs):
        db = connect(*args, **kwargs)
        try:
            with pytest.raises(sqlite3.OperationalError, match="readonly"):
                db.execute("CREATE TABLE write_probe(x)")
        except BaseException:
            db.close()
            raise
        return db

    monkeypatch.setattr(sqlite3, "connect", probe)
    assert read_source(path) == {"units": []}


def test_empty_table_columns_are_in_conversion_report(tmp_path):
    from onboarding import convert

    (tmp_path / "machines.csv").write_text("tag,title\n")
    tables = read_source(tmp_path)
    matches = [
        {
            "source": s,
            "target": t,
            "steps": [],
            "confidence": "sure",
            "approved": True,
            "evidence": "Export schema.",
        }
        for s, t in (("tag", "id"), ("title", "name"))
    ]
    result = convert(
        tables,
        {
            "approved": True,
            "records": [{"table": "machines", "kind": "machine", "matches": matches}],
        },
    )
    assert result["report"]["fields"] == {
        "source": 2,
        "matched": 0,
        "extras": 0,
        "reported": 2,
    }
    assert result["report"]["reported_fields"] == [
        ["machines", "tag"],
        ["machines", "title"],
    ]


def test_profile_does_not_infer_links_from_the_sample_alone():
    tables = {
        "lookup": [{"id": "01"}, {"id": "02"}],
        "source": [{"ref": "01"}, {"ref": "02"}, {"ref": "unseen"}],
    }
    assert profile(tables, sample_size=1)["links"] == [
        {"from": ["lookup", "id"], "to": ["source", "ref"]}
    ]


def test_profile_recognizes_foreign_keys_shared_by_all_child_rows():
    tables = {
        "assets": [{"id": "P1"}, {"id": "P2"}],
        "jobs": [{"ref": "P1"}, {"ref": "P1"}],
    }
    assert profile(tables)["links"] == [
        {"from": ["jobs", "ref"], "to": ["assets", "id"]}
    ]
