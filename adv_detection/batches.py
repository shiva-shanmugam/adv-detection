"""Validate one bounded upload, then run each case through the existing worker."""

from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from typing import Literal

from fastapi import HTTPException, Query, Request
from pydantic import Field

from .history import RUN_ID, artifact
from .inputs import StrictModel
from .run import new_folder, save
from .uploads import receive_files


class Case(StrictModel):
    run: str | None = Field(default=None, pattern="^" + RUN_ID.pattern + "$")
    status: Literal["queued", "running", "complete", "failed", "interrupted"] = "queued"


class Job(StrictModel):
    cases: list[Case] = Field(min_length=2, max_length=8)


def execute(worker, temp, folder, job):
    try:
        with temp:
            for i, case in enumerate(job.cases):
                try:
                    with worker.lock:
                        destination, state = worker.prepare(Path(temp.name) / str(i), 5)
                    case.run = destination.name
                    case.status = "running"
                    save(folder / "job.json", job.model_dump())
                    worker.execute(destination, state)
                    case.status = state["status"]
                except (OSError, ValueError, HTTPException, RuntimeError):
                    case.status = "failed"
                finally:
                    with worker.lock:
                        worker.active = None
                save(folder / "job.json", job.model_dump())
    finally:
        with worker.lock:
            worker.batch = None


def routes(app, worker):
    root = worker.root / ".batches"

    def check():
        if root.is_symlink():
            raise HTTPException(422, "invalid batch directory")

    @app.post("/api/batches", status_code=202)
    async def submit(request: Request, cases: int = Query(..., ge=2, le=8)):
        check()
        if not worker.ready:
            raise HTTPException(503, "configure a local model first")
        temp = TemporaryDirectory(dir=worker.root, prefix=".incoming-")
        started = False
        try:
            await receive_files(request, Path(temp.name), complete=True, cases=cases)
            with worker.lock:
                if (
                    worker.other_busy
                    or worker.active
                    or worker.batch
                    or worker.comparing
                    or worker.benchmark
                ):
                    raise HTTPException(409, "worker is busy")
                folder = new_folder(root)
                job = Job(cases=[Case() for _ in range(cases)])
                save(folder / "job.json", job.model_dump())
                worker.batch = folder.name
                try:
                    Thread(target=execute, args=(worker, temp, folder, job), name="batch").start()
                    started = True
                except RuntimeError:
                    worker.batch = None
                    raise HTTPException(503, "could not start batch") from None
                return {"id": folder.name}
        finally:
            if not started:
                temp.cleanup()

    @app.get("/api/batches")
    def listing():
        check()
        jobs = []
        if root.is_dir():
            for folder in sorted(root.iterdir(), reverse=True):
                if folder.is_symlink() or not RUN_ID.fullmatch(folder.name):
                    continue
                try:
                    job = Job.model_validate_json(artifact(folder / "job.json"))
                    for case in job.cases:
                        if folder.name != worker.batch and case.status in ("running", "queued"):
                            case.status = "interrupted"
                    jobs.append({"id": folder.name, "cases": job.cases})
                except (HTTPException, ValueError):
                    jobs.append({"id": folder.name, "error": "unreadable batch"})
        return jobs
