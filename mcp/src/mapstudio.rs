//! What the map tools need from the game's own maps: base map names, object names, ground height and pictures.
//!
//! Object names, ground height and pictures come from Halo Map Studio by Sopitive, run with no window. It reads the user's own game
//! files; nothing is bundled, and it never touches the running game.
use crate::config::{self, Kind};
use crate::geometry::Vec3;
use crate::mapfile::{Item, MapFile};
use crate::util::{At, Error, Result, TempDir, entries, env, first_chars, found, has_suffix, last_chars, name, path, run as run_program, show, stem, write_text};
use crate::{bail, mcc_strings, re};
use std::cell::{OnceCell, RefCell};
use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::io::Read;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::rc::Rc;

const EXE: &str = "hms-app.exe";

/// The game's name for each object in a base map's Forge menu.
pub type Names = BTreeMap<Item, String>;

/// Halo Map Studio's program: REACH_HALO_MAP_STUDIO (the file or its folder), else a "Halo Map Studio" folder in or next to this one.
pub fn find_exe() -> Result<PathBuf> {
    let places: Vec<PathBuf> = match env("REACH_HALO_MAP_STUDIO") {
        Some(p) => vec![path(&p)],
        None => [Some(config::root()), config::root().parent()].into_iter().flatten().map(|d| d.join("Halo Map Studio")).collect(),
    };
    for p in &places {
        if p.is_file() {
            return Ok(p.clone());
        }
        if p.join(EXE).is_file() {
            return Ok(p.join(EXE));
        }
        let version = |d: &PathBuf| re!(r"\d+").find_iter(&name(d)).filter_map(|n| n.as_str().parse().ok()).collect::<Vec<u64>>();
        if let Some(newest) = entries(p).into_iter().filter(|d| d.join(EXE).is_file()).max_by_key(version) {
            return Ok(newest.join(EXE));
        }
    }
    bail!("This needs Halo Map Studio (https://github.com/Sopitive/HaloMapStudio/releases), which wasn't found. Put it in {}, or set REACH_HALO_MAP_STUDIO to its folder.",
          show(&places[places.len() - 1]))
}

pub struct BaseMapFile {
    pub id: i32,
    pub name: String,
    pub path: PathBuf,
}

thread_local! {
    static BASE_MAPS: OnceCell<Rc<Vec<BaseMapFile>>> = const { OnceCell::new() };
    static ITEM_NAMES: RefCell<HashMap<i32, Rc<Names>>> = RefCell::default();
    static ITEM_TYPES: OnceCell<Rc<HashMap<String, u8>>> = const { OnceCell::new() };
}

/// The game's base maps.
pub fn base_maps() -> Rc<Vec<BaseMapFile>> {
    BASE_MAPS.with(|b| b.get_or_init(|| {
        let mut out: Vec<BaseMapFile> = Vec::new();
        let Some(folder) = config::mcc_install().map(|m| m.join(r"haloreach\maps")) else { return Rc::new(out) };
        for info in entries(&folder.join("info")).into_iter().filter(|p| has_suffix(p, &[".mapinfo"])) {
            let mut head = [0u8; 132];
            if fs::File::open(&info).and_then(|mut f| f.read_exact(&mut head)).is_err() || &head[48..52] != b"levl" {
                continue;
            }
            let units: Vec<u16> = head[68..].as_chunks::<2>().0.iter().map(|c| u16::from_be_bytes([c[0], c[1]])).take_while(|&u| u != 0).collect();
            let map = BaseMapFile { id: i32::from_be_bytes(head[60..64].try_into().unwrap()), name: String::from_utf16_lossy(&units), path: folder.join(stem(&info) + ".map") };
            match out.iter_mut().find(|m| m.id == map.id) {
                Some(m) => *m = map,
                None => out.push(map),
            }
        }
        Rc::new(out)
    }).clone())
}

pub fn base_map_name(id: i32) -> String {
    base_maps().iter().find(|m| m.id == id).map_or_else(|| format!("map {id}"), |m| m.name.clone())
}

/// A base map's id from its name, file name or number. None if it isn't one.
pub fn find_base_map(text: &str) -> Option<i32> {
    let want = text.trim().to_lowercase();
    base_maps().iter().find(|m| want == m.id.to_string() || want == m.name.to_lowercase() || want == stem(&m.path).to_lowercase()).map(|m| m.id)
}

fn base_map_file(id: i32) -> Option<PathBuf> {
    base_maps().iter().find(|m| m.id == id).map(|m| m.path.clone()).filter(|p| p.is_file())
}

/// Runs Halo Map Studio in a folder, and returns what it prints.
fn run(cmd: &mut Command, folder: &Path, seconds: u64) -> Result<String> {
    let done = run_program(cmd.current_dir(folder), seconds).map_err(|e| Error::from(format!("Halo Map Studio didn't start: {e}")))?;
    done.map(|d| d.out + "\n" + &d.err).ok_or_else(|| format!("Halo Map Studio took longer than {seconds} seconds.").into())
}

/// Everything in a base map's Forge menu.
pub fn item_names(map_id: i32) -> Result<Rc<Names>> {
    if let Some(known) = ITEM_NAMES.with(|n| n.borrow().get(&map_id).cloned()) {
        return Ok(known);
    }
    let Some(base) = base_map_file(map_id) else { bail!("The base map ({}) isn't installed.", base_map_name(map_id)) };
    let exe = find_exe()?;
    let text = run(Command::new(&exe).arg("--dump-palette").arg(base).arg("--variants"), exe.parent().unwrap_or(&exe), 60)?;
    let (mut names, mut palette) = (Names::new(), None);
    for line in text.lines() {
        if let Some(m) = re!(r"^\s*\[\s*(\d+)\] cat=\d+ entry=\d+ variants=(\d+)\s+(\S.*)$").captures(line) {
            palette = m[1].parse().ok();
            if let (Some(p), "1") = (palette, &m[2]) { // an item with one variant is only named here
                names.insert((p, 0), m[3].trim().to_string());
            }
        } else if let (Some(m), Some(p)) = (re!(r"^\s*v=(\d+) .*'(.+)'\s*$").captures(line), palette) {
            names.insert((p, m[1].parse().unwrap_or(0)), m[2].to_string());
        }
    }
    let mut seen = HashMap::new();
    for (key, name) in &mut names { // a few different items share a name: number the later ones
        if *seen.entry(name.clone()).or_insert(*key) != *key {
            *name = format!("{name} ({}.{})", key.0, key.1);
        }
    }
    if names.is_empty() {
        bail!("Halo Map Studio listed no objects for this map: {}", text.trim().lines().next().unwrap_or("no output"));
    }
    let names = Rc::new(names);
    ITEM_NAMES.with(|n| n.borrow_mut().insert(map_id, names.clone()));
    Ok(names)
}

/// Each item's type number, as the game itself stored them on the maps in MCC's folders. Anything else is a plain object.
pub fn item_types() -> Rc<HashMap<String, u8>> {
    if let Some(known) = ITEM_TYPES.with(|t| t.get().cloned()) {
        return known;
    }
    let mut seen: HashMap<String, Vec<(u8, usize)>> = HashMap::new();
    for folder in [config::builtin_folder(Kind::Maps), config::saved_folder(Kind::Maps)].into_iter().flatten() {
        for p in entries(&folder).into_iter().filter(|p| has_suffix(p, &[".mvar"])) {
            let Ok(m) = fs::read(&p).at(&p).and_then(|d| MapFile::load(&d)) else { continue };
            let Ok(names) = item_names(m.map_id) else { continue };
            for (_, o, item) in m.objects() {
                let Some(name) = names.get(&item) else { continue };
                let types = seen.entry(name.clone()).or_default();
                match types.iter_mut().find(|(t, _)| *t == o.kind) {
                    Some((_, n)) => *n += 1,
                    None => types.push((o.kind, 1)),
                }
            }
        }
    }
    let most = |types: Vec<(u8, usize)>| types.iter().rev().max_by_key(|(_, n)| *n).map_or(0, |(t, _)| *t);
    let types = Rc::new(seen.into_iter().map(|(name, types)| (name, most(types))).collect::<HashMap<_, _>>());
    ITEM_TYPES.with(|t| t.get_or_init(|| types).clone())
}

/// Opens Halo Map Studio's window on a map. It keeps running after this server stops.
pub fn open_map(map: &Path) -> Result<()> {
    const NEW_GROUP: u32 = 0x200;
    let exe = find_exe()?;
    // It opens the map once the base map is loaded, so it needs to be told both.
    let base = mcc_strings::base_map_id(&fs::read(map).at(map)?).and_then(base_map_file).ok_or("The base map this map is made on isn't installed.")?;
    Command::new(&exe).current_dir(exe.parent().unwrap_or(&exe)).env("HMS_MVAR", map).env("HMS_MAP", base).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null())
        .creation_flags(NEW_GROUP).spawn().map_err(|e| Error::from(format!("Halo Map Studio didn't start: {e}")))?;
    Ok(())
}

/// Runs a script on a copy of the map, with no window. Returns what it printed, and its folder.
pub fn script(map: &Path, lines: &[String], markers: bool) -> Result<(String, TempDir)> {
    let tmp = TempDir::new("reach-map-")?;
    crate::util::copy_file(map, &tmp.0.join("map.mvar"))?;
    write_text(&tmp.0.join("script.txt"), &format!("loadvariant map.mvar\nwait\n{}\n", lines.join("\n")))?;
    let mut cmd = Command::new(find_exe()?);
    if markers {
        cmd.env("HMS_SHOW_MARKERS", "1");
    }
    let log = run(cmd.args(["--script", "script.txt"]), &tmp.0, 180)?;
    if !log.contains("loaded variant") {
        bail!("Halo Map Studio couldn't open the map: {}", first_chars(log.trim(), 300));
    }
    Ok((log, tmp))
}

/// Height of the first surface under each (x, y, start height), or None where there isn't one.
pub fn ground(map: &Path, points: &[Vec3]) -> Result<Vec<Option<f64>>> {
    let mut lines = Vec::new();
    for [x, y, top] in points {
        lines.extend([format!("camera to {x} {y} {top}"), format!("camera lookat {} {y} {}", x + 0.001, top - 100.0), "echo POINT".into(), "place #0".into()]);
    }
    lines.push("echo HEIGHTS".into());
    lines.extend((0..points.len()).map(|i| format!("get 0xD8{i:06X}")));
    let (log, _) = script(map, &lines, false)?;
    let (tries, heights) = log.split_once("HEIGHTS").unwrap_or((&log, ""));
    let mut heights = re!(r"pos=\([^,]+,[^,]+,([^)]+)\)").captures_iter(heights).map(|c| c[1].trim().parse::<f64>());
    tries.split("POINT").skip(1).map(|part| if part.contains("placed ") {
        heights.next().and_then(|h| h.ok()).map(Some).ok_or_else(|| "Halo Map Studio didn't say how high the ground is.".into())
    } else {
        Ok(None)
    }).collect()
}

/// Saves a picture of the map, markers included. Returns how many objects are outside the playable space, if it says.
pub fn picture(map: &Path, output: &Path, camera: Vec3, look_at: Vec3, size: [i64; 2]) -> Result<Option<u64>> {
    let at = |[x, y, z]: Vec3| format!("{x} {y} {z}");
    let lines = [format!("camera to {}", at(camera)), format!("camera lookat {}", at(look_at)), "bspwarn list".into(), format!("screenshot picture.png {}x{}", size[0], size[1])];
    let (log, tmp) = script(map, &lines, true)?;
    let made = tmp.0.join("picture.png");
    if !made.is_file() {
        bail!("Halo Map Studio didn't make a picture: {}", last_chars(log.trim(), 300));
    }
    crate::util::copy_file(&made, output)?;
    Ok(found(re!(r"(\d+) object\(s\) outside playable space"), &log).and_then(|n| n.parse().ok()))
}
