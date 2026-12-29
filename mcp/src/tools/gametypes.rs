//! The tools for gametypes: everything that goes through ReachVariantTool, hot reload and projects.
use super::{Args, back_up, file_name, find_variant, may_make, merge, new_file_folder, not_protected, output, output_place, person, variant};
use crate::config::{self, Kind};
use crate::rvt::{self, Apply};
use crate::util::{At, Error, Result, TempDir, chars, copy_file, dumps, first_chars, inside, keys, list, name, path, plain, read_text, resolve, show, some, stem, unix_time, write_text};
use crate::{backups, bail, hotreload, jsonc, mcc_strings, old_settings, projects, re, script_fit};
use serde_json::{Map, Value, json};
use std::collections::BTreeSet;
use std::fs;
use std::path::{Path, PathBuf};

// --- reports and settings -------------------------------------------------------------------

/// The parts of ReachVariantTool's report worth showing.
fn view(report: &Value) -> Value {
    let mut out = json!({"ok": report.get("ok").cloned().unwrap_or(json!(false))});
    for k in ["failed_stage", "errors", "load_warnings", "import", "compile", "saved", "size"] {
        if some(&report[k]) {
            out[k] = report[k].clone();
        }
    }
    if let Some(size) = out.get_mut("size") {
        let counts: Map<String, Value> = size["counts"].as_object().into_iter().flatten().map(|(k, v)| (k.clone(), format!("{}/{}", v["used"], v["max"]).into())).collect();
        *size = json!({"percent_used": size["percent_used"], "bits_used": size["bits_used"], "bits_available": size["bits_available"], "counts": counts});
    }
    out
}
fn failed(message: &str, report: &Value) -> Error {
    Error::with(message, view(report))
}
/// An error from ReachVariantTool, with the parts of its report worth showing.
fn viewed(e: Error) -> Error {
    Error { data: e.data.map(|d| view(&d)), ..e }
}
fn settings_of(p: &Path) -> Result<Value> {
    rvt::export_settings(p).map(|(s, _)| s).map_err(viewed)
}

/// What to try when a compile fails a known way. Given with the error only, so it costs nothing until then.
fn hints(report: &Value) -> Vec<&'static str> {
    let text: Vec<String> = list(&report["compile"]["errors"]).iter().map(|e| plain(e.get("message").unwrap_or(e))).collect();
    let mut out = Vec::new();
    if list(&report["import"]["errors"]).iter().any(|e| plain(e).contains("only understands up to version")) {
        out.push("The settings are from a newer ReachVariantTool than Reach Workshop has here. Ask the user to run setup.cmd, which gets the newest.");
    }
    if re!(r"but no (widgets|scripted player traits|Forge labels) are defined|but (only indices up to|the maximum defined index is)").is_match(&text.join(" ")) {
        out.push("The gametype doesn't define the scripted widgets, player traits or Forge labels this script uses. rvt_fit_script adds them (copied from a gametype the script was \
                  written for, given as `donors`, or as blank placeholders) and compiles.");
    }
    if re!(r"maximum of \d+ are allowed").is_match(&text.join(" ")) {
        out.push("Over the limit. The 'inline if-blocks' option changes how many actions and conditions a script compiles to: try the other inline_ifs value before shortening the script.");
    }
    out
}

fn settings_file(p: &Path) -> Result<Value> {
    read_text(p).and_then(|t| jsonc::loads(&t)).map_err(|e| format!("Couldn't read {}: {e}", show(p)).into()) // comments and trailing commas allowed
}
/// The settings a tool was given, itself or as a file.
fn given_settings(a: &Args) -> Result<Option<Value>> {
    let settings = match (a.get("settings"), a.text("settings_file")?) {
        (Some(_), Some(_)) => bail!("Pass either settings or settings_file, not both."),
        (_, Some(f)) => Some(settings_file(&path(f))?),
        (Some(Value::String(s)), _) => Some(jsonc::loads(s).map_err(|e| Error::from(format!("settings is not valid JSON: {e}")))?),
        (s, _) => s.cloned(),
    };
    if settings.as_ref().is_some_and(|s| !s.is_object()) {
        bail!("Settings must be a JSON object.");
    }
    Ok(settings)
}

/// Keeps only the given dotted paths, e.g. ["general", "script.options"].
fn select(settings: Value, paths: &[&str]) -> Result<Value> {
    let mut out = json!({});
    for p in paths {
        if *p == "*" {
            return Ok(settings);
        }
        let (mut from, mut to) = (&settings, &mut out);
        for part in p.split('.') {
            let Some(next) = from.get(part) else {
                let mut all: Vec<&str> = keys(&settings).map(String::as_str).collect();
                all.sort_unstable();
                bail!("No such settings section: {p}. Top-level sections: {}", all.join(", "));
            };
            from = next;
            to = &mut to[part];
        }
        *to = from.clone();
    }
    Ok(out)
}
/// Without the raw headers.
fn usual(mut settings: Value) -> Value {
    if let Some(s) = settings.as_object_mut() {
        s.shift_remove("advanced");
    }
    settings
}
fn sorted_keys(v: &Value) -> Vec<&String> {
    let mut all: Vec<&String> = keys(v).collect();
    all.sort_unstable();
    all
}

/// Settings with the user as author, so MCC doesn't say 343 Industries. A new file (no `previous`) gets them as creator and editor, now.
/// One they made keeps its creator and gets them as editor, now. Anyone else's is left alone, and so is a creator the settings name themselves.
fn with_author(settings: Option<Value>, previous: Option<&Path>) -> Option<Value> {
    let Some(xuid) = config::player_xuid() else { return settings };
    let meta = settings.as_ref().map_or(Value::Null, |s| s["metadata"].clone());
    let named = &meta["created_by"];
    let asked = u64::from_str_radix(plain(&named["xuid"]).trim_start_matches("0x").trim_start_matches("0X"), 16).unwrap_or(0);
    if asked != 0 && asked != xuid {
        return settings;
    }
    let me = mcc_strings::gamertag(xuid, &[config::saved_folder(Kind::Gametypes), config::saved_folder(Kind::Maps)]);
    let author = |when: u64, name: Option<String>| {
        let mut p = person(xuid);
        p["timestamp"] = when.into();
        if let Some(n) = name.filter(|n| !n.is_empty()).or(me.clone()) {
            p["name"] = n.into();
        }
        p
    };
    let now = unix_time();
    let mut out = settings.clone().unwrap_or_else(|| json!({}));
    let mut created = match previous.map(mcc_strings::creator) {
        None => author(now, None),
        Some(Some(before)) if before.xuid == xuid => author(before.timestamp, Some(before.name)),
        Some(_) if asked == 0 => return settings,
        Some(_) => {
            out["metadata"]["modified_by"] = author(now, None);
            return Some(out);
        }
    };
    if asked != 0 {
        merge(&mut created, named.clone());
        created["xuid"] = person(xuid)["xuid"].clone();
    }
    out["metadata"]["created_by"] = created;
    out["metadata"]["modified_by"] = author(now, None);
    Some(out)
}

/// Saves a gametype with some settings imported.
fn import(from: &Path, to: &Path, settings: Option<Value>, or: &str) -> Result<Value> {
    let r = Apply { settings: settings.into_iter().collect(), outputs: vec![to.to_path_buf()], ..Default::default() }.to(from).map_err(viewed)?;
    if r.ok { Ok(view(&r.report)) } else { Err(failed(or, &r.report)) }
}

// --- the tools --------------------------------------------------------------------------------

pub fn new_gametype(a: &Args) -> Result<Value> {
    let base = variant(a.need("base")?)?;
    let location = a.text("location")?.unwrap_or("workspace");
    let folder = match a.filled("folder")?.map(path) {
        Some(f) if f.is_absolute() => f,
        Some(_) => bail!("folder must be a full path."),
        None => new_file_folder(location, Kind::Gametypes)?
            .ok_or_else(|| Error::from(format!("Couldn't find MCC's {} folder on this PC.", if location == "built_in" { "install" } else { "saved content" })))?,
    };
    fs::create_dir_all(&folder).at(&folder)?;
    let out = folder.join(file_name(a.need("name")?, ".bin")?);
    may_make(&out, a.flag("overwrite")?)?;
    let mut settings = json!({"metadata": {}});
    for k in ["title", "description"] {
        if let Some(t) = a.text(k)? {
            settings["metadata"][k] = t.into();
        }
    }
    let backup = back_up("new_gametype", &out)?;
    let made = import(&base, &out, with_author(Some(settings), None), "Couldn't create the gametype.")?;
    let mut result = json!({"path": show(&out), "base": show(&base), "backup_of_overwritten_file": backup});
    merge(&mut result, made);
    result["next"] = "Once its script compiles, make it a project with rvt_create_project, so it shows up in VS Code.".into();
    Ok(result)
}

pub fn create_project(a: &Args) -> Result<Value> {
    let source = variant(a.need("variant")?)?;
    let script = a.filled("script_file")?.map(|s| resolve(path(s)));
    if script.as_ref().is_some_and(|s| !s.is_file()) {
        bail!("Script file not found: {}", a.need("script_file")?);
    }
    let home = match (a.filled("folder")?, &script) {
        (Some(f), _) => resolve(config::workspace().join(path(f))),
        (None, Some(s)) => s.parent().unwrap_or(s).to_path_buf(),
        (None, None) => bail!("Pass script_file, folder, or both."),
    };
    if home.exists() && !home.is_dir() {
        bail!("{} is a file, not a folder.", show(&home));
    }
    let title = projects::safe_name(&a.filled("name")?.map(str::to_string).unwrap_or_else(|| script.as_ref().map_or_else(|| name(&home), |s| stem(s))));
    if title.is_empty() {
        bail!("That name has no usable characters.");
    }

    // Where everything goes, and what is in the way: nothing is written until all of it is fine.
    let project_file = home.join(format!("{title}{}", projects::PROJECT_SUFFIX));
    let settings_out = home.join(format!("{title}{}", projects::SETTINGS_SUFFIX));
    let script_out = home.join(script.as_ref().map_or_else(|| format!("{title}.rvt"), |s| name(s)));
    let in_mcc: Vec<PathBuf> = [config::builtin_folder(Kind::Gametypes), config::saved_folder(Kind::Gametypes)].into_iter().flatten().map(resolve).collect();
    let stays = !mcc_strings::is_protected(&source) && (config::among(source.parent().unwrap_or(&source), &in_mcc) || inside(&source, &home).is_some());
    let gametype = if stays { source.clone() } else { home.join(format!("{title}.bin")) };
    if mcc_strings::is_protected(&gametype) {
        bail!("{} is a stock MCC file name; pick another project name.", name(&gametype));
    }
    let mut new_settings = a.filled("settings_file")?.map(|s| resolve(path(s)));
    if let Some(s) = &new_settings {
        if !settings_file(s)?.is_object() {
            bail!("Settings must be a JSON object.");
        }
        if *s == settings_out {
            new_settings = None; // already in place
        }
    }
    let mut replaced = vec![project_file.clone()];
    replaced.extend(Some(&script_out).filter(|s| script.as_ref() != Some(s)).cloned());
    replaced.extend(Some(&gametype).filter(|g| **g != source).cloned());
    replaced.extend(new_settings.as_ref().map(|_| settings_out.clone()));
    replaced.retain(|p| p.exists());
    if !replaced.is_empty() && !a.flag("overwrite")? {
        bail!("Already in {}: {}. Pick another name or folder, or pass overwrite=true to replace them (backed up first).", show(&home), replaced.iter().map(|p| name(p)).collect::<Vec<_>>().join(", "));
    }
    let source_text = if script.is_none() { Some(rvt::decompile(&source).map_err(viewed)?) } else { None };
    let exported = if new_settings.is_none() && !settings_out.exists() { Some(usual(settings_of(&source)?)) } else { None };

    let backup = backups::backup_existing("create_project", &replaced)?;
    fs::create_dir_all(&home).at(&home)?;
    match (&source_text, &script) {
        (Some(text), _) => write_text(&script_out, text)?,
        (_, Some(s)) if *s != script_out => copy_file(s, &script_out)?,
        _ => {}
    }
    if gametype != source {
        copy_file(&source, &gametype)?;
    }
    if let Some(s) = &new_settings {
        copy_file(s, &settings_out)?;
    } else if let Some(s) = &exported {
        write_text(&settings_out, &(dumps(s, 2) + "\n"))?;
    }
    let inline_ifs = a.choice("inline_ifs")?;
    projects::Project { name: &title, variant: &gametype, script: &script_out, settings: &settings_out, output: &gametype, inline_ifs }.write(&project_file)?;

    let r = Apply { settings: vec![settings_file(&settings_out)?], script: Some(&script_out), inline_ifs, ..Default::default() }.to(&gametype).map_err(viewed)?;
    let mut result = json!({"project_file": show(&project_file), "folder": show(&home), "script": show(&script_out), "settings": show(&settings_out), "gametype": show(&gametype),
                            "backup": backup, "compiles": r.ok});
    if !r.ok {
        result["problems"] = view(&r.report);
        if !hints(&r.report).is_empty() {
            result["hints"] = hints(&r.report).into();
        }
    }
    if gametype != source {
        result["note"] = format!("Builds go to the project's own copy. Change and hot reload {}, not {}. The gametype isn't in MCC's menus from there; rvt_install_gametype copies it to saved.",
                                 show(&gametype), show(&source)).into();
    }
    if a.flag("add_to_vscode")? {
        result["vscode"] = projects::add_to_vscode(&home);
    }
    Ok(result)
}

pub fn fit_script(a: &Args) -> Result<Value> {
    let p = variant(a.need("variant")?)?;
    let script = path(a.need("script_file")?);
    if !script.is_file() {
        bail!("Script file not found: {}", a.need("script_file")?);
    }
    // A donor that's gone isn't a reason to fail.
    let donors: Vec<PathBuf> = a.texts("donors")?.unwrap_or_default().into_iter().filter_map(|d| find_variant(d).ok().flatten()).collect();
    let plan = script_fit::plan(&p, &script, &donors, a.flag("clear")?).map_err(viewed)?;
    let mut result = json!({"fits": plan.fits, "source": plan.source, "donor": plan.donor, "added": plan.added});
    if !plan.fits {
        result["compile"] = json!({"errors": plan.errors});
        return Err(Error::with("The script doesn't compile into this gametype, even with placeholders: see the errors.", result));
    }
    result["path"] = Value::Null;
    result["backup"] = Value::Null;
    if a.flag("check_only")? {
        return Ok(result);
    }
    let out = output(a.filled("output")?, &p)?;
    result["backup"] = back_up("fit_script", &out)?.into();
    let r = Apply { settings: plan.imports, script: Some(&script), outputs: vec![out.clone()], inline_ifs: Some(a.flag("inline_ifs")?) }.to(&p).map_err(viewed)?;
    if !r.ok {
        return Err(failed("Couldn't save the gametype.", &r.report));
    }
    result["path"] = show(&out).into();
    Ok(result)
}

pub fn get_settings(a: &Args) -> Result<Value> {
    let settings = settings_of(&variant(a.need("variant")?)?)?;
    let version = settings["format_version"].clone();
    let mut settings = match a.texts("sections")?.filter(|s| !s.is_empty()) {
        Some(paths) => select(settings, &paths)?,
        None => usual(settings),
    };
    let Some(file) = a.filled("save_to")?.map(path) else { return Ok(settings) };
    if let Some(up) = file.parent() {
        fs::create_dir_all(up).at(up)?;
    }
    let result = json!({"saved_to": show(resolve(&file)), "sections": sorted_keys(&settings)});
    settings["format_version"] = version; // a file may be read by a later version
    write_text(&file, &dumps(&settings, 2))?;
    Ok(result)
}

pub fn set_settings(a: &Args) -> Result<Value> {
    let p = variant(a.need("variant")?)?;
    let settings = given_settings(a)?.ok_or("Settings must be a JSON object.")?;
    let out = output(a.filled("output")?, &p)?;
    let backup = back_up("set_settings", &out)?;
    let mut result = json!({"path": show(&out), "backup": backup});
    merge(&mut result, import(&p, &out, Some(settings), "Settings were not applied.")?);
    Ok(result)
}

pub fn copy_settings(a: &Args) -> Result<Value> {
    let (source, target) = (variant(a.need("source")?)?, variant(a.need("target")?)?);
    let mut settings = settings_of(&source)?;
    if let Some(paths) = a.texts("sections")?.filter(|s| !s.is_empty()) {
        settings = select(settings, &paths)?;
    }
    let out = output(a.filled("output")?, &target)?;
    let backup = back_up("copy_settings", &out)?;
    let mut result = json!({"path": show(&out), "copied_sections": sorted_keys(&settings), "backup": backup});
    merge(&mut result, import(&target, &out, Some(settings), "Settings were not copied.")?);
    Ok(result)
}

/// A title for a Forge copy: `title` + " Editing", shortened to fit the 32-character title limit.
fn forge_title(title: &str) -> String {
    const MORE: &str = " Editing";
    first_chars(title, 32 - MORE.len()).trim_end().to_string() + MORE
}

/// The settings that turn a Multiplayer gametype into a Forge one, from MCC's own Basic Editing next to its Slayer: the Forge variant type and
/// its Forge Settings, "Forge / None" as the category, and the headers' activity and engine (4 and 1 rather than 3 and 2).
fn forge_patch(title: &str) -> Value {
    let stock = config::builtin_folder(Kind::Gametypes).map(|f| f.join("00_basic_editing_054.bin")).filter(|f| f.is_file());
    let forge = stock.and_then(|f| rvt::export_settings(&f).ok()).and_then(|(s, _)| s.get("forge").filter(|f| !f.is_null()).cloned())
        .unwrap_or_else(|| json!({"flags": 2, "edit_mode_type": 0, "respawn_time": 5}));
    let zero = "0x0000000000000000";
    let header = json!({"activity": 4, "engine": 1, "unk08": zero, "unk10": zero, "unk18": zero});
    json!({"variant_type": "forge", "forge": forge, "metadata": {"engine_category": -1, "title": title}, "advanced": {"content_header": header, "variant_header": header}})
}

pub fn make_forge_copy(a: &Args) -> Result<Value> {
    let p = variant(a.need("variant")?)?;
    let current = settings_of(&p)?;
    if current["variant_type"] == "forge" {
        bail!("{} is already a Forge gametype.", name(&p));
    }
    let out = a.filled("output")?.map(output_place).transpose()?.map(not_protected).transpose()?;
    let title = match a.text("title")? {
        Some(t) => t.to_string(),
        None => forge_title(&current["metadata"]["title"].as_str().filter(|t| !t.is_empty()).map_or_else(|| stem(&p), str::to_string)),
    };
    if !(1..=32).contains(&chars(&title)) {
        bail!("The title must be 1 to 32 characters ({}).", chars(&title));
    }
    let out = out.map_or_else(|| not_protected(p.with_file_name(mcc_strings::sanitize_title(&title) + ".bin")), Ok)?;
    if crate::util::same(&out, &p) {
        bail!("The Forge copy needs its own file; give another `output`.");
    }
    if out.exists() && !a.flag("overwrite")? {
        bail!("{} already exists. Give another title or `output`, or pass overwrite=true to replace it.", name(&out));
    }
    let backup = back_up("forge_copy", &out)?;
    let made = import(&p, &out, with_author(Some(forge_patch(&title)), Some(&p)), "The Forge copy wasn't made.")?;
    let mut result = json!({"path": show(&out), "title": title, "backup": backup});
    merge(&mut result, made);
    result["next"] = "Hot reload this file (not the Multiplayer one) while in a Forge game.".into();
    Ok(result)
}

pub fn settings_schema(a: &Args) -> Result<Value> {
    let schema = rvt::schema().map_err(viewed)?;
    let Some(section) = a.filled("section")? else {
        let top: Map<String, Value> = schema["properties"].as_object().into_iter().flatten().map(|(k, v)| (k.clone(), if some(&v["description"]) { &v["description"] } else { &v["type"] }.clone())).collect();
        return Ok(json!({"sections": top, "import_semantics": schema["import_semantics"], "hint": "Call again with section=<name> for the full description of a section."}));
    };
    let mut node = &schema;
    for part in section.split('.') {
        let inside = if some(&node["properties"]) { &node["properties"] } else { &node["items"]["properties"] };
        node = inside.get(part).ok_or_else(|| Error::from(format!("No such section: {section}")))?;
    }
    Ok(node.clone())
}

pub fn compile(a: &Args) -> Result<Value> {
    let p = variant(a.need("variant")?)?;
    let (file, text) = (a.text("script_file")?, a.text("script")?);
    if file.is_none() == text.is_none() {
        bail!("Pass exactly one of script_file or script.");
    }
    let mut settings = given_settings(a)?;
    let check_only = a.flag("check_only")?;
    // A check saves nothing, so it works on stock files too.
    let out = if check_only { p.clone() } else { output(a.filled("output")?, &p)? };
    let tmp = TempDir::new("rvt-")?;
    let script = match (file, text) {
        (Some(f), _) => path(f),
        (_, text) => {
            let script = tmp.0.join("script.megalo");
            write_text(&script, text.unwrap_or_default())?;
            script
        }
    };
    if !script.is_file() {
        bail!("Script file not found: {}", file.unwrap_or_default());
    }
    let mut backup = None;
    if !check_only {
        settings = with_author(settings, Some(out.as_path()).filter(|o| o.is_file()));
        if out.is_file() {
            // With the script that made it, if this script's last build did.
            let made_by = file.and_then(|_| backups::last_build(&script, Some(&out)));
            backup = Some(backups::backup("compile", std::slice::from_ref(&out), &[], made_by.as_ref())?);
        }
    }
    let r = Apply { settings: settings.into_iter().collect(), script: Some(&script), outputs: if check_only { vec![] } else { vec![out.clone()] }, inline_ifs: a.choice("inline_ifs")? }.to(&p);
    if !r.as_ref().is_ok_and(|r| r.ok) && let Some(b) = backup.take() {
        backups::discard(&b); // nothing was saved over it
    }
    let r = r.map_err(viewed)?;
    let mut result = json!({"path": if check_only { None } else { Some(show(&out)) }, "backup": backup});
    if r.ok && !check_only {
        let settings_file = a.filled("settings_file")?.map(path);
        if let Some(note) = settings_file.as_deref().and_then(old_settings::update) {
            result["settings_note"] = note.into();
        }
        if file.is_some() {
            let _ = backups::remember_build(&script, settings_file.as_deref(), &out); // the build itself worked
        }
    }
    merge(&mut result, view(&r.report));
    if !r.ok {
        if !hints(&r.report).is_empty() {
            result["hints"] = hints(&r.report).into();
        }
        return Err(Error::with(if r.report["failed_stage"] == "compile" { "Compile failed; nothing was saved." } else { "Failed; nothing was saved." }, result));
    }
    if a.flag("hot_reload")? && !check_only {
        result["hot_reload"] = hotreload::install(&out, false).unwrap_or_else(|e| json!({"error": e.message}));
    }
    Ok(result)
}

pub fn decompile(a: &Args) -> Result<Value> {
    let source = rvt::decompile(&variant(a.need("variant")?)?).map_err(viewed)?;
    let Some(file) = a.filled("output_file")?.map(path) else { return Ok(source.into()) };
    if let Some(up) = file.parent() {
        fs::create_dir_all(up).at(up)?;
    }
    write_text(&file, &source)?;
    Ok(json!({"output_file": show(resolve(&file)), "lines": source.matches('\n').count() + 1}))
}

pub fn variant_info(a: &Args) -> Result<Value> {
    let p = variant(a.need("variant")?)?;
    let (s, report) = rvt::export_settings(&p).map_err(viewed)?;
    let (about, script) = (&s["metadata"], &s["script"]);
    let names = |k: &str| list(&script[k]).iter().map(|o| script_fit::string_text(&script["strings"], &o["name"]).map_or_else(|| o["name"].clone(), Value::from)).collect::<Vec<_>>();
    let mut out = json!({"path": show(&p), "variant_type": s["variant_type"], "title": about["title"], "description": about["description"], "created_by": about["created_by"],
                         "modified_by": about["modified_by"], "script_options": names("options"), "script_traits": names("traits"), "script_stats": names("stats"),
                         "forge_labels": names("forge_labels"), "load_warnings": report.get("load_warnings").cloned().unwrap_or(json!([]))});
    if let Some(size) = view(&report).get("size") {
        out["size"] = size.clone();
    }
    Ok(out)
}

pub fn hot_reload(a: &Args) -> Result<Value> {
    hotreload::install(&variant(a.need("variant")?)?, a.flag("keep_named_copy")?)
}

pub fn install_gametype(a: &Args) -> Result<Value> {
    let p = variant(a.need("variant")?)?;
    let folder = config::saved_folder(Kind::Gametypes).ok_or("Couldn't find MCC's saved content folder (LocalLow/MCC/LocalFiles). Has MCC been run on this PC?")?;
    fs::create_dir_all(&folder).at(&folder)?;
    let target = folder.join(file_name(a.filled("file_name")?.unwrap_or(&name(&p)), ".bin")?);
    if target.exists() && !a.flag("overwrite")? {
        bail!("{} already exists. Pass overwrite=true to replace it (it will be backed up).", show(&target));
    }
    let backup = back_up("install", &target)?;
    copy_file(&p, &target)?;
    Ok(json!({"installed": show(&target), "backup": backup}))
}

// --- comparing ----------------------------------------------------------------------------------

/// Every block in a file: where it starts, its name and its size.
fn blocks(data: &[u8]) -> Vec<(usize, String, usize)> {
    let (mut out, mut at) = (Vec::new(), 0);
    while at + 12 <= data.len() {
        let size = u32::from_be_bytes(data[at + 4..at + 8].try_into().unwrap()) as usize;
        out.push((at, data[at..at + 4].iter().map(|&b| b as char).collect::<String>(), size));
        if size == 0 || data[at..].starts_with(b"_eof") || at + size > data.len() {
            break;
        }
        at += size;
    }
    out
}

/// What part of a gametype file a byte belongs to.
fn region(blocks: &[(usize, String, usize)], at: usize, length: usize) -> String {
    const HEADER: [(usize, &str); 10] = [(0x0C, "build"), (0x10, "content_type"), (0x14, "file_length"), (0x18, "unk08/unk10/unk18/unk20"), (0x38, "activity/game_mode/engine/map_id/engine_category"),
        (0x48, "created_by"), (0x6C, "modified_by"), (0x90, "title"), (0x190, "description"), (0x290, "hopper_id/engine_icon/unk284/campaign/unk2A8")];
    let Some((start, name, _)) = blocks.iter().find(|(start, _, size)| (*start..start + size).contains(&at)) else {
        return if at >= length { "after the last block" } else { "unknown" }.into();
    };
    let within = at - start;
    match name.as_str() {
        "chdr" => format!("chdr.{}", HEADER.iter().rev().find(|(from, _)| within >= *from).map_or("block header", |(_, n)| n)),
        "mpvr" => match within {
            0x0C..0x20 => "mpvr.sha1_hash",
            0..0x2C => "mpvr.header",
            _ => "mpvr.data (bit-packed settings and script)",
        }.into(),
        other if other.trim().is_empty() => "unknown block".into(),
        other => other.trim().into(),
    }
}

fn differences(a: &Value, b: &Value, at: String, out: &mut Vec<String>) {
    match (a, b) {
        (Value::Object(x), Value::Object(y)) => {
            for k in x.keys().chain(y.keys()).collect::<BTreeSet<_>>() {
                let p = if at.is_empty() { k.clone() } else { format!("{at}.{k}") };
                match (x.get(k), y.get(k)) {
                    (Some(p1), Some(p2)) => differences(p1, p2, p, out),
                    _ => out.push(p),
                }
            }
        }
        (Value::Array(x), Value::Array(y)) => {
            if x.len() != y.len() {
                out.push(format!("{at} (length {} vs {})", x.len(), y.len()));
            }
            x.iter().zip(y).enumerate().for_each(|(i, (x, y))| differences(x, y, format!("{at}[{i}]"), out));
        }
        _ if a != b => out.push(if at.is_empty() { "(root)".into() } else { at }),
        _ => {}
    }
}

const EXPLANATIONS: [(&str, &str); 10] = [
    ("advanced.content_header.build_", "the game build that saved the file. Stock MCC gametypes say 65535.0, files saved in MCC say 0.65535. It comes from the base file; copy it from the other file to match."),
    ("advanced.engine_version", "a build stamp inside the settings data (4294967295 in stock MCC files, 0 in files saved in MCC). It comes from the base file."),
    ("advanced.content_header.file_length", "the file's length, recomputed on save."),
    ("metadata.created_by", "author name, XUID and creation timestamp, kept from whoever first saved the file."),
    ("metadata.modified_by", "the last editor's name, XUID and timestamp; MCC rewrites these when it saves the file."),
    ("advanced.content_header.unk", "unidentified header fields (IDs the game writes on save); copy them to match."),
    ("advanced.variant_header", "the copy of the content header stored inside the settings data."),
    ("advanced.blam_header", "the file header's unidentified fields."),
    ("script.strings", "the string table: same text in a different order or with unused entries changes the bytes, though not the game."),
    ("script", "scripted options, traits, stats, widgets or labels."),
];

pub fn compare(a: &Args) -> Result<Value> {
    let (pa, pb) = (variant(a.need("a")?)?, variant(a.need("b")?)?);
    let (da, db) = (fs::read(&pa).at(&pa)?, fs::read(&pb).at(&pb)?);
    let mut result = json!({"a": show(&pa), "b": show(&pb), "sizes": [da.len(), db.len()], "byte_identical": da == db});
    if da == db {
        return Ok(result);
    }
    let (blocks, mut regions, mut count) = (blocks(&da), Map::new(), 0);
    for i in (0..da.len().min(db.len())).filter(|&i| da[i] != db[i]) {
        let n = regions.entry(region(&blocks, i, da.len())).or_insert(json!(0));
        *n = (n.as_u64().unwrap_or(0) + 1).into();
        count += 1;
    }
    if da.len() != db.len() {
        regions.insert("length difference".into(), da.len().abs_diff(db.len()).into());
    }
    let hash_differs = regions.contains_key("mpvr.sha1_hash");
    result["differing_bytes"] = count.into();
    result["regions"] = regions.into();
    let mut changed = Vec::new();
    let mut read = || -> Result<()> {
        differences(&rvt::export_settings(&pa)?.0, &rvt::export_settings(&pb)?.0, String::new(), &mut changed);
        changed.retain(|c| !c.starts_with("rvt_version"));
        changed.truncate(200);
        result["settings_that_differ"] = changed.clone().into();
        result["scripts_identical"] = (rvt::decompile(&pa)? == rvt::decompile(&pb)?).into();
        Ok(())
    };
    if let Err(e) = read() {
        result["settings_compare_error"] = e.message.into();
    }
    let (mut hints, nothing) = (Vec::new(), changed.is_empty());
    for (prefix, why) in EXPLANATIONS {
        let (hit, rest): (Vec<String>, Vec<String>) = changed.into_iter().partition(|c| c.starts_with(prefix));
        changed = rest;
        if !hit.is_empty() {
            hints.push(format!("{}{}: {why}", hit[..hit.len().min(4)].join(", "), if hit.len() > 4 { " ..." } else { "" }));
        }
    }
    if hash_differs {
        hints.push("mpvr.sha1_hash: a checksum of the settings data, so it changes whenever any setting does.".into());
    }
    if nothing && result["scripts_identical"] == true {
        hints.push("Settings and scripts match; the bytes differ only in layout (e.g. data after the end-of-file block that RVT doesn't keep).".into());
    }
    if !hints.is_empty() {
        result["explanations"] = hints.into();
    }
    Ok(result)
}

/// A gametype's mode in MCC's playlist.
pub fn playlist_mode(p: &Path) -> i64 {
    use crate::playlists::{FORGE, MATCHMAKING};
    if rvt::export_settings(p).is_ok_and(|(s, _)| s["variant_type"] == "forge") { FORGE } else { MATCHMAKING }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn sections() {
        let s = json!({"general": {"a": 1, "b": {"c": 2, "d": 3}}, "advanced": {}});
        assert_eq!(select(s.clone(), &["general.b.c", "general.a"]).unwrap(), json!({"general": {"b": {"c": 2}, "a": 1}}));
        assert_eq!(select(s.clone(), &["general.a", "*"]).unwrap(), s);
        assert!(select(s, &["general.a.x"]).unwrap_err().message.contains("Top-level sections: advanced, general"));
    }

    #[test]
    fn titles() {
        assert_eq!(forge_title("Short"), "Short Editing");
        assert_eq!(forge_title("A title with thirty-two letters!"), "A title with thirty-two Editing");
    }
}
