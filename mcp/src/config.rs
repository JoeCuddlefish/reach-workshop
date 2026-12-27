//! Where the tools and MCC's folders are. Every place can be changed with an environment variable.
use crate::re;
use crate::util::{entries, env, key, modified, name, path, resolve, show, which};
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;
use std::time::SystemTime;
use windows_sys::Win32::System::Registry::{HKEY_CURRENT_USER, RRF_RT_REG_DWORD, RRF_RT_REG_SZ, RegGetValueW};

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Gametypes,
    Maps,
}
use Kind::*;
impl Kind {
    pub fn parse(text: &str) -> Option<Kind> {
        match text {
            "gametypes" => Some(Gametypes),
            "maps" => Some(Maps),
            _ => None,
        }
    }
    pub fn name(self) -> &'static str {
        if self == Gametypes { "gametypes" } else { "maps" }
    }
}

/// The Reach Workshop folder: the one above this program that has setup.cmd in it.
pub fn root() -> &'static Path {
    static ROOT: OnceLock<PathBuf> = OnceLock::new();
    ROOT.get_or_init(|| {
        let exe = resolve(std::env::current_exe().unwrap_or_default());
        exe.ancestors().skip(1).find(|d| d.join("setup.cmd").is_file()).or(exe.parent()).unwrap_or(&exe).to_path_buf()
    })
}
fn place(variable: &str, default: impl FnOnce() -> PathBuf) -> PathBuf {
    env(variable).map(|v| path(&v)).unwrap_or_else(default)
}

/// This program, where setup puts it. AI apps and the VS Code extension (lib/server.js) start it from there.
pub fn server_exe() -> PathBuf {
    root().join("build").join("reach-workshop.exe")
}
pub fn rvt_exe() -> PathBuf {
    place("RVT_EXE", || root().join(r"build\rvt\ReachVariantTool.exe"))
}
/// The Qt files that a ReachVariantTool built with tools/build-rvt.cmd needs.
pub fn qt_bin() -> PathBuf {
    place("RVT_QT_BIN", || root().join(r"deps\Qt\bin"))
}
pub fn workspace() -> PathBuf {
    place("RVT_MCP_WORKSPACE", || root().join("workspace"))
}
pub fn backup_dir() -> PathBuf {
    place("RVT_MCP_BACKUP_DIR", || root().join("backups"))
}
/// The String Editor's source, if it's here: its list of protected files comes first.
pub fn string_editor() -> PathBuf {
    place("RVT_STRING_EDITOR", || root().join(r"src\strings\ReachStringEditor.py"))
}
pub fn profile() -> PathBuf {
    place("USERPROFILE", || std::env::home_dir().unwrap_or_default())
}
pub fn locallow() -> PathBuf {
    profile().join(r"AppData\LocalLow\MCC")
}
/// Reach Workshop's own files next to MCC's.
pub fn notes() -> PathBuf {
    profile().join(r"AppData\LocalLow\Reach Workshop")
}
/// Setup writes its own folder here, so the VS Code extension finds it whatever is open (lib/toolsFolder.js).
pub fn folder_note() -> PathBuf {
    notes().join("folder.txt")
}

// --- MCC -------------------------------------------------------------------------------------------

fn steam() -> PathBuf {
    PathBuf::from(r"C:\Program Files (x86)\Steam")
}

fn wide(s: &str) -> Vec<u16> {
    s.encode_utf16().chain([0]).collect()
}
/// A text from the current user's part of the registry.
pub fn registry_text(folder: &str, value: &str) -> Option<String> {
    let (mut data, mut size) = ([0u16; 2048], 4096u32);
    let code = unsafe { RegGetValueW(HKEY_CURRENT_USER, wide(folder).as_ptr(), wide(value).as_ptr(), RRF_RT_REG_SZ, std::ptr::null_mut(), data.as_mut_ptr().cast(), &mut size) };
    (code == 0).then(|| String::from_utf16_lossy(&data[..(size as usize / 2).saturating_sub(1)])).filter(|t| !t.is_empty())
}
pub fn registry_number(folder: &str, value: &str) -> Option<u32> {
    let (mut data, mut size) = (0u32, 4u32);
    let code = unsafe { RegGetValueW(HKEY_CURRENT_USER, wide(folder).as_ptr(), wide(value).as_ptr(), RRF_RT_REG_DWORD, std::ptr::null_mut(), (&raw mut data).cast(), &mut size) };
    (code == 0).then_some(data)
}

/// Every Steam library folder on this PC, from Steam's own list.
fn steam_libraries() -> Vec<PathBuf> {
    let mut out = Vec::new();
    for root in [Some(steam()), registry_text(r"Software\Valve\Steam", "SteamPath").map(|p| path(&p))].into_iter().flatten() {
        let Ok(data) = fs::read(root.join(r"steamapps\libraryfolders.vdf")) else { continue };
        out.push(root);
        out.extend(re!(r#""path"\s+"([^"]+)""#).captures_iter(&String::from_utf8_lossy(&data)).map(|c| path(&c[1].replace(r"\\", r"\"))));
    }
    out
}

/// MCC's folder: MCC_INSTALL, then every Steam library, then the Xbox app's folder on any drive.
pub fn mcc_install() -> Option<PathBuf> {
    let mcc = |library: PathBuf| library.join(r"steamapps\common\Halo The Master Chief Collection");
    let there = |p: &PathBuf| p.join("haloreach").is_dir();
    env("MCC_INSTALL").map(|p| path(&p)).filter(there)
        .or_else(|| Some(mcc(steam())).filter(there))
        .or_else(|| steam_libraries().into_iter().map(mcc).find(there))
        .or_else(|| ('C'..='Z').map(|d| PathBuf::from(format!(r"{d}:\XboxGames\Halo- The Master Chief Collection\Content"))).find(there))
}

/// The Halo: Reach Editing Kit's folder, once its files are extracted.
pub fn editing_kit() -> Option<PathBuf> {
    let places = match env("REACH_EDITING_KIT") {
        Some(p) => vec![path(&p)],
        None => [steam()].into_iter().chain(steam_libraries()).map(|l| l.join(r"steamapps\common\HREK")).collect(),
    };
    places.into_iter().find(|p| p.join(r"data\multiplayer\megalo").is_dir())
}

/// Built-in: the folder MCC lists before Saved.
pub fn builtin_folder(kind: Kind) -> Option<PathBuf> {
    Some(mcc_install()?.join("haloreach").join(if kind == Gametypes { "game_variants" } else { "map_variants" }))
}

/// Every LocalFiles/<xuid>/HaloReach on this PC. Other games' folders (Halo3, Halo4…) can be next to it.
fn reach_folders() -> Vec<PathBuf> {
    entries(&locallow().join("LocalFiles")).into_iter().filter(|d| d.is_dir()).filter_map(|profile| {
        [profile.clone()].into_iter().chain(entries(&profile)).map(|d| d.join("HaloReach")).find(|d| d.is_dir())
    }).collect()
}

fn sub(kind: Kind) -> &'static str {
    if kind == Gametypes { "GameType" } else { "Map" }
}

/// The user's saved content: LocalLow/MCC/LocalFiles/<xuid>/HaloReach/(GameType|Map). With more than one profile on this PC, the
/// one MCC saved something in last.
pub fn saved_folder(kind: Kind) -> Option<PathBuf> {
    let last_used = |reach: &PathBuf| {
        [reach.clone(), reach.join("GameType"), reach.join("Map"), reach.with_file_name("PlaylistVariants.json")].iter().filter_map(|p| modified(p).ok()).max().unwrap_or(SystemTime::UNIX_EPOCH)
    };
    let mut best: Option<(SystemTime, PathBuf)> = None;
    for reach in reach_folders() {
        let when = last_used(&reach);
        if best.as_ref().is_none_or(|(t, _)| when > *t) {
            best = Some((when, reach));
        }
    }
    best.map(|(_, reach)| reach.join(sub(kind)))
}

/// The user's Xbox ID, from the name of their Local Files folder.
pub fn player_xuid() -> Option<u64> {
    let saved = saved_folder(Gametypes)?;
    let profile = saved.ancestors().find(|p| p.parent().is_some_and(|up| name(up) == "LocalFiles"))?;
    Some(name(profile)).filter(|n| re!("^[0-9a-fA-F]{16}$").is_match(n)).and_then(|n| u64::from_str_radix(&n, 16).ok())
}

pub fn downloaded_folder(kind: Kind) -> PathBuf {
    locallow().join(r"Temporary\UserContent\HaloReach").join(sub(kind))
}
pub fn hot_reload_folder() -> PathBuf {
    locallow().join(r"Temporary\HaloReach\HotReload")
}

/// The folders there are to look in for gametypes or maps, by name.
pub fn locations(kind: Kind) -> Vec<(&'static str, PathBuf)> {
    [("built_in", builtin_folder(kind)), ("saved", saved_folder(kind)), ("downloaded", Some(downloaded_folder(kind)))].into_iter()
        .filter_map(|(n, p)| p.filter(|p| p.is_dir()).map(|p| (n, p))).collect()
}

/// VS Code's command for the command line.
pub fn code_command() -> Option<PathBuf> {
    which("code.cmd").or_else(|| which("code"))
}
/// VS Code's Code.exe.
pub fn vscode_exe() -> Option<PathBuf> {
    if let Some(p) = env("REACH_VSCODE_EXE") {
        return Some(path(&p)).filter(|p| p.is_file());
    }
    let near = code_command().and_then(|c| Some(resolve(c).parent()?.parent()?.join("Code.exe")));
    let usual = [("LOCALAPPDATA", r"Programs\Microsoft VS Code\Code.exe"), ("ProgramFiles", r"Microsoft VS Code\Code.exe")];
    near.into_iter().chain(usual.iter().filter_map(|(root, rest)| Some(path(&env(root)?).join(rest)))).find(|p| p.is_file())
}

/// Whether a folder is one of these.
pub fn among(folder: &Path, others: &[PathBuf]) -> bool {
    others.iter().any(|o| key(o) == key(folder))
}

pub fn missing_rvt() -> String {
    format!("ReachVariantTool.exe was not found at {}. Run setup.cmd in {} to download it, or set the RVT_EXE environment variable.", show(rvt_exe()), show(root()))
}
