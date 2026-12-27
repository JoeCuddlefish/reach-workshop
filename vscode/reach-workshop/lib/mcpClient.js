// A small client for the ReachVariantTool MCP server (mcp/rvt_mcp_server.py), which speaks
// newline-delimited JSON-RPC over stdio. The extension runs one server for itself and calls the
// same tools an AI agent would, so the two always behave the same way.
"use strict";
const cp = require("child_process");
const readline = require("readline");

class ToolError extends Error {
  constructor(tool, message, details) {
    super(message);
    this.name = "ToolError";
    this.tool = tool;
    this.details = details || null;
  }
}

class McpClient {
  /**
   * @param {object} opts
   * @param {string | (() => Promise<string>)} opts.python   Python command, or what finds it each time the server starts.
   * @param {string} opts.server   Path to rvt_mcp_server.py.
   * @param {object} [opts.env]    Extra environment variables for the server.
   * @param {(line: string) => void} [opts.log]
   * @param {string} [opts.clientVersion]
   */
  constructor(opts) {
    this.opts = opts;
    this.log = opts.log || (() => {});
    this.proc = null;
    this.nextId = 1;
    this.pending = new Map();
    this.ready = null;
    this.tools = null;
  }

  _spawn() {
    const env = Object.assign({}, process.env, this.opts.env || {}, { PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" });
    const proc = cp.spawn(this.python, ["-u", this.opts.server], { env, stdio: ["pipe", "pipe", "pipe"], windowsHide: true });
    this.proc = proc;
    proc.stdout.setEncoding("utf8");
    proc.stderr.setEncoding("utf8");
    readline.createInterface({ input: proc.stdout }).on("line", (line) => this._onLine(line));
    proc.stderr.on("data", (d) => this.log(`[server] ${String(d).trimEnd()}`));
    const fail = (err) => {
      if (this.proc !== proc) return;
      this.proc = null;
      this.ready = null;
      for (const p of this.pending.values()) p.reject(err);
      this.pending.clear();
    };
    proc.on("error", (e) => fail(new Error(`Couldn't start the tools server with "${this.python}": ${e.message}`)));
    proc.on("exit", (code) => {
      this.log(`[server] exited with code ${code}`);
      fail(new Error(`The tools server stopped (exit code ${code}). See Reach: Show Log.`));
    });
  }

  _onLine(line) {
    line = line.trim();
    if (!line) return;
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      this.log(`[server] not JSON: ${line.slice(0, 200)}`);
      return;
    }
    if (msg.id === undefined || msg.id === null) return; // notifications
    const p = this.pending.get(msg.id);
    if (!p) return;
    this.pending.delete(msg.id);
    if (msg.error) p.reject(new Error(msg.error.message || "Server error"));
    else p.resolve(msg.result);
  }

  _request(method, params) {
    if (!this.proc) this._spawn();
    const id = this.nextId++;
    const payload = JSON.stringify({ jsonrpc: "2.0", id, method, params: params || {} }) + "\n";
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.proc.stdin.write(payload, "utf8", (err) => {
        if (err) {
          this.pending.delete(id);
          reject(err);
        }
      });
    });
  }

  _notify(method, params) {
    if (!this.proc) return;
    this.proc.stdin.write(JSON.stringify({ jsonrpc: "2.0", method, params: params || {} }) + "\n", "utf8");
  }

  start() {
    if (!this.ready) {
      const ready = (async () => {
        const { python } = this.opts;
        this.python = await (typeof python === "function" ? python() : python);
        if (this.ready !== ready) throw new Error("The tools server was stopped."); // while Python was looked for
        this.log(`[server] starting with ${this.python}`);
        const init = await this._request("initialize", {
          protocolVersion: "2025-06-18",
          capabilities: {},
          clientInfo: { name: "reach-workshop", version: this.opts.clientVersion || "0" },
        });
        this._notify("notifications/initialized");
        const list = await this._request("tools/list");
        this.tools = new Map((list.tools || []).map((t) => [t.name, t]));
        this.log(`[server] ${init.serverInfo ? init.serverInfo.name : "server"} ready: ${this.tools.size} tools`);
        return init;
      })();
      this.ready = ready;
      ready.catch(() => {
        if (this.ready === ready) this.ready = null;
      });
    }
    return this.ready;
  }

  /** Calls a tool. Resolves with its structured result (or text); rejects with ToolError if the tool refused. */
  async call(name, args) {
    await this.start();
    const clean = {};
    for (const [k, v] of Object.entries(args || {})) if (v !== undefined && v !== null) clean[k] = v;
    this.log(`> ${name} ${JSON.stringify(clean)}`);
    const result = await this._request("tools/call", { name, arguments: clean });
    const text = (result.content || []).filter((c) => c.type === "text").map((c) => c.text).join("\n");
    if (result.isError) {
      let payload = null;
      try {
        payload = JSON.parse(text);
      } catch {
        /* plain text */
      }
      const message = payload && payload.error ? payload.error : text || `${name} failed`;
      this.log(`< ${name} error: ${message}`);
      throw new ToolError(name, message, payload ? payload.details : null);
    }
    this.log(`< ${name} ok`);
    if (result.structuredContent !== undefined) return result.structuredContent;
    try {
      return JSON.parse(text);
    } catch {
      return text;
    }
  }

  dispose() {
    const proc = this.proc;
    this.proc = null;
    this.ready = null;
    for (const p of this.pending.values()) p.reject(new Error("The tools server was stopped."));
    this.pending.clear();
    if (proc) {
      try {
        proc.stdin.end();
      } catch {
        /* already closed */
      }
      setTimeout(() => {
        if (proc.exitCode === null) proc.kill();
      }, 1500);
    }
  }
}

module.exports = { McpClient, ToolError };
