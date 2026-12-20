"""MCC hot reload, ported from Universal Gametype Editor (github.com/Sopitive/UniversalGametypeEditor).

UGE's hot reload is file-based: it converts a game variant .bin into a bare .mglo file and
drops it at %USERPROFILE%/AppData/LocalLow/MCC/Temporary/HaloReach/HotReload/.mglo. The
player then opens the pause menu in a custom game, clicks the hot reload button, and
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

# Length of UGE's `header` constant (MainWindow.xaml.cs): the _blf and chdr blocks, the mpvr
# block header, SHA-1 and length fields, and the first byte of the mpvr bitstream.
UGE_HEADER_LENGTH = 793

EAC_PROCESS_NAMES = ("easyanticheat.exe", "easyanticheat_eos.exe")
MCC_PROCESS_NAME = "mcc-win64-shipping.exe"

IN_GAME_STEPS = (
    "In MCC (launched with Easy Anti-Cheat OFF), start or join a custom game that uses this gametype, "
    "open the pause menu, click the Hot Reload button, and press OK without changing anything."
)


def bin_to_mglo(data):
    """UGE's ConvertToMglo: strip the header, trim, and shift the bitstream right by 4 bits.

    Byte for byte the same as UGE, except that UGE's fixed trim (19222 bytes for a file of the usual
    size) would cut off the end of a game variant whose data is longer than that; this keeps it.
    """
    length = len(data) - UGE_HEADER_LENGTH - 1
    if len(data) > 10000:
        length -= 1273
    if length <= 0:
        raise ValueError("File is too small to be a game variant.")
    block_end = 0x2F0 + int.from_bytes(data[0x2F4:0x2F8], "big")
    last = len(data[:block_end].rstrip(b"\0")) - 1  # last byte of data in the mpvr block
    needed = last - UGE_HEADER_LENGTH + 2            # +1 for the nibble the shift carries into the next byte
    length = max(length, min(needed, block_end - UGE_HEADER_LENGTH))
    out = bytearray(data[UGE_HEADER_LENGTH:UGE_HEADER_LENGTH + length])
    previous_upper = 0
    for i in range(len(out)):
        current_lower = (out[i] << 4) & 0xFF
        out[i] = ((out[i] >> 4) | previous_upper) & 0xFF
        previous_upper = current_lower
    return bytes(out)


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
