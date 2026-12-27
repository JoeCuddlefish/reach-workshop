"""MCC hot reload, ported from Universal Gametype Editor (github.com/Sopitive/UniversalGametypeEditor).

UGE's hot reload is file-based: it converts a game variant .bin into a bare .mglo file and
drops it at %USERPROFILE%/AppData/LocalLow/MCC/Temporary/HaloReach/HotReload/.mglo. The
player then opens the pause menu in a custom game, clicks Load Game Variant, and
presses OK. Nothing here reads or writes the game's memory.

Hot reloading is for offline, EAC-off play only. As UGE checks for Easy Anti-Cheat before
it touches the game, this refuses while MCC is running alongside an Easy Anti-Cheat process.
When MCC isn't running, the file is written (that touches no process) with a reminder to
launch MCC with anti-cheat off: the EasyAntiCheat_EOS service is shared by other games and
can stay running after they close, so on its own it says nothing about MCC.
"""
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import backups, config

# Where the game variant's data starts in a .bin, after the _blf and chdr blocks and the mpvr block's header, SHA-1 and length.
DATA_START = 792
MCC_MAX_BYTES = 0x5000  # MCC doesn't load a bigger .mglo. It's also the size of a .bin's data.
UGE_BYTES = 19222  # what UGE always sends

EAC_PROCESS_NAMES = ("easyanticheat.exe", "easyanticheat_eos.exe")
MCC_PROCESS_NAME = "mcc-win64-shipping.exe"

IN_GAME_STEPS = (
    "In MCC (launched with Easy Anti-Cheat OFF), start or join a custom game that uses this gametype, "
    "open the pause menu, click Load Game Variant, and press OK without changing anything."
)


def bin_to_mglo(data):
    """The game variant's data without its first 4 bits (which kind of variant it is), as MCC reads it from a .mglo.

    MCC says the file "contains bad data" if it needs even one bit more than there is, and a gametype can end in zeros, so they
    don't tell where it ends. UGE's size is used while the data clearly ends before it. Otherwise it's all of it.
    """
    block = data[DATA_START:0x2F0 + int.from_bytes(data[0x2F4:0x2F8], "big")]
    if not 0 < len(block) <= MCC_MAX_BYTES:
        raise ValueError(f"The game variant's data is {len(block)} bytes. MCC takes 1 to {MCC_MAX_BYTES}.")
    out = bytes((a << 4 | b >> 4) & 0xFF for a, b in zip(block, block[1:] + b"\0"))
    return out if any(out[UGE_BYTES - 300:]) else out[:UGE_BYTES]


def _process_names():
    try:
        p = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return None
    names = set()
    for line in p.stdout.splitlines():
        if line.startswith('"'):
            names.add(line.split('","')[0].strip('"').lower())
    return names


def status():
    names = _process_names()
    if names is None:
        return {"process_check": "unavailable"}
    return {
        "mcc_running": MCC_PROCESS_NAME in names,
        "easy_anti_cheat_running": any(n in names for n in EAC_PROCESS_NAMES),
    }


def validate_variant_bin(data):
    if data[:4] != b"_blf" or data[0x2F0:0x2F4] != b"mpvr":
        raise ValueError("Not a Halo: Reach game variant .bin (expected _blf, chdr, mpvr blocks).")


def install(variant_path, game="HaloReach", keep_named_copy=False):
    """Converts the .bin and places it in MCC's hot reload folder. Returns a result dict."""
    variant_path = Path(variant_path)
    st = status()
    if st.get("mcc_running") and st.get("easy_anti_cheat_running"):
        raise RuntimeError(
            "MCC is running with Easy Anti-Cheat. Hot reload is for offline use only: quit MCC, relaunch it with "
            "Easy Anti-Cheat disabled, and try again."
        )
    data = variant_path.read_bytes()
    validate_variant_bin(data)
    mglo = bin_to_mglo(data)

    folder = config.HOT_RELOAD_DIRS[game]
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ".mglo"
    backup = None
    if target.exists():
        backup = backups.backup_files("hot_reload", [target])
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".mglo-", suffix=".tmp")
    with os.fdopen(fd, "wb") as f:
        f.write(mglo)
    for attempt in range(10):  # MCC may briefly hold the file open, as UGE also allows for
        try:
            os.replace(tmp, target)
            break
        except PermissionError:
            time.sleep(0.1)
    else:
        os.unlink(tmp)
        raise RuntimeError(f"Couldn't replace {target}; is it open in another program?")
    named = None
    if keep_named_copy:
        named = folder / (variant_path.stem + ".mglo")
        shutil.copyfile(target, named)
    return {
        "hot_reload_file": str(target),
        "named_copy": str(named) if named else None,
        "bytes": len(mglo),
        "previous_file_backup": backup,
        "mcc_running": st.get("mcc_running"),
        "next_step_in_game": IN_GAME_STEPS if st.get("mcc_running") else
            "MCC isn't running yet. " + IN_GAME_STEPS,
    }
