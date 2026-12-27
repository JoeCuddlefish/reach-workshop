"""Tiny MCP stdio client for testing the rvt-mcp server the way an agent would use it."""
import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


class Client:
    def __init__(self, env=None):
        e = dict(os.environ)
        e.update(env or {})
        self.p = subprocess.Popen([os.environ.get("REACH_PYTHON") or sys.executable, str(REPO / "mcp" / "rvt_mcp_server.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=e, text=True, encoding="utf-8")
        self.next_id = 1
        self.log = []

    def request(self, method, params=None):
        msg = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params or {}}
        self.next_id += 1
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        reply = json.loads(self.p.stdout.readline())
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
