//! Checks what Reach Workshop needs on this PC, gets what's missing, and updates Reach Workshop itself.
//!
//!   setup.cmd            check, then ask before downloading or installing anything
//!   setup.cmd --check    only check; changes nothing
//!   setup.cmd --yes      don't ask
//!
//! Downloads go inside this folder: ReachVariantTool (build/rvt), Halo Map Studio and the script reference for AI (rvt-ai-docs). Programs are
//! pinned to a version and checked against its SHA-256 before they're unpacked.
//!
//! Updates come from the newest release on GitHub. Only files in the release are replaced, and the old ones are backed up first. A Git copy is
//! left alone.
//!
//! The first versions couldn't update themselves, so some people have an old copy in another folder that VS Code or an AI app still uses. Setup
//! switches those to this copy, and brings the old backups over. It never deletes the old folder. And versions before 0.5.0 ran on Python: setup
//! switches apps from that too.
use crate::config::{self, Kind, code_command, root, server_exe};
use crate::util::{At, Done, Error, Result, TempDir, copy_file, entries, env, files_below, first_chars, found, has_suffix, hex, inside, key, last_chars, name, path, plain, random_hex, read_text, resolve, run, same,
                  show, stem, which, write_text};
use crate::{VERSION, backups, bail, jsonc, mapstudio, package, re, rvt};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::cell::RefCell;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::Command;

/// Where something is downloaded from, and its SHA-256.
struct Source {
    url: &'static str,
    sha: Option<&'static str>,
}
const RVT: Source = Source {
    url: "https://github.com/JoeCuddlefish/ReachVariantEditor/releases/download/v2.3.4-hotreload.3/ReachVariantTool-v2.3.4-hotreload.3.zip",
    sha: Some("a7cf1292efaace373081b85b801fead7cb2f860be0e896c6485a0826792b7abf"),
};
const STUDIO: Source = Source {
    url: "https://github.com/Sopitive/HaloMapStudio/releases/download/v1.8.0/HaloMapStudio-1.8.0-windows-x64.zip",
    sha: Some("5bc2a6e54b38f5523394dfc7d58198cfd38d61ea7c98bb9d02bf82609deb9b68"),
};
/// Text only, always the newest.
const DOCS: Source = Source { url: "https://github.com/JoeCuddlefish/rvt-ai-docs/archive/refs/heads/main.zip", sha: None };
const RELEASES: Source = Source { url: "https://api.github.com/repos/JoeCuddlefish/reach-workshop/releases?per_page=20", sha: None };
/// The whole folder, with this program in it. {tag} is the release's.
const RELEASE_ZIP: Source = Source { url: "https://github.com/JoeCuddlefish/reach-workshop/releases/download/{tag}/ReachWorkshop.zip", sha: None };

const EXTENSION: &str = "joecuddlefish.reach-workshop";
const RUNTIME: &str = "https://aka.ms/vs/17/release/vc_redist.x64.exe";
/// Set for the new version's setup, when the old one starts it after an update.
const UPDATED_FROM: &str = "REACH_SETUP_UPDATED_FROM";

type Version = [u32; 3];
/// [1, 2, 3] from "v1.2.3-beta.1" or __version__ = "1.2.3".
fn version_in(text: &str) -> Option<Version> {
    let m = re!(r"(\d+)\.(\d+)\.(\d+)").captures(text)?;
    Some([1, 2, 3].map(|i| m[i].parse().unwrap_or(0)))
}
fn dotted(v: Version) -> String {
    v.map(|n| n.to_string()).join(".")
}

pub struct Options {
    pub check: bool,
    pub yes: bool,
}

fn show_line(ok: bool, what: &str, detail: &str) {
    println!("  [{}] {what}: {detail}", if ok { "ok" } else { "  " });
}
/// Prints what's about to happen, on the line that its result goes on too.
fn doing(what: &str) {
    print!("  {what}... ");
    let _ = io::stdout().flush();
}
fn ask(question: &str) -> bool {
    print!("{question} [Y/n] ");
    let _ = io::stdout().flush();
    let mut line = String::new();
    matches!(io::stdin().read_line(&mut line), Ok(n) if n > 0) && ["", "y", "yes"].contains(&line.trim().to_lowercase().as_str())
}

// --- downloading ----------------------------------------------------------------------------------

/// One of Windows' own programs, whatever else is on PATH.
fn windows(program: &str) -> Command {
    Command::new(path(&env("SystemRoot").unwrap_or(r"C:\Windows".into())).join("System32").join(program))
}
fn finish(cmd: &mut Command, seconds: u64) -> Result<Done> {
    let what = name(Path::new(cmd.get_program()));
    run(cmd, seconds).map_err(|e| Error::from(format!("{what} didn't start: {e}")))?.ok_or_else(|| format!("{what} took longer than {seconds} seconds").into())
}

/// The proxy set in Windows, which curl doesn't look for itself.
fn proxy() -> Option<String> {
    const SETTINGS: &str = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings";
    if ["HTTPS_PROXY", "https_proxy", "ALL_PROXY"].iter().any(|v| env(v).is_some()) || config::registry_number(SETTINGS, "ProxyEnable") != Some(1) {
        return None;
    }
    let all = config::registry_text(SETTINGS, "ProxyServer")?;
    all.split(';').find_map(|p| p.strip_prefix("https=")).or(Some(all.as_str()).filter(|p| !p.contains('='))).map(str::to_string)
}

/// Downloads with Windows' own curl.
fn download(source: &Source, tag: &str, to: &Path, seconds: u64) -> Result<()> {
    // Tests get everything from a folder: a JSON file says what to use instead of each address.
    let tests: Value = env("REACH_TEST_SOURCES").and_then(|f| serde_json::from_str(&read_text(&path(&f)).ok()?).ok()).unwrap_or_default();
    let url = tests[source.url].as_str().unwrap_or(source.url).replace("{tag}", tag);
    let get = |more: &[&str]| {
        let mut c = windows("curl.exe");
        c.args(["-fsSL", "--connect-timeout", "20", "--speed-limit", "1", "--speed-time", "60", "--retry", "2"]).args(more);
        proxy().iter().for_each(|p| { c.args(["--proxy", p]); });
        finish(c.arg("-o").arg(to).arg(&url), seconds)
    };
    let mut done = get(&["--ssl-revoke-best-effort"])?;
    if done.code == 2 { // an old Windows, whose curl doesn't know that
        done = get(&[])?;
    }
    if done.code != 0 {
        bail!("{}", re!(r"^curl: \(\d+\) ").replace(done.err.trim().lines().last().unwrap_or("the download failed"), ""));
    }
    if source.sha.is_some_and(|sha| fs::read(to).is_ok_and(|d| hex(&Sha256::digest(d)) != sha)) {
        bail!("{url} isn't the expected file (its checksum is different), so it wasn't used.");
    }
    Ok(())
}

fn copy_tree(from: &Path, to: &Path) -> Result<()> {
    for f in files_below(from) {
        let target = to.join(inside(&f, from).unwrap_or_default());
        fs::create_dir_all(target.parent().unwrap_or(to)).at(&target)?;
        if fs::read(&target).is_ok_and(|old| fs::read(&f).is_ok_and(|new| new == old)) {
            continue; // it may be in use
        }
        if let Err(e) = copy_file(&f, &target) {
            // A program that's running can't be replaced, only renamed.
            if !target.is_file() || !has_suffix(&target, &[".exe"]) || fs::rename(&target, out_of_the_way(&target)).is_err() {
                return Err(e);
            }
            copy_file(&f, &target)?;
        }
    }
    Ok(())
}

/// Downloads a zip, checks it, and puts the folder that has `holds` in it at `target`.
fn fetch(source: &Source, tag: &str, target: &Path, holds: &str) -> Result<()> {
    let tmp = TempDir::new("reach-setup-")?;
    let (archive, out) = (tmp.0.join("download.zip"), tmp.0.join("out"));
    download(source, tag, &archive, 3600)?;
    fs::create_dir(&out).at(&out)?;
    if finish(windows("tar.exe").arg("-xf").arg(&archive).arg("-C").arg(&out), 600)?.code != 0 {
        bail!("the download is damaged, so it wasn't used");
    }
    let found = files_below(&out).into_iter().filter(|f| name(f).eq_ignore_ascii_case(holds)).min_by_key(|f| f.components().count());
    copy_tree(found.as_deref().and_then(Path::parent).ok_or_else(|| Error::from(format!("{holds} isn't in {}.", source.url)))?, target)
}

// --- updating -------------------------------------------------------------------------------------

/// The newest release and its tag. Betas count: the /latest address would leave them out.
fn newest_release() -> Result<(Version, String)> {
    let tmp = TempDir::new("reach-setup-")?;
    let file = tmp.0.join("releases.json");
    download(&RELEASES, "", &file, 15)?;
    let releases: Value = serde_json::from_str(&read_text(&file)?)?;
    crate::util::list(&releases).iter().filter(|r| r["draft"] != true).filter_map(|r| r["tag_name"].as_str()).filter_map(|t| Some((version_in(t)?, t.to_string())))
        .max_by_key(|(v, _)| *v).ok_or_else(|| "no releases found".into())
}

/// Where a program that's running goes when a new one takes its place: Windows doesn't let it be replaced or deleted, only renamed.
fn out_of_the_way(exe: &Path) -> PathBuf {
    exe.with_file_name(format!("{}.old-{}.exe", stem(exe), &random_hex()[..8]))
}
/// Deletes programs that were replaced while they ran, if they've stopped.
pub fn delete_replaced() {
    for f in [r"build", r"build\rvt"].iter().flat_map(|d| entries(&root().join(d))).filter(|f| re!(r"^(reach-workshop|ReachVariantTool)\.old-[0-9a-f]+\.exe$").is_match(&name(f))) {
        let _ = fs::remove_file(f);
    }
}

/// A file that was replaced, and how to undo it.
enum Undo {
    New(PathBuf),
    Changed(PathBuf, Vec<u8>),
    Renamed(PathBuf, PathBuf),
}
impl Undo {
    fn undo(&self) -> io::Result<()> {
        match self {
            Undo::New(f) => fs::remove_file(f).or_else(|e| if f.exists() { Err(e) } else { Ok(()) }),
            Undo::Changed(f, old) => fs::write(f, old),
            Undo::Renamed(from, to) => fs::rename(to, from),
        }
    }
    fn file(&self) -> &Path {
        match self {
            Undo::New(f) | Undo::Changed(f, _) | Undo::Renamed(f, _) => f,
        }
    }
}

/// Copies every file in `new` over the ones in `to`, all or nothing. Returns how many changed, and the backup's id if any were replaced.
fn replace_files(new: &Path, to: &Path) -> Result<(usize, Option<String>)> {
    let mut changed = Vec::new();
    for f in files_below(new) {
        let target = to.join(inside(&f, new).unwrap_or_default());
        let (data, old) = (fs::read(&f).at(&f)?, fs::read(&target).ok());
        if old.as_ref() != Some(&data) {
            changed.push((target, data, old));
        }
    }
    let backup = backups::backup_existing("update", &changed.iter().map(|(t, ..)| t.clone()).collect::<Vec<_>>())?;
    let mut done: Vec<Undo> = Vec::new();
    let mut all = || -> Result<()> {
        for (target, data, old) in &changed {
            fs::create_dir_all(target.parent().unwrap_or(to)).at(target)?;
            if old.is_some() && crate::util::has_suffix(target, &[".exe"]) {
                let aside = out_of_the_way(target);
                fs::rename(target, &aside).at(target)?;
                done.push(Undo::Renamed(target.clone(), aside));
                done.push(Undo::New(target.clone()));
            } else {
                done.push(old.clone().map_or_else(|| Undo::New(target.clone()), |o| Undo::Changed(target.clone(), o)));
            }
            fs::write(target, data).at(target)?;
        }
        Ok(())
    };
    if let Err(e) = all() {
        for u in done.iter().rev() {
            if let Err(e) = u.undo().or_else(|e| if matches!(u, Undo::Changed(f, old) if fs::read(f).is_ok_and(|now| now == *old)) { Ok(()) } else { Err(e) }) {
                println!("\n  Couldn't put back {}: {e}. It's in backup {}.", show(u.file()), backup.as_deref().unwrap_or("(none)"));
            }
        }
        return Err(e);
    }
    Ok((changed.len(), backup))
}

/// Replaces this folder's Reach Workshop files with a release's.
fn update(version: Version, tag: &str) -> Result<(usize, Option<String>)> {
    let tmp = TempDir::new("reach-update-")?;
    let new = tmp.0.join("new");
    fetch(&RELEASE_ZIP, tag, &new, "setup.cmd")?;
    let program = finish(Command::new(new.join(r"build\reach-workshop.exe")).arg("--version"), 60);
    if !program.is_ok_and(|p| version_in(&p.out) == Some(version)) || !new.join(r"vscode\reach-workshop\package.json").is_file() {
        bail!("the download isn't a complete Reach Workshop {}, so it wasn't used", dotted(version));
    }
    replace_files(&new, root())
}

/// Shows whether there's a newer version, and updates if wanted. Returns the new setup's exit code, or None if not updated.
fn offer_update(o: &Options) -> Option<i32> {
    const NAME: &str = "Reach Workshop";
    if let Some(from) = env(UPDATED_FROM) {
        show_line(true, NAME, &format!("updated from {from} to {VERSION}"));
        return None;
    }
    let (version, tag) = match newest_release() {
        Ok(r) => r,
        Err(e) => {
            show_line(true, NAME, &format!("{VERSION} (couldn't check for a newer version: {e})"));
            return None;
        }
    };
    if Some(version) <= version_in(VERSION) {
        show_line(true, NAME, &format!("{VERSION}, the newest version"));
        return None;
    }
    let newer = dotted(version);
    if root().join(".git").exists() {
        show_line(true, NAME, &format!("{VERSION}. {newer} is out: this is a Git copy, so get it with  git pull"));
        return None;
    }
    show_line(false, NAME, &format!("{VERSION}. {newer} is out"));
    if o.check || !(o.yes || ask(&format!("\nUpdate to {newer} now, with anything else it needs? Your own files stay."))) {
        return None;
    }
    doing("Updating");
    match update(version, &tag) {
        Err(e) => {
            println!("didn't work, so this is still {VERSION}: {e}\n");
            None
        }
        Ok((count, backup)) => {
            println!("done: {count} files{}", backup.map(|b| format!(". The old ones are in backup {b}")).unwrap_or_default());
            // The new version's own setup does the rest: it knows what that version needs.
            let done = Command::new(server_exe()).args(["setup", "--yes"]).env(UPDATED_FROM, VERSION).status();
            Some(done.ok().and_then(|s| s.code()).unwrap_or(1))
        }
    }
}

// --- what it needs ----------------------------------------------------------------------------------

/// What's wrong, or None.
type Problem = Option<String>;

struct Part {
    name: &'static str,
    purpose: &'static str,
    problem: fn() -> Problem,
    fix: fn() -> Result<()>,
    needed: bool,
}

fn rvt_missing() -> Problem {
    if !config::rvt_exe().is_file() {
        return Some("Reach Workshop's own version isn't downloaded yet; one you installed yourself stays as it is".into());
    }
    match finish(rvt::command().arg("--help"), 60) {
        Ok(d) if d.code == 0 => None,
        Ok(d) => Some(format!("it's there but doesn't start (code {}). Install the Microsoft Visual C++ runtime: {RUNTIME}", d.code as u32)),
        Err(e) => Some(e.message),
    }
}
/// An older one still works, except for what was wrong in it. One of their own (RVT_EXE) is theirs to update.
fn rvt_problem() -> Problem {
    rvt_missing().or_else(|| (env("RVT_EXE").is_none() && rvt::format() < rvt::NEWEST_FORMAT)
        .then(|| "there's a newer version, which has the right names for a scripted stat's sort order in settings files".into()))
}
fn extension_problem() -> Problem {
    let wanted = || -> Result<Value> { Ok(serde_json::from_str::<Value>(&read_text(&root().join(r"vscode\reach-workshop\package.json"))?)?["version"].take()) };
    let want = wanted().map(|v| plain(&v)).unwrap_or_default();
    let listed = finish(Command::new(code_command()?).args(["--list-extensions", "--show-versions"]), 120).map(|d| d.out).unwrap_or_default();
    match listed.lines().filter_map(|l| l.split_once('@')).find(|(id, _)| id.eq_ignore_ascii_case(EXTENSION)) {
        Some((_, have)) if have.trim() == want => None,
        Some((_, have)) => Some(format!("version {} is installed, this is {want}", have.trim())),
        None => Some("not installed yet".into()),
    }
}
fn install_extension() -> Result<()> {
    let tmp = TempDir::new("reach-setup-")?;
    let file = package::build(&tmp.0)?;
    let code = code_command().ok_or("VS Code wasn't found")?;
    let done = finish(Command::new(code).arg("--install-extension").arg(file).arg("--force"), 300)?;
    if done.code != 0 {
        bail!("{}", last_chars((done.out + &done.err).trim(), 300));
    }
    Ok(())
}
fn missing_docs() -> Problem {
    (!root().join(r"rvt-ai-docs\llms.txt").is_file()).then(|| "not downloaded yet".into())
}
fn get_docs() -> Result<()> {
    fetch(&DOCS, "", &root().join("rvt-ai-docs"), "llms.txt")
}

fn parts() -> Vec<Part> {
    let mut all = vec![
        Part { name: "ReachVariantTool", purpose: "reads, edits and compiles gametypes", problem: rvt_problem, needed: true,
               fix: || fetch(&RVT, "", config::rvt_exe().parent().unwrap_or(root()), "ReachVariantTool.exe") },
        Part { name: "Halo Map Studio", purpose: "object names, ground height and pictures for maps", problem: || mapstudio::find_exe().err().map(|_| "not downloaded yet".into()), needed: false,
               fix: || fetch(&STUDIO, "", &root().join("Halo Map Studio"), "hms-app.exe") },
        Part { name: "Script reference", purpose: "what AI looks up to write scripts", problem: missing_docs, fix: get_docs, needed: false },
    ];
    if code_command().is_some() {
        all.insert(1, Part { name: "VS Code extension", purpose: "the Reach sidebar and editors", problem: extension_problem, fix: install_extension, needed: false });
    }
    all
}

fn workspace_file() -> PathBuf {
    root().join("Reach Workshop.code-workspace")
}
/// A file that opens this folder in VS Code. VS Code keeps every folder people add in it, so it's only made if it isn't there.
fn make_workspace() -> Result<()> {
    if workspace_file().exists() { Ok(()) } else { write_text(&workspace_file(), "{\n\t\"folders\": [\n\t\t{\n\t\t\t\"path\": \".\"\n\t\t}\n\t]\n}\n") }
}
/// Tells the VS Code extension where this folder is.
fn note_folder() -> Result<()> {
    fs::create_dir_all(config::notes()).at(&config::notes())?;
    fs::write(config::folder_note(), show(root())).at(&config::folder_note())
}

// --- Claude Code --------------------------------------------------------------------------------------

/// Runs a  claude mcp  command, away from this folder so only what counts everywhere is seen. None if Claude Code isn't there.
fn claude(args: &[&str]) -> Option<Result<Done>> {
    Some(finish(Command::new(which("claude")?).arg("mcp").args(args).current_dir(std::env::temp_dir()), 60))
}

thread_local!(static CLAUDE_HAS: RefCell<Option<String>> = const { RefCell::new(None) });

/// What Claude Code says about its rvt server; "" if it has none.
fn claude_has() -> String {
    CLAUDE_HAS.with(|c| c.borrow_mut().get_or_insert_with(|| claude(&["get", "rvt"]).and_then(Result::ok).filter(|d| d.code == 0).map(|d| d.out).unwrap_or_default()).clone())
}

/// The copy that Claude Code starts in every folder, and whether it does with Python.
fn claude_uses() -> Option<(String, bool)> {
    let said = claude_has();
    let after = |re| found(re, &said).unwrap_or_default().trim().trim_matches('"').to_string();
    let (scope, command, args) = (after(re!(r"(?m)^\s*Scope:(.*)$")), after(re!(r"(?m)^\s*Command:(.*)$")), after(re!(r"(?m)^\s*Args:(.*)$")));
    if !scope.contains("User config") {
        return None;
    }
    copy_in(&command).filter(|(_, python)| !python).or_else(|| copy_in(&args))
}

fn add_to_claude() -> Result<Done> {
    CLAUDE_HAS.take();
    claude(&["add", "--scope", "user", "rvt", "--", &show(server_exe())]).ok_or("Claude Code wasn't found")?
}

/// Claude Code finds the tools by itself in this folder. This is for every other folder. Returns whether it's connected there.
fn offer_claude() -> bool {
    if which("claude").is_none() {
        return false;
    }
    if !claude_has().is_empty() {
        return true;
    }
    if !ask("\nUse the tools in Claude Code in every folder, not only this one?") {
        return false;
    }
    match add_to_claude() {
        Ok(d) if d.code == 0 => {
            println!("  Connected. Start a new chat to use them.");
            true
        }
        Ok(d) => {
            println!("  That didn't work: {}", first_chars(if d.err.is_empty() { &d.out } else { &d.err }.trim(), 300));
            false
        }
        Err(e) => {
            println!("  Couldn't ask Claude Code: {e}");
            false
        }
    }
}

// --- old copies ---------------------------------------------------------------------------------

/// What a Reach Workshop folder has in it by itself. Anything else in an old one is the user's.
const OWN: [&str; 20] = [".claude", ".gitattributes", ".gitignore", ".mcp.json", ".vscode", "agents.md", "claude.md", "features.md", "license.md", "readme.md", "third-party.md", "docs", "mcp", "rvt-cmake",
                         "setup.cmd", "tools", "vscode", "build", "deps", "backups"];
const OWN_DOWNLOADS: [&str; 2] = ["halo map studio", "rvt-ai-docs"];

/// The folder of the copy that a command or its argument starts, and whether that's the way with Python, as before 0.5.0.
fn copy_in(command: &str) -> Option<(String, bool)> {
    let m = re!(r"^(.+)[\\/](?:build[\\/]reach-workshop\.exe|mcp[\\/](rvt_mcp_server\.py))$").captures(command)?;
    Some((m[1].to_string(), m.get(2).is_some()))
}

/// The files where apps keep which copy they use.
fn app_settings() -> Vec<(&'static str, PathBuf)> {
    let home = config::profile();
    let roaming = env("APPDATA").map_or_else(|| home.join(r"AppData\Roaming"), |a| path(&a));
    let mut all = vec![("VS Code", roaming.join(r"Code\User\settings.json")), ("VS Code", roaming.join(r"Code\User\mcp.json")), ("Claude Desktop", roaming.join(r"Claude\claude_desktop_config.json")),
                       ("Cursor", home.join(r".cursor\mcp.json"))];
    all.retain(|(_, f)| f.is_file());
    all
}

/// Whether a folder is an older copy than this one, or not there anymore.
fn outdated(folder: &Path) -> bool {
    if !folder.is_absolute() || same(folder, root()) || folder.join(".git").exists() {
        return false;
    }
    if !folder.exists() {
        return folder.ancestors().last().is_none_or(Path::exists); // not if its drive is only unplugged
    }
    let theirs = read_text(&folder.join(r"mcp\rvt_mcp\__init__.py")).ok().and_then(|t| version_in(&t));
    theirs.is_some() && theirs < version_in(VERSION)
}

/// What switched() did to a settings file.
#[derive(Default, Debug, PartialEq)]
struct Switched {
    text: String,
    /// The old copies it used.
    old: Vec<PathBuf>,
    /// Whether it started a copy, this one maybe, with Python.
    python: bool,
}

/// A settings file's text with old copies replaced by this one, started without Python. Everything else stays as it was.
fn switched(text: &str, outdated: impl Fn(&Path) -> bool, here: &Path) -> Switched {
    // The same text without comments, each character still in its place.
    let code: String = text.chars().zip(jsonc::strip(text).chars()).map(|(was, now)| if now == ' ' { " ".repeat(was.len_utf8()) } else { now.into() }).collect();
    let string = r#""(?:[^"\\\n]|\\.)*""#;
    let read = |s: &str| serde_json::from_str::<String>(s).unwrap_or_default();
    let quoted = |p: &Path| json!(show(p)).to_string();
    let exe = here.join(r"build\reach-workshop.exe");
    let mut out = Switched::default();
    let mut edits: Vec<(std::ops::Range<usize>, String)> = Vec::new();

    let strings: Vec<std::ops::Range<usize>> = regex::Regex::new(string).unwrap().find_iter(&code).map(|m| m.range()).collect();
    for m in regex::Regex::new(&format!(r#""reachWorkshop\.toolsFolder"\s*:\s*({string})"#)).unwrap().captures_iter(&code) {
        let folder = path(&read(&m[1]));
        if outdated(&folder) {
            edits.push((m.get(1).unwrap().range(), quoted(here)));
            out.old.push(folder);
        }
    }
    for at in strings.iter().cloned() {
        let Some((folder, python)) = copy_in(&read(&code[at.clone()])) else { continue };
        let folder = path(&folder);
        let old = outdated(&folder);
        if !old && !(python && same(&folder, here)) {
            continue;
        }
        let whole = if python { python_server(&code, &strings, &at) } else { None };
        if let Some((command, args)) = whole {
            edits.push((command, quoted(&exe)));
            edits.push((args, "[]".into()));
        } else if old { // started some other way: only the path changes
            edits.push((at, quoted(&if python { here.join(r"mcp\rvt_mcp_server.py") } else { exe.clone() })));
        } else {
            continue;
        }
        out.python |= python;
        if old {
            out.old.push(folder);
        }
    }
    edits.sort_by_key(|(at, _)| std::cmp::Reverse(at.start));
    out.text = text.to_string();
    for (at, new) in edits {
        out.text.replace_range(at, &new);
    }
    out
}

/// Where the "command" and "args" are of the server that has its script at `at`, if all it does is start that with Python.
fn python_server(code: &str, strings: &[std::ops::Range<usize>], at: &std::ops::Range<usize>) -> Option<(std::ops::Range<usize>, std::ops::Range<usize>)> {
    // The object around it: back to a { that isn't closed yet.
    let in_string = |i: usize| strings.iter().any(|s| s.contains(&i));
    let brackets = |from: std::ops::Range<usize>| code[from.clone()].char_indices().map(move |(i, c)| (from.start + i, c)).filter(|&(i, c)| "{}[]".contains(c) && !in_string(i)).collect::<Vec<_>>();
    let mut depth = 0;
    let start = brackets(0..at.start).into_iter().rev().find(|&(_, c)| {
        depth += match c { '}' => 1, '{' => -1, _ => 0 };
        depth < 0
    })?.0;
    let mut depth = 0;
    let end = brackets(start..code.len()).into_iter().find(|&(_, c)| {
        depth += match c { '{' => 1, '}' => -1, _ => 0 };
        depth == 0
    })?.0 + 1;
    let server: Value = serde_json::from_str(&code[start..end]).ok()?;
    let args: Vec<&str> = server["args"].as_array()?.iter().map(|a| a.as_str().unwrap_or_default()).filter(|a| *a != "-u").collect();
    let command = stem(&path(server["command"].as_str()?)).to_lowercase();
    if args.len() != 1 || !re!(r"^(python[0-9.]*w?|py)$").is_match(&command) {
        return None;
    }
    let part = |re: &regex::Regex| re.captures(&code[start..end]).and_then(|m| m.get(1)).map(|m| start + m.start()..start + m.end());
    Some((part(re!(r#""command"\s*:\s*("(?:[^"\\\n]|\\.)*")"#))?, part(re!(r#""args"\s*:\s*(\[[^\[\]]*\])"#))?))
}

/// An app that has to be switched: its settings file (none for Claude Code).
type App = (&'static str, Option<PathBuf>);

/// What still uses an old copy, or this one with Python.
#[derive(Default)]
struct Found {
    old: Vec<App>,
    python: Vec<App>,
    /// Every old folder that's still there.
    folders: Vec<PathBuf>,
}

fn find_old() -> Found {
    let mut out = Found::default();
    let mut folders = Vec::new();
    for (app, file) in app_settings() {
        let Some(text) = fs::read(&file).ok().and_then(|d| String::from_utf8(d).ok()) else { continue };
        let s = switched(&text, outdated, root());
        if !s.old.is_empty() {
            out.old.push((app, Some(file)));
        } else if s.python {
            out.python.push((app, Some(file)));
        }
        folders.extend(s.old);
    }
    if let Some((folder, python)) = claude_uses() {
        let folder = path(&folder);
        if outdated(&folder) {
            out.old.push(("Claude Code", None));
            folders.push(folder);
        } else if python && same(&folder, root()) && !claude_has().contains('=') { // with environment variables of their own, it's left alone
            out.python.push(("Claude Code", None));
        }
    }
    folders.extend(entries(root().parent().unwrap_or(root())).into_iter().filter(|f| f.join(r"mcp\rvt_mcp\__init__.py").is_file()));
    for f in folders.iter().filter(|f| f.exists() && outdated(f)).map(resolve) {
        if !config::among(&f, &out.folders) {
            out.folders.push(f);
        }
    }
    out.folders.sort_by_key(|f| key(f));
    out
}

fn names(apps: &[App]) -> String {
    let mut all: Vec<&str> = apps.iter().map(|(a, _)| *a).collect();
    all.dedup();
    all.join(" and ")
}

/// Makes an app use this copy.
fn switch((_, file): &App) -> Result<()> {
    if let Some(f) = file {
        let text = String::from_utf8(fs::read(f).at(f)?).map_err(|_| "its settings aren't UTF-8 text")?;
        let new = switched(&text, outdated, root()).text;
        if new != text {
            backups::backup_files("switch_copy", std::slice::from_ref(f))?;
            fs::write(f, new).at(f)?;
        }
        return Ok(());
    }
    let removed = claude(&["remove", "--scope", "user", "rvt"]).ok_or("Claude Code wasn't found")??;
    for done in [Ok(removed), add_to_claude()] {
        let d = done?;
        if d.code != 0 {
            bail!("{}", first_chars(if d.err.is_empty() { &d.out } else { &d.err }.trim(), 300));
        }
    }
    Ok(())
}
fn switch_all(apps: &[App]) -> bool {
    apps.iter().map(|app| switch(app).inspect_err(|e| println!("  Couldn't switch {}: {e}", app.0)).is_ok()).filter(|ok| !ok).count() == 0 // each one, even after one that failed
}

/// Copies an old copy's backups here, so they're still in the list. Returns how many.
fn bring_backups(old: &Path) -> Result<usize> {
    let from = old.join("backups");
    let mut count = 0;
    for d in entries(&from).into_iter().chain(entries(&from.join(backups::LAST_BUILDS))) {
        let rel = inside(&d, &from).unwrap_or_default();
        let target = config::backup_dir().join(&rel);
        if d.join("manifest.json").is_file() && !target.exists() {
            copy_tree(&d, &target)?;
            count += (rel.components().count() == 1) as usize;
        }
    }
    Ok(count)
}

/// Finds old copies in other folders, switches apps from them to this one, and says what can be deleted.
fn clean_up(o: &Options) {
    let old = find_old();
    if let Some(around) = old.folders.iter().find(|f| root().ancestors().skip(1).any(|up| same(up, f))) {
        show_line(false, "Old copy", &format!("this folder is inside your old one, {}. Move it out, then run setup again to finish switching", show(around)));
        return;
    }
    let apps = names(&old.old);
    old.folders.iter().for_each(|f| show_line(false, "Old copy", &show(f)));
    if !apps.is_empty() {
        show_line(false, "Still using an old copy", &apps);
    }
    if o.check {
        return;
    }
    if !old.python.is_empty() && switch_all(&old.python) {
        println!("  {}: now without Python.", names(&old.python));
    }
    if !apps.is_empty() {
        if !(o.yes || ask(&format!("\nSwitch {apps} to this copy?"))) || !switch_all(&old.old) || !find_old().old.is_empty() {
            return;
        }
        println!("  {apps}: now on this copy.");
    }
    for f in &old.folders {
        let count = match bring_backups(f) {
            Ok(n) => n,
            Err(e) => {
                println!("  Couldn't copy the backups from {}, so keep that folder: {e}", show(f));
                continue;
            }
        };
        let empty = |p: &Path| p.is_dir() && fs::read_dir(p).is_ok_and(|mut d| d.next().is_none());
        let yours: Vec<String> = entries(f).iter().filter(|p| !OWN.iter().chain(&OWN_DOWNLOADS).any(|o| name(p).eq_ignore_ascii_case(o)) && !empty(p)).map(|p| name(p)).collect();
        println!("  {}", show(f));
        println!("    VS Code and your AI apps don't use it anymore{}. {}", if count > 0 { format!(". Its {count} backups are copied here") } else { String::new() },
                 if yours.is_empty() { "You can delete it.".into() }
                 else { format!("Before you delete it, move out what's yours: {}{}", yours[..yours.len().min(6)].join(", "), if yours.len() > 6 { ", …" } else { "" }) });
    }
}

// --- what versions before 0.5.0 left ------------------------------------------------------------------

/// The Python files that this program replaced. The ones that are still in mcp are for apps set to start those, and for people's own scripts.
const REPLACED: [&str; 19] = ["__main__", "backups", "basemap", "bungie", "config", "hotreload", "jsonc", "map_edit", "mapstudio", "mcc_strings", "mccopen", "playlists", "projects", "protocol", "rvt",
                              "script_fit", "protected_files.json", r"..\..\vscode\reach-workshop\lib\python.js", r"..\..\vscode\reach-workshop\scripts\package.py"];

/// Takes them away after an update, with a backup.
fn remove_replaced() -> Result<()> {
    let folder = root().join(r"mcp\rvt_mcp");
    if root().join(".git").exists() {
        return Ok(()); // Git does that
    }
    let files: Vec<PathBuf> = REPLACED.iter().map(|f| std::path::absolute(folder.join(if f.contains('.') { f.to_string() } else { format!("{f}.py") })).unwrap_or_default()).filter(|f| f.is_file()).collect();
    if backups::backup_existing("update", &files)?.is_some() {
        files.iter().try_for_each(|f| fs::remove_file(f).at(f))?;
    }
    for f in entries(&folder.join("__pycache__")).iter().filter(|f| crate::util::has_suffix(f, &[".pyc"])) {
        let _ = fs::remove_file(f);
    }
    let _ = fs::remove_dir(folder.join("__pycache__"));
    Ok(())
}

/// Puts this program where apps look for it, when it was just built and started from somewhere else.
fn install_program() -> Result<()> {
    let (me, place) = (std::env::current_exe()?, server_exe());
    if same(&me, &place) || fs::read(&place).is_ok_and(|p| fs::read(&me).is_ok_and(|m| m == p)) {
        return Ok(());
    }
    if place.is_file() {
        fs::rename(&place, out_of_the_way(&place)).at(&place)?;
    }
    fs::create_dir_all(place.parent().unwrap_or(root())).at(&place)?;
    copy_file(&me, &place)
}

// --- all of it --------------------------------------------------------------------------------------------

pub fn main(o: &Options) -> i32 {
    println!("\nReach Workshop setup\n");
    if let Some(code) = offer_update(o) {
        return code;
    }
    let mcc = config::mcc_install();
    show_line(mcc.is_some(), "Halo: MCC", &mcc.as_ref().map_or("not found. Install it with Halo: Reach, or set MCC_INSTALL to its folder".into(), show));
    let saved = config::saved_folder(Kind::Gametypes).is_some();
    show_line(saved, "Your saved gametypes", if saved { "found" } else { "not found. Save any gametype in Halo: Reach once, and MCC makes the folder" });

    let mut missing: Vec<Part> = Vec::new();
    for p in parts() {
        let problem = (p.problem)();
        show_line(problem.is_none(), p.name, &problem.as_ref().map_or_else(|| format!("ready ({})", p.purpose), |w| format!("{w} ({}{})", p.purpose, if p.needed { "" } else { "; optional" })));
        if problem.is_some() {
            missing.push(p);
        }
    }
    if code_command().is_none() {
        show_line(false, "VS Code", "not found (optional: https://code.visualstudio.com, then run setup again for the Reach sidebar)");
    }
    if !missing.is_empty() && !o.check && (o.yes || ask(&format!("\nGet these now: {}?", missing.iter().map(|p| p.name).collect::<Vec<_>>().join(", ")))) {
        missing.retain(|p| {
            doing(p.name);
            let left = (p.fix)().map_or_else(|e| Some(e.message), |_| (p.problem)());
            println!("{}", left.as_deref().unwrap_or("done"));
            left.is_some()
        });
    }

    let updated = env(UPDATED_FROM).is_some();
    if updated && !missing.iter().any(|p| p.name == "Script reference") && !root().join(r"rvt-ai-docs\.git").exists() {
        doing("Newest script reference");
        println!("{}", get_docs().map_or_else(|e| format!("kept the copy you have: {e}"), |_| "done".into()));
    }
    let ready = mcc.is_some() && rvt_missing().is_none();
    if !o.check {
        delete_replaced();
        for (what, done) in [("put the program in its place", install_program()), ("tell VS Code where this folder is, so choose it there if it asks", note_folder())] {
            if let Err(e) = done {
                println!("  Couldn't {what}: {e}");
            }
        }
    }
    if ready { // not before this copy works
        clean_up(o);
        if !o.check {
            if let Err(e) = remove_replaced() {
                println!("  Some files of the version before this one are still in the mcp folder. They do no harm: {e}");
            }
            if code_command().is_some() && let Err(e) = make_workspace() {
                println!("  Couldn't make {}, so open this folder in VS Code instead: {e}", name(&workspace_file()));
            }
        }
    }
    println!("{}", if ready { "\nReady." } else { "\nNot ready yet: see the lines without [ok] above." });
    let (workspace, file) = (workspace_file().exists(), stem(&workspace_file()));
    if ready && updated {
        println!("\nUpdated. Reload VS Code if it's open, and start a new AI chat so it sees the changes.");
        if workspace {
            println!("To open it later, double-click \"{file}\" (with the VS Code icon) in this folder.");
        }
    } else if ready {
        let everywhere = !o.check && !o.yes && offer_claude();
        println!("\nUse it in VS Code\n  Open this folder{}. Then click the Reach icon on the left.", if workspace { format!(", or double-click \"{file}\" in it (with the VS Code icon)") } else { String::new() });
        println!("Use it with AI\n  Claude Code: {}\n  Other apps:  add an MCP server that runs  \"{}\"\n\nMore: README.md",
                 if everywhere { "open any folder and say what you want." } else { "open this folder and say what you want." }, show(server_exe()));
    }
    if ready { 0 } else { 1 }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn versions() {
        assert_eq!(version_in("v1.10.2-beta.1"), Some([1, 10, 2]));
        assert!(version_in("1.9.0") < version_in("1.10.0") && version_in("beta").is_none());
    }

    #[test]
    fn switching_settings() {
        let (old, here) = (Path::new(r"C:\old one"), Path::new(r"D:\new é"));
        let go = |text: &str| switched(text, |f| f == old, here);
        let exe = r#""D:\\new é\\build\\reach-workshop.exe""#;

        let settings = "{\r\n  // my \"notes: don't touch é\r\n  \"a\": 1, /* é */ \"reachWorkshop.toolsFolder\": \"C:\\\\old one\",\r\n}\r\n";
        let s = go(settings);
        assert_eq!((s.text, s.old.len(), s.python), (settings.replace(r"C:\\old one", r"D:\\new é"), 1, false));

        // Any way of writing it, with everything around it left as it was.
        for args in [r#"["C:\\old one\\mcp\\rvt_mcp_server.py"]"#, "[ \"-u\",\n \"C:/old one/mcp/rvt_mcp_server.py\" ]"] {
            let config = |command: &str, args: &str| format!(r#"{{"mcpServers": {{"other": {{"command": "C:\\x.exe", "args": ["{{"]}}, "rvt": {{"env": {{"A": "}}"}}, "command": {command}, "args": {args}}}}}}} "#);
            let s = go(&config(r#""C:\\old one\\build\\python\\python.exe""#, args));
            assert_eq!((s.text, s.old, s.python), (config(exe, "[]"), vec![old.to_path_buf()], true));
            let own = go(&config(r#""uv""#, args)); // not plain Python: only the path
            assert_eq!(own.text, config(r#""uv""#, args).replace(r"C:\\old one\\mcp\\rvt_mcp_server.py", r"D:\\new é\\mcp\\rvt_mcp_server.py").replace("\"C:/old one/mcp/rvt_mcp_server.py\"", r#""D:\\new é\\mcp\\rvt_mcp_server.py""#));
        }
        // This copy, with Python: it's not an old copy.
        let s = go(r#"{"servers": {"rvt": {"command": "python", "args": ["D:\\new é\\mcp\\rvt_mcp_server.py"]}}}"#);
        assert_eq!((s.text.as_str(), s.old.len(), s.python), (format!(r#"{{"servers": {{"rvt": {{"command": {exe}, "args": []}}}}}}"#).as_str(), 0, true));
        // An old copy that already ran without Python.
        assert_eq!(go(r#"{"command": "C:\\old one\\build\\reach-workshop.exe"}"#).text, format!(r#"{{"command": {exe}}}"#));
        // Nothing to do.
        for text in ["", "{", r#"{"command": "C:\\newer\\build\\reach-workshop.exe", "args": []}"#, r#"{"command": "python", "args": ["C:\\newer\\mcp\\rvt_mcp_server.py"]}"#, r#"{"reachWorkshop.toolsFolder": ""}"#] {
            assert_eq!(go(text), Switched { text: text.into(), ..Default::default() });
        }
    }
}
