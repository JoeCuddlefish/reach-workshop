// Runs inside a real VS Code (Extension Development Host). Started by test/run-integration.js.
"use strict";
const assert = require("assert");
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

const results = [];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitFor(what, fn, timeout = 30000) {
  const end = Date.now() + timeout;
  let last;
  while (Date.now() < end) {
    try {
      last = await fn();
      if (last) return last;
    } catch (e) {
      last = e;
    }
    await sleep(200);
  }
  throw new Error(`Timed out waiting for ${what}${last instanceof Error ? `: ${last.message}` : ""}`);
}

async function test(name, fn) {
  if (process.env.REACH_TEST_ONLY && results.length && !new RegExp(process.env.REACH_TEST_ONLY).test(name)) return; // some tests on their own, while writing them
  try {
    await fn();
    results.push(`  ok   ${name}`);
  } catch (e) {
    results.push(`  FAIL ${name}\n       ${String(e.stack || e.message).replace(/\n/g, "\n       ")}`);
  }
}

async function editAndSave(doc, transform) {
  const editor = await vscode.window.showTextDocument(doc);
  const text = doc.getText();
  await editor.edit((e) => e.replace(new vscode.Range(doc.positionAt(0), doc.positionAt(text.length)), transform(text)));
  await doc.save();
}

async function run() {
  const cfg = JSON.parse(fs.readFileSync(process.env.REACH_TEST_CONFIG, "utf8"));
  const ws = vscode.workspace.workspaceFolders[0].uri.fsPath;
  const ext = vscode.extensions.getExtension("joecuddlefish.reach-workshop");
  let api;
  /** Every row of the Projects view down to the projects and scripts, whatever folder they're in. */
  const projectRows = async (item) => {
    const out = [];
    for (const i of await api.app.projectsView.getChildren(item)) {
      out.push(i);
      if (i.folder || i.hiddenGroup) out.push(...(await projectRows(i)));
    }
    return out;
  };
  let project;
  const projects = require("../../lib/project");

  await test("activates and registers its commands", async () => {
    api = await ext.activate();
    const all = await vscode.commands.getCommands(true);
    for (const c of ["reachWorkshop.build", "reachWorkshop.buildAndHotReload", "reachWorkshop.checkScript", "reachWorkshop.newProject", "reachWorkshop.openOverview"]) assert.ok(all.includes(c), c);
    assert.ok(api.app.toolsFolder(), "tools folder not found");
  });

  await test("finds its folder from setup's note when it isn't open in VS Code", async () => {
    const tools = api.app.toolsFolder();
    const { noteFile, MISSING } = require("../../lib/toolsFolder");
    assert.ok(noteFile().startsWith(process.env.USERPROFILE), noteFile());
    const set = (v) => api.app.config().update("toolsFolder", v, vscode.ConfigurationTarget.Global);
    await set("");
    try {
      assert.throws(() => api.app.client(), (e) => e.code === MISSING);
      fs.mkdirSync(path.dirname(noteFile()), { recursive: true });
      fs.writeFileSync(noteFile(), tools);
      assert.strictEqual(api.app.toolsFolder(), tools);
      assert.ok((await api.app.client().call("mcc_read_strings", { path: cfg.reference })).title);
    } finally {
      fs.rmSync(noteFile(), { force: true });
      await set(tools);
    }
  });

  await test("finds a project in the workspace", async () => {
    cfg.title = (await api.app.client().call("mcc_read_strings", { path: cfg.reference })).title;
    cfg.titleFile = projects.titleFileName(cfg.title);
    project = await projects.create(api.app.client(), { source: cfg.reference, folder: ws, name: "Integration Test", inlineIfs: false });
    await vscode.commands.executeCommand("reachWorkshop.refresh");
    const found = await waitFor("the project", async () => (await api.app.findProjects()).find((p) => p.project && p.project.name === "Integration Test"));
    assert.ok(projects.samePath(found.project.script, project.script));
  });

  let scriptDoc;
  await test("opens a new project's script (.rvt) as Megalo", async () => {
    assert.ok(project.script.endsWith(".rvt"), project.script);
    scriptDoc = await vscode.workspace.openTextDocument(project.script);
    await vscode.window.showTextDocument(scriptDoc);
    await waitFor("the language switch", () => scriptDoc.languageId === "megalo", 10000);
    await waitFor("its project in the status bar", () => (api.app.status.text || "").includes(project.name), 5000); // set together with the rocket button
  });

  await test("comes before Unfunkable's extension, unless someone picks its language", async () => {
    assert.ok(vscode.extensions.getExtension("unfunkable.reachvarianttool") && (await vscode.languages.getLanguages()).includes("rvt"), "the stand-in isn't there");
    const file = path.join(ws, "theirs.rvt");
    fs.writeFileSync(file, "for each player do\nend\n");
    let doc = await vscode.workspace.openTextDocument(file);
    assert.strictEqual(doc.languageId, "megalo");
    doc = await vscode.languages.setTextDocumentLanguage(doc, "rvt");
    await sleep(500);
    assert.strictEqual(doc.languageId, "rvt");
    fs.unlinkSync(file);
  });

  await test("tells you once a day when a new version is out, and not when that's turned off", async () => {
    const w = vscode.window, original = w.showInformationMessage, settings = vscode.workspace.getConfiguration("reachWorkshop");
    const said = [];
    const day = 24 * 60 * 60 * 1000;
    let asked = 0;
    const get = async () => (asked++, { ok: true, json: async () => [{ tag_name: "v99.0.0-beta.1" }] });
    w.showInformationMessage = async (text, ...buttons) => void said.push([text, ...buttons]);
    try {
      await settings.update("checkForUpdates", false, vscode.ConfigurationTarget.Global);
      await api.checkForUpdate({ get });
      assert.strictEqual(asked, 0);
      await settings.update("checkForUpdates", undefined, vscode.ConfigurationTarget.Global);
      await api.checkForUpdate({ get });
      await api.checkForUpdate({ get });
      await api.checkForUpdate({ get, now: Date.now() + 2 * day });
      assert.strictEqual(asked, 2);
      assert.strictEqual(said.length, 2, JSON.stringify(said));
      for (const s of said) assert.ok(/99\.0\.0 is out/.test(s[0]) && s.includes("Update") && s.includes("What's New"), JSON.stringify(said));
    } finally {
      w.showInformationMessage = original;
    }
  });

  await test("opens .lua files that hold Megalo as Megalo", async () => {
    const lua = path.join(ws, "some script.lua");
    fs.writeFileSync(lua, fs.readFileSync(cfg.script || project.script, "utf8"));
    const doc = await vscode.workspace.openTextDocument(lua);
    await waitFor("the language switch", () => vscode.workspace.textDocuments.find((d) => projects.samePath(d.uri.fsPath, lua) && d.languageId === "megalo"), 10000);
    const plain = path.join(ws, "real lua.lua");
    fs.writeFileSync(plain, "local t = {}\nfor k, v in pairs(t) do print(k) end\n");
    const doc2 = await vscode.workspace.openTextDocument(plain);
    await sleep(1000);
    assert.strictEqual(vscode.workspace.textDocuments.find((d) => d === doc2 || projects.samePath(d.uri.fsPath, plain)).languageId, "lua");
    void doc;
  });

  await test("saving a broken script puts its errors in Problems", async () => {
    await editAndSave(scriptDoc, (t) => t + "\nfor each player do\n   bogus_function()\nend\n");
    const diags = await waitFor("diagnostics", () => {
      const d = vscode.languages.getDiagnostics(scriptDoc.uri).filter((x) => x.source === "Megalo");
      return d.length ? d : null;
    }, 60000);
    const bogus = diags.find((d) => /bogus_function/.test(d.message));
    assert.ok(bogus, diags.map((d) => d.message).join("; "));
    assert.strictEqual(bogus.severity, vscode.DiagnosticSeverity.Error);
    const line = scriptDoc.lineAt(bogus.range.start.line).text;
    assert.ok(line.includes("bogus_function"), `underlined line is "${line}"`);
    assert.strictEqual(scriptDoc.getText(bogus.range), "bogus_function");
  });

  await test("fixing it and running Check Script clears them", async () => {
    // VS Code converts inserted text to the file's line endings (CRLF for RVT's decompiler output on Windows).
    await editAndSave(scriptDoc, (t) => {
      const fixed = t.replace(/\r?\nfor each player do\r?\n   bogus_function\(\)\r?\nend\r?\n/, "");
      assert.notStrictEqual(fixed, t, "the test's error lines weren't found");
      return fixed;
    });
    await vscode.commands.executeCommand("reachWorkshop.checkScript");
    await waitFor("diagnostics to clear", () => vscode.languages.getDiagnostics(scriptDoc.uri).filter((x) => x.source === "Megalo" && x.severity === vscode.DiagnosticSeverity.Error).length === 0, 60000);
  });

  let settingsDoc;
  await test("VS Code checks settings files against RVT's schema", async () => {
    settingsDoc = await vscode.workspace.openTextDocument(project.settings);
    await vscode.window.showTextDocument(settingsDoc);
    assert.strictEqual(settingsDoc.languageId, "jsonc", "settings files should open as JSON with Comments");
    // A comment and a trailing comma: allowed, so the only problems are the two bad settings.
    await editAndSave(settingsDoc, (t) =>
      t.replace(/"round_limit": \d+/, '"round_limit": 99999').replace('"general": {', '"general": {\n    // rounds, with a comma\n    "no_such_setting": 1,').trimEnd().replace(/\}$/, "") + ",\n}\n",
    );
    const diags = await waitFor("JSON schema diagnostics", () => {
      const d = vscode.languages.getDiagnostics(settingsDoc.uri).filter((x) => x.source !== "Reach settings");
      return d.length >= 2 ? d : null;
    }, 30000);
    const texts = diags.map((d) => `${settingsDoc.getText(d.range)} ${d.message}`).join(" | ");
    assert.ok(diags.some((d) => settingsDoc.getText(d.range) === "99999"), texts);
    assert.ok(diags.some((d) => /no_such_setting/.test(settingsDoc.getText(d.range))), texts);
    assert.ok(!diags.some((d) => /comment|trailing comma/i.test(d.message)), texts);
  });

  await test("saving bad settings puts RVT's errors on the right keys", async () => {
    const diags = await waitFor("RVT import diagnostics", () => {
      const d = vscode.languages.getDiagnostics(settingsDoc.uri).filter((x) => x.source === "Reach settings");
      return d.length >= 2 ? d : null;
    }, 60000);
    const keys = diags.map((d) => settingsDoc.getText(d.range));
    assert.ok(keys.includes('"round_limit"'), keys.join(", "));
    assert.ok(keys.includes('"no_such_setting"'), keys.join(", "));
  });

  await test("Build saves the output with the new settings", async () => {
    await editAndSave(settingsDoc, (t) => {
      const s = JSON.parse(t.replace(/^\s*\/\/.*$/gm, "").replace(/,(\s*[}\]])/g, "$1")); // drop the test's comment and trailing comma
      s.general.round_limit = 7;
      delete s.general.no_such_setting;
      s.metadata.title = "Built in VS Code";
      return JSON.stringify(s, null, 2) + "\n";
    });
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: project.file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
    assert.ok(fs.existsSync(project.output));
    const info = await api.app.client().call("rvt_variant_info", { variant: project.output });
    assert.strictEqual(info.title, "Built in VS Code");
    assert.strictEqual(vscode.languages.getDiagnostics(settingsDoc.uri).filter((x) => x.source === "Reach settings").length, 0);
  });

  await test("Restore an Earlier Build puts the gametype, script and settings back together, and Undo reverses it", async () => {
    const read = (f) => fs.readFileSync(f);
    const before = [project.script, project.settings, project.output].map(read);
    await editAndSave(scriptDoc, (t) => `-- a later version\n${t}`);
    await editAndSave(settingsDoc, (t) => t.replace('"Built in VS Code"', '"Later build"'));
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: project.file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
    const later = [project.script, project.settings, project.output].map(read);

    const w = vscode.window;
    const original = { createQuickPick: w.createQuickPick, info: w.showInformationMessage };
    let offered;
    let undo;
    const undone = new Promise((resolve) => (undo = resolve));
    try {
      w.createQuickPick = () => {
        const on = {};
        return {
          onDidTriggerItemButton() {},
          onDidAccept: (f) => (on.accept = f),
          onDidHide: (f) => (on.hide = f),
          hide: () => on.hide(),
          dispose() {},
          show() {
            offered = this.items.filter((i) => i.backup);
            this.selectedItems = [offered.find((i) => i.backup.build)];
            on.accept();
          },
        };
      };
      w.showInformationMessage = async (text, ...buttons) => {
        if (/^Everything is back/.test(text)) undo();
        return buttons.includes("Undo") ? "Undo" : undefined;
      };
      let restored;
      const client = api.app.client();
      const call = client.call.bind(client);
      client.call = async (name, args) => {
        const result = await call(name, args);
        if (name === "mcc_restore_backup" && !restored) restored = [project.script, project.settings, project.output].map(read);
        return result;
      };
      try {
        await vscode.commands.executeCommand("reachWorkshop.restoreBuild", { projectFile: project.file });
        await undone;
      } finally {
        delete client.call;
      }
      assert.ok(!offered.some((i) => /Undo changes/.test(i.label)), "nothing has changed since the last build");
      restored.forEach((data, i) => assert.ok(data.equals(before[i]), `file ${i} wasn't restored`));
      [project.script, project.settings, project.output].map(read).forEach((data, i) => assert.ok(data.equals(later[i]), `file ${i} wasn't undone`));
    } finally {
      w.createQuickPick = original.createQuickPick;
      w.showInformationMessage = original.info;
    }
    await waitFor("the open script to show what's on disk", () => scriptDoc.getText().startsWith("-- a later version"));
  });

  await test("scripts get suggestions, hover help, argument hints and Go to Definition", async () => {
    const file = path.join(ws, "help.megalo");
    const text = "alias lives = player.number[0] -- how many are left\nfor each player do\n   current_player.lives = 3\n   current_player.biped.set_shape(sphere, 5)\nend\n";
    fs.writeFileSync(file, text);
    const doc = await vscode.workspace.openTextDocument(file);
    const at = (s, plus = 0) => doc.positionAt(text.indexOf(s) + plus);
    const run = (what, ...args) => vscode.commands.executeCommand(`vscode.execute${what}`, doc.uri, ...args);
    const labels = (await run("CompletionItemProvider", at("current_player.lives", 15), ".")).items.map((i) => i.label);
    assert.ok(labels.includes("lives") && labels.includes("biped") && !labels.includes("is_elite"), labels.join(" "));
    const hovers = await run("HoverProvider", at("current_player.lives", 17));
    const shown = hovers.flatMap((h) => h.contents.map((c) => c.value)).join("\n");
    assert.ok(/player\.number\[0\]/.test(shown) && /how many are left/.test(shown), shown);
    const help = await run("SignatureHelpProvider", at("sphere, 5", 8), ",");
    assert.ok(/set_shape/.test(help.signatures[0].label) && help.signatures[0].parameters.length > 1 && help.activeParameter === 1, JSON.stringify(help).slice(0, 300));
    const [def] = await run("DefinitionProvider", at("current_player.lives", 17));
    assert.strictEqual(def.range.start.line, 0);
    const rvt = path.join(ws, "empty.rvt");
    fs.writeFileSync(rvt, "");
    await vscode.workspace.openTextDocument(rvt);
    await waitFor(".rvt to open as a script", () => vscode.workspace.textDocuments.find((d) => projects.samePath(d.uri.fsPath, rvt) && d.languageId === "megalo"), 10000);
    fs.unlinkSync(file);
    fs.unlinkSync(rvt);
  });

  await test("the first-run guide only has commands and pages that exist", async () => {
    const all = await vscode.commands.getCommands(true);
    for (const s of ext.packageJSON.contributes.walkthroughs[0].steps) {
      assert.ok(fs.existsSync(path.join(ext.extensionPath, s.media.markdown)), s.media.markdown);
      for (const m of [...s.description.matchAll(/command:([\w.]+)/g), ...s.completionEvents.join(" ").matchAll(/onCommand:([\w.]+)/g)]) assert.ok(all.includes(m[1]), m[1]);
    }
    await vscode.commands.executeCommand("reachWorkshop.getStarted");
  });

  await test("Build and Hot Reload sends it to the (test) hot reload folder", async () => {
    const mglo = path.join(cfg.profile, "AppData", "LocalLow", "MCC", "Temporary", "HaloReach", "HotReload", ".mglo");
    if (fs.existsSync(mglo)) fs.unlinkSync(mglo);
    const r = await vscode.commands.executeCommand("reachWorkshop.buildAndHotReload", { projectFile: project.file });
    assert.ok(r && r.hot_reload && !r.hot_reload.error, JSON.stringify(r && r.hot_reload));
    assert.ok(fs.existsSync(mglo), mglo);
    assert.ok(projects.samePath(r.hot_reload.hot_reload_file, mglo), r.hot_reload.hot_reload_file);
  });

  await test("an .mvar opened from the Explorer shows its Overview", async () => {
    const maps = path.join(path.dirname(cfg.builtIn), "map_variants");
    const name = fs.readdirSync(maps).find((f) => /\.mvar$/i.test(f));
    await vscode.commands.executeCommand("vscode.open", vscode.Uri.file(path.join(maps, name)));
    await waitFor("the map's Overview", () =>
      vscode.window.tabGroups.all.some((g) => g.tabs.some((t) => t.input instanceof vscode.TabInputCustom && t.input.viewType === "reachWorkshop.overviewEditor" && t.label === name)),
    );
    await vscode.commands.executeCommand("workbench.action.closeActiveEditor");
  });

  await test("Maps: a new empty map, checked with a gametype, and its picture", async () => {
    const { OverviewPanel } = require("../../lib/overview");
    const w = vscode.window;
    const orig = [w.showQuickPick, w.showInputBox];
    const app = api.app;
    let r;
    let asked;
    try {
      w.showQuickPick = async (items) => (asked = items)[0];
      w.showInputBox = async () => "Integration Map";
      r = await vscode.commands.executeCommand("reachWorkshop.newMap");
      assert.strictEqual(asked[0].label, "Forge World", asked.map((i) => i.label).join(", "));
      assert.ok(r.objects === 0 && r.title === "Integration Map" && fs.existsSync(r.path), JSON.stringify(r));
      const view = OverviewPanel.show(app, r.path, "map");
      const html = () => view.panel.webview.html;
      await waitFor("the empty map's page", () => /This map is empty/.test(html()) && !/Show Picture|data-command="openInStudio"/.test(html()));
      await app.client().call("map_edit", { map: r.path, add: [{ item: "spawning_respawn", x: 0, y: 0 }, { item: "spawning_respawn", x: 3, y: 0 }] });
      await waitFor("the page to follow a change made elsewhere", () => /2 objects placed/.test(html()) && /Show Picture/.test(html()) && /data-command="openInStudio"/.test(html()));
      w.showQuickPick = async (items) => (asked = items).find((i) => /koth/i.test(i.file)) || items[0];
      await view.onMessage({ command: "checkGametype" });
      assert.ok(/2 spawn points/.test(html()), html().slice(-3000));
      await view.onMessage({ command: "picture" });
      assert.ok(/src="data:image\/png;base64,/.test(html()), view.pictureError || "no picture");
      results.push(`       (checked with one of ${asked.length} gametypes; picture ${Math.round(html().length / 1024)} KB)`);
      // Title and description, on the page itself.
      const strings = () => app.client().call("mcc_read_strings", { path: view.file });
      await vscode.commands.executeCommand("reachWorkshop.retitle", { info: { path: r.path }, kind: "map" });
      await waitFor("the title form", () => /id="titleform"/.test(html()) && /value="Integration Map"/.test(html()) && !/>Edit Title and Description</.test(html()));
      if (process.env.REACH_TEST_DUMP) fs.writeFileSync(path.join(process.env.REACH_TEST_DUMP, "title-form.html"), html());
      await view.onMessage({ command: "saveTitle", title: "x".repeat(33) });
      assert.ok(/Not saved\. .*32/.test(html()) && /id="titleform"/.test(html()), "a refused title keeps the form open and says why");
      assert.strictEqual((await strings()).title, "Integration Map");
      const before = (await strings()).description;
      await view.onMessage({ command: "saveTitle", title: "Integration <Map> 2" });
      await waitFor("the new title on the page", () => /<h1>Integration &lt;Map&gt; 2<\/h1>/.test(html()) && !/id="titleform"/.test(html()));
      const now = await strings();
      assert.deepStrictEqual([now.title, now.description], ["Integration <Map> 2", before], "only the title changed");
      r.path = view.file;
      assert.ok(/src="data:image\/png;base64,/.test(html()) && !/SHA-1/.test(html()), "a new title keeps the picture, and brings no warning");
      const renamed = path.join(path.dirname(r.path), "Integration Map renamed.mvar");
      fs.renameSync(r.path, renamed);
      OverviewPanel.followRenames([{ from_path: r.path, to_path: renamed }]);
      r.path = renamed;
      await view.latest;
      assert.ok(/Integration Map renamed\.mvar/.test(html()) && /src="data:image\/png;base64,/.test(html()), "so does a new file name");
      await view.onMessage({ command: "retitle" });
      assert.ok(/id="titleform"/.test(html()) && !/Not saved/.test(html()));
      await view.onMessage({ command: "cancelTitle" });
      assert.ok(!/id="titleform"/.test(html()));
      if (process.env.REACH_TEST_DUMP) fs.writeFileSync(path.join(process.env.REACH_TEST_DUMP, "map-page.html"), html());
      const late = view.onMessage({ command: "checkGametype" });
      view.panel.dispose();
      await late; // closing the page while it's working isn't an error
    } finally {
      [w.showQuickPick, w.showInputBox] = orig;
      if (r) fs.rmSync(r.path, { force: true });
    }
  });

  await test("Open Overview shows a panel for the gametype", async () => {
    await vscode.commands.executeCommand("reachWorkshop.openOverview", { info: { path: project.output }, kind: "gametype" });
    await waitFor("the overview tab", () =>
      vscode.window.tabGroups.all.some((g) => g.tabs.some((t) => t.input instanceof vscode.TabInputWebview && t.label === path.basename(project.output))),
    );
  });

  await test("Edit Settings: the form changes the settings file in place, comments and all", async () => {
    const jsonc = require("../../lib/jsonc");
    // A comment, and no trait sets or respawn settings in the file.
    let text = settingsDoc.getText().replace('"general": {', '"general": {\n    // my note');
    text = jsonc.removeValue(jsonc.removeValue(text, ["script", "traits"]), ["respawn"]);
    await editAndSave(settingsDoc, () => text);
    const panel = await vscode.commands.executeCommand("reachWorkshop.editSettings", { projectFile: project.file });
    assert.ok(panel && panel.mode === "file", "a settings file opens in file mode");
    await waitFor("the settings tab", () => vscode.window.tabGroups.all.some((g) => g.tabs.some((t) => t.input instanceof vscode.TabInputWebview && t.label === `Settings: ${path.basename(project.settings)}`)));
    await waitFor("the form page to start and ask for the settings", () => panel.loaded, 60000);
    const check = await panel.selfCheck();
    assert.deepStrictEqual([check.errors, panel.pageErrors], [[], []], "the page renders every section without errors");
    for (const page of ["general", "team", "loadouts", "map_and_game", "script.options", "script.traits", "script.strings", "search"]) assert.ok(check.pages[page] > 0, `${page}: ${JSON.stringify(check.pages)}`);
    results.push(`       (settings shown: ${Object.entries(check.pages).map(([k, v]) => `${k} ${v}`).join(", ")})`);
    assert.ok(panel.base && panel.base.script.traits.length, "the gametype's values are shown for what the file leaves out");
    await panel.set(["general", "round_limit"], 4);
    await panel.set(["respawn", "lives_per_round"], 2);
    await panel.set(["script", "traits", 0, "name"], "Renamed traits");
    const saved = fs.readFileSync(project.settings, "utf8");
    assert.ok(saved.includes("// my note"), "the comment is kept");
    assert.ok(!settingsDoc.isDirty, "changes are saved as they're made");
    const d = jsonc.parse(saved);
    assert.strictEqual(d.general.round_limit, 4);
    assert.deepStrictEqual(d.respawn, { lives_per_round: 2 }, "a missing section gets just the changed setting");
    assert.strictEqual(d.script.traits.length, panel.base.script.traits.length, "a missing list is written whole");
    assert.strictEqual(d.script.traits[0].name, "Renamed traits");
    // Set to me, with a made-up player (the test profile has no Local Files).
    const client = api.app.client();
    const call = client.call.bind(client);
    const me = { is_online_id: true, xuid: "0x0009000000000123", name: "Tester" };
    client.call = async (name, args) => (name === "mcc_author" ? { xuid: me.xuid, gamertag: me.name, metadata: { created_by: me, modified_by: me } } : call(name, args));
    try {
      await panel.onMessage({ type: "setAuthor" }); // both
    } finally {
      delete client.call;
    }
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: project.file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
    const authors = await api.app.client().call("rvt_variant_info", { variant: project.output });
    for (const who of ["created_by", "modified_by"]) {
      assert.deepStrictEqual([authors[who].name, String(authors[who].xuid).toUpperCase().replace(/^0X/, "0x")], ["Tester", me.xuid], JSON.stringify(authors[who]));
    }
    const out = await api.app.client().call("rvt_get_settings", { variant: project.output, sections: ["general", "respawn", "script"] });
    const name = out.script.strings[out.script.traits[0].name];
    assert.deepStrictEqual([out.general.round_limit, out.respawn.lives_per_round, typeof name === "string" ? name : name.english], [4, 2, "Renamed traits"]);
    // Another program (the AI tools, say) rewrites the file: the open form follows.
    fs.writeFileSync(project.settings, fs.readFileSync(project.settings, "utf8").replace('"round_limit": 4', '"round_limit": 6'));
    await waitFor("the form to see the outside change", () => panel.target.general && panel.target.general.round_limit === 6, 30000);
    // RVT's names reach the page, and the Build Options page changes the project file.
    assert.ok(panel.view().names.values["metadata/engine_category"].some(([v, n]) => v === 1 && n === "Slayer"), "category names");
    assert.strictEqual(panel.view().names.engine.length, 608);
    const projectText = fs.readFileSync(project.file, "utf8");
    await panel.setProject("inline_ifs", true);
    assert.strictEqual(projects.load(project.file).inlineIfs, true);
    await panel.setProject("inline_ifs", null);
    assert.ok(!/inline_ifs/.test(fs.readFileSync(project.file, "utf8")), "Default removes the key");
    fs.writeFileSync(project.file, projectText, "utf8");
    api.app.invalidateProjects();
    panel.panel.dispose();
    // The project's rows in the Projects view.
    const mine = (await projectRows()).find((i) => i.project && projects.samePath(i.project.file, project.file));
    const rows = (await api.app.projectsView.getChildren(mine)).map((i) => String(i.label));
    const same = projects.samePath(project.variant, project.output);
    assert.deepStrictEqual(rows, ["Script", "Settings", ...(same ? ["Gametype (.bin)"] : ["Starts from (.bin)", "Builds to (.bin)"])]);
    results.push(`       (project rows: ${rows.join(" / ")})`);
  });

  await test("Edit Settings: a gametype's own settings change on Save; MCC's own gametypes can't be changed", async () => {
    // The project's output: its settings live in the project's settings file, so that opens, without asking.
    const viaFile = await vscode.commands.executeCommand("reachWorkshop.editSettings", { info: { path: project.output }, kind: "gametype" });
    assert.ok(viaFile && viaFile.mode === "file" && projects.samePath(viaFile.file, project.settings), String(viaFile && viaFile.file));
    viaFile.panel.dispose();
    // Outside the workspace, so the Link and Alphabetize tests don't see it.
    const copyDir = fs.mkdtempSync(path.join(require("os").tmpdir(), "reach-form-"));
    const copy = path.join(copyDir, "form test.bin");
    fs.copyFileSync(project.output, copy);
    const panel = await vscode.commands.executeCommand("reachWorkshop.editSettings", vscode.Uri.file(copy));
    assert.ok(panel && panel.mode === "gametype");
    await panel.set(["general", "round_limit"], 9);
    await panel.set(["script", "traits", 1, "name"], "Second traits");
    const before = await api.app.client().call("rvt_get_settings", { variant: copy, sections: ["general"] });
    assert.notStrictEqual(before.general.round_limit, 9, "nothing is saved before Save");
    const r = await panel.save();
    assert.ok(r && r.backup, JSON.stringify(r));
    const after = await api.app.client().call("rvt_get_settings", { variant: copy, sections: ["general", "script"] });
    const name = after.script.strings[after.script.traits[1].name];
    assert.deepStrictEqual([after.general.round_limit, typeof name === "string" ? name : name.english], [9, "Second traits"]);
    assert.strictEqual(after.script.traits.length, panel.base.script.traits.length, "the other trait sets are kept");
    await sleep(2000); // past the quiet time after our own save
    await api.app.client().call("rvt_set_settings", { variant: copy, settings: { general: { round_limit: 11 } } });
    await waitFor("the form to reload the AI's change", () => panel.base.general.round_limit === 11, 30000);
    panel.panel.dispose();
    fs.rmSync(copyDir, { recursive: true, force: true });
    const stock = path.join(cfg.builtIn, "slayer_054.bin");
    const locked = await vscode.commands.executeCommand("reachWorkshop.editSettings", vscode.Uri.file(stock));
    await locked.load();
    assert.ok(locked.readOnly, "stock gametypes are read-only");
    await assert.rejects(() => locked.set(["general", "round_limit"], 2), /MCC's own gametypes/);
    locked.panel.dispose();
  });

  await test("the Megalo status bar knows the script's project", async () => {
    await vscode.window.showTextDocument(scriptDoc);
    await sleep(500);
    const ctx = api.app.status.text;
    assert.ok(ctx.includes("Integration Test"), ctx);
  });

  await test("Projects list: folders, and a filter narrows projects and scripts by name or folder", async () => {
    const view = api.app.projectsView;
    const dir = path.join(vscode.workspace.workspaceFolders[0].uri.fsPath, "Filter Folder");
    fs.mkdirSync(dir, { recursive: true });
    for (const n of ["Zebra One.rvt", "Zebra Two.rvt"]) fs.writeFileSync(path.join(dir, n), "-- test\n");
    const scripts = async () => (await projectRows()).filter((i) => i.scriptPath).map((i) => String(i.label));
    const folderRow = async () => (await projectRows()).find((i) => i.folderPath && projects.samePath(i.folderPath, dir));
    try {
      await waitFor("the new scripts", async () => (view.refresh(), (await scripts()).includes("Zebra Two.rvt")), 20000);
      const before = (await projectRows()).length;
      await vscode.commands.executeCommand("reachWorkshop.filterProjects", "zebra folder TWO");
      assert.deepStrictEqual(await scripts(), ["Zebra Two.rvt"]);
      assert.ok(!(await projectRows()).some((i) => i.project), "projects that don't match are still listed");
      assert.strictEqual((await folderRow()).collapsibleState, vscode.TreeItemCollapsibleState.Expanded, "matches start closed");
      await vscode.commands.executeCommand("reachWorkshop.filterProjects", "nothing has this name");
      assert.deepStrictEqual((await view.getChildren()).map((i) => i.label), ["No matches"]);
      const project = (await api.app.findProjects()).find((p) => p.project).project;
      await vscode.commands.executeCommand("reachWorkshop.filterProjects", project.name);
      assert.ok((await projectRows()).some((i) => i.project && i.project.name === project.name));
      await vscode.commands.executeCommand("reachWorkshop.clearFilterProjects");
      assert.strictEqual((await projectRows()).length, before);
      // Folders: closed until opened, remembered, and hidden ones move to their own group but are still searched.
      const row = await folderRow();
      assert.strictEqual(row.collapsibleState, vscode.TreeItemCollapsibleState.Collapsed);
      view.rememberOpen(row, true);
      assert.strictEqual((await folderRow()).collapsibleState, vscode.TreeItemCollapsibleState.Expanded);
      await vscode.commands.executeCommand("reachWorkshop.hideFolder", row);
      const top = await view.getChildren();
      const group = top.find((i) => i.hiddenGroup);
      assert.deepStrictEqual((await view.getChildren(group)).map((i) => [i.label, i.contextValue]), [["Filter Folder", "reach.hiddenFolder"]]);
      assert.ok(!(await view.getChildren(top.find((i) => i.contextValue === "reach.rootFolder"))).some((i) => i.label === "Filter Folder"), "a hidden folder is still in its place");
      await vscode.commands.executeCommand("reachWorkshop.filterProjects", "zebra two");
      assert.deepStrictEqual(await scripts(), ["Zebra Two.rvt"], "search skips hidden folders");
      await vscode.commands.executeCommand("reachWorkshop.clearFilterProjects");
      await vscode.commands.executeCommand("reachWorkshop.unhideFolder", await folderRow());
      assert.ok(!(await view.getChildren()).some((i) => i.hiddenGroup));
    } finally {
      await vscode.commands.executeCommand("reachWorkshop.clearFilterProjects");
      fs.rmSync(dir, { recursive: true, force: true });
    }
  });

  await test("Gametypes list: groups show counts, a filter narrows them, search sees every location", async () => {
    const view = api.app.filesViews.gametype;
    const groups = await view.getChildren();
    assert.deepStrictEqual(groups.map((g) => g.label), ["This Workspace", "Saved (My Files)", "Recents", "Built-in"]);
    const builtIn = groups.find((g) => g.label === "Built-in");
    assert.ok(/^\d+$/.test(builtIn.description || ""), `count: ${builtIn.description}`);
    const titles = (await view.getChildren(builtIn)).map((i) => String(i.label));
    const sorted = [...titles].sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: "base" }));
    assert.deepStrictEqual(titles, sorted, "built-in isn't sorted by title");
    await vscode.commands.executeCommand("reachWorkshop.filterGametypes", "Integration Test");
    const filtered = await view.getChildren();
    const ws = (await view.getChildren(filtered[0])).filter((g) => g.folder);
    assert.ok(ws.length >= 1 && ws.every((g) => /match/.test(g.description)), JSON.stringify(ws.map((g) => [g.label, g.description])));
    const hits = (await Promise.all(ws.map((g) => view.getChildren(g)))).flat();
    assert.ok(hits.length && hits.every((i) => /integration test|built in vs code/i.test(`${i.label} ${i.description} ${i.info && i.info.file_name}`)), JSON.stringify(hits.map((i) => i.label)));
    await vscode.commands.executeCommand("reachWorkshop.clearFilterGametypes");
    assert.strictEqual(view.filter, "");
    await vscode.commands.executeCommand("reachWorkshop.filterGametypes", "", ["recents", "workspace"]);
    assert.deepStrictEqual((await view.getChildren()).map((g) => g.label), ["Saved (My Files)", "Built-in"]);
    await vscode.commands.executeCommand("reachWorkshop.clearFilterGametypes");
    assert.strictEqual((await view.getChildren()).length, 4);
    const all = await api.allFiles();
    for (const loc of ["workspace", "built_in"]) assert.ok(all.some((f) => f.location === loc), `search has nothing from ${loc}`);
    assert.ok(all.some((f) => f.kind === "map") && all.some((f) => f.kind === "gametype"));
  });

  await test("unlinked Megalo scripts are listed in the Projects view; plain Lua isn't", async () => {
    const names = await waitFor("the script", async () => {
      const list = (await projectRows()).filter((i) => i.scriptPath).map((i) => String(i.label));
      return list.includes("some script.lua") && list;
    });
    assert.ok(names.includes("some script.lua"), names.join(", "));
    assert.ok(!names.includes("real lua.lua"), "plain Lua listed");
    assert.ok(!names.some((n) => /Integration Test\.(rvt|lua)/.test(n)), "a linked script listed");
  });

  await test("Link suggests a gametype, builds over the one picked without asking more, and keeps settings in a file", async () => {
    const lua = path.join(ws, "some script.lua"); // the Megalo .lua from the language test
    // A gametype next to the script, named like it: Link should suggest it first.
    const neighbour = path.join(ws, "Some Script.bin");
    fs.copyFileSync(cfg.reference, neighbour);
    const picked = path.join(ws, "Picked Folder", "Picked.bin");
    fs.mkdirSync(path.dirname(picked), { recursive: true });
    fs.copyFileSync(cfg.reference, picked);
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(lua));
    const w = vscode.window;
    const original = { open: w.showOpenDialog, pick: w.showQuickPick };
    const asked = [];
    let firstSuggestion;
    try {
      w.showOpenDialog = async () => [vscode.Uri.file(picked)];
      w.showQuickPick = async (items, opts) => {
        const list = (await items).filter((i) => i.kind !== vscode.QuickPickItemKind.Separator);
        asked.push(`${opts.title}: ${list.slice(0, 6).map((i) => i.label).join(" | ")}`);
        if (/^Which gametype/.test(opts.title)) {
          firstSuggestion = list.find((i) => i.candidate);
          // New gametype and Browse come first, before any gametype.
          assert.ok(list[0].newGametype && list.findIndex((i) => i.browse) < list.findIndex((i) => i.candidate), list.slice(0, 4).map((i) => i.label).join(" | "));
          return list.find((i) => i.browse); // then the open dialog above gives the file
        }
        return undefined;
      };
      await vscode.commands.executeCommand("reachWorkshop.linkScript");
    } finally {
      w.showOpenDialog = original.open;
      w.showQuickPick = original.pick;
    }
    assert.strictEqual(asked.length, 1, asked.join("\n")); // only which gametype
    assert.ok(firstSuggestion && firstSuggestion.candidate && projects.samePath(firstSuggestion.candidate.info.path, neighbour), `first suggestion: ${firstSuggestion && firstSuggestion.label}`);
    const file = path.join(ws, "some script.reach.json");
    assert.ok(fs.existsSync(file), "no project file");
    const linked = projects.load(file);
    assert.ok(projects.samePath(linked.variant, picked), linked.variant);
    assert.ok(projects.samePath(linked.output, picked), linked.output);
    assert.ok(projects.samePath(linked.settings, path.join(ws, "some script.reach-settings.json")), String(linked.settings));
    assert.ok(fs.existsSync(linked.settings), "settings weren't exported");
    // A large script may only fit with inline-ifs off; the test profile has no RVT INI.
    fs.writeFileSync(file, JSON.stringify(Object.assign(linked.data, { inline_ifs: false }), null, 2) + "\n", "utf8");
    const settings = JSON.parse(fs.readFileSync(linked.settings, "utf8"));
    settings.metadata.title = "Linked build";
    fs.writeFileSync(linked.settings, JSON.stringify(settings, null, 2) + "\n", "utf8");
    api.app.invalidateProjects();
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
    const info = await api.app.client().call("rvt_variant_info", { variant: linked.output });
    assert.strictEqual(info.title, "Linked build");
    results.push(`       (asked: ${asked.join(" / ")})`);
  });

  await test("Link can make a new gametype in Built-in, marks linked gametypes, and builds into the new one", async () => {
    const lua = path.join(ws, "second script.lua");
    fs.copyFileSync(path.join(ws, "some script.lua"), lua);
    fs.copyFileSync(cfg.reference, path.join(ws, "Second Script.bin")); // unlinked, named like the script
    fs.copyFileSync(cfg.reference, path.join(cfg.builtIn, "Taken Title.bin"));
    api.app.filesViews.gametype.refresh();
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(lua));
    const w = vscode.window;
    const original = { pick: w.showQuickPick, input: w.showInputBox };
    let startFrom;
    let takenError;
    try {
      w.showQuickPick = async (items, opts) => {
        const list = (await items).filter((i) => i.kind !== vscode.QuickPickItemKind.Separator);
        if (/^Which gametype/.test(opts.title)) return list.find((i) => i.newGametype);
        if (/^Where should the new gametype go/.test(opts.title)) return list.find((i) => i.target.location === "built_in");
        if (/^New gametype \(Built-in\): start from/.test(opts.title)) {
          startFrom = list;
          return list.find((i) => i.candidate && /^Second Script\.bin$/i.test(i.candidate.info.file_name));
        }
        return undefined;
      };
      w.showInputBox = async (opts) => {
        takenError = opts.validateInput("Taken Title");
        return "Second Script Test";
      };
      await vscode.commands.executeCommand("reachWorkshop.linkScript");
    } finally {
      w.showQuickPick = original.pick;
      w.showInputBox = original.input;
    }
    assert.ok(/already has Taken Title\.bin/.test(String(takenError)), String(takenError));
    // Not linked yet before linked; the linked one says what it's linked to.
    const names = startFrom.filter((i) => i.candidate).map((i) => i.candidate.info.file_name.toLowerCase());
    const unlinked = names.indexOf("second script.bin");
    const linkedItem = startFrom.find((i) => i.candidate && i.candidate.info.file_name.toLowerCase() === "picked.bin");
    assert.ok(unlinked >= 0 && linkedItem, names.slice(0, 8).join(", "));
    assert.ok(unlinked < startFrom.filter((i) => i.candidate).indexOf(linkedItem), names.slice(0, 8).join(", "));
    assert.ok(/Already linked to some script\.lua/.test(linkedItem.detail || ""), String(linkedItem.detail));
    const file = path.join(ws, "second script.reach.json");
    const linked = projects.load(file);
    const made = path.join(cfg.builtIn, "Second Script Test.bin");
    assert.ok(projects.samePath(linked.variant, made) && projects.samePath(linked.output, made), `${linked.variant} -> ${linked.output}`);
    assert.strictEqual((await api.app.client().call("mcc_read_strings", { path: made })).title, "Second Script Test");
    fs.writeFileSync(file, JSON.stringify(Object.assign(linked.data, { inline_ifs: false }), null, 2) + "\n", "utf8");
    api.app.invalidateProjects();
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
    assert.strictEqual((await api.app.client().call("rvt_variant_info", { variant: made })).title, "Second Script Test");
  });

  await test("Link: MCC's own gametype starts a new one, next to the script or in a folder you pick", async () => {
    const w = vscode.window;
    const original = { open: w.showOpenDialog, pick: w.showQuickPick, input: w.showInputBox, warn: w.showWarningMessage };
    const custom = path.join(ws, "Custom Place");
    fs.mkdirSync(custom);
    try {
      for (const [stem, choice, folder] of [["stock one", "Next to the script", ws], ["stock two", "Custom location", custom]]) {
        const lua = path.join(ws, `${stem}.lua`);
        fs.copyFileSync(path.join(ws, "some script.lua"), lua);
        await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(lua));
        const asked = [];
        w.showOpenDialog = async () => [vscode.Uri.file(custom)];
        w.showInputBox = async () => `Made From ${stem}`;
        w.showWarningMessage = async (m) => void asked.push(`WARNING ${m}`);
        w.showQuickPick = async (items, opts) => {
          const list = (await items).filter((i) => i.kind !== vscode.QuickPickItemKind.Separator);
          asked.push(opts.title);
          if (/^Which gametype/.test(opts.title)) return list.find((i) => i.candidate && i.candidate.info.protected);
          return list.find((i) => i.label.includes(choice));
        };
        await vscode.commands.executeCommand("reachWorkshop.linkScript");
        assert.deepStrictEqual(asked.slice(1), ["Where should the new gametype go?"], asked.join(" / "));
        const linked = projects.load(path.join(ws, `${stem}.reach.json`));
        const made = path.join(folder, `Made From ${stem}.bin`);
        assert.ok(projects.samePath(linked.output, made) && projects.samePath(linked.variant, made) && fs.existsSync(made), JSON.stringify(linked.data));
      }
    } finally {
      Object.assign(w, { showOpenDialog: original.open, showQuickPick: original.pick, showInputBox: original.input, showWarningMessage: original.warn });
    }
  });

  await test("offers to link a script to the gametype next to it, once", async () => {
    const dir = path.join(ws, "Added Folder");
    fs.mkdirSync(dir);
    const lua = path.join(dir, "My Mode.lua");
    fs.copyFileSync(path.join(ws, "some script.lua"), lua);
    fs.copyFileSync(cfg.reference, path.join(dir, "My Mode.bin"));
    const other = path.join(dir, "No Gametype.lua");
    fs.copyFileSync(lua, other);
    const w = vscode.window;
    const original = { info: w.showInformationMessage, warn: w.showWarningMessage };
    const seen = [];
    let again;
    try {
      w.showInformationMessage = async (message, ...buttons) => {
        seen.push(message);
        return buttons.includes("Link") ? "Link" : undefined;
      };
      w.showWarningMessage = async (message) => void seen.push(`WARNING ${message}`);
      await waitFor("the offer", async () => (await api.offerLinks()) || seen.length);
      const count = seen.length;
      fs.renameSync(path.join(dir, "My Mode.reach.json"), path.join(dir, "gone.json"));
      api.app.invalidateProjects();
      again = await api.offerLinks();
      assert.strictEqual(seen.length, count, "asked twice about the same script");
      fs.renameSync(path.join(dir, "gone.json"), path.join(dir, "My Mode.reach.json"));
    } finally {
      w.showInformationMessage = original.info;
      w.showWarningMessage = original.warn;
    }
    assert.strictEqual(again, null);
    assert.ok(/^My Mode\.lua isn't linked to My Mode\.bin/.test(seen[0]), seen.join(" / "));
    assert.ok(!fs.existsSync(path.join(dir, "No Gametype.reach.json")), "linked a script with no gametype next to it");
    api.app.invalidateProjects();
    const p = await waitFor("the linked project", () => api.app.projectForScript(lua));
    assert.ok(projects.samePath(p.output, path.join(dir, "My Mode.bin")) && fs.existsSync(p.settings), JSON.stringify(p.data));
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: p.file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
    fs.rmSync(other);
  });

  await test("Default settings: a new gametype gets what the script uses; real mistakes are warned about", async () => {
    const w = vscode.window;
    const original = { pick: w.showQuickPick, input: w.showInputBox, warn: w.showWarningMessage, info: w.showInformationMessage };
    const linkNew = async (script, title) => {
      await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(script));
      const seen = { startFrom: null, suggested: undefined, warning: null, info: null };
      try {
        w.showQuickPick = async (items, opts) => {
          const list = (await items).filter((i) => i.kind !== vscode.QuickPickItemKind.Separator);
          if (/^Where should the new gametype go/.test(opts.title)) return list.find((i) => i.target.location === "built_in");
          if (/start from which gametype/.test(opts.title)) {
            seen.startFrom = list;
            return list[0];
          }
          return undefined;
        };
        w.showInputBox = async (opts) => {
          seen.suggested = opts.value;
          return title;
        };
        w.showWarningMessage = async (message, opts) => {
          seen.warning = `${message} ${(opts && opts.detail) || ""}`;
          return undefined; // cancel
        };
        w.showInformationMessage = async (message) => {
          if (/^Linked/.test(message)) seen.info = message;
          return undefined;
        };
        await vscode.commands.executeCommand("reachWorkshop.linkScriptToNew");
      } finally {
        Object.assign(w, { showQuickPick: original.pick, showInputBox: original.input, showWarningMessage: original.warn, showInformationMessage: original.info });
      }
      return seen;
    };
    const scriptOf = async (file) => (await api.app.client().call("rvt_get_settings", { variant: file, sections: ["script"] })).script;

    // The script uses trait sets and Forge labels stock Slayer doesn't have: copied from a gametype it fits (the copies
    // in the workspace), with no warning.
    const third = path.join(ws, "third script.lua");
    fs.copyFileSync(path.join(ws, "some script.lua"), third);
    let seen = await linkNew(third, "Third From Default");
    assert.ok(seen.startFrom[0].defaultBase && /slayer_054\.bin$/i.test(seen.startFrom[0].defaultBase), seen.startFrom[0].label);
    assert.ok(seen.startFrom[1].browse && seen.startFrom[2].candidate, seen.startFrom.slice(0, 3).map((i) => i.label).join(" | "));
    assert.strictEqual(seen.suggested, "", "a default-settings gametype has no title to suggest");
    assert.strictEqual(seen.warning, null, String(seen.warning));
    assert.ok(/copied from/.test(seen.info || ""), String(seen.info));
    let sc = await scriptOf(path.join(cfg.builtIn, "Third From Default.bin"));
    const own = await scriptOf(cfg.reference);
    assert.deepStrictEqual([sc.widgets.length, sc.traits.length], [own.widgets.length, own.traits.length]);
    const thirdProject = path.join(ws, "third script.reach.json");
    // A large script may only fit with inline-ifs off; the test profile has no RVT INI.
    fs.writeFileSync(thirdProject, JSON.stringify(Object.assign(projects.load(thirdProject).data, { inline_ifs: false }), null, 2) + "\n", "utf8");
    api.app.invalidateProjects();
    let r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: thirdProject });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));

    // A mistake in the script itself: warned, and cancelling creates nothing.
    const broken = path.join(ws, "broken new.megalo");
    fs.writeFileSync(broken, "for each player do\n   current_player.no_such_thing += 1\nend\n", "utf8");
    seen = await linkNew(broken, "Should Not Exist");
    assert.ok(/doesn't compile into Default settings/.test(seen.warning || ""), String(seen.warning));
    assert.ok(!fs.existsSync(path.join(cfg.builtIn, "Should Not Exist.bin")), "created despite cancelling");
    assert.ok(!fs.existsSync(path.join(ws, "broken new.reach.json")), "linked despite cancelling");

    // A new script that uses nothing: Slayer's own options and labels are left out; empty description; it builds.
    const fresh = path.join(ws, "fresh script.megalo");
    fs.writeFileSync(fresh, "for each player do\n   current_player.score += 0\nend\n", "utf8");
    seen = await linkNew(fresh, "Default Base Test");
    assert.strictEqual(seen.warning, null, String(seen.warning));
    const made = path.join(cfg.builtIn, "Default Base Test.bin");
    const strings = await api.app.client().call("mcc_read_strings", { path: made });
    assert.deepStrictEqual([strings.title, strings.description], ["Default Base Test", ""]);
    sc = await scriptOf(made);
    assert.deepStrictEqual([sc.options.length, sc.forge_labels.length], [0, 0], "Slayer's options or labels kept");
    api.app.invalidateProjects();
    r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: path.join(ws, "fresh script.reach.json") });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 400));
  });

  await test("Search leaves out Recents unless you choose them", async () => {
    const w = vscode.window;
    const original = w.createQuickPick;
    let seen;
    try {
      w.createQuickPick = () => {
        const qp = original();
        const realShow = qp.show.bind(qp);
        qp.show = () => {
          realShow();
          const timer = setInterval(() => {
            if (qp.busy || qp.items.length < 2) return;
            clearInterval(timer);
            seen = qp.items.slice();
            qp.hide();
          }, 100);
        };
        return qp;
      };
      await vscode.commands.executeCommand("reachWorkshop.search");
    } finally {
      w.createQuickPick = original;
    }
    const files = seen.filter((i) => i.file);
    assert.ok(files.length > 0, "no results");
    assert.ok(!files.some((i) => i.file.location === "recents"), "Recents searched");
    assert.ok(/Recents hidden/.test(seen[0].description), seen[0].description);
  });

  await test("Alphabetize renames files to their titles and updates linked projects", async () => {
    const folder = path.join(cfg.profile, "alphabetize test");
    fs.mkdirSync(folder, { recursive: true });
    const a = path.join(folder, "zzz.bin");
    const b = path.join(folder, "Linked build.bin");
    fs.copyFileSync(cfg.reference, a); // not named after its title
    fs.copyFileSync(path.join(ws, "Picked Folder", "Picked.bin"), b); // title "Linked build" from the Link test: already in order
    const file = path.join(ws, "some script.reach.json");
    const data = JSON.parse(fs.readFileSync(file, "utf8"));
    data.output = a;
    fs.writeFileSync(file, JSON.stringify(data, null, 2) + "\n", "utf8");
    api.app.invalidateProjects();
    const r = await vscode.commands.executeCommand("reachWorkshop.alphabetize", { folders: [folder], confirm: true });
    assert.ok(r && r.renamed === 1, JSON.stringify(r).slice(0, 300));
    assert.ok(fs.existsSync(path.join(folder, cfg.titleFile)) && !fs.existsSync(a), fs.readdirSync(folder).join(", "));
    assert.ok(fs.existsSync(b), "a file already named after its title was renamed");
    const p = projects.load(file);
    assert.ok(projects.samePath(p.output, path.join(folder, cfg.titleFile)), `project output: ${p.output}`);
    const again = await vscode.commands.executeCommand("reachWorkshop.alphabetize", { folders: [folder], confirm: true });
    assert.strictEqual(again.renamed, 0, "a second run renamed something");
  });

  await test("Alphabetize keeps MCC's own files first, and can stop doing that", async () => {
    const w = vscode.window, orig = { pick: w.showQuickPick, warn: w.showWarningMessage, info: w.showInformationMessage };
    const before = fs.readdirSync(cfg.builtIn).sort();
    const stock = before.filter((n) => /_054\.bin$/.test(n));
    const mine = path.join(cfg.builtIn, "First Test.bin");
    fs.copyFileSync(cfg.reference, mine);
    const seen = [];
    const go = async (officialFirst) => {
      await vscode.workspace.getConfiguration("reachWorkshop").update("officialFirst", officialFirst, vscode.ConfigurationTarget.Global);
      w.showQuickPick = async (items) => { seen.push(items); return items.filter((i) => (i.entry && i.entry.scope.id === "built_in-gametypes")); };
      w.showWarningMessage = async (m, o, once) => { seen.push(o.detail); return once; };
      w.showInformationMessage = async () => undefined;
      try { return await vscode.commands.executeCommand("reachWorkshop.alphabetize"); } finally { Object.assign(w, { showQuickPick: orig.pick, showWarningMessage: orig.warn, showInformationMessage: orig.info }); }
    };
    try {
      const on = await go(undefined); // on by default
      const moved = on.renames.find((r) => r.from === "First Test.bin");
      assert.ok(moved && moved.to.startsWith("zz "), JSON.stringify(on.renames).slice(0, 300));
      const now = fs.readdirSync(cfg.builtIn);
      assert.ok(stock.every((n) => now.includes(n)), "a stock file was renamed");
      assert.strictEqual(projects.nameTaken(cfg.builtIn, moved.to.slice(3)), moved.to);
      const off = await go(false);
      assert.ok(off.renames.length && !fs.readdirSync(cfg.builtIn).some((n) => n.startsWith("zz ")), "the zz stayed");
      await api.app.client().call("mcc_restore_backup", { backup_id: off.backup });
      await api.app.client().call("mcc_restore_backup", { backup_id: on.backup });
      fs.unlinkSync(mine);
      assert.deepStrictEqual(fs.readdirSync(cfg.builtIn).sort(), before);
    } finally {
      for (const k of ["officialFirst", "alphabetizeFolders"]) await vscode.workspace.getConfiguration("reachWorkshop").update(k, undefined, vscode.ConfigurationTarget.Global);
    }
  });

  await test("Make Forge Copy makes a separate Forge gametype; builds of the original leave it alone", async () => {
    const src = path.join(cfg.builtIn, "Forge Source Test.bin");
    fs.copyFileSync(cfg.reference, src);
    fs.copyFileSync(cfg.reference, path.join(cfg.builtIn, projects.titleFileName(`${cfg.title} Editing`)));
    const w = vscode.window;
    const orig = { input: w.showInputBox, info: w.showInformationMessage };
    let asked;
    let taken;
    let made;
    try {
      w.showInputBox = async (o) => {
        asked = o;
        taken = o.validateInput(o.value); // that name is taken by the copy above
        return "Forge Copy Test";
      };
      w.showInformationMessage = async () => undefined;
      made = await vscode.commands.executeCommand("reachWorkshop.makeForgeCopy", vscode.Uri.file(src));
    } finally {
      Object.assign(w, { showInputBox: orig.input, showInformationMessage: orig.info });
    }
    assert.strictEqual(asked.value, `${cfg.title} Editing`);
    assert.ok(/already exists/.test(String(taken)), String(taken));
    assert.ok(made && projects.samePath(made.path, path.join(cfg.builtIn, "Forge Copy Test.bin")), JSON.stringify(made));
    const client = api.app.client();
    assert.strictEqual((await client.call("rvt_variant_info", { variant: made.path })).variant_type, "forge");
    // The copy of the project's own gametype: the project file is untouched, and a build doesn't change the copy.
    const before = fs.readFileSync(project.file, "utf8");
    const copy = path.join(path.dirname(project.output), "Integration Forge.bin");
    try {
      w.showInputBox = async () => "Integration Forge";
      w.showInformationMessage = async () => undefined;
      await vscode.commands.executeCommand("reachWorkshop.makeForgeCopy", vscode.Uri.file(project.output));
    } finally {
      Object.assign(w, { showInputBox: orig.input, showInformationMessage: orig.info });
    }
    assert.strictEqual(fs.readFileSync(project.file, "utf8"), before, "the project file changed");
    const stamp = fs.statSync(copy).mtimeMs;
    const r = await vscode.commands.executeCommand("reachWorkshop.build", { projectFile: project.file });
    assert.ok(r && r.ok, JSON.stringify(r).slice(0, 300));
    assert.strictEqual(fs.statSync(copy).mtimeMs, stamp, "the build changed the Forge copy");
  });

  await test("Playlists: make one, send it to MCC, and see it as MCC's current playlist", async () => {
    const reach = path.join(cfg.profile, "AppData", "LocalLow", "MCC", "LocalFiles", "0000000000000000", "HaloReach");
    fs.mkdirSync(path.join(reach, "GameType"), { recursive: true });
    fs.mkdirSync(path.join(reach, "Map"), { recursive: true });
    fs.copyFileSync(cfg.reference, path.join(reach, "GameType", cfg.titleFile));
    const mapName = fs.readdirSync(path.join(path.dirname(cfg.builtIn), "map_variants")).find((f) => /\.mvar$/i.test(f));
    await vscode.commands.executeCommand("reachWorkshop.refresh");
    const w = vscode.window;
    const orig = w.showInputBox;
    let ed;
    try {
      w.showInputBox = async () => "Test Playlist";
      ed = await vscode.commands.executeCommand("reachWorkshop.newPlaylist");
    } finally {
      w.showInputBox = orig;
    }
    const file = path.join(ws, "Test Playlist.reach-playlist.json");
    assert.ok(fs.existsSync(file), "no playlist file");
    await waitFor("the playlist editor", () => ed.loaded, 60000);
    assert.ok(ed.cat.gametype.some((g) => g.ref === `Saved/${cfg.titleFile}`) && ed.cat.map.some((m) => m.ref === `Built-in/${mapName}`), "the editor offers Saved and Built-in files");
    assert.ok(ed.cat.map.every((m) => typeof m.mapId === "number" && m.mapId > 0), "a map has no base map");
    await ed.set({ name: "Test Playlist", entries: [{ name: "PT", gametype: `Saved/${cfg.titleFile}`, maps: [{ map: `Built-in/${mapName}`, count: 2 }] }] });
    assert.strictEqual(JSON.parse(fs.readFileSync(file, "utf8")).entries[0].maps[0].count, 2);
    assert.deepStrictEqual([...ed.perms.values()], [{ only: false, ids: [] }], "the entry's gametype's map list wasn't read");
    const r = await vscode.commands.executeCommand("reachWorkshop.sendPlaylist", { playlistFile: file });
    assert.ok(r && r.entries === 1, JSON.stringify(r));
    const cur = await api.app.client().call("mcc_read_playlist", {});
    assert.ok(cur.entries[0].gametype.file_name === cfg.titleFile && cur.entries[0].maps[0].count === 2 && !cur.missing, JSON.stringify(cur).slice(0, 400));
    const roots = await api.app.playlistsView.getChildren();
    assert.deepStrictEqual(roots.map((i) => String(i.label)), ["In MCC now", "My Playlists"]);
    assert.ok(/1 entry/.test(roots[0].description), roots[0].description);
    const mine = (await api.app.playlistsView.getChildren(roots[1])).map((i) => String(i.label));
    assert.ok(mine.includes("Test Playlist"), mine.join(", "));
    results.push(`       (playlist sent: ${cur.entries[0].gametype.title} on ${cur.entries[0].maps[0].title} ×2)`);
    ed.panel.dispose();
  });

  await test("Playlists: In MCC now opens in the editor, and changes wait for Save to MCC", async () => {
    const roots = await api.app.playlistsView.getChildren();
    assert.strictEqual(roots[0].command && roots[0].command.command, "reachWorkshop.editPlaylist");
    const ed = await vscode.commands.executeCommand(roots[0].command.command, ...roots[0].command.arguments);
    await waitFor("the MCC playlist editor", () => ed.loaded, 60000);
    assert.ok(!ed.file && !ed.dirty && ed.data.entries.length === 1, JSON.stringify(ed.data));
    const data = JSON.parse(JSON.stringify(ed.data));
    data.entries[0].maps[0].count = 3;
    await ed.set(data);
    assert.ok(ed.dirty, "not marked as changed");
    const client = api.app.client();
    assert.strictEqual((await client.call("mcc_read_playlist", {})).entries[0].maps[0].count, 2, "the change reached MCC before Save");
    await ed.onMessage({ type: "send" });
    assert.strictEqual((await client.call("mcc_read_playlist", {})).entries[0].maps[0].count, 3, "Save to MCC didn't save it");
    assert.ok(!ed.dirty, "still marked as changed after Save");
    ed.panel.dispose();
  });

  await test("Playlists: with MCC open, a playlist waits for it to close; it can be cancelled", async () => {
    const mcc = process.env.REACH_TEST_MCC_OPEN; // MCC counts as open while this file exists
    const file = path.join(ws, "Test Playlist.reach-playlist.json");
    const view = api.app.playlistsView;
    const labels = async () => (await view.getChildren()).map((i) => String(i.label));
    const client = api.app.client();
    try {
      fs.writeFileSync(mcc, "");
      assert.ok((await vscode.commands.executeCommand("reachWorkshop.sendPlaylist", { playlistFile: file })).waiting, "didn't wait");
      assert.deepStrictEqual(await labels(), ["In MCC now", "Waiting for MCC to close", "My Playlists"]);
      assert.strictEqual((await client.call("mcc_read_playlist", {})).entries[0].maps[0].count, 3, "changed while MCC was open");
      await vscode.commands.executeCommand("reachWorkshop.cancelWaitingPlaylist");
      assert.deepStrictEqual(await labels(), ["In MCC now", "My Playlists"]);
      await vscode.commands.executeCommand("reachWorkshop.sendPlaylist", { playlistFile: file });
      await labels();
      fs.unlinkSync(mcc);
      await waitFor("the view to see the playlist go in", () => view.current && !view.current.waiting && view.current.entries[0].maps[0].count === 2, 30000);
    } finally {
      fs.rmSync(mcc, { force: true });
    }
  });

  const out = results.join("\n");
  fs.writeFileSync(cfg.results, out + "\n", "utf8");
  if (results.some((r) => r.includes("FAIL"))) throw new Error(out);
}

module.exports = { run };
