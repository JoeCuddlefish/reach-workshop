// Turns ReachVariantTool's settings description (--describe-json, or the MCP tool
// rvt_settings_schema) into a JSON Schema, so VS Code can autocomplete and check settings files.
"use strict";

function describe(node) {
  const parts = [];
  if (node.description) parts.push(node.description);
  if (node.format) parts.push(node.format);
  if (node.import) parts.push(`Import: ${node.import}`);
  if (node.null_means) parts.push(`null means ${node.null_means}.`);
  if (node.optional) parts.push("Optional.");
  if (typeof node.min === "number" && typeof node.max === "number") parts.push(`Range ${node.min} to ${node.max}.`);
  return parts.join(" ");
}

const HEX = "^(0x)?[0-9A-Fa-f]*$";

// RVT describes some small objects in shorthand: {"name": "string_reference", "value": "integer -512..511"}.
function fromShorthand(text) {
  const m = /^(\w+)(?:\s+(-?\d+)\.\.(-?\d+))?$/.exec(text.trim());
  if (!m) return { description: text };
  const node = { type: m[1] };
  if (m[2] !== undefined) {
    node.min = Number(m[2]);
    node.max = Number(m[3]);
  }
  return node;
}

function convert(node) {
  if (typeof node === "string") node = fromShorthand(node);
  if (!node || typeof node !== "object") return {};
  if (node.type === undefined && Object.values(node).length && Object.values(node).every((v) => typeof v === "string")) {
    node = { type: "object", properties: node };
  }
  const out = {};
  const text = describe(node);
  const range = (o) => {
    if (typeof node.min === "number") o.minimum = node.min;
    if (typeof node.max === "number") o.maximum = node.max;
    return o;
  };

  switch (node.type) {
    case "object": {
      // RVT exports null for objects that don't apply (an enum option's "range", for example).
      out.type = ["object", "null"];
      out.properties = {};
      for (const [key, child] of Object.entries(node.properties || {})) out.properties[key] = convert(child);
      // RVT ignores keys that start with "$", so files can carry "$schema" and "$comment".
      out.patternProperties = { "^\\$": {} };
      out.additionalProperties = false;
      break;
    }
    case "array": {
      // null for lists that don't apply (a range option's "values").
      out.type = ["array", "null"];
      if (node.items) out.items = convert(node.items);
      const max = node.length !== undefined ? node.length : node.max_items;
      if (typeof max === "number") out.maxItems = max;
      // "a null item leaves that item unchanged"
      if (node.import && /null/.test(node.import) && out.items) out.items = { anyOf: [out.items, { type: "null" }] };
      break;
    }
    case "integer":
      range(Object.assign(out, { type: "integer" }));
      break;
    case "number":
      range(Object.assign(out, { type: "number" }));
      break;
    case "boolean":
      out.type = "boolean";
      break;
    case "string":
      out.type = "string";
      if (typeof node.max_length === "number") out.maxLength = node.max_length;
      break;
    case "integer_or_name": {
      const names = (node.names || []).filter((n) => typeof n === "string" && n.length);
      const alternatives = [range({ type: "integer" })];
      if (names.length) alternatives.push({ type: "string", enum: names });
      out.anyOf = alternatives;
      if (names.length) out.defaultSnippets = names.map((n) => ({ label: n, body: n }));
      break;
    }
    case "integer_or_datetime":
      out.anyOf = [{ type: "integer" }, { type: "string", format: "date-time" }];
      break;
    case "hex_uint64":
      out.anyOf = [{ type: "string", pattern: HEX }, { type: "integer", minimum: 0 }];
      break;
    case "hex_bytes":
      out.type = "string";
      out.pattern = HEX;
      break;
    case "index_set": {
      out.type = "array";
      out.uniqueItems = true;
      const index = { type: "integer", minimum: 0 };
      if (typeof node.max_index === "number") index.maximum = node.max_index;
      const names = (node.names || []).filter((n) => typeof n === "string" && n.length);
      out.items = names.length ? { anyOf: [index, { type: "string", enum: names }] } : index;
      break;
    }
    case "string_reference":
      out.anyOf = [{ type: "integer", minimum: 0 }, { type: "string" }, { type: "null" }];
      break;
    case "localized_string": {
      const langs = {};
      for (const l of node.languages || []) langs[l] = { type: ["string", "null"] };
      // null: absent (a team with its default name, a missing metadata string).
      out.anyOf = [{ type: "string" }, { type: "object", properties: langs, additionalProperties: false }, { type: "null" }];
      break;
    }
    default:
      // A type this version of the extension doesn't know: accept anything rather than flag valid files.
      break;
  }
  if (text) {
    out.description = text;
    out.markdownDescription = text;
  }
  return out;
}

/** The full JSON Schema for a settings file. */
function settingsSchema(rvtSchema) {
  const schema = convert(rvtSchema);
  schema.type = "object";
  schema.$schema = "http://json-schema.org/draft-07/schema#";
  schema.title = "Reach gametype settings (ReachVariantTool)";
  const top = rvtSchema.import_semantics ? ` ${rvtSchema.import_semantics}` : "";
  schema.description = (schema.description || "") + top;
  // Exports carry these informational keys; they aren't settings.
  for (const key of ["format", "format_version", "rvt_version", "variant_type"]) {
    if (!schema.properties[key]) schema.properties[key] = {};
  }
  // Settings files are "JSON with Comments": the tools strip comments and trailing commas.
  schema.allowComments = true;
  schema.allowTrailingCommas = true;
  return schema;
}

module.exports = { convert, settingsSchema };
