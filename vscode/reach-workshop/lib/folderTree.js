// Puts projects and scripts in the folders they're in, for the Projects view (no VS Code API, so unit tests can load it).
"use strict";
const path = require("path");
const { collator } = require("./listing");

const key = (p) => path.resolve(p).toLowerCase();

/** Whether `file` is `folder` or somewhere in it. */
function within(file, folder) {
  const rel = path.relative(key(folder), key(file));
  return rel === "" || (rel !== ".." && !rel.startsWith(".." + path.sep) && !path.isAbsolute(rel));
}

/** Workspace folders ({name, path}) without the ones inside another: those show once, in the outer one. */
function topRoots(roots) {
  return roots.filter((r, i) => !roots.some((o, j) => j !== i && within(r.path, o.path) && (key(r.path) !== key(o.path) || j < i)));
}

const makeNode = (name, dir) => ({ name, path: dir, projects: [], scripts: [], folders: [], count: 0, hidden: false, root: false });

/**
 * The tree to show: {roots, hidden, outside}. Each folder is {name, path, projects, scripts, folders, count, hidden, root};
 * count includes everything below it. A project goes where its script is, because its gametype is usually in MCC's folder.
 * Folders with nothing to show are left out. With a filter, hidden folders are searched too, and stay in their place.
 *
 * found: [{file, project, error}]; scripts: [path]; hidden: [folder path]
 */
function buildTree({ roots, found, scripts, hidden = [], filter = "" }) {
  const tops = topRoots(roots).map((r) => Object.assign(makeNode(r.name, r.path), { root: true }));
  const nodes = new Map(tops.map((n) => [key(n.path), n]));
  const outside = [];
  const words = filter.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const hiddenKeys = new Set(hidden.map(key));
  const rootOf = (file) => tops.find((t) => within(file, t.path));

  const nodeFor = (dir, root) => {
    const k = key(dir);
    if (nodes.has(k)) return nodes.get(k);
    const node = makeNode(path.basename(dir), dir);
    node.hidden = hiddenKeys.has(k);
    nodes.set(k, node);
    nodeFor(path.dirname(dir), root).folders.push(node);
    return node;
  };
  const shows = (root, file, ...more) => {
    if (!words.length) return true;
    const text = [root ? path.relative(root.path, file) : file, ...more].join(" ").toLowerCase();
    return words.every((w) => text.includes(w));
  };

  for (const entry of found) {
    const p = entry.project;
    const at = p && p.script && rootOf(p.script) ? p.script : entry.file;
    const root = rootOf(at);
    const names = p ? [p.name, ...[p.script, p.variant, p.output].filter(Boolean).map((f) => path.basename(f))] : [];
    if (!shows(root, at, ...names)) continue;
    if (root) nodeFor(path.dirname(at), root).projects.push(entry);
    else outside.push(entry);
  }
  for (const file of scripts) {
    const root = rootOf(file);
    if (root && shows(root, file)) nodeFor(path.dirname(file), root).scripts.push(file);
  }

  const hiddenNodes = [];
  const finish = (node) => {
    for (const f of node.folders) finish(f);
    if (!words.length) {
      hiddenNodes.push(...node.folders.filter((f) => f.hidden && f.count));
      node.folders = node.folders.filter((f) => !f.hidden);
    }
    node.folders = node.folders.filter((f) => f.count).sort((a, b) => collator.compare(a.name, b.name));
    node.count = node.projects.length + node.scripts.length + node.folders.reduce((n, f) => n + f.count, 0);
  };
  tops.forEach(finish);
  hiddenNodes.sort((a, b) => collator.compare(a.name, b.name));
  return { roots: tops.filter((t) => t.count), hidden: hiddenNodes, outside };
}

module.exports = { buildTree, topRoots, within, key };
