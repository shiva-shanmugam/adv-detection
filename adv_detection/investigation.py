"""Analyst-owned notes, independent of scored outcomes and false-positive decisions."""

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import Field, TypeAdapter
from starlette.concurrency import run_in_threadpool

from .analysis import Split, dataset, instant
from .evaluator import Score
from .history import artifact, attempt_directory, directory, summary
from .inputs import LOG_LIMIT, FieldName, StrictModel
from .library import payload

LOCK = Lock()


class Note(StrictModel):
    pinned: bool
    text: str = Field(max_length=1000, pattern=r"^[^\x00]*$")


class Edit(Note):
    split: Split
    event_id: str = Field(max_length=128)
    previous: str | None = Field(max_length=50)


class Saved(Note):
    updated: str


STORE = TypeAdapter(dict[str, Saved])


def notes(path):
    if not path.is_symlink() and not path.exists():
        return {}
    try:
        return STORE.validate_json(artifact(path, LOG_LIMIT))
    except ValueError:
        raise HTTPException(422, "invalid notes") from None


def update(folder, edit):
    if not any(row.id == edit.event_id for row in dataset(folder, edit.split)):
        raise HTTPException(404, "event missing")
    path = folder / f"notes-{edit.split}.json"
    with LOCK:
        items = notes(path)
        current = items.get(edit.event_id)
        if edit.previous != (current.updated if current else None):
            raise HTTPException(409, "note changed. reload the timeline")
        if edit.pinned or edit.text.strip():
            items[edit.event_id] = Saved(
                text=edit.text.strip(), pinned=edit.pinned, updated=datetime.now(UTC).isoformat()
            )
        else:
            items.pop(edit.event_id, None)
        data = STORE.dump_json(items)
        if len(data) > LOG_LIMIT:
            raise HTTPException(413, "note storage limit reached")
        try:
            with TemporaryDirectory(dir=folder) as temp:
                item = Path(temp) / "notes.json"
                item.write_bytes(data)
                item.replace(path)
        except OSError:
            raise HTTPException(500, "could not save notes") from None
        return items.get(edit.event_id)


class Search(StrictModel):
    split: Split
    time: FieldName | None = None
    outcome: Literal["", "detected", "missed", "flagged", "benign_clear"] = ""
    text: str = Field(default="", max_length=256)
    pinned: bool = False
    offset: int = Field(default=0, ge=0)


def timeline(folder, query, *, limit=20):
    rows = dataset(folder, query.split)
    report = summary(folder, None)
    path = (
        folder / "held-out.json"
        if query.split == "held-out"
        else attempt_directory(folder, report["selected_attempt"]) / "training.json"
    )
    try:
        scores = Score.model_validate_json(artifact(path, LOG_LIMIT))
    except ValueError:
        raise HTTPException(422, "invalid scores") from None
    labels = {
        key: kind for kind in ("detected", "missed", "flagged") for key in getattr(scores, kind)
    }
    if len(labels) + scores.benign_clear != len(rows) or not labels.keys() <= {
        row.id for row in rows
    }:
        raise HTTPException(422, "event ids disagree with scores")
    saved = notes(folder / f"notes-{query.split}.json")
    found = []
    for i, row in enumerate(rows):
        outcome = labels.get(row.id, "benign_clear")
        if (outcome in ("detected", "missed")) != (row.label == "malicious"):
            raise HTTPException(422, "event labels disagree with scores")
        note = saved.get(row.id)
        if (
            query.outcome
            and outcome != query.outcome
            or query.pinned
            and not (note and note.pinned)
        ):
            continue
        if (
            query.text
            and query.text.casefold()
            not in (row.model_dump_json() + " " + (note.text if note else "")).casefold()
        ):
            continue
        stamp = instant(row.event.get(query.time)) if query.time else None
        found.append((stamp is None, stamp, i, outcome, note))
    found.sort()
    return {
        "total": len(found),
        "items": [
            dict(
                id=rows[i].id,
                position=i + 1,
                stamp=t.isoformat() if t else None,
                outcome=kind,
                note=n,
                line=rows[i].model_dump_json(),
            )
            for _, t, i, kind, n in found[query.offset : query.offset + limit]
        ],
    }


def routes(app, root):
    @app.post("/api/runs/{run_id}/timeline")
    async def search(run_id: str, request: Request):
        return await run_in_threadpool(
            timeline, directory(root, run_id), await payload(request, Search)
        )

    @app.post("/api/runs/{run_id}/notes")
    async def annotate(run_id: str, request: Request):
        return await run_in_threadpool(
            update, directory(root, run_id), await payload(request, Edit)
        )
