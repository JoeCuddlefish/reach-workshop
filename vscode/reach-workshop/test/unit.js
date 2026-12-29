// Tests for the parts of Reach Workshop that don't need VS Code, run against the real MCP server.
// Usage: node test/unit.js [tools folder] [a gametype to test with; default: MCC's King of the Hill]
"use strict";
const assert = require("assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { McpClient, ToolError } = require("../lib/mcpClient");
const schema = require("../lib/schema");
const jsonPath = require("../lib/jsonPath");
const projects = require("../lib/project");
const listing = require("../lib/listing");
const playlist = require("../lib/playlist");
const { buildTree } = require("../lib/folderTree");
const megalo = require("../lib/megaloLanguage");
const updates = require("../lib/updates");
const toolsFolder = require("../lib/toolsFolder");
const server = require("../lib/server");
const { validate } = require("./miniValidator");

const TOOLS = path.resolve(process.argv[2] || path.join(__dirname, "..", "..", ".."));
const MCC = process.env.MCC_INSTALL || "C:\\Program Files (x86)\\Steam\\steamapps\\common\\Halo The Master Chief Collection";
const REFERENCE = path.resolve(process.argv[3] || process.env.REACH_TEST_GAMETYPE || path.join(MCC, "haloreach", "game_variants", "koth_054.bin"));
// REACH_SERVER, else the last build here, else what setup got.
const BUILT = path.join(TOOLS, "mcp", "target", "release", "reach-workshop.exe");
if (!process.env.REACH_SERVER && fs.existsSync(BUILT)) process.env.REACH_SERVER = BUILT;
const SERVER = server.find(TOOLS);

let failures = 0;
async function test(name, fn) {
  try {
    await fn();
    console.log(`  ok   ${name}`);
  } catch (e) {
    failures++;
    console.log(`  FAIL ${name}\n       ${e.stack || e.message}`.replace(/\n/g, "\n       "));
  }
}

async function main() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "reach-workshop-test-"));
  // Backups go to the test folder, not the real Backups list.
  const client = new McpClient({ command: SERVER, env: { RVT_MCP_BACKUP_DIR: path.join(tmp, "backups") } });
  try {
    console.log("[server]");
    await test("starts and lists the tools", async () => {
      await client.start();
      assert.ok(client.tools.size >= 21, `only ${client.tools.size} tools`);
      for (const t of ["rvt_compile", "rvt_variant_info", "mcc_list_files", "mcc_repair_file", "rvt_settings_schema"]) assert.ok(client.tools.has(t), t);
    });
    await test("a refused call is a ToolError with its message", async () => {
      await assert.rejects(client.call("rvt_variant_info", { variant: path.join(tmp, "missing.bin") }), (e) => e instanceof ToolError && /not found|No such|doesn't exist|missing/i.test(e.message));
    });

    console.log("\n[settings schema]");
    const top = await client.call("rvt_settings_schema", {});
    const full = { type: "object", import_semantics: top.import_semantics, properties: {} };
    for (const s of Object.keys(top.sections)) full.properties[s] = await client.call("rvt_settings_schema", { section: s });
    const js = schema.settingsSchema(full);
    const everything = await client.call("rvt_get_settings", { variant: REFERENCE, sections: ["*"] });
    await test("the reference gametype's full export (with advanced) is valid", () => {
      const errors = validate(js, everything);
      assert.deepStrictEqual(errors.slice(0, 5), []);
    });
    await test("stock gametypes' exports are valid", async () => {
      const list = await client.call("mcc_list_files", { kind: "gametypes", location: "built_in" });
      const sample = list.files.filter((f) => !f.error).slice(0, 12);
      assert.ok(sample.length >= 5, "not enough built-in gametypes to test");
      for (const f of sample) {
        const s = await client.call("rvt_get_settings", { variant: f.path, sections: ["*"] });
        const errors = validate(js, s);
        assert.deepStrictEqual(errors.slice(0, 3), [], f.file_name);
      }
    });
    await test("out-of-range values, unknown keys and wrong types are flagged", () => {
      const errors = validate(js, { general: { round_limit: 99999, nonsense_key: 1, teams_enabled: "yes" } });
      assert.ok(errors.some((e) => e.startsWith("general.round_limit")), errors.join("; "));
      assert.ok(errors.some((e) => e.startsWith("general.nonsense_key")), errors.join("; "));
      assert.ok(errors.some((e) => e.startsWith("general.teams_enabled")), errors.join("; "));
    });
    await test("$-keys are allowed (RVT ignores them)", () => {
      assert.deepStrictEqual(validate(js, { $schema: "x", $comment: "y", general: { $note: 1 } }), []);
    });
    await test("named values autocomplete (integer_or_name)", () => {
      const ct = js.properties.advanced.properties.content_header.properties.content_type;
      assert.ok(ct.anyOf.some((a) => a.enum && a.enum.includes("game_variant")));
    });
    await test("the schema shipped with the extension matches the one generated now", () => {
      const shipped = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "schemas", "settings.schema.json"), "utf8"));
      assert.deepStrictEqual(shipped, JSON.parse(JSON.stringify(js)));
    });

    console.log("\n[json paths]");
    const sample = JSON.stringify({ general: { round_limit: 7, score_to_win: 5 }, script: { options: [{ name: "a" }, { name: "b", values: [1, 2] }] } }, null, 2);
    await test("locates keys, array items and nested keys", () => {
      const at = (p) => {
        const r = jsonPath.locate(sample, p);
        return r && sample.slice(r.start, r.end);
      };
      assert.strictEqual(at("general.round_limit"), '"round_limit"');
      assert.strictEqual(at("script.options[1].name"), '"name"');
      assert.strictEqual(sample.slice(0, jsonPath.locate(sample, "script.options[1].name").start).split("\n").length, 12);
      assert.strictEqual(at("script.options[1].values[1]"), "2");
      assert.strictEqual(at("general.missing_key"), '"general"'); // falls back to the closest parent
    });
    await test("splits RVT import messages into path and text", () => {
      assert.deepStrictEqual(jsonPath.splitMessage("general.round_limit: value 99999 can't be stored"), { path: "general.round_limit", message: "value 99999 can't be stored" });
      assert.deepStrictEqual(jsonPath.splitMessage("script.options[2].name: bad"), { path: "script.options[2].name", message: "bad" });
    });

    console.log("\n[projects]");
    let project;
    await test("New Project creates the base copy, script, settings and project file", async () => {
      project = await projects.create(client, { source: REFERENCE, folder: tmp, name: "Agent: Test/Project?" });
      assert.strictEqual(project.name, "Agent TestProject");
      for (const f of [project.file, project.variant, project.script, project.settings]) assert.ok(fs.existsSync(f), f);
      assert.ok(fs.readFileSync(project.script, "utf8").includes("for each player"), "script wasn't decompiled");
      const s = JSON.parse(fs.readFileSync(project.settings, "utf8"));
      assert.ok(s.$comment && s.metadata && !s.advanced, "settings file");
      assert.deepStrictEqual(validate(js, s), []);
      assert.ok(!fs.existsSync(project.output), "output shouldn't exist before a build");
      assert.strictEqual(fs.readFileSync(project.variant).equals(fs.readFileSync(REFERENCE)), true, "base copy differs");
    });
    await test("Build compiles settings + script into the output, leaving the base alone", async () => {
      const s = JSON.parse(fs.readFileSync(project.settings, "utf8"));
      s.metadata.title = "Built by the test";
      s.general.round_limit = 7;
      fs.writeFileSync(project.settings, JSON.stringify(s, null, 2));
      const r = await client.call("rvt_compile", { variant: project.variant, script_file: project.script, settings_file: project.settings, output: project.output, inline_ifs: false });
      assert.ok(r.ok && fs.existsSync(project.output), JSON.stringify(r).slice(0, 300));
      assert.ok(r.size && r.size.counts && r.size.counts.actions, "no size report");
      const info = await client.call("rvt_variant_info", { variant: project.output });
      assert.strictEqual(info.title, "Built by the test");
      const g = await client.call("rvt_get_settings", { variant: project.output, sections: ["general"] });
      assert.strictEqual(g.general.round_limit, 7);
      assert.strictEqual(fs.readFileSync(project.variant).equals(fs.readFileSync(REFERENCE)), true, "the base was changed");
    });
    await test("a broken script reports errors with 0-based lines and 1-based columns", async () => {
      const bad = "for each player do\n   current_player.score += 1\n   bogus_function()\nend\n";
      await assert.rejects(client.call("rvt_compile", { variant: project.variant, script: bad, check_only: true }), (e) => {
        assert.ok(e instanceof ToolError && e.details && e.details.compile, "no compile details");
        const err = e.details.compile.errors[0];
        assert.strictEqual(err.line, 2);
        assert.strictEqual(err.col, 4); // "b" of bogus_function, after 3 spaces
        return true;
      });
    });
    await test("bad settings report their JSON paths", async () => {
      await assert.rejects(client.call("rvt_compile", { variant: project.variant, script_file: project.script, settings: { general: { round_limit: 99999 } }, check_only: true }), (e) => {
        const errors = e.details && e.details.import && e.details.import.errors;
        assert.ok(errors && errors.some((m) => jsonPath.splitMessage(m).path === "general.round_limit"), JSON.stringify(e.details));
        return true;
      });
    });
    await test("settings files can have comments and trailing commas", async () => {
      const f = path.join(tmp, "commented.reach-settings.json");
      const text = '{\n  // How many rounds, with a "quoted" note\n  "general": {\n    /* inline */ "round_limit": 7,\n  },\n  "metadata": {"title": "a // b"},\n}\n';
      fs.writeFileSync(f, text);
      const ok = await client.call("rvt_compile", { variant: project.variant, script_file: project.script, settings_file: f, check_only: true });
      assert.ok(ok.ok, JSON.stringify(ok).slice(0, 300));
      fs.writeFileSync(f, text.replace('"round_limit": 7', '"round_limit": 99999'));
      const badText = fs.readFileSync(f, "utf8");
      await assert.rejects(client.call("rvt_compile", { variant: project.variant, script_file: project.script, settings_file: f, check_only: true }), (e) => {
        const m = ((e.details && e.details.import && e.details.import.errors) || []).find((x) => jsonPath.splitMessage(x).path === "general.round_limit");
        assert.ok(m, JSON.stringify(e.details));
        const loc = jsonPath.locate(badText, "general.round_limit");
        assert.strictEqual(badText.slice(loc.start, loc.end), '"round_limit"');
        return true;
      });
    });
    await test("Link writes a project for an existing script", () => {
      const script = path.join(tmp, "my script.lua");
      fs.writeFileSync(script, "for each player do\nend\n");
      const p = projects.link({ script, variant: REFERENCE });
      assert.ok(projects.samePath(p.script, script) && projects.samePath(p.variant, REFERENCE));
      assert.strictEqual(path.basename(p.output), "my script.bin");
      assert.throws(() => projects.link({ script, variant: REFERENCE }), /already exists/);
    });
    console.log("[lists and linking]");
    await test("lists sort A to Z by title (numbers in order), Recents newest first", () => {
      const files = [
        { title: "zeta", file_name: "a.bin", modified: "2026-01-02 10:00" },
        { title: "Alpha 10", file_name: "b.bin", modified: "2026-03-01 09:00" },
        { title: "Alpha 9", file_name: "c.bin", modified: "2025-12-31 23:59" },
        { title: "", file_name: "beta.bin", modified: "2026-02-01 00:00" },
      ];
      assert.deepStrictEqual(listing.visibleFiles(files, "saved", "").map((f) => f.file_name), ["c.bin", "b.bin", "beta.bin", "a.bin"]);
      assert.deepStrictEqual(listing.visibleFiles(files, "recents", "").map((f) => f.file_name), ["b.bin", "beta.bin", "a.bin", "c.bin"]);
    });
    await test("script help: every name in the official gametypes is understood", () => {
      const folder = path.join(TOOLS, "rvt-ai-docs", "examples", "gametypes");
      if (!fs.existsSync(folder)) return console.log("       (skipped: rvt-ai-docs isn't here)");
      let total = 0;
      const missed = [];
      for (const f of fs.readdirSync(folder)) {
        const s = megalo.analyze(fs.readFileSync(path.join(folder, f), "utf8"));
        for (const m of s.masked.matchAll(/(?<![\w.])[A-Za-z_]\w*(?:\[[^\]\n]*\])?(?:\([^()\n]*\))?(?:\.[A-Za-z_]\w*(?:\[[^\]\n]*\])?(?:\([^()\n]*\))?)+/g)) {
          total++;
          if (!megalo.resolve(s, m[0], m.index)) missed.push(`${f}: ${m[0]}`);
        }
      }
      assert.ok(total > 10000 && missed.length <= 12, `${missed.length} of ${total}:\n${missed.slice(0, 20).join("\n")}`);
    });

    await test("script help: aliases, scope, conditions and arguments", () => {
      /** Reads a script with a | where the cursor is. */
      const at = (text) => {
        const offset = text.indexOf("|");
        return [megalo.analyze(text.replace("|", "")), offset];
      };
      const names = (text) => (megalo.suggest(...at(text)) || { items: [] }).items.map((i) => i.name);
      const head = "alias lives = player.number[0] -- how many are left\nalias ball = global.object[1]\nalias ball_clock = object.timer[0]\nalias ball_clock = script_widget[0]\nenum mode\n a\n b = 3\n c\nend\nfunction reset_all()\n alias inner = 5\nend\n";
      let n = names(`${head}for each player do\n current_player.|\nend`);
      assert.ok(n.includes("lives") && n.includes("number") && n.includes("set_biped") && !n.includes("ball_clock") && !n.includes("is_elite"), n.join(" "));
      n = names(`${head}for each player do\n if current_player.| then\n end\nend`);
      assert.ok(n.includes("lives") && n.includes("is_elite") && !n.includes("set_biped"), "only conditions between if and then");
      n = names(`${head}ball.|`);
      assert.ok(n.includes("ball_clock") && n.includes("attach_to") && !n.includes("lives"), n.join(" "));
      n = names(`${head}|`);
      assert.ok(n.includes("ball") && n.includes("mode") && n.includes("reset_all") && n.includes("ball_clock") && !n.includes("lives") && !n.includes("inner"), n.join(" "));
      assert.deepStrictEqual(names(`${head}global.number[0] = mode.|`), ["a", "b", "c"]);
      assert.ok(names(`${head}ball.set_shape(|`).slice(0, 4).join() === "none,sphere,cylinder,box");
      assert.ok(names(`${head}ball.place_at_me(wart|, none, none, 0, 0, 0, none)`).includes("warthog"));
      for (const quiet of ["-- ball.|", 'game.show_message_to(all_players, none, "ball.|")', "alias ne|"]) assert.deepStrictEqual(names(`${head}${quiet}`), [], quiet);

      const on = (text) => megalo.describe(...at(text));
      assert.strictEqual(on(`${head}for each player do\n current_player.li|ves = 1\nend`).symbol.note, "how many are left");
      assert.strictEqual(on(`${head}ball.ball_cl|ock.reset()`).type, "timer");
      assert.strictEqual(on(`${head}ball_cl|ock.set_text("x")`).type, "widget");
      assert.strictEqual(on("declare global.number[2] with network priority low = 1 -- the score\nglobal.num|ber[2] = 4").note, "the score");
      on("alias x = y\nalias y = x\nx|.a = 1"); // aliases of each other: no endless loop
      const call = megalo.callAt(...at("send_incident(flag_grabbed, current_player, no_player, |"));
      assert.deepStrictEqual([call.name, call.index, call.entries.length], ["send_incident", 3, 2]);
      assert.strictEqual(megalo.callAt(...at('current_player.biped.set_waypoint_text("a, (b", |')).index, 1);
      for (let i = 0; i < head.length; i++) megalo.suggest(megalo.analyze(head.slice(0, i)), i); // half-typed scripts don't throw
    });

    await test("folder tree: follows real folders, goes by the script, and shows nested workspace folders once", () => {
      const C = "C:\\Code";
      const project = { name: "Race", script: `${C}\\Race\\Race.lua`, variant: "D:\\MCC\\Race.bin", output: "D:\\MCC\\Race.bin" };
      const args = {
        roots: [{ name: "Inner", path: "c:\\code\\Race" }, { name: "Code", path: C }, { name: "Codes", path: "C:\\Codes" }, { name: "Empty", path: "E:\\" }],
        found: [{ file: "C:\\Codes\\Race.reach.json", project }, { file: `${C}\\bad.reach.json`, error: "broken" }],
        scripts: [`${C}\\Race\\Archive\\v10.lua`, `${C}\\Race\\Archive\\v2.lua`, `${C}\\WIP\\Deep\\x.rvt`, "C:\\Codes\\other.rvt"],
      };
      const draw = (n) => [n.name, n.projects.length, n.scripts.length, n.count, n.folders.map(draw)];
      const all = buildTree(args);
      assert.deepStrictEqual(all.roots.map(draw), [
        ["Code", 1, 0, 5, [["Race", 1, 0, 3, [["Archive", 0, 2, 2, []]]], ["WIP", 0, 0, 1, [["Deep", 0, 1, 1, []]]]]],
        ["Codes", 0, 1, 1, []],
      ]);
      const hidden = buildTree({ ...args, hidden: ["c:\\code\\race\\archive"] });
      assert.deepStrictEqual(hidden.hidden.map(draw), [["Archive", 0, 2, 2, []]]);
      assert.strictEqual(hidden.roots[0].count, 3);
      const found = buildTree({ ...args, hidden: [`${C}\\Race\\Archive`], filter: "ARCHIVE v10" });
      assert.deepStrictEqual(found.roots.map(draw), [["Code", 0, 0, 1, [["Race", 0, 0, 1, [["Archive", 0, 1, 1, []]]]]]]);
      assert.strictEqual(found.hidden.length, 0);
      assert.deepStrictEqual(buildTree({ ...args, filter: "code" }).roots, [], "the workspace folder's own name matches everything in it");
    });

    await test("filter matches title, file name or description, ignoring case", () => {
      const files = [
        { title: "Rocket Hog", file_name: "rh.bin" },
        { title: "Slayer", file_name: "slayer_054.bin", description: "Kill rocket players" },
        { title: "Race", file_name: "ROCKET_race.bin" },
        { title: "Oddball", file_name: "oddball.bin" },
      ];
      assert.deepStrictEqual(listing.visibleFiles(files, "saved", "  rocket ").map((f) => f.title), ["Race", "Rocket Hog", "Slayer"]);
    });
    await test("Link suggests the gametype whose name matches the script", () => {
      const script = path.join(tmp, "my scripts", "TK_dev_main v5.3.0 (v5.2.3).lua");
      const c = (title, file_name, folder = "C:/MCC/game_variants") => ({ info: { title, file_name, path: path.join(folder, file_name) } });
      const ranked = projects.rankGametypes(script, [c("Slayer", "slayer_054.bin"), c("Race", "race_054.bin"), c("Team King", "Team King.bin"), c("Infection", "infection_054.bin")]);
      assert.strictEqual(ranked[0].info.title, "Team King");
      assert.ok(ranked[0].score > 0 && ranked.slice(1).every((r) => r.score === 0), JSON.stringify(ranked.map((r) => [r.info.title, r.score])));
      // Shared words, and a file in the script's own folder wins a tie.
      const near = projects.rankGametypes(path.join(tmp, "rocket_race_v2.lua"), [c("Rocket Race", "rocket_race_hog_054.bin"), c("Rocket Race", "my copy.bin", tmp), c("Slayer", "x.bin")]);
      assert.deepStrictEqual(near.map((r) => r.info.file_name).slice(0, 2), ["my copy.bin", "rocket_race_hog_054.bin"]);
      assert.strictEqual(projects.matchScore(path.join(tmp, "main.lua"), { title: "Main Event", file_name: "m.bin" }), 0, "common words like main don't count");
    });
    await test("new gametypes get the file name Alphabetize would give their title", () => {
      assert.strictEqual(projects.titleFileName("My Gametype Test"), "My Gametype Test.bin");
      assert.strictEqual(projects.titleFileName("Comment // test"), "Comment  test.bin"); // like the tools: characters dropped, spaces kept
      assert.strictEqual(projects.titleFileName("What? Now."), "What Now.bin");
      assert.strictEqual(projects.titleFileName("???"), "");
    });
    await test("renaming a project's gametype or output updates the project file", () => {
      const dir = path.join(tmp, "retarget");
      fs.mkdirSync(dir, { recursive: true });
      const script = path.join(dir, "my mode.lua");
      fs.writeFileSync(script, "for each player do\nend\n");
      const mcc = path.join(tmp, "fake mcc", "game_variants");
      const out = path.join(mcc, "old name.bin");
      const p = projects.link({ script, variant: REFERENCE, output: out });
      assert.ok(path.isAbsolute(p.data.output) && path.isAbsolute(p.data.variant), "paths outside the project folder are stored in full");
      assert.strictEqual(p.data.script, "my mode.lua", "paths inside it stay relative");
      const changed = projects.retarget(p.file, [{ from_path: out, to_path: path.join(mcc, "New Name.bin") }]);
      assert.ok(changed);
      assert.ok(projects.samePath(projects.load(p.file).output, path.join(mcc, "New Name.bin")));
      assert.strictEqual(projects.retarget(p.file, [{ from_path: path.join(mcc, "unrelated.bin"), to_path: path.join(mcc, "x.bin") }]), false);
    });
    await test("settings edits keep comments and layout", () => {
      const jsonc = require("../lib/jsonc");
      const src = [
        "{",
        '  "$comment": "mine",',
        "  // round settings",
        '  "general": {',
        '    "round_limit": 3, // three rounds',
        '    "teams_enabled": false,',
        "  },",
        '  "team": { "teams": [ { "enabled": true }, { "enabled": false } ] },',
        '  "script": {',
        '    "strings": ["A", "B"]',
        "  }",
        "}",
        "",
      ].join("\n");
      // Replace in place.
      let out = jsonc.setValue(src, ["general", "round_limit"], 5);
      assert.ok(out.includes('"round_limit": 5, // three rounds') && out.includes("// round settings"), out);
      assert.strictEqual(jsonc.parse(out).general.round_limit, 5);
      // A new key in an existing object, after a trailing comma.
      out = jsonc.setValue(out, ["general", "grace_period"], 4);
      assert.deepStrictEqual(jsonc.parse(out).general, { round_limit: 5, teams_enabled: false, grace_period: 4 });
      assert.ok(/"teams_enabled": false,\n    "grace_period": 4\n  },/.test(out), out);
      // Array items and one-line objects.
      out = jsonc.setValue(out, ["team", "teams", 1, "enabled"], true);
      assert.ok(out.includes('{ "enabled": true }, { "enabled": true }'), out);
      out = jsonc.setValue(out, ["team", "teams", 0, "fireteam_count"], 2);
      assert.ok(out.includes('{ "enabled": true, "fireteam_count": 2 }'), out);
      // A whole new section, and a nested path that doesn't exist yet.
      out = jsonc.setValue(out, ["respawn", "lives_per_round"], 1);
      out = jsonc.setValue(out, ["script", "options"], [{ name: 0 }]);
      out = jsonc.setValue(out, ["script", "strings", 1], "Bee");
      const d = jsonc.parse(out);
      assert.deepStrictEqual([d.respawn, d.script.options, d.script.strings], [{ lives_per_round: 1 }, [{ name: 0 }], ["A", "Bee"]]);
      assert.ok(out.includes('"$comment": "mine"') && out.includes("// three rounds"));
      // Removing a key, its comma and its comment.
      out = jsonc.removeValue(out, ["general", "round_limit"]);
      assert.ok(!out.includes("three rounds"));
      out = jsonc.removeValue(out, ["respawn"]);
      assert.deepStrictEqual(Object.keys(jsonc.parse(out)), ["$comment", "general", "team", "script"]);
      // An empty file becomes an object.
      assert.deepStrictEqual(jsonc.parse(jsonc.setValue("", ["general", "symmetric"], true)), { general: { symmetric: true } });
    });
    await test("the settings form writes scripted lists whole, and other settings key by key", () => {
      const { merge, plan } = require("../lib/settingsData");
      const base = {
        general: { round_limit: 3, symmetric: true },
        team: { teams: [{ enabled: true }, { enabled: false }] },
        script: { options: [{ name: 0 }, { name: 1 }], strings: ["A", "B"] },
      };
      const file = { general: { round_limit: 5 }, team: { teams: [null, { enabled: true }] } };
      const shown = merge(base, file);
      assert.deepStrictEqual(shown.general, { round_limit: 5, symmetric: true });
      assert.deepStrictEqual(shown.team.teams, [{ enabled: true }, { enabled: true }], "a null item keeps the gametype's");
      // Fixed lists (teams) keep the gametype's other items; the script's lists are replaced.
      const longer = merge({ team: { teams: [{ enabled: true }, { enabled: true }, { enabled: true }] }, script: { options: [{ name: 0 }, { name: 1 }] } }, { team: { teams: [{ enabled: false }] }, script: { options: [{ name: 5 }] } });
      assert.deepStrictEqual(longer.team.teams, [{ enabled: false }, { enabled: true }, { enabled: true }]);
      assert.deepStrictEqual(longer.script.options, [{ name: 5 }]);
      assert.deepStrictEqual(merge({ a: [1, 2, 3] }, { a: [4] }).a, [4], "lists of plain values are replaced");
      // A key in an object that's in the file: just that key.
      assert.deepStrictEqual(plan(file, shown, ["general", "symmetric"], false), { path: ["general", "symmetric"], value: false });
      // A whole section that isn't in the file: still just that key.
      assert.deepStrictEqual(plan(file, shown, ["respawn", "lives_per_round"], 1), { path: ["respawn", "lives_per_round"], value: 1 });
      // A list the file doesn't have: the whole list, so RVT doesn't drop the other items.
      assert.deepStrictEqual(plan(file, shown, ["script", "options", 1, "name"], 7), { path: ["script", "options"], value: [{ name: 0 }, { name: 7 }] });
      // A list item the file has as null: the whole list again.
      assert.deepStrictEqual(plan(file, shown, ["team", "teams", 0, "enabled"], false), { path: ["team", "teams"], value: [{ enabled: false }, { enabled: true }] });
      // A list item the file has: just the key.
      assert.deepStrictEqual(plan(file, shown, ["team", "teams", 1, "enabled"], false), { path: ["team", "teams", 1, "enabled"], value: false });
    });
    await test("the settings form shows a file from before 0.5.1 with the right sort_order names", () => {
      const { upgrade } = require("../lib/settingsData");
      const jsonc = require("../lib/jsonc");
      const old = '{\n  "format_version": 1, // old\n  "script": {\n    "stats": [\n      { "sort_order": "descending" }, // first\n      { "sort_order": "obsolete_2" },\n      { "sort_order": 1 },\n      { "name": 0 },\n    ],\n  },\n}\n';
      const now = old.replace("1, // old", "2, // old").replace('"descending"', '"ignored"').replace('"obsolete_2"', '"descending"');
      assert.strictEqual(upgrade(old), now);
      assert.strictEqual(upgrade(now), now);
      for (const same of ["", "{}", '{"script": {"stats": [{"sort_order": "descending"}]}}', '{"format_version": 2, "general": {}}', "[]"]) assert.strictEqual(upgrade(same), same);
      assert.deepStrictEqual(jsonc.parse(upgrade('{"script": {"stats": [{"sort_order": "obsolete_2"}]}}')), { script: { stats: [{ sort_order: "descending" }] }, format_version: 2 });
      assert.throws(() => upgrade("{not json"));
    });
    await test("malformed project files give a readable error", () => {
      const f = path.join(tmp, "broken.reach.json");
      fs.writeFileSync(f, '{"script": "x.megalo"}');
      assert.throws(() => projects.load(f), /needs a "variant" path/);
      fs.writeFileSync(f, "{not json");
      assert.throws(() => projects.load(f), /isn't valid JSON/);
    });
    await test("map contents: Sop's decoder (unchanged) reads MCC's own maps", async () => {
      const mapContents = require("../lib/mapContents");
      const vendored = path.join(__dirname, "..", "lib", "vendor", "hms-mvar", "hms-mvar.classic.js");
      const bytes = fs.readFileSync(vendored);
      const blob = require("crypto").createHash("sha1").update(`blob ${bytes.length}\0`).update(bytes).digest("hex");
      assert.strictEqual(blob, "d6eee1d4a0288ba57b4c41203a7747aed24f3d21", "the vendored decoder was changed");
      const folder = path.join(process.env["ProgramFiles(x86)"] || "C:\\Program Files (x86)", "Steam", "steamapps", "common", "Halo The Master Chief Collection", "haloreach", "map_variants");
      const file = path.join(folder, "damnation_cl_031.mvar");
      if (!fs.existsSync(file)) return console.log("     (skipped: MCC isn't installed here)");
      const m = mapContents.read(file);
      assert.strictEqual(m.baseMap, "Penance");
      assert.ok(m.objects.length > 10 && m.budget.max > 0, JSON.stringify({ n: m.objects.length, budget: m.budget }));
      assert.ok(m.typeCounts.get("Spawn Point") > 0, JSON.stringify([...m.typeCounts]));
      assert.strictEqual(typeof globalThis.HmsMvar, "undefined", "the decoder's global was left behind");
      const bad = path.join(tmp, "cut short.mvar");
      fs.writeFileSync(bad, fs.readFileSync(file).subarray(0, 600));
      assert.throws(() => mapContents.read(bad), /cut short|ends/);
    });
    await test("object names: the listing is parsed, and names are tidied", async () => {
      const on = require("../lib/objectNames");
      const names = on.parseDump("map=x\n  [  0] cat=0 entry=0 variants=1  assault_rifle\r\n  [ 38] cat=3 entry=7 variants=3  warthogs\n        v=0 obj=0x1 mode=0x2 'warthog_default'\n        v=2 obj=0x1 mode=0x2 'warthog_rocket'\n");
      assert.deepStrictEqual([...names], [["0.0", "assault_rifle"], ["38.0", "warthog_default"], ["38.2", "warthog_rocket"]]);
      assert.deepStrictEqual(["ff_cex_catwalk_lg", "block_1x1_flat", "wep_nade_frag", "obj_hill_marker"].map(on.pretty), ["Catwalk Large", "Block 1x1 Flat", "Frag Grenade", "Hill Marker"]);
      assert.strictEqual(on.findExe("", tmp), null);
      for (const v of ["HaloMapStudio-1.8.0-windows-x64", "HaloMapStudio-1.10.0-windows-x64"]) {
        fs.mkdirSync(path.join(tmp, "Halo Map Studio", v), { recursive: true });
        fs.writeFileSync(path.join(tmp, "Halo Map Studio", v, "hms-app.exe"), "");
      }
      assert.match(on.findExe("", tmp), /1\.10\.0/, "the newest version is used");
      assert.deepStrictEqual(await on.namesFor({ exe: null, haloreach: tmp, mapId: 1 }), { names: null, why: "no-hms" });
      assert.deepStrictEqual(await on.namesFor({ exe: "x", haloreach: tmp, mapId: 1 }), { names: null, why: "no-map" });
    });

    await test("playlists: an entry's name has 15 characters at most, as in MCC", () => {
      const entry = (name) => ({ entries: [{ name, gametype: "Built-in/a.bin", maps: [{ map: "Built-in/a.mvar", count: 1 }] }] });
      assert.deepStrictEqual(playlist.problems(entry("Fifteen letters"), () => true), []);
      assert.ok(/16 characters. MCC allows 15/.test(playlist.problems(entry("Sixteen letters!"), () => true)[0].message));
      assert.strictEqual(playlist.shortName("Fifteen letters and more"), "Fifteen letters");
      assert.strictEqual(playlist.shortName("Two words and so on"), "Two words and s");
      const read = (f) => fs.readFileSync(path.join(__dirname, "..", f), "utf8");
      assert.ok(read("media/playlist-editor.js").includes(`NAME_LIMIT = ${playlist.NAME_LIMIT};`), "the editor has another limit");
      assert.strictEqual(JSON.parse(read("schemas/reach-playlist.schema.json")).properties.entries.items.properties.name.maxLength, playlist.NAME_LIMIT);
    });
    await test("the Reach Workshop folder: the setting, then what's open, then where setup ran", () => {
      const make = (...at) => {
        const dir = path.join(tmp, "find", ...at);
        fs.mkdirSync(path.join(dir, "mcp"), { recursive: true });
        fs.writeFileSync(path.join(dir, toolsFolder.MARK), "");
        return dir;
      };
      const [set, open, ran] = [make("set"), make("open"), make("zip", "Reach Workshop")];
      const mine = path.join(tmp, "find", "my", "scripts");
      fs.mkdirSync(mine, { recursive: true });
      const real = process.env.USERPROFILE;
      process.env.USERPROFILE = path.join(tmp, "find", "profile");
      try {
        assert.strictEqual(toolsFolder.find("", [mine]), null, "found without a note");
        fs.mkdirSync(path.dirname(toolsFolder.noteFile()), { recursive: true });
        fs.writeFileSync(toolsFolder.noteFile(), ran);
        assert.strictEqual(toolsFolder.find("", [mine]), ran);
        assert.strictEqual(toolsFolder.find("", []), ran, "with no folder open");
        assert.strictEqual(toolsFolder.find(path.join(tmp, "gone"), [mine]), ran, "with a setting that's gone");
        assert.strictEqual(toolsFolder.find("", [mine, open]), open);
        assert.strictEqual(toolsFolder.find(set, [open]), set);
        fs.writeFileSync(toolsFolder.noteFile(), path.join(tmp, "gone"));
        assert.strictEqual(toolsFolder.find("", [mine]), null, "a note about a folder that's gone");
      } finally {
        process.env.USERPROFILE = real;
      }
      assert.strictEqual(toolsFolder.picked(ran), ran);
      assert.strictEqual(toolsFolder.picked(path.dirname(ran)), ran, "the folder around it");
      assert.strictEqual(toolsFolder.picked(mine), null);
      assert.strictEqual(toolsFolder.picked(path.join(tmp, "find")), null, "more than one inside");
    });

    await test("the program with the tools: missing until setup has run", async () => {
      const tools = path.join(tmp, "tools");
      const ours = path.join(tools, server.OWN);
      const { REACH_SERVER } = process.env;
      delete process.env.REACH_SERVER;
      const log = [];
      const late = new McpClient({ command: () => server.find(tools), log: (l) => log.push(l) });
      try {
        const missing = (e) => e.code === server.MISSING && /setup\.cmd/.test(e.message);
        assert.throws(() => server.find(tools), missing);
        await assert.rejects(late.call("mcc_author", {}), missing);
        fs.mkdirSync(path.dirname(ours), { recursive: true });
        fs.copyFileSync(SERVER, ours);
        await late.start();
        assert.ok(late.tools.size && log.some((l) => l.includes(ours)), "it's there now: the next try works");
        const stopped = new McpClient({ command: () => server.find(tools) });
        const starting = assert.rejects(stopped.start(), /was stopped/);
        stopped.dispose();
        await starting;
        assert.strictEqual(stopped.proc, null, "nothing left running");
      } finally {
        if (REACH_SERVER) process.env.REACH_SERVER = REACH_SERVER;
        const gone = late.proc && new Promise((resolve) => late.proc.once("exit", resolve));
        late.dispose();
        await gone;
      }
    });

    await test("new versions: the newest release counts, and it's told once a day until you have it", async () => {
      const state = new Map();
      state.update = async (k, v) => void state.set(k, v);
      const get0 = state.get.bind(state);
      state.get = (k, d) => (state.has(k) ? get0(k) : d);
      let tags = ["v0.4.2-beta.1", "v0.10.0-beta.1", "v0.9.9", "notes"];
      let asked = 0;
      const get = async () => (asked++, { ok: true, json: async () => tags.map((tag_name) => ({ tag_name })) });
      const at = (day, hour) => new Date(2027, 0, day, hour).getTime();
      const found = await updates.due(state, "0.4.3", { get, now: at(1, 9) });
      assert.strictEqual(found.name, "0.10.0");
      assert.ok(found.url.endsWith("/reach-workshop/releases/tag/v0.10.0-beta.1"), found.url);
      assert.strictEqual(await updates.due(state, "0.4.3", { get, now: at(1, 23) }), null);
      assert.strictEqual(asked, 1, "asked twice in a day");
      assert.strictEqual((await updates.due(state, "0.4.3", { get, now: at(2, 8) })).name, "0.10.0", "not told again the next day");
      assert.strictEqual(await updates.due(state, "0.4.3", { get, now: at(2, 9) }), null, "told twice in a day");
      assert.strictEqual(await updates.due(state, "0.10.0", { get, now: at(3, 9) }), null, "told after updating");
      tags = ["v0.11.0-beta.1"];
      assert.strictEqual(await updates.due(state, "0.11.0", { get, now: at(4, 9) }), null, "told about the version it is");
      assert.strictEqual((await updates.due(state, "0.4.3", { get, now: at(5, 9) })).name, "0.11.0");
      const offline = async () => { throw new Error("offline"); };
      await assert.rejects(updates.due(state, "0.4.3", { get: offline, now: at(6, 9) }), /offline/);
      tags = ["v0.12.0"];
      assert.strictEqual((await updates.due(state, "0.4.3", { get, now: at(6, 10) })).name, "0.12.0", "a failed check counted as today's");
    });
    await test("new versions: one that's installed but not in use yet needs a reload, not an update", () => {
      const dir = fs.mkdtempSync(path.join(os.tmpdir(), "reach-extensions-"));
      try {
        for (const v of ["0.5.0", "0.5.1"]) fs.mkdirSync(path.join(dir, `joecuddlefish.reach-workshop-${v}`));
        const running = { id: "JoeCuddlefish.reach-workshop", extensionPath: path.join(dir, "joecuddlefish.reach-workshop-0.5.0") };
        assert.strictEqual(updates.installed(running, "0.5.1"), true);
        assert.strictEqual(updates.installed(running, "0.5.10"), false);
      } finally {
        fs.rmSync(dir, { recursive: true });
      }
    });
    await test("F5 and Ctrl+Shift+B work from the sidebar too, not only with the cursor in the script", () => {
      const { keybindings } = require("../package.json").contributes;
      for (const key of ["f5", "ctrl+shift+b"]) {
        const { when } = keybindings.find((k) => k.key === key);
        assert.match(when, /reachWorkshop\.scriptHasProject/);
        assert.doesNotMatch(when, /editorLangId|editorTextFocus/, `${key}: those are only set while the editor has focus`);
      }
    });

    await test("object names: Halo Map Studio names the objects on MCC's own maps", async () => {
      const on = require("../lib/objectNames");
      const exe = on.findExe("", path.join(__dirname, "..", "..", ".."));
      const haloreach = path.join(process.env["ProgramFiles(x86)"] || "C:\\Program Files (x86)", "Steam", "steamapps", "common", "Halo The Master Chief Collection", "haloreach");
      if (!exe || !fs.existsSync(haloreach)) return console.log("     (skipped: needs Halo Map Studio and MCC)");
      const folder = path.join(haloreach, "map_variants");
      let total = 0;
      for (const f of fs.readdirSync(folder).filter((n) => /_cl_\d+\.mvar$/i.test(n))) {
        const m = require("../lib/mapContents").read(path.join(folder, f));
        const { names, why } = await on.namesFor({ exe, haloreach, mapId: m.mapId });
        assert.ok(names, `${f}: ${why}`);
        for (const o of m.objects) assert.ok(names.get(o.item), `${f}: no name for ${o.item}`);
        total += m.objects.length;
      }
      assert.ok(total > 100, String(total));
    });
  } finally {
    client.dispose();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  console.log(`\n${failures} failure(s)`);
  process.exit(failures ? 1 : 0);
}

main().catch((e) => {
  console.error(e);
  process.exit(1);
});
