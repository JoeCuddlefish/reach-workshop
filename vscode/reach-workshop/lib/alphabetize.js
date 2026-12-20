// Alphabetize: rename map and gametype files in MCC's Saved and Built-in folders to their titles,
// because MCC lists them by file name. Runs once from a command (with a preview), or automatically.
"use strict";
const vscode = require("vscode");
const path = require("path");
const projects = require("./project");

const SCOPES = [
  { id: "saved-gametypes", label: "Saved gametypes", kind: "gametype", location: "saved" },
  { id: "saved-maps", label: "Saved maps", kind: "map", location: "saved" },
  { id: "built_in-gametypes", label: "Built-in gametypes", kind: "gametype", location: "built_in", note: "your own files only: stock files are never renamed" },
  { id: "built_in-maps", label: "Built-in maps", kind: "map", location: "built_in", note: "your own files only: stock files are never renamed" },
];
const ALL_SCOPES = SCOPES.map((s) => s.id);

/** The folders for the given scope ids that exist on this PC: [{scope, folder}]. */
async function scopeFolders(app, ids) {
  const out = [];
  for (const scope of SCOPES.filter((s) => ids.includes(s.id))) {
    try {
      const res = await app.filesViews[scope.kind].listing(scope.location);
      if (res && res.folder) out.push({ scope, folder: res.folder });
    } catch {
      /* that folder isn't on this PC */
    }
  }
  return out;
}

function configuredScopes(app) {
  const ids = app.config().get("alphabetizeFolders");
  return Array.isArray(ids) ? ids.filter((id) => ALL_SCOPES.includes(id)) : ALL_SCOPES;
}

/** After files were renamed: point linked projects at the new names, log it, refresh the views. Returns how many projects changed. */
async function afterRenames(app, result) {
  const renames = result.renames || [];
  for (const r of renames) app.log.info(`Alphabetize: ${r.from_path} -> ${r.to}`);
  let changed = 0;
  for (const { file, project } of await app.findProjects()) {
    if (!project) continue;
    try {
      if (projects.retarget(file, renames)) {
        changed++;
        app.log.info(`Alphabetize: updated ${file}`);
      }
    } catch (e) {
      app.log.warn(`Alphabetize: couldn't update ${file}: ${e.message}`);
    }
  }
  app.invalidateProjects();
  app.refreshTrees();
  if (app.onFilesRenamed) app.onFilesRenamed(renames);
  return changed;
}

function undoButton(app, result, text) {
  vscode.window.showInformationMessage(text, "Undo", "Show List").then(async (choice) => {
    if (choice === "Undo") {
      await app.client().call("mcc_restore_backup", { backup_id: result.backup });
      // Point projects back at the old names too.
      await afterRenames(app, { renames: result.renames.map((r) => ({ ...r, from_path: r.to_path, to_path: r.from_path, to: r.from })) });
      vscode.window.showInformationMessage(`Undone: ${result.renamed} file(s) have their old names again.`);
    } else if (choice === "Show List") {
      app.log.show();
    }
  });
}

/**
 * The Alphabetize command: pick folders (checkboxes), preview the renames, then rename.
 * `opts.folders` + `opts.confirm` skip the questions (tests).
 */
async function run(app, opts = {}) {
  let folders;
  if (opts.folders) {
    folders = opts.folders;
  } else {
    const all = await scopeFolders(app, ALL_SCOPES);
    if (!all.length) {
      vscode.window.showWarningMessage("MCC's Saved and Built-in folders weren't found on this PC.");
      return;
    }
    const preview = await app.client().call("mcc_alphabetize", { locations: [], folders: all.map((a) => a.folder), dry_run: true });
    const count = (folder) => preview.renames.filter((r) => projects.samePath(r.folder, folder)).length;
    const chosenNow = configuredScopes(app);
    const picks = await vscode.window.showQuickPick(
      all.map((a) => ({
        label: a.scope.label,
        description: `${count(a.folder)} to rename${a.scope.note ? ` · ${a.scope.note}` : ""}`,
        detail: a.folder,
        picked: chosenNow.includes(a.scope.id),
        entry: a,
      })),
      { title: "Rename files to match their titles: which folders?", placeHolder: "MCC lists maps and gametypes by file name. Recents and stock files are never renamed.", canPickMany: true, ignoreFocusOut: true },
    );
    if (!picks) return;
    await app.config().update("alphabetizeFolders", picks.map((p) => p.entry.scope.id), vscode.ConfigurationTarget.Global);
    folders = picks.map((p) => p.entry.folder);
    if (!folders.length) return;
  }

  const plan = await app.client().call("mcc_alphabetize", { locations: [], folders, dry_run: true });
  const wasAsked = app.config().get("autoAlphabetize") === null || app.config().get("autoAlphabetize") === undefined;
  if (!plan.renames.length) {
    if (!opts.confirm) {
      vscode.window.showInformationMessage("Every file in those folders is already named after its title.", "Turn On Auto").then((c) => {
        if (c) app.config().update("autoAlphabetize", true, vscode.ConfigurationTarget.Global);
      });
    }
    return { renamed: 0, renames: [] };
  }
  let auto = false;
  if (!opts.confirm) {
    const lines = plan.renames.slice(0, 30).map((r) => `${path.basename(path.dirname(r.from_path))}: ${r.from}  →  ${r.to}`);
    if (plan.renames.length > 30) lines.push(`…and ${plan.renames.length - 30} more`);
    const once = `Rename ${plan.renames.length} File${plan.renames.length === 1 ? "" : "s"}`;
    const always = "Rename and Turn On Auto";
    const choice = await vscode.window.showWarningMessage(
      `Rename ${plan.renames.length} file(s) to match their titles?`,
      {
        modal: true,
        detail: `${lines.join("\n")}\n\nEvery rename is backed up and can be undone from Backups. Linked projects are updated to the new names.\n\n"${always}" also renames automatically from now on: when VS Code opens, when you refresh, and after you build, copy or retitle into MCC. Turn it off any time with the reachWorkshop.autoAlphabetize setting.`,
      },
      once,
      always,
    );
    if (!choice) return;
    auto = choice === always;
  }
  const result = await app.client().call("mcc_alphabetize", { locations: [], folders, dry_run: false });
  if (auto) await app.config().update("autoAlphabetize", true, vscode.ConfigurationTarget.Global);
  else if (wasAsked && !opts.confirm) await app.config().update("autoAlphabetize", false, vscode.ConfigurationTarget.Global);
  const changed = await afterRenames(app, result);
  if (!opts.confirm) undoButton(app, result, `Renamed ${result.renamed} file(s) to match their titles${changed ? ` and updated ${changed} linked project(s)` : ""}.${auto ? " They'll be kept in order automatically." : ""}`);
  return result;
}

let running = null;

/** Automatic mode: if it's on, renames whatever is out of order in the chosen folders, without asking. */
async function auto(app) {
  if (app.config().get("autoAlphabetize") !== true) return null;
  if (running) return running;
  running = (async () => {
    try {
      const folders = (await scopeFolders(app, configuredScopes(app))).map((f) => f.folder);
      if (!folders.length) return null;
      const result = await app.client().call("mcc_alphabetize", { locations: [], folders, dry_run: false });
      if (!result.renamed) return result;
      const changed = await afterRenames(app, result);
      undoButton(app, result, `Renamed ${result.renamed} file(s) to match their titles${changed ? ` and updated ${changed} linked project(s)` : ""}.`);
      return result;
    } catch (e) {
      app.log.warn(`Automatic alphabetize: ${e.message}`);
      return null;
    } finally {
      running = null;
    }
  })();
  return running;
}

/** Asks once, the first time the extension finds MCC, whether to alphabetize. */
async function askOnce(app) {
  const v = app.config().get("autoAlphabetize");
  if (v === true || v === false) return;
  const found = await scopeFolders(app, ALL_SCOPES);
  if (!found.length) return;
  const preview = await app.client().call("mcc_alphabetize", { locations: [], folders: found.map((f) => f.folder), dry_run: true });
  if (!preview.renames.length) return;
  vscode.window
    .showInformationMessage(
      `MCC lists maps and gametypes by file name, and ${preview.renames.length} of yours in Saved and Built-in are named differently from their titles, so they show up out of order. Rename them to match? The preview also lets you turn on automatic renaming.`,
      "Preview…",
      "Not Now",
      "Never",
    )
    .then((choice) => {
      if (choice === "Preview…") vscode.commands.executeCommand("reachWorkshop.alphabetize");
      else if (choice === "Never") app.config().update("autoAlphabetize", false, vscode.ConfigurationTarget.Global);
    });
}

/** Where a file is now, after the renames in `result` (or the same path). */
function renamedPath(file, result) {
  const r = result && (result.renames || []).find((x) => projects.samePath(x.from_path, file));
  return r ? r.to_path : file;
}

module.exports = { run, auto, askOnce, renamedPath, SCOPES, ALL_SCOPES };
