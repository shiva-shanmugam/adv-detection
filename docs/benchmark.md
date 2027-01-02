# Synthetic benchmark

One fresh local ChatML GGUF session per bundled scenario on an Apple Silicon Mac. The phase 23 runner used the v2.0 evaluator, seed 42, temperature zero and up to five training attempts. Wall time includes extraction, selection, evaluation and model cleanup. Model time includes loading and all completion calls. These hand-labelled examples are small and designed for this app. Independent validation is pending.

| Scenario | Attempts | Detected | Missed | False positives | Benign clear | Model seconds | Total seconds |
|---|---:|---:|---:|---:|---:|---:|---:|
| windows-account-creation | 1 | 3 | 0 | 1 | 24 | 23.146 | 23.219 |
| exchange-inbox-rules | 1 | 3 | 0 | 1 | 28 | 26.938 | 27.005 |
| aws-permission-changes | 1 | 3 | 0 | 1 | 20 | 25.564 | 25.629 |
| linux-privileged-groups | 1 | 2 | 0 | 1 | 17 | 28.919 | 28.99 |
| m365-file-sharing | 3 | 3 | 1 | 0 | 26 | 36.1 | 36.167 |

Across 134 held-out records the rules detected 14/15 malicious events and flagged 4/119 benign events. Pooled recall was 93.3%, precision 77.8%, accuracy 96.3% and false-positive rate 3.4%. These are single trials with few positives. Do not infer production performance. Results can change with model weights, device, software versions and data.

Repeat with your own trusted model from a checkout. Replace the scenario directory for each row.

```sh
case_dir=examples/windows-account-creation
.venv/bin/python -m adv_detection.validation --source synthetic --model model.gguf --advisory "$case_dir/advisory.txt" --train "$case_dir/training.jsonl" --held-out "$case_dir/held-out.jsonl"
```

## Scale check

A separate throughput check after phase 26 parsed 200,000 repeated synthetic rows (20,388,890 bytes) in 1.02 s. Total parsing plus rule evaluation took 1.39 s with peak process memory near 279 MiB. This uses the handwritten baseline and simple alternating values, with no inference. Run `.venv/bin/python tests/scale_check.py` to reproduce the workload. Timing varies with machine load.
