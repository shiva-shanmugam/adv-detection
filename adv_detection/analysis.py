"""Local post-run analysis. Never feeds results back to the generator."""

from datetime import UTC, datetime
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .comparison import _logs
from .history import directory, summary
from .inputs import FieldName, StrictModel

Split = Literal["training", "held-out"]


def dataset(folder, split):
    if summary(folder, None)["status"] != "complete":
        raise HTTPException(409, "choose a completed run")
    try:
        return _logs(folder / f"{split}.jsonl")
    except (OSError, ValueError):
        raise HTTPException(422, "invalid saved events") from None


def instant(value):
    if isinstance(value, str):
        try:
            stamp = datetime.fromisoformat(value)
            if stamp.tzinfo:
                return stamp.astimezone(UTC)
        except (ValueError, OverflowError):
            pass
    return None


class Sequence(StrictModel):
    split: Split
    group: FieldName
    field: FieldName
    first: str = Field(min_length=1, max_length=256)
    second: str = Field(min_length=1, max_length=256)
    time: FieldName | None = None
    window: int = Field(ge=1, le=604800)


def correlate(rows, query):
    eligible = []
    for pos, row in enumerate(rows):
        group = row.event.get(query.group)
        value = row.event.get(query.field)
        stamp = instant(row.event.get(query.time)) if query.time else pos
        if type(group) not in (int, str) or group == "" or value is None or stamp is None:
            continue
        eligible.append((stamp, pos, group, str(value)))
    if not eligible:
        raise HTTPException(422, "no events with the specified fields and valid ordering")
    latest = {}
    matches = []
    count = 0
    for stamp, pos, group, value in sorted(eligible):
        if value == query.second and group in latest:
            start, i = latest[group]
            distance = (stamp - start).total_seconds() if query.time else pos - i
            if distance <= query.window:
                count += 1
                if count <= 50:
                    matches.append(
                        {
                            "first": rows[i].id,
                            "second": rows[pos].id,
                            "distance": distance,
                            "group": str(group)[:256],
                        }
                    )
        if value == query.first:
            latest[group] = (stamp, pos)
    return {"matches": matches, "count": count, "skipped": len(rows) - len(eligible)}


def routes(app, root):
    from starlette.concurrency import run_in_threadpool

    from .library import payload

    def search(folder, query):
        return correlate(dataset(folder, query.split), query)

    from fastapi import Request

    @app.post("/api/runs/{run_id}/correlate")
    async def sequence(run_id: str, request: Request):
        query = await payload(request, Sequence)
        return await run_in_threadpool(search, directory(root, run_id), query)


def optimize(folder):
    from .evaluator import compile_rule, evaluate
    from .exports import final_rule
    from .inputs import fields

    rule = final_rule(folder)
    rows = dataset(folder, "training")
    columns = fields(rows)

    def score(candidate):
        try:
            return evaluate(compile_rule(candidate, columns), rows)
        except (ValueError, RuntimeError, OSError):
            raise HTTPException(422, "could not score the training selection") from None

    original = score(rule)
    variants = []
    if len(rule.detection.selection) > 1:
        for field in rule.detection.selection:
            candidate = rule.model_copy(deep=True)
            del candidate.detection.selection[field]
            trial = score(candidate)
            variants.append(
                {
                    "removed": field,
                    "counts": trial.counts(),
                    "same": original == trial,
                    "recovered": len(set(original.missed) - set(trial.missed)),
                    "lost": len(set(original.detected) - set(trial.detected)),
                    "new_flags": len(set(trial.flagged) - set(original.flagged)),
                }
            )
    return {
        "counts": original.counts(),
        "noise": noise(folder, rule, rows, original, score),
        "missed": original.missed[:10],
        "flagged": original.flagged[:10],
        "variants": variants,
    }


def grade(rule):
    from .exports import ExportOptions, field_names, render

    selection = rule.detection.selection
    values = [v if isinstance(v, list) else [v] for v in selection.values()]
    checks = [
        ("specificity", "multiple distinct fields", len(field_names(rule)) > 1),
        (
            "specificity",
            "at least one exact condition without wildcards",
            any(
                "|" not in key and all("*" not in str(v) and "?" not in str(v) for v in vs)
                for key, vs in zip(selection, values, strict=True)
            ),
        ),
        (
            "maintenance",
            "at most six conditions and six alternatives per condition",
            len(selection) <= 6 and max(map(len, values)) <= 6,
        ),
        ("maintenance", "no duplicate alternatives", all(len(v) == len(set(v)) for v in values)),
    ]
    for target in ("splunk", "elastic", "sentinel"):
        ok = True
        try:
            render(rule, ExportOptions(target=target))
        except ValueError:
            ok = False
        checks.append(("portability", f"{target} export renders with default fields", ok))
    return {
        "score": sum(bool(ok) for _, _, ok in checks),
        "checks": [dict(area=a, test=t, passed=p) for a, t, p in checks],
    }


def noise(folder, rule, rows, original, score):
    from .evaluator import Detection
    from .exports import field_names
    from .history import attempt_directory
    from .reviews import read_reviews

    attempt = summary(folder, None)["selected_attempt"]
    decisions = read_reviews(attempt_directory(folder, attempt))
    reviewed = {
        k
        for k in original.flagged
        if k in decisions and decisions[k].status in ("confirmed", "exception")
    }
    suggestions = []
    result = dict(reviewed=len(reviewed), suggestions=suggestions)
    if not reviewed or not original.detected or len(rule.detection.selection) >= 12:
        return result
    index = {r.id: r.event for r in rows}
    first = index[original.detected[0]]
    trials = 0
    for field in sorted(first.keys() - set(field_names(rule))):
        value = first[field]
        if (
            not isinstance(value, str)
            or len(value) > 120
            or any(t in value for t in ("*", "?", "\\"))
        ):
            continue
        if not all(index[k].get(field) == value for k in original.detected) or all(
            index[k].get(field) == value for k in reviewed
        ):
            continue
        candidate = rule.model_copy(deep=True)
        try:
            candidate.detection = Detection(selection={**rule.detection.selection, field: value})
        except ValueError:
            continue
        trial = score(candidate)
        trials += 1
        reduced = reviewed - set(trial.flagged)
        if (
            reduced
            and trial.detected == original.detected
            and set(trial.flagged) <= set(original.flagged)
        ):
            suggestions.append(
                dict(field=field, value=value, removed=len(reduced), counts=trial.counts())
            )
        if trials >= 5:
            break
    return result
