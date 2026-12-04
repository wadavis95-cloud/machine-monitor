import json
from functools import partial

import httpx
import ollama
import pytest

from onboarding import agent_runs
from onboarding.agent_verify import verify_development
from onboarding.benchmark import ROOT
from onboarding.readers import load_json
from onboarding.schema import OPTIONAL, REQUIRED
from scripts import eval_onboarding as cli
from test_onboarding_agent import answer, decision

pytest_plugins = ("test_onboarding_benchmark",)


@pytest.mark.parametrize(
    "test, model, think",
    [
        (None, "qwen3:8b", False),
        ("A", "qwen3:8b", False),
        ("B", "qwen3:8b", True),
        ("C", "qwen3:14b", True),
        ("E", "qwen3:14b", True),
    ],
)
def test_development_request_and_saved_replies(export, monkeypatch, test, model, think):
    control = load_json(ROOT / "results/development/round-up829fe3/measurement.json")
    digests = {"qwen3:8b": "small-digest", "qwen3:14b": "large-digest"}
    requests = []
    thinking = "private scratch text from the fake model"

    def serve(request):
        if request.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"model": name, "digest": digest}
                        for name, digest in digests.items()
                    ]
                },
            )
        assert request.url.path == "/api/chat"
        body = json.loads(request.content)
        requests.append(body)
        question = json.loads(body["messages"][1]["content"])
        if question["phase"] == "kind":
            # Exercise the repair path as well as a valid constrained answer.
            result = {"kind": "machine" if "validator" in question else "invalid"}
        else:
            result = {name: decision(name) for name in question["fields"]}
        raw = answer(result)
        if body["think"]:
            raw["message"]["thinking"] = thinking
        return httpx.Response(200, json=raw)

    monkeypatch.setattr(
        ollama, "Client", partial(ollama.Client, transport=httpx.MockTransport(serve))
    )
    monkeypatch.setattr(
        cli, "development", partial(agent_runs.development, root=export)
    )
    args = ["eval_onboarding", "agent"]
    if test:
        args += ["--test", test]
    monkeypatch.setattr(cli.sys, "argv", args)
    cli.main()

    (folder,) = (export / "results/development").iterdir()
    meta = load_json(folder / "measurement.json")
    assert meta.get("test") == test
    assert meta["narrow_flags"] is (test == "E")
    assert (meta["model"], meta["digest"]) == (model, digests[model])
    assert meta["settings"] == control["settings"] | {"think": think}
    prompt = meta["prompt"]
    if test:
        prefix = control["prompt"] + "\nTarget meanings:\n"
        assert prompt.startswith(prefix)
        meanings, end = json.JSONDecoder().raw_decode(prompt[len(prefix) :])
        assert set(meanings) == set(REQUIRED)
        for kind, entry in meanings.items():
            assert entry["meaning"].strip()
            assert set(entry["fields"]) == REQUIRED[kind].keys() | OPTIONAL[kind].keys()
            assert all(meaning.strip() for meaning in entry["fields"].values())
        assert "pedestal_bay" in prompt[len(prefix) + end :]
    else:
        assert prompt == control["prompt"]
    assert len(requests) == 9
    for body in requests:
        assert body["model"] == model and body["think"] is think
        assert (
            body["stream"] is False
            and body["options"] == control["settings"]["options"]
        )
        assert body["messages"][0] == {"role": "system", "content": prompt}
        assert thinking not in str(body["messages"])
        assert body["format"]["type"] == "object" and not body.get("tools")
    for repeat in range(1, 4):
        run = folder / f"run-{repeat}"
        assert load_json(run / "run.json")["digest"] == digests[model]
        case = load_json(run / "1.json")
        assert case["metrics"]["accuracy"] == 1 and thinking not in str(case["plan"])
        events = [
            json.loads(line) for line in (run / "1.jsonl").read_text().splitlines()
        ]
        replies = [e["raw"]["message"] for e in events if e["event"] == "reply"]
        assert len(replies) == 3
        assert all(m.get("thinking") == (thinking if think else None) for m in replies)
    verify_development(export)
    if test == "E":
        receipt = folder / "run-1/1.json"
        altered = load_json(receipt)
        altered["score"]["review"]["right_but_flagged"] += 1
        receipt.write_text(json.dumps(altered))
        with pytest.raises(ValueError, match="saved score"):
            verify_development(export)


@pytest.mark.parametrize("args", [["agent", "--test", "D"], ["verify", "--test", "A"]])
def test_cli_rejects_invalid_experiment_selection(args, monkeypatch):
    monkeypatch.setattr(cli.sys, "argv", ["eval_onboarding", *args])
    with pytest.raises(SystemExit) as error:
        cli.main()
    assert error.value.code == 2
