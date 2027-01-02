# Adv Detection v3.0.0

The third release line adds project-specific workspaces, a command center, local knowledge retrieval, training-only suggestions and private evidence exports. The scoring engine still selects rules on training data and evaluates the frozen winner on the separate held-out split.

## Install

Use Python 3.12 and Node 22.12+ with a C/C++ toolchain. From a source checkout run `./setup.sh`, choose a trusted ChatML GGUF through `ADV_MODEL`, then run `./start.sh`. The service listens on loopback only. Use `./verify.sh` to test the installation. Model weights and customer data are excluded. The README documents platform-specific installer builds.

The [desktop workflow](.github/workflows/desktop.yml) produces a macOS arm64 package, Windows x64 installer and Ubuntu amd64 package. Use a successful run on main. Check the downloaded installers with `sha256sum -c SHA256SUMS` or `shasum -a 256 -c SHA256SUMS`. Verify each signed build attestation with `gh attestation verify <installer> --repo shiva-shanmugam/adv-detection`. Only trust results for the intended commit and workflow. The [GitHub attestation action](https://github.com/actions/attest) signs build provenance. Platform publisher certificates are separate.

## Upgrade and rollback

1. Stop the server and desktop app. Keep a separate backup of your private data, including dot directories. Never use the repository itself as a migration source.
2. With the new source environment installed run `.venv/bin/python -m adv_detection.migrate runs runs-v3` for a read-only check. Replace the paths for custom installations. The destination must be new, outside the source and have an existing parent.
3. Repeat with `--apply` to copy the complete data root. The utility checks saved reports, compares SHA-256 inventories, and refuses links, model files and leftover temporary uploads. A failed check leaves the original in place.
4. Launch with `ADV_RUNS="$PWD/runs-v3" ./start.sh`. Confirm the default project, other projects, rule library and notes. For rollback stop the service and start the previous version against the untouched original. New work stays in the copy.

## Limitations

The [benchmark](docs/benchmark.md) uses five synthetic cases. Independent validation remains pending. Reused datasets and application-level project separation do not establish generalization or multi-user isolation. Rule grades are advisory. Keep reports, exported rules and sensitive evidence private.
