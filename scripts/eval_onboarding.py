"""Evaluate the local agent and baselines, verify saved runs, or score KEY PREDICTION."""

import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from onboarding.agent_runs import development, run_series
from onboarding.agent_verify import verify_development
from onboarding.benchmark import ROOT, compare_methods, pinned_source
from onboarding.heldout import run_once
from onboarding.local_model import EXPERIMENTS
from onboarding.metrics import display
from onboarding.readers import load_json, read_source
from onboarding.scorer import score

# Frozen 2026-12-04 after development tests A-E; the user chose E.
FROZEN_TEST = "E"
HELDOUT_REPEATS = 3


def source_tables(key_path, source):
    folder = Path(key_path).resolve().parent
    manifest = folder.parent.parent / "manifest.json"
    if folder.parent.name == "dev" and manifest.is_file():
        return pinned_source(folder, load_json(manifest)[folder.name], source)
    return read_source(source) if source else None


def report_agent(summary, *, allow_failed_cases=False):
    print("Distinct reply sequences, plans, decisions, scores and errors by dataset")
    print(json.dumps(summary["variants"], indent=2))
    for repeat, dataset in summary["failed_cases"]:
        print(f"Failed dataset in run {repeat}: {dataset!r}")
    if summary.get("model_error"):
        raise ValueError(
            f"measurement saved with model error: {summary['model_error']}"
        )
    if summary["failed_cases"] and not allow_failed_cases:
        raise ValueError("measurement saved with failed datasets")
    print("agent measurement complete")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", metavar="COMMAND|KEY PREDICTION")
    parser.add_argument("--source", help="raw export for an ad hoc key")
    parser.add_argument(
        "--test", choices=EXPERIMENTS, help="development agent experiment"
    )
    args = parser.parse_args()
    if args.test and args.inputs != ["agent"]:
        parser.error("--test is only available for the development agent")
    try:
        if args.inputs in (["run"], ["verify"]) and not args.source:
            mode = args.inputs[0]
            results = compare_methods(mode)
            if mode == "verify":
                verify_development(ROOT)
            for result in results:
                display(result)
            print(
                f"{mode} passed: {len(results)} methods, {len(results[0]['cases'])} datasets"
            )
        elif args.inputs == ["agent"] and not args.source:
            report_agent(development(test=args.test), allow_failed_cases=True)
        elif args.inputs[0] == "heldout" and len(args.inputs) == 2 and not args.source:
            summary = run_once(
                Path(args.inputs[1]),
                ROOT.parents[1],
                ROOT / "HELDOUT_SHA256.txt",
                ROOT / "results" / "heldout",
                lambda cases, path: run_series(
                    cases, path, HELDOUT_REPEATS, heldout=True, test=FROZEN_TEST
                ),
            )
            report_agent(summary)
        elif len(args.inputs) == 2:
            key, prediction = args.inputs
            result = score(
                load_json(key), load_json(prediction), source_tables(key, args.source)
            )
            print(json.dumps(result, indent=2, ensure_ascii=False))
        else:
            parser.error(
                "expected run, verify, agent, heldout DATA, or KEY PREDICTION [--source EXPORT]"
            )
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as exc:
        parser.exit(2, f"cannot evaluate: {exc}\n")


if __name__ == "__main__":
    main()
