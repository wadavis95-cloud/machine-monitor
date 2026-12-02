"""Select the configured EAM for assistant runs and draft requests."""

import os
from pathlib import Path

from assistant.eam_contract import EAM
from assistant.hexagon_eam import HexagonEAM
from assistant.sqlite_eam import SQLiteEAM

DATA_DIR = Path(__file__).resolve().parents[1] / "data"


def load_eam_config(eam_path: Path | None = DATA_DIR / "eam.sqlite") -> dict:
    """Load the shared adapter and data settings without starting Flask."""
    return {
        "EAM_PATH": eam_path,
        "EAM_ADAPTER": os.environ.get("EAM_ADAPTER", "sqlite"),
        "HEXAGON_URL": os.environ.get("HEXAGON_URL", "http://127.0.0.1:5003"),
        "HEXAGON_API_KEY": os.environ.get("HEXAGON_API_KEY", "demo-key"),
        "ASSISTANT_DATA_DIR": DATA_DIR,
    }


def create_eam(config) -> EAM:
    name = config["EAM_ADAPTER"]
    if name == "sqlite":
        return SQLiteEAM(config["EAM_PATH"])
    if name == "hexagon":
        return HexagonEAM(config["HEXAGON_URL"], config["HEXAGON_API_KEY"])
    raise ValueError(f"Unknown EAM_ADAPTER: {name!r}. Choose sqlite or hexagon.")
