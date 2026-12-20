// JSON with comments, as settings files allow: // and /* */ comments and trailing commas.
// Also edits such text in place: set or remove one value, leaving comments and layout alone.
"use strict";

const jsonPath = require("./jsonPath");

/** Blanks out comments and trailing commas (keeping every line break), so JSON.parse can read the rest. */
function strip(text) {
  const out = text.split("");
  let lastComma = -1;
  for (let i = 0; i < text.length; ) {
    const c = text[i];
    if (c === '"') {
      lastComma = -1;
      for (i++; i < text.length && text[i] !== '"'; ) i += text[i] === "\\" ? 2 : 1;
      i++;
    } else if (c === "/" && text[i + 1] === "/") {
      for (; i < text.length && text[i] !== "\n"; i++) out[i] = " ";
    } else if (c === "/" && text[i + 1] === "*") {
      const end = text.indexOf("*/", i + 2);
      const stop = end < 0 ? text.length : end + 2;
      for (; i < stop; i++) if (text[i] !== "\n" && text[i] !== "\r") out[i] = " ";
    } else if (c === ",") {
      lastComma = i++;
    } else if (c === "}" || c === "]") {
      if (lastComma >= 0) out[lastComma] = " ";
      lastComma = -1;
      i++;
    } else {
      if (!/\s/.test(c)) lastComma = -1;
      i++;
    }
  }
  return out.join("");
}

function parse(text) {
  return JSON.parse(strip(text));
}

/** ["team", "teams", 2, "enabled"] -> "team.teams[2].enabled" (jsonPath's form). */
function pathOf(segments) {
  return segments.reduce((p, s) => (typeof s === "number" ? `${p}[${s}]` : p ? `${p}.${s}` : String(s)), "");
}

/** Skips whitespace and comments from i; returns the next index with real content. */
function skip(text, i) {
  for (;;) {
    while (i < text.length && /\s/.test(text[i])) i++;
    if (text[i] === "/" && text[i + 1] === "/") {
      while (i < text.length && text[i] !== "\n") i++;
    } else if (text[i] === "/" && text[i + 1] === "*") {
      const end = text.indexOf("*/", i + 2);
      i = end < 0 ? text.length : end + 2;
    } else {
      return i;
    }
  }
}

function lineStart(text, i) {
  const n = text.lastIndexOf("\n", i - 1);
  return n < 0 ? 0 : n + 1;
}

function indentAt(text, i) {
  const s = lineStart(text, i);
  return /^[ \t]*/.exec(text.slice(s))[0];
}

/** The file's indentation unit: from its first indented line, else two spaces. */
function unitOf(text) {
  const m = /\n([ \t]+)\S/.exec(text);
  return m ? m[1] : "  ";
}

/** JSON for `value`, its later lines indented to sit at `indent`. */
function format(value, unit, indent) {
  return JSON.stringify(value, null, unit).replace(/\n/g, "\n" + indent);
}

/** Nested objects (or arrays, for numeric segments) leading to `value`. */
function build(segments, value) {
  let v = value;
  for (let i = segments.length - 1; i >= 0; i--) {
    const s = segments[i];
    if (typeof s === "number") {
      const arr = new Array(s + 1).fill(null);
      arr[s] = v;
      v = arr;
    } else {
      v = { [s]: v };
    }
  }
  return v;
}

function setIn(obj, segments, value) {
  let o = obj;
  for (let i = 0; i < segments.length - 1; i++) {
    const s = segments[i];
    if (o[s] === null || typeof o[s] !== "object") o[s] = typeof segments[i + 1] === "number" ? [] : {};
    o = o[s];
  }
  o[segments[segments.length - 1]] = value;
  return obj;
}

function rootRange(text) {
  const start = skip(text, 0);
  if (text[start] !== "{") return null;
  // The root's end: jsonPath.index walks the whole value, so find the matching brace by stripping strings/comments.
  const plain = strip(text);
  let depth = 0;
  let inString = false;
  for (let i = start; i < plain.length; i++) {
    const c = plain[i];
    if (inString) {
      if (c === "\\") i++;
      else if (c === '"') inString = false;
    } else if (c === '"') inString = true;
    else if (c === "{" || c === "[") depth++;
    else if (c === "}" || c === "]") {
      depth--;
      if (depth === 0) return { valueStart: start, valueEnd: i + 1 };
    }
  }
  return null;
}

/**
 * Sets the value at `segments` (["general", "round_limit"]) in JSON-with-comments text and returns the new text.
 * An existing value is replaced where it stands; a missing key is added at the end of the nearest object that
 * exists, with the file's indentation. Everything else, comments included, stays as it was.
 */
function setValue(text, segments, value) {
  const unit = unitOf(text);
  let root = text.trim() ? rootRange(text) : null;
  if (!root) {
    if (text.trim()) throw new Error("The settings file must hold a JSON object.");
    return format(build(segments, value), unit, "") + "\n";
  }
  const idx = jsonPath.index(text);
  const exact = segments.length ? idx.get(pathOf(segments)) : root;
  if (exact) {
    const indent = segments.length ? indentAt(text, exact.keyStart) : "";
    return text.slice(0, exact.valueStart) + format(value, unit, indent) + text.slice(exact.valueEnd);
  }
  // The deepest container that exists.
  let k = segments.length - 1;
  let container = null;
  for (; k >= 0; k--) {
    container = k === 0 ? root : idx.get(pathOf(segments.slice(0, k)));
    if (container) break;
  }
  const rest = segments.slice(k);
  const open = text[container.valueStart];
  if (open !== "{" || typeof rest[0] === "number") {
    // An array, null or other value where an object would go: replace that whole value.
    const prefix = segments.slice(0, k);
    let current = null;
    try {
      current = JSON.parse(strip(text.slice(container.valueStart, container.valueEnd)));
    } catch {
      current = null;
    }
    const merged = current !== null && typeof current === "object" ? setIn(JSON.parse(JSON.stringify(current)), rest, value) : build(rest, value);
    return prefix.length ? setValue(text, prefix, merged) : format(merged, unit, "") + text.slice(container.valueEnd);
  }
  const member = `"${String(rest[0]).replace(/["\\]/g, "\\$&")}": `;
  const memberValue = rest.length > 1 ? build(rest.slice(1), value) : value;
  // The object's direct members, to place the new one after the last.
  const base = k === 0 ? "" : pathOf(segments.slice(0, k)) + ".";
  let last = null;
  for (const [p, r] of idx) {
    if (!p.startsWith(base) || p.length <= base.length) continue;
    const tail = p.slice(base.length);
    if (/[.[]/.test(tail)) continue;
    if (r.keyStart > container.valueStart && r.valueEnd < container.valueEnd && (!last || r.keyStart > last.keyStart)) last = r;
  }
  const close = container.valueEnd - 1;
  const parentIndent = k === 0 ? indentAt(text, container.valueStart) : indentAt(text, idx.get(pathOf(segments.slice(0, k))).keyStart);
  const childIndent = last ? indentAt(text, last.keyStart) : parentIndent + unit;
  const entry = member + format(memberValue, unit, childIndent);
  const before = text.slice(lineStart(text, close), close);
  let out;
  if (last && text.lastIndexOf("\n", close) < container.valueStart) {
    // A one-line object with members: keep it on one line.
    const at = skip(text, last.valueEnd) === close ? last.valueEnd : skip(text, last.valueEnd) + 1;
    const comma = text[skip(text, last.valueEnd)] === ",";
    return text.slice(0, comma ? at : last.valueEnd) + (comma ? " " : ", ") + member + JSON.stringify(memberValue) + text.slice(comma ? at : last.valueEnd);
  }
  if (/^[ \t]*$/.test(before) && text.lastIndexOf("\n", close) > container.valueStart) {
    // The closing brace is on its own line: add the member on the line before it.
    const at = lineStart(text, close);
    out = text.slice(0, at) + childIndent + entry + "\n" + text.slice(at);
  } else {
    out = text.slice(0, close) + "\n" + childIndent + entry + "\n" + parentIndent + text.slice(close);
  }
  if (last) {
    const next = skip(text, last.valueEnd);
    if (text[next] !== ",") out = out.slice(0, last.valueEnd) + "," + out.slice(last.valueEnd);
  }
  return out;
}

/** Removes the member at `segments` (an object key), with its comma and any comment on its line. */
function removeValue(text, segments) {
  const idx = jsonPath.index(text);
  const r = idx.get(pathOf(segments));
  if (!r || typeof segments[segments.length - 1] === "number") return text;
  let start = r.keyStart;
  const ls = lineStart(text, start);
  if (/^[ \t]*$/.test(text.slice(ls, start))) start = ls;
  let end = r.valueEnd;
  let i = end;
  while (i < text.length && /[ \t]/.test(text[i])) i++;
  let hadComma = false;
  if (text[i] === ",") {
    hadComma = true;
    end = i + 1;
    i++;
  }
  while (i < text.length && /[ \t]/.test(text[i])) i++;
  if (text[i] === "/" && text[i + 1] === "/") while (i < text.length && text[i] !== "\n") i++;
  if (start === ls && (text[i] === "\n" || text[i] === "\r" || i >= text.length)) {
    if (text[i] === "\r") i++;
    if (text[i] === "\n") i++;
    end = i;
  }
  let out = text.slice(0, start) + text.slice(end);
  if (!hadComma) {
    // It was the last member: drop the comma before it, if the one before it had one.
    let j = start - 1;
    while (j >= 0) {
      const c = out[j];
      if (/\s/.test(c)) j--;
      else if (c === "/" && out[j - 1] === "*") j = out.lastIndexOf("/*", j - 1) - 1;
      else break;
    }
    // A // comment between the previous member and this one: look before it.
    const lineBefore = out.slice(lineStart(out, j), j + 1);
    const cm = lineBefore.indexOf("//");
    if (cm >= 0) j = lineStart(out, j) + cm - 1;
    while (j >= 0 && /\s/.test(out[j])) j--;
    if (out[j] === ",") out = out.slice(0, j) + out.slice(j + 1);
  }
  return out;
}

module.exports = { strip, parse, pathOf, setValue, removeValue, setIn };
