# adv-detection v2.0.0

This release extends the local workflow from a security advisory and labelled JSONL recordings through an evaluated Sigma rule, analyst review and query export.

## Getting started

1. Download the source bundle and SHA256SUMS. Check the archive with `sha256sum -c SHA256SUMS` on Linux or `shasum -a 256 -c SHA256SUMS` on macOS, then extract it.
2. Use Python 3.12, Node.js 22.12+ with npm, a C/C++ toolchain and a POSIX shell. Run `./setup.sh` from the extracted project. This step downloads dependencies.
3. Set `ADV_MODEL` to a trusted local ChatML GGUF or place it at `model.gguf`. No model weights are distributed. For a model-free evaluation and test environment use `./setup.sh --no-llm`.
4. Run `./start.sh` and open http://127.0.0.1:8000. Start with one of five synthetic examples. Run `./verify.sh` to check the installation.

## New in version 2

- Import recorded Windows, Linux and cloud logs, review field conversions and verify the split.
- Read CVE, NVD, CSAF and vendor advisories locally.
- Investigate timelines, correlate event pairs, annotate evidence and check ATT&CK mapping gaps.
- Measure the effect of individual conditions on training events. Run serial batches and check versioned YAML collections in CI.
- Build a native macOS app for Apple Silicon from source. The installer is local, unsigned and separate from this source archive.

## Retained features

- Training-only revision, a frozen held-out evaluation and per-event explanations.
- Analyst decisions, baseline comparisons, offline Splunk, Elastic and Sentinel query exports, and quality analytics.
- Versioned rule approvals, an optional subset of MITRE ATT&CK mappings, regression testing, PDF assessments and repeatability benchmarks.

## Upgrade and limits

Stop the old server and back up your private run directory before upgrading. Use `ADV_RUNS` to point the new checkout to that directory. Run setup again to install the import and reporting dependencies. Existing run folders remain readable. The desktop app has separate storage. Original CLI runs without retained logs have limited inspection and comparison features. Keep exports private and verify them against your local schema. No live SIEM, model server, exploit traffic or network target is needed.
