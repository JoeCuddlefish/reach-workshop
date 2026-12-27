//! Every tool. tools.json has their names, descriptions and arguments, as an AI app gets them; the functions are in the files next to it.
mod files;
mod gametypes;
mod maps;

use crate::config::{self, Kind};
use crate::util::{Error, Result, keys, list as items, path, resolve, show, suffix};
use crate::{backups, bail, mcc_strings};
use serde_json::{Map, Value, json};
use std::path::{Path, PathBuf};
use std::sync::LazyLock;

type Tool = fn(&Args) -> Result<Value>;

const TOOLS: [(&str, Tool); 35] = [
    ("rvt_new_gametype", gametypes::new_gametype),
    ("rvt_create_project", gametypes::create_project),
    ("rvt_fit_script", gametypes::fit_script),
    ("rvt_get_settings", gametypes::get_settings),
    ("rvt_set_settings", gametypes::set_settings),
    ("rvt_copy_settings", gametypes::copy_settings),
    ("rvt_make_forge_copy", gametypes::make_forge_copy),
    ("rvt_settings_schema", gametypes::settings_schema),
    ("rvt_compile", gametypes::compile),
    ("rvt_decompile", gametypes::decompile),
    ("rvt_variant_info", gametypes::variant_info),
    ("rvt_hot_reload", gametypes::hot_reload),
    ("rvt_install_gametype", gametypes::install_gametype),
    ("rvt_compare", gametypes::compare),
    ("mcc_list_files", files::list_files),
    ("mcc_read_strings", files::read_strings),
    ("mcc_set_strings", files::set_strings),
    ("mcc_repair_file", files::repair_file),
    ("mcc_rename_file", files::rename_file),
    ("mcc_read_playlist", files::read_playlist),
    ("mcc_fix_playlist", files::fix_playlist),
    ("mcc_set_playlist", files::set_playlist),
    ("mcc_alphabetize", files::alphabetize),
    ("mcc_alphabetize_folder", files::alphabetize_folder),
    ("map_new", maps::new_map),
    ("map_info", maps::info),
    ("map_items", maps::item_list),
    ("map_edit", maps::edit),
    ("map_check", maps::check),
    ("map_picture", maps::picture),
    ("map_open", maps::open),
    ("rvt_bungie_scripts", files::bungie_scripts),
    ("mcc_author", files::author),
    ("mcc_list_backups", files::list_backups),
    ("mcc_restore_backup", files::restore_backup),
];

static ABOUT: LazyLock<Value> = LazyLock::new(|| serde_json::from_str(include_str!("tools.json")).expect("tools.json is JSON"));

/// What an AI app is told about each tool.
pub fn list() -> &'static Value {
    &ABOUT
}
/// What an AI app is told about all of them together.
pub fn instructions() -> String {
    include_str!("instructions.txt").replace("\r\n", "\n").replace("{AGENTS.md}", &show(config::root().join("AGENTS.md")))
}
pub fn exists(name: &str) -> bool {
    TOOLS.iter().any(|(n, _)| *n == name)
}

pub fn call(name: &str, args: &Value) -> Result<Value> {
    let bad = |why: String| Error::from(format!("Bad arguments for {name}: {why}"));
    let empty = Map::new();
    let given = match args {
        Value::Null => &empty,
        Value::Object(o) => o,
        _ => return Err(bad("they must be an object".into())),
    };
    let schema = &items(&ABOUT).iter().find(|t| t["name"] == name).expect("it exists")["inputSchema"];
    if let Some(k) = given.keys().find(|k| schema["properties"].get(k).is_none()) {
        return Err(bad(format!("there's no '{k}' (it takes {})", keys(&schema["properties"]).map(String::as_str).collect::<Vec<_>>().join(", "))));
    }
    if let Some(k) = items(&schema["required"]).iter().filter_map(Value::as_str).find(|k| given.get(*k).is_none_or(Value::is_null)) {
        return Err(bad(format!("{k} is missing")));
    }
    let tool = TOOLS.iter().find(|(n, _)| *n == name).expect("it exists").1;
    tool(&Args { tool: name, given })
}

/// What a tool was called with. An argument that's null counts as left out.
pub struct Args<'a> {
    tool: &'a str,
    given: &'a Map<String, Value>,
}
impl<'a> Args<'a> {
    fn get(&self, name: &str) -> Option<&'a Value> {
        self.given.get(name).filter(|v| !v.is_null())
    }
    fn wrong<T>(&self, name: &str, wanted: &str) -> Result<T> {
        bail!("Bad arguments for {}: {name} must be {wanted}", self.tool)
    }
    fn text(&self, name: &str) -> Result<Option<&'a str>> {
        match self.get(name) {
            None => Ok(None),
            Some(Value::String(s)) => Ok(Some(s)),
            Some(_) => self.wrong(name, "text"),
        }
    }
    /// Text that isn't empty.
    fn filled(&self, name: &str) -> Result<Option<&'a str>> {
        Ok(self.text(name)?.filter(|t| !t.is_empty()))
    }
    fn need(&self, name: &str) -> Result<&'a str> {
        self.text(name)?.map_or_else(|| self.wrong(name, "given"), Ok)
    }
    fn flag(&self, name: &str) -> Result<bool> {
        Ok(self.choice(name)?.unwrap_or(false))
    }
    /// A yes or no that may be left out.
    fn choice(&self, name: &str) -> Result<Option<bool>> {
        match self.get(name) {
            None => Ok(None),
            Some(Value::Bool(b)) => Ok(Some(*b)),
            Some(Value::String(s)) if s == "true" || s == "false" => Ok(Some(s == "true")),
            Some(_) => self.wrong(name, "true or false"),
        }
    }
    fn number(&self, name: &str, default: i64) -> Result<i64> {
        match self.get(name) {
            None => Ok(default),
            Some(v) => v.as_i64().or_else(|| v.as_f64().filter(|f| f.fract() == 0.0).map(|f| f as i64)).or_else(|| v.as_str()?.trim().parse().ok())
                .map_or_else(|| self.wrong(name, "a whole number"), Ok),
        }
    }
    fn list(&self, name: &str) -> Result<Option<&'a [Value]>> {
        match self.get(name) {
            None => Ok(None),
            Some(Value::Array(a)) => Ok(Some(a)),
            Some(_) => self.wrong(name, "a list"),
        }
    }
    fn texts(&self, name: &str) -> Result<Option<Vec<&'a str>>> {
        let Some(all) = self.list(name)? else { return Ok(None) };
        all.iter().map(Value::as_str).collect::<Option<Vec<_>>>().map_or_else(|| self.wrong(name, "a list of texts"), |t| Ok(Some(t)))
    }
}

// --- finding files --------------------------------------------------------------------------

/// Names for folders. "downloaded" is the old one for recents.
const LOCATIONS: [&str; 5] = ["built_in", "saved", "recents", "downloaded", "workspace"];

/// The folders to look in for gametypes or maps, by name.
fn folders(kind: Kind) -> Result<Vec<(&'static str, PathBuf)>> {
    let mut out = config::locations(kind);
    std::fs::create_dir_all(config::workspace())?;
    out.push(("workspace", config::workspace()));
    if let Some((_, d)) = out.iter().find(|(n, _)| *n == "downloaded") {
        out.push(("recents", d.clone()));
    }
    Ok(out)
}
fn folder(kind: Kind, location: &str) -> Result<Option<PathBuf>> {
    Ok(folders(kind)?.into_iter().find(|(n, _)| *n == location).map(|(_, d)| d))
}

/// A full path, a path relative to the workspace, or a file name in a folder of MCC's. `names`: the file names to try there.
fn find_file(p: &Path, kind: Kind, names: &[String]) -> Result<Option<PathBuf>> {
    let mut places = if p.is_absolute() { vec![p.to_path_buf()] } else { vec![config::workspace().join(p), std::env::current_dir().unwrap_or_default().join(p)] };
    if !p.is_absolute() && p.components().count() == 1 {
        places.extend(folders(kind)?.iter().flat_map(|(_, d)| names.iter().map(|n| d.join(n))));
    }
    Ok(places.into_iter().find(|c| c.is_file()).map(resolve))
}

fn find_variant(given: &str) -> Result<Option<PathBuf>> {
    let names = if suffix(Path::new(given)).is_empty() { vec![format!("{given}.bin"), given.to_string()] } else { vec![given.to_string()] };
    find_file(&path(given), Kind::Gametypes, &names)
}
fn variant(given: &str) -> Result<PathBuf> {
    find_variant(given)?.ok_or_else(|| format!("Gametype not found: {given}. Give an absolute path, a path in the workspace ({}), or the file name of a gametype listed by mcc_list_files.",
                                               show(config::workspace())).into())
}
fn map_file(given: &str) -> Result<PathBuf> {
    find_file(&path(given), Kind::Maps, &[given.to_string(), format!("{given}.mvar")])?
        .ok_or_else(|| format!("Map not found: {given}. Give an absolute path, a path in the workspace ({}), or the file name of a map listed by mcc_list_files.", show(config::workspace())).into())
}

/// Where to save a gametype that may not be there yet.
fn output_place(given: &str) -> Result<PathBuf> {
    Ok(find_variant(given)?.unwrap_or_else(|| resolve(config::workspace().join(path(given)))))
}
fn not_protected(out: PathBuf) -> Result<PathBuf> {
    if mcc_strings::is_protected(&out) && out.exists() {
        bail!("{} is a protected built-in file; save to another name.", crate::util::name(&out));
    }
    Ok(out)
}
fn output(given: Option<&str>, default: &Path) -> Result<PathBuf> {
    not_protected(given.map_or_else(|| Ok(default.to_path_buf()), output_place)?)
}

/// A file name from a title or a name someone gave.
fn file_name(given: &str, ending: &str) -> Result<String> {
    let clean = mcc_strings::sanitize_title(given);
    let clean = clean.trim().trim_end_matches('.');
    if clean.is_empty() {
        bail!("That name has no usable characters.");
    }
    Ok(if clean.to_lowercase().ends_with(ending) { clean.to_string() } else { format!("{clean}{ending}") })
}
/// A folder of MCC's to put a new file in, or the workspace.
fn new_file_folder(location: &str, kind: Kind) -> Result<Option<PathBuf>> {
    match location {
        "workspace" => Ok(Some(config::workspace())),
        "built_in" => Ok(config::builtin_folder(kind)),
        "saved" => Ok(config::saved_folder(kind)),
        _ => bail!("location must be workspace, built_in or saved."),
    }
}
/// Refuses MCC's own file names, and files that are there already unless they may be replaced.
fn may_make(out: &Path, overwrite: bool) -> Result<()> {
    if mcc_strings::is_protected(out) {
        bail!("{} is a stock MCC file name; pick another name.", crate::util::name(out));
    }
    if out.exists() && !overwrite {
        bail!("{} already exists. Pass overwrite=true, or pick another name.", show(out));
    }
    Ok(())
}
fn back_up(operation: &str, file: &Path) -> Result<Option<String>> {
    backups::backup_existing(operation, &[file.to_path_buf()])
}

/// Puts the keys of one object in another.
fn merge(into: &mut Value, from: Value) {
    if let (Value::Object(a), Value::Object(b)) = (into, from) {
        a.extend(b);
    }
}
fn person(xuid: u64) -> Value {
    json!({"is_online_id": true, "xuid": format!("0x{xuid:016X}")})
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_tool_is_described() {
        assert_eq!(TOOLS.map(|(n, _)| n)[..], items(list()).iter().map(|t| t["name"].as_str().unwrap()).collect::<Vec<_>>()[..]);
        assert!(instructions().contains("AGENTS.md\nIt says"));
    }

    #[test]
    fn wrong_arguments() {
        let e = |args| call("rvt_compile", &args).unwrap_err().message;
        assert_eq!(e(json!({})), "Bad arguments for rvt_compile: variant is missing");
        assert!(e(json!({"variant": "x", "nope": 1})).contains("there's no 'nope'"));
        assert!(e(json!([1])).contains("must be an object"));
        assert!(call("mcc_restore_backup", &json!({"backup_id": 5})).unwrap_err().message.contains("backup_id must be text"));
    }
}
