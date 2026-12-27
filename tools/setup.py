"""Checks what Reach Workshop needs on this PC, gets what's missing, and updates Reach Workshop itself.

  setup.cmd            check, then ask before downloading or installing anything
  setup.cmd --check    only check; changes nothing
  setup.cmd --yes      don't ask

Downloads go inside this folder: Python (build/python), ReachVariantTool (build/rvt), Halo Map Studio and the script reference for AI (rvt-ai-docs).
Programs are pinned to a version and checked against its SHA-256 before they're unpacked.

Updates come from the newest release on GitHub. Only files in the release are replaced, and the old ones are backed up first.
A Git copy is left alone.

The first versions couldn't update themselves, so some people have an old copy in another folder that VS Code or an AI app still
uses. Setup switches those to this copy, and brings the old backups over. It never deletes the old folder.
"""
import argparse
import functools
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

PYTHON = ("https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip",
          "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38")  # setup.cmd gets the same one on a PC without Python
RVT = ("https://github.com/JoeCuddlefish/ReachVariantEditor/releases/download/v2.3.4-hotreload.2/ReachVariantTool-v2.3.4-hotreload.2.zip",
       "aee99eee3e031d8106eaedc0319c2163fbda91d4429d66f6227ee045b80e7ce6")
STUDIO = ("https://github.com/Sopitive/HaloMapStudio/releases/download/v1.8.0/HaloMapStudio-1.8.0-windows-x64.zip",
          "5bc2a6e54b38f5523394dfc7d58198cfd38d61ea7c98bb9d02bf82609deb9b68")
DOCS = ("https://github.com/JoeCuddlefish/rvt-ai-docs/archive/refs/heads/main.zip", None)  # text only, always the newest
EXTENSION = "joecuddlefish.reach-workshop"
RUNTIME = "https://aka.ms/vs/17/release/vc_redist.x64.exe"


RELEASES = "https://api.github.com/repos/JoeCuddlefish/reach-workshop/releases?per_page=20"
RELEASE_ZIP = "https://github.com/JoeCuddlefish/reach-workshop/archive/refs/tags/{tag}.zip"
WORKSPACE = ROOT / "Reach Workshop.code-workspace"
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


def python_problem():
    from rvt_mcp import config
    try:
        subprocess.run([str(config.PYTHON), "-c", ""], capture_output=True, check=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return "not downloaded yet"


def server_command():
    """What starts the tools server, for an AI app's settings."""
    from rvt_mcp import config
    return [str(config.PYTHON) if config.PYTHON.is_file() else "python", str(ROOT / "mcp" / "rvt_mcp_server.py")]


def rvt_problem():
    from rvt_mcp import config, rvt
    if not config.RVT_EXE.is_file():
        return "Reach Workshop's own version isn't downloaded yet; one you installed yourself stays as it is"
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


def make_workspace():
    """A file that opens this folder in VS Code. VS Code keeps every folder people add in it, so it's only made if it isn't there."""
    if not WORKSPACE.exists():
        WORKSPACE.write_text('{\n\t"folders": [\n\t\t{\n\t\t\t"path": "."\n\t\t}\n\t]\n}\n', encoding="utf-8")


def note_folder():
    """Tells the VS Code extension where this folder is."""
    from rvt_mcp import config
    config.FOLDER_NOTE.parent.mkdir(parents=True, exist_ok=True)
    config.FOLDER_NOTE.write_text(str(ROOT), encoding="utf-8")


def parts():
    """(name, what it's for, problem or None, how to fix it or None, needed)"""
    from rvt_mcp import config
    yield ("Python", "Reach Workshop's own, so you don't have to install it", python_problem, lambda: fetch(PYTHON, ROOT / "build/python", "python.exe"), True)
    yield ("ReachVariantTool", "reads, edits and compiles gametypes", rvt_problem,
           lambda: fetch(RVT, config.RVT_EXE.parent, "ReachVariantTool.exe"), True)
    if code_command():
        yield ("VS Code extension", "the Reach sidebar and editors", extension_problem, install_extension, False)
    yield ("Halo Map Studio", "object names, ground height and pictures for maps", studio_problem,
           lambda: fetch(STUDIO, ROOT / "Halo Map Studio", "hms-app.exe"), False)
    yield ("Script reference", "what AI looks up to write scripts", lambda: None if (ROOT / "rvt-ai-docs/llms.txt").is_file() else "not downloaded yet",
           lambda: fetch(DOCS, ROOT / "rvt-ai-docs", "llms.txt"), False)


def claude(*args):
    """Runs a  claude mcp  command, away from this folder so only what counts everywhere is seen. None if Claude Code isn't there."""
    exe = shutil.which("claude")
    return exe and subprocess.run([exe, "mcp", *args], cwd=tempfile.gettempdir(), capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=60, stdin=subprocess.DEVNULL)


@functools.lru_cache(maxsize=None)
def claude_has():
    """What Claude Code says about its rvt server; "" if it has none."""
    try:
        found = claude("get", "rvt")
    except ERRORS:
        return ""
    return found.stdout if found and found.returncode == 0 else ""


# --- old copies ---------------------------------------------------------------------------------

# What a Reach Workshop folder has in it by itself. Anything else in an old one is the user's.
OWN = {".claude", ".gitattributes", ".gitignore", ".mcp.json", ".vscode", "agents.md", "claude.md", "features.md", "license.md", "readme.md",
       "third-party.md", "docs", "mcp", "rvt-cmake", "setup.cmd", "tools", "vscode", "build", "deps", "halo map studio", "rvt-ai-docs", "backups"}
STRING = r'"((?:[^"\\\n]|\\.)*)"'
TOOLS_FOLDER = re.compile(r'("reachWorkshop\.toolsFolder"\s*:\s*)' + STRING)
SERVER = re.compile(r"(.+)[\\/]mcp[\\/]rvt_mcp_server\.py")


def app_settings():
    """The files where apps keep which copy they use."""
    roaming = Path(os.environ.get("APPDATA") or Path.home() / "AppData/Roaming")
    files = [("VS Code", roaming / "Code/User/settings.json"), ("VS Code", roaming / "Code/User/mcp.json"),
             ("Claude Desktop", roaming / "Claude/claude_desktop_config.json"), ("Cursor", Path.home() / ".cursor/mcp.json")]
    return [(app, f) for app, f in files if f.is_file()]


def outdated(folder):
    """Whether a folder is an older copy than this one, or not there anymore."""
    folder = Path(folder)
    if not folder.is_absolute() or folder.resolve() == ROOT or (folder / ".git").exists():
        return False
    if not folder.exists():
        return folder.drive == "" or Path(folder.anchor).exists()  # not if its drive is only unplugged
    from rvt_mcp import __version__
    try:
        theirs = version_in((folder / "mcp/rvt_mcp/__init__.py").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return False
    return bool(theirs) and theirs < version_in(__version__)


def switched(text):
    """(a settings file's text with old copies replaced by this one, the old folders). Everything else stays as it was."""
    old = []

    def tools_folder(m):
        folder = json.loads(f'"{m[2]}"')
        if not folder or not outdated(folder):
            return m[0]
        old.append(folder)
        return m[1] + json.dumps(str(ROOT), ensure_ascii=False)

    def server(m):
        try:
            found = SERVER.fullmatch(json.loads(m[0]))
        except ValueError:
            return m[0]
        if not found or not outdated(found[1]):
            return m[0]
        old.append(found[1])
        return json.dumps(str(ROOT / "mcp" / "rvt_mcp_server.py"), ensure_ascii=False)

    return re.sub(STRING, server, TOOLS_FOLDER.sub(tools_folder, text)), old


def old_copies():
    """(where an old copy is used: [(app, file or None, folder)], every old folder that's still there)"""
    used = []
    for app, file in app_settings():
        try:
            used += [(app, file, Path(f)) for f in switched(file.read_bytes().decode("utf-8"))[1]]
        except (OSError, ValueError):
            pass
    at = re.search(r"^\s*Args:\s*(.+)$", claude_has(), re.M)
    found = at and SERVER.fullmatch(at[1].strip().strip('"'))
    if found and "User config" in claude_has() and outdated(found[1]):
        used.append(("Claude Code", None, Path(found[1])))
    try:
        near = [f for f in ROOT.parent.iterdir() if (f / "mcp/rvt_mcp/__init__.py").is_file()]
    except OSError:
        near = []
    folders = {str(f.resolve()).lower(): f.resolve() for f in [*(f for *_, f in used), *near] if f.exists() and outdated(f)}
    return used, sorted(folders.values())


def bring_backups(old):
    """Copies an old copy's backups here, so they're still in the list. Returns how many."""
    from rvt_mcp import backups, config
    count = 0
    for d in sorted((old / "backups").glob("*")) + sorted((old / "backups" / backups.LAST_BUILDS).glob("*")):
        target = config.BACKUP_DIR / d.relative_to(old / "backups")
        if (d / "manifest.json").is_file() and not target.exists():
            shutil.copytree(d, target)
            count += d.parent.name != backups.LAST_BUILDS
    return count


def switch(app, file):
    """Makes an app use this copy."""
    from rvt_mcp import backups
    if file:
        new, old = switched(file.read_bytes().decode("utf-8"))
        if old:
            backups.backup_files("switch_copy", [file])
            file.write_bytes(new.encode("utf-8"))
        return
    for args in (("remove", "--scope", "user", "rvt"), ("add", "--scope", "user", "rvt", "--", *server_command())):
        done = claude(*args)
        if done.returncode:
            raise RuntimeError((done.stderr or done.stdout).strip()[:300])
    claude_has.cache_clear()


def clean_up(a):
    """Finds old copies in other folders, switches apps from them to this one, and says what can be deleted."""
    used, folders = old_copies()
    new = {(app, file): None for app, file, _ in used}
    apps = " and ".join(dict.fromkeys(app for app, _ in new))
    here = [f for f in folders if f in ROOT.parents]
    if here:
        show(False, "Old copy", f"this folder is inside your old one, {here[0]}. Move it out, then run setup again to finish switching")
        return
    if not used and not folders:
        return
    for f in folders:
        show(False, "Old copy", str(f))
    if apps:
        show(False, "Still using an old copy", apps)
    if a.check:
        return
    if apps and (a.yes or ask(f"\nSwitch {apps} to this copy?")):
        for app, file in new:
            try:
                switch(app, file)
            except (*ERRORS, AttributeError) as e:
                print(f"  Couldn't switch {app}: {e}")
        if old_copies()[0]:
            return
        print(f"  {apps}: now on this copy.")
    elif apps:
        return
    for f in folders:
        try:
            count = bring_backups(f)
        except OSError as e:
            print(f"  Couldn't copy the backups from {f}, so keep that folder: {e}")
            continue
        yours = sorted(p.name for p in f.iterdir() if p.name.lower() not in OWN and not (p.is_dir() and not any(p.iterdir())))
        print(f"  {f}")
        print(f"    VS Code and your AI apps don't use it anymore{f'. Its {count} backups are copied here' if count else ''}. "
              + (f"Before you delete it, move out what's yours: {', '.join(yours[:6])}{', …' if len(yours) > 6 else ''}" if yours else "You can delete it."))


def pc_python():
    """Whether Claude Code starts this copy with the PC's Python, as setup had it do before Reach Workshop had its own."""
    from rvt_mcp import config
    said = dict(re.findall(r"^\s*(\w+): *(.*?)\s*$", claude_has(), re.M))
    return (config.PYTHON.is_file() and said.get("Command") == "python" and "User config" in said.get("Scope", "")
            and Path(said.get("Args", "").strip('"')) == ROOT / "mcp" / "rvt_mcp_server.py"
            and "=" not in claude_has())  # with environment variables of their own, it's left alone


def offer_claude():
    """Claude Code finds the tools by itself in this folder. This is for every other folder. Returns whether it's connected there."""
    if not shutil.which("claude"):
        return False
    try:
        if claude_has():
            return True
        if not ask("\nUse the tools in Claude Code in every folder, not only this one?"):
            return False
        done = claude("add", "--scope", "user", "rvt", "--", *server_command())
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

    if not a.check:
        try:
            note_folder()
        except OSError as e:
            print(f"  Couldn't tell VS Code where this folder is, so choose it there if it asks: {e}")
    ready = mcc and not any(needed for *_, needed in missing)
    if ready:  # not before this copy works
        clean_up(a)
        if not a.check and pc_python():
            try:
                switch("Claude Code", None)
                print("  Claude Code now uses Reach Workshop's own Python.")
            except ERRORS as e:
                print(f"  Couldn't switch Claude Code to Reach Workshop's own Python: {e}")
        if code_command() and not a.check:
            try:
                make_workspace()
            except OSError as e:
                print(f"  Couldn't make {WORKSPACE.name}, so open this folder in VS Code instead: {e}")
    print("\nReady." if ready else "\nNot ready yet: see the lines without [ok] above.")
    if ready and updated_from:
        print("\nUpdated. Reload VS Code if it's open, and start a new AI chat so it sees the changes.")
        if WORKSPACE.exists():
            print(f'To open it later, double-click "{WORKSPACE.stem}" (with the VS Code icon) in this folder.')
    elif ready:
        everywhere = not a.check and not a.yes and offer_claude()
        command, server = server_command()
        print(f"""
Use it in VS Code
  Open this folder{f', or double-click "{WORKSPACE.stem}" in it (with the VS Code icon)' if WORKSPACE.exists() else ""}. Then click the Reach icon on the left.
Use it with AI
  Claude Code: {"open any folder and say what you want." if everywhere else "open this folder and say what you want."}
  Other apps:  add an MCP server that runs  "{command}" "{server}"

More: README.md""")
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())
