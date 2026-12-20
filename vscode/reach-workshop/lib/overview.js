// The Overview panel: everything about one gametype or map file, with buttons for what you can do with it.
"use strict";
const vscode = require("vscode");
const path = require("path");
const crypto = require("crypto");
const fs = require("fs");
const mapContents = require("./mapContents");
const objectNames = require("./objectNames");

const panels = new Map(); // path (lower case) -> OverviewPanel

function esc(s) {
  return String(s === undefined || s === null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
}

function pretty(key) {
  return key.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}

function person(p) {
  if (!p) return "";
  if (typeof p === "string") return p;
  return p.name || "";
}

function bar(fraction, warnAt = 0.9) {
  const pct = Math.max(0, Math.min(1, fraction)) * 100;
  const cls = fraction >= 1 ? "full" : fraction >= warnAt ? "warn" : "";
  return `<div class="bar ${cls}"><div style="width:${pct.toFixed(1)}%"></div></div>`;
}

/** Why objects show a number instead of a name. */
function namesNote(why) {
  if (why === "no-hms") return `For object names, get <b>Halo Map Studio</b> by Sopitive and choose its folder in the setting <code>reachWorkshop.haloMapStudio</code>.`;
  if (why === "no-map") return "Object names need this base map's file, which isn't in MCC's Reach folder.";
  return `Halo Map Studio couldn't read the object names: ${esc(why)}.`;
}

class OverviewPanel {
  static show(app, file, kind) {
    const key = path.resolve(file).toLowerCase();
    const existing = panels.get(key);
    if (existing) {
      existing.panel.reveal();
      existing.refresh();
      return existing;
    }
    const panel = vscode.window.createWebviewPanel("reachWorkshop.overview", path.basename(file), vscode.ViewColumn.Active, {
      enableScripts: true,
      localResourceRoots: [],
      retainContextWhenHidden: false,
    });
    const view = new OverviewPanel(app, panel, file, kind);
    panels.set(key, view);
    panel.onDidDispose(() => panels.delete(path.resolve(view.file).toLowerCase()));
    return view;
  }

  /** The Overview as the editor for a file opened from VS Code's Explorer (the Reach Overview custom editor). */
  static inEditor(app, file, panel) {
    panel.webview.options = { enableScripts: true, localResourceRoots: [] };
    const view = new OverviewPanel(app, panel, file);
    const key = path.resolve(file).toLowerCase();
    if (!panels.has(key)) panels.set(key, view);
    panel.onDidDispose(() => {
      if (panels.get(path.resolve(view.file).toLowerCase()) === view) panels.delete(path.resolve(view.file).toLowerCase());
    });
    return view;
  }

  static refreshAll() {
    for (const p of panels.values()) p.refresh();
  }

  /** Open panels follow their files when they're renamed ({from_path, to_path}). */
  static followRenames(renames) {
    for (const r of renames) {
      const oldKey = path.resolve(r.from_path).toLowerCase();
      const view = panels.get(oldKey);
      if (!view) continue;
      panels.delete(oldKey);
      view.file = r.to_path;
      view.panel.title = path.basename(r.to_path);
      panels.set(path.resolve(r.to_path).toLowerCase(), view);
      view.refresh();
    }
  }

  constructor(app, panel, file, kind) {
    this.app = app;
    this.panel = panel;
    this.file = file;
    this.kind = kind || (/\.mvar$/i.test(file) ? "map" : "gametype");
    panel.iconPath = new vscode.ThemeIcon(this.kind === "map" ? "globe" : "game");
    panel.webview.onDidReceiveMessage((msg) => this.onMessage(msg));
    this.refresh();
  }

  async onMessage(msg) {
    const target = { info: { path: this.file }, kind: this.kind };
    const map = {
      refresh: () => this.refresh(),
      hotReload: () => vscode.commands.executeCommand("reachWorkshop.hotReload", target),
      newProject: () => vscode.commands.executeCommand("reachWorkshop.newProject", target),
      decompile: () => vscode.commands.executeCommand("reachWorkshop.decompile", target),
      exportSettings: () => vscode.commands.executeCommand("reachWorkshop.exportSettings", target),
      editSettings: () => vscode.commands.executeCommand("reachWorkshop.editSettings", target),
      retitle: () => vscode.commands.executeCommand("reachWorkshop.retitle", target),
      forgeCopy: () => vscode.commands.executeCommand("reachWorkshop.makeForgeCopy", target),
      repair: () => vscode.commands.executeCommand("reachWorkshop.repair", target),
      install: () => vscode.commands.executeCommand("reachWorkshop.installToMcc", target),
      reveal: () => vscode.commands.executeCommand("reachWorkshop.revealFile", target),
      openProject: () => msg.file && vscode.commands.executeCommand("vscode.open", vscode.Uri.file(msg.file)),
      build: () => msg.file && vscode.commands.executeCommand("reachWorkshop.build", { projectFile: msg.file }),
      buildAndHotReload: () => msg.file && vscode.commands.executeCommand("reachWorkshop.buildAndHotReload", { projectFile: msg.file }),
    };
    const fn = map[msg && msg.command];
    if (fn) await fn();
  }

  async refresh() {
    const nonce = crypto.randomBytes(16).toString("base64");
    this.panel.webview.html = this.page(nonce, `<p class="muted">Reading ${esc(path.basename(this.file))}…</p>`, []);
    let body;
    let actions;
    try {
      ({ body, actions } = this.kind === "map" ? await this.mapBody() : await this.gametypeBody());
    } catch (e) {
      body = `<div class="error"><b>Couldn't read this file.</b><br>${esc(e.message)}</div>`;
      actions = [["refresh", "Refresh"]];
    }
    this.panel.webview.html = this.page(nonce, body, actions);
  }

  async strings() {
    try {
      return await this.app.client().call("mcc_read_strings", { path: this.file });
    } catch (e) {
      return { error: e.message };
    }
  }

  damageBlock(strings) {
    if (!strings.damage || !strings.damage.length) return "";
    return `<div class="warning"><b>This file is damaged</b>, most likely by an earlier title or description edit. MCC may hide it from its menus.
      <ul>${strings.damage.map((d) => `<li>${esc(d)}</li>`).join("")}</ul>
      <button data-command="repair">Repair…</button></div>`;
  }

  async gametypeBody() {
    const client = this.app.client();
    const [info, strings] = await Promise.all([client.call("rvt_variant_info", { variant: this.file }), this.strings()]);
    const projectsUsing = (await this.app.findProjects()).filter(
      (p) => p.project && (this.app.samePath(p.project.variant, this.file) || this.app.samePath(p.project.output, this.file)),
    );
    const size = info.size || {};
    const used = size.bits_used || 0;
    const avail = size.bits_available || 1;
    const counts = Object.entries(size.counts || {}).map(([k, v]) => {
      const [u, m] = String(v).split("/").map(Number);
      return { k, u, m };
    });
    const chips = (title, list) =>
      list && list.length ? `<h3>${esc(title)} <span class="muted">(${list.length})</span></h3><div class="chips">${list.map((x) => `<span>${esc(x)}</span>`).join("")}</div>` : "";

    const protectedNote = strings.protected ? `<span class="tag">Built-in, protected</span>` : "";
    const projectsHtml = projectsUsing.length
      ? `<h3>Projects</h3><ul class="projects">${projectsUsing
          .map(
            (p) => `<li><a href="#" data-command="openProject" data-file="${esc(p.file)}">${esc(p.project.name)}</a>
              <button class="small" data-command="build" data-file="${esc(p.file)}">Build</button>
              <button class="small" data-command="buildAndHotReload" data-file="${esc(p.file)}">Build + Hot Reload</button></li>`,
          )
          .join("")}</ul>`
      : "";

    const body = `
      <header>
        <h1>${esc(info.title || path.basename(this.file))}</h1>
        <p class="desc">${esc(info.description)}</p>
        <p class="muted">${esc(pretty(info.variant_type || "gametype"))} · ${esc(path.basename(this.file))}
          ${person(info.created_by) ? ` · made by ${esc(person(info.created_by))}` : ""}
          ${person(info.modified_by) && person(info.modified_by) !== person(info.created_by) ? ` · edited by ${esc(person(info.modified_by))}` : ""}
          ${protectedNote}</p>
      </header>
      ${this.damageBlock(strings)}
      ${(info.load_warnings || []).map((w) => `<div class="warning">${esc(w)}</div>`).join("")}
      <h2>File space</h2>
      <div class="space">${bar(used / avail)}<span>${(size.percent_used ?? (100 * used) / avail).toFixed(1)}% used · ${Math.ceil(used / 8).toLocaleString()} of ${Math.floor(avail / 8).toLocaleString()} bytes</span></div>
      ${counts.length ? `<h2>Script limits</h2><table class="limits">${counts
        .map(({ k, u, m }) => `<tr><td>${esc(pretty(k))}</td><td class="num">${u} / ${m}</td><td class="barcell">${m ? bar(u / m) : ""}</td></tr>`)
        .join("")}</table>` : ""}
      ${chips("Script options", info.script_options)}
      ${chips("Script traits", info.script_traits)}
      ${chips("Script stats", info.script_stats)}
      ${chips("Forge labels", info.forge_labels)}
      ${projectsHtml}
      <p class="muted path">${esc(this.file)}</p>`;
    // Title, description and export are in Edit Settings; new projects come from the Projects view's +.
    const actions = [
      ["hotReload", "Hot Reload in MCC", "primary"],
      ["editSettings", strings.protected ? "View Settings" : "Edit Settings"],
      "|",
      ["decompile", "View Script"],
      ...(info.variant_type === "forge" ? [] : [["forgeCopy", "Make Forge Copy…"]]),
    ];
    actions.push(["install", "Copy to Saved (My Files)…"], "|", ["reveal", "Show in Explorer"], ["refresh", "Refresh"]);
    return { body, actions };
  }

  async mapBody() {
    const s = await this.app.client().call("mcc_read_strings", { path: this.file });
    let m = null;
    let readError = null;
    try {
      m = mapContents.read(this.file);
    } catch (e) {
      readError = e.message;
    }
    const by = m && m.author ? ` · made by ${esc(m.author)}${m.editor && m.editor !== m.author ? `, edited by ${esc(m.editor)}` : ""}` : "";
    const body = `
      <header>
        <h1>${esc(s.title || path.basename(this.file))}</h1>
        <p class="desc">${esc(s.description)}</p>
        <p class="muted">Map variant${m && m.baseMap ? ` on ${esc(m.baseMap)}` : ""} · ${esc(path.basename(this.file))} · ${Number(s.size || 0).toLocaleString()} bytes${by}
          ${s.protected ? `<span class="tag">Built-in, protected</span>` : ""}</p>
      </header>
      ${this.damageBlock(s)}
      ${readError ? `<div class="warning">Couldn't read the objects in this map: ${esc(readError)}</div>` : ""}
      ${m ? await this.mapContentsHtml(m) : ""}
      <p class="muted path">${esc(this.file)}</p>`;
    const actions = [];
    if (!s.protected) actions.push(["retitle", "Change Title…", "primary"]);
    actions.push("|", ["reveal", "Show in Explorer"], ["refresh", "Refresh"]);
    return { body, actions };
  }

  /** The map's budget, labels, object types and objects (read by Sopitive's decoder). */
  async mapContentsHtml(m) {
    const n = (x) => Number(x).toLocaleString();
    const chip = (text, count, filter) => `<span class="chip" data-filter="${esc(filter)}" title="Show only these">${esc(text)} <b>${n(count)}</b></span>`;
    const labelChips = [...m.labelCounts].filter(([l]) => l).sort((a, b) => b[1] - a[1]).map(([l, c]) => chip(l, c, `label:${l}`));
    const unused = m.labels.filter((l) => l && !m.labelCounts.has(l));
    const typeChips = [...m.typeCounts].sort((a, b) => b[1] - a[1]).map(([t, c]) => chip(t, c, `type:${t}`));
    const { names, why } = await this.objectNames(m.mapId);
    const nameOf = (o) => (names && names.get(o.item)) || "";
    const rows = [...m.objects]
      .sort((a, b) => (!a.label - !b.label) || a.label.localeCompare(b.label) || a.typeName.localeCompare(b.typeName) || nameOf(a).localeCompare(nameOf(b)) || a.slot - b.slot)
      .map((o) => {
        const pos = `${o.x.toFixed(2)}, ${o.y.toFixed(2)}, ${o.z.toFixed(2)}`;
        const raw = nameOf(o);
        const cells = [o.label || "—", o.typeName, raw ? objectNames.pretty(raw) : o.item, o.team, o.spawnSequence, o.respawnTime ? `${o.respawnTime}s` : "—", o.physics, o.atStart ? "yes" : "no", pos, o.other];
        const key = `label:${o.label} type:${o.typeName} ${raw} ${o.item} ${cells.join(" ")}`.toLowerCase();
        return `<tr data-key="${esc(key)}"><td>${cells.map((c, i) => (i === 8 ? `<span title="Facing ${o.yaw.toFixed(1)}°">${esc(c)}</span>` : i === 2 && raw ? `<span title="${esc(raw)} (${esc(o.item)})">${esc(c)}</span>` : esc(c))).join("</td><td>")}</td></tr>`;
      })
      .join("");
    const spent = (m.budget && m.budget.spent) || 0;
    const max = (m.budget && m.budget.max) || 0;
    return `
      <h2>Contents</h2>
      <p>${n(m.objects.length)} objects placed (of 651)${max ? ` · budget $${n(spent)} of $${n(max)}` : ""}</p>
      ${max ? `<div class="space">${bar(spent / max)}<span>${((100 * spent) / max).toFixed(1)}% of the budget used</span></div>` : ""}
      ${(m.warnings || []).map((w) => `<div class="warning">${esc(w)}</div>`).join("")}
      <h3>Forge labels <span class="muted">(${labelChips.length} used)</span></h3>
      ${labelChips.length ? `<div class="chips">${labelChips.join("")}</div>` : `<p class="muted">No object has a Forge label.</p>`}
      ${unused.length ? `<p class="muted small">Defined but on no object: ${unused.map(esc).join(", ")}</p>` : ""}
      ${await this.labelCheck(m)}
      <h3>Object types</h3>
      <div class="chips">${typeChips.join("")}</div>
      <h3>Objects</h3>
      ${names ? "" : `<p class="muted small">${namesNote(why)} Until then, objects with the same item number are the same kind of object.</p>`}
      <div class="filter"><input id="objfilter" type="search" placeholder="Filter: label, type, object, team…" spellcheck="false"><span id="objcount" class="muted small"></span></div>
      <div class="tablewrap"><table class="objects"><thead><tr><th>Label</th><th>Type</th><th>${names ? "Object" : "Item"}</th><th>Team</th><th title="Spawn sequence">Seq.</th><th>Respawn</th><th>Physics</th><th title="Placed at start">At start</th><th>Position (x, y, z)</th><th>Other</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  /** The game's names for this map's objects, through Halo Map Studio if it's on this PC: {names, why}. */
  async objectNames(mapId) {
    const exe = objectNames.findExe(this.app.config().get("haloMapStudio"), this.app.toolsFolder());
    if (!exe) return { names: null, why: "no-hms" };
    try {
      const r = await this.app.client().call("mcc_list_files", { kind: "maps", location: "built_in" });
      const first = (r.files || [])[0];
      return await objectNames.namesFor({ exe, haloreach: first && path.dirname(path.dirname(first.path)), mapId });
    } catch (e) {
      return { names: null, why: e.message };
    }
  }

  /** For each project gametype in the workspace: the Forge labels its script uses that no object here has. */
  async labelCheck(m) {
    let found = [];
    try {
      found = (await this.app.findProjects()).filter((p) => p.project && p.project.output && fs.existsSync(p.project.output)).slice(0, 5);
    } catch {
      return "";
    }
    const lines = [];
    for (const p of found) {
      let info;
      try {
        info = await this.app.client().call("rvt_variant_info", { variant: p.project.output });
      } catch {
        continue;
      }
      const wanted = (info.forge_labels || []).filter(Boolean);
      if (!wanted.length) continue;
      const missing = wanted.filter((l) => !m.labelCounts.has(l));
      const name = esc(info.title || p.project.name);
      lines.push(
        missing.length
          ? `<li><b>${name}</b> uses ${wanted.length} Forge labels; no object here has ${missing.map((l) => `<code>${esc(l)}</code>`).join(", ")}.</li>`
          : `<li><b>${name}</b>: every Forge label its script uses (${wanted.length}) is on an object here.</li>`,
      );
    }
    return lines.length ? `<ul class="labelcheck">${lines.join("")}</ul>` : "";
  }

  page(nonce, body, actions) {
    const csp = `default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-${nonce}';`;
    const buttons = actions
      .map((a) => (a === "|" ? `<span class="sep"></span>` : `<button data-command="${a[0]}" class="${a[2] || ""}">${esc(a[1])}</button>`))
      .join("");
    return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  body { font-family: var(--vscode-font-family); font-size: var(--vscode-font-size); color: var(--vscode-foreground); padding: 0 20px 24px; max-width: 900px; }
  header h1 { font-size: 1.6em; margin: 16px 0 4px; font-weight: 600; }
  .desc { margin: 0 0 6px; }
  h2 { font-size: 1.1em; margin: 22px 0 8px; font-weight: 600; }
  h3 { font-size: 1em; margin: 16px 0 6px; font-weight: 600; }
  .muted { color: var(--vscode-descriptionForeground); }
  .path { margin-top: 24px; font-family: var(--vscode-editor-font-family); font-size: 0.9em; word-break: break-all; }
  .toolbar { position: sticky; top: 0; background: var(--vscode-editor-background); padding: 10px 0; display: flex; flex-wrap: wrap; gap: 6px; border-bottom: 1px solid var(--vscode-panel-border); z-index: 1; }
  button { background: var(--vscode-button-secondaryBackground); color: var(--vscode-button-secondaryForeground); border: none; padding: 5px 12px; border-radius: 2px; cursor: pointer; font-family: inherit; font-size: inherit; }
  button:hover { background: var(--vscode-button-secondaryHoverBackground); }
  button.primary { background: var(--vscode-button-background); color: var(--vscode-button-foreground); }
  button.primary:hover { background: var(--vscode-button-hoverBackground); }
  button.small { padding: 2px 8px; margin-left: 6px; }
  .toolbar .sep { width: 1px; align-self: stretch; background: var(--vscode-panel-border, rgba(128,128,128,.35)); margin: 2px 6px; }
  .bar { height: 8px; background: var(--vscode-editorWidget-border, rgba(128,128,128,.3)); border-radius: 4px; overflow: hidden; min-width: 120px; }
  .bar > div { height: 100%; background: var(--vscode-progressBar-background); }
  .bar.warn > div { background: var(--vscode-editorWarning-foreground); }
  .bar.full > div { background: var(--vscode-editorError-foreground); }
  .space { display: grid; grid-template-columns: minmax(160px, 360px) auto; gap: 12px; align-items: center; }
  table.limits { border-collapse: collapse; }
  table.limits td { padding: 3px 14px 3px 0; }
  td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
  td.barcell { width: 220px; }
  .chips { display: flex; flex-wrap: wrap; gap: 4px; }
  .chips span { background: var(--vscode-badge-background); color: var(--vscode-badge-foreground); border-radius: 10px; padding: 1px 8px; font-size: 0.92em; }
  .chips span.chip { cursor: pointer; } .chips span.chip b { font-weight: 600; opacity: .8; margin-left: 2px; }
  .chips span.chip.on { outline: 1px solid var(--vscode-focusBorder); }
  .small { font-size: 0.9em; }
  ul.labelcheck { padding-left: 18px; margin: 8px 0; } ul.labelcheck li { margin: 3px 0; }
  code { font-family: var(--vscode-editor-font-family); }
  .filter { display: flex; gap: 10px; align-items: center; margin: 6px 0; }
  .filter input { width: 320px; background: var(--vscode-input-background); color: var(--vscode-input-foreground); border: 1px solid var(--vscode-input-border, transparent); padding: 3px 6px; font-family: inherit; font-size: inherit; }
  .tablewrap { overflow-x: auto; }
  table.objects { border-collapse: collapse; font-size: 0.92em; font-variant-numeric: tabular-nums; }
  table.objects th { text-align: left; font-weight: 600; padding: 4px 10px 4px 0; background: var(--vscode-editor-background); border-bottom: 1px solid var(--vscode-panel-border); white-space: nowrap; }
  table.objects td { padding: 2px 10px 2px 0; white-space: nowrap; }
  table.objects tr:hover td { background: var(--vscode-list-hoverBackground); }
  .tag { border: 1px solid var(--vscode-descriptionForeground); border-radius: 3px; padding: 0 5px; margin-left: 6px; font-size: 0.9em; }
  .warning, .error { border-left: 3px solid var(--vscode-editorWarning-foreground); background: var(--vscode-inputValidation-warningBackground); padding: 8px 12px; margin: 12px 0; }
  .error { border-left-color: var(--vscode-editorError-foreground); background: var(--vscode-inputValidation-errorBackground); }
  ul.projects { padding-left: 18px; } ul.projects li { margin: 4px 0; }
  a { color: var(--vscode-textLink-foreground); }
</style></head>
<body>
  <div class="toolbar">${buttons}</div>
  ${body}
  <script nonce="${nonce}">
    const vscode = acquireVsCodeApi();
    document.addEventListener("click", (e) => {
      const chip = e.target.closest("[data-filter]");
      if (chip) return setFilter(filterBox.value === chip.dataset.filter ? "" : chip.dataset.filter);
      const el = e.target.closest("[data-command]");
      if (!el) return;
      e.preventDefault();
      vscode.postMessage({ command: el.dataset.command, file: el.dataset.file });
    });
    // The map's object table: every word typed must appear in the row ("label:Teleporter" picks one label).
    const filterBox = document.getElementById("objfilter");
    const objectRows = [...document.querySelectorAll("table.objects tbody tr")];
    function setFilter(text) {
      if (!filterBox) return;
      filterBox.value = text;
      applyFilter();
    }
    function applyFilter() {
      const words = filterBox.value.toLowerCase().split(/\s+/).filter(Boolean);
      let shown = 0;
      for (const r of objectRows) {
        const ok = words.every((w) => (w.includes(":") ? r.dataset.key.includes(w + " ") : r.dataset.key.includes(w)));
        r.hidden = !ok;
        if (ok) shown++;
      }
      document.getElementById("objcount").textContent = words.length ? shown + " of " + objectRows.length + " objects" : objectRows.length + " objects";
      document.querySelectorAll("[data-filter]").forEach((c) => c.classList.toggle("on", c.dataset.filter.toLowerCase() === filterBox.value.toLowerCase()));
    }
    if (filterBox) {
      filterBox.addEventListener("input", applyFilter);
      applyFilter();
    }
  </script>
</body></html>`;
  }
}

module.exports = { OverviewPanel };
