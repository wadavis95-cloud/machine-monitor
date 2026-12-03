from onboarding.scorer import score


def graded(expected, proposed):
    key = {"fields": {"t": expected}, "needs_review": [], "critical_fields": []}
    return score(key, {"fields": {"t": proposed}})


def proposal(use, flagged=False):
    return {"uses": {use: []}, "flagged": flagged}


def test_do_nothing_plan_gets_zero_mapped_recall():
    truth = {f"note{i}": {"extra": []} for i in range(8)}
    truth.update(identifier={"machine.id": []}, subject={"machine.name": []})
    score = graded(truth, {k: proposal("extra") for k in truth})
    assert score["accuracy"] == 0.8
    assert score["mapped_fields"] == {
        "correct": 0,
        "expected": 2,
        "proposed": 0,
        "recall": 0.0,
        "precision": None,
    }


def test_mapped_counts_include_wrong_confident_and_exclude_abstentions():
    truth = {
        "a": {"extra": []},
        "b": {"report": []},
        "c": {"work.type": []},
        "d": {"work.id": []},
        "e": {"work.status": []},
        "f": {"work.summary": []},
        "g": {"join": [], "group": []},
        "h": {"group": []},
        "i": {"extra": []},
    }
    decisions = {
        "a": proposal("extra"),
        "b": proposal("machine.name"),
        "c": proposal("work.type"),
        "d": proposal("work.type"),
        "e": proposal("work.status", flagged=True),
        "g": {"uses": truth["g"], "flagged": False},
        "h": proposal("report"),
        "i": proposal("work.id", flagged=True),
    }
    assert graded(truth, decisions)["mapped_fields"] == {
        "correct": 2,
        "expected": 6,
        "proposed": 4,
        "recall": 2 / 6,
        "precision": 2 / 4,
    }


def test_only_extra_or_report_has_undefined_recall():
    s = graded({"surplus": {"report": []}}, {"surplus": proposal("machine.id")})
    assert s["mapped_fields"] == {
        "correct": 0,
        "expected": 0,
        "proposed": 1,
        "recall": None,
        "precision": 0.0,
    }
