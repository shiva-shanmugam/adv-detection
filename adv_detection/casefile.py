"""Explicit, private investigation export with analyst-selected evidence."""

import hashlib
import json
from datetime import UTC, datetime
from io import BytesIO
from zipfile import ZipFile

from fastapi import HTTPException, Response

from .history import attempt_directory, details
from .investigation import Search, timeline
from .report import pdf
from .reviews import read_reviews


def export(folder):
    data = details(folder, None)
    assessment = pdf(folder)
    report = {
        k: data.get(k)
        for k in (
            "id",
            "started",
            "mode",
            "selected_attempt",
            "training",
            "held_out",
            "advisory",
            "warnings",
        )
    }
    report["generated"] = datetime.now(UTC).isoformat()
    evidence = []
    size = 0
    for split in ("training", "held-out"):
        result = timeline(folder, Search(split=split, time="EventTime", pinned=True), limit=201)
        if result["total"] > 200:
            raise HTTPException(413, "limit evidence to 200 pins per split")
        reviews = read_reviews(
            folder if split == "held-out" else attempt_directory(folder, data["selected_attempt"])
        )
        for entry in result["items"]:
            size += len(entry["line"].encode())
            if size > 8 * 1024**2:
                raise HTTPException(413, "pinned records exceed 8 MiB")
            note = entry.pop("note")
            review = reviews.get(entry["id"])
            evidence.append(
                {
                    **entry,
                    "split": split,
                    "note": note.model_dump(),
                    "decision": review.model_dump() if review else None,
                }
            )
    evidence.sort(key=lambda e: (e["stamp"] is None, e["stamp"] or "", e["split"], e["position"]))
    report["evidence"] = evidence
    report["scope"] = (
        "Pinned rows only. Times use EventTime in UTC. Rows without timestamps follow in source order per split. Record lines are reserialized."
    )
    files = {
        "assessment.pdf": assessment,
        "rule.yml": data["rule"].encode(),
        "investigation.json": json.dumps(report, ensure_ascii=False, indent=2).encode(),
    }
    out = BytesIO()
    with ZipFile(out, "w") as archive:
        for name, body in files.items():
            archive.writestr(name, body)
        archive.writestr(
            "SHA256SUMS",
            "".join(
                f"{hashlib.sha256(body).hexdigest()}  {name}\n" for name, body in files.items()
            ),
        )
    return Response(
        out.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="investigation-{folder.name}.zip"'},
    )
