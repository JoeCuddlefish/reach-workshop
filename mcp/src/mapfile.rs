//! Reads and writes Halo: Reach map variants (.mvar): the base map, Forge labels and every placed object.
//!
//! Works on files only. Anything not changed is written back bit for bit, so loading and saving an untouched map gives the same file
//! (tests/maps.rs checks that on every map in MCC's folders).
//!
//! The format was learned from Halo Map Studio by Sopitive (https://github.com/Sopitive/HaloMapStudio: mvar.rs and hms-mvar.js), which
//! is under the PolyForm Noncommercial License 1.0.0. Treat this file as based on that work.
//! Required Notice: Copyright (c) 2026 Sopitive - Halo Map Studio. Noncommercial use only.
use crate::bits::{EndsEarly, Reader, Writer};
use crate::mcc_strings::{self, DESCRIPTION_OFFSET, TITLE_OFFSET};
use crate::util::{Error, Result, round, short};
use crate::{bail, geometry};
use flate2::{Compress, Compression, Decompress, FlushCompress, FlushDecompress};
use geometry::{Vec3, cross, dot, unit};
use sha1::{Digest, Sha1};
use std::f64::consts::PI;

pub const SLOTS: usize = 651;
/// The data block's fixed size.
const PAYLOAD_BITS: usize = 229408;
/// Block header (12), SHA-1 (20), length (4).
const PAYLOAD_START: usize = 36;
const MAX_LABELS: usize = 255;

pub const TEAMS: [&str; 9] = ["red", "blue", "green", "orange", "purple", "gold", "brown", "pink", "neutral"];
pub const COLORS: [&str; 8] = ["red", "blue", "green", "orange", "purple", "gold", "brown", "pink"];
pub const PHYSICS: [&str; 3] = ["normal", "fixed", "phased"];
/// How each is stored.
pub const PHYSICS_BITS: [u8; 3] = [0, 1, 3];
pub const SYMMETRY: [&str; 4] = ["never", "asymmetric", "symmetric", "both"];
pub const SHAPES: [&str; 4] = ["none", "sphere", "cylinder", "box"];
pub const SHAPE_SIZES: [&[&str]; 4] = [&[], &["radius"], &["radius", "top", "bottom"], &["width", "length", "top", "bottom"]];
/// An 11-bit size covers 0 to 200 world units.
pub const SHAPE_MAX: f64 = 200.0;

/// Type numbers, as the game stores them.
pub const TYPE_WEAPON: u8 = 1;
/// Two-way, sender and receiver.
pub const TYPE_TELEPORTERS: [u8; 3] = [12, 13, 14];
pub const TYPE_SPAWN: u8 = 15;
pub const TYPE_LOCATION: u8 = 19;
/// Safe and kill boundaries, and cameras: players don't have to get to these.
pub const TYPE_UNTOUCHED: [u8; 3] = [25, 26, 27];

impl From<EndsEarly> for Error {
    fn from(_: EndsEarly) -> Self {
        "the map's data ends too early".into()
    }
}

// --- rotation: a 20-bit "up" on a cube's faces (or plain up), and a 14-bit turn around it -------

/// Codes per cube face.
const FACE: u32 = 174762;
/// Steps along a face's edge.
const SIDE: u32 = 417;
const TURN: f64 = 16384.0;
const STEP: f64 = 2.0 / (SIDE - 1) as f64;
const UP: Vec3 = [0.0, 0.0, 1.0];

fn up_from_code(code: u32) -> Vec3 {
    let (face, rest) = (code / FACE, code % FACE);
    let [u, w] = [rest / SIDE, rest % SIDE].map(|q| -1.0 + STEP * (q as f64 + 0.5));
    unit(match face {
        0 => [1.0, u, w],
        1 => [u, 1.0, w],
        2 => [u, w, 1.0],
        3 => [-1.0, u, w],
        4 => [u, -1.0, w],
        5 => [u, w, -1.0],
        _ => UP,
    })
}

fn code_from_up(up: Vec3) -> u32 {
    let axis = (1..3).fold(0, |best, i| if up[i].abs() > up[best].abs() { i } else { best });
    let mut others = (0..3).filter(|&i| i != axis).map(|i| ((up[i] / up[axis].abs() + 1.0) / STEP - 0.5).round_ties_even().clamp(0.0, (SIDE - 2) as f64) as u32);
    let (u, w) = (others.next().unwrap(), others.next().unwrap());
    (axis as u32 + if up[axis] >= 0.0 { 0 } else { 3 }) * FACE + u * SIDE + w
}

/// The zero-turn forward for an up vector, and the direction a positive turn goes.
fn frame(up: Vec3) -> (Vec3, Vec3) {
    let forward = unit(if up[0].abs() >= up[1].abs() { cross([0.0, 1.0, 0.0], up) } else { cross(up, [1.0, 0.0, 0.0]) });
    (forward, cross(up, forward))
}

/// (forward, up)
pub fn decode_rotation(up_code: Option<u32>, turn: u32) -> (Vec3, Vec3) {
    let up = up_code.map_or(UP, up_from_code);
    let angle = -PI + 2.0 * PI / TURN * (turn as f64 + 0.5);
    let (forward, side) = frame(up);
    (unit([0, 1, 2].map(|i| forward[i] * angle.cos() + side[i] * angle.sin())), up)
}

pub fn encode_rotation((forward, up): (Vec3, Vec3)) -> (Option<u32>, u32) {
    let up = unit(up);
    let code = (up[2] <= 1.0 - 1e-6).then(|| code_from_up(up));
    let (ahead, side) = frame(code.map_or(UP, up_from_code));
    let angle = dot(forward, side).atan2(dot(forward, ahead));
    (code, ((angle + PI) / (2.0 * PI / TURN) - 0.5).round_ties_even().rem_euclid(TURN) as u32)
}

/// Yaw, pitch and roll in degrees. Yaw 0 faces +X and 90 faces +Y; positive pitch looks up.
pub fn angles((forward, up): (Vec3, Vec3)) -> [f64; 3] {
    let mut left = unit(cross(UP, forward));
    if dot(left, left) < 0.5 {
        left = [0.0, 1.0, 0.0];
    }
    [forward[1].atan2(forward[0]), forward[2].clamp(-1.0, 1.0).asin(), dot(up, left).atan2(dot(up, cross(forward, left)))].map(|a| a * (180.0 / PI))
}

/// (forward, up) from yaw, pitch and roll in degrees.
pub fn axes(angles: [f64; 3]) -> (Vec3, Vec3) {
    let [y, p, r] = angles.map(|a| a * (PI / 180.0));
    let forward = [p.cos() * y.cos(), p.cos() * y.sin(), p.sin()];
    let left = [-y.sin(), y.cos(), 0.0];
    let top = cross(forward, left);
    (forward, [0, 1, 2].map(|i| top[i] * r.cos() + left[i] * r.sin()))
}

// --- objects -------------------------------------------------------------------------------

/// Where an object is in the base map's Forge menu: palette and variant.
pub type Item = (u32, u32);

/// What only some types of object have.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Extra {
    None,
    /// A weapon's spare clips.
    Clips(u8),
    Teleporter { channel: u8, users: u8 },
    Location(Option<u32>),
}

/// One placed object, as stored.
#[derive(Clone, Debug, PartialEq)]
pub struct MapObject {
    item: (Option<u32>, Option<u32>),
    /// Position, in steps from the map's corner (see MapFile::position).
    pub cell: [u32; 3],
    pub up_code: Option<u32>,
    pub turn: u32,
    flags: u32,
    /// None: inside the playable bounds.
    bsp: Option<Option<u32>>,
    /// The slot of the object it was placed relative to.
    pub parent: Option<usize>,
    pub shape: usize,
    /// How big, in steps.
    pub sizes: Vec<u32>,
    pub sequence: i32,
    pub respawn: u32,
    pub kind: u8,
    /// Position in the map's label list.
    pub label: Option<usize>,
    /// Physics, symmetry, and whether it's there at the start.
    pub placement: u8,
    pub team: Option<usize>,
    /// None: the team's.
    pub color: Option<usize>,
    pub extra: Extra,
}

impl MapObject {
    /// An object with nothing set: upright, normal physics, both symmetries, there at the start, neutral.
    pub fn new(item: Item, kind: u8) -> Self {
        let (up_code, turn) = encode_rotation(([1.0, 0.0, 0.0], UP));
        let extra = match kind {
            TYPE_WEAPON => Extra::Clips(0),
            TYPE_LOCATION => Extra::Location(None),
            k if TYPE_TELEPORTERS.contains(&k) => Extra::Teleporter { channel: 0, users: 31 },
            _ => Extra::None,
        };
        MapObject { item: (Some(item.0), Some(item.1)), cell: [0; 3], up_code, turn, flags: 1, bsp: None, parent: None, shape: 0, sizes: vec![], sequence: 0, respawn: 0, kind,
                    label: None, placement: 12, team: Some(8), color: None, extra }
    }
    /// None for the few that aren't real objects.
    pub fn item(&self) -> Option<Item> {
        self.item.0.zip(self.item.1)
    }
    pub fn physics(&self) -> &'static str {
        PHYSICS_BITS.iter().position(|&b| b == self.placement >> 6).map_or("unknown", |i| PHYSICS[i])
    }
    pub fn symmetry(&self) -> &'static str {
        SYMMETRY[(self.placement >> 2 & 3) as usize]
    }
    pub fn at_start(&self) -> bool {
        self.placement & 0x10 == 0
    }
    /// Its zone's sizes in world units, by name.
    pub fn shape_sizes(&self) -> impl Iterator<Item = (&'static str, f64)> {
        SHAPE_SIZES[self.shape].iter().zip(&self.sizes).map(|(k, &v)| (*k, round(v as f64 * SHAPE_MAX / 2047.0, 2)))
    }

    fn read(r: &mut Reader, axis_bits: [usize; 3]) -> std::result::Result<Option<Self>, EndsEarly> {
        if !r.flag()? {
            return Ok(None);
        }
        let flags = r.bits(2)?;
        let item = (r.optional(8)?, r.optional(5)?);
        let bsp = if r.flag()? { None } else { Some(r.optional(2)?) };
        let cell = [r.bits(axis_bits[0])?, r.bits(axis_bits[1])?, r.bits(axis_bits[2])?];
        let (up_code, turn, parent, shape) = (r.optional(20)?, r.bits(14)?, r.bits(10)?, r.bits(2)? as usize);
        let sizes = SHAPE_SIZES[shape].iter().map(|_| r.bits(11)).collect::<std::result::Result<_, _>>()?;
        let (sequence, respawn, kind, label) = (r.bits(8)? as u8 as i8, r.bits(8)?, r.bits(5)? as u8, r.optional(8)?);
        let (placement, team, color) = (r.bits(8)? as u8, r.bits(4)?, r.optional(3)?);
        let extra = match kind {
            TYPE_WEAPON => Extra::Clips(r.bits(8)? as u8),
            TYPE_LOCATION => Extra::Location(r.optional(8)?),
            k if TYPE_TELEPORTERS.contains(&k) => Extra::Teleporter { channel: r.bits(5)? as u8, users: r.bits(5)? as u8 },
            _ => Extra::None,
        };
        Ok(Some(MapObject { item, cell, up_code, turn, flags, bsp, parent: (parent as usize).checked_sub(1), shape, sizes, sequence: sequence.into(), respawn, kind,
                            label: label.map(|l| l as usize), placement, team: (team as usize).checked_sub(1), color: color.map(|c| c as usize), extra }))
    }

    fn write(&self, w: &mut Writer, axis_bits: [usize; 3]) {
        w.bits(2, self.flags);
        w.optional(8, self.item.0);
        w.optional(5, self.item.1);
        w.flag(self.bsp.is_none());
        if let Some(bsp) = self.bsp {
            w.optional(2, bsp);
        }
        axis_bits.iter().zip(self.cell).for_each(|(&n, v)| w.bits(n, v));
        w.optional(20, self.up_code);
        w.bits(14, self.turn);
        w.bits(10, self.parent.map_or(0, |p| p as u32 + 1));
        w.bits(2, self.shape as u32);
        self.sizes.iter().for_each(|&v| w.bits(11, v));
        w.bits(8, self.sequence as u8 as u32);
        w.bits(8, self.respawn);
        w.bits(5, self.kind as u32);
        w.optional(8, self.label.map(|l| l as u32));
        w.bits(8, self.placement as u32);
        w.bits(4, self.team.map_or(0, |t| t as u32 + 1));
        w.optional(3, self.color.map(|c| c as u32));
        match self.extra {
            Extra::None => {}
            Extra::Clips(n) => w.bits(8, n as u32),
            Extra::Location(n) => w.optional(8, n),
            Extra::Teleporter { channel, users } => {
                w.bits(5, channel as u32);
                w.bits(5, users as u32);
            }
        }
    }
}

// --- the Forge label list --------------------------------------------------------------------

fn unpack(data: &[u8]) -> Result<Vec<u8>> {
    let mut out = Vec::with_capacity(1 << 16);
    let done = Decompress::new(true).decompress_vec(data, &mut out, FlushDecompress::Finish);
    match done {
        Ok(flate2::Status::StreamEnd) => Ok(out),
        Ok(_) => bail!("the map's label list can't be read (it ends too early)"),
        Err(e) => bail!("the map's label list can't be read ({e})"),
    }
}
fn pack(text: &[u8]) -> Vec<u8> {
    let mut out = Vec::with_capacity(text.len() + 1024);
    Compress::new(Compression::best(), true).compress_vec(text, &mut out, FlushCompress::Finish).expect("it fits");
    out
}

fn read_labels(r: &mut Reader) -> Result<Vec<String>> {
    let mut offsets = Vec::new();
    for _ in 0..r.bits(9)? {
        offsets.push(if r.flag()? { Some(r.bits(12)? as usize) } else { None });
    }
    if offsets.is_empty() {
        return Ok(vec![]);
    }
    let size = r.bits(13)?;
    let packed = r.flag()?;
    let mut text = Vec::new();
    for _ in 0..if packed { r.bits(13)? } else { size } {
        text.push(r.bits(8)? as u8);
    }
    if packed {
        text = unpack(text.get(4..).unwrap_or_default())?;
    }
    Ok(offsets.into_iter().map(|o| {
        let from = o.and_then(|o| text.get(o..)).unwrap_or_default();
        String::from_utf8_lossy(from.split(|&b| b == 0).next().unwrap_or_default()).into_owned()
    }).collect())
}

fn write_labels(w: &mut Writer, labels: &[String]) -> Result<()> {
    w.bits(9, labels.len() as u32);
    if labels.is_empty() {
        return Ok(());
    }
    let (mut text, mut offsets) = (Vec::new(), Vec::new());
    for label in labels {
        offsets.push(text.len());
        text.extend_from_slice(label.as_bytes());
        text.push(0);
    }
    if offsets.last().is_some_and(|&o| o > 4095) || text.len() > 8191 {
        bail!("the map's labels are too long in total");
    }
    for o in offsets {
        w.flag(true);
        w.bits(12, o as u32);
    }
    w.bits(13, text.len() as u32);
    let packed = [&(text.len() as u32).to_be_bytes()[..], &pack(&text)].concat();
    let use_packed = text.len() >= 128 && packed.len() < text.len();
    w.flag(use_packed);
    if use_packed {
        w.bits(13, packed.len() as u32);
    }
    w.bytes(if use_packed { &packed } else { &text });
    Ok(())
}

// --- the file --------------------------------------------------------------------------------

/// Where the parts are, in bits.
#[derive(Clone, Copy, Default)]
struct Marks {
    title: usize,
    title_end: usize,
    spent: usize,
    labels: usize,
    labels_end: usize,
    objects: usize,
    end: usize,
}

/// How many of a palette's objects a map can and does have.
#[derive(Clone, Copy, Default, PartialEq, Debug)]
pub struct Quota {
    pub low: u8,
    pub high: u8,
    pub placed: u8,
}

pub struct MapFile {
    /// The file's bytes, without damage from an old String Editor save.
    pub data: Vec<u8>,
    pub title: String,
    pub description: String,
    pub map_id: i32,
    pub budget: u32,
    pub spent: u32,
    /// Corners of the space an object can be placed in.
    pub low: [f32; 3],
    pub high: [f32; 3],
    axis_bits: [usize; 3],
    pub labels: Vec<String>,
    pub slots: Vec<Option<MapObject>>,
    /// Per palette entry.
    pub quotas: Vec<Quota>,
    /// The file had that damage; what save() returns doesn't.
    pub repaired: bool,
    payload: Vec<u8>,
    marks: Marks,
    /// As they were read.
    was: (String, String, Vec<String>, Vec<usize>),
}

impl MapFile {
    pub fn load(data: &[u8]) -> Result<MapFile> {
        let unreadable = |e: Error| Error::from(format!("The map can't be read: {e}"));
        let shift = mcc_strings::end_marker_shift(data).map_err(unreadable)?.ok_or("the end-of-file marker is missing")?;
        // An old String Editor save moved the end of the file: read it as it was meant to be.
        let data = if shift != 0 { mcc_strings::repair_data(data).map_err(unreadable)? } else { data.to_vec() };
        let l = mcc_strings::layout(&data).map_err(unreadable)?;
        if !l.is_map {
            bail!("this is a gametype, not a map");
        }
        let payload = data.get(l.start + PAYLOAD_START..l.end()).unwrap_or_default().to_vec();
        if payload.len() * 8 < PAYLOAD_BITS {
            bail!("the map's data is shorter than it should be");
        }
        let mut m = MapFile { data, title: String::new(), description: String::new(), map_id: 0, budget: 0, spent: 0, low: [0.0; 3], high: [0.0; 3], axis_bits: [0; 3],
                              labels: vec![], slots: vec![], quotas: vec![], repaired: shift != 0, payload: vec![], marks: Marks::default(), was: Default::default() };
        m.read(&mut Reader::new(&payload))?;
        m.payload = payload;
        m.was = (m.title.clone(), m.description.clone(), m.labels.clone(), m.counts());
        Ok(m)
    }

    fn read(&mut self, r: &mut Reader) -> Result<()> {
        let content = r.bits(4)?;
        r.skip(32 + 4 * 64)?; // size and ids
        let (activity, mode) = (r.bits(3)?, r.bits(3)?);
        r.skip(3 + 32 + 8)?; // engine, map, category
        for _ in 0..2 { // author, editor: when, who, name, online
            r.skip(128)?;
            r.text(16, 8)?;
            r.skip(1)?;
        }
        self.marks.title = r.pos;
        self.title = r.text(128, 16)?;
        self.description = r.text(128, 16)?;
        self.marks.title_end = r.pos;
        r.skip(match content { 4 | 5 => 32, 7 => 8, _ => 0 })?;
        r.skip(if activity == 3 { 16 } else { 0 })?;
        r.skip(match mode { 1 => 52, 2 => 34, _ => 0 })?;
        let version = r.bits(8)?;
        r.skip(64)?; // checksum, palette checksum
        let quotas = r.bits(9)?;
        self.map_id = r.bits(32)? as i32;
        r.skip(2)?;
        for i in 0..3 {
            self.low[i] = f32::from_bits(r.bits(32)?);
            self.high[i] = f32::from_bits(r.bits(32)?);
        }
        self.budget = r.bits(32)?;
        self.marks.spent = r.pos;
        self.spent = r.bits(32)?;
        self.marks.labels = r.pos;
        self.labels = read_labels(r)?;
        self.marks.labels_end = r.pos;
        r.skip(if version >= 32 { 128 } else { 0 })?; // MCC's own id for the map
        self.marks.objects = r.pos;
        self.axis_bits = [0, 1, 2].map(|i| axis_bits(self.high[i] - self.low[i]));
        for _ in 0..SLOTS {
            self.slots.push(MapObject::read(r, self.axis_bits)?);
        }
        for _ in 0..quotas {
            self.quotas.push(Quota { low: r.bits(8)? as u8, high: r.bits(8)? as u8, placed: r.bits(8)? as u8 });
        }
        if r.pos > PAYLOAD_BITS {
            bail!("the map's data runs past its block");
        }
        self.marks.end = r.pos;
        Ok(())
    }

    // positions

    pub fn position(&self, o: &MapObject) -> Vec3 {
        [0, 1, 2].map(|i| {
            let step = ((self.high[i] - self.low[i]) as f64 / (1u64 << self.axis_bits[i]) as f64) as f32;
            ((0.5 + o.cell[i] as f32) * step + self.low[i]) as f64
        })
    }

    pub fn cell_for(&self, position: Vec3) -> Result<[u32; 3]> {
        let mut cell = [0; 3];
        for i in 0..3 {
            let (v, l, h, steps) = (position[i], self.low[i] as f64, self.high[i] as f64, (1u64 << self.axis_bits[i]) as f64);
            if !(l <= v && v <= h) {
                bail!("{} = {} is outside this map, which goes from {} to {}", ["x", "y", "z"][i], short(v), short(l), short(h));
            }
            cell[i] = ((v - l) / (self.high[i] - self.low[i]) as f64 * steps).trunc().clamp(0.0, steps - 1.0) as u32;
        }
        Ok(cell)
    }

    // changes

    /// Every real object, with its slot and what it is.
    pub fn objects(&self) -> impl Iterator<Item = (usize, &MapObject, Item)> {
        self.slots.iter().enumerate().filter_map(|(i, o)| o.as_ref().and_then(|o| Some((i, o, o.item()?))))
    }

    /// How many of each palette entry there are.
    fn counts(&self) -> Vec<usize> {
        let mut placed = vec![0; self.quotas.len()];
        for (_, _, (palette, _)) in self.objects() {
            if let Some(n) = placed.get_mut(palette as usize) {
                *n += 1;
            }
        }
        placed
    }

    /// The label's position in the list, adding it if it's new.
    pub fn label_index(&mut self, name: &str) -> Result<usize> {
        if let Some(i) = self.labels.iter().position(|l| l == name) {
            return Ok(i);
        }
        if name.is_empty() || name.contains('\0') {
            bail!("a label needs a name");
        }
        if self.labels.len() >= MAX_LABELS {
            bail!("the map has no room for another label");
        }
        self.labels.push(name.into());
        Ok(self.labels.len() - 1)
    }

    /// Closes gaps in the object list, as the game's own files never have any. Returns where each slot went.
    pub fn compact(&mut self) -> Vec<Option<usize>> {
        let mut next = 0;
        let moved: Vec<Option<usize>> = self.slots.iter().map(|o| o.as_ref().map(|_| { next += 1; next - 1 })).collect();
        self.slots.retain(Option::is_some);
        for o in self.slots.iter_mut().flatten() {
            o.parent = o.parent.and_then(|p| moved.get(p).copied().flatten());
        }
        self.slots.resize(SLOTS, None);
        moved
    }

    /// Puts an object in the first free slot, and returns which.
    pub fn add(&mut self, o: MapObject) -> Result<usize> {
        let slot = self.slots.iter().position(Option::is_none).ok_or_else(|| Error::from(format!("the map is full: it can hold {SLOTS} objects")))?;
        self.slots[slot] = Some(o);
        Ok(slot)
    }

    // saving

    /// The map as file bytes, read back and compared before they're returned.
    pub fn save(&self) -> Result<Vec<u8>> {
        let (src, at, mut w) = (&self.payload, self.marks, Writer::default());
        let retitled = (&self.title, &self.description) != (&self.was.0, &self.was.1);
        w.copy(src, 0, at.title);
        if retitled {
            for t in [&self.title, &self.description] {
                let units: Vec<u16> = t.encode_utf16().collect();
                units.iter().for_each(|&u| w.bits(16, u.into()));
                if units.len() < 128 {
                    w.bits(16, 0);
                }
            }
        } else {
            w.copy(src, at.title, at.title_end);
        }
        w.copy(src, at.title_end, at.spent);
        w.bits(32, self.spent);
        if self.labels == self.was.2 {
            w.copy(src, at.labels, at.labels_end);
        } else {
            write_labels(&mut w, &self.labels)?;
        }
        w.copy(src, at.labels_end, at.objects);
        for o in &self.slots {
            w.flag(o.is_some());
            if let Some(o) = o {
                o.write(&mut w, self.axis_bits);
            }
        }
        for ((q, before), n) in self.quotas.iter().zip(&self.was.3).zip(self.counts()) {
            let n8 = n.min(255) as u8;
            let q = if n == *before { *q } else { Quota { placed: n8, high: q.high.max(n8), ..*q } };
            [q.low, q.high, q.placed].iter().for_each(|&v| w.bits(8, v.into()));
        }
        if w.size > PAYLOAD_BITS {
            bail!("there's too much on the map to fit in the file");
        }
        let length = w.size.div_ceil(8);
        let rest = (PAYLOAD_BITS - at.end).min(PAYLOAD_BITS - w.size);
        w.copy(src, at.end, at.end + rest);
        w.zeros(PAYLOAD_BITS - w.size);
        w.data.extend_from_slice(&src[PAYLOAD_BITS / 8..]);

        let start = mcc_strings::layout(&self.data)?.start;
        let mut data = self.data.clone();
        let digest = Sha1::new().chain_update((length as u32).to_le_bytes()).chain_update(&w.data[..length]).finalize();
        data[start + 12..start + 32].copy_from_slice(&digest);
        data[start + 32..start + PAYLOAD_START].copy_from_slice(&(length as u32).to_be_bytes());
        data[start + PAYLOAD_START..start + PAYLOAD_START + w.data.len()].copy_from_slice(&w.data);
        if retitled {
            for (offset, t) in [(TITLE_OFFSET, &self.title), (DESCRIPTION_OFFSET, &self.description)] {
                let field = mcc_strings::header_field(&self.data, offset, t).ok_or("the title or description is too long")?;
                data[offset..offset + 256].copy_from_slice(&field);
            }
        }
        let check = MapFile::load(&data)?;
        if check.slots != self.slots || check.labels != self.labels || check.map_id != self.map_id || check.title != self.title || check.description != self.description {
            bail!("the saved map didn't read back the same, so it wasn't written (a bug in this tool)");
        }
        Ok(data)
    }
}

/// How many bits a position takes along an axis this long.
fn axis_bits(extent: f32) -> usize {
    let step = 0.00833333333f64 as f32 / 32.0 * 2.0;
    let n = ((extent as f64 / step as f64) as f32 + 0.9999f64 as f32).min(8388608.0) as i64;
    if n > 0 { (64 - (n - 1).leading_zeros() as usize).min(26) } else { 0 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rotations() {
        // The same "random" ones every time.
        let (mut seed, mut worst) = (1u64, 0.0f64);
        let mut random = |most: f64| {
            seed = seed.wrapping_mul(6364136223846793005).wrapping_add(1442695040888963407);
            ((seed >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0) * most
        };
        for _ in 0..20000 {
            let want = axes([random(180.0), random(89.0), random(180.0)]);
            let (code, turn) = encode_rotation(want);
            let got = decode_rotation(code, turn);
            for (a, b) in [(want.0, got.0), (want.1, got.1)] {
                worst = worst.max(dot(a, b).min(1.0).acos().to_degrees());
            }
        }
        assert!(worst < 0.3, "{worst} degrees off");
        let (code, turn) = encode_rotation(axes([90.0, 0.0, 0.0]));
        let a = angles(decode_rotation(code, turn));
        assert!(code.is_none() && (a[0] - 90.0).abs() < 0.05 && a[1].abs() < 0.01, "yaw 90 stays 90, upright");
    }

    #[test]
    fn labels() {
        for labels in [vec![], vec!["a".to_string(), "é ✓".into()], (0..60).map(|i| format!("a label with number {i}")).collect()] {
            let mut w = Writer::default();
            write_labels(&mut w, &labels).unwrap();
            w.zeros(64);
            assert_eq!(read_labels(&mut Reader::new(&w.data)).unwrap(), labels);
        }
        assert!(write_labels(&mut Writer::default(), &["x".repeat(9000)]).is_err());
    }
}
