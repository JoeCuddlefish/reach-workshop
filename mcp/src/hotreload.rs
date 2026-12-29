//! MCC hot reload, ported from Universal Gametype Editor (github.com/Sopitive/UniversalGametypeEditor).
//!
//! UGE's hot reload is file-based: it converts a game variant .bin into a bare .mglo file and drops it at
//! %USERPROFILE%/AppData/LocalLow/MCC/Temporary/HaloReach/HotReload/.mglo. The player then opens the pause menu in a custom game,
//! clicks Load Game Variant, and presses OK. Nothing here reads or writes the game's memory.
//!
//! Hot reloading is for offline, EAC-off play only. As UGE checks for Easy Anti-Cheat before it touches the game, this refuses while
//! MCC is running alongside an Easy Anti-Cheat process. When MCC isn't running, the file is written (that touches no process) with a
//! reminder to launch MCC with anti-cheat off: the EasyAntiCheat_EOS service is shared by other games and can stay running after they
//! close, so on its own it says nothing about MCC.
use crate::bail;
use crate::util::{At, Result, copy_file, random_hex, show, stem};
use crate::{backups, config, mccopen};
use serde_json::{Value, json};
use std::fs;
use std::io::ErrorKind;
use std::path::Path;
use std::time::Duration;

/// Where the game variant's data starts in a .bin, after the _blf and chdr blocks and the mpvr block's header, SHA-1 and length.
const DATA_START: usize = 792;
/// MCC doesn't load a bigger .mglo. It's also the size of a .bin's data.
const MCC_MAX_BYTES: usize = 0x5000;
/// What UGE always sends.
const UGE_BYTES: usize = 19222;

const EAC: [&str; 2] = ["easyanticheat.exe", "easyanticheat_eos.exe"];
const MCC: &str = "mcc-win64-shipping.exe";

const IN_GAME_STEPS: &str = "In MCC (launched with Easy Anti-Cheat OFF), start or join a custom game that uses this gametype, \
                             open the pause menu, click Load Game Variant, and press OK without changing anything.";

/// The game variant's data without its first 4 bits (which kind of variant it is), as MCC reads it from a .mglo.
///
/// MCC says the file "contains bad data" if it needs even one bit more than there is, and a gametype can end in zeros, so they don't
/// tell where it ends. UGE's size is used while the data clearly ends before it. Otherwise it's all of it.
pub fn bin_to_mglo(data: &[u8]) -> Result<Vec<u8>> {
    let end = data.get(0x2F4..0x2F8).map_or(0, |b| 0x2F0 + u32::from_be_bytes(b.try_into().unwrap()) as usize).min(data.len());
    let block = data.get(DATA_START..end).unwrap_or_default();
    if !(1..=MCC_MAX_BYTES).contains(&block.len()) {
        bail!("The game variant's data is {} bytes. MCC takes 1 to {MCC_MAX_BYTES}.", block.len());
    }
    let mut out: Vec<u8> = (0..block.len()).map(|i| block[i] << 4 | block.get(i + 1).unwrap_or(&0) >> 4).collect();
    if out.iter().skip(UGE_BYTES - 300).all(|&b| b == 0) {
        out.truncate(UGE_BYTES);
    }
    Ok(out)
}

/// (whether MCC is running, whether that's with Easy Anti-Cheat)
fn status(names: &[String]) -> (bool, bool) {
    let mcc = names.iter().any(|n| n == MCC);
    (mcc, mcc && names.iter().any(|n| EAC.contains(&n.as_str())))
}

/// Converts the .bin and places it in MCC's hot reload folder.
pub fn install(variant: &Path, keep_named_copy: bool) -> Result<Value> {
    let running = mccopen::process_names().map(|names| status(&names));
    if let Some((_, true)) = running {
        bail!("MCC is running with Easy Anti-Cheat. Hot reload is for offline use only: quit MCC, relaunch it with Easy Anti-Cheat disabled, and try again.");
    }
    let data = fs::read(variant).at(variant)?;
    if !data.starts_with(b"_blf") || data.get(0x2F0..0x2F4) != Some(b"mpvr") {
        bail!("Not a Halo: Reach game variant .bin (expected _blf, chdr, mpvr blocks).");
    }
    let mglo = bin_to_mglo(&data)?;

    let folder = config::hot_reload_folder();
    fs::create_dir_all(&folder).at(&folder)?;
    let target = folder.join(".mglo");
    let backup = backups::backup_existing("hot_reload", std::slice::from_ref(&target))?;
    let tmp = folder.join(format!(".mglo-{}.tmp", &random_hex()[..8]));
    fs::write(&tmp, &mglo).at(&tmp)?;
    let mut tries = 0;
    while let Err(e) = fs::rename(&tmp, &target) {
        tries += 1;
        if tries == 10 || e.kind() != ErrorKind::PermissionDenied {
            let _ = fs::remove_file(&tmp);
            bail!("Couldn't replace {}; is it open in another program?", show(&target));
        }
        std::thread::sleep(Duration::from_millis(100)); // MCC may briefly hold the file open, as UGE also allows for
    }
    let named = keep_named_copy.then(|| folder.join(stem(variant) + ".mglo"));
    if let Some(n) = &named {
        copy_file(&target, n)?;
    }
    let mcc = running.map(|(mcc, _)| mcc);
    Ok(json!({
        "hot_reload_file": show(&target), "named_copy": named.map(show), "bytes": mglo.len(), "previous_file_backup": backup, "mcc_running": mcc,
        "next_step_in_game": if mcc == Some(true) { IN_GAME_STEPS.to_string() } else { format!("MCC isn't running yet. {IN_GAME_STEPS}") },
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A gametype file whose data block is `data`.
    fn bin(data: &[u8]) -> Vec<u8> {
        let mut b = vec![0; DATA_START];
        b[0x2F4..0x2F8].copy_from_slice(&((DATA_START - 0x2F0 + data.len()) as u32).to_be_bytes());
        b.extend_from_slice(data);
        b.extend_from_slice(b"_eof and more");
        b
    }

    #[test]
    fn size() {
        assert_eq!(bin_to_mglo(&bin(&[0x31, 0x23, 0x45])).unwrap(), [0x12, 0x34, 0x50]);
        let mut data = vec![0u8; MCC_MAX_BYTES];
        data[100] = 1;
        assert_eq!(bin_to_mglo(&bin(&data)).unwrap().len(), UGE_BYTES, "the usual size while the gametype ends before it");
        data[UGE_BYTES - 200] = 1; // so close to the end that zeros after it may be part of the gametype
        assert_eq!(bin_to_mglo(&bin(&data)).unwrap().len(), MCC_MAX_BYTES);
        data.push(0);
        assert!(bin_to_mglo(&bin(&data)).is_err());
        assert!(bin_to_mglo(&bin(&[])).is_err());
        assert!(bin_to_mglo(b"short").is_err());
    }

    #[test]
    fn anti_cheat() {
        let running = |names: &[&str]| status(&names.iter().map(|n| n.to_string()).collect::<Vec<_>>());
        assert_eq!(running(&["easyanticheat.exe", MCC]), (true, true));
        assert_eq!(running(&["easyanticheat_eos.exe", MCC]), (true, true));
        assert_eq!(running(&["easyanticheat_eos.exe"]), (false, false), "another game's");
        assert_eq!(running(&[MCC, "explorer.exe"]), (true, false));
    }
}
