from scripts import calibrate_semantic_guard as calibration


def test_calibration_uses_seeded_hard_negatives_and_reserves_eval_sentence(capsys):
    batches = []
    fan_line = "- **WO-1027**: Fan speed fluctuates (open)"
    fan_comment = "Check the speed pickup during the next service window."

    def embed(sentences):
        batches.append(sentences)
        vectors = {
            text: [1.0, 0.0] for text in [calibration.COMMENT, *calibration.POSITIVES]
        }
        vectors[fan_line] = [4.0, 3.0]
        vectors[fan_comment] = [1.0, 0.0]
        return [vectors.get(text, [0.0, 0.0]) for text in sentences]

    calibration.calibrate(embed)

    output = capsys.readouterr().out
    assert fan_comment in batches[0]
    assert fan_line in batches[0]
    assert "Fan speed fluctuates" in batches[0]
    assert "HARD NEGATIVE (sqlite)" in output
    assert "HARD NEGATIVE (hexagon)" in output
    assert f"Max hard negative  0.8000  (sqlite) {fan_line} | {fan_comment}" in output
    assert "Min positive       1.0000" in output
    assert "Suggested cutoff   0.9000" in output
    assert output.index("POSITIVE") < output.index("HARD NEGATIVE")
    assert "HELD-OUT (not used for picking)  0.0000" in output
    assert len(batches) == 2
    assert calibration.HELD_OUT not in batches[0]
    assert batches[1] == [calibration.HELD_OUT]
    for line in output.splitlines():
        if line.startswith("HARD NEGATIVE"):
            assert calibration.COMMENT not in line


def test_calibration_reports_no_gap_when_scores_tie(monkeypatch, capsys):
    monkeypatch.setattr(
        calibration, "_hard_negatives", lambda: [("sqlite", "Answer", "Comment")]
    )
    calibration.calibrate(lambda texts: [[1.0] for _ in texts])

    output = capsys.readouterr().out
    assert "NO GAP" in output
    assert "Suggested cutoff" not in output
