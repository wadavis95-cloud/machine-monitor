"""Score saved decisions: python -m scripts.eval_onboarding KEY.json PREDICTION.json."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from onboarding.readers import load_json, read_source
from onboarding.scorer import score


def source_tables(key_path, source):
    folder = Path(key_path).resolve().parent
    manifest = folder.parent.parent / "manifest.json"
    if folder.parent.name == "dev" and manifest.is_file():
        case = load_json(manifest)[folder.name]
        pinned = folder / case["source"]
        if source and Path(source).resolve() != pinned.resolve():
            raise ValueError("source differs from the manifest")
        files = (
            [f for f in pinned.iterdir() if f.is_file() and f.suffix.lower() == ".csv"]
            if pinned.is_dir()
            else [pinned]
        )
        if {f.relative_to(folder).as_posix() for f in files} != case["sha256"].keys():
            raise ValueError("input files differ from the manifest")
        for name, digest in case["sha256"].items():
            if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                raise ValueError(f"source checksum mismatch: {name}")
        source = pinned
    return read_source(source) if source else None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("key")
    parser.add_argument("prediction")
    parser.add_argument(
        "--source",
        help="raw export for an ad hoc key; development cases use the manifest",
    )
    args = parser.parse_args()
    try:
        result = score(
            load_json(args.key),
            load_json(args.prediction),
            source_tables(args.key, args.source),
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"cannot score: {exc}\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
