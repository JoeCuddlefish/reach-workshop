"""Tests each map_* tool over the MCP protocol. mcp/tests/maps.rs tests the .mvar reader and writer on every real map, and the base maps.

  python tools/tests/test_maps.py

Uses MCC's own maps read-only; everything written goes to a temp folder. Saved maps are also read with Halo Map
Studio's decoder (a separate implementation) to check that both agree. Needs Node, and Halo Map Studio for names.
"""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from mcp_client import Client, REPO, mcc

DECODER = REPO / "vscode/reach-workshop/lib/vendor/hms-mvar/hms-mvar.classic.js"
READ = """const p=require(process.argv[1]),fs=require("fs");
for(const f of JSON.parse(fs.readFileSync(0,"utf8"))){let r;try{const v=p.parse(fs.readFileSync(f));
r={hash:v.blf.hashOk,title:v.header.title,description:v.header.description,labels:v.labels,quotas:v.quotas,warnings:v.warnings,budget:v.budget.max,
objects:v.objects.map(o=>({slot:o.slot,item:[o.paletteIndex,o.variantIndex],pos:[o.x,o.y,o.z],axes:[...o.forward,...o.up],team:o.team,label:o.label,
physics:o.placement.physics,symmetry:o.placement.symmetry,start:o.placement.placedAtStart,seq:o.spawnSequence,type:o.objectType,respawn:o.respawnTime,
shape:o.shape.type,sizes:o.shape.raw,parent:o.parentSlot,color:o.color,extra:o.extra}))}}catch(e){r={error:e.message}}console.log(JSON.stringify(r))}"""
failures = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


def other_decoder(paths):
    run = subprocess.run(["node", "-e", READ, str(DECODER)], input=json.dumps([str(p) for p in paths]), capture_output=True,
                         text=True, encoding="utf-8", check=True)
    return [json.loads(line) for line in run.stdout.splitlines()]


def tools():
    tmp = Path(tempfile.mkdtemp(prefix="map-tools-test-"))
    work = tmp / "workspace"
    c = Client({"RVT_MCP_WORKSPACE": str(work), "RVT_MCP_BACKUP_DIR": str(tmp / "backups")})
    c.initialize()
    games = mcc() / "game_variants"
    stock = mcc() / "map_variants" / "hr_forgeWorld_hemorrhage.mvar"
    before = hashlib.sha1(stock.read_bytes()).hexdigest()

    def good(tool, **args):
        err, v = c.call(tool, **args)
        if err:
            check(False, f"{tool} failed: {v}")
            raise SystemExit(1)
        return v

    def refused(what, expect, tool, **args):
        err, v = c.call(tool, **args)
        check(err and expect in json.dumps(v, ensure_ascii=False), f"refuses {what}: {v.get('error') if isinstance(v, dict) else v}")

    try:
        print("\n[new map]")
        v = good("map_new", base="forge world", name="Test Map", description="For the tests")
        path = Path(v["path"])
        check(path == work / "Test Map.mvar" and v["objects"] == 0 and v["base_map"] == "Forge World", f"an empty map on Forge World, from {Path(v['made_from']).name}")
        m, = other_decoder([path])
        check(len(m["quotas"]) >= 145 and m["budget"] == 30000 and not m["labels"] and not any(q["placed"] for q in m["quotas"]), "it knows every item, has the full budget and nothing left over")
        refused("an existing name", "already exists", "map_new", base="Forge World", name="Test Map")
        refused("a stock name", "stock MCC", "map_new", base="Forge World", name="hr_forgeWorld_hemorrhage", location="built_in")
        v = good("map_new", base=stock.name, name="Copy")
        check(v["objects"] > 400, f"a copy of a stock map keeps its {v['objects']} objects")

        print("\n[names]")
        items = good("map_items", map="Forge World", filter="spawning")["items"]
        check("spawning_respawn" in items and len(items) < 12, f"items by part of a name: {items}")

        doors = good("map_items", map="Forge World", filter="door")["items"]
        check(len(doors) == len(set(doors)) and "door" in doors and any(d.startswith("door (") for d in doors), "items that share a name can be told apart")

        print("\n[add]")
        add = [
            {"item": "obj_hill_marker", "x": 10, "y": -20, "z": 60, "yaw": 135, "label": "zone_a", "sequence": -3, "team": "red", "physics": "phased",
             "shape": {"type": "box", "width": 10, "length": 5.5, "top": 2, "bottom": 1}},
            {"item": "obj_hill_marker", "x": 12, "y": -20, "z": 60, "label": "zone_b", "physics": "fixed", "symmetry": "symmetric", "at_start": False,
             "shape": {"type": "cylinder", "radius": 4, "top": 3, "bottom": 0}, "respawn": 30, "color": "gold"},
            {"item": "sniper_rifle", "x": 14, "y": -20, "z": 60, "spare_clips": 2, "team": "none"},
            {"item": "teleporter_sender", "x": 16, "y": -20, "z": 60, "channel": 5, "users": ["players", "projectiles"],
             "shape": {"type": "sphere", "radius": 1.5}},
            {"item": "spawning_respawn", "x": -47, "y": -206, "yaw": -90},
            {"item": "spawning_respawn", "x": -45, "y": -206, "drop_from": 20, "pitch": 10, "roll": -20},
        ]
        v = good("map_edit", map="Test Map", add=add)
        rows = v["added_or_changed"]
        check(len(rows) == 6 and v["objects_now"] == 6 and v["backup"], "six objects added, the old file backed up")
        check(all(1.5 < r["z"] < 4 for r in rows[4:]), f"no height: placed on the ground ({rows[4]['z']}, {rows[5]['z']})")
        check(abs(rows[5]["pitch"] - 10) < 0.3 and abs(rows[5]["roll"] + 20) < 0.3, "pitch and roll come back")
        ref, = other_decoder([path])
        o = ref["objects"]
        check(ref["hash"] is True and not ref["warnings"], "Halo Map Studio's decoder reads it with a correct checksum")
        check((o[0]["label"], o[0]["seq"], o[0]["team"], o[0]["physics"], o[0]["shape"]) == ("zone_a", -3, 0, "phased", "box")
              and [round(s * 200 / 2047, 1) for s in o[0]["sizes"]] == [10, 5.5, 2, 1], "label, sequence, team, physics and zone are in the file")
        check((o[1]["label"], o[1]["physics"], o[1]["symmetry"], o[1]["start"], o[1]["respawn"], o[1]["color"]) == ("zone_b", "fixed", "symmetric", False, 30, 5),
              "symmetry, not at start, respawn time and colour too")
        check(o[2]["type"] == 1 and o[2]["extra"]["weaponClips"] == 2 and o[2]["team"] is None, "a weapon's spare clips")
        check(o[3]["type"] == 13 and o[3]["extra"] == {"teleporterChannel": 5, "teleporterPassability": 17}, "a teleporter's channel and users")
        check(o[4]["type"] == 15, "a spawn point has the game's own type number")
        placed = {q["index"]: q["placed"] for q in ref["quotas"]}
        check(placed[o[0]["item"][0]] == 2 and sum(placed.values()) == 6, "the file's object counts are right")

        print("\n[change and remove]")
        v = good("map_edit", map="Test Map", title="New Title", remove=[{"item": "sniper"}],
                 change=[{"where": {"label": "zone_a"}, "set": {"label": "zone_c", "yaw": 90}, "move": {"z": 5}},
                         {"where": {"item": "spawning_respawn"}, "set": {"team": "blue"}}])
        info = good("map_info", map="Test Map", where={"label": "zone_c"})
        check(v["objects_now"] == 5 and info["title"] == "New Title" and good("mcc_read_strings", path=str(path))["title"] == "New Title", "removed one, retitled in both places")
        check(info["matching"] == 1 and (info["listed"][0]["z"], info["listed"][0]["yaw"]) == (65, 90), "moved and turned")
        check(good("map_info", map="Test Map", where={"team": "blue"})["matching"] == 2, "found by team")
        ref, = other_decoder([path])
        check([x["slot"] for x in ref["objects"]] == list(range(5)) and "damage" not in good("mcc_read_strings", path=str(path)), "no gaps in the object list, and no damage")

        print("\n[nothing half done]")
        saved = path.read_bytes()
        bad = {"item": "obj_hill_marker", "x": 0, "y": 0, "z": 50}
        refused("a place outside the map", "outside this map", "map_edit", map="Test Map", add=[bad, {**bad, "x": 99999}])
        refused("an unknown item", "map_items lists them", "map_edit", map="Test Map", add=[{**bad, "item": "nonsense"}])
        refused("a vague item", "use an exact name", "map_edit", map="Test Map", add=[{**bad, "item": "obj_"}])
        refused("an unknown field", "unknown field", "map_edit", map="Test Map", add=[{**bad, "lable": "x"}])
        refused("half a zone", "needs exactly these sizes", "map_edit", map="Test Map", add=[{**bad, "shape": {"type": "box", "width": 3}}])
        refused("a sequence that's too big", "-100 to 100", "map_edit", map="Test Map", add=[{**bad, "sequence": 101}])
        refused("removing everything by accident", "say which objects", "map_edit", map="Test Map", remove=[{}])
        refused("saving over a stock map", "stock MCC map", "map_edit", map=stock.name, title="Mine")
        refused("too many objects", "full", "map_edit", map="Test Map", add=[bad] * 700)
        good("map_edit", map="Test Map", remove=[{"all": True}], check_only=True)
        check(path.read_bytes() == saved, "the map didn't change in any of those")

        print("\n[many objects, from a file]")
        many = tmp / "many.json"
        many.write_text(json.dumps({"add": [{**bad, "x": i % 25 * 2, "y": i // 25 * 2, "label": f"label number {i % 40}", "sequence": i % 100} for i in range(600)]}))
        v = good("map_edit", map="Test Map", changes_file=str(many), output="Big")
        ref, = other_decoder([work / "Big.mvar"])
        check(len(ref["objects"]) == 605 and ref["hash"] is True and len(ref["labels"]) == 43 and ref["objects"][-1]["label"] == "label number 39",
              f"600 objects with 40 labels; notes: {v['notes']}")
        check(path.read_bytes() == saved, "output leaves the original alone")
        v = good("map_edit", map="Copy", add=[{**bad, "item": "ff_thorage_sabre"}], check_only=True)
        check("may not show up" in " ".join(v["notes"]), "warns when an old map file doesn't know an item")

        print("\n[check against a gametype]")
        v = good("map_check", map="Copy", gametype="ctf_flag_054.bin") if (games / "ctf_flag_054.bin").is_file() else \
            good("map_check", map="Copy", gametype=sorted(p.name for p in games.glob("ctf*.bin"))[0])
        check(v["gametype_labels"] and v["spawn_points"] > 0 and not v["problems"], f"a stock CTF map suits {v['gametype']}: "
              + ", ".join(f"{r['label']} {r['objects_on_map']}" for r in v["gametype_labels"] if r["label"]))
        v = good("map_check", map="Big", gametype="slayer_054.bin")
        check("zone_c" in v["labels_only_on_map"], "labels the gametype doesn't know are listed")

        print("\n[out of bounds]")
        good("map_new", base="Forge World", name="Bounds")
        spawn = {"item": "spawning_respawn", "x": -47, "y": -206, "z": 3}
        good("map_edit", map="Bounds", add=[spawn, {**bad, "label": "flag"}])
        look = lambda: good("map_check", map="Bounds", gametype="slayer_054.bin")
        v = look()
        none = {"spawn_points": 0, "labeled_objects": 0}
        check(v["outside_barrier"] == v["outside_safe_zone"] == {"above": none, "beside_or_below": none} and v["in_kill_volumes"] == {"spawn_points": 0},
              "nothing to say when it's all inside")
        side = {"x": 170, "y": 100}
        good("map_edit", map="Bounds", add=[
            {**spawn, "z": 90}, {**spawn, "z": 105}, {**bad, "z": 100, "label": "flag"}, {**spawn, **side, "z": 50},
            {**bad, **side, "label": "flag", "shape": {"type": "sphere", "radius": 5}}, {**bad, **side}, {**bad, **side, "item": "spawning_camera", "label": "flag"},
            {**bad, **side, "item": "spawning_kill", "label": "flag"}, {**spawn, "x": 0, "y": 150, "z": -5}])
        data = (work / "Bounds.mvar").read_bytes()
        v = look()
        above, beside = v["outside_barrier"]["above"], v["outside_barrier"]["beside_or_below"]
        check((above["spawn_points"], above["labeled_objects"], [r["z"] for r in above["listed"]]) == (2, 1, [105, 90, 100]),
              f"straight above the ceiling: they fall in, from {above['listed'][0]['fall']} units up in {above['listed'][0]['seconds']} seconds")
        check((beside["spawn_points"], beside["labeled_objects"]) == (1, 1) and all(abs(r["outside_by"] - 12.08) < 0.05 and "fall" not in r for r in beside["listed"])
              and abs(beside["listed"][1]["shape"]["radius"] - 5) < 0.1, "off to the side: how far out, and a zone's size; no camera, boundary or plain object")
        safe = v["outside_safe_zone"]
        check((safe["above"]["spawn_points"], safe["above"]["labeled_objects"], safe["kills"]) == (1, 1, "after a countdown") and abs(safe["above"]["listed"][0]["fall"] - 8.26) < 0.02
              and safe["above"]["listed"][0]["seconds"] == 2.0 and "That's fine" in safe["note"], f"above the safe zone too: {safe['above']['listed'][0]}")
        wet = v["in_kill_volumes"]
        check(wet["spawn_points"] == 1 and wet["listed"][0]["kills"] == "at once" and 6 < wet["listed"][0]["below_top"] < 8, f"a spawn point in the water: {wet['listed'][0]}")
        check(v["set_invincibility_calls"] == [] and "never calls it" in wet["note"], "says that Slayer doesn't make players invincible")
        check(not v["problems"] and (work / "Bounds.mvar").read_bytes() == data, "they're notes, not problems, and the map didn't change")
        good("map_new", base="Breakneck", name="High")
        good("map_edit", map="High", add=[{**spawn, "x": 0, "y": 0, "z": 60}])
        v = good("map_check", map="High", gametype="slayer_054.bin")["outside_safe_zone"]
        check(v["above"]["spawn_points"] == 1 and v["kills"] == "at once" and "doesn't save" in v["note"], "Breakneck's safe zone kills at once, so falling in is no help")
        v = good("map_check", map=str(stock.parent.parent / "hopper_map_variants" / "forgeworld_ellul_031.mvar"), gametype="slayer_054.bin")
        check(len(v["outside_barrier"]["above"]["listed"]) == 10 < v["outside_barrier"]["above"]["spawn_points"] and v["outside_safe_zone"]["above"]["spawn_points"] == 0,
              "a sky map of MCC's own is above the barrier, but in the safe zone; only the first 10 are listed")

        err, v = c.call("map_open", map=stock.name)
        check(err and "own maps" in v["error"], "MCC's own maps aren't opened for editing")
        good("map_new", base="Forge World", name="Nothing Here")
        err, v = c.call("map_open", map="Nothing Here.mvar")
        check(err and "empty map" in v["error"], "nor an empty map, which Halo Map Studio can't edit")

        print("\n[picture]")
        v = good("map_picture", map="Copy", size=[640, 360])
        check(Path(v["picture"]).read_bytes()[:4] == b"\x89PNG" and v["objects_outside_playable_space"] is not None, f"saved a picture: {v}")
        check(hashlib.sha1(stock.read_bytes()).hexdigest() == before, "the stock map is untouched")
    finally:
        c.close()
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    tools()
    print(f"\n{len(failures)} failure(s)" + "".join("\n  " + f for f in failures))
    sys.exit(bool(failures))
