"""Assemble an allowlist of example inputs and installed dependency notices."""

import shutil
import sys
from importlib.metadata import distributions
from pathlib import Path

from adv_detection.benchmark import CASES

target = Path(sys.argv[1])


def copy(source: Path, destination: Path):
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"expected regular file {source}")
    shutil.copyfile(source, destination)


for case in CASES:
    for name in ("advisory.txt", "training.jsonl", "held-out.jsonl"):
        source = Path("examples") / case / name
        copy(source, target / source)

for filename in (
    "examples/train.jsonl",
    "examples/held-out.jsonl",
    "rules/collection.json",
    "rules/vault-exports-v1.yml",
):
    copy(Path(filename), target / filename)

notices = target / "notices"
for name in ("react", "react-dom", "scheduler", "@fontsource/ibm-plex-mono"):
    copy(Path("frontend/node_modules") / name / "LICENSE", notices / name / "LICENSE")
for package in distributions():
    for file in package.files or []:
        if (
            any(s in file.name.lower() for s in ("license", "copying", "notice"))
            and ".dist-info/" in str(file)
            and ".." not in file.parts
        ):
            copy(Path(package.locate_file(file)), notices / file)
