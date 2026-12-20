// Writes preview.html from index.html: a preview of the settings form outside VS Code, with a gametype's real settings.
// Usage: node make.js <settings export .json> [file|gametype]
"use strict";
const fs = require("fs");
const path = require("path");
const describe = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "..", "schemas", "rvt-settings.json"), "utf8"));
const data = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const mode = process.argv[3] || "gametype";
const target = mode === "file" ? { general: data.general, script: { strings: data.script.strings, options: data.script.options } } : {};
const rvtNames = require("../../lib/rvtNames");
const names = { values: rvtNames.VALUES, hints: rvtNames.HINTS, maps: rvtNames.MAPS, engine: rvtNames.engineOptions() };
const projectInfo = { name: "my_gametype", file: "C:/dev/x/my_gametype.reach.json", script: "C:/dev/x/my_gametype.lua", variant: "C:/MCC/game_variants/My Gametype Test.bin", output: "C:/MCC/game_variants/My Gametype Test.bin", settings: "C:/dev/x/my_gametype.reach-settings.json", inlineIfs: false, inlineDefault: "RVT's own setting" };
const icons = {};
for (let i = -1; i <= 30; i++) icons[i] = "data:image/png;base64," + fs.readFileSync(path.join(__dirname, "../../media/gametype-icons", `${i}.png`)).toString("base64");
const load = { type: "load", names, projectInfo, icons, describe, mode, fileName: mode === "file" ? "My Gametype.reach-settings.json" : "My Gametype BETA.bin", title: data.metadata.title || "My Gametype", data, target, hasBase: mode === "file", baseName: "My Gametype BETA.bin", project: mode === "file", readOnly: false, pending: false, error: null };
// One self-contained page: the browser pane shows a local file without the files next to it.
const media = (f) => fs.readFileSync(path.join(__dirname, "..", "..", "media", f), "utf8");
const html = fs
  .readFileSync(path.join(__dirname, "index.html"), "utf8")
  .replace('<link rel="stylesheet" href="../../media/settings-form.css">', () => `<style>${media("settings-form.css")}</style>`)
  .replace('<script src="data.js"></script>', () => `<script>window.__LOAD = ${JSON.stringify(load).replace(/</g, "\\u003c")};</script>`)
  .replace('<script src="../../media/settings-form.js"></script>', () => `<script>${media("settings-form.js")}</script>`);
fs.writeFileSync(path.join(__dirname, "preview.html"), html);
console.log("wrote preview.html", mode);
