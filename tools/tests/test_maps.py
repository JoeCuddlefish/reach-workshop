"""Tests the map tools: the .mvar reader/writer on every real map, then each map_* tool over the MCP protocol.

  python tools/tests/test_maps.py

Uses MCC's own maps read-only; everything written goes to a temp folder. Saved maps are also read with Halo Map
Studio's decoder (a separate implementation) to check that both agree. Needs Node, and Halo Map Studio for names.
"""
import hashlib
import json
import math
import random
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mcp_client import Client, REPO

sys.path.insert(0, str(REPO / "mcp"))
from rvt_mcp import basemap, config, map_edit, mapfile as mf, mapstudio, mcc_strings  # noqa: E402

DECODER = REPO / "vscode/reach-workshop/lib/vendor/hms-mvar/hms-mvar.classic.js"
READ = """const p=require(process.argv[1]),fs=require("fs");
for(const f of JSON.parse(fs.readFileSync(0,"utf8"))){let r;try{const v=p.parse(fs.readFileSync(f));
r={hash:v.blf.hashOk,title:v.header.title,description:v.header.description,labels:v.labels,quotas:v.quotas,warnings:v.warnings,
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


def real_maps():
    print("\n[every real map]")
    paths = [p for kind in ("built_in", "saved", "recents") for p in sorted(config.locations("maps").get(
        "downloaded" if kind == "recents" else kind, Path("-")).glob("*.mvar"))]
    same = objects = repaired = 0
    unreadable, differ, disagree = [], [], []
    for path, ref in zip(paths, other_decoder(paths)):
        data = path.read_bytes()
        try:
            m = mf.MapFile.load(data)
        except ValueError:
            unreadable.append(path.name)
            continue
        repaired += m.repaired
        out, start = m.save(), mcc_strings.file_layout(m.data)[0]
        # Only the checksum may change, and only where an old String Editor save left it wrong.
        strip = lambda d: d[:start + 12] + d[start + mf.PAYLOAD_START:]
        if out == m.data or (ref.get("hash") is not True and strip(out) == strip(m.data)):
            same += 1
        else:
            differ.append(path.name)
        mine = [(s, list(o.item), o.team, o.physics, o.sequence, o.type, o.respawn, list(o.sizes), o.parent, o.color,
                 None if o.label is None else m.labels[o.label]) for s, o in m.objects()]
        theirs = [(o["slot"], o["item"], o["team"], o["physics"], o["seq"], o["type"], o["respawn"], o["sizes"], o["parent"], o["color"],
                   o["label"]) for o in ref["objects"]]
        close = all(max(map(abs, (a - b for a, b in zip(m.position(o) + tuple(v for part in mf.decode_rotation(o.up_code, o.turn) for v in part),
                                                        r["pos"] + r["axes"])))) < 1e-5 for (_, o), r in zip(m.objects(), ref["objects"]))
        if mine != theirs or m.labels != ref["labels"] or not close:
            disagree.append(path.name)
        objects += len(mine)
    check(same > 20 and not differ, f"{same} of {len(paths)} maps save back unchanged ({repaired} read through old damage) {differ}")
    check(not disagree, f"Halo Map Studio's decoder agrees on all {objects} objects {disagree}")
    check(len(unreadable) <= 2, f"not readable: {unreadable}")


def rotations():
    print("\n[rotation]")
    rng, worst = random.Random(1), 0
    for _ in range(20000):
        want = mf.axes(rng.uniform(-180, 180), rng.uniform(-89, 89), rng.uniform(-180, 180))
        got = mf.decode_rotation(*mf.encode_rotation(*want))
        worst = max(worst, *(math.degrees(math.acos(min(1, mf._dot(a, b)))) for a, b in zip(want, got)))
    check(worst < 0.3, f"20,000 random rotations are stored to within {worst:.2f} degrees")
    a = mf.angles(*mf.decode_rotation(*mf.encode_rotation(*mf.axes(90))))
    check(abs(a[0] - 90) < 0.05 and abs(a[1]) < 0.01, "yaw 90 stays 90, upright")


def base_maps():
    print("\n[barriers, kill volumes and safe zones]")
    own = config.builtin_folder("maps").parent / "hopper_map_variants"
    on = defaultdict(list)      # MCC's own maps on each base map
    for path in sorted(own.glob("*.mvar")):
        on[mcc_strings.base_map_id(path.read_bytes())].append(path)
    on = {mapstudio.base_maps()[i][0]: (mapstudio.base_maps()[i][1], paths) for i, paths in on.items() if i in mapstudio.base_maps()}

    def studio(name):
        log, folder = mapstudio._script(on[name][1][0], ["softceilings get", "triggers get"])
        shutil.rmtree(folder, ignore_errors=True)
        return sum(int(n) for kind, n in re.findall(r"(acceleration|soft kill|slip surface)\s+(\d+) tris", log) if kind != "slip surface")
    some = [n for n in ("Forge World", "Sword Base", "Solitary") if n in on]        # plain; with a slip surface; with gaps
    with ThreadPoolExecutor(3) as pool:
        theirs = list(pool.map(studio, some))
    mine = [len(basemap.load(on[n][0]).barrier) for n in some]
    check(some and mine == theirs and all(mine), f"Halo Map Studio finds as many barrier triangles: {dict(zip(some, mine))}")

    bare, inside, outside, unsafe, empty = [], 0, [], 0, 0
    for name, (path, paths) in on.items():
        base = basemap.load(path)
        if not base.barrier:
            bare.append(name)
        for p in paths[:3]:
            m = mf.MapFile.load(p.read_bytes())
            spawns = [m.position(o) for _, o in m.objects() if o.type in mf.TYPE_SPAWNS]
            unsafe += sum(base.unsafe_at(s) is not None for s in spawns)
            if base.barrier and name != "Forge World":      # some of its maps are above the barrier on purpose
                out = [base.outside_by(s) for s in spawns if not base.inside(s)]
                inside += len(spawns) - len(out)
                outside += out
        empty += sum(not prisms for _, prisms in base.kill_volumes + base.safe_zones)
        if not base.kill_volumes or not base.safe_zones:
            check(False, f"{name} has kill volumes and a safe zone")
    check(len(on) > 10 and bare in ([], ["Reflection"]) and empty <= 5, f"read on {len(on)} base maps; no barrier on {bare}; {empty} kill volumes nothing can be in")
    check(not unsafe, "every spawn point on MCC's own maps is in the safe zone")
    check(inside > 1000 and len(outside) <= 3 and max(outside, default=0) < 0.5,
          f"{inside} spawn points on MCC's own maps are inside; outside by {[round(d, 2) for d in outside]}")

    box = [(x, y, z) for x in (0, 10) for y in (0, 10) for z in (0, 10)]
    sides = ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3))
    cube = basemap.BaseMap([tuple(box[i] for i in c) for a, b, c_, d in sides for c in ((a, b, c_), (a, c_, d))],
                           [], [(False, [[(0, 0, 1, 10), (0, 0, -1, 0), (1, 0, 0, 10), (-1, 0, 0, 0), (0, 1, 0, 10), (0, -1, 0, 0)]])])
    check(cube.inside((5, 5, 5)) and cube.inside((0.01, 9.9, 5)) and not cube.inside((5, 5, 10.1)) and not cube.inside((50, 5, 5)), "inside and outside a cube")
    got = [cube.outside_by(p) for p in ((5, 5, 12), (13, 14, 5), (-1, -2, -2))]
    check(all(abs(a - b) < 1e-9 for a, b in zip(got, (2, 5, 3))), f"distance to a face, an edge and a corner: {got}")
    falls = [cube.fall_inside(p) for p in ((5, 5, 12), (13, 5, 12), (5, 5, -3))]
    check(abs(falls[0] - 2) < 0.02 and falls[1:] == [None, None], f"a fall from above gets in; from beside or below it doesn't: {falls}")
    check([cube.unsafe_at(p) for p in ((5, 5, 5), (5, 5, 12), (13, 5, 12))] == [None, (False, 2), (False, None)], "the same for a safe zone")
    check(map_edit._calls("current_object.set_invincibility(1)\n for x current_player.biped.set_invincibility(1) current_object.set_invincibility(1)") ==
          ["current_player.biped.set_invincibility(1)", "current_object.set_invincibility(1)"], "how a script calls set_invincibility")
    fake = Path(tempfile.gettempdir()) / "not-a-base-map.map"
    fake.write_bytes(bytes(5000))
    try:
        basemap.load(fake)
        check(False, "a file that isn't a base map is refused")
    except basemap.BaseMapError as e:
        check("isn't a Halo: Reach map" in str(e), "a file that isn't a base map is refused")
    finally:
        fake.unlink()


def tools():
    tmp = Path(tempfile.mkdtemp(prefix="map-tools-test-"))
    work = tmp / "workspace"
    c = Client({"RVT_MCP_WORKSPACE": str(work), "RVT_MCP_BACKUP_DIR": str(tmp / "backups")})
    c.initialize()
    stock = config.builtin_folder("maps") / "hr_forgeWorld_hemorrhage.mvar"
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
        m = mf.MapFile.load(path.read_bytes())
        check(len(m.quotas) >= 145 and m.budget == 30000 and not m.labels and not any(map(any, m.quotas)), "it knows every item, has the full budget and nothing left over")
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
        check(v["objects_now"] == 5 and info["title"] == "New Title" and mcc_strings.read_strings(path)["title"] == "New Title", "removed one, retitled in both places")
        check(info["matching"] == 1 and (info["listed"][0]["z"], info["listed"][0]["yaw"]) == (65, 90), "moved and turned")
        check(good("map_info", map="Test Map", where={"team": "blue"})["matching"] == 2, "found by team")
        ref, = other_decoder([path])
        check([x["slot"] for x in ref["objects"]] == list(range(5)) and not mcc_strings.find_damage(path.read_bytes()), "no gaps in the object list, and no damage")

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
        v = good("map_check", map="Copy", gametype="ctf_flag_054.bin") if (config.builtin_folder("gametypes") / "ctf_flag_054.bin").is_file() else \
            good("map_check", map="Copy", gametype=sorted(p.name for p in config.builtin_folder("gametypes").glob("ctf*.bin"))[0])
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
    real_maps()
    rotations()
    base_maps()
    tools()
    print(f"\n{len(failures)} failure(s)" + "".join("\n  " + f for f in failures))
    sys.exit(bool(failures))
