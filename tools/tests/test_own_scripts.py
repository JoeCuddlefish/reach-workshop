"""Tests what Python scripts of your own can use: mcp/rvt_mcp. Needs MCC, ReachVariantTool and Halo Map Studio.

  python tools/tests/test_own_scripts.py
"""
import math
import os
import random
import shutil
import sys
import tempfile
from pathlib import Path

from mcp_client import REPO, server_exe

failures = []


def check(ok, what, detail=""):
    print(("  ok   " if ok else "  FAIL ") + what + ("" if ok else f"\n{detail}"))
    if not ok:
        failures.append(what)


tmp = Path(tempfile.mkdtemp(prefix="reach-scripts-"))
os.environ.update(REACH_SERVER=str(server_exe()), RVT_MCP_WORKSPACE=str(tmp / "work"), RVT_MCP_BACKUP_DIR=str(tmp / "backups"))
sys.path.insert(0, str(REPO / "mcp"))
from rvt_mcp import mapfile, tools  # noqa: E402

try:
    old = tools.server.tools["map_new"]["handler"](base="Forge World", name="Mine")  # as scripts did before 0.5.0
    check(Path(old["path"]) == tmp / "work" / "Mine.mvar", "a tool, the way scripts called it before", old)
    rng = random.Random(3)
    turns = [(rng.uniform(-179, 179), rng.uniform(-85, 85), rng.uniform(-179, 179)) for _ in range(40)] + [(90, 0, 0), (0, 0, 0)]
    back = [mapfile.angles(*mapfile.axes(*t)) for t in turns]
    check(all(abs(a - b) < 1e-6 for t, r in zip(turns, back) for a, b in zip(t, r)), "angles and directions, there and back")
    check([round(v) for v in mapfile.angles((0, 0, 1), (0, 1, 0))][1] == 90, "straight up")
    said = tools.call("map_edit", map="Mine", add=[{"item": "block_5x1_flat", "x": i, "y": 0, "z": 60, "yaw": y, "pitch": p, "roll": r} for i, (y, p, r) in enumerate(turns)])["added_or_changed"]
    worst = max(math.degrees(math.acos(min(1, sum(a * b for a, b in zip(u, v))))) for t, o in zip(turns, said)
                for u, v in zip(mapfile.axes(*t), mapfile.axes(o["yaw"], o.get("pitch", 0), o.get("roll", 0))))
    check(len(said) == len(turns) and worst < 0.4, f"the map tools mean the same by yaw, pitch and roll: within {worst:.2f} degrees")
    try:
        tools.call("rvt_compile", variant="slayer_054.bin", script="nonsense.here()", check_only=True)
        check(False, "a tool that refuses raises ToolError")
    except tools.ToolError as e:
        check("Compile failed" in str(e) and e.data["compile"]["errors"], "a tool that refuses raises ToolError, with the details")
    os.environ["RVT_MCP_WORKSPACE"] = str(tmp / "other")
    check(Path(tools.call("map_new", base="Forge World", name="Mine")["path"]).parent == tmp / "other", "a variable that's changed later counts")
    check(isinstance(tools.call("rvt_decompile", variant=Path("slayer_054.bin")), str), "text comes back as text")
finally:
    tools.stop()
    shutil.rmtree(tmp, ignore_errors=True)

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
