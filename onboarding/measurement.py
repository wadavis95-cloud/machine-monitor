"""Provenance and write-once storage for development measurements."""

import hashlib
import json
import math
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from .verification import check

PACKAGE = Path(__file__).resolve().parent


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def record_metadata():
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=PACKAGE.parent, text=True
    ).strip()
    return {"base_commit": commit, "started_utc": datetime.now(UTC).isoformat()}


def check_metadata(saved):
    check(re.fullmatch("[0-9a-f]{40}", saved["base_commit"]), "invalid base commit")
    check(
        datetime.fromisoformat(saved["started_utc"]).utcoffset() == UTC.utcoffset(None),
        "invalid UTC run timestamp",
    )
    for case in saved["cases"].values():
        seconds = case["proposal_seconds"]
        check(
            type(seconds) in (float, int) and math.isfinite(seconds) and seconds >= 0,
            "invalid proposal time",
        )


def save_first(path, result):
    path.parent.mkdir(exist_ok=True)
    with NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=path.parent, delete=False
    ) as stream:
        temporary = Path(stream.name)
        try:
            json.dump(result, stream, indent=2, ensure_ascii=False, allow_nan=False)
            stream.write("\n")
            stream.flush()
            # Publish all six together and preserve any earlier run.
            os.link(temporary, path)
        finally:
            temporary.unlink()
