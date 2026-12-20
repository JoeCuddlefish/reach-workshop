// Short sound cues for builds and hot reloads (media/sounds, made by scripts/make-sounds.py).
// VS Code gives extensions no way to play audio, so this asks the system's own player, in the background:
// PowerShell's SoundPlayer on Windows, afplay on macOS, paplay or aplay on Linux.
"use strict";

const path = require("path");
const { spawn } = require("child_process");
const vscode = require("vscode");

let extensionPath = null;
let last = 0;

function init(context) {
  extensionPath = context.extensionPath;
}

/** Plays "built", "reloaded" or "failed", unless sounds are turned off. Never throws. */
function play(name) {
  try {
    if (!extensionPath || !vscode.workspace.getConfiguration("reachWorkshop").get("sounds", true)) return;
    const now = Date.now();
    if (now - last < 300) return; // one cue per action
    last = now;
    const file = path.join(extensionPath, "media", "sounds", `${name}.wav`);
    let cmd;
    let args;
    if (process.platform === "win32") {
      cmd = "powershell.exe";
      args = ["-NoProfile", "-NonInteractive", "-Command", `(New-Object System.Media.SoundPlayer '${file.replace(/'/g, "''")}').PlaySync()`];
    } else if (process.platform === "darwin") {
      cmd = "afplay";
      args = [file];
    } else {
      cmd = "sh";
      args = ["-c", 'paplay "$1" 2>/dev/null || aplay -q "$1"', "sh", file];
    }
    const child = spawn(cmd, args, { stdio: "ignore", windowsHide: true, detached: process.platform !== "win32" });
    child.on("error", () => {});
    child.unref();
  } catch (e) {
    // no sound is fine
  }
}

module.exports = { init, play };
