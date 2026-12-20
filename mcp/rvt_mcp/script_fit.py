"""Gives a gametype the scripted options, player traits, stats, HUD widgets and Forge labels a script uses.

In ReachVariantTool these live in the gametype (the Script Editor's pages), not in the Megalo code: the code only
refers to them by number (script_widget[0], script_traits[2], script_option[1], player.script_stat[0]) or, for Forge
labels, by number or name. A script compiled into a gametype that lacks them fails ("no widgets are defined").

plan() finds settings that make the script compile, trying in order:
  1. the gametype as it is (or with its scripted content cleared, for a fresh start from a stock gametype);
  2. a copy of the scripted content of a "donor" gametype the script already compiles into (exact names and values);
  3. blank, numbered placeholders for whatever the script uses that's missing.
Every attempt is a real compile check; nothing is saved.
"""
import copy
import re
from pathlib import Path

from . import rvt

# The parts of the settings' "script" section that belong to a script. Names and descriptions in these refer to
# "strings" by index, so they always travel together.
KEYS = ("strings", "options", "traits", "stats", "widgets", "forge_labels", "required_object_types")

LABEL_DEFAULTS = {"map_must_have_at_least": 0, "number": 0, "object_type": "none", "requires_assigned_team": False,
                  "requires_number": False, "requires_object_type": False, "team": "none"}


def _code(text):
    """The script without comments (block comments --[[ ]] and line comments --)."""
    text = re.sub(r"--\[\[.*?\]\]", "", text, flags=re.S)
    return re.sub(r"--[^\n]*", "", text)


def needs(text):
    """What a script refers to: counts of widgets, trait sets, options and stats, and Forge labels by name or number."""
    code = _code(text)

    def count(name):
        found = [int(n) for n in re.findall(rf"\b{name}\s*\[\s*(\d+)\s*\]", code)]
        return max(found) + 1 if found else 0

    label_refs = re.findall(r'\bwith\s+label\s+("[^"]*"|\d+)', code) + re.findall(r'has_forge_label\s*\(\s*("[^"]*"|\d+)\s*\)', code)
    names, numbers = [], []
    for ref in label_refs:
        if ref.startswith('"'):
            if ref[1:-1] not in names:
                names.append(ref[1:-1])
        else:
            numbers.append(int(ref))
    return {
        "widgets": count("script_widget"),
        "traits": count("script_traits"),
        "options": count("script_option"),
        "stats": count("script_stat"),
        "label_names": names,
        "labels": max(numbers) + 1 if numbers else 0,
    }


def _string_text(strings, index):
    """A string table entry is plain text (every language the same) or one text per language."""
    if isinstance(index, int) and 0 <= index < len(strings):
        entry = strings[index]
        return entry.get("english") if isinstance(entry, dict) else entry
    return None


def add_placeholders(data, need):
    """Adds blank, numbered entries for whatever `need` asks for that `data` lacks. Returns what was added."""
    strings = data["strings"]

    def string(text):
        strings.append(text)  # plain text: the same in every language
        return len(strings) - 1

    added = {}
    empty = None

    def blank():
        nonlocal empty
        if empty is None:
            empty = string("")
        return empty

    while len(data["widgets"]) < need["widgets"]:
        data["widgets"].append({"position": 0})
        added["widgets"] = added.get("widgets", 0) + 1
    while len(data["traits"]) < need["traits"]:
        n = len(data["traits"]) + 1
        data["traits"].append({"name": string(f"Traits {n}"), "description": blank(), "traits": {}})
        added["traits"] = added.get("traits", 0) + 1
    while len(data["options"]) < need["options"]:
        n = len(data["options"]) + 1
        off, on = string("Off"), string("On")
        data["options"].append({"type": "enum", "name": string(f"Option {n}"), "description": blank(), "default_index": 0,
                                "current_index": 0, "range": None,
                                "values": [{"value": 0, "name": off, "description": blank()},
                                           {"value": 1, "name": on, "description": blank()}]})
        added["options"] = added.get("options", 0) + 1
    while len(data["stats"]) < need["stats"]:
        n = len(data["stats"]) + 1
        data["stats"].append({"format": "number", "group_by_team": False, "name": string(f"Stat {n}"), "sort_order": "descending"})
        added["stats"] = added.get("stats", 0) + 1
    have = {_string_text(strings, label.get("name")) for label in data["forge_labels"]}
    for name in need["label_names"]:
        if name not in have:
            data["forge_labels"].append(dict(LABEL_DEFAULTS, name=string(name)))
            added["forge_labels"] = added.get("forge_labels", 0) + 1
    while len(data["forge_labels"]) < need["labels"]:
        data["forge_labels"].append(dict(LABEL_DEFAULTS, name=None))
        added["forge_labels"] = added.get("forge_labels", 0) + 1
    return added


def script_data(settings):
    """The script-owned parts of a gametype's settings, plus its generic name (an index into the same strings)."""
    section = settings.get("script", {})
    data = {k: copy.deepcopy(section.get(k, [])) for k in KEYS}
    generic = (section.get("metadata_strings") or {}).get("generic_name")
    if generic is not None:
        data["generic_name"] = generic
    return data


def counts(data):
    return {k: len(data[k]) for k in KEYS if k != "strings" and data[k]}


def as_imports(data):
    """The settings imports that give a gametype `data`, in order. RVT applies "strings" before the lists that refer to
    them and won't drop a string still in use, so: empty the lists, then set the strings, then fill the lists."""
    lists = [k for k in KEYS if k != "strings"]
    strings = {"strings": data["strings"]}
    if "generic_name" in data:  # the base gametype's name ("Slayer") lives in the same table
        strings["metadata_strings"] = {"generic_name": data["generic_name"]}
    return [{"script": {k: [] for k in lists}}, {"script": strings}, {"script": {k: data[k] for k in lists}}]


def _check(variant, script_path, data, inline_ifs):
    ok, report, _ = rvt.apply(variant, settings=as_imports(data) if data is not None else None, script_path=script_path,
                              check_only=True, inline_ifs=inline_ifs)
    errors = (report.get("compile") or {}).get("errors") or []
    return ok, errors, report


def plan(variant, script_path, donors=(), clear=False, inline_ifs=False):
    """Returns {fits, source, donor, data, added, errors}. `data` is the "script" settings to import (None: no change)."""
    text = Path(script_path).read_text(encoding="utf-8", errors="replace")
    current = script_data(rvt.export_settings(variant)[0])
    # Clearing keeps the string table: the gametype's generic name is in it, and unused strings do no harm.
    start = dict({k: [] for k in KEYS}, strings=current["strings"]) if clear else current
    tried = []

    ok, errors, _ = _check(variant, script_path, start if clear else None, inline_ifs)
    if ok:
        return {"fits": True, "source": "cleared" if clear else "as_is", "donor": None, "data": start if clear else None,
                "added": {}, "errors": []}
    tried.append(("as_is", errors))

    for donor in donors:
        try:
            data = script_data(rvt.export_settings(donor)[0])
        except rvt.RVTError:
            continue
        ok, errors, _ = _check(variant, script_path, data, inline_ifs)
        if ok:
            return {"fits": True, "source": "donor", "donor": str(donor), "data": data, "added": counts(data), "errors": []}

    data = copy.deepcopy(start)
    need = needs(text)
    added = add_placeholders(data, need)
    for _ in range(3):
        ok, errors, _ = _check(variant, script_path, data, inline_ifs)
        if ok:
            return {"fits": True, "source": "placeholders", "donor": None, "data": data, "added": added, "errors": []}
        # Forge labels by number that the text scan missed: the compiler names the highest.
        more = [int(m) for e in errors for m in re.findall(r"Forge label with index (\d+)", str(e.get("message", "")))]
        if not more:
            break
        extra = add_placeholders(data, dict(need, widgets=0, traits=0, options=0, stats=0, label_names=[], labels=max(more) + 1))
        for k, v in extra.items():
            added[k] = added.get(k, 0) + v
    return {"fits": False, "source": None, "donor": None, "data": None, "added": {}, "errors": errors or tried[-1][1]}
