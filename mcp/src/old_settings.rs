//! Settings files from before 0.5.1. ReachVariantTool's settings had the names of a scripted stat's sort_order one step off: "descending" was saved
//! as what the game and RVT's window call Ignored. Its format_version went from 1 to 2 with the right names, and it still reads files with 1 the old
//! way, so they give the same gametype. A build updates such a file, because whoever edits it next will use the right names.
use crate::util::{list, name, plain};
use crate::{backups, jsonc, re, rvt};
use serde_json::{Value, json};
use std::fs;
use std::path::Path;

/// What each name in format 1 is really called.
fn right_name(old: &Value) -> Option<&'static str> {
    Some(match plain(old).trim().to_lowercase().as_str() {
        "ascending" | "-1" => "unused",
        "ignored" => "ascending",
        "descending" => "ignored",
        "obsolete_2" => "descending",
        _ => return None,
    })
}

/// The updated text, and what to tell the user: nothing if no name was involved. None if the file is fine as it is.
fn updated(text: &str) -> Option<(String, Option<String>)> {
    let old = jsonc::loads(text).ok()?;
    let (version, stats) = (old.get("format_version"), list(&old["script"]["stats"]));
    let orders: Vec<&Value> = stats.iter().map(|s| &s["sort_order"]).collect();
    let format_1 = match version {
        Some(v) => v.as_i64()? < 2,
        None => orders.iter().any(|o| plain(o).trim().eq_ignore_ascii_case("obsolete_2")),
    };
    if !format_1 && (version.is_some() || !orders.iter().any(|o| right_name(o).is_some())) {
        return None;
    }

    // Edited in place, so comments and layout stay. A blanked out comment keeps its number of characters, not of bytes.
    let (plain_text, mut out) = (jsonc::strip(text), text.chars().collect::<Vec<char>>());
    let mut new = old.clone();
    let mut edits = Vec::new();
    let mut edit = |m: regex::Match, with: String| edits.push((plain_text[..m.start()].chars().count(), m.as_str().chars().count(), with));
    if format_1 {
        for m in re!(r#""sort_order"\s*:\s*("[^"\\]*"|-1\b)"#).captures_iter(&plain_text).filter_map(|c| c.get(1)) {
            if let Some(right) = right_name(&serde_json::from_str(m.as_str()).ok()?) {
                edit(m, format!("\"{right}\""));
            }
        }
        for stat in new.pointer_mut("/script/stats").and_then(Value::as_array_mut).into_iter().flatten() {
            if let Some(right) = right_name(&stat["sort_order"]) {
                stat["sort_order"] = right.into();
            }
        }
    }
    new["format_version"] = json!(2);
    match re!(r#""format_version"\s*:\s*([^\s,}]+)"#).captures(&plain_text).and_then(|c| c.get(1)).filter(|_| version.is_some()) {
        Some(m) => edit(m, "2".into()),
        None => {
            let first = re!(r"\{(\s*)").captures(&plain_text)?;
            let between = if first[1].contains('\n') { re!(r"\{(\r?\n[ \t]*)").captures(text).map_or("\n  ".into(), |c| c[1].to_string()) } else { String::new() };
            let after = if between.is_empty() { " " } else { "" };
            edits.push((plain_text[..first.get(0)?.start()].chars().count() + 1, 0, format!("{between}\"format_version\": 2,{after}")));
        }
    }
    edits.sort_by_key(|e| std::cmp::Reverse(e.0));
    for (at, length, with) in edits {
        out.splice(at..at + length, with.chars());
    }
    let out: String = out.into_iter().collect();
    if jsonc::loads(&out).ok()? != new {
        return None; // an unusual file: it stays as it is, and keeps working
    }

    let mut changes: Vec<(String, Vec<String>)> = Vec::new();
    for (i, o) in orders.iter().enumerate() {
        let Some(right) = right_name(o) else { continue };
        let was = plain(o);
        let change = if format_1 { format!("\"{was}\" became \"{right}\"") } else { format!("\"{was}\" used to be saved as {right}") };
        match changes.iter_mut().find(|(c, _)| *c == change) {
            Some((_, at)) => at.push(i.to_string()),
            None => changes.push((change, vec![i.to_string()])),
        }
    }
    if changes.is_empty() {
        return Some((out, None));
    }
    let what = changes.iter().map(|(c, at)| format!("{c} (script.stats {})", at.join(", "))).collect::<Vec<_>>().join("; ");
    Some((out, Some(if format_1 {
        format!("sort_order's names were one step off before Reach Workshop 0.5.1. This file now has the right ones for what the gametype already did, so the gametype is \
                 the same: {what}. If one should be different, change it now.")
    } else {
        format!("sort_order's names were one step off before Reach Workshop 0.5.1. This build used them as they're written: {what}. If the gametype should stay as it was, \
                 write that name instead.")
    })))
}

/// Updates a settings file that was just built with (backed up first). Says what changed, if it's worth knowing.
pub fn update(file: &Path) -> Option<String> {
    let all = String::from_utf8(fs::read(file).ok()?).ok()?;
    let start = all.len() - all.trim_start_matches('\u{feff}').len();
    let (text, note) = updated(&all[start..]).filter(|_| rvt::format() >= 2)?;
    backups::backup_files("update_settings", &[file.to_path_buf()]).ok()?;
    fs::write(file, all[..start].to_string() + &text).ok()?;
    note.map(|n| format!("{}: {n}", name(file)))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn format_1_gets_the_right_names() {
        let old = "{\n  // é \"sort_order\": \"descending\"\n  \"format_version\": 1, // the format\n  \"script\": {\"stats\": [{\"sort_order\": \"descending\"}, /* ü */ {\"sort_order\" : \"obsolete_2\"},\n    {\"sort_order\": 1}, {\"sort_order\": -1}, {\"name\": \"a \\\"sort_order\\\": \\\"descending\\\"\"}, {\"sort_order\": \"descending\"},]},\n}\n";
        let (new, note) = updated(old).unwrap();
        assert_eq!(new, old.replace("\"format_version\": 1", "\"format_version\": 2").replace("{\"sort_order\": \"descending\"}", "{\"sort_order\": \"ignored\"}")
                           .replace("\"obsolete_2\"", "\"descending\"").replace("-1", "\"unused\""));
        let note = note.unwrap();
        assert!(note.contains("\"descending\" became \"ignored\" (script.stats 0, 5)") && note.contains("\"obsolete_2\" became \"descending\" (script.stats 1)"), "{note}");
        assert!(updated(&new).is_none());
    }

    #[test]
    fn no_names_no_note() {
        assert_eq!(updated("{\"format_version\": 1, \"general\": {}}"), Some(("{\"format_version\": 2, \"general\": {}}".into(), None)));
        for fine in ["{}", "{\"general\": {}}", "{\"format_version\": 2, \"script\": {\"stats\": [{\"sort_order\": \"descending\"}]}}", "{\"script\": {\"stats\": [{\"sort_order\": 1}]}}", "[]", "{"] {
            assert_eq!(updated(fine), None, "{fine}");
        }
    }

    #[test]
    fn without_a_version() {
        let (new, note) = updated("{\r\n\t\"script\": {\"stats\": [{\"sort_order\": \"descending\"}]}\r\n}").unwrap();
        assert_eq!(new, "{\r\n\t\"format_version\": 2,\r\n\t\"script\": {\"stats\": [{\"sort_order\": \"descending\"}]}\r\n}");
        assert!(note.unwrap().contains("\"descending\" used to be saved as ignored (script.stats 0)"));
        // Only format 1 had this name.
        assert_eq!(updated("{\"script\": {\"stats\": [{\"sort_order\": \"obsolete_2\"}]}}").unwrap().0, "{\"format_version\": 2, \"script\": {\"stats\": [{\"sort_order\": \"descending\"}]}}");
    }
}
