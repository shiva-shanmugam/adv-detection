"""Render local query files from the bounded, saved Sigma selection only."""

import json
import re
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import Field
from sigma.types import SigmaString

from .evaluator import Sigma, compile_rule, load_rule
from .history import artifact, attempt_directory, summary
from .inputs import RESERVED, StrictModel


class ExportOptions(StrictModel):
    target: Literal["splunk", "elastic", "sentinel"]
    source: str = Field(default="", max_length=128)
    mapping: dict[str, str] = Field(default_factory=dict, max_length=12)


def field_names(rule: Sigma) -> list[str]:
    return list(dict.fromkeys(key.split("|")[0] for key in rule.detection.selection))


def final_rule(folder: Path) -> Sigma:
    report = summary(folder, None)
    if report["status"] != "complete":
        raise HTTPException(409, "exports require a completed run")
    selected = attempt_directory(folder, report["selected_attempt"]) / "rule.yml"
    path = folder / "rule.yml"
    if artifact(path, 65536) != artifact(selected, 65536):
        raise HTTPException(422, "final rule differs from the selected attempt")
    try:
        rule = load_rule(path)
        names = set(field_names(rule))
        if RESERVED.intersection(name.lower() for name in names):
            raise ValueError
        compile_rule(rule, names)
        return rule
    except (ValueError, OSError):
        raise HTTPException(422, "invalid saved Sigma rule") from None


def _literal(value: str | int) -> str | int:
    if isinstance(value, int):
        if abs(value) > 2**53 - 1:
            raise ValueError("integer exceeds portable query precision")
        return value
    parts = SigmaString(value).s
    if any(not isinstance(part, str) for part in parts):
        raise ValueError("embedded Sigma wildcards are unsupported. use the original Sigma file")
    return "".join(parts)


def _elastic(field: str, op: str, value: str | int) -> dict:
    if not op:
        return {"term": {field: value}}
    literal = re.sub(r"([\\*?])", r"\\\1", str(value))
    pattern = ("*" if op != "startswith" else "") + literal + ("*" if op != "endswith" else "")
    return {"wildcard": {field: {"value": pattern, "case_insensitive": True}}}


def _splunk(field: str, op: str, value: str | int) -> str:
    if isinstance(value, int):
        return f"'{field}' = {value}"
    if "`" in value or "$" in value:
        raise ValueError("Splunk macro or token characters are unsupported in rule values")
    if not op:
        return f"'{field}' = {json.dumps(value, ensure_ascii=False)}"
    # Escape pattern syntax first, then quote the entire string for SPL.
    literal = re.sub(r"([\\.^$|?*+(){}\[\]])", r"\\\1", value)
    pattern = (
        "(?i)" + ("^" if op == "startswith" else "") + literal + ("$" if op == "endswith" else "")
    )
    return f"match('{field}', {json.dumps(pattern, ensure_ascii=False)})"


def _sentinel(field: str, op: str, value: str | int) -> str:
    literal = str(value) if isinstance(value, int) else '@"' + value.replace('"', '""') + '"'
    return f"['{field}'] {op or '=='} {literal}"


def render(rule: Sigma, options: ExportOptions) -> dict:
    target, source = options.target, options.source
    names = field_names(rule)
    if options.mapping.keys() - set(names):
        raise ValueError("unknown field in mapping")
    mapping = {name: options.mapping.get(name, name) for name in names}
    if any(
        not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*", name)
        or len(name) > 128
        for name in mapping.values()
    ):
        raise ValueError("use simple field names or dot-separated names up to 128 characters")
    if len(set(mapping.values())) != len(mapping):
        raise ValueError("choose a distinct destination for each field")
    prefix = ""
    if source:
        if target == "splunk" and re.fullmatch(r"[a-z0-9_][a-z0-9_-]*", source):
            prefix = f'index="{source}"\n'
        elif target == "sentinel" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", source):
            prefix = f"['{source}']\n"
        else:
            raise ValueError("invalid index or table name")

    filters, groups = [], []
    for key, raw in rule.detection.selection.items():
        name, _, op = key.partition("|")
        field = mapping[name]
        values = [_literal(v) for v in (raw if isinstance(raw, list) else [raw])]
        if target == "elastic":
            terms = [_elastic(field, op, v) for v in values]
            filters.append(
                terms[0]
                if len(terms) == 1
                else {"bool": {"should": terms, "minimum_should_match": 1}}
            )
        else:
            convert = _splunk if target == "splunk" else _sentinel
            joiner = " OR " if target == "splunk" else " or "
            groups.append("(" + joiner.join(convert(field, op, v) for v in values) + ")")
    if target == "elastic":
        query = json.dumps({"query": {"bool": {"filter": filters}}}, ensure_ascii=False, indent=2)
    else:
        joiner = "\n    AND " if target == "splunk" else "\n    and "
        query = prefix + "| where " + joiner.join(groups)
    ext = {"splunk": "spl", "elastic": "json", "sentinel": "kql"}[target]
    return {"filename": f"rule-{target}.{ext}", "query": query + "\n"}
