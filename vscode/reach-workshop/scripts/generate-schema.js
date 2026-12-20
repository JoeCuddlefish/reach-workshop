// Writes schemas/settings.schema.json (and rvt-settings.json, for the settings form) from ReachVariantTool's own settings description, through
// the MCP server. Usage: node scripts/generate-schema.js <tools folder> [python]
"use strict";
const fs = require("fs");
const path = require("path");
const { McpClient } = require("../lib/mcpClient");
const schema = require("../lib/schema");

async function main() {
  const tools = process.argv[2];
  if (!tools) throw new Error("usage: node scripts/generate-schema.js <tools folder> [python]");
  const client = new McpClient({ python: process.argv[3] || "python", server: path.join(tools, "mcp", "rvt_mcp_server.py") });
  try {
    const top = await client.call("rvt_settings_schema", {});
    const full = { type: "object", import_semantics: top.import_semantics, properties: {} };
    for (const section of Object.keys(top.sections)) full.properties[section] = await client.call("rvt_settings_schema", { section });
    const out = path.join(__dirname, "..", "schemas", "settings.schema.json");
    fs.writeFileSync(out, JSON.stringify(schema.settingsSchema(full), null, 1) + "\n", "utf8");
    // The settings form is built from RVT's own description.
    fs.writeFileSync(path.join(__dirname, "..", "schemas", "rvt-settings.json"), JSON.stringify(full) + "\n", "utf8");
    console.log(`wrote ${out} (${Object.keys(full.properties).length} sections)`);
  } finally {
    client.dispose();
  }
}

main().catch((e) => {
  console.error(e.message);
  process.exit(1);
});
