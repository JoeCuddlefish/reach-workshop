// Finds the program with the tools, which setup.cmd puts in the Reach Workshop folder.
"use strict";
const fs = require("fs");
const path = require("path");

const OWN = path.join("build", "reach-workshop.exe"); // server_exe() in mcp/src/config.rs
const MISSING = "NO_SERVER";

/** Its path. REACH_SERVER is for trying out another build. */
function find(tools) {
  const exe = process.env.REACH_SERVER || path.join(tools, OWN);
  if (fs.existsSync(exe)) return exe;
  const e = new Error("Reach Workshop's own program isn't in its folder. Run setup.cmd in the Reach Workshop folder to get it, then try again.");
  e.code = MISSING;
  throw e;
}

module.exports = { OWN, MISSING, find };
