"""Serial repeatability trials on fixed local examples, isolated from run history."""

import json
import os
from contextlib import closing
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import Field, TypeAdapter

from .evaluator import load_rule
from .history import Counts, artifact
from .inputs import StrictModel
from .library import Name, payload
from .model import LocalModel
from .run import new_folder, run, save

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
CASES = (
    "windows-account-creation",
    "exchange-inbox-rules",
    "aws-permission-changes",
    "linux-privileged-groups",
    "m365-file-sharing",
)


class Plan(StrictModel):
    models: list[Name] = Field(min_length=1, max_length=4)
    scenario: str
    repeats: int = Field(ge=1, le=5)


class Trial(StrictModel):
    model: Name
    seconds: float
    counts: Counts | None = None
    variant: int | None = None
    error: str | None = None


class Batch(Plan):
    started: str
    status: Literal["running", "complete", "failed", "partial", "interrupted"] = "running"
    trials: list[Trial] = Field(default_factory=list)


def configured(worker):
    try:
        extra = TypeAdapter(dict[Name, str]).validate_json(os.environ.get("ADV_BENCH_MODELS", "{}"))
        if "default" in extra:
            raise ValueError
    except ValueError:
        raise HTTPException(422, "invalid ADV_BENCH_MODELS configuration") from None
    paths = {"default": worker.model_path, **{k: Path(v) for k, v in extra.items()}}
    return {
        k: p
        for k, p in paths.items()
        if p.is_file() and (worker.factory != LocalModel or find_spec("llama_cpp"))
    }


def execute(worker, folder, batch, models):
    try:
        example = EXAMPLES / batch.scenario
        for alias in batch.models:
            variants = {}
            for _ in range(batch.repeats):
                start = perf_counter()
                try:
                    with (
                        TemporaryDirectory(dir=folder) as temp,
                        closing(worker.factory(models[alias])) as model,
                    ):
                        output = run(
                            example / "training.jsonl",
                            example / "held-out.jsonl",
                            advisory=example / "advisory.txt",
                            model=model,
                            output=Path(temp),
                        )
                        counts = Counts.model_validate(
                            json.loads(artifact(output / "report.json"))["held_out"]
                        )
                        selection = load_rule(output / "rule.yml").detection.selection
                        key = json.dumps(selection, sort_keys=True)
                    trial = Trial(
                        model=alias,
                        seconds=perf_counter() - start,
                        counts=counts,
                        variant=variants.setdefault(key, len(variants) + 1),
                    )
                except Exception as exc:  # noqa: BLE001 - record failed trials without model data
                    from .api import failure_reason

                    trial = Trial(
                        model=alias, seconds=perf_counter() - start, error=failure_reason(exc)
                    )
                batch.trials.append(trial)
                save(folder / "batch.json", batch.model_dump())
        errors = sum(bool(t.error) for t in batch.trials)
        batch.status = (
            "failed" if errors == len(batch.trials) else "partial" if errors else "complete"
        )
        save(folder / "batch.json", batch.model_dump())
    finally:
        with worker.lock:
            worker.benchmark = None


def routes(app, worker):
    root = worker.root / ".benchmarks"

    def check():
        if root.is_symlink():
            raise HTTPException(422, "invalid benchmark directory")

    @app.get("/api/benchmarks")
    def listing():
        check()
        batches = []
        unreadable = 0
        if root.is_dir():
            for folder in sorted(root.iterdir(), reverse=True):
                if folder.is_symlink() or not folder.is_dir():
                    continue
                try:
                    batch = Batch.model_validate_json(artifact(folder / "batch.json"))
                    if batch.status == "running" and folder.name != worker.benchmark:
                        batch.status = "interrupted"
                    batches.append(batch)
                except (ValueError, HTTPException):
                    unreadable += 1
        return {
            "models": list(configured(worker)),
            "scenarios": CASES,
            "batches": batches,
            "unreadable": unreadable,
        }

    @app.post("/api/benchmarks", status_code=202)
    async def start(request: Request):
        plan = await payload(request, Plan)
        check()
        models = configured(worker)
        if (
            plan.scenario not in CASES
            or set(plan.models) - models.keys()
            or len(set(plan.models)) != len(plan.models)
        ):
            raise HTTPException(422, "choose a local example and distinct configured model names")
        with worker.lock:
            if (
                worker.other_busy
                or worker.active
                or worker.comparing
                or worker.benchmark
                or worker.batch
            ):
                raise HTTPException(409, "worker is busy")
            folder = new_folder(root)
            batch = Batch(**plan.model_dump(), started=datetime.now(UTC).isoformat())
            save(folder / "batch.json", batch.model_dump())
            worker.benchmark = folder.name
            try:
                Thread(
                    target=execute, args=(worker, folder, batch, models), name="benchmark"
                ).start()
            except RuntimeError:
                worker.benchmark = None
                raise HTTPException(503, "could not start benchmark") from None
        return {"id": folder.name}
