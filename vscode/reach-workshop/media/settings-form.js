// The settings form page (runs inside the webview). Built from ReachVariantTool's description of every setting;
// the extension side (lib/settingsForm.js) reads and writes the settings file or gametype.
(function () {
  "use strict";
  const vscode = acquireVsCodeApi();
  const root = document.getElementById("app");
  const ui = Object.assign({ page: "metadata", open: {}, filter: "", scroll: {} }, vscode.getState() || {});
  let S = null; // the last "load" message: {describe, data, target, mode, …}
  let rows = []; // [{segs, el}] for the rows on screen, to mark which values the file/pending changes hold
  let status = null; // {kind: "error"|"info", message, details}

  const saveUi = () => vscode.setState(ui);
  const send = (msg) => vscode.postMessage(msg);

  // --- small helpers ------------------------------------------------------------------------

  const isObj = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
  const clone = (v) => (v === undefined ? undefined : JSON.parse(JSON.stringify(v)));
  const key = (segs) => segs.join("/");

  function el(tag, props, ...children) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(props || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "class") e.className = v;
      else if (k === "text") e.textContent = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (k === "dataset") Object.assign(e.dataset, v);
      else if (k in e && typeof v !== "string") e[k] = v;
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const c of children.flat()) if (c !== null && c !== undefined && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
    return e;
  }

  const WORDS = { hud: "HUD", id: "ID", ids: "IDs", xuid: "XUID", fx: "FX", ui: "UI", tu: "TU", ai: "AI", aa: "armor ability", vip: "VIP", rgb: "RGB" };
  function humanize(k) {
    if (typeof k === "number") return String(k + 1);
    const words = String(k).split("_").map((w) => WORDS[w] || w);
    const s = words.join(" ");
    return s.charAt(0).toUpperCase() + s.slice(1);
  }

  /** RVT describes some small things in shorthand ("integer -512..511", or an object of such strings). */
  function norm(node) {
    if (typeof node === "string") {
      const m = /^(\w+)(?:\s+(-?\d+)\.\.(-?\d+))?$/.exec(node.trim());
      if (!m) return { type: "string", description: node };
      const n = { type: m[1] };
      if (m[2] !== undefined) Object.assign(n, { min: Number(m[2]), max: Number(m[3]) });
      return n;
    }
    if (!node || typeof node !== "object") return {};
    if (node.type === undefined && Object.keys(node).length && Object.values(node).every((v) => typeof v === "string")) return { type: "object", properties: node };
    return node;
  }

  function child(node, seg) {
    node = norm(node);
    if (typeof seg === "number") return norm(node.items);
    return norm((node.properties || {})[seg]);
  }

  function nodeAt(segs) {
    let n = norm(S.describe);
    for (const s of segs) n = child(n, s);
    return n;
  }

  function getIn(obj, segs) {
    let o = obj;
    for (const s of segs) {
      if (o === null || typeof o !== "object") return undefined;
      o = o[s];
    }
    return o;
  }

  function setIn(obj, segs, value) {
    let o = obj;
    for (let i = 0; i < segs.length - 1; i++) {
      const s = segs[i];
      if (o[s] === null || typeof o[s] !== "object") o[s] = typeof segs[i + 1] === "number" ? [] : {};
      o = o[s];
    }
    o[segs[segs.length - 1]] = value;
  }

  function holds(obj, segs) {
    let o = obj;
    for (const s of segs) {
      if (o === null || typeof o !== "object") return false;
      if (Array.isArray(o) ? !(s < o.length && o[s] !== null) : !Object.prototype.hasOwnProperty.call(o, s)) return false;
      o = o[s];
    }
    return true;
  }

  const names = (node) => (node.names || []).filter((n) => typeof n === "string" && n.length);

  // --- strings ------------------------------------------------------------------------------

  const table = () => (S.data.script && Array.isArray(S.data.script.strings) ? S.data.script.strings : []);
  function stringText(entry) {
    if (typeof entry === "string") return entry;
    if (isObj(entry)) {
      if (typeof entry.english === "string") return entry.english;
      const any = Object.values(entry).find((v) => typeof v === "string");
      return any || "";
    }
    return "";
  }
  function refText(v) {
    if (typeof v === "number") return stringText(table()[v]);
    return typeof v === "string" ? v : "";
  }

  /** How many settings refer to string `idx`. */
  function refCount(idx) {
    let n = 0;
    const walk = (node, value) => {
      node = norm(node);
      if (node.type === "string_reference") {
        if (value === idx) n++;
      } else if (node.type === "object" && isObj(value)) {
        for (const [k, c] of Object.entries(node.properties || {})) walk(c, value[k]);
      } else if (node.type === "array" && Array.isArray(value) && node.items) {
        for (const item of value) walk(node.items, item);
      }
    };
    const script = nodeAt(["script"]);
    for (const [k, c] of Object.entries(script.properties || {})) if (k !== "strings") walk(c, (S.data.script || {})[k]);
    return n;
  }

  /** A string entry with its English text changed (and the languages that matched the old English text). */
  function renamed(entry, text) {
    if (!isObj(entry)) return text;
    const out = Object.assign({}, entry);
    const old = stringText(entry);
    for (const [lang, v] of Object.entries(out)) if (v === old) out[lang] = text;
    out.english = text;
    return out;
  }

  // --- changes ------------------------------------------------------------------------------

  function change(segs, value) {
    if (S.readOnly) return;
    setIn(S.data, segs, clone(value));
    send({ type: "set", path: segs, value });
  }

  function renameString(idx, text) {
    const segs = ["script", "strings", idx];
    change(segs, renamed(table()[idx], text));
    for (const input of document.querySelectorAll(`[data-string="${idx}"]`)) if (document.activeElement !== input) input.value = text;
  }

  function markRows() {
    for (const r of rows) {
      const inTarget = holds(S.target, r.segs);
      r.el.classList.toggle("inherited", S.mode === "file" && S.hasBase && !inTarget);
      r.el.classList.toggle("changed", S.mode === "gametype" && inTarget);
    }
    const save = document.getElementById("save");
    if (save) save.disabled = !S.pending || S.readOnly;
    const discard = document.getElementById("discard");
    if (discard) discard.disabled = !S.pending;
  }

  // --- pages --------------------------------------------------------------------------------

  const PAGES = [
    { group: "Gametype" },
    { id: "metadata", label: "Title and Description", segs: ["metadata"] },
    { id: "general", label: "General", segs: ["general"] },
    { id: "respawn", label: "Respawn", segs: ["respawn"] },
    { id: "social", label: "Social", segs: ["social"] },
    { id: "map_and_game", label: "Map and Game", segs: ["map_and_game"] },
    { id: "team", label: "Teams", segs: ["team"] },
    { id: "loadouts", label: "Loadouts", segs: ["loadouts"] },
    { id: "title_update_1", label: "Title Update", segs: ["title_update_1"] },
    { id: "forge", label: "Forge", segs: ["forge"], onlyIfPresent: true },
    { group: "Script" },
    { id: "script.options", label: "Scripted Options", segs: ["script", "options"], ref: "script_option" },
    { id: "script.traits", label: "Scripted Player Traits", segs: ["script", "traits"], ref: "script_traits" },
    { id: "script.stats", label: "Scripted Stats", segs: ["script", "stats"], ref: "script_stat" },
    { id: "script.widgets", label: "Scripted HUD Widgets", segs: ["script", "widgets"], ref: "script_widget" },
    { id: "script.forge_labels", label: "Forge Labels", segs: ["script", "forge_labels"], ref: "label" },
    { id: "script.strings", label: "Strings", segs: ["script", "strings"] },
    { id: "script.required_object_types", label: "Required Object Types", segs: ["script", "required_object_types"] },
    { id: "script.metadata_strings", label: "Metadata Strings", segs: ["script", "metadata_strings"] },
    { id: "script.map_permissions", label: "Map Permissions", segs: ["script", "map_permissions"] },
    { id: "script.player_rating_params", label: "Player Rating", segs: ["script", "player_rating_params"] },
    { group: "More" },
    { id: "option_visibility", label: "Option Visibility", segs: ["option_visibility"] },
    { id: "advanced", label: "Advanced (file headers)", segs: ["advanced"] },
    { group: "Project", project: true },
    { id: "$project", label: "Build Options", project: true },
  ];
  const pageList = () =>
    PAGES.filter((p) => (p.project ? !!S.projectInfo : p.group || (nodeAt(p.segs).type && (!p.onlyIfPresent || getIn(S.data, p.segs) !== undefined))));
  const pageFor = (segs) => {
    let best = null;
    for (const p of PAGES) if (p.segs && p.segs.every((s, i) => segs[i] === s) && (!best || p.segs.length > best.segs.length)) best = p;
    return best;
  };

  // Lists the script refers to by number.
  const LISTS = {
    "script/options": { ref: "script_option", noun: "option" },
    "script/traits": { ref: "script_traits", noun: "trait set" },
    "script/stats": { ref: "script_stat", noun: "stat" },
    "script/widgets": { ref: "script_widget", noun: "widget" },
    "script/forge_labels": { ref: "label", noun: "Forge label" },
  };

  function itemTitle(segs, i, item) {
    const k = key(segs);
    const name = isObj(item) ? refText(item.name) : "";
    if (k === "script/options") return name || `Option ${i + 1}`;
    if (k === "script/traits") return name || `Traits ${i + 1}`;
    if (k === "script/stats") return name || `Stat ${i + 1}`;
    if (k === "script/widgets") return `Widget ${i + 1}`;
    if (k === "script/forge_labels") return name || `Label ${i + 1} (no name)`;
    if (k === "team/teams") return `Team ${i + 1}` + (item && item.name ? `: ${stringText(item.name)}` : "");
    if (/^loadouts\/palettes\//.test(k)) return `Loadout ${i + 1}`;
    if (/^script\/options\/\d+\/values$/.test(k)) return name || `Value ${i + 1}`;
    return `${humanize(segs[segs.length - 1])} ${i + 1}`;
  }

  function badge(segs, i) {
    const l = LISTS[key(segs)];
    if (!l) return null;
    return l.ref === "label" ? `label ${i}` : `${l.ref}[${i}]`;
  }

  // --- defaults for new items ---------------------------------------------------------------

  function defaultFor(node) {
    node = norm(node);
    switch (node.type) {
      case "object": {
        const o = {};
        for (const [k, c] of Object.entries(node.properties || {})) o[k] = defaultFor(c);
        return o;
      }
      case "array":
        return [];
      case "boolean":
        return false;
      case "integer":
      case "number":
        return typeof node.min === "number" && node.min > 0 ? node.min : 0;
      case "integer_or_name":
      case "string": {
        const n = names(node);
        if (n.length) return n.includes("unchanged") ? "unchanged" : n.includes("none") ? "none" : n[0];
        return node.type === "string" ? "" : 0;
      }
      case "index_set":
        return [];
      default:
        return null;
    }
  }

  function newItem(segs, list) {
    const k = key(segs);
    const node = nodeAt(segs.concat(0));
    const n = list.length + 1;
    if (k === "script/options") {
      return { type: "enum", name: `Option ${n}`, description: null, current_index: 0, default_index: 0, range: null, values: [{ name: "Off", description: null, value: 0 }, { name: "On", description: null, value: 1 }] };
    }
    if (/^script\/options\/\d+\/values$/.test(k)) {
      const last = list.length ? Number(list[list.length - 1].value) || 0 : -1;
      return { name: `Value ${n}`, description: null, value: Math.min(511, last + 1) };
    }
    const item = defaultFor(node);
    if (isObj(item) && "name" in item && norm(node.properties.name).type === "string_reference") {
      item.name = { "script/traits": `Traits ${n}`, "script/stats": `Stat ${n}`, "script/forge_labels": `Label ${n}` }[k] || `Item ${n}`;
    }
    return item;
  }

  // --- controls -----------------------------------------------------------------------------

  function hintText(node) {
    const parts = [];
    if (node.description) parts.push(node.description);
    if (typeof node.min === "number" && typeof node.max === "number" && node.type !== "integer_or_name") parts.push(`${node.min} to ${node.max}.`);
    return parts.join(" ");
  }

  function row(segs, label, control, hint, extra) {
    const r = el("div", { class: "row", dataset: { path: key(segs) } }, el("label", { class: "label", text: label, title: segs.join(".") }), el("div", { class: "control" }, control), el("div", { class: "hint", text: hint || "" }));
    if (extra) r.append(extra);
    rows.push({ segs, el: r });
    return r;
  }

  function invalid(input, message) {
    input.classList.toggle("invalid", !!message);
    input.title = message || "";
    const r = input.closest(".row");
    if (r) r.classList.toggle("has-error", !!message);
    if (r) r.querySelector(".hint").textContent = message || r.dataset.hint || "";
  }

  function numberInput(segs, node, value, integer) {
    const input = el("input", { type: "number", value: value === undefined || value === null ? "" : String(value), step: integer ? "1" : "any", disabled: S.readOnly });
    if (typeof node.min === "number") input.min = node.min;
    if (typeof node.max === "number") input.max = node.max;
    input.addEventListener("change", () => {
      if (input.value.trim() === "") return invalid(input, "Enter a number.");
      const v = Number(input.value);
      if (!Number.isFinite(v) || (integer && !Number.isInteger(v))) return invalid(input, integer ? "Enter a whole number." : "Enter a number.");
      if ((typeof node.min === "number" && v < node.min) || (typeof node.max === "number" && v > node.max)) return invalid(input, `Must be ${node.min} to ${node.max}.`);
      invalid(input, null);
      change(segs, v);
    });
    return input;
  }

  function colorInput(segs, node, value) {
    const v = typeof value === "number" ? value >>> 0 : 0xffffffff;
    const hex = "#" + (v & 0xffffff).toString(16).padStart(6, "0");
    const picker = el("input", { type: "color", value: hex, disabled: S.readOnly });
    const text = el("input", { type: "text", class: "short mono", value: hex.toUpperCase(), disabled: S.readOnly, spellcheck: false });
    const commit = (h) => {
      if (!/^#?[0-9a-f]{6}$/i.test(h)) return invalid(text, "A color like #FF8800.");
      invalid(text, null);
      const rgb = parseInt(h.replace("#", ""), 16);
      const out = ((v & 0xff000000) | rgb) >>> 0;
      picker.value = "#" + rgb.toString(16).padStart(6, "0");
      text.value = picker.value.toUpperCase();
      change(segs, out);
    };
    picker.addEventListener("change", () => commit(picker.value));
    text.addEventListener("change", () => commit(text.value.trim()));
    return el("span", { class: "inline" }, picker, text);
  }

  function selectInput(segs, node, value, allowNumber) {
    const opts = names(node);
    const sel = el("select", { disabled: S.readOnly });
    if (value === undefined || value === null) sel.append(el("option", { value: "", text: "", selected: true }));
    let found = false;
    for (const n of opts) {
      const selected = value === n;
      if (selected) found = true;
      sel.append(el("option", { value: "n:" + n, text: n.replace(/_/g, " "), selected }));
    }
    const range = typeof node.min === "number" && typeof node.max === "number" ? node.max - node.min + 1 : 0;
    const numberAllowed = allowNumber && range > opts.length;
    if (typeof value === "number" || (typeof value === "string" && !found && value !== "")) {
      sel.append(el("option", { value: typeof value === "number" ? "v:" + value : "n:" + value, text: typeof value === "number" ? `Number ${value}` : value, selected: true }));
    }
    const num = el("input", { type: "number", class: "short", hidden: true, step: "1", min: node.min, max: node.max, disabled: S.readOnly });
    if (numberAllowed) sel.append(el("option", { value: "other", text: "Other number…" }));
    sel.addEventListener("change", () => {
      const v = sel.value;
      if (v === "other") {
        num.hidden = false;
        num.value = typeof value === "number" ? String(value) : "";
        num.focus();
        return;
      }
      num.hidden = true;
      if (v.startsWith("n:")) change(segs, v.slice(2));
      else if (v.startsWith("v:")) change(segs, Number(v.slice(2)));
    });
    num.addEventListener("change", () => {
      const v = Number(num.value);
      if (!Number.isInteger(v) || v < node.min || v > node.max) return invalid(num, `Must be ${node.min} to ${node.max}.`);
      invalid(num, null);
      value = v;
      change(segs, v);
    });
    return numberAllowed ? el("span", { class: "inline" }, sel, num) : sel;
  }

  function textInput(segs, node, value, onCommit, extra) {
    const props = Object.assign({ value: value === undefined || value === null ? "" : String(value), disabled: S.readOnly, spellcheck: false }, extra || {});
    // Descriptions wrap in a box that grows, so all of the text shows. They're still one line: Enter saves.
    const long = /desc(ription)?$/i.test(String(segs[segs.length - 1]));
    const input = long ? el("textarea", Object.assign({ rows: 2 }, props)) : el("input", Object.assign({ type: "text" }, props));
    if (long) {
      input.value = props.value; // a textarea has no value attribute
      input.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || e.isComposing) return;
        e.preventDefault();
        input.blur();
      });
      input.addEventListener("input", () => {
        if (!/[\r\n]/.test(input.value)) return;
        const at = input.selectionStart;
        input.value = input.value.replace(/\r\n|\r|\n/g, " ");
        input.setSelectionRange(at, at);
      });
    }
    if (typeof node.max_length === "number") input.maxLength = node.max_length;
    input.addEventListener("change", () => (onCommit ? onCommit(input.value) : change(segs, input.value)));
    return input;
  }

  function localizedInput(segs, node, value) {
    const wrap = el("span", { class: "stack" });
    const differs = isObj(value) && Object.entries(value).some(([lang, v]) => lang !== "english" && v !== null && v !== value.english);
    const main = textInput(segs, node, stringText(value), (text) => {
      const cur = getIn(S.data, segs);
      if (text === "" && !isObj(cur)) return change(segs, null);
      change(segs, renamed(cur, text));
      rebuildLangs();
    }, { placeholder: value === null || value === undefined ? "(none)" : "" });
    wrap.append(main);
    const langs = el("div", { class: "langs", hidden: !ui.open["langs:" + key(segs)] });
    const languages = (node.languages && node.languages.length ? node.languages : isObj(value) ? Object.keys(value) : []).filter((l) => l !== "english");
    const rebuildLangs = () => {
      langs.textContent = "";
      const cur = getIn(S.data, segs);
      for (const lang of languages) {
        const v = isObj(cur) ? cur[lang] : typeof cur === "string" ? cur : null;
        const input = el("input", { type: "text", value: v === null || v === undefined ? "" : v, placeholder: "(absent)", disabled: S.readOnly, spellcheck: false });
        input.addEventListener("change", () => {
          const now = getIn(S.data, segs);
          const obj = isObj(now) ? Object.assign({}, now) : Object.fromEntries(["english", ...languages].map((l) => [l, typeof now === "string" ? now : null]));
          obj[lang] = input.value === "" ? null : input.value;
          change(segs, obj);
        });
        langs.append(el("label", { class: "lang" }, el("span", { text: humanize(lang) }), input));
      }
    };
    if (languages.length) {
      rebuildLangs();
      const toggle = el("button", { class: "link", text: differs ? "Other languages differ…" : "Other languages…", type: "button" });
      toggle.addEventListener("click", () => {
        langs.hidden = !langs.hidden;
        ui.open["langs:" + key(segs)] = !langs.hidden;
        saveUi();
      });
      wrap.append(toggle, langs);
    }
    return wrap;
  }

  function stringRefInput(segs, node, value) {
    const wrap = el("span", { class: "inline grow" });
    const idx = typeof value === "number" && value < table().length ? value : null;
    const input = textInput(segs, node, refText(value), (text) => {
      const now = getIn(S.data, segs);
      if (typeof now === "number" && now < table().length) renameString(now, text);
      else change(segs, text === "" ? null : text);
    }, { placeholder: "(none)", dataset: idx !== null ? { string: String(idx) } : undefined });
    if (idx !== null) input.dataset.string = String(idx);
    wrap.append(input);
    if (idx !== null) {
      const shared = refCount(idx);
      wrap.append(el("span", { class: "tag", text: `#${idx}`, title: shared > 1 ? `String ${idx}, used by ${shared} settings: renaming it renames all of them.` : `String ${idx} in the script's string table.` }));
    }
    return wrap;
  }

  function indexSetInput(segs, node, value) {
    const list = Array.isArray(value) ? value : [];
    const k = key(segs);
    // Scripted option visibility: label the checkboxes with the options' names.
    let labels = names(node);
    let byIndex = false;
    if (/^option_visibility\/script\//.test(k)) {
      labels = ((S.data.script && S.data.script.options) || []).map((o, i) => `${i}: ${refText(o && o.name) || "Option " + (i + 1)}`);
      byIndex = true;
    }
    if (labels.length && labels.length <= 256) {
      const box = el("div", { class: "checks" });
      labels.forEach((n, i) => {
        const value = byIndex ? i : n;
        const checked = list.includes(value) || list.includes(i) || list.includes(n);
        const cb = el("input", { type: "checkbox", checked, disabled: S.readOnly });
        cb.addEventListener("change", () => {
          const now = Array.isArray(getIn(S.data, segs)) ? getIn(S.data, segs) : [];
          const rest = now.filter((x) => x !== value && x !== i && x !== n);
          change(segs, cb.checked ? rest.concat([value]) : rest);
        });
        box.append(el("label", { class: "check" }, cb, el("span", { text: byIndex ? n : n.replace(/_/g, " ") })));
      });
      return box;
    }
    return listText(segs, list, true);
  }

  function mapChecks(segs, list) {
    const box = el("div", { class: "checks" });
    const known = new Set(S.names.maps.map(([id]) => id));
    for (const [id, name] of S.names.maps) {
      const cb = el("input", { type: "checkbox", checked: list.includes(id), disabled: S.readOnly, title: `Map ID ${id}` });
      cb.addEventListener("change", () => {
        const now = (getIn(S.data, segs) || []).filter((x) => x !== id);
        change(segs, cb.checked ? now.concat([id]) : now);
      });
      box.append(el("label", { class: "check", title: `Map ID ${id}` }, cb, el("span", { text: name })));
    }
    const others = list.filter((x) => !known.has(x));
    if (others.length) box.append(el("span", { class: "muted small", text: `Other map IDs: ${others.join(", ")}` }));
    return box;
  }

  function listText(segs, list, allowNames) {
    const input = el("input", { type: "text", value: list.join(", "), placeholder: "Numbers, separated by commas", disabled: S.readOnly, spellcheck: false });
    input.addEventListener("change", () => {
      const parts = input.value.split(/[,\s]+/).filter(Boolean);
      const out = [];
      for (const p of parts) {
        if (/^-?\d+$/.test(p)) out.push(Number(p));
        else if (allowNames) out.push(p);
        else return invalid(input, `"${p}" isn't a number.`);
      }
      invalid(input, null);
      change(segs, out);
    });
    return input;
  }

  /** RVT's names for a setting stored as a number (icons, categories, loadout names, widget positions). */
  function namedPattern(segs) {
    if (!S.names) return null;
    for (const pattern of Object.keys(S.names.values)) {
      const parts = pattern.split("/");
      if (parts.length === segs.length && parts.every((x, i) => x === "*" || x === String(segs[i]))) return pattern;
    }
    return null;
  }
  const valueNames = (segs) => {
    const p = namedPattern(segs);
    return p ? S.names.values[p] : null;
  };

  function namedSelect(segs, list, value) {
    const sel = el("select", { disabled: S.readOnly });
    let found = false;
    for (const [v, label] of list) {
      const selected = v === value;
      if (selected) found = true;
      sel.append(el("option", { value: JSON.stringify(v), text: label, selected }));
    }
    if (!found && value !== undefined && value !== null) sel.append(el("option", { value: JSON.stringify(value), text: `Number ${value}`, selected: true }));
    if (value === undefined || value === null) sel.prepend(el("option", { value: "", text: "", selected: true }));
    sel.addEventListener("change", () => sel.value !== "" && change(segs, JSON.parse(sel.value)));
    return sel;
  }

  /** The gametype icon: its picture and name, and a grid of every icon to pick from (like RVT's icon list). */
  function iconPicker(segs, list, value) {
    const wrap = el("div", { class: "icon-picker" });
    const img = el("img", { class: "gt-icon", alt: "" });
    const sel = namedSelect(segs, list, value);
    const show = (v) => {
      const src = S.icons[v];
      img.hidden = !src || v === -1;
      if (src) img.src = src;
    };
    show(value);
    sel.addEventListener("change", () => sel.value !== "" && show(JSON.parse(sel.value)));
    const grid = el("div", { class: "icon-grid", hidden: true });
    for (const [v, name] of list) {
      if (!S.icons[v]) continue;
      const b = el("button", { type: "button", class: "icon-choice" + (v === value ? " selected" : ""), title: name, disabled: S.readOnly }, v === -1 ? el("span", { class: "muted small", text: "None" }) : el("img", { src: S.icons[v], alt: name }));
      b.addEventListener("click", () => {
        grid.hidden = true;
        sel.value = JSON.stringify(v);
        show(v);
        for (const o of grid.children) o.classList.toggle("selected", o === b);
        change(segs, v);
      });
      grid.append(b);
    }
    const pick = el("button", { type: "button", class: "icon-button", title: "Pick from every icon", disabled: S.readOnly }, img, el("span", { class: "muted small", text: "Pick…" }));
    pick.addEventListener("click", () => (grid.hidden = !grid.hidden));
    wrap.append(el("div", { class: "inline" }, pick, sel), grid);
    return wrap;
  }

  function leaf(segs, node, value, label) {
    label = label || humanize(segs[segs.length - 1]);
    const hint = hintText(node);
    let control;
    const named = valueNames(segs);
    switch (named ? "named" : node.type) {
      case "named":
        control = key(segs) === "metadata/engine_icon" && S.icons ? iconPicker(segs, named, value) : namedSelect(segs, named, value);
        break;
      case "boolean": {
        control = el("input", { type: "checkbox", checked: !!value, disabled: S.readOnly });
        control.addEventListener("change", () => change(segs, control.checked));
        break;
      }
      case "integer":
        control = /_color$/.test(String(segs[segs.length - 1])) ? colorInput(segs, node, value) : numberInput(segs, node, value, true);
        break;
      case "number":
        control = numberInput(segs, node, value, false);
        break;
      case "integer_or_name":
        control = selectInput(segs, node, value, true);
        break;
      case "string":
        control = names(node).length ? selectInput(segs, node, value, false) : textInput(segs, node, value);
        break;
      case "localized_string":
        control = localizedInput(segs, node, value);
        break;
      case "string_reference":
        control = stringRefInput(segs, node, value);
        break;
      case "index_set":
        control = indexSetInput(segs, node, value);
        break;
      case "integer_or_datetime":
        control = textInput(segs, node, value, (t) => change(segs, /^-?\d+$/.test(t.trim()) ? Number(t.trim()) : t.trim()), { class: "mono" });
        break;
      default:
        control = textInput(segs, node, typeof value === "object" && value !== null ? JSON.stringify(value) : value, null, { class: "mono" });
    }
    const namedHint = named && S.names.hints && S.names.hints[namedPattern(segs)];
    const shownHint = namedHint || (named || (node.type === "integer" && /_color$/.test(String(segs[segs.length - 1]))) ? node.description || "" : hint);
    const r = row(segs, label, control, shownHint);
    r.dataset.hint = shownHint;
    return r;
  }

  // --- structure ----------------------------------------------------------------------------

  let openAll = false; // the self-check opens everything
  /** "Created by   SomeGamertag · 4/20/2022   [Set to me]": who it is without opening it, and a way to make it the user. */
  function authorSummary(segs, label, value) {
    const v = isObj(value) ? value : {};
    const hex = (x) => String(x || "0").toLowerCase().replace(/^0x/, "").replace(/^0+/, "");
    const mine = S.me && hex(v.xuid) && hex(v.xuid) === hex(S.me.xuid);
    const t = typeof v.timestamp === "number" ? new Date(v.timestamp * 1000) : v.timestamp ? new Date(v.timestamp) : null;
    const who = mine ? "you" : hex(v.xuid) ? v.name || "someone" : "no Xbox ID, so MCC shows 343 Industries";
    const box = el("span", { class: "summary" }, el("span", {}, label), el("span", { class: "muted small", text: [who, t && !isNaN(t) ? t.toLocaleDateString() : ""].filter(Boolean).join(" · ") }));
    if (S.me && !mine && !S.readOnly) {
      const b = el("button", { type: "button", class: "inline", text: "Set to me", title: `Your Xbox ID${S.me.gamertag ? " and gamertag (" + S.me.gamertag + ")" : ""}` });
      b.addEventListener("click", (e) => {
        e.preventDefault(); // not open or close the group
        send({ type: "setAuthor", who: segs[segs.length - 1] });
      });
      box.append(b);
    }
    return box;
  }

  function details(id, summary, body, defaultOpen) {
    const open = openAll || (ui.open[id] !== undefined ? ui.open[id] : !!defaultOpen);
    const d = el("details", { class: "group", open }, el("summary", {}, summary));
    d.addEventListener("toggle", () => {
      ui.open[id] = d.open;
      saveUi();
      if (d.open && !d.dataset.built) build();
    });
    // Build the contents when first opened: trait sets have hundreds of fields.
    const build = () => {
      d.dataset.built = "1";
      d.append(body());
      markRows();
    };
    if (open) build();
    return d;
  }

  function fields(segs, node, value, depth) {
    node = norm(node);
    if (node.type === "object") {
      if (/^script\/options\/\d+$/.test(key(segs))) return optionFields(segs, node, value || {});
      const box = el("div", { class: "fields" });
      // Names and descriptions first, as in RVT.
      const rank = (k) => (k === "name" || k === "title" ? 0 : k === "description" ? 1 : 2);
      const props = Object.entries(node.properties || {}).sort((a, b) => rank(a[0]) - rank(b[0]));
      // Plain settings first, then groups and lists.
      const isGroup = ([, c]) => ["object", "array"].includes(norm(c).type) && !(norm(c).type === "array" && isPrimitive(norm(c).items));
      for (const [k, c] of props.filter((p) => !isGroup(p))) box.append(field(segs.concat(k), c, isObj(value) ? value[k] : undefined, depth));
      for (const [k, c] of props.filter(isGroup)) box.append(field(segs.concat(k), c, isObj(value) ? value[k] : undefined, depth));
      return box;
    }
    return field(segs, node, value, depth);
  }

  const isPrimitive = (n) => {
    n = norm(n);
    return !n.type || !["object", "array"].includes(n.type);
  };

  /** An object made only of groups of plain settings (player traits: appearance, defense, …). */
  const isSectioned = (node) => {
    const kids = Object.values(node.properties || {}).map(norm);
    return kids.length > 1 && kids.every((c) => c.type === "object" && Object.values(c.properties || {}).every(isPrimitive));
  };

  function sections(segs, node, value, depth) {
    const box = el("div", { class: "fields sectioned" });
    for (const [k, c] of Object.entries(node.properties || {})) {
      box.append(el("h4", { text: humanize(k) }));
      box.append(fields(segs.concat(k), c, isObj(value) ? value[k] : undefined, depth + 1));
    }
    return box;
  }

  function field(segs, node, value, depth) {
    node = norm(node);
    if (node.type === "object") {
      const label = humanize(segs[segs.length - 1]);
      if (/^metadata\/(created|modified)_by$/.test(key(segs))) return details(key(segs), authorSummary(segs, label, value), () => fields(segs, node, value, depth + 1), false);
      if (isSectioned(node)) return details(key(segs), el("span", {}, label), () => sections(segs, node, value, depth), false);
      // Small groups of plain settings start open.
      const kids = Object.values(node.properties || {});
      const small = depth === 0 && kids.length <= 4 && kids.every(isPrimitive);
      return details(key(segs), el("span", {}, label, node.description ? el("span", { class: "muted small", text: "  " + node.description }) : null), () => fields(segs, node, value, depth + 1), small);
    }
    if (node.type === "array") {
      if (key(segs) === "script/map_permissions/map_ids" && S.names) return row(segs, "Maps", el("span"), node.description || "", mapChecks(segs, Array.isArray(value) ? value : []));
      if (isPrimitive(node.items)) {
        const n = norm(node.items);
        return row(segs, humanize(segs[segs.length - 1]), listText(segs, Array.isArray(value) ? value : [], n.type !== "integer"), hintText(node));
      }
      return listBlock(segs, node, value, depth);
    }
    return leaf(segs, node, value);
  }

  function listBlock(segs, node, value, depth) {
    const list = Array.isArray(value) ? value : [];
    const fixed = typeof node.length === "number";
    const k = key(segs);
    const max = typeof node.max_items === "number" ? node.max_items : fixed ? node.length : /^script\/options\/\d+\/values$/.test(k) ? 8 : 64;
    const box = el("div", { class: "list" });
    const meta = LISTS[k];
    if (depth > 0 || !pageFor(segs) || key(pageFor(segs).segs) !== k) box.append(el("h3", { text: humanize(segs[segs.length - 1]) }));
    if (!fixed) box.append(el("div", { class: "muted small counter", text: `${list.length} of ${max}` }));
    if (meta) box.append(el("p", { class: "muted small", text: `The script refers to these by number (${meta.ref === "label" ? "label 0" : meta.ref + "[0]"} is the first), so removing one renumbers the ones after it.` }));
    if (k === "script/strings") return stringsBlock(segs, node, list, max, box);
    if (/^script\/options\/\d+\/values$/.test(k)) return valuesBlock(segs, node, list, max, box);
    list.forEach((item, i) => {
      const title = el("span", { class: "item-title" }, itemTitle(segs, i, item));
      const b = badge(segs, i);
      const summary = el("span", { class: "summary" }, title, b ? el("span", { class: "tag", text: b }) : null);
      if (!fixed && !S.readOnly) summary.append(removeButton(() => change(segs, list.filter((_, j) => j !== i)) || renderMain()));
      box.append(details(key(segs.concat(i)), summary, () => fields(segs.concat(i), node.items, item, depth + 1), false));
    });
    if (!fixed && !S.readOnly && list.length < max) {
      const noun = meta ? meta.noun : /values$/.test(k) ? "value" : "item";
      box.append(
        el("button", {
          class: "add",
          type: "button",
          text: `Add ${noun}`,
          onclick: () => {
            const item = newItem(segs, list);
            ui.open[key(segs.concat(list.length))] = true;
            change(segs, list.concat([item]));
            renderMain();
          },
        })
      );
    }
    return box;
  }

  function removeButton(onRemove) {
    const b = el("button", { class: "remove", type: "button", text: "Remove", title: "Remove this item" });
    b.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (!b.classList.contains("confirm")) {
        b.classList.add("confirm");
        b.textContent = "Click again to remove";
        setTimeout(() => {
          b.classList.remove("confirm");
          b.textContent = "Remove";
        }, 3000);
        return;
      }
      onRemove();
    });
    return b;
  }

  function stringsBlock(segs, node, list, max, box) {
    box.append(el("p", { class: "muted small", text: "Names and descriptions elsewhere point at these by number. Renaming one here renames it everywhere it's used." }));
    const itemNode = norm(node.items);
    list.forEach((entry, i) => {
      const r = leaf(segs.concat(i), itemNode, entry, `#${i}`);
      const used = refCount(i);
      r.querySelector(".hint").textContent = used ? `Used by ${used} setting${used === 1 ? "" : "s"}.` : "";
      const input = r.querySelector(".control input[type=text]");
      if (input) input.dataset.string = String(i);
      if (i === list.length - 1 && !S.readOnly && !used) r.append(removeButton(() => change(segs, list.slice(0, -1)) || renderMain()));
      box.append(r);
    });
    if (!S.readOnly && list.length < max) {
      box.append(el("button", { class: "add", type: "button", text: "Add string", onclick: () => (change(segs, list.concat(["New string"])), renderMain()) }));
    }
    return box;
  }

  /** An enum option's values, one compact row each. */
  function valuesBlock(segs, node, list, max, box) {
    const itemNode = norm(node.items);
    const grid = el("div", { class: "values" }, el("span", { class: "muted small", text: "Name" }), el("span", { class: "muted small", text: "Description" }), el("span", { class: "muted small", text: "Value" }), el("span", {}));
    list.forEach((v, i) => {
      const cell = (k, control) => {
        const c = el("div", { class: "cell", dataset: { path: key(segs.concat(i, k)) } }, control);
        rows.push({ segs: segs.concat(i, k), el: c });
        return c;
      };
      grid.append(
        cell("name", stringRefInput(segs.concat(i, "name"), child(itemNode, "name"), v.name)),
        cell("description", stringRefInput(segs.concat(i, "description"), child(itemNode, "description"), v.description)),
        cell("value", numberInput(segs.concat(i, "value"), child(itemNode, "value"), v.value, true)),
        S.readOnly || list.length <= 1 ? el("span", {}) : removeButton(() => {
          const opt = getIn(S.data, segs.slice(0, -1));
          change(segs, list.filter((_, j) => j !== i));
          // Keep the chosen values pointing at the same choices.
          for (const k of ["current_index", "default_index"]) {
            const at = opt[k];
            const next = at === i ? 0 : at > i ? at - 1 : at;
            if (next !== at) change(segs.slice(0, -1).concat(k), next);
          }
          renderMain();
        })
      );
    });
    box.append(grid);
    if (!S.readOnly && list.length < max) {
      box.append(el("button", { class: "add", type: "button", text: "Add value", onclick: () => (change(segs, list.concat([newItem(segs, list)])), renderMain()) }));
    }
    return box;
  }

  function optionFields(segs, node, opt) {
    const box = el("div", { class: "fields" });
    const p = (k) => child(node, k);
    box.append(leaf(segs.concat("name"), p("name"), opt.name));
    box.append(leaf(segs.concat("description"), p("description"), opt.description));
    const typeSel = el("select", { disabled: S.readOnly }, el("option", { value: "enum", text: "A list of choices", selected: opt.type !== "range" }), el("option", { value: "range", text: "A number range", selected: opt.type === "range" }));
    typeSel.addEventListener("change", () => {
      const now = clone(getIn(S.data, segs)) || {};
      if (typeSel.value === "range") Object.assign(now, { type: "range", range: now.range || { min: 0, max: 10, default: 0, current: 0 }, values: null });
      else Object.assign(now, { type: "enum", values: Array.isArray(now.values) && now.values.length ? now.values : [{ name: "Off", description: null, value: 0 }, { name: "On", description: null, value: 1 }], current_index: 0, default_index: 0, range: null });
      change(segs, now);
      renderMain();
    });
    box.append(row(segs.concat("type"), "Type", typeSel, ""));
    if (opt.type === "range") {
      const r = opt.range || {};
      for (const k of ["min", "max", "default", "current"]) box.append(row(segs.concat("range", k), humanize(k), numberInput(segs.concat("range", k), { min: -512, max: 511 }, r[k], true), k === "current" ? "The value it's set to now." : ""));
      return box;
    }
    const values = Array.isArray(opt.values) ? opt.values : [];
    const choice = (k, hint) => {
      const sel = el("select", { disabled: S.readOnly });
      values.forEach((v, i) => sel.append(el("option", { value: String(i), text: `${refText(v.name) || "Value " + (i + 1)} (${v.value})`, selected: opt[k] === i })));
      sel.addEventListener("change", () => change(segs.concat(k), Number(sel.value)));
      return row(segs.concat(k), humanize(k).replace(" index", ""), sel, hint);
    };
    box.append(choice("default_index", "Chosen when the gametype is loaded fresh."));
    box.append(choice("current_index", "The value it's set to now."));
    box.append(listBlock(segs.concat("values"), child(node, "values"), values, 1));
    return box;
  }

  // --- option visibility --------------------------------------------------------------------

  function toggleTable(rows, segsOf) {
    const t = el("div", { class: "toggles" }, el("span", { class: "muted small", text: "" }), el("span", { class: "muted small", text: "Disabled" }), el("span", { class: "muted small", text: "Hidden" }));
    for (const r of rows) {
      t.append(el("span", { text: r.name, title: `Index ${r.index}` }));
      for (const which of ["disabled", "hidden"]) {
        const segs = segsOf(which);
        const list = getIn(S.data, segs) || [];
        const cb = el("input", { type: "checkbox", checked: list.includes(r.index), disabled: S.readOnly, title: `${which === "disabled" ? "Greyed out" : "Not shown"} in the lobby` });
        cb.addEventListener("change", () => {
          const now = (getIn(S.data, segs) || []).filter((x) => x !== r.index);
          change(segs, (cb.checked ? now.concat([r.index]) : now).sort((a, b) => a - b));
        });
        t.append(cb);
      }
    }
    return t;
  }

  function visibilityPage() {
    const box = el("div", { class: "fields" });
    box.append(el("p", { class: "muted", text: "Disabled options are greyed out in the lobby; hidden ones aren't listed at all." }));
    const scripted = ((S.data.script && S.data.script.options) || []).map((o, i) => ({ index: i, name: refText(o && o.name) || `Option ${i + 1}` }));
    box.append(el("h3", { text: "Scripted options" }));
    box.append(scripted.length ? toggleTable(scripted, (w) => ["option_visibility", "script", w]) : el("p", { class: "muted", text: "This gametype has no scripted options." }));
    box.append(el("h3", { text: "Built-in options" }));
    const engine = S.names ? S.names.engine : [];
    const groups = new Map();
    for (const e of engine) {
      const top = e.group.split(" › ")[0];
      if (!groups.has(top)) groups.set(top, []);
      groups.get(top).push(e);
    }
    const knownIdx = new Set(engine.map((e) => e.index));
    const set = new Set([...(getIn(S.data, ["option_visibility", "engine", "disabled"]) || []), ...(getIn(S.data, ["option_visibility", "engine", "hidden"]) || [])]);
    const other = [...set].filter((i) => !knownIdx.has(i)).map((i) => ({ index: i, group: "Other", name: `Option ${i}` }));
    if (other.length) groups.set("Other", other);
    for (const [top, list] of groups) {
      const count = list.filter((e) => set.has(e.index)).length;
      const summary = el("span", { class: "summary" }, el("span", { class: "item-title", text: top }), count ? el("span", { class: "tag", text: `${count} set` }) : null);
      box.append(
        details("vis:" + top, summary, () => {
          const inner = el("div", {});
          const sub = new Map();
          for (const e of list) {
            const g = e.group.split(" › ").slice(1).join(" › ");
            if (!sub.has(g)) sub.set(g, []);
            sub.get(g).push(e);
          }
          for (const [g, items] of sub) {
            if (g) inner.append(el("h4", { text: g }));
            inner.append(toggleTable(items, (w) => ["option_visibility", "engine", w]));
          }
          return inner;
        }, top === "General Settings")
      );
    }
    return box;
  }

  // --- the project ------------------------------------------------------------------------

  function projectPage() {
    const p = S.projectInfo;
    const box = el("div", { class: "fields" });
    const sel = el("select", {}, el("option", { value: "default", text: `Default (${p.inlineDefault})`, selected: p.inlineIfs === null }), el("option", { value: "on", text: "On", selected: p.inlineIfs === true }), el("option", { value: "off", text: "Off", selected: p.inlineIfs === false }));
    sel.addEventListener("change", () => send({ type: "setProject", key: "inline_ifs", value: sel.value === "default" ? null : sel.value === "on" }));
    box.append(row(["$project", "inline_ifs"], "Inline if-blocks", sel, "How RVT compiles if-blocks. It changes how many actions and conditions the script takes, so a script near the limit may only fit one way. Saved in the project file."));
    const file = (label, f, hint) => {
      if (!f) return;
      const link = el("button", { class: "link", type: "button", text: f, title: "Open", onclick: () => send({ type: "open", file: f }) });
      box.append(row(["$project", label], label, link, hint || ""));
    };
    file("Script", p.script, "Compiled on every build.");
    if (p.settings) file("Settings file", p.settings, "Applied on every build, before the script is compiled.");
    const same = p.variant && p.output && p.variant.toLowerCase() === p.output.toLowerCase();
    if (same) file("Gametype", p.output, "Each build starts from this gametype and saves over it.");
    else {
      file("Starts from", p.variant, "Each build starts from this gametype…");
      file("Builds to", p.output, "…and saves the result here.");
    }
    file("Project file", p.file, "These choices, as text.");
    return box;
  }

  // --- search -------------------------------------------------------------------------------

  function search(text) {
    const words = text.toLowerCase().split(/\s+/).filter(Boolean);
    const out = [];
    const visit = (segs, node, value, trail) => {
      if (out.length >= 150) return;
      node = norm(node);
      if (node.type === "object") {
        for (const [k, c] of Object.entries(node.properties || {})) visit(segs.concat(k), c, isObj(value) ? value[k] : undefined, trail.concat(humanize(k)));
      } else if (node.type === "array" && !isPrimitive(node.items)) {
        (Array.isArray(value) ? value : []).forEach((item, i) => visit(segs.concat(i), node.items, item, trail.concat(itemTitle(segs, i, item))));
      } else {
        const hay = (trail.join(" ") + " " + segs.join(" ") + " " + (node.description || "")).toLowerCase();
        if (words.every((w) => hay.includes(w))) out.push({ segs, node, value, trail });
      }
    };
    for (const p of pageList()) if (p.segs && p.id !== "option_visibility") visit(p.segs, nodeAt(p.segs), getIn(S.data, p.segs), [p.label]);
    return out;
  }

  // --- rendering ----------------------------------------------------------------------------

  function renderMain() {
    const main = document.getElementById("main");
    if (!main) return;
    const scroll = main.scrollTop;
    rows = [];
    const body = document.getElementById("page");
    body.textContent = "";
    if (ui.filter.trim()) {
      const hits = search(ui.filter);
      body.append(el("h2", { text: hits.length ? `Settings matching “${ui.filter.trim()}”` : `No settings match “${ui.filter.trim()}”` }));
      let lastTrail = "";
      for (const h of hits) {
        const trail = h.trail.slice(0, -1).join(" › ");
        if (trail !== lastTrail) body.append(el("div", { class: "crumb", text: trail }));
        lastTrail = trail;
        body.append(leaf(h.segs, h.node, h.value, h.trail[h.trail.length - 1]));
      }
      if (hits.length >= 150) body.append(el("p", { class: "muted", text: "Showing the first 150. Add another word to narrow it down." }));
    } else {
      const page = pageList().find((p) => p.id === ui.page) || pageList().find((p) => p.id);
      ui.page = page.id;
      if (page.id === "$project") {
        body.append(el("h2", { text: `Build Options: ${S.projectInfo.name}` }));
        body.append(projectPage());
        markRows();
        for (const a of document.querySelectorAll("nav a[data-page]")) a.classList.toggle("active", a.dataset.page === ui.page);
        return;
      }
      const node = nodeAt(page.segs);
      body.append(el("h2", { text: page.label }));
      if (node.description) body.append(el("p", { class: "muted", text: node.description }));
      const value = getIn(S.data, page.segs);
      if (page.id === "option_visibility" && S.names) body.append(visibilityPage());
      else if (node.type === "array") body.append(listBlock(page.segs, node, value, 0));
      else body.append(fields(page.segs, node, value, 0));
    }
    markRows();
    main.scrollTop = ui.scroll[ui.page] !== undefined && !ui.filter ? ui.scroll[ui.page] : scroll;
    for (const a of document.querySelectorAll("nav a[data-page]")) a.classList.toggle("active", !ui.filter.trim() && a.dataset.page === ui.page);
  }

  function renderStatus() {
    const box = document.getElementById("status");
    if (!box) return;
    box.textContent = "";
    const msgs = [];
    if (S && S.error) msgs.push({ kind: "error", message: S.error });
    if (status) msgs.push(status);
    for (const m of msgs) {
      const b = el("div", { class: "banner " + m.kind }, el("div", { text: m.message }));
      if (m.details && m.details.length) b.append(el("ul", {}, m.details.map((d) => el("li", { text: d }))));
      if (m === status) b.append(el("button", { class: "link close", type: "button", text: "Dismiss", onclick: () => ((status = null), renderStatus()) }));
      box.append(b);
    }
  }

  function render() {
    root.textContent = "";
    const nav = el("nav", {});
    const filter = el("input", { type: "search", placeholder: "Search settings", value: ui.filter, spellcheck: false });
    let timer = null;
    filter.addEventListener("input", () => {
      clearTimeout(timer);
      timer = setTimeout(() => {
        ui.filter = filter.value;
        saveUi();
        renderMain();
      }, 150);
    });
    nav.append(filter);
    for (const p of pageList()) {
      if (p.group) {
        nav.append(el("div", { class: "navgroup", text: p.group }));
        continue;
      }
      const value = p.segs ? getIn(S.data, p.segs) : undefined;
      const count = Array.isArray(value) ? ` (${value.length})` : "";
      nav.append(
        el("a", {
          href: "#",
          dataset: { page: p.id },
          text: p.label + count,
          onclick: (e) => {
            e.preventDefault();
            const main = document.getElementById("main");
            if (main) ui.scroll[ui.page] = main.scrollTop;
            ui.page = p.id;
            ui.filter = "";
            filter.value = "";
            saveUi();
            renderMain();
            main.scrollTop = ui.scroll[p.id] || 0;
          },
        })
      );
    }

    const sub = S.mode === "file" && S.baseName ? `${S.fileName} · the settings of ${S.baseName}` : S.fileName;
    const header = el("header", {}, el("h1", { text: S.title }), el("div", { class: "muted mono small", text: sub }));
    const note = el("p", { class: "note" });
    const buttons = el("div", { class: "buttons" });
    const button = (text, msg, cls, extra) => el("button", Object.assign({ type: "button", class: cls || "", text, onclick: () => send(msg) }, extra || {}));
    const sep = () => el("span", { class: "sep" });
    const buildButtons = () => [button("Build + Hot Reload", { type: "buildAndHotReload" }, S.mode === "file" ? "primary" : "", { title: "Build, then send it to MCC (in the game: pause menu → Load Game Variant)" }), button("Build", { type: "build" }, "", { title: "Apply the settings and compile the script into the gametype" })];
    const exportButton = () => button("Export (for RVT)…", { type: "export" }, "", { title: "Save these settings as a JSON file that ReachVariantTool can import" });
    if (S.mode === "file") {
      note.textContent = `Changes save to ${S.fileName} automatically, keeping its comments. ` + (S.project ? "Build puts them and the script into the gametype; Build + Hot Reload also sends it to MCC." : "This file isn't part of a project, so nothing builds with it yet.");
      if (S.hasBase) note.textContent += ` Settings with dimmed names aren't in the file yet: they show the gametype's values, and changing one adds it.`;
      if (S.project) buttons.append(...buildButtons(), sep());
      buttons.append(button("Open as Text", { type: "openText" }), exportButton(), sep(), button("Reload", { type: "reload" }, "", { title: "Read the settings again" }));
      buttons.append(el("span", { id: "savedState", class: "muted small saved-state", text: "" }));
    } else if (S.readOnly) {
      note.textContent = "This is one of MCC's own gametypes, so it can't be changed. Make a copy (New Gametype) to change its settings.";
      buttons.append(exportButton(), sep(), button("Reload", { type: "reload" }));
    } else {
      note.textContent = "Changes wait here until you press Save to Gametype, which backs the gametype up first." + (S.project ? " Build then compiles the script into it." : "");
      buttons.append(button("Save to Gametype", { type: "save" }, "primary", { id: "save" }), button("Discard Changes", { type: "discard" }, "", { id: "discard" }), sep());
      if (S.project) buttons.append(...buildButtons(), sep());
      buttons.append(exportButton(), sep(), button("Reload", { type: "reload" }, "", { title: "Read the settings again (drops unsaved changes)" }));
    }
    header.append(note, buttons);
    const main = el("main", { id: "main" }, header, el("div", { id: "status" }), el("section", { id: "page" }));
    main.addEventListener("scroll", () => {
      if (!ui.filter) ui.scroll[ui.page] = main.scrollTop;
    });
    root.append(el("div", { class: "layout" + (S.readOnly ? " readonly" : "") }, nav, main));
    renderStatus();
    renderMain();
  }

  /** Renders every page with every group open; reports how many settings each shows. */
  function selfCheck() {
    const pages = {};
    const errors = [];
    const keep = { page: ui.page, filter: ui.filter };
    openAll = true;
    try {
      for (const p of pageList()) {
        if (!p.id) continue;
        try {
          ui.page = p.id;
          ui.filter = "";
          renderMain();
          pages[p.id] = rows.length + document.querySelectorAll(".toggles input").length;
        } catch (e) {
          errors.push(`${p.label}: ${e && e.stack ? e.stack : e}`);
        }
      }
      ui.filter = "shield";
      renderMain();
      pages.search = rows.length;
    } finally {
      openAll = false;
      Object.assign(ui, keep);
      render();
    }
    send({ type: "selfCheck", pages, errors });
  }

  window.addEventListener("error", (e) => send({ type: "pageError", message: String(e.message || e.error) }));

  window.addEventListener("message", (e) => {
    const m = e.data;
    if (m.type === "selfCheck") return selfCheck();
    if (m.type === "load") {
      S = m;
      try {
        render();
      } catch (err) {
        send({ type: "pageError", message: err && err.stack ? err.stack : String(err) });
      }
    } else if (m.type === "written") {
      if (!S) return;
      S.target = m.target;
      if (m.pending !== undefined) S.pending = m.pending;
      markRows();
      const state = document.getElementById("savedState");
      if (state && m.saved !== undefined) state.textContent = m.saved ? `✓ Saved ${new Date().toLocaleTimeString()}` : "Written; the file has other unsaved edits in its text editor";
    } else if (m.type === "error") {
      status = { kind: "error", message: m.message, details: m.details };
      renderStatus();
    } else if (m.type === "saved") {
      status = { kind: "info", message: m.message };
      renderStatus();
    }
  });

  // Tests drive the form through this.
  window.__settingsForm = { state: () => S, change, renameString, page: (id) => ((ui.page = id), (ui.filter = ""), render()) };
  send({ type: "ready" });
})();
