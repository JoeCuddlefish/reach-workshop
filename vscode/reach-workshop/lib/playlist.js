// Playlists you make (`*.reach-playlist.json`), for MCC's Custom Games Browser. A playlist is a list of entries, each a
// gametype and the maps it's played on; a map with count 2 comes up twice as often. Files are named by where they
// live in MCC, which is all a playlist can use: "Built-in/My Gametype.bin", "Saved/My Map.mvar".
//
//   { "name": "Friday night", "entries": [ { "name": "My Gametype", "gametype": "Built-in/My Gametype.bin",
//       "maps": [ { "map": "Saved/My Map.mvar", "count": 2 } ] } ] }
//
// "Make Current" turns it into MCC's own PlaylistVariants.json through the mcc_set_playlist tool.
"use strict";

const fs = require("fs");
const path = require("path");
const jsonc = require("./jsonc");

const SUFFIX = ".reach-playlist.json";
const LOCATION_LABELS = { built_in: "Built-in", saved: "Saved" };
// Stands in for a file in MCC's playlist that isn't in Built-in or Saved any more (renamed or deleted).
const MISSING = "(missing)";
// MCC's limit for an entry's name ("Max 15 characters"). media/playlist-editor.js has it too.
const NAME_LIMIT = 15;

function ref(location, fileName) {
  return `${LOCATION_LABELS[location]}/${fileName}`;
}

/** "Built-in/X.bin" -> {location: "built_in", fileName: "X.bin"}; null if it isn't one. */
function parseRef(r) {
  const m = /^(Built-in|Saved)\/(.+)$/.exec(String(r || ""));
  if (!m || /[\\/]/.test(m[2])) return null;
  return { location: m[1] === "Built-in" ? "built_in" : "saved", fileName: m[2] };
}

/** As much of a gametype's title as fits in an entry's name. */
function shortName(title) {
  return String(title || "").slice(0, NAME_LIMIT).trim();
}

function blank(name) {
  return { name: name || "New playlist", entries: [] };
}

/** Reads a playlist file into {name, entries: [{name, gametype, maps: [{map, count}]}]}. Throws a readable error. */
function load(file) {
  let data;
  try {
    data = jsonc.parse(fs.readFileSync(file, "utf8"));
  } catch (e) {
    throw new Error(`${path.basename(file)} isn't valid JSON: ${e.message}`);
  }
  if (!data || typeof data !== "object" || Array.isArray(data)) throw new Error(`${path.basename(file)} must hold a JSON object.`);
  const entries = Array.isArray(data.entries) ? data.entries : [];
  return {
    name: typeof data.name === "string" && data.name ? data.name : path.basename(file, SUFFIX),
    entries: entries
      .filter((e) => e && typeof e === "object")
      .map((e) => ({
        name: typeof e.name === "string" ? e.name : "",
        gametype: typeof e.gametype === "string" ? e.gametype : "",
        maps: (Array.isArray(e.maps) ? e.maps : [])
          .map((m) => (typeof m === "string" ? { map: m, count: 1 } : m && typeof m === "object" ? { map: String(m.map || ""), count: Number.isInteger(m.count) ? m.count : 1 } : null))
          .filter((m) => m && m.map),
      })),
  };
}

function save(file, data) {
  const out = {
    name: data.name,
    entries: data.entries.map((e) => ({ name: e.name, gametype: e.gametype, maps: e.maps.map((m) => ({ map: m.map, count: m.count })) })),
  };
  fs.writeFileSync(file, JSON.stringify(out, null, 2) + "\n", "utf8");
}

/**
 * Problems that stop a playlist going to MCC: [{entry, message}]. `exists(ref)` says whether a gametype or map is
 * there now.
 */
function problems(data, exists) {
  const out = [];
  if (!data.entries.length) out.push({ entry: -1, message: "The playlist has no entries." });
  data.entries.forEach((e, i) => {
    const label = e.name || `Entry ${i + 1}`;
    if (e.name.length > NAME_LIMIT) out.push({ entry: i, message: `${label}: the name has ${e.name.length} characters. MCC allows ${NAME_LIMIT}.` });
    if (String(e.gametype).startsWith(MISSING)) out.push({ entry: i, message: `${label}: MCC can't find its gametype (renamed or deleted). Pick one.` });
    else if (!parseRef(e.gametype) || !/\.bin$/i.test(e.gametype)) out.push({ entry: i, message: `${label}: pick a gametype.` });
    else if (!exists(e.gametype)) out.push({ entry: i, message: `${label}: ${e.gametype} isn't there any more.` });
    if (!e.maps.length) out.push({ entry: i, message: `${label}: add at least one map.` });
    for (const m of e.maps) {
      if (String(m.map).startsWith(MISSING)) out.push({ entry: i, message: `${label}: MCC can't find one of its maps (renamed or deleted). Remove it or pick another.` });
      else if (!parseRef(m.map) || !/\.mvar$/i.test(m.map)) out.push({ entry: i, message: `${label}: ${m.map} isn't a Built-in or Saved map.` });
      else if (!exists(m.map)) out.push({ entry: i, message: `${label}: ${m.map} isn't there any more.` });
      if (!(m.count >= 1 && m.count <= 99)) out.push({ entry: i, message: `${label}: ${m.map} count must be 1 to 99.` });
    }
  });
  return out;
}

/**
 * Points a playlist file at files' new names after renames ([{from_path, to_path}]). `folders` maps a folder path
 * (lowercase, resolved) to its location id. Returns true if the file changed.
 */
function retarget(file, renames, folders) {
  const refOf = (p) => {
    const loc = folders[path.resolve(path.dirname(p)).toLowerCase()];
    return loc ? ref(loc, path.basename(p)) : null;
  };
  const map = new Map();
  for (const r of renames) {
    const a = refOf(r.from_path);
    const b = refOf(r.to_path);
    if (a && b && a !== b) map.set(a, b);
  }
  if (!map.size) return false;
  const data = load(file);
  let changed = false;
  for (const e of data.entries) {
    if (map.has(e.gametype)) {
      e.gametype = map.get(e.gametype);
      changed = true;
    }
    for (const m of e.maps) {
      if (map.has(m.map)) {
        m.map = map.get(m.map);
        changed = true;
      }
    }
  }
  if (changed) save(file, data);
  return changed;
}

module.exports = { SUFFIX, LOCATION_LABELS, MISSING, NAME_LIMIT, ref, parseRef, shortName, blank, load, save, problems, retarget };
