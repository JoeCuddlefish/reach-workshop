"""The map tools' logic: describing a map, adding, changing and removing objects, and checking it against a gametype.

Nothing here knows about any particular gametype. What a map needs is up to the person asking, or the gametype's script.
"""
import math
import re
from collections import Counter
from dataclasses import replace

from . import basemap
from . import mapfile as mf
from . import mapstudio

USERS = ("players", "land_vehicles", "heavy_vehicles", "flying_vehicles", "projectiles")     # who a teleporter takes
DEFAULT_LIFT = 0.05     # keeps an object placed on the ground from sinking into it
FIELDS = {"item", "x", "y", "z", "drop_from", "yaw", "pitch", "roll", "label", "sequence", "team", "color", "physics", "symmetry",
          "at_start", "respawn", "shape", "spare_clips", "channel", "users"}
FILTERS = {"slots", "label", "item", "team", "sequence", "all"}
SPAWNS = ("spawning_initial", "spawning_respawn")
UNTOUCHED = ("spawning_camera", "spawning_kill", "spawning_safe")     # players don't have to get to these
LISTED = 10             # objects in each of map_check's lists
GRAVITY = 4.1713        # world units per second, every second
COUNTDOWN = 10          # seconds a player has in a soft kill boundary


def _names(m, needed=False):
    try:
        return mapstudio.item_names(m.map_id)
    except mapstudio.StudioError:
        if needed:
            raise
        return {}


# --- describing ------------------------------------------------------------------------------

def describe(m, slot, o, names):
    label = None if o.label is None else m.labels[o.label] if o.label < len(m.labels) else f"#{o.label}"
    x, y, z = (round(v, 2) for v in m.position(o))
    yaw, pitch, roll = (round(v, 1) + 0.0 for v in mf.angles(*mf.decode_rotation(o.up_code, o.turn)))
    out = {"slot": slot, "item": names.get(o.item, "{}.{}".format(*o.item)), "x": x, "y": y, "z": z, "yaw": yaw}
    if pitch or roll:
        out.update(pitch=pitch, roll=roll)
    if label is not None:
        out["label"] = label
    out["sequence"] = o.sequence
    out["team"] = "none" if o.team is None else mf.TEAMS[o.team] if o.team < len(mf.TEAMS) else o.team
    if o.color is not None:
        out["color"] = mf.COLORS[o.color]
    out["physics"] = o.physics
    if o.symmetry != "both":
        out["symmetry"] = o.symmetry
    if not o.at_start:
        out["at_start"] = False
    if o.respawn:
        out["respawn"] = o.respawn
    if o.shape:
        out["shape"] = {"type": mf.SHAPE_NAMES[o.shape], **o.shape_sizes()}
    if o.type == mf.TYPE_WEAPON and o.extra[0]:
        out["spare_clips"] = o.extra[0]
    if o.type in mf.TYPE_TELEPORTERS:
        out["channel"] = o.extra[0]
        out["users"] = [u for i, u in enumerate(USERS) if o.extra[1] >> i & 1]
    return out


def summary(m, names):
    objects = m.objects()
    labels = Counter(o.label for _, o in objects)
    return {
        "title": m.title, "description": m.description, "base_map": mapstudio.base_map_name(m.map_id),
        "objects": f"{len(objects)} of {mf.SLOTS}",
        "labels": {name: labels.get(i, 0) for i, name in enumerate(m.labels)},
        "items": dict(Counter(names.get(o.item, "{}.{}".format(*o.item)) for _, o in objects).most_common()),
        "bounds": {a: [round(l, 1), round(h, 1)] for a, l, h in zip("xyz", m.low, m.high)},
    }


# --- finding objects ---------------------------------------------------------------------------

def _pick(names, text):
    """An item by name: exact, else the only one containing the text."""
    want = str(text).strip().lower()
    exact = [k for k, v in names.items() if v.lower() == want or "{}.{}".format(*k) == want]
    found = exact or [k for k, v in names.items() if want and want in v.lower()]
    if len(found) == 1 or exact:
        return found[0]
    if not found:
        raise mf.MapError(f"no item on this base map is called {text!r}; map_items lists them")
    some = ", ".join(sorted(names[k] for k in found)[:12])
    raise mf.MapError(f"{text!r} matches {len(found)} items ({some}{', …' if len(found) > 12 else ''}); use an exact name")


def select(m, where, names):
    """Slots matching a filter: {slots, label, item, team, sequence} (all must match), or {all: true}."""
    if not isinstance(where, dict) or not where:
        raise mf.MapError("say which objects: slots, label, item, team, sequence, or all")
    unknown = set(where) - FILTERS
    if unknown:
        raise mf.MapError(f"unknown filter: {', '.join(sorted(unknown))} (use {', '.join(sorted(FILTERS))})")
    out = []
    missing = set(where.get("slots") or ()) - {s for s, _ in m.objects()}
    if missing:
        raise mf.MapError(f"there's no object in slot {', '.join(map(str, sorted(missing)))}")
    for slot, o in m.objects():
        d = describe(m, slot, o, names)
        if "slots" in where and slot not in where["slots"]:
            continue
        if any(k in where and str(d.get(k, "")).lower() != str(where[k] or "").lower() for k in ("label", "team", "sequence")):
            continue
        if "item" in where and str(where["item"]).lower() not in str(d["item"]).lower():
            continue
        out.append(slot)
    return out


# --- changing ------------------------------------------------------------------------------------

def _one_of(value, choices, what):
    v = str(value).strip().lower()
    if v not in choices:
        raise mf.MapError(f"{what} can't be {value!r}; use {', '.join(choices)}")
    return choices.index(v)


def _whole(value, low, high, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != int(value) or not low <= value <= high:
        raise mf.MapError(f"{what} must be a whole number from {low} to {high}, not {value!r}")
    return int(value)


def _number(value, what):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise mf.MapError(f"{what} must be a number, not {value!r}")
    return float(value)


def _shape(value):
    if value is None or value == "none":
        return 0, ()
    if not isinstance(value, dict) or "type" not in value:
        raise mf.MapError("shape needs a type (sphere, cylinder or box) and its sizes")
    kind = _one_of(value["type"], mf.SHAPE_NAMES, "shape type")
    wanted = mf.SHAPES[mf.SHAPE_NAMES[kind]]
    if set(value) - {"type"} != set(wanted):
        raise mf.MapError(f"a {value['type']} needs exactly these sizes: {', '.join(wanted) or 'none'}")
    sizes = []
    for k in wanted:
        v = _number(value[k], k)
        if not 0 <= v <= mf.SHAPE_MAX:
            raise mf.MapError(f"{k} must be from 0 to {mf.SHAPE_MAX:g}, not {v:g}")
        sizes.append(round(v * 2047 / mf.SHAPE_MAX))
    return kind, tuple(sizes)


def apply_fields(m, o, f):
    """The object with the given fields set. Position is handled by the caller."""
    placement = o.placement
    new = {}
    if {"yaw", "pitch", "roll"} & set(f):
        now = mf.angles(*mf.decode_rotation(o.up_code, o.turn))
        yaw, pitch, roll = (_number(f[k], k) if k in f else v for k, v in zip(("yaw", "pitch", "roll"), now))
        new["up_code"], new["turn"] = mf.encode_rotation(*mf.axes(yaw, pitch, roll))
    if "label" in f:
        new["label"] = None if f["label"] in (None, "") else m.label_index(str(f["label"]))
    if "sequence" in f:
        new["sequence"] = _whole(f["sequence"], -100, 100, "sequence")
    if "team" in f:
        new["team"] = None if f["team"] in (None, "none") else _one_of(f["team"], mf.TEAMS, "team")
    if "color" in f:
        new["color"] = None if f["color"] in (None, "team") else _one_of(f["color"], mf.COLORS, "color")
    if "physics" in f:
        _one_of(f["physics"], tuple(mf.PHYSICS), "physics")
        placement = placement & 0x3F | mf.PHYSICS[f["physics"].strip().lower()] << 6
    if "symmetry" in f:
        placement = placement & ~0x0C | _one_of(f["symmetry"], mf.SYMMETRY, "symmetry") << 2
    if "at_start" in f:
        if not isinstance(f["at_start"], bool):
            raise mf.MapError("at_start must be true or false")
        placement = placement & ~0x10 | (0 if f["at_start"] else 0x10)
    if "respawn" in f:
        new["respawn"] = _whole(f["respawn"], 0, 255, "respawn")
    if "shape" in f:
        new["shape"], new["sizes"] = _shape(f["shape"])
    if "spare_clips" in f:
        if o.type != mf.TYPE_WEAPON:
            raise mf.MapError("only weapons have spare_clips")
        new["extra"] = (_whole(f["spare_clips"], 0, 255, "spare_clips"),)
    if {"channel", "users"} & set(f):
        if o.type not in mf.TYPE_TELEPORTERS:
            raise mf.MapError("only teleporters have a channel and users")
        channel, users = o.extra
        if "channel" in f:
            channel = _whole(f["channel"], 0, 25, "channel")
        if "users" in f:
            users = sum(1 << _one_of(u, USERS, "users") for u in set(f["users"]))
        new["extra"] = (channel, users)
    return replace(o, placement=placement, **new)


def _check_fields(f, what):
    if not isinstance(f, dict):
        raise mf.MapError(f"{what} must be an object with fields")
    unknown = set(f) - FIELDS
    if unknown:
        raise mf.MapError(f"{what}: unknown field {', '.join(sorted(unknown))} (use {', '.join(sorted(FIELDS))})")


def edit(m, map_path, add=(), change=(), remove=(), title=None, description=None):
    """Changes the map in memory. Removes, then changes, then adds. Returns notes about what may need attention."""
    notes = []
    names = _names(m, needed=bool(add) or any("item" in (c or {}).get("where", {}) for c in change) or any("item" in (r or {}) for r in remove))
    for n, where in enumerate(remove):
        slots = select(m, where, names)
        if not slots:
            notes.append(f"remove[{n}] matched nothing")
        for s in slots:
            m.slots[s] = None
        m.slots = [replace(o, parent=None) if o and o.parent in slots else o for o in m.slots]

    changes = []
    for n, c in enumerate(change):
        what = f"change[{n}]"
        if not isinstance(c, dict) or set(c) - {"where", "set", "move"} or "where" not in c:
            raise mf.MapError(f"{what} needs where, and set and/or move")
        _check_fields(c.get("set") or {}, what)
        if "item" in (c.get("set") or {}):
            raise mf.MapError(f"{what}: an object can't become another item; remove it and add the new one")
        slots = select(m, c["where"], names)
        if not slots:
            notes.append(f"{what} matched nothing")
        changes += [(what, s, c) for s in slots]

    new = []
    for n, f in enumerate(add):
        what = f"add[{n}]"
        _check_fields(f, what)
        if not {"item", "x", "y"} <= set(f):
            raise mf.MapError(f"{what} needs at least item, x and y")
        item = _pick(names, f["item"])
        kind = mapstudio.item_types().get(names[item], 0)
        extra = (0,) if kind == mf.TYPE_WEAPON else (0, 31) if kind in mf.TYPE_TELEPORTERS else (None,) if kind == mf.TYPE_LOCATION else ()
        code, turn = mf.encode_rotation((1.0, 0.0, 0.0), (0.0, 0.0, 1.0))
        new.append((what, mf.MapObject(item, (0, 0, 0), code, turn, type=kind, extra=extra), f))

    # Objects with no height go on whatever is below them: measured together, since each run loads the base map.
    places, drops = {}, []
    for what, s, c in changes:
        o, move = m.slots[s], c.get("move") or {}
        if set(move) - set("xyz"):
            raise mf.MapError(f"{what}: move takes x, y and z")
        f = c.get("set") or {}
        pos = [_number(f[k], k) if k in f else v for k, v in zip("xyz", places.get(("slot", s)) or m.position(o))]
        places["slot", s] = [p + _number(move.get(k, 0), k) for k, p in zip("xyz", pos)]
        if "drop_from" in f:
            drops.append((("slot", s), _number(f["drop_from"], "drop_from")))
    for i, (what, o, f) in enumerate(new):
        places["new", i] = [_number(f["x"], "x"), _number(f["y"], "y"), _number(f["z"], "z") if "z" in f else None]
        if "z" not in f:
            drops.append((("new", i), _number(f["drop_from"], "drop_from") if "drop_from" in f else m.high[2]))
        elif "drop_from" in f:
            raise mf.MapError(f"{what}: give z or drop_from, not both")
    if drops:
        heights = mapstudio.ground(map_path, [(*places[key][:2], top) for key, top in drops])
        for (key, top), z in zip(drops, heights):
            if z is None:
                raise mf.MapError(f"nothing to stand on below {places[key][0]:g}, {places[key][1]:g} from a height of {top:g}; give z")
            places[key][2] = z + DEFAULT_LIFT

    touched = []
    for what, s, c in changes:
        try:
            o = apply_fields(m, m.slots[s], c.get("set") or {})
            if {"x", "y", "z", "drop_from"} & set(c.get("set") or {}) or c.get("move"):
                o = replace(o, cell=m.cell_for(places["slot", s]))
        except mf.MapError as e:
            raise mf.MapError(f"{what} (slot {s}): {e}")
        m.slots[s] = o
        touched.append(o)
    for i, (what, o, f) in enumerate(new):
        try:
            o = replace(apply_fields(m, o, f), cell=m.cell_for(places["new", i]))
            m.add(o)
        except mf.MapError as e:
            raise mf.MapError(f"{what}: {e}")
        touched.append(o)

    for what, text, limit in (("title", title, 32), ("description", description, 127)):
        if text is None:
            continue
        if not 1 <= len(text) <= limit:
            raise mf.MapError(f"{what} must be 1 to {limit} characters")
        setattr(m, what, text)
    if not m.objects():
        m.spent = 0
        m.labels = []
        m.quotas = [[0, 0, 0] for _ in m.quotas]
    m.compact()

    used = {name for name in (m.labels[o.label] for _, o in m.objects() if o.label is not None and o.label < len(m.labels))}
    for a in sorted(used):
        twins = [b for b in used if b != a and b.lower() == a.lower()]
        if twins and a < min(twins):
            notes.append(f"labels that differ only in capitals: {', '.join(sorted([a, *twins]))}")
    newer = sorted({names.get(o.item, "{}.{}".format(*o.item)) for o in touched if o.item[0] >= len(m.quotas)})
    if newer:
        notes.append(f"this map's file is from before these items existed, so they may not show up in-game: {', '.join(newer)}. "
                     "Saving the map once in MCC's Forge should update it")
    slots = {id(o): s for s, o in m.objects()}
    return [describe(m, slots[id(o)], o, names) for o in touched if id(o) in slots], notes


# --- checking ----------------------------------------------------------------------------------------

def _is(o, names, prefixes, types):
    """Whether an object is one of these items: by name, or by the game's own type numbers when there are no names."""
    return names[o.item].startswith(prefixes) if o.item in names else o.type in types


def _calls(script):
    """Every different way a decompiled script calls set_invincibility, a player's biped first."""
    return sorted(set(re.findall(r"[\w.\[\]]+\.set_invincibility\([^)]*\)", script)), key=lambda c: (".biped." not in c, c))


def _seconds(fall):
    """How long a fall takes, from standing still."""
    return round(math.sqrt(2 * fall / GRAVITY), 1)


def out_of_bounds(m, names, calls=None):
    """Spawn points and labeled objects outside the base map's barrier or safe zone, and spawn points in its kill volumes.
    calls: how the gametype's script calls set_invincibility, if that's known."""
    base_name, path = mapstudio.base_maps().get(m.map_id, (mapstudio.base_map_name(m.map_id), None))
    try:
        if not path:
            raise basemap.BaseMapError(f"The base map ({base_name}) isn't installed.")
        base = basemap.load(path)
    except basemap.BaseMapError as e:
        return {k: {"not_checked": str(e)} for k in ("outside_barrier", "outside_safe_zone", "in_kill_volumes")}

    spawns = [(s, o) for s, o in m.objects() if _is(o, names, SPAWNS, mf.TYPE_SPAWNS)]
    spawn_slots = {s for s, _ in spawns}
    labeled = [(s, o) for s, o in m.objects() if s not in spawn_slots and o.label is not None and not _is(o, names, UNTOUCHED, mf.TYPE_UNTOUCHED)]
    unless = "unless the script makes them invincible with biped.set_invincibility(1). " + (
        "" if calls is None else "This script never calls it. " if not calls else f"This script has {', '.join(calls[:3])}. ") + \
        "The Invulnerable damage resistance trait doesn't protect from this."

    def row(slot, o, **more):
        return {**{k: v for k, v in describe(m, slot, o, names).items() if k in ("slot", "item", "x", "y", "z", "label", "shape")}, **more}

    def split(find, distance=None):
        """What's outside: above, from where a straight fall leads back in, or beside or below. find(position) gives None for what's
        inside, else (kills at once, how far to fall or None). Returns that, the spawn points' longest fall, and whether any kills at once."""
        above, beside, at_once = [], [], False
        for kind, group in (("spawn_points", spawns), ("labeled_objects", labeled)):
            for s, o in group:
                hit = find(m.position(o))
                if hit:
                    at_once = at_once or hit[0]
                    (beside if hit[1] is None else above).append((kind, s, o, hit[1]))
        above.sort(key=lambda a: (a[0] != "spawn_points", -a[3]))
        out = {}
        for side, found in (("above", above), ("beside_or_below", beside)):
            out[side] = {k: sum(f[0] == k for f in found) for k in ("spawn_points", "labeled_objects")}
            if found:
                out[side]["listed"] = [row(s, o, **({"fall": round(fall, 2), "seconds": _seconds(fall)} if fall is not None else
                                                    {"outside_by": round(distance(m.position(o)), 2)} if distance else {}))
                                       for _, s, o, fall in found[:LISTED]]
        return out, max((fall for kind, _, _, fall in above if kind == "spawn_points"), default=None), at_once

    if base.barrier:
        barrier, _, _ = split(lambda p: None if base.inside(p) else (False, base.fall_inside(p)), base.outside_by)
        note = []
        if "listed" in barrier["above"]:
            note.append("Above the barrier (soft ceiling) is a normal place to build: players who start there fall through it, and can't get back up.")
        if "listed" in barrier["beside_or_below"]:
            note.append("Beside or below it, players inside the barrier can't get out to these, and nothing brings back a player who starts there. "
                        "outside_by is from the object's own position: a wall or zone bigger than that can still reach in.")
            if spawns and barrier["beside_or_below"]["spawn_points"] == len(spawns):
                note.append("With every spawn point there, it may be on purpose, as on some of MCC's own maps.")
        if note:
            barrier["note"] = " ".join(note)
    else:
        barrier = {"not_checked": f"{base_name} has no barrier."}

    safe, longest, at_once = split(base.unsafe_at)
    if any("listed" in side for side in safe.values()):
        safe["kills"] = "at once" if at_once else "after a countdown"
        note = [f"Outside {base_name}'s safe zone, players die {'at once' if at_once else f'after about {COUNTDOWN} seconds'}, {unless}"]
        if longest is not None and at_once:
            note.append("So falling back in doesn't save the ones who start above it.")
        elif longest is not None:
            note.append(f"The ones who start above it fall back in: at most {longest:.1f} units, about {_seconds(longest)} seconds" +
                        (", which is too long." if _seconds(longest) >= COUNTDOWN else ". That's fine, unless a floor holds them up there for too long."))
        if "listed" in safe["beside_or_below"]:
            note.append("Nothing brings back players who are beside or below it.")
        safe["note"] = " ".join(note)

    killed = [(s, o, hit) for s, o in spawns if (hit := base.killed_at(m.position(o)))]
    deadly = {"spawn_points": len(killed)}
    if killed:
        deadly["listed"] = [row(s, o, below_top=round(below, 2), kills="at once" if at_once else "after a countdown")
                            for s, o, (at_once, below) in killed[:LISTED]]
        deadly["note"] = (
            f"{base_name}'s own kill volumes kill players who start in them, {unless} Invincible players can go right in, such as under Forge "
            "World's water: fine for some modes, but only the script can bring back someone who fell in. below_top is how far up the volume ends. MCC's own maps have a few spawn points up to 0.11 below, on a shore, so that little may be harmless.")
    return {"outside_barrier": barrier, "outside_safe_zone": safe, "in_kill_volumes": deadly}


def check(m, settings, source=None):
    """How the map's labels compare with the Forge labels a gametype defines, and what's out of bounds. source: its decompiled script."""
    script = settings["script"]

    def text(i):
        v = script["strings"][i] if isinstance(i, int) and 0 <= i < len(script["strings"]) else i
        return v if isinstance(v, str) or v is None else v.get("english")

    on_map = Counter(m.labels[o.label] for _, o in m.objects() if o.label is not None and o.label < len(m.labels))
    labels, problems = [], []
    for entry in script["forge_labels"]:
        name = text(entry["name"])
        row = {"label": name, "objects_on_map": on_map.get(name, 0)} if name else {"label": None, "note": "no name: matches by the rules below"}
        if entry["map_must_have_at_least"]:
            row["map_must_have_at_least"] = entry["map_must_have_at_least"]
            if name and on_map.get(name, 0) < entry["map_must_have_at_least"]:
                problems.append(f"{name}: the gametype requires at least {entry['map_must_have_at_least']}, the map has {on_map.get(name, 0)}")
        for flag, key in (("requires_assigned_team", "team"), ("requires_object_type", "object_type"), ("requires_number", "number")):
            if entry[flag]:
                row["requires_" + key] = entry[key]
        near = [l for l in on_map if name and l != name and l.lower() == name.lower()]
        if near:
            problems.append(f"{name}: the map has {near[0]!r}, which differs in capitals")
        labels.append(row)
    known = {r["label"] for r in labels}
    names, calls = _names(m), None if source is None else _calls(source)
    spawns = sum(names.get(o.item, "").startswith(SPAWNS) for _, o in m.objects())
    if names and not spawns:
        problems.append("the map has no spawn points (spawning_initial, spawning_respawn)")
    return {"map": m.title, "gametype": settings["metadata"]["title"], "problems": problems, "gametype_labels": labels,
            "labels_only_on_map": sorted(l for l in on_map if l not in known), "spawn_points": spawns,
            **out_of_bounds(m, names, calls), **({} if calls is None else {"set_invincibility_calls": calls}),
            "note": "Labels are compared by name and count only. What each label does, and which sequences, teams and zones it needs, is "
                    "up to the gametype's script: ask its author, or read it with rvt_decompile."}


def camera_for(m):
    """A view of everything on the map from above and one side."""
    points = [m.position(o) for _, o in m.objects()]
    if not points:
        raise mf.MapError("the map is empty; give camera and look_at")
    low, high = ([f(p[i] for p in points) for i in range(3)] for f in (min, max))
    middle = [(a + b) / 2 for a, b in zip(low, high)]
    far = max(math.dist(low, high) * 0.75, 8)
    return [middle[0], middle[1] - far * 0.8, middle[2] + far * 0.6], middle
