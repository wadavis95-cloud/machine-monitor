"""Propose direct matches from schema words and observed profile types."""

import re
from dataclasses import dataclass

from .schema import OPTIONAL, REQUIRED, PlanError

ACCEPTED = {
    "text": {"string"},
    "date": {"string"},
    "id": {"string", "integer"},
    "number": {"integer", "number", "string"},
    "list": {"array"},
    "object": {"object"},
}


def words(name):
    name = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", name)
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return set(re.findall(r"[^\W_]+", name.casefold()))


def strength(column, kind, target, dtype):
    base = words(target)
    spellings = [base]
    if dtype == "id":
        spellings.append(base | {"id"})
    qualified = [s | {prefix} for s in spellings for prefix in (kind, kind + "s")]
    return max(
        ((s == column, len(s)) for s in spellings + qualified if s <= column),
        default=(),
    )


@dataclass(frozen=True)
class Choice:
    target: str | None
    rank: tuple
    reason: str


def choose_field(column, types, kind):
    targets = REQUIRED[kind] | OPTIONAL[kind]
    ranks = {t: strength(column, kind, t, dtype) for t, dtype in targets.items()}
    best = max(ranks.values())
    if not best:
        return Choice(None, (), "No matching target words. Preserve as extra.")
    names = [t for t in targets if ranks[t] == best]
    observed = set(types) - {"null"}
    compatible = [t for t in names if observed and observed <= ACCEPTED[targets[t]]]
    if len(compatible) == 1:
        target = compatible[0]
        return Choice(
            target, best, f"Name words and observed types support {kind}.{target}."
        )
    if compatible:
        return Choice(
            None, best, "Equally strong target names: " + ", ".join(compatible)
        )
    return Choice(
        None, best, f"Observed types {sorted(observed)} veto {', '.join(names)}."
    )


def recipe(table, fields):
    columns = {name: words(name) for name in sorted(fields)}
    choices, ranks = {}, {}
    for kind in REQUIRED:
        choices[kind] = {
            name: choose_field(tokens, fields[name]["types"], kind)
            for name, tokens in columns.items()
        }
        hits = {name: c.target for name, c in choices[kind].items() if c.target}
        targets = set(hits.values())
        qualifiers = {kind, kind + "s"}
        ranks[kind] = (
            bool(words(table) & qualifiers),
            len(targets & REQUIRED[kind].keys()),
            len(targets),
            sum(bool(columns[name] & qualifiers) for name in hits),
        )

    best = max(ranks.values())
    tied = [kind for kind in REQUIRED if ranks[kind] == best]
    kind = tied[0]
    claims = {}
    for choice in choices[kind].values():
        if choice.target:
            claims.setdefault(choice.target, []).append(choice.rank)

    matches = []
    for name, choice in choices[kind].items():
        target, reason = choice.target, choice.reason
        confidence = "no match"
        if len(tied) > 1 and any(choices[k][name].rank for k in tied):
            target, confidence, reason = (
                None,
                "unsure",
                "Table kind tied: " + ", ".join(tied),
            )
        elif target:
            competitors = claims[target]
            if choice.rank == max(competitors) and competitors.count(choice.rank) == 1:
                confidence = "sure"
            else:
                target, confidence, reason = (
                    None,
                    "unsure",
                    f"Columns compete for {kind}.{target}.",
                )
        elif choice.rank:
            confidence = "unsure"
        matches.append(
            {
                "source": name,
                "target": target,
                "confidence": confidence,
                "evidence": reason,
                "approved": False,
                "steps": [],
            }
        )
    return {"table": table, "kind": kind, "matches": matches}


def propose(profile):
    if not profile["tables"]:
        raise PlanError("source contains no tables")
    return {
        "approved": False,
        "records": [
            recipe(table, info["fields"])
            for table, info in sorted(profile["tables"].items())
        ],
    }
