"""Reads and writes Halo: Reach map variants (.mvar): the base map, Forge labels and every placed object.

Works on files only. Anything not changed is written back bit for bit, so loading and saving an untouched map gives
the same file (tools/tests/test_maps.py checks that on every map it's given).

The format was learned from Halo Map Studio by Sopitive (https://github.com/Sopitive/HaloMapStudio: mvar.rs and
hms-mvar.js), which is under the PolyForm Noncommercial License 1.0.0. Treat this file as based on that work.
Required Notice: Copyright (c) 2026 Sopitive - Halo Map Studio. Noncommercial use only.
"""
import hashlib
import math
import struct
import zlib
from dataclasses import dataclass, field, replace

from . import mcc_strings

SLOTS = 651
PAYLOAD_BITS = 229408           # the data block's fixed size
PAYLOAD_START = 36              # block header (12), SHA-1 (20), length (4)
MAX_LABELS = 255

TEAMS = ("red", "blue", "green", "orange", "purple", "gold", "brown", "pink", "neutral")
COLORS = TEAMS[:8]
PHYSICS = {"normal": 0, "fixed": 1, "phased": 3}
SYMMETRY = ("never", "asymmetric", "symmetric", "both")
SHAPES = {"none": (), "sphere": ("radius",), "cylinder": ("radius", "top", "bottom"), "box": ("width", "length", "top", "bottom")}
SHAPE_NAMES = tuple(SHAPES)
SHAPE_MAX = 200.0               # an 11-bit size covers 0 to 200 world units
TYPES = ("object", "weapon", "grenade", "projectile", "powerup", "equipment", "ammo pack", "light vehicle", "heavy vehicle",
         "flying vehicle", "turret", "device", "teleporter (two-way)", "teleporter (sender)", "teleporter (receiver)",
         "spawn point", "respawn zone", "secondary objective", "primary objective", "named location", "danger zone",
         "fireteam 1 respawn zone", "fireteam 2 respawn zone", "fireteam 3 respawn zone", "fireteam 4 respawn zone",
         "safe zone", "kill zone", "camera position")
TYPE_WEAPON, TYPE_TELEPORTERS, TYPE_LOCATION = 1, (12, 13, 14), 19
TYPE_SPAWNS, TYPE_UNTOUCHED = (15,), (25, 26, 27)       # the second: safe and kill boundaries, and cameras


class MapError(ValueError):
    pass


# --- bits and 32-bit floats ----------------------------------------------------------------

def _f32(v):
    return struct.unpack(">f", struct.pack(">f", v))[0]


class _Reader:
    def __init__(self, data):
        self.data, self.pos = data, 0

    def bits(self, n):
        if not n:
            return 0
        end = self.pos + n
        if end > len(self.data) * 8:
            raise MapError("the map's data ends too early")
        chunk = int.from_bytes(self.data[self.pos >> 3:(end + 7) >> 3], "big")
        self.pos = end
        return (chunk >> (-end & 7)) & ((1 << n) - 1)

    def flag(self):
        return bool(self.bits(1))

    def optional(self, n):      # a set flag means "none"
        return None if self.flag() else self.bits(n)

    def text(self, limit, width):
        units = []
        while len(units) < limit:
            units.append(self.bits(width))
            if not units[-1]:
                units.pop()
                break
        return b"".join(u.to_bytes(2, "big") for u in units).decode("utf-16-be", "replace")


class _Writer:
    def __init__(self):
        self.parts, self.size = [], 0

    def bits(self, n, value):
        if not 0 <= value < 1 << n:
            raise MapError(f"{value} doesn't fit in {n} bits")
        if n:
            self.parts.append(format(value, f"0{n}b"))
            self.size += n

    def flag(self, value):
        self.bits(1, int(value))

    def optional(self, n, value):
        self.flag(value is None)
        if value is not None:
            self.bits(n, value)

    def text(self, text, limit):
        raw = text.encode("utf-16-be")
        units = [int.from_bytes(raw[i:i + 2], "big") for i in range(0, len(raw), 2)]
        for u in units + [0] * (len(units) < limit):
            self.bits(16, u)

    def copy(self, data, start, end):
        r = _Reader(data)
        r.pos = start
        self.bits(end - start, r.bits(end - start))

    def data(self):
        return int("".join(self.parts), 2).to_bytes(self.size // 8, "big")


# --- rotation: a 20-bit "up" on a cube's faces (or plain up), and a 14-bit turn around it -------

_FACE = 174762                  # codes per cube face
_SIDE = 417                     # steps along a face's edge
_TURN = 1 << 14


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _unit(v):
    m = math.sqrt(_dot(v, v))
    return tuple(c / m for c in v) if m > 1e-6 else tuple(v)


def _up_from_code(code):
    face, rem = divmod(code, _FACE)
    step = 2 / (_SIDE - 1)
    u, w = (-1 + step * (q + 0.5) for q in divmod(rem, _SIDE))
    faces = ((1, u, w), (u, 1, w), (u, w, 1), (-1, u, w), (u, -1, w), (u, w, -1))
    return _unit(faces[face]) if face < 6 else (0.0, 0.0, 1.0)


def _code_from_up(up):
    axis = max(range(3), key=lambda i: abs(up[i]))
    u, w = (up[i] / abs(up[axis]) for i in range(3) if i != axis)
    step = 2 / (_SIDE - 1)
    qu, qw = (min(max(round((v + 1) / step - 0.5), 0), _SIDE - 2) for v in (u, w))
    return (axis + (0 if up[axis] >= 0 else 3)) * _FACE + qu * _SIDE + qw


def _frame(up):
    """The zero-turn forward for an up vector, and the direction a positive turn goes."""
    ref = _unit(_cross((0, 1, 0), up) if abs(up[0]) >= abs(up[1]) else _cross(up, (1, 0, 0)))
    return ref, _cross(up, ref)


def decode_rotation(up_code, turn):
    up = (0.0, 0.0, 1.0) if up_code is None else _up_from_code(up_code)
    angle = -math.pi + 2 * math.pi / _TURN * (turn + 0.5)
    ref, side = _frame(up)
    return _unit(tuple(r * math.cos(angle) + s * math.sin(angle) for r, s in zip(ref, side))), up


def encode_rotation(forward, up):
    up = _unit(up)
    code = None if up[2] > 1 - 1e-6 else _code_from_up(up)
    ref, side = _frame((0.0, 0.0, 1.0) if code is None else _up_from_code(code))
    angle = math.atan2(_dot(forward, side), _dot(forward, ref))
    return code, round((angle + math.pi) / (2 * math.pi / _TURN) - 0.5) % _TURN


def angles(forward, up):
    """(yaw, pitch, roll) in degrees. Yaw 0 faces +X and 90 faces +Y; positive pitch looks up."""
    yaw, pitch = math.atan2(forward[1], forward[0]), math.asin(max(-1.0, min(1.0, forward[2])))
    left = _unit(_cross((0, 0, 1), forward))
    if _dot(left, left) < 0.5:
        left = (0.0, 1.0, 0.0)
    return tuple(math.degrees(a) for a in (yaw, pitch, math.atan2(_dot(up, left), _dot(up, _cross(forward, left)))))


def axes(yaw, pitch=0.0, roll=0.0):
    y, p, r = (math.radians(v) for v in (yaw, pitch, roll))
    forward = (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))
    left = (-math.sin(y), math.cos(y), 0.0)
    top = _cross(forward, left)
    return forward, tuple(t * math.cos(r) + l * math.sin(r) for t, l in zip(top, left))


# --- objects -------------------------------------------------------------------------------

@dataclass
class MapObject:
    """One placed object, as stored. `item` is (palette, variant): its place in the base map's Forge menu."""
    item: tuple
    cell: tuple                 # position, in steps from the map's corner (see MapFile.position)
    up_code: object = None
    turn: int = 0
    flags: int = 1
    bsp: object = -1            # -1: inside the playable bounds; None or 0-3 otherwise
    parent: object = None       # slot of the object it was placed relative to
    shape: int = 0
    sizes: tuple = ()
    sequence: int = 0
    respawn: int = 0
    type: int = 0
    label: object = None        # position in the map's label list
    placement: int = 12         # normal physics, both symmetries, there at the start
    team: object = 8
    color: object = None        # None: the team's colour
    extra: tuple = ()           # spare clips, or a teleporter's channel and who can use it, or a location name

    @property
    def physics(self):
        return next((k for k, v in PHYSICS.items() if v == self.placement >> 6), "unknown")

    @property
    def symmetry(self):
        return SYMMETRY[self.placement >> 2 & 3]

    @property
    def at_start(self):
        return not self.placement & 0x10

    def shape_sizes(self):
        return {k: round(v * SHAPE_MAX / 2047, 2) for k, v in zip(SHAPES[SHAPE_NAMES[self.shape]], self.sizes)}


def _extra_bits(object_type):
    return (8,) if object_type == TYPE_WEAPON else (5, 5) if object_type in TYPE_TELEPORTERS else ()


def _read_object(r, axis_bits):
    if not r.flag():
        return None
    flags = r.bits(2)
    item = (r.optional(8), r.optional(5))
    bsp = -1 if r.flag() else r.optional(2)
    cell = tuple(r.bits(n) for n in axis_bits)
    up_code = r.optional(20)
    turn = r.bits(14)
    parent = r.bits(10) - 1
    shape = r.bits(2)
    sizes = tuple(r.bits(11) for _ in SHAPES[SHAPE_NAMES[shape]])
    sequence = r.bits(8)
    respawn, kind, label, placement, team, color = r.bits(8), r.bits(5), r.optional(8), r.bits(8), r.bits(4) - 1, r.optional(3)
    extra = (r.optional(8),) if kind == TYPE_LOCATION else tuple(r.bits(n) for n in _extra_bits(kind))
    return MapObject(item, cell, up_code, turn, flags, bsp, None if parent < 0 else parent, shape, sizes,
                     sequence - 256 if sequence > 127 else sequence, respawn, kind, label, placement,
                     None if team < 0 else team, color, extra)


def _write_object(w, o, axis_bits):
    w.flag(o is not None)
    if o is None:
        return
    w.bits(2, o.flags)
    w.optional(8, o.item[0])
    w.optional(5, o.item[1])
    w.flag(o.bsp == -1)
    if o.bsp != -1:
        w.optional(2, o.bsp)
    for n, v in zip(axis_bits, o.cell):
        w.bits(n, v)
    w.optional(20, o.up_code)
    w.bits(14, o.turn)
    w.bits(10, 0 if o.parent is None else o.parent + 1)
    w.bits(2, o.shape)
    for v in o.sizes:
        w.bits(11, v)
    w.bits(8, o.sequence & 255)
    w.bits(8, o.respawn)
    w.bits(5, o.type)
    w.optional(8, o.label)
    w.bits(8, o.placement)
    w.bits(4, 0 if o.team is None else o.team + 1)
    w.optional(3, o.color)
    if o.type == TYPE_LOCATION:
        w.optional(8, o.extra[0])
    else:
        for n, v in zip(_extra_bits(o.type), o.extra):
            w.bits(n, v)


# --- the Forge label list --------------------------------------------------------------------

def _read_labels(r):
    offsets = [r.bits(12) if r.flag() else None for _ in range(r.bits(9))]
    if not offsets:
        return [], None
    size = r.bits(13)
    packed = r.flag()
    text = bytes(r.bits(8) for _ in range(r.bits(13) if packed else size))
    if packed:
        try:
            text = zlib.decompress(text[4:])
        except zlib.error as e:
            raise MapError(f"the map's label list can't be read ({e})")
    return ["" if o is None else text[o:].split(b"\0", 1)[0].decode("utf-8", "replace") for o in offsets], packed


def _write_labels(w, labels):
    w.bits(9, len(labels))
    if not labels:
        return
    text, offsets = b"", []
    for label in labels:
        offsets.append(len(text))
        text += label.encode("utf-8") + b"\0"
    if offsets[-1] > 4095 or len(text) > 8191:
        raise MapError("the map's labels are too long in total")
    for o in offsets:
        w.flag(True)
        w.bits(12, o)
    w.bits(13, len(text))
    packed = len(text).to_bytes(4, "big") + zlib.compress(text, 9)
    use_packed = len(text) >= 128 and len(packed) < len(text)
    w.flag(use_packed)
    if use_packed:
        w.bits(13, len(packed))
    for b in packed if use_packed else text:
        w.bits(8, b)


# --- the file --------------------------------------------------------------------------------

@dataclass
class MapFile:
    data: bytes
    title: str = ""
    description: str = ""
    map_id: int = 0
    budget: int = 0
    spent: int = 0
    low: tuple = ()             # corners of the space an object can be placed in
    high: tuple = ()
    axis_bits: tuple = ()
    labels: list = field(default_factory=list)
    slots: list = field(default_factory=list)       # SLOTS entries: MapObject or None
    quotas: list = field(default_factory=list)      # per palette entry: [minimum, maximum, placed]
    labels_packed: object = None
    repaired: bool = False      # the file had that damage; what save() returns doesn't
    _payload: bytes = b""
    _marks: tuple = ()          # bit positions: title, its end, spent, labels, their end, objects, end
    _labels_read: tuple = ()
    _titles_read: tuple = ()

    @classmethod
    def load(cls, data):
        shift = mcc_strings.end_marker_shift(data)
        if shift is None:
            raise MapError("the end-of-file marker is missing")
        if shift:                   # an old String Editor save moved the end of the file: read it as it was meant to be
            data = mcc_strings.repair_data(data)
        start, kind, size, _ = mcc_strings.file_layout(data)
        if kind != b"mvar":
            raise MapError("this is a gametype, not a map")
        payload = data[start + PAYLOAD_START:start + size]
        if len(payload) * 8 < PAYLOAD_BITS:
            raise MapError("the map's data is shorter than it should be")
        m = cls(data, repaired=bool(shift), _payload=payload)
        m._read()
        return m

    def _read(self):
        r = _Reader(self._payload)
        content = r.bits(4) - 1
        r.bits(32 + 4 * 64)                         # size and ids
        activity, mode = r.bits(3) - 1, r.bits(3)
        r.bits(3 + 32 + 8)                          # engine, map, category
        for _ in range(2):                          # author, editor: when, who, name, online
            r.bits(128)
            r.text(16, 8)
            r.bits(1)
        title_at = r.pos
        self.title, self.description = r.text(128, 16), r.text(128, 16)
        title_end = r.pos
        r.bits({3: 32, 4: 32, 6: 8}.get(content, 0))
        r.bits(16 if activity == 2 else 0)
        r.bits({1: 52, 2: 34}.get(mode, 0))
        version = r.bits(8)
        r.bits(64)                                  # checksum, palette checksum
        quotas = r.bits(9)
        self.map_id = r.bits(32)
        r.bits(2)
        box = [struct.unpack(">f", r.bits(32).to_bytes(4, "big"))[0] for _ in range(6)]
        self.low, self.high = tuple(box[0::2]), tuple(box[1::2])
        self.budget = r.bits(32)
        spent_at = r.pos
        self.spent = r.bits(32)
        labels_at = r.pos
        self.labels, self.labels_packed = _read_labels(r)
        self._labels_read = tuple(self.labels)
        labels_end = r.pos
        r.bits(128 if version >= 32 else 0)         # MCC's own id for the map
        objects_at = r.pos
        self._extent = tuple(_f32(h - l) for l, h in zip(self.low, self.high))
        self.axis_bits = tuple(self._bits_for(e) for e in self._extent)
        self.slots = [_read_object(r, self.axis_bits) for _ in range(SLOTS)]
        self.quotas = [[r.bits(8), r.bits(8), r.bits(8)] for _ in range(quotas)]
        if r.pos > PAYLOAD_BITS:
            raise MapError("the map's data runs past its block")
        self._marks = (title_at, title_end, spent_at, labels_at, labels_end, objects_at, r.pos)
        self._titles_read = (self.title, self.description)
        self._counts_read = self._counts()

    @staticmethod
    def _bits_for(extent):
        step = _f32(_f32(_f32(0.00833333333) / 32) * 2)
        n = int(min(_f32(_f32(extent / step) + _f32(0.9999)), 8388608))
        return min((n - 1).bit_length(), 26) if n > 0 else 0

    # positions

    def position(self, o):
        return tuple(_f32(_f32(_f32(0.5 + _f32(q)) * _f32(e / (1 << n))) + l)
                     for q, n, e, l in zip(o.cell, self.axis_bits, self._extent, self.low))

    def cell_for(self, position):
        cell = []
        for name, v, n, e, l, h in zip("xyz", position, self.axis_bits, self._extent, self.low, self.high):
            if not math.isfinite(v) or not l <= v <= h:
                raise MapError(f"{name} = {v:g} is outside this map, which goes from {l:g} to {h:g}")
            cell.append(min(max(int((v - l) / e * (1 << n)), 0), (1 << n) - 1))
        return tuple(cell)

    # changes

    def objects(self):
        """(slot, object) for every real object."""
        return [(i, o) for i, o in enumerate(self.slots) if o and None not in o.item]

    def _counts(self):
        placed = [0] * len(self.quotas)
        for _, o in self.objects():
            if o.item[0] < len(placed):
                placed[o.item[0]] += 1
        return placed

    def label_index(self, name):
        """The label's position in the list, adding it if it's new."""
        if name in self.labels:
            return self.labels.index(name)
        if not name or "\0" in name:
            raise MapError("a label needs a name")
        if len(self.labels) >= MAX_LABELS:
            raise MapError("the map has no room for another label")
        self.labels.append(name)
        return len(self.labels) - 1

    def compact(self):
        """Closes gaps in the object list, as the game's own files never have any."""
        moved = {old: new for new, old in enumerate(i for i, o in enumerate(self.slots) if o)}
        kept = [replace(o, parent=moved.get(o.parent)) if o.parent is not None else o for o in self.slots if o]
        self.slots = kept + [None] * (SLOTS - len(kept))

    def add(self, o):
        try:
            slot = self.slots.index(None)
        except ValueError:
            raise MapError(f"the map is full: it can hold {SLOTS} objects")
        self.slots[slot] = o
        return slot

    # saving

    def save(self):
        """The map as file bytes, read back and compared before they're returned."""
        src, (title_at, title_end, spent_at, labels_at, labels_end, objects_at, end) = self._payload, self._marks
        w = _Writer()
        titles = (self.title, self.description)
        w.copy(src, 0, title_at)
        if titles == self._titles_read:
            w.copy(src, title_at, title_end)
        else:
            for t in titles:
                w.text(t, 128)
        w.copy(src, title_end, spent_at)
        w.bits(32, self.spent)
        if tuple(self.labels) == self._labels_read:
            w.copy(src, labels_at, labels_end)
        else:
            _write_labels(w, self.labels)
        w.copy(src, labels_end, objects_at)
        for o in self.slots:
            _write_object(w, o, self.axis_bits)
        for (low, high, stored), before, n in zip(self.quotas, self._counts_read, self._counts()):
            if n != before:
                stored, high = min(n, 255), max(high, min(n, 255))
            w.bits(8, low)
            w.bits(8, high)
            w.bits(8, stored)
        if w.size > PAYLOAD_BITS:
            raise MapError("there's too much on the map to fit in the file")
        length = (w.size + 7) // 8
        rest = min(PAYLOAD_BITS - end, PAYLOAD_BITS - w.size)
        w.copy(src, end, end + rest)
        w.bits(PAYLOAD_BITS - w.size, 0)
        data = self._with_payload(w.data() + src[PAYLOAD_BITS // 8:], length)
        if titles != self._titles_read:
            data = bytearray(data)
            for offset, t in zip((mcc_strings.TITLE_OFFSET, mcc_strings.DESCRIPTION_OFFSET), titles):
                order = "utf-16-le" if mcc_strings._field_is_le(self.data, offset) else "utf-16-be"
                data[offset:offset + 256] = t.encode(order).ljust(256, b"\0")
            data = bytes(data)
        check = MapFile.load(data)
        if (check.slots, check.labels, check.map_id, check.title, check.description) != (
                self.slots, self.labels, self.map_id, self.title, self.description):
            raise MapError("the saved map didn't read back the same, so it wasn't written (a bug in this tool)")
        return data

    def _with_payload(self, payload, length):
        start, _, size, _ = mcc_strings.file_layout(self.data)
        digest = hashlib.sha1(length.to_bytes(4, "little") + payload[:length]).digest()
        return (self.data[:start + 12] + digest + length.to_bytes(4, "big") + payload + self.data[start + size:])
