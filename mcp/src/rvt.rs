//! Runs ReachVariantTool with no window. Every run writes a report: what it loaded, what failed and where, the space used, and what it saved.
use crate::config;
use crate::util::{Done, Error, Result, TempDir, last_chars, list, read_text, run as run_program};
use serde_json::{Value, json};
use std::cell::OnceCell;
use std::ffi::OsString;
use std::path::{Path, PathBuf};
use std::process::Command;

/// How a run went. `report` is what ReachVariantTool said.
pub struct Run {
    pub ok: bool,
    pub report: Value,
}

pub fn command() -> Command {
    let mut c = Command::new(config::rvt_exe());
    if config::qt_bin().is_dir() {
        let mut path = config::qt_bin().into_os_string();
        path.push(";");
        path.push(std::env::var_os("PATH").unwrap_or_default());
        c.env("PATH", path);
    }
    c
}

fn start(cmd: &mut Command, seconds: u64) -> Result<Done> {
    if !config::rvt_exe().is_file() {
        return Err(Error::with(config::missing_rvt(), json!({})));
    }
    run_program(cmd, seconds).map_err(|e| Error::with(format!("ReachVariantTool didn't start: {e}"), json!({})))?
        .ok_or_else(|| Error::with(format!("ReachVariantTool took longer than {seconds} seconds."), json!({})))
}

/// Runs ReachVariantTool on a gametype. The error is only for when it can't run at all.
pub fn run(variant: &Path, args: &[OsString]) -> Result<Run> {
    let tmp = TempDir::new("rvt-")?;
    let file = tmp.0.join("report.json");
    let done = start(command().arg("--headless").arg(variant).args(args).arg("--report").arg(&file), 180)?;
    let report = read_text(&file).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()).filter(crate::util::some);
    Ok(Run {
        ok: done.code == 0,
        // It can stop before it writes a report, for example on a damaged file.
        report: report.unwrap_or_else(|| if done.code == 0 { json!({}) } else {
            let said = last_chars((done.out + &done.err).trim(), 400);
            json!({"ok": false, "failed_stage": "load", "errors": [format!("ReachVariantTool exited with code {}: {said}", done.code as u32)]})
        }),
    })
}

pub fn summarize(report: &Value) -> String {
    let mut parts: Vec<String> = list(&report["errors"]).iter().chain(list(&report["import"]["errors"])).map(crate::util::plain).collect();
    for e in ["fatal", "errors"].iter().flat_map(|k| list(&report["compile"][k])) {
        parts.push(format!("line {} col {}: {}", e["line"], e["col"], crate::util::plain(&e["message"])));
    }
    parts.join("; ")
}

fn failed(report: Value, or: &str) -> Error {
    let why = summarize(&report);
    Error::with(if why.is_empty() { or.to_string() } else { why }, report)
}

fn args(parts: &[&dyn AsRef<std::ffi::OsStr>]) -> Vec<OsString> {
    parts.iter().map(|p| p.as_ref().to_os_string()).collect()
}

/// All of a gametype's settings, and the report.
pub fn export_settings(variant: &Path) -> Result<(Value, Value)> {
    let tmp = TempDir::new("rvt-")?;
    let out = tmp.0.join("settings.json");
    let r = run(variant, &args(&[&"--export-json", &out, &"--no-save"]))?;
    if !r.ok {
        return Err(failed(r.report, "Export failed."));
    }
    Ok((serde_json::from_str(&read_text(&out)?)?, r.report))
}

/// The settings and the decompiled script, from one run. The script is None if it can't be decompiled.
pub fn export_with_script(variant: &Path) -> Result<(Value, Option<String>)> {
    let tmp = TempDir::new("rvt-")?;
    let (out, script) = (tmp.0.join("settings.json"), tmp.0.join("script.megalo"));
    if run(variant, &args(&[&"--export-json", &out, &"--decompile", &script, &"--no-save"]))?.ok {
        return Ok((serde_json::from_str(&read_text(&out)?)?, Some(read_text(&script)?)));
    }
    Ok((export_settings(variant)?.0, None))
}

pub fn decompile(variant: &Path) -> Result<String> {
    let tmp = TempDir::new("rvt-")?;
    let out = tmp.0.join("script.megalo");
    let r = run(variant, &args(&[&"--decompile", &out, &"--no-save"]))?;
    if r.ok { read_text(&out) } else { Err(failed(r.report, "Decompile failed.")) }
}

/// What to do to a gametype in one step. Nothing is saved if any of it fails.
#[derive(Default)]
pub struct Apply<'a> {
    /// Imported in this order, before the script is compiled.
    pub settings: Vec<Value>,
    pub script: Option<&'a Path>,
    /// Where to save. Empty: only check.
    pub outputs: Vec<PathBuf>,
    /// The compiler's "inline if-blocks" option. None: as saved in ReachVariantTool's own options.
    pub inline_ifs: Option<bool>,
}
impl Apply<'_> {
    pub fn to(&self, variant: &Path) -> Result<Run> {
        let tmp = TempDir::new("rvt-")?;
        let mut a = Vec::new();
        for (i, s) in self.settings.iter().enumerate() {
            let p = tmp.0.join(format!("settings{i}.json"));
            std::fs::write(&p, serde_json::to_vec(s)?)?;
            a.extend(args(&[&"--import-json", &p]));
        }
        if let Some(script) = self.script {
            a.extend(args(&[&"--recompile", &script]));
            if let Some(on) = self.inline_ifs {
                a.extend(args(&[&"--inline-ifs", &if on { "on" } else { "off" }]));
            }
        }
        if self.outputs.is_empty() {
            a.push("--no-save".into());
        }
        for o in &self.outputs {
            a.extend(args(&[&"--dst", o]));
        }
        run(variant, &a)
    }
}

thread_local!(static SCHEMA: OnceCell<Value> = const { OnceCell::new() });

fn read_schema() -> Result<Value> {
    let done = start(command().arg("--describe-json"), 60)?;
    if done.code != 0 {
        return Err(format!("Couldn't get the settings schema from ReachVariantTool: {}", last_chars(if done.err.is_empty() { &done.out } else { &done.err }, 400)).into());
    }
    Ok(serde_json::from_str(&done.out)?)
}
/// What every setting is, from ReachVariantTool itself.
pub fn schema() -> Result<Value> {
    if let Some(known) = SCHEMA.with(|s| s.get().cloned()) {
        return Ok(known);
    }
    let schema = read_schema()?;
    Ok(SCHEMA.with(|s| s.get_or_init(|| schema).clone()))
}

/// The settings files this version of ReachVariantTool writes (their format_version): 1 before v2.3.4-hotreload.3, which didn't say.
/// Not remembered: setup may just have replaced it.
pub fn format() -> i64 {
    read_schema().ok().and_then(|s| s["format_version"].as_i64()).unwrap_or(1)
}
pub const NEWEST_FORMAT: i64 = 2;
