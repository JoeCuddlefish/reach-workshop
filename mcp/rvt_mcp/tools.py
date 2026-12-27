"""The tools, for Python scripts of your own, such as one that makes a map:

    import sys; sys.path.insert(0, "C:/Reach Workshop/mcp")
    from rvt_mcp import tools
    tools.call("map_edit", map="My Map", add=[{"item": "block_5x1_flat", "x": 0, "y": 0, "z": 60}])

Names and arguments are the same as an AI app's. A tool that refuses raises ToolError. build/reach-workshop.exe does the work, with this
script's folder and environment variables.
"""
import atexit
import json
import os
import subprocess
from pathlib import Path


class ToolError(Exception):
    """What a tool said when it refused. `data` has its details, such as compiler errors."""

    def __init__(self, message, data=None):
        super().__init__(message)
        self.data = data


_running = None     # the program, and the folder and variables it was started with


def _program():
    global _running
    now = (os.getcwd(), dict(os.environ))
    if not _running or _running[1:] != now or _running[0].poll() is not None:
        stop()
        exe = os.environ.get("REACH_SERVER") or Path(__file__).resolve().parents[2] / "build" / "reach-workshop.exe"
        if not Path(exe).is_file():
            raise FileNotFoundError(f"{exe} isn't there. Run setup.cmd in the Reach Workshop folder to get it.")
        _running = (subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8"), *now)
    return _running[0]


@atexit.register
def stop():
    """Stops the program. The next call starts it again."""
    global _running
    if _running:
        _running[0].stdin.close()
        _running[0].wait()
        _running[0].stdout.close()
        _running = None


def _ask(method, params):
    p = _program()
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, default=str) + "\n")
    p.stdin.flush()
    answer = json.loads(p.stdout.readline())
    if "error" in answer:
        raise ToolError(answer["error"]["message"])
    return answer["result"]


def call(tool, /, **args):
    """Calls a tool, and returns its answer."""
    r = _ask("tools/call", {"name": tool, "arguments": args})
    text = r["content"][0]["text"]
    if r["isError"]:
        said = json.loads(text)
        raise ToolError(said["error"], said.get("details"))
    return r.get("structuredContent", text)


class _Tools(dict):
    """How scripts called tools before 0.5.0: server.tools[name]["handler"](...)"""

    def __missing__(self, name):
        return {"name": name, "handler": lambda **args: call(name, **args)}


class server:
    tools = _Tools()
