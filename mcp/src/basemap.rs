//! Reads a base map's barrier (soft ceiling), kill volumes and safe zones from the game's own .map file.
//!
//! Files only, and nothing is written. It follows the file's own pointers to the few tags it needs, so it reads a few hundred KB of a
//! file that can be over 300 MB. The names of the fields are in the Halo: Reach Editing Kit's tag definitions.
use crate::bail;
use crate::geometry::{Vec3, cross, dot, length, sub};
use crate::util::{Error, Result, show};
use std::cell::RefCell;
use std::collections::{HashMap, HashSet};
use std::f64::consts::PI;
use std::fs::File;
use std::io::{Read, Seek, SeekFrom};
use std::path::{Path, PathBuf};
use std::rc::Rc;

/// A soft ceiling that players slide off, not one that holds them in.
const SLIP_SURFACE: u16 = 2;
/// A trigger volume with corners of its own; the others are boxes.
const SECTOR: u16 = 1;
/// A kill volume's or safe zone's flag: "don't kill immediately".
const DELAYED: u16 = 1;

fn u16_at(d: &[u8], at: usize) -> u16 {
    u16::from_le_bytes(d[at..at + 2].try_into().unwrap())
}
fn u32_at(d: &[u8], at: usize) -> u32 {
    u32::from_le_bytes(d[at..at + 4].try_into().unwrap())
}
fn u64_at(d: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(d[at..at + 8].try_into().unwrap())
}
fn floats<const N: usize>(d: &[u8], at: usize) -> [f64; N] {
    std::array::from_fn(|i| f32::from_bits(u32_at(d, at + i * 4)) as f64)
}
fn point(v: &[f64]) -> Vec3 {
    [v[0], v[1], v[2]]
}

/// The part of a .map file that holds its tags. Addresses are the game's; they start at `base`.
struct Tags {
    file: File,
    base: u64,
    size: u64,
    start: u64,
    /// Every tag's group and address.
    tags: Vec<([u8; 4], u64)>,
}

impl Tags {
    fn open(p: &Path) -> Result<Tags> {
        let mut file = File::open(p)?;
        let mut head = [0u8; 0x500];
        if file.read_exact(&mut head).is_err() || &head[..4] != b"daeh" {
            bail!("it isn't a Halo: Reach map");
        }
        let start = u32_at(&head, 0x4D4).wrapping_add(u32_at(&head, 0x4EC)).into();
        let mut t = Tags { file, base: u64_at(&head, 0x2E0), size: u32_at(&head, 0x4F0).into(), start, tags: vec![] };
        let index = t.read(u64_at(&head, 0x2E8), 32)?;
        if &index[4..8] != b"343i" {
            bail!("its list of tags isn't where it should be");
        }
        let groups: Vec<[u8; 4]> = t.read(u64_at(&index, 8), 16 * u32_at(&index, 0) as usize)?.as_chunks::<16>().0.iter().map(|g| [g[3], g[2], g[1], g[0]]).collect();
        t.tags = t.read(u64_at(&index, 24), 8 * u32_at(&index, 16) as usize)?.as_chunks::<8>().0.iter()
            .filter_map(|e| Some((*groups.get(u16_at(e, 0) as usize)?, address(Some(u32_at(e, 4)).filter(|&p| p != 0)?)))).collect();
        Ok(t)
    }

    fn read(&mut self, at: u64, size: usize) -> Result<Vec<u8>> {
        if at < self.base || at + size as u64 > self.base + self.size {
            bail!("it points outside its own tags");
        }
        let mut out = vec![0; size];
        self.file.seek(SeekFrom::Start(self.start + at - self.base))?;
        self.file.read_exact(&mut out)?;
        Ok(out)
    }

    /// Where each tag of a group starts.
    fn find(&self, group: &[u8; 4]) -> Vec<u64> {
        self.tags.iter().filter(|(g, _)| g == group).map(|(_, a)| *a).collect()
    }

    /// The entries, each `size` bytes, of the list that a tag's data has at an offset.
    fn block(&mut self, data: &[u8], offset: usize, size: usize) -> Result<Vec<Vec<u8>>> {
        let count = u32_at(data, offset) as usize;
        if count == 0 {
            return Ok(vec![]);
        }
        Ok(self.read(address(u32_at(data, offset + 4)), count * size)?.chunks_exact(size).map(<[u8]>::to_vec).collect())
    }
}

/// 64-bit addresses are stored in 32 bits.
fn address(pointer: u32) -> u64 {
    pointer as u64 * 4 + 0x5000_0000
}

pub type Triangle = [Vec3; 3];
/// Planes (a direction and a distance) with the inside behind all of them, and the top one first.
pub type Prism = Vec<(Vec3, f64)>;
/// A kill volume or safe zone: whether it kills at once, and its shape.
pub type Volume = (bool, Vec<Prism>);

/// Being outside a safe zone is what kills.
pub struct BaseMap {
    pub barrier: Vec<Triangle>,
    pub kill_volumes: Vec<Volume>,
    pub safe_zones: Vec<Volume>,
    /// The barrier's corners once each, and each triangle by the numbers of its corners.
    corners: Vec<Vec3>,
    faces: Vec<[usize; 3]>,
    limits: [(f64, f64); 3],
    gaps: bool,
}

/// How bad a place is: whether it kills at once, and how far straight down to safety (None: there's none below).
pub type Unsafe = (bool, Option<f64>);

impl BaseMap {
    pub fn new(barrier: Vec<Triangle>, kill_volumes: Vec<Volume>, safe_zones: Vec<Volume>) -> Self {
        let (mut number, mut corners) = (HashMap::new(), Vec::new());
        let faces: Vec<[usize; 3]> = barrier.iter().map(|t| t.map(|c| *number.entry(c.map(|v| (v + 0.0).to_bits())).or_insert_with(|| {
            corners.push(c);
            corners.len() - 1
        }))).collect();
        let limits = [0, 1, 2].map(|i| corners.iter().fold((f64::INFINITY, f64::NEG_INFINITY), |(low, high), c: &Vec3| (low.min(c[i]), high.max(c[i]))));
        let edges: HashSet<(usize, usize)> = faces.iter().flat_map(|&[a, b, c]| [(a, b), (b, c), (c, a)]).collect();
        let gaps = edges.iter().any(|&(a, b)| !edges.contains(&(b, a)));
        BaseMap { barrier, kill_volumes, safe_zones, corners, faces, limits, gaps }
    }

    /// The distance from a point that's outside to the barrier.
    pub fn outside_by(&self, p: Vec3) -> f64 {
        self.barrier.iter().map(|t| distance(p, t)).fold(f64::INFINITY, f64::min)
    }

    /// Whether a point is inside the barrier. Adds up how much of the view from it each triangle takes up: all of it from inside, none
    /// from outside. That still works on the few barriers with gaps; counting what a line crosses doesn't.
    pub fn inside(&self, p: Vec3) -> bool {
        if (0..3).any(|i| !(self.limits[i].0 <= p[i] && p[i] <= self.limits[i].1)) {
            return false;
        }
        let view: Vec<(Vec3, f64)> = self.corners.iter().map(|&c| (sub(c, p), length(sub(c, p)))).collect();
        let total: f64 = self.faces.iter().map(|&[i, j, k]| {
            let ((a, la), (b, lb), (c, lc)) = (view[i], view[j], view[k]);
            dot(a, cross(b, c)).atan2(la * lb * lc + dot(a, b) * lc + dot(b, c) * la + dot(c, a) * lb)
        }).sum();
        total.abs() > PI // 2 pi is everything
    }

    /// How far straight down from a point that's outside to where it's inside the barrier. None if it never is.
    pub fn fall_inside(&self, p: Vec3) -> Option<f64> {
        let [x, y, z] = p;
        let mut heights = Vec::new(); // just over and just under each triangle below the point
        for [a, b, c] in &self.barrier {
            let within = |i: usize| a[i].min(b[i]).min(c[i]) <= p[i] && p[i] <= a[i].max(b[i]).max(c[i]);
            let area = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
            if !within(0) || !within(1) || area.abs() < 1e-9 {
                continue;
            }
            let u = ((b[0] - x) * (c[1] - y) - (b[1] - y) * (c[0] - x)) / area;
            let v = ((c[0] - x) * (a[1] - y) - (c[1] - y) * (a[0] - x)) / area;
            let height = u * a[2] + v * b[2] + (1.0 - u - v) * c[2];
            if u >= 0.0 && v >= 0.0 && u + v <= 1.0 && height < z {
                heights.extend([height + 0.01, height - 0.01]);
            }
        }
        if self.gaps { // there may be no triangle to go through
            let (low, high) = self.limits[2];
            heights.extend((1..20).map(|i| low + (high - low) * i as f64 / 20.0).filter(|&h| h < z));
        }
        heights.sort_by(|a, b| b.total_cmp(a));
        let mut outside = z;
        for mut height in heights {
            if self.inside([x, y, height]) {
                while outside - height > 0.05 { // it went in through a gap, somewhere between these two
                    let middle = (outside + height) / 2.0;
                    if self.inside([x, y, middle]) { height = middle } else { outside = middle }
                }
                return Some((z - height).max(0.0));
            }
            outside = height;
        }
        None
    }

    /// How a point outside the safe zones is unsafe, or None if it's fine.
    pub fn unsafe_at(&self, p: Vec3) -> Option<Unsafe> {
        let mut out: Vec<Unsafe> = Vec::new();
        for kind in [true, false] {
            let prisms: Vec<&Prism> = self.safe_zones.iter().filter(|(at_once, _)| *at_once == kind).flat_map(|(_, z)| z).collect();
            if !prisms.is_empty() && !prisms.iter().any(|z| within(z, p)) {
                out.push((kind, prisms.iter().filter_map(|z| drop_to(z, p)).min_by(f64::total_cmp)));
            }
        }
        let falls: Option<Vec<f64>> = out.iter().map(|(_, fall)| *fall).collect();
        Some((out.first()?.0, falls.and_then(|f| f.into_iter().max_by(f64::total_cmp))))
    }

    /// (kills at once, how far below the top) for a point in a kill volume. The deadliest one, if there are more.
    pub fn killed_at(&self, p: Vec3) -> Option<(bool, f64)> {
        self.kill_volumes.iter().flat_map(|(at_once, prisms)| prisms.iter().filter(|z| within(z, p)).map(|z| (*at_once, z[0].1 - dot(z[0].0, p))))
            .max_by(|a, b| a.0.cmp(&b.0).then(a.1.total_cmp(&b.1)))
    }
}

fn within(prism: &Prism, p: Vec3) -> bool {
    prism.iter().all(|&(plane, d)| dot(plane, p) <= d)
}

/// How far straight down from a point to a prism, or None if it isn't below.
fn drop_to(prism: &Prism, p: Vec3) -> Option<f64> {
    let (mut first, mut last) = (0.0f64, f64::INFINITY);
    for &(plane, d) in prism {
        let (beyond, up) = (dot(plane, p) - d, plane[2]);
        if up > 1e-6 {
            first = first.max(beyond / up);
        } else if up < -1e-6 {
            last = last.min(beyond / up);
        } else if beyond > 0.0 {
            return None;
        }
    }
    (first <= last).then_some(first)
}

/// From a point to a triangle.
fn distance(p: Vec3, &[a, b, c]: &Triangle) -> f64 {
    let normal = cross(sub(b, a), sub(c, a));
    let (mut best, mut over) = (f64::INFINITY, true);
    for (start, end) in [(a, b), (b, c), (c, a)] {
        let (edge, way) = (sub(end, start), sub(p, start));
        over = over && dot(cross(edge, way), normal) >= 0.0;
        let size = dot(edge, edge);
        let t = (dot(way, edge) / if size == 0.0 { 1.0 } else { size }).clamp(0.0, 1.0);
        best = best.min(length(sub(way, edge.map(|v| v * t))));
    }
    if over && normal != [0.0; 3] { best.min(dot(sub(p, a), normal).abs() / length(normal)) } else { best }
}

fn read_barrier(tags: &mut Tags) -> Result<Vec<Triangle>> {
    let mut out = Vec::new();
    for at in tags.find(b"sddt") {
        let tag = tags.read(at, 0x4C)?;
        for ceiling in tags.block(&tag, 0x40, 20)? {
            if u16_at(&ceiling, 4) == SLIP_SURFACE {
                continue;
            }
            for entry in tags.block(&ceiling, 8, 68)? {
                let v: [f64; 17] = floats(&entry, 0);
                let corners = [point(&v[8..]), point(&v[11..]), point(&v[14..])];
                #[allow(clippy::neg_cmp_op_on_partial_ord)] // what isn't a number isn't on the plane either
                if corners.iter().any(|&c| !((dot(point(&v), c) - v[3]).abs() < 0.1)) { // its plane goes through its corners
                    bail!("its soft ceiling isn't stored the way it should be");
                }
                out.push(corners);
            }
        }
    }
    Ok(out)
}

/// The kill volumes or safe zones: a list at `offset` in the scenario, of trigger volumes and flags.
fn read_volumes(tags: &mut Tags, offset: usize, named_back: bool) -> Result<Vec<Volume>> {
    let at = *tags.find(b"scnr").first().ok_or("it has no scenario")?;
    let scenario = tags.read(at, 0x4E0)?;
    let volumes = tags.block(&scenario, 0x280, 124)?;
    let mut out = Vec::new();
    for (i, entry) in tags.block(&scenario, offset, 4)?.iter().enumerate() {
        let volume = usize::try_from(u16_at(entry, 0) as i16).ok().and_then(|n| volumes.get(n)).filter(|v| u16_at(v, 120) as i16 == if named_back { i as i16 } else { -1 });
        let Some(volume) = volume else { bail!("its kill volumes or safe zones aren't stored the way they should be") };
        let prisms = if u16_at(volume, 12) == SECTOR { // five of Bungie's own have no prisms: nothing is ever in them
            tags.block(volume, 80, 112)?.iter().map(|t| floats::<20>(t, 0).as_chunks::<4>().0.iter().map(|p| (point(p), p[3])).collect()).collect()
        } else {
            let v: [f64; 12] = floats(volume, 16);
            let (forward, up, corner) = (point(&v), point(&v[3..]), point(&v[6..]));
            vec![[(up, v[11]), (forward, v[9]), (cross(up, forward), v[10])].into_iter().flat_map(|(axis, size)| {
                let start = dot(axis, corner);
                [(axis, start + size), (axis.map(|a| -a), -start)]
            }).collect()]
        };
        out.push((u16_at(entry, 2) & DELAYED == 0, prisms));
    }
    Ok(out)
}

thread_local!(static LOADED: RefCell<HashMap<PathBuf, Rc<BaseMap>>> = RefCell::default());

pub fn load(p: &Path) -> Result<Rc<BaseMap>> {
    if let Some(known) = LOADED.with(|l| l.borrow().get(p).cloned()) {
        return Ok(known);
    }
    let read = || -> Result<BaseMap> {
        let mut tags = Tags::open(p)?;
        Ok(BaseMap::new(read_barrier(&mut tags)?, read_volumes(&mut tags, 0x4C8, true)?, read_volumes(&mut tags, 0x4D4, false)?))
    };
    let base = Rc::new(read().map_err(|e| Error::from(format!("Couldn't read the barrier, kill volumes and safe zones from {}: {e}", show(p))))?);
    LOADED.with(|l| l.borrow_mut().insert(p.to_path_buf(), base.clone()));
    Ok(base)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn cube() -> BaseMap {
        let at = |i: usize| [(i >> 2 & 1) as f64 * 10.0, (i >> 1 & 1) as f64 * 10.0, (i & 1) as f64 * 10.0];
        let sides = [[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]];
        let safe = vec![([0.0, 0.0, 1.0], 10.0), ([0.0, 0.0, -1.0], 0.0), ([1.0, 0.0, 0.0], 10.0), ([-1.0, 0.0, 0.0], 0.0), ([0.0, 1.0, 0.0], 10.0), ([0.0, -1.0, 0.0], 0.0)];
        BaseMap::new(sides.iter().flat_map(|&[a, b, c, d]| [[at(a), at(b), at(c)], [at(a), at(c), at(d)]]).collect(), vec![(true, vec![safe.clone()])], vec![(false, vec![safe])])
    }

    #[test]
    fn inside_and_outside() {
        let c = cube();
        assert!(!c.gaps && c.inside([5.0, 5.0, 5.0]) && c.inside([0.01, 9.9, 5.0]) && !c.inside([5.0, 5.0, 10.1]) && !c.inside([50.0, 5.0, 5.0]));
        for (p, want) in [([5.0, 5.0, 12.0], 2.0), ([13.0, 14.0, 5.0], 5.0), ([-1.0, -2.0, -2.0], 3.0)] {
            assert!((c.outside_by(p) - want).abs() < 1e-9, "a face, an edge and a corner");
        }
    }

    #[test]
    fn falling() {
        let c = cube();
        assert!((c.fall_inside([5.0, 5.0, 12.0]).unwrap() - 2.0).abs() < 0.02);
        assert_eq!((c.fall_inside([13.0, 5.0, 12.0]), c.fall_inside([5.0, 5.0, -3.0])), (None, None), "not from beside or below");
        assert_eq!(c.unsafe_at([5.0, 5.0, 5.0]), None);
        assert_eq!(c.unsafe_at([5.0, 5.0, 12.0]), Some((false, Some(2.0))));
        assert_eq!(c.unsafe_at([13.0, 5.0, 12.0]), Some((false, None)));
        assert_eq!((c.killed_at([5.0, 5.0, 7.0]), c.killed_at([5.0, 5.0, 11.0])), (Some((true, 3.0)), None));
    }

    #[test]
    fn not_a_base_map() {
        let f = std::env::temp_dir().join("not-a-base-map.map");
        std::fs::write(&f, [0; 5000]).unwrap();
        let e = load(&f).err().unwrap().message;
        std::fs::remove_file(f).unwrap();
        assert!(e.contains("isn't a Halo: Reach map"), "{e}");
    }
}
