//! reach-workshop.exe: the tools server for AI apps and VS Code, setup, and compiling by hand.
use reach_workshop::rvt::Apply;
use reach_workshop::util::{Result, keep_input_and_output, list, path, plain, read_text, show, some};
use reach_workshop::{VERSION, bail, config, hotreload, jsonc, package, playlists, protocol, setup};
use serde_json::Value;
use std::io::{IsTerminal, stdin};
use std::path::{Path, PathBuf};

const HELP: &str = "Reach Workshop's tools for Halo: Reach gametypes and maps.

  setup.cmd
      Check what it needs, get what's missing, and update it. (Not this file, but the one in the folder above.)

  reach-workshop.exe [serve]
      Run the tools server (MCP over stdio). AI apps and the VS Code extension start this themselves.

  reach-workshop.exe compile <gametype.bin> <script> [--dst <out.bin>] [--settings <json>]... [--inline-ifs on|off] [--no-hot-reload]
      Compile a script into a gametype and, if it compiles, send it to MCC's hot reload folder.

  reach-workshop.exe hot-reload <gametype.bin>
      Send an existing gametype to MCC's hot reload folder.

  reach-workshop.exe package [folder]
      Build the VS Code extension's file.";

/// A command's arguments: the ones on their own, and the options with what comes after them.
struct Given {
    plain: Vec<String>,
    options: Vec<(String, String)>,
}
impl Given {
    /// `alone`: options that nothing comes after. `with`: the others.
    fn read(args: &[String], alone: &[&str], with: &[&str]) -> Result<Given> {
        let (mut out, mut args) = (Given { plain: vec![], options: vec![] }, args.iter());
        while let Some(a) = args.next() {
            let (name, value) = a.split_once('=').map_or((a.as_str(), None), |(n, v)| (n, Some(v.to_string())));
            if !a.starts_with("--") {
                out.plain.push(a.clone());
            } else if alone.contains(&name) && value.is_none() {
                out.options.push((name.into(), String::new()));
            } else if with.contains(&name) {
                let Some(v) = value.or_else(|| args.next().cloned()) else { bail!("{name} needs something after it.") };
                out.options.push((name.into(), v));
            } else {
                bail!("There's no option {a}.");
            }
        }
        Ok(out)
    }
    fn all(&self, name: &str) -> impl Iterator<Item = &str> {
        self.options.iter().filter(move |(n, _)| n == name).map(|(_, v)| v.as_str())
    }
    fn has(&self, name: &str) -> bool {
        self.all(name).next().is_some()
    }
}

fn print_report(report: &Value) {
    let c = &report["compile"];
    if let Some(on) = c["inline_ifs"].as_bool() {
        println!("Compiler option 'inline if-blocks': {}", if on { "on" } else { "off" });
    }
    for (k, label) in [("fatal", "FATAL"), ("errors", "ERROR"), ("warnings", "WARN "), ("notices", "NOTE ")] {
        list(&c[k]).iter().for_each(|e| println!("[{label}] line {} col {}: {}", e["line"], e["col"], plain(&e["message"])));
    }
    list(&report["import"]["errors"]).iter().for_each(|e| println!("[SETTINGS] {}", plain(e)));
    list(&report["errors"]).iter().for_each(|e| println!("[ERROR] {}", plain(e)));
    let size = &report["size"];
    if some(size) {
        println!("File space used: {}% ({} of {} bits)", size["percent_used"], size["bits_used"], size["bits_available"]);
    }
}

fn compile(args: &[String]) -> Result<i32> {
    let a = Given::read(args, &["--no-hot-reload"], &["--dst", "--settings", "--inline-ifs"])?;
    let [variant, script] = &a.plain[..] else { bail!("Give a gametype and a script.\n\n{HELP}") };
    let inline_ifs = match a.all("--inline-ifs").last() {
        None => None,
        Some(v @ ("on" | "off")) => Some(v == "on"),
        Some(_) => bail!("--inline-ifs is on or off."),
    };
    let out = path(a.all("--dst").last().unwrap_or(variant));
    let settings = a.all("--settings").map(|f| read_text(&path(f)).and_then(|t| jsonc::loads(&t))).collect::<Result<Vec<_>>>()?;
    let r = Apply { settings, script: Some(&path(script)), outputs: vec![out.clone()], inline_ifs }.to(&path(variant))?;
    print_report(&r.report);
    if !r.ok {
        println!("Failed; nothing was saved.");
        return Ok(1);
    }
    println!("Saved {}", show(&out));
    if a.has("--no-hot-reload") { Ok(0) } else { Ok(hot_reload(&out)) }
}

fn hot_reload(variant: &Path) -> i32 {
    match hotreload::install(variant, false) {
        Err(e) => {
            println!("Hot reload: {e}");
            1
        }
        Ok(r) => {
            println!("Hot reload file written: {}\nNext, in game: {}", plain(&r["hot_reload_file"]), plain(&r["next_step_in_game"]));
            0
        }
    }
}

fn main() {
    let args: Vec<String> = std::env::args_os().skip(1).map(|a| a.to_string_lossy().into_owned()).collect();
    let rest = args.get(1..).unwrap_or_default();
    let code = match args.first().map(String::as_str) {
        None if stdin().is_terminal() => { // someone double-clicked it
            println!("{HELP}\n\nTo set it up, run setup.cmd in {}. Press Enter to close.", show(config::root()));
            let _ = stdin().read_line(&mut String::new());
            Ok(0)
        }
        None | Some("serve") => {
            keep_input_and_output();
            setup::delete_replaced();
            protocol::serve().map(|_| 0).map_err(Into::into)
        }
        Some("compile") => compile(rest),
        Some("hot-reload") => match rest {
            [variant] => Ok(hot_reload(&path(variant))),
            _ => Err(format!("Give a gametype.\n\n{HELP}").into()),
        },
        Some("setup") => Given::read(rest, &["--check", "--yes"], &[]).map(|a| setup::main(&setup::Options { check: a.has("--check"), yes: a.has("--yes") })),
        Some("package") => package::build(&rest.first().map_or_else(|| config::root().join(r"vscode\reach-workshop\dist"), PathBuf::from)).map(|f| {
            println!("{}", show(f));
            0
        }),
        Some(playlists::WATCH) => playlists::watch().map(|_| 0),
        Some("--version") => {
            println!("{VERSION}");
            Ok(0)
        }
        Some("--is") => Ok((rest.first().map(String::as_str) != Some(std::hint::black_box(VERSION))) as i32), // for setup.cmd
        Some("--help" | "-h" | "help") => {
            println!("{HELP}");
            Ok(0)
        }
        Some(other) => Err(format!("There's no command {other}.\n\n{HELP}").into()),
    };
    std::process::exit(code.unwrap_or_else(|e| {
        eprintln!("{e}");
        2
    }));
}
