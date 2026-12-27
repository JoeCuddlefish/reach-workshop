//! A minimal Model Context Protocol server over stdio (JSON-RPC 2.0, one message per line): initialize, ping, tools/list and tools/call.
use crate::tools;
use crate::util::{self, Error, Result};
use serde_json::{Value, json};
use std::io::{self, BufRead, Write};
use std::panic::{self, AssertUnwindSafe};

const VERSIONS: [&str; 3] = ["2025-06-18", "2025-03-26", "2024-11-05"];

fn answer(result: Result<Value>) -> Value {
    let text = |t: String| json!([{"type": "text", "text": t}]);
    match result {
        Ok(Value::String(s)) => json!({"content": text(s), "isError": false}),
        Ok(v) => json!({"content": text(util::dumps(&v, 1)), "isError": false, "structuredContent": v}),
        Err(e) => {
            let mut said = json!({"error": e.message});
            if let Some(data) = e.data.filter(util::some) {
                said["details"] = data;
            }
            json!({"content": text(util::dumps(&said, 1)), "isError": true})
        }
    }
}

/// Calls a tool. A bug in one is reported like any other failure, so the server goes on.
fn call(name: &str, args: &Value) -> Value {
    answer(panic::catch_unwind(AssertUnwindSafe(|| tools::call(name, args))).unwrap_or_else(|p| {
        let why = p.downcast_ref::<String>().cloned().or_else(|| p.downcast_ref::<&str>().map(|s| s.to_string())).unwrap_or_default();
        Err(Error::from(format!("Something went wrong inside {name}: {why}")))
    }))
}

/// Err: the message for a method or tool there isn't.
fn handle(method: &str, params: &Value) -> std::result::Result<Value, String> {
    match method {
        "initialize" => {
            let asked = params["protocolVersion"].as_str().unwrap_or_default();
            Ok(json!({
                "protocolVersion": if VERSIONS.contains(&asked) { asked } else { VERSIONS[0] },
                "capabilities": {"tools": {"listChanged": false}},
                "serverInfo": {"name": "rvt-mcp", "version": crate::VERSION},
                "instructions": tools::instructions(),
            }))
        }
        "ping" => Ok(json!({})),
        "tools/list" => Ok(json!({"tools": tools::list()})),
        "tools/call" => {
            let name = params["name"].as_str().unwrap_or("None");
            if !tools::exists(name) {
                return Err(format!("Unknown tool: {name}"));
            }
            Ok(call(name, &params["arguments"]))
        }
        _ => Err(format!("Method not found: {method}")),
    }
}

fn reply(line: &[u8]) -> Option<Value> {
    let Ok(msg) = serde_json::from_slice::<Value>(line) else {
        return Some(json!({"jsonrpc": "2.0", "id": null, "error": {"code": -32700, "message": "Parse error"}}));
    };
    let id = msg.get("id")?; // without one it's a notification, which gets no reply
    Some(match handle(msg["method"].as_str().unwrap_or("None"), &msg["params"]) {
        Ok(result) => json!({"jsonrpc": "2.0", "id": id, "result": result}),
        Err(message) => json!({"jsonrpc": "2.0", "id": id, "error": {"code": -32601, "message": message}}),
    })
}

pub fn serve() -> io::Result<()> {
    let (mut input, mut output) = (io::stdin().lock(), io::stdout().lock());
    let mut line = Vec::new();
    while input.read_until(b'\n', &mut line)? > 0 {
        if let Some(r) = Some(line.trim_ascii()).filter(|l| !l.is_empty()).and_then(reply) {
            let mut text = serde_json::to_vec(&r)?;
            text.push(b'\n');
            output.write_all(&text)?;
            output.flush()?;
        }
        line.clear();
    }
    Ok(())
}
