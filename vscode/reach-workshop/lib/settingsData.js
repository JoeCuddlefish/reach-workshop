// What the settings form shows and writes: a settings file (or pending changes) laid over the gametype's values.
"use strict";

const jsonc = require("./jsonc");

const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));

/**
 * `over` (a settings file, or pending changes) laid over `base` (the gametype's settings), the way RVT imports it:
 * objects merge key by key; the script's own lists (options, traits, strings, …) are replaced, so `over` decides
 * their length; other lists (teams, loadouts) are patched item by item, a null item keeping the gametype's.
 * Lists of plain values are replaced.
 */
function merge(base, over, segs = []) {
  if (over === undefined) return clone(base);
  if (Array.isArray(over)) {
    const b = Array.isArray(base) ? base : [];
    if (over.every((v) => v === null || typeof v !== "object") && b.every((v) => v === null || typeof v !== "object") && !over.includes(null)) return clone(over);
    const replaced = segs.length === 2 && segs[0] === "script";
    const length = replaced ? over.length : Math.max(over.length, b.length);
    const out = [];
    for (let i = 0; i < length; i++) out.push(over[i] === null || over[i] === undefined ? clone(b[i] === undefined ? null : b[i]) : merge(b[i], over[i], segs.concat(i)));
    return out;
  }
  if (isObj(over)) {
    const out = isObj(base) ? clone(base) : {};
    for (const [k, v] of Object.entries(over)) out[k] = merge(isObj(base) ? base[k] : undefined, v, segs.concat(k));
    return out;
  }
  return over;
}

function has(obj, k) {
  if (Array.isArray(obj)) return typeof k === "number" && k < obj.length && obj[k] !== null;
  return isObj(obj) && Object.prototype.hasOwnProperty.call(obj, k);
}

function getIn(obj, segs) {
  let o = obj;
  for (const s of segs) {
    if (o === null || typeof o !== "object") return undefined;
    o = o[s];
  }
  return o;
}

/**
 * What to write into `target` (the settings file, or the pending changes) to set `segs` to `value`, given
 * `merged` (what the form shows). Missing objects are created key by key, but a missing list is written whole:
 * RVT replaces scripted lists (options, traits, …) item by item, so a partial list would drop the rest.
 */
function plan(target, merged, segs, value) {
  let t = target;
  for (let i = 0; i < segs.length; i++) {
    if (!has(t, segs[i])) {
      for (let j = i; j < segs.length; j++) {
        const m = getIn(merged, segs.slice(0, j));
        if (Array.isArray(m)) {
          const whole = clone(m);
          jsonc.setIn(whole, segs.slice(j), value);
          return { path: segs.slice(0, j), value: whole };
        }
      }
      return { path: segs, value };
    }
    t = t[segs[i]];
  }
  return { path: segs, value };
}

/** What each sort_order name in format 1 is really called: they were one step off before 0.5.1. */
const RIGHT_NAMES = { ascending: "unused", "-1": "unused", ignored: "ascending", descending: "ignored", obsolete_2: "descending" };

/**
 * A settings file's text in the current format (2), so the form shows and writes the right names. The gametype it gives stays the same.
 * mcp/src/old_settings.rs does this to the file when it's built.
 */
function upgrade(text) {
  if (!text.trim()) return text;
  const settings = jsonc.parse(text);
  const stats = getIn(settings, ["script", "stats"]);
  const orders = Array.isArray(stats) ? stats.map((s) => (isObj(s) ? String(s.sort_order).trim().toLowerCase() : "")) : [];
  const version = isObj(settings) ? settings.format_version : 2;
  if (version === undefined ? !orders.includes("obsolete_2") : !(version < 2)) return text;
  orders.forEach((name, i) => {
    if (has(RIGHT_NAMES, name)) text = jsonc.setValue(text, ["script", "stats", i, "sort_order"], RIGHT_NAMES[name]);
  });
  return jsonc.setValue(text, ["format_version"], 2);
}

module.exports = { merge, plan, getIn, has, isObj, clone, upgrade };
