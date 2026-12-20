// Turns ReachVariantTool's compile and import reports into entries in the Problems panel.
"use strict";
const vscode = require("vscode");
const jsonPath = require("./jsonPath");

// RVT reports lines from 0 and columns from 1.
function rangeAt(doc, line, col) {
  const l = Math.max(0, Math.min(doc.lineCount - 1, line | 0));
  const text = doc.lineAt(l).text;
  const c = Math.max(0, Math.min(text.length, (col | 0) - 1));
  const word = doc.getWordRangeAtPosition(new vscode.Position(l, c), /[A-Za-z0-9_.[\]]+/);
  if (word) return word;
  const end = text.length > c ? c + 1 : c;
  return new vscode.Range(l, c, l, end);
}

/** Diagnostics for a compile report (`report.compile`) against the script document. */
function compileDiagnostics(doc, compile) {
  const out = [];
  if (!compile) return out;
  const add = (items, severity, label) => {
    for (const item of items || []) {
      const d = new vscode.Diagnostic(rangeAt(doc, item.line, item.col), item.message, severity);
      d.source = "Megalo";
      if (label) d.code = label;
      out.push(d);
    }
  };
  add(compile.fatal, vscode.DiagnosticSeverity.Error, "fatal");
  add(compile.errors, vscode.DiagnosticSeverity.Error);
  add(compile.warnings, vscode.DiagnosticSeverity.Warning);
  add(compile.notices, vscode.DiagnosticSeverity.Information);
  return out;
}

/** Diagnostics for settings import errors ("path: message" strings) against the settings document. */
function importDiagnostics(doc, messages, severity) {
  const text = doc.getText();
  return (messages || []).map((m) => {
    const { path, message } = jsonPath.splitMessage(String(m));
    const loc = path ? jsonPath.locate(text, path) : null;
    const range = loc ? new vscode.Range(doc.positionAt(loc.start), doc.positionAt(loc.end)) : new vscode.Range(0, 0, 0, 1);
    const d = new vscode.Diagnostic(range, path && !loc ? `${path}: ${message}` : message, severity);
    d.source = "Reach settings";
    return d;
  });
}

/** "1017/1024 actions · 93.7%" from a report's size section. */
function sizeSummary(size) {
  if (!size) return "";
  const parts = [];
  const counts = size.counts || {};
  if (counts.actions) parts.push(`${counts.actions} actions`);
  if (counts.conditions) parts.push(`${counts.conditions} conditions`);
  if (typeof size.percent_used === "number") parts.push(`${size.percent_used.toFixed(1)}% of file space`);
  return parts.join(" · ");
}

module.exports = { compileDiagnostics, importDiagnostics, sizeSummary, rangeAt };
