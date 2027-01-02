"""Preview diagnostics only. No automatic relabelling or edits."""

import hashlib
import json
from collections import Counter


def audit(training, held_out):
    labels = {}
    conflicts = set()
    keys = []
    result = {}
    for name, rows in (("training", training), ("held_out", held_out)):
        signatures = set()
        present = Counter()
        malicious = 0
        for row in rows:
            packed = json.dumps(row.event, sort_keys=True, separators=(",", ":")).encode()
            digest = hashlib.sha256(packed).digest()
            if labels.setdefault(digest, row.label) != row.label:
                conflicts.add(digest)
            signatures.add(digest)
            malicious += row.label == "malicious"
            for key, value in row.event.items():
                present[key] += int(value is not None and value != "")
        keys.append(signatures)
        result[name] = {
            "duplicates": len(rows) - len(signatures),
            "single_class": malicious in (0, len(rows)),
            "missing": {k: len(rows) - v for k, v in present.items() if v < len(rows)},
        }
    result.update(overlap=len(keys[0] & keys[1]), conflicts=len(conflicts))
    return result
