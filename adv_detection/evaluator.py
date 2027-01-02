"""Compile one bounded Sigma selection, execute it and join hits to labels."""

import json
from contextlib import closing
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import Field
from sigma.backends.sqlite.sqlite import sqliteBackend
from sigma.collection import SigmaCollection
from sigma.exceptions import SigmaError
from zircolite import ZircoliteCore

from .inputs import Integer, Record, StrictModel, fields, read_text, unique_keys


class RuleError(ValueError):
    pass


Key = Annotated[
    str, Field(pattern=r"^[a-zA-Z_][a-zA-Z0-9_]{0,63}(\|(contains|startswith|endswith))?$")
]
Value = Annotated[str, Field(min_length=1, max_length=256, pattern=r"^[^\x00-\x1f]+$")] | Integer
Values = Annotated[list[Value], Field(min_length=1, max_length=12)]


class Detection(StrictModel):
    selection: dict[Key, Value | Values] = Field(min_length=1, max_length=12)
    condition: Literal["selection"] = "selection"


class Sigma(StrictModel):
    title: str = Field(min_length=1, max_length=120, pattern=r"^[^\x00-\x1f]+$")
    status: Literal["experimental", "test", "stable"] = "experimental"
    logsource: dict[Literal["category", "product", "service"], str] = Field(min_length=1)
    detection: Detection
    level: Literal["informational", "low", "medium", "high", "critical"] = "medium"

    def yaml(self) -> str:
        return yaml.safe_dump(self.model_dump(), sort_keys=False, allow_unicode=True)


def load_rule(path: Path) -> Sigma:
    class Loader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            return unique_keys(self.construct_pairs(node, deep=deep))

    text = read_text(path, 65536)
    try:
        for count, token in enumerate(yaml.scan(text), 1):
            if count > 4096:
                raise RuleError("rule complexity limit exceeded")
            if isinstance(
                token, (yaml.tokens.AliasToken, yaml.tokens.AnchorToken, yaml.tokens.TagToken)
            ):
                raise RuleError("aliases and tags disabled")
        return Sigma.model_validate(yaml.load(text, Loader=Loader))
    except (yaml.YAMLError, ValueError, RecursionError):
        raise RuleError("expected a single supported Sigma selection") from None


def compile_rule(rule: Sigma, training_fields: set[str]) -> dict:
    for key, value in rule.detection.selection.items():
        if key.split("|")[0] not in training_fields:
            raise RuleError("selection references a field absent from training")
        if "|" in key and any(
            type(x) is not str for x in (value if isinstance(value, list) else [value])
        ):
            raise RuleError("string modifiers require strings")
    try:
        collection = SigmaCollection.from_yaml(rule.yaml())
        output = sqliteBackend().convert(collection, output_format="zircolite")
        [compiled] = json.loads(output)
        if len(compiled["rule"]) != 1 or compiled["result_type"] != "event":
            raise RuleError("expected one event query")
        return compiled
    except (SigmaError, ValueError, TypeError, KeyError, NotImplementedError):
        raise RuleError("pySigma could not compile this selection") from None


class Score(StrictModel):
    detected: list[str]
    missed: list[str]
    flagged: list[str]
    benign_clear: int

    @property
    def errors(self) -> int:
        return len(self.missed) + len(self.flagged)

    def counts(self) -> dict[str, int]:
        return {
            "detected": len(self.detected),
            "missed": len(self.missed),
            "flagged": len(self.flagged),
            "benign_clear": self.benign_clear,
        }


BATCH_SIZE = 4096


def evaluate(compiled: dict, records: list[Record]) -> Score:
    # Explicit keys preserve identity even if Zircolite batches heterogeneous rows
    # by shape. Missing fields (including on held-out data) are SQL NULL.
    columns = fields(records) | set(compiled["required_fields"])
    if len({k.lower() for k in columns}) != len(columns):
        raise ValueError("inconsistent field casing across datasets")
    # The supported Sigma subset has only row-local predicates. Use the same schema
    # for every batch so absent fields still have SQL NULL semantics.
    score = Score(detected=[], missed=[], flagged=[], benign_clear=0)
    for start in range(0, len(records), BATCH_SIZE):
        _score_batch(compiled, records[start : start + BATCH_SIZE], columns, score)
    return score


def _score_batch(compiled, records, columns, score):
    with closing(ZircoliteCore(config="")) as core:
        core.create_db(", ".join(f'"{k}"' for k in sorted(columns)))
        if not core.insert_data_to_db(
            [dict(row_id=i, **r.event) for i, r in enumerate(records, 1)]
        ):
            raise RuntimeError("Zircolite failed to ingest records")
        core.db_connection.execute("PRAGMA query_only=ON")
        result = core.execute_rule(compiled)
        if core.rules_in_error or core.regex_timeouts:
            raise RuntimeError("Zircolite failed to evaluate the rule")
        hits = {row["row_id"] for row in result.get("matches", [])}
        if len(hits) != result.get("count", 0) or not hits.issubset(range(1, len(records) + 1)):
            raise RuntimeError("invalid result identities")
    for i, r in enumerate(records, 1):
        if r.label == "malicious":
            (score.detected if i in hits else score.missed).append(r.id)
        elif i in hits:
            score.flagged.append(r.id)
        else:
            score.benign_clear += 1
