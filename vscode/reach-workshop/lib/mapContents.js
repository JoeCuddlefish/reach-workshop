// What's in a map variant (.mvar): its base map, budget, Forge labels and every placed object.
// Decoding is done by Sopitive's hms-mvar.js (lib/vendor/hms-mvar, PolyForm Noncommercial 1.0.0), which reads the
// file only. This module turns its output into names and rows for the Overview.
"use strict";

const fs = require("fs");
const { MAPS } = require("./rvtNames");

let decoder = null;
function hms() {
  if (!decoder) {
    const had = Object.prototype.hasOwnProperty.call(globalThis, "HmsMvar");
    decoder = require("./vendor/hms-mvar/hms-mvar.classic.js");
    if (!had) delete globalThis.HmsMvar; // it also sets a global for web pages; the extension host doesn't need it
  }
  return decoder;
}

// Halo: Reach's multiplayer object types (the 5-bit type every placed object stores). Weapon (1), the three
// teleporters (12-14) and the named location (19) are the ones the decoder treats specially.
const TYPES = [
  "Object", "Weapon", "Grenade", "Projectile", "Powerup", "Equipment", "Ammo Pack", "Light Vehicle", "Heavy Vehicle",
  "Flying Vehicle", "Turret", "Device", "Teleporter (Two-Way)", "Teleporter (Sender)", "Teleporter (Receiver)",
  "Spawn Point", "Respawn Zone", "Secondary Objective", "Primary Objective", "Named Location", "Danger Zone",
  "Fireteam 1 Respawn Zone", "Fireteam 2 Respawn Zone", "Fireteam 3 Respawn Zone", "Fireteam 4 Respawn Zone",
  "Safe Zone", "Kill Zone", "Camera Position",
];
const TEAMS = ["Red", "Blue", "Green", "Orange", "Purple", "Gold", "Brown", "Pink", "Neutral"];
const CHANNELS = ["Alpha", "Bravo", "Charlie", "Delta", "Echo", "Foxtrot", "Golf", "Hotel", "India", "Juliet", "Kilo", "Lima", "Mike", "November", "Oscar", "Papa", "Quebec", "Romeo", "Sierra", "Tango", "Uniform", "Victor", "Whiskey", "X-ray", "Yankee", "Zulu"];
const MAP_NAMES = new Map(MAPS);

const typeName = (t) => TYPES[t] || `Type ${t}`;
const teamName = (t) => (t === null || t === undefined ? "" : TEAMS[t] || `Team ${t}`);
const baseMapName = (id) => MAP_NAMES.get(id) || (id ? `Map ${id}` : "");

const readable = (s) => (s && !/[\uFFFD\u0000-\u001F]/.test(s) ? s : "");

/** Reads a map variant. Throws with a plain message if it can't be read. */
function read(file) {
  const H = hms();
  let v;
  try {
    v = H.parse(fs.readFileSync(file));
  } catch (e) {
    if (e instanceof H.Error) throw new Error(e.message);
    throw e;
  }
  const objects = v.objects.map((o) => {
    const other = [];
    if (o.extra.teleporterChannel !== undefined) other.push(`Channel ${CHANNELS[o.extra.teleporterChannel] || o.extra.teleporterChannel}`);
    if (o.extra.weaponClips) other.push(`${o.extra.weaponClips} spare clip${o.extra.weaponClips === 1 ? "" : "s"}`);
    if (o.shape && o.shape.type !== "none") other.push(`${o.shape.type} shape`);
    if (o.placement.symmetry && o.placement.symmetry !== "both") other.push(`${o.placement.symmetry} only`);
    if (o.parentSlot !== null) other.push(`attached to #${o.parentSlot}`);
    return {
      slot: o.slot,
      label: o.label || "",
      type: o.objectType,
      typeName: typeName(o.objectType),
      item: `${o.paletteIndex}.${o.variantIndex}`,
      team: teamName(o.team),
      spawnSequence: o.spawnSequence,
      respawnTime: o.respawnTime,
      physics: o.placement.physics || "",
      atStart: o.placement.placedAtStart,
      x: o.x,
      y: o.y,
      z: o.z,
      yaw: o.yaw,
      other: other.join(", "),
    };
  });
  const count = (key) => {
    const m = new Map();
    for (const o of objects) m.set(o[key], (m.get(o[key]) || 0) + 1);
    return m;
  };
  return {
    game: v.game,
    title: v.header.title,
    author: readable(v.header.author), // MCC's own files hold an unreadable byte here
    editor: readable(v.header.editor),
    mapId: v.map.mapId,
    baseMap: baseMapName(v.map.mapId),
    budget: v.budget,
    labels: v.labels, // every label the map defines, used or not
    labelCounts: count("label"),
    typeCounts: count("typeName"),
    objects,
    // A changed title leaves an old checksum behind. The game ignores it, so there is nothing to tell anyone.
    warnings: v.warnings.filter((w) => !/SHA-1/.test(w)),
  };
}

module.exports = { read, TYPES, TEAMS, typeName, teamName, baseMapName };
