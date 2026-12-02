from contextlib import closing
from pathlib import Path

import pytest

from assistant import eam, graph, tools
from assistant.drafts import build_draft_db, draft_path_for
from assistant.seed import build_eam
from loader import load_data

DATA_DIR = Path(__file__).with_name("data")


@pytest.fixture(autouse=True)
def offline_semantic_embeddings(monkeypatch):
    """Keep graph and scoring tests independent of the local Ollama server."""

    class NeutralEmbeddings:
        def __init__(self, *, model):
            pass

        def embed_documents(self, sentences):
            return [[0.0] for _ in sentences]

    monkeypatch.setattr(graph, "OllamaEmbeddings", NeutralEmbeddings)


@pytest.fixture
def ctx(tmp_path):
    db_path = tmp_path / "eam.sqlite"
    readings = load_data(DATA_DIR / "train_FD001.txt")
    predictions = eam.load_predictions(DATA_DIR / "predictions_FD001.csv")
    build_eam(db_path, readings, predictions, seed=0)
    build_draft_db(draft_path_for(db_path))
    return tools.load_context(db_path, DATA_DIR)


@pytest.fixture
def conn(ctx):
    with closing(eam.connect(ctx.db_path)) as connection:
        yield connection
