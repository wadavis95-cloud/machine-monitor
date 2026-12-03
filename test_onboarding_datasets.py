import hashlib
from pathlib import Path

import pytest

from onboarding import PlanError, convert
from onboarding.readers import field_names, load_json, read_source
from onboarding.scorer import addresses, canonical, flatten, validate_uses

ROOT = Path(__file__).parent / "evals/onboarding"
MANIFEST = load_json(ROOT / "manifest.json")


def test_manifest_covers_the_development_set():
    assert set(MANIFEST) == {p.name for p in (ROOT / "dev").iterdir() if p.is_dir()}
    assert len(MANIFEST) == 6
    assert {name for name, info in MANIFEST.items() if info["origin"] == "real"} == {
        "fleet",
        "solar",
    }


@pytest.mark.parametrize("case", sorted(MANIFEST))
def test_key_matches_frozen_input_and_expected_records(case):
    folder = ROOT / "dev" / case
    info = MANIFEST[case]
    source = folder / info["source"]
    inputs = sorted(source.glob("*.csv")) if source.is_dir() else [source]
    assert {
        p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in inputs
    } == info["sha256"]
    tables = read_source(source)
    key = load_json(folder / "key.json")
    fields = flatten(key["fields"])
    assert set(fields) == {
        (t, f) for t, rows in tables.items() for f in field_names(rows)
    }
    for uses in fields.values():
        validate_uses(uses)
    for name in ("critical_fields", "needs_review"):
        addresses(key, name, fields)
    assert key["limitations"]
    if key["plan"] is None:
        assert case == "press_archive"
        assert key["expected_records"] == []
        # Even extracting just its top-level assets would merge two different
        # presses under one serial. Verify the refusal independently.
        matches = [
            {
                "source": s,
                "target": t,
                "approved": True,
                "confidence": "sure",
                "steps": [],
                "evidence": "Archive field definition",
            }
            for s, t in [("serial", "id"), ("label", "name")]
        ]
        with pytest.raises(PlanError, match="duplicate machine ID"):
            convert(
                tables,
                {
                    "approved": True,
                    "records": [
                        {"kind": "machine", "table": "presses", "matches": matches}
                    ],
                },
            )
        return
    result = convert(tables, key["plan"])
    assert canonical(result["records"]) == canonical(key["expected_records"])
    assert result["report"]["failures"] == key["expected_rejections"]
    assert result["report"]["rows"]["source"] == sum(map(len, tables.values()))
    assert result["report"]["fields"]["source"] == len(fields)


def test_independent_real_record_generator_matches_frozen_keys():
    import subprocess
    import sys

    run = subprocess.run(
        [sys.executable, "-I", "-S", str(ROOT / "generate_real_records.py")],
        check=True,
        text=True,
        capture_output=True,
    )
    assert run.stdout.splitlines() == [
        "fleet: 48 records, 2 rejected",
        "solar: 50 records, 0 rejected",
    ]
    fleet = load_json(ROOT / "dev/fleet/2a8x-bxjm.json")
    assert len(fleet) == len({row["unique_work_order_no"] for row in fleet}) == 50
    assert len({row["work_order_status"] for row in fleet}) == 4
    assert len({row["job_type"] for row in fleet}) == 2
