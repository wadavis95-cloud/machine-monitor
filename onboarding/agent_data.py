"""Locate pinned inputs and keys without putting the keys into a model request."""

from dataclasses import dataclass
from pathlib import Path

from .measurement import sha256
from .readers import load_json, read_source
from .verification import check


def within(folder, relative):
    path = Path(relative)
    check(
        not path.is_absolute() and ".." not in path.parts,
        "expected a relative manifest path",
    )
    result = (folder / path).resolve()
    check(result.is_relative_to(folder.resolve()), "manifest path leaves data folder")
    return result


@dataclass
class Dataset:
    root: Path
    source: Path
    key: Path
    origin: str
    pins: dict | None

    def read(self):
        files = (
            [
                f
                for f in self.source.iterdir()
                if f.is_file() and f.suffix.lower() == ".csv"
            ]
            if self.source.is_dir()
            else [self.source]
        )
        hashes = {p.relative_to(self.root).as_posix(): sha256(p) for p in files}
        if self.pins is not None:
            check(hashes == self.pins, "source files or checksums differ from manifest")
        return read_source(self.source), hashes


def datasets(folder, heldout=False):
    folder = folder.resolve()
    manifest = load_json(folder / "manifest.json")
    cases = {}
    for name, info in manifest.items():
        base = folder if heldout else within(folder / "dev", name)
        key = info.get("key", f"{name}/key.json" if heldout else "key.json")
        source = within(base, info["source"])
        key_path = within(base, key)
        check(source != key_path, "source and key paths must differ")
        if heldout:
            check(
                source.exists() and key_path.is_file(),
                "held-out manifest input or key is missing",
            )
        cases[name] = Dataset(
            base, source, key_path, info["origin"], info.get("sha256")
        )
    check(cases, "empty dataset manifest")
    return cases
