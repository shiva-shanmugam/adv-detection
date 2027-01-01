import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from adv_detection.api import create_app


@pytest.fixture
def client(tmp_path):
    with TestClient(
        create_app(root=tmp_path), base_url="http://127.0.0.1:8000", headers={"x-adv-request": "1"}
    ) as c:
        yield c


@pytest.mark.parametrize(
    ("source", "raw", "key", "expected"),
    [
        (
            "cloudtrail",
            b'{"Records":[{"userIdentity":{"type":"Role"}}]}',
            "userIdentity.type",
            "Role",
        ),
        ("json", b'[{"a.b":false}]', r"a\.b", False),
        (
            "m365",
            b'Id,AuditData\r\n12,"{""Operation"":""View""}"\r\n',
            "AuditData.Operation",
            "View",
        ),
        (
            "audit",
            b"type=USER_LOGIN msg=audit(170.2:11): uid=42 msg='acct=\"test\" res=success'",
            "msg",
            'acct="test" res=success',
        ),
        ("jsonl", b'{"Item":9223372036854775807}\n', "Item", 9223372036854775807),
    ],
)
def test_parsers(client, source, raw, key, expected):
    response = client.post("/api/import/logs/" + source, content=raw)
    response.raise_for_status()
    body = response.json()
    assert json.loads(body["rows"][0]["event"][key]) == expected
    assert body["sha256"] == hashlib.sha256(raw).hexdigest()
    assert client.get("/api/runs").json() == []


def test_labels_and_identity(client):
    raw = b'{"id":"keep","label":"malicious","event":{"note":"<b>test</b>"}}\n\n{"split":"held-out","note":"hidden"}'
    rows = client.post("/api/import/logs/jsonl", content=raw).json()["rows"]
    assert rows[0]["id"] == "keep" and rows[0]["label"] == "malicious"
    assert rows[0]["event"] == {"note": '"<b>test</b>"'}
    assert rows[1]["split"] == "held_out" and rows[1]["position"] == 3 and not rows[1]["label"]


@pytest.mark.parametrize(
    ("source", "raw"),
    [
        ("jsonl", b'{"a":1}\nbad'),
        ("json", b'[{"a":1,"a":2}]'),
        ("jsonl", b'{"a":NaN}'),
        ("cloudtrail", b"{}"),
        ("audit", b"invalid"),
        ("evtx", b"not evtx"),
        ("m365", b"a,a\n1,2"),
        ("m365", b"AuditData\nnot-json"),
        ("json", b'[{"id":"a","x":1},{"id":"a","x":2}]'),
    ],
)
def test_bad_source(client, source, raw):
    assert client.post("/api/import/logs/" + source, content=raw).status_code == 422


def test_import_limits(client):
    url = "/api/import/logs/json"
    assert client.post(url, content=b"x" * (8 * 1024**2 + 1)).status_code == 413
    assert client.post(url, content=b"[]", headers={"x-adv-request": "0"}).status_code == 403


@pytest.mark.parametrize(
    ("source", "raw", "expected"),
    [
        (
            "cloudtrail",
            b'{"Records":[{"eventName":"View","eventTime":"2026-01-03T01:01:02.1234567+02:00","userIdentity":{"userName":"sam"}}]}',
            {"Action": "View", "UserName": "sam", "EventTime": "2026-01-02T23:01:02.1234567Z"},
        ),
        (
            "audit",
            b"type=LOGIN msg=audit(170.20:1): addr=local res=FAILED",
            {
                "EventTime": "1970-01-01T00:02:50.2Z",
                "Action": "LOGIN",
                "SourceIp": "local",
                "Outcome": "failure",
                "audit_serial": "1",
            },
        ),
        (
            "m365",
            b'AuditData\n"{""Operation"":""Read"",""ResultStatus"":""Succeeded""}"',
            {"Action": "Read", "Outcome": "success"},
        ),
        (
            "json",
            b'[{"user.name":"sam","event":{"outcome":"partial"},"timestamp":"2026-01-03T01:02:03"}]',
            {"UserName": "sam", "Outcome": "partial", "EventTime": "2026-01-03T01:02:03"},
        ),
        (
            "jsonl",
            b'{"event":{"code":9223372036854775807,"action":"Read"},"extra":true}',
            {"EventID": "9223372036854775807", "Action": "Read", "extra": True},
        ),
    ],
)
def test_standard_fields(client, source, raw, expected):
    result = client.post("/api/import/logs/" + source, content=raw).json()
    row = result["rows"][0]
    output = {
        result["normalized"][k]: json.loads(v) for k, v in (row["event"] | row["converted"]).items()
    }
    assert output == expected


def test_evtx_profile(client, monkeypatch):
    from adv_detection import imports

    event = {
        "System": {"EventID": 4624, "Provider": {"#attributes": {"Name": "audit"}}},
        "EventData": {"IpAddress": "local", "TargetUserName": "account"},
    }
    monkeypatch.setattr(imports, "records", lambda *_: [(1, event)])
    data = client.post("/api/import/logs/evtx", content=b"fixture").json()
    assert data["normalized"] == {
        "System.EventID": "EventID",
        "System.Provider.#attributes.Name": "Provider",
        "EventData.IpAddress": "SourceIp",
        "EventData.TargetUserName": "TargetUserName",
    }
    assert data["rows"][0]["event"]["System.EventID"] == "4624"
    assert data["rows"][0]["converted"] == {"System.EventID": '"4624"'}


def test_standard_mapping_is_independent_of_held_out(client):
    url = "/api/import/logs/jsonl"
    training = b'{"split":"training","event":{"event":{"outcome":"Failure"}}}'
    a = client.post(url, content=training).json()
    b = client.post(
        url, content=training + b'\n{"split":"held_out","Outcome":"private","private":"data"}'
    ).json()
    assert a["rows"][0] == b["rows"][0]
    assert (
        b["normalized"]["event.outcome"]
        == b["normalized"]["Outcome"]
        == a["normalized"]["event.outcome"]
    )
    assert b["rows"][0]["event"] == {"event.outcome": '"Failure"'}


def test_cve_import(client):
    product = {
        "vendor": "Test",
        "product": "Fixture",
        "versions": [
            {
                "version": "2",
                "lessThan": "4",
                "status": "affected",
                "changes": [{"at": "3", "status": "unaffected"}],
            }
        ],
    }
    cna = {
        "descriptions": [
            {"lang": "fr", "value": "français"},
            {"lang": "en-US", "value": "<strong>notice</strong>"},
        ],
        "affected": [product],
        "references": [{"url": "https://example.invalid/skip"}],
    }
    response = client.post(
        "/api/import/advisory",
        json={
            "dataVersion": "5.1",
            "cveMetadata": {"cveId": "CVE-2099-1234", "state": "PUBLISHED"},
            "containers": {"cna": cna},
        },
    )
    response.raise_for_status()
    record = response.json()["records"][0]
    assert record["ids"] == ["CVE-2099-1234"]
    assert "<strong>notice</strong>" in record["text"]
    assert "skip" not in record["text"]
    assert json.dumps(product) in record["text"]


def test_local_vendor_formats(client):
    response = client.post(
        "/api/import/advisory", content=b"\xef\xbb\xbfNotice cve-2099-4321\nCVE-2099-4321"
    )
    assert response.json()["records"][0]["ids"] == ["CVE-2099-4321"]
    doc = {
        "document": {"csaf_version": "2.0"},
        "product_tree": {"branches": [{"product": {"product_id": "id-a", "name": "Example 2.0"}}]},
        "vulnerabilities": [
            {
                "cve": "CVE-2099-1234",
                "product_status": {"known_affected": ["id-a"], "fixed": ["id-b"]},
                "notes": [{"category": "description", "text": "local description"}],
            }
        ],
    }
    text = client.post("/api/import/advisory", json=doc).json()["records"][0]["text"]
    assert all(
        word in text
        for word in ("local description", "known_affected", "fixed", "Example 2.0", "id-b")
    )


@pytest.mark.parametrize(
    "raw",
    [
        b"\xff",
        b"   ",
        b"bad\0text",
        b"{}",
        b'{"product":"a","product":"b","description":"c"}',
        b'{"event":{},"label":"benign","description":"c","product":"a"}',
        b'{"product":"a","description":"c","versions":[{"event":{},"label":"benign"}]}',
        b'{"id":"invalid","descriptions":[]}',
        b'{"vulnerabilities":[]}',
        b'{"cveMetadata":{"state":"REJECTED"}}',
        b'{"id":"CVE-2099-4321","vulnStatus":"Rejected","descriptions":[{"value":"skip"}]}',
        b'{"id":1}\n{"id":2}',
    ],
)
def test_bad_advisory(client, raw):
    assert client.post("/api/import/advisory", content=raw).status_code == 422


def test_advisory_bounds(client):
    path = "/api/import/advisory"
    assert client.post(path, content=b"a" * (2 * 1024**2 + 1)).status_code == 413
    entry = {"cve": {"id": "CVE-2099-1234", "descriptions": [{"value": "title"}]}}
    assert client.post(path, json={"vulnerabilities": [entry] * 101}).status_code == 413
    assert client.post(path, content=b"local", headers={"x-adv-request": "0"}).status_code == 403
    assert client.get("/api/runs").json() == []
