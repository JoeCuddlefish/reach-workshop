"""Tests how setup.cmd installs and updates Reach Workshop and cleans up after old copies, in a temp folder. Needs no internet, and installs nothing.

  python tools/tests/test_setup.py

Everything it would download comes from the temp folder (REACH_TEST_SOURCES). VS Code and Claude Code are stand-ins, and so is MCC. There's no
Python on PATH, as on most PCs, except where an old version that needs it is updated.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from mcp_client import REPO, Client, server_exe

LAST_PYTHON = ("b71f19f", "v0.4.4-beta.1")  # 0.4.9, and one from before it had a Python of its own
failures = []


def check(ok, what, detail=""):
    print(("  ok   " if ok else "  FAIL ") + what + ("" if ok else f"\n{detail}"), flush=True)
    if not ok:
        failures.append(what)


def read(file):
    return file.read_bytes().decode("utf-8")


def edit(file, pattern, new):
    text, n = re.subn(pattern, lambda m: new, read(file), count=1, flags=re.M)
    assert n == 1, (file, pattern)
    file.write_bytes(text.encode("utf-8"))


tmp = Path(tempfile.mkdtemp(prefix="reach setup & test-"))
listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPO, capture_output=True, check=True).stdout
tracked = [f for f in listed.decode("utf-8").split("\0") if f and (REPO / f).is_file() and not f.startswith("mcp/src/")]
VERSION = re.search(r'^version = "(.*)"', read(REPO / "mcp/Cargo.toml"), re.M)[1]
NEWER = VERSION[:-1] + ("9" if VERSION[-1] != "9" else "8")
PROGRAM = "build/reach-workshop.exe"


def program(version):
    """The program as another version of the same length: its own number is only changed."""
    return server_exe().read_bytes().replace(VERSION.encode(), version.encode())


def make_copy(folder, version=VERSION, with_program=True):
    for f in tracked:
        (folder / f).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / f, folder / f)
    edit(folder / "mcp/rvt_mcp/__init__.py", r'^__version__ = .*$', f'__version__ = "{version}"')
    edit(folder / "setup.cmd", r'^set "VERSION=.*"', f'set "VERSION={version}"')
    if with_program:
        (folder / "build").mkdir(exist_ok=True)
        (folder / PROGRAM).write_bytes(program(version))


def make_zip(file, folder, top, skip=()):
    with zipfile.ZipFile(file, "w") as z:
        for f in folder.rglob("*"):
            if f.is_file() and f.relative_to(folder).as_posix() not in skip:
                z.write(f, f"{top}/{f.relative_to(folder).as_posix()}")


def releases(*tags, drafts=()):
    (tmp / "releases.json").write_text(json.dumps([{"tag_name": t, "draft": t in drafts} for t in tags]), encoding="utf-8")


def their_files(home):
    (home / "rvt-ai-docs").mkdir()
    (home / "rvt-ai-docs/llms.txt").write_text("old docs", encoding="utf-8")
    (home / "workspace").mkdir()
    (home / "workspace/Mine.bin").write_bytes(b"mine")
    (home / "My script.lua").write_text("-- mine", encoding="utf-8")
    (home / "README.md").write_text("my own edit", encoding="utf-8")


def installed(name):
    """A folder as someone would have it, with their own files in it."""
    home = tmp / name
    make_copy(home)
    their_files(home)
    return home


urls = dict(re.findall(r'^const (\w+): Source = Source \{\s*url: "([^"]+)"', read(REPO / "mcp/src/setup.rs"), re.M))
(tmp / "sources.json").write_text(json.dumps({urls["RELEASES"]: (tmp / "releases.json").as_uri(), urls["RELEASE_ZIP"]: tmp.as_uri() + "/{tag}.zip", urls["DOCS"]: (tmp / "docs.zip").as_uri()}))
env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("RVT_", "REACH_")) and k.upper() not in ("PATH", "PYTHONPATH")}
(tmp / "mcc/haloreach").mkdir(parents=True)
(tmp / "studio").mkdir()
(tmp / "studio/hms-app.exe").write_bytes(b"")
# Stands in for ReachVariantTool: any program that accepts --help.
SYSTEM = Path(os.environ["SystemRoot"]) / "System32"
shutil.copyfile(SYSTEM / "curl.exe", tmp / "tool.exe")
env.update(PATH=str(SYSTEM), APPDATA=str(tmp / "roaming"), USERPROFILE=str(tmp / "profile"), MCC_INSTALL=str(tmp / "mcc"), RVT_EXE=str(tmp / "tool.exe"),
           REACH_HALO_MAP_STUDIO=str(tmp / "studio"), REACH_TEST_SOURCES=str(tmp / "sources.json"), PYTHONIOENCODING="utf-8")


def run(home, *args, keys="", **more):
    p = subprocess.run(f'cmd /d /s /c ""{home / "setup.cmd"}" {" ".join(args)}"', input=keys, capture_output=True, text=True, encoding="utf-8", errors="replace", env={**env, **more}, timeout=120)
    return p.returncode, p.stdout + p.stderr


def version(home):
    return subprocess.run([str(home / PROGRAM), "--version"], capture_output=True, text=True).stdout.strip()


def contents(home):
    return {f.relative_to(home).as_posix(): f.read_bytes() for f in home.rglob("*") if f.is_file()}


def replaced_programs(home):
    return list((home / "build").glob("reach-workshop.old-*.exe"))


try:
    numbers = {f: re.search(p, read(REPO / f), re.M)[1] for f, p in (("mcp/rvt_mcp/__init__.py", r"(\d+\.\d+\.\d+)"), ("vscode/reach-workshop/package.json", r'"version": "(.*?)"'), ("setup.cmd", r"VERSION=(.*?)\""),
                                                                      ("mcp/Cargo.lock", r'name = "reach-workshop"\r?\nversion = "(.*?)"'))}
    check(set(numbers.values()) == {VERSION} and f"/v{VERSION}-" in read(REPO / "setup.cmd"), f"every file says it's {VERSION}", numbers)

    new = tmp / "new"
    make_copy(new, NEWER)
    check(version(new) == NEWER, f"a stand-in for a newer version, {NEWER}", version(new))
    (new / "tools/added.txt").write_text("new file", encoding="utf-8")
    # A different length, with lines that would show up if Windows read on in the new file.
    cmd = new / "setup.cmd"
    cmd.write_bytes(cmd.read_bytes().replace(b"@echo off\r\n", b"@echo off\r\n" + b"rem padding\r\n" * 20) + b"echo READ THE NEW FILE\r\n" * 80)
    tag = f"v{NEWER}-beta.1"
    make_zip(tmp / f"{tag}.zip", new, "Reach Workshop")
    docs = tmp / "docs"
    docs.mkdir()
    (docs / "llms.txt").write_text("new docs", encoding="utf-8")
    make_zip(tmp / "docs.zip", docs, "rvt-ai-docs-main")
    releases(f"v{VERSION}", tag, "v20.0.0", drafts=["v20.0.0"])

    print("[asking]")
    home = installed("old")
    before = contents(home)
    code, out = run(home, "--check")
    check(f"{NEWER} is out" in out and contents(home) == before, "--check says there's a newer version, and changes nothing", out)
    code, out = run(home, keys="n\nn\n\n")
    check(f"Update to {NEWER}" in out and {k: v for k, v in contents(home).items()} == before, "answering no changes nothing", out)
    check("own version isn't downloaded" not in out, "ReachVariantTool is ready", out)
    exe = env.pop("RVT_EXE")
    code, out = run(home, "--check")
    env["RVT_EXE"] = exe
    check(code == 1 and "own version isn't downloaded yet; one you installed yourself stays" in out, "without it, setup says it's separate from the normal one", out)

    print("[saved gametypes]")
    local = tmp / "profile/AppData/LocalLow/MCC/LocalFiles"

    def saved(kind="gametypes"):
        c = Client({**env, "RVT_MCP_WORKSPACE": str(tmp / "profile/workspace")})
        err, v = c.call("mcc_list_files", kind=kind, location="saved")
        who = c.call("mcc_author")[1].get("xuid")
        c.close()
        return None if err else Path(v["folder"]), who

    first, second = local / "0009000000000001", local / "0009000000000002"
    check(saved()[0] is None and "Your saved gametypes: not found" in out, "nothing saved yet: not found", out)
    (first / "Halo3/GameType").mkdir(parents=True)
    check(saved()[0] is None, "only Halo 3 content: still not found")
    (second / "HaloReach/GameType").mkdir(parents=True)
    check(saved()[0] == second / "HaloReach/GameType", "found when another profile only has Halo 3 content")
    for sub in ("Halo4", "Halo2A", "HaloReach/GameType", "HaloReach/Map"):
        (first / sub).mkdir(parents=True)
    os.utime(second / "HaloReach/GameType", (1, 1)), os.utime(second / "HaloReach", (1, 1))
    check(saved() == (first / "HaloReach/GameType", "0x0009000000000001") and saved("maps")[0] == first / "HaloReach/Map", "found next to other games' folders, for the profile used last")
    code, out = run(home, "--check")
    check("Your saved gametypes: found" in out, "setup finds it too", out)

    print("[updating, as a double-click does]")
    running = Client(env, [home / PROGRAM])  # an AI app has it open
    running.initialize()
    code, out = run(home, keys="\n\n")
    after = contents(home)
    check(code == 0 and version(home) == NEWER and f"updated from {VERSION} to {NEWER}" in out, "one Enter updates it, and the new setup finishes the job", out)
    check("READ THE NEW FILE" not in out and "not recognized" not in out, "replacing setup.cmd while it runs does no harm", out)
    check(all(after[f.relative_to(new).as_posix()] == f.read_bytes() for f in new.rglob("*") if f.is_file()), "every file is the new version's")
    check(after["workspace/Mine.bin"] == b"mine" and after["My script.lua"] == b"-- mine", "your own files are untouched")
    check(any(k.startswith("backups/") and v == b"my own edit" for k, v in after.items()), "a file you had changed is in the backup")
    check(after["rvt-ai-docs/llms.txt"] == b"new docs", "the script reference is refreshed")
    check(running.request("ping") == {} and len(replaced_programs(home)) == 1, "an app that has the old program open goes on with it")
    running.close()
    code, out = run(home, "--yes")
    check(code == 0 and "the newest version" in out and "Updating" not in out, "running it again: nothing to update", out)
    check(not replaced_programs(home), "and the old program is deleted")

    print("[where the extension finds it]")
    note = tmp / "profile/AppData/LocalLow/Reach Workshop/folder.txt"
    check(note.is_file() and Path(read(note)) == home, "setup writes down its folder")
    note.unlink()
    run(home, "--check")
    check(not note.exists(), "--check doesn't")

    print("[VS Code]")
    file = home / "Reach Workshop.code-workspace"
    check(not file.exists(), "no file to open it in VS Code without VS Code")
    wanted = json.loads(read(home / "vscode/reach-workshop/package.json"))["version"]
    (tmp / "vs code").mkdir()
    vsix = tmp / "installed.vsix"
    (tmp / "vs code/code.cmd").write_text(f'@if "%~1"=="--install-extension" (copy /y "%~2" "{vsix}" >nul) else if exist "{vsix}" (echo joecuddlefish.reach-workshop@{wanted}) else echo other.extension@1.0.0\n', encoding="utf-8")
    path = env["PATH"]
    env["PATH"] = os.pathsep.join([path, str(tmp / "vs code")])
    code, out = run(home, "--check")
    check(not file.exists() and "Open this folder. Then" in out and "VS Code extension: not installed yet" in out, "--check doesn't make it, and says the extension isn't there", out)
    code, out = run(home, "--yes")
    with zipfile.ZipFile(vsix) as z:
        inside = {n: z.read(n) for n in z.namelist()}
    lib = {f"extension/lib/{f.name}" for f in (REPO / "vscode/reach-workshop/lib").glob("*.js")}
    check(code == 0 and "VS Code extension... done" in out and lib < set(inside) and inside["extension/extension.js"] == (home / "vscode/reach-workshop/extension.js").read_bytes()
          and f'Version="{wanted}"'.encode() in inside["extension.vsixmanifest"], f"the extension is installed, with all {len(inside)} files", out)
    check(file.is_file() and json.loads(read(file)) == {"folders": [{"path": "."}]} and 'double-click "Reach Workshop"' in out, "setup makes the file, and says to double-click it", out)
    file.write_text('{"folders": [{"path": "."}, {"path": "C:/My scripts"}]}', encoding="utf-8")
    code, out = run(home, "--yes")
    check(code == 0 and "My scripts" in read(file) and "VS Code extension: ready" in out, "folders people added stay in it when setup runs again", out)
    env["PATH"] = path

    print("[when it can't or shouldn't update]")
    home = installed("git copy")
    (home / ".git").mkdir()
    code, out = run(home, "--yes")
    check(version(home) == VERSION and "git pull" in out, "a Git copy is left alone", out)

    home = installed("bad")
    before = contents(home)
    for skip, what in (([PROGRAM], "an incomplete download isn't used"), (["setup.cmd"], "whatever is missing")):
        make_zip(tmp / f"{tag}.zip", new, "Reach Workshop", skip=skip)
        code, out = run(home, "--yes")
        check(code == 0 and contents(home) == before and f"still {VERSION}" in out, what, out)
    (tmp / f"{tag}.zip").write_bytes(b"not a zip")
    code, out = run(home, "--yes")
    check(code == 0 and contents(home) == before and f"still {VERSION}" in out, "nor a damaged one", out)

    locked = home / "vscode/reach-workshop/package.json"
    edit(new / "vscode/reach-workshop/package.json", r'"description": .*$', '"description": "changed",\r')
    make_zip(tmp / f"{tag}.zip", new, "Reach Workshop")
    locked.chmod(0o444)
    code, out = run(home, "--yes")
    locked.chmod(0o666)
    now = {k: v for k, v in contents(home).items() if not k.startswith("backups/")}
    check(now == before and f"still {VERSION}" in out, "a file that can't be replaced: everything is put back, the program too", out + str([k for k in now.keys() | before.keys() if now.get(k) != before.get(k)]))

    (tmp / "releases.json").rename(tmp / "no releases")
    code, out = run(home, "--yes")
    check(code == 0 and "couldn't check" in out and version(home) == VERSION, "no internet: the rest of setup still works", out)
    releases(f"v{VERSION}-beta.1")

    print("[a folder without the program: a Git copy, or GitHub's own zip]")
    asset = tmp / "reach-workshop.exe"
    asset.write_bytes(program(VERSION))
    sha = hashlib.sha256(asset.read_bytes()).hexdigest()

    def without_program(home, sha):
        make_copy(home, with_program=False)
        edit(home / "setup.cmd", r'^set "URL=.*"', f'set "URL={asset.as_uri().replace("%", "%%")}"')
        edit(home / "setup.cmd", r'^set "SHA=.*"', f'set "SHA={sha}"')
        return home

    home = without_program(tmp / "no program & spaces", sha)
    before = contents(home)
    code, out = run(home, "--check")
    check(code == 1 and "not here yet" in out and contents(home) == before, "--check says so, and changes nothing", out)
    code, out = run(home, keys="n\n\n")
    check(code == 1 and "Download it into this folder" in out and contents(home) == before, "answering no changes nothing", out)
    code, out = run(home, keys="\n\n\n")
    check(code == 0 and version(home) == VERSION and "Ready." in out and str(home / PROGRAM) in out, "Enter downloads it, and setup goes on with it", out)
    check([f.name for f in (home / "build").iterdir()] == ["reach-workshop.exe"], "nothing else is left of the download")
    code, out = run(home, "--yes")
    check(code == 0 and "not here yet" not in out, "running it again: it's used", out)
    bad = without_program(tmp / "bad program", "0" * 64)
    code, out = run(bad, "--yes")
    check(code == 1 and "did not work" in out and not any((bad / "build").iterdir()), "a damaged download isn't used", out)
    behind = without_program(tmp / "after git pull", sha)
    (behind / "build").mkdir()
    (behind / PROGRAM).write_bytes(program("0" + VERSION[1:-1] + "7"))
    running = Client(env, [behind / PROGRAM])
    running.initialize()
    code, out = run(behind, "--yes")
    check(code == 0 and version(behind) == VERSION and running.request("ping") == {}, "a program that's older than the files is replaced, also while it's in use", out)
    running.close()

    # A stand-in for Claude Code, that remembers one server.
    (tmp / "bin").mkdir()
    (tmp / "bin/claude.cmd").write_text(f'@"{sys.executable}" "{tmp / "bin/claude.py"}" %*\n', encoding="utf-8")
    (tmp / "bin/claude.py").write_text("""import pathlib, sys
s = pathlib.Path(__file__).with_name("server.txt")
if sys.argv[2] == "add":
    command = sys.argv[sys.argv.index("--") + 1:]
    s.write_text(command[0] + "\\n" + " ".join(command[1:]))
elif not s.is_file(): sys.exit(1)
elif sys.argv[2] == "remove": s.unlink()
else: print("rvt:\\n  Scope: User config (available in all your projects)\\n  Command: {}\\n  Args: {}\\n  Environment:".format(*s.read_text().split("\\n")))
""", encoding="utf-8")
    claude = tmp / "bin/server.txt"
    env["PATH"] += os.pathsep + str(tmp / "bin")
    slashes = lambda p: json.dumps(str(p))
    server = lambda p: slashes(p / "mcp" / "rvt_mcp_server.py")
    code_settings, cursor = tmp / "roaming/Code/User/settings.json", tmp / "profile/.cursor/mcp.json"

    def python_way(at, python="python"):
        """How apps were set up before 0.5.0."""
        return {code_settings: '{\r\n  // my "notes: don\'t touch\r\n  "editor.fontSize": 15,\r\n  "reachWorkshop.toolsFolder": ' + slashes(at) + ',\r\n}\r\n',
                cursor: '{"mcpServers": {"other": {"command": "C:\\\\x.exe"}, "rvt": {"command": ' + slashes(python) + ', "args": [' + server(at) + ']}}}'}

    def without_python(at):
        return {code_settings: python_way(at)[code_settings], cursor: '{"mcpServers": {"other": {"command": "C:\\\\x.exe"}, "rvt": {"command": ' + slashes(at / "build" / "reach-workshop.exe") + ', "args": []}}}'}

    def use(files, command):
        for f, text in files.items():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(text.encode("utf-8"))
        claude.write_text(command)

    def uses(files, command):
        return all(read(f) == text for f, text in files.items()) and claude.read_text() == command

    def started_by(at):
        return f"{at / 'build' / 'reach-workshop.exe'}\n"

    def with_python(at, python="python"):
        return f"{python}\n{at / 'mcp' / 'rvt_mcp_server.py'}"

    for commit in LAST_PYTHON:
        home = tmp / f"from {commit}"
        home.mkdir()
        data = subprocess.run(["git", "archive", commit], cwd=REPO, capture_output=True)
        if data.returncode:
            check(False, f"{commit} is in this copy's Git history (git fetch --tags)")
            continue
        subprocess.run([str(SYSTEM / "tar.exe"), "-xf", "-", "-C", str(home)], input=data.stdout, check=True)
        was = re.search(r'__version__ = "(.*)"', read(home / "mcp/rvt_mcp/__init__.py"))[1]
        print(f"[updating from {was}, which runs on Python]")
        edit(home / "tools/setup.py", r"^RELEASES = .*$", f"RELEASES = {(tmp / 'releases.json').as_uri()!r}\r")
        edit(home / "tools/setup.py", r"^RELEASE_ZIP = .*$", f"RELEASE_ZIP = {tmp.as_uri() + '/{tag}.zip'!r}\r")
        their_files(home)
        source = without_program(tmp / f"source {commit}", sha)  # GitHub's own zip of a tag, which is what that version gets
        make_zip(tmp / f"v{VERSION}-beta.1.zip", source, f"reach-workshop-{VERSION}")
        python = home / "build/python/python.exe"
        if b"REACH_PYTHON" in (home / "setup.cmd").read_bytes():  # its own Python: a link to this one, with the name setup looks for
            python.parent.parent.mkdir(exist_ok=True)
            subprocess.run(["cmd", "/c", "mklink", "/J", str(python.parent), sys.prefix], check=True, capture_output=True)
        else:
            python = "python"
        use(python_way(home, python), with_python(home, python))
        try:
            code, out = run(home, keys="\n\n\n", PATH=os.pathsep.join([str(Path(sys.executable).parent), env["PATH"]]))
            check(code == 0 and version(home) == VERSION and f"updated from {was} to {VERSION}" in out and "Updated. Reload VS Code" in out, "one Enter updates it, and gets the program", out)
            check("not recognized" not in out and "Traceback" not in out, "with nothing odd on the way", out)
            check(uses(without_python(home), started_by(home)), "VS Code, Cursor and Claude Code are switched to it, and nothing else in their settings changes", read(cursor) + "\n" + claude.read_text())
            left = sorted(f.relative_to(home).as_posix() for d in ("mcp", "tools") for f in (home / d).rglob("*.py*") if f.is_file())
            check(left == [f for f in sorted(tracked) if f.startswith(("mcp/", "tools/")) and f.endswith(".py")], "its Python files are gone, but for the ones that old settings and people's own scripts need", left)
            after = contents(home) if python == "python" else {f.relative_to(home).as_posix(): f.read_bytes() for d in (home, home / "workspace", *(home / "backups").rglob("*")) if d.is_dir() for f in d.iterdir() if f.is_file()}
            check(after["workspace/Mine.bin"] == b"mine" and after["My script.lua"] == b"-- mine" and any(k.startswith("backups/") and v == b"my own edit" for k, v in after.items()), "your own files stay, or are in the backup")
            c = Client(env, [sys.executable, home / "mcp/rvt_mcp_server.py"])
            check(c.initialize()["serverInfo"]["version"] == VERSION and "xuid" in str(c.call("mcc_author")), "an app that isn't known, and still starts it with Python, gets the new program")
            c.close()
            code, out = run(home, "--yes")
            check(code == 0 and "the newest version" in out and "without Python" not in out, "without Python on the PC, setup runs again with nothing left to do", out)
        finally:
            if python != "python":
                python.parent.rmdir()  # only the link

    print("[an old copy in another folder]")
    old, fresh = tmp / "Reach Workshop 1", tmp / "somewhere else" / "Reach Workshop"
    make_copy(old, "0.2.0", with_program=False)
    make_copy(fresh)
    (fresh / "rvt-ai-docs").mkdir()
    (fresh / "rvt-ai-docs/llms.txt").write_text("docs", encoding="utf-8")
    (old / "backups/20250101-000000_compile").mkdir(parents=True)
    (old / "backups/20250101-000000_compile/manifest.json").write_text("{}", encoding="utf-8")
    (old / "workspace").mkdir()
    (old / "workspace/Mine.bin").write_bytes(b"mine")
    use(python_way(old), with_python(old))
    before = contents(old)
    code, out = run(fresh, "--check")
    check(code == 0 and "VS Code and Cursor and Claude Code" in out and uses(python_way(old), with_python(old)), "--check says what still uses it, and changes nothing", out)
    code, out = run(fresh, keys="n\n\n")
    check("Switch VS Code" in out and uses(python_way(old), with_python(old)), "answering no changes nothing", out)
    code, out = run(fresh, keys="\n\n")
    check(code == 0 and uses(without_python(fresh), started_by(fresh)), "one Enter switches all three, and nothing else in their settings changes", out)
    check((fresh / "backups/20250101-000000_compile/manifest.json").is_file(), "the old backups are copied over")
    check(any(k.startswith("backups/") and v == python_way(old)[code_settings].encode("utf-8") for k, v in contents(fresh).items()), "the settings from before are in a backup")
    check(contents(old) == before and "move out what's yours: workspace" in out, "the old folder is left alone, and it says what's yours in it", out)
    code, out = run(fresh, keys="\n\n")
    check(code == 0 and "Old copy" not in out and "Switch" not in out, "running it again: nothing to clean up", out)

    use({}, with_python(fresh))
    code, out = run(fresh, "--check")
    check(code == 0 and claude.read_text() == with_python(fresh), "Claude Code starts this copy with Python: --check leaves it", out)
    code, out = run(fresh, "--yes")
    check(code == 0 and "Claude Code: now without Python" in out and claude.read_text() == started_by(fresh), "setup switches it", out)

    use(without_python(old), started_by(old))
    code, out = run(fresh, "--yes")
    check(code == 0 and uses(without_python(fresh), started_by(fresh)), "an old copy that ran without Python is replaced the same way", out)

    make_copy(tmp / "newer", "20.0.0", with_program=False)
    for at in (without_python(tmp / "newer"), started_by(tmp / "newer")), (python_way(tmp / "newer"), with_python(tmp / "newer")):
        use(*at)
        code, out = run(fresh, "--yes")
        check(code == 0 and uses(*at) and "Old copy" not in out, "a newer copy keeps its apps", out)
    use(python_way(tmp / "deleted"), with_python(tmp / "deleted"))
    code, out = run(fresh, "--yes")
    check(code == 0 and uses(without_python(fresh), started_by(fresh)), "a folder that's gone is replaced too", out)

    inside = old / "Reach Workshop"
    shutil.copytree(fresh, inside)
    use(python_way(old), with_python(old))
    code, out = run(inside, "--yes")
    check("Move it out" in out and uses(python_way(old), with_python(old)), "unzipped inside the old copy: it says to move it first", out)
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
