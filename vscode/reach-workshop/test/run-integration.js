// Runs test/integration in a separate, throwaway VS Code instance: its own profile and extensions
// folders, a scratch USERPROFILE so hot reload writes to a test folder, not MCC's, and a copy of MCC's Built-in files.
// Usage: node test/run-integration.js [tools folder] [path to Code.exe]
// It tests with MCC's King of the Hill. To use a gametype of your own, set REACH_TEST_GAMETYPE (a .bin) and REACH_TEST_SCRIPT (its script).
"use strict";
const cp = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const EXT = path.resolve(__dirname, "..");
const TOOLS = path.resolve(process.argv[2] || path.join(EXT, "..", ".."));
const CODE = process.argv[3] || path.join(process.env.LOCALAPPDATA, "Programs", "Microsoft VS Code", "Code.exe");

const root = fs.mkdtempSync(path.join(os.tmpdir(), "reach-workshop-it-"));
const dirs = Object.fromEntries(["user-data", "extensions", "workspace", "profile"].map((d) => [d, path.join(root, d)]));
for (const d of Object.values(dirs)) fs.mkdirSync(d, { recursive: true });
fs.mkdirSync(path.join(dirs["user-data"], "User"), { recursive: true });
fs.writeFileSync(
  path.join(dirs["user-data"], "User", "settings.json"),
  JSON.stringify({
    "reachWorkshop.toolsFolder": TOOLS,
    // Never rename files in the real MCC install from a test.
    "reachWorkshop.autoAlphabetize": false,
    "security.workspace.trust.enabled": false,
    "telemetry.telemetryLevel": "off",
    "workbench.startupEditor": "none",
    "extensions.autoCheckUpdates": false,
    "update.mode": "none",
  }),
);
// A copy of MCC's Built-in gametypes and maps (just the files), so tests that create files there never touch the real install.
const realInstall = process.env.MCC_INSTALL || path.join(process.env["ProgramFiles(x86)"] || "C:\\Program Files (x86)", "Steam", "steamapps", "common", "Halo The Master Chief Collection");
const fakeInstall = path.join(root, "mcc");
for (const sub of ["game_variants", "map_variants"]) {
  const from = path.join(realInstall, "haloreach", sub);
  const to = path.join(fakeInstall, "haloreach", sub);
  fs.mkdirSync(to, { recursive: true });
  if (!fs.existsSync(from)) continue;
  for (const f of fs.readdirSync(from)) if (/\.(bin|mvar)$/i.test(f)) fs.copyFileSync(path.join(from, f), path.join(to, f));
}
// The base maps themselves are big: a link, which the tools only read through. Removed again below.
const mapsLink = path.join(fakeInstall, "haloreach", "maps");
if (fs.existsSync(path.join(realInstall, "haloreach", "maps")) && !fs.existsSync(mapsLink)) fs.symlinkSync(path.join(realInstall, "haloreach", "maps"), mapsLink, "junction");
const unlinkMaps = () => {
  try {
    if (fs.lstatSync(mapsLink).isSymbolicLink()) fs.unlinkSync(mapsLink);
  } catch {
    /* there was none */
  }
};
process.on("exit", unlinkMaps);
const config = {
  reference: process.env.REACH_TEST_GAMETYPE || path.join(realInstall, "haloreach", "game_variants", "koth_054.bin"),
  script: process.env.REACH_TEST_SCRIPT || null, // null: the gametype's own script, decompiled
  profile: dirs.profile,
  builtIn: path.join(fakeInstall, "haloreach", "game_variants"),
  results: path.join(root, "results.txt"),
};
const configFile = path.join(root, "config.json");
fs.writeFileSync(configFile, JSON.stringify(config));

// A stand-in for Unfunkable's extension, which has .rvt files too: scripts must still open as ours.
const other = path.join(root, "unfunkable");
fs.mkdirSync(other);
fs.writeFileSync(path.join(other, "package.json"), JSON.stringify({ name: "reachvarianttool", publisher: "unfunkable", version: "0.5.0", engines: { vscode: "^1.75.0" }, contributes: { languages: [{ id: "rvt", extensions: [".rvt"] }] } }));

const args = [
  dirs.workspace,
  `--user-data-dir=${dirs["user-data"]}`,
  `--extensions-dir=${dirs.extensions}`,
  `--extensionDevelopmentPath=${EXT}`,
  `--extensionDevelopmentPath=${other}`,
  `--extensionTestsPath=${path.join(EXT, "test", "integration", "index.js")}`,
  "--disable-workspace-trust",
  "--skip-welcome",
  "--skip-release-notes",
  "--disable-gpu",
];
const built = path.join(TOOLS, "mcp", "target", "release", "reach-workshop.exe"); // the last build here, else what setup got
if (!process.env.REACH_SERVER && fs.existsSync(built)) process.env.REACH_SERVER = built;
// Backups go to the test folder, not the real Backups list.
const env = Object.assign({}, process.env, { USERPROFILE: dirs.profile, REACH_TEST_CONFIG: configFile, RVT_MCP_BACKUP_DIR: path.join(root, "backups"), MCC_INSTALL: fakeInstall, REACH_TEST_MCC_OPEN: path.join(root, "mcc is open") });
delete env.ELECTRON_RUN_AS_NODE;
console.log(`VS Code test instance in ${root}`);
const proc = cp.spawn(CODE, args, { env, stdio: "inherit" });
proc.on("exit", (code) => {
  const out = fs.existsSync(config.results) ? fs.readFileSync(config.results, "utf8") : "(no results written)";
  console.log(out);
  const failed = code !== 0 || /FAIL/.test(out);
  console.log(failed ? `failed (VS Code exit code ${code})` : "all passed");
  unlinkMaps(); // before the folder is deleted, so nothing can reach through it
  // The playlist test's helper, which waits for MCC to close, stops a few seconds after it's cancelled. Until then it has a file open.
  for (let tries = 0; !failed && fs.existsSync(root); tries++) {
    try {
      fs.rmSync(root, { recursive: true, force: true });
    } catch (e) {
      if (tries >= 60) throw e;
      Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 500);
    }
  }
  process.exit(failed ? 1 : 0);
});
