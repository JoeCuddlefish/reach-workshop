"""Checks what Reach Workshop needs on this PC, gets what's missing, and updates Reach Workshop itself.

  setup.cmd            check, then ask before downloading or installing anything
  setup.cmd --check    only check; changes nothing
  setup.cmd --yes      don't ask

Downloads go inside this folder: ReachVariantTool (build/rvt), Halo Map Studio and the script reference for AI (rvt-ai-docs).
Programs are pinned to a version and checked against its SHA-256 before they're unpacked.

Updates come from the newest release on GitHub. Only files in the release are replaced, and the old ones are backed up first.
A Git copy is left alone.
"""
import argparse
import hashlib
import json
import os
import re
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


RELEASES = "https://api.github.com/repos/JoeCuddlefish/reach-workshop/releases?per_page=20"
RELEASE_ZIP = "https://github.com/JoeCuddlefish/reach-workshop/archive/refs/tags/{tag}.zip"
UPDATED_FROM = "REACH_SETUP_UPDATED_FROM"  # set for the new version's setup, when the old one starts it after an update
ERRORS = (OSError, RuntimeError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile)


def version_in(text):
    """(1, 2, 3) from "v1.2.3-beta.1" or __version__ = "1.2.3"; None if there isn't one."""
    m = re.search(r"(\d+)\.(\d+)\.(\d+)", text)
    return tuple(map(int, m.groups())) if m else None


def dotted(version):
    return ".".join(map(str, version))


def newest_release():
    """(version, tag) of the newest release. Betas count: the /latest address would leave them out."""
    with urllib.request.urlopen(RELEASES, timeout=10) as r:
        releases = json.load(r)
    found = [(version_in(x["tag_name"]), x["tag_name"]) for x in releases if not x.get("draft") and version_in(x["tag_name"])]
    if not found:
        raise RuntimeError("no releases found")
    return max(found, key=lambda f: f[0])


def replace_files(new, root):
    """Copies every file in `new` over `root`, all or nothing. Returns (how many changed, backup id or None)."""
    from rvt_mcp import backups
    changed = []
    for f in sorted(p for p in new.rglob("*") if p.is_file()):
        target = root / f.relative_to(new)
        data, old = f.read_bytes(), target.read_bytes() if target.is_file() else None
        if data != old:
            changed.append((target, data, old))
    replaced = [t for t, _, old in changed if old is not None]
    backup = backups.backup_files("update", replaced) if replaced else None
    done = []
    try:
        for target, data, old in changed:
            target.parent.mkdir(parents=True, exist_ok=True)
            done.append((target, old))
            target.write_bytes(data)
    except OSError:
        for target, old in done:
            try:
                if old is None:
                    target.unlink(missing_ok=True)
                else:
                    target.write_bytes(old)
            except OSError as e:
                print(f"\n  Couldn't put back {target}: {e}. It's in backup {backup}.")
        raise
    return len(changed), backup


def update(version, tag):
    """Replaces this folder's Reach Workshop files with a release's."""
    with tempfile.TemporaryDirectory(prefix="reach-update-") as tmp:
        fetch((RELEASE_ZIP.format(tag=tag), None), Path(tmp) / "new", "setup.cmd")
        new = Path(tmp) / "new"
        init = new / "mcp/rvt_mcp/__init__.py"
        if not (new / "tools/setup.py").is_file() or not init.is_file() or version_in(init.read_text(encoding="utf-8")) != version:
            raise RuntimeError(f"the download isn't a complete Reach Workshop {dotted(version)}, so it wasn't used")
        return replace_files(new, ROOT)


def offer_update(a):
    """Shows whether there's a newer version, and updates if wanted. Returns the new setup's exit code, or None if not updated."""
    from rvt_mcp import __version__
    if os.environ.get(UPDATED_FROM):
        show(True, "Reach Workshop", f"updated from {os.environ[UPDATED_FROM]} to {__version__}")
        return None
    try:
        version, tag = newest_release()
    except (*ERRORS, KeyError, TypeError) as e:
        show(True, "Reach Workshop", f"{__version__} (couldn't check for a newer version: {e})")
        return None
    if version <= version_in(__version__):
        show(True, "Reach Workshop", f"{__version__}, the newest version")
        return None
    if (ROOT / ".git").exists():
        show(True, "Reach Workshop", f"{__version__}. {dotted(version)} is out: this is a Git copy, so get it with  git pull")
        return None
    show(False, "Reach Workshop", f"{__version__}. {dotted(version)} is out")
    if a.check or not (a.yes or ask(f"\nUpdate to {dotted(version)} now, with anything else it needs? Your own files stay.")):
        return None
    print("  Updating...", end=" ", flush=True)
    try:
        count, backup = update(version, tag)
    except ERRORS as e:
        print(f"didn't work, so this is still {__version__}: {e}\n")
        return None
    print(f"done: {count} files" + (f". The old ones are in backup {backup}" if backup else ""), flush=True)
    # The new version's own setup does the rest: it knows what that version needs.
    return subprocess.run([sys.executable, str(ROOT / "tools/setup.py"), "--yes"], env={**os.environ, UPDATED_FROM: __version__}).returncode


def ask(question):
    try:
        return input(f"{question} [Y/n] ").strip().lower() in ("", "y", "yes")
    except EOFError:
        return False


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
        found = min(out.rglob(holds), key=lambda p: len(p.parts), default=None)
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


def offer_claude(server):
    """Claude Code finds the tools by itself in this folder. This is for every other folder. Returns whether it's connected there."""
    claude = shutil.which("claude")
    if not claude:
        return False
    run = lambda *args: subprocess.run([claude, "mcp", *args], cwd=tempfile.gettempdir(), capture_output=True, text=True, timeout=60,
                                       stdin=subprocess.DEVNULL)
    try:
        if run("get", "rvt").returncode == 0:
            return True
        if not ask("\nUse the tools in Claude Code in every folder, not only this one?"):
            return False
        done = run("add", "--scope", "user", "rvt", "--", "python", str(server))
        print("  Connected. Start a new chat to use them." if done.returncode == 0 else f"  That didn't work: {(done.stderr or done.stdout).strip()[:300]}")
        return done.returncode == 0
    except ERRORS as e:
        print(f"  Couldn't ask Claude Code: {e}")
        return False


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
    updated = offer_update(a)
    if updated is not None:
        return updated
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
        go = a.yes or ask(f"\nGet these now: {names}?")
        for name, problem, fix, needed in list(missing) if go else ():
            print(f"  {name}...", end=" ", flush=True)
            try:
                fix()
                left = problem()
            except ERRORS as e:
                left = str(e)
            print(left or "done")
            if not left:
                missing = [m for m in missing if m[0] != name]

    updated_from = os.environ.get(UPDATED_FROM)
    if updated_from and not any(m[0] == "Script reference" for m in missing) and not (ROOT / "rvt-ai-docs/.git").exists():
        print("  Newest script reference...", end=" ", flush=True)
        try:
            fetch(DOCS, ROOT / "rvt-ai-docs", "llms.txt")
            print("done")
        except ERRORS as e:
            print(f"kept the copy you have: {e}")

    ready = mcc and not any(needed for *_, needed in missing)
    print("\nReady." if ready else "\nNot ready yet: see the lines without [ok] above.")
    if ready and updated_from:
        print("\nUpdated. Reload VS Code if it's open, and start a new AI chat so it sees the changes.")
    elif ready:
        server = ROOT / "mcp" / "rvt_mcp_server.py"
        everywhere = not a.check and not a.yes and offer_claude(server)
        print(f"""
Use it with AI
  Claude Code: {"open any folder and say what you want." if everywhere else "open this folder and say what you want."}
  Other apps:  add an MCP server that runs  python "{server}"
Use it in VS Code
  Open this folder, then click the Reach icon on the left.

More: README.md""")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
