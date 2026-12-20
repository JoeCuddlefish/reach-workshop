// Names for the objects on a map ("block_2x2_flat"). They're in the game's own map files, which Sopitive's Halo Map
// Studio can read: `hms-app --dump-palette <map> --variants` prints them in a fraction of a second, with no window.
// Nothing is bundled or saved: the names are read from the user's own game, and kept while VS Code is open.
"use strict";

const fs = require("fs");
const path = require("path");
const { execFile } = require("child_process");

const EXE = "hms-app.exe";

/** hms-app.exe: the setting (the file or its folder), else a "Halo Map Studio" folder in or next to the tools folder. */
function findExe(setting, toolsFolder) {
  const inside = (dir) => {
    const direct = path.join(dir, EXE);
    if (fs.existsSync(direct)) return direct;
    let subs = [];
    try {
      subs = fs.readdirSync(dir, { withFileTypes: true }).filter((d) => d.isDirectory() && fs.existsSync(path.join(dir, d.name, EXE)));
    } catch {
      return null;
    }
    subs.sort((a, b) => b.name.localeCompare(a.name, undefined, { numeric: true })); // the newest version first
    return subs.length ? path.join(dir, subs[0].name, EXE) : null;
  };
  if (setting) return path.basename(setting).toLowerCase() === EXE && fs.existsSync(setting) ? setting : inside(setting);
  if (!toolsFolder) return null;
  return inside(path.join(toolsFolder, "Halo Map Studio")) || inside(path.join(path.dirname(toolsFolder), "Halo Map Studio"));
}

/** The .map file for a base map ID, from the game's own .mapinfo files. */
function mapFile(haloreach, mapId) {
  const info = path.join(haloreach, "maps", "info");
  let files = [];
  try {
    files = fs.readdirSync(info).filter((f) => /\.mapinfo$/i.test(f));
  } catch {
    return null;
  }
  for (const f of files) {
    const head = Buffer.alloc(64);
    const fd = fs.openSync(path.join(info, f), "r");
    try {
      fs.readSync(fd, head, 0, 64, 0);
    } finally {
      fs.closeSync(fd);
    }
    if (head.toString("latin1", 48, 52) === "levl" && head.readInt32BE(60) === mapId) {
      const map = path.join(haloreach, "maps", f.replace(/\.mapinfo$/i, ".map"));
      return fs.existsSync(map) ? map : null;
    }
  }
  return null;
}

/** HMS's palette listing -> Map of "palette.variant" -> the game's name. */
function parseDump(text) {
  const names = new Map();
  let entry = null;
  for (const line of text.split(/\r?\n/)) {
    let m = /^\s*\[\s*(\d+)\] cat=\d+ entry=\d+ variants=(\d+)\s+(\S.*)$/.exec(line);
    if (m) {
      entry = m[1];
      if (m[2] === "1") names.set(`${entry}.0`, m[3].trim()); // an item with one variant is only named here
    } else if (entry !== null && (m = /^\s*v=(\d+) .*'(.*)'\s*$/.exec(line)) && m[2]) {
      names.set(`${entry}.${m[1]}`, m[2]);
    }
  }
  return names;
}

const KNOWN = {
  dmr: "DMR", spike_rifle: "Spiker", wep_nade_frag: "Frag Grenade", wep_nade_plasma: "Plasma Grenade", wep_machinegun: "Machine Gun Turret",
  wep_plasmaturret: "Plasma Turret", wep_plasmalauncher: "Plasma Launcher", wep_flakcannon: "Fuel Rod Gun", arm_camo: "Active Camo",
  arm_lock: "Armor Lock", arm_dropshield: "Drop Shield", exp_fusioncoil: "Fusion Coil", exp_landmine: "Landmine", exp_propanetank: "Propane Tank",
  teleporter_2way: "Teleporter Two-Way", teleporter_reciever: "Teleporter Receiver",
};

/** "ff_cex_catwalk_lg" -> "Catwalk Large". The exact name is in the tooltip. */
function pretty(raw) {
  if (KNOWN[raw]) return KNOWN[raw];
  const words = raw.replace(/^ff_((thorage|scn|cex)_)?/, "").replace(/^(wep|arm|exp|obj|dlc_medium)_/, "").split("_").filter(Boolean);
  const word = (w) => ({ lg: "Large", sm: "Small", oni: "ONI" })[w] || (/^\d+x\d+/.test(w) ? w : w[0].toUpperCase() + w.slice(1));
  return words.map(word).join(" ") || raw;
}

const cache = new Map(); // "exe|map|mtime" -> Promise<Map>

function dump(exe, map) {
  const key = `${exe}|${map}|${fs.statSync(map).mtimeMs}`;
  if (!cache.has(key)) {
    const run = new Promise((resolve, reject) => {
      execFile(exe, ["--dump-palette", map, "--variants"], { cwd: path.dirname(exe), windowsHide: true, timeout: 30000, maxBuffer: 1 << 24 }, (err, stdout, stderr) => {
        if (err) return reject(new Error(err.killed ? "it took too long" : String(stderr || err.message).trim().split("\n")[0]));
        const names = parseDump(stdout);
        if (names.size) resolve(names);
        else reject(new Error(stdout.trim().split("\n")[0] || "it listed no objects"));
      });
    });
    run.catch(() => cache.delete(key)); // try again next time
    cache.set(key, run);
  }
  return cache.get(key);
}

/** {names: Map|null, why: "no-hms" | "no-map" | an error message | ""} */
async function namesFor({ exe, haloreach, mapId }) {
  if (!exe) return { names: null, why: "no-hms" };
  try {
    const map = haloreach && mapFile(haloreach, mapId);
    if (!map) return { names: null, why: "no-map" };
    return { names: await dump(exe, map), why: "" };
  } catch (e) {
    return { names: null, why: e.message };
  }
}

module.exports = { findExe, mapFile, parseDump, pretty, namesFor };
