# Features

Everything the Reach tools do, grouped by tool. For how to start, see the [README](README.md).

Last updated: 2026-12-20 (playlist changes wait for MCC to close, version in the sidebar).

| Tool | Where to get it |
|---|---|
| AI tools (MCP server) and Reach Workshop (VS Code extension) | This repository. Beta. |
| ReachVariantTool build with hot reload | [v2.3.4-hotreload.2](https://github.com/JoeCuddlefish/ReachVariantEditor/releases/tag/v2.3.4-hotreload.2) (setup downloads it) |
| MCC Map & Gametype String Editor | [v1.1.0](https://github.com/JoeCuddlefish/MCC-Map-Gametype-String-Editor/releases/tag/v1.1.0) (separate app, not needed here) |

Ground rules for all of them: hot reload is for **offline play with Easy Anti-Cheat off**, nothing reads or writes game
memory, every file the tools change or rename is backed up first and can be restored, and stock MCC files are never changed.

---

## ReachVariantTool fork build (unofficial, based on David J. Cobb's v2.3.4)

**Hot reload**
- File → **Hot Reload in MCC** (F5) writes the open gametype, unsaved changes included, to MCC's hot reload folder
  (`AppData\LocalLow\MCC\Temporary\HaloReach\HotReload\.mglo`), like UGE.
- Script Editor: **Compile + Hot Reload** button compiles and writes it in one click. A failed compile writes nothing.
- You then load it in-game: pause → **Hot Reload** → OK (RVT doesn't do that step). The custom game must use that gametype.
  RVT's messages say "written to MCC's hot reload folder" / "Ready to hot reload!" so nobody thinks it reloads the game.
- Refuses while MCC is running with Easy Anti-Cheat.

**Settings as JSON**
- File → **Export Settings to JSON…** / **Import Settings from JSON…**: every setting (general, respawn, traits, loadouts,
  teams, title, description and more) in one readable file.
- A file can hold only the settings you want to change. Bad values are listed and nothing changes.
- Files you import may contain `//` and `/* */` comments and trailing commas; JSON errors give the line and column.

**Command line** (`ReachVariantTool.exe --help`)
- `--headless <gametype>` with `--import-json`, `--recompile <script>`, `--export-json`, `--decompile`, `--dst` (a `.mglo`
  path writes a bare hot reload file), `--no-save`, `--hot-reload`, `--inline-ifs on|off`, `--report <json>` (compiler
  errors by line and column, file space used, files written).
- `--describe-json`: a description of every settings key (types, ranges, names).

**Bug fix**
- 64-bit values with the top bit set were written wrongly, so some fields changed on a plain re-save. Reported upstream as
  [DavidJCobb/ReachVariantEditor#34](https://github.com/DavidJCobb/ReachVariantEditor/issues/34).

---

## Reach Workshop (VS Code extension)

One place to see, edit, build and hot reload gametypes and maps, by hand or with AI. Uses the AI tools below.

**Reach sidebar**
- **Projects**: each project's Script, Settings and **Gametype (.bin)** (or **Starts from (.bin)** and **Builds to
  (.bin)** when builds go to a different file), with the file's folder (Built-in, Saved…); Build and Build + Hot
  Reload buttons. Settings opens Edit Settings.
- **Folders in Projects**: projects and Megalo scripts are listed in their real folders, by where the script is. Projects have a blue
  icon; scripts without a project have a Link button. Folders start closed unless a project is right inside; what you open is remembered.
- **Hide Folder** (right-click): moves a folder to **Hidden folders** at the bottom of the list. Nothing on disk changes.
- **Search in Projects**: narrows the list by name or folder as you type, hidden folders included. Enter keeps it, Escape undoes it.
- **Add Folder to Workspace** (folder button in Projects): shows the scripts and projects in a folder you pick.
- **Remove Folder from Workspace** (right-click a top folder): takes it out of the VS Code window. No files are deleted.
- **Gametypes (.bin)** and **Maps (.mvar)**, in four groups with file counts:
  - This Workspace (by folder; build/source folders left out, `reachWorkshop.excludeFolders`)
  - Saved (My Files): MCC Local Files, the only place File Share uploads from
  - Recents: MCC's temporary copies from other players' games, newest first with dates
  - Built-in: MCC's install folder (stock files protected)
- Files show their in-game titles, A to Z. Damaged files get a warning and a Repair action.
- **Search** button: one box over every map and gametype (title, file name or description); opens its Overview. Its top
  row picks which folders to search (remembered); Recents are left out until you check them.
- **Filter** button: type text and/or uncheck folders (This Workspace, Saved, Recents, Built-in) to hide them. The text
  lasts until cleared; hidden folders are remembered.
- **Backups** (bottom of the sidebar): every replaced or renamed file, with Restore.
- **Restore an Earlier Build…** (right-click a project): puts back a build's gametype with the script and settings that made it. Each
  build has a button to compare its script with the current one. **Undo changes since the last build** brings back only the script and
  settings. Both can be undone. Builds from before 0.3.4 only have the gametype.
- **Get Started** (the Projects view's … menu, or VS Code's Welcome page): a five-step guide. It opens with VS Code until the open
  folders have a project, and checks off steps as you do them. Gametypes and Maps start closed.
- **Playlists**: MCC's Custom Games Browser playlist (**In MCC now**: each entry's gametype and maps, read from
  `PlaylistVariants.json` in Local Files, files MCC can't find flagged) and **My Playlists** (`*.reach-playlist.json`
  files in the workspace). + makes one (empty, or **Save as My Playlist…** from MCC's current one); click one to edit it;
  **Make Current in MCC** writes it to MCC's file (old one backed up). Click **In MCC now**
  (or its pencil) to edit MCC's playlist itself: changes wait for **Save to MCC**, and files Reach Workshop renamed
  open already pointing at their new names.
  - Playlist editor: entries in order (rename, move, remove), each a gametype and its maps from Built-in and Saved, with a
    count per map (×2 comes up twice as often, shown as a share). The gametype and map pickers search as you type (title,
    file name, base map, folder; ↑ ↓ Enter). Each map shows the map it's built on, and the map picker only offers maps
    the entry's gametype allows (its map permissions, e.g. Invasion: Boneyard), with a way to show the rest; a map the
    gametype doesn't allow is flagged. Saves as you go; problems (missing file, no maps)
    shown on the entry, and Make Current waits until there are none.
  - MCC saves its own copy of the playlist over the file while it's open. So with MCC open, a change (also from AI chats, renames and
    restored backups) shows as **Waiting for MCC to close**, with a Cancel button, and goes in by itself once MCC has closed, even if
    VS Code or the chat is closed by then.
  - MCC names files in its playlist by an ID made from the file name, so a renamed file drops out. Renames by Reach
    Workshop (Alphabetize, rename, their Undo) now update MCC's playlist and your playlists. Files lost to earlier
    renames show what they were renamed to, and **Fix Renamed Files** points the playlist at them.

**Overview panel** for any gametype: title, description, authors, file space used, script limits against their maximums,
options, traits, stats, Forge labels, linked projects. Buttons: Hot Reload, Edit Settings | View Script, Copy to Saved |
Show in Explorer, Refresh (title, description and export are in Edit Settings). Maps: title, description, damage check,
Change Title, and **Contents** (read by Sopitive's decoder, below):
- Base map, objects placed (of 651), budget spent of the maximum.
- Forge labels with how many objects have each (labels defined but on no object listed too), and for each project
  gametype in the workspace, the Forge labels its script uses that no object on the map has.
- Object types with counts (Spawn Point, Teleporter (Sender), Weapon, Kill Zone…).
- Every object: label, type, name, team, spawn sequence, respawn time, physics, placed at start, position, and
  teleporter channel, spare clips, boundary shape, symmetry or attachment. A filter box; clicking a label or type
  shows only those.
- Object names ("Block 2x2 Flat", "Warthog Rocket"): the game's internal names, tidied, with the exact one in the
  tooltip. They're read from the game's map files by Sopitive's Halo Map Studio (`hms-app --dump-palette`, no window,
  no game memory), found in a `Halo Map Studio` folder in or next to the tools folder, or through the setting `reachWorkshop.haloMapStudio`. Nothing is
  bundled. Without it, objects show their palette item number.
- Double-clicking an `.mvar` in VS Code's Explorer opens its Overview (a `.bin` too, with Open With… → Reach Overview).
- The decoder is `hms-mvar.js` from Sopitive's Halo Map Studio v1.8.0, unchanged, in `lib/vendor/hms-mvar` with its
  license (PolyForm Noncommercial 1.0.0): Reach Workshop can only be shared noncommercially while it's included.

**Megalo scripts**
- Syntax highlighting for `.megalo`; `.rvt` files and `.lua` files that contain Megalo open as Megalo.
- Suggestions: built-in names by the type before the dot, your own aliases (by type and scope), functions and enums, the values an
  argument takes, and whole blocks. Only conditions between `if` and `then`.
- Hover help (what it does, arguments, example, documentation link; for an alias, what it stands for and the comment next to it),
  argument hints, and Go to Definition (F12). The data is made from rvt-ai-docs by `scripts/generate-api.py`.
- Works with Unfunkable's Reach Variant Tool extension (`rvt` language): where it suggests built-in names, ours don't show twice.
  It isn't needed, so setup doesn't install it.
- Compile check on save: errors and warnings in Problems, on the exact word.

**Projects**
- **New Project from Gametype**: a folder with the gametype's script decompiled, its settings file, and a base copy.
- **Link Script to a Gametype** (🔗 on the script in Projects, its right-click menu, or the editor's right-click menu):
  - Pick an existing gametype (or **Browse…**) and it's linked: builds save over it, backed up every time. No more questions.
  - **New gametype…** asks where it goes (Built-in, Saved, next to the script, or a custom location), what it starts from
    (default settings, or any gametype), and its title. The file name matches the title. It's only created after the last
    question, so cancelling leaves nothing behind.
  - Picking one of MCC's own gametypes makes a new one from it.
  - The list: best name matches (shared words, initials such as `TK_main` → "Team King", same folder), the ones not
    linked to another script first; linked ones say "Already linked to X.lua". Then your other gametypes, then stock ones.
    Recents are left out.
  - Keeps the gametype's settings in a `.reach-settings.json` file next to the script, applied on every build (no
    question: Edit Settings and the AI tools work on that file).
  - Before linking, checks the script compiles into the gametype. A script can only use the options, traits, stats,
    HUD widgets and Forge labels its gametype defines, so if it doesn't fit you get the errors and Pick Another / Link Anyway.
- **Offers to link** a script that sits next to a gametype with the same file name, when you add its folder or open VS Code.
  Asked once per script.
- **Link Script to a New Gametype**: the same, straight to making a new one (Built-in or Saved, start from, title).
- Making a new gametype, the "start from" list begins with **Default settings** (a copy of MCC's stock Slayer: the game's
  default settings, every map, empty description; change it with `reachWorkshop.defaultGametype`), then Browse, then
  every gametype. Slayer's own options and labels are left out, and the new gametype gets whatever the script uses:
  copied from the best-matching gametype the script fits (exact names), else blank numbered placeholders.
- **Build** (Ctrl+Shift+B) and **Build + Hot Reload** (F5 in a linked script).
- **Sound cues** (`reachWorkshop.sounds`, on by default), low and quiet: one soft tone when a build finishes, two soft
  taps when a gametype is sent to MCC's hot reload folder, and a lower tone when a build fails.
- **Make Forge Copy…** (gametype right-click, Overview): a one-time copy with the same script and settings as a Forge
  gametype (MCC's own Forge Settings, "Forge / None" category), named "<title> Editing", saved next to it (Recents: in
  Built-in). It's a separate gametype from then on, to change for Forge: builds of the original don't touch it. To test
  in Forge, hot reload the Forge copy.

**Settings files** (`*.reach-settings.json`): autocomplete, hover help and checking from RVT's own settings description;
RVT's import errors shown on the exact key. They're "JSON with Comments": `//` and `/* */` comments and trailing commas
are allowed (the tools strip them before RVT reads the settings). Exports are pretty-printed, one setting per line, keys
always in the same order, so diffs show only what changed.

**Edit Settings** (a form for every setting, inside VS Code; on gametypes, projects, settings files, the Overview, and
the settings file's editor title bar):
- **Created by** and **Modified by** (first page) show who and when without opening them; **Set to me** puts your Xbox ID
  and gamertag in either, so MCC doesn't say
  343 Industries. Read from your Local Files folder and the files you saved in MCC.
- Built from RVT's own settings description, so it covers everything RVT can edit: title and description, General,
  Respawn, Social, Map and Game (base traits, powerups), Teams (colors, per-language names), Loadouts, Title Update,
  Forge, Option Visibility, file headers, and the script's options, player traits, stats, HUD widgets, Forge labels,
  strings, required object types, metadata strings, map permissions and player rating.
- Dropdowns for named values, number ranges checked as you type, color pickers, per-language text.
- RVT's names instead of numbers: gametype category and icon, loadout names, HUD widget positions, map permissions
  (checkboxes by map), and **Option Visibility** as a table of every built-in lobby option (grouped like RVT's) and
  scripted option, with Disabled and Hidden columns.
- Title first, then description, in every section.
- Names and descriptions show their text; renaming one renames the string (with a note when several settings share it).
- Scripted options: add, remove and rename values; pick the default and current value by name; switch list/range.
- Add and remove scripted options, trait sets, stats, widgets, labels and strings, up to RVT's limits.
- Search across every section, with where each match lives.
- A settings file is edited in place, keeping comments and layout, and **saved automatically** as you go (the header
  says so, with the time of the last save). **Build** puts the settings and the script into the gametype (a linked
  script is saved first); **Build + Hot Reload** also sends it to MCC. **Export (for RVT)…** writes a JSON file
  ReachVariantTool can import. Settings the file leaves out
  show the project gametype's values with dimmed names; changing one adds it (a scripted list is added whole, so the
  build doesn't drop its other items).
- A gametype on its own: changes collect until **Save to Gametype**, which backs it up first. MCC's own gametypes are
  read-only. A gametype a project builds opens the project's settings file instead (a build would put back what the
  file says).
- **Build Options** page (Project group) for a project: Inline if-blocks (Default / On / Off, saved in the project
  file), and the project's script, settings, gametype and project files.
- The gametype icon shows its picture (RVT's icons), with a grid of every icon to pick from.
- Changes made elsewhere while the form is open (the AI tools, the text editor, RVT) show up in it. A gametype with
  unsaved changes in the form gets a warning instead of being reloaded.
- The AI tools edit the same settings: `rvt_get_settings` / `rvt_set_settings` (any setting, with a backup),
  `rvt_copy_settings`, `rvt_settings_schema` (the description the form is built from) and `rvt_fit_script`.

**Alphabetize** (MCC lists files by file name)
- Renames files to match their titles. Checkboxes: Saved gametypes, Saved maps, Built-in gametypes, Built-in maps (all by default).
- Stock files and Recents are never renamed. Shows every rename first. One backup per run, with Undo.
- Duplicate titles: the file already named after it (or the oldest) keeps the plain name; others get their saved date,
  e.g. `My Gametype 2026-12-19 1154.bin`. Running it again changes nothing.
- Linked projects (and open Overview panels) follow the new names.
- **Automatic mode** (turn on with the preview's "Rename and Turn On Auto" button or `reachWorkshop.autoAlphabetize`): when VS Code
  opens, on refresh, and after build / copy / retitle into MCC. Asks once the first time.

**File actions**: Retitle (title and description), Repair, Copy to Saved (named after the title), Decompile, Export
Settings, Hot Reload a file, Show in Explorer.

**AI access**: VS Code's own chat gets the tools automatically; **Set Up AI Access** writes `.mcp.json` for Claude Code
and other agents.

---

## AI tools (MCP server, 33 tools)

Python standard library only; stdio JSON-RPC. Every tool that changes or renames a file backs it up first.

- Gametypes: `rvt_new_gametype`, `rvt_get_settings`, `rvt_set_settings`, `rvt_copy_settings`, `rvt_settings_schema`,
  `rvt_compile` (script + settings → gametype, check-only, hot reload), `rvt_decompile`, `rvt_variant_info`,
  `rvt_hot_reload`, `rvt_install_gametype`, `rvt_compare`, `rvt_make_forge_copy` (one-time; replaces a file
  only with `overwrite`)
- The AI guide has it write and test compile first, then show one plan (project folder, gametype in Built-in, what gets linked or replaced) and
  carry it out after one yes. For a linked script, it asks once per chat whether to build and hot reload, then keeps to that.
- `rvt_create_project`: makes a project folder (script, settings, `.reach.json` link) that the extension lists under
  Projects, or links a script you already have. Can add the folder to the VS Code window used last (`add_to_vscode`).
- Settings given as a file or text may contain `//` and `/* */` comments and trailing commas.
- Compile errors that fail a known way carry `hints`: missing widgets/traits/labels point at `rvt_fit_script`; over
  the action or condition limit suggests the other inline-ifs setting. They cost nothing until the error happens.
- `rvt_fit_script`: gives a gametype the options, traits, stats, HUD widgets and Forge labels a script uses (copied from
  a gametype the script fits, else blank placeholders; `clear` drops a stock gametype's own), with the script compiled in.
- `rvt_new_gametype` can create straight into Built-in or Saved (`location`); `rvt_compile` with `check_only` works on
  stock files (saves nothing).
- Files and titles: `mcc_list_files` (built_in, saved, recents, workspace or any folder; titles, damage, dates, a map's base map),
  `mcc_read_strings`, `mcc_set_strings`, `mcc_repair_file`, `mcc_rename_file`, `mcc_alphabetize` (several folders),
  `mcc_alphabetize_folder` (one folder)
- Playlists: `mcc_read_playlist` (entries resolved to files; lost ones say what they were renamed to),
  `mcc_set_playlist`, `mcc_fix_playlist`. Renames and their restores keep MCC's playlist pointing at the files.
- Author: new gametypes (new, Forge copy, first build) get the user as creator and editor, with the time; builds of their own
  gametypes update the editor and edit time; other people's are left alone. `mcc_author` gives the user's XUID (from their Local
  Files folder) and gamertag (from files they saved), for older files. Without it MCC shows "343 Industries".
- Backups: `mcc_list_backups`, `mcc_restore_backup`
- Forge maps, made or changed as files:
  - `map_new`: an empty map on a base map, or a copy of a map; straight into Built-in if wanted.
  - `map_edit`: add, change and remove objects: position, rotation, label, spawn sequence, team, color, physics, zone, respawn
    time, spare clips, teleporter channel and users. Leave the height out to put an object on the ground. All or nothing.
  - `map_items`, `map_info`: what can be placed on a base map, and what is on a map.
  - `map_check`: the map's labels against the ones a gametype defines, plus spawn points.
  - `map_picture`: a picture of the map before anyone loads it, and how many objects are outside the playable space.
  - Not tied to any gametype: the person asking says what the map needs, or the agent reads it in the script.
  - Reads maps with old String Editor damage. Names, ground height and pictures need Halo Map Studio.
- `docs/ai-notes.md`: steps and lessons for any AI making maps or gametypes.

---

## String Editor v1.1.0

- Saves titles and descriptions in place, so files are never damaged. (v1.0.0 could shift a file when the new text was a
  different length, and damaged files can stop showing up in MCC.)
- Offers to repair files damaged by older saves.
- Backs up every save, rename and repair to `%LOCALAPPDATA%\ReachStringEditor\Backups`.

---

## Setup and guides

- `setup.cmd`: checks what's on the PC, then downloads or installs what's missing after asking once. `--check` changes nothing.
  It also updates Reach Workshop to the newest release: backs up what it replaces, and puts everything back if it can't finish.
  Downloaded programs are checked against a known SHA-256.
- MCC is found in any Steam library, or in the Xbox app's folder on any drive.
- [AGENTS.md](AGENTS.md): where an AI starts. [rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs): the script reference it looks things up in.

---

## Not done yet / ideas

- Reach Workshop doesn't use the map tools yet: it shows a map's contents, but can't change them.
- Firefight gametypes: settings can't be exported or imported as JSON yet.
- Playlists: not yet known what the file's `Tag` field does, or what exactly makes MCC save its playlist.
- The Xbox app's version of MCC hasn't been tested.
- The extension isn't in the VS Code Marketplace yet.
- Not possible offline: uploading to File Share. That happens in-game, online, with Easy Anti-Cheat on.
