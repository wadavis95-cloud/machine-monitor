"""Read local exports without interpreting their names or values."""

import csv
import json
import sqlite3
from contextlib import closing
from math import isfinite
from pathlib import Path


class Table(list):
    """A normal row list that also remembers headers on an empty export."""

    def __init__(self, columns):
        super().__init__()
        self.columns = tuple(columns)


def field_names(rows):
    names = set(getattr(rows, "columns", ()))
    for row in rows:
        if isinstance(row, dict):
            names.update(row)
    return sorted(names)


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        try:
            header = next(reader, [])
            if not header or len(header) != len(set(header)):
                raise ValueError(f"{path.name}: missing or duplicate headers")
            rows = Table(header)
            for values in reader:
                if len(values) != len(header):
                    raise ValueError(
                        f"{path.name}:{reader.line_num}: wrong number of fields"
                    )
                rows.append(dict(zip(header, values, strict=True)))
        except csv.Error as exc:
            raise ValueError(f"{path.name}:{reader.line_num}: {exc}") from exc
    return rows


def unique_keys(pairs):
    result = {}
    for name, value in pairs:
        if name in result:
            raise ValueError(f"duplicate JSON key {name!r}")
        result[name] = value
    return result


def finite_float(token):
    value = float(token)
    if not isfinite(value):
        raise ValueError(f"non-finite number {token!r}")
    return value


def load_json(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(
            stream,
            object_pairs_hook=unique_keys,
            parse_constant=finite_float,
            parse_float=finite_float,
        )


def quoted(name):
    return '"' + name.replace('"', '""') + '"'


def read_sqlite(path):
    tables = {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("BEGIN")  # Read every table from the same snapshot.
        for schema, name, kind, _, without_rowid, _ in sorted(
            db.execute("PRAGMA table_list")
        ):
            if schema != "main" or name.startswith("sqlite_") or kind == "view":
                continue
            if kind != "table":
                raise ValueError(f"unsupported SQLite {kind} table {name!r}")
            columns = list(
                db.execute("SELECT name, pk FROM pragma_table_xinfo(?)", (name,))
            )
            rows = Table([column for column, _ in columns])
            # Row numbers are source references. Use physical rowid, or the declared
            # primary key for WITHOUT ROWID tables. Handle shadowed rowid aliases.
            names = {col.lower() for col in rows.columns}
            rowid = next(
                (alias for alias in ("rowid", "_rowid_", "oid") if alias not in names),
                None,
            )
            primary = [
                col for col, pk in sorted(columns, key=lambda pair: pair[1]) if pk
            ]
            order = [rowid] if rowid and not without_rowid else primary or rows.columns
            query = (
                f"SELECT * FROM {quoted(name)} ORDER BY {', '.join(map(quoted, order))}"
            )
            for index, values in enumerate(db.execute(query), 1):
                for col, value in zip(rows.columns, values, strict=True):
                    if isinstance(value, bytes) or (
                        isinstance(value, float) and not isfinite(value)
                    ):
                        raise ValueError(f"{name}[{index}].{col}: not a JSON scalar")
                rows.append(dict(zip(rows.columns, values, strict=True)))
            tables[name] = rows
    return tables


def read_source(path):
    """Read a CSV folder, a JSON row array / named tables, or a SQLite database."""
    path = Path(path)
    if path.is_dir():
        files = sorted(
            p for p in path.iterdir() if p.is_file() and p.suffix.lower() == ".csv"
        )
        if not files or len({p.stem for p in files}) != len(files):
            raise ValueError("CSV folder needs uniquely named CSV files")
        return {p.stem: read_csv(p) for p in files}
    if path.suffix.lower() == ".json":
        data = load_json(path)
        if isinstance(data, list):
            return {path.stem: data}
        if isinstance(data, dict) and all(isinstance(v, list) for v in data.values()):
            return data
        raise ValueError("expected a JSON row array or an object of table arrays")
    if path.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
        return read_sqlite(path)
    raise ValueError(f"unsupported source {path.name!r}")
