"""Tests that playlist changes wait for MCC to close. Needs MCC's stock gametypes.

  python tools/tests/test_playlists.py

Everything is written to a temp folder. MCC counts as open while a file there exists (REACH_TEST_MCC_OPEN).
"""
import json
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from mcp_client import Client, REPO, mcc as mcc_folder

failures = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


tmp = Path(tempfile.mkdtemp(prefix="reach-playlists-"))
built_in = tmp / "mcc" / "haloreach"
stock_g = sorted((mcc_folder() / "game_variants").glob("*_054.bin"))[:2]
stock_m = sorted((mcc_folder() / "map_variants").glob("*.mvar"))[0]
for kind in ("game_variants", "map_variants"):
    (built_in / kind).mkdir(parents=True)
for g in stock_g:
    shutil.copyfile(g, built_in / "game_variants" / g.name)
profile = tmp / "profile" / "AppData" / "LocalLow" / "MCC" / "LocalFiles" / "0000000000000000"
maps = profile / "HaloReach" / "Map"
maps.mkdir(parents=True)
(profile / "HaloReach" / "GameType").mkdir()
for n in ("one", "two", "three"):
    shutil.copyfile(stock_m, maps / f"{n}.mvar")
mcc = tmp / "mcc is open"
env = {"MCC_INSTALL": str(tmp / "mcc"), "USERPROFILE": str(tmp / "profile"), "RVT_MCP_BACKUP_DIR": str(tmp / "backups"),
       "REACH_TEST_MCC_OPEN": str(mcc)}
client = Client(env)
client.initialize()
playlist = profile / "PlaylistVariants.json"
waiting = tmp / "profile" / "AppData" / "LocalLow" / "Reach Workshop" / "playlist-waiting.json"
gametype = str(built_in / "game_variants" / stock_g[0].name)


def call(name, **args):
    err, v = client.call(name, **args)
    if err:
        raise AssertionError(f"{name}: {v}")
    return v


def send(*names):
    return call("mcc_set_playlist", entries=[{"name": "-".join(names), "gametype": gametype, "maps": [str(maps / f"{n}.mvar") for n in names]}])


def names(pl):
    return [m.get("file_name") or "missing" for e in pl["entries"] for m in e["maps"]]


def wait_until(ok, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if ok():
            return True
        time.sleep(0.2)
    return False


try:
    print("\n[MCC closed]")
    r = send("one")
    check(r["waiting"] is False and names(call("mcc_read_playlist")) == ["one.mvar"], "written at once")
    old = playlist.read_text(encoding="utf-8")

    print("\n[names: MCC allows 15 characters]")
    titled = built_in / "game_variants" / "long title.bin"
    shutil.copyfile(gametype, titled)
    call("mcc_set_strings", path=str(titled), title="Fifteen letters and more")
    entry = lambda name: [{"gametype": str(titled), "maps": [str(maps / "one.mvar")], **({"name": name} if name else {})}]
    call("mcc_set_playlist", entries=entry("Fifteen letters"))
    check(call("mcc_read_playlist")["entries"][0]["name"] == "Fifteen letters", "15 characters go in")
    err, v = client.call("mcc_set_playlist", entries=entry("Sixteen letters!"))
    check(err and "MCC allows 15" in str(v), "16 don't, and it says why")
    call("mcc_set_playlist", entries=entry(None))
    check(call("mcc_read_playlist")["entries"][0]["name"] == "Fifteen letters", "without a name, it's the start of the gametype's title")
    titled.unlink()
    send("one")
    old = playlist.read_text(encoding="utf-8")

    print("\n[MCC open]")
    mcc.write_text("")
    r = send("two")
    pl = call("mcc_read_playlist")
    check(r["waiting"] is True and "close" in r["note"], "says it waits for MCC to close")
    check(playlist.read_text(encoding="utf-8") == old and names(pl) == ["one.mvar"], "MCC's file is left alone")
    check(names(pl["waiting"]) == ["two.mvar"], "the waiting playlist can be read")
    r = call("mcc_rename_file", path=str(maps / "two.mvar"), new_name="two renamed.mvar")
    pl = call("mcc_read_playlist")
    check("playlist_waiting" in r and names(pl["waiting"]) == ["two renamed.mvar"], "a rename follows in the waiting playlist")
    time.sleep(3)
    playlist.write_text(old, encoding="utf-8")  # MCC saves its own copy
    client.close()  # the AI app is closed: the watcher goes on
    rest = threading.Thread(target=client.p.stdout.read, daemon=True)
    rest.start()
    rest.join(5)
    check(not rest.is_alive(), "what waits for MCC doesn't keep the server's output open")
    mcc.unlink()
    check(wait_until(lambda: not waiting.exists() and playlist.read_text(encoding="utf-8") != old), "goes in by itself after MCC closes, with the AI app closed")
    client = Client(env)
    client.initialize()
    pl = call("mcc_read_playlist")
    check(names(pl) == ["two renamed.mvar"] and "waiting" not in pl, "and is MCC's playlist now")
    check(len([b for b in call("mcc_list_backups")["backups"] if b["operation"] == "playlist"]) >= 1, "the old one was backed up")

    print("\n[renames while MCC is open]")
    mcc.write_text("")
    call("mcc_rename_file", path=str(maps / "two renamed.mvar"), new_name="two again.mvar")
    call("mcc_rename_file", path=str(maps / "two again.mvar"), new_name="two final.mvar")
    # MCC saves an edit the user made meanwhile: the same map, twice.
    raw = json.loads(playlist.read_text(encoding="utf-8"))
    raw["Variants[0]"]["Maps[1]"] = raw["Variants[0]"]["Maps[0]"]
    playlist.write_text(json.dumps(raw), encoding="utf-8")
    pl = call("mcc_read_playlist")
    check([m["count"] for m in pl["waiting"]["entries"][0]["maps"]] == [2] and names(pl["waiting"]) == ["two final.mvar"], "keep what the user changed in MCC meanwhile")
    call("mcc_rename_file", path=str(maps / "two final.mvar"), new_name="two renamed.mvar")
    check("waiting" not in call("mcc_read_playlist"), "renamed back: the playlist stays as it is")

    print("\n[cancel and restore]")
    before = playlist.read_text(encoding="utf-8")
    send("three")
    check(call("mcc_set_playlist", cancel_waiting=True)["cancelled"] is True and not waiting.exists(), "a waiting playlist can be cancelled")
    err, v = client.call("mcc_set_playlist")
    check(err and "entries" in v["error"], "nothing to set is refused")
    backup = next(b for b in call("mcc_list_backups")["backups"] if b["operation"] == "playlist")
    r = call("mcc_restore_backup", backup_id=backup["id"])
    playlist.write_text(before, encoding="utf-8")  # MCC saves its own copy
    check("playlist_waiting" in r and names(call("mcc_read_playlist")["waiting"]) == ["one.mvar"], "a restored playlist waits too")
    mcc.unlink()
    check(names(call("mcc_read_playlist")) == ["one.mvar"], "reading it after MCC closed puts it in place at once")

    print("\n[MCC's own files first]")
    games, builtin_maps = built_in / "game_variants", built_in / "map_variants"
    shutil.copyfile(stock_g[0], games / "mine.bin")
    call("mcc_set_strings", path=str(games / "mine.bin"), title="Zebra Tag")
    shutil.copyfile(maps / "one.mvar", builtin_maps / "mine.mvar")
    call("mcc_set_strings", path=str(builtin_maps / "mine.mvar"), title="[Z] Arena")
    call("mcc_set_playlist", entries=[{"name": "Mine", "gametype": str(games / "mine.bin"), "maps": [str(builtin_maps / "mine.mvar")]}])
    listed = lambda: (sorted(f.name for f in games.iterdir()), sorted(f.name for f in builtin_maps.iterdir()))
    call("mcc_rename_file", path=str(builtin_maps / "mine.mvar"), new_name="![Z] Arena.mvar")  # as 0.4.3 named them
    before = listed()
    folders = [str(games), str(builtin_maps), str(maps)]
    r = call("mcc_alphabetize", locations=[], folders=folders, official_first=True, dry_run=False)
    check((games / "zz Zebra Tag.bin").is_file() and (builtin_maps / "zz [Z] Arena.mvar").is_file(), "your own Built-in files get zz in front, also in place of !")
    check(all((games / g.name).is_file() for g in stock_g), "the game's own files keep their names")
    check(not any(f.name.startswith("zz ") for f in maps.iterdir()), "Saved ones don't get it")
    official = json.loads((REPO / "mcp/src/protected_files.json").read_text(encoding="utf-8"))
    mine = [f.name for d in (games, builtin_maps) for f in d.iterdir() if f.name.startswith("zz ")]
    check(len(official) > 50 and len(mine) == 2 and all(o < m and o.lower() < m.lower() for o in official for m in mine), f"so all {len(official)} official names sort before them")
    check(names(call("mcc_read_playlist")) == ["zz [Z] Arena.mvar"] and not call("mcc_read_playlist").get("missing"), "the playlist follows")
    check(call("mcc_alphabetize", locations=[], folders=folders, official_first=True)["renames"] == [], "a second run changes nothing")
    off = call("mcc_alphabetize", locations=[], folders=folders, dry_run=False)
    check((games / "Zebra Tag.bin").is_file() and (builtin_maps / "[Z] Arena.mvar").is_file(), "without the option, the zz goes away again")
    call("mcc_restore_backup", backup_id=off["backup"])
    call("mcc_restore_backup", backup_id=r["backup"])
    check(listed() == before, "all of it can be undone")
finally:
    mcc.unlink(missing_ok=True)
    waiting.unlink(missing_ok=True)

print(f"\n{len(failures)} failures" if failures else "\nAll passed.")
sys.exit(1 if failures else 0)
