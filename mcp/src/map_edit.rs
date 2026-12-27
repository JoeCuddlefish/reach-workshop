//! The map tools' logic: describing a map, adding, changing and removing objects, and checking it against a gametype.
//!
//! Nothing here knows about any particular gametype. What a map needs is up to the person asking, or the gametype's script.
use crate::basemap::{self, BaseMap};
use crate::geometry::{Vec3, length, sub};
use crate::mapfile::{self as mf, Extra, Item, MapFile, MapObject};
use crate::mapstudio::{self, Names};
use crate::script_fit::string_text;
use crate::util::{Error, Result, chars, keys, list, plain, round, short, some};
use crate::{bail, re};
use serde_json::{Map, Value, json};
use std::collections::{BTreeSet, HashMap};
use std::path::Path;
use std::rc::Rc;

/// Who a teleporter takes.
const USERS: [&str; 5] = ["players", "land_vehicles", "heavy_vehicles", "flying_vehicles", "projectiles"];
/// Keeps an object placed on the ground from sinking into it.
const LIFT: f64 = 0.05;
const FIELDS: [&str; 20] = ["at_start", "channel", "color", "drop_from", "item", "label", "physics", "pitch", "respawn", "roll", "sequence", "shape", "spare_clips", "symmetry", "team", "users",
                            "x", "y", "yaw", "z"];
const FILTERS: [&str; 6] = ["all", "item", "label", "sequence", "slots", "team"];
const SPAWNS: [&str; 2] = ["spawning_initial", "spawning_respawn"];
/// Players don't have to get to these.
const UNTOUCHED: [&str; 3] = ["spawning_camera", "spawning_kill", "spawning_safe"];
/// Objects in each of map_check's lists.
const LISTED: usize = 10;
/// World units per second, every second.
const GRAVITY: f64 = 4.1713;
/// Seconds a player has in a soft kill boundary.
const COUNTDOWN: f64 = 10.0;

/// The names of a map's items. Without Halo Map Studio there are none, which is only a problem if they're needed.
pub fn item_names(m: &MapFile, needed: bool) -> Result<Rc<Names>> {
    mapstudio::item_names(m.map_id).or_else(|e| if needed { Err(e) } else { Ok(Rc::default()) })
}
fn item_name(names: &Names, item: Item) -> String {
    names.get(&item).cloned().unwrap_or_else(|| format!("{}.{}", item.0, item.1))
}

/// Counts things, in the order they're first seen.
fn count<T: PartialEq>(all: impl Iterator<Item = T>) -> Vec<(T, usize)> {
    let mut out: Vec<(T, usize)> = Vec::new();
    for v in all {
        match out.iter_mut().find(|(o, _)| *o == v) {
            Some((_, n)) => *n += 1,
            None => out.push((v, 1)),
        }
    }
    out
}

// --- describing ------------------------------------------------------------------------------

fn label_of<'a>(m: &'a MapFile, o: &MapObject) -> Option<&'a String> {
    m.labels.get(o.label?)
}

pub fn describe(m: &MapFile, slot: usize, o: &MapObject, names: &Names) -> Value {
    let [x, y, z] = m.position(o).map(|v| round(v, 2));
    let [yaw, pitch, roll] = mf::angles(mf::decode_rotation(o.up_code, o.turn)).map(|v| round(v, 1) + 0.0);
    let mut out = json!({"slot": slot, "item": item_name(names, o.item().unwrap_or_default()), "x": x, "y": y, "z": z, "yaw": yaw});
    if pitch != 0.0 || roll != 0.0 {
        out["pitch"] = pitch.into();
        out["roll"] = roll.into();
    }
    if let Some(l) = o.label {
        out["label"] = m.labels.get(l).cloned().unwrap_or_else(|| format!("#{l}")).into();
    }
    out["sequence"] = o.sequence.into();
    out["team"] = o.team.map_or(json!("none"), |t| mf::TEAMS.get(t).map_or(json!(t), |n| json!(n)));
    if let Some(c) = o.color {
        out["color"] = mf::COLORS[c].into();
    }
    out["physics"] = o.physics().into();
    if o.symmetry() != "both" {
        out["symmetry"] = o.symmetry().into();
    }
    if !o.at_start() {
        out["at_start"] = false.into();
    }
    if o.respawn != 0 {
        out["respawn"] = o.respawn.into();
    }
    if o.shape != 0 {
        out["shape"] = json!({"type": mf::SHAPES[o.shape]});
        for (k, v) in o.shape_sizes() {
            out["shape"][k] = v.into();
        }
    }
    match o.extra {
        Extra::Clips(n) if n != 0 => out["spare_clips"] = n.into(),
        Extra::Teleporter { channel, users } => {
            out["channel"] = channel.into();
            out["users"] = USERS.iter().enumerate().filter(|(i, _)| users >> i & 1 == 1).map(|(_, u)| *u).collect::<Vec<_>>().into();
        }
        _ => {}
    }
    out
}

pub fn summary(m: &MapFile, names: &Names) -> Map<String, Value> {
    let objects: Vec<_> = m.objects().collect();
    let labels: Map<String, Value> = m.labels.iter().enumerate().map(|(i, name)| (name.clone(), objects.iter().filter(|(_, o, _)| o.label == Some(i)).count().into())).collect();
    let mut items = count(objects.iter().map(|(_, _, item)| item_name(names, *item)));
    items.sort_by_key(|(_, n)| std::cmp::Reverse(*n));
    let bounds: Map<String, Value> = ["x", "y", "z"].iter().enumerate().map(|(i, a)| (a.to_string(), json!([round(m.low[i] as f64, 1), round(m.high[i] as f64, 1)]))).collect();
    let out = json!({"title": m.title, "description": m.description, "base_map": mapstudio::base_map_name(m.map_id), "objects": format!("{} of {}", objects.len(), mf::SLOTS),
                     "labels": labels, "items": items.into_iter().map(|(k, n)| (k, n.into())).collect::<Map<_, _>>(), "bounds": bounds});
    let Value::Object(out) = out else { unreachable!() };
    out
}

// --- finding objects ---------------------------------------------------------------------------

/// A value as a message shows it: text in quotes.
fn quoted(v: &Value) -> String {
    match v {
        Value::String(s) => format!("'{s}'"),
        Value::Null => "None".into(),
        Value::Bool(b) => if *b { "True" } else { "False" }.into(),
        _ => v.to_string(),
    }
}

/// An item by name: exact, else the only one containing the text.
fn pick(names: &Names, text: &Value) -> Result<Item> {
    let want = plain(text).trim().to_lowercase();
    if let Some((k, _)) = names.iter().find(|(k, v)| v.to_lowercase() == want || format!("{}.{}", k.0, k.1) == want) {
        return Ok(*k);
    }
    let found: Vec<(&Item, &String)> = names.iter().filter(|(_, v)| !want.is_empty() && v.to_lowercase().contains(&want)).collect();
    match found[..] {
        [] => bail!("no item on this base map is called {}; map_items lists them", quoted(text)),
        [(k, _)] => Ok(*k),
        _ => {
            let mut some: Vec<&str> = found.iter().map(|(_, v)| v.as_str()).collect();
            some.sort_unstable();
            some.truncate(12);
            bail!("{} matches {} items ({}{}); use an exact name", quoted(text), found.len(), some.join(", "), if found.len() > 12 { ", …" } else { "" })
        }
    }
}

/// The keys an object has that it shouldn't, in order.
fn unknown<'a>(v: &'a Value, known: &[&str]) -> Vec<&'a str> {
    let mut out: Vec<&str> = keys(v).map(String::as_str).filter(|k| !known.contains(k)).collect();
    out.sort_unstable();
    out
}

/// Slots matching a filter: {slots, label, item, team, sequence} (all must match), or {all: true}.
pub fn select(m: &MapFile, filter: &Value, names: &Names) -> Result<Vec<usize>> {
    if !filter.is_object() || !some(filter) {
        bail!("say which objects: slots, label, item, team, sequence, or all");
    }
    let wrong = unknown(filter, &FILTERS);
    if !wrong.is_empty() {
        bail!("unknown filter: {} (use {})", wrong.join(", "), FILTERS.join(", "));
    }
    let slots: Option<Vec<usize>> = match filter.get("slots") {
        Some(Value::Array(a)) => {
            let there: Vec<usize> = m.objects().map(|(s, ..)| s).collect();
            let mut missing: Vec<&Value> = a.iter().filter(|s| !s.as_u64().is_some_and(|s| there.contains(&(s as usize)))).collect();
            missing.sort_by_key(|s| s.as_i64());
            if !missing.is_empty() {
                bail!("there's no object in slot {}", missing.into_iter().map(plain).collect::<Vec<_>>().join(", "));
            }
            Some(a.iter().filter_map(|s| s.as_u64().map(|s| s as usize)).collect())
        }
        Some(_) => bail!("slots must be a list of numbers"),
        None => None,
    };
    let text = |v: &Value| if v.is_null() { String::new() } else { plain(v).to_lowercase() };
    Ok(m.objects().filter(|(slot, o, _)| {
        let d = describe(m, *slot, o, names);
        slots.as_ref().is_none_or(|s| s.contains(slot))
            && ["label", "team", "sequence"].iter().all(|k| filter.get(k).is_none_or(|want| text(&d[k]) == text(want)))
            && filter.get("item").is_none_or(|want| text(&d["item"]).contains(&plain(want).to_lowercase()))
    }).map(|(slot, ..)| slot).collect())
}

// --- changing ------------------------------------------------------------------------------------

fn one_of(value: &Value, choices: &[&str], what: &str) -> Result<usize> {
    let v = plain(value).trim().to_lowercase();
    choices.iter().position(|c| *c == v).ok_or_else(|| format!("{what} can't be {}; use {}", quoted(value), choices.join(", ")).into())
}
fn whole(value: &Value, low: i64, high: i64, what: &str) -> Result<i64> {
    value.as_f64().filter(|v| v.fract() == 0.0 && (low as f64..=high as f64).contains(v)).map(|v| v as i64)
        .ok_or_else(|| format!("{what} must be a whole number from {low} to {high}, not {}", quoted(value)).into())
}
fn number(value: &Value, what: &str) -> Result<f64> {
    value.as_f64().filter(|v| v.is_finite()).ok_or_else(|| format!("{what} must be a number, not {}", quoted(value)).into())
}

fn shape(value: &Value) -> Result<(usize, Vec<u32>)> {
    if value.is_null() || value == "none" {
        return Ok((0, vec![]));
    }
    let Some(of) = value.get("type") else { bail!("shape needs a type (sphere, cylinder or box) and its sizes") };
    let kind = one_of(of, &mf::SHAPES, "shape type")?;
    let wanted = mf::SHAPE_SIZES[kind];
    if keys(value).filter(|k| *k != "type").count() != wanted.len() || wanted.iter().any(|k| value.get(k).is_none()) {
        bail!("a {} needs exactly these sizes: {}", plain(of), if wanted.is_empty() { "none".into() } else { wanted.join(", ") });
    }
    let size = |k: &&str| {
        let v = number(&value[*k], k)?;
        if !(0.0..=mf::SHAPE_MAX).contains(&v) {
            bail!("{k} must be from 0 to {}, not {}", short(mf::SHAPE_MAX), short(v));
        }
        Ok((v * 2047.0 / mf::SHAPE_MAX).round_ties_even() as u32)
    };
    Ok((kind, wanted.iter().map(size).collect::<Result<_>>()?))
}

/// Sets the given fields of an object. Position is handled by the caller.
fn apply_fields(m: &mut MapFile, o: &mut MapObject, f: &Value) -> Result<()> {
    if ["yaw", "pitch", "roll"].iter().any(|k| f.get(k).is_some()) {
        let mut to = mf::angles(mf::decode_rotation(o.up_code, o.turn));
        for (v, k) in to.iter_mut().zip(["yaw", "pitch", "roll"]) {
            if let Some(given) = f.get(k) {
                *v = number(given, k)?;
            }
        }
        (o.up_code, o.turn) = mf::encode_rotation(mf::axes(to));
    }
    if let Some(l) = f.get("label") {
        o.label = if l.is_null() || l == "" { None } else { Some(m.label_index(&plain(l))?) };
    }
    if let Some(v) = f.get("sequence") {
        o.sequence = whole(v, -100, 100, "sequence")? as i32;
    }
    if let Some(v) = f.get("team") {
        o.team = if v.is_null() || v == "none" { None } else { Some(one_of(v, &mf::TEAMS, "team")?) };
    }
    if let Some(v) = f.get("color") {
        o.color = if v.is_null() || v == "team" { None } else { Some(one_of(v, &mf::COLORS, "color")?) };
    }
    if let Some(v) = f.get("physics") {
        o.placement = o.placement & 0x3F | mf::PHYSICS_BITS[one_of(v, &mf::PHYSICS, "physics")?] << 6;
    }
    if let Some(v) = f.get("symmetry") {
        o.placement = o.placement & !0x0C | (one_of(v, &mf::SYMMETRY, "symmetry")? as u8) << 2;
    }
    if let Some(v) = f.get("at_start") {
        let on = v.as_bool().ok_or("at_start must be true or false")?;
        o.placement = o.placement & !0x10 | if on { 0 } else { 0x10 };
    }
    if let Some(v) = f.get("respawn") {
        o.respawn = whole(v, 0, 255, "respawn")? as u32;
    }
    if let Some(v) = f.get("shape") {
        (o.shape, o.sizes) = shape(v)?;
    }
    if let Some(v) = f.get("spare_clips") {
        let Extra::Clips(clips) = &mut o.extra else { bail!("only weapons have spare_clips") };
        *clips = whole(v, 0, 255, "spare_clips")? as u8;
    }
    if f.get("channel").is_some() || f.get("users").is_some() {
        let Extra::Teleporter { channel, users } = &mut o.extra else { bail!("only teleporters have a channel and users") };
        if let Some(v) = f.get("channel") {
            *channel = whole(v, 0, 25, "channel")? as u8;
        }
        if let Some(v) = f.get("users") {
            let v = v.as_array().ok_or_else(|| Error::from(format!("users must be a list of {}", USERS.join(", "))))?;
            *users = v.iter().try_fold(0, |all, u| Ok::<u8, Error>(all | 1 << one_of(u, &USERS, "users")?))?;
        }
    }
    Ok(())
}

fn check_fields(f: &Value, what: &str) -> Result<()> {
    if !f.is_object() {
        bail!("{what} must be an object with fields");
    }
    let wrong = unknown(f, &FIELDS);
    if !wrong.is_empty() {
        bail!("{what}: unknown field {} (use {})", wrong.join(", "), FIELDS.join(", "));
    }
    Ok(())
}

/// What to do to a map. `map`: its file, to find the ground on.
#[derive(Default)]
pub struct Edit<'a> {
    pub add: &'a [Value],
    pub change: &'a [Value],
    pub remove: &'a [Value],
    pub title: Option<&'a str>,
    pub description: Option<&'a str>,
}

/// An object to change or add, and where it goes. `z` is None until the ground under it is found.
struct Placed<'a> {
    what: String,
    /// None for a new one.
    slot: Option<usize>,
    object: Option<MapObject>,
    set: &'a Value,
    moves: bool,
}

static NOTHING: Value = Value::Null;

/// Changes the map in memory. Removes, then changes, then adds. Returns the objects it touched, and notes about what may need attention.
pub fn edit(m: &mut MapFile, map: &Path, e: Edit) -> Result<(Vec<Value>, Vec<String>)> {
    let mut notes = Vec::new();
    let by_name = |v: &Value| v.get("item").is_some();
    let names = item_names(m, !e.add.is_empty() || e.change.iter().any(|c| by_name(&c["where"])) || e.remove.iter().any(by_name))?;
    for (n, filter) in e.remove.iter().enumerate() {
        let slots = select(m, filter, &names)?;
        if slots.is_empty() {
            notes.push(format!("remove[{n}] matched nothing"));
        }
        slots.iter().for_each(|&s| m.slots[s] = None);
        for o in m.slots.iter_mut().flatten() {
            o.parent = o.parent.filter(|p| !slots.contains(p));
        }
    }

    let mut todo: Vec<Placed> = Vec::new();
    let mut changes = Vec::new();
    for (n, c) in e.change.iter().enumerate() {
        let what = format!("change[{n}]");
        if !unknown(c, &["where", "set", "move"]).is_empty() || c.get("where").is_none() {
            bail!("{what} needs where, and set and/or move");
        }
        let set = &c["set"];
        if some(set) {
            check_fields(set, &what)?;
        }
        if set.get("item").is_some() {
            bail!("{what}: an object can't become another item; remove it and add the new one");
        }
        let slots = select(m, &c["where"], &names)?;
        if slots.is_empty() {
            notes.push(format!("{what} matched nothing"));
        }
        changes.extend(slots.into_iter().map(|s| (what.clone(), s, set, &c["move"])));
    }
    let mut new = Vec::new();
    for (n, f) in e.add.iter().enumerate() {
        let what = format!("add[{n}]");
        check_fields(f, &what)?;
        if ["item", "x", "y"].iter().any(|k| f.get(k).is_none()) {
            bail!("{what} needs at least item, x and y");
        }
        let item = pick(&names, &f["item"])?;
        let kind = mapstudio::item_types().get(&names[&item]).copied().unwrap_or(0);
        new.push((what, MapObject::new(item, kind), f));
    }

    // Objects with no height go on whatever is below them: measured together, since each run loads the base map.
    let mut places: Vec<Vec3> = Vec::new(); // one per thing in `spots`: a slot, or a new object
    let (mut at_slot, mut drops): (HashMap<usize, usize>, Vec<(usize, f64)>) = (HashMap::new(), Vec::new());
    for (what, s, f, shift) in changes {
        if !unknown(shift, &["x", "y", "z"]).is_empty() {
            bail!("{what}: move takes x, y and z");
        }
        let i = *at_slot.entry(s).or_insert_with(|| {
            places.push(m.slots[s].as_ref().map_or([0.0; 3], |o| m.position(o)));
            places.len() - 1
        });
        for (v, k) in places[i].iter_mut().zip(["x", "y", "z"]) {
            if let Some(given) = f.get(k) {
                *v = number(given, k)?;
            }
            if let Some(by) = shift.get(k) {
                *v += number(by, k)?;
            }
        }
        if let Some(from) = f.get("drop_from") {
            drops.push((i, number(from, "drop_from")?));
        }
        let moves = some(shift) || ["x", "y", "z", "drop_from"].iter().any(|k| f.get(k).is_some());
        todo.push(Placed { what, slot: Some(s), object: None, set: f, moves });
    }
    let first_new = places.len();
    for (what, object, f) in new {
        let (z, from) = (f.get("z"), f.get("drop_from"));
        places.push([number(&f["x"], "x")?, number(&f["y"], "y")?, z.map_or(Ok(f64::NAN), |z| number(z, "z"))?]);
        if z.is_none() {
            drops.push((places.len() - 1, from.map_or(Ok(m.high[2] as f64), |d| number(d, "drop_from"))?));
        } else if from.is_some() {
            bail!("{what}: give z or drop_from, not both");
        }
        todo.push(Placed { what, slot: None, object: Some(object), set: f, moves: true });
    }
    if !drops.is_empty() {
        let from: Vec<Vec3> = drops.iter().map(|&(i, top)| [places[i][0], places[i][1], top]).collect();
        for ((i, top), z) in drops.into_iter().zip(mapstudio::ground(map, &from)?) {
            let Some(z) = z else { bail!("nothing to stand on below {}, {} from a height of {}; give z", short(places[i][0]), short(places[i][1]), short(top)) };
            places[i][2] = z + LIFT;
        }
    }

    let mut touched: Vec<usize> = Vec::new();
    let mut next_new = first_new;
    for p in todo {
        let place = p.slot.map_or_else(|| { next_new += 1; next_new - 1 }, |s| at_slot[&s]);
        let mut o = p.object.or_else(|| m.slots[p.slot?].clone()).expect("it was just found");
        let mut done = || -> Result<usize> {
            apply_fields(m, &mut o, if some(p.set) { p.set } else { &NOTHING })?;
            if p.moves {
                o.cell = m.cell_for(places[place])?;
            }
            match p.slot {
                Some(s) => {
                    m.slots[s] = Some(o.clone());
                    Ok(s)
                }
                None => m.add(o.clone()),
            }
        };
        let slot = done().map_err(|e| Error::from(match p.slot {
            Some(s) => format!("{} (slot {s}): {e}", p.what),
            None => format!("{}: {e}", p.what),
        }))?;
        touched.retain(|t| *t != slot);
        touched.push(slot);
    }

    for (what, text, limit) in [("title", e.title, 32), ("description", e.description, 127)] {
        let Some(text) = text else { continue };
        if !(1..=limit).contains(&chars(text)) {
            bail!("{what} must be 1 to {limit} characters");
        }
        *if what == "title" { &mut m.title } else { &mut m.description } = text.into();
    }
    if m.objects().next().is_none() {
        m.spent = 0;
        m.labels.clear();
        m.quotas.fill(Default::default());
    }
    let moved = m.compact();
    let touched: Vec<(usize, MapObject)> = touched.into_iter().filter_map(|s| moved[s]).map(|s| (s, m.slots[s].clone().expect("it was kept"))).collect();

    let used: BTreeSet<&String> = m.objects().filter_map(|(_, o, _)| label_of(m, o)).collect();
    for a in &used {
        let alike: Vec<&str> = used.iter().filter(|b| b.to_lowercase() == a.to_lowercase()).map(|b| b.as_str()).collect();
        if alike.len() > 1 && alike[0] == a.as_str() {
            notes.push(format!("labels that differ only in capitals: {}", alike.join(", ")));
        }
    }
    let newer: BTreeSet<String> = touched.iter().filter_map(|(_, o)| o.item()).filter(|i| i.0 as usize >= m.quotas.len()).map(|i| item_name(&names, i)).collect();
    if !newer.is_empty() {
        notes.push(format!("this map's file is from before these items existed, so they may not show up in-game: {}. Saving the map once in MCC's Forge should update it",
                           newer.into_iter().collect::<Vec<_>>().join(", ")));
    }
    Ok((touched.iter().filter(|(_, o)| o.item().is_some()).map(|(s, o)| describe(m, *s, o, &names)).collect(), notes))
}

// --- checking ----------------------------------------------------------------------------------------

/// Whether an object is one of these items: by name, or by the game's own type numbers when there are no names.
fn is_one(o: &MapObject, item: Item, names: &Names, prefixes: &[&str], kinds: &[u8]) -> bool {
    names.get(&item).map_or_else(|| kinds.contains(&o.kind), |n| prefixes.iter().any(|p| n.starts_with(p)))
}

/// Every different way a decompiled script calls set_invincibility, a player's biped first.
fn invincibility_calls(script: &str) -> Vec<String> {
    let all: BTreeSet<&str> = re!(r"[\w.\[\]]+\.set_invincibility\([^)]*\)").find_iter(script).map(|m| m.as_str()).collect();
    let mut all: Vec<String> = all.into_iter().map(str::to_string).collect();
    all.sort_by_key(|c| !c.contains(".biped."));
    all
}

/// How long a fall takes, from standing still.
fn seconds(fall: f64) -> f64 {
    round((2.0 * fall / GRAVITY).sqrt(), 1)
}

/// An object to say something about: a spawn point or not, its slot, and the object.
type Seen<'a> = (bool, usize, &'a MapObject);

/// What's outside of something: above, from where a straight fall leads back in, or beside or below.
struct Outside {
    view: Value,
    any: [bool; 2],
    /// The spawn points' longest fall.
    longest: Option<f64>,
    at_once: bool,
}

/// `find` gives None for what's inside, else how it's outside. `distance`: how far out something beside or below is.
fn outside(m: &MapFile, names: &Names, seen: &[Seen], find: impl Fn(Vec3) -> Option<basemap::Unsafe>, distance: Option<&dyn Fn(Vec3) -> f64>) -> Outside {
    let (mut above, mut beside, mut at_once) = (Vec::new(), Vec::new(), false);
    for &(spawn, s, o) in seen {
        if let Some((kills, fall)) = find(m.position(o)) {
            at_once |= kills;
            if fall.is_some() { &mut above } else { &mut beside }.push((spawn, s, o, fall));
        }
    }
    above.sort_by(|a, b| b.0.cmp(&a.0).then(b.3.partial_cmp(&a.3).unwrap()));
    let longest = above.iter().filter(|a| a.0).filter_map(|a| a.3).max_by(f64::total_cmp);
    let mut view = json!({});
    let any = [!above.is_empty(), !beside.is_empty()];
    for (side, found) in [("above", above), ("beside_or_below", beside)] {
        let spawns = found.iter().filter(|f| f.0).count();
        view[side] = json!({"spawn_points": spawns, "labeled_objects": found.len() - spawns});
        if !found.is_empty() {
            view[side]["listed"] = found.iter().take(LISTED).map(|&(_, s, o, fall)| {
                let mut row = brief(m, s, o, names);
                if let Some(fall) = fall {
                    row["fall"] = round(fall, 2).into();
                    row["seconds"] = seconds(fall).into();
                } else if let Some(d) = distance {
                    row["outside_by"] = round(d(m.position(o)), 2).into();
                }
                row
            }).collect();
        }
    }
    Outside { view, any, longest, at_once }
}

fn brief(m: &MapFile, slot: usize, o: &MapObject, names: &Names) -> Value {
    let mut row = describe(m, slot, o, names);
    row.as_object_mut().unwrap().retain(|k, _| ["slot", "item", "x", "y", "z", "label", "shape"].contains(&k.as_str()));
    row
}

/// Spawn points and labeled objects outside the base map's barrier or safe zone, and spawn points in its kill volumes.
/// `calls`: how the gametype's script calls set_invincibility, if that's known.
fn out_of_bounds(m: &MapFile, names: &Names, calls: Option<&[String]>) -> [(&'static str, Value); 3] {
    const KEYS: [&str; 3] = ["outside_barrier", "outside_safe_zone", "in_kill_volumes"];
    let maps = mapstudio::base_maps();
    let base_name = mapstudio::base_map_name(m.map_id);
    let base = maps.iter().find(|b| b.id == m.map_id).ok_or_else(|| Error::from(format!("The base map ({base_name}) isn't installed."))).and_then(|b| basemap::load(&b.path));
    let base: Rc<BaseMap> = match base {
        Ok(b) => b,
        Err(e) => return KEYS.map(|k| (k, json!({"not_checked": e.message}))),
    };
    let is_spawn = |o: &MapObject, item| is_one(o, item, names, &SPAWNS, &[mf::TYPE_SPAWN]);
    let spawns: Vec<Seen> = m.objects().filter(|(_, o, i)| is_spawn(o, *i)).map(|(s, o, _)| (true, s, o)).collect();
    let mut seen = spawns.clone();
    seen.extend(m.objects().filter(|(_, o, i)| o.label.is_some() && !is_spawn(o, *i) && !is_one(o, *i, names, &UNTOUCHED, &mf::TYPE_UNTOUCHED)).map(|(s, o, _)| (false, s, o)));
    let unless = format!("unless the script makes them invincible with biped.set_invincibility(1). {}The Invulnerable damage resistance trait doesn't protect from this.", match calls {
        None => String::new(),
        Some([]) => "This script never calls it. ".into(),
        Some(c) => format!("This script has {}. ", c[..c.len().min(3)].join(", ")),
    });

    let barrier = if base.barrier.is_empty() {
        json!({"not_checked": format!("{base_name} has no barrier.")})
    } else {
        let mut o = outside(m, names, &seen, |p| if base.inside(p) { None } else { Some((false, base.fall_inside(p))) }, Some(&|p| base.outside_by(p)));
        let mut note = Vec::new();
        if o.any[0] {
            note.push("Above the barrier (soft ceiling) is a normal place to build: players who start there fall through it, and can't get back up.");
        }
        if o.any[1] {
            note.push("Beside or below it, players inside the barrier can't get out to these, and nothing brings back a player who starts there. outside_by is from the object's own \
                       position: a wall or zone bigger than that can still reach in.");
            if !spawns.is_empty() && o.view["beside_or_below"]["spawn_points"] == spawns.len() {
                note.push("With every spawn point there, it may be on purpose, as on some of MCC's own maps.");
            }
        }
        if !note.is_empty() {
            o.view["note"] = note.join(" ").into();
        }
        o.view
    };

    let mut safe = outside(m, names, &seen, |p| base.unsafe_at(p), None);
    if safe.any[0] || safe.any[1] {
        safe.view["kills"] = if safe.at_once { "at once" } else { "after a countdown" }.into();
        let mut note = vec![format!("Outside {base_name}'s safe zone, players die {}, {unless}", if safe.at_once { "at once".into() } else { format!("after about {COUNTDOWN} seconds") })];
        match safe.longest {
            Some(_) if safe.at_once => note.push("So falling back in doesn't save the ones who start above it.".into()),
            Some(fall) => note.push(format!("The ones who start above it fall back in: at most {fall:.1} units, about {:?} seconds{}", seconds(fall),
                                            if seconds(fall) >= COUNTDOWN { ", which is too long." } else { ". That's fine, unless a floor holds them up there for too long." })),
            None => {}
        }
        if safe.any[1] {
            note.push("Nothing brings back players who are beside or below it.".into());
        }
        safe.view["note"] = note.join(" ").into();
    }

    let killed: Vec<(usize, &MapObject, (bool, f64))> = spawns.iter().filter_map(|&(_, s, o)| Some((s, o, base.killed_at(m.position(o))?))).collect();
    let mut deadly = json!({"spawn_points": killed.len()});
    if !killed.is_empty() {
        deadly["listed"] = killed.iter().take(LISTED).map(|&(s, o, (at_once, below))| {
            let mut row = brief(m, s, o, names);
            row["below_top"] = round(below, 2).into();
            row["kills"] = if at_once { "at once" } else { "after a countdown" }.into();
            row
        }).collect();
        deadly["note"] = format!("{base_name}'s own kill volumes kill players who start in them, {unless} Invincible players can go right in, such as under Forge World's water: fine for some \
                                  modes, but only the script can bring back someone who fell in. below_top is how far up the volume ends. MCC's own maps have a few spawn points up to 0.11 below, on \
                                  a shore, so that little may be harmless.").into();
    }
    [(KEYS[0], barrier), (KEYS[1], safe.view), (KEYS[2], deadly)]
}

/// How the map's labels compare with the Forge labels a gametype defines, and what's out of bounds. `source`: its decompiled script.
pub fn check(m: &MapFile, settings: &Value, source: Option<&str>) -> Result<Value> {
    let script = &settings["script"];
    let on_map = count(m.objects().filter_map(|(_, o, _)| label_of(m, o)));
    let how_many = |name: &str| on_map.iter().find(|(l, _)| *l == name).map_or(0, |(_, n)| *n);
    let (mut labels, mut problems) = (Vec::new(), Vec::new());
    for entry in list(&script["forge_labels"]) {
        let name = string_text(&script["strings"], &entry["name"]).filter(|n| !n.is_empty());
        let mut row = match &name {
            Some(n) => json!({"label": n, "objects_on_map": how_many(n)}),
            None => json!({"label": null, "note": "no name: matches by the rules below"}),
        };
        let least = &entry["map_must_have_at_least"];
        if some(least) {
            row["map_must_have_at_least"] = least.clone();
            if let Some(n) = name.as_ref().filter(|n| least.as_u64().is_some_and(|l| (how_many(n) as u64) < l)) {
                problems.push(format!("{n}: the gametype requires at least {least}, the map has {}", how_many(n)));
            }
        }
        for (flag, key) in [("requires_assigned_team", "team"), ("requires_object_type", "object_type"), ("requires_number", "number")] {
            if some(&entry[flag]) {
                row[format!("requires_{key}")] = entry[key].clone();
            }
        }
        if let Some((n, near)) = name.as_ref().and_then(|n| on_map.iter().find(|(l, _)| *l != n && l.to_lowercase() == n.to_lowercase()).map(|(l, _)| (n, l))) {
            problems.push(format!("{n}: the map has '{near}', which differs in capitals"));
        }
        labels.push(row);
    }
    let mut only: Vec<&String> = on_map.iter().map(|(l, _)| *l).filter(|l| !labels.iter().any(|r| r["label"] == **l)).collect();
    only.sort_unstable();
    let (names, calls) = (item_names(m, false)?, source.map(invincibility_calls));
    let spawns = m.objects().filter(|(.., i)| names.get(i).is_some_and(|n| SPAWNS.iter().any(|s| n.starts_with(s)))).count();
    if !names.is_empty() && spawns == 0 {
        problems.push("the map has no spawn points (spawning_initial, spawning_respawn)".into());
    }
    let mut out = json!({"map": m.title, "gametype": settings["metadata"]["title"], "problems": problems, "gametype_labels": labels, "labels_only_on_map": only, "spawn_points": spawns});
    for (k, v) in out_of_bounds(m, &names, calls.as_deref()) {
        out[k] = v;
    }
    if let Some(c) = calls {
        out["set_invincibility_calls"] = c.into();
    }
    out["note"] = "Labels are compared by name and count only. What each label does, and which sequences, teams and zones it needs, is up to the gametype's script: ask its author, or \
                   read it with rvt_decompile.".into();
    Ok(out)
}

/// A view of everything on the map from above and one side: where from, and what to look at.
pub fn camera_for(m: &MapFile) -> Result<(Vec3, Vec3)> {
    let points: Vec<Vec3> = m.objects().map(|(_, o, _)| m.position(o)).collect();
    if points.is_empty() {
        bail!("the map is empty; give camera and look_at");
    }
    let edge = |f: fn(f64, f64) -> f64| [0, 1, 2].map(|i| points.iter().map(|p| p[i]).reduce(f).unwrap());
    let (low, high) = (edge(f64::min), edge(f64::max));
    let middle = [0, 1, 2].map(|i| (low[i] + high[i]) / 2.0);
    let far = (length(sub(low, high)) * 0.75).max(8.0);
    Ok(([middle[0], middle[1] - far * 0.8, middle[2] + far * 0.6], middle))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn how_a_script_calls_set_invincibility() {
        assert_eq!(invincibility_calls("current_object.set_invincibility(1)\n for x current_player.biped.set_invincibility(1) current_object.set_invincibility(1)"),
                   ["current_player.biped.set_invincibility(1)", "current_object.set_invincibility(1)"]);
    }

    #[test]
    fn shapes() {
        assert_eq!(shape(&json!({"type": "Box", "width": 200, "length": 0, "top": 100, "bottom": 1.0})).unwrap(), (3, vec![2047, 0, 1024, 10]));
        assert_eq!(shape(&Value::Null).unwrap().0, 0);
        assert!(shape(&json!({"type": "sphere", "radius": 1, "top": 1})).is_err() && shape(&json!({"type": "sphere", "radius": 200.1})).is_err());
    }
}
