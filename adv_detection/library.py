"""Private, versioned snapshots of explicitly approved final rules."""

from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from typing import Annotated

from fastapi import HTTPException, Request
from pydantic import Field, TypeAdapter

from .evaluator import Sigma
from .exports import final_rule
from .history import RUN_ID, artifact, directory
from .inputs import StrictModel

LOCK = Lock()
LIMIT = 16 * 1024**2
Name = Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,47}$")]


class Approval(StrictModel):
    name: Name
    run: str = Field(pattern=r"^\d{8}T\d{6}Z-[0-9a-f]{10}$")
    tags: list[Name] = Field(max_length=12)
    previous: int = Field(ge=0)


class Version(StrictModel):
    name: Name
    version: int = Field(ge=1)
    run: str = Field(pattern="^" + RUN_ID.pattern + "$")
    tags: list[Name] = Field(max_length=12)
    approved: str
    rule: Sigma


async def payload(request: Request, schema):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "expected JSON")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 8192:
            raise HTTPException(413, "request exceeds 8 KiB")
        body.extend(chunk)
    try:
        return schema.model_validate_json(body)
    except ValueError:
        raise HTTPException(422, "invalid or incomplete form fields") from None


def versions(root: Path) -> list[Version]:
    path = root / "library.json"
    if path.is_symlink():
        raise HTTPException(422, "library unavailable")
    if not path.exists():
        return []
    try:
        return TypeAdapter(list[Version]).validate_json(artifact(path, LIMIT))
    except ValueError:
        raise HTTPException(422, "cannot read the rule library") from None


def lookup(root: Path, name: str, number: int) -> Version:
    for entry in versions(root):
        if entry.name == name and entry.version == number:
            return entry
    raise HTTPException(404, "no such rule version")


def approve(root: Path, item: Approval):
    rule = final_rule(directory(root, item.run))
    with LOCK:
        items = versions(root)
        last = next((v for v in items if v.name == item.name), None)
        if item.previous != (last.version if last else 0):
            raise HTTPException(409, "library changed. reload before approving")
        version = Version(
            name=item.name,
            run=item.run,
            tags=sorted(set(item.tags)),
            version=item.previous + 1,
            approved=datetime.now(UTC).isoformat(),
            rule=rule,
        )
        data = TypeAdapter(list[Version]).dump_json([version, *items])
        if len(data) > LIMIT:
            raise HTTPException(413, "library storage limit reached")
        try:
            with TemporaryDirectory(dir=root) as temp:
                path = Path(temp) / "library.json"
                path.write_bytes(data)
                path.replace(root / "library.json")
        except OSError:
            raise HTTPException(500, "could not save the rule") from None
        return version


def routes(app, root):
    @app.get("/api/library")
    def listing():
        return [
            {
                **entry.model_dump(exclude={"rule"}),
                "title": entry.rule.title,
                "yaml": entry.rule.yaml(),
            }
            for entry in versions(root)
        ]

    @app.post("/api/library", status_code=201)
    async def add(request: Request):
        from starlette.concurrency import run_in_threadpool

        return await run_in_threadpool(approve, root, await payload(request, Approval))

    @app.get("/api/library/{name}/{number}")
    def download(name: str, number: int):
        from fastapi import Response

        entry = lookup(root, name, number)
        return Response(
            entry.rule.yaml(),
            media_type="text/yaml",
            headers={"Content-Disposition": f'attachment; filename="{entry.name}-v{number}.yml"'},
        )
