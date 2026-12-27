"""Tiny MCP stdio client for testing the tools server the way an agent would use it."""
import json
import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def server_exe():
    """REACH_SERVER, else the last build: mcp/target/release (cargo build --release), else build/ (what setup gets)."""
    places = [Path(os.environ["REACH_SERVER"])] if os.environ.get("REACH_SERVER") else [
        REPO / "mcp/target/release/reach-workshop.exe", REPO / "build/reach-workshop.exe"]
    for p in places:
        if p.is_file():
            return p
    raise SystemExit(f"{places[-1]} isn't there. Build it with  cargo build --release  in mcp, or run setup.cmd.")


class Client:
    def __init__(self, env=None, command=None):
        self.p = subprocess.Popen([str(c) for c in command or [server_exe()]], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  env={**os.environ, **(env or {})}, text=True, encoding="utf-8")
        self.next_id = 1
        self.log = []

    def request(self, method, params=None):
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        self.next_id += 1
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError(f"the server stopped: {self.p.stderr.read()[-2000:]}")
        reply = json.loads(line)
        if "error" in reply:
            raise RuntimeError(reply["error"])
        return reply["result"]

    def notify(self, method, params=None):
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params or {}}) + "\n")
        self.p.stdin.flush()

    def initialize(self):
        r = self.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "0"}})
        self.notify("notifications/initialized")
        return r

    def call(self, _tool, **args):
        r = self.request("tools/call", {"name": _tool, "arguments": args})
        text = r["content"][0]["text"]
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        self.log.append({"tool": _tool, "arguments": args, "isError": r["isError"], "result": value})
        return r["isError"], value

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=10)


def mcc():
    """MCC's haloreach folder on this PC, as the server finds it."""
    c = Client()
    c.initialize()
    err, v = c.call("mcc_list_files", kind="gametypes", location="built_in", filter="slayer_054")
    c.close()
    if err:
        raise SystemExit("These tests need MCC with Halo: Reach.")
    return Path(v["folder"]).parent
