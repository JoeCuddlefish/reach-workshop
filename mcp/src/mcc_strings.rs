//! File tools for maps (.mvar) and gametypes (.bin/.dat), ported from the MCC Map & Gametype String Editor
//! (github.com/JoeCuddlefish/MCC-Map-Gametype-String-Editor, MIT License, Copyright (c) 2025 JoeCuddlefish).
//!
//! Kept from the String Editor as-is: how titles and descriptions are read, the limits (titles 1-32 characters, descriptions 1-127),
//! the protected built-in file list, file-name sanitizing, and Alphabetize Folder's naming rules.
//!
//! Changed, and why: the String Editor writes a new title by searching the whole file, as a bit string, for the old title in UTF-16LE
//! and replacing the first three matches; matches after the first are replaced without padding. That reaches the two places it is meant
//! to (the content header's fixed 128-character fields, and the copy packed into the mpvr/mvar bitstream), but testing it on copies of
//! real files showed that:
//!   * the packed copy is really UTF-16BE, null-terminated, 8 bits before where the LE pattern matches. The LE match only lines up
//!     because ASCII high bytes are zero, so titles with other characters are byte-swapped in the packed copy or not found;
//!   * replacing it with text of another length shifts the rest of the file, not just the rest of the block, so the end-of-file block
//!     moves and ReachVariantTool can no longer open the result (MCC tolerates it);
//!   * when the description contains the title, the second match is inside the description field, so the content header itself shifts
//!     and the mpvr/mvar block header moves.
//! So set_strings() writes the same text to the same places, but by position: the header fields in their own encoding (as read_titles
//! reads them), and the packed copy in UTF-16BE, located by its exact current contents (title, null, description, null). The rest of
//! that block's bitstream is shifted within the block, whose size never changes, and the block's checksum is updated when it is in the
//! format ReachVariantTool writes. Every change is backed up first and checked before it is written.
use crate::bits::{self, Writer};
use crate::util::{At, Error, Result, TempDir, chars, entries, has_suffix, key, local, modified, name, show, stem, suffix};
use crate::{backups, bail, config, re, rvt};
use serde_json::{Value, json};
use sha1::{Digest, Sha1};
use std::collections::{HashMap, HashSet};
use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

const TITLE_LIMIT: usize = 32;
const DESCRIPTION_LIMIT: usize = 127;
/// The content header's (chdr) title, 128 UTF-16 code units.
pub const TITLE_OFFSET: usize = 0x0C0;
/// Its description, the same size.
pub const DESCRIPTION_OFFSET: usize = 0x1C0;
const BROWSE: [&str; 3] = [".bin", ".dat", ".mvar"]; // the String Editor's file picker filter
const ALPHABETIZE: [&str; 2] = [".mvar", ".bin"]; // what its "Alphabetize Folder" renames
/// Sorts after all of MCC's own files, also zealot_arena_031.mvar. In file names only: the game shows titles.
pub const AFTER_OFFICIAL: &str = "zz ";

// --- protected files ---------------------------------------------------------------------

/// The String Editor's own list, from its source, so edits to it carry over.
fn list_in_source() -> Option<HashSet<String>> {
    let text = fs::read_to_string(config::string_editor()).ok()?;
    let start = re!(r"(?m)^\s*(?:self\.)?excluded_files\s*=\s*[\[({]").find(&text)?.end();
    let end = start + text[start..].find([']', ')', '}'])?;
    let names: HashSet<String> = re!(r#"'([^'\n]*)'|"([^"\n]*)""#).captures_iter(&text[start..end]).filter_map(|c| c.get(1).or(c.get(2))).map(|m| m.as_str().to_string()).collect();
    Some(names).filter(|n| !n.is_empty())
}

/// The built-in files that are never renamed or edited: MCC's own.
pub fn protected_files() -> &'static HashSet<String> {
    static NAMES: OnceLock<HashSet<String>> = OnceLock::new();
    NAMES.get_or_init(|| list_in_source().unwrap_or_else(|| serde_json::from_str(include_str!("protected_files.json")).expect("the list is a list")))
}
pub fn is_protected(p: &Path) -> bool {
    protected_files().contains(&name(p))
}

// --- titles --------------------------------------------------------------------------------

/// How the header's text at an offset is stored: true for little-endian.
fn is_le(data: &[u8], offset: usize) -> bool {
    match data.get(0x3C..0x40) {
        Some([0xFF, 0xFF, ..] | [0, 0, 0xFF, 0xFF]) => true,
        _ => data.get(offset) != Some(&0),
    }
}

fn header_text(data: &[u8], offset: usize) -> Result<String> {
    if data.len() < 0x40 || offset >= data.len() && !is_reach(data) {
        bail!("it's too short to be a map or gametype");
    }
    let field = &data[offset.min(data.len())..data.len().min(offset + 256)];
    let unit = if is_le(data, offset) { u16::from_le_bytes } else { u16::from_be_bytes };
    let units: Vec<u16> = field.chunks_exact(2).map(|c| unit([c[0], c[1]])).collect();
    let text = String::from_utf16(&units).ok().filter(|_| field.len() % 2 == 0).ok_or("its title or description isn't readable text")?;
    Ok(text.split('\0').next().unwrap_or_default().to_string())
}

/// The title and description in the file's header.
pub fn read_titles(data: &[u8]) -> Result<(String, String)> {
    Ok((header_text(data, TITLE_OFFSET)?, header_text(data, DESCRIPTION_OFFSET)?))
}

/// Text as the header stores it at an offset, filled up with zeros. None if it's too long.
pub fn header_field(data: &[u8], offset: usize, text: &str) -> Option<Vec<u8>> {
    let to: fn(u16) -> [u8; 2] = if is_le(data, offset) { u16::to_le_bytes } else { u16::to_be_bytes };
    let mut out: Vec<u8> = text.encode_utf16().flat_map(to).collect();
    if out.len() > 256 {
        return None;
    }
    out.resize(256, 0);
    Some(out)
}

pub fn sanitize_title(title: &str) -> String {
    title.chars().filter(|&c| !r#"<>:"/\|?*"#.contains(c) && c >= ' ').collect()
}

// --- what a file says about itself -----------------------------------------------------------

fn is_reach(data: &[u8]) -> bool {
    data.starts_with(b"_blf") && data.get(0x30..0x34) == Some(b"chdr")
}
fn be32(data: &[u8], at: usize) -> usize {
    data.get(at..at + 4).map_or(0, |b| u32::from_be_bytes(b.try_into().unwrap()) as usize)
}
fn le32(data: &[u8], at: usize) -> i32 {
    data.get(at..at + 4).map_or(0, |b| i32::from_le_bytes(b.try_into().unwrap()))
}
fn le64(data: &[u8], at: usize) -> u64 {
    u64::from_le_bytes(data[at..at + 8].try_into().unwrap())
}

/// The map a map is built on (3006 Forge World, 1000 Sword Base…), or None if it can't be read. Gametypes have -1.
pub fn base_map_id(data: &[u8]) -> Option<i32> {
    const OFFSET: usize = 0x6C;
    (is_reach(data) && data.len() >= OFFSET + 4).then(|| le32(data, OFFSET)).filter(|&v| v > 0)
}

pub fn read_strings(p: &Path) -> Result<Value> {
    strings_in(p, &fs::read(p).at(p)?)
}
fn strings_in(p: &Path, data: &[u8]) -> Result<Value> {
    let (title, description) = read_titles(data)?;
    let mut info = json!({"path": show(p), "file_name": name(p), "title": title, "description": description, "protected": is_protected(p), "size": data.len()});
    let damage = find_damage(data)?;
    if !damage.is_empty() {
        info["damage"] = json!(damage);
    }
    if let Some(base) = base_map_id(data).filter(|_| has_suffix(p, &[".mvar"])) {
        info["base_map_id"] = base.into();
    }
    Ok(info)
}

/// created_by and modified_by in the content header. Each: time (8), XUID (8, little-endian), name (16).
const AUTHORS: [usize; 2] = [0x30 + 0x48, 0x30 + 0x6C];

pub struct Author {
    pub xuid: u64,
    pub timestamp: u64,
    pub name: String,
}

fn header_of(p: &Path) -> Option<Vec<u8>> {
    let mut data = Vec::new();
    fs::File::open(p).ok()?.take(0x300).read_to_end(&mut data).ok()?;
    (data.starts_with(b"_blf") && data.len() >= AUTHORS[1] + 32).then_some(data)
}
fn author_at(data: &[u8], at: usize) -> Author {
    let name = data[at + 16..at + 32].iter().take_while(|&&b| b != 0).map(|&b| b as char).collect();
    Author { timestamp: le64(data, at), xuid: le64(data, at + 8), name }
}

/// Who a file says made it.
pub fn creator(p: &Path) -> Option<Author> {
    header_of(p).filter(|d| is_reach(d)).map(|d| author_at(&d, AUTHORS[0]))
}

/// The name most often saved with this XUID in the files of these folders.
pub fn gamertag(xuid: u64, folders: &[Option<PathBuf>]) -> Option<String> {
    let mut names: Vec<(String, usize)> = Vec::new();
    for data in folders.iter().flatten().flat_map(|f| entries(f)).filter_map(|f| header_of(&f)) {
        for a in AUTHORS.map(|at| author_at(&data, at)).into_iter().filter(|a| a.xuid == xuid && chars(&a.name) > 1) {
            match names.iter_mut().find(|(n, _)| *n == a.name) {
                Some((_, count)) => *count += 1,
                None => names.push((a.name, 1)),
            }
        }
    }
    let most = names.iter().map(|(_, n)| *n).max()?;
    names.into_iter().find(|(_, n)| *n == most).map(|(name, _)| name)
}

pub fn list_files(folder: &Path) -> Vec<Value> {
    entries(folder).into_iter().filter(|p| p.is_file() && has_suffix(p, &BROWSE)).map(|p| {
        // Damaged files, and ones that aren't Reach's, are still listed.
        let mut info = read_strings(&p).unwrap_or_else(|e| json!({"path": show(&p), "file_name": name(&p), "error": e.message, "protected": is_protected(&p)}));
        if let Ok(t) = modified(&p) {
            let t = local(t);
            info["modified"] = format!("{} {}", t.date(), t.clock(":")).into();
        }
        info
    }).collect()
}

// --- the file's blocks -------------------------------------------------------------------------

/// The SHA-1 salt ReachVariantTool uses for the mpvr block (formats/sha1.h).
const MPVR_SALT: [u8; 34] = [
    0xED, 0xD4, 0x30, 0x09, 0x66, 0x6D, 0x5C, 0x4A, 0x5C, 0x36, 0x57, 0xFA, 0xB4, 0x0E, 0x02, 0x2F, 0x53, 0x5A, 0xC6, 0xC9, 0xEE, 0x47, 0x1F, 0x01, 0xF1, 0xA4,
    0x47, 0x56, 0xB7, 0x71, 0x4F, 0x1C, 0x36, 0xEC,
];

/// The checksum of the mpvr block at `off` whose data has this length.
fn mpvr_hash(data: &[u8], off: usize, length: usize) -> [u8; 20] {
    let mut h = Sha1::new();
    h.update(MPVR_SALT);
    h.update((length as u32).to_be_bytes());
    h.update(&data[off + 0x28..off + 0x28 + length]);
    h.finalize().into()
}
/// The length of the mpvr block's data, if its checksum is in the format ReachVariantTool writes.
fn mpvr_length(data: &[u8], off: usize) -> Option<usize> {
    let length = le32(data, off + 0x24) as u32 as usize;
    (0 < length && length + 0x28 <= be32(data, off + 4) && data.len() >= off + 0x28 + length).then_some(length)
        .filter(|&n| mpvr_hash(data, off, n) == data[off + 0x0C..off + 0x20])
}

/// The end-of-file block's signature and size.
const EOF_HEADER: &[u8] = b"_eof\x00\x00\x00\x11";

/// Where the block with the map or gametype is.
#[derive(Clone, Copy, PartialEq, Debug)]
pub struct Layout {
    pub start: usize,
    pub is_map: bool,
    pub size: usize,
}
impl Layout {
    /// Where the end-of-file block belongs.
    pub fn end(&self) -> usize {
        self.start + self.size
    }
    fn name(&self) -> &'static str {
        if self.is_map { "mvar" } else { "mpvr" }
    }
}

/// The data block follows the content header (chdr), whose block header gives its size: 0x2C0 in Reach, so 0x2F0.
pub fn layout(data: &[u8]) -> Result<Layout> {
    if !is_reach(data) {
        bail!("not a Halo: Reach map or gametype file (no _blf/chdr header)");
    }
    let start = 0x30 + be32(data, 0x34);
    match data.get(start..start + 4) {
        Some(sig @ (b"mpvr" | b"mvar")) => Ok(Layout { start, is_map: sig == b"mvar", size: be32(data, start + 4) }),
        _ => {
            let found = [b"mpvr", b"mvar"].iter().filter_map(|sig| bits::find_bytes(data, *sig, 0x30)).min();
            let detail = found.map(|f| format!(" (it starts {:+} bytes away)", f as i64 - start as i64)).unwrap_or_default();
            bail!("the map/gametype data block isn't where it belongs, so the file's header itself has been shifted{detail}")
        }
    }
}

/// How many bytes the end-of-file block sits from where it belongs: 0 if in place, None if it's missing.
pub fn end_marker_shift(data: &[u8]) -> Result<Option<i64>> {
    let l = layout(data)?;
    if data.get(l.end()..l.end() + 8) == Some(EOF_HEADER) {
        return Ok(Some(0));
    }
    let (mut nearest, mut from): (Option<i64>, usize) = (None, l.start + 12);
    while let Some(at) = bits::find_bytes(data, EOF_HEADER, from) {
        let shift = at as i64 - l.end() as i64;
        if nearest.is_none_or(|n| shift.abs() < n.abs()) {
            nearest = Some(shift);
        }
        from = at + 1;
    }
    Ok(nearest)
}

/// The title and description as the block stores them.
fn packed(title: &str, description: &str) -> Vec<u8> {
    format!("{title}\0{description}\0").encode_utf16().flat_map(u16::to_be_bytes).collect()
}

/// Structural problems, such as those left by older String Editor saves. Empty: it looks normal.
pub fn find_damage(data: &[u8]) -> Result<Vec<String>> {
    let shift = match end_marker_shift(data) {
        Ok(s) => s,
        Err(e) => return Ok(vec![e.message]),
    };
    let mut problems = Vec::new();
    match shift {
        None => problems.push("the end-of-file marker is missing".to_string()),
        Some(0) => {}
        Some(s) => problems.push(format!("the end-of-file marker is {} bytes {} than it should be (text was saved with a different length and the rest of \
                                          the file shifted); this can be repaired", s.abs(), if s > 0 { "later" } else { "earlier" })),
    }
    let (title, description) = read_titles(data)?;
    if bits::find(data.get(layout(data)?.start + 12..).unwrap_or_default(), &packed(&title, &description)).next().is_none() {
        problems.push("the title/description in the file header differ from the copy stored with the map/gametype data".into());
    }
    if shift == Some(0) {
        let extra = data.len() as i64 - le32(data, 0x44) as u32 as i64;
        if extra != 0 && extra != 464 { // files saved by MCC end with 464 extra bytes
            problems.push(format!("{extra:+} bytes compared with the length in the header (unusual, but not the String Editor's kind of damage)"));
        }
    }
    Ok(problems)
}

/// Undoes the shift left by a length-changing String Editor save.
pub fn repair_data(data: &[u8]) -> Result<Vec<u8>> {
    let shift = end_marker_shift(data)?.ok_or("the end-of-file marker is missing, so there's nothing to line back up")?;
    if shift == 0 {
        bail!("the file's layout is already normal; there's nothing to repair");
    }
    let actual = (layout(data)?.end() as i64 + shift) as usize;
    let by = shift.unsigned_abs() as usize;
    let repaired = if shift < 0 {
        // Text got shorter: everything after it moved up. Put the block's lost padding back before the end marker.
        [&data[..actual], &vec![0; by], &data[actual..]].concat()
    } else {
        // Text got longer: the block's contents spilled past its end. Only padding (zeros) may be dropped.
        if data[actual - by..actual].iter().any(|&b| b != 0) {
            bail!("the map/gametype data grew past the end of its block, so lining it back up would cut off real data");
        }
        [&data[..actual - by], &data[actual..]].concat()
    };
    if end_marker_shift(&repaired)? != Some(0) {
        bail!("the repair didn't line the file back up");
    }
    Ok(repaired)
}

/// ReachVariantTool's view of a gametype's settings, or None if it can't load it or isn't installed.
fn rvt_settings(p: &Path) -> Option<Value> {
    rvt::export_settings(p).ok().map(|(settings, _)| settings)
}
fn is_gametype(p: &Path, l: Layout) -> bool {
    has_suffix(p, &[".bin", ".dat"]) && !l.is_map
}

pub fn repair_file(p: &Path, dry_run: bool) -> Result<Value> {
    let data = fs::read(p).at(p)?;
    let before = find_damage(&data)?;
    let repaired = repair_data(&data)?;
    let mut result = json!({"path": show(p), "problems_before": before, "problems_after": find_damage(&repaired)?, "size_before": data.len(), "size_after": repaired.len(), "dry_run": dry_run});
    if is_gametype(p, layout(&repaired)?) {
        let tmp = TempDir::new("mcc-repair-")?;
        let candidate = tmp.0.join(name(p));
        fs::write(&candidate, &repaired).at(&candidate)?;
        if let Some(s) = rvt_settings(&candidate) {
            result["checked_with_rvt"] = format!("ReachVariantTool opens the repaired file (title '{}')", s["metadata"]["title"].as_str().unwrap_or_default()).into();
        } else if rvt_settings(p).is_some() {
            bail!("ReachVariantTool could open the damaged file but not the repaired one; not repaired");
        }
    }
    if !dry_run {
        result["backup"] = backups::backup_files("repair", &[p.to_path_buf()])?.into();
        fs::write(p, repaired).at(p)?;
    }
    Ok(result)
}

/// The file with the title and description changed in every copy, and notes about how.
fn rewrite(data: &[u8], old: (&str, &str), new: (&str, &str)) -> Result<(Vec<u8>, Vec<String>)> {
    match end_marker_shift(data)? {
        None => bail!("the file's end-of-file marker is missing, so it isn't safe to edit"),
        Some(0) => {}
        Some(s) => bail!("this file was damaged by an earlier save (its end-of-file marker is {} bytes out of place); repair it first (mcc_repair_file)", s.abs()),
    }
    let mut out = data.to_vec();
    for (offset, text) in [(TITLE_OFFSET, new.0), (DESCRIPTION_OFFSET, new.1)] {
        let field = header_field(data, offset, text).filter(|f| f.ends_with(&[0, 0])).ok_or("text too long for the header field")?;
        out[offset..offset + 256].copy_from_slice(&field);
    }
    let l = layout(data)?;
    let (start, block) = (l.start + 0x0C, l.name());
    let region = &data[start..l.end()];
    let (old, new) = (packed(old.0, old.1), packed(new.0, new.1));
    let at = match bits::find(region, &old).take(2).collect::<Vec<_>>()[..] {
        [at] => at,
        [] => {
            return Ok((out, vec![format!("The copy packed in the {block} block doesn't match the header's title and description (an earlier edit changed only one of \
                                          them), so only the content header was changed.")]));
        }
        _ => bail!("the {block} block holds the old title and description more than once, so it isn't clear which copy to change"),
    };
    // Whole characters come and go, so what follows moves by whole bytes.
    let (moved, longer) = (new.len().abs_diff(old.len()), new.len() > old.len());
    let end = region.len() * 8 - if longer { moved * 8 } else { 0 };
    if longer {
        let mut rest = bits::Reader::new(region);
        rest.pos = end.max(at + old.len() * 8);
        while rest.pos < region.len() * 8 {
            if rest.flag().is_ok_and(|on| on) {
                let free = region.iter().rev().take_while(|&&b| b == 0).count();
                bail!("the {block} block has {free} bytes free and the new text needs {moved}; use a shorter title or description");
            }
        }
    }
    let mut w = Writer::default();
    w.copy(region, 0, at);
    w.bytes(&new);
    w.copy(region, at + old.len() * 8, end);
    w.zeros(region.len() * 8 - w.size);
    out[start..l.end()].copy_from_slice(&w.data);

    let mut note = format!("Changed the copy packed in the {block} block (UTF-16BE at bit {at} of the block body)");
    note += &if moved > 0 { format!("; the rest of the block moved {moved} bytes {}", if longer { "later" } else { "earlier" }) } else { ".".into() };
    let mut notes = vec![note];
    if !l.is_map {
        if let Some(length) = mpvr_length(data, l.start) {
            let length = length + new.len() - old.len();
            out[l.start + 0x24..l.start + 0x28].copy_from_slice(&(length as u32).to_le_bytes());
            let hash = mpvr_hash(&out, l.start, length);
            out[l.start + 0x0C..l.start + 0x20].copy_from_slice(&hash);
            notes.push("Updated the mpvr block's SHA-1 checksum and data length.".into());
        } else {
            notes.push("The mpvr checksum isn't in the format ReachVariantTool writes (the file was saved by MCC); left as it was.".into());
        }
    }
    Ok((out, notes))
}

fn differences(a: &Value, b: &Value, at: String, out: &mut Vec<String>) {
    match (a, b) {
        (Value::Object(x), Value::Object(y)) => {
            for k in x.keys().chain(y.keys().filter(|k| !x.contains_key(*k))) {
                differences(&a[k], &b[k], if at.is_empty() { k.clone() } else { format!("{at}.{k}") }, out);
            }
        }
        (Value::Array(x), Value::Array(y)) if x.len() == y.len() => x.iter().zip(y).enumerate().for_each(|(i, (x, y))| differences(x, y, format!("{at}[{i}]"), out)),
        _ if a != b => out.push(at),
        _ => {}
    }
}

const TITLE_SETTINGS: [&str; 4] = ["metadata.title", "metadata.description", "advanced.content_header.title", "advanced.content_header.description"];

/// Changes a map or gametype's title and/or description, like the String Editor's Save Changes.
pub fn set_strings(p: &Path, title: Option<&str>, description: Option<&str>) -> Result<Value> {
    if is_protected(p) {
        bail!("This file is protected and cannot be renamed."); // the String Editor's message
    }
    if title.is_none() && description.is_none() {
        bail!("Give a new title, a new description, or both.");
    }
    if title.is_some_and(|t| !(1..=TITLE_LIMIT).contains(&chars(t))) {
        bail!("Title must be between 1 and {TITLE_LIMIT} characters.");
    }
    let description = description.map(str::trim_end);
    if description.is_some_and(|d| !(1..=DESCRIPTION_LIMIT).contains(&chars(d))) {
        bail!("Description must be between 1 and {DESCRIPTION_LIMIT} characters.");
    }
    let data = fs::read(p).at(p)?;
    let (old_title, old_description) = read_titles(&data)?;
    let (title, description) = (title.unwrap_or(&old_title), description.unwrap_or(&old_description));
    let changed: Vec<&str> = [("title", title != old_title), ("description", description != old_description)].iter().filter(|(_, c)| *c).map(|(n, _)| *n).collect();
    if changed.is_empty() {
        return Ok(json!({"path": show(p), "changed": [], "title": title, "description": description, "backup": null}));
    }
    let (new, mut notes) = rewrite(&data, (&old_title, &old_description), (title, description)).map_err(|e| Error::from(format!("Not changed: {e}.")))?;

    // Check the result before writing it.
    let l = layout(&data)?;
    if layout(&new).ok() != Some(l) || end_marker_shift(&new).ok() != Some(Some(0)) || new.len() != data.len() {
        bail!("Not changed: the edit would have altered the file's block layout.");
    }
    if read_titles(&new).ok() != Some((title.to_string(), description.to_string())) {
        bail!("Not changed: the new title or description didn't read back correctly.");
    }
    if is_gametype(p, l) {
        if let Some(before) = rvt_settings(p) {
            let tmp = TempDir::new("mcc-strings-")?;
            let candidate = tmp.0.join(name(p));
            fs::write(&candidate, &new).at(&candidate)?;
            let after = rvt_settings(&candidate).ok_or("Not changed: ReachVariantTool could open the original but not the edited file.")?;
            let mut wrong = Vec::new();
            differences(&before, &after, String::new(), &mut wrong);
            wrong.retain(|d| !TITLE_SETTINGS.iter().any(|t| d.starts_with(t)));
            if !wrong.is_empty() {
                wrong.truncate(5);
                bail!("Not changed: the edit would also have changed {}.", wrong.join(", "));
            }
            notes.push("Checked with ReachVariantTool: only the title and description changed.".into());
        }
    }
    let backup = backups::backup_files("set_strings", &[p.to_path_buf()])?;
    fs::write(p, new).at(p)?;
    Ok(json!({"path": show(p), "changed": changed, "title": title, "description": description,
              "previous": {"title": old_title, "description": old_description}, "notes": notes, "backup": backup}))
}

// --- file names ----------------------------------------------------------------------------------

/// What rename_file did. `to` is None when it already had that name.
pub struct Renamed {
    pub from: PathBuf,
    pub to: Option<PathBuf>,
    pub backup: Option<String>,
    pub warning: Option<String>,
}

pub fn rename_file(p: &Path, new_name: &str, overwrite: bool) -> Result<Renamed> {
    if is_protected(p) {
        bail!("This file is protected and cannot be renamed.");
    }
    if new_name.contains(['/', '\\', ':']) || new_name.trim().is_empty() {
        bail!("new_name must be a file name, not a path.");
    }
    let target = p.with_file_name(new_name);
    if key(&target) == key(p) {
        return Ok(Renamed { from: p.to_path_buf(), to: None, backup: None, warning: None });
    }
    if !p.is_file() {
        bail!("There's no {}", show(p));
    }
    if target.exists() && !overwrite {
        bail!("{} already exists. Pass overwrite=true to replace it.", name(&target));
    }
    let there: Vec<PathBuf> = Some(target.clone()).filter(|t| t.exists()).into_iter().collect();
    let backup = backups::backup("rename", &there, &[(p.to_path_buf(), target.clone())], None)?;
    fs::rename(p, &target).at(p)?;
    let warning = (suffix(&target).to_lowercase() != suffix(p).to_lowercase())
        .then(|| format!("The extension changed from {} to {}; MCC may not list the file.", suffix(p), suffix(&target)));
    Ok(Renamed { from: p.to_path_buf(), to: Some(target), backup: Some(backup), warning })
}

/// A file to rename: where it is, its new name, and its title.
struct Move {
    from: PathBuf,
    to: String,
    title: String,
}
struct Entry {
    path: PathBuf,
    base: String,
    stem: String,
    ext: String,
    when: std::time::SystemTime,
    title: String,
}
#[derive(Default)]
struct Planned {
    moves: Vec<Move>,
    skipped: Vec<Value>,
    ignored: usize,
}

/// Which files in a folder to rename so each file name is its title, MCC listing files by name.
///
/// Unlike the String Editor's version, running it again changes nothing. Stock (protected) files are never renamed. When several files
/// share a title, the one already named after it keeps that name (or else the oldest gets it), and the others get the date they were
/// last saved: "Title 2026-12-19 1154.bin", plus " (2)" if two were saved in the same minute. Names the String Editor gave duplicates
/// ("Title(1).bin") are left as they are.
fn plan_alphabetize(folder: &Path, prefix: &str) -> Result<Planned> {
    let (mut out, mut files, mut names) = (Planned::default(), Vec::new(), Vec::new());
    for p in entries(folder).into_iter().filter(|p| p.is_file()) {
        names.push(name(&p).to_lowercase());
        if !has_suffix(&p, &ALPHABETIZE) || is_protected(&p) {
            out.ignored += 1;
            continue;
        }
        let title = match fs::read(&p).at(&p).and_then(|d| read_titles(&d)) {
            Ok((title, _)) => title,
            Err(e) => {
                out.skipped.push(json!({"path": show(&p), "reason": format!("its title can't be read ({e})")}));
                continue;
            }
        };
        let clean = sanitize_title(&title).trim().to_string();
        if clean.is_empty() {
            out.skipped.push(json!({"path": show(&p), "reason": "it has no title"}));
            continue;
        }
        files.push(Entry { base: format!("{prefix}{clean}"), stem: stem(&p), ext: suffix(&p), when: modified(&p).at(&p)?, title, path: p });
    }

    let mut groups: Vec<Vec<Entry>> = Vec::new();
    let mut at: HashMap<String, usize> = HashMap::new();
    for e in files {
        let i = *at.entry(e.base.to_lowercase()).or_insert_with(|| {
            groups.push(Vec::new());
            groups.len() - 1
        });
        groups[i].push(e);
    }
    let mut moving: Vec<(Entry, bool)> = Vec::new(); // whether it gets the plain name
    for mut g in groups {
        g.sort_by_key(|e| (e.when, e.stem.to_lowercase()));
        let exact = g.iter().any(|e| e.stem == e.base);
        for (i, e) in g.into_iter().enumerate() {
            let dated = |e: &Entry| e.stem.strip_prefix(&e.base).is_some_and(|rest| re!(r"^( \d{4}-\d{2}-\d{2} \d{4}( \(\d+\))?| ?\(\d+\))$").is_match(rest));
            if e.stem != e.base && !(exact && dated(&e)) {
                moving.push((e, !exact && i == 0));
            }
        }
    }

    let moving_names: HashSet<String> = moving.iter().map(|(e, _)| name(&e.path).to_lowercase()).collect();
    let mut taken: HashSet<String> = names.into_iter().filter(|n| !moving_names.contains(n)).collect();
    moving.sort_by_key(|(e, plain)| (!plain, e.when)); // plain names first
    for (e, plain) in moving {
        let when = local(e.when);
        let dated = format!("{} {} {}", e.base, when.date(), when.clock(""));
        let new = Some(format!("{}{}", e.base, e.ext)).filter(|_| plain).into_iter().chain([format!("{dated}{}", e.ext)])
            .chain((2..1000).map(|n| format!("{dated} ({n}){}", e.ext))).find(|c| !taken.contains(&c.to_lowercase())).ok_or("too many files share a title")?;
        taken.insert(new.to_lowercase());
        if new != name(&e.path) {
            out.moves.push(Move { from: e.path, to: new, title: e.title });
        }
    }
    Ok(out)
}

/// Renames through temporary names, so files can swap names; undone if any step fails. Returns the steps.
fn rename_all(moves: &[Move]) -> Result<Vec<(PathBuf, PathBuf)>> {
    let mut steps: Vec<(PathBuf, PathBuf)> = Vec::new();
    let mut all = || -> Result<()> {
        for (i, m) in moves.iter().enumerate() {
            let tmp = m.from.with_file_name(format!(".alphabetize-{}-{i}.tmp", std::process::id()));
            fs::rename(&m.from, &tmp).at(&m.from)?;
            steps.push((m.from.clone(), tmp));
        }
        for (i, m) in moves.iter().enumerate() {
            let (tmp, to) = (steps[i].1.clone(), m.from.with_file_name(&m.to));
            if to.exists() {
                bail!("{} appeared while renaming", m.to);
            }
            fs::rename(&tmp, &to).at(&to)?;
            steps.push((tmp, to));
        }
        Ok(())
    };
    let done = all();
    if let Err(e) = done {
        for (a, b) in steps.iter().rev() {
            let _ = fs::rename(b, a);
        }
        return Err(e);
    }
    Ok(steps)
}

/// plan_alphabetize over several folders, each with what goes in front of its names. Not with dry_run: renames, with one backup.
pub fn alphabetize(folders: &[(PathBuf, String)], dry_run: bool) -> Result<Value> {
    let (mut renames, mut all) = (Vec::new(), Planned::default());
    for (folder, prefix) in folders {
        let p = plan_alphabetize(folder, prefix)?;
        renames.extend(p.moves.iter().map(|m| json!({"folder": show(folder), "from": name(&m.from), "to": m.to, "title": m.title,
                                                    "from_path": show(&m.from), "to_path": show(m.from.with_file_name(&m.to))})));
        all.moves.extend(p.moves);
        all.skipped.extend(p.skipped);
        all.ignored += p.ignored;
    }
    let mut result = json!({"dry_run": dry_run, "renames": renames, "skipped": all.skipped, "ignored": all.ignored});
    if !dry_run && !all.moves.is_empty() {
        let backup = backups::backup_files("alphabetize", &[])?;
        backups::add_renames(&backup, &rename_all(&all.moves)?)?;
        result["renamed"] = all.moves.len().into();
        result["backup"] = backup.into();
    }
    Ok(result)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn protected() {
        assert!(protected_files().len() > 50 && is_protected(Path::new(r"C:\x\slayer_054.bin")));
        assert!(protected_files().iter().all(|n| n.as_str() < AFTER_OFFICIAL && n.to_lowercase().as_str() < AFTER_OFFICIAL), "{AFTER_OFFICIAL:?} sorts after them all");
    }

    #[test]
    fn titles() {
        assert_eq!(sanitize_title("a<b>:\"/\\|?*\tc"), "abc");
        assert!(read_titles(b"short").is_err());
    }
}
