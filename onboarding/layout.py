"""Carry original row and cell addresses through joins and pivots."""

from collections import defaultdict
from dataclasses import dataclass, field

from .schema import blank


@dataclass
class Row:
    values: dict
    origins: dict
    refs: set
    keys: set = field(default_factory=set)


def source_row(table, index, values):
    ref = (table, index)
    return Row(values, {key: {(*ref, key)} for key in values}, {ref})


def key(value):
    # A text ID such as "007" must survive both operations intact.
    if type(value) not in (str, int) or blank(value):
        raise ValueError("missing or invalid key")
    return value


def join(rows, tables, step, failures):
    table, right, left = step["table"], step["right"], step["left"]
    index = defaultdict(list)
    for n, values in enumerate(tables[table], 1):
        if not isinstance(values, dict):
            continue
        try:
            lookup_key = key(values.get(right))
        except ValueError as exc:
            failures.append(({(table, n)}, f"join {table}.{right}: {exc}"))
            continue
        index[lookup_key].append((n, values))
    joined = []
    for row in rows:
        try:
            lookup_key = key(row.values.get(left))
            hits = index.get(lookup_key, ())
            if len(hits) != 1:
                raise ValueError(
                    f"join {table}.{right} has {len(hits)} matches for {lookup_key!r}"
                )
        except ValueError as exc:
            failures.append((row.refs, str(exc)))
            continue
        n, values = hits[0]
        ref = (table, n)
        imported = {alias: values.get(name) for name, alias in step["fields"].items()}
        origins = {
            alias: {(*ref, name)}
            for name, alias in step["fields"].items()
            if name in values
        }
        keys = row.keys | row.origins[left] | {(*ref, right)}
        joined.append(
            Row(row.values | imported, row.origins | origins, row.refs | {ref}, keys)
        )
    return joined


def pivot(rows, step, failures):
    groups = defaultdict(list)
    by, label, value = step["group_by"], step["key"], step["value"]
    for row in rows:
        try:
            group = tuple(key(row.values.get(name)) for name in by)
        except ValueError as exc:
            failures.append((row.refs, f"rows_to_columns: {exc}"))
            continue
        groups[group].append(row)
    result = []
    for group, members in groups.items():
        values = dict(zip(by, group))
        origins = {
            name: set().union(*(r.origins[name] for r in members)) for name in by
        }
        keys = set().union(*origins.values(), *(r.keys for r in members))
        refs = set().union(*(r.refs for r in members))
        for row in members:
            tag = row.values.get(label)
            if not isinstance(tag, str) or tag not in step["columns"]:
                continue  # The original tag and value will appear together in extras.
            alias = step["columns"][tag]
            if alias in values:
                failures.append((refs, f"duplicate pivot key {tag!r}"))
                break
            values[alias] = row.values.get(value)
            origins[alias] = row.origins[label] | row.origins.get(value, set())
        else:
            result.append(Row(values, origins, refs, keys))
    return result


def prepare_rows(tables, recipe, failures, failed_steps=None):
    table = recipe["table"]
    rows = [
        source_row(table, i, values)
        for i, values in enumerate(tables[table], 1)
        if isinstance(values, dict)
    ]
    for index, step in enumerate(recipe.get("steps", [])):
        before = len(failures)
        if step["op"] == "join_tables":
            rows = join(rows, tables, step, failures)
        else:
            rows = pivot(rows, step, failures)
        if failed_steps is not None and len(failures) > before:
            failed_steps.append(index)
    return rows
