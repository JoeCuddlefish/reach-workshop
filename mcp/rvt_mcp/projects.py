"""Project files (*.reach.json): they tie a script and its settings to the gametype it builds into.

The VS Code extension shows each one under Projects. The format is the extension's (vscode/reach-workshop/lib/project.js).
"""
import json
import os
import re
import subprocess
from pathlib import Path

from . import config

PROJECT_SUFFIX = ".reach.json"
SETTINGS_SUFFIX = ".reach-settings.json"


def safe_name(name):
    """A project name that works as a file name (empty if nothing usable is left)."""
    return re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", str(name))).strip().rstrip(". ")


def portable(folder, path):
    """How a project file stores a path: relative when it's inside the project's folder, else absolute."""
    try:
        return Path(path).resolve().relative_to(Path(folder).resolve()).as_posix()
    except ValueError:
        return Path(path).resolve().as_posix()


def write(file, name, variant, script, settings, output, inline_ifs=None):
    folder = Path(file).parent
    data = {"name": name, "variant": portable(folder, variant), "script": portable(folder, script),
            "settings": portable(folder, settings), "output": portable(folder, output)}
    if inline_ifs is not None:
        data["inline_ifs"] = bool(inline_ifs)
    Path(file).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def add_to_vscode(folder):
    """Adds a folder to the VS Code window used last, as `code --add` does. Returns what happened."""
    by_hand = f"In VS Code: File > Add Folder to Workspace..., then pick {folder}"
    exe = config.vscode_exe()
    if not exe:
        return {"added": False, "reason": "VS Code wasn't found on this PC.", "by_hand": by_hand}
    # Code.exe itself, not code.cmd: a batch file would misread folder names with characters such as & or %.
    env = {k: v for k, v in os.environ.items() if k != "ELECTRON_RUN_AS_NODE"}
    try:
        subprocess.Popen([str(exe), "--add", str(folder)], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, close_fds=True)
    except OSError as e:
        return {"added": False, "reason": f"VS Code didn't start: {e}", "by_hand": by_hand}
    return {"added": True, "note": "Sent to the VS Code window used last. If the folder isn't there: " + by_hand}
