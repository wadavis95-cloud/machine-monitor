"""Field names and types for the five independent onboarding records."""

import re
from datetime import date, datetime
from math import isfinite


class PlanError(ValueError):
    """The plan needs correction or review before it can run."""


class Unsure(ValueError):
    """Source evidence calls the whole match into question."""


REQUIRED = {
    "machine": {"id": "id", "name": "text"},
    "work": {
        "id": "id",
        "machine": "id",
        "type": "text",
        "status": "text",
        "summary": "text",
    },
    "part": {"id": "id", "name": "text"},
    "schedule": {"machine": "id", "task": "text"},
    "reading": {
        "machine": "id",
        "measurement": "text",
        "value": "number",
        "time": "date",
    },
}

OPTIONAL = {
    "machine": {"location": "text", "parent": "id", "usage_counters": "object"},
    "work": {
        "opened": "date",
        "closed": "date",
        "people": "list",
        "parts": "list",
        "codes": "object",
    },
    "part": {
        "unit": "text",
        "stock": "number",
        "lead_time": "number",
        "cost": "number",
    },
    "schedule": {"due_date": "date", "interval": "text", "usage_trigger": "object"},
    "reading": {"unit": "text"},
}


# These quantities share their record with a unit label. Convert both together.
UNIT_QUANTITY = {"reading": "value", "part": "stock"}


def blank(value):
    return value is None or (isinstance(value, str) and not value.strip())


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise TypeError("expected a finite number")
    if isinstance(value, int):
        return value
    try:
        if isinstance(value, str) and value.strip().lstrip("+-").isdecimal():
            return int(value)
        result = float(value)
    except ValueError, OverflowError:
        raise ValueError("expected a finite number") from None
    if not isfinite(result):
        raise ValueError("expected a finite number")
    return result


def iso_date(value):
    if not isinstance(value, str):
        raise TypeError("expected an ISO date or timestamp")
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", value):
        raise Unsure("slash dates need a reviewed date order")
    # Keep date-only values as dates and preserve the offset of a timestamp.
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        return datetime.fromisoformat(value).isoformat()


def typed(value, kind):
    if kind == "id" and type(value) in (int, str):
        return str(value)
    if kind == "text" and isinstance(value, str):
        return value
    if kind == "date":
        return iso_date(value)
    if kind == "number":
        return number(value)
    if kind == "object" and isinstance(value, dict):
        return value
    if kind == "list" and isinstance(value, list):
        return value
    raise ValueError(f"expected {kind}")
