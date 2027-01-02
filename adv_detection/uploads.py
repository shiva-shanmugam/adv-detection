"""Bound multipart input before spooling. Only server-defined names reach the filesystem."""

from pathlib import Path

from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import FormData, UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from .inputs import ADVISORY_LIMIT, LOG_LIMIT, advisory_text, check_split, load_records
from .quality import audit

FILES = {
    "advisory": ("advisory.txt", ADVISORY_LIMIT),
    "training": ("training.jsonl", LOG_LIMIT),
    "held_out": ("held-out.jsonl", LOG_LIMIT),
}
MAX_BODY = 2 * LOG_LIMIT + ADVISORY_LIMIT + 65536


def invalid(field, message, status=422):
    return HTTPException(status, {"field": field, "message": message})


def validate(form: FormData, destination: Path, complete: bool) -> dict:
    if len(form.multi_items()) != len(form) or not form or set(form) - FILES.keys():
        raise HTTPException(422, "expected distinct advisory, training or held_out file parts")
    preview = {}
    records = {}
    for field, (name, limit) in FILES.items():
        part = form.get(field)
        if part is None and not complete:
            continue
        if not isinstance(part, UploadFile):
            raise invalid(field, "choose a file")
        if part.size is None or part.size > limit:
            raise invalid(field, f"file exceeds {limit} bytes", 413)
        path = destination / name
        with path.open("xb") as out:
            while chunk := part.file.read(65536):
                out.write(chunk)
        try:
            if field == "advisory":
                preview[field] = {"text": advisory_text(path)}
            else:
                rows = load_records(path)
                records[field] = rows
                preview[field] = {
                    "count": len(rows),
                    "malicious": sum(r.label == "malicious" for r in rows),
                    "text": "\n".join(r.model_dump_json() for r in rows[:3])[:4096],
                }
        except UnicodeError:
            raise invalid(field, "expected UTF-8 text") from None
        except ValueError as exc:
            raise invalid(field, str(exc)) from None
    # Multipart makes two copies when the same file is selected twice. Preserve
    # the CLI's separation of advisory and held-out inputs before model access.
    if "advisory" in preview and "held_out" in records:
        with (destination / FILES["held_out"][0]).open(encoding="utf-8-sig") as source:
            held_text = source.read(ADVISORY_LIMIT + 1)
        if preview["advisory"]["text"].strip() == held_text.strip():
            raise invalid("advisory", "advisory and held-out logs must be separate files")
    if len(records) == 2:
        try:
            check_split(records["training"], records["held_out"])
        except ValueError as exc:
            raise invalid("held_out", str(exc)) from None
    if not complete and len(records) == 2:
        preview["quality"] = audit(**records)
    return preview


async def receive_files(
    request: Request, destination: Path, *, complete: bool, cases: int = 0
) -> dict:
    if request.headers.get("content-type", "").split(";")[0] != "multipart/form-data":
        raise HTTPException(415, "multipart upload required")
    size = request.headers.get("content-length", "0")
    if not size.isdecimal() or len(size) > 10 or int(size) > MAX_BODY:
        raise HTTPException(413, "upload too large")

    async def bounded_stream():
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > MAX_BODY:
                raise HTTPException(413, "upload too large")
            yield chunk

    try:
        form = await MultiPartParser(
            request.headers, bounded_stream(), max_files=3 * max(1, cases), max_fields=0
        ).parse()
    except (MultiPartException, ValueError):
        raise HTTPException(400, "invalid multipart upload") from None
    try:
        if cases:
            expected = {f"{i}-{field}" for i in range(cases) for field in FILES}
            if set(form.keys()) != expected or len(form.multi_items()) != len(expected):
                raise HTTPException(422, "each case needs three distinct files")
            for i in range(cases):
                parts = FormData({field: form[f"{i}-{field}"] for field in FILES})
                folder = destination / str(i)
                folder.mkdir()
                try:
                    await run_in_threadpool(validate, parts, folder, True)
                except HTTPException as exc:
                    message = exc.detail
                    if isinstance(message, dict):
                        message = f"{message['field']} / {message['message']}"
                    raise HTTPException(exc.status_code, f"case {i + 1} / {message}") from None
            return {}
        return await run_in_threadpool(validate, form, destination, complete)
    finally:
        await form.close()
