// Finds where a dotted path such as "general.round_limit" or "script.options[2].name" sits in
// JSON text (comments and trailing commas allowed), so that settings errors from ReachVariantTool can be underlined in the file.
"use strict";

/** Returns a map from path ("a.b[0].c") to {keyStart, keyEnd, valueStart, valueEnd} offsets. */
function index(text) {
  const out = new Map();
  let i = 0;
  // Whitespace, and the comments "JSON with Comments" allows.
  const ws = () => {
    for (;;) {
      while (i < text.length && /\s/.test(text[i])) i++;
      if (text[i] === "/" && text[i + 1] === "/") {
        while (i < text.length && text[i] !== "\n") i++;
      } else if (text[i] === "/" && text[i + 1] === "*") {
        const end = text.indexOf("*/", i + 2);
        i = end < 0 ? text.length : end + 2;
      } else {
        return;
      }
    }
  };
  const str = () => {
    const start = i;
    i++; // opening quote
    while (i < text.length && text[i] !== '"') i += text[i] === "\\" ? 2 : 1;
    i++;
    return { start, end: i, value: JSON.parse(text.slice(start, i)) };
  };
  const value = (path) => {
    ws();
    const start = i;
    const c = text[i];
    if (c === "{") {
      i++;
      ws();
      if (text[i] === "}") {
        i++;
      } else {
        for (;;) {
          ws();
          if (text[i] === "}") {
            i++; // after a trailing comma
            break;
          }
          if (text[i] !== '"') throw new Error(`Expected a key at ${i}`);
          const key = str();
          ws();
          i++; // colon
          const childPath = path ? `${path}.${key.value}` : key.value;
          const v = value(childPath);
          out.set(childPath, { keyStart: key.start, keyEnd: key.end, valueStart: v.start, valueEnd: v.end });
          ws();
          if (text[i] === ",") {
            i++;
            continue;
          }
          i++; // closing brace
          break;
        }
      }
    } else if (c === "[") {
      i++;
      ws();
      if (text[i] === "]") {
        i++;
      } else {
        for (let n = 0; ; n++) {
          ws();
          if (text[i] === "]") {
            i++; // after a trailing comma
            break;
          }
          const childPath = `${path}[${n}]`;
          const v = value(childPath);
          out.set(childPath, { keyStart: v.start, keyEnd: v.end, valueStart: v.start, valueEnd: v.end });
          ws();
          if (text[i] === ",") {
            i++;
            continue;
          }
          i++;
          break;
        }
      }
    } else if (c === '"') {
      str();
    } else {
      while (i < text.length && !/[\s,\]}]/.test(text[i])) i++;
    }
    return { start, end: i };
  };
  value("");
  return out;
}

/**
 * Locates the most specific part of `path` that exists in the text. Returns {start, end} offsets
 * (of the key, where there is one) or null.
 */
function locate(text, path) {
  let idx;
  try {
    idx = index(text);
  } catch {
    return null;
  }
  let p = path;
  while (p) {
    const hit = idx.get(p);
    if (hit) return { start: hit.keyStart, end: hit.keyEnd };
    const cut = Math.max(p.lastIndexOf("."), p.lastIndexOf("["));
    if (cut <= 0) break;
    p = p.slice(0, cut);
  }
  return null;
}

/** Splits an RVT import message "general.round_limit: value 99 ..." into its path and message. */
function splitMessage(message) {
  const m = /^([A-Za-z0-9_$.[\]]+): (.*)$/s.exec(message);
  return m ? { path: m[1], message: m[2] } : { path: null, message };
}

module.exports = { index, locate, splitMessage };
