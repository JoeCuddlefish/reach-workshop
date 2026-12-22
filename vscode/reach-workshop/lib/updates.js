// Finds out when a newer Reach Workshop is on GitHub. It only reads the public list of releases, at most once a day.
"use strict";

const REPO = "JoeCuddlefish/reach-workshop";
const RELEASES = `https://api.github.com/repos/${REPO}/releases?per_page=20`;
const DAY = 24 * 60 * 60 * 1000;
const CHECKED = "reachWorkshop.updateChecked";
const TOLD = "reachWorkshop.updateTold";

/** [1, 2, 3] from "v1.2.3-beta.1" or "1.2.3"; null if there isn't one. */
function versionIn(text) {
  const m = /(\d+)\.(\d+)\.(\d+)/.exec(String(text || ""));
  return m && m.slice(1).map(Number);
}

/** Above 0 when a is newer than b. */
const compare = (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2];

/** The newest release, {version, name, url}, or null. Betas count: GitHub's own /latest address would leave them out. */
async function newest(get = fetch) {
  const r = await get(RELEASES, { headers: { Accept: "application/vnd.github+json", "User-Agent": "reach-workshop" }, signal: AbortSignal.timeout(10000) });
  if (!r.ok) throw new Error(`GitHub answered ${r.status}`);
  const found = (await r.json())
    .filter((x) => !x.draft && versionIn(x.tag_name))
    .map((x) => ({ version: versionIn(x.tag_name), name: versionIn(x.tag_name).join("."), url: `https://github.com/${REPO}/releases/tag/${encodeURIComponent(x.tag_name)}` }));
  return found.sort((a, b) => compare(b.version, a.version))[0] || null;
}

/** The newer release to tell someone about, or null: once per version. `state` is the extension's globalState. */
async function due(state, current, { get, now = Date.now() } = {}) {
  if (Math.abs(now - state.get(CHECKED, 0)) < DAY) return null;
  const found = await newest(get);
  await state.update(CHECKED, now);
  if (!found || compare(found.version, versionIn(current)) <= 0 || state.get(TOLD) === found.name) return null;
  await state.update(TOLD, found.name);
  return found;
}

module.exports = { due, newest, versionIn, compare, DAY };
