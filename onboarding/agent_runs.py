"""Save a request journal and one scored receipt per case before advancing."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import mkdtemp
from time import perf_counter

from . import agent, baseline, name_parts
from .agent_data import datasets
from .agent_fields import field_predictions
from .agent_prompt import system_prompt
from .benchmark import ROOT
from .equivalence import canonical
from .local_model import EXPERIMENTS, ROUND_2, LocalModel
from .measurement import PACKAGE, record_metadata, save_first, sha256
from .metrics import display, groups, metrics
from .profile import profile
from .readers import load_json
from .review import field_decisions, inspect_matches
from .scorer import flatten, score
from .verification import check, verify_reference


def append_event(path, event):
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, allow_nan=False) + "\n")


def assess(plan, tables, key, reference, direct=False, *, narrow=False):
    prediction, findings = {"fields": {}}, None
    if plan is not None:
        findings = inspect_matches(tables, plan, narrow=narrow)
        check(
            not plan["approved"]
            and not any(m["approved"] for r in plan["records"] for m in r["matches"]),
            "expected unsigned proposal",
        )
        prediction = (
            field_decisions(plan, findings)
            if direct
            else field_predictions(tables, plan, findings)
        )
    case = {
        "plan": plan,
        "validation": findings,
        "prediction": prediction,
        "score": score(key, prediction, tables),
        "reference": reference,
    }
    case["metrics"] = metrics([case])
    return case


def measure_case(spec, model, journal, include_baselines, prompt, narrow):
    started = perf_counter()
    result = {"origin": spec.origin, "plan": None}
    try:
        tables, result["sha256"] = spec.read()
        result["key_sha256"] = sha256(spec.key)
        try:
            result["plan"] = agent.propose(
                tables,
                model,
                lambda e: append_event(journal, e),
                prompt=prompt,
                narrow=narrow,
            )
        except Exception as exc:  # noqa: BLE001 - score failed model attempts as missing
            result["error"] = f"{type(exc).__name__}: {exc}"
        key = load_json(spec.key)
        reference = verify_reference(tables, key)
        result.update(assess(result["plan"], tables, key, reference, narrow=narrow))
        if include_baselines:
            description = profile(tables)
            result["baselines"] = {
                name: assess(matcher(description), tables, key, reference, True)
                for name, matcher in (
                    ("exact names", baseline.propose),
                    ("name parts", name_parts.propose),
                )
            }
    except Exception as exc:  # noqa: BLE001 - isolate a bad dataset from its peers
        result["evaluation_error"] = f"{type(exc).__name__}: {exc}"
    result["seconds"] = perf_counter() - started
    return result


def summarize(cases):
    # A model failure is scored as missing fields. An unreadable key cannot be scored.
    return groups(cases) if all("score" in c for c in cases.values()) else None


def differences(runs):
    result = {}
    for name in runs[0]:
        cases = [run[name] for run in runs]
        result[name] = {
            key: len({canonical(case.get(key)) for case in cases})
            for key in (
                "replies_sha256",
                "plan",
                "prediction",
                "score",
                "error",
                "evaluation_error",
            )
        }
        decisions = [
            flatten(case.get("prediction", {}).get("fields", {})) for case in cases
        ]
        first = decisions[0]
        result[name]["changed_fields_vs_first"] = {
            str(i): [
                list(ref)
                for ref in sorted(first.keys() | current.keys())
                if first.get(ref) != current.get(ref)
            ]
            for i, current in enumerate(decisions[1:], 2)
        }
    return result


def reply_hash(journal):
    replies = []
    if journal.exists():
        for line in journal.read_text().splitlines():
            event = json.loads(line)
            if event["event"] == "reply":
                raw = event["raw"]
                replies.append(
                    raw.get("message", raw) if isinstance(raw, dict) else raw
                )
    return hashlib.sha256(canonical(replies).encode()).hexdigest()


def run_series(cases, output, repeats, model_factory=None, heldout=False, *, test=None):
    experiment = ROUND_2 if test is None else EXPERIMENTS[test]
    metadata = {
        **record_metadata(),
        "model": experiment.model,
        "settings": experiment.chat_settings(),
        "narrow_flags": experiment.narrow_flags,
        "review_version": 1,
        "response_format": "JSON Schema saved in each request event",
        "prompt": system_prompt(experiment.describe_targets),
        "implementation_sha256": {
            p.name: sha256(p) for p in sorted(PACKAGE.glob("*.py"))
        },
        "repetitions": repeats,
        "datasets": sorted(cases),
    }
    if test is not None:
        metadata["test"] = test
    try:
        model = LocalModel(experiment) if model_factory is None else model_factory()
        metadata["digest"] = model.digest()
        check(metadata["digest"], "local model has no digest")
    except Exception as exc:
        save_first(
            output / "measurement.json", metadata | {"digest": None, "error": str(exc)}
        )
        raise
    save_first(output / "measurement.json", metadata)
    runs = []
    for repeat in range(1, repeats + 1):
        folder = output / f"run-{repeat}"
        folder.mkdir()
        save_first(
            folder / "run.json",
            {
                "repeat": repeat,
                "started_utc": datetime.now(UTC).isoformat(),
                "model": experiment.model,
                "digest": metadata["digest"],
                "measurement": "../measurement.json",
            },
        )
        results = {}
        for index, (name, spec) in enumerate(sorted(cases.items()), 1):
            # Numeric file names keep untrusted case names out of paths.
            journal = folder / f"{index}.jsonl"
            entry = measure_case(
                spec,
                model,
                journal,
                heldout,
                metadata["prompt"],
                experiment.narrow_flags,
            )
            entry["replies_sha256"] = reply_hash(journal)
            entry["journal_sha256"] = sha256(journal) if journal.exists() else None
            save_first(folder / f"{index}.json", {"dataset": name, **entry})
            results[name] = entry
        runs.append(results)
        totals = summarize(results)
        save_first(folder / "groups.json", totals)
        if totals:
            display(
                {
                    "method": f"{experiment.model} run {repeat}",
                    "cases": results,
                    "groups": totals,
                }
            )
    summary = {
        "variants": differences(runs),
        "failed_cases": [
            [i, n]
            for i, run in enumerate(runs, 1)
            for n, c in run.items()
            if "error" in c or "evaluation_error" in c
        ],
    }
    if heldout and all("baselines" in c for c in runs[0].values()):
        summary["baseline_groups"] = {
            method: groups(
                {
                    n: c["baselines"][method] | {"origin": c["origin"]}
                    for n, c in runs[0].items()
                }
            )
            for method in ("exact names", "name parts")
        }
    try:
        check(
            model.digest() == metadata["digest"],
            "Ollama model digest changed during measurement",
        )
    except Exception as exc:  # noqa: BLE001 - preserve completed receipts on Ollama failure
        summary["model_error"] = str(exc)
    save_first(output / "summary.json", summary)
    return summary


def development(root=ROOT, model_factory=None, *, test=None):
    target = root / "results" / "development"
    target.mkdir(exist_ok=True, parents=True)
    prefix = f"round-{test}-" if test is not None else "round-"
    output = Path(mkdtemp(dir=target, prefix=prefix))
    print(f"Saving development measurement to {output}", flush=True)
    return run_series(datasets(root), output, 3, model_factory, test=test)
