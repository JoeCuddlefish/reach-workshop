// The Playlists view (MCC's Custom Games Browser playlist, and your own), its commands, and the playlist editor.
// Everything here reads and writes files: MCC's PlaylistVariants.json through the AI tools, and your
// *.reach-playlist.json files in the workspace.
"use strict";

const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const playlist = require("./playlist");
const { MAPS } = require("./rvtNames");
const { excludeGlob } = require("./trees");

class Item extends vscode.TreeItem {
  constructor(label, collapsible, extra) {
    super(label, collapsible);
    Object.assign(this, extra || {});
  }
}

/** Every gametype and map a playlist can use (Built-in and Saved), by ref. */
async function catalog(app) {
  const out = { gametype: [], map: [], folders: {}, byRef: new Map() };
  for (const kind of ["gametype", "map"]) {
    for (const location of ["built_in", "saved"]) {
      let res;
      try {
        res = await app.filesViews[kind].listing(location);
      } catch {
        continue; // that folder isn't on this PC
      }
      if (!res || !res.folder) continue;
      out.folders[path.resolve(res.folder).toLowerCase()] = location;
      for (const f of res.files) {
        const item = { ref: playlist.ref(location, f.file_name), kind, location, title: f.title || f.file_name, fileName: f.file_name, path: f.path, mapId: f.base_map_id || null };
        out[kind].push(item);
        out.byRef.set(item.ref.toLowerCase(), item);
      }
    }
  }
  const byTitle = (a, b) => a.title.localeCompare(b.title, undefined, { sensitivity: "base", numeric: true });
  out.gametype.sort(byTitle);
  out.map.sort(byTitle);
  return out;
}

const lookup = (cat, ref) => cat.byRef.get(String(ref || "").toLowerCase()) || null;

/**
 * MCC's current playlist in our own format. A file Reach Workshop renamed points at its new name (each one is
 * added to `notes`); a file that's gone keeps a placeholder, which the editor flags.
 */
function fromMcc(current, cat, notes = []) {
  const refOf = (r, kind) => {
    if (!r.missing) return playlist.ref(r.location, r.file_name);
    if (r.renamed_to) {
      const location = cat && cat.folders[path.dirname(path.resolve(r.renamed_to)).toLowerCase()];
      if (location) {
        notes.push(`${path.basename(r.renamed_to)} was renamed after it went into the playlist, so MCC lost it; it's back in, under its new name.`);
        return playlist.ref(location, path.basename(r.renamed_to));
      }
    }
    return `${playlist.MISSING} ${kind}`;
  };
  return {
    name: "MCC's current playlist",
    entries: (current.entries || []).map((e) => ({
      name: e.name,
      gametype: refOf(e.gametype, "gametype"),
      maps: e.maps.map((m) => ({ map: refOf(m, "map"), count: m.count })),
    })),
  };
}

async function workspacePlaylists() {
  const uris = await vscode.workspace.findFiles(`**/*${playlist.SUFFIX}`, excludeGlob(), 500);
  return uris.map((u) => u.fsPath).sort((a, b) => path.basename(a).localeCompare(path.basename(b), undefined, { sensitivity: "base", numeric: true }));
}

class PlaylistsProvider {
  constructor(app) {
    this.app = app;
    this._emitter = new vscode.EventEmitter();
    this.onDidChangeTreeData = this._emitter.event;
  }
  refresh() {
    this._emitter.fire(undefined);
  }

  /** Follows MCC's playlist and the one waiting for MCC to close: MCC, an AI app or the background process may change them. */
  follow(current) {
    const files = [current.file, current.waiting_file].filter(Boolean);
    if (this.followed && this.followed.join() === files.join()) return;
    this.unfollow();
    this.followed = files;
    this._changed = () => {
      clearTimeout(this._t);
      this._t = setTimeout(() => this.changed().catch((e) => this.app.log.warn(`Playlists: ${e.message}`)), 300);
    };
    for (const f of files) fs.watchFile(f, { interval: 1500, persistent: false }, this._changed);
  }
  unfollow() {
    clearTimeout(this._t);
    for (const f of this.followed || []) fs.unwatchFile(f, this._changed);
    this.followed = null;
  }
  async changed() {
    const before = this.current;
    const now = await this.app.client().call("mcc_read_playlist", {});
    this.current = now;
    this.refresh();
    const ed = editors.get("mcc");
    if (ed && ed.loaded && !ed.dirty) await ed.load();
    const ids = (p) => JSON.stringify(p.entries.map((e) => [e.name, e.gametype.id, e.maps.map((m) => [m.id, m.count])]));
    if (before && before.waiting && !now.waiting && ids(before.waiting) === ids(now)) {
      vscode.window.showInformationMessage("MCC closed, and its new playlist is in place. You can open MCC again.");
    }
  }

  getTreeItem(item) {
    return item;
  }

  async getChildren(item) {
    try {
      if (!item) return this.roots();
      if (item.group === "mine") return this.mine();
      if (item.entries) return item.entries.map((e, i) => this.entryItem(e, i, item.cat));
      if (item.entry) return this.entryChildren(item.entry, item.cat);
      return [];
    } catch (e) {
      const bad = new Item(e.message || String(e), vscode.TreeItemCollapsibleState.None);
      bad.iconPath = new vscode.ThemeIcon("error");
      return [bad];
    }
  }

  async roots() {
    const [current, cat] = await Promise.all([this.app.client().call("mcc_read_playlist", {}), catalog(this.app)]);
    this.current = current;
    this.follow(current);
    const now = new Item("In MCC now", vscode.TreeItemCollapsibleState.Expanded, { entries: [], cat, mcc: true });
    now.iconPath = new vscode.ThemeIcon("broadcast");
    now.command = { command: "reachWorkshop.editPlaylist", title: "Edit Playlist", arguments: [{ mcc: true }] };
    if (!current.exists) {
      now.description = "no playlist yet";
      now.collapsibleState = vscode.TreeItemCollapsibleState.None;
      now.contextValue = "reach.playlistCurrent";
      now.tooltip = "MCC hasn't saved a Custom Games Browser playlist yet. Click to make one.";
    } else {
      now.entries = current.entries.map((e) => ({
        name: e.name,
        gametype: e.gametype,
        maps: e.maps,
        mcc: true,
      }));
      const renamed = current.entries.flatMap((e) => [e.gametype, ...e.maps]).filter((r) => r.renamed_to).length;
      now.description = `${current.entries.length} entr${current.entries.length === 1 ? "y" : "ies"}${current.missing ? ` · ${current.missing} missing` : ""}`;
      now.contextValue = renamed ? "reach.playlistCurrent.fixable" : "reach.playlistCurrent";
      now.tooltip = `${current.file}\nThe playlist MCC's Custom Games Browser uses, as MCC saved it. Click to edit it.${renamed ? "\nSome of its files were renamed: Fix Renamed Files points it at their new names." : ""}`;
    }
    const mine = new Item("My Playlists", vscode.TreeItemCollapsibleState.Expanded, { group: "mine", cat });
    mine.iconPath = new vscode.ThemeIcon("list-unordered");
    mine.contextValue = "reach.playlistGroup";
    if (!current.waiting) return [now, mine];
    const w = current.waiting;
    const next = new Item("Waiting for MCC to close", vscode.TreeItemCollapsibleState.Expanded, { cat, entries: w.entries.map((e) => ({ name: e.name, gametype: e.gametype, maps: e.maps, mcc: true })) });
    next.iconPath = new vscode.ThemeIcon("clock");
    next.description = `${w.entries.length} entr${w.entries.length === 1 ? "y" : "ies"}`;
    next.contextValue = "reach.playlistWaiting";
    next.tooltip = WAITING;
    return [now, next, mine];
  }

  async mine() {
    const cat = await catalog(this.app);
    const files = await workspacePlaylists();
    if (!files.length) {
      const none = new Item("No playlists yet: + makes one", vscode.TreeItemCollapsibleState.None);
      none.command = { command: "reachWorkshop.newPlaylist", title: "New Playlist" };
      return [none];
    }
    return files.map((file) => {
      let data;
      try {
        data = playlist.load(file);
      } catch (e) {
        const bad = new Item(path.basename(file), vscode.TreeItemCollapsibleState.None, { playlistFile: file });
        bad.iconPath = new vscode.ThemeIcon("error");
        bad.description = e.message;
        bad.command = { command: "vscode.open", title: "Open", arguments: [vscode.Uri.file(file)] };
        return bad;
      }
      const it = new Item(data.name, vscode.TreeItemCollapsibleState.Collapsed, {
        playlistFile: file,
        cat,
        entries: data.entries.map((e) => ({
          name: e.name,
          gametype: this.refInfo(cat, e.gametype),
          maps: e.maps.map((m) => Object.assign(this.refInfo(cat, m.map), { count: m.count })),
        })),
      });
      const bad = playlist.problems(data, (r) => !!lookup(cat, r)).length;
      it.description = `${data.entries.length} entr${data.entries.length === 1 ? "y" : "ies"}${bad ? " · needs fixing" : ""}`;
      it.iconPath = new vscode.ThemeIcon(bad ? "warning" : "list-ordered");
      it.tooltip = `${file}\nClick to edit. Make Current sends it to MCC.`;
      it.contextValue = "reach.playlistFile";
      it.command = { command: "reachWorkshop.editPlaylist", title: "Edit Playlist", arguments: [{ playlistFile: file }] };
      return it;
    });
  }

  /** A ref from one of your playlists, shaped like mcc_read_playlist's file entries. */
  refInfo(cat, ref) {
    const f = lookup(cat, ref);
    if (!f) return { missing: true, ref };
    return { path: f.path, title: f.title, location: f.location, file_name: f.fileName };
  }

  entryItem(e, i, cat) {
    const it = new Item(e.name || `Entry ${i + 1}`, vscode.TreeItemCollapsibleState.Collapsed, { entry: e, cat });
    it.description = e.gametype.missing ? "gametype missing" : e.gametype.title;
    it.iconPath = new vscode.ThemeIcon(e.gametype.missing || e.maps.some((m) => m.missing) ? "warning" : "game");
    return it;
  }

  entryChildren(e, cat) {
    const where = (r) => playlist.LOCATION_LABELS[r.location] || "";
    const row = (r, kind, count) => {
      const label = r.missing ? (r.ref || r.id || "missing") : r.title;
      const it = new Item(`${kind === "gametype" ? "Gametype" : "Map"}: ${label}${count > 1 ? ` ×${count}` : ""}`, vscode.TreeItemCollapsibleState.None);
      if (r.missing) {
        it.iconPath = new vscode.ThemeIcon("warning");
        it.description = r.renamed_to ? `renamed to ${path.basename(r.renamed_to)}` : "not found";
        it.tooltip = r.renamed_to
          ? `This file was renamed to ${r.renamed_to}. Fix Renamed Files (on "In MCC now") points the playlist at it.`
          : "No gametype or map in Built-in or Saved has this name any more (renamed or deleted?).";
      } else {
        it.iconPath = new vscode.ThemeIcon(kind === "gametype" ? "file-binary" : "globe");
        it.description = where(r);
        it.tooltip = r.path;
        it.command = { command: "reachWorkshop.openOverview", title: "Open Overview", arguments: [{ info: { path: r.path }, kind }] };
      }
      return it;
    };
    return [row(e.gametype, "gametype"), ...e.maps.map((m) => row(m, "map", m.count))];
  }
}

const WAITING = "MCC is open, and would save its own playlist over this one. Close MCC completely, wait about 5 seconds, then open it again: the playlist goes in while it's closed.";

// --- the editor --------------------------------------------------------------------------------

const editors = new Map();

// A playlist file saves as you go. MCC's own playlist (file null) keeps changes until Save to MCC, since each
// save rewrites MCC's file and backs up the old one.
class PlaylistEditor {
  static show(app, file, unsaved) {
    const key = file ? path.resolve(file).toLowerCase() : "mcc";
    const existing = editors.get(key);
    if (existing) {
      existing.panel.reveal();
      return existing;
    }
    const title = file ? `Playlist: ${path.basename(file, playlist.SUFFIX)}` : "Playlist: In MCC now";
    const panel = vscode.window.createWebviewPanel("reachWorkshop.playlist", title, vscode.ViewColumn.Active, {
      enableScripts: true,
      retainContextWhenHidden: true,
      localResourceRoots: [vscode.Uri.file(path.join(app.context.extensionPath, "media"))],
    });
    const ed = new PlaylistEditor(app, file, panel, unsaved);
    editors.set(key, ed);
    return ed;
  }

  constructor(app, file, panel, unsaved) {
    this.app = app;
    this.file = file;
    this.panel = panel;
    this.writing = 0;
    this.loaded = false;
    this.dirty = false;
    this.unsaved = unsaved || null; // MCC's playlist reopened with changes that weren't saved
    this.perms = new Map(); // gametype path → its map permissions (as RVT saves them), or null if unreadable
    panel.webview.html = this.html();
    panel.webview.onDidReceiveMessage((m) => this.onMessage(m).catch((e) => this.post({ type: "error", message: e.message })));
    panel.onDidDispose(() => {
      editors.delete(file ? path.resolve(file).toLowerCase() : "mcc");
      if (this.watcher) this.watcher.close();
      if (!file && this.dirty) {
        const data = this.data;
        vscode.window.showWarningMessage("Your changes to MCC's playlist weren't saved.", "Reopen").then((c) => {
          if (c) PlaylistEditor.show(app, null, data);
        });
      }
    });
    if (!file) return;
    try {
      this.watcher = fs.watch(file, () => {
        if (Date.now() < this.writing) return;
        clearTimeout(this._t);
        this._t = setTimeout(() => this.load().catch(() => {}), 200);
      });
    } catch {
      /* no watching; Reload still works */
    }
  }

  post(m) {
    return this.panel.webview.postMessage(m);
  }

  async load() {
    this.cat = await catalog(this.app);
    let data;
    let error = null;
    const notes = [];
    if (this.file) {
      try {
        data = playlist.load(this.file);
      } catch (e) {
        data = playlist.blank();
        error = e.message;
      }
    } else if (this.unsaved) {
      data = this.unsaved;
      this.unsaved = null;
      this.dirty = true;
    } else {
      this.current = await this.app.client().call("mcc_read_playlist", {});
      data = fromMcc(this.current.waiting || this.current, this.cat, notes);
      this.dirty = notes.length > 0; // renamed files were put back in: saving keeps that
      if (this.current.waiting) notes.push(`This is the playlist that's waiting. ${WAITING}`);
      else if (!this.current.exists) notes.push("MCC hasn't saved a playlist yet. Add entries and Save to MCC to make one.");
    }
    this.data = data;
    const pick = (x) => ({ ref: x.ref, title: x.title, fileName: x.fileName, location: x.location, mapId: x.mapId });
    await this.post({
      type: "load",
      data,
      error,
      perms: await this.permsFor(data),
      mapNames: Object.fromEntries(MAPS),
      mcc: !this.file,
      dirty: this.dirty,
      notes,
      fileName: this.file ? path.basename(this.file) : (this.current && this.current.file) || "",
      catalog: { gametype: this.cat.gametype.map(pick), map: this.cat.map.map(pick) },
      problems: playlist.problems(data, (r) => !!lookup(this.cat, r)),
    });
    this.loaded = true;
  }

  /**
   * The map permissions of every gametype in `data` that the page doesn't have yet, by ref:
   * {only: true if only the listed maps are allowed (else they're the ones never allowed), ids}, or null if unreadable.
   */
  async permsFor(data, known = {}) {
    const out = {};
    const refs = [...new Set((data.entries || []).map((e) => e.gametype).filter((r) => r && !(r in known)))];
    await Promise.all(
      refs.map(async (ref) => {
        const f = lookup(this.cat, ref);
        if (!f) return;
        let stamp = "";
        try {
          stamp = String(fs.statSync(f.path).mtimeMs);
        } catch {
          return;
        }
        const key = `${f.path.toLowerCase()}|${stamp}`;
        if (!this.perms.has(key)) {
          let p = null;
          try {
            const s = await this.app.client().call("rvt_get_settings", { variant: f.path, sections: ["script.map_permissions"] });
            const mp = s.script.map_permissions;
            p = { only: mp.type === "only_these_maps" || mp.type === 0, ids: mp.map_ids || [] };
          } catch {
            /* a gametype RVT can't read: no filtering */
          }
          this.perms.set(key, p);
        }
        out[ref] = this.perms.get(key);
      }),
    );
    return out;
  }

  async set(data, known) {
    this.data = data;
    const perms = await this.permsFor(data, known || {});
    if (Object.keys(perms).length) await this.post({ type: "perms", perms });
    if (!this.file) {
      this.dirty = true;
      await this.post({ type: "written", dirty: true, problems: playlist.problems(data, (r) => !!lookup(this.cat, r)) });
      return;
    }
    this.writing = Date.now() + 1000;
    playlist.save(this.file, data);
    this.app.playlistsView.refresh();
    await this.post({ type: "written", problems: playlist.problems(data, (r) => !!lookup(this.cat, r)) });
  }

  async onMessage(m) {
    switch (m.type) {
      case "ready":
      case "reload":
        await this.load();
        break;
      case "set":
        await this.set(m.data, m.known);
        break;
      case "send":
        if (this.file) {
          await vscode.commands.executeCommand("reachWorkshop.sendPlaylist", { playlistFile: this.file });
        } else if (await vscode.commands.executeCommand("reachWorkshop.sendPlaylist", { data: this.data })) {
          this.dirty = false;
          await this.load();
        }
        break;
      case "saveAs":
        await vscode.commands.executeCommand("reachWorkshop.newPlaylist", { data: this.data });
        break;
      case "openText": {
        const file = this.file || (this.current && this.current.file);
        if (file && fs.existsSync(file)) await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(file));
        break;
      }
    }
  }

  html() {
    const nonce = crypto.randomBytes(16).toString("base64");
    const media = (f) => this.panel.webview.asWebviewUri(vscode.Uri.file(path.join(this.app.context.extensionPath, "media", f)));
    const csp = `default-src 'none'; style-src ${this.panel.webview.cspSource}; script-src 'nonce-${nonce}';`;
    return `<!DOCTYPE html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="stylesheet" href="${media("playlist-editor.css")}">
</head><body><div id="app"><p class="muted">Loading…</p></div>
<script nonce="${nonce}" src="${media("playlist-editor.js")}"></script>
</body></html>`;
  }
}

// --- commands -------------------------------------------------------------------------------------

function register(app, context, cmd, withProgress) {
  const view = new PlaylistsProvider(app);
  app.playlistsView = view;
  context.subscriptions.push(vscode.window.registerTreeDataProvider("reachWorkshop.playlists", view), { dispose: () => view.unfollow() });
  const watcher = vscode.workspace.createFileSystemWatcher(`**/*${playlist.SUFFIX}`);
  context.subscriptions.push(watcher, watcher.onDidCreate(() => view.refresh()), watcher.onDidDelete(() => view.refresh()), watcher.onDidChange(() => view.refresh()));

  const fileOf = (target) => (target && target.playlistFile) || (target instanceof vscode.Uri ? target.fsPath : typeof target === "string" ? target : null);

  cmd("reachWorkshop.newPlaylist", async (target) => {
    const folder = vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0];
    if (!folder) {
      vscode.window.showWarningMessage("Open a folder first: your playlists are saved in it.");
      return;
    }
    const fromCurrent = !!(target && target.fromCurrent);
    const copy = target && target.data;
    const name = await vscode.window.showInputBox({
      title: fromCurrent || copy ? "Save MCC's current playlist as" : "New playlist",
      value: fromCurrent || copy ? "My playlist" : "",
      prompt: "A name for the playlist.",
      validateInput: (v) => {
        if (!v.trim()) return "Give it a name.";
        const file = path.join(folder.uri.fsPath, `${safeName(v)}${playlist.SUFFIX}`);
        return fs.existsSync(file) ? `${path.basename(file)} already exists.` : null;
      },
    });
    if (!name) return;
    let data = playlist.blank(name.trim());
    if (copy) data = Object.assign(JSON.parse(JSON.stringify(copy)), { name: name.trim() });
    else if (fromCurrent) data = Object.assign(fromMcc(await app.client().call("mcc_read_playlist", {}), await catalog(app)), { name: name.trim() });
    const file = path.join(folder.uri.fsPath, `${safeName(name)}${playlist.SUFFIX}`);
    playlist.save(file, data);
    view.refresh();
    return PlaylistEditor.show(app, file);
  });

  cmd("reachWorkshop.saveCurrentPlaylist", () => vscode.commands.executeCommand("reachWorkshop.newPlaylist", { fromCurrent: true }));

  cmd("reachWorkshop.editPlaylist", async (target) => {
    if (target && (target.mcc || (target.contextValue || "").startsWith("reach.playlistCurrent"))) return PlaylistEditor.show(app, null);
    const file = fileOf(target);
    if (file) return PlaylistEditor.show(app, file);
  });

  // Sends a playlist file, or a playlist given as `data` (the In MCC now editor's), to MCC.
  cmd("reachWorkshop.sendPlaylist", async (target) => {
    const file = fileOf(target);
    const data = target && target.data ? target.data : file ? playlist.load(file) : null;
    if (!data) return;
    const cat = await catalog(app);
    const bad = playlist.problems(data, (r) => !!lookup(cat, r));
    if (bad.length) {
      vscode.window.showErrorMessage(`${file ? data.name : "The playlist"} can't go to MCC yet: ${bad.map((b) => b.message).join(" ")}`);
      return;
    }
    const entries = data.entries.map((e) => ({
      name: e.name || playlist.shortName(lookup(cat, e.gametype).title),
      gametype: lookup(cat, e.gametype).path,
      maps: e.maps.map((m) => ({ path: lookup(cat, m.map).path, count: m.count })),
    }));
    const r = await withProgress("Sending the playlist to MCC…", () => app.client().call("mcc_set_playlist", { entries }));
    view.refresh();
    app.refreshTrees();
    if (r.waiting) sayWaiting(file ? data.name : "The playlist");
    else {
      const what = file ? `MCC's playlist is now ${data.name}` : "Saved MCC's playlist";
      vscode.window.showInformationMessage(`${what} (${r.entries} entr${r.entries === 1 ? "y" : "ies"}). The old one was backed up.`);
    }
    return r;
  });

  const sayWaiting = (what) =>
    vscode.window.showInformationMessage(`${what} is waiting for MCC to close. Close MCC completely, wait about 5 seconds, then open it again.`, "Cancel").then((c) => {
      if (c) vscode.commands.executeCommand("reachWorkshop.cancelWaitingPlaylist");
    });

  cmd("reachWorkshop.cancelWaitingPlaylist", async () => {
    const r = await app.client().call("mcc_set_playlist", { cancel_waiting: true });
    if (view.current) delete view.current.waiting;
    view.refresh();
    const ed = editors.get("mcc");
    if (ed && !ed.dirty) await ed.load();
    if (!r.cancelled) vscode.window.showInformationMessage("No playlist was waiting: it may be in place already.");
    return r;
  });

  cmd("reachWorkshop.fixPlaylist", async () => {
    const r = await withProgress("Fixing MCC's playlist…", () => app.client().call("mcc_fix_playlist", {}));
    view.refresh();
    app.refreshTrees();
    const ed = editors.get("mcc");
    if (ed && !ed.dirty) await ed.load();
    if (!r.fixed.length) vscode.window.showInformationMessage("Nothing to fix: no file in MCC's playlist was renamed by Reach Workshop.");
    else if (r.waiting) sayWaiting("The fixed playlist");
    else vscode.window.showInformationMessage(`MCC's playlist points at the new names again: ${r.fixed.map((f) => path.basename(f.now)).join(", ")}. The old playlist was backed up.`);
    return r;
  });

  cmd("reachWorkshop.openPlaylistText", async (target) => {
    if (target && target.contextValue && target.contextValue.startsWith("reach.playlistCurrent")) {
      const current = view.current || (await app.client().call("mcc_read_playlist", {}));
      if (current.file && fs.existsSync(current.file)) await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(current.file));
      return;
    }
    const file = fileOf(target);
    if (file) await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(file));
  });

  return view;
}

/** Points your playlists at renamed files (after Alphabetize or a rename). */
async function followRenames(app, renames) {
  if (!renames || !renames.length) return 0;
  const cat = await catalog(app);
  let changed = 0;
  for (const file of await workspacePlaylists()) {
    try {
      if (playlist.retarget(file, renames, cat.folders)) changed++;
    } catch (e) {
      app.log.warn(`Playlists: couldn't update ${file}: ${e.message}`);
    }
  }
  if (app.playlistsView) app.playlistsView.refresh();
  return changed;
}

function safeName(name) {
  return name.trim().replace(/[<>:"/\\|?*\x00-\x1f]/g, "").replace(/\.+$/, "") || "playlist";
}

module.exports = { register, followRenames, PlaylistEditor, catalog, fromMcc };
