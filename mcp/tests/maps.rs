//! Tests the map reader and writer on every map in MCC's folders, and the base map reader on every base map. Needs MCC; and for some of it, Node
//! and Halo Map Studio. Everything is only read. Without MCC it says so and passes.
use reach_workshop::config::{self, Kind};
use reach_workshop::geometry::Vec3;
use reach_workshop::mapfile::{Extra, MapFile, TYPE_SPAWN, decode_rotation};
use reach_workshop::util::{entries, has_suffix, name};
use reach_workshop::{basemap, mapstudio, mcc_strings};
use serde_json::{Value, json};
use std::collections::BTreeMap;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};

/// Reads maps with Halo Map Studio's decoder: a separate implementation, so it shows whether this one is right.
const READ: &str = r#"const p=require(process.argv[1]),fs=require("fs");
for(const f of JSON.parse(fs.readFileSync(0,"utf8"))){let r;try{const v=p.parse(fs.readFileSync(f));
r={hash:v.blf.hashOk,labels:v.labels,objects:v.objects.map(o=>({what:[o.slot,o.paletteIndex,o.variantIndex,o.team,o.placement.physics,o.placement.symmetry,
o.placement.placedAtStart,o.spawnSequence,o.objectType,o.respawnTime,o.shape.raw,o.parentSlot,o.color,o.label],at:[o.x,o.y,o.z,...o.forward,...o.up],extra:o.extra}))}}
catch(e){r={error:e.message}}console.log(JSON.stringify(r))}"#;

fn other_decoder(paths: &[PathBuf]) -> Vec<Value> {
    let decoder = Path::new(env!("CARGO_MANIFEST_DIR")).join(r"..\vscode\reach-workshop\lib\vendor\hms-mvar\hms-mvar.classic.js");
    let mut node = Command::new("node").arg("-e").arg(READ).arg(decoder).stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().expect("this needs Node");
    node.stdin.take().unwrap().write_all(json!(paths).to_string().as_bytes()).unwrap();
    String::from_utf8(node.wait_with_output().unwrap().stdout).unwrap().lines().map(|l| serde_json::from_str(l).unwrap()).collect()
}

fn mvars(folder: &Path) -> Vec<PathBuf> {
    entries(folder).into_iter().filter(|p| has_suffix(p, &[".mvar"])).collect()
}

#[test]
fn every_real_map() {
    let folders = [config::builtin_folder(Kind::Maps), config::saved_folder(Kind::Maps), Some(config::downloaded_folder(Kind::Maps)),
                   config::builtin_folder(Kind::Maps).map(|m| m.with_file_name("hopper_map_variants"))];
    let paths: Vec<PathBuf> = folders.iter().flatten().flat_map(|f| mvars(f)).collect();
    if paths.is_empty() {
        return eprintln!("skipped: MCC isn't here");
    }
    let (mut same, mut objects, mut repaired, mut unreadable) = (0, 0, 0, Vec::new());
    for (p, theirs) in paths.iter().zip(other_decoder(&paths)) {
        let Ok(m) = MapFile::load(&fs::read(p).unwrap()) else {
            unreadable.push(name(p));
            continue;
        };
        repaired += m.repaired as usize;
        let (out, start) = (m.save().unwrap(), mcc_strings::layout(&m.data).unwrap().start);
        // Only the checksum may change, and only where an old String Editor save left it wrong.
        let rest = |d: &[u8]| [&d[..start + 12], &d[start + 36..]].concat();
        assert!(out == m.data || (theirs["hash"] != true && rest(&out) == rest(&m.data)), "{} doesn't save back the same", name(p));
        same += 1;

        assert_eq!(json!(m.labels), theirs["labels"], "{}", name(p));
        let all = theirs["objects"].as_array().unwrap();
        assert_eq!(m.objects().count(), all.len(), "{}", name(p));
        for ((slot, o, item), t) in m.objects().zip(all) {
            let label = o.label.map(|l| m.labels[l].clone());
            assert_eq!(json!([slot, item.0, item.1, o.team, o.physics(), o.symmetry(), o.at_start(), o.sequence, o.kind, o.respawn, o.sizes, o.parent, o.color, label]), t["what"], "{}", name(p));
            let (forward, up) = decode_rotation(o.up_code, o.turn);
            let mine: Vec<f64> = [m.position(o), forward, up].concat();
            assert!(mine.iter().zip(t["at"].as_array().unwrap()).all(|(a, b)| (a - b.as_f64().unwrap()).abs() < 1e-5), "{} slot {slot}: {mine:?} / {}", name(p), t["at"]);
            match o.extra {
                Extra::Clips(n) => assert_eq!(t["extra"]["weaponClips"], n),
                Extra::Teleporter { channel, users } => assert_eq!((&t["extra"]["teleporterChannel"], &t["extra"]["teleporterPassability"]), (&json!(channel), &json!(users))),
                _ => {}
            }
            objects += 1;
        }
    }
    println!("{same} maps save back unchanged ({repaired} read through old damage), and Halo Map Studio's decoder agrees on all {objects} objects; not readable: {unreadable:?}");
    assert!(same > 20 && unreadable.len() <= 2, "{unreadable:?}");
}

/// MCC's own maps, by the base map they're on.
fn on_base_maps() -> BTreeMap<i32, Vec<PathBuf>> {
    let mut on: BTreeMap<i32, Vec<PathBuf>> = BTreeMap::new();
    let own = config::builtin_folder(Kind::Maps).map(|m| m.with_file_name("hopper_map_variants"));
    for p in own.iter().flat_map(|f| mvars(f)) {
        if let Some(id) = mcc_strings::base_map_id(&fs::read(&p).unwrap()).filter(|id| mapstudio::base_maps().iter().any(|b| b.id == *id)) {
            on.entry(id).or_default().push(p);
        }
    }
    on
}
fn base_file(id: i32) -> PathBuf {
    mapstudio::base_maps().iter().find(|b| b.id == id).unwrap().path.clone()
}

#[test]
fn barriers_kill_volumes_and_safe_zones() {
    let on = on_base_maps();
    if on.is_empty() {
        return eprintln!("skipped: MCC isn't here");
    }
    let (mut bare, mut inside, mut outside, mut empty) = (Vec::new(), 0, Vec::new(), 0);
    for (&id, paths) in &on {
        let (base, title) = (basemap::load(&base_file(id)).unwrap(), mapstudio::base_map_name(id));
        if base.barrier.is_empty() {
            bare.push(title.clone());
        }
        for p in paths.iter().take(3) {
            let m = MapFile::load(&fs::read(p).unwrap()).unwrap();
            for spawn in m.objects().filter(|(_, o, _)| o.kind == TYPE_SPAWN).map(|(_, o, _)| m.position(o)).collect::<Vec<Vec3>>() {
                assert_eq!(base.unsafe_at(spawn), None, "every spawn point on MCC's own maps is in the safe zone: {}", name(p));
                if !base.barrier.is_empty() && title != "Forge World" { // some of its maps are above the barrier on purpose
                    if base.inside(spawn) { inside += 1 } else { outside.push(base.outside_by(spawn)) }
                }
            }
        }
        assert!(!base.kill_volumes.is_empty() && !base.safe_zones.is_empty(), "{title} has kill volumes and a safe zone");
        empty += base.kill_volumes.iter().chain(&base.safe_zones).filter(|(_, prisms)| prisms.is_empty()).count();
    }
    println!("read on {} base maps; no barrier on {bare:?}; {empty} volumes nothing can be in; {inside} spawn points inside, outside by {outside:?}", on.len());
    assert!(on.len() > 10 && bare.iter().all(|b| b == "Reflection") && empty <= 5);
    assert!(inside > 1000 && outside.len() <= 3 && outside.iter().all(|d| *d < 0.5));
}

#[test]
fn halo_map_studio_finds_as_many_triangles() {
    let on = on_base_maps();
    if on.is_empty() || mapstudio::find_exe().is_err() {
        return eprintln!("skipped: MCC or Halo Map Studio isn't here");
    }
    // Plain; with a slip surface; with gaps.
    let some: Vec<(i32, PathBuf)> = on.iter().filter(|(id, _)| ["Forge World", "Sword Base", "Solitary"].contains(&mapstudio::base_map_name(**id).as_str())).map(|(id, p)| (*id, p[0].clone())).collect();
    let checks: Vec<_> = some.into_iter().map(|(id, map)| std::thread::spawn(move || {
        let (log, _) = mapstudio::script(&map, &["softceilings get".into(), "triggers get".into()], false).unwrap();
        let theirs: usize = regex::Regex::new(r"(acceleration|soft kill)\s+(\d+) tris").unwrap().captures_iter(&log).map(|c| c[2].parse::<usize>().unwrap()).sum();
        let mine = basemap::load(&base_file(id)).unwrap().barrier.len();
        assert!(mine == theirs && mine > 0, "{}: {mine} / {theirs}", mapstudio::base_map_name(id));
    })).collect();
    assert_eq!(checks.len(), 3);
    checks.into_iter().for_each(|c| c.join().unwrap());
}
