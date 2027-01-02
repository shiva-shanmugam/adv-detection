import json
import resource
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from adv_detection.evaluator import compile_rule, evaluate, load_rule
from adv_detection.inputs import fields, load_records

with TemporaryDirectory() as root:
    p = Path(root) / "perf.jsonl"
    with p.open("w") as f:
        for i in range(200000):
            event = dict(Component="Vault", Action="Export" if i % 2 else "Read", Outcome="Allowed")
            row = dict(id=f"r{i}", label="malicious" if i % 2 else "benign", event=event)
            f.write(json.dumps(row, separators=(",", ":")) + "\n")
    t = perf_counter()
    rows = load_records(p)
    print("size", p.stat().st_size, "parse", perf_counter() - t)
    result = evaluate(compile_rule(load_rule(Path("examples/baseline.yml")), fields(rows)), rows)
    print(
        result.counts(),
        perf_counter() - t,
        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        / (1024**2 if sys.platform == "darwin" else 1024),
    )
    assert len(result.detected) == 100000 and not result.errors
