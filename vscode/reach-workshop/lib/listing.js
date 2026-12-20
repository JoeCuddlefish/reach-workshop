// Sorting and matching for the Gametypes and Maps lists (no VS Code API, so unit tests can load it).
"use strict";

const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });

/** A to Z by in-game title, then file name. */
function byTitle(a, b) {
  return collator.compare(a.title || a.file_name, b.title || b.file_name) || collator.compare(a.file_name, b.file_name);
}

/** Newest first (Recents). */
function byNewest(a, b) {
  return (b.modified || "").localeCompare(a.modified || "") || byTitle(a, b);
}

/** Whether a listed file matches search text (title, file name or description, ignoring case). */
function matches(info, text) {
  const t = String(text || "").trim().toLowerCase();
  if (!t) return true;
  return [info.title, info.file_name, info.description].some((s) => s && String(s).toLowerCase().includes(t));
}

/** The files to show for a location: filtered, then sorted. */
function visibleFiles(files, locationId, filter) {
  const out = files.filter((f) => matches(f, filter));
  return out.sort(locationId === "recents" ? byNewest : byTitle);
}

module.exports = { collator, byTitle, byNewest, matches, visibleFiles };
