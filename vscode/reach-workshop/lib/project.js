// Projects: a *.reach.json file that ties a gametype to the script and settings it's built from.
"use strict";
const fs = require("fs");
const path = require("path");

const PROJECT_SUFFIX = ".reach.json";
const SETTINGS_SUFFIX = ".reach-settings.json";

function samePath(a, b) {
  if (!a || !b) return false;
  const na = path.resolve(a);
  const nb = path.resolve(b);
  return process.platform === "win32" ? na.toLowerCase() === nb.toLowerCase() : na === nb;
}

/** Reads a project file. Throws with a readable message if it's malformed. */
function load(file) {
  const dir = path.dirname(file);
  let data;
  try {
    data = JSON.parse(fs.readFileSync(file, "utf8"));
  } catch (e) {
    throw new Error(`${path.basename(file)} isn't valid JSON: ${e.message}`);
  }
  if (!data || typeof data !== "object") throw new Error(`${path.basename(file)} must contain a JSON object.`);
  for (const key of ["variant", "script"]) {
    if (typeof data[key] !== "string" || !data[key]) throw new Error(`${path.basename(file)} needs a "${key}" path.`);
  }
  const abs = (p) => (p ? path.resolve(dir, p) : null);
  return {
    file,
    dir,
    name: data.name || path.basename(file).slice(0, -PROJECT_SUFFIX.length),
    variant: abs(data.variant),
    script: abs(data.script),
    settings: abs(data.settings),
    output: abs(data.output) || abs(data.variant),
    inlineIfs: typeof data.inline_ifs === "boolean" ? data.inline_ifs : null,
    data,
  };
}

/** The file name the AI tools and Alphabetize give a gametype with this title (empty if none is usable). */
function titleFileName(title) {
  const clean = String(title).replace(/[<>:"/\\|?*\u0000-\u001f]/g, "").trim().replace(/\.+$/, "");
  return clean ? clean + ".bin" : "";
}

/** The file in a folder that already has this name, also if Alphabetize put "zz " in front of it, or ! as 0.4.3 did ("" if there's none). */
function nameTaken(folder, name) {
  return [name, "zz " + name, "!" + name].find((n) => fs.existsSync(path.join(folder, n))) || "";
}

/** A file-name-safe version of a title. */
function safeName(name) {
  const cleaned = String(name)
    .replace(/[<>:"/\\|?*\u0000-\u001f]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/[. ]+$/, "");
  return cleaned || "Gametype";
}

function relative(from, to) {
  const rel = path.relative(from, to);
  return rel.split(path.sep).join("/");
}

/** How a project file stores a path: relative when it's inside the project's folder, else absolute. */
function portable(dir, p) {
  const rel = path.relative(dir, p);
  if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) return path.resolve(p).split(path.sep).join("/");
  return rel.split(path.sep).join("/");
}

/**
 * Points a project's gametype and output at a file's new name after it was renamed (by
 * alphabetize). `renames` are {from_path, to_path}. Returns true if the project file changed.
 */
function retarget(file, renames) {
  const data = JSON.parse(fs.readFileSync(file, "utf8"));
  const dir = path.dirname(file);
  let changed = false;
  for (const key of ["variant", "output"]) {
    if (typeof data[key] !== "string" || !data[key]) continue;
    const abs = path.resolve(dir, data[key]);
    const r = renames.find((x) => samePath(x.from_path, abs));
    if (r) {
      data[key] = portable(dir, r.to_path);
      changed = true;
    }
  }
  if (changed) fs.writeFileSync(file, JSON.stringify(data, null, 2) + "\n", "utf8");
  return changed;
}

/**
 * Creates a project folder for a gametype:
 *   <folder>/<name>/<name>.reach.json        the project
 *   <folder>/<name>/base/<original>.bin      a copy of the gametype, never changed
 *   <folder>/<name>/<name>.rvt               its script, decompiled (.rvt: Lua extensions mark errors in .lua, and "megalo" is the official tools' language)
 *   <folder>/<name>/<name>.reach-settings.json  its settings
 *   <folder>/<name>/<name>.bin               the build output (written by Build)
 * `client` is an McpClient. Returns the loaded project.
 */
async function create(client, { source, folder, name, inlineIfs }) {
  name = safeName(name);
  const dir = path.join(folder, name);
  const projectFile = path.join(dir, name + PROJECT_SUFFIX);
  if (fs.existsSync(projectFile)) throw new Error(`${projectFile} already exists.`);
  fs.mkdirSync(path.join(dir, "base"), { recursive: true });
  const base = path.join(dir, "base", path.basename(source));
  fs.copyFileSync(source, base);
  const script = path.join(dir, name + ".rvt");
  const settings = path.join(dir, name + SETTINGS_SUFFIX);
  await client.call("rvt_decompile", { variant: base, output_file: script });
  await client.call("rvt_get_settings", { variant: base, save_to: settings });
  // Point the settings file at the schema, for editors other than VS Code too.
  try {
    const s = JSON.parse(fs.readFileSync(settings, "utf8"));
    fs.writeFileSync(settings, JSON.stringify(Object.assign({ $comment: "Applied before the script is compiled. Only the settings present here change; delete any you don't want to manage here." }, s), null, 2) + "\n", "utf8");
  } catch {
    /* leave the file as exported */
  }
  const data = {
    name,
    variant: relative(dir, base),
    script: relative(dir, script),
    settings: relative(dir, settings),
    output: name + ".bin",
  };
  if (typeof inlineIfs === "boolean") data.inline_ifs = inlineIfs;
  fs.writeFileSync(projectFile, JSON.stringify(data, null, 2) + "\n", "utf8");
  return load(projectFile);
}

/** Writes a project file that links an existing script to a gametype. */
function link({ script, variant, output, settings }) {
  const dir = path.dirname(script);
  const stem = path.basename(script).replace(/\.[^.]+$/, "");
  const projectFile = path.join(dir, safeName(stem) + PROJECT_SUFFIX);
  if (fs.existsSync(projectFile)) throw new Error(`${projectFile} already exists.`);
  const data = { name: stem, variant: portable(dir, variant), script: portable(dir, script) };
  if (settings) data.settings = portable(dir, settings);
  data.output = portable(dir, output || path.join(dir, safeName(stem) + ".bin"));
  fs.writeFileSync(projectFile, JSON.stringify(data, null, 2) + "\n", "utf8");
  return load(projectFile);
}


// --- Matching a script to its gametype by name ---------------------------------------------

const STOP_WORDS = new Set(["main", "lua", "megalo", "rvt", "script", "scripts", "final", "new", "test", "copy", "the", "src", "code"]);

/** Lower-case words of a name, split at punctuation and camelCase, without version numbers. */
function nameWords(s) {
  return String(s || "")
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter((w) => w && !/^v?\d+$/.test(w));
}

function compact(s) {
  return String(s || "").toLowerCase().replace(/[^a-z0-9]/g, "");
}

/**
 * How well a gametype's title and file name match a script's file name: 0 for no match.
 * Counts shared words, the title's initials (TK_main.lua ~ "Team King"), and one name
 * containing the other.
 */
function matchScore(scriptPath, info) {
  const words = nameWords(path.basename(scriptPath).replace(/\.[^.]+$/, "")).filter((w) => !STOP_WORDS.has(w));
  if (!words.length) return 0;
  const fileStem = String(info.file_name || "").replace(/\.[^.]+$/, "");
  const theirs = new Set([...nameWords(info.title), ...nameWords(fileStem)]);
  let score = 0;
  for (const w of words) if (w.length >= 2 && theirs.has(w)) score += 2;
  for (const src of [info.title, fileStem]) {
    const ws = nameWords(src);
    if (ws.length >= 2 && words.includes(ws.map((w) => w[0]).join(""))) {
      score += 3;
      break;
    }
  }
  const mine = compact(words.join(""));
  const title = compact(info.title || fileStem);
  if (title.length >= 4 && mine.includes(title)) score += 3;
  else if (mine.length >= 4 && title.includes(mine)) score += 2;
  return score;
}

/**
 * Candidates ({info, location, ...}) sorted best match first. Each gets a `score`; files in the
 * script's own folder get a bonus.
 */
function rankGametypes(scriptPath, candidates) {
  const dir = path.dirname(scriptPath);
  return candidates
    .map((c) => {
      let score = matchScore(scriptPath, c.info);
      if (samePath(path.dirname(c.info.path), dir)) score += 4;
      return Object.assign({}, c, { score });
    })
    .sort((a, b) => b.score - a.score || String(a.info.title || a.info.file_name).localeCompare(String(b.info.title || b.info.file_name)));
}

/** The gametype in the same folder with the same file name as a script (My Mode.lua, My Mode.bin), or null. */
function neighbourGametype(script) {
  const dir = path.dirname(script);
  const want = (path.basename(script).replace(/\.[^.]+$/, "") + ".bin").toLowerCase();
  try {
    const hit = fs.readdirSync(dir).find((f) => f.toLowerCase() === want);
    return hit ? path.join(dir, hit) : null;
  } catch {
    return null;
  }
}

module.exports = {
  neighbourGametype,
  titleFileName, nameTaken, load, create, link, retarget, portable, samePath, safeName, matchScore, rankGametypes, nameWords, PROJECT_SUFFIX, SETTINGS_SUFFIX };
