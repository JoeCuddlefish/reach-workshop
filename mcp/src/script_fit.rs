//! Gives a gametype the scripted options, player traits, stats, HUD widgets and Forge labels a script uses.
//!
//! In ReachVariantTool these live in the gametype (the Script Editor's pages), not in the Megalo code: the code only refers to them by
//! number (script_widget[0], script_traits[2], script_option[1], player.script_stat[0]) or, for Forge labels, by number or name. A
//! script compiled into a gametype that lacks them fails ("no widgets are defined").
//!
//! plan() finds settings that make the script compile, trying in order:
//!   1. the gametype as it is (or with its scripted content cleared, for a fresh start from a stock gametype);
//!   2. a copy of the scripted content of a "donor" gametype the script already compiles into (exact names and values);
//!   3. blank, numbered placeholders for whatever the script uses that's missing.
//!
//! Every attempt is a real compile check; nothing is saved.
use crate::re;
use crate::rvt;
use crate::util::{At, Result, list, plain, show};
use regex::Regex;
use serde_json::{Map, Value, json};
use std::fs;
use std::path::{Path, PathBuf};

/// The parts of the settings' "script" section that belong to a script. Names and descriptions in these refer to "strings" by
/// index, so they always travel together.
const LISTS: [&str; 6] = ["options", "traits", "stats", "widgets", "forge_labels", "required_object_types"];

/// What a script refers to: how many widgets, trait sets, options and stats, and Forge labels by name or number.
#[derive(Default, Clone, Debug, PartialEq)]
struct Needs {
    widgets: usize,
    traits: usize,
    options: usize,
    stats: usize,
    label_names: Vec<String>,
    labels: usize,
}

fn needs(text: &str) -> Needs {
    let text = re!(r"(?s)--\[\[.*?\]\]").replace_all(text, "");
    let code = re!(r"--[^\n]*").replace_all(&text, "");
    let count = |re: &Regex| re.captures_iter(&code).filter_map(|c| c[1].parse::<usize>().ok()).max().map_or(0, |n| n + 1);
    let mut out = Needs {
        widgets: count(re!(r"\bscript_widget\s*\[\s*(\d+)\s*\]")),
        traits: count(re!(r"\bscript_traits\s*\[\s*(\d+)\s*\]")),
        options: count(re!(r"\bscript_option\s*\[\s*(\d+)\s*\]")),
        stats: count(re!(r"\bscript_stat\s*\[\s*(\d+)\s*\]")),
        ..Needs::default()
    };
    let with = re!(r#"\bwith\s+label\s+("[^"]*"|\d+)"#).captures_iter(&code);
    for c in with.chain(re!(r#"has_forge_label\s*\(\s*("[^"]*"|\d+)\s*\)"#).captures_iter(&code)) {
        if let Ok(n) = c[1].parse::<usize>() {
            out.labels = out.labels.max(n + 1);
        } else {
            let name = c[1].trim_matches('"').to_string();
            if !out.label_names.contains(&name) {
                out.label_names.push(name);
            }
        }
    }
    out
}

/// A gametype's scripted content, in the form of the settings' "script" section.
struct Data(Map<String, Value>);

impl Data {
    /// The script's parts of a gametype's settings, and its generic name (which is in the same strings).
    fn of(settings: &Value) -> Data {
        let section = &settings["script"];
        let mut d: Map<String, Value> = ["strings"].iter().chain(&LISTS).map(|k| (k.to_string(), section.get(*k).cloned().unwrap_or(json!([])))).collect();
        if let Some(n) = section["metadata_strings"].get("generic_name").filter(|n| !n.is_null()) {
            d.insert("generic_name".into(), n.clone());
        }
        Data(d)
    }

    /// Without its own content. The strings stay: the gametype's generic name is in them, and unused ones do no harm.
    fn cleared(&self) -> Data {
        let mut d: Map<String, Value> = LISTS.iter().map(|k| (k.to_string(), json!([]))).collect();
        d.insert("strings".into(), self.0["strings"].clone());
        Data(d)
    }

    fn len(&self, k: &str) -> usize {
        list(&self.0[k]).len()
    }
    fn push(&mut self, k: &str, v: Value) -> usize {
        let all = self.0[k].as_array_mut().expect("it's a list");
        all.push(v);
        all.len() - 1
    }
    fn counts(&self) -> Value {
        LISTS.iter().filter(|k| self.len(k) > 0).map(|k| (k.to_string(), json!(self.len(k)))).collect::<Map<_, _>>().into()
    }

    /// Adds blank, numbered entries for whatever's needed and missing. Counts what was added.
    fn add_placeholders(&mut self, need: &Needs, added: &mut Map<String, Value>) {
        let before: Vec<usize> = ["widgets", "traits", "options", "stats", "forge_labels"].iter().map(|k| self.len(k)).collect();
        let mut empty = None;
        let mut blank = |d: &mut Data| *empty.get_or_insert_with(|| d.push("strings", json!("")));
        while self.len("widgets") < need.widgets {
            self.push("widgets", json!({"position": 0}));
        }
        while self.len("traits") < need.traits {
            let name = self.push("strings", json!(format!("Traits {}", self.len("traits") + 1)));
            let v = json!({"name": name, "description": blank(self), "traits": {}});
            self.push("traits", v);
        }
        while self.len("options") < need.options {
            let (off, on) = (self.push("strings", json!("Off")), self.push("strings", json!("On")));
            let name = self.push("strings", json!(format!("Option {}", self.len("options") + 1)));
            let none = blank(self);
            self.push("options", json!({"type": "enum", "name": name, "description": none, "default_index": 0, "current_index": 0, "range": null,
                                        "values": [{"value": 0, "name": off, "description": none}, {"value": 1, "name": on, "description": none}]}));
        }
        while self.len("stats") < need.stats {
            let name = self.push("strings", json!(format!("Stat {}", self.len("stats") + 1)));
            self.push("stats", json!({"format": "number", "group_by_team": false, "name": name, "sort_order": 1})); // ignored, in any version of ReachVariantTool
        }
        let label = |name: Value| json!({"map_must_have_at_least": 0, "number": 0, "object_type": "none", "requires_assigned_team": false,
                                         "requires_number": false, "requires_object_type": false, "team": "none", "name": name});
        let have: Vec<Option<String>> = list(&self.0["forge_labels"]).iter().map(|l| string_text(&self.0["strings"], &l["name"])).collect();
        for name in need.label_names.iter().filter(|n| !have.contains(&Some(n.to_string()))) {
            let at = self.push("strings", json!(name));
            self.push("forge_labels", label(json!(at)));
        }
        while self.len("forge_labels") < need.labels {
            self.push("forge_labels", label(Value::Null));
        }
        for (k, was) in ["widgets", "traits", "options", "stats", "forge_labels"].iter().zip(before) {
            let more = self.len(k) - was;
            if more > 0 {
                let total = added.get(*k).and_then(Value::as_u64).unwrap_or(0) + more as u64;
                added.insert(k.to_string(), total.into());
            }
        }
    }

    /// The settings imports that give a gametype this content, in order. RVT applies "strings" before the lists that refer to them
    /// and won't drop a string still in use, so: empty the lists, then set the strings, then fill the lists.
    fn imports(&self) -> Vec<Value> {
        let mut strings = json!({"strings": self.0["strings"]});
        if let Some(n) = self.0.get("generic_name") { // the base gametype's name ("Slayer")
            strings["metadata_strings"] = json!({"generic_name": n});
        }
        let lists = |of: &dyn Fn(&str) -> Value| LISTS.iter().map(|k| (k.to_string(), of(k))).collect::<Map<_, _>>();
        vec![json!({"script": lists(&|_| json!([]))}), json!({"script": strings}), json!({"script": lists(&|k| self.0[k].clone())})]
    }
}

/// A string table entry is plain text (every language the same) or one text per language.
pub fn string_text(strings: &Value, index: &Value) -> Option<String> {
    let entry = strings.get(index.as_u64()? as usize)?;
    entry.as_str().or(entry["english"].as_str()).map(str::to_string)
}

/// How a script can be made to fit. `imports`: the settings to import first.
pub struct Plan {
    pub fits: bool,
    pub source: Option<&'static str>,
    pub donor: Option<String>,
    pub imports: Vec<Value>,
    pub added: Value,
    pub errors: Value,
}

pub fn plan(variant: &Path, script: &Path, donors: &[PathBuf], clear: bool) -> Result<Plan> {
    let text = crate::util::lines_as_lf(&String::from_utf8_lossy(&fs::read(script).at(script)?));
    let check = |imports: &[Value]| -> Result<(bool, Value)> {
        let r = rvt::Apply { settings: imports.to_vec(), script: Some(script), inline_ifs: Some(false), ..Default::default() }.to(variant)?;
        Ok((r.ok, r.report["compile"].get("errors").cloned().unwrap_or(json!([]))))
    };
    let fits = |source, donor, imports, added| Plan { fits: true, source: Some(source), donor, imports, added, errors: json!([]) };

    let current = Data::of(&rvt::export_settings(variant)?.0);
    let mut start = if clear { current.cleared() } else { current };
    let imports = if clear { start.imports() } else { vec![] };
    let (ok, first_errors) = check(&imports)?;
    if ok {
        return Ok(fits(if clear { "cleared" } else { "as_is" }, None, imports, json!({})));
    }
    for donor in donors {
        let Ok((settings, _)) = rvt::export_settings(donor) else { continue };
        let data = Data::of(&settings);
        if check(&data.imports())?.0 {
            return Ok(fits("donor", Some(show(donor)), data.imports(), data.counts()));
        }
    }

    let (need, mut added, mut errors) = (needs(&text), Map::new(), json!([]));
    start.add_placeholders(&need, &mut added);
    for _ in 0..3 {
        let (ok, wrong) = check(&start.imports())?;
        if ok {
            return Ok(fits("placeholders", None, start.imports(), added.into()));
        }
        // Forge labels by number that the text scan missed: the compiler names the highest.
        let more = list(&wrong).iter().filter_map(|e| crate::util::found(re!(r"Forge label with index (\d+)"), &plain(&e["message"]))?.parse::<usize>().ok()).max();
        errors = wrong;
        let Some(highest) = more else { break };
        start.add_placeholders(&Needs { labels: highest + 1, ..Default::default() }, &mut added);
    }
    Ok(Plan { fits: false, source: None, donor: None, imports: vec![], added: json!({}), errors: if list(&errors).is_empty() { first_errors } else { errors } })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn what_a_script_needs() {
        let n = needs("-- script_widget[9]\n--[[ script_traits[7]\n]] alias w = script_widget[ 2 ]\nscript_option[0] my_script_stat[4] script_stat[1]\n\
                       for each object with label \"a\" do for each object with label 3 do x.has_forge_label( \"b\" ) x.has_forge_label(\"a\")");
        assert_eq!(n, Needs { widgets: 3, traits: 0, options: 1, stats: 2, label_names: vec!["a".into(), "b".into()], labels: 4 });
    }

    #[test]
    fn placeholders_only_for_what_is_missing() {
        let mut d = Data::of(&json!({"script": {"strings": [{"english": "zone"}, "x"], "widgets": [{"position": 3}], "forge_labels": [{"name": 0}]}}));
        let mut added = Map::new();
        d.add_placeholders(&Needs { widgets: 2, traits: 1, options: 0, stats: 0, label_names: vec!["zone".into(), "new".into()], labels: 3 }, &mut added);
        assert_eq!(Value::from(added), json!({"widgets": 1, "traits": 1, "forge_labels": 2}));
        assert_eq!(list(&d.0["forge_labels"]).iter().map(|l| l["name"].clone()).collect::<Vec<_>>(), [json!(0), json!(4), Value::Null]);
        assert_eq!(d.0["strings"], json!([{"english": "zone"}, "x", "Traits 1", "", "new"]));
    }
}
