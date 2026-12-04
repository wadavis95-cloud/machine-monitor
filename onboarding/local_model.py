"""Tool-free local Ollama adapter. Import the installed client only for live runs."""

from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Experiment:
    model: str = "qwen3:8b"
    think: bool = False
    describe_targets: bool = False
    narrow_flags: bool = False

    def chat_settings(self):
        return {
            "stream": False,
            "think": self.think,
            "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 8192},
        }


ROUND_2 = Experiment()
A = replace(ROUND_2, describe_targets=True)
B = replace(A, think=True)
C = replace(B, model="qwen3:14b")
EXPERIMENTS = {"A": A, "B": B, "C": C, "E": replace(C, narrow_flags=True)}


class LocalModel:
    def __init__(self, experiment=ROUND_2):
        from ollama import Client

        self.experiment = experiment
        self.client = Client(
            host="http://127.0.0.1:11434", timeout=600, trust_env=False
        )

    def digest(self):
        for entry in self.client.list().models:
            if entry.model == self.experiment.model and entry.digest:
                return entry.digest
        raise ValueError(f"local Ollama model {self.experiment.model} is unavailable")

    def reply(self, messages, schema):
        response = self.client.chat(
            model=self.experiment.model,
            messages=messages,
            format=schema,
            **self.experiment.chat_settings(),
        )
        return response.model_dump(mode="json", exclude_none=True)
