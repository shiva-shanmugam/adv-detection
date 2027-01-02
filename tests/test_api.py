"""Exercise multipart validation, live state and real pipeline evaluation through FastAPI."""

import json
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from adv_detection import uploads
from adv_detection.api import create_app
from adv_detection.model import DRAFT, EXTRACT
from adv_detection.run import run

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ORIGIN = "http://127.0.0.1:8000"
FILES = {
    name: ("../../untrusted", (EXAMPLES / filename).read_bytes())
    for name, filename in [
        ("advisory", "brief.txt"),
        ("training", "train.jsonl"),
        ("held_out", "held-out.jsonl"),
    ]
}
FACTS = json.dumps({"product": "Vault", "versions": ["2.0"], "expected_log_traces": ["Export"]})


def term(field, *values):
    return {"field": field, "operator": "equals", "values": values}


FIRST = json.dumps(
    {"title": "First", "terms": [term("Action", "Export"), term("Outcome", "Allowed")]}
)
SECOND = json.dumps(
    {
        "title": "Second",
        "terms": [
            term("Action", "Export", "BulkExport"),
            term("Outcome", "Allowed"),
            term("Approval", "Missing"),
        ],
    }
)


class FakeModel:
    def __init__(self, *answers):
        self.calls = []
        self.answers = iter(answers)
        self.closed = Event()
        self.block = Event()
        self.block.set()
        self.entered = Event()

    def complete(self, instruction, data):
        self.calls.append((instruction, data))
        self.entered.set()
        assert self.block.wait(5)
        return next(self.answers)

    def close(self):
        self.closed.set()


@pytest.fixture
def model():
    return FakeModel(FACTS, FIRST, SECOND)


@pytest.fixture
def client(tmp_path, model):
    gguf = tmp_path / "model.gguf"
    gguf.touch()
    app = create_app(root=tmp_path / "runs", model_path=gguf, factory=lambda path: model)
    with TestClient(app, base_url=ORIGIN, headers={"x-adv-request": "1"}) as c:
        yield c


def start(client, files=FILES, tries=5):
    response = client.post(f"/api/runs?tries={tries}", files=files)
    assert response.status_code == 202, response.text
    return "/api/runs/" + response.json()["id"]


def finish(client, url):
    response = client.get(url + "/progress")
    assert response.headers["content-type"].startswith("text/event-stream")
    snapshots = [
        json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line
    ]
    return snapshots[-1]


def test_upload_preview_and_cleanup(client, tmp_path, model):
    text = "<b>local data</b>"
    response = client.post("/api/preview", files={**FILES, "advisory": ("any", text)})
    assert response.json()["advisory"]["text"] == text
    assert response.json()["training"]["malicious"] == 2
    assert response.json()["held_out"]["count"] == 4
    assert not list((tmp_path / "runs").iterdir())
    assert not (tmp_path / "untrusted").exists()
    assert not model.calls


@pytest.mark.parametrize(
    ("directory", "training", "held_out"),
    [
        ("exchange-inbox-rules", (64, 4), (32, 3)),
        ("aws-permission-changes", (48, 4), (24, 3)),
        ("windows-account-creation", (56, 4), (28, 3)),
        ("linux-privileged-groups", (40, 3), (20, 2)),
        ("m365-file-sharing", (60, 4), (30, 4)),
    ],
)
def test_library_case_uses_standard_preview(directory, training, held_out, client, model):
    files = {
        key: (name, (EXAMPLES / directory / name).read_bytes())
        for key, (name, _) in uploads.FILES.items()
    }
    response = client.post("/api/preview", files=files)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview["advisory"]["text"] == files["advisory"][1].decode()
    for key, counts in (("training", training), ("held_out", held_out)):
        assert (preview[key]["count"], preview[key]["malicious"]) == counts
    assert not model.calls
    assert client.get("/api/runs").json() == []


def test_api_preserves_isolation_and_matches_cli(client, tmp_path, model):
    held = (
        FILES["held_out"][1]
        .replace(b'"Items"', b'"SecretHeldField"')
        .replace(b'"h1"', b'"hidden-id"')
    )
    held = held.replace(b'"SecretHeldField":11', b'"SecretHeldField":"<strong>secret</strong>"')
    url = start(client, {**FILES, "held_out": ("held", held)})
    final = finish(client, url)
    assert final["status"] == "complete"
    assert [event["stage"] for event in final["events"]] == [
        "extract",
        "draft",
        "test",
        "scored",
        "revise",
        "test",
        "scored",
        "held_out",
    ]
    assert model.closed.is_set()
    assert [task for task, _ in model.calls] == [EXTRACT, DRAFT, DRAFT]
    for marker in ("SecretHeldField", "hidden-id", "<strong>secret</strong>"):
        assert marker not in json.dumps(model.calls)
        assert marker not in json.dumps(final)
    assert set(model.calls[1][1]) == {"advisory", "training_fields"}
    assert model.calls[2][1]["training_failures"]["missed_malicious"]["count"] == 1
    info = client.get(url).json()
    assert info["selected_attempt"] == 2
    assert info["advisory"]["product"] == "Vault"
    assert "+    Approval: Missing" in info["attempts"][1]["diff"]
    assert info["attempts"][1]["compared_to"] == 1
    run_dir = tmp_path / "runs" / info["id"]
    assert not (run_dir / "advisory.txt").exists()
    assert (run_dir / "held-out.jsonl").read_bytes() == held
    assert not (tmp_path / "untrusted").exists()
    download = client.get(url + "/rule")
    assert download.content == (run_dir / "rule.yml").read_bytes()
    assert "attachment" in download.headers["content-disposition"]
    cli = run(
        EXAMPLES / "train.jsonl",
        run_dir / "held-out.jsonl",
        manual=run_dir / "rule.yml",
        output=tmp_path,
    )
    assert (cli / "held-out.json").read_bytes() == (run_dir / "held-out.json").read_bytes()
    assert (cli / "attempt-01/training.json").read_bytes() == (
        run_dir / "attempt-02/training.json"
    ).read_bytes()
    page = client.get(url + "/events?limit=2").json()
    assert page["items"][0]["line"] == held.decode().splitlines()[0]
    assert page["items"][0]["id"] == "hidden-id"
    assert [c["field"] for c in page["conditions"]] == ["Action", "Outcome", "Approval"]
    assert all(t["passed"] for t in page["items"][0]["trace"])
    assert page["total"] == 4
    assert page["counts"] == info["held_out"]
    assert client.get(url + "/events?offset=2").json()["items"][0]["outcome"] == "benign_clear"
    rows = client.get(url + "/events?attempt=1&outcome=flagged").json()["items"]
    assert [r["id"] for r in rows] == ["t3"]
    assert len(rows[0]["trace"]) == 2
    miss = client.get(url + "/events?attempt=1&outcome=missed").json()["items"][0]
    assert miss["trace"][0] == {"passed": False, "actual": '"BulkExport"'}
    assert [task for task, _ in model.calls] == [EXTRACT, DRAFT, DRAFT]
    assert client.get("/api/runs").json()[0]["status"] == "complete"


def test_concurrent_run_is_rejected(client, model):
    model.block.clear()
    url = start(client)
    try:
        assert model.entered.wait(2)
        assert client.get("/api/status").json()["active"] == url.split("/")[-1]
        assert client.get(url).json()["events"] == [{"stage": "extract"}]
        assert client.post("/api/runs", files=FILES).status_code == 409
        assert (
            client.post(
                url + "/compare", content="rule", headers={"content-type": "text/plain"}
            ).status_code
            == 409
        )
        assert len(client.get("/api/runs").json()) == 1
    finally:
        model.block.set()
    assert finish(client, url)["status"] == "complete"
    assert client.get("/api/status").json()["active"] is None


def test_rejected_rules_do_not_produce_scores(client, model):
    model.answers = iter([FACTS, "invalid", "invalid"])
    url = start(client, tries=2)
    state = finish(client, url)
    assert state["status"] == "failed"
    assert state["error"] == "no valid candidate within the attempt limit"
    info = client.get(url).json()
    assert info["status"] == "failed" and info["failed_stage"] == "training"
    assert all(a["error"] for a in info["attempts"])
    assert info["held_out"] is None and info["rule"] is None
    assert client.get(url + "/rule").status_code == 404
    assert client.get(url + "/events").status_code == 404
    assert client.get("/api/status").json()["active"] is None


@pytest.mark.parametrize(
    ("field", "payload", "status"),
    [
        ("training", b"bad line", 422),
        ("held_out", FILES["training"][1], 422),
        ("advisory", FILES["held_out"][1], 422),
        ("advisory", b" " * 16385, 413),
        ("advisory", b"\xff", 422),
        ("training", b"", 422),
    ],
)
def test_invalid_upload(client, tmp_path, model, field, payload, status):
    for url in ["/api/preview", "/api/runs"]:
        response = client.post(url, files={**FILES, field: ("any", payload)})
        assert response.status_code == status
        assert response.json()["detail"]["field"] == field
    assert not model.calls and not list((tmp_path / "runs").iterdir())


def test_request_limits_and_local_boundary(client, monkeypatch, model):
    assert client.post("/api/runs?tries=6", files=FILES).status_code == 422
    assert client.post("/api/runs", files={"training": FILES["training"]}).status_code == 422
    assert client.get("/api/status", headers={"host": "outside.invalid"}).status_code == 403
    assert client.post("/api/runs", headers={"origin": "null"}, files=FILES).status_code == 403
    assert client.post("/api/runs", headers={"x-adv-request": ""}, files=FILES).status_code == 403
    monkeypatch.setattr(uploads, "MAX_BODY", 100)
    assert client.post("/api/preview", files=FILES).status_code == 413
    assert (
        client.post(
            "/api/preview",
            headers={"content-type": "multipart/form-data; boundary=A"},
            content=iter([b"--A\r\n", b"a" * 120]),
        ).status_code
        == 413
    )
    assert not model.calls


def test_legacy_run_and_incomplete_reports(client, tmp_path):
    root = tmp_path / "runs"
    folder = run(
        EXAMPLES / "train.jsonl",
        EXAMPLES / "held-out.jsonl",
        manual=EXAMPLES / "baseline.yml",
        output=root,
    )
    url = f"/api/runs/{folder.name}"
    info = client.get(url).json()
    assert info["mode"] == "manual" and not info["warnings"]
    assert not info["has_logs"]
    page = client.get(url + "/events").json()
    assert not page["has_logs"]
    assert [r["id"] for r in page["items"]] == ["h1", "h2", "h3", None]
    assert all(r["line"] is None for r in page["items"])
    (folder / "report.json").write_text("{")
    assert client.get("/api/runs").json()[0]["status"] == "unreadable"
    assert client.get(url).status_code == 422


def test_no_symlink_artifacts(client, tmp_path):
    root = tmp_path / "runs"
    folder = root / "20261223T181259Z-aaaaaaaaaa"
    folder.mkdir()
    (folder / "rule.yml").symlink_to(EXAMPLES / "baseline.yml")
    (root / "20261223T181259Z-bbbbbbbbbb").symlink_to(folder)
    assert client.get(f"/api/runs/{folder.name}/rule").status_code == 404
    assert client.get("/api/runs/20261223T181259Z-bbbbbbbbbb").status_code == 404
    assert client.get("/api/runs/no-such-run").status_code == 404
    assert len(client.get("/api/runs").json()) == 1


def test_missing_model(client, tmp_path):
    (tmp_path / "model.gguf").unlink()
    assert not client.get("/api/status").json()["model_ready"]
    assert client.post("/api/runs", files=FILES).status_code == 503
    assert client.get("/api/runs").json() == []


def test_worker_failure_is_saved_and_sanitized(tmp_path):
    def unavailable(path):
        raise RuntimeError("internal diagnostic for " + str(path))

    root = tmp_path / "runs"
    gguf = tmp_path / "model.gguf"
    gguf.touch()
    app = create_app(root=root, model_path=gguf, factory=unavailable)
    with TestClient(app, base_url=ORIGIN, headers={"x-adv-request": "1"}) as c:
        url = start(c)
        state = finish(c, url)
        assert state["status"] == "failed"
        assert "internal diagnostic" not in state["error"]
        data = c.get(url).json()
        assert data["failed_stage"] == "model setup"
        assert not data["held_out"]


def test_interrupted_web_run_is_not_reported_as_active(client, tmp_path):
    folder = tmp_path / "runs" / "20261223T181259Z-2222222222"
    folder.mkdir()
    (folder / "report.json").write_text(
        json.dumps(
            {
                "status": "running",
                "attempts": [],
                "started": "2026-12-23T18:12:59Z",
                "mode": "local LLM",
            }
        )
    )
    (folder / "progress.json").write_text(
        json.dumps({"events": [{"stage": "extract"}], "status": "running", "tries": 5})
    )
    url = "/api/runs/" + folder.name
    assert client.get("/api/runs").json()[0]["status"] == "interrupted"
    assert finish(client, url)["status"] == "interrupted"
    assert client.get("/api/status").json()["active"] is None


def test_invalid_progress_does_not_hide_saved_results(client, tmp_path):
    folder = run(
        EXAMPLES / "train.jsonl",
        EXAMPLES / "held-out.jsonl",
        manual=EXAMPLES / "baseline.yml",
        output=tmp_path / "runs",
    )
    (folder / "progress.json").write_text("{}")
    url = f"/api/runs/{folder.name}"
    data = client.get(url).json()
    assert data["held_out"]["detected"] == 1
    assert data["warnings"] == ["progress log unavailable"]
    assert client.get(url + "/progress").status_code == 422


def test_review_scope_persistence_and_isolation(client, tmp_path, model):
    url = start(client, tries=1)
    finish(client, url)
    folder = tmp_path / "runs" / url.split("/")[-1]
    originals = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    calls = json.dumps(model.calls)
    endpoint = url + "/reviews"
    note = "<b>approved audit</b> FIN-101"
    body = {"event_id": "h3", "previous": None, "decision": {"status": "exception", "note": note}}
    saved = client.post(endpoint, json=body)
    assert saved.status_code == 200
    assert client.post(endpoint, json=body).status_code == 409
    page = client.get(url + "/events?outcome=flagged").json()
    assert page["items"][0]["review"] == saved.json()
    assert page["reviewed"] == page["exceptions"] == 1
    assert client.get(url + "/events?attempt=1").json()["reviewed"] == 0
    assert client.post(endpoint + "?attempt=1", json=body).status_code == 422
    assert client.post(endpoint + "?attempt=1", json={**body, "event_id": "t3"}).is_success
    body["previous"] = saved.json()["updated"]
    body["decision"] = {"status": "investigating", "note": "pending verification"}
    changed = client.post(endpoint, json=body).json()
    assert changed["status"] == "investigating"
    assert client.get(url + "/events").json()["reviewed"] == 0
    assert client.post(
        endpoint, json={"event_id": "h3", "previous": changed["updated"], "decision": None}
    ).is_success
    assert client.get(url + "/events?outcome=flagged").json()["items"][0]["review"] is None
    assert client.get(url + "/events?attempt=1").json()["exceptions"] == 1
    assert json.dumps(model.calls) == calls and note not in calls
    assert all(p.read_bytes() == content for p, content in originals.items())


def test_review_rejects_invalid_inputs_and_preserves_corrupt_files(client, tmp_path):
    url = start(client, tries=1)
    finish(client, url)
    endpoint = url + "/reviews"
    body = {"event_id": "h3", "previous": None, "decision": {"status": "confirmed", "note": ""}}
    for event_id in ("h1", "h2", "h4", "../../elsewhere", "unknown"):
        assert client.post(endpoint, json={**body, "event_id": event_id}).status_code == 422
    for decision in [
        {"status": "exception", "note": "  "},
        {"status": "confirmed", "note": "x" * 1001},
        {"status": "invalid", "note": ""},
    ]:
        assert client.post(endpoint, json={**body, "decision": decision}).status_code == 422
    assert client.post(endpoint, json=body, headers={"x-adv-request": "0"}).status_code == 403
    assert client.post(endpoint, json={"data": "x" * 8192}).status_code == 413
    assert client.post(endpoint, content="wrong").status_code == 415
    path = tmp_path / "runs" / url.split("/")[-1] / "reviews.json"
    path.write_text("broken")
    assert client.post(endpoint, json=body).status_code == 422
    assert path.read_text() == "broken"
    assert client.get(url + "/events").json()["review_error"]
    path.unlink()
    path.symlink_to(path.parent / "report.json")
    assert client.post(endpoint, json=body).status_code == 422
    assert path.is_symlink()


def test_compare_frozen_run_without_model_or_writes(client, tmp_path, model):
    url = start(client)
    finish(client, url)
    folder = tmp_path / "runs" / url.split("/")[-1]
    original = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    calls = json.dumps(model.calls)
    assert client.get(url).json()["has_logs"]
    endpoint = url + "/compare"
    headers = {"content-type": "text/plain"}
    rule = (EXAMPLES / "baseline.yml").read_bytes()
    data = client.post(endpoint, content=rule, headers=headers).json()
    assert data["held_out"] == {
        "final": {"detected": 2, "missed": 0, "flagged": 0, "benign_clear": 2},
        "baseline": {"detected": 1, "missed": 1, "flagged": 1, "benign_clear": 1},
        "final_only": [1],
        "baseline_only": [2],
    }
    assert data["training"]["final_only"] == [1]
    assert data["training"]["baseline_only"] == [2]
    assert "-    Approval: Missing" in data["diff"]
    same = client.post(endpoint, content=original[folder / "rule.yml"], headers=headers).json()
    assert (
        not same["diff"]
        and not same["held_out"]["final_only"]
        and not same["training"]["baseline_only"]
    )
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == original
    assert json.dumps(model.calls) == calls


def test_compare_rejects_bad_inputs_and_incomplete_artifacts(client, tmp_path):
    url = start(client)
    finish(client, url)
    folder = tmp_path / "runs" / url.split("/")[-1]
    rule = (EXAMPLES / "baseline.yml").read_bytes()

    def send(data):
        return client.post(url + "/compare", content=data, headers={"content-type": "text/plain"})

    assert send(b"x" * 65537).status_code == 413
    for bad in (b"", b"!!tag invalid", b"\xff", rule.replace(b"Action:", b"UnknownField:")):
        assert send(bad).status_code == 422
    assert client.post(url + "/compare", json={}).status_code == 415
    log = folder / "held-out.jsonl"
    log.write_bytes(log.read_bytes().replace(b"h1", b"h999"))
    assert send(rule).status_code == 422
    log.unlink()
    assert send(rule).status_code == 422
    log.symlink_to(EXAMPLES / "held-out.jsonl")
    assert send(rule).status_code == 422


def test_export_uses_only_completed_final_rule(client, tmp_path, model):
    url = start(client)
    finish(client, url)
    folder = tmp_path / "runs" / url.split("/")[-1]
    endpoint = url + "/export"
    calls = json.dumps(model.calls)
    original = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    assert client.get(endpoint).json()["fields"] == ["Action", "Outcome", "Approval"]
    for target, suffix in [("splunk", "spl"), ("elastic", "json"), ("sentinel", "kql")]:
        result = client.post(
            endpoint, json={"target": target, "mapping": {"Action": "Operation"}}
        ).json()
        assert result["filename"] == f"rule-{target}.{suffix}"
        assert "Operation" in result["query"] and "BulkExport" in result["query"]
        assert "Items" not in result["query"] and "h1" not in result["query"]
    assert client.post(endpoint, json={"target": "other"}).status_code == 422
    assert (
        client.post(endpoint, json={"target": "sentinel", "source": "bad table"}).status_code == 422
    )
    assert client.post(endpoint, json={"target": "elastic", "query": "raw"}).status_code == 422
    assert client.post(endpoint, json={"target": "x" * 8192}).status_code == 413
    assert (
        client.post(
            endpoint, json={"target": "elastic"}, headers={"x-adv-request": "0"}
        ).status_code
        == 403
    )
    assert calls == json.dumps(model.calls)
    assert original == {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    path = folder / "rule.yml"
    path.write_text("changed")
    assert client.post(endpoint, json={"target": "elastic"}).status_code == 422
    path.unlink()
    path.symlink_to(folder / "attempt-02" / "rule.yml")
    assert client.get(endpoint).status_code == 404


def test_library_versions(client, tmp_path):
    url = start(client)
    finish(client, url)
    item = {"run": url.split("/")[-1], "name": "vault", "tags": ["test", "local"], "previous": 0}
    assert client.post("/api/library", json=item).status_code == 201
    assert client.post("/api/library", json=item).status_code == 409
    assert client.post("/api/library", json={**item, "previous": 1, "tags": []}).status_code == 201
    rows = client.get("/api/library").json()
    assert [v["version"] for v in rows] == [2, 1]
    assert rows[1]["tags"] == ["local", "test"]
    assert client.get("/api/library/vault/1").text == client.get(url + "/rule").text
    assert client.post("/api/library", json={**item, "name": "../bad"}).status_code == 422
    assert client.get("/api/library/vault/3").status_code == 404
    (tmp_path / "runs" / "library.json").write_text("bad")
    assert client.get("/api/library").status_code == 422


def test_techniques_are_optional_and_validated(client):
    url = start(client)
    finish(client, url)
    item = {"run": url.split("/")[-1], "name": "vault", "tags": [], "previous": 0}
    assert "T1114.003" in client.get("/api/techniques").json()
    assert client.post("/api/library", json={**item, "techniques": ["unknown"]}).status_code == 422
    assert client.post("/api/library", json={**item, "techniques": ["T1098"]}).status_code == 201
    assert "privilege escalation" in client.get("/api/library").json()[0]["mappings"][0]


def test_regression_on_saved_runs(client, model):
    first = start(client, tries=1)
    finish(client, first)
    model.answers = iter([FACTS, FIRST, SECOND])
    second = start(client)
    finish(client, second)
    before = json.dumps(model.calls)
    item = {"name": "v", "run": first.split("/")[-1], "tags": [], "previous": 0}
    client.post("/api/library", json=item).raise_for_status()
    url = "/api/library/v/1/regression"
    result = client.post(url, json={"runs": [item["run"], second.split("/")[-1], "missing"]}).json()
    assert result[0]["training"]["new_misses"] == 0
    assert result[1]["held_out"]["miss_ids"] == ["h2"]
    assert result[1]["held_out"]["flag_ids"] == ["h3"]
    assert "error" in result[2]
    assert client.post(url, json={"runs": []}).status_code == 422
    assert json.dumps(model.calls) == before


def test_analyst_report(client, model):
    from io import BytesIO

    from pypdf import PdfReader

    url = start(client, tries=1)
    finish(client, url)
    client.post(
        url + "/reviews",
        json={
            "event_id": "h3",
            "decision": {"status": "exception", "note": "PRIVATE_APPROVAL"},
            "previous": None,
        },
    ).raise_for_status()
    calls = json.dumps(model.calls)
    response = client.get(url + "/report.pdf")
    assert response.headers["content-type"] == "application/pdf"
    pages = PdfReader(BytesIO(response.content)).pages
    assert len(pages) == 2
    text = pages[0].extract_text()
    assert "missed 1 of 2 malicious events" in text
    assert "Business exceptions  1" in text and "50.0%" in text
    assert "PRIVATE_APPROVAL" not in text and "Items" not in text
    assert "Action: Export" in pages[1].extract_text()
    assert json.dumps(model.calls) == calls


def test_benchmarks_are_serial_and_isolated(tmp_path, monkeypatch):
    import time

    primary = tmp_path / "a.gguf"
    primary.touch()
    other = tmp_path / "b.gguf"
    other.touch()
    monkeypatch.setenv("ADV_BENCH_MODELS", json.dumps({"second": str(other)}))
    models = []

    def factory(path):
        model = FakeModel(
            FACTS,
            json.dumps(
                {
                    "title": "Kiosk",
                    "terms": [
                        term("EventID", "4720"),
                        term("AssetType", "Kiosk"),
                        term("CreatorType", "Human"),
                    ],
                }
            ),
        )
        if not models:
            model.block.clear()
        models.append(model)
        return model

    app = create_app(root=tmp_path / "runs", model_path=primary, factory=factory)
    with TestClient(app, base_url=ORIGIN, headers={"x-adv-request": "1"}) as c:
        url = "/api/benchmarks"
        plan = {
            "models": ["default", "second"],
            "scenario": "windows-account-creation",
            "repeats": 2,
        }
        assert c.post(url, json={**plan, "models": ["/tmp/gguf"]}).status_code == 422
        assert c.post(url, json=plan).status_code == 202
        try:
            assert c.post(url, json=plan).status_code == 409
            assert c.post("/api/runs", files=FILES).status_code == 409
        finally:
            models[0].block.set()
        for _ in range(200):
            if not c.get("/api/status").json()["benchmark"]:
                break
            time.sleep(0.02)
        results = c.get(url).json()
        assert str(tmp_path) not in json.dumps(results)
        batch = results["batches"][0]
        assert batch["status"] == "complete"
        assert [t["variant"] for t in batch["trials"]] == [1, 1, 1, 1]
        assert all(t["counts"]["detected"] == 3 for t in batch["trials"])
        assert c.get("/api/runs").json() == []
        ids = [
            json.loads(line)["id"]
            for line in (EXAMPLES / plan["scenario"] / "held-out.jsonl").read_text().splitlines()
        ]
        assert len(models) == 4
        for model in models:
            assert model.closed.is_set()
            assert all(key not in json.dumps(model.calls) for key in ids)


def test_imported_advisory_isolation(client, model):
    config = {
        "operator": "AND",
        "nodes": [
            {
                "negate": False,
                "cpeMatch": [
                    {
                        "vulnerable": True,
                        "criteria": "cpe:2.3:a:fixture:vault:*:*:*:*:*:*:*:*",
                        "versionEndExcluding": "2.4",
                    }
                ],
            }
        ],
    }
    docs = [
        {
            "cve": {
                "id": "CVE-2099-1001",
                "descriptions": [{"lang": "en", "value": "selected notice"}],
                "configurations": [config],
            }
        },
        {"cve": {"id": "CVE-2099-1002", "descriptions": [{"lang": "en", "value": "other notice"}]}},
    ]
    data = client.post("/api/import/advisory", json={"vulnerabilities": docs}).json()
    assert len(data["records"]) == 2
    text = data["records"][0]["text"]
    assert json.dumps(config) in text
    assert not model.calls
    held = FILES["held_out"][1].replace(b'"Items"', b'"HeldMarker"')
    result = finish(
        client, start(client, {**FILES, "advisory": ("notice", text), "held_out": ("held", held)})
    )
    assert result["status"] == "complete"
    assert model.calls[0] == (EXTRACT, {"advisory": text})
    assert "HeldMarker" not in json.dumps(model.calls)
    assert "other notice" not in json.dumps(model.calls)


def test_vendor_notice_example(client, model):
    data = client.post(
        "/api/import/advisory", content=(EXAMPLES / "vendor-advisory.json").read_bytes()
    ).json()
    text = data["records"][0]["text"]
    assert data["source"] == "vendor json"
    assert all(item in text for item in ("Orchard Vault", "2.0–2.3", "Action Export"))
    result = client.post("/api/preview", files={**FILES, "advisory": ("advisory.txt", text)})
    assert result.json()["advisory"]["text"] == text
    assert not model.calls


def test_correlate_split(client, model):
    url = start(client)
    finish(client, url)
    query = dict(
        split="training",
        group="Component",
        field="Action",
        first="Export",
        second="BulkExport",
        window=1,
    )
    data = client.post(url + "/correlate", json=query).json()
    assert data["matches"] == [dict(first="t1", second="t2", distance=1, group="Vault")]
    assert (
        client.post(url + "/correlate", json={**query, "split": "held-out"}).json()["matches"][0][
            "first"
        ]
        == "h1"
    )
    assert client.post(url + "/correlate", json={**query, "time": "Missing"}).status_code == 422
    assert len(model.calls) == 3


def test_sequence_time_and_identity():
    from adv_detection.analysis import Sequence, correlate
    from adv_detection.inputs import Record

    query = Sequence(
        split="training", group="User", field="Action", first="a", second="b", time="Time", window=2
    )
    rows = [
        Record(id=str(i), label="benign", event=dict(User=u, Action=a, Time=t))
        for i, (u, a, t) in enumerate(
            [
                ("u", "b", "2026-01-01T00:00:03Z"),
                ("v", "a", "2026-01-01T00:00:02Z"),
                ("u", "a", "2026-01-01T01:00:01+01:00"),
                ("u", "b", "invalid"),
                ("u", "b", "2026-01-01T00:00:04Z"),
            ]
        )
    ]
    assert correlate(rows, query) == dict(
        count=1, skipped=1, matches=[dict(first="2", second="0", distance=2, group="u")]
    )


def test_timeline_and_notes(client, model):
    url = start(client)
    finish(client, url)
    query = {"split": "training", "outcome": "detected"}
    assert client.post(url + "/timeline", json=query).json()["total"] == 2
    edit = dict(
        split="training", event_id="t1", text="<b>check case</b>", pinned=True, previous=None
    )
    saved = client.post(url + "/notes", json=edit).json()
    assert client.post(url + "/notes", json=edit).status_code == 409
    assert client.post(url + "/notes", json={**edit, "split": "held-out"}).status_code == 404
    result = client.post(url + "/timeline", json={**query, "pinned": True, "text": "CASE"}).json()
    assert result["total"] == 1 and result["items"][0]["note"] == saved
    assert (
        client.post(
            url + "/notes", json={**edit, "text": "", "pinned": False, "previous": saved["updated"]}
        ).json()
        is None
    )
    assert len(model.calls) == 3


def test_optimize_training_only(client, model, tmp_path):
    url = start(client)
    finish(client, url)
    folder = tmp_path / "runs" / url.split("/")[-1]
    original = (folder / "rule.yml").read_bytes()
    (folder / "held-out.jsonl").unlink()
    result = client.post(url + "/optimize").json()
    assert result["counts"]["detected"] == 2
    assert {v["removed"]: v["new_flags"] for v in result["variants"]} == {
        "Action": 1,
        "Outcome": 1,
        "Approval": 1,
    }
    assert (folder / "rule.yml").read_bytes() == original
    assert len(model.calls) == 3


def test_redundancy_on_training_sample(client, model):
    model.answers = iter(
        [
            FACTS,
            json.dumps(
                {"title": "broad", "terms": [term("Component", "Vault"), term("Action", "Export")]}
            ),
        ]
    )
    url = start(client, tries=1)
    finish(client, url)
    result = client.post(url + "/optimize").json()
    assert result["missed"] == ["t2"]
    assert result["flagged"] == ["t3", "t4"]
    assert next(v for v in result["variants"] if v["removed"] == "Component")["same"]


def test_batch_serial_validation_and_failures(client, model):
    from time import sleep

    files = {f"{i}-{k}": v for i in range(2) for k, v in FILES.items()}
    url = "/api/batches?cases=2"
    invalid = client.post(url, files={**files, "1-held_out": ("bad", "{}")})
    assert invalid.status_code == 422 and "case 2" in invalid.json()["detail"]
    assert not model.calls and not client.get("/api/runs").json()
    model.answers = iter(["invalid", FACTS, FIRST, SECOND])
    model.block.clear()
    try:
        job = client.post(url, files=files)
        assert job.status_code == 202
        assert model.entered.wait(3)
        assert client.get("/api/status").json()["batch"] == job.json()["id"]
        assert client.post("/api/runs", files=FILES).status_code == 409
        assert client.post(url, files=files).status_code == 409
    finally:
        model.block.set()
    for _ in range(100):
        if not client.get("/api/status").json()["batch"]:
            break
        sleep(0.05)
    cases = client.get("/api/batches").json()[0]["cases"]
    assert [c["status"] for c in cases] == ["failed", "complete"]
    assert len(client.get("/api/runs").json()) == 2
    assert "h1" not in json.dumps(model.calls)


def test_collection_roundtrip(client, tmp_path):
    from io import BytesIO
    from zipfile import ZipFile

    from adv_detection.collection import check

    url = start(client)
    finish(client, url)
    run = url.split("/")[-1]
    assert (
        client.post(
            "/api/library", json=dict(name="rule", run=run, tags=[], previous=0)
        ).status_code
        == 201
    )
    out = tmp_path / "collection"
    with ZipFile(BytesIO(client.get("/api/collection.zip").content)) as bundle:
        assert sorted(bundle.namelist()) == ["collection.json", "rule-v1.yml"]
        bundle.extractall(out)
    results = check(out, tmp_path / "runs")
    assert len(results) == 2 and all(r["flags"] == r["misses"] == 0 for r in results)
    (out / "rule-v1.yml").write_bytes((EXAMPLES / "baseline.yml").read_bytes())
    assert all(r["flags"] and r["misses"] for r in check(out, tmp_path / "runs"))
    (out / "extra.yml").touch()
    with pytest.raises(ValueError):
        check(out, tmp_path / "runs")


def test_reject_embedded_event_before_extraction(client, model):
    notice = b"vendor text\n" + FILES["held_out"][1].splitlines()[0] + b"\nother text"
    for url in ("/api/preview", "/api/runs"):
        assert client.post(url, files={**FILES, "advisory": ("notice", notice)}).status_code == 422
    assert not model.calls
    assert client.get("/api/status").headers["cross-origin-resource-policy"] == "same-origin"


def test_knowledge_has_no_logs(client, model):
    url = start(client)
    finish(client, url)

    def find(text):
        return client.post("/api/knowledge", json={"text": text}).json()

    assert find("Vault")["items"][0]["run"] == url.split("/")[-1]
    assert not find("h1")["items"]
    assert len(model.calls) == 3


def test_recommend_replays_training_only(client, model, tmp_path):
    url = start(client)
    finish(client, url)
    source = url.split("/")[-1]
    assert (
        client.post(
            "/api/library", json=dict(name="vault", run=source, tags=["vault"], previous=0)
        ).status_code
        == 201
    )
    assert client.post(url + "/recommend").json()["eligible"] == 0
    model.answers = iter([FACTS, FIRST, SECOND])
    other = start(client)
    finish(client, other)
    (tmp_path / "runs" / other.split("/")[-1] / "held-out.jsonl").unlink()
    result = client.post(other + "/recommend").json()["items"][0]
    assert result["counts"]["detected"] == 2 and result["source"] == source
    assert len(model.calls) == 6


def test_noise_requires_training_reviews(client, model):
    url = start(client, tries=1)
    finish(client, url)

    def suggestions():
        return client.post(url + "/optimize").json()["noise"]

    assert suggestions()["reviewed"] == 0
    decision = {
        "event_id": "t3",
        "previous": None,
        "decision": {"status": "confirmed", "note": "analyst only"},
    }
    client.post(url + "/reviews?attempt=1", json=decision).raise_for_status()
    trial = suggestions()["suggestions"][0]
    assert trial["field"] == "Approval" and trial["removed"] == 1
    assert trial["counts"]["detected"] == 1
    assert "analyst only" not in json.dumps(model.calls)


def test_center(client):
    assert client.get("/api/overview").json()["runs"] == 0
    url = start(client, tries=1)
    finish(client, url)
    data = client.get("/api/overview").json()
    assert data["completed"] == 1 and data["pending"] == 1 and data["missed"] == 1
    assert len(data["issues"]) == 2 and "event" not in data


def test_project_namespaces_and_worker(client, model, tmp_path):
    assert client.post("/api/projects", json={"name": "../escape"}).status_code == 422
    assert client.post("/api/projects", json={"name": "east"}).status_code == 201
    prefix = "/api/project/east"
    assert client.get(prefix + "/runs").json() == []
    model.block.clear()
    try:
        job = client.post(prefix + "/runs", files=FILES)
        assert job.status_code == 202, job.text
        assert model.entered.wait(5)
        assert client.get("/api/status").json()["other_busy"]
        assert client.post("/api/runs", files=FILES).status_code == 409
        assert not client.get("/api/runs").json()
    finally:
        model.block.set()
    run = job.json()["id"]
    assert finish(client, prefix + "/runs/" + run)["status"] == "complete"
    assert client.get("/api/runs/" + run).status_code == 404
    assert client.get(prefix + "/overview").json()["completed"] == 1
    assert client.get("/api/overview").json()["completed"] == 0
    (tmp_path / "runs" / ".projects" / "alias").symlink_to(tmp_path / "runs")
    assert client.get("/api/project/alias/runs").status_code == 404


def test_casefile_contains_only_pins(client):
    import hashlib
    from io import BytesIO
    from zipfile import ZipFile

    url = start(client)
    finish(client, url)
    for key, pin in [("h1", True), ("h2", False)]:
        client.post(
            url + "/notes",
            json=dict(
                split="held-out", event_id=key, previous=None, pinned=pin, text="private-" + key
            ),
        ).raise_for_status()
    with ZipFile(BytesIO(client.get(url + "/investigation.zip").content)) as archive:
        for line in archive.read("SHA256SUMS").decode().splitlines():
            digest, name = line.split()
            assert hashlib.sha256(archive.read(name)).hexdigest() == digest
        report = json.loads(archive.read("investigation.json"))
        assert "private-h2" not in str(report)
        assert report["evidence"][0]["note"]["text"] == "private-h1"
        assert len(report["evidence"]) == 1


def test_plugins(client, tmp_path):
    base = tmp_path / "runs" / ".plugins"
    base.mkdir()
    config = base / "fields.json"
    config.write_text(
        json.dumps(dict(name="custom", kind="delimited", delimiter="|", fields={"verb": "Action"}))
    )
    data = client.post("/api/plugins/custom/logs", content=b"verb|label\nRead|benign").json()
    assert data["normalized"] == {"verb": "Action"} and data["rows"][0]["label"] == "benign"
    url = start(client)
    finish(client, url)
    result = client.get("/api/plugins/filters/rules/" + url.split("/")[-1]).json()
    assert len(result["all"]) == 3
    config.write_text('{"name":"bad","kind":"python"}')
    assert client.get("/api/plugins").status_code == 422


def test_offline_migration(client, tmp_path):
    from adv_detection.migrate import migrate

    url = start(client)
    finish(client, url)
    client.post("/api/projects", json={"name": "audit"}).raise_for_status()
    source = tmp_path / "runs"
    target = tmp_path / "copy"
    assert migrate(source, target)["runs"] == 1 and not target.exists()
    assert migrate(source, target, apply=True)["copied"]
    assert (target / ".projects" / "audit").is_dir()
    name = url.split("/")[-1]
    assert (source / name / "report.json").read_bytes() == (
        target / name / "report.json"
    ).read_bytes()
    with pytest.raises(ValueError):
        migrate(source, target, apply=True)
    with pytest.raises(ValueError):
        migrate(source, source / "backup", apply=True)
    (source / "link").symlink_to(target)
    with pytest.raises(ValueError):
        migrate(source, tmp_path / "next", apply=True)
