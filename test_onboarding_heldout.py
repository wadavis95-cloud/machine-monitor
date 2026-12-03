import hashlib
import json

import pytest

from onboarding import heldout
from onboarding.agent_runs import run_series
from onboarding.readers import load_json
from test_onboarding_agent_runs import Model

pytest_plugins = ("test_onboarding_benchmark",)


@pytest.fixture
def gate(export, monkeypatch):
    # Build a completely invented held-out folder. All manifest paths start at its root.
    data = export / "dev"
    info = load_json(export / "manifest.json")["example"]
    info.update(
        source="example/machines.json",
        key="example/key.json",
        sha256={"example/machines.json": info["sha256"]["machines.json"]},
    )
    (data / "manifest.json").write_text(json.dumps({"example": info}))
    pins = export / "pins.txt"
    lines = [
        hashlib.sha256(
            p.relative_to(data).as_posix().encode() + b"\0" + p.read_bytes()
        ).hexdigest()
        for p in data.rglob("*")
        if p.is_file()
    ]
    pins.write_text("# relative path, NUL, contents\n" + "\n".join(lines) + "\n")
    monkeypatch.setattr(heldout, "clean_tree", lambda repo: None)
    return data, export, pins, export / "result"


def test_heldout_root_paths_fingerprints_and_one_shot(gate):
    def evaluate(cases, out):
        assert cases["example"].root != gate[0]
        return run_series(cases, out, 1, Model, heldout=True)

    summary = heldout.run_once(*gate, evaluate)
    assert not summary["failed_cases"]
    assert set(summary["baseline_groups"]) == {"exact names", "name parts"}
    with pytest.raises(ValueError, match="already exists"):
        heldout.run_once(*gate, lambda *args: pytest.fail("held-out rerun"))


@pytest.mark.parametrize(
    "damage", ["rename", "contents", "missing", "extra", "symlink"]
)
def test_heldout_mismatches_refuse_before_model_or_result(gate, damage):
    data, _, _, result = gate
    path = data / "example/machines.json"
    if damage == "rename":
        path.rename(data / "another.json")
    elif damage == "contents":
        path.write_text("[]")
    elif damage == "missing":
        path.unlink()
    elif damage == "extra":
        (data / "extra.txt").write_text("another")
    else:
        (data / "other").symlink_to(path)
    with pytest.raises(ValueError, match="fingerprints differ|symlink"):
        heldout.run_once(
            *gate, lambda *args: pytest.fail("model called before fingerprint check")
        )
    assert not result.exists()


def test_heldout_interrupted_claim_blocks_another_invocation(gate):
    def crash(*args):
        raise KeyboardInterrupt()

    with pytest.raises(KeyboardInterrupt):
        heldout.run_once(*gate, crash)
    with pytest.raises(ValueError, match="already exists"):
        heldout.run_once(*gate, crash)


@pytest.mark.parametrize("status", [b"?? new\n", b" M x\n", b"M  y\n"])
def test_dirty_git_tree_refuses_before_reading_private_data(
    tmp_path, monkeypatch, status
):
    def git(command, cwd):
        assert "--untracked-files=all" in command and cwd == tmp_path
        return status

    monkeypatch.setattr(heldout.subprocess, "check_output", git)
    with pytest.raises(ValueError, match="clean Git tree"):
        heldout.run_once(
            tmp_path / "fake",
            tmp_path,
            tmp_path / "pins",
            tmp_path / "result",
            lambda *args: pytest.fail("dirty evaluation"),
        )


def test_fingerprints_skip_only_recording_exclusions(gate):
    data, *_ = gate
    nested = data / "example" / "__pycache__" / "nested"
    nested.mkdir(parents=True)
    (nested / "module.pyc").write_bytes(b"local cache")
    (data / ".DS_Store").write_bytes(b"finder")
    (data / "example" / ".DS_Store").write_bytes(b"finder")

    def inspect(cases, result):
        snapshot = cases["example"].root
        assert not list(snapshot.rglob("__pycache__"))
        assert not list(snapshot.rglob(".DS_Store"))
        assert cases["example"].source.is_file()

    heldout.run_once(*gate, inspect)


@pytest.mark.parametrize("name", [".DS_Store.bak", "other.pyc", "my__pycache__"])
def test_similar_names_are_still_fingerprinted(gate, name):
    (gate[0] / name).write_text("new")
    with pytest.raises(ValueError, match="fingerprints differ"):
        heldout.run_once(*gate, lambda *args: pytest.fail("unexpected run"))
