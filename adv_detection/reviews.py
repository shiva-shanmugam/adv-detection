"""Local analyst annotations. Only saved false-positive IDs are eligible."""

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, TypeAdapter

from .evaluator import Score
from .history import artifact, attempt_directory
from .inputs import LOG_LIMIT, StrictModel, unique_keys

_LOCK = Lock()
MAX_FILE = 16 * 1024**2


class Decision(StrictModel):
    status: Literal["investigating", "confirmed", "exception"]
    note: str = Field(max_length=1000, pattern=r"^[^\x00]*$")


class Review(Decision):
    updated: str = Field(max_length=40)


class Change(StrictModel):
    event_id: str = Field(pattern=r"^[a-zA-Z0-9_.:@-]{1,128}$")
    previous: str | None = Field(max_length=40)
    decision: Decision | None


_STORE = TypeAdapter(dict[str, Review])


def read_reviews(folder: Path) -> dict[str, Review]:
    path = folder / "reviews.json"
    if path.is_symlink():
        raise HTTPException(422, "review file unavailable")
    if not path.exists():
        return {}
    try:
        return _STORE.validate_python(
            json.loads(artifact(path, MAX_FILE), object_pairs_hook=unique_keys)
        )
    except (ValueError, RecursionError):
        raise HTTPException(422, "invalid review file") from None


def attach_reviews(folder: Path, attempt: int | None, page: dict):
    if not page["counts"]["flagged"]:
        return
    try:
        reviews = read_reviews(attempt_directory(folder, attempt) if attempt else folder)
    except HTTPException:
        page["review_error"] = "saved reviews unavailable"
        return
    page["reviewed"] = sum(r.status != "investigating" for r in reviews.values())
    page["exceptions"] = sum(r.status == "exception" for r in reviews.values())
    for row in page["items"]:
        if row["outcome"] == "flagged":
            row["review"] = reviews.get(row["id"])


def update_review(folder: Path, attempt: int | None, change: Change):
    if attempt:
        folder = attempt_directory(folder, attempt)
    scores = folder / ("training.json" if attempt else "held-out.json")
    try:
        score = Score.model_validate_json(artifact(scores, LOG_LIMIT))
    except ValueError:
        raise HTTPException(422, "invalid saved scores") from None
    if change.event_id not in score.flagged:
        raise HTTPException(422, "only recorded false positives can be reviewed")
    with _LOCK:
        reviews = read_reviews(folder)
        current = reviews.get(change.event_id)
        if change.previous != (current.updated if current else None):
            raise HTTPException(409, "review changed elsewhere. reload before editing")
        if change.decision:
            note = change.decision.note.strip()
            if change.decision.status == "exception" and not note:
                raise HTTPException(422, "include a reason for the business exception")
            reviews[change.event_id] = Review(
                status=change.decision.status, note=note, updated=datetime.now(UTC).isoformat()
            )
        else:
            reviews.pop(change.event_id, None)
        data = _STORE.dump_json(reviews)
        if len(data) > MAX_FILE:
            raise HTTPException(413, "review file limit reached")
        try:
            with TemporaryDirectory(dir=folder) as temp:
                path = Path(temp) / "reviews.json"
                path.write_bytes(data)
                path.replace(folder / "reviews.json")
        except OSError:
            raise HTTPException(500, "could not save review") from None
        return reviews.get(change.event_id)
