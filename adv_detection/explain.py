"""Read-only, per-condition diagnostics for one page of saved events."""

import json
import sqlite3
from pathlib import Path

from .evaluator import Detection, compile_rule, evaluate, load_rule
from .inputs import Record, unique_keys


def explain_page(rule_path: Path, items: list[dict]) -> dict:
    if not items:
        return {}
    if rule_path.is_symlink() or not rule_path.is_file():
        return {"explanation_error": "saved rule unavailable"}
    try:
        rule = load_rule(rule_path)
        records = [
            Record.model_validate(json.loads(item["line"], object_pairs_hook=unique_keys))
            for item in items
        ]
        if len({record.id for record in records}) != len(records):
            raise ValueError
        checks = []
        traces = [[] for _ in records]
        # Use the actual backend for modifiers, alternatives and SQLite type semantics.
        # Only the saved selection supplies keys, never metadata or model input.
        for key, values in rule.detection.selection.items():
            field, _, modifier = key.partition("|")
            term = rule.model_copy(update={"detection": Detection(selection={key: values})})
            result = evaluate(compile_rule(term, {field}), records)
            hits = set(result.detected) | set(result.flagged)
            options = values if isinstance(values, list) else [values]
            checks.append(
                {
                    "field": field,
                    "operator": modifier or "equals",
                    "precision_warning": any(
                        isinstance(v, int) and int(float(v)) != v for v in options
                    ),
                    "expected": [json.dumps(v, ensure_ascii=False) for v in options],
                }
            )
            for trace, record in zip(traces, records, strict=True):
                trace.append(
                    {
                        "passed": record.id in hits,
                        # Keep 64-bit integers exact and distinguish absent, null and "null".
                        "actual": json.dumps(record.event[field], ensure_ascii=False)
                        if field in record.event
                        else None,
                    }
                )
    except (OSError, ValueError, TypeError, RuntimeError, sqlite3.Error):
        return {"explanation_error": "could not check the saved rule against these logs"}

    for item, record, trace in zip(items, records, traces, strict=True):
        matched = item["outcome"] in ("detected", "flagged")
        malicious = item["outcome"] in ("detected", "missed")
        if all(t["passed"] for t in trace) != matched or (record.label == "malicious") != malicious:
            item["explanation_error"] = "saved rule or log disagrees with the recorded outcome"
        else:
            item["trace"] = trace
    return {"conditions": checks}
