"""Tests the file that MCC hot reloads against ReachVariantTool's own. Needs ReachVariantTool and MCC's stock gametypes.

  python tools/tests/test_hot_reload.py

MCC loads it if it's 20,480 bytes or less, and it doesn't need more bits than there are. Nothing is sent to MCC.
"""
import random
import string
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mcp"))
from rvt_mcp import config, hotreload, rvt  # noqa: E402

failures = []


def check(ok, what, detail=""):
    print(("  ok   " if ok else "  FAIL ") + what + ("" if ok else f"\n{detail}"))
    if not ok:
        failures.append(what)


def problem(variant, out, script=None):
    """(what's wrong with the hot reload file or None, how many bytes the gametype needs, percent of the space used)"""
    file, exact = out.with_suffix(".bin"), out.with_suffix(".mglo")
    ok, report, _ = rvt.apply(variant, [file, exact], script_path=script)
    if not ok:
        return rvt._summarize(report), 0, 0
    ours, theirs = hotreload.bin_to_mglo(file.read_bytes()), exact.read_bytes()
    wrong = ("too big" if len(ours) > 0x5000 else f"{len(theirs) - len(ours)} bytes short" if len(ours) < len(theirs)
             else "different" if ours[:len(theirs)] != theirs or any(ours[len(theirs):]) else None)
    return wrong, len(theirs), report["size"]["percent_used"]


BLOCK = """
for each player do
   current_player.biped.set_waypoint_icon(vip)
   {}current_player.biped.set_waypoint_priority(high)
end
"""


def filler(chars):
    """Script that takes up about this many bytes: text that can't be made smaller."""
    r = random.Random(1)
    text = "".join(r.choices(string.ascii_letters + string.digits + "+-*/=<>()[]", k=chars))
    lines = (f'   game.show_message_to(current_player, none, "{text[i:i + 230]}")' for i in range(0, chars, 230))
    return "\nfor each player do\n" + "\n".join(lines) + "\nend\n"


stock = config.builtin_folder("gametypes")
with tempfile.TemporaryDirectory(prefix="reach-hot-reload-") as tmp, ThreadPoolExecutor(8) as pool:
    tmp = Path(tmp)
    print("[MCC's own gametypes]")
    names = sorted(p for p in stock.glob("*_054.bin"))
    found = list(pool.map(lambda p: (p.name, *problem(p, tmp / p.stem)), names))
    check(len(found) > 20 and not any(w for _, w, *_ in found), f"all {len(found)} are complete", [f for f in found if f[1]])

    # The last thing MCC reads is the magnum's fire delay. When that ended in zeros, they were cut off once a gametype needed more than
    # 19,222 bytes, and MCC didn't load it. (It reads every hot reload as a Multiplayer gametype, so not a Forge one's own settings.)
    slayer, magnum = stock / "slayer_054.bin", tmp / "magnum.bin"
    rvt.apply(slayer, [magnum], settings={"title_update_1": {"magnum_fire_delay": 0}})
    source = rvt.decompile(slayer)[0]
    for base in (slayer, magnum):
        print(f"[{base.name}, nearly full]")

        def grown(job):
            chars, line = job
            script = tmp / f"{base.stem}-{chars}-{bool(line)}.txt"
            script.write_text(source + filler(chars) + BLOCK.format(line), encoding="utf-8")
            return problem(base, script, script)

        start = 9000
        for _ in range(4):  # about a byte per character, so each try gets closer
            start += 19222 - grown((start, ""))[1]
        jobs = [(start + n, line) for n in (*range(-12, 13, 3), 150, 300, 450, 600) for line in ("", "current_player.biped.set_waypoint_visibility(everyone)\n   ")]
        found = list(pool.map(grown, jobs))
        need = [n for _, n, _ in found]
        check(min(need) < 19222 < 19700 < max(need), f"from {min(need)} to {max(need)} bytes, {max(p for *_, p in found)}% full", found)
        check(not any(w for w, *_ in found), "the hot reload file is complete every time", [(j[0], bool(j[1]), *f) for j, f in zip(jobs, found) if f[0]])

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
