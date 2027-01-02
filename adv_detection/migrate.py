"""Offline copy-and-verify migration for v1/v2 data roots. Never modifies the source."""

import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path

from fastapi import HTTPException

from .history import RUN_ID, summary
from .library import versions


def inventory(root):
    files = {}
    directories = []
    for item in root.rglob("*"):
        if item.is_symlink() or (hasattr(item, "is_junction") and item.is_junction()):
            raise ValueError("linked paths are unsupported")
        rel = item.relative_to(root)
        if any(part.startswith((".incoming-", ".preview-")) for part in rel.parts):
            raise ValueError("temporary upload found. stop the app and review the source")
        if item.is_dir():
            directories.append(rel)
        elif item.is_file() and item.suffix.lower() != ".gguf":
            with item.open("rb") as f:
                files[rel] = hashlib.file_digest(f, "sha256").hexdigest()
        else:
            raise ValueError("unexpected model or special file in data root")
    return files, sorted(directories)


def verify(root):
    roots = [root]
    if (root / ".projects").is_dir():
        roots.extend(p for p in (root / ".projects").iterdir() if p.is_dir())
    count = 0
    for project in roots:
        versions(project)
        for folder in project.iterdir():
            if RUN_ID.fullmatch(folder.name):
                status = summary(folder, None)["status"]
                if status in ("unreadable", "running"):
                    raise ValueError("unreadable or unfinished run")
                count += 1
    return count


def migrate(source, target, *, apply=False):
    if source.is_symlink() or not source.is_dir() or target.exists() or target.is_symlink():
        raise ValueError("use a regular run directory and a new destination")
    source = source.resolve()
    target = target.resolve()
    if target.is_relative_to(source) or not target.parent.is_dir():
        raise ValueError("choose a separate destination under an existing parent")
    files, dirs = inventory(source)
    runs = verify(source)
    if apply:
        with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
            stage = Path(tmp) / "snapshot"
            stage.mkdir(mode=0o700)
            for name in dirs:
                (stage / name).mkdir(mode=0o700)
            for name in files:
                shutil.copyfile(source / name, stage / name, follow_symlinks=False)
                (stage / name).chmod(0o600)
            if (
                inventory(stage) != (files, dirs)
                or inventory(source) != (files, dirs)
                or verify(stage) != runs
            ):
                raise ValueError("copy differs from original")
            if target.exists() or target.is_symlink():
                raise ValueError("destination now exists")
            stage.rename(target)
    return {"runs": runs, "files": len(files), "copied": apply}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    try:
        print(migrate(args.source, args.destination, apply=args.apply))
    except (OSError, ValueError, HTTPException) as exc:
        p.exit(1, f"Migration stopped. {exc}\n")


if __name__ == "__main__":
    main()
