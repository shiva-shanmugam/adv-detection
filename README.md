# Local Sigma evaluations

Draft and test a single-event Sigma rule against previously recorded JSONL. The evaluator uses pySigma and Zircolite in Python. Drafting uses a local ChatML GGUF file through llama.cpp. No model server, external inference API, log collection, or traffic generation is involved.

## Setup

Use Python 3.12 and a C/C++ toolchain for the native dependencies. Run commands from the repository root. Installation downloads packages, including a pinned, hash-checked Zircolite release. Evaluation and drafting work offline after setup.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev,llm]'
```

For just the evaluator, viewer and tests, install `'.[dev]'` instead. To use the existing environment in this workspace, start with `source .venv/bin/activate`.

## 1. Check the hand-written rule

```sh
python -m adv_detection evaluate \
  --rule examples/baseline.yml \
  --train examples/train.jsonl --held-out examples/held-out.jsonl
```

The fictional example should detect `h1`, miss `h2`, and flag benign event `h3`. The remaining benign event is clear. Each labelled row counts once, even when multiple rows describe the same incident.

## 2. Draft and revise

Choose a trusted local ChatML instruction model. The example was tested with Qwen2.5-Coder 14B. Set `MODEL` to the GGUF file itself. A local Ollama model blob in GGUF format works directly, with the service stopped.

```sh
MODEL=/path/to/model.gguf
python -m adv_detection draft \
  --model "$MODEL" --advisory examples/brief.txt \
  --train examples/train.jsonl --held-out examples/held-out.jsonl \
  --tries 5
```

The short notice in `examples/brief.txt` leaves room for revision. The more detailed `examples/advisory.txt` describes the complete trace. Model outputs may vary. Review the extracted facts and final rule before using either.

1. Validate both input files and require separate files and disjoint record IDs. Keep related activity and duplicate recordings in one split when preparing the data. ID checks cannot detect a copied event given a new ID.
2. Extract `product`, `versions`, and `expected_log_traces` with the Pydantic `Advisory` schema. The extraction call receives only the advisory. The first draft receives this extraction and the available training field names.
3. Convert structured model terms to Sigma YAML. Parse with pySigma, convert with its SQLite backend, and run the converted rule with ZircoliteCore in a fresh in-memory database. Labels and source IDs stay outside the database. An internal row key joins matches back to labels.
4. Revise from the previous draft and training errors only. Feedback includes counts and up to four examples per error type, capped at 1,800 serialized characters per type and 160 characters per string. Invalid drafts receive format or validation feedback. Stop on zero training errors or after the requested 1–5 attempts, including the initial draft and rejected attempts. Extraction is a separate call.
5. Minimize missed malicious events plus flagged benign events. Ties favor fewer misses, then the earlier attempt. Freeze the winner and score it once on held-out events. No held-out fields, events, metrics, or IDs enter model messages. If every attempt fails validation, the run fails without scoring held-out events.

## 3. Inspect the run

```sh
streamlit run viewer.py
```

Open [the local viewer](http://127.0.0.1:8501). The project configuration binds Streamlit to loopback and disables usage statistics. Choose a run, inspect training attempts and held-out IDs, or download the selected YAML. The viewer reads saved files only.

Each run gets a private timestamped folder under `runs/`. Use `--output path` on either CLI command and `ADV_RUNS=path streamlit run viewer.py` to change the root.

| File | Contents |
| --- | --- |
| `report.json` | Status, per-attempt counts or rejection reasons, selected attempt and final counts |
| `advisory.json` | Validated extraction for model runs |
| `attempt-NN/rule.yml` | Candidate, when a structured rule was produced |
| `attempt-NN/training.json` | Detected, missed and flagged IDs and clear benign count for a scored candidate |
| `rule.yml` | Frozen selected rule |
| `held-out.json` | Final held-out IDs and clear benign count |

Treat run folders as sensitive. Rules and extracted traces can contain input values. Raw logs, full prompts and raw model responses are not copied into reports.

## Input contract

Use UTF-8 files. Each nonblank JSONL line is an object with exactly three keys.

```json
{"id":"log-100","label":"malicious","event":{"Component":"Vault","Action":"Export","Items":7}}
{"id":"log-101","label":"benign","event":{"Component":"Vault","Action":"Read","Items":2}}
```

- IDs are unique strings of 1–128 ASCII letters, digits or `_.:@-`. Labels are exactly `malicious` or `benign`.
- Use flat event objects with consistent field spelling. Keys match `[A-Za-z_][A-Za-z0-9_]{0,63}`. Reserved names include `id`, `label`, `split`, `row_id`, `rowid`, `_rowid_`, `oid`, and `_sigma_fulltext`, in any case. Remove other annotation fields before splitting.
- Values may be strings up to 16,384 characters, signed 64-bit integers, booleans or null. Missing fields are SQL NULL. Match booleans as 1 or 0. Keep numeric and string types consistent.
- Each split is limited to 32 MiB, 100,000 records, 65,536 characters per line, 128 fields per record and 256 distinct fields. Advisory input is limited to 16 KiB. Prompts and completions also need to fit the model's 8,192-token context.

## Rule limits and trust boundary

The supported shape is shown in [the baseline](examples/baseline.yml). Use one named `selection` with `condition: selection`. Its fields are combined with AND. Lists within a field are alternatives. Up to 12 terms and 12 values per term are supported. Values are strings or integers. String modifiers are `contains`, `startswith`, and `endswith`. Sigma wildcards can affect matching. Test case sensitivity and wildcards against representative recordings. Logsource is metadata here, so filter by source in the selection when needed.

Advisories, log text and model outputs are untrusted. The model gets JSON data separate from fixed instructions with ChatML delimiters escaped. It has no tools. Untrusted text may still bias a rule. Python validates a restricted schema, checks fields against training and supplies the fixed condition. Hand-written YAML uses a restricted safe loader. Arbitrary SQL, regex modifiers, custom transforms, and correlation rules are outside this interface. Zircolite ingests bound values, then executes the pySigma conversion in query-only mode.

## Verification

```sh
python -m pytest -q
ruff check .
ruff format --check .
```

The tests use real pySigma and Zircolite, scripted model replies for deterministic revision and isolation checks, and Streamlit's in-process page test harness. They need no model weights.
