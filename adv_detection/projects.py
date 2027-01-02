"""Explicit per-request project routing with no process-wide current project."""

import re

from fastapi import HTTPException, Request
from starlette.responses import JSONResponse

from .inputs import StrictModel
from .library import Name, payload

SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")


class Project(StrictModel):
    name: Name


def routes(app, root, worker, create_app):
    base = root / ".projects"
    children = {}

    def listing():
        if base.is_symlink():
            raise HTTPException(422, "project storage unavailable")
        return (
            sorted(
                p.name
                for p in base.iterdir()
                if SLUG.fullmatch(p.name) and not p.is_symlink() and p.is_dir()
            )
            if base.is_dir()
            else []
        )

    @app.get("/api/projects")
    def projects():
        return listing()

    @app.post("/api/projects", status_code=201)
    async def create(request: Request):
        name = (await payload(request, Project)).name
        with worker.lock:
            existing = listing()
            if name == "default" or name in existing or len(existing) >= 64:
                raise HTTPException(409, "choose a unique name / up to 64 projects")
            try:
                (base / name).mkdir(mode=0o700, parents=True)
            except OSError:
                raise HTTPException(422, "unable to create project") from None
        return {"name": name}

    async def dispatch(scope, receive, send):
        name = scope["path_params"]["slug"]
        path = base / name
        if (
            not SLUG.fullmatch(name)
            or name == "default"
            or base.is_symlink()
            or path.is_symlink()
            or not path.is_dir()
        ):
            return await JSONResponse({"detail": "project unavailable"}, 404)(scope, receive, send)
        if name not in children:
            children[name] = create_app(
                root=path, model_path=worker.model_path, factory=worker.factory, parent=worker
            )
        suffix = scope["path"].removeprefix(scope["root_path"])
        await children[name](
            {**scope, "root_path": "", "path": "/api" + suffix, "path_params": {}}, receive, send
        )

    app.mount("/api/project/{slug}", dispatch)
