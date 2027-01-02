"""Bounded, stateless local-file readers. No model access or filesystem paths from clients."""

import csv
import hashlib
import io
import json
import re
import shlex
from typing import Literal

from evtx import PyEvtxParser
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from .inputs import RESERVED, unique_keys
from .normalization import convert, destination

Source = Literal["json", "jsonl", "cloudtrail", "m365", "audit", "evtx"]
MAX_INPUT = 8 * 1024**2


async def read_upload(request: Request, limit=MAX_INPUT) -> bytes:
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > limit:
            raise HTTPException(413, f"file exceeds {limit // 1024} KiB")
        data.extend(chunk)
    if not data:
        raise HTTPException(422, "empty file")
    return bytes(data)


def reject_constant(_):
    raise ValueError


def decode(text):
    return json.loads(
        text,
        object_pairs_hook=unique_keys,
        parse_float=str,
        parse_constant=reject_constant,
    )


def audit_line(line):
    match = re.fullmatch(r"(.*?)\bmsg=audit\((\d+(?:\.\d+)?):(\d+)\):\s*(.*)", line)
    if not match:
        raise ValueError
    prefix, stamp, serial, body = match.groups()
    pairs = [("audit_time", stamp), ("audit_serial", serial)]
    for token in shlex.split(prefix + " " + body):
        key, sep, value = token.partition("=")
        if not sep or not key:
            raise ValueError
        pairs.append((key, value))
    return unique_keys(pairs)


def records(source: Source, raw: bytes):
    if source == "evtx":
        if not raw.startswith(b"ElfFile\0"):
            raise ValueError
        parser = PyEvtxParser(io.BytesIO(raw), number_of_threads=1)
        for i, entry in enumerate(parser.records_json(), 1):
            yield i, decode(entry["data"])["Event"]
        return
    text = raw.decode("utf-8-sig")
    if "\x00" in text:
        raise ValueError
    if source == "m365":
        reader = csv.reader(io.StringIO(text, newline=""), strict=True)
        header = [key.strip() for key in next(reader, [])]
        if not header or not all(header) or len(set(header)) != len(header):
            raise HTTPException(422, "expected unique, nonempty CSV headers")
        for i, row in enumerate(reader, 2):
            if not row:
                continue
            try:
                item = dict(zip(header, row, strict=True))
                if item.get("AuditData"):
                    item["AuditData"] = decode(item["AuditData"])
                    if not isinstance(item["AuditData"], dict):
                        raise ValueError
                yield i, item
            except ValueError:
                raise HTTPException(422, f"invalid CSV columns or AuditData at row {i}") from None
    elif source in ("jsonl", "audit"):
        for i, line in enumerate(text.split("\n"), 1):
            if line.strip():
                try:
                    yield i, decode(line) if source == "jsonl" else audit_line(line.strip())
                except ValueError:
                    raise HTTPException(422, f"invalid {source} record on line {i}") from None
    else:
        items = decode(text)
        if source == "cloudtrail":
            if not isinstance(items, dict) or not isinstance(items.get("Records"), list):
                raise HTTPException(422, "expected a CloudTrail object with a Records array")
            items = items["Records"]
        if not isinstance(items, list):
            items = [items]
        for i, item in enumerate(items, 1):
            yield i, item


def flatten(obj, depth=0, prefix=""):
    if depth > 12:
        raise ValueError
    for key, value in obj.items():
        if not key or len(key) > 128 or any(ord(c) < 32 for c in key):
            raise ValueError
        path = prefix + key.replace("\\", "\\\\").replace(".", "\\.")
        if isinstance(value, dict) and value:
            yield from flatten(value, depth + 1, path + ".")
            continue
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        if isinstance(value, int) and not -(2**63) <= value < 2**63:
            value = str(value)
        if isinstance(value, str) and (len(value) > 16384 or "\x00" in value):
            raise ValueError
        # Send JSON literals as strings so JS never rounds large integer fields.
        yield path, json.dumps(value, ensure_ascii=False)


def field_name(path):
    name = re.sub("[^a-zA-Z0-9_]+", "_", path)
    if name[0].isdigit() or name.lower() in RESERVED:
        name = "field_" + name
    return name[:64]


def import_logs(source: Source, raw: bytes, *, reader=None):
    rows = []
    columns = {}
    size = 0
    position = 1
    try:
        for position, item in records(source, raw) if reader is None else reader:
            if len(rows) >= 10000:
                raise HTTPException(413, "split the file into batches of at most 10,000 events")
            if not isinstance(item, dict):
                raise ValueError
            label = None
            key = None
            assigned = None
            if source in ("json", "jsonl"):
                label = item.pop("label", None)
                key = item.pop("id", None)
                assigned = item.pop("split", None)
                if assigned not in (None, "training", "held_out", "held-out"):
                    raise HTTPException(422, f"invalid split marker at record {position}")
                if assigned == "held-out":
                    assigned = "held_out"
                if set(item) == {"event"} and isinstance(item["event"], dict):
                    item = item["event"]
            if type(key) is int:
                key = str(key)
            if not isinstance(key, str) or not re.fullmatch(r"[a-zA-Z0-9_.:@-]{1,128}", key):
                key = f"{source}-{position}"
            event = {}
            converted = {}
            for path, literal in flatten(item):
                if path.lower() in ("label", "split"):
                    continue
                columns.setdefault(path, field_name(path))
                event[path] = literal
                if (new := convert(source, path, literal)) != literal:
                    converted[path] = new
                if len(event) > 128 or len(columns) > 256:
                    raise HTTPException(
                        422, f"too many fields at record {position} (128 per event, 256 per file)"
                    )
            if not event:
                raise ValueError
            row = {
                "position": position,
                "split": assigned,
                "id": key,
                "event": event,
                "converted": converted,
                "label": label if label in ("benign", "malicious") else "",
            }
            if source == "audit":
                row["group"] = f"{item.get('node', '')}/{item['audit_time']}:{item['audit_serial']}"
            size += len(json.dumps(row, ensure_ascii=False).encode())
            if size > 24 * 1024**2:
                raise HTTPException(413, "expanded data exceeds 24 MiB")
            rows.append(row)
        if not rows:
            raise HTTPException(422, "no events found")
        if len({r["id"] for r in rows}) != len(rows):
            raise HTTPException(422, "duplicate event ids in source")
        return {
            "source": source,
            "sha256": hashlib.sha256(raw).hexdigest(),
            "columns": columns,
            "normalized": {path: field_name(destination(source, path)) for path in columns},
            "rows": rows,
        }
    except (
        ValueError,
        TypeError,
        KeyError,
        RecursionError,
        csv.Error,
        RuntimeError,
        OSError,
        OverflowError,
    ):
        raise HTTPException(
            422,
            f"invalid {source} input near record {position}. check format, encoding and field limits",
        ) from None


def routes(app):
    @app.post("/api/import/logs/{source}")
    async def logs(source: Source, request: Request):
        return await run_in_threadpool(import_logs, source, await read_upload(request))
