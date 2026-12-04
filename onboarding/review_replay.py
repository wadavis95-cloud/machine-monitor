"""Check the review workload against the recorded field decisions during offline replay."""

from .scorer import score
from .verification import same


def verify_workload(key, prediction, tables, scored):
    # Grade just the candidates sent to the reviewer, as if their uses were confident.
    # A key that mandates review can still agree with the proposed use.
    candidates = {
        table: {
            field: {"uses": item["uses"], "flagged": False}
            for field, item in fields.items()
            if item["flagged"] and item.get("uses")
        }
        for table, fields in prediction["fields"].items()
    }
    right = score(key | {"needs_review": []}, {"fields": candidates}, tables)
    reviewed = sum(
        item["flagged"]
        for fields in prediction["fields"].values()
        for item in fields.values()
    )
    slips = sum(
        grade == "unflagged_wrong"
        for fields in scored["grades"].values()
        for grade in fields.values()
    )
    matching = right["counts"]["correct"]
    same(
        scored["review"],
        {
            "to_check": reviewed,
            "right_but_flagged": matching,
            "caught": reviewed - matching,
            "slipped": slips,
            "critical_slips": len(scored["unflagged_critical"]),
        },
        "review workload",
    )


def historical(values):
    """Remove only the additive review counts when comparing a pre-workload receipt."""
    return {key: value for key, value in values.items() if key != "review"}
