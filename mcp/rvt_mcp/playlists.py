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
"""
import hashlib
import json
import re
import uuid
from pathlib import Path

from . import backups, config, mcc_strings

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
    """The playlist MCC uses now, with files resolved. A missing file that one of our renames moved says where to."""
    f = playlist_file()
    if not f or not f.is_file():
        return {"file": str(f) if f else None, "exists": False, "entries": []}
    parsed = parse(f.read_text(encoding="utf-8-sig"))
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
    f = playlist_file()
    if not f or not f.is_file():
        return {"fixed": [], "files": []}
    parsed = parse(f.read_text(encoding="utf-8-sig"))
    idx = index()
    ids = {i for e in parsed["entries"] for i in [e["gametype_id"], *e["map_ids"]] if i not in idx}
    moved = renamed_files(ids)
    if not moved:
        return {"fixed": [], "files": []}
    pairs = []
    for old_id, new_path in moved.items():
        pairs.append((old_id, file_id(new_path), new_path))
    changed = _replace_ids({a: b for a, b, _ in pairs})
    return {"fixed": [{"id": a, "now": p} for a, _, p in pairs], "files": changed}


def write(entries, mode_of=None):
    """Makes MCC's playlist these entries: [{name, gametype: path, maps: [path | {path, count}], mode?}]. Backs up the
    old file(s) first and writes every profile's file. mode_of(path) gives a gametype's mode (3 or 4) when not given."""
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
        built.append({"variant_id": e.get("variant_id"), "name": e.get("name") or mcc_strings.read_strings(g)["title"],
                      "gametype_id": id_for_mcc_path(w[2]), "map_ids": map_ids, "tag": 0, "mode": mode})
    folders = profile_folders()
    if not folders:
        raise ValueError("MCC's LocalFiles folder wasn't found on this PC.")
    files = [d / FILE_NAME for d in folders]
    backup = backups.backup_files("playlist", [f for f in files if f.is_file()]) if any(f.is_file() for f in files) else None
    text = serialize(built)
    for f in files:
        f.write_text(text, encoding="utf-8")
    return {"files": [str(f) for f in files], "entries": len(built), "backup": backup}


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
    new names. Returns the playlist files changed (backed up first), or []."""
    changes = {}
    for a, b in renames:
        wa, wb = where(a), where(b)
        if wa and wb:
            changes[id_for_mcc_path(wa[2])] = id_for_mcc_path(wb[2])
    return _replace_ids(changes)


def _replace_ids(changes):
    """Swaps IDs in every profile's playlist ({old: new}, all at once). Returns the files changed (backed up first)."""
    if not changes:
        return []
    changed = []
    for d in profile_folders():
        f = d / FILE_NAME
        if not f.is_file():
            continue
        try:
            parsed = parse(f.read_text(encoding="utf-8-sig"))
        except (ValueError, OSError):
            continue
        hit = False
        for e in parsed["entries"]:
            if e["gametype_id"] in changes:
                e["gametype_id"], hit = changes[e["gametype_id"]], True
            new = [changes.get(i, i) for i in e["map_ids"]]
            if new != e["map_ids"]:
                e["map_ids"], hit = new, True
        if hit:
            backups.backup_files("playlist", [f])
            f.write_text(serialize(parsed["entries"], parsed["version"]), encoding="utf-8")
            changed.append(str(f))
    return changed
