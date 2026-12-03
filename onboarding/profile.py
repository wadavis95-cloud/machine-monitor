"""Describe the entire export while exposing only a few example values per field."""

import json

from .readers import field_names
from .schema import blank

TYPES = {
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    list: "array",
    dict: "object",
    type(None): "null",
}


def profile(tables, sample_size=3):
    if type(sample_size) is not int or sample_size < 0:
        raise ValueError("sample_size must be a nonnegative integer")
    summaries, values, keys = {}, {}, []
    for table, rows in sorted(tables.items()):
        fields, likely_keys = {}, []
        for name in field_names(rows):
            samples, types, distinct = [], set(), set()
            blanks = 0
            for row in rows:
                if not isinstance(row, dict) or name not in row:
                    blanks += 1
                    continue
                value = row[name]
                types.add(TYPES[type(value)])
                if blank(value):
                    blanks += 1
                    continue
                # JSON identity keeps 1, true and "1" distinct and supports nested values.
                token = json.dumps(value, sort_keys=True, allow_nan=False)
                if token not in distinct and len(samples) < sample_size:
                    samples.append(value)
                distinct.add(token)
            fields[name] = {
                "types": sorted(types),
                "blank": blanks,
                "distinct": len(distinct),
                "samples": samples,
            }
            if types - {"null"} <= {"integer", "string"} and distinct:
                ref = (table, name)
                values[ref] = distinct
                if not blanks and len(distinct) == len(rows) and len(rows) >= 2:
                    likely_keys.append(name)
                    keys.append(ref)
        summaries[table] = {
            "row_count": len(rows),
            "fields": fields,
            "likely_keys": likely_keys,
        }
    # Hypotheses only: every observed nonblank foreign value must occur in the
    # other table's unique column, preserving type. No sampling is used here.
    links = [
        {"from": list(source), "to": list(target)}
        for source, domain in values.items()
        for target in keys
        if source[0] != target[0] and domain <= values[target]
    ]
    return {"tables": summaries, "links": links}
