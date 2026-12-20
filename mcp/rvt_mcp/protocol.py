"""A minimal Model Context Protocol server over stdio (JSON-RPC 2.0, one message per line).

Implements what tool servers need: initialize, ping, tools/list and tools/call. Written
against the standard library only, so the server runs on any Python 3.10+ with nothing to
install.
"""
import json
import sys
import traceback

SUPPORTED_PROTOCOL_VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")


class ToolError(Exception):
    """Raised by a tool handler to report a failure to the agent (as an isError result)."""

    def __init__(self, message, data=None):
        super().__init__(message)
        self.data = data


class Server:
    def __init__(self, name, version, instructions=""):
        self.name = name
        self.version = version
        self.instructions = instructions
        self.tools = {}

    def tool(self, name, description, schema):
        def register(fn):
            self.tools[name] = {"name": name, "description": description, "inputSchema": schema, "handler": fn}
            return fn
        return register

    # --- message handling -------------------------------------------------------------------

    def _result_for(self, value):
        text = value if isinstance(value, str) else json.dumps(value, indent=1, ensure_ascii=False)
        result = {"content": [{"type": "text", "text": text}], "isError": False}
        if isinstance(value, dict):
            result["structuredContent"] = value
        return result

    def _error_result(self, message, data=None):
        payload = {"error": message}
        if data:
            payload["details"] = data
        return {"content": [{"type": "text", "text": json.dumps(payload, indent=1, ensure_ascii=False)}], "isError": True}

    def handle(self, msg):
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "initialize":
            requested = params.get("protocolVersion")
            version = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
            return {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": self.name, "version": self.version},
                "instructions": self.instructions,
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": [{k: v for k, v in t.items() if k != "handler"} for t in self.tools.values()]}
        if method == "tools/call":
            name = params.get("name")
            tool = self.tools.get(name)
            if not tool:
                raise LookupError(f"Unknown tool: {name}")
            try:
                return self._result_for(tool["handler"](**(params.get("arguments") or {})))
            except ToolError as e:
                return self._error_result(str(e), e.data)
            except TypeError as e:
                return self._error_result(f"Bad arguments for {name}: {e}")
            except Exception as e:  # report, don't crash the server
                return self._error_result(f"{type(e).__name__}: {e}", traceback.format_exc(limit=3))
        raise LookupError(f"Method not found: {method}")

    def serve_stdio(self):
        stdin = sys.stdin
        stdout = sys.stdout
        try:  # MCP messages are UTF-8 regardless of the console code page
            stdin.reconfigure(encoding="utf-8")
            stdout.reconfigure(encoding="utf-8", newline="\n")
        except AttributeError:
            pass
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                self._send(stdout, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
                continue
            if "id" not in msg:  # notification (e.g. notifications/initialized): no reply
                continue
            try:
                result = self.handle(msg)
                self._send(stdout, {"jsonrpc": "2.0", "id": msg["id"], "result": result})
            except LookupError as e:
                self._send(stdout, {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32601, "message": str(e)}})
            except Exception as e:
                self._send(stdout, {"jsonrpc": "2.0", "id": msg["id"], "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}})

    @staticmethod
    def _send(stdout, obj):
        stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
        stdout.flush()
