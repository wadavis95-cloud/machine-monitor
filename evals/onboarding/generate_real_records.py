"""Rebuild the two real-data record oracles from the pinned publisher samples."""

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path

DEV = Path(__file__).parent / "dev"


def provenance(table, n, row, consumed):
    ref = [table, n]
    other = {name: value for name, value in row.items() if name not in consumed}
    return {
        "source_ref": [ref],
        "extras": [{"source_ref": ref, "fields": other}] if other else [],
    }


def fleet(folder):
    # Column meanings: Cincinnati Fleet Services' dictionary linked in fleet/SOURCE.md.
    source = folder / "2a8x-bxjm.json"
    columns = {
        "id": "unique_work_order_no",
        "machine": "eq_equip_no",
        "type": "job_type",
        "status": "work_order_status",
        "summary": "reas_for_repair_desc",
    }
    dates = {"opened": "datetime_open", "closed": "datetime_closed"}
    records, rejected = [], []
    for n, row in enumerate(json.loads(source.read_bytes()), 1):
        core = {target: row.get(name) for target, name in columns.items()}
        missing = [
            name for name, value in core.items() if not value or not value.strip()
        ]
        if missing:
            rejected.append(
                {
                    "source_ref": [[source.stem, n]],
                    "reason": ", ".join(
                        f"{name}: required value is blank" for name in missing
                    ),
                }
            )
            continue
        # Preserve the city's distinction between work finished and ticket closed.
        core["status"] = core["status"].lower()
        used = set(columns.values())
        for target, name in dates.items():
            value = row.get(name)
            core[target] = datetime.fromisoformat(value).isoformat() if value else None
            if value:
                used.add(name)
        records.append(
            {
                "kind": "work",
                **core,
                "people": None,
                "parts": None,
                "codes": None,
                **provenance(source.stem, n, row, used),
            }
        )
    return {"expected_records": records, "expected_rejections": rejected}


def solar(folder):
    # Meanings from the USPVDB v4.0 attribute dictionary linked in solar/SOURCE.md.
    source = folder / "source/uspvdb_v4_0_20260414.csv"
    records = []
    with source.open(encoding="utf-8", newline="") as stream:
        for n, row in enumerate(csv.DictReader(stream), 1):
            records.append(
                {
                    "kind": "machine",
                    "id": row["case_id"],
                    "name": row["p_name"],
                    "location": row["p_county"] + ", " + row["p_state"],
                    "parent": None,
                    "usage_counters": None,
                    **provenance(
                        source.stem,
                        n,
                        row,
                        {"case_id", "p_name", "p_county", "p_state"},
                    ),
                }
            )
    return {"expected_records": records, "expected_rejections": []}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--write",
        action="store_true",
        help="replace only the expected records and rejections in each key",
    )
    args = parser.parse_args()
    for name, generate in (("fleet", fleet), ("solar", solar)):
        folder = DEV / name
        # Derive the records before opening the answer key.
        result = generate(folder)
        path = folder / "key.json"
        key = json.loads(path.read_bytes())
        if args.write:
            path.write_text(
                json.dumps(key | result, indent=2, ensure_ascii=False) + "\n"
            )
        elif any(
            json.dumps(key[k], sort_keys=True) != json.dumps(v, sort_keys=True)
            for k, v in result.items()
        ):
            raise SystemExit(f"{name}: saved expectations differ")
        print(
            f"{name}: {len(result['expected_records'])} records, {len(result['expected_rejections'])} rejected"
        )


if __name__ == "__main__":
    main()
