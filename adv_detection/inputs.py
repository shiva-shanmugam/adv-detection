"""Local input boundary. Labels and source IDs never become Sigma fields."""

import json
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

ADVISORY_LIMIT = 16 * 1024
LOG_LIMIT = 32 * 1024**2


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


FieldName = Annotated[str, Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}$")]
Integer = Annotated[int, Field(ge=-(2**63), lt=2**63)]
Text = Annotated[str, Field(max_length=16384, pattern=r"^[^\x00]*$")]
RESERVED = {"row_id", "rowid", "_rowid_", "oid", "_sigma_fulltext", "label", "id", "split"}


class Record(StrictModel):
    id: str = Field(pattern=r"^[a-zA-Z0-9_.:@-]{1,128}$")
    label: Literal["malicious", "benign"]
    event: dict[FieldName, Text | Integer | bool | None] = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if RESERVED.intersection(k.lower() for k in self.event):
            raise ValueError("reserved metadata field")
        return self


def unique_keys(pairs):
    data = dict(pairs)
    if len(pairs) != len(data):
        raise ValueError("duplicate key")
    return data


def read_text(path: Path, limit: int) -> str:
    if not path.is_file():
        raise ValueError("expected a local regular file")
    with path.open("rb") as f:
        raw = f.read(limit + 1)
    if len(raw) > limit:
        raise ValueError(f"input exceeds {limit} bytes")
    text = raw.decode("utf-8-sig")
    if not text.strip() or "\0" in text:
        raise ValueError("expected nonempty UTF-8 text without NUL")
    return text


def fields(records: list[Record]) -> set[str]:
    return {key for record in records for key in record.event}


def check_split(training: list[Record], held_out: list[Record]) -> None:
    if {r.id for r in training}.intersection(r.id for r in held_out):
        raise ValueError("training and held-out IDs must be disjoint")


def lines(path: Path):
    if not path.is_file():
        raise ValueError("expected a local regular file")
    total = 0
    with path.open("rb") as source:
        for i, raw in enumerate(source):
            total += len(raw)
            if total > LOG_LIMIT:
                raise ValueError(f"input exceeds {LOG_LIMIT} bytes")
            yield raw.decode("utf-8-sig" if i == 0 else "utf-8").removesuffix("\n")


def load_records(path: Path) -> list[Record]:
    records = []
    ids = set()
    spelling = {}
    for n, line in enumerate(lines(path), 1):
        if not line.strip():
            continue
        if len(line) > 65536 or len(records) >= 300000:
            raise ValueError("log line or record limit exceeded")
        try:
            record = Record.model_validate(json.loads(line, object_pairs_hook=unique_keys))
        except (ValueError, RecursionError):
            raise ValueError(f"invalid JSONL record at line {n}") from None
        if record.id in ids:
            raise ValueError(f"duplicate record ID at line {n}")
        ids.add(record.id)
        for key in record.event:
            if spelling.setdefault(key.lower(), key) != key or len(spelling) > 256:
                raise ValueError("inconsistent field casing or too many fields")
        records.append(record)
    if not records:
        raise ValueError("empty dataset")
    return records


def advisory_text(path: Path) -> str:
    """Reject labelled records pasted into an advisory, even inside JSON arrays."""
    text = read_text(path, ADVISORY_LIMIT)
    decoder = json.JSONDecoder(object_pairs_hook=unique_keys)

    def check(value, depth=0):
        if depth > 32:
            raise ValueError("advisory nesting limit exceeded")
        if isinstance(value, dict):
            if "event" in value and ("label" in value or "split" in value):
                raise ValueError("remove labelled events from advisory text")
            for child in value.values():
                check(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                check(child, depth + 1)

    offset = 0
    while (start := text.find("{", offset)) >= 0:
        try:
            value, offset = decoder.raw_decode(text, start)
        except json.JSONDecodeError:
            offset = start + 1
            continue
        except RecursionError:
            raise ValueError("advisory nesting limit exceeded") from None
        check(value)
    return text
