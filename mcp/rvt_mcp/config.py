"""Locations of tools and MCC folders. Every path can be overridden with an environment variable."""
import os
import re
import shutil
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_path(name, default):
    value = os.environ.get(name)
    return Path(value) if value else Path(default)


# The Python that setup.cmd puts here, so nobody has to install one. The VS Code extension looks for it too (lib/python.js).
PYTHON = _env_path("REACH_PYTHON", REPO_ROOT / "build" / "python" / "python.exe")

# ReachVariantTool (downloaded by setup.cmd, or built with tools/build-rvt.cmd) and, for a build, the Qt DLLs it needs.
RVT_EXE = _env_path("RVT_EXE", REPO_ROOT / "build" / "rvt" / "ReachVariantTool.exe")
QT_BIN = _env_path("RVT_QT_BIN", REPO_ROOT / "deps" / "Qt" / "bin")

# Where new gametypes are created by default, and where backups go.
WORKSPACE = _env_path("RVT_MCP_WORKSPACE", REPO_ROOT / "workspace")
BACKUP_DIR = _env_path("RVT_MCP_BACKUP_DIR", REPO_ROOT / "backups")

# The String Editor checkout; its protected-file list is read from here when present.
STRING_EDITOR_SOURCE = _env_path("RVT_STRING_EDITOR", REPO_ROOT / "src" / "strings" / "ReachStringEditor.py")

# Halo Map Studio (names, ground height and pictures for the map tools). None: look for its folder in or next to this one.
HALO_MAP_STUDIO = _env_path("REACH_HALO_MAP_STUDIO", "") if os.environ.get("REACH_HALO_MAP_STUDIO") else None

USERPROFILE = Path(os.environ.get("USERPROFILE", str(Path.home())))
MCC_LOCALLOW = USERPROFILE / "AppData" / "LocalLow" / "MCC"
# Setup writes its own folder here, so the VS Code extension finds it whatever is open (lib/toolsFolder.js).
FOLDER_NOTE = MCC_LOCALLOW.parent / "Reach Workshop" / "folder.txt"

STEAM = Path(r"C:\Program Files (x86)\Steam")


def _steam_libraries():
    """Every Steam library folder on this PC, from Steam's own list."""
    roots = [STEAM]
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except (ImportError, OSError):
        pass
    for root in roots:
        try:
            text = (root / "steamapps" / "libraryfolders.vdf").read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        yield root
        for p in re.findall(r'"path"\s+"([^"]+)"', text):
            yield Path(p.replace("\\\\", "\\"))


def _mcc_candidates():
    """Where MCC can be installed: MCC_INSTALL, then every Steam library, then the Xbox app's folder on any drive."""
    if os.environ.get("MCC_INSTALL"):
        yield Path(os.environ["MCC_INSTALL"])
    yield STEAM / "steamapps" / "common" / "Halo The Master Chief Collection"
    for library in _steam_libraries():
        yield library / "steamapps" / "common" / "Halo The Master Chief Collection"
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        yield Path(f"{drive}:\\XboxGames\\Halo- The Master Chief Collection\\Content")


def mcc_install():
    for p in _mcc_candidates():
        if (p / "haloreach").is_dir():
            return p
    return None


def editing_kit():
    """The Halo: Reach Editing Kit's folder, once its files are extracted: REACH_EDITING_KIT, else any Steam library. Or None."""
    places = [Path(os.environ["REACH_EDITING_KIT"])] if os.environ.get("REACH_EDITING_KIT") else [
        library / "steamapps" / "common" / "HREK" for library in (STEAM, *_steam_libraries())]
    return next((p for p in places if (p / "data" / "multiplayer" / "megalo").is_dir()), None)


def builtin_folder(kind):
    """kind: 'gametypes' or 'maps'."""
    root = mcc_install()
    if not root:
        return None
    return root / "haloreach" / ("game_variants" if kind == "gametypes" else "map_variants")


def _reach_folders():
    """Every LocalFiles/<xuid>/HaloReach on this PC. Other games' folders (Halo3, Halo4…) can be next to it."""
    try:
        profiles = sorted(d for d in (MCC_LOCALLOW / "LocalFiles").iterdir() if d.is_dir())
    except OSError:
        return
    for profile in profiles:
        try:
            for reach in (profile / "HaloReach", *sorted(profile.glob("*/HaloReach"))):
                if reach.is_dir():
                    yield reach
                    break
        except OSError:
            continue


def _last_used(reach):
    """When MCC last saved something there."""
    times = []
    for p in (reach, reach / "GameType", reach / "Map", reach.parent / "PlaylistVariants.json"):
        try:
            times.append(p.stat().st_mtime)
        except OSError:
            pass
    return max(times, default=0)


def saved_folder(kind):
    """The user's saved content: LocalLow/MCC/LocalFiles/<xuid>/HaloReach/(GameType|Map). Or None.

    With more than one profile on this PC, the one used last.
    """
    reach = max(_reach_folders(), key=_last_used, default=None)
    return reach / ("GameType" if kind == "gametypes" else "Map") if reach else None


def player_xuid():
    """The user's Xbox ID, from the name of their Local Files folder (LocalFiles/<xuid>), as "0x0009...". Or None."""
    folder = saved_folder("gametypes")
    for p in (folder.parents if folder else []):
        if p.parent.name == "LocalFiles":
            return "0x" + p.name.upper() if re.fullmatch(r"[0-9a-fA-F]{16}", p.name) else None
    return None


def downloaded_folder(kind):
    sub = "GameType" if kind == "gametypes" else "Map"
    return MCC_LOCALLOW / "Temporary" / "UserContent" / "HaloReach" / sub


def vscode_exe():
    """VS Code's Code.exe, or None. REACH_VSCODE_EXE overrides it."""
    if os.environ.get("REACH_VSCODE_EXE"):
        p = Path(os.environ["REACH_VSCODE_EXE"])
        return p if p.is_file() else None
    candidates = []
    command = shutil.which("code.cmd") or shutil.which("code")
    if command:
        candidates.append(Path(command).resolve().parent.parent / "Code.exe")
    for root, sub in (("LOCALAPPDATA", "Programs"), ("ProgramFiles", "")):
        if os.environ.get(root):
            candidates.append(Path(os.environ[root]) / sub / "Microsoft VS Code" / "Code.exe")
    return next((c for c in candidates if c.is_file()), None)


HOT_RELOAD_DIRS = {
    "HaloReach": MCC_LOCALLOW / "Temporary" / "HaloReach" / "HotReload",
    "Halo4": MCC_LOCALLOW / "Temporary" / "Halo4" / "HotReload",
    "Halo2A": MCC_LOCALLOW / "Temporary" / "Halo2A" / "HotReload",
}


def locations(kind):
    """Named folders to look in for 'gametypes' or 'maps'."""
    out = {}
    for name, fn in (("built_in", builtin_folder), ("saved", saved_folder), ("downloaded", downloaded_folder)):
        p = fn(kind)
        if p and p.is_dir():
            out[name] = p
    return out
