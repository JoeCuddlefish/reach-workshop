"""Tests rvt_create_project over the MCP protocol. Needs ReachVariantTool and MCC's stock gametypes.

  python tools/tests/test_projects.py

Everything is written to a temp folder. VS Code isn't started: a missing Code.exe is tested here, and the command itself in
mcp/src/projects.rs.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

from mcp_client import Client, mcc as mcc_folder

failures = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


stock = mcc_folder() / "game_variants" / "koth_054.bin"
tmp = Path(tempfile.mkdtemp(prefix="reach-projects-"))
mcc = tmp / "mcc"
built_in = mcc / "haloreach" / "game_variants"
built_in.mkdir(parents=True)
shutil.copyfile(stock, built_in / stock.name)
workspace = tmp / "workspace"
client = Client({"MCC_INSTALL": str(mcc), "USERPROFILE": str(tmp / "profile"), "RVT_MCP_WORKSPACE": str(workspace),
                 "RVT_MCP_BACKUP_DIR": str(tmp / "backups"), "REACH_VSCODE_EXE": str(tmp / "no Code.exe")})
client.initialize()


def files(folder):
    return {p.name: p.read_bytes() for p in Path(folder).iterdir()} if Path(folder).exists() else {}


try:
    print("[a new gametype, made by an AI]")
    err, made = client.call("rvt_new_gametype", base=stock.name, name="My Mode", title="My Mode")
    check(not err and "rvt_create_project" in made["next"], "rvt_new_gametype says what comes next")
    script = tmp / "somewhere" / "My Mode.lua"
    script.parent.mkdir()
    err, _ = client.call("rvt_decompile", variant=made["path"], output_file=str(script))
    home = tmp / "Projects & more" / "My Mode"
    err, p = client.call("rvt_create_project", variant=made["path"], script_file=str(script), folder=str(home), inline_ifs=False, add_to_vscode=True)
    check(not err and p["compiles"], f"made and compiles: {str(p)[:200]}")
    check(sorted(files(home)) == ["My Mode.bin", "My Mode.lua", "My Mode.reach-settings.json", "My Mode.reach.json"], "four files in the folder")
    data = json.loads((home / "My Mode.reach.json").read_text(encoding="utf-8"))
    check(data == {"name": "My Mode", "variant": "My Mode.bin", "script": "My Mode.lua", "settings": "My Mode.reach-settings.json",
                   "output": "My Mode.bin", "inline_ifs": False}, f"project file: {data}")
    check(p["vscode"]["added"] is False and str(home) in p["vscode"]["by_hand"], "no VS Code: says how to add the folder by hand")
    check(Path(made["path"]).is_file() and script.is_file(), "the originals are still there")
    err, r = client.call("rvt_compile", variant=p["gametype"], script_file=p["script"], settings_file=p["settings"], inline_ifs=False)
    check(not err, "builds from the project's files")

    print("[what it refuses]")
    before = files(home)
    err, r = client.call("rvt_create_project", variant=made["path"], script_file=str(script), folder=str(home))
    check(err and "already in" in str(r).lower() and files(home) == before, "a project that exists: nothing changed")
    err, r = client.call("rvt_create_project", variant=made["path"], script_file=str(script), folder=str(home), overwrite=True)
    check(not err and r["backup"] and "vscode" not in r, "overwrite backs up, and VS Code is left alone unless asked for")
    err, r = client.call("rvt_create_project", variant=made["path"], script_file=str(tmp / "missing.lua"), folder=str(tmp / "x"))
    check(err and not (tmp / "x").exists(), "a missing script: no folder made")
    bad = tmp / "bad.json"
    bad.write_text("[1]", encoding="utf-8")
    err, r = client.call("rvt_create_project", variant=made["path"], script_file=str(script), folder=str(tmp / "x"), settings_file=str(bad))
    check(err and not (tmp / "x").exists(), "settings that aren't an object: no folder made")
    err, r = client.call("rvt_create_project", variant=stock.name, folder=str(tmp / "y"), name="koth_054")
    check(err and not (tmp / "y").exists(), "a stock file's name: no folder made")

    print("[gametypes that already have a place]")
    own = built_in / "In MCC.bin"
    shutil.copyfile(stock, own)
    err, r = client.call("rvt_create_project", variant=str(own), folder=str(tmp / "linked"), name="In MCC")
    check(not err and Path(r["gametype"]) == own and sorted(files(tmp / "linked")) == ["In MCC.reach-settings.json", "In MCC.reach.json", "In MCC.rvt"],
          "in MCC's folder: linked where it is, script decompiled")
    err, r = client.call("rvt_create_project", variant=stock.name, folder=str(tmp / "from stock"))
    check(not err and Path(r["gametype"]) == (tmp / "from stock" / "from stock.bin").resolve(), "a stock gametype: copied, never built over")

    print("[a script the user already has]")
    side = tmp / "existing"
    side.mkdir()
    shutil.copyfile(script, side / "Old Mode.lua")
    shutil.copyfile(made["path"], side / "Old Mode.bin")
    patch = '{\n  // only this\n  "general": {"score_to_win": 7}\n}\n'
    (side / "Old Mode.reach-settings.json").write_text(patch, encoding="utf-8")
    err, r = client.call("rvt_create_project", variant=str(side / "Old Mode.bin"), script_file=str(side / "Old Mode.lua"))
    check(not err and (side / "Old Mode.reach-settings.json").read_text(encoding="utf-8") == patch, "linked in place, settings file kept")
    (side / "Broken.lua").write_text("for each player do\n   nonsense.here()\nend\n", encoding="utf-8")
    err, r = client.call("rvt_create_project", variant=str(side / "Old Mode.bin"), script_file=str(side / "Broken.lua"))
    check(not err and r["compiles"] is False and r["problems"]["compile"]["errors"], "a script with mistakes: linked, with the errors")

    print("[earlier builds: the gametype with the script and settings that made it]")
    home = tmp / "builds"
    home.mkdir()
    lua, conf, out = home / "B.lua", home / "B.reach-settings.json", home / "B.bin"
    shutil.copyfile(stock, out)
    original = out.read_bytes()
    bodies, outs = {}, {}

    def build(n):
        lua.write_text(f"-- version {n}\nfor each player do\n   current_player.score = {n}\nend\n", encoding="utf-8")
        conf.write_text(json.dumps({"metadata": {"title": f"Build {n}"}}), encoding="utf-8")
        e, v = client.call("rvt_compile", variant=str(out), script_file=str(lua), settings_file=str(conf), output=str(out), inline_ifs=False)
        assert not e, v
        bodies[n], outs[n] = (lua.read_text(encoding="utf-8"), conf.read_text(encoding="utf-8")), out.read_bytes()
        return v["backup"]

    def builds():
        return client.call("mcc_list_backups", script=str(lua), output=str(out))[1]

    first = build(1)
    b = builds()
    check([x["id"] for x in b["builds"]] == [first] and "build" not in b["builds"][0], "a gametype from before the first build has no script")
    second, third = build(2), build(3)
    b = builds()
    check([x["id"] for x in b["builds"]] == [third, second, first] and len(b["builds"][0]["files"]) == 3, "later ones have all three files")
    check(Path(b["builds"][0]["copies"][str(lua)]).read_text(encoding="utf-8") == bodies[2][0], "the script that made that gametype, not the one that replaced it")

    lua.write_text("for each player do\n   nonsense.here()\nend\n", encoding="utf-8")
    count = len(client.call("mcc_list_backups", limit=500)[1]["backups"])
    err, v = client.call("rvt_compile", variant=str(out), script_file=str(lua), output=str(out))
    check(err and out.read_bytes() == outs[3] and len(client.call("mcc_list_backups", limit=500)[1]["backups"]) == count, "a build that fails leaves no backup")
    client.call("mcc_restore_backup", backup_id=builds()["last_build"]["id"])
    check((lua.read_text(encoding="utf-8"), conf.read_text(encoding="utf-8")) == bodies[3] and out.read_bytes() == outs[3], "back to the last build's script; the gametype stays")

    renamed = home / "Renamed.bin"
    out.rename(renamed)
    err, v = client.call("mcc_restore_backup", backup_id=second, output=str(renamed))
    check(not err and renamed.read_bytes() == outs[1] and lua.read_text(encoding="utf-8") == bodies[1][0] and not out.exists(), "restored under the gametype's new name")
    err, undo = client.call("mcc_restore_backup", backup_id=v["backup_of_state_before_restore"])
    check(not err and renamed.read_bytes() == outs[3] and lua.read_text(encoding="utf-8") == bodies[3][0], "and undone")
    client.call("mcc_restore_backup", backup_id=second, output=str(renamed))
    out = renamed
    again = build(4)
    files_now = {Path(f).name: Path(c).read_text(encoding="utf-8") for f, c in builds()["builds"][0]["copies"].items() if not f.endswith(".bin")}
    check(files_now == {"B.lua": bodies[1][0], "B.reach-settings.json": bodies[1][1]}, "a build after a restore backs up the restored script")
    out.write_bytes(original)
    changed = build(5)
    check("build" not in next(x for x in builds()["builds"] if x["id"] == changed), "a gametype changed by something else isn't paired with the wrong script")
    err, v = client.call("mcc_list_backups", script=str(lua))
    check(err, "script without output is refused")

    print("[settings files from before 0.5.1, with a stat's sort_order one step off]")
    home = tmp / "old settings"
    home.mkdir()
    ctf, lua, conf, out = home / "ctf.bin", home / "C.lua", home / "C.reach-settings.json", home / "C.bin"
    shutil.copyfile(stock.with_name("ctf_054.bin"), ctf)
    client.call("rvt_decompile", variant=str(ctf), output_file=str(lua))
    client.call("rvt_get_settings", variant=str(ctf), sections=["script"], save_to=str(conf))
    now = json.loads(conf.read_text(encoding="utf-8"))
    orders = [s["sort_order"] for s in now["script"]["stats"]]
    check(now["format_version"] == 2 and orders == ["descending", "ignored", "ignored"], f"captures are sorted, as in Bungie's script: {orders}")

    def built(text, **more):
        conf.write_bytes(text.encode("utf-8"))
        out.unlink(missing_ok=True)
        e, v = client.call("rvt_compile", variant=str(ctf), script_file=str(lua), settings_file=str(conf), output=str(out), inline_ifs=False, **more)
        assert not e, v
        return v.get("settings_note"), out.read_bytes() if out.exists() else None

    text = "// \u00e9 mine\n" + json.dumps(now, indent=2, ensure_ascii=False)
    note, right = built(text)
    check(note is None and conf.read_text(encoding="utf-8") == text, "a new file: no note, and left alone")
    before = dict(descending="obsolete_2", ignored="descending", ascending="ignored")
    old = text.replace('"format_version": 2', '"format_version": 1')
    for was, name in (("descending", "\1"), ("ignored", "\2"), ("\1", before["descending"]), ("\2", before["ignored"])):
        old = old.replace(f'"sort_order": "{was}"', f'"sort_order": "{name}"')
    count = len(client.call("mcc_list_backups", limit=500)[1]["backups"])
    note, _ = built(old, check_only=True)
    check(note is None and conf.read_text(encoding="utf-8") == old and len(client.call("mcc_list_backups", limit=500)[1]["backups"]) == count, "a check doesn't change an old file")
    note, bytes_now = built(old)
    check(bytes_now == right, "an old file gives the same gametype")
    check(conf.read_text(encoding="utf-8") == text and '"obsolete_2" became "descending" (script.stats 0)' in note and '"descending" became "ignored" (script.stats 1, 2)' in note, f"and has the right names after a build: {note}")
    saved = client.call("mcc_list_backups", limit=1)[1]["backups"][0]
    check(Path(saved["files"][0]).name == conf.name, f"backed up first: {saved}")
    check(built(conf.read_text(encoding="utf-8")) == (None, right), "the next build has nothing to say")
    note, bytes_now = built('{\n  "script": {"stats": [{"sort_order": "ignored"}, {}, {}]}\n}\n')
    check("as they're written" in note and bytes_now != right and json.loads(conf.read_text(encoding="utf-8"))["format_version"] == 2, "without a version: the names mean what they say, and it says so once")
    err, v = client.call("rvt_set_settings", variant=str(out), settings={"script": {"stats": [{"sort_order": "descending"}, {}, {}]}})
    _, v = client.call("rvt_get_settings", variant=str(out), sections=["script.stats"])
    check(not err and v["script"]["stats"][0]["sort_order"] == "descending", "settings given directly: the names mean what they say")

    print("[the user as author, so MCC doesn't say 343 Industries]")
    err, v = client.call("mcc_author")
    check(err, "no Local Files folder: the Xbox ID isn't known")
    me, other = 0x0009000000000ABC, 0x0009000000000DEF

    def set_author(path, xuid, name, which=(0x78, 0x9C)):
        data = bytearray(path.read_bytes())
        for off in which:
            data[off + 8:off + 32] = xuid.to_bytes(8, "little") + name.encode("latin-1").ljust(16, b"\0")
        path.write_bytes(bytes(data))

    saved = tmp / "profile" / "AppData" / "LocalLow" / "MCC" / "LocalFiles" / f"{me:016x}" / "HaloReach" / "GameType"
    saved.mkdir(parents=True)
    shutil.copyfile(stock, saved / "saved in MCC.bin")
    set_author(saved / "saved in MCC.bin", me, "Tester", which=(0x9C,))
    err, v = client.call("mcc_author")
    check(not err and v["xuid"] == f"0x{me:016X}" and v["gamertag"] == "Tester", "Xbox ID from the folder, gamertag from a saved file")

    def info(path):
        r = client.call("rvt_variant_info", variant=str(path))[1]
        return {k: (int(str(r[k]["xuid"]), 16), r[k]["name"], r[k]["timestamp"]) for k in ("created_by", "modified_by")}

    import time
    place = tmp / "authors"
    place.mkdir()
    err, v = client.call("rvt_new_gametype", base=stock.name, name="Mine", folder=str(place))
    a = info(v["path"])
    check(not err and a["created_by"][:2] == a["modified_by"][:2] == (me, "Tester") and abs(a["created_by"][2] - time.time()) < 300, "a new gametype: creator and editor, now")
    script = place / "Mine.lua"
    script.write_text("for each player do\n   current_player.score = 1\nend\n", encoding="utf-8")
    built = place / "Built.bin"
    client.call("rvt_compile", variant=str(stock), script_file=str(script), output=str(built), inline_ifs=False)
    first = info(built)
    check(first["created_by"][:2] == (me, "Tester"), "a first build into a new file, from a stock gametype: the user made it")
    time.sleep(1.2)
    client.call("rvt_compile", variant=str(stock), script_file=str(script), output=str(built), inline_ifs=False)
    again = info(built)
    check(again["created_by"] == first["created_by"] and again["modified_by"][2] > first["modified_by"][2], "a rebuild keeps the creator and its date, and updates the edit time")
    theirs = place / "Theirs.bin"
    shutil.copyfile(stock, theirs)
    set_author(theirs, other, "Someone")
    client.call("rvt_compile", variant=str(theirs), script_file=str(script), output=str(theirs), inline_ifs=False)
    header = theirs.read_bytes()
    check(int.from_bytes(header[0x78 + 8:0x78 + 16], "little") == other and header[0x9C + 16:0x9C + 32].rstrip(b"\0") == b"Someone", "someone else's gametype is left alone")
finally:
    client.close()

shutil.rmtree(tmp, ignore_errors=True)
print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
