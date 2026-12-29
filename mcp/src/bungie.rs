//! Bungie's own Megalo scripts, from the Halo: Reach Editing Kit on the user's PC. Only read: they're Microsoft's, so nothing is
//! copied or bundled. Their files are a mix of UTF-16 and UTF-8, which ordinary text search tools trip over.
use crate::bail;
use crate::config;
use crate::util::{At, Error, Result, files_below, has_suffix, inside, key, modified, posix};
use serde_json::{Value, json};
use std::cell::RefCell;
use std::collections::HashMap;
use std::fs;
use std::path::{Path, PathBuf};
use std::rc::Rc;
use std::time::SystemTime;

/// Returned at once when reading a file.
pub const LINES: i64 = 250;
/// Returned at once when searching.
const MATCHES: usize = 40;
/// Many files are near copies of each other.
const PER_FILE: usize = 6;

pub fn folder() -> Result<PathBuf> {
    config::editing_kit().map(|k| k.join(r"data\multiplayer\megalo")).ok_or_else(|| Error::from(
        "The Halo: Reach Editing Kit (Halo: Reach Mod Tools on Steam, free with MCC) wasn't found, so Bungie's scripts can't be read. \
         It's optional. If it's installed: extract its HREK.7z, or set REACH_EDITING_KIT to its folder."))
}

fn decode(data: &[u8]) -> String {
    let units = |f: fn([u8; 2]) -> u16| String::from_utf16_lossy(&data[2..].as_chunks::<2>().0.iter().map(|c| f([c[0], c[1]])).collect::<Vec<_>>());
    match data {
        [0xFF, 0xFE, ..] => units(u16::from_le_bytes),
        [0xFE, 0xFF, ..] => units(u16::from_be_bytes),
        _ => String::from_utf8_lossy(data.strip_prefix(b"\xEF\xBB\xBF").unwrap_or(data)).into_owned(),
    }
}

type Known = HashMap<PathBuf, (SystemTime, Rc<Vec<String>>)>;
thread_local!(static READ: RefCell<Known> = RefCell::default());

/// A file's lines. Kept until the file changes.
pub fn lines(p: &Path) -> Result<Rc<Vec<String>>> {
    let saved = modified(p).at(p)?;
    if let Some(known) = READ.with(|r| r.borrow().get(p).filter(|(t, _)| *t == saved).map(|(_, l)| l.clone())) {
        return Ok(known);
    }
    let text = crate::util::lines_as_lf(&decode(&fs::read(p).at(p)?));
    let mut lines: Vec<String> = text.split(['\n', '\x0b', '\x0c', '\x1c', '\x1d', '\x1e', '\u{85}', '\u{2028}', '\u{2029}']).map(str::to_string).collect();
    if lines.last().is_some_and(String::is_empty) {
        lines.pop();
    }
    let lines = Rc::new(lines);
    READ.with(|r| r.borrow_mut().insert(p.to_path_buf(), (saved, lines.clone())));
    Ok(lines)
}

/// The scripts and what they include: (name as shown, path). Not the translations, or the folder Bungie called "broken".
pub fn files() -> Result<Vec<(String, PathBuf)>> {
    let root = folder()?;
    let mut out: Vec<_> = files_below(&root).into_iter().filter(|p| has_suffix(p, &[".txt"])).filter_map(|p| Some((inside(&p, &root)?, p))).collect();
    out.retain(|(rel, _)| {
        let parts = key(rel);
        !(parts[0] == "broken" || parts[0] == "strings" && parts.get(1).is_none_or(|p| p != "english"))
    });
    Ok(out.into_iter().map(|(rel, p)| (posix(&rel), p)).collect())
}

pub fn find_file(name: &str) -> Result<(String, PathBuf)> {
    let want = name.replace('\\', "/").trim_matches('/').to_lowercase();
    let all = files()?;
    if let Some(hit) = all.iter().find(|(n, _)| n.to_lowercase() == want || n.to_lowercase() == format!("{want}.txt")) {
        return Ok(hit.clone());
    }
    let last = want.strip_suffix(".txt").unwrap_or(&want).rsplit('/').next().unwrap_or_default();
    let near: Vec<&str> = all.iter().filter(|(n, _)| n.to_lowercase().contains(last)).map(|(n, _)| n.as_str()).take(8).collect();
    bail!("There's no script called {name}.{}", if near.is_empty() { " Leave everything out to list them.".into() } else { format!(" Similar: {}.", near.join(", ")) })
}

/// A line with its tabs as spaces, three to a tab.
fn untabbed(line: &str) -> String {
    let (mut out, mut at) = (String::new(), 0);
    for c in line.trim_end().chars() {
        if c == '\t' {
            let n = 3 - at % 3;
            out.push_str(&"   "[..n]);
            at += n;
        } else {
            out.push(c);
            at += 1;
        }
    }
    out
}

/// Lines that have every word, whatever their capitals, with the lines around them, and how many there were in all.
pub fn search(words: &str, within: Option<&str>) -> Result<(Vec<Value>, usize)> {
    const AROUND: usize = 2;
    let words = words.to_lowercase();
    let want: Vec<&str> = words.split_whitespace().collect();
    let chosen = match within {
        Some(w) => vec![find_file(w)?],
        None => files()?.into_iter().filter(|(n, _)| !n.starts_with("strings/")).collect(),
    };
    let (mut found, mut total) = (Vec::new(), 0);
    for (name, p) in chosen {
        let (text, mut here, mut shown) = (lines(&p)?, 0, 0); // shown: how many lines are already in an answer
        for (i, line) in text.iter().enumerate() {
            let low = line.to_lowercase();
            if !want.iter().all(|w| low.contains(w)) {
                continue;
            }
            total += 1;
            here += 1;
            if i < shown || found.len() >= MATCHES || (within.is_none() && here > PER_FILE) {
                continue;
            }
            shown = text.len().min(i + AROUND + 1);
            let part: Vec<String> = text[i.saturating_sub(AROUND)..shown].iter().map(|l| untabbed(l)).collect();
            found.push(json!({"file": name, "line": i + 1, "text": part.join("\n")}));
        }
    }
    Ok((found, total))
}
