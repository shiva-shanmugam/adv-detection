"""Compare a separate baseline to a frozen run without resubmitting the winner."""

from difflib import unified_diff
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import HTTPException

from .evaluator import RuleError, Score, compile_rule, evaluate, load_rule
from .history import artifact, attempt_directory, summary
from .inputs import LOG_LIMIT, Record, check_split, fields, load_records

RULE_LIMIT = 65536


def _logs(path: Path) -> list[Record]:
    if path.is_symlink() or not path.is_file():
        raise HTTPException(422, "comparison needs both original log files")
    return load_records(path)


def _compare_split(
    path: Path, counts: dict, rows: list[Record], compiled: dict, regression: bool
) -> dict:
    saved = Score.model_validate_json(artifact(path, LOG_LIMIT))
    detected, missed, flagged = set(saved.detected), set(saved.missed), set(saved.flagged)
    malicious = {row.id for row in rows if row.label == "malicious"}
    if (
        saved.counts() != counts
        or sum(counts.values()) != len(rows)
        or detected | missed != malicious
        or len(malicious) != len(saved.detected) + len(saved.missed)
        or len(flagged) != len(saved.flagged)
        or not flagged.issubset(row.id for row in rows if row.label == "benign")
    ):
        raise HTTPException(422, "recorded scores and event labels disagree")

    baseline = evaluate(compiled, rows)
    if regression:
        losses = sorted(detected - set(baseline.detected))
        additions = sorted(set(baseline.flagged) - flagged)
        return {
            "original": counts,
            "candidate": baseline.counts(),
            "new_misses": len(losses),
            "new_flags": len(additions),
            "miss_ids": losses[:10],
            "flag_ids": additions[:10],
        }
    final_hits = detected | flagged
    baseline_hits = set(baseline.detected) | set(baseline.flagged)
    # Offsets refer to the unfiltered events endpoint, so the browser can inspect
    # differences without transferring every raw log in the comparison response.
    changes = {"final_only": [], "baseline_only": []}
    for index, row in enumerate(rows):
        if (row.id in final_hits) != (row.id in baseline_hits):
            changes["final_only" if row.id in final_hits else "baseline_only"].append(index)
    return {"final": counts, "baseline": baseline.counts(), **changes}


def compare(folder: Path, raw: bytes, *, regression: bool = False) -> dict:
    report = summary(folder, None)
    if report["status"] != "complete":
        raise HTTPException(409, "choose a completed run")
    attempt = attempt_directory(folder, report["selected_attempt"])
    final = artifact(folder / "rule.yml", RULE_LIMIT)
    if final != artifact(attempt / "rule.yml", RULE_LIMIT):
        raise HTTPException(422, "final rule differs from the selected attempt")
    try:
        with TemporaryDirectory() as temp:
            path = Path(temp) / "baseline.yml"
            path.write_bytes(raw)
            baseline = load_rule(path)
    except (ValueError, RecursionError):
        raise HTTPException(422, "expected one supported UTF-8 Sigma selection") from None
    try:
        training = _logs(folder / "training.jsonl")
        held = _logs(folder / "held-out.jsonl")
        check_split(training, held)
        compiled = compile_rule(baseline, fields(training))
        return {
            "title": baseline.title,
            "diff": "\n".join(
                list(unified_diff(final.splitlines(), baseline.yaml().splitlines(), lineterm=""))[
                    2:
                ]
            ),
            "training": _compare_split(
                attempt / "training.json", report["training"], training, compiled, regression
            ),
            "held_out": _compare_split(
                folder / "held-out.json", report["held_out"], held, compiled, regression
            ),
        }
    except RuleError as exc:
        raise HTTPException(422, str(exc)) from None
    except (ValueError, OSError, RuntimeError):
        raise HTTPException(422, "could not compare the baseline with these saved logs") from None
