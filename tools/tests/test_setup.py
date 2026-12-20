"""Tests how setup.cmd updates Reach Workshop, on a copy in a temp folder. Needs no internet, and installs nothing.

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
           MCC_INSTALL=str(tmp / "mcc"), RVT_EXE=str(tmp / "tool.exe"), REACH_HALO_MAP_STUDIO=str(tmp / "studio"), PYTHONIOENCODING="utf-8")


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
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
