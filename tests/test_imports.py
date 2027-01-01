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
