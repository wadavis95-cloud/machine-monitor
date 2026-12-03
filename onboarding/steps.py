"""The six field operations. The two table operations live in layout.py."""

import re
from datetime import datetime

from .schema import Unsure, blank, iso_date, number

# Unit -> dimension, scale and offset to reach the common base for that dimension.
UNITS = {
    "C": ("temperature", 1, 0),
    "F": ("temperature", 5 / 9, -32 * 5 / 9),
    "K": ("temperature", 1, -273.15),
    "Pa": ("pressure", 1, 0),
    "kPa": ("pressure", 1000, 0),
    "bar": ("pressure", 100000, 0),
    "mm": ("length", 0.001, 0),
    "cm": ("length", 0.01, 0),
    "m": ("length", 1, 0),
    "s": ("duration", 1, 0),
    "min": ("duration", 60, 0),
    "h": ("duration", 3600, 0),
}


# Symbols retain their case (Pa and pA denote different quantities).
_UNIT_WORDS = {
    "C": "celsius centigrade degc °c",
    "F": "fahrenheit degf °f",
    "K": "kelvin kelvins",
    "Pa": "pascal pascals",
    "kPa": "kilopascal kilopascals",
    "bar": "bars",
    "mm": "millimetre millimetres millimeter millimeters",
    "cm": "centimetre centimetres centimeter centimeters",
    "m": "metre metres meter meters",
    "s": "second seconds sec secs",
    "min": "minute minutes mins",
    "h": "hour hours hr hrs",
}
_ALIASES = {
    word: symbol for symbol, words in _UNIT_WORDS.items() for word in words.split()
}


def canonical_unit(label):
    if isinstance(label, str):
        symbol = label.strip()
        if symbol in UNITS:
            return symbol
        return _ALIASES.get(symbol.casefold(), label)
    return label


def read_date(value, order, observations):
    if order == "iso":
        return iso_date(value)
    if not isinstance(value, str):
        raise TypeError("expected a slash date")
    pattern = "%d/%m/%Y" if order == "dmy" else "%m/%d/%Y"
    try:
        parsed = datetime.strptime(value, pattern).date()
    except ValueError:
        opposite = "%m/%d/%Y" if order == "dmy" else "%d/%m/%Y"
        datetime.strptime(value, opposite)  # Invalid in both orders is a bad row.
        raise Unsure(f"source date contradicts {order} order") from None
    if parsed.day > 12:
        observations.add("decisive date")
    elif parsed.day != parsed.month:
        observations.add("ambiguous date")
    return parsed.isoformat()


def change_type(value, to):
    if to == "number":
        return number(value)
    if to == "text" and type(value) in (str, int, float):
        return str(value)
    if to == "integer":
        if type(value) is int or (isinstance(value, float) and value.is_integer()):
            return int(value)
        if isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()):
            return int(value)
        raise ValueError("expected an integer")
    raise ValueError(f"expected {to}")


def source_names(match):
    source = match["source"]
    return source if isinstance(source, list) else [source]


def source_cells(row, names):
    return set().union(*(row.origins.get(name, ()) for name in names))


def header_units(cells):
    """Accept unit suffixes on original fields, such as pressure_bar or Temp (°F)."""
    labels = set()
    for _, _, name in cells:
        if any(sign in name for sign in "/*^"):
            continue  # Compound units have no conversion in this vocabulary.
        tokens = re.split(r"[\s_(\[°]+", name.rstrip(")]"))
        symbol = canonical_unit(tokens[-1])
        if symbol in UNITS:
            labels.add(symbol)
    return labels


def transform(match, row, observations):
    """Return the value and the original cells that supplied it."""
    names = source_names(match)
    values = [row.values.get(name) for name in names]
    cells = source_cells(row, names)
    if any(blank(value) for value in values):
        return None, cells
    value = values if isinstance(match["source"], list) else values[0]
    for step in match["steps"]:
        op = step["op"]
        if op == "rename":
            continue  # The match's target already supplies the new name.
        if op == "change_type":
            value = change_type(value, step["to"])
        elif op == "read_date":
            value = read_date(value, step["format"], observations)
        elif op == "translate_code":
            code = str(value)
            if code not in step["codes"]:
                raise Unsure(f"unknown code {code!r}")
            value = step["codes"][code]
            if (
                match["target"] == "unit"
                and canonical_unit(code) in UNITS
                and canonical_unit(value) in UNITS
                and canonical_unit(value) != canonical_unit(code)
            ):
                raise Unsure("changing the unit requires converting the quantity")
        elif op == "convert_unit":
            old, new = canonical_unit(step["from"]), canonical_unit(step["to"])
            # Original headers count as evidence. A plan-generated alias cannot.
            labels = header_units(cells)
            if "unit_field" in step:
                field = step["unit_field"]
                supported = canonical_unit(row.values.get(field)) == old and not (
                    labels - {old}
                )
                cells.update(row.origins.get(field, ()))
            else:
                supported = labels == {old}
            if not supported:
                raise Unsure(f"source does not confirm unit {old!r}")
            _, scale, offset = UNITS[old]
            _, out_scale, out_offset = UNITS[new]
            value = (number(value) * scale + offset - out_offset) / out_scale
        elif op == "split_combine":
            sep = step["separator"]
            if "index" in step and isinstance(value, str):
                pieces = value.split(sep)
                if step["index"] >= len(pieces):
                    raise ValueError("split field has too few pieces")
                value = pieces[step["index"]]
            elif (
                "index" not in step
                and isinstance(value, list)
                and all(isinstance(v, str) for v in value)
            ):
                value = sep.join(value)
            else:
                raise ValueError("expected text fields to split or combine")
    return value, cells
