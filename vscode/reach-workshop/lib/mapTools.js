// The map buttons: a picture, a check against a gametype, a new empty map, and Halo Map Studio for editing by hand.
// Each runs the same tool an AI would use.
"use strict";
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const { MAPS } = require("./rvtNames");

const KEEP = 60; // pictures kept, newest first

/** Where the picture of this version of a map is kept: a changed map has no picture yet. */
function pictureFile(app, map, saved = fs.statSync(map).mtimeMs) {
  const key = `${path.resolve(map).toLowerCase()}|${saved}`;
  return path.join(app.context.globalStorageUri.fsPath, "map-pictures", `${crypto.createHash("sha1").update(key).digest("hex")}.png`);
}

/** The picture as a data: address, or null if it hasn't been made. */
function savedPicture(app, map) {
  try {
    return `data:image/png;base64,${fs.readFileSync(pictureFile(app, map)).toString("base64")}`;
  } catch {
    return null;
  }
}

/** After a change that doesn't alter what a map looks like (its title or file name): the picture `from` is the map's picture still. */
function keepPicture(app, from, map) {
  try {
    fs.renameSync(from, pictureFile(app, map));
  } catch {
    /* it had none */
  }
}

async function makePicture(app, map) {
  const out = pictureFile(app, map);
  const folder = path.dirname(out);
  fs.mkdirSync(folder, { recursive: true });
  const old = fs
    .readdirSync(folder)
    .map((f) => ({ f: path.join(folder, f), t: fs.statSync(path.join(folder, f)).mtimeMs }))
    .sort((a, b) => b.t - a.t);
  for (const { f } of old.slice(KEEP - 1)) fs.rmSync(f, { force: true });
  return app.client().call("map_picture", { map, output: out, size: [1200, 675] });
}

/**
 * Asks for a gametype: this workspace's projects first, then Saved and Built-in. Returns its path.
 * browse: asks for any other file; adds a Browse… row that uses it. (It goes away while typing, so Enter picks the best match.)
 */
async function pickGametype(app, title, { browse } = {}) {
  const items = browse ? [{ label: "$(folder-opened) Browse…", description: "Any gametype (.bin) on this PC", browse: true }] : [];
  const seen = new Set();
  const add = (label, file, description) => {
    const key = path.resolve(file).toLowerCase();
    if (!seen.has(key)) items.push({ label, description, file });
    seen.add(key);
  };
  for (const p of await app.findProjects()) {
    if (p.project && p.project.output && fs.existsSync(p.project.output)) add(p.project.name, p.project.output, "Project");
  }
  for (const [location, name] of [["saved", "Saved"], ["built_in", "Built-in"]]) {
    try {
      const { files } = await app.filesViews.gametype.listing(location);
      for (const f of [...files].sort((a, b) => (a.title || a.file_name).localeCompare(b.title || b.file_name))) add(f.title || f.file_name, f.path, `${name} · ${f.file_name}`);
    } catch {
      /* that folder isn't on this PC */
    }
  }
  const picked = await vscode.window.showQuickPick(items, { title, placeHolder: "Pick a gametype", matchOnDescription: true });
  if (picked && picked.browse) return browse();
  return picked && picked.file;
}

/** Base maps an empty map can be made on: the ones some map on this PC is built on. Forge World first. */
async function baseMaps(app) {
  const names = new Map(MAPS);
  const found = new Map();
  for (const location of ["built_in", "saved"]) {
    try {
      for (const f of (await app.filesViews.map.listing(location)).files) if (f.base_map_id) found.set(f.base_map_id, names.get(f.base_map_id) || `Map ${f.base_map_id}`);
    } catch {
      /* that folder isn't on this PC */
    }
  }
  return [...found].map(([id, label]) => ({ id, label })).sort((a, b) => (b.label === "Forge World") - (a.label === "Forge World") || a.label.localeCompare(b.label));
}

function register(app, cmd, { withProgress, showOverview }) {
  cmd("reachWorkshop.newMap", async () => {
    const base = await vscode.window.showQuickPick(await baseMaps(app), { title: "New Empty Map (1/2)", placeHolder: "Which map is it on?" });
    if (!base) return;
    const name = await vscode.window.showInputBox({
      title: "New Empty Map (2/2)",
      prompt: "Its title in the game. It goes in Built-in: leave MCC's menu and come back to see it.",
      value: `My ${base.label} Map`.slice(0, 32),
      validateInput: (v) => (!v.trim() ? "Give it a title." : v.trim().length > 32 ? "MCC allows 32 characters." : /[<>:"/\\|?*]/.test(v) ? 'A file name can\'t have < > : " / \\ | ? *' : null),
    });
    if (!name) return;
    const r = await withProgress(`Making ${name.trim()}…`, () => app.client().call("map_new", { base: String(base.id), name: name.trim(), title: name.trim(), location: "built_in" }));
    app.refreshTrees();
    showOverview(r.path);
    return r;
  });
}

module.exports = { register, pictureFile, keepPicture, savedPicture, makePicture, pickGametype, baseMaps };
