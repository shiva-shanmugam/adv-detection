"""Portable YAML collections. The manifest contains references, never saved evidence."""

import argparse
import io
import json
from pathlib import Path
from typing import Literal
from zipfile import ZipFile

from fastapi import HTTPException, Response
from pydantic import Field, model_validator

from .benchmark import CASES, EXAMPLES
from .comparison import compare
from .evaluator import compile_rule, evaluate, load_rule
from .history import RUN_ID, artifact, directory
from .inputs import StrictModel, check_split, fields, load_records, unique_keys
from .library import Mapping, Name, versions


class Entry(Mapping):
    name: Name
    version: int = Field(ge=1, le=999999)
    examples: list[Name] = Field(default_factory=list, max_length=6)
    runs: list[str] = Field(default_factory=list, max_length=10)

    @property
    def filename(self):
        return f"{self.name}-v{self.version}.yml"

    @model_validator(mode="after")
    def check_sources(self):
        if not self.examples and not self.runs:
            raise ValueError
        if set(self.examples) - {"orchard-vault", *CASES} or any(
            not RUN_ID.fullmatch(i) for i in self.runs
        ):
            raise ValueError
        return self


class Collection(StrictModel):
    format: Literal[1] = 1
    rules: list[Entry] = Field(min_length=1, max_length=1000)


def archive(root):
    items = versions(root)
    if not items:
        raise HTTPException(404, "approve a rule first")
    if len(items) > 1000:
        raise HTTPException(413, "collection exceeds 1000 versions")
    files = {}
    entries = []
    for v in sorted(items, key=lambda r: (r.name, r.version)):
        entry = Entry(name=v.name, version=v.version, runs=[v.run], techniques=v.techniques)
        if entry.filename in files:
            raise HTTPException(422, "duplicate rule version")
        entries.append(entry)
        files[entry.filename] = v.rule.yaml()
    files["collection.json"] = Collection(rules=entries).model_dump_json(indent=2) + "\n"
    data = io.BytesIO()
    with ZipFile(data, "w") as bundle:
        for name, text in files.items():
            bundle.writestr(name, text)
    return Response(
        data.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="rules.zip"'},
    )


def check(folder: Path, root: Path):
    manifest = Collection.model_validate(
        json.loads(artifact(folder / "collection.json"), object_pairs_hook=unique_keys)
    )
    names = {entry.filename for entry in manifest.rules}
    if len(names) != len(manifest.rules) or names != {
        p.name for p in folder.iterdir() if p.suffix in (".yml", ".yaml")
    }:
        raise ValueError("unlisted, duplicate or missing rule")
    results = []
    for entry in manifest.rules:
        path = folder / entry.filename
        raw = artifact(path, 65536).encode()
        rule = load_rule(path)
        for example in entry.examples:
            source = EXAMPLES if example == "orchard-vault" else EXAMPLES / example
            train = load_records(
                source / ("train.jsonl" if source == EXAMPLES else "training.jsonl")
            )
            held = load_records(source / "held-out.jsonl")
            check_split(train, held)
            compiled = compile_rule(rule, fields(train))
            for split, rows in (("training", train), ("held_out", held)):
                score = evaluate(compiled, rows)
                results.append(
                    dict(
                        rule=entry.filename,
                        case=example,
                        split=split,
                        misses=len(score.missed),
                        flags=len(score.flagged),
                    )
                )
        for run in entry.runs:
            report = compare(directory(root, run), raw, regression=True)
            for split in ("training", "held_out"):
                results.append(
                    dict(
                        rule=entry.filename,
                        case=run,
                        split=split,
                        misses=report[split]["new_misses"],
                        flags=report[split]["new_flags"],
                    )
                )
    return results


def main():
    parser = argparse.ArgumentParser(
        description="Check a local rule collection against saved runs or fixed examples"
    )
    parser.add_argument("collection", type=Path)
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    args = parser.parse_args()
    try:
        results = check(args.collection, args.runs)
    except (HTTPException, ValueError, RecursionError, RuntimeError, OSError):
        parser.exit(2, "invalid collection or missing or incompatible regression data\n")
    print(json.dumps(results, indent=2))
    if any(row["misses"] or row["flags"] for row in results):
        parser.exit(1, "regression detected\n")


if __name__ == "__main__":
    main()
