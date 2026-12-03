"""Propose direct matches using only table names, field names and the target schema."""

from collections import Counter

from .schema import OPTIONAL, REQUIRED, PlanError


def folded(name):
    return "".join(char for char in name.casefold() if char.isalnum())


def matches_for(kind, sources):
    targets = REQUIRED[kind] | OPTIONAL[kind]
    spellings = {}
    for target, datatype in targets.items():
        name = folded(target)
        for spelling in (name, kind + name):
            spellings[spelling] = target
        if datatype == "id" and target != "id":
            spellings[name + "id"] = target
    return {source: spellings.get(folded(source)) for source in sources}


def recipe(table, fields):
    candidates = {kind: matches_for(kind, fields) for kind in REQUIRED}

    def rank(kind):
        hits = set(candidates[kind].values()) - {None}
        return (
            folded(table) in (kind, kind + "s"),
            len(hits & REQUIRED[kind].keys()),
            len(hits),
        )

    best = max(map(rank, candidates))
    kinds = [kind for kind in candidates if rank(kind) == best]
    # Keep a tied recipe editable and flag every field affected by that choice.
    kind = kinds[0]
    proposals = candidates[kind]
    counts = Counter(proposals.values())
    matches = []
    for source, target in proposals.items():
        if target is None and any(candidates[k][source] for k in kinds):
            confidence, reason = "unsure", "Possible match in another tied table kind."
        elif target is None:
            confidence, reason = (
                "no match",
                "No matching target name. Preserve as extra.",
            )
        elif counts[target] > 1:
            target, confidence, reason = (
                None,
                "unsure",
                f"Names compete for {kind}.{target}.",
            )
        elif len(kinds) > 1:
            confidence, reason = "unsure", "Table kind tied: " + ", ".join(kinds)
        else:
            confidence, reason = "sure", f"Source name matches {kind}.{target}."
        matches.append(
            {
                "source": source,
                "target": target,
                "steps": [],
                "evidence": reason,
                "confidence": confidence,
                "approved": False,
            }
        )
    return {"table": table, "kind": kind, "matches": matches}


def propose(profile):
    if not profile["tables"]:
        raise PlanError("source contains no tables")
    return {
        "approved": False,
        "records": [
            recipe(table, sorted(info["fields"]))
            for table, info in sorted(profile["tables"].items())
        ],
    }
