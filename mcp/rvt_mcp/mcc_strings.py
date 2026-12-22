"""File tools for maps (.mvar) and gametypes (.bin/.dat), ported from the MCC Map & Gametype
String Editor (github.com/JoeCuddlefish/MCC-Map-Gametype-String-Editor, MIT License,
Copyright (c) 2025 JoeCuddlefish).

Kept from the String Editor as-is (functions marked "verbatim"): how titles and descriptions
are read, the limits (titles 1-32 characters, descriptions 1-127), the protected built-in
file list, file-name sanitizing, and Alphabetize Folder's naming rules.

Changed, and why: the String Editor writes a new title by searching the whole file, as a bit
string, for the old title in UTF-16LE and replacing the first three matches; matches after
the first are replaced without padding. That reaches the two places it is meant to (the
content header's fixed 128-character fields, and the copy packed into the mpvr/mvar
bitstream), but testing it on copies of real files showed that:
  * the packed copy is really UTF-16BE, null-terminated, 8 bits before where the LE pattern
    matches. The LE match only lines up because ASCII high bytes are zero, so titles with
    other characters are byte-swapped in the packed copy or not found;
  * replacing it with text of another length shifts the rest of the file, not just the rest
    of the block, so the end-of-file block moves and ReachVariantTool can no longer open
    the result (MCC tolerates it);
  * when the description contains the title, the second match is inside the description
    field, so the content header itself shifts and the mpvr/mvar block header moves.
So set_strings() writes the same text to the same places, but by position: the header
fields in their own encoding (as read_string_at_offset reads them), and the packed copy in
UTF-16BE, located by its exact current contents (title, null, description, null). The rest
of that block's bitstream is shifted within the block, whose size never changes, and the
block's checksum is updated when it is in the format ReachVariantTool writes. Every change
is backed up first and checked before it is written.
"""
import ast
import hashlib
import json
import os
import re
import tempfile
import time
from pathlib import Path

from . import backups, config

TITLE_LIMIT = 32
DESCRIPTION_LIMIT = 127
TITLE_OFFSET = 0x0C0        # content header (chdr) title, 128 UTF-16 code units
DESCRIPTION_OFFSET = 0x1C0  # content header (chdr) description, 128 UTF-16 code units
BROWSE_EXTENSIONS = (".bin", ".dat", ".mvar")   # the String Editor's file picker filter
ALPHABETIZE_EXTENSIONS = (".mvar", ".bin")      # what its "Alphabetize Folder" renames
AFTER_OFFICIAL = "zz "  # sorts after all of MCC's own files, also zealot_arena_031.mvar. In file names only: the game shows titles


# --- protected files ---------------------------------------------------------------------

_protected = None


def protected_files():
    """The String Editor's `excluded_files`: built-in files it refuses to rename or edit.

    Read from the String Editor's source when available (so edits to that list carry over),
    else from the snapshot shipped alongside this module.
    """
    global _protected
    if _protected is None:
        names = None
        src = config.STRING_EDITOR_SOURCE
        if src.is_file():
            try:
                tree = ast.parse(src.read_text(encoding="utf-8"))
                for node in ast.walk(tree):
                    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "excluded_files" for t in node.targets):
                        names = ast.literal_eval(node.value)
                        break
            except (SyntaxError, ValueError):
                names = None
        if names is None:
            names = json.loads((Path(__file__).parent / "protected_files.json").read_text(encoding="utf-8"))
        _protected = set(names)
    return _protected


def is_protected(path):
    return Path(path).name in protected_files()


# --- verbatim from ReachStringEditor.py ----------------------------------------------------

def read_string_at_offset(data):  # verbatim
    major = int.from_bytes(data[0x3C:0x3E], 'big')
    minor = int.from_bytes(data[0x3E:0x40], 'big')
    if major == 0xFFFF or (major == 0 and minor == 0xFFFF):
        encoding = 'utf-16-le'
        title = data[0x0C0:0x1C0].decode(encoding).split('\0', maxsplit=1)[0]
        desc = data[0x1C0:0x2C0].decode(encoding).split('\0', maxsplit=1)[0]
        return title, desc

    if data[0x0C0] == 0:
        title = data[0x0C0:0x1C0].decode('utf-16-be').split('\0', maxsplit=1)[0]
    else:
        title = data[0x0C0:0x1C0].decode('utf-16-le').split('\0', maxsplit=1)[0]

    if data[0x1C0] == 0:
        desc = data[0x1C0:0x2C0].decode('utf-16-be').split('\0', maxsplit=1)[0]
    else:
        desc = data[0x1C0:0x2C0].decode('utf-16-le').split('\0', maxsplit=1)[0]

    return title, desc


def sanitize_title(filename):  # verbatim (MainApplication.sanitize_title)
    invalid_chars = '<>:"/\\|?*'
    invalid_chars += ''.join(chr(i) for i in range(32))
    for char in invalid_chars:
        filename = filename.replace(char, '')
    return filename


# --- tool implementations ------------------------------------------------------------------

def read_strings(path):
    data = Path(path).read_bytes()
    title, description = read_string_at_offset(data)
    info = {"path": str(path), "file_name": Path(path).name, "title": title, "description": description,
            "protected": is_protected(path), "size": len(data)}
    damage = find_damage(data)
    if damage:
        info["damage"] = damage
    base = base_map_id(data)
    if base is not None and Path(path).suffix.lower() == ".mvar":
        info["base_map_id"] = base
    return info


BASE_MAP_OFFSET = 0x6C  # content header (chdr): the map a map variant is built on, int32 little-endian (-1 in gametypes)


def base_map_id(data):
    """The map ID a map variant is built on (3006 Forge World, 1000 Sword Base…), or None if it can't be read."""
    if data[:4] != b"_blf" or data[0x30:0x34] != b"chdr" or len(data) < BASE_MAP_OFFSET + 4:
        return None
    v = int.from_bytes(data[BASE_MAP_OFFSET:BASE_MAP_OFFSET + 4], "little", signed=True)
    return v if v > 0 else None


AUTHOR_OFFSETS = (0x30 + 0x48, 0x30 + 0x6C)  # content header (chdr): created_by, modified_by. Each: time (8), XUID (8, little-endian), name (16)


def authors(path):
    """A file's created_by and modified_by as stored in its content header: {xuid, timestamp, name}, or None."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(0x300)
    except OSError:
        return None
    if data[:4] != b"_blf" or data[0x30:0x34] != b"chdr" or len(data) < AUTHOR_OFFSETS[1] + 32:
        return None
    read = lambda off: {"timestamp": int.from_bytes(data[off:off + 8], "little"), "xuid": int.from_bytes(data[off + 8:off + 16], "little"),
                        "name": data[off + 16:off + 32].split(b"\0")[0].decode("latin-1")}
    return {"created_by": read(AUTHOR_OFFSETS[0]), "modified_by": read(AUTHOR_OFFSETS[1])}


def gamertag(xuid, folders):
    """The name most often saved with this XUID in the files of these folders, or None."""
    want = xuid.to_bytes(8, "little")
    names = {}
    for folder in folders:
        for f in (Path(folder).iterdir() if folder and Path(folder).is_dir() else []):
            try:
                with open(f, "rb") as fh:
                    data = fh.read(0x300)
            except OSError:
                continue
            for off in AUTHOR_OFFSETS:
                if data[:4] == b"_blf" and data[off + 8:off + 16] == want:
                    name = data[off + 16:off + 32].split(b"\0")[0].decode("latin-1")
                    if len(name) > 1:
                        names[name] = names.get(name, 0) + 1
    return max(names, key=names.get) if names else None


def list_files(folder, extensions=BROWSE_EXTENSIONS):
    out = []
    folder = Path(folder)
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if p.is_file() and p.suffix.lower() in extensions:
            try:
                info = read_strings(p)
            except Exception as e:  # damaged or non-Reach file: still list it
                info = {"path": str(p), "file_name": p.name, "error": str(e), "protected": is_protected(p)}
            info["modified"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(p.stat().st_mtime))
            out.append(info)
    return out


# The SHA-1 salt ReachVariantTool uses for the mpvr block (formats/sha1.h).
_MPVR_SHA1_SALT = bytes([
    0xED, 0xD4, 0x30, 0x09, 0x66, 0x6D, 0x5C, 0x4A, 0x5C, 0x36, 0x57, 0xFA, 0xB4, 0x0E, 0x02, 0x2F,
    0x53, 0x5A, 0xC6, 0xC9, 0xEE, 0x47, 0x1F, 0x01, 0xF1, 0xA4, 0x47, 0x56, 0xB7, 0x71, 0x4F, 0x1C, 0x36, 0xEC,
])


def _blocks(data):
    out, off = [], 0
    while off + 12 <= len(data):
        sig, size = data[off:off + 4], int.from_bytes(data[off + 4:off + 8], "big")
        out.append((off, sig, size))
        if sig == b"_eof" or size < 12 or off + size > len(data):
            break
        off += size
    return out


def _to_bits(b):
    return bin(int.from_bytes(b, "big"))[2:].zfill(len(b) * 8) if b else ""


def _from_bits(s):
    return int(s, 2).to_bytes(len(s) // 8, "big") if s else b""


def _field_is_le(data, offset):
    """The encoding read_string_at_offset uses for the header field at (offset)."""
    major = int.from_bytes(data[0x3C:0x3E], "big")
    minor = int.from_bytes(data[0x3E:0x40], "big")
    if major == 0xFFFF or (major == 0 and minor == 0xFFFF):
        return True
    return data[offset] != 0


def _mpvr_hash_valid(data, off):
    length = int.from_bytes(data[off + 0x24:off + 0x28], "little")
    if not 0 < length <= int.from_bytes(data[off + 4:off + 8], "big") - 0x28:
        return False
    body = data[off + 0x28:off + 0x28 + length]
    return hashlib.sha1(_MPVR_SHA1_SALT + length.to_bytes(4, "big") + body).digest() == data[off + 0x0C:off + 0x20]


def _write_mpvr_hash(data, off, length):
    data[off + 0x24:off + 0x28] = length.to_bytes(4, "little")
    body = bytes(data[off + 0x28:off + 0x28 + length])
    data[off + 0x0C:off + 0x20] = hashlib.sha1(_MPVR_SHA1_SALT + length.to_bytes(4, "big") + body).digest()


EOF_HEADER = b"_eof\x00\x00\x00\x11"  # the end-of-file block's signature and size


def file_layout(data):
    """(offset, signature, size, expected offset of the end-of-file block) of the mpvr/mvar block; ValueError if unreadable.

    The data block follows the content header (chdr), whose block header gives its size: 0x2C0 in Reach, so 0x2F0.
    """
    if data[:4] != b"_blf" or data[0x30:0x34] != b"chdr":
        raise ValueError("not a Halo: Reach map or gametype file (no _blf/chdr header)")
    off = 0x30 + int.from_bytes(data[0x34:0x38], "big")
    sig = data[off:off + 4]
    if sig not in (b"mpvr", b"mvar"):
        found = min((i for i in (data.find(b"mpvr", 0x30), data.find(b"mvar", 0x30)) if i >= 0), default=-1)
        detail = f" (it starts {found - off:+d} bytes away)" if found >= 0 else ""
        raise ValueError("the map/gametype data block isn't where it belongs, so the file's header itself has been shifted" + detail)
    size = int.from_bytes(data[off + 4:off + 8], "big")
    return off, sig, size, off + size


def end_marker_shift(data):
    """How many bytes the end-of-file block sits from where it belongs: 0 if in place, None if it's missing."""
    off, _, _, expected = file_layout(data)
    if data[expected:expected + 8] == EOF_HEADER:
        return 0
    found = []
    i = data.find(EOF_HEADER, off + 12)
    while i != -1:
        found.append(i)
        i = data.find(EOF_HEADER, i + 1)
    return min(found, key=lambda x: abs(x - expected)) - expected if found else None


def find_damage(data):
    """Structural problems, such as those left by older String Editor saves. Empty list = looks normal."""
    try:
        shift = end_marker_shift(data)
    except ValueError as e:
        return [str(e)]
    problems = []
    if shift is None:
        problems.append("the end-of-file marker is missing")
    elif shift:
        problems.append(f"the end-of-file marker is {abs(shift)} bytes {'later' if shift > 0 else 'earlier'} than it should be "
                        "(text was saved with a different length and the rest of the file shifted); this can be repaired")
    title, description = read_string_at_offset(data)
    off = file_layout(data)[0]
    if _to_bits((title + "\0" + description + "\0").encode("utf-16-be")) not in _to_bits(data[off + 12:]):
        problems.append("the title/description in the file header differ from the copy stored with the map/gametype data")
    if shift == 0:
        declared = int.from_bytes(data[0x44:0x48], "little")
        extra = len(data) - declared
        if extra not in (0, 464):  # files saved by MCC end with 464 extra bytes
            problems.append(f"{extra:+d} bytes compared with the length in the header (unusual, but not the String Editor's kind of damage)")
    return problems


def repair_data(data):
    """Undoes the shift left by a length-changing String Editor save. Returns the repaired bytes; ValueError if it can't."""
    _, _, _, expected = file_layout(data)
    shift = end_marker_shift(data)
    if shift is None:
        raise ValueError("the end-of-file marker is missing, so there's nothing to line back up")
    if shift == 0:
        raise ValueError("the file's layout is already normal; there's nothing to repair")
    actual = expected + shift
    if shift < 0:
        # Text got shorter: everything after it moved up. Put the block's lost padding back before the end marker.
        repaired = data[:actual] + b"\0" * -shift + data[actual:]
    else:
        # Text got longer: the block's contents spilled past its end. Only padding (zeros) may be dropped.
        if any(data[actual - shift:actual]):
            raise ValueError("the map/gametype data grew past the end of its block, so lining it back up would cut off real data")
        repaired = data[:actual - shift] + data[actual:]
    if end_marker_shift(repaired) != 0:
        raise ValueError("the repair didn't line the file back up")
    return repaired


def repair_file(path, dry_run=False):
    path = Path(path)
    data = path.read_bytes()
    before = find_damage(data)
    repaired = repair_data(data)
    after = find_damage(repaired)
    result = {"path": str(path), "problems_before": before, "problems_after": after,
              "size_before": len(data), "size_after": len(repaired), "dry_run": dry_run}
    if path.suffix.lower() in (".bin", ".dat") and file_layout(repaired)[1] == b"mpvr":
        with tempfile.TemporaryDirectory(prefix="mcc-repair-") as tmp:
            candidate = Path(tmp) / path.name
            candidate.write_bytes(repaired)
            settings = _rvt_settings(candidate)
            if settings is not None:
                result["checked_with_rvt"] = f"ReachVariantTool opens the repaired file (title {settings['metadata']['title']!r})"
            elif _rvt_settings(path) is not None:
                raise ValueError("ReachVariantTool could open the damaged file but not the repaired one; not repaired")
    if not dry_run:
        result["backup"] = backups.backup_files("repair", [path])
        path.write_bytes(repaired)
    return result


def rewrite_strings(data, title, description):
    """Returns (new bytes, notes) with the title and description changed in every copy."""
    shift = end_marker_shift(data)  # also checks the header and block layout
    if shift is None:
        raise ValueError("the file's end-of-file marker is missing, so it isn't safe to edit")
    if shift:
        raise ValueError(f"this file was damaged by an earlier save (its end-of-file marker is {abs(shift)} bytes out of place); "
                         "repair it first (mcc_repair_file)")
    old_title, old_description = read_string_at_offset(data)
    out = bytearray(data)
    notes = []
    for offset, text in ((TITLE_OFFSET, title), (DESCRIPTION_OFFSET, description)):
        encoded = text.encode("utf-16-le" if _field_is_le(data, offset) else "utf-16-be")
        if len(encoded) > 254:
            raise ValueError("text too long for the header field")
        out[offset:offset + 256] = encoded.ljust(256, b"\0")

    off, sig, size, end = file_layout(data)
    start = off + 0x0C
    region = _to_bits(data[start:end])
    old_bits = _to_bits((old_title + "\0" + old_description + "\0").encode("utf-16-be"))
    new_bits = _to_bits((title + "\0" + description + "\0").encode("utf-16-be"))
    hits = []
    i = region.find(old_bits)
    while i != -1 and len(hits) < 2:
        hits.append(i)
        i = region.find(old_bits, i + 1)
    if len(hits) > 1:
        raise ValueError(f"the {sig.decode()} block holds the old title and description more than once, so it isn't clear which copy to change")
    if not hits:
        notes.append(f"The copy packed in the {sig.decode()} block doesn't match the header's title and description "
                     "(an earlier edit changed only one of them), so only the content header was changed.")
        return bytes(out), notes
    p = hits[0]
    delta = len(new_bits) - len(old_bits)
    name = sig.decode()
    block = data[start:end]
    free = len(block) - len(block.rstrip(b"\0"))
    shifted = region[:p] + new_bits + region[p + len(old_bits):]
    if delta > 0:
        if "1" in shifted[-delta:]:
            raise ValueError(f"the {name} block has {free} bytes free and the new text needs {delta // 8}; "
                             "use a shorter title or description")
        shifted = shifted[:-delta]
    elif delta < 0:
        shifted += "0" * -delta
    out[start:end] = _from_bits(shifted)
    notes.append(f"Changed the copy packed in the {sig.decode()} block (UTF-16BE at bit {p} of the block body); "
                 f"the rest of the block moved {abs(delta) // 8} bytes {'later' if delta > 0 else 'earlier'}" if delta else
                 f"Changed the copy packed in the {sig.decode()} block (UTF-16BE at bit {p} of the block body).")
    if sig == b"mpvr":
        if _mpvr_hash_valid(data, off):
            old_length = int.from_bytes(data[off + 0x24:off + 0x28], "little")
            _write_mpvr_hash(out, off, old_length + delta // 8)
            notes.append("Updated the mpvr block's SHA-1 checksum and data length.")
        else:
            notes.append("The mpvr checksum isn't in the format ReachVariantTool writes (the file was saved by MCC); left as it was.")
    return bytes(out), notes


def _rvt_settings(path):
    """RVT's JSON export of a gametype, or None if RVT can't load it or isn't installed."""
    try:
        from . import rvt
        settings, _ = rvt.export_settings(path)
        return settings
    except Exception:
        return None


def _differences(a, b, path=""):
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in set(a) | set(b):
            out += _differences(a.get(k), b.get(k), f"{path}.{k}" if path else k)
        return out
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        out = []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _differences(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [path]


_ALLOWED_SETTING_CHANGES = ("metadata.title", "metadata.description", "advanced.content_header.title",
                            "advanced.content_header.description", "advanced.content_header.title_utf16",
                            "advanced.content_header.description_utf16")


def set_strings(path, title=None, description=None):
    """Changes a map or gametype's title and/or description, like the String Editor's Save Changes."""
    path = Path(path)
    if is_protected(path):
        raise PermissionError("This file is protected and cannot be renamed.")  # the String Editor's message
    if title is None and description is None:
        raise ValueError("Give a new title, a new description, or both.")
    if title is not None and not (1 <= len(title) <= TITLE_LIMIT):
        raise ValueError(f"Title must be between 1 and {TITLE_LIMIT} characters.")
    if description is not None:
        description = description.rstrip()
        if not (1 <= len(description) <= DESCRIPTION_LIMIT):
            raise ValueError(f"Description must be between 1 and {DESCRIPTION_LIMIT} characters.")

    data = path.read_bytes()
    old_title, old_description = read_string_at_offset(data)
    title = old_title if title is None else title
    description = old_description if description is None else description
    if (title, description) == (old_title, old_description):
        return {"path": str(path), "changed": [], "title": old_title, "description": old_description, "backup": None}
    try:
        new, notes = rewrite_strings(data, title, description)
    except ValueError as e:
        raise ValueError(f"Not changed: {e}.") from None

    # Check the result before writing it.
    if _blocks(new) != _blocks(data) or len(new) != len(data):
        raise ValueError("Not changed: the edit would have altered the file's block layout.")
    if read_string_at_offset(new) != (title, description):
        raise ValueError("Not changed: the new title or description didn't read back correctly.")
    if path.suffix.lower() in (".bin", ".dat") and file_layout(data)[1] == b"mpvr":
        with tempfile.TemporaryDirectory(prefix="mcc-strings-") as tmp:
            before = _rvt_settings(path)
            if before is not None:
                candidate = Path(tmp) / path.name
                candidate.write_bytes(new)
                after = _rvt_settings(candidate)
                if after is None:
                    raise ValueError("Not changed: ReachVariantTool could open the original but not the edited file.")
                unexpected = [d for d in _differences(before, after) if not d.startswith(_ALLOWED_SETTING_CHANGES)]
                if unexpected:
                    raise ValueError(f"Not changed: the edit would also have changed {', '.join(unexpected[:5])}.")
                notes.append("Checked with ReachVariantTool: only the title and description changed.")

    changed = [name for name, old, new_value in (("title", old_title, title), ("description", old_description, description)) if old != new_value]
    backup_id = backups.backup_files("set_strings", [path])
    path.write_bytes(new)
    return {"path": str(path), "changed": changed, "title": title, "description": description,
            "previous": {"title": old_title, "description": old_description}, "notes": notes, "backup": backup_id}


def rename_file(path, new_name, overwrite=False):
    path = Path(path)
    if is_protected(path):
        raise PermissionError("This file is protected and cannot be renamed.")
    if os.path.basename(new_name) != new_name or not new_name.strip():
        raise ValueError("new_name must be a file name, not a path.")
    target = path.with_name(new_name)
    if target == path:
        return {"renamed": False, "path": str(path)}
    if target.exists() and not overwrite:
        raise FileExistsError(f"{target.name} already exists. Pass overwrite=true to replace it.")
    backup_id = backups.backup_files("rename", [target] if target.exists() else [], renames=[(path, target)])
    os.replace(path, target)
    warning = None
    if target.suffix.lower() != path.suffix.lower():
        warning = f"The extension changed from {path.suffix} to {target.suffix}; MCC may not list the file."
    return {"renamed": True, "from": str(path), "to": str(target), "backup": backup_id, "warning": warning}


def alphabetize_folder(folder, prefix="", dry_run=True):
    """Alphabetize one folder (see alphabetize); kept for the mcc_alphabetize_folder tool."""
    r = alphabetize([folder], prefix, dry_run)
    out = {"folder": str(Path(folder)), "dry_run": dry_run,
           "renames": [{"from": x["from"], "to": x["to"]} for x in r["renames"]], "ignored": r["ignored"], "skipped": r["skipped"]}
    if "backup" in r:
        out["renamed"], out["backup"] = r["renamed"], r["backup"]
    return out


_STAMP = r"\d{4}-\d{2}-\d{2} \d{4}"


def _stamp(path):
    return time.strftime("%Y-%m-%d %H%M", time.localtime(path.stat().st_mtime))


def plan_alphabetize(folder, prefix=""):
    """Which files in (folder) to rename so each file name is its title, MCC listing files by name.

    Unlike the String Editor's version, running it again changes nothing. Stock (protected) files are
    never renamed. When several files share a title, the one already named after it keeps that name
    (or else the oldest gets it), and the others get the date they were last saved:
    "Title 2026-12-19 1154.bin", plus " (2)" if two were saved in the same minute. Names the String
    Editor gave duplicates ("Title(1).bin") are left as they are. Returns (moves, skipped, ignored):
    moves are (path, new name, title).
    """
    folder = Path(folder)
    entries, skipped, ignored = [], [], 0
    names = []
    for p in sorted(folder.iterdir(), key=lambda x: x.name.lower()):
        if not p.is_file():
            continue
        names.append(p.name)
        if p.suffix.lower() not in ALPHABETIZE_EXTENSIONS or is_protected(p):
            ignored += 1
            continue
        try:
            title, _ = read_string_at_offset(p.read_bytes())
        except Exception as e:
            skipped.append({"path": str(p), "reason": f"its title can't be read ({e})"})
            continue
        clean = sanitize_title(title).strip()
        if not clean:
            skipped.append({"path": str(p), "reason": "it has no title"})
            continue
        entries.append({"path": p, "base": prefix + clean, "stem": p.stem, "ext": p.suffix, "mtime": p.stat().st_mtime, "title": title})

    groups = {}
    for e in entries:
        groups.setdefault(e["base"].lower(), []).append(e)
    staying, moving = [], []  # moving: (entry, wants the plain name)
    for g in groups.values():
        g.sort(key=lambda e: (e["mtime"], e["stem"].lower()))
        exact = [e for e in g if e["stem"] == e["base"]]
        plain_holder = exact[0] if exact else g[0]
        for e in g:
            esc = re.escape(e["base"])
            if e["stem"] == e["base"]:
                staying.append(e)
            elif e is plain_holder:
                moving.append((e, True))
            elif exact and (re.fullmatch(esc + " " + _STAMP + r"( \(\d+\))?", e["stem"]) or re.fullmatch(esc + r" ?\(\d+\)", e["stem"])):
                staying.append(e)
            else:
                moving.append((e, False))

    moving_names = {e["path"].name.lower() for e, _ in moving}
    occupied = {n.lower() for n in names if n.lower() not in moving_names}
    moves = []
    for e, plain in sorted(moving, key=lambda m: (not m[1], m[0]["mtime"])):  # plain names first
        candidates = []
        if plain:
            candidates.append(e["base"] + e["ext"])
        dated = f"{e['base']} {_stamp(e['path'])}"
        candidates += [dated + e["ext"]] + [f"{dated} ({n}){e['ext']}" for n in range(2, 1000)]
        new = next(c for c in candidates if c.lower() not in occupied)
        occupied.add(new.lower())
        if new != e["path"].name:
            moves.append((e["path"], new, e["title"]))
    return moves, skipped, ignored


def _rename_all(moves):
    """Renames through temporary names, so files can swap names; undone if any step fails. Returns the steps."""
    steps, pending = [], []
    try:
        for i, (src, new, _) in enumerate(moves):
            tmp = src.with_name(f".alphabetize-{os.getpid()}-{i}.tmp")
            os.rename(src, tmp)
            steps.append((src, tmp))
            pending.append((tmp, src.with_name(new)))
        for tmp, dst in pending:
            if dst.exists() and not os.path.samefile(dst, tmp):
                raise FileExistsError(f"{dst.name} appeared while renaming")
            os.rename(tmp, dst)
            steps.append((tmp, dst))
    except Exception:
        for a, b in reversed(steps):
            try:
                os.rename(b, a)
            except OSError:
                pass
        raise
    return steps


def alphabetize(folders, prefix="", dry_run=True):
    """plan_alphabetize over several folders; with dry_run false, renames with one backup (undo with restore).

    prefix: for every folder, or a function that gives a folder's."""
    renames, skipped, ignored, moves = [], [], 0, []
    for folder in folders:
        m, s, i = plan_alphabetize(folder, prefix(folder) if callable(prefix) else prefix)
        moves += m
        skipped += s
        ignored += i
        renames += [{"folder": str(Path(folder)), "from": src.name, "to": new, "title": title,
                     "from_path": str(src), "to_path": str(src.with_name(new))} for src, new, title in m]
    result = {"dry_run": dry_run, "renames": renames, "skipped": skipped, "ignored": ignored}
    if dry_run or not moves:
        return result
    backup_id = backups.backup_files("alphabetize", [])
    steps = _rename_all(moves)
    backups.add_renames(backup_id, steps)
    result["renamed"] = len(moves)
    result["backup"] = backup_id
    return result

