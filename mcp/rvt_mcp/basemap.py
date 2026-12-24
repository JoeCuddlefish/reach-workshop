"""Reads a base map's barrier (soft ceiling), kill volumes and safe zones from the game's own .map file.

Files only, and nothing is written. It follows the file's own pointers to the few tags it needs, so it reads a few hundred KB of
a file that can be over 300 MB. The names of the fields are in the Halo: Reach Editing Kit's tag definitions.
"""
import math
import struct
from functools import lru_cache

from .mapfile import _cross, _dot

SLIP_SURFACE = 2                # a soft ceiling that players slide off, not one that holds them in
SECTOR = 1                      # a trigger volume with corners of its own; the others are boxes
DELAYED = 1                     # flag of a kill volume or safe zone: "don't kill immediately"


class BaseMapError(ValueError):
    pass


class _Tags:
    """The part of a .map file that holds its tags. Addresses are the game's; they start at `base`."""

    def __init__(self, file):
        self.file = file
        head = file.read(0x500)
        if len(head) < 0x500 or head[:4] != b"daeh":
            raise BaseMapError("it isn't a Halo: Reach map")
        self.base, index = struct.unpack_from("<QQ", head, 0x2E0)
        mask, = struct.unpack_from("<I", head, 0x4D4)
        section, self.size = struct.unpack_from("<II", head, 0x4EC)
        self.start = (mask + section) & 0xFFFFFFFF
        groups, sign, group_table, tags, _, tag_table = struct.unpack("<I4sQIIQ", self.read(index, 32))
        if sign != b"343i":
            raise BaseMapError("its list of tags isn't where it should be")
        self.groups = [g[::-1] for g, in struct.iter_unpack("<4s12x", self.read(group_table, 16 * groups))]
        self.tags = list(struct.iter_unpack("<HHI", self.read(tag_table, 8 * tags)))

    def read(self, address, size):
        if not self.base <= address <= self.base + self.size - size:
            raise BaseMapError("it points outside its own tags")
        self.file.seek(self.start + address - self.base)
        return self.file.read(size)

    def find(self, group):
        """Where each tag of a group starts."""
        return [self._address(p) for g, _, p in self.tags if p and g < len(self.groups) and self.groups[g] == group]

    def block(self, data, offset, size):
        """The entries, each `size` bytes, of the list that a tag's data has at an offset."""
        count, pointer = struct.unpack_from("<II", data, offset)
        if not count:
            return []
        raw = self.read(self._address(pointer), count * size)
        return [raw[i:i + size] for i in range(0, len(raw), size)]

    @staticmethod
    def _address(pointer):      # 64-bit addresses are stored in 32 bits
        return pointer * 4 + 0x50000000


class BaseMap:
    """barrier: triangles, each three (x, y, z) corners. kill_volumes and safe_zones: (kills at once, prisms), a prism being planes
    (x, y, z, distance) with the inside behind all of them, and the top one first. Being outside a safe zone is what kills."""

    def __init__(self, barrier, kill_volumes, safe_zones):
        self.barrier, self.kill_volumes, self.safe_zones = barrier, kill_volumes, safe_zones
        number = {}
        self._faces = [tuple(number.setdefault(corner, len(number)) for corner in triangle) for triangle in barrier]
        self._corners = list(number)
        self._limits = [(min(axis), max(axis)) for axis in zip(*number)]
        edges = {edge for a, b, c in self._faces for edge in ((a, b), (b, c), (c, a))}
        self._gaps = any((b, a) not in edges for a, b in edges)

    def outside_by(self, point):
        """The distance from a point that's outside to the barrier."""
        return min(_distance(point, *triangle) for triangle in self.barrier)

    def inside(self, point):
        """Whether a point is inside the barrier. Adds up how much of the view from it each triangle takes up: all of it from
        inside, none from outside. That still works on the few barriers with gaps; counting what a line crosses doesn't."""
        if any(not low <= v <= high for v, (low, high) in zip(point, self._limits)):
            return False
        x, y, z = point
        view = []
        for a, b, c in self._corners:
            a, b, c = a - x, b - y, c - z
            view.append((a, b, c, math.sqrt(a * a + b * b + c * c)))
        total, atan2 = 0.0, math.atan2
        for i, j, k in self._faces:
            ax, ay, az, a = view[i]
            bx, by, bz, b = view[j]
            cx, cy, cz, c = view[k]
            total += atan2(ax * (by * cz - bz * cy) + ay * (bz * cx - bx * cz) + az * (bx * cy - by * cx),
                           a * b * c + (ax * bx + ay * by + az * bz) * c + (bx * cx + by * cy + bz * cz) * a + (cx * ax + cy * ay + cz * az) * b)
        return abs(total) > math.pi     # 2 pi is everything

    def fall_inside(self, point):
        """How far straight down from a point that's outside to where it's inside the barrier. None if it never is."""
        x, y, z = point
        heights = []                # just over and just under each triangle below the point
        for a, b, c in self.barrier:
            if not (min(a[0], b[0], c[0]) <= x <= max(a[0], b[0], c[0]) and min(a[1], b[1], c[1]) <= y <= max(a[1], b[1], c[1])):
                continue
            area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(area) < 1e-9:
                continue
            u = ((b[0] - x) * (c[1] - y) - (b[1] - y) * (c[0] - x)) / area
            v = ((c[0] - x) * (a[1] - y) - (c[1] - y) * (a[0] - x)) / area
            height = u * a[2] + v * b[2] + (1 - u - v) * c[2]
            if u >= 0 and v >= 0 and u + v <= 1 and height < z:
                heights += [height + 0.01, height - 0.01]
        if self._gaps:              # there may be no triangle to go through
            low, high = self._limits[2]
            heights += [h for h in (low + (high - low) * i / 20 for i in range(1, 20)) if h < z]
        outside = z
        for height in sorted(heights, reverse=True):
            if self.inside((x, y, height)):
                while outside - height > 0.05:      # it went in through a gap, somewhere between these two
                    middle = (outside + height) / 2
                    if self.inside((x, y, middle)):
                        height = middle
                    else:
                        outside = middle
                return max(z - height, 0)
            outside = height
        return None

    def unsafe_at(self, point):
        """(kills at once, how far straight down to safety or None) for a point outside the safe zones, or None."""
        out = []
        for kind in (True, False):
            prisms = [p for at_once, zone in self.safe_zones if at_once == kind for p in zone]
            if prisms and not any(_within(p, point) for p in prisms):
                out.append((kind, min((d for d in (_drop(p, point) for p in prisms) if d is not None), default=None)))
        if not out:
            return None
        falls = [fall for _, fall in out]
        return out[0][0], None if None in falls else max(falls)

    def killed_at(self, point):
        """(kills at once, how far below the top) for a point in a kill volume, or None. The deadliest one, if there are more."""
        found = [(at_once, prism[0][3] - _dot(prism[0], point)) for at_once, prisms in self.kill_volumes for prism in prisms if _within(prism, point)]
        return max(found, default=None)


def _within(prism, point):
    return all(_dot(plane, point) <= plane[3] for plane in prism)


def _drop(prism, point):
    """How far straight down from a point to a prism, or None if it isn't below."""
    first, last = 0.0, math.inf
    for plane in prism:
        beyond, up = _dot(plane, point) - plane[3], plane[2]
        if up > 1e-6:
            first = max(first, beyond / up)
        elif up < -1e-6:
            last = min(last, beyond / up)
        elif beyond > 0:
            return None
    return first if first <= last else None


def _distance(p, a, b, c):
    """From a point to a triangle."""
    sub = lambda u, v: (u[0] - v[0], u[1] - v[1], u[2] - v[2])
    normal = _cross(sub(b, a), sub(c, a))
    best, over = math.inf, True
    for start, end in ((a, b), (b, c), (c, a)):
        edge, way = sub(end, start), sub(p, start)
        over = over and _dot(_cross(edge, way), normal) >= 0
        t = min(max(_dot(way, edge) / (_dot(edge, edge) or 1), 0), 1)
        best = min(best, math.dist(way, [v * t for v in edge]))
    return min(best, abs(_dot(sub(p, a), normal)) / math.sqrt(_dot(normal, normal))) if over and any(normal) else best


def _barrier(tags):
    out = []
    for address in tags.find(b"sddt"):
        for ceiling in tags.block(tags.read(address, 0x4C), 0x40, 20):
            if struct.unpack_from("<H", ceiling, 4)[0] == SLIP_SURFACE:
                continue
            for entry in tags.block(ceiling, 8, 68):
                v = struct.unpack("<17f", entry)
                corners = v[8:11], v[11:14], v[14:17]
                if any(not abs(_dot(v, c) - v[3]) < 0.1 for c in corners):      # its plane goes through its corners
                    raise BaseMapError("its soft ceiling isn't stored the way it should be")
                out.append(corners)
    return out


def _volumes(tags, offset, named_back):
    """The kill volumes or safe zones: a list at `offset` in the scenario, of trigger volumes and flags."""
    scenario = tags.read(tags.find(b"scnr")[0], 0x4E0)
    volumes = tags.block(scenario, 0x280, 124)
    out = []
    for i, entry in enumerate(tags.block(scenario, offset, 4)):
        number, flags = struct.unpack("<hH", entry)
        if not 0 <= number < len(volumes) or struct.unpack_from("<h", volumes[number], 120)[0] != (i if named_back else -1):
            raise BaseMapError("its kill volumes or safe zones aren't stored the way they should be")
        volume = volumes[number]
        if struct.unpack_from("<H", volume, 12)[0] == SECTOR:       # five of Bungie's own have no prisms: nothing is ever in them
            prisms = [[p[n:n + 4] for n in range(0, 20, 4)] for p in (struct.unpack_from("<20f", t) for t in tags.block(volume, 80, 112))]
        else:
            v = struct.unpack_from("<12f", volume, 16)
            forward, up, corner, size = v[:3], v[3:6], v[6:9], v[9:]
            prisms = [[]]
            for axis, length in ((up, size[2]), (forward, size[0]), (_cross(up, forward), size[1])):
                start = _dot(axis, corner)
                prisms[0] += [(*axis, start + length), (*(-a for a in axis), -start)]
        out.append((not flags & DELAYED, prisms))
    return out


@lru_cache(maxsize=4)
def load(path):
    try:
        with open(path, "rb") as f:
            tags = _Tags(f)
            return BaseMap(_barrier(tags), _volumes(tags, 0x4C8, True), _volumes(tags, 0x4D4, False))
    except (OSError, struct.error, IndexError, BaseMapError) as e:
        raise BaseMapError(f"Couldn't read the barrier, kill volumes and safe zones from {path}: {e}")
