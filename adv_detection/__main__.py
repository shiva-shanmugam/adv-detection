import argparse
import json
from contextlib import closing
from pathlib import Path

from .model import LocalModel
from .run import run


def main():
    parser = argparse.ArgumentParser(description="Evaluate local single-event Sigma detections")
    commands = parser.add_subparsers(dest="mode", required=True)
    evaluate = commands.add_parser("evaluate", help="test a hand-written Sigma rule")
    draft = commands.add_parser("draft", help="draft and revise with a local model")
    for cmd in (evaluate, draft):
        cmd.add_argument("--train", type=Path, required=True)
        cmd.add_argument("--held-out", type=Path, required=True)
        cmd.add_argument("--output", type=Path, default=Path("runs"))
    evaluate.add_argument("--rule", type=Path, required=True)
    draft.add_argument("--advisory", type=Path, required=True)
    draft.add_argument("--model", type=Path, required=True, help="trusted local ChatML GGUF file")
    draft.add_argument("--tries", type=int, choices=range(1, 6), default=5)
    args = parser.parse_args()
    try:
        if args.mode == "evaluate":
            folder = run(args.train, args.held_out, output=args.output, manual=args.rule)
        else:
            with closing(LocalModel(args.model)) as model:
                folder = run(
                    args.train,
                    args.held_out,
                    output=args.output,
                    model=model,
                    advisory=args.advisory,
                    tries=args.tries,
                )
    except (ValueError, RuntimeError, OSError, ImportError) as exc:
        parser.exit(1, f"Run failed: {exc}\n")
    report = json.loads((folder / "report.json").read_text())
    print(f"Selected attempt {report['selected_attempt']} of {len(report['attempts'])}")
    for split in ("training", "held_out"):
        counts = report[split]
        print(
            f"{split}: {counts['detected']} attacks detected, {counts['missed']} attacks missed, "
            f"{counts['flagged']} benign events flagged, {counts['benign_clear']} benign clear"
        )
    print(f"Saved to {folder}")


if __name__ == "__main__":
    main()
