// Finds the Reach Workshop folder: the one with setup.cmd and the tools server in it.
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");

const MARK = path.join("mcp", "rvt_mcp_server.py"); // every version has this file, also before setup has run
const MISSING = "NO_TOOLS_FOLDER";

const has = (dir) => !!dir && fs.existsSync(path.join(dir, MARK));

/** Where setup writes down its own folder (folder_note() in mcp/src/config.rs). */
function noteFile() {
  return path.join(process.env.USERPROFILE || os.homedir(), "AppData", "LocalLow", "Reach Workshop", "folder.txt");
}

function noted() {
  try {
    return fs.readFileSync(noteFile(), "utf8").trim();
  } catch {
    return null;
  }
}

/** The setting, then the folders open in VS Code and the ones they're in, then the folder setup ran in last. Or null. */
function find(setting, openFolders) {
  const places = [setting, process.env.REACH_WORKSHOP_TOOLS, ...openFolders, ...openFolders.map((f) => path.dirname(f)), noted()];
  const found = places.find(has);
  return found ? path.resolve(found) : null;
}

/** The Reach Workshop folder someone meant: the one they picked, or the one right inside it (extracting a zip can add a folder). Or null. */
function picked(dir) {
  if (has(dir)) return dir;
  const inside = fs.readdirSync(dir, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => path.join(dir, d.name)).filter(has);
  return inside.length === 1 ? inside[0] : null;
}

function missingError() {
  const e = new Error("Reach Workshop can't find its folder, the one with setup.cmd in it. Run setup.cmd there again, or choose the folder here.");
  e.code = MISSING;
  return e;
}

module.exports = { MARK, MISSING, noteFile, find, picked, missingError };
