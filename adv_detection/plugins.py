"""Declarative local adapters. No executable code, templates or user-supplied paths."""

import csv
import io
import json
from typing import Literal

from fastapi import HTTPException, Request, Response
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from .exports import field_names, final_rule
from .history import artifact, directory
from .imports import import_logs, read_upload
from .inputs import RESERVED, FieldName, StrictModel, unique_keys
from .library import Name


class Profile(StrictModel):
    name: Name
    kind: Literal["delimited", "filter-json"]
    delimiter: Literal["\t", "|", ",", ";"] = "\t"
    fields: dict[FieldName, FieldName] = Field(default_factory=dict, max_length=128)
    conjunction: FieldName = "all"


def catalog(root):
    path = root / ".plugins"
    items = {
        "tsv": Profile(name="tsv", kind="delimited"),
        "filters": Profile(name="filters", kind="filter-json"),
    }
    if path.is_symlink():
        raise HTTPException(422, "invalid plugin folder")
    if path.is_dir():
        for file in path.glob("*.json"):
            try:
                profile = Profile.model_validate(
                    json.loads(artifact(file, 16384), object_pairs_hook=unique_keys)
                )
                if (
                    len(items) >= 34
                    or profile.name in items
                    or any(v.lower() in RESERVED for v in profile.fields.values())
                ):
                    raise ValueError
                items[profile.name] = profile
            except (HTTPException, ValueError, RecursionError):
                raise HTTPException(422, "invalid or duplicate plugin configuration") from None
    return items


def parse(profile, raw):
    def rows():
        reader = csv.reader(
            io.StringIO(raw.decode("utf-8-sig"), newline=""),
            delimiter=profile.delimiter,
            strict=True,
        )
        headers = next(reader, [])
        if not headers or not all(headers) or len(set(headers)) != len(headers):
            raise ValueError
        for n, row in enumerate(reader, 2):
            if row:
                yield n, dict(zip(headers, row, strict=True))

    result = import_logs("json", raw, reader=rows())
    result["source"] = profile.name
    result["normalized"].update({k: v for k, v in profile.fields.items() if k in result["columns"]})
    return result


def render(profile, rule):
    names = field_names(rule)
    if len({profile.fields.get(k, k).lower() for k in names}) != len(names):
        raise HTTPException(422, "duplicate destination in plugin")
    filters = []
    for key, values in rule.detection.selection.items():
        field, _, op = key.partition("|")
        filters.append(
            dict(
                field=profile.fields.get(field, field),
                operator=op or "sigma_equals",
                any_of=values if isinstance(values, list) else [values],
            )
        )
    return {profile.conjunction: filters}


def routes(app, root):
    @app.get("/api/plugins")
    def profiles():
        return {k: v.kind for k, v in catalog(root).items()}

    def get(name, kind):
        profile = catalog(root).get(name)
        if not profile or profile.kind != kind:
            raise HTTPException(404, "unknown adapter")
        return profile

    @app.post("/api/plugins/{name}/logs")
    async def logs(name: str, request: Request):
        return await run_in_threadpool(parse, get(name, "delimited"), await read_upload(request))

    @app.get("/api/plugins/{name}/rules/{run}")
    def export(name: str, run: str):
        body = render(get(name, "filter-json"), final_rule(directory(root, run)))
        return Response(
            json.dumps(body, indent=2),
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{name}.json"'},
        )
