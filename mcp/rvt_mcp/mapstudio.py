"""What the map tools need from the game's own maps: base map names, object names, ground height and pictures.

Object names, ground height and pictures come from Halo Map Studio by Sopitive, run with no window. It reads the user's
own game files; nothing is bundled, and it never touches the running game.
"""
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

from . import config, mapfile, mcc_strings

EXE = "hms-app.exe"


class StudioError(RuntimeError):
    pass


def find_exe():
    """hms-app.exe: REACH_HALO_MAP_STUDIO (the file or its folder), else a 'Halo Map Studio' folder in or next to this one."""
    places = [config.HALO_MAP_STUDIO] if config.HALO_MAP_STUDIO else [
        config.REPO_ROOT / "Halo Map Studio", config.REPO_ROOT.parent / "Halo Map Studio"]
    for p in places:
        if p.is_file():
            return p
        if p.is_dir():
            number = lambda f: [int(n) for n in re.findall(r"\d+", f.parent.name)]
            found = sorted([p / EXE] if (p / EXE).is_file() else p.glob("*/" + EXE), key=number)
            if found:
                return found[-1]
    raise StudioError("This needs Halo Map Studio (https://github.com/Sopitive/HaloMapStudio/releases), which wasn't found. "
                      f"Put it in {places[-1]}, or set REACH_HALO_MAP_STUDIO to its folder.")


@lru_cache(maxsize=None)
def base_maps():
    """The game's base maps: {map id: (name, .map file)}."""
    root = config.mcc_install()
    out = {}
    for info in sorted((root / "haloreach" / "maps" / "info").glob("*.mapinfo")) if root else ():
        with info.open("rb") as f:
            head = f.read(132)
        if head[48:52] == b"levl":
            out[int.from_bytes(head[60:64], "big", signed=True)] = (
                head[68:132].decode("utf-16-be", "replace").split("\0")[0], root / "haloreach" / "maps" / (info.stem + ".map"))
    return out


def base_map_name(map_id):
    return base_maps().get(map_id, (f"map {map_id}",))[0]


def find_base_map(text):
    """A map id from its name, file name or number. None if it isn't one."""
    want = str(text).strip().lower()
    for map_id, (name, path) in base_maps().items():
        if want in (str(map_id), name.lower(), path.stem.lower()):
            return map_id
    return None


def _run(args, cwd, timeout, env=None):
    try:
        done = subprocess.run([str(find_exe()), *args], cwd=cwd, capture_output=True, timeout=timeout, env=env,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise StudioError(f"Halo Map Studio took longer than {timeout} seconds.")
    return (done.stdout + b"\n" + done.stderr).decode("utf-8", "replace")


@lru_cache(maxsize=None)
def item_names(map_id):
    """{(palette, variant): the game's name} for everything in a base map's Forge menu."""
    entry = base_maps().get(map_id)
    if not entry or not entry[1].is_file():
        raise StudioError(f"The base map ({base_map_name(map_id)}) isn't installed.")
    text = _run(["--dump-palette", str(entry[1]), "--variants"], str(find_exe().parent), 60)
    names, palette = {}, None
    for line in text.splitlines():
        m = re.match(r"\s*\[\s*(\d+)\] cat=\d+ entry=\d+ variants=(\d+)\s+(\S.*)$", line)
        if m:
            palette = int(m[1])
            if m[2] == "1":                 # an item with one variant is only named here
                names[palette, 0] = m[3].strip()
            continue
        m = re.match(r"\s*v=(\d+) .*'(.*)'\s*$", line)
        if m and m[2] and palette is not None:
            names[palette, int(m[1])] = m[2]
    first = {}
    for key, name in sorted(names.items()):     # a few different items share a name: number the later ones
        if first.setdefault(name, key) != key:
            names[key] = "{} ({}.{})".format(name, *key)
    if not names:
        raise StudioError("Halo Map Studio listed no objects for this map: " + (text.strip().splitlines() or ["no output"])[0])
    return names


@lru_cache(maxsize=None)
def item_types():
    """{name: type number}, as the game itself stored them on the maps in MCC's folders. Anything else is a plain object."""
    seen = defaultdict(Counter)
    for folder in (config.builtin_folder("maps"), config.saved_folder("maps")):
        for path in folder.glob("*.mvar") if folder and folder.is_dir() else ():
            try:
                m = mapfile.MapFile.load(path.read_bytes())
                names = item_names(m.map_id)
            except (OSError, ValueError, StudioError):
                continue
            for _, o in m.objects():
                seen[names.get(o.item)][o.type] += 1
    return {name: types.most_common(1)[0][0] for name, types in seen.items()}


def open_map(map_path):
    """Opens Halo Map Studio's window on a map. It keeps running after this server stops."""
    exe = find_exe()
    # It opens the map once the base map is loaded, so it needs to be told both.
    base = base_maps().get(mcc_strings.base_map_id(Path(map_path).read_bytes()))
    if not base or not base[1].is_file():
        raise StudioError("The base map this map is made on isn't installed.")
    env = {**os.environ, "HMS_MVAR": str(map_path), "HMS_MAP": str(base[1])}
    subprocess.Popen([str(exe)], cwd=str(exe.parent), env=env, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x00000200)  # CREATE_NEW_PROCESS_GROUP


def _script(map_path, lines, env=None, timeout=180):
    """Runs a script on a copy of the map, with no window. Returns (log, its folder); the caller removes the folder."""
    folder = Path(tempfile.mkdtemp(prefix="reach-map-"))
    shutil.copyfile(map_path, folder / "map.mvar")
    (folder / "script.txt").write_text("\n".join(["loadvariant map.mvar", "wait", *lines]) + "\n", encoding="utf-8")
    log = _run(["--script", "script.txt"], str(folder), timeout, {**os.environ, **(env or {})})
    if "loaded variant" not in log:
        shutil.rmtree(folder, ignore_errors=True)
        raise StudioError("Halo Map Studio couldn't open the map: " + log.strip()[:300])
    return log, folder


def ground(map_path, points):
    """Height of the first surface under each (x, y, start height), or None where there isn't one."""
    lines = []
    for x, y, top in points:
        lines += [f"camera to {x} {y} {top}", f"camera lookat {x + 0.001} {y} {top - 100}", "echo POINT", "place #0"]
    lines += ["echo HEIGHTS"] + [f"get 0xD8{i:06X}" for i in range(len(points))]
    log, folder = _script(map_path, lines)
    shutil.rmtree(folder, ignore_errors=True)
    tries, _, heights = log.partition("HEIGHTS")
    found = iter(re.findall(r"pos=\([^,]+,[^,]+,([^)]+)\)", heights))
    return [float(next(found)) if "placed " in part else None for part in tries.split("POINT")[1:]]


def picture(map_path, output, camera, look_at, size):
    """Saves a picture of the map, markers included. Returns the lines about objects outside the playable space."""
    lines = ["camera to {} {} {}".format(*camera), "camera lookat {} {} {}".format(*look_at), "bspwarn list",
             "screenshot picture.png {}x{}".format(*size)]
    log, folder = _script(map_path, lines, {"HMS_SHOW_MARKERS": "1"})
    try:
        if not (folder / "picture.png").is_file():
            raise StudioError("Halo Map Studio didn't make a picture: " + log.strip()[-300:])
        shutil.move(folder / "picture.png", output)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    m = re.search(r"(\d+) object\(s\) outside playable space", log)
    return int(m[1]) if m else None
