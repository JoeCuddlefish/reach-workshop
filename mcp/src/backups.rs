//! Backups for every tool that changes or renames a file.
//!
//! Each backup is a folder with copies of the files as they were, and a manifest.json that says where they came from (and any
//! renames), so restore() can put everything back.
use crate::bail;
use crate::config::backup_dir;
use crate::util::{At, Result, copy_file, entries, first_chars, hex, key, list, local, name, path, read_text, resolve, show, some, stays_inside, write_text};
use serde_json::{Value, json};
use sha1::{Digest, Sha1};
use std::fs;
use std::io::ErrorKind;
use std::path::{Path, PathBuf};
use std::time::SystemTime;

/// A backup's folder and its manifest.
pub type Backup = (PathBuf, Value);

fn new_backup_dir(operation: &str) -> Result<PathBuf> {
    let (now, base) = (local(SystemTime::now()), backup_dir());
    fs::create_dir_all(&base).at(&base)?;
    for n in 0..1000 {
        let d = base.join(format!("{}-{}{}_{operation}{}", now.date().replace('-', ""), now.clock(""), now.seconds(), if n > 0 { format!("_{n}") } else { String::new() }));
        match fs::create_dir(&d) {
            Err(e) if e.kind() == ErrorKind::AlreadyExists => continue,
            r => r.at(&d)?,
        }
        return Ok(d);
    }
    bail!("Couldn't create a backup folder.")
}

fn created() -> String {
    let now = local(SystemTime::now());
    format!("{} {}:{}", now.date(), now.clock(":"), now.seconds())
}

fn read_manifest(d: &Path) -> Result<Value> {
    Ok(serde_json::from_str(&read_text(&d.join("manifest.json"))?)?)
}
fn write_manifest(d: &Path, manifest: &Value) -> Result<()> {
    write_text(&d.join("manifest.json"), &crate::util::dumps(manifest, 2))
}

/// A file to copy: the copy to read, and the path it belongs to.
type Copy = (PathBuf, PathBuf);

fn copy_into(d: &Path, files: &[Copy], first: usize) -> Result<Vec<Value>> {
    let mut out = Vec::new();
    for (i, (source, p)) in files.iter().enumerate() {
        if !source.is_file() {
            continue;
        }
        let data = fs::read(source).at(source)?;
        let copy = Path::new("files").join(format!("{:03}_{}", first + i, name(p)));
        fs::create_dir_all(d.join("files")).at(d)?;
        fs::write(d.join(&copy), &data).at(d)?;
        out.push(json!({"original": show(resolve(p)), "backup": show(&copy), "size": data.len(), "sha1": hex(&Sha1::digest(&data))}));
    }
    Ok(out)
}

fn rename_records(renames: &[(PathBuf, PathBuf)]) -> Vec<Value> {
    renames.iter().map(|(a, b)| json!({"from": show(resolve(a)), "to": show(resolve(b))})).collect()
}

/// Copies the files that exist into a new backup, and returns its id. `made_by`: the last build that made them.
pub fn backup(operation: &str, files: &[PathBuf], renames: &[(PathBuf, PathBuf)], made_by: Option<&Backup>) -> Result<String> {
    let d = new_backup_dir(operation)?;
    let mut copies = copy_into(&d, &files.iter().map(|p| (p.clone(), p.clone())).collect::<Vec<_>>(), 0)?;
    if let Some((from, m)) = made_by {
        let more: Vec<Copy> = list(&m["files"]).iter().map(|f| (from.join(text(&f["backup"])), path(text(&f["original"])))).collect();
        copies.extend(copy_into(&d, &more, copies.len())?);
    }
    let mut manifest = json!({"id": name(&d), "operation": operation, "created": created(), "files": copies, "renames": rename_records(renames)});
    if let Some((_, m)) = made_by {
        manifest["build"] = m["build"].clone();
    }
    write_manifest(&d, &manifest)?;
    Ok(name(&d))
}
pub fn backup_files(operation: &str, files: &[PathBuf]) -> Result<String> {
    backup(operation, files, &[], None)
}
/// Backs up the ones that exist. None if there are none.
pub fn backup_existing(operation: &str, files: &[PathBuf]) -> Result<Option<String>> {
    let there: Vec<PathBuf> = files.iter().filter(|p| p.is_file()).cloned().collect();
    if there.is_empty() { Ok(None) } else { backup_files(operation, &there).map(Some) }
}

fn text(v: &Value) -> &str {
    v.as_str().unwrap_or_default()
}

// --- the script behind each build -----------------------------------------------------------
// The script and settings of the last build of each script are kept aside. The next build's backup gets them too, so a
// backed-up gametype comes with the script that made it, and all of it goes back together.

pub const LAST_BUILDS: &str = "_last_builds";

fn file_sha1(p: &Path) -> Result<String> {
    Ok(hex(&Sha1::digest(fs::read(p).at(p)?)))
}

fn last_build_dir(script: &Path) -> PathBuf {
    let id = hex(&Sha1::digest(show(resolve(script)).to_lowercase().as_bytes()));
    backup_dir().join(LAST_BUILDS).join(&id[..16])
}

/// Keeps a copy of what a build was made from.
pub fn remember_build(script: &Path, settings: Option<&Path>, output: &Path) -> Result<()> {
    let d = last_build_dir(script);
    let new = d.with_file_name(name(&d) + ".new");
    let _ = fs::remove_dir_all(&new);
    fs::create_dir_all(&new).at(&new)?;
    let copies: Vec<Copy> = [Some(script), settings].into_iter().flatten().map(|p| (resolve(p), resolve(p))).collect();
    let files = copy_into(&new, &copies, 0)?;
    write_manifest(&new, &json!({
        "id": format!("{LAST_BUILDS}/{}", name(&d)), "operation": "last_build", "created": created(), "files": files, "renames": [],
        "build": {"script": show(resolve(script)), "settings": settings.map(|s| show(resolve(s))), "output": show(resolve(output)), "output_sha1": file_sha1(output)?},
    }))?;
    let _ = fs::remove_dir_all(&d);
    fs::rename(&new, &d).at(&d)
}

/// A script's last build. With `output`, only if that build made the file that's there now.
pub fn last_build(script: &Path, output: Option<&Path>) -> Option<Backup> {
    let d = last_build_dir(script);
    let manifest = read_manifest(&d).ok()?;
    if output.is_some_and(|o| file_sha1(o).ok().as_deref() != manifest["build"]["output_sha1"].as_str()) {
        return None;
    }
    Some((d, manifest))
}

/// Removes a backup that turned out not to be needed, because nothing was changed.
pub fn discard(id: &str) {
    let d = backup_dir().join(id);
    if stays_inside(Path::new(id)) && d.join("manifest.json").is_file() {
        let _ = fs::remove_dir_all(d);
    }
}

pub fn add_renames(id: &str, renames: &[(PathBuf, PathBuf)]) -> Result<()> {
    let d = backup_dir().join(id);
    let mut manifest = read_manifest(&d)?;
    if let Some(all) = manifest["renames"].as_array_mut() {
        all.extend(rename_records(renames));
    }
    write_manifest(&d, &manifest)
}

fn summary(d: &Path, m: &Value) -> Value {
    let files = list(&m["files"]);
    let mut out = json!({"id": m["id"], "operation": m["operation"], "created": m["created"],
                         "files": files.iter().map(|f| f["original"].clone()).collect::<Vec<_>>(), "renames": m.get("renames").cloned().unwrap_or(json!([]))});
    if some(&m["build"]) {
        let b = &m["build"];
        out["build"] = json!({"script": b["script"], "settings": b["settings"], "output": b["output"]});
        out["copies"] = files.iter().map(|f| (text(&f["original"]).to_string(), json!(show(d.join(text(&f["backup"])))))).collect::<serde_json::Map<_, _>>().into();
    }
    out
}

/// Every backup's folder, newest first.
pub fn folders() -> Vec<PathBuf> {
    let mut all = entries(&backup_dir());
    all.retain(|d| d.join("manifest.json").is_file());
    all.sort_by_key(|d| std::cmp::Reverse(key(d)));
    all
}

/// Newest first. With `files`, only backups with any of these in them.
pub fn list_backups(limit: usize, files: &[&Path]) -> Result<Vec<Value>> {
    let wanted: Vec<String> = files.iter().map(|f| show(resolve(f)).to_lowercase()).collect();
    let mut out = Vec::new();
    for d in folders() {
        let m = read_manifest(&d)?;
        if !wanted.is_empty() && !list(&m["files"]).iter().any(|f| wanted.contains(&text(&f["original"]).to_lowercase())) {
            continue;
        }
        out.push(summary(&d, &m));
        if out.len() >= limit {
            break;
        }
    }
    Ok(out)
}

/// Earlier builds of a project, newest first, and its last build (to go back to the script the gametype was made from).
pub fn list_builds(script: &Path, output: &Path, limit: usize) -> Result<(Value, Vec<Value>)> {
    let mut builds = list_backups(limit, &[script, output])?;
    builds.retain(|b| b["operation"] == "compile" || some(&b["build"]));
    Ok((last_build(script, None).map_or(Value::Null, |(d, m)| summary(&d, &m)), builds))
}

/// What restore() did.
pub struct Restored {
    pub restored: Vec<PathBuf>,
    /// In the order they were undone.
    pub undone: Vec<Value>,
    pub before: String,
}

/// Undoes the renames recorded in a backup, then copies its files back. The current state is backed up first.
/// `output`: where a build's gametype goes, if it isn't where it was (it may have been renamed since).
pub fn restore(id: &str, output: Option<&Path>) -> Result<Restored> {
    let d = backup_dir().join(path(id));
    if !stays_inside(&path(id)) || !d.join("manifest.json").is_file() {
        bail!("No backup named '{id}'.");
    }
    let manifest = read_manifest(&d)?;
    let (build, renames) = (&manifest["build"], list(&manifest["renames"]));
    let is_source = |f: &Value| some(build) && (f["original"] == build["script"] || f["original"] == build["settings"]);
    let targets: Vec<(&Value, PathBuf)> = list(&manifest["files"]).iter()
        .map(|f| (f, output.filter(|_| !is_source(f)).map_or_else(|| path(text(&f["original"])), Path::to_path_buf))).collect();
    let now: Vec<PathBuf> = targets.iter().map(|(_, t)| t.clone()).chain(renames.iter().map(|r| path(text(&r["to"])))).collect();
    let before = backup_files(&first_chars(&format!("before_restore_of_{}", name(&d)), 80), &now)?;
    let mut undone = Vec::new();
    for r in renames.iter().rev() {
        let (from, to) = (path(text(&r["to"])), path(text(&r["from"])));
        if from.exists() && !to.exists() {
            fs::rename(&from, &to).at(&from)?;
            undone.push(r.clone());
        }
    }
    let mut restored = Vec::new();
    for (f, target) in &targets {
        if let Some(up) = target.parent() {
            fs::create_dir_all(up).at(up)?;
        }
        copy_file(&d.join(text(&f["backup"])), target)?;
        restored.push(target.clone());
    }
    if let (true, Some((_, gametype))) = (some(build), targets.iter().find(|(f, _)| !is_source(f))) {
        remember_build(&path(text(&build["script"])), build["settings"].as_str().map(path).as_deref(), gametype)?;
    }
    Ok(Restored { restored, undone, before })
}
