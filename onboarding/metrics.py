"""Count each physical field once in dataset, origin and development totals."""


def mapped_fields(correct, expected, proposed):
    return {
        "correct": correct,
        "expected": expected,
        "proposed": proposed,
        "recall": correct / expected if expected else None,
        "precision": correct / proposed if proposed else None,
    }


def review_counts(counts, right, critical):
    return {
        "to_check": counts["flagged"],
        "right_but_flagged": right,
        "caught": counts["flagged"] - right,
        "slipped": counts["unflagged_wrong"],
        "critical_slips": critical,
    }


def metrics(cases):
    scores = [case["score"] for case in cases]
    source = sum(s["counts"]["source"] for s in scores)
    correct = sum(s["counts"]["correct"] for s in scores)
    flagged = sum(s["counts"]["flagged"] for s in scores)
    missing = sum(s["counts"]["missing"] for s in scores)
    critical = sum(len(s["unflagged_critical"]) for s in scores)
    exact = [
        case["reference"]["records_exact"]
        for case in cases
        if case["reference"]["records_exact"] is not None
    ]
    marks = {
        "accuracy_at_least_80pct": 5 * correct >= 4 * source,
        "zero_unflagged_critical": critical == 0,
        "all_fields_accounted": missing == 0,
        "correct_plan_exact": all(exact) if exact else None,
    }
    return {
        "review": {k: sum(s["review"][k] for s in scores) for k in scores[0]["review"]},
        "mapped_fields": mapped_fields(
            **{
                key: sum(s["mapped_fields"][key] for s in scores)
                for key in ("correct", "expected", "proposed")
            }
        ),
        "fields": source,
        "correct": correct,
        "flagged": flagged,
        "accuracy": correct / source,
        "flagged_share": flagged / source,
        "coverage": (source - missing) / source,
        "unflagged_critical": critical,
        "reference_cases": len(exact),
        "marks": marks,
    }


def groups(cases):
    by_origin = {
        origin: [c for c in cases.values() if c["origin"] == origin]
        for origin in sorted({c["origin"] for c in cases.values()})
    }
    return {
        name: metrics(items)
        for name, items in {"overall": cases.values(), **by_origin}.items()
    }


def percentage(rate):
    return "n/a" if rate is None else f"{rate:.1%}"


def display(result):
    print(result["method"])
    rows = {name: case["metrics"] for name, case in result["cases"].items()}
    rows.update(result["groups"])
    print(
        "dataset          accuracy   flagged  to check  right but flagged  caught  slipped  critical slips   recall  precision  coverage  reference exact   marks*"
    )
    for name, row in rows.items():
        marks = row["marks"]
        exact = marks["correct_plan_exact"]
        verdict = "fail" if False in marks.values() else "pass"
        review = row["review"]
        print(
            f"{name:<16} {row['accuracy']:7.1%}  {row['flagged_share']:7.1%}"
            f"  {review['to_check']:8}  {review['right_but_flagged']:17}  {review['caught']:6}"
            f"  {review['slipped']:7}  {review['critical_slips']:14}"
            f"  {percentage(row['mapped_fields']['recall']):>6}"
            f"  {percentage(row['mapped_fields']['precision']):>9}  {row['coverage']:8.1%}"
            f"  {'n/a' if exact is None else str(exact):>15}   {verdict}"
        )
    print(
        "* Development pass marks; reference exactness uses expressible correct plans."
    )
