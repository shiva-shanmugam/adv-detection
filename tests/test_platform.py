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
