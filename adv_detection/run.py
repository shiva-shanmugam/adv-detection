"""Train-only candidate selection followed by one frozen held-out evaluation."""

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .evaluator import RuleError, Score, Sigma, compile_rule, evaluate, load_rule
from .inputs import ADVISORY_LIMIT, Record, check_split, fields, load_records, read_text
from .model import DRAFT, EXTRACT, Advisory, Draft, Model, parse_response


def new_folder(output: Path) -> Path:
    folder = output / (datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:10])
    folder.mkdir(mode=0o700, parents=True)
    return folder


def ignore_progress(stage: str, **details) -> None:
    pass


def save(path: Path, data: dict):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def failures(score: Score, rows: list[Record]) -> dict:
    # Sample each type separately. Don't send IDs, correct rows or whole logs.
    by_id = {row.id: row.event for row in rows}

    def sample(ids):
        events = []
        budget = 1800
        for key in ids[:4]:
            event = {}
            for field, value in by_id[key].items():
                if isinstance(value, str):
                    value = value[:160]
                size = len(json.dumps({field: value}))
                if size <= budget:
                    event[field] = value
                    budget -= size
            if event:
                events.append(event)
        return {"count": len(ids), "examples": events}

    return {"missed_malicious": sample(score.missed), "flagged_benign": sample(score.flagged)}


@dataclass
class Candidate:
    attempt: int
    rule: Sigma
    compiled: dict
    score: Score

    def rank(self):
        return self.score.errors, len(self.score.missed), self.attempt


def train(
    rows: list[Record],
    folder: Path,
    attempts: list,
    *,
    model: Model | None,
    advisory: Advisory | None,
    manual: Path | None,
    tries: int,
    progress: Callable[..., None] = ignore_progress,
) -> Candidate:
    available = fields(rows)
    prompt = {"training_fields": sorted(available)}
    if advisory:
        prompt["advisory"] = advisory.model_dump()
    best = None
    for i in range(1, tries + 1):
        directory = folder / f"attempt-{i:02}"
        directory.mkdir()
        entry = {"attempt": i}
        attempts.append(entry)
        if manual:
            rule = load_rule(manual)
        else:
            progress("draft" if i == 1 else "revise", attempt=i)
            raw = model.complete(DRAFT, prompt.copy())
            try:
                draft = parse_response(raw, Draft)
                rule = draft.to_sigma()
            except (ValueError, RecursionError):
                entry["error"] = "Invalid draft structure or unsupported values"
                progress("rejected", **entry)
                prompt["retry"] = "Return a valid selection in the specified JSON format."
                continue
        (directory / "rule.yml").write_text(rule.yaml(), encoding="utf-8")
        progress("test", attempt=i)
        try:
            compiled = compile_rule(rule, available)
        except RuleError as exc:
            if manual:
                raise
            entry["error"] = str(exc)
            progress("rejected", **entry)
            prompt["retry"] = str(exc)
            continue
        score = evaluate(compiled, rows)
        save(directory / "training.json", score.model_dump())
        entry["training"] = score.counts()
        progress("scored", **entry)
        candidate = Candidate(i, rule, compiled, score)
        if best is None or candidate.rank() < best.rank():
            best = candidate
        if manual or not score.errors:
            break
        prompt.pop("retry", None)
        prompt["previous_draft"] = draft.model_dump()
        prompt["training_failures"] = failures(score, rows)
    if best is None:
        raise RuleError("no valid candidate within the attempt limit")
    return best


def run(
    training: Path,
    held_out: Path,
    *,
    advisory: Path | None = None,
    model: Model | None = None,
    manual: Path | None = None,
    output: Path = Path("runs"),
    tries: int = 5,
    folder: Path | None = None,
    progress: Callable[..., None] = ignore_progress,
) -> Path:
    if not 1 <= tries <= 5:
        raise ValueError("tries must be between 1 and 5")
    if manual is None:
        if model is None or advisory is None:
            raise ValueError("model and advisory required")
    elif model is not None or advisory is not None:
        raise ValueError("manual evaluation cannot use a model or advisory")

    now = datetime.now(UTC)
    folder = folder or new_folder(output)
    report = {
        "started": now.isoformat(),
        "mode": "manual" if manual else "local LLM",
        "status": "running",
        "attempts": [],
    }
    save(folder / "report.json", report)
    stage = "input validation"
    try:
        if training.samefile(held_out) or (advisory and advisory.samefile(held_out)):
            raise ValueError("held-out data requires a separate file")
        rows = load_records(training)
        test = load_records(held_out)
        check_split(rows, test)
        extracted = None
        if advisory:
            text = read_text(advisory, ADVISORY_LIMIT)
            stage = "advisory extraction"
            progress("extract")
            raw = model.complete(EXTRACT, {"advisory": text})
            try:
                extracted = parse_response(raw, Advisory)
            except (ValueError, RecursionError):
                raise ValueError("model did not return a valid advisory") from None
            save(folder / "advisory.json", extracted.model_dump())

        stage = "training"
        best = train(
            rows,
            folder,
            report["attempts"],
            model=model,
            advisory=extracted,
            manual=manual,
            tries=tries,
            progress=progress,
        )
        report.update(selected_attempt=best.attempt, training=best.score.counts())
        (folder / "rule.yml").write_text(best.rule.yaml(), encoding="utf-8")
        stage = "held-out evaluation"
        progress("held_out", attempt=best.attempt)
        score = evaluate(best.compiled, test)
        save(folder / "held-out.json", score.model_dump())
        report.update(status="complete", held_out=score.counts())
    except Exception:
        report.update(status="failed", failed_stage=stage)
        raise
    finally:
        save(folder / "report.json", report)
    return folder
