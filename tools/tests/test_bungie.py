"""Tests rvt_bungie_scripts with a made-up Editing Kit (Bungie's real files can't be in this repository). Uses the real kit too, if it's here.

  python tools/tests/test_bungie.py
"""
import shutil
import sys
import tempfile
from pathlib import Path

from mcp_client import Client

failures = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


tmp = Path(tempfile.mkdtemp(prefix="reach-kit-"))
scripts = tmp / "data" / "multiplayer" / "megalo"
for sub in ("simple/koth", "broken", "strings/english", "strings/french", "includes"):
    (scripts / sub).mkdir(parents=True)
(scripts / "koth.txt").write_text("".join(f"; line {i}\n" for i in range(1, 401)) + "trigger hill_object\n\taction Navpoint_Set_Icon current_object king\nend\n", encoding="utf-16")
(scripts / "simple/koth/1.txt").write_text("trigger player\n\taction navpoint_set_icon current_player king ; caf\u00e9\nend\n", encoding="utf-8-sig")
(scripts / "many.txt").write_text("action navpoint_set_icon a king\n\n\n\n\n\n" * 30, encoding="utf-8")
for name in ("broken/old.txt", "strings/english/s.txt", "strings/french/s.txt", "includes/i.txt"):
    (scripts / name).write_text("navpoint_set_icon king\n", encoding="utf-8")

clients = []


def reader(**env):
    c = Client(env)
    c.initialize()
    clients.append(c)

    def read(**args):
        err, v = c.call("rvt_bungie_scripts", **args)
        if err:
            raise RuntimeError(v["error"])
        return v
    return read


try:
    read = reader(REACH_EDITING_KIT=str(tmp))

    v = read()
    check(v["scripts"] == ["koth.txt", "many.txt"] and v["tutorials"] == ["simple/koth/1.txt"] and v["included_by_scripts"] == ["includes/i.txt"], f"lists the scripts: {v}")
    v = read(search="king NAVPOINT_set_icon")
    where = [m["file"] for m in v["matches"]]
    check("koth.txt" in where and "simple/koth/1.txt" in where and v["total"] == 33, f"finds words in any order and case, in UTF-16 and UTF-8: {v['total']}")
    check(where.count("many.txt") == 6 and "note" in v and not any(w.startswith(("broken", "strings")) for w in where), "a file full of matches doesn't crowd out the rest")
    check([m["text"] for m in v["matches"] if m["file"] == "koth.txt"] == ["; line 400\ntrigger hill_object\n   action Navpoint_Set_Icon current_object king\nend"], "shows the lines around a match")
    check(read(search="navpoint_set_icon", file="many")["matches"][29]["line"] == 175, "one file can be searched completely")
    v = read(file="koth")
    check(v["lines"] == 403 and v["text"].startswith("; line 1\n") and v["next_offset"] == 251, "reads a long file in parts")
    v = read(file="KOTH.txt", offset=v["next_offset"])
    check(v["text"].endswith("end") and "next_offset" not in v, "to its end")
    try:
        read(file="kot")
        check(False, "a wrong name is refused")
    except RuntimeError as e:
        check("koth.txt" in str(e), f"a wrong name suggests others: {e}")
    try:
        reader(REACH_EDITING_KIT=str(tmp / "nothing"))()
        check(False, "no kit is an error")
    except RuntimeError as e:
        check("optional" in str(e), "without the kit, it says so")
    read = reader(REACH_EDITING_KIT="")
    try:
        v = read(search="trigger object_death")
    except RuntimeError:
        print("  (the real kit isn't here)")
    else:
        check(v["total"] > 0 and read(file="simple/slayer/1")["lines"] > 5, f"works on the real kit ({v['total']} matches)")
finally:
    for c in clients:
        c.close()
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failure(s)")
sys.exit(bool(failures))
