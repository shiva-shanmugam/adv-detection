"""Measure a fixed rule or the local drafting pipeline on local labelled recordings."""

import argparse
import hashlib
import json
from contextlib import closing, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .inputs import ADVISORY_LIMIT, LOG_LIMIT, read_text
from .model import LocalModel
from .run import run


class TimedModel:
    def __init__(self, model):
        self.model = model
        self.seconds = 0.0

    def complete(self, *args):
        start = perf_counter()
        try:
            return self.model.complete(*args)
        finally:
            self.seconds += perf_counter() - start


def rates(c):
    tp, fn, fp, tn = (c[k] for k in ("detected", "missed", "flagged", "benign_clear"))

    def ratio(a, b):
        return a / b if b else None

    return {
        "recall": ratio(tp, tp + fn),
        "precision": ratio(tp, tp + fp),
        "false_positive_rate": ratio(fp, fp + tn),
        "accuracy": ratio(tp + tn, tp + tn + fp + fn),
    }


def validate(train, held, *, source, rule=None, model=None, advisory=None):
    if not ((rule and not model and not advisory) or (not rule and model and advisory)):
        raise ValueError("provide either a rule or a model and advisory")
    files = {"training": (train, LOG_LIMIT), "held_out": (held, LOG_LIMIT)}
    if rule:
        files["rule"] = (rule, 65536)
    else:
        files["advisory"] = (advisory, ADVISORY_LIMIT)
    fingerprints = {
        name: hashlib.sha256(read_text(path, limit).encode()).hexdigest()
        for name, (path, limit) in files.items()
    }
    if fingerprints.get("advisory") == fingerprints["held_out"]:
        raise ValueError("invalid advisory")
    start = perf_counter()
    with TemporaryDirectory() as tmp:
        with closing(LocalModel(model)) if model else nullcontext() as engine:
            timer = TimedModel(engine) if engine else None
            folder = run(train, held, manual=rule, model=timer, advisory=advisory, output=Path(tmp))
        report = json.loads((folder / "report.json").read_text())
        counts = report["held_out"]
        return dict(
            source=source,
            inputs=fingerprints,
            mode=report["mode"],
            attempts=len(report["attempts"]),
            seconds=round(perf_counter() - start, 3),
            model_seconds=round(timer.seconds, 3) if timer else None,
            held_out=counts,
            **rates(counts),
        )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--train", type=Path, required=True)
    p.add_argument("--held-out", dest="held", type=Path, required=True)
    p.add_argument(
        "--source", choices=["synthetic", "independently-labelled", "unknown"], required=True
    )
    p.add_argument("--model", type=Path)
    p.add_argument("--rule", type=Path)
    p.add_argument("--advisory", type=Path)
    try:
        print(json.dumps(validate(**vars(p.parse_args())), indent=2))
    except (OSError, ValueError, RuntimeError, ImportError):
        p.exit(1, "validation failed. check local inputs, labels, model and rule compatibility\n")


if __name__ == "__main__":
    main()
