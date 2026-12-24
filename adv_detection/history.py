"""Read the pipeline's existing artifacts and explain saved outcomes without loading a model."""

import json
import re
from difflib import unified_diff
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, model_validator

from .evaluator import Score
from .explain import explain_page
from .inputs import LOG_LIMIT, read_text
from .model import Advisory

RUN_ID = re.compile(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{10}")
OUTCOMES = ("detected", "missed", "flagged", "benign_clear")


class Counts(BaseModel):
    detected: int = Field(ge=0)
    missed: int = Field(ge=0)
    flagged: int = Field(ge=0)
    benign_clear: int = Field(ge=0)


class Attempt(BaseModel):
    attempt: int = Field(ge=1, le=5)
    training: Counts | None = None
    error: str | None = None


class Step(BaseModel):
    stage: Literal["extract", "draft", "test", "scored", "rejected", "revise", "held_out"]
    attempt: int | None = Field(None, ge=1, le=5)
    training: Counts | None = None
    error: str | None = None


class Progress(BaseModel):
    status: Literal["running", "failed", "complete"]
    events: list[Step]
    tries: int = Field(ge=1, le=5)
    error: str | None = None


class Report(BaseModel):
    started: str
    status: Literal["running", "failed", "complete"]
    mode: str
    attempts: list[Attempt]
    selected_attempt: int | None = None
    held_out: Counts | None = None
    training: Counts | None = None
    failed_stage: str | None = None

    @model_validator(mode="after")
    def complete_results(self):
        if self.status == "complete" and (
            self.held_out is None
            or self.training is None
            or not any(a.training and a.attempt == self.selected_attempt for a in self.attempts)
        ):
            raise ValueError("missing scores")
        return self


def directory(root: Path, run_id: str) -> Path:
    path = root / run_id
    if not RUN_ID.fullmatch(run_id) or path.is_symlink() or not path.is_dir():
        raise HTTPException(404, "run not found")
    return path


def attempt_directory(folder: Path, number: int) -> Path:
    sub = folder / f"attempt-{number:02}"
    if sub.is_symlink():
        raise HTTPException(404, "attempt unavailable")
    return sub


def artifact(path: Path, limit: int = 1024**2) -> str:
    if path.is_symlink() or not path.is_file():
        raise HTTPException(404, "artifact unavailable")
    try:
        return read_text(path, limit)
    except (ValueError, OSError):
        raise HTTPException(422, "unreadable artifact") from None


def summary(folder: Path, active: str | None) -> dict:
    try:
        report = Report.model_validate_json(artifact(folder / "report.json")).model_dump()
        report["id"] = folder.name
        if report["status"] == "running" and (folder / "progress.json").exists():
            if active != folder.name:
                report["status"] = "interrupted"
        return report
    except (HTTPException, ValueError):
        return {"id": folder.name, "status": "unreadable", "attempts": []}


def details(folder: Path, active: str | None) -> dict:
    data = summary(folder, active)
    if data["status"] == "unreadable":
        raise HTTPException(422, "missing or unreadable report")
    data["warnings"] = []

    def optional(path, required=False):
        if not required and not path.exists():
            return None
        try:
            return artifact(path)
        except HTTPException:
            data["warnings"].append(f"{path.relative_to(folder)} unavailable")
            return None

    data["rule"] = optional(folder / "rule.yml", data["status"] == "complete")
    facts = optional(
        folder / "advisory.json", data["mode"] != "manual" and data["status"] == "complete"
    )
    if facts:
        try:
            data["advisory"] = Advisory.model_validate_json(facts).model_dump()
        except ValueError:
            data["warnings"].append("invalid extracted advisory")
    previous = None
    for entry in data["attempts"]:
        sub = attempt_directory(folder, entry["attempt"])
        rule = optional(sub / "rule.yml", bool(entry["training"]))
        entry["rule"] = rule
        if rule:
            if previous:
                entry["compared_to"] = previous["attempt"]
                entry["diff"] = "\n".join(
                    list(
                        unified_diff(previous["rule"].splitlines(), rule.splitlines(), lineterm="")
                    )[2:]
                )
            previous = entry
    return data


def event_page(folder: Path, attempt: int | None, offset: int, limit: int, outcome: str | None):
    score_path = (
        attempt_directory(folder, attempt) / "training.json"
        if attempt
        else folder / "held-out.json"
    )
    log = folder / ("training.jsonl" if attempt else "held-out.jsonl")
    try:
        score = Score.model_validate_json(artifact(score_path, LOG_LIMIT))
    except ValueError:
        raise HTTPException(422, "invalid saved scores") from None
    counts = score.counts()
    total = counts[outcome] if outcome else sum(counts.values())
    by_id = {key: category for category in OUTCOMES[:-1] for key in getattr(score, category)}
    items = []
    if not log.exists() or log.is_symlink():
        # Older CLI runs retain only the IDs of detections, misses and flags.
        # Benign clear outcomes have a count but no individual identity.
        keys = [key for key, kind in by_id.items() if not outcome or outcome == kind]
        for i in range(offset, min(offset + limit, total)):
            key = keys[i] if i < len(keys) else None
            items.append({"id": key, "outcome": by_id.get(key, "benign_clear"), "line": None})
        return {"items": items, "counts": counts, "total": total, "has_logs": False}

    try:
        if not log.is_file() or log.stat().st_size > LOG_LIMIT:
            raise ValueError
        # Keep the original text (including large integers) intact for inspection.
        index = 0
        with log.open(encoding="utf-8-sig") as source:
            for line in source:
                if not line.strip():
                    continue
                key = json.loads(line)["id"]
                kind = by_id.get(key, "benign_clear")
                if outcome and outcome != kind:
                    continue
                if index >= offset:
                    items.append({"id": key, "outcome": kind, "line": line.rstrip("\r\n")})
                index += 1
                if len(items) == limit:
                    break
        if len(items) != min(limit, max(total - offset, 0)):
            raise ValueError
    except (ValueError, KeyError, TypeError, OSError, RecursionError):
        raise HTTPException(
            422, "saved log lines unavailable or inconsistent with scores"
        ) from None
    diagnostics = explain_page(score_path.parent / "rule.yml", items)
    return {"items": items, "total": total, "counts": counts, "has_logs": True, **diagnostics}
