//! Project files (*.reach.json): they tie a script and its settings to the gametype it builds into.
//!
//! The VS Code extension shows each one under Projects. The format is the extension's (vscode/reach-workshop/lib/project.js).
use crate::config;
use crate::re;
use crate::util::{Result, inside, posix, resolve, show, write_text};
use serde_json::{Value, json};
use std::path::Path;
use std::process::{Command, Stdio};

pub const PROJECT_SUFFIX: &str = ".reach.json";
pub const SETTINGS_SUFFIX: &str = ".reach-settings.json";

/// A project name that works as a file name (empty if nothing usable is left).
pub fn safe_name(name: &str) -> String {
    let kept = re!(r#"[<>:"/\\|?*\x00-\x1f]"#).replace_all(name, "");
    re!(r"\s+").replace_all(&kept, " ").trim().trim_end_matches(['.', ' ']).to_string()
}

/// How a project file stores a path: relative when it's inside the project's folder, else absolute.
fn portable(folder: &Path, p: &Path) -> String {
    let full = resolve(p);
    posix(&inside(&full, &resolve(folder)).unwrap_or(full))
}

pub struct Project<'a> {
    pub name: &'a str,
    pub variant: &'a Path,
    pub script: &'a Path,
    pub settings: &'a Path,
    pub output: &'a Path,
    pub inline_ifs: Option<bool>,
}
impl Project<'_> {
    pub fn write(&self, file: &Path) -> Result<()> {
        let at = |p| portable(file.parent().unwrap_or(file), p);
        let mut data = json!({"name": self.name, "variant": at(self.variant), "script": at(self.script), "settings": at(self.settings), "output": at(self.output)});
        if let Some(on) = self.inline_ifs {
            data["inline_ifs"] = on.into();
        }
        write_text(file, &(crate::util::dumps(&data, 2) + "\n"))
    }
}

/// Code.exe itself, not code.cmd: a batch file would misread folder names with characters such as & or %.
fn add_command(exe: &Path, folder: &Path) -> Command {
    let mut c = Command::new(exe);
    c.arg("--add").arg(folder).env_remove("ELECTRON_RUN_AS_NODE").stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
    c
}

/// Adds a folder to the VS Code window used last, as `code --add` does. Returns what happened.
pub fn add_to_vscode(folder: &Path) -> Value {
    let by_hand = format!("In VS Code: File > Add Folder to Workspace..., then pick {}", show(folder));
    let Some(exe) = config::vscode_exe() else {
        return json!({"added": false, "reason": "VS Code wasn't found on this PC.", "by_hand": by_hand});
    };
    match add_command(&exe, folder).spawn() {
        Err(e) => json!({"added": false, "reason": format!("VS Code didn't start: {e}"), "by_hand": by_hand}),
        Ok(_) => json!({"added": true, "note": format!("Sent to the VS Code window used last. If the folder isn't there: {by_hand}")}),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn vscode_gets_the_folder_as_one_argument() {
        let c = add_command(Path::new(r"C:\VS Code\Code.exe"), Path::new(r"C:\a & b\100%"));
        assert_eq!(c.get_args().collect::<Vec<_>>(), ["--add", r"C:\a & b\100%"]);
        assert!(c.get_envs().any(|(k, v)| k == "ELECTRON_RUN_AS_NODE" && v.is_none()), "it starts as VS Code, not as Node");
    }

    #[test]
    fn names() {
        assert_eq!(safe_name("  My:   \"Mode\" \t2. . "), "My Mode 2");
        assert_eq!(safe_name("???"), "");
    }
}
