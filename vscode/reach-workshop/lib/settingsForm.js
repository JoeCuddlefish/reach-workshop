// The settings form: a panel that shows a gametype's settings as a form, built from ReachVariantTool's own
// description of every setting (schemas/rvt-settings.json).
//
// Two modes:
//   file      edits a *.reach-settings.json in place, keeping its comments (applied when the project builds).
//             Settings the file doesn't have show the linked gametype's values; changing one adds it to the file.
//   gametype  edits a gametype directly: changes collect until Save, which backs the gametype up first.
"use strict";

const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const jsonc = require("./jsonc");
const projects = require("./project");
const rvtNames = require("./rvtNames");

let namesCache = null;
const names = () => namesCache || (namesCache = { values: rvtNames.VALUES, hints: rvtNames.HINTS, maps: rvtNames.MAPS, engine: rvtNames.engineOptions() });

let describeCache = null;
function describe(app) {
  if (!describeCache) describeCache = JSON.parse(fs.readFileSync(path.join(app.context.extensionPath, "schemas", "rvt-settings.json"), "utf8"));
  return describeCache;
}

const { merge, plan, isObj, clone, upgrade } = require("./settingsData");

function errorText(e) {
  return e && e.message ? e.message : String(e);
}

/** The error lines in an AI-tools error's details ({import: {errors}}, {errors}, …). */
function detailLines(details) {
  if (!details) return [];
  const out = [];
  const walk = (v) => {
    if (typeof v === "string") out.push(v);
    else if (Array.isArray(v)) v.forEach(walk);
    else if (isObj(v)) for (const k of ["errors", "import", "compile", "messages"]) if (v[k] !== undefined) walk(v[k]);
  };
  walk(details);
  return out.slice(0, 12);
}

const panels = new Map();

class SettingsPanel {
  /** opts: {file} for a settings file, or {variant} for a gametype (with {project} when a project builds it). */
  static show(app, opts) {
    const file = opts.file || opts.variant;
    const key = path.resolve(file).toLowerCase();
    const existing = panels.get(key);
    if (existing) {
      existing.panel.reveal();
      return existing;
    }
    const panel = vscode.window.createWebviewPanel("reachWorkshop.settings", `Settings: ${path.basename(file)}`, vscode.ViewColumn.Active, {
      enableScripts: true,
      localResourceRoots: [vscode.Uri.file(path.join(app.context.extensionPath, "media"))],
      retainContextWhenHidden: true,
    });
    panel.iconPath = vscode.Uri.file(path.join(app.context.extensionPath, "media", "reach.svg"));
    const p = new SettingsPanel(app, opts, panel, key);
    panels.set(key, p);
    return p;
  }

  /** The open panel for a file, if any (tests use it). */
  static find(file) {
    return panels.get(path.resolve(file).toLowerCase()) || null;
  }

  constructor(app, opts, panel, key) {
    this.app = app;
    this.panel = panel;
    this.key = key;
    this.mode = opts.file ? "file" : "gametype";
    this.file = opts.file || null;
    this.variant = opts.variant || null;
    this.project = opts.project || null;
    this.target = {};
    this.base = null;
    this.readOnly = false;
    this.applying = null;
    this.disposables = [];
    this.loaded = null;
    this.pageErrors = [];
    panel.webview.html = this.html();
    panel.webview.onDidReceiveMessage((m) => this.onMessage(m), null, this.disposables);
    panel.onDidDispose(() => this.dispose(), null, this.disposables);
    if (this.mode === "gametype") {
      // The AI tools, RVT or another window may change the gametype while the form is open.
      try {
        const watcher = fs.watch(path.dirname(this.variant), (_, name) => {
          if (name && name.toLowerCase() === path.basename(this.variant).toLowerCase()) this.changedOnDisk();
        });
        this.disposables.push({ dispose: () => watcher.close() });
      } catch {
        // Not watchable (a removed folder): Reload still works.
      }
    }
    if (this.mode === "file") {
      vscode.workspace.onDidChangeTextDocument(
        (e) => {
          if (!e.contentChanges.length || !projects.samePath(e.document.uri.fsPath, this.file)) return;
          if (this.applying !== null && e.document.getText() === this.applying) return;
          this.fromText(e.document.getText());
          this.post(this.view());
        },
        null,
        this.disposables
      );
    }
  }

  dispose() {
    panels.delete(this.key);
    for (const d of this.disposables) d.dispose();
  }

  post(msg) {
    return this.panel.webview.postMessage(msg);
  }

  fromText(text) {
    try {
      const v = text.trim() ? jsonc.parse(upgrade(text)) : {};
      if (!isObj(v)) throw new Error("The file must hold a JSON object.");
      this.target = v;
      this.parseError = null;
    } catch (e) {
      this.parseError = `${path.basename(this.file)} has a mistake, so the form can't change it until it's fixed in the text editor: ${errorText(e)}`;
    }
  }

  merged() {
    return this.base ? merge(this.base, this.target) : clone(this.target);
  }

  view() {
    const mergedData = this.merged();
    const title = (mergedData.metadata && mergedData.metadata.title) || path.basename(this.file || this.variant);
    return {
      type: "load",
      describe: describe(this.app),
      mode: this.mode,
      fileName: path.basename(this.file || this.variant),
      title,
      data: mergedData,
      target: this.target,
      hasBase: !!this.base,
      baseName: this.mode === "file" && this.project ? path.basename(this.project.variant) : null,
      project: !!this.project,
      projectInfo: this.projectInfo(),
      names: names(),
      icons: this.iconUris(),
      readOnly: this.readOnly,
      me: this.me || null,
      pending: this.mode === "gametype" && Object.keys(this.target).length > 0,
      error: this.parseError || this.baseError || null,
    };
  }

  /** RVT's gametype icon pictures, by icon number, as webview URIs. */
  iconUris() {
    if (!this._icons) {
      this._icons = {};
      for (let i = -1; i <= 30; i++) {
        this._icons[i] = String(this.panel.webview.asWebviewUri(vscode.Uri.file(path.join(this.app.context.extensionPath, "media", "gametype-icons", `${i}.png`))));
      }
    }
    return this._icons;
  }

  /** The project page: what the project builds from and into, and how it compiles. */
  projectInfo() {
    const p = this.project;
    if (!p) return null;
    const setting = this.app.inlineIfs({});
    return {
      name: p.name,
      file: p.file,
      script: p.script,
      variant: p.variant,
      output: p.output,
      settings: p.settings,
      inlineIfs: typeof p.inlineIfs === "boolean" ? p.inlineIfs : null,
      inlineDefault: typeof setting === "boolean" ? (setting ? "on" : "off") : "RVT's own setting",
    };
  }

  /** Changes one key of the project file (null removes it), keeping its layout. */
  async setProject(key, value) {
    if (!this.project) return;
    const text = fs.readFileSync(this.project.file, "utf8");
    const next = value === null ? jsonc.removeValue(text, [key]) : jsonc.setValue(text, [key], value);
    fs.writeFileSync(this.project.file, next, "utf8");
    this.app.invalidateProjects();
    this.project = projects.load(this.project.file);
    await this.post(this.view());
  }

  async exportSettings() {
    const name = (this.merged().metadata && this.merged().metadata.title) || path.basename(this.file || this.variant).replace(/\.[^.]+$/, "");
    const dest = await vscode.window.showSaveDialog({
      defaultUri: vscode.Uri.file(path.join(path.dirname(this.file || this.variant), `${projects.titleFileName(name).replace(/\.bin$/, "") || "settings"} settings.json`)),
      filters: { "Settings (JSON)": ["json"] },
      title: "Export these settings for ReachVariantTool (its Import Settings from JSON)",
    });
    if (!dest) return;
    const data = Object.assign({ format: "rvt-gametype-json", format_version: 2 }, this.merged());
    fs.writeFileSync(dest.fsPath, JSON.stringify(data, null, 2) + "\n", "utf8");
    await this.post({ type: "saved", message: `Exported to ${dest.fsPath}.` });
  }

  async load() {
    const client = this.app.client();
    this.baseError = null;
    if (this.me === undefined) {
      try {
        const me = await client.call("mcc_author", {});
        this.me = { xuid: me.xuid, gamertag: me.gamertag };
      } catch {
        this.me = null; // no Local Files folder: no Set to me
      }
    }
    if (this.mode === "file") {
      const doc = await vscode.workspace.openTextDocument(this.file);
      this.fromText(doc.getText());
      this.project = await this.app.projectForSettings(this.file);
      this.base = null;
      if (this.project && fs.existsSync(this.project.variant)) {
        try {
          this.base = await client.call("rvt_get_settings", { variant: this.project.variant });
        } catch (e) {
          this.baseError = `Couldn't read ${path.basename(this.project.variant)}, so settings that aren't in the file are left blank: ${errorText(e)}`;
        }
      }
    } else {
      // Unsaved changes stay (the page may restart); Save, Discard and Reload clear them first.
      this.parseError = null;
      this.base = await client.call("rvt_get_settings", { variant: this.variant });
      try {
        const s = await client.call("mcc_read_strings", { path: this.variant });
        this.readOnly = !!s.protected;
      } catch {
        this.readOnly = false;
      }
    }
    this.loaded = Date.now();
    await this.post(this.view());
  }

  async onMessage(m) {
    try {
      switch (m.type) {
        case "ready":
          await this.load();
          break;
        case "set":
          await this.set(m.path, m.value);
          break;
        case "save":
          await this.save();
          break;
        case "discard":
          this.target = {};
          await this.post(this.view());
          break;
        case "reload":
          if (this.mode === "gametype") this.target = {};
          await this.load();
          break;
        case "openText":
          await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(this.file), { viewColumn: vscode.ViewColumn.Beside });
          break;
        case "pageError":
          this.pageErrors.push(m.message);
          this.app.log.error(`Settings form: ${m.message}`);
          break;
        case "selfCheck":
          if (this.selfCheckDone) this.selfCheckDone(m);
          break;
        case "build":
        case "buildAndHotReload":
          if (this.project) await vscode.commands.executeCommand(`reachWorkshop.${m.type}`, { projectFile: this.project.file });
          break;
        case "setProject":
          await this.setProject(m.key, m.value);
          break;
        case "export":
          await this.exportSettings();
          break;
        case "setAuthor":
          await this.setAuthor(m.who);
          break;
        case "open":
          if (m.file) await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(m.file));
          break;
      }
    } catch (e) {
      await this.post({ type: "error", message: errorText(e), details: detailLines(e.details) });
    }
  }

  /** Sets one value, from the form. Returns what was written where (tests use it). */
  async set(segs, value) {
    // What to write depends on the gametype's values, so read them first.
    if (!this.loaded) await this.load();
    if (this.mode === "file") {
      const doc = await vscode.workspace.openTextDocument(this.file);
      this.fromText(doc.getText());
      if (this.parseError) throw new Error(this.parseError);
      const text = upgrade(doc.getText());
      const w = plan(this.target, this.merged(), segs, value);
      const next = jsonc.setValue(text, w.path, w.value);
      await this.replaceText(doc, next);
      this.fromText(next);
      await this.post({ type: "written", path: segs, target: this.target, saved: !doc.isDirty });
      return w;
    }
    if (this.readOnly) throw new Error(`${path.basename(this.variant)} is one of MCC's own gametypes, so it can't be changed. Make a copy first (New Gametype).`);
    const w = plan(this.target, this.merged(), segs, value);
    if (!w.path.length) this.target = clone(w.value);
    else jsonc.setIn(this.target, w.path, clone(w.value));
    await this.post({ type: "written", path: segs, target: this.target, pending: true });
    return w;
  }

  /** Created by or modified by (both, without `which`): the user, by Xbox ID and gamertag. */
  async setAuthor(which) {
    const me = await this.app.client().call("mcc_author", {});
    for (const who of which ? [which] : ["created_by", "modified_by"]) for (const [k, v] of Object.entries(me.metadata[who])) await this.set(["metadata", who, k], v);
    await this.post(this.view());
    const name = me.gamertag || me.xuid;
    await this.post({ type: "saved", message: this.mode === "file" ? `${name} is the author now. The next build puts it in the gametype.` : `${name} is the author now. Save to Gametype to keep it.` });
    return me;
  }

  /** Has the page render every section with every group open; resolves with {pages: {id: settings shown}, errors}. */
  selfCheck() {
    return new Promise((resolve) => {
      this.selfCheckDone = (m) => {
        this.selfCheckDone = null;
        resolve(m);
      };
      this.post({ type: "selfCheck" });
    });
  }

  async replaceText(doc, next) {
    const text = doc.getText();
    if (text === next) return;
    let a = 0;
    while (a < text.length && a < next.length && text[a] === next[a]) a++;
    let b = 0;
    while (b < text.length - a && b < next.length - a && text[text.length - 1 - b] === next[next.length - 1 - b]) b++;
    const wasDirty = doc.isDirty;
    const edit = new vscode.WorkspaceEdit();
    edit.replace(doc.uri, new vscode.Range(doc.positionAt(a), doc.positionAt(text.length - b)), next.slice(a, next.length - b));
    this.applying = next;
    try {
      if (!(await vscode.workspace.applyEdit(edit))) throw new Error(`Couldn't change ${path.basename(this.file)}.`);
      // Like VS Code's own settings editor, save as you go, unless the file already had unsaved changes.
      if (!wasDirty) await doc.save();
    } finally {
      this.applying = null;
    }
  }

  changedOnDisk() {
    if (this.saving || Date.now() < (this.quietUntil || 0)) return;
    clearTimeout(this.diskTimer);
    this.diskTimer = setTimeout(async () => {
      const name = path.basename(this.variant);
      if (Object.keys(this.target).length) {
        await this.post({ type: "saved", message: `${name} was changed by something else (the AI tools, or another program). Reload to see the change; that drops your unsaved changes here.` });
        return;
      }
      try {
        await this.load();
        await this.post({ type: "saved", message: `Reloaded: ${name} was changed by something else (the AI tools, or another program).` });
      } catch {
        // Mid-write: the next change event reloads it.
      }
    }, 400);
  }

  async save() {
    if (this.mode !== "gametype" || !Object.keys(this.target).length) return;
    const client = this.app.client();
    let r;
    try {
      this.saving = true;
      r = await client.call("rvt_set_settings", { variant: this.variant, settings: this.target });
    } catch (e) {
      await this.post({ type: "error", message: `Nothing was saved. ${errorText(e)}`, details: detailLines(e.details) });
      return;
    } finally {
      // Our own save isn't a change "by something else".
      this.saving = false;
      this.quietUntil = Date.now() + 1500;
    }
    this.target = {};
    await this.load();
    const backup = r && r.backup ? ` The old file was backed up (${path.basename(r.backup)}).` : "";
    await this.post({ type: "saved", message: `Saved to ${path.basename(this.variant)}.${backup}` });
    vscode.commands.executeCommand("reachWorkshop.refresh");
    return r;
  }

  html() {
    const nonce = crypto.randomBytes(16).toString("base64");
    const media = (f) => this.panel.webview.asWebviewUri(vscode.Uri.file(path.join(this.app.context.extensionPath, "media", f)));
    const csp = `default-src 'none'; style-src ${this.panel.webview.cspSource}; img-src ${this.panel.webview.cspSource}; script-src 'nonce-${nonce}';`;
    return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="${media("settings-form.css")}">
</head><body>
<div id="app"><p class="muted loading">Reading settings…</p></div>
<script nonce="${nonce}" src="${media("settings-form.js")}"></script>
</body></html>`;
  }
}

module.exports = { SettingsPanel };
