//! Whether MCC is open, by process name only: nothing here opens or reads the game's process.
use crate::util::env;
use std::path::Path;
use windows_sys::Win32::Foundation::{CloseHandle, INVALID_HANDLE_VALUE};
use windows_sys::Win32::System::Diagnostics::ToolHelp::{CreateToolhelp32Snapshot, PROCESSENTRY32W, Process32FirstW, Process32NextW, TH32CS_SNAPPROCESS};

const NAMES: [&str; 2] = ["mcc-win64-shipping.exe", "mccwinstore-win64-shipping.exe"]; // Steam, Xbox app

/// The names of the running programs, in small letters. None if Windows doesn't say.
pub fn process_names() -> Option<Vec<String>> {
    let mut out = Vec::new();
    unsafe {
        let snap = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
        if snap == INVALID_HANDLE_VALUE {
            return None;
        }
        let mut e: PROCESSENTRY32W = std::mem::zeroed();
        e.dwSize = size_of::<PROCESSENTRY32W>() as u32;
        let mut more = Process32FirstW(snap, &mut e);
        while more != 0 {
            let end = e.szExeFile.iter().position(|&c| c == 0).unwrap_or(e.szExeFile.len());
            out.push(String::from_utf16_lossy(&e.szExeFile[..end]).to_lowercase());
            more = Process32NextW(snap, &mut e);
        }
        CloseHandle(snap);
    }
    Some(out)
}

pub fn is_open() -> bool {
    if let Some(file) = env("REACH_TEST_MCC_OPEN") {
        return Path::new(&file).exists(); // tests: MCC counts as open while this file exists
    }
    process_names().is_some_and(|names| names.iter().any(|n| NAMES.contains(&n.as_str())))
}
