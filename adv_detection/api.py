"""Loopback-only web entry point. One worker owns the local model at a time."""

import asyncio
import json
import os
import re
from contextlib import closing
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import (
    advisories,
    analysis,
    batches,
    benchmark,
    casefile,
    collection,
    imports,
    investigation,
    knowledge,
    library,
    overview,
    plugins,
    projects,
)
from .comparison import RULE_LIMIT, compare
from .exports import ExportOptions, field_names, final_rule, render
from .history import RUN_ID, Progress, artifact, details, directory, event_page, summary
from .model import LocalModel
from .report import pdf
from .reviews import Change, attach_reviews, update_review
from .run import new_folder, run, save
from .uploads import FILES, receive_files

DIST = Path(__file__).resolve().parents[1] / "frontend" / "dist"


def failure_reason(exc: Exception) -> str:
    # Avoid sending tracebacks, filenames and model or log text to the browser.
    known = {
        "model did not return a valid advisory",
        "no valid candidate within the attempt limit",
        "Zircolite failed to ingest records",
        "Zircolite failed to evaluate the rule",
        "inconsistent field casing across datasets",
        "invalid result identities",
    }
    if str(exc) in known:
        return str(exc)
    if isinstance(exc, (ImportError, FileNotFoundError)):
        return "local model or dependency unavailable"
    if isinstance(exc, OSError):
        return "could not read or write a local file"
    return f"{type(exc).__name__} during run. Check the local model and input limits."


class Worker:
    def __init__(self, root: Path, model_path: Path, factory, parent=None):
        self.root = root
        self.model_path = model_path
        self.factory = factory
        self.active = None
        self.lock = parent.lock if parent else Lock()
        self.peers = parent.peers if parent else []
        self.comparing = False
        self.benchmark = None
        self.batch = None
        with self.lock:
            self.peers.append(self)

    @property
    def other_busy(self):
        return any(
            w is not self and (w.active or w.benchmark or w.comparing or w.batch)
            for w in tuple(self.peers)
        )

    @property
    def ready(self):
        return self.model_path.is_file() and (
            self.factory != LocalModel or find_spec("llama_cpp") is not None
        )

    def submit(self, incoming: Path, tries: int) -> str:
        with self.lock:
            if self.other_busy:
                raise HTTPException(409, "another project is busy")
            if self.batch:
                raise HTTPException(409, "a batch is active")
            if self.benchmark:
                raise HTTPException(409, "a benchmark is active")
            if self.comparing:
                raise HTTPException(409, "a rule comparison is active")
            if self.active:
                raise HTTPException(409, "a run is already active")
            folder, state = self.prepare(incoming, tries)
            try:
                Thread(target=self.execute, args=(folder, state), name="sigma-worker").start()
            except RuntimeError:
                self.active = None
                raise HTTPException(503, "could not start the run worker") from None
            return folder.name

    def prepare(self, incoming, tries):
        folder = new_folder(self.root)
        for name, _ in FILES.values():
            (incoming / name).rename(folder / name)
        state = {"tries": tries, "events": [], "status": "running"}
        save(folder / "progress.json", state)
        save(
            folder / "report.json",
            {
                "started": datetime.now(UTC).isoformat(),
                "mode": "local LLM",
                "status": "running",
                "attempts": [],
            },
        )
        self.active = folder.name
        return folder, state

    def execute(self, folder, state):
        def progress(stage, **data):
            state["events"].append({"stage": stage, **data})
            save(folder / "progress.json", state)

        try:
            with closing(self.factory(self.model_path)) as model:
                run(
                    folder / "training.jsonl",
                    folder / "held-out.jsonl",
                    advisory=folder / "advisory.txt",
                    folder=folder,
                    model=model,
                    tries=state["tries"],
                    progress=progress,
                )
            state["status"] = "complete"
        except Exception as exc:  # noqa: BLE001 - record all worker failures at the thread boundary
            state.update(status="failed", error=failure_reason(exc))
            report = json.loads(artifact(folder / "report.json"))
            if report["status"] != "failed":
                stage = "model setup" if not state["events"] else "model cleanup"
                report.update(status="failed", failed_stage=stage)
                save(folder / "report.json", report)
        finally:
            try:
                (folder / "advisory.txt").unlink(missing_ok=True)
                save(folder / "progress.json", state)
            finally:
                with self.lock:
                    self.active = None


def progress_state(folder: Path, worker: Worker) -> dict:
    try:
        active = worker.active
        state = Progress.model_validate_json(artifact(folder / "progress.json")).model_dump(
            exclude_none=True
        )
        if state["status"] == "running" and active != folder.name:
            state["status"] = "interrupted"
        return state
    except ValueError:
        raise HTTPException(422, "invalid progress log") from None


def create_app(
    *, root: Path | None = None, model_path: Path | None = None, factory=LocalModel, parent=None
):
    root = root or Path(os.environ.get("ADV_RUNS", "runs"))
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    worker = Worker(
        root, model_path or Path(os.environ.get("ADV_MODEL", "model.gguf")), factory, parent
    )
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if (
            not re.fullmatch(r"127\.0\.0\.1(:[0-9]{1,5})?", host)
            or (origin and origin != f"http://{host}")
            or request.headers.get("sec-fetch-site") == "cross-site"
            and request.url.path.startswith("/api")
        ):
            return JSONResponse({"detail": "local requests only"}, 403)
        if request.method == "POST" and request.headers.get("x-adv-request") != "1":
            return JSONResponse({"detail": "missing local request header"}, 403)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; connect-src 'self'",
            }
        )
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    @app.get("/api/overview")
    def center():
        return overview.overview(root, worker.active)

    @app.get("/api/status")
    def status():
        return {
            "active": worker.active,
            "other_busy": worker.other_busy,
            "model_ready": worker.ready,
            "benchmark": worker.benchmark,
            "batch": worker.batch,
        }

    @app.post("/api/preview")
    async def preview(request: Request):
        with TemporaryDirectory(dir=root, prefix=".preview-") as temp:
            return await receive_files(request, Path(temp), complete=False)

    @app.post("/api/runs", status_code=202)
    async def start(request: Request, tries: int = Query(5, ge=1, le=5)):
        if worker.active:
            raise HTTPException(409, "a run is already active")
        if not worker.ready:
            raise HTTPException(
                503, "configure a local GGUF model and install the llm dependencies"
            )
        with TemporaryDirectory(dir=root, prefix=".incoming-") as temp:
            await receive_files(request, Path(temp), complete=True)
            return {"id": worker.submit(Path(temp), tries)}

    @app.get("/api/collection.zip")
    def export_collection():
        return collection.archive(root)

    @app.get("/api/runs")
    def history():
        return [
            summary(folder, worker.active)
            for folder in sorted(root.iterdir(), reverse=True)
            if RUN_ID.fullmatch(folder.name) and not folder.is_symlink() and folder.is_dir()
        ]

    @app.get("/api/runs/{run_id}")
    def detail(run_id: str):
        folder = directory(root, run_id)
        data = details(folder, worker.active)
        if data.get("rule") and data["status"] == "complete":
            try:
                data["grade"] = analysis.grade(final_rule(folder))
            except HTTPException:
                data["warnings"].append("rule grading unavailable")
        data["has_logs"] = all(
            path.is_file() and not path.is_symlink()
            for path in (folder / "training.jsonl", folder / "held-out.jsonl")
        )
        if (folder / "progress.json").exists():
            try:
                state = progress_state(folder, worker)
                data["error"] = state.get("error")
                data["events"] = state["events"]
            except HTTPException:
                data["warnings"].append("progress log unavailable")
        return data

    @app.get("/api/runs/{run_id}/progress")
    async def progress(run_id: str):
        folder = directory(root, run_id)
        first = progress_state(folder, worker)

        async def stream():
            # A snapshot contains the entire short stage log. Reconnects never lose a transition.
            current, previous = first, None
            while True:
                if current != previous:
                    yield f"data: {json.dumps(current)}\n\n"
                    previous = current
                if current["status"] != "running":
                    break
                await asyncio.sleep(0.25)
                current = progress_state(folder, worker)

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.get("/api/runs/{run_id}/events")
    def events(
        run_id: str,
        attempt: int | None = Query(None, ge=1, le=5),
        offset: int = Query(0, ge=0),
        limit: int = Query(96, ge=1, le=128),
        outcome: Literal["detected", "missed", "flagged", "benign_clear"] | None = None,
    ):
        folder = directory(root, run_id)
        page = event_page(folder, attempt, offset, limit, outcome)
        attach_reviews(folder, attempt, page)
        return page

    @app.post("/api/runs/{run_id}/recommend")
    async def recommend(run_id: str):
        return await exclusive(knowledge.recommend, root, directory(root, run_id))

    @app.post("/api/runs/{run_id}/optimize")
    async def optimization(run_id: str):
        return await exclusive(analysis.optimize, directory(root, run_id))

    @app.post("/api/runs/{run_id}/compare")
    async def compare_rule(run_id: str, request: Request):
        folder = directory(root, run_id)
        if request.headers.get("content-type", "").split(";")[0] != "text/plain":
            raise HTTPException(415, "send the baseline as plain text")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > RULE_LIMIT:
                raise HTTPException(413, "baseline exceeds 64 KiB")
            body.extend(chunk)
        return await exclusive(compare, folder, bytes(body))

    @app.post("/api/library/{name}/{number}/regression")
    async def regression(name: str, number: int, request: Request):
        suite = await library.payload(request, library.Suite)
        return await exclusive(library.regression, root, name, number, suite)

    async def exclusive(task, *args):
        with worker.lock:
            if (
                worker.other_busy
                or worker.active
                or worker.comparing
                or worker.benchmark
                or worker.batch
            ):
                raise HTTPException(409, "a run or comparison is active")
            worker.comparing = True
        try:
            return await run_in_threadpool(task, *args)
        finally:
            with worker.lock:
                worker.comparing = False

    @app.post("/api/runs/{run_id}/reviews")
    async def review(run_id: str, request: Request, attempt: int | None = Query(None, ge=1, le=5)):
        folder = directory(root, run_id)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "expected a JSON review")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 8192:
                raise HTTPException(413, "review exceeds 8 KiB")
            body.extend(chunk)
        try:
            change = Change.model_validate_json(body)
        except ValueError:
            raise HTTPException(422, "invalid review or note longer than 1000 characters") from None
        return await run_in_threadpool(update_review, folder, attempt, change)

    @app.get("/api/runs/{run_id}/export")
    def export_fields(run_id: str):
        return {"fields": field_names(final_rule(directory(root, run_id)))}

    @app.post("/api/runs/{run_id}/export")
    async def export_query(run_id: str, request: Request):
        folder = directory(root, run_id)
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "expected JSON export options")
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 8192:
                raise HTTPException(413, "export options exceed 8 KiB")
            body.extend(chunk)
        try:
            options = ExportOptions.model_validate_json(body)
        except ValueError:
            raise HTTPException(422, "invalid export options") from None
        rule = await run_in_threadpool(final_rule, folder)
        try:
            return render(rule, options)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None

    @app.get("/api/runs/{run_id}/investigation.zip")
    def investigation_report(run_id: str):
        return casefile.export(directory(root, run_id))

    @app.get("/api/runs/{run_id}/report.pdf")
    def report_pdf(run_id: str):
        data = pdf(directory(root, run_id))
        return Response(
            data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="assessment-{run_id}.pdf"'},
        )

    @app.get("/api/runs/{run_id}/rule")
    def download(run_id: str):
        rule = artifact(directory(root, run_id) / "rule.yml")
        return Response(
            rule,
            media_type="text/yaml",
            headers={"Content-Disposition": 'attachment; filename="rule.yml"'},
        )

    benchmark.routes(app, worker)
    batches.routes(app, worker)
    library.routes(app, root)
    imports.routes(app)
    advisories.routes(app)
    analysis.routes(app, root)
    knowledge.routes(app, root)
    plugins.routes(app, root)
    investigation.routes(app, root)

    if not parent:
        projects.routes(app, root, worker, create_app)
    if DIST.is_dir():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        create_app(), host="127.0.0.1", port=8000, proxy_headers=False, workers=1, access_log=False
    )
