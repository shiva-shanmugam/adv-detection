import json
from pathlib import Path

from adv_detection.evaluator import Sigma
from adv_detection.explain import explain_page
from adv_detection.history import event_page

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def row(event, outcome="detected"):
    label = "malicious" if outcome in ("detected", "missed") else "benign"
    return {"outcome": outcome, "line": json.dumps({"id": "e", "label": label, "event": event})}


def test_diagnostics_preserve_backend_semantics_and_types(tmp_path):
    path = tmp_path / "rule.yml"
    selection = {
        "Name|startswith": "Example",
        "Name|endswith": "Report",
        "Name|contains": ["Other", "Quarter"],
        "Count": 1152921504606846976,
    }
    rule = Sigma(
        title="test", logsource={"category": "application"}, detection={"selection": selection}
    )
    path.write_text(rule.yaml())
    item = row({"Name": "Example Quarterly Report", "Count": 1152921504606846976})
    data = explain_page(path, [item])
    assert data["conditions"][2]["expected"] == ['"Other"', '"Quarter"']
    assert all(x["passed"] for x in item["trace"])
    assert item["trace"][3]["actual"] == "1152921504606846976"
    for event, shown in [({}, None), ({"Count": None}, "null"), ({"Count": "12"}, '"12"')]:
        item = row({"Name": "Example Report", **event}, "missed")
        explain_page(path, [item])
        assert [x["passed"] for x in item["trace"]] == [True, True, False, False]
        assert item["trace"][3]["actual"] == shown


def test_history_explains_all_outcomes_without_changing_scores(tmp_path):
    path = tmp_path / "rule.yml"
    path.write_bytes((EXAMPLES / "baseline.yml").read_bytes())
    (tmp_path / "held-out.jsonl").write_bytes((EXAMPLES / "held-out.jsonl").read_bytes())
    score = tmp_path / "held-out.json"
    original = '{"detected":["h1"],"missed":["h2"],"flagged":["h3"],"benign_clear":1}'
    score.write_text(original)
    page = event_page(tmp_path, None, 0, 96, None)
    assert [i["outcome"] for i in page["items"]] == [
        "detected",
        "missed",
        "flagged",
        "benign_clear",
    ]
    assert [[t["passed"] for t in i["trace"]] for i in page["items"]] == [
        [True, True, True],
        [True, False, True],
        [True, True, True],
        [True, False, True],
    ]
    path.write_text(path.read_text().replace("Export", "Read"))
    item = event_page(tmp_path, None, 0, 1, None)["items"][0]
    assert item["outcome"] == "detected" and "trace" not in item and item["explanation_error"]
    path.write_text("invalid")
    assert event_page(tmp_path, None, 0, 1, None)["explanation_error"]
    path.unlink()
    path.symlink_to(EXAMPLES / "baseline.yml")
    assert event_page(tmp_path, None, 0, 1, None)["explanation_error"]
    assert score.read_text() == original


def test_warning_when_numeric_literal_loses_precision(tmp_path):
    path = tmp_path / "rule.yml"
    value = 9223372036854775807
    rule = Sigma(
        title="test",
        logsource={"category": "application"},
        detection={"selection": {"Count": value}},
    )
    path.write_text(rule.yaml())
    item = row({"Count": value}, "missed")
    assert explain_page(path, [item])["conditions"][0]["precision_warning"]
    assert item["trace"] == [{"actual": str(value), "passed": False}]
