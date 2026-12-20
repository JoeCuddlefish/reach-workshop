// What a Megalo script means at a point in its text: the aliases in scope, what type something is, which function is being
// called. For autocomplete, hover help and argument hints (no VS Code API, so unit tests can load it).
"use strict";
const api = require("./megalo-api.json");

const NESTED = ["number", "object", "player", "team", "timer"];
const HOLDERS = new Set(["object", "player", "team"]); // types whose variables are written <type>.number[0] and so on
const NAMESPACES = { game: "Game settings and state", global: "Global variables", temporaries: "Temporary variables: reset every time the script runs", enums: "Built-in lists of values" };
const KEYWORDS = new Set("do end if then altif alt elseif else for each and or not function enum alias declare allocate on inline".split(" "));

const byOwner = new Map();
for (const e of api.entries) {
  if (!byOwner.has(e.o)) byOwner.set(e.o, new Map());
  const names = byOwner.get(e.o);
  for (const n of [e.n, e.a]) {
    if (!n) continue;
    if (!names.has(n)) names.set(n, []);
    names.get(n).push(e);
  }
}
const entriesOf = (owner, name) => (byOwner.get(owner) && byOwner.get(owner).get(name)) || null;

const TOKEN = /--\[(=*)\[[\s\S]*?(?:\]\1\]|$)|--[^\n]*|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?|`(?:\\.|[^`\\\n])*`?|[A-Za-z_]\w*|-?\d\w*%?|[^\s]/g;
const isWord = (t) => !!t && /^[A-Za-z_]/.test(t.text);

/** Reads a whole script: {symbols, at(offset)}. Never throws on half-typed code. */
function analyze(text) {
  const tokens = [];
  const dark = []; // comments and strings: [start, end, kind]
  let masked = "";
  let done = 0;
  for (const m of text.matchAll(TOKEN)) {
    const t = { text: m[0], start: m.index, end: m.index + m[0].length };
    const kind = t.text.startsWith("--") ? "comment" : /^["'`]/.test(t.text) ? "string" : null;
    if (kind) {
      dark.push([t.start, t.end, kind]);
      const inner = t.text.replace(/[^\n]/g, " ");
      masked += text.slice(done, t.start) + (kind === "string" ? t.text[0] + inner.slice(1) : inner);
      done = t.end;
    }
    if (kind === "comment") t.comment = true;
    tokens.push(t);
  }
  masked += text.slice(done);

  const root = { start: 0, end: text.length + 1, parent: null, symbols: new Map() };
  let scope = root;
  const scopes = [root];
  const all = [];
  const conditions = [];
  const notes = new Map(); // "global.number[0]" -> the comment after its declaration
  const open = (at) => scopes.push((scope = { start: at, end: text.length + 1, parent: scope, symbols: new Map() }));
  const close = (at) => {
    if (!scope.parent) return;
    scope.end = at;
    scope = scope.parent;
  };
  const define = (sym) => {
    if (!scope.symbols.has(sym.name)) scope.symbols.set(sym.name, []);
    scope.symbols.get(sym.name).push(sym);
    all.push(sym);
  };
  const code = tokens.filter((t) => !t.comment);
  /** The chain starting at code[i], such as player.number[0], and the index after it. */
  const chainAt = (i) => {
    let j = i + 1;
    for (;;) {
      if (code[j] && code[j].text === "[" && code[j + 2] && code[j + 2].text === "]") j += 3;
      else if (code[j] && code[j].text === "." && isWord(code[j + 1])) j += 2;
      else break;
    }
    return [code.slice(i, j).map((t) => t.text).join(""), j];
  };
  const noteAfter = (last) => {
    const eol = text.indexOf("\n", last.end);
    const line = text.slice(last.end, eol < 0 ? text.length : eol);
    const m = line.match(/--(?!\[=*\[)\s*(.*\S)/);
    return m ? m[1] : "";
  };
  let cond = null;
  const endCondition = (at) => {
    if (cond === null) return;
    conditions.push([cond, at]);
    cond = null;
  };
  for (let i = 0; i < code.length; i++) {
    const t = code[i];
    if (!isWord(t) || (code[i - 1] && code[i - 1].text === ".")) continue;
    const next = code[i + 1];
    switch (t.text) {
      case "do":
        endCondition(t.start);
        open(t.end);
        break;
      case "if":
        endCondition(t.start);
        open(t.end);
        cond = t.end;
        break;
      case "altif":
      case "elseif":
        endCondition(t.start);
        close(t.start);
        open(t.end);
        cond = t.end;
        break;
      case "alt":
      case "else":
        endCondition(t.start);
        close(t.start);
        open(t.end);
        break;
      case "then":
        endCondition(t.start);
        break;
      case "end":
        endCondition(t.start);
        close(t.end);
        break;
      case "function":
        endCondition(t.start);
        if (isWord(next)) define({ kind: "function", name: next.text, start: next.start, end: next.end });
        if (isWord(next)) i++;
        open(t.end);
        break;
      case "enum": {
        if (!isWord(next)) break;
        const sym = { kind: "enum", name: next.text, start: next.start, end: next.end, values: [] };
        let j = i + 2;
        for (; j < code.length && code[j].text !== "end"; j++) {
          if (code[j].text === "=") {
            // Nothing after the = yet: go on to the next word, or this would never end.
            if (code[j + 1] && code[j + 1].text !== "end") j = chainAt(j + 1)[1] - 1;
          } else if (isWord(code[j])) sym.values.push({ name: code[j].text, start: code[j].start, end: code[j].end });
        }
        define(sym);
        i = j;
        break;
      }
      case "alias": {
        endCondition(t.start);
        if (!isWord(next)) break;
        const sym = { kind: "alias", name: next.text, start: next.start, end: next.end, value: "" };
        let last = next;
        let j = i + 2;
        if (code[j] && code[j].text === "=" && code[j + 1] && !KEYWORDS.has(code[j + 1].text.replace("allocate", ""))) {
          j++;
          if (code[j].text === "=") j++; // RVT takes == here too
          let before = "";
          if (code[j] && code[j].text === "allocate") {
            before = "allocate ";
            j++;
            if (code[j] && code[j].text === "temporary") {
              before += "temporary ";
              j++;
            }
          }
          if (code[j]) {
            const [chain, after] = chainAt(j);
            sym.value = before + chain;
            j = after;
          }
          last = code[j - 1];
        }
        sym.note = noteAfter(last);
        define(sym);
        i = j - 1;
        break;
      }
      case "declare": {
        endCondition(t.start);
        if (!isWord(next)) break;
        const [chain, after] = chainAt(i + 1);
        let last = code[after - 1];
        const eol = text.indexOf("\n", last.end);
        for (let j = after; j < code.length && (eol < 0 || code[j].start < eol); j++) last = code[j];
        const note = noteAfter(last);
        if (note) notes.set(chain, note);
        i = after - 1;
        break;
      }
      case "for":
      case "on":
        endCondition(t.start);
    }
  }
  if (cond !== null) conditions.push([cond, text.length + 1]);

  const scopeAt = (offset) => {
    let best = root;
    for (const s of scopes) if (s.start <= offset && offset < s.end && s.start >= best.start) best = s;
    return best;
  };
  const script = {
    text,
    masked,
    symbols: all,
    notes,
    /** "comment", "string" or null. */
    darkAt: (offset) => (dark.find(([a, b, k]) => offset > a && (offset < b || (k === "comment" && offset === b && text.startsWith("--", a) && !/^--\[=*\[/.test(text.slice(a, a + 12))))) || [])[2] || null,
    inCondition: (offset) => conditions.some(([a, b]) => offset > a && offset <= b),
    /** The alias, function or enum a name means at a point: the nearest block's, and the latest one there. */
    lookup(name, offset, want = () => true) {
      for (let s = scopeAt(offset); s; s = s.parent) {
        const list = s.symbols.get(name) || [];
        for (let i = list.length - 1; i >= 0; i--) if (list[i].end <= offset && want(list[i])) return list[i];
      }
      return null;
    },
    visible(offset) {
      const out = new Map();
      for (let s = scopeAt(offset); s; s = s.parent) {
        for (const [name, list] of s.symbols) {
          for (const sym of [...list].reverse()) {
            const key = `${name} ${sym.kind === "alias" ? aliasInfo(script, sym).relative : ""}`;
            if (sym.end < offset && !out.has(key)) out.set(key, sym);
          }
        }
      }
      return [...out.values()];
    },
  };
  return script;
}

/** "a.b[0].c(x)" as [{name, indexed, called}]. Text inside the brackets doesn't matter. */
function segments(chain) {
  const out = [];
  for (const m of chain.matchAll(/([A-Za-z_]\w*)\s*(\[[^\]]*\])?\s*(\([^()]*\))?/g)) {
    if (m.index && chain[m.index - 1] !== ".") continue;
    out.push({ name: m[1], indexed: !!m[2], called: !!m[3] });
  }
  return out;
}

/** What an alias stands for: {type, relative}. relative is the type it's a member of, as in alias x = player.number[0]. */
function aliasInfo(script, sym) {
  if (sym.info) return sym.info;
  sym.info = { type: null, relative: null }; // in case it refers to itself
  let value = sym.value;
  const temp = value.match(/^allocate temporary (\w+)/);
  if (temp) return (sym.info = { type: temp[1], relative: null });
  value = value.replace(/^allocate /, "");
  if (/^-?\d/.test(value)) return (sym.info = { type: "number", relative: null, constant: true });
  const r = resolve(script, value, sym.start);
  if (r) return (sym.info = { type: r.type, relative: r.relative && !r.typeName ? r.relative : null, values: r.values, enum: r.enum });
  const list = Object.keys(api.values).find((k) => api.values[k][value]);
  return (sym.info = { type: list || null, relative: null, constant: !!list });
}

/** What a chain such as current_player.biped.number[0] is: {type, entries | symbol | nested, relative, owner}, or null. */
function resolve(script, chain, offset) {
  let cur = null;
  const segs = segments(chain);
  for (let i = 0; i < segs.length; i++) {
    const s = segs[i];
    if (i === 0) {
      // The same name can be a member of a type and also stand alone: here it stands alone.
      const alone = (x) => x.kind !== "alias" || !aliasInfo(script, x).relative;
      const sym = script.lookup(s.name, offset, alone) || script.lookup(s.name, offset);
      const builtin = entriesOf("unnamed", s.name);
      if (sym && sym.kind === "alias") {
        const info = aliasInfo(script, sym);
        cur = { type: info.type, symbol: sym, relative: info.relative, values: info.values, enum: info.enum };
      } else if (sym) cur = { type: sym.kind === "enum" ? `enum:${sym.name}` : null, symbol: sym, enum: sym.kind === "enum" ? sym : undefined };
      else if (NAMESPACES[s.name]) cur = { type: `ns:${s.name}`, owner: s.name };
      else if (NESTED.includes(s.name) && !s.indexed) cur = { type: s.name, relative: s.name, typeName: true };
      else if (builtin) cur = { type: builtin[0].t || null, entries: builtin };
      else return null;
      continue;
    }
    cur = member(script, cur, s.name, offset);
    if (!cur) return null;
  }
  return cur;
}

function member(script, on, name, offset) {
  const relative = on.relative || null;
  if (!on.type && !on.values) return null;
  if (on.enum) {
    const v = on.enum.values.find((x) => x.name === name);
    return v ? { type: "number", symbol: { kind: "value", name: `${on.enum.name}.${name}`, start: v.start, end: v.end } } : null;
  }
  if (on.values) return on.values[name] !== undefined ? { type: "number", value: { name, d: on.values[name] } } : null;
  const ns = on.type.startsWith("ns:") ? on.type.slice(3) : null;
  const found = entriesOf(ns || on.type, name);
  if (found) return { type: found[0].t || null, entries: found, relative, owner: ns || on.type, values: found[0].v };
  if (HOLDERS.has(on.type)) {
    if (NESTED.includes(name)) return { type: name, nested: name, relative, owner: on.type };
    const sym = script.lookup(name, offset, (x) => x.kind === "alias" && aliasInfo(script, x).relative === on.type);
    if (sym) return { type: aliasInfo(script, sym).type, symbol: sym, relative, owner: on.type };
  }
  return null;
}

const CHAIN = /(?:[A-Za-z_]\w*\s*(?:\[[^\][\n]*\])?\s*(?:\([^()\n]*\))?\s*\.\s*)+$/;

/** The chain before a name that starts at `start`, without its last dot: "current_player.biped" for current_player.biped.x. */
function chainBefore(script, start) {
  const from = script.masked.lastIndexOf("\n", start - 1) + 1;
  const m = script.masked.slice(from, start).match(CHAIN);
  return m ? m[0].replace(/\s*\.\s*$/, "") : null;
}

/** The call around a point: {entries, index, name}, or null. Looks back at most a few lines. */
function callAt(script, offset) {
  let depth = 0;
  let index = 0;
  let lines = 0;
  for (let i = offset - 1; i >= 0; i--) {
    const c = script.masked[i];
    if (c === ")" || c === "]") depth++;
    else if (c === "[") {
      if (!depth) return null;
      depth--;
    } else if (c === "(") {
      if (depth) {
        depth--;
        continue;
      }
      const m = script.masked.slice(Math.max(0, i - 100), i).match(/([A-Za-z_]\w*)\s*$/);
      if (!m) return null;
      const start = i - m[0].length;
      const before = chainBefore(script, start);
      const on = before ? resolve(script, before, start) : null;
      const r = before ? on && member(script, on, m[1], start) : resolve(script, m[1], start);
      const entries = r && r.entries && r.entries.filter((e) => e.p);
      return entries && entries.length ? { entries, index, name: m[1] } : null;
    } else if (c === "," && !depth) index++;
    else if (c === "\n" && ++lines > 4) return null;
  }
  return null;
}

/** The fixed words an argument takes: {word: what it is}. */
function argValues(arg) {
  if (!arg) return {};
  if (arg.v) return arg.v;
  if (arg.t === "bool") return { true: "", false: "" };
  const list = api.values[arg.t];
  return list ? { ...list, ...(arg.t === "player-set" ? {} : { none: "Nothing." }) } : {};
}

/** The argument a call is on. A last argument like "dimensions..." or a format string takes the rest too. */
const argAt = (entry, index) => entry.p[Math.min(index, entry.p.length - 1)];

/** How an entry is written: "<player>.get_weapon(which) -> object". */
function signature(e) {
  const on = e.o === "unnamed" ? "" : api.entries && NAMESPACES[e.o] ? `${e.o}.` : `<${e.o}>.`;
  if (e.p) return `${on}${e.n}(${e.p.map(argLabel).join(", ")})${e.t ? ` -> ${e.t}` : ""}`;
  return `${on}${e.n}${e.i ? "[n]" : ""}${e.t ? ` : ${e.t}` : ""}${e.r ? " (read-only)" : ""}`;
}
const argLabel = (p) => (p.t && p.t !== p.n ? `${p.n}: ${p.t}` : p.n);

/** Everything to say about the name at a point: {start, end, ...what resolve gives, or value}, or null. */
function describe(script, offset) {
  if (script.darkAt(offset)) return null;
  let start = offset;
  let end = offset;
  while (start > 0 && /\w/.test(script.masked[start - 1])) start--;
  while (end < script.masked.length && /\w/.test(script.masked[end])) end++;
  const name = script.masked.slice(start, end);
  if (!/^[A-Za-z_]/.test(name)) return null;
  const index = (script.masked.slice(end).match(/^\[[^\][\n]*\]/) || [""])[0];
  const own = script.symbols.find((s) => s.start === start) || null;
  if (own) return { start, end, name, symbol: own, ...(own.kind === "alias" ? aliasInfo(script, own) : {}) };
  const before = chainBefore(script, start);
  let found;
  if (before) {
    const on = resolve(script, before, start);
    found = on && member(script, on, name, start);
  } else {
    const call = callAt(script, start);
    const arg = call && argAt(call.entries[call.entries.length - 1], call.index);
    const words = argValues(arg);
    if (words[name] !== undefined) return { start, end, name, value: { name, d: words[name], of: arg.t || arg.n } };
    found = KEYWORDS.has(name) ? null : resolve(script, name + index, start);
    if (!found) {
      // alias prize = flag
      const list = /\balias\s+\w+\s*=\s*$/.test(script.masked.slice(Math.max(0, start - 120), start)) && Object.keys(api.values).find((k) => api.values[k][name]);
      if (list) return { start, end, name, value: { name, d: api.values[list][name], of: list } };
    }
  }
  if (!found) return null;
  const path = (before ? before.replace(/\s+/g, "") + "." : "") + name + index;
  return { start, end, name, ...found, note: script.notes.get(path) || (found.symbol && found.symbol.note) || "", path };
}

/**
 * Suggestions at a point: {start, items, after}. Each item is {name, kind, entry | symbol | nested | value, type, snippet}. `after` is the chain
 * before a dot, if any.
 */
function suggest(script, offset) {
  if (script.darkAt(offset)) return null;
  let start = offset;
  while (start > 0 && /\w/.test(script.masked[start - 1])) start--;
  if (/^\d/.test(script.masked.slice(start, offset))) return null;
  const lineStart = script.masked.lastIndexOf("\n", start - 1) + 1;
  const line = script.masked.slice(lineStart, start);
  if (/\b(alias|function|enum)\s+$/.test(line)) return null; // a new name
  const call = callAt(script, offset);
  const condition = !call && script.inCondition(offset);
  // Conditions only go between if and then, and actions only outside.
  const usable = (e) => (e.k === "condition" ? condition : e.k === "action" || e.k === "accessor" ? !condition : true);
  const items = [];
  const add = (e) => usable(e) && !items.some((i) => i.name === e.n && i.entry) && items.push({ name: e.n, kind: e.p ? "function" : "property", entry: e, type: e.t });

  if (script.masked[start - 1] === ".") {
    const before = chainBefore(script, start);
    const on = before && resolve(script, before, start);
    if (!on) return { start, items, after: before };
    if (on.enum) for (const v of on.enum.values) items.push({ name: v.name, kind: "value", type: "number" });
    if (on.values) for (const [n, d] of Object.entries(on.values)) items.push({ name: n, kind: "value", value: { name: n, d }, type: "number" });
    const owner = on.type && (on.type.startsWith("ns:") ? on.type.slice(3) : on.type);
    const allocating = /\ballocate\s+[\w.]*$/.test(line);
    if (HOLDERS.has(owner)) {
      for (const n of NESTED) items.push({ name: n, kind: "nested", nested: n, type: n, snippet: allocating ? undefined : `${n}[\${1:0}]` });
      for (const sym of script.visible(start)) {
        if (sym.kind === "alias" && aliasInfo(script, sym).relative === owner) items.push({ name: sym.name, kind: "alias", symbol: sym, type: aliasInfo(script, sym).type });
      }
    }
    if (!allocating || owner === "global") for (const list of (byOwner.get(owner) || new Map()).values()) list.forEach(add);
    return { start, items, after: before };
  }

  if (call) {
    const arg = argAt(call.entries[call.entries.length - 1], call.index);
    for (const [n, d] of Object.entries(argValues(arg))) items.push({ name: n, kind: "value", value: { name: n, d, of: arg.t || arg.n }, first: true });
  }
  for (const sym of script.visible(start)) {
    if (sym.kind === "function") {
      if (!condition && !call) items.push({ name: sym.name, kind: "function", symbol: sym, snippet: `${sym.name}()` });
      continue;
    }
    const info = sym.kind === "alias" ? aliasInfo(script, sym) : {};
    if (!info.relative) items.push({ name: sym.name, kind: sym.kind, symbol: sym, type: info.type });
  }
  for (const list of byOwner.get("unnamed").values()) list.forEach(add);
  for (const [n, d] of Object.entries(NAMESPACES)) items.push({ name: n, kind: "namespace", value: { name: n, d } });
  if (/^\s*$/.test(line) && !call) items.push(...BLOCKS);
  else if (/\b(declare|=)\s*$/.test(line) || /\ballocate\s+$/.test(line)) for (const n of ["player", "object", "team"]) items.push({ name: n, kind: "namespace", value: { name: n, d: `The variables of every ${n}` } });
  if (condition) for (const n of ["and", "or", "not", "then"]) items.push({ name: n, kind: "keyword" });
  return { start, items, after: null };
}

const block = (name, snippet, d) => ({ name, kind: "keyword", snippet, value: { name, d } });
const BLOCKS = [
  block("for each player", "for each player do\n\t$0\nend", "Runs once for every player, as current_player."),
  block("for each player randomly", "for each player randomly do\n\t$0\nend", "Every player in a random order."),
  block("for each object", "for each object do\n\t$0\nend", "Runs once for every object on the map, as current_object."),
  block("for each object with label", 'for each object with label "${1:label}" do\n\t$0\nend', "Only objects with this Forge label."),
  block("for each team", "for each team do\n\t$0\nend", "Runs once for every team, as current_team."),
  block("if", "if ${1:condition} then\n\t$0\nend", "Runs only when the conditions are met."),
  block("altif", "altif ${1:condition} then\n\t$0", "Checked when the if above it didn't match."),
  block("alt", "alt\n\t$0", "Runs when nothing above it matched."),
  block("do", "do\n\t$0\nend", "A plain block: aliases in it stay in it."),
  block("inline", "inline: ${1|do,if|}\n\t$0\nend", "Doesn't count toward the trigger limit."),
  block("function", "function ${1:name}()\n\t$0\nend", "A piece of script you can run from several places."),
  block("enum", "enum ${1:name}\n\t$0\nend", "A named list of numbers."),
  block("alias", "alias ${1:name} = ${2:player.number[0]}", "A name for a variable or value."),
  block("declare", "declare ${1:global.number[0]} with network priority ${2|low,high,local|}", "Sets a variable's network priority and starting value."),
  block("on init", "on init: do\n\t$0\nend", "Once, at the very start of the match."),
  block("on local init", "on local init: do\n\t$0\nend", "Once at the very start, on every player's game."),
  block("on local", "on local: do\n\t$0\nend", "Every tick, on every player's own game."),
  block("on pregame", "on pregame: do\n\t$0\nend", "Once, before the match starts."),
  block("on object death", "on object death: do\n\t$0\nend", "When an object dies: see killed_object and killer_player."),
  block("on host migration", "on host migration: do\n\t$0\nend", "After the host changes."),
  block("on double host migration", "on double host migration: do\n\t$0\nend", "After the host changes twice."),
];

module.exports = { analyze, resolve, describe, suggest, callAt, argAt, argLabel, signature, aliasInfo, chainBefore, segments, KEYWORDS, api };
