from pathlib import Path

import pytest

from adv_detection.validation import validate

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"


def test_validation():
    result = validate(
        EX / "train.jsonl", EX / "held-out.jsonl", source="synthetic", rule=EX / "baseline.yml"
    )
    assert result["model_seconds"] is None
    assert result["recall"] == 0.5 and result["false_positive_rate"] == 0.5
    assert result["inputs"]["held_out"] != result["inputs"]["training"]
    with pytest.raises(ValueError):
        validate(EX / "train.jsonl", EX / "train.jsonl", source="unknown", rule=EX / "baseline.yml")


def test_audit_ignores_identity_and_field_order():
    from adv_detection.inputs import Record
    from adv_detection.quality import audit

    a = Record(id="a", label="malicious", event={"A": 1, "B": False})
    b = Record(id="b", label="benign", event={"B": False, "A": 1})
    c = Record(id="c", label="benign", event={"A": None})
    result = audit([a], [b, b, c])
    assert result["overlap"] == result["conflicts"] == 1
    assert result["held_out"] == dict(duplicates=1, single_class=True, missing={"A": 1, "B": 1})


def test_chunk_boundaries(monkeypatch):
    from adv_detection import evaluator
    from adv_detection.inputs import fields, load_records

    rows = load_records(EX / "train.jsonl")
    rule = evaluator.compile_rule(evaluator.load_rule(EX / "baseline.yml"), fields(rows))
    baseline = evaluator.evaluate(rule, rows)
    monkeypatch.setattr(evaluator, "BATCH_SIZE", 2)
    assert evaluator.evaluate(rule, rows) == baseline


def test_embedded_events_and_deep_objects(tmp_path):
    from adv_detection.inputs import advisory_text

    notice = tmp_path / "notice"
    for value in ('[{"event":{},"label":"benign"}]', '{"a":' * 40 + "1" + "}" * 40):
        notice.write_text(value)
        with pytest.raises(ValueError):
            advisory_text(notice)


def test_structural_grading():
    from adv_detection.analysis import grade
    from adv_detection.evaluator import load_rule

    rule = load_rule(EX / "baseline.yml")
    assert grade(rule)["score"] == 7
    rule.detection.selection = {"Action|contains": ["Read", "Read"]}
    assert grade(rule)["score"] == 4
    rule.detection.selection = {"Action": "*"}
    assert grade(rule)["score"] == 2
