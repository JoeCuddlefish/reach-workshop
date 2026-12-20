"""Writes lib/megalo-api.json (what autocomplete and hover help know) from the script reference, rvt-ai-docs.

Usage: python scripts/generate-api.py [rvt-ai-docs folder]
The reference is ReachVariantTool's own documentation, which is CC0.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent.parent / "rvt-ai-docs"

# Words an argument takes that have no page of their own. Each must be in the reference's description of the argument.
WORDS = {
    ("place_at_me", "flags"): "none never_garbage_collect suppress_effect absolute_orientation",
    ("set_waypoint_priority", "priority"): "low normal high blink",
    ("set_shape", "type"): "none sphere cylinder box",
    ("attach_to", "reference_frame"): "relative absolute",
    ("set_weapon_pickup_priority", "priority"): "normal high automatic",
    ("add_weapon", "mode"): "primary secondary force",
    ("remove_weapon", "mode"): "primary secondary",
    ("get_weapon", "which"): "primary secondary",
    ("has_alliance_status", "status"): "friendly neutral enemy",
    ("set_loadout_palette", "palette"): "none spartan_tier_1 spartan_tier_2 spartan_tier_3 elite_tier_1 elite_tier_2 elite_tier_3",
    ("set_meter_params", "type"): "none timer number",
    ("killer_type_is", "types"): "none guardians suicide kill betrayal quit",
    ("show_message_to", "who"): "all_players",
    ("play_sound_for", "who"): "all_players",
}
VALUE_PAGES = ["object-type", "sound", "incident", "widget-icon", "waypoint-icon", "engine-icon", "variant-string-id", "player-set"]
# The reference gives these the wrong type.
TYPES = {"no_player": "player", "no_team": "team"}


def plain(text):
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text or "")
    return re.sub(r"\\([\[\]*_<>#.])", r"\1", text).replace("*", "").strip()


def values(page):
    """The definition list of a page: a name on its own line (with two spaces after it), then what it is."""
    text = (DOCS / "docs/script/api" / page).read_text(encoding="utf-8").split("---", 2)[2]
    out, waiting = {}, []
    for line in text.splitlines():
        m = re.fullmatch(r"`?([a-z0-9][a-z0-9_]*)`?(?: \(([^)]+)\))?  ", line)
        if m:
            waiting.append((m.group(1), m.group(2)))
        elif waiting and line.strip():
            for name, friendly in waiting:
                out.setdefault(name, " ".join(x for x in ((friendly + ".") if friendly else "", plain(line)) if x))
            waiting = []
    return out


def split_words(text, words):
    """"One of these: low Hard to see. high Easy to see." as the intro and {word: what it is}."""
    if words[0] == "none" and text.startswith("The word none, or"):
        intro, found = split_words(text, words[1:])
        return intro, {"none": "", **found}
    found, at = [], 0
    for w in words:
        m = re.compile(rf"(?:^|(?<=\s)){w}(?=\s+[A-Z]|\s*$|\s+(?:{'|'.join(words)})\b)").search(text, at)
        if not m:
            return text, {w: "" for w in words}
        found.append((w, m.start(), m.end()))
        at = m.end()
    ends = [start for _, start, _ in found[1:]] + [len(text)]
    return text[:found[0][1]].strip(), {w: text[end:stop].strip() for (w, _, end), stop in zip(found, ends)}


def main():
    data = json.loads((DOCS / "api/api.json").read_text(encoding="utf-8"))
    entries, used = [], set()
    for e in data["entries"]:
        x = {"n": e["name"], "o": e["owner"], "k": e["kind"], "t": TYPES.get(e["name"]) or e.get("type") or e.get("returns"), "d": plain(e["blurb"]),
             "a": e.get("alias"), "i": e.get("indexed") or None, "r": e.get("read_only") or None, "u": e.get("source_url"), "x": e.get("example")}
        if e["kind"] in ("action", "condition", "accessor"):
            x["p"] = []
            for a in e.get("args") or []:
                p = {"n": a["name"] or a["type"] or "value", "t": (a["type"] or "").replace("_", "-") or None, "d": plain(a["description"])}
                words = WORDS.get((e["name"], a["name"]))
                if words:
                    missing = [w for w in words.split() if not re.search(rf"\b{w}\b", a["description"] or "")]
                    if missing:
                        raise SystemExit(f"{e['name']}({a['name']}): not in the reference: {missing}")
                    p["d"], p["v"] = split_words(p["d"], words.split())
                    used.add((e["name"], a["name"]))
                x["p"].append({k: v for k, v in p.items() if v})
        if e["owner"] == "enums":
            x["v"] = values(Path(e["doc"]).relative_to("docs/script/api"))
        entries.append({k: v for k, v in x.items() if v is not None})
    if set(WORDS) - used:
        raise SystemExit(f"no such argument: {set(WORDS) - used}")
    lists = {p: values(p + ".md") for p in VALUE_PAGES}
    for name, found in lists.items():
        print(f"  {name}: {len(found)} values")
        if len(found) < 5:
            raise SystemExit(f"{name}: almost nothing was found; the page's layout must have changed")
    out = ROOT / "lib/megalo-api.json"
    out.write_text(json.dumps({"entries": entries, "values": lists}, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {out} ({len(entries)} entries, {out.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
