// Autocomplete, hover help, argument hints and Go to Definition for Megalo scripts. What things mean is worked out in megaloLanguage.js.
"use strict";
const vscode = require("vscode");
const megalo = require("./megaloLanguage");

const LANGUAGES = ["megalo", "rvt"];
const UNFUNKABLE = "unfunkable.reachvarianttool";

// The last few scripts, read once per edit.
const read = new Map();
function scriptOf(doc) {
  const key = doc.uri.toString();
  const had = read.get(key);
  if (had && had.version === doc.version) return had.script;
  const script = megalo.analyze(doc.getText());
  read.delete(key);
  read.set(key, { version: doc.version, script });
  if (read.size > 8) read.delete(read.keys().next().value);
  return script;
}

/** Text to show as it is. (MarkdownString.appendText makes every space non-breaking, so long lines get cut off.) */
const plain = (text) => text.replace(/[\\`*_{}[\]()#+\-!~<>|&]/g, "\\$&");

const KIND = {
  function: vscode.CompletionItemKind.Function,
  property: vscode.CompletionItemKind.Property,
  nested: vscode.CompletionItemKind.Field,
  alias: vscode.CompletionItemKind.Variable,
  enum: vscode.CompletionItemKind.Enum,
  value: vscode.CompletionItemKind.EnumMember,
  namespace: vscode.CompletionItemKind.Module,
  keyword: vscode.CompletionItemKind.Keyword,
};

/** For a script someone set to Unfunkable's language themselves: where its extension already suggests the built-in names, so ours would show twice. Its own rules, as of 0.5.0. */
function coveredElsewhere(doc, line, after) {
  if (doc.languageId !== "rvt" || !vscode.extensions.getExtension(UNFUNKABLE)) return false;
  if (after === null) return true;
  return /(game|global|object|biped|obj|player|team|timer)\.$/.test(line) || /(object|player|team|timer)\[[0-9]\]./.test(line);
}

function functionSnippet(e) {
  if (!e.p.length) return `${e.n}()`;
  return `${e.n}($0)`;
}

function entryText(e) {
  const md = new vscode.MarkdownString();
  if (e.d) md.appendMarkdown(plain(e.d));
  return md;
}

const completion = {
  provideCompletionItems(doc, position) {
    const script = scriptOf(doc);
    const offset = doc.offsetAt(position);
    const found = megalo.suggest(script, offset);
    if (!found) return undefined;
    const line = doc.lineAt(position.line).text.slice(0, doc.positionAt(found.start).character);
    const covered = coveredElsewhere(doc, line, found.after);
    const range = new vscode.Range(doc.positionAt(found.start), position);
    return found.items
      .filter((i) => !covered || i.symbol || i.first)
      .map((i) => {
        const item = new vscode.CompletionItem(i.name, KIND[i.kind]);
        const e = i.entry;
        item.range = range;
        item.detail = e ? megalo.signature(e) : i.symbol ? describeSymbol(script, i.symbol) : i.type || undefined;
        if (e) item.documentation = entryText(e);
        else if (i.symbol && i.symbol.note) item.documentation = i.symbol.note;
        else if (i.value && i.value.d) item.documentation = i.value.d;
        if (i.snippet) item.insertText = new vscode.SnippetString(i.snippet);
        else if (e && e.p) {
          item.insertText = new vscode.SnippetString(functionSnippet(e));
          if (e.p.length) item.command = { command: "editor.action.triggerParameterHints", title: "Arguments" };
        } else if (e && e.i) item.insertText = new vscode.SnippetString(`${e.n}[\${1:0}]`);
        // Words the argument takes, then the script's own names, then everything built in.
        item.sortText = `${i.first ? 0 : i.symbol ? 1 : i.kind === "nested" ? 3 : 2}${i.name}`;
        return item;
      });
  },
};

function describeSymbol(script, sym) {
  if (sym.kind === "function") return `function ${sym.name}()`;
  if (sym.kind === "enum") return `enum ${sym.name}`;
  if (sym.kind === "value") return sym.name;
  const info = megalo.aliasInfo(script, sym);
  return `${sym.name} = ${sym.value || "?"}${info.type && info.type !== sym.value ? ` (${info.type.replace(/^(ns|enum):/, "")})` : ""}`;
}

const hover = {
  provideHover(doc, position) {
    const script = scriptOf(doc);
    const d = megalo.describe(script, doc.offsetAt(position));
    if (!d) return undefined;
    const md = new vscode.MarkdownString();
    const code = (text) => md.appendCodeblock(text, "megalo");
    const e = d.entries && d.entries[d.entries.length - 1];
    if (d.value) {
      code(d.value.name);
      md.appendMarkdown(plain([d.value.d, d.value.of ? `(${d.value.of})` : ""].filter(Boolean).join(" ")));
    } else if (d.symbol) {
      code(d.symbol.kind === "alias" ? `alias ${describeSymbol(script, d.symbol)}` : describeSymbol(script, d.symbol));
      if (d.symbol.kind === "enum") md.appendMarkdown(plain(d.symbol.values.map((v) => v.name).join(", ")));
      if (d.symbol.note) md.appendMarkdown(plain(d.symbol.note));
    } else if (e) {
      code(d.entries.map(megalo.signature).join("\n"));
      if (d.note) md.appendMarkdown("**This script:** ").appendMarkdown(plain(d.note)).appendMarkdown("\n\n");
      md.appendMarkdown(plain(e.d || ""));
      const args = (e.p || []).filter((p) => p.d || p.v);
      if (args.length) {
        md.appendMarkdown("\n\n");
        for (const p of args) {
          md.appendMarkdown(`- \`${p.n}\`: `).appendMarkdown(plain(p.d || "One of these:")).appendMarkdown("\n");
          for (const [word, what] of Object.entries(p.v || {})) {
            md.appendMarkdown(`  - \`${word}\``);
            if (what) md.appendMarkdown(": ").appendMarkdown(plain(what));
            md.appendMarkdown("\n");
          }
        }
      }
      if (e.x) code(e.x);
      if (e.a) md.appendMarkdown("\n\nAlso written ").appendMarkdown(`\`${e.a}\`.`);
      if (e.u) md.appendMarkdown(`\n\n[Documentation](${e.u})`);
    } else if (d.nested) {
      code(`${d.path} : ${d.nested}`);
      if (d.note) md.appendMarkdown("**This script:** ").appendMarkdown(plain(d.note)).appendMarkdown("\n\n");
      md.appendMarkdown(plain(`A ${d.nested} variable that every ${d.owner} has its own copy of.`));
    } else return undefined;
    return new vscode.Hover(md, new vscode.Range(doc.positionAt(d.start), doc.positionAt(d.end)));
  },
};

const signatures = {
  provideSignatureHelp(doc, position) {
    const script = scriptOf(doc);
    const offset = doc.offsetAt(position);
    if (script.darkAt(offset) === "comment") return undefined;
    const call = megalo.callAt(script, offset);
    if (!call || !call.entries.some((e) => e.p.length)) return undefined;
    const help = new vscode.SignatureHelp();
    help.signatures = call.entries.map((e) => {
      const s = new vscode.SignatureInformation(megalo.signature(e), e.d);
      s.parameters = e.p.map((p) => {
        const words = p.v ? Object.keys(p.v).join(", ") : "";
        return new vscode.ParameterInformation(megalo.argLabel(p), [p.d, words].filter(Boolean).join("\n\n"));
      });
      s.activeParameter = Math.min(call.index, Math.max(0, e.p.length - 1));
      return s;
    });
    // The overload with room for this many arguments.
    const fits = call.entries.findIndex((e) => e.p.length > call.index);
    help.activeSignature = fits < 0 ? call.entries.length - 1 : fits;
    help.activeParameter = help.signatures[help.activeSignature].activeParameter;
    return help;
  },
};

const definition = {
  provideDefinition(doc, position) {
    const d = megalo.describe(scriptOf(doc), doc.offsetAt(position));
    return d && d.symbol ? new vscode.Location(doc.uri, new vscode.Range(doc.positionAt(d.symbol.start), doc.positionAt(d.symbol.end))) : undefined;
  },
};

function register(context) {
  context.subscriptions.push(
    vscode.languages.registerCompletionItemProvider(LANGUAGES, completion, "."),
    vscode.languages.registerHoverProvider(LANGUAGES, hover),
    vscode.languages.registerSignatureHelpProvider(LANGUAGES, signatures, "(", ","),
    vscode.languages.registerDefinitionProvider(LANGUAGES, definition),
    vscode.workspace.onDidCloseTextDocument((doc) => read.delete(doc.uri.toString())),
  );
}

module.exports = { register };
