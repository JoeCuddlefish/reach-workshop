//! The tools for MCC's files: titles, names, the playlist, authors and backups. And Bungie's scripts.
use super::{Args, LOCATIONS, folder, merge, person, variant};
use crate::config::{self, Kind};
use crate::util::{Error, Result, path, show};
use crate::{backups, bail, bungie, mcc_strings, playlists};
use serde_json::{Value, json};
use std::path::PathBuf;

fn kind(text: &str) -> Result<Kind> {
    Kind::parse(text).ok_or_else(|| "kind must be gametypes or maps.".into())
}

pub fn list_files(a: &Args) -> Result<Value> {
    let (kind, location) = (kind(a.need("kind")?)?, a.need("location")?);
    let folder = if LOCATIONS.contains(&location) {
        folder(kind, location)?.ok_or_else(|| Error::from(format!("The {location} folder for {} wasn't found on this PC.", kind.name())))?
    } else {
        Some(path(location)).filter(|f| f.is_dir()).ok_or_else(|| Error::from(format!("Not a folder: {location}")))?
    };
    let mut files = mcc_strings::list_files(&folder);
    if let Some(want) = a.filled("filter")?.map(str::to_lowercase) {
        files.retain(|f| ["file_name", "title"].iter().any(|k| f[k].as_str().is_some_and(|t| t.to_lowercase().contains(&want))));
    }
    Ok(json!({"folder": show(&folder), "count": files.len(), "files": files}))
}

pub fn read_strings(a: &Args) -> Result<Value> {
    let p = path(a.need("path")?);
    mcc_strings::read_strings(&if p.is_file() { p } else { variant(a.need("path")?)? })
}

pub fn set_strings(a: &Args) -> Result<Value> {
    mcc_strings::set_strings(&path(a.need("path")?), a.text("title")?, a.text("description")?)
}

pub fn repair_file(a: &Args) -> Result<Value> {
    mcc_strings::repair_file(&path(a.need("path")?), a.flag("dry_run")?).map_err(|e| Error { message: format!("Not repaired: {e}"), ..e })
}

pub fn rename_file(a: &Args) -> Result<Value> {
    let r = mcc_strings::rename_file(&path(a.need("path")?), a.need("new_name")?, a.flag("overwrite")?)?;
    let Some(to) = r.to else { return Ok(json!({"renamed": false, "path": show(&r.from)})) };
    let mut result = json!({"renamed": true, "from": show(&r.from), "to": show(&to), "backup": r.backup, "warning": r.warning});
    follow_renames(&mut result, &[(r.from, to)]);
    Ok(result)
}

/// Keeps MCC's playlist pointing at renamed files (its IDs come from file names).
fn follow_renames(result: &mut Value, renames: &[(PathBuf, PathBuf)]) {
    match playlists::retarget(renames) {
        // The renames happened; say what couldn't follow them.
        Err(e) => result["playlist_warning"] = format!("MCC's playlist couldn't be updated for the new names: {e}").into(),
        Ok(changed) if !changed.files.is_empty() => {
            result["playlist_updated"] = changed.files.into();
            if changed.waiting {
                result["playlist_waiting"] = playlists::WAITING_NOTE.into();
            }
        }
        Ok(_) => {}
    }
}

pub fn read_playlist(_: &Args) -> Result<Value> {
    playlists::read()
}
pub fn fix_playlist(_: &Args) -> Result<Value> {
    playlists::fix()
}

pub fn set_playlist(a: &Args) -> Result<Value> {
    let entries = a.list("entries")?;
    if a.flag("cancel_waiting")? {
        if entries.is_some() {
            bail!("Pass entries or cancel_waiting, not both.");
        }
        return Ok(json!({"cancelled": playlists::cancel()?}));
    }
    playlists::write(entries.ok_or("Pass entries: the playlist MCC should have.")?, variant, super::gametypes::playlist_mode)
}

pub fn alphabetize(a: &Args) -> Result<Value> {
    let (locations, kinds) = (a.texts("locations")?.unwrap_or(vec!["saved", "built_in"]), a.texts("kinds")?.unwrap_or(vec!["gametypes", "maps"]));
    let official_first = a.flag("official_first")?;
    let mut targets: Vec<(PathBuf, String)> = Vec::new();
    let front = |built_in: bool| if official_first && built_in { mcc_strings::AFTER_OFFICIAL.to_string() } else { String::new() };
    for k in kinds {
        for l in &locations {
            if let Some(d) = folder(kind(k)?, l)?.filter(|d| !targets.iter().any(|(t, _)| t == d)) {
                targets.push((d, front(*l == "built_in")));
            }
        }
    }
    let built_in: Vec<PathBuf> = [Kind::Gametypes, Kind::Maps].into_iter().filter_map(config::builtin_folder).collect();
    for f in a.texts("folders")?.unwrap_or_default() {
        let d = path(f);
        if !d.is_dir() {
            bail!("Not a folder: {f}");
        }
        let prefix = front(built_in.iter().any(|b| crate::util::same(b, &d)));
        targets.push((d, prefix));
    }
    if targets.is_empty() {
        bail!("None of those folders were found on this PC.");
    }
    let dry_run = a.choice("dry_run")?.unwrap_or(true);
    let mut result = mcc_strings::alphabetize(&targets, dry_run)?;
    result["folders"] = targets.iter().map(|(d, _)| show(d)).collect::<Vec<_>>().into();
    follow_alphabetized(&mut result, dry_run);
    Ok(result)
}
fn follow_alphabetized(result: &mut Value, dry_run: bool) {
    let renames: Vec<(PathBuf, PathBuf)> = crate::util::list(&result["renames"]).iter().map(|r| (path(r["from_path"].as_str().unwrap_or_default()), path(r["to_path"].as_str().unwrap_or_default()))).collect();
    if !dry_run && !renames.is_empty() {
        follow_renames(result, &renames);
    }
}

pub fn alphabetize_folder(a: &Args) -> Result<Value> {
    let given = a.need("folder")?;
    let folder = if LOCATIONS.contains(&given) {
        let kind = kind(a.filled("kind")?.ok_or("Pass kind (gametypes or maps) with a location name.")?)?;
        folder(kind, given)?.ok_or_else(|| Error::from(format!("The {given} folder for {} wasn't found.", kind.name())))?
    } else {
        path(given)
    };
    if !folder.is_dir() {
        bail!("Not a folder: {given}");
    }
    let dry_run = a.choice("dry_run")?.unwrap_or(true);
    let mut all = mcc_strings::alphabetize(&[(folder.clone(), a.text("prefix")?.unwrap_or_default().to_string())], dry_run)?;
    let mut result = json!({"folder": show(&folder), "dry_run": dry_run, "renames": crate::util::list(&all["renames"]).iter().map(|r| json!({"from": r["from"], "to": r["to"]})).collect::<Vec<_>>(),
                            "ignored": all["ignored"], "skipped": all["skipped"]});
    if all.get("backup").is_some() {
        result["renamed"] = all["renamed"].clone();
        result["backup"] = all["backup"].clone();
    }
    follow_alphabetized(&mut all, dry_run);
    for k in ["playlist_warning", "playlist_updated", "playlist_waiting"] {
        if let Some(v) = all.get(k) {
            result[k] = v.clone();
        }
    }
    Ok(result)
}

pub fn author(_: &Args) -> Result<Value> {
    let xuid = config::player_xuid().ok_or("MCC's Local Files folder wasn't found, so the user's Xbox ID isn't known. Ask them to save any gametype in MCC once, or for their XUID.")?;
    let name = mcc_strings::gamertag(xuid, &[config::saved_folder(Kind::Gametypes), config::saved_folder(Kind::Maps)]);
    let mut me = person(xuid);
    if let Some(n) = &name {
        me["name"] = n.clone().into();
    }
    let note = "Times are left as they are. MCC still marks the file UNTRUSTED FILE: that's about signing, not the author.".to_string()
        + if name.is_some() { "" } else { " No saved file had their gamertag, so the name is left as it is: MCC shows the one it finds by XUID." };
    Ok(json!({"xuid": me["xuid"], "gamertag": name, "metadata": {"created_by": me, "modified_by": me}, "note": note}))
}

pub fn list_backups(a: &Args) -> Result<Value> {
    let limit = a.number("limit", 20)?.max(1) as usize;
    let mut out = json!({"backup_folder": show(config::backup_dir())});
    let more = match (a.filled("script")?, a.filled("output")?) {
        (Some(script), Some(output)) => {
            let (last, builds) = backups::list_builds(&path(script), &path(output), limit)?;
            json!({"last_build": last, "builds": builds})
        }
        (None, None) => json!({"backups": backups::list_backups(limit, &[])?}),
        _ => bail!("Pass script and output together."),
    };
    merge(&mut out, more);
    Ok(out)
}

pub fn restore_backup(a: &Args) -> Result<Value> {
    let r = backups::restore(a.need("backup_id")?, a.filled("output")?.map(path).as_deref())?;
    let mut result = json!({"restored": r.restored.iter().map(show).collect::<Vec<_>>(), "renames_undone": r.undone, "backup_of_state_before_restore": r.before});
    if playlists::restored(&r.restored)? {
        result["playlist_waiting"] = playlists::WAITING_NOTE.into();
    }
    if !r.undone.is_empty() {
        let at = |r: &Value, k: &str| path(r[k].as_str().unwrap_or_default());
        follow_renames(&mut result, &playlists::net_renames(r.undone.iter().map(|r| (at(r, "to"), at(r, "from"))).collect())); // in the order undone
    }
    Ok(result)
}

pub fn bungie_scripts(a: &Args) -> Result<Value> {
    let file = a.filled("file")?;
    if let Some(words) = a.text("search")?.filter(|s| !s.trim().is_empty()) {
        let (found, total) = bungie::search(words, file)?;
        let mut out = json!({"matches": found, "total": total});
        if total > found.len() {
            out["note"] = "Some were left out. Search in one file, or with more words.".into();
        }
        return Ok(out);
    }
    if let Some(file) = file {
        let (name, p) = bungie::find_file(file)?;
        let text = bungie::lines(&p)?;
        let (from, limit) = (a.number("offset", 1)?.max(1) as usize, a.number("limit", bungie::LINES)?.clamp(1, 1000) as usize);
        let start = (from - 1).min(text.len());
        let end = (start + limit).min(text.len());
        let mut out = json!({"file": name, "lines": text.len(), "from": from, "text": text[start..end].join("\n")});
        if end < text.len() {
            out["next_offset"] = (end + 1).into();
        }
        return Ok(out);
    }
    let names: Vec<String> = bungie::files()?.into_iter().map(|(n, _)| n).collect();
    let some_of = |keep: &dyn Fn(&str) -> bool| names.iter().filter(|n| keep(n)).cloned().collect::<Vec<_>>();
    Ok(json!({"folder": show(bungie::folder()?), "start_with": "simple/slayer/1 and simple/koth/1 to 6: short, and each adds one thing",
                     "scripts": some_of(&|n| !n.contains('/')), "tutorials": some_of(&|n| n.starts_with("simple/")),
                     "included_by_scripts": some_of(&|n| n.starts_with("includes/") || n.starts_with("object_lists/"))}))
}
