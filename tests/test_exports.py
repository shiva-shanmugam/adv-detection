import json
from pathlib import Path

import pytest

from adv_detection.evaluator import Sigma, load_rule
from adv_detection.exports import ExportOptions, field_names, render

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def rule(selection):
    return Sigma(
        title="private title",
        logsource={"category": "application"},
        detection={"selection": selection},
    )


def test_export_selectors():
    sigma = rule(
        {
            "Kind": ["Open", "Edit"],
            "Count": 4,
            "Kind|startswith": "O.",
            "Path|endswith": ".txt",
            "Note|contains": 'a"b',
        }
    )
    assert field_names(sigma) == ["Kind", "Count", "Path", "Note"]
    result = render(sigma, ExportOptions(target="elastic", mapping={"Kind": "type.keyword"}))
    terms = json.loads(result["query"])["query"]["bool"]["filter"]
    assert terms[0] == {
        "bool": {
            "should": [{"term": {"type.keyword": "Open"}}, {"term": {"type.keyword": "Edit"}}],
            "minimum_should_match": 1,
        }
    }
    assert terms[1] == {"term": {"Count": 4}}
    assert terms[2]["wildcard"]["type.keyword"]["value"] == "O.*"
    assert terms[3]["wildcard"]["Path"]["value"] == "*.txt"
    assert terms[4]["wildcard"]["Note"]["value"] == '*a"b*'
    spl = render(sigma, ExportOptions(target="splunk", source="test_logs"))["query"]
    assert spl.startswith("""index="test_logs"
| where ('Kind' = "Open" OR 'Kind' = "Edit")
    AND ('Count' = 4)""")
    assert r"(?i)^O\\." in spl and r"(?i)\\.txt$" in spl and r"a\"b" in spl
    kql = render(sigma, ExportOptions(target="sentinel", source="Events_CL"))["query"]
    assert kql.startswith("""['Events_CL']
| where (['Kind'] == @"Open" or ['Kind'] == @"Edit")""")
    assert "['Count'] == 4" in kql and 'contains @"a""b"' in kql


@pytest.mark.parametrize("target", ["splunk", "elastic", "sentinel"])
def test_library_baselines(target):
    paths = list(EXAMPLES.glob("*/baseline.yml"))
    assert len(paths) == 5
    for path in paths:
        sigma = load_rule(path)
        output = render(sigma, ExportOptions(target=target))
        assert all(field in output["query"] for field in field_names(sigma))
        assert sigma.title not in output["query"]
        assert output["query"].startswith("{" if target == "elastic" else "| where ")
    for value in ("a*b", "?", 2**53):
        with pytest.raises(ValueError):
            render(rule({"Name": value}), ExportOptions(target=target))


def test_unsafe_or_ambiguous_mapping():
    sigma = rule({"Item": "x", "Actor": "y"})
    for mapping in ({"Actor": "bad name"}, {"Actor": "Item"}, {"Unknown": "Name"}):
        with pytest.raises(ValueError):
            render(sigma, ExportOptions(target="splunk", mapping=mapping))
    with pytest.raises(ValueError):
        render(rule({"Name": "a`b"}), ExportOptions(target="splunk"))
