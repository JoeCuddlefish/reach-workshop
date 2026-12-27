// Finds Python for the tools server: normally the one setup.cmd puts in the Reach Workshop folder, so nobody has to install it.
"use strict";
const { execFile } = require("child_process");
const path = require("path");

const OWN = path.join("build", "python", "python.exe"); // config.PYTHON in mcp/rvt_mcp/config.py
const MISSING = "NO_PYTHON";

// It has to run: Windows has a "python" of its own that only says to get it from the Store (exit code 9009).
const works = (command) =>
  new Promise((resolve) => execFile(command, ["-c", "import sys; sys.exit(sys.version_info < (3, 10))"], { windowsHide: true, timeout: 20000 }, (e) => resolve(!e)));

/** The first that works: the setting, the one in the Reach Workshop folder, then the PC's own. */
async function find(setting, tools) {
  for (const command of [setting, path.join(tools, OWN), "python"]) if (command && (await works(command))) return command;
  const e = new Error("Reach Workshop can't find the Python it runs on. Run setup.cmd in the Reach Workshop folder to get it, then try again.");
  e.code = MISSING;
  throw e;
}

module.exports = { OWN, MISSING, find };
