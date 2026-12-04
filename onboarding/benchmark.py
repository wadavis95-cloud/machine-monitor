"""Record a frozen development baseline once, then independently replay its evidence."""

from pathlib import Path
from time import perf_counter

from . import name_parts
from .baseline import propose
from .measurement import PACKAGE, check_metadata, record_metadata, save_first, sha256
from .metrics import groups, metrics
from .profile import profile
from .readers import load_json, read_source
from .review import field_decisions, inspect_matches
from .review_replay import historical, verify_workload
from .scorer import score
from .verification import check, same, verify_reference

ROOT = PACKAGE.parent / "evals" / "onboarding"
RESULT = Path("results/baseline.json")
RESULT_FILES = {
    "exact names": RESULT,
    "name parts": Path("results/baseline_name_parts.json"),
}
ORIGINAL_SHA256 = "1d9e455c8d33c035479f2fefaff00c4223114fdfaf66dd6302d3aa98131db3bc"
NAME_PARTS_SHA256 = "3fec24358a8e44e6763179625720eb550537ceeec9164b1aa8c2934220d123f5"


def implementation_hashes():
    # The keys are committed before measurement. The new matcher may still be
    # in the worktree, so a parent commit alone cannot identify the code run.
    return {
        name: sha256(PACKAGE / name)
        for name in (
            "baseline.py",
            "name_parts.py",
            "measurement.py",
            "profile.py",
            "readers.py",
            "schema.py",
            "plan.py",
            "converter.py",
            "accounting.py",
            "steps.py",
            "layout.py",
            "review.py",
            "review_replay.py",
            "equivalence.py",
            "scorer.py",
            "metrics.py",
            "verification.py",
            "benchmark.py",
        )
    }


def pinned_source(folder, case, source=None):
    pinned = folder / case["source"]
    check(
        not source or Path(source).resolve() == pinned.resolve(),
        "source differs from the manifest",
    )
    paths = (
        [f for f in pinned.iterdir() if f.is_file() and f.suffix.lower() == ".csv"]
        if pinned.is_dir()
        else [pinned]
    )
    checksums = {p.relative_to(folder).as_posix(): sha256(p) for p in paths}
    check(
        checksums.keys() == case["sha256"].keys(),
        "input files differ from the manifest",
    )
    check(checksums == case["sha256"], "source checksum mismatch")
    return read_source(pinned)


def grade(folder, case, tables, plan):
    check(
        plan["approved"] is False
        and all(m["approved"] is False for r in plan["records"] for m in r["matches"]),
        "expected a pre-review plan",
    )
    findings = inspect_matches(tables, plan)
    decisions = field_decisions(plan, findings)
    key_path = folder / "key.json"
    key = load_json(key_path)
    result = {
        "origin": case["origin"],
        "sha256": case["sha256"],
        "key_sha256": sha256(key_path),
        "plan": plan,
        "validation": findings,
        "prediction": decisions,
        "score": score(key, decisions, tables),
        "reference": verify_reference(tables, key),
    }
    result["metrics"] = metrics([result])
    verify_workload(key, decisions, tables, result["score"])
    return result


def benchmark(mode, root=ROOT, method="exact names", exact_supplement=None):
    manifest = load_json(root / "manifest.json")
    path = root / RESULT_FILES[method]
    saved = load_json(path) if mode == "verify" or path.exists() else None
    frozen = implementation_hashes()
    legacy = saved is not None and "method" not in saved
    archived = saved is not None and "review_version" not in saved
    if saved is not None:
        check_metadata(saved)
        if legacy:
            check(
                method == "exact names" and sha256(path) == ORIGINAL_SHA256,
                "original exact names measurement checksum mismatch",
            )
        else:
            same(saved["method"], method, "method")
        if archived:
            if not legacy:
                check(
                    method == "name parts" and sha256(path) == NAME_PARTS_SHA256,
                    "original name parts measurement checksum mismatch",
                )
            # Frozen receipts authenticate the original implementation hashes. Replay
            # still checks every decision with the historical validator settings.
            for name, digest in saved["implementation_sha256"].items():
                if name not in (
                    "scorer.py",
                    "metrics.py",
                    "benchmark.py",
                    "review.py",
                    "converter.py",
                    "layout.py",
                ):
                    same(frozen[name], digest, f"frozen {name}")
        else:
            same(saved["implementation_sha256"], frozen, "frozen implementation")
        same(sorted(saved["cases"]), sorted(manifest), "saved dataset list")

    matcher = propose if method == "exact names" else name_parts.propose
    metadata = record_metadata() if saved is None else saved
    cases = {}
    for name, case in sorted(manifest.items()):
        folder = root / "dev" / name
        tables = pinned_source(folder, case)
        if mode == "run":
            start = perf_counter()
            plan = matcher(profile(tables))
            seconds = perf_counter() - start
        else:
            plan = saved["cases"][name]["plan"]
        result = grade(folder, case, tables, plan)
        if saved is not None:
            prior = saved["cases"][name]
            compared = result
            if archived:
                compared = result | {
                    k: historical(result[k]) for k in ("score", "metrics")
                }
            if legacy:
                compared = compared | {
                    k: without_mapped_fields(compared[k]) for k in ("score", "metrics")
                }
            same(
                compared,
                {k: v for k, v in prior.items() if k != "proposal_seconds"},
                f"{name} saved results",
            )
            seconds = prior["proposal_seconds"]
        result["proposal_seconds"] = seconds
        cases[name] = result

    summary = groups(cases)
    same(implementation_hashes(), frozen, "implementation changed during run")
    measured = {
        "review_version": 1,
        "method": method,
        "base_commit": metadata["base_commit"],
        "started_utc": metadata["started_utc"],
        "implementation_sha256": saved["implementation_sha256"] if saved else frozen,
        "cases": cases,
        "groups": summary,
    }
    if exact_supplement is not None:
        measured["exact_names_supplement"] = exact_supplement
    if saved is None:
        save_first(path, measured)
    else:
        compared = (
            {n: historical(m) for n, m in summary.items()} if archived else summary
        )
        if legacy:
            compared = {n: without_mapped_fields(m) for n, m in compared.items()}
        same(compared, saved["groups"], "saved group scores")
        if exact_supplement is not None:
            same(
                exact_supplement,
                saved["exact_names_supplement"],
                "exact names mapped metrics",
            )
    return measured


def without_mapped_fields(metrics):
    return {key: value for key, value in metrics.items() if key != "mapped_fields"}


def compare_methods(mode, root=ROOT):
    # The historical artifact stays byte-identical. Bind the new derived metrics
    # to it in the second measurement, and check them on every replay.
    digest = sha256(root / RESULT)
    exact = benchmark(mode, root)
    supplement = {
        "result_sha256": digest,
        "datasets": {
            name: case["metrics"]["mapped_fields"]
            for name, case in exact["cases"].items()
        },
        "groups": {name: row["mapped_fields"] for name, row in exact["groups"].items()},
    }
    parts = benchmark(mode, root, "name parts", supplement)
    return exact, parts
