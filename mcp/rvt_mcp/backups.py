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


def backup_files(operation, paths, renames=None, made_by=None):
    """Copies each existing file in (paths) into a new backup; returns the backup id. made_by: the last build that made them."""
    d = _new_backup_dir(operation)
    files = _copy_into(d, paths)
    if made_by:
        files += _copy_into(d, [(d_made / f["backup"], f["original"]) for d_made, m in [made_by] for f in m["files"]], len(files))
    manifest = {
        "id": d.name,
        "operation": operation,
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": files,
        "renames": [{"from": str(Path(a).resolve()), "to": str(Path(b).resolve())} for a, b in (renames or [])],
    }
    if made_by:
        manifest["build"] = made_by[1]["build"]
    _write_manifest(d, manifest)
    return d.name


def _copy_into(d, paths, first=0):
    """Copies files into a backup folder. A path can be a pair: (the copy to read, the path it belongs to)."""
    files = []
    for i, p in enumerate(paths, first):
        source, p = map(Path, p) if isinstance(p, tuple) else (Path(p), Path(p))
        if not source.is_file():
            continue
        data = source.read_bytes()
        copy = d / "files" / f"{i:03d}_{p.name}"
        copy.parent.mkdir(exist_ok=True)
        copy.write_bytes(data)
        files.append({"original": str(p.resolve()), "backup": str(copy.relative_to(d)), "size": len(data), "sha1": hashlib.sha1(data).hexdigest()})
    return files


# --- the script behind each build -----------------------------------------------------------
# The script and settings of the last build of each script are kept aside. The next build's backup gets them too, so a
# backed-up gametype comes with the script that made it, and all of it goes back together.

LAST_BUILDS = "_last_builds"


def _sha1(path):
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()


def _last_build_dir(script):
    key = hashlib.sha1(str(Path(script).resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return config.BACKUP_DIR / LAST_BUILDS / key


def remember_build(script, settings, output, sources=None):
    """Keeps a copy of what a build was made from. sources: {path: the copy to read instead}, for a restored build."""
    d = _last_build_dir(script)
    new = d.with_name(d.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    paths = [Path(p).resolve() for p in (script, settings) if p]
    files = _copy_into(new, [((sources or {}).get(str(p), p), p) for p in paths])
    _write_manifest(new, {
        "id": f"{LAST_BUILDS}/{d.name}",
        "operation": "last_build",
        "created": time.strftime("%Y-%m-%d %H:%M:%S"),
        "files": files,
        "renames": [],
        "build": {"script": str(Path(script).resolve()), "settings": str(Path(settings).resolve()) if settings else None,
                  "output": str(Path(output).resolve()), "output_sha1": _sha1(output)},
    })
    shutil.rmtree(d, ignore_errors=True)
    new.rename(d)


def last_build(script, output=None):
    """(folder, manifest) of a script's last build, or None. With output, only if that build made the file that's there now."""
    d = _last_build_dir(script)
    try:
        manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
        if output and _sha1(output) != manifest["build"]["output_sha1"]:
            return None
    except (OSError, ValueError, KeyError):
        return None
    return d, manifest


def discard(backup_id):
    """Removes a backup that turned out not to be needed, because nothing was changed."""
    d = config.BACKUP_DIR / backup_id
    if d.parent == config.BACKUP_DIR and (d / "manifest.json").is_file():
        shutil.rmtree(d, ignore_errors=True)


def add_renames(backup_id, renames):
    d = config.BACKUP_DIR / backup_id
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    manifest["renames"] += [{"from": str(Path(a).resolve()), "to": str(Path(b).resolve())} for a, b in renames]
    _write_manifest(d, manifest)


def _summary(d, manifest):
    out = {"id": manifest["id"], "operation": manifest["operation"], "created": manifest["created"],
           "files": [f["original"] for f in manifest["files"]], "renames": manifest.get("renames", [])}
    if manifest.get("build"):
        out["build"] = {k: manifest["build"].get(k) for k in ("script", "settings", "output")}
        out["copies"] = {f["original"]: str(d / f["backup"]) for f in manifest["files"]}
    return out


def list_backups(limit=50, files=None):
    """Newest first. files: only backups with any of these in them."""
    base = config.BACKUP_DIR
    if not base.is_dir():
        return []
    wanted = {str(Path(f).resolve()).lower() for f in files} if files else None
    out = []
    for d in sorted(base.iterdir(), reverse=True):
        m = d / "manifest.json"
        if not m.is_file():
            continue
        manifest = json.loads(m.read_text(encoding="utf-8"))
        if wanted and not any(f["original"].lower() in wanted for f in manifest["files"]):
            continue
        out.append(_summary(d, manifest))
        if len(out) >= limit:
            break
    return out


def list_builds(script, output, limit=50):
    """Earlier builds of a project, newest first, and its last build (to go back to the script the gametype was made from)."""
    current = last_build(script)
    builds = [b for b in list_backups(limit, [script, output]) if b["operation"] == "compile" or b.get("build")]
    return {"last_build": _summary(*current) if current else None, "builds": builds}


def restore(backup_id, output=None):
    """Undoes the renames recorded in a backup, then copies its files back. The current state is backed up first.

    output: where a build's gametype goes, if it isn't where it was (it may have been renamed since)."""
    d = config.BACKUP_DIR / backup_id
    m = d / "manifest.json"
    if not m.is_file():
        raise FileNotFoundError(f"No backup named {backup_id!r}.")
    manifest = json.loads(m.read_text(encoding="utf-8"))
    build = manifest.get("build")
    sources = {build["script"], build["settings"]} if build else set()
    targets = [(f, output if output and f["original"] not in sources else f["original"]) for f in manifest["files"]]
    current = [t for _, t in targets] + [r["to"] for r in manifest.get("renames", [])]
    safety = backup_files(f"before_restore_of_{Path(backup_id).name}"[:80], current)
    undone = []
    for r in reversed(manifest.get("renames", [])):
        src, dst = Path(r["to"]), Path(r["from"])
        if src.exists() and not dst.exists():
            src.rename(dst)
            undone.append(r)
    restored = []
    for f, target in targets:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(d / f["backup"], target)
        restored.append(str(target))
    gametype = next((t for f, t in targets if f["original"] not in sources), None)
    if build and gametype:
        remember_build(build["script"], build["settings"], gametype)
    return {"restored": restored, "renames_undone": undone, "backup_of_state_before_restore": safety}
