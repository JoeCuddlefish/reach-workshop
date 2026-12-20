"""Checks what Reach Workshop needs on this PC, and gets what's missing.

  setup.cmd            check, then ask once before downloading or installing anything
  setup.cmd --check    only check; changes nothing
  setup.cmd --yes      don't ask

Downloads go inside this folder: ReachVariantTool (build/rvt), Halo Map Studio and the script reference for AI (rvt-ai-docs).
Programs are pinned to a version and checked against its SHA-256 before they're unpacked.
"""
import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "mcp"))

RVT = ("https://github.com/JoeCuddlefish/ReachVariantEditor/releases/download/v2.3.4-hotreload.2/ReachVariantTool-v2.3.4-hotreload.2.zip",
       "aee99eee3e031d8106eaedc0319c2163fbda91d4429d66f6227ee045b80e7ce6")
STUDIO = ("https://github.com/Sopitive/HaloMapStudio/releases/download/v1.8.0/HaloMapStudio-1.8.0-windows-x64.zip",
          "5bc2a6e54b38f5523394dfc7d58198cfd38d61ea7c98bb9d02bf82609deb9b68")
DOCS = ("https://github.com/JoeCuddlefish/rvt-ai-docs/archive/refs/heads/main.zip", None)  # text only, always the newest
EXTENSION = "joecuddlefish.reach-workshop"
RUNTIME = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


def fetch(source, target, holds):
    """Downloads a zip, checks it, and puts the folder that has `holds` in it at `target`."""
    url, sha = source
    with tempfile.TemporaryDirectory(prefix="reach-setup-") as tmp:
        archive, out = Path(tmp) / "download.zip", Path(tmp) / "out"
        with urllib.request.urlopen(url, timeout=60) as r, archive.open("wb") as f:
            shutil.copyfileobj(r, f)
        if sha and hashlib.sha256(archive.read_bytes()).hexdigest() != sha:
            raise RuntimeError(f"{url} isn't the expected file (its checksum is different), so it wasn't used.")
        with zipfile.ZipFile(archive) as z:
            z.extractall(out)
        found = next(out.rglob(holds), None)
        if not found:
            raise RuntimeError(f"{holds} isn't in {url}.")
        shutil.copytree(found.parent, target, dirs_exist_ok=True)


def rvt_problem():
    from rvt_mcp import config, rvt
    if not config.RVT_EXE.is_file():
        return "not downloaded yet"
    code = subprocess.run([str(config.RVT_EXE), "--help"], capture_output=True, env=rvt._env(), timeout=60).returncode
    return None if code == 0 else f"it's there but doesn't start (code {code}). Install the Microsoft Visual C++ runtime: {RUNTIME}"


def studio_problem():
    from rvt_mcp import mapstudio
    try:
        mapstudio.find_exe()
    except mapstudio.StudioError:
        return "not downloaded yet"


def code_command():
    return shutil.which("code.cmd") or shutil.which("code")


def extension_problem():
    import json
    want = json.loads((ROOT / "vscode/reach-workshop/package.json").read_text(encoding="utf-8"))["version"]
    out = subprocess.run([code_command(), "--list-extensions", "--show-versions"], capture_output=True, text=True, timeout=120).stdout
    have = next((line.split("@")[1].strip() for line in out.splitlines() if line.lower().startswith(EXTENSION + "@")), None)
    return None if have == want else f"version {have} is installed, this is {want}" if have else "not installed yet"


def install_extension():
    with tempfile.TemporaryDirectory(prefix="reach-setup-") as tmp:
        subprocess.run([sys.executable, str(ROOT / "vscode/reach-workshop/scripts/package.py"), tmp], check=True, capture_output=True)
        subprocess.run([code_command(), "--install-extension", str(next(Path(tmp).glob("*.vsix"))), "--force"], check=True, capture_output=True)


def parts():
    """(name, what it's for, problem or None, how to fix it or None, needed)"""
    from rvt_mcp import config
    yield ("ReachVariantTool", "reads, edits and compiles gametypes", rvt_problem,
           lambda: fetch(RVT, config.RVT_EXE.parent, "ReachVariantTool.exe"), True)
    yield ("Halo Map Studio", "object names, ground height and pictures for maps", studio_problem,
           lambda: fetch(STUDIO, ROOT / "Halo Map Studio", "hms-app.exe"), False)
    yield ("Script reference", "what AI looks up to write scripts", lambda: None if (ROOT / "rvt-ai-docs/llms.txt").is_file() else "not downloaded yet",
           lambda: fetch(DOCS, ROOT / "rvt-ai-docs", "llms.txt"), False)
    if code_command():
        yield ("VS Code extension", "the Reach sidebar and editors", extension_problem, install_extension, False)


def show(ok, name, detail):
    print(f"  [{'ok' if ok else '  '}] {name}: {detail}")


def main():
    ap = argparse.ArgumentParser(description="Checks what Reach Workshop needs, and gets what's missing.")
    ap.add_argument("--check", action="store_true", help="only check; change nothing")
    ap.add_argument("--yes", action="store_true", help="download and install without asking")
    a = ap.parse_args()
    if sys.version_info < (3, 10):
        raise SystemExit("Reach Workshop needs Python 3.10 or newer: https://www.python.org/downloads/")

    from rvt_mcp import config
    print("\nReach Workshop setup\n")
    show(True, "Python", ".".join(map(str, sys.version_info[:3])))
    mcc = config.mcc_install()
    show(mcc, "Halo: MCC", mcc or "not found. Install it with Halo: Reach, or set MCC_INSTALL to its folder")
    saved = config.saved_folder("gametypes")
    show(saved, "Your saved gametypes", "found" if saved else "not found. Save any gametype in Halo: Reach once, and MCC makes the folder")

    missing = []
    for name, purpose, problem, fix, needed in parts():
        p = problem()
        show(not p, name, f"ready ({purpose})" if not p else f"{p} ({purpose}{'' if needed else '; optional'})")
        if p:
            missing.append((name, problem, fix, needed))
    if not code_command():
        show(False, "VS Code", "not found (optional: https://code.visualstudio.com, then run setup again for the Reach sidebar)")

    if missing and not a.check:
        names = ", ".join(m[0] for m in missing)
        try:
            go = a.yes or input(f"\nGet these now: {names}? [Y/n] ").strip().lower() in ("", "y", "yes")
        except EOFError:
            go = False
        for name, problem, fix, needed in list(missing) if go else ():
            print(f"  {name}...", end=" ", flush=True)
            try:
                fix()
                left = problem()
            except (OSError, RuntimeError, subprocess.SubprocessError, zipfile.BadZipFile) as e:
                left = str(e)
            print(left or "done")
            if not left:
                missing = [m for m in missing if m[0] != name]

    ready = mcc and not any(needed for *_, needed in missing)
    print("\nReady." if ready else "\nNot ready yet: see the lines without [ok] above.")
    if ready:
        server = ROOT / "mcp" / "rvt_mcp_server.py"
        print(f"""
Use it with AI
  Claude Code, in this folder: it finds the tools by itself.
  Claude Code, everywhere:     claude mcp add --scope user rvt -- python "{server}"
  Other AI apps:               add an MCP server that runs  python "{server}"
Use it in VS Code
  Open this folder, then click the Reach icon on the left.

More: README.md""")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
