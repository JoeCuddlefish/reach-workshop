"""Tests how setup.cmd updates Reach Workshop and cleans up after old copies, in a temp folder. Needs no internet, and installs nothing.

  python tools/tests/test_setup.py

The copies' setup is pointed at a release made here. VS Code is left out of PATH, and MCC is a stand-in.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
failures = []


def check(ok, what, detail=""):
    print(("  ok   " if ok else "  FAIL ") + what + ("" if ok else f"\n{detail}"))
    if not ok:
        failures.append(what)


def edit(file, pattern, new):
    text, n = re.subn(pattern, lambda m: new, file.read_text(encoding="utf-8"), count=1, flags=re.M)
    assert n == 1, (file, pattern)
    file.write_text(text, encoding="utf-8")


tmp = Path(tempfile.mkdtemp(prefix="reach setup & test-"))
listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO, capture_output=True, check=True).stdout
tracked = [f for f in listed.decode("utf-8").split("\0") if f and (REPO / f).is_file()]


def make_copy(folder, version):
    for f in tracked:
        (folder / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / f, folder / f)
    edit(folder / "mcp/rvt_mcp/__init__.py", r'^__version__ = .*$', f'__version__ = "{version}"')
    setup = folder / "tools/setup.py"
    edit(setup, r"^RELEASES = .*$", f"RELEASES = {(tmp / 'releases.json').as_uri()!r}")
    edit(setup, r"^RELEASE_ZIP = .*$", f"RELEASE_ZIP = {tmp.as_uri() + '/{tag}.zip'!r}")
    edit(setup, r"^DOCS = .*$", f"DOCS = ({(tmp / 'docs.zip').as_uri()!r}, None)")


def make_zip(file, folder, top, skip=()):
    with zipfile.ZipFile(file, "w") as z:
        for f in folder.rglob("*"):
            if f.is_file() and f.relative_to(folder).as_posix() not in skip:
                z.write(f, f"{top}/{f.relative_to(folder).as_posix()}")


def releases(*tags, drafts=()):
    (tmp / "releases.json").write_text(json.dumps([{"tag_name": t, "draft": t in drafts} for t in tags]), encoding="utf-8")


def installed(name="old"):
    """A 1.9.0 folder as someone would have it, with their own files in it."""
    home = tmp / name
    make_copy(home, "1.9.0")
    (home / "rvt-ai-docs").mkdir()
    (home / "rvt-ai-docs/llms.txt").write_text("old docs", encoding="utf-8")
    (home / "workspace").mkdir()
    (home / "workspace/Mine.bin").write_bytes(b"mine")
    (home / "My script.lua").write_text("-- mine", encoding="utf-8")
    (home / "README.md").write_text("my own edit", encoding="utf-8")
    return home


env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("RVT_", "REACH_")) and k.upper() not in ("PATH", "PYTHONPATH")}
(tmp / "mcc/haloreach").mkdir(parents=True)
(tmp / "studio").mkdir()
(tmp / "studio/hms-app.exe").write_bytes(b"")
# Stands in for ReachVariantTool: any program that accepts --help.
shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32/curl.exe", tmp / "tool.exe")
env.update(PATH=os.pathsep.join([str(Path(sys.executable).parent), str(Path(os.environ["SystemRoot"]) / "System32")]),
           APPDATA=str(tmp / "roaming"), USERPROFILE=str(tmp / "profile"), MCC_INSTALL=str(tmp / "mcc"), RVT_EXE=str(tmp / "tool.exe"), REACH_HALO_MAP_STUDIO=str(tmp / "studio"), PYTHONIOENCODING="utf-8")


def run(home, *args, keys=""):
    p = subprocess.run(f'cmd /d /s /c ""{home / "setup.cmd"}" {" ".join(args)}"', input=keys, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env, timeout=120)
    return p.returncode, p.stdout + p.stderr


def version(home):
    return re.search(r'"(.*)"', (home / "mcp/rvt_mcp/__init__.py").read_text(encoding="utf-8").split("__version__")[1]).group(1)


def contents(home):
    return {f.relative_to(home).as_posix(): f.read_bytes() for f in home.rglob("*") if f.is_file()}


try:
    new = tmp / "new"
    make_copy(new, "1.10.0")
    (new / "tools/added.txt").write_text("new file", encoding="utf-8")
    # A different length, with lines that would show up if Windows read on in the new file.
    cmd = new / "setup.cmd"
    cmd.write_bytes(cmd.read_bytes().replace(b"@echo off\r\n", b"@echo off\r\n" + b"rem padding\r\n" * 20) + b"echo READ THE NEW FILE\r\n" * 80)
    make_zip(tmp / "v1.10.0-beta.1.zip", new, "reach-workshop-1.10.0-beta.1")
    docs = tmp / "docs"
    docs.mkdir()
    (docs / "llms.txt").write_text("new docs", encoding="utf-8")
    make_zip(tmp / "docs.zip", docs, "rvt-ai-docs-main")
    releases("v1.9.0", "v1.10.0-beta.1", "v2.0.0", drafts=["v2.0.0"])

    print("[asking]")
    home = installed()
    before = contents(home)
    code, out = run(home, "--check")
    check("1.10.0 is out" in out and contents(home) == before, "--check says there's a newer version, and changes nothing", out)
    code, out = run(home, keys="n\nn\n\n")
    check("Update to 1.10.0" in out and contents(home) == before, "answering no changes nothing", out)

    check("own version isn't downloaded" not in out, "ReachVariantTool is ready", out)
    exe = env.pop("RVT_EXE")
    code, out = run(home, "--check")
    env["RVT_EXE"] = exe
    check("own version isn't downloaded yet; one you installed yourself stays" in out, "without it, setup says it's separate from the normal one", out)

    print("[saved gametypes]")
    local = tmp / "profile/AppData/LocalLow/MCC/LocalFiles"
    sys.path.insert(0, str(REPO / "mcp"))
    from rvt_mcp import config
    config.MCC_LOCALLOW = local.parent
    first, second = local / "0009000000000001", local / "0009000000000002"
    check(config.saved_folder("gametypes") is None and "Your saved gametypes: not found" in out, "nothing saved yet: not found", out)
    (first / "Halo3/GameType").mkdir(parents=True)
    check(config.saved_folder("gametypes") is None, "only Halo 3 content: still not found")
    (second / "HaloReach/GameType").mkdir(parents=True)
    check(config.saved_folder("gametypes") == second / "HaloReach/GameType", "found when another profile only has Halo 3 content")
    for game in ("Halo4", "Halo2A", "HaloReach/GameType"):
        (first / game).mkdir(parents=True)
    os.utime(second / "HaloReach/GameType", (1, 1)), os.utime(second / "HaloReach", (1, 1))
    check(config.saved_folder("gametypes") == first / "HaloReach/GameType" and config.saved_folder("maps") == first / "HaloReach/Map"
          and config.player_xuid() == "0x0009000000000001", "found next to other games' folders, for the profile used last")
    code, out = run(home, "--check")
    check("Your saved gametypes: found" in out, "setup finds it too", out)

    print("[updating, as a double-click does]")
    code, out = run(home, keys="\n\n")
    after = contents(home)
    check(code == 0 and version(home) == "1.10.0" and "updated from 1.9.0 to 1.10.0" in out, "one Enter updates it, and the new setup finishes the job", out)
    check("READ THE NEW FILE" not in out and "not recognized" not in out, "replacing setup.cmd while it runs does no harm", out)
    check(all(after[f.relative_to(new).as_posix()] == f.read_bytes() for f in new.rglob("*") if f.is_file()), "every file is the new version's")
    check(after["workspace/Mine.bin"] == b"mine" and after["My script.lua"] == b"-- mine", "your own files are untouched")
    check(any(k.startswith("backups/") and v == b"my own edit" for k, v in after.items()), "a file you had changed is in the backup")
    check(after["rvt-ai-docs/llms.txt"] == b"new docs", "the script reference is refreshed")
    code, out = run(home, "--yes")
    check(code == 0 and "the newest version" in out and "Updating" not in out, "running it again: nothing to update", out)

    print("[where the extension finds it]")
    note = tmp / "profile/AppData/LocalLow/Reach Workshop/folder.txt"
    check(note.is_file() and Path(note.read_text(encoding="utf-8")) == home, "setup writes down its folder")
    note.unlink()
    run(home, "--check")
    check(not note.exists(), "--check doesn't")

    print("[the file that opens it in VS Code]")
    file = home / "Reach Workshop.code-workspace"
    check(not file.exists(), "isn't made without VS Code")
    wanted = json.loads((home / "vscode/reach-workshop/package.json").read_text(encoding="utf-8"))["version"]
    (tmp / "vs code").mkdir()
    (tmp / "vs code/code.cmd").write_text(f"@echo joecuddlefish.reach-workshop@{wanted}\n", encoding="utf-8")
    path = env["PATH"]
    env["PATH"] = os.pathsep.join([path, str(tmp / "vs code")])
    code, out = run(home, "--check")
    check(not file.exists() and "Open this folder. Then" in out, "--check doesn't make it", out)
    code, out = run(home, "--yes")
    check(code == 0 and file.is_file() and json.loads(file.read_text(encoding="utf-8")) == {"folders": [{"path": "."}]} and 'double-click "Reach Workshop"' in out,
          "setup makes it, and says to double-click it", out)
    file.write_text('{"folders": [{"path": "."}, {"path": "C:/My scripts"}]}', encoding="utf-8")
    code, out = run(home, "--yes")
    check(code == 0 and "My scripts" in file.read_text(encoding="utf-8"), "folders people added stay in it when setup runs again", out)
    env["PATH"] = path

    print("[when it can't or shouldn't]")
    home = installed("git copy")
    (home / ".git").mkdir()
    code, out = run(home, "--yes")
    check(version(home) == "1.9.0" and "git pull" in out, "a Git copy is left alone", out)

    home = installed("bad")
    before = contents(home)
    make_zip(tmp / "v1.10.0-beta.1.zip", new, "reach-workshop", skip=["tools/setup.py"])
    code, out = run(home, "--yes")
    check(code == 0 and contents(home) == before and "still 1.9.0" in out, "an incomplete download isn't used", out)
    (tmp / "v1.10.0-beta.1.zip").write_bytes(b"not a zip")
    code, out = run(home, "--yes")
    check(code == 0 and contents(home) == before and "still 1.9.0" in out, "nor a damaged one", out)

    make_zip(tmp / "v1.10.0-beta.1.zip", new, "reach-workshop")
    locked = home / "vscode/reach-workshop/package.json"
    edit(new / "vscode/reach-workshop/package.json", r'"version": .*$', '"version": "1.10.0",')
    make_zip(tmp / "v1.10.0-beta.1.zip", new, "reach-workshop")
    locked.chmod(0o444)
    code, out = run(home, "--yes")
    locked.chmod(0o666)
    now = {k: v for k, v in contents(home).items() if not k.startswith("backups/")}
    check(now == before and "still 1.9.0" in out, "a file that can't be replaced: everything is put back", out)

    (tmp / "releases.json").unlink()
    code, out = run(home, "--yes")
    check(code == 0 and "couldn't check" in out and version(home) == "1.9.0", "no internet: the rest of setup still works", out)

    print("[an old copy in another folder]")
    old, fresh = tmp / "Reach Workshop 1", tmp / "somewhere else" / "Reach Workshop"
    make_copy(old, "0.2.0")
    make_copy(fresh, "1.10.0")
    (fresh / "rvt-ai-docs").mkdir()
    (fresh / "rvt-ai-docs/llms.txt").write_text("docs", encoding="utf-8")
    (old / "backups/20250101-000000_compile").mkdir(parents=True)
    (old / "backups/20250101-000000_compile/manifest.json").write_text("{}", encoding="utf-8")
    (old / "workspace").mkdir()
    (old / "workspace/Mine.bin").write_bytes(b"mine")
    code_settings, cursor = tmp / "roaming/Code/User/settings.json", tmp / "profile/.cursor/mcp.json"
    slashes = lambda p: json.dumps(str(p))
    server = lambda p: slashes(p / "mcp" / "rvt_mcp_server.py")
    had = {code_settings: '{\r\n  // my "notes: don\'t touch\r\n  "editor.fontSize": 15,\r\n  "reachWorkshop.toolsFolder": ' + slashes(old) + ',\r\n}\r\n',
           cursor: '{"mcpServers": {"other": {"command": "C:\\\\x.exe"}, "rvt": {"command": "python", "args": [' + server(old) + ']}}}'}
    wanted = {code_settings: had[code_settings].replace(slashes(old), slashes(fresh)), cursor: had[cursor].replace(server(old), server(fresh))}
    # A stand-in for Claude Code, that remembers one server.
    (tmp / "bin").mkdir()
    (tmp / "bin/claude.cmd").write_text(f'@"{sys.executable}" "{tmp / "bin/claude.py"}" %*\n', encoding="utf-8")
    (tmp / "bin/claude.py").write_text("""import pathlib, sys
s = pathlib.Path(__file__).with_name("server.txt")
if sys.argv[2] == "add": s.write_text(sys.argv[-1])
elif not s.is_file(): sys.exit(1)
elif sys.argv[2] == "remove": s.unlink()
else: print("rvt:\\n  Scope: User config (available in all your projects)\\n  Command: python\\n  Args: " + s.read_text())
""", encoding="utf-8")
    claude = tmp / "bin/server.txt"
    env["PATH"] += os.pathsep + str(tmp / "bin")

    def pointing(files=had, at=old):
        for f, text in files.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(text.encode("utf-8"))
        claude.write_text(str(at / "mcp" / "rvt_mcp_server.py"))

    def same(files, at):
        return all(f.read_bytes().decode("utf-8") == text for f, text in files.items()) and claude.read_text() == str(at / "mcp" / "rvt_mcp_server.py")

    pointing()
    before = contents(old)
    code, out = run(fresh, "--check")
    check(code == 0 and "VS Code and Cursor and Claude Code" in out and same(had, old), "--check says what still uses it, and changes nothing", out)
    code, out = run(fresh, keys="n\n\n")
    check("Switch VS Code" in out and same(had, old), "answering no changes nothing", out)
    code, out = run(fresh, keys="\n\n")
    check(code == 0 and same(wanted, fresh), "one Enter switches all three, and nothing else in their settings changes", out)
    check((fresh / "backups/20250101-000000_compile/manifest.json").is_file(), "the old backups are copied over")
    check(any(k.startswith("backups/") and v == had[code_settings].encode("utf-8") for k, v in contents(fresh).items()), "the settings from before are in a backup")
    check(contents(old) == before and "move out what's yours: workspace" in out, "the old folder is left alone, and it says what's yours in it", out)
    code, out = run(fresh, keys="\n\n")
    check(code == 0 and "Old copy" not in out and "Switch" not in out, "running it again: nothing to clean up", out)

    make_copy(tmp / "newer", "2.0.0")
    newer = {code_settings: '{"reachWorkshop.toolsFolder": ' + slashes(tmp / "newer") + "}"}
    pointing(newer, tmp / "newer")
    code, out = run(fresh, "--yes")
    check(code == 0 and same(newer, tmp / "newer") and "Old copy" not in out, "a newer copy keeps its apps", out)
    pointing(at=tmp / "deleted")
    code, out = run(fresh, "--yes")
    check(code == 0 and claude.read_text() == str(fresh / "mcp" / "rvt_mcp_server.py"), "a folder that's gone is replaced too", out)

    inside = old / "Reach Workshop"
    shutil.copytree(fresh, inside)
    pointing()
    code, out = run(inside, "--yes")
    check("Move it out" in out and same(had, old), "unzipped inside the old copy: it says to move it first", out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
