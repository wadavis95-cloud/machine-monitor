"""Run with python3 -m onboarding.demo from the project root."""

import json
from pathlib import Path

from .converter import convert


def main():
    tables = {
        "gauges": [
            {
                "Tag": "007-A",
                "Channel": "oil",
                "Dial": "212",
                "Scale": "F",
                "Taken": "13/02/2026",
                "Shift": "night",
            },
            {
                "Tag": "007-A",
                "Channel": "oil",
                "Dial": "stuck",
                "Scale": "F",
                "Taken": "03/04/2026",
                "Shift": "day",
            },
        ]
    }
    plan = json.loads(Path(__file__).with_name("demo_plan.json").read_text())
    print(json.dumps(convert(tables, plan), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
