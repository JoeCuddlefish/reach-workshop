"""Makes the files of a release. Only for whoever releases Reach Workshop: nobody needs this, Python or Rust to use it.

  python tools/release.py build     builds the program, and puts its version, address and checksum in setup.cmd. Commit that.
  python tools/release.py pack      from that commit: ReachWorkshop.zip, reach-workshop.exe and the extension's .vsix, in build/release

It publishes nothing. An update gets ReachWorkshop.zip; setup.cmd gets reach-workshop.exe when it isn't there; and versions before 0.5.0 get
GitHub's own zip of the tag, so all three have to be right.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "build/release"
EXE = OUT / "reach-workshop.exe"
SETUP = REPO / "setup.cmd"


def git(*args, **more):
    return subprocess.run(["git", *args], cwd=REPO, capture_output=True, check=True, **more).stdout


def version():
    """The version, if every file has the same one."""
    found = [(re.search(p, (REPO / f).read_text(encoding="utf-8"), re.M)[1], f) for f, p in (
        ("mcp/Cargo.toml", r'^version = "(.*)"'), ("mcp/rvt_mcp/__init__.py", r"(\d+\.\d+\.\d+)"),
        ("vscode/reach-workshop/package.json", r'"version": "(.*?)"'), ("vscode/reach-workshop/package.json", r'"title": "Reach Workshop (\d.*?)"'))]
    if len({v for v, _ in found}) != 1:
        sys.exit(f"The versions differ: {found}")
    return found[0][0]


def licenses():
    """The licenses of what's inside the program, which have to come with it."""
    listed = subprocess.run(["cargo", "metadata", "--format-version", "1", "--locked", "--filter-platform", "x86_64-pc-windows-msvc"], cwd=REPO / "mcp", capture_output=True, check=True).stdout
    used = subprocess.run(["cargo", "tree", "--locked", "--prefix", "none", "-e", "normal", "--target", "x86_64-pc-windows-msvc", "-f", "{p}"], cwd=REPO / "mcp", capture_output=True, text=True, check=True).stdout
    used = {tuple(line.split()[:2]) for line in used.splitlines()}
    texts = {}
    for p in sorted(json.loads(listed)["packages"], key=lambda p: p["name"]):
        if (p["name"], "v" + p["version"]) not in used or p["name"] == "reach-workshop":
            continue
        folder = Path(p["manifest_path"]).parent
        files = sorted(f for f in folder.iterdir() if re.match(r"(LICEN[SC]E|COPYING|UNLICENSE)", f.name, re.I) and f.is_file())
        file = next((f for word in ("MIT", "") for f in files if word in f.name.upper()), None)     # MIT where there's a choice
        if not file:
            sys.exit(f"{p['name']} has no license file: look at {p['repository']}")
        texts.setdefault(file.read_text(encoding="utf-8").strip(), []).append(f"{p['name']} {p['version']} ({p['license']})")
        zlib = folder / "src/zlib/LICENSE"
        if zlib.is_file():
            texts[zlib.read_text(encoding="utf-8").strip()] = ["zlib, inside " + p["name"]]
    line = "-" * 100
    text = "The Rust libraries inside reach-workshop.exe, and their licenses. Made by tools/release.py.\n\n"
    text += "\n\n".join(f"{line}\n" + "\n".join(names) + f"\n{line}\n\n{license}" for license, names in texts.items()) + "\n"
    (REPO / "mcp/LICENSES.txt").write_text(text, encoding="utf-8")


def checked(exe, wanted):
    said = subprocess.run([str(exe), "--version"], capture_output=True, text=True).stdout.strip()
    if said != wanted:
        sys.exit(f"{exe} says it's {said or 'nothing'}, not {wanted}.")
    data = exe.read_bytes()
    if os.environ["USERNAME"].lower().encode() in data.lower():
        sys.exit(f"{exe} has your Windows user name in it.")
    return hashlib.sha256(data).hexdigest()


def build():
    wanted = version()
    licenses()
    home = Path.home()
    # Rust puts the paths it was built from in a program, for its error messages. These are shorter, and the same on any PC.
    paths = {os.environ.get("CARGO_HOME", home / ".cargo"): "cargo", os.environ.get("RUSTUP_HOME", home / ".rustup"): "rust", REPO: "reach-workshop"}
    flags = ["-Ctarget-feature=+crt-static", *(f"--remap-path-prefix={a}={b}" for a, b in paths.items())]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CARGO_PROFILE", "RUSTFLAGS"))} | {"CARGO_ENCODED_RUSTFLAGS": "\x1f".join(flags), "CARGO_INCREMENTAL": "0"}
    target = REPO / "mcp/target/public"
    subprocess.run(["cargo", "build", "--release", "--locked", "--target-dir", str(target)], cwd=REPO / "mcp", env=env, check=True)
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(target / "release/reach-workshop.exe", EXE)
    sha = checked(EXE, wanted)
    text = SETUP.read_bytes().decode("ascii")
    for name, value in (("VERSION", wanted), ("URL", f"https://github.com/JoeCuddlefish/reach-workshop/releases/download/v{wanted}-beta.1/reach-workshop.exe"), ("SHA", sha)):
        text, n = re.subn(rf'^set "{name}=.*?"', lambda m: f'set "{name}={value}"', text, flags=re.M)
        assert n == 1, name
    SETUP.write_bytes(text.encode("ascii"))
    # And this folder's own, which may be running.
    own = REPO / "build/reach-workshop.exe"
    if own.exists():
        own.rename(own.with_name(f"reach-workshop.old-{uuid.uuid4().hex[:8]}.exe"))
    shutil.copyfile(EXE, own)
    print(f"{EXE}: {wanted}, {EXE.stat().st_size:,} bytes, SHA-256 {sha}\nNow commit setup.cmd (and mcp/LICENSES.txt, if that changed).")


def pack():
    wanted = version()
    if git("status", "--porcelain").strip():
        sys.exit("Commit everything first: the release is made from the last commit.")
    text = SETUP.read_text(encoding="ascii")
    if re.search(r'"SHA=(.*?)"', text)[1] != checked(EXE, wanted) or f'"VERSION={wanted}"' not in text:
        sys.exit("setup.cmd is for another program. Run  python tools/release.py build  and commit setup.cmd.")
    out = OUT / "ReachWorkshop.zip"
    out.unlink(missing_ok=True)
    git("archive", "--format=zip", "--prefix=Reach Workshop/", "-o", str(out), "HEAD")
    with zipfile.ZipFile(out, "a", zipfile.ZIP_DEFLATED) as z:
        z.write(EXE, "Reach Workshop/build/reach-workshop.exe")
    subprocess.run([str(REPO / "build/reach-workshop.exe"), "package", str(OUT)], check=True)
    tag = re.search(r"/download/(.*?)/", text)[1]
    print(f"{out}: {out.stat().st_size:,} bytes\nThe tag has to be {tag}, on {git('rev-parse', '--short', 'HEAD').decode().strip()}, with all three files.")


if __name__ == "__main__":
    {"build": build, "pack": pack}.get((sys.argv[1:] or [""])[0], lambda: sys.exit(__doc__))()
