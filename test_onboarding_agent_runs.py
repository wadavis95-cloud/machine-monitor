import json
import shutil

import pytest

from onboarding import agent_runs
from onboarding.agent_verify import verify_development
from onboarding.readers import load_json
from test_onboarding_agent import answer, decision

pytest_plugins = ("test_onboarding_benchmark",)


class Model:
    def __init__(self):
        self.calls = 0

    def digest(self):
        return "fixture-digest"

    def reply(self, messages, schema):
        if json.loads(messages[1]["content"])["phase"] == "kind":
            self.calls += 1
            if self.calls % 2 == 0:
                raise ConnectionError("lost local connection")
            return answer({"kind": "machine"})
        return answer(
            {
                "id": decision("id", evidence=f"attempt {self.calls}"),
                "name": decision("name"),
            }
        )


def test_three_runs_save_failures_score_missing_and_verify_offline(export, monkeypatch):
    manifest = load_json(export / "manifest.json")
    manifest["second"] = manifest["example"]
    shutil.copytree(export / "dev/example", export / "dev/second")
    (export / "manifest.json").write_text(json.dumps(manifest))
    summary = agent_runs.development(export, Model)
    (folder,) = (export / "results/development").iterdir()
    meta = load_json(folder / "measurement.json")
    assert (
        meta["prompt"]
        and meta["digest"] == "fixture-digest"
        and meta["model"] == "qwen3:8b"
    )
    assert meta["settings"]["think"] is False and meta["base_commit"]
    assert (
        summary["variants"]["example"]["plan"] == 3
        and summary["variants"]["example"]["score"] == 1
    )
    assert summary["failed_cases"] == [[i, "second"] for i in range(1, 4)]
    for i in range(1, 4):
        run = folder / f"run-{i}"
        assert load_json(run / "run.json")["repeat"] == i
        case = load_json(run / "2.json")
        assert case["plan"] is None and case["score"]["counts"]["missing"] == 2
        assert case["key_sha256"] and case["sha256"] and case["seconds"] >= 0
        assert load_json(run / "groups.json")["overall"]["coverage"] == 0.5
        events = [
            json.loads(line) for line in (run / "2.jsonl").read_text().splitlines()
        ]
        assert [e["event"] for e in events] == ["request", "model_error"]
    monkeypatch.setattr(
        agent_runs.agent, "propose", lambda *a: pytest.fail("verify called model")
    )
    verify_development(export)
    summary["variants"]["example"]["plan"] = 1
    (folder / "summary.json").write_text(json.dumps(summary))
    with pytest.raises(ValueError, match="run differences"):
        verify_development(export)


def test_partial_round_keeps_prior_receipt_and_raw_request(export):
    class Interrupted(Model):
        def reply(self, messages, schema):
            if self.calls and json.loads(messages[1]["content"])["phase"] == "kind":
                raise KeyboardInterrupt()
            return super().reply(messages, schema)

    with pytest.raises(KeyboardInterrupt):
        agent_runs.development(export, Interrupted)
    (directory,) = (export / "results/development").iterdir()
    assert load_json(directory / "run-1/1.json")["metrics"]["accuracy"] == 1
    assert json.loads((directory / "run-2/1.jsonl").read_text())["event"] == "request"
    verify_development(export)


def test_digest_failure_is_saved_before_inference(export):
    class Offline(Model):
        def digest(self):
            raise ConnectionError("absent")

        def reply(self, messages, schema):
            pytest.fail("inference without provenance")

    with pytest.raises(ConnectionError):
        agent_runs.development(export, Offline)
    (meta,) = (export / "results/development").glob("*/measurement.json")
    assert load_json(meta)["error"] == "absent"


def test_differences_identify_changed_physical_fields():
    a = {"prediction": {"fields": {"area": {"clock": {"flagged": True}}}}}
    b = {"prediction": {"fields": {"area": {"new": {"flagged": False}}}}}
    diff = agent_runs.differences([{"fixture": a}, {"fixture": b}, {"fixture": a}])
    assert diff["fixture"]["changed_fields_vs_first"] == {
        "2": [["area", "clock"], ["area", "new"]],
        "3": [],
    }


def test_cli_dispatches_development_agent_and_offline_verifier(
    export, monkeypatch, capsys
):
    from scripts import eval_onboarding as cli

    class Successful(Model):
        def reply(self, messages, schema):
            self.calls = 0
            return super().reply(messages, schema)

    monkeypatch.setattr(cli, "ROOT", export)
    monkeypatch.setattr(
        cli,
        "development",
        lambda **kw: agent_runs.development(export, Successful, **kw),
    )
    monkeypatch.setattr(cli.sys, "argv", ["eval_onboarding", "agent"])
    cli.main()
    assert "agent measurement complete" in capsys.readouterr().out
    # Use invented baseline artifacts too, so this CLI test operates only on fixtures.
    from onboarding.benchmark import benchmark, compare_methods

    benchmark("run", export)
    compare_methods("run", export)
    monkeypatch.setattr(
        cli, "compare_methods", lambda mode: compare_methods(mode, export)
    )
    monkeypatch.setattr(
        agent_runs.agent, "propose", lambda *args: pytest.fail("offline invoked agent")
    )
    monkeypatch.setattr(cli.sys, "argv", ["eval_onboarding", "verify"])
    cli.main()
    assert "verified 3 repetitions" in capsys.readouterr().out


def test_cli_completes_and_names_failed_datasets_each_run(export, monkeypatch, capsys):
    from scripts import eval_onboarding as cli

    # The second dataset loses its connection in each repetition.
    manifest = load_json(export / "manifest.json")
    manifest["second"] = manifest["example"]
    shutil.copytree(export / "dev/example", export / "dev/second")
    (export / "manifest.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(
        cli, "development", lambda **kw: agent_runs.development(export, Model, **kw)
    )
    monkeypatch.setattr(cli.sys, "argv", ["eval_onboarding", "agent"])
    cli.main()
    output = capsys.readouterr().out
    assert "agent measurement complete" in output
    (directory,) = (export / "results/development").iterdir()
    assert load_json(directory / "summary.json")["failed_cases"] == [
        [i, "second"] for i in (1, 2, 3)
    ]
    for i in (1, 2, 3):
        assert f"Failed dataset in run {i}: 'second'" in output
        assert (
            load_json(directory / f"run-{i}/2.json")["score"]["counts"]["missing"] == 2
        )


def test_cli_still_refuses_unverified_model_identity():
    from scripts.eval_onboarding import report_agent

    with pytest.raises(ValueError, match="digest changed"):
        report_agent(
            {"variants": {}, "model_error": "digest changed", "failed_cases": []}
        )
