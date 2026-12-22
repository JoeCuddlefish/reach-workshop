// The playlist editor page. A playlist file: every change is written at once, and Make Current sends it to MCC.
// MCC's own playlist (S.mcc): changes wait for Save to MCC.
(function () {
  "use strict";
  const vscode = acquireVsCodeApi();
  const send = (m) => vscode.postMessage(m);
  const app = document.getElementById("app");
  const NAME_LIMIT = 15; // MCC's limit for an entry's name, as in lib/playlist.js
  const shortName = (title) => title.slice(0, NAME_LIMIT).trim();
  let S = null; // {data, catalog, fileName, problems, error, mcc, dirty, notes}
  const confirmArm = new WeakMap();

  function el(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === undefined || v === null || v === false) continue;
      if (k === "text") e.textContent = v;
      else if (k === "class") e.className = v;
      else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
      else if (k === "value") e.value = v;
      else e.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) e.append(kid);
    return e;
  }

  const isMissing = (ref) => String(ref || "").startsWith("(missing)");
  const missingText = "Missing: MCC can't find it (renamed or deleted)";
  const find = (kind, ref) => S.catalog[kind].find((f) => f.ref.toLowerCase() === String(ref || "").toLowerCase());
  const LOCATIONS = [["built_in", "Built-in"], ["saved", "Saved (My Files)"]];

  function changed() {
    send({ type: "set", data: S.data, known: S.perms });
  }

  /** The entry's gametype's map rule ({only, ids}), or null when it allows every map (or isn't known yet). */
  function mapRule(e) {
    const p = S.perms[e.gametype];
    return p && (p.only || p.ids.length) ? p : null;
  }
  const allowed = (rule, f) => {
    if (!rule || !f || f.mapId === null || f.mapId === undefined) return true;
    const listed = rule.ids.includes(f.mapId);
    return rule.only ? listed : !listed;
  };
  const baseName = (f) => (f && f.mapId !== null && f.mapId !== undefined ? S.mapNames[f.mapId] || `map ${f.mapId}` : "");
  function ruleText(rule) {
    const names = rule.ids.map((id) => S.mapNames[id] || `map ${id}`);
    const list = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names[0] || "no maps";
    return rule.only ? `only allows ${list}` : `doesn't allow ${list}`;
  }

  /**
   * A searchable picker for a gametype or map: type to filter by title, file name, base map or folder; ↑ ↓ and Enter
   * pick. `opts.allowed(f)` hides files (with a note saying why, `opts.why`, and a way to show them anyway).
   */
  function combo(kind, current, placeholder, onPick, opts = {}) {
    const cur = current ? find(kind, current) : null;
    const label = cur ? cur.title : current ? (isMissing(current) ? missingText : `${current} (not found)`) : "";
    const input = el("input", { type: "text", class: "combo-input" + (current && !cur ? " missing" : ""), value: label, placeholder, spellcheck: "false", autocomplete: "off" });
    const list = el("div", { class: "combo-list" });
    list.hidden = true;
    let shown = [];
    let active = 0;
    let typed = false;
    let showAll = false;
    const dups = new Set(S.catalog[kind].map((f) => f.title).filter((t, i, a) => a.indexOf(t) !== i));
    const hay = (f) => `${f.title} ${f.fileName} ${baseName(f)} ${f.location === "built_in" ? "built-in" : "saved my files"}`.toLowerCase();
    function fill() {
      const words = typed ? input.value.toLowerCase().split(/\s+/).filter(Boolean) : [];
      const pool = S.catalog[kind];
      const ok = opts.allowed && !showAll ? pool.filter(opts.allowed) : pool;
      const hidden = pool.length - ok.length;
      const match = ok.filter((f) => words.every((w) => hay(f).includes(w)));
      shown = LOCATIONS.flatMap(([loc]) => match.filter((f) => f.location === loc));
      if (active >= shown.length) active = Math.max(0, shown.length - 1);
      list.textContent = "";
      if (!shown.length) list.append(el("div", { class: "combo-empty muted", text: words.length ? "Nothing matches." : "Nothing to pick." }));
      let idx = 0;
      for (const [loc, groupLabel] of LOCATIONS) {
        const group = shown.filter((f) => f.location === loc);
        if (!group.length) continue;
        list.append(el("div", { class: "combo-group", text: groupLabel }));
        for (const f of group) {
          const i = idx++;
          const extra = [kind === "map" ? baseName(f) : "", dups.has(f.title) ? f.fileName : ""].filter(Boolean).join(" · ");
          const isCur = current && f.ref.toLowerCase() === current.toLowerCase();
          const opt = el("div", { class: "combo-opt" + (i === active ? " active" : "") + (isCur ? " current" : "") }, el("span", { text: f.title }), el("span", { class: "muted small", text: extra }));
          opt.addEventListener("mousedown", (ev) => {
            ev.preventDefault();
            choose(f);
          });
          opt.addEventListener("mousemove", () => setActive(i));
          list.append(opt);
        }
      }
      if (hidden) {
        const toggle = el("a", { href: "#", text: showAll ? "Hide them" : "Show them" });
        toggle.addEventListener("mousedown", (ev) => {
          ev.preventDefault();
          showAll = !showAll;
          fill();
        });
        list.append(el("div", { class: "combo-foot muted small" }, showAll ? `Showing ${hidden} map${hidden === 1 ? "" : "s"} ${opts.why}. ` : `${hidden} map${hidden === 1 ? "" : "s"} hidden: ${opts.why}. `, toggle));
      }
    }
    function setActive(i) {
      active = i;
      const opts_ = list.querySelectorAll(".combo-opt");
      opts_.forEach((o, j) => o.classList.toggle("active", j === i));
      if (opts_[i]) opts_[i].scrollIntoView({ block: "nearest" });
    }
    function open() {
      list.hidden = false;
      fill();
      setActive(active);
    }
    function close() {
      list.hidden = true;
      typed = false;
      input.value = label;
    }
    function choose(f) {
      list.hidden = true;
      input.blur();
      onPick(f.ref);
    }
    input.addEventListener("focus", () => {
      typed = false;
      const i = cur ? LOCATIONS.flatMap(([loc]) => S.catalog[kind].filter((f) => f.location === loc && (!opts.allowed || showAll || opts.allowed(f)))).indexOf(cur) : 0;
      active = Math.max(0, i);
      open();
      setTimeout(() => input.select(), 0);
    });
    input.addEventListener("blur", close);
    input.addEventListener("input", () => {
      typed = true;
      active = 0;
      open();
    });
    input.addEventListener("keydown", (ev) => {
      if (ev.key === "ArrowDown") setActive(Math.min(shown.length - 1, active + 1));
      else if (ev.key === "ArrowUp") setActive(Math.max(0, active - 1));
      else if (ev.key === "Enter") {
        if (shown[active]) choose(shown[active]);
      } else if (ev.key === "Escape") input.blur();
      else return;
      ev.preventDefault();
    });
    return el("div", { class: "combo" }, input, list);
  }

  /** A button that asks again before doing something that can't be undone here. */
  function confirmButton(text, again, fn) {
    const b = el("button", { type: "button", class: "small", text });
    b.addEventListener("click", () => {
      if (confirmArm.get(b)) return fn();
      confirmArm.set(b, true);
      b.textContent = again;
      b.classList.add("danger");
      setTimeout(() => {
        confirmArm.delete(b);
        b.textContent = text;
        b.classList.remove("danger");
      }, 3000);
    });
    return b;
  }

  function entryCard(e, i) {
    const n = S.data.entries.length;
    const name = el("input", { type: "text", value: e.name, maxlength: NAME_LIMIT, placeholder: "Entry name (shown in MCC)", title: `The name MCC shows: ${NAME_LIMIT} characters at most` });
    name.addEventListener("change", () => {
      e.name = name.value;
      changed();
    });
    const move = (d) => () => {
      const list = S.data.entries;
      [list[i], list[i + d]] = [list[i + d], list[i]];
      changed();
      render();
    };
    const head = el(
      "div",
      { class: "entry-head" },
      el("span", { class: "num", text: `${i + 1}` }),
      name,
      el("button", { type: "button", class: "small", text: "↑", title: "Move up", disabled: i === 0, onclick: move(-1) }),
      el("button", { type: "button", class: "small", text: "↓", title: "Move down", disabled: i === n - 1, onclick: move(1) }),
      confirmButton("Remove", "Remove?", () => {
        S.data.entries.splice(i, 1);
        changed();
        render();
      }),
    );
    const gt = combo("gametype", e.gametype, "Pick a gametype: type to search…", (ref) => {
      const was = find("gametype", e.gametype);
      // The entry's name follows the gametype until you change it yourself.
      if (!e.name || (was && (e.name === was.title || e.name === shortName(was.title)))) e.name = shortName(find("gametype", ref).title);
      e.gametype = ref;
      changed();
      render();
    });
    const maps = el("div", { class: "maps" });
    const total = e.maps.reduce((a, m) => a + (m.count || 0), 0);
    const rule = mapRule(e);
    const gtTitle = (find("gametype", e.gametype) || {}).title || "This gametype";
    const notAllowed = [];
    e.maps.forEach((m, j) => {
      const f = find("map", m.map);
      const count = el("input", { type: "number", min: 1, max: 99, value: m.count, title: "How many times it's listed: 2 comes up twice as often as 1" });
      count.addEventListener("change", () => {
        const v = Math.round(Number(count.value));
        if (!(v >= 1 && v <= 99)) {
          count.value = m.count;
          return;
        }
        m.count = v;
        changed();
        render();
      });
      const share = total ? Math.round((100 * m.count) / total) : 0;
      const ok = allowed(rule, f);
      if (!ok) notAllowed.push(`${f.title} (${baseName(f)})`);
      maps.append(
        el(
          "div",
          { class: "map-row" + (f ? "" : " missing") + (ok ? "" : " not-allowed") },
          el("span", { class: "map-title", text: f ? f.title : isMissing(m.map) ? missingText : `${m.map} (not found)`, title: f ? (ok ? f.ref : `${gtTitle} ${ruleText(rule)}`) : "This map isn't in Built-in or Saved any more" }),
          el("span", { class: "muted small", text: f ? [f.location === "built_in" ? "Built-in" : "Saved", baseName(f)].filter(Boolean).join(" · ") : "" }),
          el("span", { class: "count" }, el("span", { class: "muted small", text: "×" }), count),
          el("span", { class: "muted small share", text: e.maps.length > 1 ? `${share}%` : "" }),
          el("button", { type: "button", class: "small", text: "Remove", onclick: () => {
            e.maps.splice(j, 1);
            changed();
            render();
          } }),
        ),
      );
    });
    const add = combo("map", null, "Add a map: type to search…", (ref) => {
      const have = e.maps.find((m) => m.map.toLowerCase() === ref.toLowerCase());
      if (have) have.count = Math.min(99, have.count + 1);
      else e.maps.push({ map: ref, count: 1 });
      changed();
      render();
    }, rule ? { allowed: (f) => allowed(rule, f), why: `${gtTitle} ${ruleText(rule)}` } : {});
    const problems = S.problems.filter((p) => p.entry === i);
    return el(
      "section",
      { class: "entry" + (problems.length ? " has-problem" : "") },
      head,
      el("div", { class: "field" }, el("label", { text: "Gametype" }), gt),
      el("div", { class: "field" }, el("label", { text: "Maps" }), el("div", {}, maps, add)),
      problems.length ? el("div", { class: "problem", text: problems.map((p) => p.message).join(" ") }) : null,
      notAllowed.length ? el("div", { class: "problem", text: `${gtTitle} ${ruleText(rule)}, so it may not be played on ${notAllowed.join(", ")}.` }) : null,
    );
  }

  function render() {
    if (!S) return;
    const scrollY = window.scrollY;
    app.textContent = "";
    const ready = !S.problems.length;
    const why = ready ? "" : S.problems.map((p) => p.message).join("\n");
    let title;
    let note;
    let buttons;
    if (S.mcc) {
      title = el("div", { class: "title", text: "In MCC now" });
      note = "The playlist MCC's Custom Games Browser uses. Each entry is a gametype and the maps it's played on; a map listed ×2 comes up twice as often. Changes wait for Save to MCC, which backs up the old one. If MCC is open, they go in once it closes.";
      buttons = [
        el("button", { type: "button", class: "primary", text: "Save to MCC", disabled: !ready || !S.dirty, title: !S.dirty ? "No changes yet" : why || "Write it to MCC's PlaylistVariants.json", onclick: () => send({ type: "send" }) }),
        el("button", { type: "button", text: "Discard Changes", disabled: !S.dirty, onclick: () => send({ type: "reload" }) }),
        el("span", { class: "sep" }),
        el("button", { type: "button", text: "Save as My Playlist…", title: "Keep a copy in your workspace", onclick: () => send({ type: "saveAs" }) }),
        el("button", { type: "button", text: "Open as Text", disabled: !S.fileName, onclick: () => send({ type: "openText" }) }),
        el("span", { id: "state", class: "muted small", text: S.dirty ? "Unsaved changes" : "" }),
      ];
    } else {
      title = el("input", { type: "text", class: "title", value: S.data.name, title: "The playlist's name (only in VS Code)" });
      title.addEventListener("change", () => {
        S.data.name = title.value.trim() || S.data.name;
        changed();
      });
      note = "Each entry is a gametype and the maps it's played on; a map listed ×2 comes up twice as often. Changes save to the file as you go. Make Current puts this playlist into MCC's Custom Games Browser (the old one is backed up). If MCC is open, it goes in once MCC closes.";
      buttons = [
        el("button", { type: "button", class: "primary", text: "Make Current in MCC", disabled: !ready, title: why || "Write it to MCC's PlaylistVariants.json", onclick: () => send({ type: "send" }) }),
        el("span", { class: "sep" }),
        el("button", { type: "button", text: "Open as Text", onclick: () => send({ type: "openText" }) }),
        el("button", { type: "button", text: "Reload", onclick: () => send({ type: "reload" }) }),
        el("span", { id: "state", class: "muted small" }),
      ];
    }
    app.append(el("header", {}, title, el("div", { class: "muted mono small", text: S.fileName }), el("p", { class: "note", text: note }), el("div", { class: "buttons" }, buttons)));
    for (const n of S.notes || []) app.append(el("p", { class: "muted", text: n }));
    if (S.error) app.append(el("div", { class: "problem", text: S.error }));
    const general = S.problems.filter((p) => p.entry === -1);
    if (general.length) app.append(el("p", { class: "muted", text: general.map((p) => p.message).join(" ") }));
    S.data.entries.forEach((e, i) => app.append(entryCard(e, i)));
    app.append(
      el("button", { type: "button", class: "add", text: "+ Add Entry", onclick: () => {
        S.data.entries.push({ name: "", gametype: "", maps: [] });
        changed();
        render();
      } }),
    );
    window.scrollTo(0, scrollY);
  }

  window.addEventListener("message", (ev) => {
    const m = ev.data;
    if (m.type === "load") {
      S = { data: m.data, catalog: m.catalog, fileName: m.fileName, problems: m.problems, error: m.error, mcc: !!m.mcc, dirty: !!m.dirty, notes: m.notes || [], perms: m.perms || {}, mapNames: m.mapNames || {} };
      render();
    } else if (m.type === "perms" && S) {
      Object.assign(S.perms, m.perms);
      render();
    } else if (m.type === "written" && S) {
      const before = S.problems.length;
      const wasDirty = S.dirty;
      S.problems = m.problems;
      S.dirty = !!m.dirty;
      if (before !== m.problems.length || m.problems.length || wasDirty !== S.dirty) render();
      const st = document.getElementById("state");
      if (st && !S.mcc) st.textContent = `✓ Saved ${new Date().toLocaleTimeString()}`;
    } else if (m.type === "error") {
      const st = document.getElementById("state");
      if (st) st.textContent = m.message;
    }
  });
  window.__playlistEditor = { state: () => S, render };
  send({ type: "ready" });
})();
