//! MCC's Custom Games Browser playlist: LocalLow/MCC/LocalFiles/<profile>/PlaylistVariants.json.
//!
//! The file is read and written as a file; nothing here touches the game. MCC writes it compactly, with lists as numbered keys rather
//! than JSON arrays:
//!
//! ```text
//!     {"Version":1,"Variants[0]":{"VariantId":"<guid>","Name":"...","LibraryId":"reach","GameVariantID":"<id>",
//!      "Maps[0]":{"MapVariantID":"<id>"},"Maps[1]":{...},"Tag":0,"Mode":3}, "Variants[1]":{...}}
//! ```
//!
//! Each entry is a gametype with the maps it can be played on; a map listed twice comes up twice as often. Files are named by ID: the
//! MD5 of the file's path inside MCC (e.g. "haloreach\game_variants\Slayer.bin" for Built-in, "HaloReach\GameType\Slayer.bin" for
//! Saved), read as a little-endian GUID, as Sopitive's UniversalGametypeEditor works it out. A file whose name is itself a GUID goes by
//! that GUID. So renaming a file changes its ID, and the playlist then points at nothing: retarget() follows renames. Mode is RVT's game
//! mode number (3 matchmaking, 4 Forge).
//!
//! MCC keeps the playlist in memory and saves it over the file, so a change made while it's open is lost. While it's open, changes go
//! into a waiting file instead (one per PC, shared by every AI app and VS Code), and a small background process puts them in place once
//! MCC has closed.
use crate::config::{self, Kind};
use crate::util::{At, Error, NO_WINDOW, Result, chars, entries, first_chars, has_suffix, list, name, path, plain, random_hex, read_text, same, show, some, stem, write_text};
use crate::{backups, bail, mcc_strings, mccopen, re};
use md5::{Digest, Md5};
use serde_json::{Map, Value, json};
use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fs;
use std::io::ErrorKind;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::Duration;

const FILE_NAME: &str = "PlaylistVariants.json";
pub const MATCHMAKING: i64 = 3;
pub const FORGE: i64 = 4;
/// "Enter a name for your variant (Max 15 characters)", when MCC asks for an entry's name.
const NAME_LIMIT: usize = 15;

/// Where playlist files can be: what's there, its location's name, and MCC's path to it.
const ROOTS: [(Kind, &str, &str); 4] = [
    (Kind::Gametypes, "built_in", r"haloreach\game_variants\"),
    (Kind::Maps, "built_in", r"haloreach\map_variants\"),
    (Kind::Gametypes, "saved", r"HaloReach\GameType\"),
    (Kind::Maps, "saved", r"HaloReach\Map\"),
];

fn folder(kind: Kind, location: &str) -> Option<PathBuf> {
    if location == "built_in" { config::builtin_folder(kind) } else { config::saved_folder(kind) }
}

fn id_for_mcc_path(mcc_path: &str) -> String {
    let file = mcc_path.rsplit('\\').next().unwrap_or_default();
    let stem = file.rsplit_once('.').map_or(file, |(s, _)| s);
    if re!("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$").is_match(stem) {
        return stem.to_lowercase();
    }
    let mut b: [u8; 16] = Md5::digest(mcc_path.as_bytes()).into();
    b[..4].reverse();
    b[4..6].reverse();
    b[6..8].reverse();
    guid(&crate::util::hex(&b))
}
fn guid(hex: &str) -> String {
    [&hex[..8], &hex[8..12], &hex[12..16], &hex[16..20], &hex[20..]].join("-")
}
fn new_guid() -> String {
    let mut h = random_hex();
    h.replace_range(12..13, "4");
    h.replace_range(16..17, "8");
    guid(&h)
}

/// What a file is and its playlist ID. None for files that aren't in Built-in or Saved.
fn file_id(p: &Path) -> Option<(Kind, String)> {
    let up = p.parent()?;
    ROOTS.iter().find(|(kind, location, _)| folder(*kind, location).is_some_and(|f| same(up, &f))).map(|(kind, _, prefix)| (*kind, id_for_mcc_path(&format!("{prefix}{}", name(p)))))
}

/// Every gametype and map a playlist can use, by ID.
fn index() -> HashMap<String, Value> {
    let mut out = HashMap::new();
    for (kind, location, prefix) in ROOTS {
        let ext = if kind == Kind::Gametypes { ".bin" } else { ".mvar" };
        for f in folder(kind, location).map(|d| entries(&d)).unwrap_or_default().into_iter().filter(|f| has_suffix(f, &[ext]) && f.is_file()) {
            let title = fs::read(&f).ok().and_then(|d| mcc_strings::read_titles(&d).ok()).map(|t| t.0).filter(|t| !t.is_empty()).unwrap_or_else(|| stem(&f));
            out.insert(id_for_mcc_path(&format!("{prefix}{}", name(&f))), json!({"path": show(&f), "title": title, "location": location, "file_name": name(&f)}));
        }
    }
    out
}

/// Every profile's playlist file: of the profile MCC uses (holding Saved), and of any other that already has one.
fn playlist_files() -> Vec<PathBuf> {
    let mut out: Vec<PathBuf> = config::saved_folder(Kind::Gametypes).and_then(|s| Some(s.parent()?.parent()?.to_path_buf())).into_iter().collect();
    for d in entries(&config::locallow().join("LocalFiles")) {
        if d.join(FILE_NAME).is_file() && !out.iter().any(|o| same(o, &d)) {
            out.push(d);
        }
    }
    out.into_iter().map(|d| d.join(FILE_NAME)).collect()
}

// --- MCC's format --------------------------------------------------------------------------------

#[derive(Clone, Debug, PartialEq)]
struct Entry {
    variant_id: Value,
    name: String,
    library: String,
    gametype: String,
    maps: Vec<String>,
    tag: Value,
    mode: Value,
}

/// Items of a list MCC writes as "name[0]", "name[1]"…; a real JSON array works too.
fn numbered<'a>(obj: &'a Value, name: &str) -> Vec<&'a Value> {
    if let Some(all) = obj[name].as_array() {
        return all.iter().collect();
    }
    let mut items: Vec<(u64, &Value)> = obj.as_object().into_iter().flatten()
        .filter_map(|(k, v)| Some((k.strip_prefix(name)?.strip_prefix('[')?.strip_suffix(']')?.parse().ok()?, v))).collect();
    items.sort_by_key(|(n, _)| *n);
    items.into_iter().map(|(_, v)| v).collect()
}

fn parse(text: &str) -> Result<(Value, Vec<Entry>)> {
    let data: Value = if text.trim().is_empty() { json!({}) } else { serde_json::from_str(text)? };
    let id = |v: &Value| v.as_str().unwrap_or_default().to_lowercase();
    let entries = numbered(&data, "Variants").into_iter().filter(|v| v.is_object()).map(|v| Entry {
        variant_id: v["VariantId"].clone(),
        name: v["Name"].as_str().unwrap_or_default().into(),
        library: v["LibraryId"].as_str().filter(|l| !l.is_empty()).unwrap_or("reach").into(),
        gametype: id(&v["GameVariantID"]),
        maps: numbered(v, "Maps").into_iter().filter(|m| m.is_object()).map(|m| id(&m["MapVariantID"])).collect(),
        tag: v.get("Tag").cloned().unwrap_or(json!(0)),
        mode: v.get("Mode").cloned().unwrap_or(json!(MATCHMAKING)),
    }).collect();
    Ok((data.get("Version").cloned().unwrap_or(json!(1)), entries))
}

fn serialize(version: &Value, entries: &[Entry]) -> String {
    let mut root = Map::from_iter([("Version".to_string(), version.clone())]);
    for (i, e) in entries.iter().enumerate() {
        let id = if some(&e.variant_id) { e.variant_id.clone() } else { new_guid().into() };
        let mut v = json!({"VariantId": id, "Name": e.name, "LibraryId": e.library, "GameVariantID": e.gametype});
        for (j, m) in e.maps.iter().enumerate() {
            v[format!("Maps[{j}]")] = json!({"MapVariantID": m});
        }
        v["Tag"] = e.tag.clone();
        v["Mode"] = e.mode.clone();
        root.insert(format!("Variants[{i}]"), v);
    }
    Value::from(root).to_string()
}

// --- reading -------------------------------------------------------------------------------------

/// For IDs that match no file, where the backups' rename records say the file went (if it's there now).
fn renamed_files(ids: &HashSet<String>) -> HashMap<String, PathBuf> {
    if ids.is_empty() {
        return HashMap::new();
    }
    let mut steps = Vec::new();
    for d in backups::folders().iter().rev() { // oldest first
        let Some(m) = read_text(&d.join("manifest.json")).ok().and_then(|t| serde_json::from_str::<Value>(&t).ok()) else { continue };
        steps.extend(list(&m["renames"]).iter().map(|r| (path(&plain(&r["from"])), path(&plain(&r["to"])))));
    }
    net_renames(steps).into_iter().filter_map(|(a, b)| Some((file_id(&a)?.1, b))).filter(|(id, b)| ids.contains(id) && b.is_file() && file_id(b).is_some()).collect()
}

/// A playlist's entries with each ID as a file (or marked missing), and maps counted.
fn resolved(file: &Path, text: &str) -> Result<Value> {
    let (entries, files) = (parse(text)?.1, index());
    let lost: HashSet<String> = entries.iter().flat_map(|e| e.maps.iter().chain([&e.gametype])).filter(|i| !files.contains_key(*i)).cloned().collect();
    let moved = renamed_files(&lost);
    let mut missing = 0;
    let mut about = |id: &str, count: Option<usize>| {
        let mut r = json!({"id": id});
        if let Some(f) = files.get(id) {
            r.as_object_mut().unwrap().extend(f.as_object().unwrap().clone());
        } else {
            missing += 1;
            r["missing"] = true.into();
        }
        if let Some(n) = count {
            r["count"] = n.into();
        }
        if let Some(to) = moved.get(id) {
            r["renamed_to"] = show(to).into();
        }
        r
    };
    let mut shown = Vec::new();
    for e in &entries {
        let mut maps: Vec<(&str, usize)> = Vec::new(); // in the order they're first listed
        for m in &e.maps {
            match maps.iter_mut().find(|(id, _)| id == m) {
                Some((_, n)) => *n += 1,
                None => maps.push((m, 1)),
            }
        }
        shown.push(json!({"name": e.name, "variant_id": e.variant_id, "mode": e.mode, "tag": e.tag, "gametype": about(&e.gametype, None),
                          "maps": maps.into_iter().map(|(id, n)| about(id, Some(n))).collect::<Vec<_>>()}));
    }
    let mut out = json!({"file": show(file), "exists": true, "entries": shown});
    if missing > 0 {
        out["missing"] = missing.into();
        out["note"] = format!("Some IDs match no gametype or map in Built-in or Saved. A file's ID comes from its name, so a renamed or deleted file drops out of the playlist.{}",
                              if moved.is_empty() { "" } else { " Renamed ones (renamed_to) can be followed with mcc_fix_playlist." }).into();
    }
    Ok(out)
}

/// The playlist MCC uses now, with files resolved. A missing file that one of our renames moved says where to. `waiting` is the
/// playlist that goes in when MCC closes, if there is one.
pub fn read() -> Result<Value> {
    settle()?;
    let file = playlist_files().into_iter().next();
    let mut out = match file.as_ref().filter(|f| f.is_file()) {
        Some(f) => resolved(f, &read_text(f)?)?,
        None => json!({"file": file.as_ref().map(show), "exists": false, "entries": []}),
    };
    out["waiting_file"] = show(waiting_file()).into();
    if let (Some(w), Some(f)) = (Waiting::load(&waiting_file()), &file) {
        if let Some(text) = w.after(f)? {
            let mut waiting = resolved(f, &text)?;
            waiting["note"] = WAITING_NOTE.into();
            out["waiting"] = waiting;
        }
    }
    Ok(out)
}

/// Points the playlist at the new names of files it lost to renames.
pub fn fix() -> Result<Value> {
    settle()?;
    let nothing = json!({"fixed": [], "files": []});
    let Some(f) = playlist_files().into_iter().next() else { return Ok(nothing) };
    let text = match Waiting::load(&waiting_file()) {
        Some(w) => w.after(&f)?,
        None if f.is_file() => Some(read_text(&f)?),
        None => None,
    };
    let Some(text) = text else { return Ok(nothing) };
    let files = index();
    let ids: Vec<String> = parse(&text)?.1.into_iter().flat_map(|e| [vec![e.gametype], e.maps].concat()).filter(|i| !files.contains_key(i)).collect();
    let moved = renamed_files(&ids.iter().cloned().collect());
    if moved.is_empty() {
        return Ok(nothing);
    }
    let changes = moved.iter().filter_map(|(id, p)| Some((id.clone(), file_id(p)?.1))).collect();
    let mut fixed: Vec<Value> = Vec::new();
    for id in &ids {
        if let Some(p) = moved.get(id).filter(|_| !fixed.iter().any(|f| f["id"] == *id)) {
            fixed.push(json!({"id": id, "now": show(p)}));
        }
    }
    let done = replace_ids(&changes)?;
    Ok(json!({"fixed": fixed, "files": done.files, "waiting": done.waiting}))
}

// --- writing -------------------------------------------------------------------------------------

/// An entry's name as MCC allows it. A given one must fit; without one, it's as much of the gametype's title as fits.
fn entry_name(n: usize, given: &str, title: &str) -> Result<String> {
    if given.is_empty() {
        return Ok(first_chars(title, NAME_LIMIT).trim().to_string());
    }
    if chars(given) > NAME_LIMIT {
        bail!("Entry {n}: the name \"{given}\" has {} characters. MCC allows {NAME_LIMIT}.", chars(given));
    }
    Ok(given.to_string())
}

/// The playlist ID of a file that has to be a gametype or a map MCC can use.
fn usable(n: usize, p: &Path, kind: Kind) -> Result<String> {
    match file_id(p).filter(|(k, _)| *k == kind && p.is_file()) {
        Some((_, id)) => Ok(id),
        None => bail!("Entry {n}: {} must be a {} in Built-in or Saved (My Files). Copy it there first.", name(p), if kind == Kind::Maps { "map" } else { "gametype" }),
    }
}

/// Makes MCC's playlist these entries: [{name, gametype: path, maps: [path | {path, count}], mode?}]. Backs up the old file(s) first and
/// writes every profile's file, once MCC is closed. mode_of(path) gives a gametype's mode when it isn't given.
pub fn write(entries: &[Value], find: impl Fn(&str) -> Result<PathBuf>, mode_of: impl Fn(&Path) -> i64) -> Result<Value> {
    let mut built = Vec::new();
    for (n, e) in (1..).zip(entries) {
        let given = e["gametype"].as_str().filter(|g| !g.is_empty()).ok_or_else(|| Error::from(format!("Entry {n} needs a gametype.")))?;
        let g = find(given)?;
        let gametype = usable(n, &g, Kind::Gametypes)?;
        let mut maps = Vec::new();
        for m in list(&e["maps"]) {
            let p = path(m.as_str().or(m["path"].as_str()).unwrap_or_default());
            let id = usable(n, &p, Kind::Maps)?;
            let count = m["count"].as_i64().unwrap_or(1);
            if !(1..=99).contains(&count) {
                bail!("Entry {n}: {} count must be 1 to 99.", name(&p));
            }
            maps.extend(vec![id; count as usize]);
        }
        let named = e["name"].as_str().unwrap_or_default();
        if maps.is_empty() {
            bail!("Entry {n} ({}) needs at least one map.", if named.is_empty() { stem(&g) } else { named.into() });
        }
        let mode = if some(&e["mode"]) { e["mode"].clone() } else { mode_of(&g).into() };
        let title = mcc_strings::read_titles(&fs::read(&g).at(&g)?)?.0;
        built.push(Entry { variant_id: e["variant_id"].clone(), name: entry_name(n, named, &title)?, library: "reach".into(), gametype, maps, tag: json!(0), mode });
    }
    let files = playlist_files();
    if files.is_empty() {
        bail!("MCC's LocalFiles folder wasn't found on this PC.");
    }
    let text = serialize(&json!(1), &built);
    let texts: BTreeMap<String, String> = files.iter().map(|f| (show(f), text.clone())).collect();
    let shown: Vec<String> = files.iter().map(show).collect();
    if mccopen::is_open() {
        Waiting { texts, changes: BTreeMap::new() }.keep()?;
        return Ok(json!({"files": shown, "entries": built.len(), "backup": null, "waiting": true, "note": WAITING_NOTE}));
    }
    cancel()?; // this one replaces whatever was waiting
    let backup = put(&texts)?;
    Ok(json!({"files": shown, "entries": built.len(), "backup": backup, "waiting": false}))
}

/// Writes files, backing up the old ones first. Returns the backup's ID, or None if there were none.
fn put(texts: &BTreeMap<String, String>) -> Result<Option<String>> {
    let backup = backups::backup_existing("playlist", &texts.keys().map(|f| path(f)).collect::<Vec<_>>())?;
    for (f, text) in texts {
        write_text(Path::new(f), text)?;
    }
    Ok(backup)
}

// --- waiting for MCC to close ---------------------------------------------------------------------

pub const WAITING_NOTE: &str = "MCC is open, and it would save its own playlist over this one. It's waiting: it goes in by itself once MCC is closed. The user should \
                                close MCC completely, wait about 5 seconds, and open it again. Restarting is only enough if MCC fully closes first. Until then MCC \
                                shows its old playlist.";

fn waiting_file() -> PathBuf {
    config::notes().join("playlist-waiting.json")
}

/// The waiting file: {"texts": {playlist file: its new contents}, "changes": {old ID: new ID}}. Renames only record their ID changes, so
/// a playlist the user edits in MCC meanwhile keeps those edits.
#[derive(Default)]
struct Waiting {
    texts: BTreeMap<String, String>,
    changes: BTreeMap<String, String>,
}
impl Waiting {
    fn load(file: &Path) -> Option<Waiting> {
        let w: Value = serde_json::from_str(&read_text(file).ok()?).ok()?;
        let part = |k: &str| Some(w[k].as_object()?.iter().map(|(a, b)| (a.clone(), plain(b))).collect());
        Some(Waiting { texts: part("texts")?, changes: part("changes")? })
    }

    /// Keeps this until MCC closes (nothing in it: nothing left to wait for), and starts the process that watches for it.
    fn keep(&self) -> Result<()> {
        let f = waiting_file();
        if self.texts.is_empty() && self.changes.is_empty() {
            return forget(&f).map(|_| ());
        }
        fs::create_dir_all(config::notes()).at(&config::notes())?;
        let tmp = f.with_file_name(format!("{}.{}.tmp", name(&f), std::process::id()));
        fs::write(&tmp, json!({"texts": self.texts, "changes": self.changes}).to_string()).at(&tmp)?;
        fs::rename(&tmp, &f).at(&f)?;
        start_watcher()
    }

    /// What a playlist file will hold once this is in place; None if it stays as it is.
    fn after(&self, f: &Path) -> Result<Option<String>> {
        match self.texts.get(&show(f)) {
            Some(text) => Ok(Some(text.clone())),
            None if self.changes.is_empty() || !f.is_file() => Ok(None),
            None => swapped(&read_text(f)?, &self.changes),
        }
    }

    /// Every playlist file this is about.
    fn files(&self) -> BTreeSet<String> {
        self.texts.keys().cloned().chain(playlist_files().iter().map(show)).collect()
    }
}

/// Deletes a file. Returns whether there was one.
fn forget(f: &Path) -> Result<bool> {
    match fs::remove_file(f) {
        Err(e) if e.kind() == ErrorKind::NotFound => Ok(false),
        r => r.at(f).map(|_| true),
    }
}
/// Forgets the waiting playlist. Returns whether there was one.
pub fn cancel() -> Result<bool> {
    forget(&waiting_file())
}

/// Puts the waiting playlist in place if MCC is closed; if it's open, makes sure something is watching for that.
fn settle() -> Result<()> {
    let waiting = waiting_file();
    if !waiting.is_file() {
        return Ok(());
    }
    if mccopen::is_open() {
        return start_watcher();
    }
    let mine = waiting.with_file_name(format!("playlist-applying.{}.json", std::process::id()));
    match fs::rename(&waiting, &mine) { // only one process gets it
        Err(e) if e.kind() == ErrorKind::NotFound => return Ok(()),
        r => r.at(&waiting)?,
    }
    let apply = || -> Result<()> {
        let Some(w) = Waiting::load(&mine) else { return Ok(()) };
        let mut texts = BTreeMap::new();
        for f in w.files() {
            if let Some(text) = w.after(Path::new(&f))? {
                texts.insert(f, text);
            }
        }
        if texts.is_empty() { Ok(()) } else { put(&texts).map(|_| ()) }
    };
    if let Err(e) = apply() {
        if !waiting.exists() {
            fs::rename(&mine, &waiting).at(&mine)?; // try again later
        }
        return Err(e);
    }
    forget(&mine).map(|_| ())
}

pub const WATCH: &str = "watch-playlist";

/// Starts watch() in a program that outlives this server: the AI app may be closed before MCC is.
fn start_watcher() -> Result<()> {
    const NEW_GROUP: u32 = 0x200;
    const LEAVE_JOB: u32 = 0x0100_0000;
    let start = |flags| Command::new(std::env::current_exe()?).arg(WATCH).current_dir(std::env::temp_dir()).stdin(Stdio::null()).stdout(Stdio::null())
        .stderr(Stdio::null()).creation_flags(NO_WINDOW | NEW_GROUP | flags).spawn();
    start(LEAVE_JOB).or_else(|_| start(0)).map(|_| ()).map_err(|e| format!("Couldn't start waiting for MCC to close: {e}").into()) // some apps don't let their programs leave their job
}

/// Waits for MCC to close, then puts the waiting playlist in place. Only one runs at a time.
pub fn watch() -> Result<()> {
    let _ = fs::create_dir_all(config::notes());
    let lock = config::notes().join("playlist-watcher.lock");
    let lock = fs::OpenOptions::new().create(true).read(true).append(true).open(&lock).at(&lock)?;
    if lock.try_lock().is_err() {
        return Ok(()); // one is already watching
    }
    let mut failures = 0;
    while waiting_file().is_file() && failures < 30 {
        if !mccopen::is_open() {
            std::thread::sleep(Duration::from_secs(2));
            if settle().is_err() {
                failures += 1;
            }
        }
        std::thread::sleep(Duration::from_secs(1));
    }
    Ok(())
}

// --- following renames ----------------------------------------------------------------------------

/// Collapses renames done one after another (a->tmp, tmp->b) into where each file started and ended (a->b).
pub fn net_renames(steps: Vec<(PathBuf, PathBuf)>) -> Vec<(PathBuf, PathBuf)> {
    let mut net: Vec<(PathBuf, PathBuf)> = Vec::new();
    for (a, b) in steps {
        match net.iter_mut().find(|(_, now)| *now == a) {
            Some((_, now)) => *now = b,
            None => match net.iter_mut().find(|(start, _)| *start == a) {
                Some((_, now)) => *now = b,
                None => net.push((a, b)),
            },
        }
    }
    net.retain(|(a, b)| a != b);
    net
}

/// Which playlist files changed, and whether that waits for MCC to close.
#[derive(Default)]
pub struct Changed {
    pub files: Vec<String>,
    pub waiting: bool,
}

/// After files were renamed (all at once: swaps are fine), points MCC's playlist at the new names.
pub fn retarget(renames: &[(PathBuf, PathBuf)]) -> Result<Changed> {
    replace_ids(&renames.iter().filter_map(|(a, b)| Some((file_id(a)?.1, file_id(b)?.1))).collect())
}

/// Swaps IDs in every profile's playlist, all at once. The files are backed up first.
fn replace_ids(changes: &BTreeMap<String, String>) -> Result<Changed> {
    if changes.is_empty() {
        return Ok(Changed::default());
    }
    settle()?;
    if mccopen::is_open() {
        return replace_ids_later(changes);
    }
    let mut texts = BTreeMap::new();
    for f in playlist_files().into_iter().filter(|f| f.is_file()) {
        if let Ok(Some(text)) = read_text(&f).and_then(|t| swapped(&t, changes)) {
            texts.insert(show(f), text);
        }
    }
    if !texts.is_empty() {
        put(&texts)?;
    }
    Ok(Changed { files: texts.into_keys().collect(), waiting: false })
}

/// A playlist's text with its IDs swapped, or None if it has none of them.
fn swapped(text: &str, changes: &BTreeMap<String, String>) -> Result<Option<String>> {
    let (version, mut entries) = parse(text)?;
    let mut hit = false;
    for id in entries.iter_mut().flat_map(|e| e.maps.iter_mut().chain([&mut e.gametype])) {
        if let Some(new) = changes.get(id).filter(|new| *new != id) {
            *id = new.clone();
            hit = true;
        }
    }
    Ok(hit.then(|| serialize(&version, &entries)))
}

fn replace_ids_later(changes: &BTreeMap<String, String>) -> Result<Changed> {
    let mut w = Waiting::load(&waiting_file()).unwrap_or_default();
    let mut hit = Vec::new();
    for f in w.files() {
        let p = Path::new(&f);
        let now = w.after(p).and_then(|t| t.map_or_else(|| read_text(p), Ok));
        let Ok(Some(new)) = now.and_then(|t| swapped(&t, changes)) else { continue };
        if let Some(text) = w.texts.get_mut(&f) {
            *text = new;
        }
        hit.push(f);
    }
    if hit.is_empty() {
        return Ok(Changed::default());
    }
    let mut both: BTreeMap<String, String> = w.changes.iter().map(|(a, b)| (a.clone(), changes.get(b).unwrap_or(b).clone())).collect(); // the earlier changes, then these
    both.extend(changes.iter().filter(|(a, _)| !w.changes.contains_key(*a)).map(|(a, b)| (a.clone(), b.clone())));
    both.retain(|a, b| a != b);
    w.changes = both;
    w.keep()?;
    Ok(Changed { files: hit, waiting: waiting_file().is_file() })
}

/// After a backup was put back while MCC is open: its playlist files wait too. Returns whether any do.
pub fn restored(files: &[PathBuf]) -> Result<bool> {
    let mut texts = BTreeMap::new();
    for f in files.iter().filter(|f| name(f) == FILE_NAME) {
        texts.insert(show(f), read_text(f)?);
    }
    if texts.is_empty() {
        return Ok(false);
    }
    if !mccopen::is_open() {
        cancel()?;
        return Ok(false);
    }
    let mut w = Waiting::load(&waiting_file()).unwrap_or_default();
    w.texts.extend(texts);
    w.keep()?;
    Ok(true)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids() {
        assert_eq!(id_for_mcc_path(r"HaloReach\GameType\0A1B2C3D-0000-1111-2222-333344445555.bin"), "0a1b2c3d-0000-1111-2222-333344445555");
        assert_eq!(id_for_mcc_path(r"haloreach\game_variants\Slayer.bin").len(), 36);
        assert!(re!("^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-8[0-9a-f]{3}-[0-9a-f]{12}$").is_match(&new_guid()));
    }

    #[test]
    fn mcc_format_goes_in_and_out() {
        let text = r#"{"Version":2,"Variants[0]":{"VariantId":"v","Name":"É","LibraryId":"reach","GameVariantID":"g","Maps[0]":{"MapVariantID":"a"},"Maps[1]":{"MapVariantID":"b"},"Tag":5,"Mode":4}}"#;
        let (version, entries) = parse(text).unwrap();
        assert_eq!(serialize(&version, &entries), text);
        let change = |a: &str, b: &str| BTreeMap::from([(a.to_string(), b.to_string())]);
        assert_eq!(swapped(text, &change("b", "c")).unwrap().unwrap(), text.replace("\"b\"", "\"c\""));
        assert_eq!(swapped(text, &change("x", "y")).unwrap(), None);
        let many: Map<String, Value> = (0..12).rev().map(|i| (format!("Variants[{i}]"), json!({"Name": i.to_string()}))).collect();
        assert_eq!(parse(&Value::from(many).to_string()).unwrap().1.iter().map(|e| e.name.as_str()).collect::<Vec<_>>()[9..], ["9", "10", "11"]);
    }

    #[test]
    fn renames_in_steps() {
        let p = |s: &str| PathBuf::from(s);
        let steps = [("a", "t1"), ("b", "t2"), ("t1", "b"), ("t2", "a"), ("c", "d"), ("d", "c")].map(|(a, b)| (p(a), p(b))).to_vec();
        assert_eq!(net_renames(steps), [(p("a"), p("b")), (p("b"), p("a"))]);
    }
}
