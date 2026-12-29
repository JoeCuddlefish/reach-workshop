"""Runs the same calls on 0.4.9's Python server and on this one, and compares every answer and every file they leave behind.

  python tools/tests/compare_with_python.py [--self] [--only part,part] [--times times.json]

0.4.9 was the last version in Python. It comes from this repository's history, so nothing of it is kept here. Each server gets a temp
folder of its own with copies of MCC's stock files and your saved ones; the originals are only read. --self compares the Python with
itself, to show that the comparison is fair. Where the Python was wrong, a call says what's fixed, and then the answers have to differ.
"""
import argparse
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mcp_client import Client, REPO, server_exe

LAST_PYTHON = "b71f19f"
MCC = Path(os.environ.get("MCC_INSTALL") or r"C:\Program Files (x86)\Steam\steamapps\common\Halo The Master Chief Collection") / "haloreach"
LOCALLOW = Path(os.environ["USERPROFILE"]) / "AppData/LocalLow/MCC"

ap = argparse.ArgumentParser()
ap.add_argument("--self", action="store_true")
ap.add_argument("--only")
ap.add_argument("--times")
opts = ap.parse_args()
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Errors whose words come from Python or Windows. Both have to refuse; how they say it may differ.
DIFFERENT = re.compile(r"codec can't|\[(Errno|WinError)|Expecting|Invalid (control|\\)|Extra data|Bad arguments for|^\w+Error: |index out of range|Unterminated|line \d+ column \d+")

tmp = Path(tempfile.mkdtemp(prefix="reach-compare-"))
pool = ThreadPoolExecutor(2)
failures, fixes, times, compared = [], [], defaultdict(lambda: [[], []]), 0


def python_server():
    home = tmp / "python"
    home.mkdir()
    data = subprocess.run(["git", "archive", LAST_PYTHON, "mcp"], cwd=REPO, capture_output=True, check=True).stdout
    subprocess.run(["tar", "-xf", "-", "-C", str(home)], input=data, check=True)
    # Blank stats aren't sorted. ReachVariantTool called that "descending" by mistake until v2.3.4-hotreload.3.
    fit = home / "mcp/rvt_mcp/script_fit.py"
    text = fit.read_text(encoding="utf-8")
    assert '"sort_order": "descending"' in text
    fit.write_text(text.replace('"sort_order": "descending"', '"sort_order": 1'), encoding="utf-8")
    return [os.environ.get("REACH_PYTHON") or sys.executable, str(home / "mcp/rvt_mcp_server.py")]


class Side:
    """One server and its folder."""

    def __init__(self, name, command, xuid="profile-one"):
        self.root = tmp / name
        self.command = command
        self.reach = self.root / "profile/AppData/LocalLow/MCC/LocalFiles" / xuid / "HaloReach"
        for d in ("mcc/haloreach/game_variants", "mcc/haloreach/map_variants", "workspace", "kit/data/multiplayer/megalo/simple/koth"):
            (self.root / d).mkdir(parents=True)
        for kind in ("GameType", "Map"):
            (self.reach / kind).mkdir(parents=True)
        (self.root / "nothing").write_text("")
        # The base maps are gigabytes, so both read the real ones through a link. It's removed before anything else is.
        self.link = self.root / "mcc/haloreach/maps"
        subprocess.run(["cmd", "/c", "mklink", "/J", str(self.link), str(MCC / "maps")], check=True, capture_output=True)
        tools = Path(os.environ.get("REACH_TOOLS", REPO))
        self.env = {"MCC_INSTALL": str(self.root / "mcc"), "USERPROFILE": str(self.root / "profile"), "RVT_MCP_WORKSPACE": str(self.root / "workspace"),
                    "RVT_MCP_BACKUP_DIR": str(self.root / "backups"), "REACH_TEST_MCC_OPEN": str(self.root / "mcc is open"),
                    "REACH_EDITING_KIT": str(self.root / "kit"), "REACH_VSCODE_EXE": str(self.root / "no Code.exe"),
                    "RVT_EXE": os.environ.get("RVT_EXE", str(tools / "build/rvt/ReachVariantTool.exe")), "RVT_QT_BIN": str(tools / "deps/Qt/bin"),
                    "RVT_STRING_EDITOR": str(self.root / "none"), "PYTHONDONTWRITEBYTECODE": "1"}
        if not os.environ.get("REACH_HALO_MAP_STUDIO"):
            self.env["REACH_HALO_MAP_STUDIO"] = str(next(p for p in (REPO / "Halo Map Studio", REPO.parent / "Halo Map Studio") if p.is_dir()))
        self.start()

    def start(self):
        self.client = Client(self.env, self.command)
        self.client.initialize()

    def fill(self, v):
        """{root} in a call's arguments is this side's folder."""
        if isinstance(v, str):
            return v.replace("{root}", str(self.root)).replace("{reach}", str(self.reach))
        if isinstance(v, dict):
            return {k: self.fill(x) for k, x in v.items()}
        return [self.fill(x) for x in v] if isinstance(v, (list, tuple)) else v

    def clean(self, text):
        """Text without what's different on purpose: this side's folder, and times."""
        root = str(self.root)
        for form in (json.dumps(json.dumps(root)[1:-1])[1:-1], json.dumps(root)[1:-1], root, root.replace("\\", "/"), root.lower()):
            text = text.replace(form, "<root>")
        text = re.sub(r"\d{8}-\d{6}_(before_restore_of_)?(\d{8}-\d{6}_)?([a-z_]+?)(_\d{1,3})?(?=[\\/\"'\s.]|$)", r"<stamp>_\1\3", text)
        text = re.sub(r'("(?:created|modified)": ")\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?"', r'\1<time>"', text)
        text = re.sub(r"_last_builds(\\\\|/|\\)[0-9a-f]{16}", "_last_builds/<key>", text)  # the key is made from the script's path
        text = re.sub(r"\.alphabetize-\d+-", ".alphabetize-<process>-", text)
        text = re.sub(r'("VariantId": ?"|"variant_id": ?")[0-9a-f-]{36}"', r'\1<guid>"', text)
        return text

    def call(self, tool, args):
        start = time.perf_counter()
        err, v = self.client.call(tool, **self.fill(args))
        return err, v, time.perf_counter() - start

    def files(self):
        """Everything in the folder, as {name: [contents]}: more than one backup can have the same name without its time."""
        out = defaultdict(list)
        for p in sorted(self.root.rglob("*")):
            if self.link in p.parents or p == self.link or not p.is_file() or p.suffix == ".lock":
                continue
            data = p.read_bytes()
            if p.name == "playlist-waiting.json":
                data = json.dumps(json.loads(data)).encode()
            if p.suffix.lower() in (".json", ".lua", ".rvt", ".txt"):
                data = self.clean(data.decode("utf-8", "replace")).encode()
            out[self.clean(str(p.relative_to(self.root)))].append(data)
        return {k: sorted(v) for k, v in out.items()}


def show(v):
    return json.dumps(v, ensure_ascii=False)[:600]


def first_difference(a, b, path=""):
    if type(a) is type(b) and isinstance(a, dict):
        if list(a) != list(b):
            return f"{path}: keys {list(a)} / {list(b)}"
        return next((d for k in a if (d := first_difference(a[k], b[k], f"{path}.{k}"))), None)
    if type(a) is type(b) and isinstance(a, list) and len(a) == len(b):
        return next((d for i, (x, y) in enumerate(zip(a, b)) if (d := first_difference(x, y, f"{path}[{i}]"))), None)
    if path.endswith(".error") and isinstance(a, str) and isinstance(b, str) and DIFFERENT.search(a):
        return None
    return None if type(a) is type(b) and a == b else f"{path}: {show(a)}\n         {show(b)}"


def both(tool, _view=None, _fixed=None, **args):
    """Calls a tool on both sides and compares. _fixed: what was wrong in the Python. Returns what this side's answer was."""
    global compared
    compared += 1
    a, b = pool.map(lambda s: s.call(tool, args), sides)
    for side, r in enumerate((a, b)):
        times[tool][side].append(r[2])
    (err_a, va, _), (err_b, vb, _) = a, b
    if _view:
        va, vb = _view(va), _view(vb)
    ca, cb = (json.loads(s.clean(json.dumps(v, ensure_ascii=False))) for s, v in zip(sides, (va, vb)))
    if err_a and err_b and ca != cb and isinstance(ca, dict) and isinstance(cb, dict) and DIFFERENT.search(str(ca.get("error"))):
        return err_b, b[1]
    diff = f"error {err_a} / {err_b}: {show(ca)}\n         {show(cb)}" if err_a != err_b else first_difference(ca, cb)
    if _fixed and not opts.self:
        fixes.append(_fixed)
        diff = None if diff else f"supposed to be fixed: {_fixed}"
    if diff:
        failures.append(tool)
        print(f"  FAIL {tool}({show(args)[:300]})\n         {diff}")
    return err_b, b[1]


def same_files(what):
    a, b = (s.files() for s in sides)
    wrong = [f"only in one: {k}" for k in sorted(a.keys() ^ b.keys())] + [k for k in sorted(a.keys() & b.keys()) if a[k] != b[k]]
    print(f"  {'FAIL' if wrong else 'ok  '} {what}: {sum(map(len, b.values()))} files, " + ("the same" if not wrong else f"{len(wrong)} differ: {wrong[:6]}"))
    if wrong:
        failures.append(what)
        for k in [k for k in wrong if k in a][:3]:
            for x, y in zip(a[k], b[k]):
                if x != y:
                    at = next((i for i, (p, q) in enumerate(zip(x, y)) if p != q), min(len(x), len(y)))
                    print(f"         {k}: {len(x)} / {len(y)} bytes, first at {at}: {x[max(0, at - 30):at + 50]!r}\n         {y[max(0, at - 30):at + 50]!r}")


def put(source, *names):
    """Copies a file to the same place on both sides, with the same time."""
    for s in sides:
        for n in names:
            to = Path(s.fill(n))
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, to)


def write(name, data):
    for s in sides:
        p = Path(s.fill(name))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data if isinstance(data, bytes) else s.fill(data).encode("utf-8"))


def stock(kind, pattern):
    return sorted((MCC / ("game_variants" if kind == "g" else "map_variants")).glob(pattern))


# --- the parts ---------------------------------------------------------------------------------

def part_protocol():
    """What an AI app sees when it connects, and calls that are wrong."""
    for method, params in (("tools/list", {}), ("ping", {}), ("initialize", {"protocolVersion": "2024-11-05"}), ("initialize", {"protocolVersion": "1999"})):
        a, b = (s.client.request(method, params) for s in sides)
        for r in (a, b):
            if method == "initialize":
                r["serverInfo"].pop("version")
                r["instructions"] = re.sub(r"agents: .*AGENTS.md", "agents: <guide>", r["instructions"])
        diff = first_difference(a, b)
        print(f"  {'FAIL' if diff else 'ok  '} {method} {diff or ''}")
        if diff:
            failures.append(method)
    for method, params in (("nope", {}), ("tools/call", {"name": "nope"})):
        got = []
        for s in sides:
            try:
                got.append(s.client.request(method, params))
            except RuntimeError as e:
                got.append(str(e))
        if got[0] != got[1]:
            failures.append(method)
            print("  FAIL", method, got)
    for raw in ("not json", '{"jsonrpc":"2.0","method":"notifications/initialized"}\n{"jsonrpc":"2.0","id":"text","method":"ping"}',
                '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"mcc_read_playlist"}}'):
        got = []
        for s in sides:
            s.client.p.stdin.write(raw + "\n")
            s.client.p.stdin.flush()
            got.append(json.loads(s.clean(s.client.p.stdout.readline())))
        if got[0] != got[1]:
            failures.append(raw)
            print("  FAIL", raw, got)
    both("rvt_compile")
    both("rvt_compile", variant="x", nonsense=1)
    both("mcc_read_strings", path="nowhere.bin")
    both("rvt_variant_info", variant="nowhere")
    both("rvt_settings_schema")
    for section in ("general", "metadata", "script.options", "map_and_game.base_player_traits", "script.nope", "nope"):
        both("rvt_settings_schema", section=section)


def part_strings():
    """Titles, descriptions, damage, repair and names, on every file there is."""
    files = [(p, "{root}/mcc/haloreach/game_variants/") for p in stock("g", "*.bin")] + [(p, "{root}/mcc/haloreach/map_variants/") for p in stock("m", "*.mvar")]
    for kind, sub in (("GameType", "*"), ("Map", "*")):
        for folder in LOCALLOW.glob("LocalFiles/*/HaloReach/" + kind):
            files += [(p, "{reach}/" + kind + "/") for p in folder.glob(sub) if p.is_file()]
    recent = [p for p in (LOCALLOW / "Temporary/UserContent/HaloReach/Map").glob("*.mvar")]
    files += [(p, "{root}/profile/AppData/LocalLow/MCC/Temporary/UserContent/HaloReach/Map/") for p in recent]
    for p, to in files:
        put(p, to + p.name)
    print(f"  {len(files)} files")
    healthy = stock("m", "*.mvar")[0].read_bytes()
    for name, data in {"empty.bin": b"", "short.mvar": healthy[:200], "header only.mvar": healthy[:0x2F0], "moved.mvar": healthy[:700] + b"\0\0" + healthy[700:],
                       "no end.mvar": healthy.replace(b"_eof", b"_xxx"), "grown.mvar": healthy[:5000] + bytes(20) + healthy[5000:], "shrunk.mvar": healthy[:-500][:20000] + healthy[20012:],
                       "text.bin": b"hello " * 300, "bad title.bin": healthy[:0xC0] + b"\x00\xd8" * 128 + healthy[0x1C0:]}.items():
        write("{reach}/Map/" + name, data)
    for kind in ("gametypes", "maps"):
        for where in ("built_in", "saved", "recents", "downloaded", "workspace", "{reach}/Map", "nowhere"):
            both("mcc_list_files", kind=kind, location=where)
        both("mcc_list_files", kind=kind, location="built_in", filter="SLAYER")
    names = sorted({(to + p.name) for p, to in files if "map_variants" in to or "{reach}" in to}) + [f"{{reach}}/Map/{n}" for n in
             ("empty.bin", "short.mvar", "header only.mvar", "moved.mvar", "no end.mvar", "grown.mvar", "shrunk.mvar", "text.bin", "bad title.bin")]
    rng = random.Random(2)
    texts = ["A", "Agent Test \u2713 \u2764", "Exactly thirty-two characters...", "\u65e5\u672c\u8a9e", "Emoji \U0001f600 here", "same", "  spaces  ", "x" * 33, "", "tab\there"]
    for i, n in enumerate(names):
        both("mcc_repair_file", path=n, dry_run=True)
        both("mcc_set_strings", path=n, **({"title": rng.choice(texts)} if i % 3 else {}), **({"description": rng.choice(texts) * rng.choice((1, 1, 3))} if i % 2 or not i % 3 else {}))
    for n in ("shrunk", "grown", "moved", "no end"):
        both("mcc_repair_file", path=f"{{reach}}/Map/{n}.mvar")
    for n in names[:20]:
        both("mcc_set_strings", path=n, title="Zebra", description="Second change")
        both("mcc_read_strings", path=n)
    both("mcc_set_strings", path="{root}/mcc/haloreach/game_variants/slayer_054.bin", title="Mine")
    both("mcc_set_strings", path=names[0])
    both("mcc_set_strings", path="{root}/missing.bin", title="x")
    same_files("after changing them")


def part_names():
    """Renaming, alphabetizing, backups and going back."""
    maps = stock("m", "*.mvar")[:6]
    for i, (p, name) in enumerate(zip(maps * 3, ("zzz", "Beta", "Alpha", "Alpha(1)", "Same 2026-01-01 1200", "Same", "x1", "x2", "x3", "zz old", "case", "\u00c9t\u00e9"))):
        put(p, f"{{root}}/names/{name}.mvar")
        both("mcc_set_strings", path=f"{{root}}/names/{name}.mvar", title=("Alpha", "Alpha", "Beta", "Alpha", "Same", "Same", "Same", 'Slash / "q" <b>?', "  Trim. ", "Old", "CASE", "\u00c9t\u00e9 2")[i])
        for s in sides:
            os.utime(s.root / f"names/{name}.mvar", (1_700_000_000 + i * 7_000_000, 1_700_000_000 + i * 7_000_000))
    both("mcc_alphabetize", locations=[], folders=["{root}/names"])
    _, v = both("mcc_alphabetize", locations=[], folders=["{root}/names"], dry_run=False)
    same_files("alphabetized")
    both("mcc_alphabetize", locations=[], folders=["{root}/names"], dry_run=False)
    both("mcc_alphabetize_folder", folder="{root}/names", prefix="PI - ", dry_run=False)
    both("mcc_alphabetize_folder", folder="{root}/names", prefix="PI - ")
    both("mcc_alphabetize_folder", folder="saved")
    both("mcc_alphabetize_folder", folder="saved", kind="maps")
    both("mcc_alphabetize_folder", folder="nowhere")
    both("mcc_alphabetize", locations=["saved", "built_in"], official_first=True)
    both("mcc_alphabetize", locations=["built_in"], kinds=["maps"], official_first=True, dry_run=False)
    both("mcc_alphabetize", locations=["built_in"], dry_run=False)
    both("mcc_alphabetize", locations=[])
    same_files("and in MCC's folders")
    for new, more in (("New name.mvar", {}), ("other.txt", {}), ("a/b.mvar", {}), ("", {}), ("Taken.mvar", {}), ("Taken.mvar", {"overwrite": True})):
        put(maps[0], "{root}/names/One.mvar")
        put(maps[1], "{root}/names/Taken.mvar")
        both("mcc_rename_file", path="{root}/names/One.mvar", new_name=new, **more)
    both("mcc_rename_file", path="{root}/names/One.mvar", new_name="ONE.mvar")
    both("mcc_rename_file", path="{root}/mcc/haloreach/map_variants/" + maps[0].name, new_name="x.mvar")
    time.sleep(1.1)
    listed = [s.client.call("mcc_list_backups", limit=500)[1]["backups"] for s in sides]
    kinds = [sorted(b["operation"] for b in l) for l in listed]
    if kinds[0] != kinds[1]:
        failures.append("backups")
        print("  FAIL backups", kinds)
    # Go back through every rename, newest first, on each side's own list.
    for op in ("alphabetize", "rename"):
        ids = [[b["id"] for b in l if b["operation"] == op] for l in listed]
        for pair in zip(*ids):
            results = [s.client.call("mcc_restore_backup", backup_id=i) for s, i in zip(sides, pair)]
            cleaned = [json.loads(s.clean(json.dumps(r, ensure_ascii=False))) for s, r in zip(sides, results)]
            if cleaned[0] != cleaned[1]:
                failures.append("restore")
                print("  FAIL restore", first_difference(*cleaned))
            time.sleep(1.05)
    same_files("all undone")
    both("mcc_restore_backup", backup_id="nope")
    both("mcc_list_backups", limit=3)
    both("mcc_list_backups", script="x")


SCRIPT = """for each player do
   current_player.score += 1
   if current_player.score > 5 then
      current_player.score = 0
   end
end
"""
FANCY = """alias w = script_widget[2]
-- script_widget[9]
--[[ script_traits[7]
]]
for each player do
   w.set_visibility(current_player, true)
   current_player.apply_traits(script_traits[1])
   if script_option[1] == 1 then
      current_player.script_stat[0] += 1
   end
end
for each object with label "zone_a" do
   current_object.set_shape(sphere, 5)
end
for each object with label 3 do
   current_object.delete()
end
"""


def part_gametypes():
    """Compiling, settings, projects and everything else that goes through ReachVariantTool."""
    for p in stock("g", "*_054.bin"):
        put(p, "{root}/mcc/haloreach/game_variants/" + p.name)
    for name in ("slayer_054.bin", "koth_054.bin", "slayer_054", "{root}/nowhere.bin", "00_basic_editing_054.bin"):
        both("rvt_variant_info", variant=name)
        both("rvt_get_settings", variant=name)
        both("rvt_decompile", variant=name)
    both("rvt_get_settings", variant="koth_054.bin", sections=["*"])
    both("rvt_get_settings", variant="koth_054.bin", sections=["general", "script.options", "map_and_game.base_player_traits", "format_version"], save_to="{root}/out/deep/koth.json")
    both("rvt_get_settings", variant="koth_054.bin", sections=["general.nope"])
    both("rvt_decompile", variant="koth_054.bin", output_file="{root}/out/koth.lua")
    both("rvt_new_gametype", base="slayer_054.bin", name="My Mode", title="My Mode \u2713", description="Made by a test")
    both("rvt_new_gametype", base="slayer_054.bin", name="My Mode")
    both("rvt_new_gametype", base="slayer_054.bin", name="My Mode", overwrite=True)
    both("rvt_new_gametype", base="slayer_054.bin", name="slayer_054", location="built_in")
    both("rvt_new_gametype", base="slayer_054.bin", name='In: "MCC".', location="built_in", title="T")
    both("rvt_new_gametype", base="slayer_054.bin", name="Saved one", location="saved")
    both("rvt_new_gametype", base="slayer_054.bin", name="???")
    both("rvt_new_gametype", base="slayer_054.bin", name="x", folder="relative")
    both("rvt_new_gametype", base="slayer_054.bin", name="x", folder="{root}/made/here")
    both("rvt_new_gametype", base="slayer_054.bin", name="x", title="t" * 200)
    same_files("new gametypes")
    both("rvt_set_settings", variant="My Mode", settings={"general": {"score_to_win": 50}, "respawn": {"respawn_time": 3}})
    both("rvt_set_settings", variant="My Mode", settings={"general": {"score_to_win": 70000, "bogus": 1}})
    both("rvt_set_settings", variant="My Mode", settings='{"general": {"score_to_win": 25,}, /* why */ }')
    both("rvt_set_settings", variant="My Mode", settings="{nope")
    both("rvt_set_settings", variant="My Mode")
    both("rvt_set_settings", variant="slayer_054.bin", settings={"general": {"score_to_win": 5}})
    write("{root}/out/patch.json", '{\r\n  // comment\r\n  "metadata": {"title": "From a file"},\r\n}\r\n')
    both("rvt_set_settings", variant="My Mode", settings_file="{root}/out/patch.json", output="Second")
    both("rvt_set_settings", variant="My Mode", settings_file="{root}/out/patch.json", settings={})
    both("rvt_set_settings", variant="My Mode", settings_file="{root}/out/missing.json")
    both("rvt_copy_settings", source="koth_054.bin", target="My Mode", sections=["map_and_game.base_player_traits", "loadouts"])
    both("rvt_copy_settings", source="koth_054.bin", target="My Mode", output="{root}/out/copied.bin")
    both("rvt_compare", a="koth_054.bin", b="{root}/out/copied.bin")
    both("rvt_compare", a="koth_054.bin", b="slayer_054.bin")
    both("rvt_compare", a="koth_054.bin", b="koth_054.bin")
    same_files("settings")
    write("{root}/scripts/Good.lua", SCRIPT)
    write("{root}/scripts/Fancy.rvt", FANCY)
    write("{root}/scripts/Bad.lua", "for each player do\n   nonsense.here()\nend\n")
    both("rvt_compile", variant="My Mode", script=SCRIPT, check_only=True)
    both("rvt_compile", variant="slayer_054.bin", script=SCRIPT, check_only=True)
    both("rvt_compile", variant="slayer_054.bin", script=SCRIPT)
    for inline in (None, True, False):
        both("rvt_compile", variant="My Mode", script_file="{root}/scripts/Good.lua", **({} if inline is None else {"inline_ifs": inline}))
        time.sleep(1.05)
    both("rvt_compile", variant="My Mode", script_file="{root}/scripts/Good.lua", settings_file="{root}/out/patch.json", output="{root}/out/Built.bin")
    time.sleep(1.05)
    both("rvt_compile", variant="My Mode", script_file="{root}/scripts/Good.lua", settings_file="{root}/out/patch.json", output="{root}/out/Built.bin", hot_reload=True)
    both("rvt_compile", variant="My Mode", script_file="{root}/scripts/Bad.lua")
    both("rvt_compile", variant="My Mode", script_file="{root}/scripts/Fancy.rvt")
    both("rvt_compile", variant="My Mode", script_file="{root}/scripts/missing.lua")
    both("rvt_compile", variant="My Mode", script_file="{root}/scripts/Good.lua", script="x")
    both("mcc_list_backups", script="{root}/scripts/Good.lua", output="{root}/out/Built.bin")
    same_files("builds")
    both("rvt_fit_script", variant="My Mode", script_file="{root}/scripts/Fancy.rvt", check_only=True)
    both("rvt_fit_script", variant="My Mode", script_file="{root}/scripts/Fancy.rvt", clear=True, output="{root}/out/Fitted.bin")
    both("rvt_fit_script", variant="My Mode", script_file="{root}/scripts/Fancy.rvt", donors=["gone", "koth_054.bin", "{root}/out/Fitted.bin"], output="{root}/out/Donor.bin")
    both("rvt_fit_script", variant="My Mode", script_file="{root}/scripts/Good.lua", clear=True, check_only=True)
    both("rvt_fit_script", variant="My Mode", script_file="{root}/scripts/Bad.lua")
    both("rvt_fit_script", variant="My Mode", script_file="{root}/scripts/missing.lua")
    same_files("fitted scripts")
    both("rvt_make_forge_copy", variant="My Mode")
    both("rvt_make_forge_copy", variant="My Mode")
    both("rvt_make_forge_copy", variant="My Mode", title="A title of my own", output="{root}/out/Forge.bin")
    both("rvt_make_forge_copy", variant="{root}/out/Forge.bin")
    both("rvt_make_forge_copy", variant="My Mode", title="x" * 33)
    both("rvt_make_forge_copy", variant="My Mode", output="My Mode")
    same_files("Forge copies")
    both("rvt_create_project", variant="My Mode", script_file="{root}/scripts/Good.lua", folder="{root}/projects/One & two", inline_ifs=False, add_to_vscode=True)
    both("rvt_create_project", variant="My Mode", script_file="{root}/scripts/Good.lua", folder="{root}/projects/One & two")
    both("rvt_create_project", variant="My Mode", script_file="{root}/scripts/Good.lua", folder="{root}/projects/One & two", overwrite=True)
    both("rvt_create_project", variant="koth_054.bin", folder="{root}/projects/koth")
    both("rvt_create_project", variant="koth_054.bin", folder="relative project", name="My: Koth ")
    both("rvt_create_project", variant="koth_054.bin", folder="{root}/projects/koth2", name="koth_054")
    both("rvt_create_project", variant="{reach}/GameType/Saved one.bin", folder="{root}/projects/linked", name="Linked")
    both("rvt_create_project", variant="My Mode", script_file="{root}/scripts/Bad.lua", settings_file="{root}/out/patch.json")
    both("rvt_create_project", variant="My Mode", script_file="{root}/scripts/Fancy.rvt")
    both("rvt_create_project", variant="My Mode")
    both("rvt_create_project", variant="My Mode", folder="{root}/scripts/Good.lua")
    same_files("projects")
    both("rvt_hot_reload", variant="My Mode", keep_named_copy=True)
    both("rvt_hot_reload", variant="koth_054.bin")
    write("{root}/out/fake.bin", b"not a gametype" * 100)
    both("rvt_hot_reload", variant="{root}/out/fake.bin")
    both("rvt_variant_info", variant="{root}/out/fake.bin")
    both("rvt_install_gametype", variant="My Mode")
    both("rvt_install_gametype", variant="My Mode")
    both("rvt_install_gametype", variant="My Mode", overwrite=True, _fixed="a gametype that's already in the saved folder can be installed again")
    both("rvt_install_gametype", variant="My Mode", file_name="Other: name")
    both("mcc_author")
    same_files("hot reload and install")
    times_differ = lambda v: {k: x for k, x in v.items() if k != "x"}
    for s in sides:  # with a profile that has an Xbox ID, files get the user as author
        s.client.close()
        shutil.rmtree(s.reach.parent)
        s.reach = s.root / "profile/AppData/LocalLow/MCC/LocalFiles/0009000000000abc/HaloReach"
        (s.reach / "GameType").mkdir(parents=True)
        s.start()
    mine = bytearray(stock("g", "koth_054.bin")[0].read_bytes())
    mine[0x9C + 8:0x9C + 32] = (0x0009000000000ABC).to_bytes(8, "little") + b"Tester".ljust(16, b"\0")
    write("{reach}/GameType/saved in MCC.bin", bytes(mine))
    both("mcc_author")

    def undated(v):
        return json.loads(re.sub(r'"timestamp": \d{9,}', '"timestamp": "now"', json.dumps(v)))
    both("rvt_new_gametype", base="slayer_054.bin", name="Authored")
    both("rvt_get_settings", variant="Authored", sections=["metadata"], _view=undated)
    write("{root}/out/author.json", json.dumps({"metadata": {"created_by": {"xuid": "0x0009000000000ABC", "name": "Given"}}}))
    write("{root}/out/other.json", json.dumps({"metadata": {"created_by": {"xuid": "0x0009000000000DEF", "name": "Someone"}}}))
    for settings in ({}, {"settings_file": "{root}/out/author.json"}, {"settings_file": "{root}/out/other.json"}):
        for variant in ("Authored", "koth_054.bin"):
            both("rvt_compile", variant=variant, script_file="{root}/scripts/Good.lua", output="{root}/out/By me.bin", **settings)
            both("rvt_get_settings", variant="{root}/out/By me.bin", sections=["metadata"], _view=undated)


def part_playlists():
    """MCC's playlist, with MCC open and closed."""
    for p in stock("g", "*_054.bin")[:4]:
        put(p, "{root}/mcc/haloreach/game_variants/" + p.name)
    for i, p in enumerate(stock("m", "*.mvar")[:4]):
        put(p, f"{{reach}}/Map/map {i}.mvar", "{root}/mcc/haloreach/map_variants/" + p.name)
    put(stock("g", "koth_054.bin")[0], "{reach}/GameType/0a1b2c3d-0000-1111-2222-333344445555.bin")
    g = [f"{{root}}/mcc/haloreach/game_variants/{p.name}" for p in stock("g", "*_054.bin")[:4]] + ["{reach}/GameType/0a1b2c3d-0000-1111-2222-333344445555.bin"]
    m = [f"{{reach}}/Map/map {i}.mvar" for i in range(4)]
    both("mcc_read_playlist")
    both("mcc_fix_playlist")
    entries = [{"name": "One", "variant_id": "00000000-0000-0000-0000-000000000001", "gametype": g[0], "maps": [m[0], {"path": m[1], "count": 3}, m[0]]}, {"gametype": g[1], "maps": [m[2]], "variant_id": "2"}, {"gametype": g[4], "maps": [m[3]], "variant_id": "3", "name": "\u00c9t\u00e9 \u2713"}]
    both("mcc_set_playlist", entries=entries)
    both("mcc_read_playlist")
    for bad in ([{"gametype": g[0], "maps": []}], [{"maps": [m[0]]}], [{"gametype": m[0], "maps": [m[0]]}], [{"gametype": g[0], "maps": [g[0]]}],
                [{"gametype": g[0], "maps": [{"path": m[0], "count": 100}]}], [{"gametype": g[0], "maps": [m[0]], "name": "x" * 16}]):
        both("mcc_set_playlist", entries=bad)
    both("mcc_set_playlist")
    both("mcc_set_playlist", cancel_waiting=True)
    both("mcc_rename_file", path=m[0], new_name="moved.mvar")
    both("mcc_read_playlist")
    for s in sides:
        s.reach.joinpath("Map/moved.mvar").rename(s.reach / "Map/lost.mvar")
    both("mcc_read_playlist")
    for s in sides:
        s.reach.joinpath("Map/lost.mvar").rename(s.reach / "Map/map 0.mvar")
    both("mcc_read_playlist")
    both("mcc_alphabetize", locations=["saved"], kinds=["maps"], dry_run=False)
    both("mcc_read_playlist")
    same_files("playlist, MCC closed")
    for s in sides:
        (s.root / "mcc is open").write_text("")
    both("mcc_set_playlist", entries=[{"name": "Waits", "variant_id": "4", "gametype": g[2], "maps": [m[1]]}])
    _, v = both("mcc_list_files", kind="maps", location="saved")
    both("mcc_set_playlist", entries=[{"name": "Waits", "variant_id": "4", "gametype": g[2], "maps": [v["files"][0]["path"].replace(str(sides[1].root), "{root}")]}])
    both("mcc_read_playlist")
    both("mcc_rename_file", path=v["files"][0]["path"].replace(str(sides[1].root), "{root}"), new_name="while open.mvar")
    both("mcc_read_playlist")
    same_files("waiting for MCC to close")
    for s in sides:
        (s.root / "mcc is open").unlink()
    end = time.time() + 15
    while time.time() < end and any((s.root / "profile/AppData/LocalLow/Reach Workshop/playlist-waiting.json").exists() for s in sides):
        time.sleep(0.3)
    time.sleep(1.5)
    both("mcc_read_playlist")
    same_files("put in place after it closed")


def random_object(rng, items):
    o = {"item": rng.choice(items), "x": round(rng.uniform(-60, 60), rng.choice((0, 1, 5))), "y": rng.uniform(-60, 60), "z": rng.uniform(20, 80)}
    for k, make in {"yaw": lambda: rng.uniform(-360, 360), "pitch": lambda: rng.uniform(-90, 90), "roll": lambda: rng.uniform(-180, 180), "label": lambda: rng.choice(("a", "B", "caf\u00e9", "long label name", None, "", f"n{rng.randrange(60)}")),
                    "sequence": lambda: rng.randint(-100, 100), "team": lambda: rng.choice(("red", "Blue", "none", None, "neutral")), "color": lambda: rng.choice(("gold", "team", None, "pink")),
                    "physics": lambda: rng.choice(("normal", "fixed", "phased")), "symmetry": lambda: rng.choice(("both", "never", "symmetric", "asymmetric")), "at_start": lambda: rng.random() < 0.5,
                    "respawn": lambda: rng.randint(0, 255), "shape": lambda: rng.choice((None, "none", {"type": "sphere", "radius": rng.uniform(0, 200)}, {"type": "cylinder", "radius": 3, "top": rng.uniform(0, 50), "bottom": 0},
                                                                                          {"type": "box", "width": 1.5, "length": rng.uniform(0, 200), "top": 200, "bottom": 0.05}))}.items():
        if rng.random() < 0.4:
            o[k] = make()
    return o


def part_maps():
    """Making, changing and describing maps, with a few hundred random objects."""
    for p in stock("m", "*.mvar"):
        put(p, "{root}/mcc/haloreach/map_variants/" + p.name)
    for folder in LOCALLOW.glob("LocalFiles/*/HaloReach/Map"):
        for p in folder.glob("*.mvar"):
            put(p, "{reach}/Map/" + p.name)
    for p in stock("g", "*_054.bin"):
        put(p, "{root}/mcc/haloreach/game_variants/" + p.name)
    both("map_items", map="Forge World")
    both("map_items", map="Sword Base", filter="Rifle")
    both("map_items", map="nowhere")
    for p in stock("m", "*.mvar"):
        both("map_info", map=p.name)
    for name in sorted(p.name for p in (sides[1].reach / "Map").glob("*.mvar")):
        both("map_info", map="{reach}/Map/" + name, where={"all": True}, limit=700)
    both("map_info", map="hr_forgeWorld_hemorrhage", where={"team": "red"})
    both("map_info", map="hr_forgeWorld_hemorrhage", where={"item": "spawn", "team": "blue", "sequence": 1}, limit=3)
    both("map_info", map="hr_forgeWorld_hemorrhage", where={"sequence": 0}, limit=3, _fixed="objects with sequence 0 can be found")
    for where in ({"slots": [1, 9999]}, {"slots": [3, 1]}, {"nope": 1}, {"label": "none such"}, {"label": None}, [1]):
        both("map_info", map="hr_forgeWorld_hemorrhage", where=where)
    both("map_new", base="forge world", name="Empty")
    both("map_new", base="Forge World", name="Empty")
    both("map_new", base="Sword Base", name="Sword", title="A title", description="Words", location="saved")
    both("map_new", base="hr_forgeWorld_hemorrhage.mvar", name="Copy.mvar")
    both("map_new", base="hr_forgeWorld_hemorrhage.mvar", name="Cleared", clear=True, location="built_in")
    both("map_new", base="nowhere", name="x")
    both("map_new", base="Forge World", name="x", title="t" * 33)
    same_files("new maps")
    rng = random.Random(4)
    items = [i for i in sides[1].client.call("map_items", map="Forge World")[1]["items"]]
    for n in range(12):
        both("map_edit", map="Empty", add=[random_object(rng, items) for _ in range(rng.choice((1, 5, 40)))], **({"output": f"Random {n}", "overwrite": True} if n % 3 == 0 else {}))
    for n in range(12):
        _, info = both("map_info", map="Empty", where={"all": True}, limit=700)
        some = rng.sample(info["listed"], 6)
        change = [{"where": {"slots": [o["slot"]]}, "set": {k: v for k, v in random_object(rng, items).items() if k != "item" and rng.random() < 0.6}, "move": {"x": rng.uniform(-1, 1), "z": 0.5}} for o in some[:4]]
        both("map_edit", map="Empty", change=change + [{"where": {"team": "red"}, "set": {"respawn": n}}], remove=[{"slots": [some[4]["slot"]]}, {"label": some[5].get("label", "no label")}])
    both("map_edit", map="Empty", title="New \u2713", description="Other")
    both("map_edit", map="Empty", title="Same labels", add=[{"item": items[0], "x": 0, "y": 0, "z": 50, "label": "A"}, {"item": items[0], "x": 0, "y": 0, "z": 50, "label": "b"}])
    write("{root}/changes.json", '{"add": [{"item": "sniper_rifle", "x": 1, "y": 2, "z": 50, "spare_clips": 3},], // more\n "remove": [{"sequence": 5}]}')
    both("map_edit", map="Empty", changes_file="{root}/changes.json")
    both("map_edit", map="Copy", remove=[{"all": True}], output="{root}/gone.mvar")
    good = {"item": "spawning_respawn", "x": 0, "y": 0, "z": 50}
    for bad in ({"add": [{"item": "obj_", "x": 0, "y": 0}]}, {"add": [{**good, "item": "nonsense"}]}, {"add": [{**good, "x": 1e6}]}, {"add": [{**good, "x": "1"}]}, {"add": [{"x": 1}]}, {"add": [{**good, "lable": 1, "zz": 2}]},
                {"add": [{**good, "sequence": 1.5}]}, {"add": [{**good, "sequence": True}]}, {"add": [{**good, "team": "plaid"}]}, {"add": [{**good, "drop_from": 3}]}, {"add": [{**good, "spare_clips": 3}]}, {"add": [{**good, "channel": 3}]},
                {"add": [{**good, "shape": {"type": "box"}}]}, {"add": [{**good, "shape": {"type": "sphere", "radius": 201}}]}, {"add": [{**good, "shape": 4}]}, {"add": [{**good, "at_start": 1}]}, {"add": [{**good, "respawn": 256}]},
                {"change": [{"where": {"all": True}, "set": {"item": "x"}}]}, {"change": [{"set": {}}]}, {"change": [{"where": {"all": True}, "move": {"w": 1}}]}, {"change": [{"where": {"slots": [0]}, "set": {"z": -9999}}]},
                {"remove": [{}]}, {"remove": [{"all": True}], "title": ""}, {"add": [good] * 700}, {}, {"title": "x", "changes_file": "{root}/none.json"}, {"add": [good], "changes_file": "{root}/none.json"}):
        both("map_edit", map="Empty", **bad)
    both("map_edit", map="hr_forgeWorld_hemorrhage.mvar", title="Mine")
    both("map_edit", map="hr_forgeWorld_hemorrhage.mvar", title="Mine", check_only=True)
    same_files("edited maps")
    both("map_edit", map="Empty", add=[{"item": "spawning_respawn", "x": -47, "y": -206}, {"item": "spawning_initial", "x": -45, "y": -206, "drop_from": 20}])
    same_files("objects on the ground")


def part_checks():
    """map_check on real maps against real gametypes, and pictures."""
    own = MCC / "hopper_map_variants"
    maps = [p for p in stock("m", "*.mvar")] + sorted(own.glob("*.mvar"))[::9]
    for folder in LOCALLOW.glob("LocalFiles/*/HaloReach/Map"):
        maps += list(folder.glob("*.mvar"))
    for p in maps:
        put(p, "{root}/check/" + p.name)
    for p in stock("g", "*_054.bin"):
        put(p, "{root}/mcc/haloreach/game_variants/" + p.name)
    games = ["slayer_054.bin", "koth_054.bin", "00_basic_editing_054.bin"] + [p.name for p in stock("g", "*_054.bin") if "invasion" in p.name or "ctf" in p.name][:2]
    for i, p in enumerate(maps):
        both("map_check", map="{root}/check/" + p.name, gametype=games[i % len(games)])
    print(f"  {len(maps)} maps checked")
    put(stock("m", "*.mvar")[0], "{root}/workspace/Seen.mvar")
    both("map_picture", map="Seen", size=[320, 180])
    both("map_picture", map="Seen", camera=[0, 0, 50.123], look_at=[10, 10, 0], output="deep/seen", size=[320, 180])
    both("map_picture", map="Seen", camera=[0, 0])
    both("map_open", map=stock("m", "hr_*.mvar")[0].name)


def part_bungie():
    """Bungie's scripts: a made-up Editing Kit, then the real one if it's here."""
    base = "{root}/kit/data/multiplayer/megalo/"
    write(base + "koth.txt", ("".join(f"; line {i}\n" for i in range(1, 401)) + "trigger hill_object\n\taction Navpoint_Set_Icon current_object king\nend\n").encode("utf-16"))
    write(base + "simple/koth/1.txt", b"\xef\xbb\xbftrigger player\r\n\taction navpoint_set_icon current_player king ; caf\xc3\xa9\r\nend\r\n")
    write(base + "many.txt", "action navpoint_set_icon a king\n\n\n\n\n\n" * 30)
    write(base + "includes/i.txt", "x\n")
    write(base + "strings/english/s.txt", "navpoint\n")
    write(base + "strings/french/s.txt", "navpoint\n")
    write(base + "broken/old.txt", "navpoint\n")

    def ask():
        both("rvt_bungie_scripts")
        for words in ("king NAVPOINT_set_icon", "trigger", "  ", "action player", "nothing like this"):
            both("rvt_bungie_scripts", search=words)
            both("rvt_bungie_scripts", search=words, file="koth")
        for file in ("koth", "KOTH.txt", "simple/koth/1", "simple\\koth\\1.txt", "kot", "zzz", "strings/english/s"):
            both("rvt_bungie_scripts", file=file)
            both("rvt_bungie_scripts", file=file, offset=390, limit=5)
    ask()
    real = Path(os.environ.get("REACH_EDITING_KIT") or MCC.parent.parent / "HREK")
    if (real / "data/multiplayer/megalo").is_dir():
        for s in sides:
            s.client.close()
            s.env["REACH_EDITING_KIT"] = str(real)
            s.start()
        ask()


parts = {k[5:]: v for k, v in list(globals().items()) if k.startswith("part_")}
reference = python_server()
started = time.time()
for name in opts.only.split(",") if opts.only else parts:
    print(f"[{name}] {parts[name].__doc__}")
    before, sides = compared, []
    try:
        sides += [Side("py", reference), Side("rs", reference if opts.self else [server_exe()])]
        parts[name]()
        for s in sides:
            s.client.close()
    finally:
        for s in sides:
            s.link.rmdir()  # only the link
            shutil.rmtree(s.root, ignore_errors=True)
    print(f"  {compared - before} calls compared")

shutil.rmtree(tmp, ignore_errors=True)
if opts.times:
    Path(opts.times).write_text(json.dumps(times), encoding="utf-8")
print(f"\n{compared} calls, {time.time() - started:.0f} seconds: " + (f"{len(failures)} differ" if failures else "every answer and every file is the same")
      + "".join(f"\n  except, fixed: {f}" for f in fixes))
sys.exit(1 if failures else 0)
