"""Read-only retrieval from saved advisory facts and analyst-approved rules."""

import re

from fastapi import HTTPException, Request
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from .history import RUN_ID, artifact
from .inputs import StrictModel
from .library import payload, versions
from .model import Advisory


def terms(text):
    return set(re.findall(r"[\w.-]+", text.casefold()))


class Query(StrictModel):
    text: str = Field(min_length=1, max_length=512)


def search(root, query):
    wanted = terms(query.text)
    if not wanted:
        raise HTTPException(422, "enter a product, field or rule name")
    results = []
    skipped = 0

    def add(kind, title, body, run):
        matched = sorted(wanted & terms(title + " " + body))
        if matched:
            results.append(
                dict(
                    kind=kind,
                    title=title,
                    matched=matched,
                    run=run,
                    body=body[:4096],
                    shortened=len(body) > 4096,
                )
            )

    for folder in sorted(root.iterdir(), reverse=True):
        if (
            not RUN_ID.fullmatch(folder.name)
            or folder.is_symlink()
            or not (folder / "advisory.json").exists()
        ):
            continue
        try:
            facts = Advisory.model_validate_json(artifact(folder / "advisory.json"))
        except (HTTPException, ValueError):
            skipped += 1
            continue
        add(
            "advisory",
            facts.product,
            "\n".join(facts.versions + facts.expected_log_traces),
            folder.name,
        )
    for item in versions(root):
        add(
            "rule",
            f"{item.name} v{item.version}",
            " ".join(item.tags + item.techniques) + "\n" + item.rule.yaml(),
            item.run,
        )
    results.sort(key=lambda entry: len(entry["matched"]), reverse=True)
    return dict(total=len(results), skipped=skipped, items=results[:25])


def routes(app, root):
    @app.post("/api/knowledge")
    async def lookup(request: Request):
        return await run_in_threadpool(search, root, await payload(request, Query))


def recommend(root, folder):
    from .analysis import dataset
    from .evaluator import compile_rule, evaluate
    from .exports import field_names
    from .inputs import fields

    rows = dataset(folder, "training")
    available = fields(rows)
    words = set()
    if (folder / "advisory.json").exists():
        try:
            facts = Advisory.model_validate_json(artifact(folder / "advisory.json"))
            words = terms(" ".join([facts.product, *facts.expected_log_traces]))
        except ValueError:
            raise HTTPException(422, "saved facts unavailable") from None
    latest = {}
    for item in versions(root):
        latest.setdefault(item.name, item)
    candidates = []
    for item in latest.values():
        required = set(field_names(item.rule))
        if item.run == folder.name or not required <= available:
            continue
        hits = words & terms(
            item.rule.title + " " + " ".join(item.tags) + " " + str(item.rule.detection.selection)
        )
        candidates.append((len(hits), item, sorted(hits), sorted(required)))
    results = []
    for _, item, hits, required in sorted(candidates, key=lambda r: -r[0])[:5]:
        data = dict(
            name=item.name, version=item.version, source=item.run, words=hits, fields=required
        )
        try:
            data["counts"] = evaluate(compile_rule(item.rule, available), rows).counts()
        except (ValueError, RuntimeError, OSError):
            data["error"] = "training replay failed"
        results.append(data)
    return dict(eligible=len(candidates), items=results)
