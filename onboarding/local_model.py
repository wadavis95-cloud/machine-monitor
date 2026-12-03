"""Tool-free local Ollama adapter. Import the installed client only for live runs."""

MODEL = "qwen3:8b"
SETTINGS = {
    "stream": False,
    "think": False,
    "options": {"temperature": 0, "num_ctx": 16384, "num_predict": 8192},
}


class LocalModel:
    def __init__(self):
        from ollama import Client

        self.client = Client(
            host="http://127.0.0.1:11434", timeout=600, trust_env=False
        )

    def digest(self):
        for entry in self.client.list().models:
            if entry.model == MODEL and entry.digest:
                return entry.digest
        raise ValueError(f"local Ollama model {MODEL} is unavailable")

    def reply(self, messages, schema):
        response = self.client.chat(
            model=MODEL, messages=messages, format=schema, **SETTINGS
        )
        return response.model_dump(mode="json", exclude_none=True)
