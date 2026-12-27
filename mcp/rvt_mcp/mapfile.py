"""Turning pieces on a map: from the way a piece should point to the yaw, pitch and roll that map_edit takes, and back. In degrees; yaw 0
faces +x, 90 faces +y, and positive pitch looks up. The same as angles() and axes() in mcp/src/mapfile.rs."""
import math


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def angles(forward, up):
    """(yaw, pitch, roll) of a piece whose own +x points along `forward` and +z along `up`. Both one unit long, at a right angle."""
    left = _cross((0, 0, 1), forward)
    size = math.sqrt(_dot(left, left))
    left = tuple(v / size for v in left) if size > 1e-6 else (0.0, 1.0, 0.0)
    return (math.degrees(math.atan2(forward[1], forward[0])), math.degrees(math.asin(max(-1.0, min(1.0, forward[2])))),
            math.degrees(math.atan2(_dot(up, left), _dot(up, _cross(forward, left)))))


def axes(yaw, pitch=0.0, roll=0.0):
    """(forward, up): the other way around."""
    y, p, r = (math.radians(v) for v in (yaw, pitch, roll))
    forward = (math.cos(p) * math.cos(y), math.cos(p) * math.sin(y), math.sin(p))
    left = (-math.sin(y), math.cos(y), 0.0)
    return forward, tuple(t * math.cos(r) + l * math.sin(r) for t, l in zip(_cross(forward, left), left))
