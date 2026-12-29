// Reach Workshop: see, edit, compile and hot reload Halo: Reach gametypes and maps in VS Code.
//
// Everything goes through the ReachVariantTool MCP server (build/reach-workshop.exe), the same one an
// AI agent uses, so a person and an agent always get the same results, backups and safety checks.
"use strict";
const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const { McpClient, ToolError } = require("./lib/mcpClient");
const playlistsView = require("./lib/playlistsView");
const mapTools = require("./lib/mapTools");
const sounds = require("./lib/sounds");
const projects = require("./lib/project");
const updates = require("./lib/updates");
const toolsFolder = require("./lib/toolsFolder");
const server = require("./lib/server");
const { ProjectsProvider, FilesProvider, BackupsProvider, LOCATIONS, FOLDERS, byTitle } = require("./lib/trees");
const { OverviewPanel } = require("./lib/overview");
const { SettingsPanel } = require("./lib/settingsForm");
const diag = require("./lib/diagnostics");
const schema = require("./lib/schema");
const alphabetize = require("./lib/alphabetize");
const languageFeatures = require("./lib/languageFeatures");

const EXCLUDE = "{**/node_modules/**,**/.git/**,**/backups/**}";
// Scripts open in our language, "megalo", also with Unfunkable's ReachVariantTool extension installed (.rvt: configurationDefaults in
// package.json). Its language is "rvt": someone who picks that one in VS Code still gets checks and builds here.
const SCRIPT_LANGUAGES = new Set(["megalo", "rvt"]);
const isScript = (doc) => !!doc && SCRIPT_LANGUAGES.has(doc.languageId);
const MEGALO_HINT = /^\s*(declare\s+(global|player|object|team)\.\w+\[|alias\s+\w+\s*=|for\s+each\s+(player|object|team)\b|on\s+(init|local|host migration|double host migration|object death|pregame)\s*:)/m;

class App {
  constructor(context) {
    this.context = context;
    this.log = vscode.window.createOutputChannel("Reach Workshop", { log: true });
    this._client = null;
    this._clientKey = null;
    this._projects = null;
    this.diagnostics = vscode.languages.createDiagnosticCollection("reach");
    this.status = vscode.window.createStatusBarItem("reachWorkshop.status", vscode.StatusBarAlignment.Left, 50);
    this.status.name = "Reach Workshop";
    this.lastResult = new Map(); // script path (lower case) -> summary text
    this.checkTimers = new Map();
    this.samePath = projects.samePath;
  }

  config() {
    return vscode.workspace.getConfiguration("reachWorkshop");
  }

  /** The Reach Workshop folder, or null. */
  toolsFolder() {
    return toolsFolder.find(this.config().get("toolsFolder"), (vscode.workspace.workspaceFolders || []).map((f) => f.uri.fsPath));
  }

  /** The program with the tools, in the Reach Workshop folder. */
  server() {
    const tools = this.toolsFolder();
    if (!tools) throw toolsFolder.missingError();
    return server.find(tools);
  }

  /** Runs setup.cmd in a terminal: it installs and updates what Reach Workshop needs. */
  runSetup(name) {
    vscode.window.createTerminal({ name, cwd: this.toolsFolder(), shellPath: "cmd.exe", shellArgs: ["/c", ".\\setup.cmd"] }).show();
  }

  client() {
    const tools = this.toolsFolder();
    if (!tools) throw toolsFolder.missingError();
    const studio = this.config().get("haloMapStudio");
    const key = `${tools}\n${studio}`;
    if (!this._client || this._clientKey !== key) {
      if (this._client) this._client.dispose();
      this._client = new McpClient({
        command: () => server.find(tools),
        env: studio ? { REACH_HALO_MAP_STUDIO: studio } : {},
        log: (l) => this.log.info(l),
        clientVersion: this.context.extension.packageJSON.version,
      });
      this._clientKey = key;
    }
    return this._client;
  }

  async findProjects() {
    if (!this._projects) {
      this._projects = (async () => {
        const uris = await vscode.workspace.findFiles("**/*" + projects.PROJECT_SUFFIX, EXCLUDE, 500);
        return uris
          .map((u) => {
            try {
              return { file: u.fsPath, project: projects.load(u.fsPath) };
            } catch (e) {
              return { file: u.fsPath, error: e.message };
            }
          })
          .sort((a, b) => (a.project ? a.project.name : a.file).localeCompare(b.project ? b.project.name : b.file));
      })();
      // The guide checks off its "link a script" step by this.
      this._projects.then((found) => vscode.commands.executeCommand("setContext", "reachWorkshop.hasProject", found.some((p) => p.project)));
    }
    return this._projects;
  }

  invalidateProjects() {
    this._projects = null;
  }

  async projectForScript(file) {
    const found = await this.findProjects();
    const hit = found.find((p) => p.project && projects.samePath(p.project.script, file));
    return hit ? hit.project : null;
  }

  async projectForSettings(file) {
    const found = await this.findProjects();
    const hit = found.find((p) => p.project && projects.samePath(p.project.settings, file));
    return hit ? hit.project : null;
  }

  inlineIfs(project) {
    if (project && typeof project.inlineIfs === "boolean") return project.inlineIfs;
    const v = this.config().get("inlineIfs");
    return typeof v === "boolean" ? v : undefined;
  }

  dispose() {
    if (this._client) this._client.dispose();
  }
}

// --- helpers -------------------------------------------------------------------------------

function targetPath(target) {
  if (!target) return null;
  if (target instanceof vscode.Uri) return target.fsPath;
  if (target.info && target.info.path) return target.info.path;
  if (target.resourceUri) return target.resourceUri.fsPath;
  if (typeof target === "string") return target;
  return null;
}

async function pickFile(kind, title) {
  const filters = kind === "map" ? { "Map variants": ["mvar"] } : { Gametypes: ["bin"], "All files": ["*"] };
  const picked = await vscode.window.showOpenDialog({ canSelectMany: false, filters, title: title || (kind === "map" ? "Choose a map" : "Choose a gametype") });
  return picked && picked[0] ? picked[0].fsPath : null;
}

async function fileFrom(target, kind) {
  return targetPath(target) || (await pickFile(kind));
}

function errorText(e) {
  return e instanceof ToolError || e instanceof Error ? e.message : String(e);
}

function guard(app, fn) {
  return async (...args) => {
    try {
      return await fn(...args);
    } catch (e) {
      app.log.error(errorText(e));
      const button = { [toolsFolder.MISSING]: "Choose Folder...", [server.MISSING]: "Run Setup" }[e && e.code] || "Show Log";
      vscode.window.showErrorMessage(errorText(e), button).then((choice) => {
        if (choice === "Show Log") app.log.show();
        else if (choice === "Run Setup") app.runSetup("Set Up Reach Workshop");
        else if (choice) vscode.commands.executeCommand("reachWorkshop.locateTools");
      });
    }
  };
}

function withProgress(title, fn) {
  return vscode.window.withProgress({ location: vscode.ProgressLocation.Notification, title, cancellable: false }, fn);
}

async function saveIfDirty(file) {
  if (!file) return;
  const doc = vscode.workspace.textDocuments.find((d) => projects.samePath(d.uri.fsPath, file));
  if (doc && doc.isDirty) await doc.save();
}

// --- build and check -----------------------------------------------------------------------

async function resolveProject(app, target) {
  if (target && target.project) return target.project;
  if (target && target.projectFile) return projects.load(target.projectFile);
  const file = targetPath(target);
  if (file && file.endsWith(projects.PROJECT_SUFFIX)) return projects.load(file);
  const editor = vscode.window.activeTextEditor;
  if (editor) {
    const f = editor.document.uri.fsPath;
    if (f.endsWith(projects.PROJECT_SUFFIX)) return projects.load(f);
    const p = (await app.projectForScript(f)) || (await app.projectForSettings(f));
    if (p) return p;
  }
  const all = (await app.findProjects()).filter((p) => p.project);
  if (!all.length) {
    const choice = await vscode.window.showInformationMessage("There are no Reach projects in this workspace yet.", "New Project from Gametype...");
    if (choice) await vscode.commands.executeCommand("reachWorkshop.newProject");
    return null;
  }
  if (all.length === 1) return all[0].project;
  const pick = await vscode.window.showQuickPick(
    all.map((p) => ({ label: p.project.name, description: path.dirname(p.file), project: p.project })),
    { title: "Which project?" },
  );
  return pick ? pick.project : null;
}

async function showReport(app, project, details, scriptDoc) {
  // Compile errors go on the script; settings errors go on the settings file.
  if (scriptDoc) app.diagnostics.set(scriptDoc.uri, diag.compileDiagnostics(scriptDoc, details && details.compile));
  if (project.settings && fs.existsSync(project.settings)) {
    const sdoc = await vscode.workspace.openTextDocument(project.settings);
    const imp = details && details.import;
    app.diagnostics.set(sdoc.uri, imp ? [...diag.importDiagnostics(sdoc, imp.errors, vscode.DiagnosticSeverity.Error), ...diag.importDiagnostics(sdoc, imp.warnings, vscode.DiagnosticSeverity.Information)] : []);
  }
}

function countProblems(details) {
  const c = (details && details.compile) || {};
  const imp = (details && details.import) || {};
  return (c.fatal || []).length + (c.errors || []).length + (imp.errors || []).length;
}

async function build(app, target, hotReload) {
  const project = await resolveProject(app, target);
  if (!project) return;
  await saveIfDirty(project.script);
  await saveIfDirty(project.settings);
  const scriptDoc = await vscode.workspace.openTextDocument(project.script);
  const args = {
    variant: project.variant,
    script_file: project.script,
    settings_file: project.settings && fs.existsSync(project.settings) ? project.settings : undefined,
    output: project.output,
    inline_ifs: app.inlineIfs(project),
    hot_reload: hotReload || undefined,
  };
  let result;
  try {
    result = await withProgress(`${hotReload ? "Building and hot reloading" : "Building"} ${project.name}…`, () => app.client().call("rvt_compile", args));
  } catch (e) {
    if (e instanceof ToolError && e.details) {
      await showReport(app, project, e.details, scriptDoc);
      sounds.play("failed");
      setStatus(app, project.script, `$(error) ${countProblems(e.details) || "Build"} problem(s)`, "error");
      vscode.window.showErrorMessage(`${project.name}: ${e.message}`, "Show Problems").then((choice) => {
        if (choice) vscode.commands.executeCommand("workbench.actions.view.problems");
      });
      return e.details;
    }
    throw e;
  }
  await showReport(app, project, result, scriptDoc);
  const summary = diag.sizeSummary(result.size);
  setStatus(app, project.script, `$(check) ${summary}`);
  OverviewPanel.refreshAll();
  app.refreshTrees();
  const output = alphabetize.renamedPath(project.output, await alphabetize.auto(app)); // the title may have changed
  const warnings = ((result.compile || {}).warnings || []).length;
  let text = `Built ${path.basename(output)}: ${summary}.`;
  if (warnings) text += ` ${warnings} warning(s) in Problems.`;
  if (result.settings_note) vscode.window.showInformationMessage(result.settings_note, "Open Settings File").then((choice) => {
    if (choice) vscode.commands.executeCommand("vscode.open", vscode.Uri.file(project.settings));
  });
  if (hotReload) {
    const hr = result.hot_reload || {};
    if (hr.error) {
      sounds.play("failed");
      vscode.window.showWarningMessage(`${text} Hot reload file not written: ${hr.error}`);
      return result;
    }
    text += ` Hot reload file written. ${hr.next_step_in_game || ""}`;
  }
  sounds.play(hotReload ? "reloaded" : "built");
  vscode.window.showInformationMessage(text, "Open Overview").then((choice) => {
    if (choice) OverviewPanel.show(app, output, "gametype");
  });
  return result;
}


function setStatus(app, scriptFile, text, kind) {
  app.lastResult.set(path.resolve(scriptFile).toLowerCase(), { text, kind });
  updateStatusBar(app);
}

/** "Today 14:05", "Yesterday 9:30" or "Dec 18, 14:05", from a backup's "2026-12-18 14:05:10". */
function when(created) {
  const d = new Date(created.replace(" ", "T"));
  if (isNaN(d)) return created;
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const days = Math.round((day(new Date()) - day(d)) / 86400000);
  const time = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  if (days === 0) return `Today ${time}`;
  if (days === 1) return `Yesterday ${time}`;
  return `${d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: d.getFullYear() === new Date().getFullYear() ? undefined : "numeric" })}, ${time}`;
}

/** A list of builds, each with a button that compares its script with the current one. */
function pickBuild(items, project) {
  return new Promise((resolve) => {
    const qp = vscode.window.createQuickPick();
    qp.title = `Restore an earlier build of ${project.name}`;
    qp.placeholder = "What you have now is backed up first, so you can undo this";
    qp.items = items;
    qp.onDidTriggerItemButton((e) => {
      const copies = Object.entries(e.item.backup.copies);
      const copy = (copies.find(([file]) => projects.samePath(file, project.script)) || [])[1];
      if (copy) vscode.commands.executeCommand("vscode.diff", vscode.Uri.file(copy), vscode.Uri.file(project.script), `${path.basename(project.script)}: ${when(e.item.backup.created)} ↔ now`);
    });
    qp.onDidAccept(() => {
      resolve(qp.selectedItems[0]);
      qp.hide();
    });
    qp.onDidHide(() => {
      resolve(undefined);
      qp.dispose();
    });
    qp.show();
  });
}

async function updateStatusBar(app) {
  const editor = vscode.window.activeTextEditor;
  if (!editor || !isScript(editor.document)) {
    app.status.hide();
    vscode.commands.executeCommand("setContext", "reachWorkshop.scriptHasProject", false);
    return;
  }
  const file = editor.document.uri.fsPath;
  const project = editor.document.uri.scheme === "file" ? await app.projectForScript(file) : null;
  vscode.commands.executeCommand("setContext", "reachWorkshop.scriptHasProject", !!project);
  const last = app.lastResult.get(path.resolve(file).toLowerCase());
  if (project) {
    app.status.text = `$(game) ${project.name}${last ? "  " + last.text : ""}`;
    app.status.tooltip = `Reach project ${project.file}\nClick to build and hot reload (F5). Ctrl+Shift+B builds only.`;
    app.status.command = "reachWorkshop.buildAndHotReload";
  } else {
    app.status.text = "$(game) Megalo: not linked";
    app.status.tooltip = "This script isn't part of a Reach project, so it can't be compiled yet. Click to link it to a gametype.";
    app.status.command = "reachWorkshop.linkScript";
  }
  app.status.backgroundColor = last && last.kind === "error" ? new vscode.ThemeColor("statusBarItem.errorBackground") : undefined;
  app.status.show();
}

async function checkScript(app, doc, { quiet } = {}) {
  if (!doc) {
    const editor = vscode.window.activeTextEditor;
    doc = editor && editor.document;
  }
  if (!doc || !isScript(doc)) {
    if (!quiet) vscode.window.showInformationMessage("Open a Megalo script to check it.");
    return;
  }
  const project = doc.uri.scheme === "file" ? await app.projectForScript(doc.uri.fsPath) : null;
  if (!project) {
    if (quiet) return;
    vscode.window
      .showInformationMessage("This script isn't part of a Reach project. Link it to a gametype so it can be checked and built.", "Link to a Gametype...")
      .then((choice) => {
        if (choice) vscode.commands.executeCommand("reachWorkshop.linkScript");
      });
    return;
  }
  if (project.settings) await saveIfDirty(project.settings);
  const args = {
    variant: project.variant,
    script: doc.getText(),
    settings_file: project.settings && fs.existsSync(project.settings) ? project.settings : undefined,
    check_only: true,
    inline_ifs: app.inlineIfs(project),
  };
  const run = () => app.client().call("rvt_compile", args);
  try {
    const result = quiet ? await run() : await withProgress(`Checking ${path.basename(doc.uri.fsPath)}…`, run);
    await showReport(app, project, result, doc);
    setStatus(app, project.script, `$(check) ${diag.sizeSummary(result.size)}`);
    if (!quiet) vscode.window.setStatusBarMessage(`$(check) Compiles: ${diag.sizeSummary(result.size)}`, 6000);
    return result;
  } catch (e) {
    if (e instanceof ToolError && e.details) {
      await showReport(app, project, e.details, doc);
      setStatus(app, project.script, `$(error) ${countProblems(e.details) || ""} problem(s)`, "error");
      if (!quiet) vscode.commands.executeCommand("workbench.actions.view.problems");
      return e.details;
    }
    if (!quiet) throw e;
    app.log.error(errorText(e));
  }
}

// --- the settings schema -------------------------------------------------------------------

async function refreshSchema(app, { quiet } = {}) {
  const client = app.client();
  const top = await client.call("rvt_settings_schema", {});
  const full = { type: "object", description: "ReachVariantTool game variant settings.", import_semantics: top.import_semantics, properties: {} };
  for (const section of Object.keys(top.sections)) full.properties[section] = await client.call("rvt_settings_schema", { section });
  const out = schema.settingsSchema(full);
  const file = path.join(app.context.extensionPath, "schemas", "settings.schema.json");
  fs.writeFileSync(file, JSON.stringify(out, null, 1) + "\n", "utf8");
  fs.writeFileSync(path.join(app.context.extensionPath, "schemas", "rvt-settings.json"), JSON.stringify(full) + "\n", "utf8");
  if (!quiet) vscode.window.showInformationMessage("Settings schema refreshed from ReachVariantTool. Reopen settings files to use it.");
  return file;
}

// --- activation ----------------------------------------------------------------------------

/** Every map and gametype the sidebar can show, as {kind, location, locationLabel, info}. */
async function allFiles(app) {
  const out = [];
  for (const kind of ["gametype", "map"]) {
    const view = app.filesViews[kind];
    const jobs = LOCATIONS.map((loc) => view.listing(loc.id).then((res) => res.files.map((info) => ({ kind, location: loc.id, locationLabel: loc.label, info }))));
    const folders = await view.workspaceFolderPaths().catch(() => []);
    for (const dir of folders) {
      const rel = vscode.workspace.asRelativePath(dir, true);
      jobs.push(view.listing(dir).then((res) => res.files.map((info) => ({ kind, location: "workspace", locationLabel: `Workspace: ${rel}`, info }))));
    }
    for (const r of await Promise.allSettled(jobs)) if (r.status === "fulfilled") out.push(...r.value);
  }
  return out;
}

/**
 * The gametype "Default settings" copies: reachWorkshop.defaultGametype, a file name in Built-in (stock Slayer by
 * default) or a full path. Null if it isn't there.
 */
function defaultGametype(builtInFolder) {
  const setting = String(vscode.workspace.getConfiguration("reachWorkshop").get("defaultGametype") || "slayer_054.bin").trim();
  const file = path.isAbsolute(setting) ? setting : builtInFolder ? path.join(builtInFolder, setting) : null;
  return file && fs.existsSync(file) ? file : null;
}

/**
 * Checkboxes for the folders (This Workspace, Saved, Recents, Built-in), plus an optional text box.
 * Resolves to {hidden: Set of folder ids, text} or undefined if cancelled.
 */
async function pickFolders({ title, placeholder, hidden, text }) {
  const qp = vscode.window.createQuickPick();
  qp.title = title;
  qp.placeholder = placeholder;
  qp.canSelectMany = true;
  qp.items = FOLDERS.map((f) => ({ label: `$(${f.icon}) ${f.label}`, id: f.id, alwaysShow: true }));
  qp.selectedItems = qp.items.filter((i) => !hidden.has(i.id));
  if (typeof text === "string") qp.value = text;
  const accepted = await new Promise((resolve) => {
    qp.onDidAccept(() => resolve(true));
    qp.onDidHide(() => resolve(false));
    qp.show();
  });
  const chosen = new Set(qp.selectedItems.map((i) => i.id));
  const value = qp.value;
  qp.dispose();
  if (!accepted) return undefined;
  // Nothing checked would show nothing: take it as "every folder".
  const out = new Set(FOLDERS.filter((f) => !chosen.has(f.id)).map((f) => f.id));
  return { hidden: out.size === FOLDERS.length ? new Set() : out, text: value.trim() };
}

const folderLabels = (ids) => FOLDERS.filter((f) => ids.has(f.id)).map((f) => f.label);

async function searchAll(app) {
  const state = app.context.globalState;
  let hidden = new Set(state.get("reachWorkshop.searchHiddenFolders", ["recents"])); // Recents are mostly other players' files
  let value = "";
  let files = null;
  for (;;) {
    const qp = vscode.window.createQuickPick();
    qp.title = "Search maps and gametypes";
    qp.placeholder = "Type part of a title, file name or description";
    qp.matchOnDescription = true;
    qp.matchOnDetail = true;
    qp.value = value;
    const shown = FOLDERS.filter((f) => !hidden.has(f.id)).map((f) => f.label);
    const folderRow = {
      label: `$(filter) Searching ${shown.join(", ")}`,
      description: hidden.size ? `${folderLabels(hidden).join(", ")} hidden` : "",
      detail: "Choose which folders to search…",
      alwaysShow: true,
      folders: true,
    };
    qp.items = [folderRow];
    qp.busy = !files;
    const picked = new Promise((resolve) => {
      qp.onDidAccept(() => resolve(qp.selectedItems[0]));
      qp.onDidHide(() => resolve(undefined));
    });
    qp.show();
    try {
      if (!files) {
        files = await allFiles(app);
        files.sort((a, b) => byTitle(a.info, b.info));
      }
      qp.items = [
        folderRow,
        { label: "Results", kind: vscode.QuickPickItemKind.Separator },
        ...files
          .filter((f) => !hidden.has(f.location))
          .map((f) => ({
            label: `$(${f.kind === "map" ? "globe" : "game"}) ${f.info.title || f.info.file_name}`,
            description: `${f.locationLabel} · ${f.info.file_name}`,
            detail: f.info.description || undefined,
            file: f,
          })),
      ];
    } catch (e) {
      qp.dispose();
      throw e;
    } finally {
      qp.busy = false;
    }
    const choice = await picked;
    value = qp.value;
    qp.dispose();
    if (!choice) return;
    if (choice.folders) {
      const r = await pickFolders({ title: "Search which folders?", placeholder: "Check the folders to search. Your choice is remembered.", hidden });
      if (r) {
        hidden = r.hidden;
        await state.update("reachWorkshop.searchHiddenFolders", [...hidden]);
      }
      continue; // back to the search, with what was typed
    }
    OverviewPanel.show(app, choice.file.info.path, choice.file.kind);
    return;
  }
}

function activate(context) {
  const app = new App(context);
  context.subscriptions.push(app, app.log, app.diagnostics, app.status);
  sounds.init(context);

  const projectsView = new ProjectsProvider(app);
  app.projectsView = projectsView;
  const gametypesView = new FilesProvider(app, "gametype");
  const mapsView = new FilesProvider(app, "map");
  const backupsView = new BackupsProvider(app);
  app.refreshTrees = () => {
    projectsView.refresh();
    gametypesView.refresh();
    mapsView.refresh();
    backupsView.refresh();
    if (app.playlistsView) app.playlistsView.refresh();
  };
  const projectsTree = vscode.window.createTreeView("reachWorkshop.projects", { treeDataProvider: projectsView });
  const gametypesTree = vscode.window.createTreeView("reachWorkshop.gametypes", { treeDataProvider: gametypesView });
  const mapsTree = vscode.window.createTreeView("reachWorkshop.maps", { treeDataProvider: mapsView });
  context.subscriptions.push(
    projectsTree,
    projectsTree.onDidExpandElement((e) => projectsView.rememberOpen(e.element, true)),
    projectsTree.onDidCollapseElement((e) => projectsView.rememberOpen(e.element, false)),
    gametypesTree,
    mapsTree,
    vscode.window.registerTreeDataProvider("reachWorkshop.backups", backupsView),
  );
  app.filesViews = { gametype: gametypesView, map: mapsView };
  app.onFilesRenamed = (renames) => {
    OverviewPanel.followRenames(renames);
    playlistsView.followRenames(app, renames).catch((e) => app.log.warn(`Playlists: ${e.message}`));
  };
  app.megaloHint = MEGALO_HINT;

  languageFeatures.register(context);
  const cmd = (id, fn) => context.subscriptions.push(vscode.commands.registerCommand(id, guard(app, fn)));
  playlistsView.register(app, context, cmd, withProgress);
  mapTools.register(app, cmd, { withProgress, showOverview: (file) => OverviewPanel.show(app, file, "map") });

  // Filter: narrows a view's lists by text and by folder. The text lasts until cleared; hidden folders are remembered.
  const setFilter = (kind, text, hidden) => {
    const view = kind === "map" ? mapsView : gametypesView;
    const tree = kind === "map" ? mapsTree : gametypesTree;
    view.setFilter(text, hidden);
    if (hidden) context.globalState.update(`reachWorkshop.hiddenFolders.${kind}`, [...view.hidden]);
    const parts = [];
    if (view.filter) parts.push(`Showing titles, file names and descriptions containing "${view.filter}".`);
    if (view.hidden.size) parts.push(`Hidden: ${folderLabels(view.hidden).join(", ")}.`);
    tree.message = parts.length ? parts.join(" ") : undefined;
    vscode.commands.executeCommand("setContext", kind === "map" ? "reachWorkshop.mapsFiltered" : "reachWorkshop.gametypesFiltered", parts.length > 0);
  };
  const askFilter = async (kind) => {
    const view = kind === "map" ? mapsView : gametypesView;
    const r = await pickFolders({
      title: kind === "map" ? "Filter maps" : "Filter gametypes",
      placeholder: "Type to show only titles, file names or descriptions containing it. Uncheck folders to hide them.",
      hidden: view.hidden,
      text: view.filter,
    });
    if (r) setFilter(kind, r.text, r.hidden);
  };
  cmd("reachWorkshop.filterGametypes", (text, hidden) => (typeof text === "string" ? setFilter("gametype", text, hidden) : askFilter("gametype")));
  cmd("reachWorkshop.filterMaps", (text, hidden) => (typeof text === "string" ? setFilter("map", text, hidden) : askFilter("map")));
  cmd("reachWorkshop.clearFilterGametypes", () => setFilter("gametype", "", []));
  cmd("reachWorkshop.clearFilterMaps", () => setFilter("map", "", []));
  for (const kind of ["gametype", "map"]) {
    const hidden = context.globalState.get(`reachWorkshop.hiddenFolders.${kind}`, []);
    if (hidden.length) setFilter(kind, "", hidden);
  }

  // Projects: the list narrows as you type. Enter keeps the filter, Escape puts back the one before.
  const setProjectsFilter = (text) => {
    projectsView.setFilter(text);
    projectsTree.message = projectsView.filter ? `Showing names and folders containing "${projectsView.filter}".` : undefined;
    vscode.commands.executeCommand("setContext", "reachWorkshop.projectsFiltered", !!projectsView.filter);
  };
  cmd("reachWorkshop.filterProjects", (text) => {
    if (typeof text === "string") return setProjectsFilter(text);
    const before = projectsView.filter;
    const box = vscode.window.createInputBox();
    let timer;
    let kept = false;
    box.title = "Filter projects and scripts";
    box.placeholder = "Part of a name or folder";
    box.value = before;
    box.onDidChangeValue((v) => {
      clearTimeout(timer);
      timer = setTimeout(() => setProjectsFilter(v), 150);
    });
    box.onDidAccept(() => {
      kept = true;
      clearTimeout(timer);
      setProjectsFilter(box.value);
      box.hide();
    });
    box.onDidHide(() => {
      clearTimeout(timer);
      if (!kept && projectsView.filter !== before) setProjectsFilter(before);
      box.dispose();
    });
    box.show();
  });
  cmd("reachWorkshop.clearFilterProjects", () => setProjectsFilter(""));

  cmd("reachWorkshop.hideFolder", (item) => item && item.folderPath && projectsView.setFolderHidden(item.folderPath, true));
  cmd("reachWorkshop.unhideFolder", (item) => item && item.folderPath && projectsView.setFolderHidden(item.folderPath, false));

  // VS Code's own folder picker. In a window with no folder open, it opens the one that's picked.
  cmd("reachWorkshop.addWorkspaceFolder", () => vscode.commands.executeCommand("workbench.action.addRootFolder"));

  // Takes a folder out of this window. Nothing is deleted.
  cmd("reachWorkshop.removeWorkspaceFolder", async (item) => {
    const folder = item && item.folderPath && (vscode.workspace.workspaceFolders || []).find((f) => projects.samePath(f.uri.fsPath, item.folderPath));
    if (!folder) return;
    const go = await vscode.window.showInformationMessage(
      `Remove "${folder.name}" from this VS Code window?`,
      { modal: true, detail: `${folder.uri.fsPath}\n\nEverything in it leaves the Reach Workshop lists. No files are deleted.` },
      "Remove",
    );
    if (go === "Remove" && !vscode.workspace.updateWorkspaceFolders(folder.index, 1)) throw new Error(`VS Code couldn't remove "${folder.name}".`);
  });

  // Search: one box over every map and gametype the views can show.
  cmd("reachWorkshop.search", () => searchAll(app));

  cmd("reachWorkshop.refresh", () => {
    app.invalidateProjects();
    app.refreshTrees();
    alphabetize.auto(app);
  });
  cmd("reachWorkshop.alphabetize", (opts) => alphabetize.run(app, opts && opts.folders ? opts : {}));
  cmd("reachWorkshop.showLog", () => app.log.show());

  cmd("reachWorkshop.locateTools", async () => {
    const picked = await vscode.window.showOpenDialog({ canSelectFolders: true, canSelectFiles: false, title: "Choose the Reach Workshop folder (the one with setup.cmd in it)" });
    if (!picked || !picked[0]) return;
    const dir = toolsFolder.picked(picked[0].fsPath);
    if (!dir) {
      vscode.window.showErrorMessage(`${picked[0].fsPath} isn't the Reach Workshop folder. It's the one with setup.cmd in it.`);
      return;
    }
    await app.config().update("toolsFolder", dir, vscode.ConfigurationTarget.Global);
    app.refreshTrees();
    vscode.window.showInformationMessage(`Reach Workshop now uses ${dir}.`);
  });

  cmd("reachWorkshop.newProject", async (target) => {
    const source = targetPath(target) || (await mapTools.pickGametype(app, "New project: start from which gametype?", { browse: () => pickFile("gametype") }));
    if (!source) return;
    let title = path.basename(source, path.extname(source));
    try {
      const s = await app.client().call("mcc_read_strings", { path: source });
      if (s.title) title = s.title;
    } catch {
      /* use the file name */
    }
    const name = await vscode.window.showInputBox({
      title: "New Reach project",
      prompt: "Project name. A folder with this name gets the gametype's script, its settings, and a copy of the gametype to build from.",
      value: projects.safeName(title),
      validateInput: (v) => (projects.safeName(v) && v.trim() ? null : "Enter a name"),
    });
    if (!name) return;
    let folder = vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0] && vscode.workspace.workspaceFolders[0].uri.fsPath;
    if (vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders.length > 1) {
      const pick = await vscode.window.showWorkspaceFolderPick({ placeHolder: "Where should the project go?" });
      if (!pick) return;
      folder = pick.uri.fsPath;
    }
    if (!folder) {
      const picked = await vscode.window.showOpenDialog({ canSelectFolders: true, canSelectFiles: false, title: "Where should the project go?" });
      if (!picked || !picked[0]) return;
      folder = picked[0].fsPath;
    }
    const project = await withProgress(`Creating ${name}…`, () => projects.create(app.client(), { source, folder, name, inlineIfs: app.inlineIfs(null) }));
    app.invalidateProjects();
    projectsView.refresh();
    gametypesView.refresh();
    const doc = await vscode.workspace.openTextDocument(project.script);
    await vscode.window.showTextDocument(doc);
    vscode.window.showInformationMessage(`Created ${project.name}. Edit the script and ${path.basename(project.settings)}, then Build (Ctrl+Shift+B) or Build and Hot Reload (F5).`);
  });

  cmd("reachWorkshop.build", (target) => build(app, target, false));
  cmd("reachWorkshop.buildAndHotReload", (target) => build(app, target, true));
  cmd("reachWorkshop.checkScript", async (target) => {
    if (target && (target.project || target.projectFile)) {
      const project = await resolveProject(app, target);
      if (!project) return;
      return checkScript(app, await vscode.workspace.openTextDocument(project.script));
    }
    return checkScript(app, null);
  });

  // Opening an .mvar (or, with Open With…, a .bin) from VS Code's Explorer shows its Overview.
  const overviewEditor = {
    openCustomDocument: (uri) => ({ uri, dispose() {} }),
    resolveCustomEditor: (doc, panel) => {
      OverviewPanel.inEditor(app, doc.uri.fsPath, panel);
    },
  };
  for (const viewType of ["reachWorkshop.overviewEditor", "reachWorkshop.overviewEditorBin"]) {
    context.subscriptions.push(vscode.window.registerCustomEditorProvider(viewType, overviewEditor, { supportsMultipleEditorsPerDocument: true }));
  }

  cmd("reachWorkshop.openOverview", async (target) => {
    let file = targetPath(target);
    let kind = target && target.kind;
    if (target && target.project) {
      file = fs.existsSync(target.project.output) ? target.project.output : target.project.variant;
      kind = "gametype";
    }
    file = file || (await pickFile("gametype"));
    if (file) OverviewPanel.show(app, file, kind);
  });

  // The settings form: a settings file (kept in place, comments and all) or a gametype itself.
  cmd("reachWorkshop.editSettings", async (target) => {
    let file = targetPath(target);
    let project = target && target.project ? target.project : null;
    if (target && target.projectFile) project = projects.load(target.projectFile);
    if (!file && !project) {
      const editor = vscode.window.activeTextEditor;
      if (editor && editor.document.uri.scheme === "file") {
        const f = editor.document.uri.fsPath;
        if (f.toLowerCase().endsWith(projects.SETTINGS_SUFFIX)) file = f;
        else project = await app.projectForScript(f);
      }
    }
    if (project) {
      if (project.settings && fs.existsSync(project.settings)) return SettingsPanel.show(app, { file: project.settings });
      // Builds start from the project's gametype, so that's where its settings live.
      return SettingsPanel.show(app, { variant: project.variant, project });
    }
    file = file || (await pickFile("gametype", "Choose a gametype, or a settings file"));
    if (!file) return;
    if (file.toLowerCase().endsWith(".json")) return SettingsPanel.show(app, { file });
    // A gametype a project builds: its settings are in the project's settings file (applied on every build), so
    // edit that, or a build would put back what the file says.
    const owner = (await app.findProjects()).find(
      (p) => p.project && (projects.samePath(p.project.variant, file) || projects.samePath(p.project.output, file)),
    );
    if (owner && owner.project.settings && fs.existsSync(owner.project.settings)) return SettingsPanel.show(app, { file: owner.project.settings });
    return SettingsPanel.show(app, { variant: file, project: owner ? owner.project : null });
  });

  cmd("reachWorkshop.hotReload", async (target) => {
    const file = await fileFrom(target, "gametype");
    if (!file) return;
    let r;
    try {
      r = await withProgress(`Writing ${path.basename(file)} to MCC's hot reload folder…`, () => app.client().call("rvt_hot_reload", { variant: file }));
    } catch (e) {
      sounds.play("failed");
      throw e;
    }
    sounds.play("reloaded");
    backupsView.refresh();
    vscode.window.showInformationMessage(`Wrote ${path.basename(file)} to MCC's hot reload folder. ${r.next_step_in_game || ""}`);
  });

  cmd("reachWorkshop.decompile", async (target) => {
    const file = await fileFrom(target, "gametype");
    if (!file) return;
    const source = await withProgress(`Decompiling ${path.basename(file)}…`, () => app.client().call("rvt_decompile", { variant: file }));
    const doc = await vscode.workspace.openTextDocument({ language: "megalo", content: typeof source === "string" ? source : JSON.stringify(source) });
    await vscode.window.showTextDocument(doc, { preview: false });
    vscode.window.setStatusBarMessage("To edit and rebuild this script, make a project from the gametype (New Project).", 8000);
  });

  cmd("reachWorkshop.exportSettings", async (target) => {
    const file = await fileFrom(target, "gametype");
    if (!file) return;
    const wsf = vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0];
    const inWorkspace = vscode.workspace.getWorkspaceFolder(vscode.Uri.file(file));
    const dir = inWorkspace ? path.dirname(file) : wsf ? wsf.uri.fsPath : path.dirname(file);
    const stem = path.basename(file, path.extname(file));
    const dest = await vscode.window.showSaveDialog({
      defaultUri: vscode.Uri.file(path.join(dir, stem + projects.SETTINGS_SUFFIX)),
      filters: { "Reach settings": ["json"] },
      title: "Export settings",
    });
    if (!dest) return;
    await app.client().call("rvt_get_settings", { variant: file, save_to: dest.fsPath });
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(dest));
    if (!dest.fsPath.endsWith(projects.SETTINGS_SUFFIX)) {
      vscode.window.showInformationMessage(`Name settings files *${projects.SETTINGS_SUFFIX} to get autocomplete and checking.`);
    }
  });

  // A map's title is edited on its page; a gametype's is the first page of Edit Settings.
  cmd("reachWorkshop.retitle", async (target) => {
    const file = targetPath(target) || (await pickFile("map"));
    if (!file) return;
    if (!/\.mvar$/i.test(file)) return vscode.commands.executeCommand("reachWorkshop.editSettings", target);
    const s = await app.client().call("mcc_read_strings", { path: file });
    if (s.protected) {
      vscode.window.showWarningMessage(`${path.basename(file)} is one of MCC's own maps, so it can't be changed.`);
      return;
    }
    return OverviewPanel.show(app, file, "map", { editTitle: true });
  });

  cmd("reachWorkshop.makeForgeCopy", async (target) => {
    const file = await fileFrom(target, "gametype");
    if (!file) return;
    const client = app.client();
    const info = await client.call("rvt_variant_info", { variant: file });
    if (info.variant_type === "forge") {
      vscode.window.showInformationMessage(`${info.title || path.basename(file)} is already a Forge gametype.`);
      return;
    }
    // Next to the gametype, except Recents (MCC clears those): Built-in, like other test copies.
    let folder = path.dirname(file);
    if (/[\\/]temporary[\\/]/i.test(folder)) folder = (await gametypesView.listing("built_in")).folder || folder;
    const base = (info.title || path.basename(file, ".bin")).slice(0, 32 - " Editing".length).trimEnd();
    const title = await vscode.window.showInputBox({
      title: `Forge copy of ${info.title || path.basename(file)}`,
      value: `${base} Editing`,
      prompt: `A one-time copy with the same script and settings, as a Forge gametype, saved in ${folder}. Change it for Forge as you like. Title, 1 to 32 characters:`,
      validateInput: (v) => {
        if (v.length < 1 || v.length > 32) return `${v.length} characters: the title must be 1 to 32.`;
        const name = projects.titleFileName(v);
        if (!name) return "That title has no characters a file name can use.";
        const taken = projects.nameTaken(folder, name);
        if (taken) return `${taken} already exists there. Pick another title.`;
        return null;
      },
    });
    if (title === undefined) return;
    const output = path.join(folder, projects.titleFileName(title));
    const made = await withProgress("Making the Forge copy…", () => client.call("rvt_make_forge_copy", { variant: file, title, output }));
    OverviewPanel.refreshAll();
    app.refreshTrees();
    const choice = await vscode.window.showInformationMessage(
      `Made ${path.basename(made.path)}. It's a separate gametype now: builds of the original don't change it. To test in Forge, hot reload this one while in a Forge game.`,
      "Hot Reload It",
      "Open Overview",
    );
    if (choice === "Hot Reload It") await vscode.commands.executeCommand("reachWorkshop.hotReload", vscode.Uri.file(made.path));
    else if (choice === "Open Overview") OverviewPanel.show(app, made.path, "gametype");
    return made;
  });

  cmd("reachWorkshop.repair", async (target) => {
    const file = await fileFrom(target, target && target.kind);
    if (!file) return;
    const plan = await app.client().call("mcc_repair_file", { path: file, dry_run: true });
    const before = (plan.problems_before || []).join("\n");
    if (!(plan.problems_before || []).length) {
      vscode.window.showInformationMessage(`${path.basename(file)} has no damage to repair.`);
      return;
    }
    const delta = plan.size_after - plan.size_before;
    const ok = await vscode.window.showWarningMessage(
      `Repair ${path.basename(file)}?`,
      { modal: true, detail: `${before}\n\nThe repair moves the end-of-file marker back into place (${delta >= 0 ? "+" : ""}${delta} bytes). The file is backed up first, and Backups can undo it.` },
      "Repair",
    );
    if (ok !== "Repair") return;
    const r = await app.client().call("mcc_repair_file", { path: file });
    OverviewPanel.refreshAll();
    app.refreshTrees();
    vscode.window.showInformationMessage(`Repaired ${path.basename(file)}.${r.checked_with_rvt ? " " + r.checked_with_rvt + "." : ""}`);
  });

  cmd("reachWorkshop.installToMcc", async (target) => {
    const file = await fileFrom(target, "gametype");
    if (!file) return;
    let suggested = path.basename(file);
    try {
      const s = await app.client().call("mcc_read_strings", { path: file });
      if (s.title) suggested = projects.safeName(s.title) + ".bin";
    } catch {
      /* keep the file's own name */
    }
    const name = await vscode.window.showInputBox({ title: "Copy to Saved (My Files)", prompt: "File name in your MCC Local Files (GameType folder). Only Saved files can be uploaded to File Share. Named after the title, it sorts where you'd expect in MCC.", value: suggested });
    if (!name) return;
    let r;
    try {
      r = await app.client().call("rvt_install_gametype", { variant: file, file_name: name });
    } catch (e) {
      if (!(e instanceof ToolError) || !/already exists/.test(e.message)) throw e;
      const ok = await vscode.window.showWarningMessage(`${name} is already in MCC's saved gametypes. Replace it?`, { modal: true, detail: "The current file is backed up first." }, "Replace");
      if (ok !== "Replace") return;
      r = await app.client().call("rvt_install_gametype", { variant: file, file_name: name, overwrite: true });
    }
    app.refreshTrees();
    const ar = await alphabetize.auto(app);
    vscode.window.showInformationMessage(`Copied to ${alphabetize.renamedPath(r.installed, ar)}.`);
  });

  // Link a script to a gametype. mode "new" goes straight to making a new gametype. Picking an
  // existing one links to it and builds over it; only a new gametype asks where it should go.
  const linkScript = async (target, mode) => {
    let editor = vscode.window.activeTextEditor;
    if (target && target.scriptPath) editor = await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(target.scriptPath));
    if (!editor || editor.document.uri.scheme !== "file") {
      vscode.window.showInformationMessage("Open the script file you want to link first.");
      return;
    }
    const script = editor.document.uri.fsPath;
    const dir = path.dirname(script);
    const stem = projects.safeName(path.basename(script).replace(/\.[^.]+$/, ""));
    const view = gametypesView;
    const folderOf = async (location) => {
      try {
        return (await view.listing(location)).folder;
      } catch {
        return null; // not on this PC
      }
    };
    const [savedFolder, builtInFolder] = await Promise.all([folderOf("saved"), folderOf("built_in")]);
    const newTargets = [];
    if (builtInFolder) {
      newTargets.push({ location: "built_in", folder: builtInFolder, label: "Built-in", detail: "Shows up in-game after refreshing the menu, without restarting MCC: best while testing." });
    }
    if (savedFolder) {
      newTargets.push({ location: "saved", folder: savedFolder, label: "Saved (My Files)", detail: "Only Saved files can be uploaded to File Share. MCC shows new Saved files after a restart." });
    }
    newTargets.push(
      { folder: dir, label: "Next to the script", detail: `In ${dir}. Not in MCC's menus: test it with hot reload.` },
      { label: "Custom location…", detail: "Pick a folder.", custom: true },
    );

    // Every gametype except Recents, with which ones other scripts already build from or into.
    const [candidates, found] = await withProgress("Finding gametypes…", async () => [
      (await allFiles(app)).filter((f) => f.kind === "gametype" && f.location !== "recents" && !f.info.error),
      await app.findProjects(),
    ]);
    const linkedTo = (file) =>
      found
        .filter((p) => p.project && !projects.samePath(p.project.script, script) && (projects.samePath(p.project.variant, file) || projects.samePath(p.project.output, file)))
        .map((p) => path.basename(p.project.script));
    const ranked = projects.rankGametypes(script, candidates);
    const toItem = (c) => {
      const links = linkedTo(c.info.path);
      return {
        label: `$(game) ${c.info.title || c.info.file_name}`,
        description: `${c.locationLabel} · ${c.info.file_name}`,
        detail: c.info.protected ? "MCC's own gametype: makes a new one from it" : links.length ? `$(link) Already linked to ${links.join(", ")}` : undefined,
        candidate: c,
        linked: links.length > 0,
      };
    };
    const sep = (label) => ({ label, kind: vscode.QuickPickItemKind.Separator });
    const browseItem = { label: "$(folder-opened) Browse…", detail: "Any gametype (.bin) on this PC", browse: true, alwaysShow: true };
    /** Best matches (not linked yet first), then your other gametypes, then stock ones. */
    const gametypeItems = () => {
      const scored = ranked.filter((c) => c.score > 0 && !c.info.protected).map(toItem);
      const best = [...scored.filter((i) => !i.linked), ...scored.filter((i) => i.linked)].slice(0, 8);
      const bestSet = new Set(best.map((i) => i.candidate));
      const yours = ranked.filter((c) => !bestSet.has(c) && !c.info.protected).sort((x, y) => byTitle(x.info, y.info)).map(toItem);
      const stock = ranked.filter((c) => c.info.protected).sort((x, y) => byTitle(x.info, y.info)).map(toItem);
      const out = [];
      if (best.length) out.push(sep("Best matches"), ...best);
      if (yours.length) out.push(sep(best.length ? "Your other gametypes" : "Your gametypes"), ...yours);
      if (stock.length) out.push(sep("Stock MCC gametypes"), ...stock);
      return out;
    };
    const pickGametype = (items, title, placeHolder) =>
      vscode.window.showQuickPick(items, { title, placeHolder, matchOnDescription: true, ignoreFocusOut: true });
    const titleOf = async (file) => {
      try {
        return (await app.client().call("mcc_read_strings", { path: file })).title || "";
      } catch {
        return "";
      }
    };
    /** Asks for the new gametype's title. It's created (a copy of `base`) only after the last question is answered. */
    const newGametype = async (where, base, baseTitle, extra = {}) => {
      const suggested = baseTitle === null ? "" : baseTitle || stem;
      const title = await vscode.window.showInputBox({
        title: `Title for the new gametype (${where.label})`,
        prompt: "Shown in MCC's menus. The file gets the same name, so your list stays in order.",
        placeHolder: "For example: My Gametype Test",
        value: suggested,
        valueSelection: [0, suggested.length],
        ignoreFocusOut: true,
        validateInput: (v) => {
          const t = v.trim();
          if (!t) return "Enter a title";
          if (t.length > 127) return "Titles can be at most 127 characters";
          const name = projects.titleFileName(t);
          if (!name) return "Use at least one letter or number";
          const taken = projects.nameTaken(where.folder, name);
          if (taken) return `That folder already has ${taken}. Pick another title, or pick that gametype from the list instead.`;
          if (t.length > 32) return { message: "MCC menus show about 32 characters; the rest is cut off.", severity: vscode.InputBoxValidationSeverity.Warning };
          return null;
        },
      });
      if (!title) return null;
      return { where, base, baseName: baseTitle || path.basename(base), title: title.trim(), ...extra };
    };
    const create = async (pending) => {
      const r = await withProgress(`Creating ${pending.title}…`, () =>
        app.client().call("rvt_new_gametype", {
          base: pending.base,
          name: pending.title,
          title: pending.title,
          ...(pending.where.location ? { location: pending.where.location } : { folder: pending.where.folder }),
          ...(pending.description !== undefined ? { description: pending.description } : {}),
        }),
      );
      gametypesView.refresh();
      return r.path;
    };
    /** Where the new gametype goes, what it starts from (asked unless `base` is given), and its title. */
    const newGametypeFlow = async (base, baseTitle) => {
      const pick = await vscode.window.showQuickPick(
        newTargets.map((t) => ({ label: `$(${t.custom ? "folder-opened" : "new-file"}) ${t.label}`, detail: t.detail, target: t })),
        { title: "Where should the new gametype go?", ignoreFocusOut: true },
      );
      if (!pick) return null;
      let where = pick.target;
      if (where.custom) {
        const folder = await vscode.window.showOpenDialog({ canSelectFiles: false, canSelectFolders: true, canSelectMany: false, defaultUri: vscode.Uri.file(dir), openLabel: "Put It Here", title: "Folder for the new gametype" });
        if (!folder) return null;
        where = { folder: folder[0].fsPath, label: path.basename(folder[0].fsPath) || folder[0].fsPath };
      }
      if (base) return newGametype(where, base, baseTitle);
      // Default settings first, then Browse, then every gametype (best matches first).
      const defaultBase = defaultGametype(builtInFolder);
      const defaultItem = defaultBase && {
        label: "$(file-add) Default settings",
        description: `${path.basename(defaultBase)}, MCC's stock ${/^slayer_054\.bin$/i.test(path.basename(defaultBase)) ? "Slayer" : "gametype"}`,
        detail: "The game's default custom game settings, on every map. Slayer's own options and labels are left out, and your script gets the options, traits, widgets and labels it uses.",
        defaultBase,
        alwaysShow: true,
      };
      const chosen = await pickGametype(
        [sep("Start fresh, or browse"), ...(defaultItem ? [defaultItem] : []), browseItem, ...gametypeItems()],
        `New gametype (${where.label}): start from which gametype?`,
        "Default settings, or type to search. Its settings and map support are copied; your script replaces its script on every build.",
      );
      if (!chosen) return null;
      if (chosen.defaultBase) return newGametype(where, chosen.defaultBase, null, { description: "", baseName: "Default settings", clear: true });
      if (chosen.browse) {
        base = await pickFile("gametype", "Gametype to start from");
        if (!base) return null;
        baseTitle = await titleOf(base);
      } else {
        base = chosen.candidate.info.path;
        baseTitle = chosen.candidate.info.title;
      }
      return newGametype(where, base, baseTitle);
    };

    let variant;
    let output;
    let pending = null; // a new gametype to create at the end
    if (mode === "new") {
      pending = await newGametypeFlow();
      if (!pending) return;
    } else {
      const newItem = { label: "$(new-file) New gametype…", detail: "Choose where it goes and what it starts from.", newGametype: true, alwaysShow: true };
      const chosen = await pickGametype(
        [sep("New"), newItem, sep("Existing: builds save over it"), browseItem, ...gametypeItems()],
        `Which gametype does ${path.basename(script)} build into?`,
        "Type to search. The script in it is replaced; its settings, title and description are kept.",
      );
      if (!chosen) return;
      if (chosen.newGametype) {
        pending = await newGametypeFlow();
        if (!pending) return;
      } else {
        const file = chosen.browse ? await pickFile("gametype", "Gametype to build into") : chosen.candidate.info.path;
        if (!file) return;
        const known = candidates.find((c) => projects.samePath(c.info.path, file));
        if (known && known.info.protected) {
          // MCC's own gametypes can't be built over, so this one is only the start of a new one.
          pending = await newGametypeFlow(file, known.info.title);
          if (!pending) return;
        } else {
          variant = output = file;
        }
      }
    }

    // A script can only use the options, player traits, stats, HUD widgets and Forge labels its gametype defines (in RVT
    // they live in the gametype; the code refers to them by number or name). A new gametype gets what the script needs:
    // copied from the best-matching gametype the script already compiles into, else blank placeholders. An existing
    // gametype is only checked. (Inline-ifs off here: action limits depend on a setting the build applies.)
    let problems = null;
    let fit = null;
    const kinds = { options: ["option", "options"], traits: ["player trait set", "player trait sets"], stats: ["stat", "stats"], widgets: ["HUD widget", "HUD widgets"], forge_labels: ["Forge label", "Forge labels"] };
    const describeAdded = (added) =>
      Object.entries(kinds)
        .filter(([k]) => added[k])
        .map(([k, [one, many]]) => `${added[k]} ${added[k] === 1 ? one : many}`)
        .join(", ");
    if (pending) {
      const donors = ranked
        .filter((c) => c.score > 0 && !c.info.protected && !projects.samePath(c.info.path, pending.base))
        .slice(0, 5)
        .map((c) => c.info.path);
      try {
        fit = await withProgress(`Checking what ${path.basename(script)} needs…`, () =>
          app.client().call("rvt_fit_script", { variant: pending.base, script_file: script, donors, clear: !!pending.clear, check_only: true }),
        );
      } catch (e) {
        if (!(e instanceof ToolError) || !e.details || !e.details.compile) throw e;
        problems = e.details.compile.errors || [];
      }
    } else {
      try {
        await withProgress(`Checking that ${path.basename(script)} compiles into ${path.basename(variant)}…`, () =>
          app.client().call("rvt_compile", { variant, script_file: script, check_only: true, inline_ifs: false }),
        );
      } catch (e) {
        if (!(e instanceof ToolError) || !e.details || !e.details.compile) throw e;
        problems = e.details.compile.errors || [];
      }
    }
    if (problems) {
      const lines = problems.slice(0, 4).map((x) => `Line ${x.line}: ${String(x.message).replace(/^Failed to compile the context for this function call\. /, "")}`);
      const more = problems.length > 4 ? `\n…and ${problems.length - 4} more.` : "";
      const why = pending
        ? "It doesn't compile even with every option, trait, stat, widget and label it uses filled in, so these look like mistakes in the script itself."
        : "A script can only use the options, player traits, stats, HUD widgets and Forge labels its gametype defines. Pick the gametype it was " +
          "written for, or make a new gametype (New gametype… at the top of the list), which fills those in for you. Mistakes in the script itself show up here too.";
      const choice = await vscode.window.showWarningMessage(
        `${path.basename(script)} doesn't compile into ${pending ? pending.baseName : path.basename(variant)}.`,
        { modal: true, detail: `${lines.join("\n")}${more}\n\n${why}` },
        "Pick Another Gametype",
        "Link Anyway",
      );
      if (choice === "Pick Another Gametype") return linkScript(target, mode);
      if (choice !== "Link Anyway") return;
    }

    // The settings live in a file next to the script, applied on every build (like New Project), so Edit Settings,
    // the AI tools and diffs all see the same text.
    const settingsFile = path.join(dir, stem + projects.SETTINGS_SUFFIX);
    let fitNote = "";
    if (pending) {
      variant = output = await create(pending);
      if (fit && fit.source !== "as_is") {
        await withProgress("Adding what the script needs…", () =>
          app.client().call("rvt_fit_script", { variant, script_file: script, donors: fit.donor ? [fit.donor] : [], clear: !!pending.clear }),
        );
        const donor = fit.donor && candidates.find((c) => projects.samePath(c.info.path, fit.donor));
        if (fit.source === "donor") {
          fitNote = ` Its options, player traits, stats, HUD widgets and Forge labels were copied from ${donor ? donor.info.title || donor.info.file_name : path.basename(fit.donor)}.`;
        } else if (fit.source === "placeholders") {
          fitNote = ` Added blank ${describeAdded(fit.added)} for the script to use; name them in Edit Settings.`;
        }
        gametypesView.refresh();
      }
    }
    if (!fs.existsSync(settingsFile)) {
      await withProgress("Exporting settings…", () => app.client().call("rvt_get_settings", { variant, save_to: settingsFile }));
    }
    const settings = settingsFile;

    const project = projects.link({ script, variant, output, settings });
    app.invalidateProjects();
    projectsView.refresh();
    if (!isScript(editor.document)) await vscode.languages.setTextDocumentLanguage(editor.document, "megalo");
    updateStatusBar(app);
    const doc = await vscode.workspace.openTextDocument(project.file);
    await vscode.window.showTextDocument(doc, { preview: true, viewColumn: vscode.ViewColumn.Beside });
    Promise.resolve(
      vscode.window.showInformationMessage(
        `Linked. Builds ${pending ? "go to" : "save over"} ${project.output}${pending ? "" : " (backed up each time)"}${project.settings ? ` and apply ${path.basename(project.settings)}` : ""}.${fitNote} ` +
          `You can change this in ${path.basename(project.file)}. F5 builds and hot reloads.`,
        "Edit Settings",
      ),
    ).then((choice) => choice === "Edit Settings" && vscode.commands.executeCommand("reachWorkshop.editSettings", { projectFile: project.file }));
  };
  cmd("reachWorkshop.linkScript", (target) => linkScript(target, null));
  cmd("reachWorkshop.linkScriptToNew", (target) => linkScript(target, "new"));

  /**
   * Offers to link scripts that sit next to a gametype of the same name, for example ones an AI made. Asked once per
   * script; after that they're still in the Projects view, with a Link button.
   */
  const offerLinks = async () => {
    if (!app.toolsFolder()) return null;
    const KEY = "reachWorkshop.linkOffered";
    const asked = context.globalState.get(KEY, []);
    const linked = (await app.findProjects()).filter((p) => p.project).map((p) => p.project.script);
    const pairs = (await projectsView.unlinkedScripts(linked))
      .map((script) => ({ script, variant: projects.neighbourGametype(script) }))
      .filter((p) => p.variant && !asked.includes(p.script.toLowerCase()));
    if (!pairs.length) return null;
    await context.globalState.update(KEY, [...asked, ...pairs.map((p) => p.script.toLowerCase())].slice(-500));
    const one = pairs.length === 1 ? pairs[0] : null;
    const names = pairs.slice(0, 3).map((p) => path.basename(p.script)).join(", ") + (pairs.length > 3 ? "…" : "");
    const choice = one
      ? await vscode.window.showInformationMessage(
          `${path.basename(one.script)} isn't linked to ${path.basename(one.variant)} yet. Link them, to build and hot reload from here?`,
          "Link",
          "Pick Another Gametype…",
        )
      : await vscode.window.showInformationMessage(`${pairs.length} scripts aren't linked to the gametypes next to them yet: ${names}. Link them, to build and hot reload from here?`, "Link All");
    if (one && choice === "Pick Another Gametype…") return linkScript({ scriptPath: one.script }, null);
    if (!choice) return null;
    const made = await withProgress(one ? `Linking ${path.basename(one.script)}…` : `Linking ${pairs.length} scripts…`, async () => {
      const out = [];
      for (const p of pairs) {
        try {
          out.push(await app.client().call("rvt_create_project", { variant: p.variant, script_file: p.script }));
        } catch (e) {
          out.push({ script: p.script, error: errorText(e) });
        }
      }
      return out;
    });
    app.invalidateProjects();
    projectsView.refresh();
    updateStatusBar(app);
    const bad = made.filter((r) => r.error || !r.compiles);
    if (bad.length) {
      const what = bad.map((r) => `${path.basename(r.script)}: ${r.error || "linked, but it doesn't compile into that gametype"}`).join("; ");
      vscode.window.showWarningMessage(`${what}. Build shows the errors.`);
    } else {
      vscode.window.showInformationMessage(`Linked. ${made.length === 1 ? "It's" : "They're"} under Projects now. F5 in the script builds and hot reloads.`);
    }
    return made;
  };

  cmd("reachWorkshop.getStarted", async () => {
    await vscode.commands.executeCommand("workbench.action.openWalkthrough", `${context.extension.id}#start`, false);
    setTimeout(() => app.checkGuideSteps(true), 1000);
  });

  // Goes back to an earlier build of a project: its gametype, with the script and settings it was made from.
  cmd("reachWorkshop.restoreBuild", async (target) => {
    const project = await resolveProject(app, target);
    if (!project) return undefined;
    await saveIfDirty(project.script); // so they're in the backup that undoes this
    if (project.settings) await saveIfDirty(project.settings);
    const res = await app.client().call("mcc_list_backups", { script: project.script, output: project.output, limit: 100 });
    const differs = (b) => Object.entries(b.copies || {}).some(([file, copy]) => {
      try {
        return [project.script, project.settings].some((f) => f && projects.samePath(f, file)) && !fs.readFileSync(file).equals(fs.readFileSync(copy));
      } catch {
        return true; // gone, so there's something to bring back
      }
    });
    const compare = { iconPath: new vscode.ThemeIcon("diff"), tooltip: "Compare its script with yours" };
    const items = [];
    if (res.last_build && differs(res.last_build)) {
      items.push({ label: "$(discard) Undo changes since the last build", description: when(res.last_build.created), detail: "Only the script and settings. The gametype stays.", backup: res.last_build, buttons: [compare] });
    }
    if (res.builds.length) items.push({ label: "Earlier builds", kind: vscode.QuickPickItemKind.Separator });
    for (const b of res.builds) {
      items.push({ label: `$(history) ${when(b.created)}`, description: b.build ? "gametype, script and settings" : "gametype only", backup: b, buttons: b.build ? [compare] : [] });
    }
    if (!items.length) {
      vscode.window.showInformationMessage(`${project.name} has no earlier builds yet. Every build from now on can be restored.`);
      return undefined;
    }
    const chosen = await pickBuild(items, project);
    if (!chosen) return undefined;
    const r = await app.client().call("mcc_restore_backup", { backup_id: chosen.backup.id, output: project.output });
    const after = () => {
      app.lastResult.delete(path.resolve(project.script).toLowerCase());
      updateStatusBar(app);
      OverviewPanel.refreshAll();
      app.refreshTrees();
    };
    after();
    vscode.window.showInformationMessage(`Restored ${r.restored.map((f) => path.basename(f)).join(", ")}.`, "Undo").then(
      guard(app, async (choice) => {
        if (choice !== "Undo") return;
        await app.client().call("mcc_restore_backup", { backup_id: r.backup_of_state_before_restore });
        after();
        vscode.window.showInformationMessage("Everything is back as it was.");
      }),
    );
    return r;
  });

  cmd("reachWorkshop.restoreBackup", async (item) => {
    const b = item && item.backup;
    if (!b) return;
    const ok = await vscode.window.showWarningMessage(
      `Restore the backup from ${b.created}?`,
      { modal: true, detail: `${b.operation}\n${b.files.join("\n")}\n\nThe current files are backed up first, so this can be undone too.` },
      "Restore",
    );
    if (ok !== "Restore") return;
    await app.client().call("mcc_restore_backup", { backup_id: b.id });
    OverviewPanel.refreshAll();
    app.refreshTrees();
    vscode.window.showInformationMessage("Backup restored.");
  });

  cmd("reachWorkshop.revealFile", (target) => {
    const file = (target && target.folderPath) || (target && target.project ? target.project.file : targetPath(target));
    if (file) vscode.commands.executeCommand("revealFileInOS", vscode.Uri.file(file));
  });

  cmd("reachWorkshop.setUpAiAccess", async () => {
    const wsf = vscode.workspace.workspaceFolders && vscode.workspace.workspaceFolders[0];
    if (!wsf) {
      vscode.window.showInformationMessage("Open a folder first.");
      return;
    }
    const exe = app.server();
    const file = path.join(wsf.uri.fsPath, ".mcp.json");
    let data = {};
    if (fs.existsSync(file)) {
      try {
        data = JSON.parse(fs.readFileSync(file, "utf8"));
      } catch {
        vscode.window.showErrorMessage(`${file} isn't valid JSON, so it wasn't changed.`);
        return;
      }
    }
    data.mcpServers = data.mcpServers || {};
    const servers = Object.entries(data.mcpServers);
    if (servers.some(([, s]) => typeof s.command === "string" && projects.samePath(s.command, exe))) {
      vscode.window.showInformationMessage(`${path.basename(file)} already gives AI agents the Reach tools.`);
      return;
    }
    // One that starts the tools with Python, as before 0.5.0, is replaced.
    const old = servers.find(([, s]) => Array.isArray(s.args) && s.args.some((a) => /[\\/]mcp[\\/]rvt_mcp_server\.py$/.test(a)));
    data.mcpServers[old ? old[0] : "rvt"] = { command: exe.split(path.sep).join("/"), args: [] };
    fs.writeFileSync(file, JSON.stringify(data, null, 2) + "\n", "utf8");
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(file));
    vscode.window.showInformationMessage(
      "Added the Reach tools to .mcp.json, so Claude Code (and other agents that read it) can use them in this folder. VS Code's own chat agent gets them from this extension already.",
    );
  });

  cmd("reachWorkshop.refreshSchema", () => withProgress("Reading the settings description from ReachVariantTool…", () => refreshSchema(app)));

  // Megalo in .lua files, and scripts that belong to a project.
  const maybeMegalo = async (doc) => {
    if (doc.uri.scheme !== "file" || isScript(doc)) return;
    if (doc.languageId === "lua" || doc.languageId === "plaintext") {
      if (/\.rvt$/i.test(doc.uri.fsPath)) return void (await vscode.languages.setTextDocumentLanguage(doc, "megalo"));
      const linked = await app.projectForScript(doc.uri.fsPath);
      if (linked || (app.config().get("detectMegaloInLua") && MEGALO_HINT.test(doc.getText(new vscode.Range(0, 0, 400, 0))))) {
        await vscode.languages.setTextDocumentLanguage(doc, "megalo");
      }
    }
  };
  vscode.workspace.textDocuments.forEach(maybeMegalo);
  context.subscriptions.push(
    // VS Code opens a .lua script as Lua first. Once it's ours (which counts as opening it again), it gets its buttons.
    vscode.workspace.onDidOpenTextDocument(async (doc) => {
      await maybeMegalo(doc);
      const active = vscode.window.activeTextEditor;
      if (active && active.document === doc && isScript(doc)) await updateStatusBar(app);
    }),
    vscode.window.onDidChangeActiveTextEditor(() => updateStatusBar(app)),
    vscode.workspace.onDidSaveTextDocument((doc) => {
      if (!app.config().get("checkOnSave")) return;
      const run = async () => {
        if (isScript(doc)) return checkScript(app, doc, { quiet: true });
        const project = await app.projectForSettings(doc.uri.fsPath);
        if (project && fs.existsSync(project.script)) return checkScript(app, await vscode.workspace.openTextDocument(project.script), { quiet: true });
      };
      const key = doc.uri.toString();
      clearTimeout(app.checkTimers.get(key));
      app.checkTimers.set(key, setTimeout(() => run().catch((e) => app.log.error(errorText(e))), 150));
    }),
    vscode.workspace.onDidChangeConfiguration((e) => {
      if (e.affectsConfiguration("reachWorkshop.toolsFolder")) app.refreshTrees();
      else if (e.affectsConfiguration("reachWorkshop.excludeFolders")) {
        gametypesView.refresh();
        mapsView.refresh();
      }
    }),
  );

  const projectWatcher = vscode.workspace.createFileSystemWatcher("**/*" + projects.PROJECT_SUFFIX);
  const onProjects = () => {
    app.invalidateProjects();
    projectsView.refresh();
    updateStatusBar(app);
  };
  projectWatcher.onDidCreate(onProjects);
  projectWatcher.onDidChange(onProjects);
  projectWatcher.onDidDelete(onProjects);
  let filesTimer;
  const fileWatcher = vscode.workspace.createFileSystemWatcher("**/*.{bin,mvar}");
  const onFiles = () => {
    clearTimeout(filesTimer);
    filesTimer = setTimeout(() => {
      gametypesView.refresh();
      mapsView.refresh();
    }, 500);
  };
  fileWatcher.onDidCreate(onFiles);
  fileWatcher.onDidDelete(onFiles);
  const scriptWatcher = vscode.workspace.createFileSystemWatcher("**/*.{megalo,rvt,lua}");
  scriptWatcher.onDidCreate(() => projectsView.refresh());
  scriptWatcher.onDidDelete(() => projectsView.refresh());
  context.subscriptions.push(projectWatcher, fileWatcher, scriptWatcher);

  // The same tools, for VS Code's own chat agent.
  if (vscode.lm && typeof vscode.lm.registerMcpServerDefinitionProvider === "function" && vscode.McpStdioServerDefinition) {
    const changed = new vscode.EventEmitter();
    context.subscriptions.push(
      changed,
      vscode.lm.registerMcpServerDefinitionProvider("reachWorkshop.tools", {
        onDidChangeMcpServerDefinitions: changed.event,
        provideMcpServerDefinitions: async () => {
          try {
            return [new vscode.McpStdioServerDefinition("Reach Workshop (ReachVariantTool)", app.server(), [], {}, context.extension.packageJSON.version)];
          } catch {
            return [];
          }
        },
      }),
      vscode.workspace.onDidChangeConfiguration((e) => {
        if (e.affectsConfiguration("reachWorkshop")) changed.fire();
      }),
    );
  }

  // Adding a folder to a window can restart every extension instead of sending this event, so it's also done at startup.
  const offerLinksSoon = () => setTimeout(() => offerLinks().catch((e) => app.log.warn(`Offering to link scripts: ${errorText(e)}`)), 2500);
  context.subscriptions.push(
    vscode.workspace.onDidChangeWorkspaceFolders((e) => {
      app.refreshTrees();
      if (e.added.length) offerLinksSoon();
    }),
  );
  offerLinksSoon();

  // For the guide's first two steps. (Without a saved workspace, VS Code forgets a window's folders once another one is opened in it.)
  const guideSteps = {
    "reachWorkshop.hasFolder": () => (vscode.workspace.workspaceFolders || []).some((f) => !projects.samePath(f.uri.fsPath, app.toolsFolder() || "")), // one of their own
    "reachWorkshop.workspaceSaved": () => !!vscode.workspace.workspaceFile && vscode.workspace.workspaceFile.scheme !== "untitled",
  };
  // Not before the guide is open: VS Code never checks off a step whose context was already true when it loaded the guide.
  let guideOpened = false;
  app.checkGuideSteps = (opened) => {
    guideOpened = guideOpened || !!opened;
    if (guideOpened) for (const [key, done] of Object.entries(guideSteps)) vscode.commands.executeCommand("setContext", key, done());
  };
  context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders(() => app.checkGuideSteps()));
  // Until the open folders have a project, VS Code opens with the sidebar and the guide.
  const firstRun = async () => {
    if (context.extensionMode === vscode.ExtensionMode.Test) return;
    if ((await app.findProjects()).some((p) => p.project)) return;
    await vscode.commands.executeCommand("workbench.view.extension.reachWorkshop");
    await vscode.commands.executeCommand("reachWorkshop.getStarted");
  };
  setTimeout(() => firstRun().catch((e) => app.log.warn(`Opening the guide: ${errorText(e)}`)), 1500);

  const checkForUpdate = async (opts) => {
    if (!app.config().get("checkForUpdates")) return;
    const current = context.extension.packageJSON.version;
    const found = await updates.due(context.globalState, current, opts);
    if (!found) return;
    if (updates.installed(context.extension, found.name)) {
      const reload = await vscode.window.showInformationMessage(`Reach Workshop ${found.name} is installed. Reload VS Code to use it.`, "Reload");
      if (reload) await vscode.commands.executeCommand("workbench.action.reloadWindow");
      return;
    }
    const folder = app.toolsFolder();
    const setup = folder && fs.existsSync(path.join(folder, "setup.cmd"));
    const pick = await vscode.window.showInformationMessage(`Reach Workshop ${found.name} is out. You have ${current}.`, ...(setup ? ["Update"] : []), "What's New");
    if (pick === "What's New") await vscode.env.openExternal(vscode.Uri.parse(found.url));
    if (pick === "Update") app.runSetup("Update Reach Workshop");
  };
  if (context.extensionMode !== vscode.ExtensionMode.Test) {
    const check = () => checkForUpdate().catch((e) => app.log.info(`Checking for a new version: ${errorText(e)}`));
    setTimeout(check, 5000);
    // For a VS Code that stays open for days. It asks GitHub once a day, however often this runs.
    const hourly = setInterval(check, 60 * 60 * 1000);
    context.subscriptions.push({ dispose: () => clearInterval(hourly) });
  }

  updateStatusBar(app);
  if (app.toolsFolder()) {
    setTimeout(() => {
      const go = app.config().get("autoAlphabetize") === true ? alphabetize.auto(app) : alphabetize.askOnce(app);
      Promise.resolve(go).catch((e) => app.log.warn(`Alphabetize at startup: ${errorText(e)}`));
    }, 2000);
  }
  return { app, offerLinks, checkForUpdate, refreshSchema: (opts) => refreshSchema(app, opts), allFiles: () => allFiles(app) };
}

function deactivate() {}

module.exports = { activate, deactivate };
