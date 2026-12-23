from pathlib import Path

import pytest

from adv_detection.evaluator import RuleError, compile_rule, evaluate, load_rule
from adv_detection.inputs import fields, load_records

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_handwritten_sigma_on_zircolite():
    train = load_records(EXAMPLES / "train.jsonl")
    rule = load_rule(EXAMPLES / "baseline.yml")
    compiled = compile_rule(rule, fields(train))
    assert evaluate(compiled, train).model_dump() == {
        "detected": ["t1"],
        "missed": ["t2"],
        "flagged": ["t3"],
        "benign_clear": 2,
    }
    test = load_records(EXAMPLES / "held-out.jsonl")
    assert evaluate(compiled, test).model_dump() == {
        "detected": ["h1"],
        "missed": ["h2"],
        "flagged": ["h3"],
        "benign_clear": 1,
    }


def test_disallow_metadata_selection():
    rule = load_rule(EXAMPLES / "baseline.yml")
    rule.detection.selection["label"] = "malicious"
    with pytest.raises(RuleError):
        compile_rule(rule, {"Component", "Action", "Outcome"})


@pytest.mark.parametrize(
    "line",
    [
        '{"id":"a","label":"unknown","event":{"a":"x"}}',
        '{"id":"a","label":"benign","event":{"Row_ID":1}}',
        '{"id":"a","label":"benign","event":{"a":"x","a":"z"}}',
        '{"id":"a","label":"benign","event":{"a":"x","A":"z"}}',
        '{"id":"a","label":"benign","event":{"a":{"nested":1}}}',
        '{"id":"a","label":"benign","event":{"a.b":1}}',
        '{"id":"a","label":"benign","event":{"Label":"benign"}}',
        "not json",
        "",
    ],
)
def test_invalid_records(line, tmp_path):
    path = tmp_path / "log"
    path.write_text(line)
    with pytest.raises(ValueError):
        load_records(path)


def test_missing_fields_and_repeated_events(tmp_path):
    log = tmp_path / "log"
    log.write_text("""{"id":"a","label":"malicious","event":{"Message":"Clerk's note"}}
{"id":"b","label":"benign","event":{"Other":"separate"}}
{"id":"c","label":"benign","event":{"Message":"Clerk's note"}}
""")
    records = load_records(log)
    rule = load_rule(EXAMPLES / "baseline.yml")
    rule.detection.selection = {"Message|contains": "Clerk's"}
    compiled = compile_rule(rule, fields(records))
    assert evaluate(compiled, records).model_dump() == {
        "detected": ["a"],
        "missed": [],
        "flagged": ["c"],
        "benign_clear": 1,
    }
    assert evaluate(compiled, [records[1]]).benign_clear == 1


def test_engine_error_is_not_a_zero_hit_result(monkeypatch):
    from zircolite import ZircoliteCore

    def failed(core, rule):
        core.rules_in_error["test"] = "failed"
        return {}

    monkeypatch.setattr(ZircoliteCore, "execute_rule", failed)
    records = load_records(EXAMPLES / "train.jsonl")
    with pytest.raises(RuntimeError):
        evaluate(compile_rule(load_rule(EXAMPLES / "baseline.yml"), fields(records)), records)


@pytest.mark.parametrize(
    "suffix", ["title: Duplicate", "level: &x high", "unknown: key", "---\ntitle: Other"]
)
def test_reject_ambiguous_or_extra_yaml(tmp_path, suffix):
    rule = tmp_path / "rule"
    rule.write_text((EXAMPLES / "baseline.yml").read_text() + suffix)
    with pytest.raises(RuleError):
        load_rule(rule)
