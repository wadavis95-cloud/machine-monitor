"""Reserve a single held-out measurement after checking a private data snapshot."""

import hashlib
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .agent_data import datasets
from .verification import check


def clean_tree(repo):
    status = subprocess.check_output(
        [
            "git",
            "--no-optional-locks",
            "status",
            "--porcelain=v1",
            "--untracked-files=all",
        ],
        cwd=repo,
    )
    check(not status, "held-out run requires a clean Git tree")


def verified_copy(source, snapshot, pins):
    expected = sorted(
        line.strip()
        for line in pins.read_text().splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    )
    check(
        expected and all(re.fullmatch("[0-9a-f]{64}", h) for h in expected),
        "invalid held-out fingerprints",
    )
    check(
        source.is_dir() and not source.is_symlink(), "expected held-out data directory"
    )
    actual = []
    for folder, subdirs, files in source.walk():
        if "__pycache__" in subdirs:
            subdirs.remove("__pycache__")
        for name in files:
            if name == ".DS_Store":
                continue
            path = folder / name
            check(not path.is_symlink(), "symlink in held-out data")
            check(path.is_file(), "unexpected held-out file type")
            rel = path.relative_to(source)
            contents = path.read_bytes()
            actual.append(
                hashlib.sha256(rel.as_posix().encode() + b"\0" + contents).hexdigest()
            )
            target = snapshot / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(contents)
    check(sorted(actual) == expected, "held-out fingerprints differ")


def run_once(data, repo, pins, result, evaluate):
    check(not result.exists(), "held-out result already exists")
    clean_tree(repo)
    with TemporaryDirectory() as tmp:
        snapshot = Path(tmp)
        verified_copy(data, snapshot, pins)
        cases = datasets(snapshot, heldout=True)
        clean_tree(repo)
        # The mkdir is exclusive across processes. Even an interrupted run keeps its claim.
        result.mkdir()
        return evaluate(cases, result)
