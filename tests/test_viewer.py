from pathlib import Path

from streamlit.testing.v1 import AppTest

from adv_detection.run import run

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_viewer_reads_saved_results(tmp_path, monkeypatch):
    monkeypatch.setenv("ADV_RUNS", str(tmp_path))
    app = AppTest.from_file(str(ROOT / "viewer.py")).run(timeout=15)
    assert app.info and not app.exception
    folder = run(
        EXAMPLES / "train.jsonl",
        EXAMPLES / "held-out.jsonl",
        manual=EXAMPLES / "baseline.yml",
        output=tmp_path,
    )
    app.run(timeout=15)
    assert not app.exception and not app.error
    assert [m.value for m in app.metric] == ["1 / 2", "1 / 2", "1 / 2"]
    assert app.dataframe[0].value["Result"].tolist() == ["Selected"]
    assert (folder / "rule.yml").read_text().strip() in [block.value for block in app.code]
    (folder / "report.json").write_text("{")
    app.run(timeout=15)
    assert app.error and not app.exception
