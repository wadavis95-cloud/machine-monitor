"""Regrade saved development plans and compare across repeats without a model."""

import json

from .agent_data import datasets
from .agent_runs import assess, differences, reply_hash, summarize
from .measurement import sha256
from .metrics import display
from .readers import load_json
from .review_replay import historical, verify_workload
from .verification import check, same, verify_reference


def verify_development(root):
    parent = root / "results" / "development"
    if not parent.exists():
        return
    specs = datasets(root)
    for directory in sorted(parent.glob("round-*")):
        metadata = load_json(directory / "measurement.json")
        archived = "review_version" not in metadata
        same(metadata["datasets"], sorted(specs), "recorded dataset names")
        if "error" in metadata:
            check(
                not (directory / "summary.json").exists(),
                "setup failure has completed results",
            )
            print(f"{directory.name}: recorded setup failure")
            continue
        check(
            metadata["digest"] and metadata["repetitions"] == 3, "invalid run metadata"
        )
        complete = (directory / "summary.json").exists()
        runs = []
        for repeat in range(1, 4):
            folder = directory / f"run-{repeat}"
            if complete or (folder / "run.json").exists():
                run = load_json(folder / "run.json")
                same(
                    [run["repeat"], run["model"], run["digest"]],
                    [repeat, metadata["model"], metadata["digest"]],
                    "run identity",
                )
            results = {}
            measured = {}
            for index, (name, spec) in enumerate(sorted(specs.items()), 1):
                receipt = folder / f"{index}.json"
                if not receipt.exists() and not complete:
                    continue
                case = load_json(receipt)
                same(case["dataset"], name, "receipt dataset")
                same(case["origin"], spec.origin, "dataset origin")
                journal = folder / f"{index}.jsonl"
                same(
                    case["journal_sha256"],
                    sha256(journal) if journal.exists() else None,
                    "request journal",
                )
                same(case["replies_sha256"], reply_hash(journal), "raw replies")
                if journal.exists():
                    for line in journal.read_text().splitlines():
                        event = json.loads(line)
                        if event["event"] == "request":
                            same(
                                event["messages"][0],
                                {"role": "system", "content": metadata["prompt"]},
                                "recorded system prompt",
                            )
                tables, hashes = spec.read()
                same(case["sha256"], hashes, "measured source hashes")
                same(case["key_sha256"], sha256(spec.key), "measured key checksum")
                key = load_json(spec.key)
                values = assess(
                    case["plan"],
                    tables,
                    key,
                    verify_reference(tables, key),
                    narrow=metadata.get("narrow_flags", False),
                )
                verify_workload(key, case["prediction"], tables, values["score"])
                for field, value in values.items():
                    if archived and field in {"score", "metrics"}:
                        value = historical(value)
                    same(case[field], value, f"{name} saved {field}")
                results[name] = case
                measured[name] = case | values
            if (folder / "groups.json").exists() or complete:
                totals = summarize(measured)
                same(
                    load_json(folder / "groups.json"),
                    {k: historical(v) for k, v in totals.items()}
                    if archived and totals
                    else totals,
                    "agent group scores",
                )
                if totals:
                    display(
                        {
                            "method": f"{directory.name} run {repeat}",
                            "cases": measured,
                            "groups": totals,
                        }
                    )
            runs.append(results)
        if not complete:
            print(
                f"{directory.name}: interrupted, verified {sum(map(len, runs))} saved case receipts"
            )
            continue
        summary = load_json(directory / "summary.json")
        same(summary["variants"], differences(runs), "agent run differences")
        failed = [
            [i, n]
            for i, run in enumerate(runs, 1)
            for n, c in run.items()
            if "error" in c or "evaluation_error" in c
        ]
        same(summary["failed_cases"], failed, "failed cases")
        check(
            "model_error" not in summary, f"{directory.name}: unverified model digest"
        )
        print(f"{directory.name}: verified 3 repetitions, {len(failed)} failed cases")
