import json
import subprocess
import sys


def test_demo_stdout_matches_hand_written_records_and_report():
    expected = {
        "records": [
            {
                "kind": "reading",
                "machine": "007-A",
                "measurement": "oil",
                "value": 100.0,
                "time": "2026-02-13",
                "unit": "C",
                "source_ref": [["gauges", 1]],
                "extras": [{"source_ref": ["gauges", 1], "fields": {"Shift": "night"}}],
            }
        ],
        "report": {
            "fields": {"source": 6, "matched": 5, "extras": 1, "reported": 0},
            "reported_fields": [],
            "cells": {"source": 12, "matched": 5, "extras": 1, "reported": 6},
            "rows": {"source": 2, "converted": 1, "rejected": 1},
            "failures": [
                {
                    "source_ref": [["gauges", 2]],
                    "reason": "value: expected a finite number",
                }
            ],
            "issues": [],
        },
    }
    result = subprocess.run(
        [sys.executable, "-m", "onboarding.demo"],
        text=True,
        capture_output=True,
        check=True,
    )
    assert result.stdout == json.dumps(expected, indent=2) + "\n"
