"""Bungie's own Megalo scripts, from the Halo: Reach Editing Kit on the user's PC. Only read: they're Microsoft's, so nothing is copied or bundled.

Their files are a mix of UTF-16 and UTF-8, which ordinary text search tools trip over.
"""
import re
from functools import lru_cache

from . import config

LINES = 250         # returned at once when reading a file
MATCHES = 40        # returned at once when searching
PER_FILE = 6        # many files are near copies of each other


class NotInstalled(RuntimeError):
    pass


def folder():
    root = config.editing_kit()
    if not root:
        raise NotInstalled("The Halo: Reach Editing Kit (Halo: Reach Mod Tools on Steam, free with MCC) wasn't found, so Bungie's scripts can't be read. "
                           "It's optional. If it's installed: extract its HREK.7z, or set REACH_EDITING_KIT to its folder.")
    return root / "data" / "multiplayer" / "megalo"


@lru_cache(maxsize=None)
def _read(path, _saved):
    data = path.read_bytes()
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    return data.decode(encoding, "replace").splitlines()


def lines(path):
    return _read(path, path.stat().st_mtime_ns)


def files():
    """{name as shown: path}: the scripts and what they include. Not the translations, or the folder Bungie called "broken"."""
    root = folder()
    out = {}
    for p in sorted(root.rglob("*.txt")):
        rel = p.relative_to(root)
        if rel.parts[0] == "broken" or (rel.parts[0] == "strings" and rel.parts[1:2] != ("english",)):
            continue
        out[rel.as_posix()] = p
    return out


def find_file(name):
    want = name.replace("\\", "/").strip("/").lower()
    all_files = files()
    hits = [n for n in all_files if n.lower() in (want, want + ".txt")]
    if not hits:
        near = [n for n in all_files if want.removesuffix(".txt").rsplit("/", 1)[-1] in n.lower()][:8]
        raise ValueError(f"There's no script called {name}." + (f" Similar: {', '.join(near)}." if near else " Leave everything out to list them."))
    return hits[0], all_files[hits[0]]


def search(words, within=None, context=2):
    """Lines that have every word, case ignored. [{file, line, text}], and how many there were in all."""
    want = words.lower().split()
    chosen = [find_file(within)] if within else files().items()
    found, total = [], 0
    for name, path in chosen:
        if not within and name.startswith("strings/"):
            continue
        text, here, shown_to = lines(path), 0, -1
        for i, line in enumerate(text):
            low = line.lower()
            if not all(w in low for w in want):
                continue
            total += 1
            here += 1
            if i <= shown_to or len(found) >= MATCHES or (not within and here > PER_FILE):
                continue
            a, shown_to = max(0, i - context), min(len(text) - 1, i + context)
            found.append({"file": name, "line": i + 1, "text": "\n".join(re.sub(r"\s+$", "", t.expandtabs(3)) for t in text[a:shown_to + 1])})
    return found, total
