// The sidebar views: Projects, Gametypes, Maps and Backups.
"use strict";
const vscode = require("vscode");
const path = require("path");
const fs = require("fs");
const projects = require("./project");
const { MISSING } = require("./toolsFolder");
const folderTree = require("./folderTree");

const LOCATIONS = [
  { id: "saved", label: "Saved (My Files)", icon: "folder-library", tip: "Your MCC Local Files. Only these can be uploaded to File Share." },
  { id: "recents", label: "Recents", icon: "history", tip: "MCC's temporary copies of maps and gametypes from other players' games, newest first. MCC can clear these." },
  { id: "built_in", label: "Built-in", icon: "lock", tip: "MCC's install folder. Stock files are protected; files you add here show up in-game without restarting MCC." },
];

/** Every group in the Gametypes and Maps views, for showing or hiding whole folders. */
const FOLDERS = [{ id: "workspace", label: "This Workspace", icon: "root-folder" }, ...LOCATIONS];

const DEFAULT_EXCLUDES = ["build", "CMakeFiles", "node_modules", ".git", ".vs", "dist", "backups"];

/** The glob of folders to leave out of This Workspace (reachWorkshop.excludeFolders). */
function excludeGlob() {
  const names = vscode.workspace.getConfiguration("reachWorkshop").get("excludeFolders") || DEFAULT_EXCLUDES;
  const parts = names.filter((n) => typeof n === "string" && n.trim()).map((n) => `**/${n.trim().replace(/[\\/]+$/, "")}/**`);
  return parts.length ? `{${parts.join(",")}}` : null;
}

const { collator, byTitle, byNewest, matches, visibleFiles } = require("./listing");

class Item extends vscode.TreeItem {
  constructor(label, collapsible, extra) {
    super(label, collapsible);
    Object.assign(this, extra || {});
  }
}

/** A tree item for a gametype or map file, from an mcc_list_files entry. */
function fileItem(kind, location, info) {
  const title = info.title || "";
  const label = title || info.file_name;
  const item = new Item(label, vscode.TreeItemCollapsibleState.None, { info, kind, location });
  item.description = location === "recents" ? info.modified : title && title !== info.file_name ? info.file_name : undefined;
  item.resourceUri = vscode.Uri.file(info.path);
  let ctx = `reach.${kind}.${location}`;
  const tip = new vscode.MarkdownString("", true);
  tip.appendMarkdown("**");
  tip.appendText(title || info.file_name);
  tip.appendMarkdown("**\n\n");
  if (info.description) {
    tip.appendText(info.description);
    tip.appendMarkdown("\n\n");
  }
  tip.appendText(info.path);
  if (info.modified) tip.appendText(`\nSaved ${info.modified}`);
  if (info.protected) {
    ctx += ".protected";
    tip.appendMarkdown("\n\n$(lock) Protected built-in file: it can be viewed and copied, not changed.");
  }
  if (info.damage && info.damage.length) {
    ctx += ".damaged";
    item.iconPath = new vscode.ThemeIcon("warning", new vscode.ThemeColor("problemsWarningIcon.foreground"));
    tip.appendMarkdown("\n\n$(warning) Damaged: ");
    tip.appendText(info.damage.join("; "));
  } else if (info.error) {
    item.iconPath = new vscode.ThemeIcon("error");
    tip.appendMarkdown("\n\n$(error) Can't be read: ");
    tip.appendText(info.error);
  } else {
    item.iconPath = new vscode.ThemeIcon(kind === "map" ? "globe" : "game");
  }
  item.tooltip = tip;
  item.contextValue = ctx;
  item.command = { command: "reachWorkshop.openOverview", title: "Open Overview", arguments: [item] };
  return item;
}

class BaseProvider {
  constructor(app) {
    this.app = app;
    this._emitter = new vscode.EventEmitter();
    this.onDidChangeTreeData = this._emitter.event;
  }
  refresh() {
    this._emitter.fire(undefined);
  }
  getTreeItem(item) {
    return item;
  }
  errorItem(e) {
    const item = new Item(e.message || String(e), vscode.TreeItemCollapsibleState.None);
    item.iconPath = new vscode.ThemeIcon("error");
    item.tooltip = e.message || String(e);
    if (e.code === MISSING || /server/i.test(item.label)) item.command = { command: "reachWorkshop.locateTools", title: "Locate" };
    return item;
  }
}

class ProjectsProvider extends BaseProvider {
  constructor(app) {
    super(app);
    this.filter = "";
    this.last = null; // the last lists read from disk, so typing a filter doesn't read them again
    this.useLast = false;
  }

  /** Shows only projects and scripts whose name or folder contains every word of the text. */
  setFilter(text) {
    this.filter = String(text || "").trim();
    this.useLast = !!this.last;
    this._emitter.fire(undefined);
  }

  refresh() {
    this.useLast = false;
    super.refresh();
  }

  /** Folders moved to the Hidden folders group, and which rows were opened or closed, are remembered. */
  hiddenFolders() {
    return this.app.context.globalState.get("reachWorkshop.hiddenProjectFolders", []);
  }

  async setFolderHidden(dir, hide) {
    const rest = this.hiddenFolders().filter((f) => !projects.samePath(f, dir));
    await this.app.context.globalState.update("reachWorkshop.hiddenProjectFolders", hide ? [...rest, dir] : rest);
    this.useLast = !!this.last;
    this._emitter.fire(undefined);
  }

  rememberOpen(item, open) {
    if (this.filter || !item.openKey) return;
    const state = this.app.context.workspaceState;
    state.update("reachWorkshop.openRows", { ...state.get("reachWorkshop.openRows", {}), [item.openKey]: open });
  }

  /** A row that opens. Every filter text gets its own id, so matches show opened without changing what's remembered. */
  openable(label, openKey, openAtFirst, extra) {
    const saved = this.app.context.workspaceState.get("reachWorkshop.openRows", {})[openKey];
    const open = this.filter ? openAtFirst : saved === undefined ? openAtFirst : saved;
    const item = new Item(label, open ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.Collapsed, { openKey, ...extra });
    item.id = `${openKey}|${this.filter}`;
    return item;
  }

  async lists() {
    if (this.useLast) return this.last;
    const found = await this.app.findProjects();
    const scripts = await this.unlinkedScripts(found.filter((p) => p.project).map((p) => p.project.script));
    this.last = { found, scripts };
    return this.last;
  }

  /** "next to the project", "Built-in", "Saved (My Files)", or the folder's name. */
  whereLabel(file, dir) {
    const folder = path.dirname(file);
    if (projects.samePath(folder, dir)) return path.basename(file);
    const low = folder.replace(/\\/g, "/").toLowerCase();
    let where = path.basename(folder);
    if (/\/mcc\/localfiles\/[^/]+\/haloreach\/game_variants$/.test(low)) where = "Saved (My Files)";
    else if (/\/haloreach\/game_variants$/.test(low) && !/\/localfiles\//.test(low) && !/\/temporary\//.test(low)) where = "Built-in";
    else if (/\/mcc\/temporary\//.test(low)) where = "Recents";
    return `${path.basename(file)} · ${where}`;
  }

  async getChildren(item) {
    if (item) {
      if (item.folder) return this.folderRows(item.folder);
      if (item.hiddenGroup) return item.hiddenGroup.map((f) => this.folderItem(f));
      if (!item.project) return [];
      const p = item.project;
      // One gametype row when builds save over the gametype they start from; two when they don't.
      const same = p.variant && p.output && projects.samePath(p.variant, p.output);
      const rows = [
        ["Script", p.script, "code", "Compiled into the gametype on every build"],
        ["Settings", p.settings, "settings", "Applied to the gametype on every build; opens in Edit Settings"],
        ...(same
          ? [["Gametype (.bin)", p.output, "file-binary", "Each build starts from this gametype and saves over it"]]
          : [
              ["Starts from (.bin)", p.variant, "file-binary", "Each build starts from a copy of this gametype…"],
              ["Builds to (.bin)", p.output, "package", "…and saves the result here (this is what Hot Reload sends)"],
            ]),
      ];
      return rows
        .filter((r) => r[1])
        .map(([label, file, icon, what]) => {
          const child = new Item(label, vscode.TreeItemCollapsibleState.None);
          child.description = this.whereLabel(file, p.dir);
          child.iconPath = new vscode.ThemeIcon(icon);
          child.resourceUri = vscode.Uri.file(file);
          child.tooltip = `${what}.\n${file}`;
          if (label === "Settings") child.command = { command: "reachWorkshop.editSettings", title: "Edit Settings", arguments: [{ projectFile: p.file }] };
          else if (label === "Script") child.command = { command: "vscode.open", title: "Open", arguments: [vscode.Uri.file(file)] };
          else child.command = { command: "reachWorkshop.openOverview", title: "Open Overview", arguments: [{ info: { path: file }, kind: "gametype" }] };
          return child;
        });
    }
    const { found, scripts } = await this.lists();
    const roots = (vscode.workspace.workspaceFolders || []).map((f) => ({ name: f.name, path: f.uri.fsPath }));
    const tree = folderTree.buildTree({ roots, found, scripts, hidden: this.hiddenFolders(), filter: this.filter });
    const rows = [...tree.outside.map((e) => this.projectItem(e)), ...tree.roots.map((f) => this.folderItem(f))];
    if (tree.hidden.length) {
      const g = this.openable("Hidden folders", "hidden", false, { hiddenGroup: tree.hidden });
      g.iconPath = new vscode.ThemeIcon("eye-closed");
      g.description = String(tree.hidden.length);
      g.tooltip = "Folders you hid. Nothing in them was changed. Search still finds what's in them.";
      rows.push(g);
    }
    if (!rows.length && this.filter) rows.push(new Item("No matches", vscode.TreeItemCollapsibleState.None));
    return rows;
  }

  folderRows(folder) {
    return [...folder.projects.map((e) => this.projectItem(e)), ...folder.scripts.map((f) => this.scriptItem(f)), ...folder.folders.map((f) => this.folderItem(f))];
  }

  folderItem(folder) {
    // Only workspace folders and folders with a project in them start open, so archives stay out of the way.
    const open = !!this.filter || folder.root || (!folder.hidden && folder.projects.length > 0);
    const it = this.openable(folder.name, `folder:${folderTree.key(folder.path)}`, open, { folder, folderPath: folder.path });
    it.iconPath = new vscode.ThemeIcon(folder.root ? "root-folder" : "folder");
    it.description = String(folder.count);
    it.tooltip = folder.path;
    it.contextValue = folder.root ? "reach.rootFolder" : folder.hidden ? "reach.hiddenFolder" : "reach.folder";
    return it;
  }

  projectItem({ file, project, error }) {
    if (error) {
      const bad = new Item(path.basename(file), vscode.TreeItemCollapsibleState.None);
      bad.iconPath = new vscode.ThemeIcon("error");
      bad.description = error;
      bad.tooltip = error;
      bad.command = { command: "vscode.open", title: "Open", arguments: [vscode.Uri.file(file)] };
      return bad;
    }
    const it = this.openable(project.name, `project:${folderTree.key(file)}`, false, { project });
    it.iconPath = new vscode.ThemeIcon("project", new vscode.ThemeColor("charts.blue")); // the only colored rows
    it.contextValue = "reach.project";
    it.tooltip = file;
    return it;
  }

  /** Megalo scripts in the workspace (.megalo, .rvt, and .lua files that contain Megalo) without a project. */
  async unlinkedScripts(linked) {
    const uris = await vscode.workspace.findFiles("**/*.{megalo,rvt,lua}", excludeGlob(), 2000);
    const out = [];
    for (const u of uris) {
      const f = u.fsPath;
      if (linked.some((l) => projects.samePath(l, f))) continue;
      if (/\.lua$/i.test(f)) {
        try {
          const fd = fs.openSync(f, "r");
          const buf = Buffer.alloc(65536);
          const n = fs.readSync(fd, buf, 0, buf.length, 0);
          fs.closeSync(fd);
          if (!this.app.megaloHint || !this.app.megaloHint.test(buf.toString("utf8", 0, n))) continue;
        } catch {
          continue;
        }
      }
      out.push(f);
    }
    return out.sort((a, b) => collator.compare(path.basename(a), path.basename(b)) || collator.compare(a, b));
  }

  scriptItem(file) {
    const it = new Item(path.basename(file), vscode.TreeItemCollapsibleState.None, { scriptPath: file });
    it.iconPath = new vscode.ThemeIcon("file-code");
    it.resourceUri = vscode.Uri.file(file);
    it.tooltip = `${file}\n\nLink it to a gametype to build and hot reload it.`;
    it.contextValue = "reach.script";
    it.command = { command: "vscode.open", title: "Open", arguments: [vscode.Uri.file(file)] };
    return it;
  }
}

class FilesProvider extends BaseProvider {
  constructor(app, kind) {
    super(app);
    this.kind = kind; // "gametype" | "map"
    this.filter = "";
    this.hidden = new Set(); // folder ids (FOLDERS) left out of the view
    this._cache = new Map(); // location id or folder path -> Promise of an mcc_list_files result
  }
  get mcpKind() {
    return this.kind === "map" ? "maps" : "gametypes";
  }
  refresh() {
    this._cache.clear();
    super.refresh();
  }
  /** Shows only files whose title, file name or description contains (text), in the folders not hidden. */
  setFilter(text, hidden) {
    this.filter = String(text || "").trim();
    if (hidden) this.hidden = new Set(hidden);
    this._emitter.fire(undefined);
  }
  /** mcc_list_files for a location name or folder path, cached until refresh(). */
  listing(location) {
    if (!this._cache.has(location)) {
      const p = this.app.client().call("mcc_list_files", { kind: this.mcpKind, location });
      p.catch(() => this._cache.delete(location));
      this._cache.set(location, p);
    }
    return this._cache.get(location);
  }
  /** Folders in the workspace that hold this kind of file, sorted. */
  async workspaceFolderPaths() {
    const pattern = this.kind === "map" ? "**/*.mvar" : "**/*.{bin,dat}";
    const uris = await vscode.workspace.findFiles(pattern, excludeGlob(), 5000);
    return [...new Set(uris.map((u) => path.dirname(u.fsPath)))].sort((a, b) => collator.compare(a, b));
  }
  async getChildren(item) {
    if (!item) {
      const f = this.filter;
      const groups = [];
      if (!this.hidden.has("workspace")) {
        const ws = new Item("This Workspace", vscode.TreeItemCollapsibleState.Expanded, { group: "workspace" });
        ws.id = `${this.kind}:workspace:${f}`;
        ws.iconPath = new vscode.ThemeIcon("root-folder");
        ws.tooltip = "Files in the folders open in VS Code. Change which folders are left out with the reachWorkshop.excludeFolders setting.";
        groups.push(ws);
      }
      const shown = LOCATIONS.filter((loc) => !this.hidden.has(loc.id));
      const counts = await Promise.all(
        shown.map((loc) =>
          this.listing(loc.id).then(
            (res) => visibleFiles(res.files, loc.id, f).length,
            () => null,
          ),
        ),
      );
      shown.forEach((loc, i) => {
        const n = counts[i];
        const g = new Item(loc.label, f && n ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.Collapsed, { group: loc.id });
        g.id = `${this.kind}:${loc.id}:${f}`; // a new id per filter, so matching groups open
        g.iconPath = new vscode.ThemeIcon(loc.icon);
        g.tooltip = loc.tip;
        if (n !== null) g.description = f ? `${n} match${n === 1 ? "" : "es"}` : String(n);
        groups.push(g);
      });
      return groups;
    }
    if (item.group === "workspace") return this.workspaceFolders();
    if (item.folder) return this.list(item.folder, "workspace");
    if (item.group) return this.list(item.group, item.group);
    return [];
  }
  async workspaceFolders() {
    const f = this.filter;
    const folders = await this.workspaceFolderPaths();
    const rows = [];
    for (const dir of folders) {
      let n = null;
      try {
        n = visibleFiles((await this.listing(dir)).files, "workspace", f).length;
      } catch {
        /* shown when the folder is opened */
      }
      if (f && n === 0) continue;
      const wsf = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(dir));
      const label = wsf ? path.relative(wsf.uri.fsPath, dir) || wsf.name : dir;
      const g = new Item(label, f ? vscode.TreeItemCollapsibleState.Expanded : vscode.TreeItemCollapsibleState.Collapsed, { folder: dir });
      g.id = `${this.kind}:folder:${dir}:${f}`;
      g.iconPath = vscode.ThemeIcon.Folder;
      g.resourceUri = vscode.Uri.file(dir);
      if (n !== null) g.description = f ? `${n} match${n === 1 ? "" : "es"}` : String(n);
      rows.push(g);
    }
    if (!rows.length) {
      const none = new Item(f ? "No matches" : this.kind === "map" ? "No .mvar files here" : "No .bin files here", vscode.TreeItemCollapsibleState.None);
      none.iconPath = new vscode.ThemeIcon("info");
      return [none];
    }
    return rows;
  }
  async list(location, locId) {
    try {
      const res = await this.listing(location);
      const files = visibleFiles(res.files, locId, this.filter);
      if (!files.length) {
        const none = new Item(this.filter ? "No matches" : "(empty)", vscode.TreeItemCollapsibleState.None);
        none.tooltip = res.folder;
        return [none];
      }
      return files.map((info) => fileItem(this.kind, locId, info));
    } catch (e) {
      return [this.errorItem(e)];
    }
  }
}

class BackupsProvider extends BaseProvider {
  async getChildren(item) {
    if (item) return [];
    try {
      const res = await this.app.client().call("mcc_list_backups", { limit: 50 });
      if (!res.backups.length) {
        const none = new Item("No backups yet", vscode.TreeItemCollapsibleState.None);
        none.tooltip = res.backup_folder;
        return [none];
      }
      return res.backups.map((b) => {
        // A build's script and settings go with its gametype: the gametype's name says enough.
        const shown = b.build ? b.files.filter((f) => f !== b.build.script && f !== b.build.settings) : b.files;
        const it = new Item(`${b.operation}: ${shown.map((f) => path.basename(f)).join(", ") || "renames"}`, vscode.TreeItemCollapsibleState.None, { backup: b });
        it.description = b.created;
        it.iconPath = new vscode.ThemeIcon("history");
        it.tooltip = [b.id, ...b.files].join("\n");
        it.contextValue = "reach.backup";
        return it;
      });
    } catch (e) {
      return [this.errorItem(e)];
    }
  }
}

module.exports = { ProjectsProvider, FilesProvider, BackupsProvider, fileItem, projects, LOCATIONS, FOLDERS, DEFAULT_EXCLUDES, excludeGlob, byTitle, byNewest, matches, visibleFiles };
