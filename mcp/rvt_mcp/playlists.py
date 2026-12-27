"""MCC's Custom Games Browser playlist: LocalLow/MCC/LocalFiles/<profile>/PlaylistVariants.json.

The file is read and written as a file; nothing here touches the game. MCC writes it compactly, with lists as numbered
keys rather than JSON arrays:

    {"Version":1,"Variants[0]":{"VariantId":"<guid>","Name":"...","LibraryId":"reach","GameVariantID":"<id>",
     "Maps[0]":{"MapVariantID":"<id>"},"Maps[1]":{...},"Tag":0,"Mode":3}, "Variants[1]":{...}}

Each entry is a gametype with the maps it can be played on; a map listed twice comes up twice as often. Files are
named by ID: the MD5 of the file's path inside MCC (e.g. "haloreach\\game_variants\\Slayer.bin" for Built-in,
"HaloReach\\GameType\\Slayer.bin" for Saved), read as a little-endian GUID, as Sopitive's UniversalGametypeEditor
works it out. A file whose name is itself a GUID goes by that GUID. So renaming a file changes its ID, and the
playlist then points at nothing: retarget() follows renames. Mode is RVT's game mode number (3 matchmaking, 4 Forge).

MCC keeps the playlist in memory and saves it over the file, so a change made while it's open is lost. While it's open,
changes go into a waiting file instead (one per PC, shared by every AI app and VS Code), and a small background process
puts them in place once MCC has closed.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from . import backups, config, mcc_strings, mccopen

FILE_NAME = "PlaylistVariants.json"
GUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
MODE_MATCHMAKING, MODE_FORGE = 3, 4

# (kind, location, MCC's path prefix)
_ROOTS = (
    ("gametype", "built_in", "haloreach\\game_variants\\"),
    ("map", "built_in", "haloreach\\map_variants\\"),
    ("gametype", "saved", "HaloReach\\GameType\\"),
    ("map", "saved", "HaloReach\\Map\\"),
)


def _folder(kind, location):
    k = "gametypes" if kind == "gametype" else "maps"
    return config.builtin_folder(k) if location == "built_in" else config.saved_folder(k)


def _same(a, b):
    try:
        return Path(a).resolve() == Path(b).resolve()
    except OSError:
        return False


def where(path):
    """(kind, location, MCC path) for a file in Built-in or Saved, else None."""
    p = Path(path)
    for kind, location, prefix in _ROOTS:
        folder = _folder(kind, location)
        if folder and _same(p.parent, folder):
            return kind, location, prefix + p.name
    return None


def id_for_mcc_path(mcc_path):
    stem = mcc_path.rsplit("\\", 1)[-1].rsplit(".", 1)[0]
    if GUID_RE.match(stem):
        return stem.lower()
    return str(uuid.UUID(bytes_le=hashlib.md5(mcc_path.encode("utf-8")).digest()))


def file_id(path):
    """The playlist ID of a gametype or map in Built-in or Saved; None for files elsewhere (Recents, other folders)."""
    w = where(path)
    return id_for_mcc_path(w[2]) if w else None


def index():
    """Every gametype and map a playlist can use, by ID: {id: {path, kind, location, title}}."""
    out = {}
    for kind, location, prefix in _ROOTS:
        folder = _folder(kind, location)
        if not folder or not Path(folder).is_dir():
            continue
        ext = ".bin" if kind == "gametype" else ".mvar"
        for f in sorted(Path(folder).iterdir()):
            if f.suffix.lower() != ext or not f.is_file():
                continue
            try:
                title = mcc_strings.read_strings(f)["title"]
            except Exception:
                title = None
            out[id_for_mcc_path(prefix + f.name)] = {"path": str(f), "kind": kind, "location": location,
                                                     "title": title or f.stem, "file_name": f.name}
    return out


def profile_folders():
    """LocalFiles/<profile> folders: the one MCC uses (holding Saved), and any other that already has a playlist."""
    local = config.MCC_LOCALLOW / "LocalFiles"
    out = []
    saved = config.saved_folder("gametypes")
    if saved:
        out.append(Path(saved).parent.parent)
    if local.is_dir():
        for d in sorted(local.iterdir()):
            if d.is_dir() and (d / FILE_NAME).is_file() and not any(_same(d, o) for o in out):
                out.append(d)
    return out


def playlist_file():
    folders = profile_folders()
    return folders[0] / FILE_NAME if folders else None


def _numbered(obj, name):
    """Items of a list MCC writes as "name[0]", "name[1]"…; a real JSON array works too."""
    if isinstance(obj.get(name), list):
        return list(obj[name])
    pat = re.compile(re.escape(name) + r"\[(\d+)\]$")
    items = sorted((int(m.group(1)), v) for k, v in obj.items() if (m := pat.match(k)))
    return [v for _, v in items]


def parse(text):
    """Entries of a playlist file: [{variant_id, name, library, gametype_id, map_ids, tag, mode}]."""
    data = json.loads(text) if text.strip() else {}
    entries = []
    for v in _numbered(data, "Variants"):
        if not isinstance(v, dict):
            continue
        entries.append({
            "variant_id": v.get("VariantId"),
            "name": v.get("Name") or "",
            "library": v.get("LibraryId") or "reach",
            "gametype_id": (v.get("GameVariantID") or "").lower(),
            "map_ids": [(m.get("MapVariantID") or "").lower() for m in _numbered(v, "Maps") if isinstance(m, dict)],
            "tag": v.get("Tag", 0),
            "mode": v.get("Mode", MODE_MATCHMAKING),
        })
    return {"version": data.get("Version", 1), "entries": entries}


def serialize(entries, version=1):
    """MCC's compact format, from entries shaped like parse() returns."""
    root = {"Version": version}
    for i, e in enumerate(entries):
        v = {"VariantId": e.get("variant_id") or str(uuid.uuid4()), "Name": e.get("name") or "",
             "LibraryId": e.get("library") or "reach", "GameVariantID": e["gametype_id"]}
        for j, m in enumerate(e.get("map_ids") or []):
            v[f"Maps[{j}]"] = {"MapVariantID": m}
        v["Tag"] = e.get("tag", 0)
        v["Mode"] = e.get("mode", MODE_MATCHMAKING)
        root[f"Variants[{i}]"] = v
    return json.dumps(root, separators=(",", ":"), ensure_ascii=False)


def _counted(ids):
    """[id, id, other] -> [(id, 2), (other, 1)], in first-seen order."""
    out = {}
    for i in ids:
        out[i] = out.get(i, 0) + 1
    return list(out.items())


def describe(parsed, idx=None):
    """parse() output with each ID resolved to a file (or marked missing), maps counted."""
    idx = index() if idx is None else idx

    def ref(i, count=None):
        f = idx.get(i)
        r = {"id": i, **({k: f[k] for k in ("path", "title", "location", "file_name")} if f else {"missing": True})}
        if count is not None:
            r["count"] = count
        return r

    entries = []
    for e in parsed["entries"]:
        entries.append({"name": e["name"], "variant_id": e["variant_id"], "mode": e["mode"], "tag": e["tag"],
                        "gametype": ref(e["gametype_id"]),
                        "maps": [ref(i, n) for i, n in _counted(e["map_ids"])]})
    return entries


def renamed_files(ids):
    """For IDs that match no file, where the backups' rename records say the file went: {id: path that exists now}."""
    if not ids:
        return {}
    import json as _json
    steps = []
    for m in sorted(config.BACKUP_DIR.glob("*/manifest.json")):  # oldest first: folder names start with the time
        try:
            man = _json.loads(m.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        steps += [(r["from"], r["to"]) for r in man.get("renames", [])]
    found = {}
    for a, b in net_renames(steps):
        i = file_id(a)
        if i in ids and Path(b).is_file() and file_id(b):
            found[i] = b
    return found


def read():
    """The playlist MCC uses now, with files resolved. A missing file that one of our renames moved says where to.
    `waiting` is the playlist that goes in when MCC closes, if there is one."""
    settle()
    f = playlist_file()
    if not f or not f.is_file():
        out = {"file": str(f) if f else None, "exists": False, "entries": []}
    else:
        out = _resolved(f, f.read_text(encoding="utf-8-sig"))
    out["waiting_file"] = str(_waiting_file())
    w = _load_waiting()
    if w and f:
        text = _after_waiting(w, f)
        if text is not None:
            out["waiting"] = {**_resolved(f, text), "note": WAITING_NOTE}
    return out


def _resolved(f, text):
    parsed = parse(text)
    entries = describe(parsed)
    refs = [r for e in entries for r in [e["gametype"], *e["maps"]] if r.get("missing")]
    out = {"file": str(f), "exists": True, "entries": entries}
    if refs:
        moved = renamed_files({r["id"] for r in refs})
        for r in refs:
            if r["id"] in moved:
                r["renamed_to"] = moved[r["id"]]
        out["missing"] = len(refs)
        out["note"] = ("Some IDs match no gametype or map in Built-in or Saved. A file's ID comes from its name, so a "
                       "renamed or deleted file drops out of the playlist." +
                       (" Renamed ones (renamed_to) can be followed with mcc_fix_playlist." if moved else ""))
    return out


def fix():
    """Points the playlist at the new names of files it lost to renames. Returns {fixed: [(from, to)], files}."""
    settle()
    f = playlist_file()
    w = _load_waiting()
    text = _after_waiting(w, f) if f and w else f.read_text(encoding="utf-8-sig") if f and f.is_file() else None
    if text is None:
        return {"fixed": [], "files": []}
    parsed = parse(text)
    idx = index()
    ids = {i for e in parsed["entries"] for i in [e["gametype_id"], *e["map_ids"]] if i not in idx}
    moved = renamed_files(ids)
    if not moved:
        return {"fixed": [], "files": []}
    pairs = []
    for old_id, new_path in moved.items():
        pairs.append((old_id, file_id(new_path), new_path))
    changed = _replace_ids({a: b for a, b, _ in pairs})
    return {"fixed": [{"id": a, "now": p} for a, _, p in pairs], **changed}


NAME_LIMIT = 15  # "Enter a name for your variant (Max 15 characters)", when MCC asks for an entry's name


def _entry_name(n, name, title):
    """An entry's name as MCC allows it. A given one must fit; without one, it's as much of the gametype's title as fits."""
    if not name:
        return title[:NAME_LIMIT].strip()
    if len(name) > NAME_LIMIT:
        raise ValueError(f"Entry {n}: the name \"{name}\" has {len(name)} characters. MCC allows {NAME_LIMIT}.")
    return name


def write(entries, mode_of=None):
    """Makes MCC's playlist these entries: [{name, gametype: path, maps: [path | {path, count}], mode?}]. Backs up the
    old file(s) first and writes every profile's file, once MCC is closed. mode_of(path) gives a gametype's mode (3 or 4)
    when not given."""
    if not isinstance(entries, list):
        raise ValueError("entries must be a list.")
    built = []
    for n, e in enumerate(entries, 1):
        if not isinstance(e, dict) or not e.get("gametype"):
            raise ValueError(f"Entry {n} needs a gametype.")
        g = Path(e["gametype"])
        w = where(g)
        if not g.is_file() or not w or w[0] != "gametype":
            raise ValueError(f"Entry {n}: {g.name} must be a gametype in Built-in or Saved (My Files). Copy it there first.")
        map_ids = []
        for m in e.get("maps") or []:
            mp, count = (Path(m["path"]), int(m.get("count", 1))) if isinstance(m, dict) else (Path(m), 1)
            mw = where(mp)
            if not mp.is_file() or not mw or mw[0] != "map":
                raise ValueError(f"Entry {n}: {mp.name} must be a map in Built-in or Saved (My Files). Copy it there first.")
            if not 1 <= count <= 99:
                raise ValueError(f"Entry {n}: {mp.name} count must be 1 to 99.")
            map_ids += [id_for_mcc_path(mw[2])] * count
        if not map_ids:
            raise ValueError(f"Entry {n} ({e.get('name') or g.stem}) needs at least one map.")
        mode = e.get("mode") or (mode_of(g) if mode_of else MODE_MATCHMAKING)
        built.append({"variant_id": e.get("variant_id"), "name": _entry_name(n, e.get("name"), mcc_strings.read_strings(g)["title"]),
                      "gametype_id": id_for_mcc_path(w[2]), "map_ids": map_ids, "tag": 0, "mode": mode})
    folders = profile_folders()
    if not folders:
        raise ValueError("MCC's LocalFiles folder wasn't found on this PC.")
    files = [d / FILE_NAME for d in folders]
    text = serialize(built)
    if mccopen.is_open():
        _wait({"texts": {str(f): text for f in files}, "changes": {}})
        return {"files": [str(f) for f in files], "entries": len(built), "backup": None, "waiting": True, "note": WAITING_NOTE}
    cancel()  # this one replaces whatever was waiting
    backup = _put({f: text for f in files})
    return {"files": [str(f) for f in files], "entries": len(built), "backup": backup, "waiting": False}


def _put(texts):
    """Writes {file: text}, backing up the old files first. Returns the backup's ID, or None if there were none."""
    old = [f for f in texts if Path(f).is_file()]
    backup = backups.backup_files("playlist", old) if old else None
    for f, text in texts.items():
        Path(f).write_text(text, encoding="utf-8")
    return backup


# --- waiting for MCC to close ---------------------------------------------------------------------
#
# The waiting file: {"texts": {playlist file: its new contents}, "changes": {old ID: new ID}}. Renames only record their
# ID changes, so a playlist the user edits in MCC meanwhile keeps those edits.

WAITING_NOTE = ("MCC is open, and it would save its own playlist over this one. It's waiting: it goes in by itself once MCC is "
                "closed. The user should close MCC completely, wait about 5 seconds, and open it again. Restarting is only "
                "enough if MCC fully closes first. Until then MCC shows its old playlist.")


def _waiting_file():
    return config.MCC_LOCALLOW.parent / "Reach Workshop" / "playlist-waiting.json"


def _load_waiting(path=None):
    try:
        w = json.loads((path or _waiting_file()).read_text(encoding="utf-8"))
        return {"texts": dict(w["texts"]), "changes": dict(w["changes"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _wait(w):
    """Keeps `w` until MCC closes (nothing in it: nothing left to wait for), and starts the process that watches for it."""
    f = _waiting_file()
    if not w["texts"] and not w["changes"]:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f"{f.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(w), encoding="utf-8")
    os.replace(tmp, f)
    _start_watcher()


def cancel():
    """Forgets the waiting playlist. Returns whether there was one."""
    try:
        _waiting_file().unlink()
        return True
    except FileNotFoundError:
        return False


def _after_waiting(w, f):
    """What playlist file `f` will hold once `w` is in place; None if it stays as it is."""
    text = w["texts"].get(str(f))
    if text is not None:
        return text
    if not w["changes"] or not Path(f).is_file():
        return None
    return _swapped(Path(f).read_text(encoding="utf-8-sig"), w["changes"])


def settle():
    """Puts the waiting playlist in place if MCC is closed; if it's open, makes sure something is watching for that."""
    if not _waiting_file().is_file():
        return False
    if mccopen.is_open():
        _start_watcher()
        return False
    mine = _waiting_file().with_name(f"playlist-applying.{os.getpid()}.json")
    try:
        os.replace(_waiting_file(), mine)  # only one process gets it
    except FileNotFoundError:
        return False
    w = _load_waiting(mine)
    try:
        if w:
            files = {*w["texts"], *(str(d / FILE_NAME) for d in profile_folders())}
            texts = {f: t for f in sorted(files) if (t := _after_waiting(w, Path(f))) is not None}
            if texts:
                _put(texts)
    except (OSError, ValueError):
        if not _waiting_file().exists():
            os.replace(mine, _waiting_file())  # try again later
        raise
    mine.unlink(missing_ok=True)
    return True


def _start_watcher():
    """Starts watch() in a program that outlives this server: the AI app may be closed before MCC is."""
    flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW, CREATE_NEW_PROCESS_GROUP
    kw = dict(cwd=tempfile.gettempdir(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # Setup's Python takes no PYTHONPATH, so the folder is an argument.
    code = "import sys; sys.path.insert(0, sys.argv[1]); from rvt_mcp import playlists; playlists.watch()"
    cmd = [sys.executable, "-c", code, str(Path(__file__).resolve().parents[1])]
    try:
        subprocess.Popen(cmd, creationflags=flags | 0x01000000, **kw)  # CREATE_BREAKAWAY_FROM_JOB
    except OSError:  # the app doesn't let its programs leave its job
        subprocess.Popen(cmd, creationflags=flags, **kw)


def watch(every=1.0, settled=2.0):
    """Waits for MCC to close, then puts the waiting playlist in place. Only one runs at a time."""
    import msvcrt
    _waiting_file().parent.mkdir(parents=True, exist_ok=True)
    with open(_waiting_file().with_name("playlist-watcher.lock"), "a+") as lock:
        try:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return  # one is already watching
        failures = 0
        while _waiting_file().is_file() and failures < 30:
            if not mccopen.is_open():
                time.sleep(settled)
                try:
                    settle()
                except (OSError, ValueError):
                    failures += 1
            time.sleep(every)


def net_renames(steps):
    """Collapses renames done one after another (a->tmp, tmp->b) into where each file started and ended (a->b)."""
    net = {}
    for a, b in steps:
        a, b = str(a), str(b)
        start = next((k for k, v in net.items() if v == a), a)
        net[start] = b
    return [(a, b) for a, b in net.items() if a != b]


def retarget(renames):
    """After files were renamed ([(from_path, to_path)], all at once: swaps are fine), points MCC's playlist at the
    new names. Returns {files: the playlist files changed (backed up first), waiting: True if that waits for MCC to close}."""
    changes = {}
    for a, b in renames:
        wa, wb = where(a), where(b)
        if wa and wb:
            changes[id_for_mcc_path(wa[2])] = id_for_mcc_path(wb[2])
    return _replace_ids(changes)


def _replace_ids(changes):
    """Swaps IDs in every profile's playlist ({old: new}, all at once). Returns {files changed (backed up first), waiting}."""
    if not changes:
        return {"files": [], "waiting": False}
    settle()
    if mccopen.is_open():
        return _replace_ids_later(changes)
    texts = {}
    for d in profile_folders():
        f = d / FILE_NAME
        if not f.is_file():
            continue
        try:
            text = _swapped(f.read_text(encoding="utf-8-sig"), changes)
        except (ValueError, OSError):
            continue
        if text is not None:
            texts[f] = text
    if texts:
        _put(texts)
    return {"files": [str(f) for f in texts], "waiting": False}


def _swapped(text, changes):
    """A playlist's text with its IDs swapped, or None if it has none of them."""
    parsed = parse(text)
    hit = False
    for e in parsed["entries"]:
        if e["gametype_id"] in changes:
            e["gametype_id"], hit = changes[e["gametype_id"]], True
        new = [changes.get(i, i) for i in e["map_ids"]]
        if new != e["map_ids"]:
            e["map_ids"], hit = new, True
    return serialize(parsed["entries"], parsed["version"]) if hit else None


def _replace_ids_later(changes):
    w = _load_waiting() or {"texts": {}, "changes": {}}
    hit = []
    for f in sorted({*w["texts"], *(str(d / FILE_NAME) for d in profile_folders())}):
        try:
            text = _after_waiting(w, Path(f))
            if text is None:
                text = Path(f).read_text(encoding="utf-8-sig")
            swapped = _swapped(text, changes)
        except (ValueError, OSError):
            continue
        if swapped is not None:
            hit.append(f)
            if f in w["texts"]:
                w["texts"][f] = swapped
    if not hit:
        return {"files": [], "waiting": False}
    both = {a: changes.get(b, b) for a, b in w["changes"].items()}  # the earlier changes, then these
    both.update({a: b for a, b in changes.items() if a not in w["changes"]})
    w["changes"] = {a: b for a, b in both.items() if a != b}
    _wait(w)
    return {"files": hit, "waiting": _waiting_file().is_file()}


def restored(paths):
    """After a backup was put back while MCC is open: its playlist files wait too. Returns whether any do."""
    texts = {str(p): Path(p).read_text(encoding="utf-8-sig") for p in paths if Path(p).name == FILE_NAME}
    if not texts:
        return False
    if not mccopen.is_open():
        cancel()
        return False
    w = _load_waiting() or {"texts": {}, "changes": {}}
    w["texts"].update(texts)
    _wait(w)
    return True
