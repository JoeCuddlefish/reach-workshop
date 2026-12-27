//! What every part uses: errors, paths, text files, running programs, times and numbers.
use regex::Regex;
use serde::Serialize;
use serde_json::Value;
use std::ffi::OsStr;
use std::io::{self, Read};
use std::os::windows::io::AsRawHandle;
use std::os::windows::process::CommandExt;
use std::path::{Component, Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use std::{fmt, fs};
use windows_sys::Win32::Foundation::{FILETIME, HANDLE_FLAG_INHERIT, SYSTEMTIME, SetHandleInformation, WAIT_TIMEOUT};
use windows_sys::Win32::System::Console::GetConsoleCP;
use windows_sys::Win32::System::Threading::WaitForSingleObject;
use windows_sys::Win32::System::Time::{FileTimeToSystemTime, SystemTimeToTzSpecificLocalTime};

/// A failure to tell the user or the AI about. `data` has the details, such as compiler errors.
#[derive(Debug, Clone)]
pub struct Error {
    pub message: String,
    pub data: Option<Value>,
}
pub type Result<T> = std::result::Result<T, Error>;

impl Error {
    pub fn with(message: impl Into<String>, data: Value) -> Self {
        Error { message: message.into(), data: Some(data) }
    }
}
impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str(&self.message)
    }
}
impl From<String> for Error {
    fn from(message: String) -> Self {
        Error { message, data: None }
    }
}
impl From<&str> for Error {
    fn from(message: &str) -> Self {
        message.to_string().into()
    }
}
impl From<io::Error> for Error {
    fn from(e: io::Error) -> Self {
        e.to_string().into()
    }
}
impl From<serde_json::Error> for Error {
    fn from(e: serde_json::Error) -> Self {
        e.to_string().into()
    }
}

#[macro_export]
macro_rules! bail {
    ($($t:tt)*) => { return Err($crate::util::Error::from(format!($($t)*))) };
}
/// A regular expression that's made once.
#[macro_export]
macro_rules! re {
    ($pattern:expr) => {{
        static RE: std::sync::LazyLock<regex::Regex> = std::sync::LazyLock::new(|| regex::Regex::new($pattern).unwrap());
        &*RE
    }};
}

/// Says which file a Windows error is about.
pub trait At<T> {
    fn at(self, p: &Path) -> Result<T>;
}
impl<T> At<T> for io::Result<T> {
    fn at(self, p: &Path) -> Result<T> {
        self.map_err(|e| if e.kind() == io::ErrorKind::NotFound { format!("There's no {}", show(p)).into() } else { format!("{e}: {}", show(p)).into() })
    }
}

// --- paths ---------------------------------------------------------------------------------------

/// A path as Windows writes it: backslashes, and nothing extra.
pub fn path(text: &str) -> PathBuf {
    Path::new(text).components().collect()
}
pub fn show(p: impl AsRef<Path>) -> String {
    p.as_ref().to_string_lossy().into_owned()
}
pub fn name(p: &Path) -> String {
    p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()
}
pub fn stem(p: &Path) -> String {
    p.file_stem().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()
}
/// The extension with its dot, or "".
pub fn suffix(p: &Path) -> String {
    p.extension().filter(|e| !e.is_empty()).map(|e| format!(".{}", e.to_string_lossy())).unwrap_or_default()
}
pub fn has_suffix(p: &Path, wanted: &[&str]) -> bool {
    wanted.contains(&suffix(p).to_lowercase().as_str())
}

/// The full path with links followed and capitals as they are on disk, whether or not the end of it exists.
pub fn resolve(p: impl AsRef<Path>) -> PathBuf {
    let full = std::path::absolute(p.as_ref()).unwrap_or_else(|_| p.as_ref().to_path_buf());
    let (mut there, mut rest) = (full.as_path(), Vec::new());
    loop {
        if let Ok(real) = fs::canonicalize(there) {
            let text = show(&real);
            let mut out = match (text.strip_prefix(r"\\?\UNC\"), text.strip_prefix(r"\\?\")) {
                (Some(share), _) => PathBuf::from(format!(r"\\{share}")),
                (_, Some(plain)) => PathBuf::from(plain),
                _ => real,
            };
            out.extend(rest.iter().rev());
            return out;
        }
        match (there.parent(), there.file_name()) {
            (Some(up), Some(last)) => {
                rest.push(last.to_os_string());
                there = up;
            }
            _ => return full,
        }
    }
}

/// Parts of a path to compare or sort by: Windows doesn't tell capitals apart.
pub fn key(p: &Path) -> Vec<String> {
    p.components().map(|c| c.as_os_str().to_string_lossy().to_lowercase()).collect()
}
pub fn same(a: &Path, b: &Path) -> bool {
    key(&resolve(a)) == key(&resolve(b))
}
/// The part of `p` that's inside `folder`, or None.
pub fn inside(p: &Path, folder: &Path) -> Option<PathBuf> {
    let (parts, up) = (key(p), key(folder));
    parts.starts_with(&up).then(|| p.components().skip(up.len()).collect())
}
pub fn posix(p: &Path) -> String {
    show(p).replace('\\', "/")
}
/// Whether it's only a name or a path that stays inside the folder it's put in.
pub fn stays_inside(p: &Path) -> bool {
    p.components().all(|c| matches!(c, Component::Normal(_)))
}

/// What's in a folder, by name. Nothing if it can't be read.
pub fn entries(folder: &Path) -> Vec<PathBuf> {
    let mut found: Vec<PathBuf> = fs::read_dir(folder).into_iter().flatten().flatten().map(|e| e.path()).collect();
    found.sort_by_key(|p| name(p).to_lowercase());
    found
}
/// Every file in a folder and the folders in it, in order of their paths.
pub fn files_below(folder: &Path) -> Vec<PathBuf> {
    let (mut out, mut todo) = (Vec::new(), vec![folder.to_path_buf()]);
    while let Some(d) = todo.pop() {
        for p in entries(&d) {
            if p.is_dir() { todo.push(p) } else { out.push(p) }
        }
    }
    out.sort_by_key(|p| key(p));
    out
}

/// Copies a file's contents, with a new time (Windows' own copy would keep the old one, and "read-only").
pub fn copy_file(from: &Path, to: &Path) -> Result<()> {
    fs::write(to, fs::read(from).at(from)?).at(to)
}

pub struct TempDir(pub PathBuf);
impl TempDir {
    pub fn new(prefix: &str) -> Result<Self> {
        let p = std::env::temp_dir().join(format!("{prefix}{}", &random_hex()[..12]));
        fs::create_dir_all(&p).at(&p)?;
        Ok(TempDir(p))
    }
}
impl Drop for TempDir {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

pub fn random_hex() -> String {
    let mut b = [0u8; 16];
    getrandom::fill(&mut b).expect("Windows gives random numbers");
    hex(&b)
}
pub fn hex(b: &[u8]) -> String {
    b.iter().map(|b| format!("{b:02x}")).collect()
}

// --- text ----------------------------------------------------------------------------------------

/// A UTF-8 file's text, with every line ending as \n.
pub fn read_text(p: &Path) -> Result<String> {
    let text = String::from_utf8(fs::read(p).at(p)?).map_err(|_| Error::from(format!("{} isn't UTF-8 text", show(p))))?;
    Ok(lines_as_lf(text.trim_start_matches('\u{feff}')))
}
pub fn lines_as_lf(text: &str) -> String {
    if text.contains('\r') { text.replace("\r\n", "\n").replace('\r', "\n") } else { text.to_string() }
}
/// Writes text the way Windows' own programs do, with \r\n.
pub fn write_text(p: &Path, text: &str) -> Result<()> {
    fs::write(p, lines_as_lf(text).replace('\n', "\r\n")).at(p)
}

pub fn dumps(v: &Value, indent: usize) -> String {
    let (mut out, spaces) = (Vec::new(), " ".repeat(indent));
    let mut s = serde_json::Serializer::with_formatter(&mut out, serde_json::ser::PrettyFormatter::with_indent(spaces.as_bytes()));
    v.serialize(&mut s).expect("JSON is always written");
    String::from_utf8(out).expect("JSON is UTF-8")
}
/// JSON's keys, in order. Nothing for what isn't an object.
pub fn keys(v: &Value) -> impl Iterator<Item = &String> {
    v.as_object().into_iter().flat_map(|o| o.keys())
}
pub fn list(v: &Value) -> &[Value] {
    v.as_array().map(Vec::as_slice).unwrap_or_default()
}
/// Whether there's something in it, as in "if it says anything".
pub fn some(v: &Value) -> bool {
    match v {
        Value::Null => false,
        Value::Bool(b) => *b,
        Value::Number(n) => n.as_f64() != Some(0.0),
        Value::String(s) => !s.is_empty(),
        Value::Array(a) => !a.is_empty(),
        Value::Object(o) => !o.is_empty(),
    }
}
/// A value as text, without quotes if it is text.
pub fn plain(v: &Value) -> String {
    v.as_str().map(str::to_string).unwrap_or_else(|| v.to_string())
}
pub fn chars(s: &str) -> usize {
    s.chars().count()
}
pub fn first_chars(s: &str, n: usize) -> String {
    s.chars().take(n).collect()
}
pub fn last_chars(s: &str, n: usize) -> String {
    s.chars().skip(chars(s).saturating_sub(n)).collect()
}
pub fn found<'a>(re: &Regex, text: &'a str) -> Option<&'a str> {
    re.captures(text).and_then(|c| c.get(1)).map(|m| m.as_str())
}

// --- numbers -------------------------------------------------------------------------------------

/// Rounded to some decimals, halves to even.
pub fn round(v: f64, decimals: usize) -> f64 {
    format!("{v:.decimals$}").parse().unwrap_or(v)
}

/// A number with up to six digits, for messages: 99999, 0.5, 1e+06.
pub fn short(v: f64) -> String {
    if v == 0.0 || !v.is_finite() {
        return if v == 0.0 { "0".into() } else { v.to_string() };
    }
    let sci = format!("{v:.5e}");
    let (digits, exp) = sci.split_once('e').unwrap();
    let exp: i32 = exp.parse().unwrap();
    let trim = |s: &str| if s.contains('.') { s.trim_end_matches('0').trim_end_matches('.').to_string() } else { s.to_string() };
    if (-4..6).contains(&exp) {
        trim(&format!("{v:.*}", (5 - exp) as usize))
    } else {
        format!("{}e{}{:02}", trim(digits), if exp < 0 { '-' } else { '+' }, exp.abs())
    }
}

// --- times ---------------------------------------------------------------------------------------

pub struct Local(SYSTEMTIME);
/// A time on this PC's clock.
pub fn local(t: SystemTime) -> Local {
    let ticks = match t.duration_since(UNIX_EPOCH) {
        Ok(d) => 116_444_736_000_000_000 + d.as_nanos() as i128 / 100,
        Err(e) => 116_444_736_000_000_000 - e.duration().as_nanos() as i128 / 100,
    } as u64;
    let file = FILETIME { dwLowDateTime: ticks as u32, dwHighDateTime: (ticks >> 32) as u32 };
    unsafe {
        let (mut utc, mut here): (SYSTEMTIME, SYSTEMTIME) = (std::mem::zeroed(), std::mem::zeroed());
        FileTimeToSystemTime(&file, &mut utc);
        SystemTimeToTzSpecificLocalTime(std::ptr::null(), &utc, &mut here);
        Local(here)
    }
}
impl Local {
    /// 2026-12-27
    pub fn date(&self) -> String {
        format!("{:04}-{:02}-{:02}", self.0.wYear, self.0.wMonth, self.0.wDay)
    }
    pub fn clock(&self, between: &str) -> String {
        format!("{:02}{between}{:02}", self.0.wHour, self.0.wMinute)
    }
    pub fn seconds(&self) -> String {
        format!("{:02}", self.0.wSecond)
    }
}
pub fn unix_time() -> u64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map_or(0, |d| d.as_secs())
}
pub fn modified(p: &Path) -> io::Result<SystemTime> {
    fs::metadata(p)?.modified()
}

// --- running programs ------------------------------------------------------------------------------

pub const NO_WINDOW: u32 = 0x0800_0000;

/// Keeps this program's input and output to itself. Otherwise the ones it starts get them too, and an app that waits for the server's
/// output to end would wait for those: Halo Map Studio's window, or what waits for MCC to close.
pub fn keep_input_and_output() {
    for h in [io::stdin().as_raw_handle(), io::stdout().as_raw_handle(), io::stderr().as_raw_handle()] {
        unsafe { SetHandleInformation(h as _, HANDLE_FLAG_INHERIT, 0) };
    }
}

pub struct Done {
    pub code: i32,
    pub out: String,
    pub err: String,
}
/// Runs a program with no window and keeps what it prints. None if it takes too long, and then it's stopped.
pub fn run(cmd: &mut Command, seconds: u64) -> io::Result<Option<Done>> {
    // It shares this program's console, which has no window when an app started it. Only without one does it need its own, which takes longer.
    let flags = if unsafe { GetConsoleCP() } == 0 { NO_WINDOW } else { 0 };
    let mut child = cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped()).creation_flags(flags).spawn()?;
    fn all(mut from: impl Read + Send + 'static) -> std::thread::JoinHandle<Vec<u8>> {
        std::thread::spawn(move || {
            let mut b = Vec::new();
            let _ = from.read_to_end(&mut b);
            b
        })
    }
    let (out, err) = (all(child.stdout.take().unwrap()), all(child.stderr.take().unwrap()));
    if unsafe { WaitForSingleObject(child.as_raw_handle() as _, Duration::from_secs(seconds).as_millis() as u32) } == WAIT_TIMEOUT {
        let _ = child.kill();
        let _ = child.wait();
        return Ok(None);
    }
    let code = child.wait()?.code().unwrap_or(-1);
    let text = |t: std::thread::JoinHandle<Vec<u8>>| lines_as_lf(&String::from_utf8_lossy(&t.join().unwrap_or_default()));
    Ok(Some(Done { code, out: text(out), err: text(err) }))
}

/// Where a command is on PATH, or None. Tries the endings Windows does, such as .exe and .cmd.
pub fn which(command: &str) -> Option<PathBuf> {
    let endings = std::env::var("PATHEXT").unwrap_or_else(|_| ".COM;.EXE;.BAT;.CMD".into()).to_lowercase();
    let endings: Vec<&str> = endings.split(';').filter(|e| !e.is_empty()).collect();
    let whole = endings.iter().any(|e| command.to_lowercase().ends_with(e));
    let paths = std::env::var_os("PATH")?;
    std::env::split_paths(&paths).filter(|d| d.is_absolute()).find_map(|d| {
        if whole {
            return Some(d.join(command)).filter(|p| p.is_file());
        }
        endings.iter().map(|e| d.join(format!("{command}{e}"))).find(|p| p.is_file())
    })
}
pub fn env(name: impl AsRef<OsStr>) -> Option<String> {
    std::env::var(name).ok().filter(|v| !v.is_empty())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn numbers() {
        for (v, d, want) in [(0.125, 2, 0.12), (0.375, 2, 0.38), (2.5, 0, 2.0), (2.675, 2, 2.67), (-0.125, 2, -0.12), (64.99999, 2, 65.0), (1e-9, 2, 0.0), (0.25, 1, 0.2), (0.35, 1, 0.3), (12.0800001, 2, 12.08)] {
            assert_eq!(round(v, d), want, "{v}");
        }
        for (v, want) in [(99999.0, "99999"), (1e6, "1e+06"), (0.5, "0.5"), (200.0, "200"), (-1234.5678, "-1234.57"), (0.00001234, "1.234e-05"), (0.0001, "0.0001"), (0.0, "0"), (999999.5, "1e+06"), (100000.0, "100000")] {
            assert_eq!(short(v), want);
        }
    }

    #[test]
    fn paths() {
        assert_eq!(show(path("C:/a//b/./c/")), r"C:\a\b\c");
        assert_eq!((suffix(Path::new(".bin")), suffix(Path::new("a.b.MVAR"))), ("".into(), ".MVAR".into()));
        assert_eq!(resolve(r"C:\WINDOWS\system32\..\nothing here\x.txt"), PathBuf::from(r"C:\Windows\nothing here\x.txt"));
        assert_eq!(inside(Path::new(r"C:\A\b\c.txt"), Path::new(r"c:\a")), Some(PathBuf::from(r"b\c.txt")));
        assert_eq!(inside(Path::new(r"C:\Ab\c.txt"), Path::new(r"c:\a")), None);
    }
}
