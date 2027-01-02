# Local Sigma evaluations · v3.0.0

Draft and test a single-event Sigma rule against previously recorded JSONL. The evaluator uses pySigma and Zircolite in Python. Drafting uses a local ChatML GGUF file through llama.cpp. No model server, external inference API, log collection, or traffic generation is involved.

[Release notes](RELEASE.md) · [macOS app](#macos-app) · [Setup](#setup) · [Start the web app](#start-the-web-app) · [Example library](#example-library) · [Screenshots](#screenshots) · [CLI](#cli) · [Input format](#input-contract)

## Setup

Use Python 3.12, a C/C++ toolchain for the native dependencies and Node.js 22.12 or newer with npm for the web app. Run commands from the repository root. Installation downloads packages, including a pinned, hash-checked Zircolite release. Evaluation and drafting work offline after setup.

```sh
./setup.sh
source .venv/bin/activate
```

For evaluation, history and tests without local inference, use `./setup.sh --no-llm`. The CLI works without Node.js.

## Start the web app

For drafting, point `ADV_MODEL` to a trusted local ChatML GGUF file before launch, or put the file or a symlink to it at `model.gguf` in the project root. The browser cannot set the model path.

```sh
./start.sh
```

Open [adv-detection](http://127.0.0.1:8000). The launcher type-checks and builds React with Vite, then starts a single FastAPI process serving both the page and API on `127.0.0.1:8000`. The app loads IBM Plex Mono locally. The web worker accepts one run at a time. Stop the server with Ctrl+C.

**Local retention.** Web runs keep both uploaded JSONL files inside the private run directory, including on evaluation failure. The worker removes its advisory text copy when it exits normally or handles a failure. An abrupt shutdown may leave temporary files. Existing CLI runs contain outcome IDs and a benign count only. Their original lines and unrecorded benign IDs are unavailable. The viewer never attempts to reconstruct them.

The app is intended for a trusted, single-user computer. Other processes on that computer may access the loopback API. Keep `runs/` private. Use `ADV_RUNS` to select the directory at launch. Keep any custom directory outside public or version-controlled paths. The app rejects cross-origin browser requests, uses fixed filenames, limits the multipart body and each input, and displays uploaded text as plain text. The browser has no URL or command input.

## Example library

Open [examples](http://127.0.0.1:8000/#/examples) and select **load** on a case. One click fills the advisory, training logs and held-out logs on **new run**. Check the preview, replace any file if needed, then select **start run**. Browsing preserves the current selection. Loading another case replaces all three files.

Each case uses synthetic records from two separate months. Open **answer key** to compare the labelled line numbers and read the analyst's notes. These notes stay in the browser. The same validation, training and held-out evaluation apply to manual uploads and examples.

| Case | Training | Held-out | Audit data and local fields |
| --- | ---: | ---: | --- |
| [Suspicious email forwarding](examples/exchange-inbox-rules/) | 64 | 32 | [Exchange rule changes](https://learn.microsoft.com/en-us/purview/audit-log-identify-mailbox-rules) with recipient domains classified by the mail team |
| [Unexpected permission changes](examples/aws-permission-changes/) | 48 | 24 | [CloudTrail records](https://docs.aws.amazon.com/awscloudtrail/latest/userguide/cloudtrail-event-reference-record-contents.html) with normalized outcomes, actor classes and environments |
| [Unusual account creation](examples/windows-account-creation/) | 56 | 28 | [Windows event 4720](https://learn.microsoft.com/en-us/windows/security/threat-protection/auditing/event-4720) and related events with text IDs, creator types and asset inventory |
| [Privileged account changes](examples/linux-privileged-groups/) | 40 | 20 | [Linux Audit group events](https://access.redhat.com/kb/4409591) with normalized membership changes, job origin and host tier |
| [Unusual file sharing](examples/m365-file-sharing/) | 60 | 30 | [SharePoint and OneDrive sharing activity](https://learn.microsoft.com/en-us/purview/audit-log-sharing) with document classifications at event time |

The frontend build includes the three named inputs from each case. Keep private logs out of those example files. Use the upload form for your own data.

![Example library with training and held-out counts, load buttons and collapsed answer keys](docs/screenshots/example-library.png)

## Explain a detection

Open **History**, choose a saved web run and select an event under **Events**. Use the left and right arrow keys to move between events. Choose **held-out** for the final rule or a **training** tab for the rule from that attempt.

The inspector shows the labelled outcome and each condition with `[pass]` or `[fail]`, the rule's expected values and the observed value. All conditions must pass. Alternatives within a condition are joined by **or**. A missing field is shown separately from `null` and the string `"null"`. A false positive means the event passed every check despite its benign label. The rule alone cannot explain the analyst's verdict.

The API checks each condition separately with pySigma and Zircolite on the requested page of saved logs. This local diagnostic step never calls the model, changes scores or revises the rule. If the checks contradict the saved outcome, the viewer reports the discrepancy and keeps the recorded outcome. Missing logs or rules limit what the inspector can show. Very large integer literals can round during compilation, so the inspector warns when a rule integer loses precision in floating-point conversion.

## Review false positives

In **Run detail**, choose **held-out** or a training attempt. Select **review false positives** and pick an `x`. Below the original log, choose an analyst decision and select **save review**.

| Decision | When to use it | Counts as reviewed |
| --- | --- | --- |
| Investigating | You still need evidence or approval. | No |
| Confirmed false positive | You verified that the alert was benign. | Yes |
| Business exception | You verified an approved exception. Include the reason and, if available, a ticket reference. | Yes |

The progress count covers the selected split or training attempt, including other event pages. You can edit a saved review or clear it with confirmation. Save before switching events. A stale update is rejected if another tab has changed the review.

Reviews are private local annotations. The app stores the latest decision, note (up to 1,000 characters) and UTC timestamp by event ID in `reviews.json` beside the corresponding scores. Held-out reviews live at the run root and training reviews in the relevant attempt directory. Reviews never enter model prompts, modify labels or scores, or suppress alerts in future runs. Keep the run directory private.

## Compare rules

In a completed web run, expand **compare with a baseline** below the held-out scores. Select the corresponding example, open a local YAML file or paste a hand-written Sigma rule (UTF-8, maximum 64 KiB). Check the selection and choose **compare rules**. The five library examples include broad hand-written baselines in their respective `baseline.yml` files. Orchard Vault uses [its original baseline](examples/baseline.yml).

- **Held-out** compares the recorded final result with a fresh baseline evaluation. **Training** uses the attempt selected by the original run. A negative change in false positives means the final rule flagged fewer benign events.
- Choose **final only** or **baseline only** to inspect disagreements, including the original event and both outcomes. Equal counts can hide different matches. The diff shows the saved final rule with `-` and the normalized baseline with `+`.
- The app validates the baseline against training fields and runs it locally with pySigma and Zircolite. It requires both original logs. The comparison never invokes the model, replaces the rule, adjusts scores or applies review exceptions. Results last until you edit the baseline or leave the page.

Choose the baseline before inspecting held-out results. If you adjust a rule after seeing those results, use a fresh held-out split for an independent assessment.

## Export the final rule

Open a completed run and expand **export final rule**. Select a format, review the destination fields and choose **preview query**. Inspect the plain text before downloading it. Changing the format resets the mappings. Editing a field or source clears the preview. The existing **download rule.yml** action still provides the original Sigma rule.

| Format | Download | Scope and mapping |
| --- | --- | --- |
| Splunk SPL | `rule-splunk.spl` | Optionally provide an index. Leaving it blank produces a `\| where` filter for an existing search. String modifiers use [Splunk match](https://help.splunk.com/en/splunk-enterprise/search/spl-search-reference/9.4/evaluation-functions/comparison-and-conditional-functions) with escaped literals. |
| Elasticsearch Query DSL | `rule-elastic.json` | JSON search body without an index. Map strings to exact-value fields such as `action.keyword`. Text modifiers use [wildcard queries](https://www.elastic.co/docs/reference/query-languages/query-dsl/query-dsl-wildcard-query), which may be expensive or disabled. |
| Microsoft Sentinel KQL | `rule-sentinel.kql` | Optionally provide a table. Leaving it blank produces a pipeline filter. Map fields to columns and check the [Kusto string operators](https://learn.microsoft.com/en-us/kusto/query/datatypes-string-operators?view=microsoft-fabric). |

The converters handle this app's single Sigma selection, with all conditions required and alternatives allowed within each condition. They support equality, contains, startswith and endswith. Field names default to the saved names. Dotted names in KQL refer to literal columns. The app rejects embedded Sigma wildcards, integers outside the portable precision range and Splunk values containing dollar signs or backticks. Use the original Sigma download for unsupported rules.

Only the selected final rule contributes conditions. The export does not include logs, scores, analyst notes or business exceptions. Rule values themselves can contain sensitive information. The app does not contact a SIEM or create an alert. Check local schema, case handling, time range and query behavior in your environment before operational use. The displayed scores come from the original Zircolite evaluation.

## Detection analytics

Open [analytics](http://127.0.0.1:8000/#/analytics) for the latest completed run's held-out precision, recall, F1 and confusion matrix. Select a row in the trend to inspect that run, or switch the summary to **pooled**. The dashboard reads saved counts only. Incomplete or unavailable results are excluded and counted separately.

- Precision measures how many alerts were malicious. Recall measures how many malicious events generated alerts. F1 combines them as `2 × detected / (2 × detected + missed + false positives)`. A zero denominator displays as `n/a`.
- Pooled results sum event counts before computing scores. Repeated datasets count once per run. Runs can use different datasets, so an upward trend alone cannot establish improvement.
- Switch to **training** to compare the selected attempt from each run. The separate attempt history always uses training data. Rejected attempts have no score.

## Screenshots

These screenshots follow a local run with the fictional Orchard Vault [advisory](examples/brief.txt), [training logs](examples/train.jsonl) and [held-out logs](examples/held-out.jsonl).

### New run

Preview the files, check that the event IDs are disjoint and choose up to five attempts. Preview files are temporary.

![New run with the three example files validated and the Orchard Vault advisory open in the preview](docs/screenshots/new-run.png)

### Live run

The first draft missed two malicious training events and flagged one benign event. The model used those failures to revise the rule. You can close the tab and reconnect through history while the worker is running.

![Live run showing the revision stage and three training errors on the first attempt](docs/screenshots/live-run.png)

### Run detail

The second rule detected both held-out malicious events and flagged neither benign event. Select a character or use the arrow keys to inspect a log line. The diff shows which conditions changed.

![Run detail with held-out scores, the selected bulk export event and the Sigma diff between attempts one and two](docs/screenshots/run-detail.png)

### History

Compare held-out detection rates across saved runs and follow each run’s training errors from attempt to attempt. Failed and interrupted runs stay visible. A server restart cannot resume an interrupted run.

![History comparing the hand-written baseline with local model runs on the example data](docs/screenshots/history.png)

## CLI

### 1. Check the hand-written rule

```sh
python -m adv_detection evaluate \
  --rule examples/baseline.yml \
  --train examples/train.jsonl --held-out examples/held-out.jsonl
```

The fictional example should detect `h1`, miss `h2`, and flag benign event `h3`. The remaining benign event is clear. Each labelled row counts once, even when multiple rows describe the same incident.

### 2. Draft and revise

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

## Saved runs

Each run gets a timestamped folder under `runs/`. Use `--output path` on either CLI command and `ADV_RUNS=path ./start.sh` to browse the same root.

| File | Contents |
| --- | --- |
| `report.json` | Status, per-attempt counts or rejection reasons, selected attempt and final counts |
| `advisory.json` | Validated extraction for model runs |
| `attempt-NN/rule.yml` | Candidate, when a structured rule was produced |
| `attempt-NN/training.json` | Detected, missed and flagged IDs and clear benign count for a scored candidate |
| `rule.yml` | Frozen selected rule |
| `held-out.json` | Final held-out IDs and clear benign count |
| `progress.json` | Web runs only. Stage history and worker status |
| `training.jsonl`, `held-out.jsonl` | Web runs only. Original uploaded logs for event inspection |

Rules and extracted traces can contain input values. The app does not save full prompts or raw model responses.

## Input contract

Use UTF-8 files. Each nonblank JSONL line is an object with exactly three keys.

```json
{"id":"log-100","label":"malicious","event":{"Component":"Vault","Action":"Export","Items":7}}
{"id":"log-101","label":"benign","event":{"Component":"Vault","Action":"Read","Items":2}}
```

- IDs are unique strings of 1–128 ASCII letters, digits or `_.:@-`. Labels are exactly `malicious` or `benign`.
- Use flat event objects with consistent field spelling. Keys match `[A-Za-z_][A-Za-z0-9_]{0,63}`. Reserved names include `id`, `label`, `split`, `row_id`, `rowid`, `_rowid_`, `oid`, and `_sigma_fulltext`, in any case. Remove other annotation fields before splitting.
- Values may be strings up to 16,384 characters, signed 64-bit integers, booleans or null. Missing fields are SQL NULL. Match booleans as 1 or 0. Keep numeric and string types consistent.
- Each split is limited to 32 MiB, 300,000 records, 65,536 characters per line, 128 fields per record and 256 distinct fields. Advisory input is limited to 16 KiB. Prompts and completions also need to fit the model's 8,192-token context.

## Rule limits and trust boundary

The supported shape is shown in [the baseline](examples/baseline.yml). Use one named `selection` with `condition: selection`. Its fields are combined with AND. Lists within a field are alternatives. Up to 12 terms and 12 values per term are supported. Values are strings or integers. String modifiers are `contains`, `startswith`, and `endswith`. Sigma wildcards can affect matching. Test case sensitivity and wildcards against representative recordings. Logsource is metadata here, so filter by source in the selection when needed.

Advisories, log text and model outputs are untrusted. The model gets JSON data separate from fixed instructions with ChatML delimiters escaped. It has no tools. Untrusted text may still bias a rule. Python validates a restricted schema, checks fields against training and supplies the fixed condition. Hand-written YAML uses a restricted safe loader. Arbitrary SQL, regex modifiers, custom transforms, and correlation rules are outside this interface. Zircolite ingests bound values, then executes the pySigma conversion in query-only mode.

## Verification

Run `./verify.sh` to check Python, React, the production build, package versions and a local HTTP smoke test. The same checks run on pull requests and pushes to main. A matching version tag triggers the release job after verification. It publishes a tracked-source archive and checksum without local models, logs or credentials.

To run individual checks, activate the virtual environment first.

```sh
python -m pytest -q
ruff check .
ruff format --check .
npm --prefix frontend test
npm --prefix frontend run build
```

The Python tests run real pySigma and Zircolite with scripted model replies. They check CLI and API parity, held-out isolation, uploads, concurrency, failures and legacy results. The React tests use Vitest and jsdom for motion preferences, keyboard navigation, literal text rendering and missing results. The tests need no model weights.

## Approved rules

In a completed run, open **approve final rule for library**. Give the rule a short name and optional tags. Reuse the name to append a version. [Rules](http://127.0.0.1:8000/#/rules) searches every approved snapshot and offers YAML downloads and source links. Approvals are local analyst decisions, independent of event reviews. Back up the private `library.json` under the run root along with your runs.

### ATT&CK mapping

During approval, select optional MITRE ATT&CK® techniques supported by evidence. Search the library by ID, technique or tactic. These annotations stay with the version, outside the executable YAML and model. Leave a mapping blank when the logs do not establish the behavior.

The offline subset references MITRE's [email forwarding](https://attack.mitre.org/techniques/T1114/003/), [account manipulation](https://attack.mitre.org/techniques/T1098/), [additional cloud roles](https://attack.mitre.org/techniques/T1098/003/), [group membership](https://attack.mitre.org/techniques/T1098/007/), [local accounts](https://attack.mitre.org/techniques/T1136/001/), [SharePoint](https://attack.mitre.org/techniques/T1213/002/), [cloud account transfer](https://attack.mitre.org/techniques/T1537/) and [cloud storage](https://attack.mitre.org/techniques/T1567/002/) entries.

## Regression testing

Expand an approved version under **rules**, open **regression tests** and select up to ten historical runs with retained logs. Each split compares the candidate with the original winner on that dataset. Any previously detected malicious event lost or newly flagged benign event is a regression, even if another improvement offsets it. Results show the first ten affected IDs per category. Missing files and incompatible schemas are errors. Results are transient. Reusing a held-out split for tuning makes it a regression dataset. Reserve fresh data for independent evaluation.

## Analyst PDF

Choose **analyst pdf** in a completed run for held-out quality metrics, training and held-out counts, review totals, recommendations and a paginated display copy of the selected rule. The report omits original logs and analyst notes. Rule values may still be sensitive. Non-ASCII characters in the appendix are escaped for portable display. Download the original YAML for import.

## Local benchmarks

Open [benchmarks](http://127.0.0.1:8000/#/benchmarks). Select one example, up to four local model aliases and one to five repetitions. The default alias uses the main model. Add trusted ChatML GGUF files at launch with a JSON object, for example:

```sh
ADV_BENCH_MODELS='{"candidate":"/path/to/local-model.gguf"}' ./start.sh
```

Use unique lowercase aliases. Only existing files appear. The browser cannot provide model paths. Each trial starts a fresh model, runs the normal fixed-seed pipeline with up to five attempts and measures end-to-end elapsed seconds including load and cleanup. F1 uses held-out counts. Means exclude failed trials and undefined F1 values. Distinct variants compare selection fields and values within one model, ignoring key order and preserving list order. Repeating a fixed seed measures repeatability under these settings.

Trial summaries live in `runs/.benchmarks/` separately from normal analytics. Temporary trial directories are removed after each trial. An interrupted batch retains finished trials. Never use a benchmark you tuned against as an independent validation set.

## Import recorded logs

Choose **import logs** on New Run. Select one UTF-8 JSON array, JSONL, CloudTrail `Records` file, Microsoft 365 CSV (including JSON in `AuditData`), Linux audit key/value log or binary Windows EVTX. Use up to 8 MiB, 10,000 events, 128 fields per event, 256 fields overall and 24 MiB of expanded preview data. Unsupported records stop import. Nested objects use dotted paths, arrays become JSON text, and fractional numbers and out-of-range integers become text.

Review the mapping and clear unwanted fields. Label the events and set a training count. The initial split uses file order, approximately 80% for training. Existing JSON split markers must agree with the boundary and related Linux audit records must stay together. Confirm the labels before applying. Keep both splits nonempty. Check for duplicates and related events before choosing a boundary. A single record can be inspected but cannot form two splits.

The wizard reads the original file without modifying it. Keep that file and download the optional manifest for its SHA-256, record positions, field mapping and label decisions. The app saves the resulting JSONL only when a run starts. Imports never start a run automatically.

### Automatic field normalization

The default **standard / v1** profile maps known paths to common names. For example, CloudTrail `eventName`, Microsoft 365 `AuditData.Operation`, Linux audit `type` and generic `event.action` become `Action`. Windows `System.EventID` becomes `EventID` and Windows event data loses its container prefix. See the [mapping table](adv_detection/normalization.py) for exact aliases.

Each conversion depends only on the source and the individual field. Numeric event IDs become text. Linux audit epoch times and ISO timestamps with explicit offsets become UTC. Known success and failure terms are standardized. Unrecognized values stay unchanged. A common field name does not guarantee identical semantics across providers.

Inspect **source fields** under each record. Resolve duplicate destinations by renaming or omitting a field. A manual rename away from the suggested name keeps the source value. **source / safe names** disables conversions and resets the mapping. The optional manifest lists the profile and converted paths. Direct JSONL uploads bypass normalization.

## Import a local advisory

On **new run**, choose **import advisory**. Try [the fictional vendor notice](examples/vendor-advisory.json) with [training](examples/train.jsonl) and [held-out](examples/held-out.jsonl) logs. Pick one record, check the draft against the source, then choose **use advisory**. This preserves your log selections. Only the reviewed text becomes `advisory.txt`. Extraction runs when you start the run. Keep held-out details out of the advisory.

| Local source | Included in the review |
| --- | --- |
| [CVE JSON 5](https://github.com/CVEProject/cve-schema/blob/main/schema/CVE_Record_Format.json) | CVE ID, CNA title, description, products and version status details |
| [NVD 2.0 JSON](https://csrc.nist.gov/schema/nvd/api/2.0/cve_api_json_2.0.schema) | Single CVE or `vulnerabilities` export, description, configuration conditions and weakness entries |
| [CSAF 2.0](https://docs.oasis-open.org/csaf/csaf/v2.0/os/schemas/csaf_json_schema.json) | Per-vulnerability titles, selected notes, product status and available product names |
| Vendor JSON | Required `product` and `description` strings, optional `cve`, `title`, and lists of strings for `versions` and `expected_log_traces` |
| UTF-8 notice | Plain text and any CVE IDs found in it. Leading `{` or `[` selects JSON parsing. |

The importer reads selected fields locally. It does not fetch links, verify authenticity, perform full schema validation or infer whether a product is affected. Descriptions prefer English, falling back to the first entry. Unsupported or rejected records stop the import. Review exclusions, version bounds and missing trace details before use.

Input limits are 2 MiB, 100 records and 4 MiB of extracted text. Edit an oversized draft down to 16 KiB before applying it. Changing records retains edits until you leave the importer or load another source.

## Sequence correlation

In a completed run open **correlate events**. On the Orchard Vault example, group by `Component` and look for `Action` changing from `Export` to `BulkExport` within 1 row. The nearest preceding first step can match multiple second steps. Set a timestamp field for elapsed seconds using timezone-aware ISO times, with file order breaking ties. Otherwise distance is measured in source positions. The view shows the first 50 pairs and counts skipped records missing usable fields. This is an exploratory search on one split and never alters Sigma scores.

## ATT&CK coverage

Open **coverage** for technique and tactic counts across the eight-entry local catalog. Each rule contributes only its latest approved mappings. Use **gaps only** for unmapped techniques or follow the links to inspect supporting runs. A gap indicates missing analyst annotations in this subset. Coverage is independent of measured recall.

## Investigations

In **investigate events**, search the training or held-out timeline by outcome, event text, ID or note. An optional ISO timestamp field sorts in UTC with unknown times last. Expand a record to inspect the JSON, pin evidence and save notes. Clear both the pin and text to remove an annotation. Notes live in private split-specific files in the run folder, separate from false-positive reviews. Save edits before changing filters or pages.

## Rule optimization

On a completed run choose **optimize rule** and **analyze conditions**. The same pySigma and Zircolite evaluator replays the selected rule on training events and removes each condition independently. Inspect recovered attacks, new false positives, lost detections and possible redundancy based on identical event IDs. No model, held-out access or saved-rule edits are involved. Removing multiple conditions together can give a different result.

## Batch evaluation

In **batches**, choose two to eight independent cases from the example library or select an advisory text file and two labelled JSONL files per case. Keep the combined upload below 64 MiB. Validation runs on every case before work starts. Each case uses a fresh local model and up to five attempts. Keep training data independent of held-out evidence across cases.

The server processes one case at a time, continuing past individual model failures. You can close the tab and return to batch history. Keep the server running. Interrupted jobs do not resume automatically. Each started case links to a normal run and the private batch index lives in `runs/.batches`.

## Detection as code

Use **rules → download collection** to get every approved version as YAML with a `collection.json` manifest. Unpack into a private Git worktree and review the diff before committing. The archive includes selected rule values, technique IDs and run references, which may be sensitive. It excludes logs, analyst notes and model files. The app never publishes your rules.

```sh
.venv/bin/python -m adv_detection.collection /path/to/unpacked-collection --runs runs
```

Each entry names a `<name>-v<version>.yml` and up to ten local run IDs. The check fails on newly missed attacks or new false positives by event ID on either split. It needs the referenced private run folders. For portable CI, replace private references with `"examples": ["orchard-vault"]` or matching example directory names. These cases require zero misses and false positives on both splits. Every rule file must be listed exactly once. Exit codes are 0 for pass, 1 for regressions and 2 for invalid checks.

The [tracked collection](rules/collection.json) is checked by `./verify.sh` and GitHub Actions. Keep fresh data for independent validation after regression testing.

## macOS app

The macOS build targets Apple Silicon and macOS 15 or later. Build on a Mac with Swift 6 and the Xcode command line tools. After the normal setup, run these commands from the repository root.

```sh
.venv/bin/python -m pip install -e '.[desktop]'
./desktop/build.sh
```

This runs the web and evaluator tests, bundles the local service and builds `dist/Adv Detection.app`, `dist/Adv-Detection-arm64.pkg` and `dist/SHA256SUMS`. The app includes its runtime, web assets and synthetic examples. It requires no separate Python, Node or model server after packaging. The build uses an ad hoc app signature. The local installer is unsigned and has no Apple notarization. Do not treat it as a signed distribution release.

Open the app and pick a trusted local ChatML GGUF file. Cancel to browse without a model. **Adv Detection → Choose local model** saves a new selection for the next launch. The header check recognizes GGUF but cannot guarantee compatibility. Weights stay where you placed them. The native window connects to a private service on a dynamically assigned `127.0.0.1` port. **Show runs** opens `~/Library/Application Support/Adv Detection/runs`. This storage is separate from a checkout's web history. Leave the app open through active work.

To verify the native window in a logged-in desktop session, run `"dist/Adv Detection.app/Contents/MacOS/AdvDetection" --smoke-test`. The check opens the app without displaying the window, uses a temporary run folder, checks the intake form and status endpoint, prints `native window check passed` on success and exits.

## Local validation

Use frozen, independently labelled recordings with known provenance. Choose the rule and success criteria before evaluating. The source flag is an analyst declaration. The runner cannot independently certify it. Never relabel or tune on a final test set.

```sh
.venv/bin/python -m adv_detection.validation --train examples/train.jsonl --held-out examples/held-out.jsonl --source synthetic --rule examples/baseline.yml
```

For real cases replace the file paths and set `--source independently-labelled` or `--source unknown`. Replace `--rule ...` with `--model model.gguf --advisory notice.txt` to benchmark drafting. The JSON report contains UTF-8 input digests, counts, rates, wall time and model-call time including first load. Undefined ratios are null. Temporary run artifacts are removed. Keep private dataset fingerprints local.

## Data quality

New run checks both files for exact event overlap, repeated rows beyond the first, conflicting labels on identical payloads, single-class splits and missing or empty fields. Fingerprints ignore ID, label and key order. The warnings cannot establish ground truth or detect every related event. Review source provenance before starting. No log edits are automatic.

## Confidence in held-out scores

Run detail shows 95% Wilson intervals and denominators for precision, recall and false-positive rate. Zero denominators are unavailable. Intervals quantify sampling uncertainty under an independent binomial model. They cannot certify label quality, deployment readiness or performance on other distributions.

## Scale

JSONL parsing reads one line at a time. Validated records remain in memory. The single-event evaluator uses the same pySigma query and complete split schema across independent 4,096-row Zircolite batches. This bounds database and match buffers. Run `.venv/bin/python tests/scale_check.py` from the project root on macOS or Linux for a synthetic 200,000-event test. Timings exclude file generation. The last number is peak process memory in MiB.

See the [measured synthetic benchmark](docs/benchmark.md) for held-out results and run times.

## Local input safeguards

The CLI and web pipeline reject recognisable labelled JSON event objects in advisory text before extraction. This is a guard against accidental mixing. It cannot identify paraphrased or deliberately disguised private data. Model output has a UTF-8 byte budget and a strict schema. Rule parsing limits YAML tokens and disallows aliases, anchors and explicit tags. Use trusted local GGUF files and avoid putting secrets into prompts or rule values.

## Local knowledge

Under **rules**, search extracted product, version and trace facts alongside approved YAML, tags and technique IDs. Results rank by distinct matching words, with up to 25 previews. The search reads saved artifacts on demand. Original advisories, logs and analyst notes are excluded. Retrieval never inserts material into model prompts.

## Recommendations

In run detail open **related approved rules**. Only the latest approved version per name from a different run with all required fields in training is eligible. The app ranks by shared advisory terms and replays up to five against training. The source link and actual scores allow review before reuse.

## Rule quality

Run detail shows seven equally weighted checks. Specificity looks for distinct fields and an exact condition. Maintenance checks repeated alternatives and a readability threshold of six conditions and six alternatives per condition. Portability renders each of the three supported query formats locally. These heuristics describe structure. Review false positives and misses separately.

## Drift monitoring

Under **rules → regression tests**, select at least two comparable runs. The held-out drift view replays one approved candidate across the selected datasets in run order. It shows precision, recall and F1 and highlights declines from the adjacent run. Missing ratios and failed replays break comparisons. Dataset order reflects run creation time, which may differ from event time. This is an on-demand check.

## Noise reduction

Confirm a false positive or document an exception on the selected **training** attempt and rerun **analyze conditions**. The app tests up to five additional exact string conditions shared by all current training detections. It suggests only changes that remove reviewed alerts without losing any detected IDs or introducing new flags. A small sample can overfit badly. Review each proposal on fresh data. Notes and held-out events never inform these suggestions.

## Command center

Open **overview** to see completed runs, held-out recall, pending false positives, pinned events and local ATT&CK mapping counts. Select a metric or attention item to inspect the underlying runs. Repeated evaluations contribute to pooled totals.

## Project workspaces

The **project** link opens the local project picker. Existing runs stay in the default folder. Named projects have separate runs, reviews, evidence, rule libraries, benchmarks and batch histories under `runs/.projects/<name>`. Each tab keeps an explicit project in its URL. The server shares a single worker across projects. These are organizational boundaries on a trusted single-user computer. They do not provide access control between users. Back up the whole root, including dot directories.

## Private evidence reports

Under **investigate events** download the investigation ZIP with the assessment PDF, exact rule, SHA-256 checksums and a JSON timeline of pinned records. It includes extracted facts, split, outcome, source position, saved note and any associated false-positive decision. Timed records sort by UTC EventTime. The JSON lines are reserialized from retained events. Preserve originals separately. Limit each split to 200 pins and total event text to 8 MiB. Treat the archive as sensitive.

## Declarative plugins

**Import logs → local plugin** includes a TSV reader. **Export final rule** includes a JSON filter tree with AND across conditions and OR within values. Operators preserve Sigma semantics. Verify consumer compatibility before use. Add up to 32 local JSON files of at most 16 KiB each under the project's `.plugins/` directory. Use one object per file.

```json
{"name":"audit-pipe","kind":"delimited","delimiter":"|","fields":{"verb":"Action","actor":"UserName"}}
```

```json
{"name":"policy","kind":"filter-json","conjunction":"all_of","fields":{"Action":"operation"}}
```

Supported delimiters are tab, pipe, comma and semicolon. Use unique headers. Generic id, label and split columns have their usual import meanings. Profiles are read on demand and cannot load executable extensions.

## Windows and Linux installers

The [desktop build workflow](.github/workflows/desktop.yml) builds x64 Windows, amd64 Ubuntu 24.04 and Apple Silicon macOS packages on their respective hosts. On Windows and Linux, an installed desktop controller opens the interface in your default browser on a random loopback port. Keep the controller open during jobs. The model chooser checks the GGUF header and remembers the file for the next start. Run folders live under `%LOCALAPPDATA%\Adv Detection\runs` or `$XDG_DATA_HOME/adv-detection/runs` (default `~/.local/share/adv-detection/runs`).

To build on Windows or Linux use Python 3.12 with Tk, a C/C++ compiler, CMake, Node 22.12+ and either Inno Setup 6 or dpkg-deb. In a fresh virtual environment run the following from the project root.

```sh
python -m pip install -e ".[dev,llm,desktop]"
npm --prefix frontend ci
npm --prefix frontend run build
python desktop/portable_build.py
```

The packager runs the bundled evaluation check before generating the installer in `dist/`. Model weights are excluded.

## Release and migration

Follow the [upgrade guide](RELEASE.md) for a read-only migration check, verified copy, rollback and build provenance. The previous [v2.0.0 source release](https://github.com/shiva-shanmugam/adv-detection/releases/tag/v2.0.0) remains available.

The desktop workflow publishes a combined installer artifact with hashes after the platform builds and signs provenance through [GitHub artifact attestations](https://github.com/actions/attest). Local builds are unsigned by default. For a local certificate-backed build, macOS accepts `ADV_MAC_APP_IDENTITY` and `ADV_MAC_INSTALLER_IDENTITY` naming existing keychain identities. On Windows use `ADV_WINDOWS_CERT` with the certificate thumbprint and SignTool on PATH. These options require existing trusted credentials. The scripts do not request, store or distribute private keys. Apple notarization is a separate distribution step.
