//! The tools for maps.
use super::{Args, back_up, file_name, folder, map_file, may_make, new_file_folder, variant};
use crate::config::{self, Kind};
use crate::map_edit::{self, Edit};
use crate::mapfile::MapFile;
use crate::util::{At, Error, Result, entries, first_chars, has_suffix, name, path, read_text, round, show, stem};
use crate::{backups, bail, jsonc, mapstudio, mcc_strings, rvt};
use serde_json::{Value, json};
use std::cmp::Reverse;
use std::fs;
use std::path::{Path, PathBuf};

fn load(p: &Path) -> Result<MapFile> {
    MapFile::load(&fs::read(p).at(p)?)
}

/// Saves a map, and reads it back to be sure.
fn write_map(p: &Path, data: &[u8], operation: &str) -> Result<Option<String>> {
    let backup = back_up(operation, p)?;
    fs::write(p, data).at(p)?;
    if load(p)?.save()? != data {
        bail!("{} didn't read back the same after saving.{}", show(p), backup.map(|b| format!(" The old one is in backup {b}.")).unwrap_or_default());
    }
    Ok(backup)
}

/// A map on this base map to empty. Maps that came with the game can be in an older format that knows fewer items, so the one with the longest
/// item list wins, then the one with the biggest budget, then the one with the least on it.
fn blank_source(id: i32) -> Result<(PathBuf, MapFile)> {
    type Rank = (Reverse<usize>, Reverse<u32>, bool, usize);
    let mut best: Option<(Rank, PathBuf, MapFile)> = None;
    for location in ["built_in", "saved", "recents"] {
        for p in folder(Kind::Maps, location)?.map(|d| entries(&d)).unwrap_or_default().into_iter().filter(|p| has_suffix(p, &[".mvar"])) {
            let Ok(data) = fs::read(&p) else { continue };
            let Some(m) = Some(&data).filter(|d| mcc_strings::base_map_id(d) == Some(id)).and_then(|d| MapFile::load(d).ok()) else { continue };
            let rank = (Reverse(m.quotas.len()), Reverse(m.budget), m.repaired, m.objects().count());
            if best.as_ref().is_none_or(|(r, ..)| rank < *r) {
                best = Some((rank, p, m));
            }
        }
    }
    best.map(|(_, p, m)| (p, m)).ok_or_else(|| format!("There's no map on {} here to start from. Save one in Forge (it can be empty), then use it as base.", mapstudio::base_map_name(id)).into())
}

pub fn new_map(a: &Args) -> Result<Value> {
    let location = a.text("location")?.unwrap_or("workspace");
    let folder = new_file_folder(location, Kind::Maps)?.ok_or_else(|| Error::from(format!("Couldn't find MCC's {location} maps folder on this PC.")))?;
    fs::create_dir_all(&folder).at(&folder)?;
    let out = folder.join(file_name(a.need("name")?, ".mvar")?);
    may_make(&out, a.flag("overwrite")?)?;
    let base = a.need("base")?;
    let id = mapstudio::find_base_map(base);
    let (source, mut m) = match id {
        Some(id) => blank_source(id)?,
        None => {
            let p = map_file(base)?;
            let m = load(&p)?;
            (p, m)
        }
    };
    let everything = [json!({"all": true})];
    let clear = (id.is_some() || a.flag("clear")?) && m.objects().next().is_some();
    let (title, described) = (first_chars(&stem(&out), 32), id.map(|id| format!("A map on {}.", mapstudio::base_map_name(id))));
    let (_, notes) = map_edit::edit(&mut m, &source, Edit { remove: if clear { &everything } else { &[] }, title: Some(a.filled("title")?.unwrap_or(&title)),
                                                            description: a.filled("description")?.or(described.as_deref()), ..Default::default() })?;
    let backup = write_map(&out, &m.save()?, "map_new")?;
    Ok(json!({"path": show(&out), "made_from": show(&source), "base_map": mapstudio::base_map_name(m.map_id), "title": m.title, "objects": m.objects().count(), "notes": notes,
              "backup_of_overwritten_file": backup}))
}

pub fn info(a: &Args) -> Result<Value> {
    let p = map_file(a.need("map")?)?;
    let m = load(&p)?;
    let names = map_edit::item_names(&m, false)?;
    let mut out = json!({"path": show(&p)});
    super::merge(&mut out, map_edit::summary(&m, &names).into());
    if m.repaired {
        out["damaged"] = "An old String Editor save moved the end of this file. It's read correctly here; mcc_repair_file fixes the file.".into();
    }
    if names.is_empty() {
        out["note"] = "Items are shown by number because Halo Map Studio, which names them, wasn't found.".into();
    }
    if let Some(filter) = a.get("where").filter(|f| crate::util::some(f)) {
        let slots = map_edit::select(&m, filter, &names)?;
        let limit = a.number("limit", 60)?.max(0) as usize;
        out["matching"] = slots.len().into();
        out["listed"] = slots.iter().take(limit).filter_map(|&s| Some(map_edit::describe(&m, s, m.slots[s].as_ref()?, &names))).collect();
    }
    Ok(out)
}

pub fn item_list(a: &Args) -> Result<Value> {
    let map = a.need("map")?;
    let id = mapstudio::find_base_map(map).map_or_else(|| Ok(load(&map_file(map)?)?.map_id), Ok::<i32, Error>)?;
    let want = a.text("filter")?.unwrap_or_default().to_lowercase();
    let names = mapstudio::item_names(id)?;
    let found: Vec<&String> = names.values().filter(|n| n.to_lowercase().contains(&want)).collect();
    Ok(json!({"base_map": mapstudio::base_map_name(id), "count": found.len(), "items": found}))
}

pub fn edit(a: &Args) -> Result<Value> {
    const PARTS: [&str; 3] = ["add", "change", "remove"];
    const LISTED: usize = 60;
    let p = map_file(a.need("map")?)?;
    let mut parts = PARTS.iter().map(|k| Ok(a.list(k)?.unwrap_or_default().to_vec())).collect::<Result<Vec<_>>>()?;
    if let Some(file) = a.text("changes_file")? {
        if parts.iter().any(|p| !p.is_empty()) {
            bail!("Give changes_file, or add, change and remove, not both.");
        }
        let given = read_text(&path(file)).and_then(|t| jsonc::loads(&t)).map_err(|e| Error::from(format!("Couldn't read {file}: {e}")))?;
        if !given.is_object() || crate::util::keys(&given).any(|k| !PARTS.contains(&k.as_str())) || PARTS.iter().any(|k| !given[*k].is_null() && !given[*k].is_array()) {
            bail!("changes_file must be a JSON object with add, change and/or remove.");
        }
        parts = PARTS.iter().map(|k| crate::util::list(&given[*k]).to_vec()).collect();
    }
    let (title, description) = (a.text("title")?, a.text("description")?);
    if parts.iter().all(Vec::is_empty) && title.or(description).is_none_or(str::is_empty) {
        bail!("Nothing to do: give add, change, remove, changes_file, title or description.");
    }
    let check_only = a.flag("check_only")?;
    let mut out = p.clone();
    if let Some(o) = a.filled("output")? {
        out = config::workspace().join(path(o));
        if !has_suffix(&out, &[".mvar"]) {
            out.set_file_name(name(&out) + ".mvar");
        }
        if out.exists() && !a.flag("overwrite")? && !check_only {
            bail!("{} already exists. Pass overwrite=true, or pick another name.", show(&out));
        }
    }
    if mcc_strings::is_protected(&out) && !check_only {
        bail!("{} is a stock MCC map; give another output.", name(&out));
    }
    let mut m = load(&p)?;
    let before = m.objects().count();
    let (mut done, mut notes) = map_edit::edit(&mut m, &p, Edit { add: &parts[0], change: &parts[1], remove: &parts[2], title, description })?;
    let data = m.save()?;
    let mut result = json!({"path": show(&out), "saved": !check_only, "objects_before": before, "objects_now": m.objects().count(), "notes": notes});
    if !check_only {
        if let Some(up) = out.parent() {
            fs::create_dir_all(up).at(up)?;
        }
        result["backup"] = write_map(&out, &data, "map_edit")?.into();
    }
    if done.len() > LISTED {
        notes.push(format!("{} more objects were added or changed than are listed here", done.len() - LISTED));
        result["notes"] = notes.into();
        done.truncate(LISTED);
    }
    result["added_or_changed"] = done.into();
    Ok(result)
}

pub fn check(a: &Args) -> Result<Value> {
    let m = load(&map_file(a.need("map")?)?)?;
    let (settings, script) = rvt::export_with_script(&variant(a.need("gametype")?)?)?;
    map_edit::check(&m, &settings, script.as_deref())
}

/// Some numbers, each rounded for the answer.
fn numbers<const N: usize>(a: &Args, k: &str) -> Result<Option<([f64; N], Vec<Value>)>> {
    let Some(all) = a.list(k)?.filter(|l| !l.is_empty()) else { return Ok(None) };
    let values: Vec<f64> = all.iter().filter_map(Value::as_f64).collect();
    let Ok(v) = <[f64; N]>::try_from(values) else { bail!("camera and look_at are 3 numbers; size is 2.") };
    Ok(Some((v, all.iter().map(|n| if n.is_f64() { round(n.as_f64().unwrap_or(0.0), 2).into() } else { n.clone() }).collect())))
}

pub fn picture(a: &Args) -> Result<Value> {
    let p = map_file(a.need("map")?)?;
    let m = load(&p)?;
    if a.get("camera").is_some() != a.get("look_at").is_some() {
        bail!("Give both camera and look_at, or neither.");
    }
    let (camera, look_at) = match (numbers::<3>(a, "camera")?, numbers::<3>(a, "look_at")?) {
        (Some(c), Some(l)) => (c, l),
        (None, None) => {
            let (camera, look_at) = map_edit::camera_for(&m)?;
            let shown = |v: [f64; 3]| (v, v.map(|c| round(c, 2).into()).to_vec());
            (shown(camera), shown(look_at))
        }
        _ => bail!("Give both camera and look_at, or neither."),
    };
    let size = numbers::<2>(a, "size")?.map_or([1280, 720], |(s, _)| s.map(|v| v as i64));
    let out = config::workspace().join(a.filled("output")?.map_or_else(|| PathBuf::from(stem(&p) + ".png"), path));
    if !has_suffix(&out, &[".png"]) {
        bail!("output must end in .png");
    }
    if let Some(up) = out.parent() {
        fs::create_dir_all(up).at(up)?;
    }
    let outside = mapstudio::picture(&p, &out, camera.0, look_at.0, size)?;
    Ok(json!({"picture": show(&out), "camera": camera.1, "look_at": look_at.1, "objects_outside_playable_space": outside}))
}

pub fn open(a: &Args) -> Result<Value> {
    let p = map_file(a.need("map")?)?;
    if mcc_strings::is_protected(&p) {
        bail!("{} is one of MCC's own maps. Copy it with map_new first, and open the copy.", name(&p));
    }
    mapstudio::find_exe()?;
    if load(&p)?.slots.iter().all(Option::is_none) {
        bail!("Halo Map Studio doesn't open an empty map. Add something first (map_edit, or in Forge), such as a spawn point.");
    }
    let backup = backups::backup_files("map_open", std::slice::from_ref(&p))?;
    mapstudio::open_map(&p)?;
    Ok(json!({"opened": show(&p), "backup": backup, "note": "Loading takes up to a minute. Its File menu saves the map. Built-in maps show up in the game after leaving the menu and coming back."}))
}
