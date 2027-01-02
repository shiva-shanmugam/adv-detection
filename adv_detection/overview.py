"""Small aggregate for the local command center. No event payloads."""

from fastapi import HTTPException

from .history import RUN_ID, summary
from .investigation import notes
from .library import TECHNIQUES, versions
from .reviews import read_reviews


def overview(root, active):
    latest = {}
    for item in versions(root):
        latest.setdefault(item.name, item)
    mapped = {t for item in latest.values() for t in item.techniques}
    issues = []
    runs = completed = detected = missed = flags = pins = unavailable = 0
    for folder in sorted(root.iterdir(), reverse=True):
        if folder.is_symlink() or not folder.is_dir() or not RUN_ID.fullmatch(folder.name):
            continue
        runs += 1
        data = summary(folder, active)
        if data["status"] != "complete":
            if data["status"] != "running":
                issues.append(dict(run=folder.name, reason=data["status"]))
            continue
        completed += 1
        c = data["held_out"]
        detected += c["detected"]
        missed += c["missed"]
        if c["missed"]:
            issues.append(dict(run=folder.name, reason=f"{c['missed']} missed attacks"))
        try:
            reviews = read_reviews(folder)
            pending = max(
                0, c["flagged"] - sum(r.status != "investigating" for r in reviews.values())
            )
            flags += pending
            if pending:
                issues.append(dict(run=folder.name, reason=f"{pending} pending false positives"))
            count = sum(
                n.pinned
                for split in ("training", "held-out")
                for n in notes(folder / f"notes-{split}.json").values()
            )
            pins += count
            if count:
                issues.append(dict(run=folder.name, reason=f"{count} pinned events"))
        except HTTPException:
            unavailable += 1
    return dict(
        runs=runs,
        completed=completed,
        detected=detected,
        missed=missed,
        pending=flags,
        pins=pins,
        unavailable=unavailable,
        rules=len(latest),
        mapped=len(mapped),
        total=len(TECHNIQUES),
        issues=issues[:30],
        issue_count=len(issues),
    )
