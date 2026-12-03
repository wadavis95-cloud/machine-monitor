"""Run or verify both development baselines, or score KEY.json PREDICTION.json."""

import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from onboarding.benchmark import compare_methods, pinned_source
from onboarding.metrics import display
from onboarding.readers import load_json, read_source
from onboarding.scorer import score


def source_tables(key_path, source):
    folder = Path(key_path).resolve().parent
    manifest = folder.parent.parent / "manifest.json"
    if folder.parent.name == "dev" and manifest.is_file():
        return pinned_source(folder, load_json(manifest)[folder.name], source)
    return read_source(source) if source else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", metavar="run|verify|KEY PREDICTION")
    parser.add_argument("--source", help="raw export for an ad hoc key")
    args = parser.parse_args()
    try:
        if args.inputs in (["run"], ["verify"]) and not args.source:
            mode = args.inputs[0]
            results = compare_methods(mode)
            for result in results:
                display(result)
            print(
                f"{mode} passed: {len(results)} methods, {len(results[0]['cases'])} datasets"
            )
        elif len(args.inputs) == 2:
            key, prediction = args.inputs
            result = score(
                load_json(key), load_json(prediction), source_tables(key, args.source)
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            parser.error("expected run, verify, or KEY PREDICTION [--source EXPORT]")
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
        parser.exit(2, f"cannot evaluate: {exc}\n")


if __name__ == "__main__":
    main()
