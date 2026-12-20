"""Backups for every tool that changes or renames a file.

Each backup is a folder under BACKUP_DIR holding copies of the files as they were, plus a
manifest.json that records where they came from (and any renames), so restore() can put
everything back.
"""
import hashlib
import json
import shutil
import time
from pathlib import Path

from . import config


def _new_backup_dir(operation):
    stamp = time.strftime("%Y%m%d-%H%M%S")
    base = config.BACKUP_DIR
    base.mkdir(parents=True, exist_ok=True)
    for n in range(1000):
        name = f"{stamp}_{operation}" + (f"_{n}" if n else "")
        d = base / name
        if not d.exists():
            d.mkdir()
            return d
    raise RuntimeError("Couldn't create a backup folder.")


def _write_manifest(d, manifest):
    (d / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")


def backup_files(operation, paths, renames=None):
    """Copies each existing file in (paths) into a new backup; returns the backup id."""
    d = _new_backup_dir(operation)
    files = []
    for i, p in enumerate(paths):
        p = Path(p)
        if not p.is_file():
            continue
        data = p.read_bytes()
        copy = d / "files" / f"{i:03d}_{p.name}"
        copy.parent.mkdir(exist_ok=True)
        copy.write_bytes(data)
        files.append({"original": str(p.resolve()), "backup": str(copy.relative_to(d)), "size": len(data), "sha1": hashlib.sha1(data).hexdigest()})
    manifest = {
        "id": d.name,
        "operation": operation,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": files,
        "renames": [{"from": str(Path(a).resolve()), "to": str(Path(b).resolve())} for a, b in (renames or [])],
    }
    _write_manifest(d, manifest)
    return d.name


def add_renames(backup_id, renames):
    d = config.BACKUP_DIR / backup_id
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    manifest["renames"] += [{"from": str(Path(a).resolve()), "to": str(Path(b).resolve())} for a, b in renames]
    _write_manifest(d, manifest)


def list_backups(limit=50):
    base = config.BACKUP_DIR
    if not base.is_dir():
        return []
    out = []
    for d in sorted(base.iterdir(), reverse=True):
        m = d / "manifest.json"
        if not m.is_file():
            continue
        manifest = json.loads(m.read_text(encoding="utf-8"))
        out.append({
            "id": manifest["id"],
            "operation": manifest["operation"],
            "created": manifest["created"],
            "files": [f["original"] for f in manifest["files"]],
            "renames": manifest.get("renames", []),
        })
        if len(out) >= limit:
            break
    return out


def restore(backup_id):
    """Undoes the renames recorded in a backup, then copies its files back. The current state is backed up first."""
    d = config.BACKUP_DIR / backup_id
    m = d / "manifest.json"
    if not m.is_file():
        raise FileNotFoundError(f"No backup named {backup_id!r}.")
    manifest = json.loads(m.read_text(encoding="utf-8"))
    current = [f["original"] for f in manifest["files"]] + [r["to"] for r in manifest.get("renames", [])]
    safety = backup_files(f"before_restore_of_{backup_id}"[:80], current)
    undone = []
    for r in reversed(manifest.get("renames", [])):
        src, dst = Path(r["to"]), Path(r["from"])
        if src.exists() and not dst.exists():
            src.rename(dst)
            undone.append(r)
    restored = []
    for f in manifest["files"]:
        target = Path(f["original"])
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(d / f["backup"], target)
        restored.append(str(target))
    return {"restored": restored, "renames_undone": undone, "backup_of_state_before_restore": safety}
