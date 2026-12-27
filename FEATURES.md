# Features

What Reach Workshop can do, in short. To start, see the [README](README.md); for how to use each part in VS Code, the
[extension's guide](vscode/reach-workshop/README.md); for every AI tool, [docs/tools.md](docs/tools.md).

Last updated: 2026-12-26 (it brings its own Python; the AI's map check knows each map's barrier, safe zone and kill zones; one file opens everything; tells you about new versions; new projects use .rvt; setup cleans up after an old copy; F5 works from the sidebar; New Project lists your gametypes; map pictures, checks, new maps and Halo Map Studio in VS Code; titles edited on the map's page; AI can read Bungie's scripts; setup can connect Claude Code).

**Always:** offline play with Easy Anti-Cheat off. Only files are changed, never the game's memory. Every file is backed up before it's replaced
or renamed. MCC's own files are never changed.

## Gametypes

| | VS Code | AI |
|---|---|---|
| Make one from default settings or any other gametype | ✓ | ✓ |
| Change any setting ReachVariantTool can edit, plus the script's options, traits, stats, widgets, labels and strings | ✓ a form with search, or the settings file | ✓ |
| Write scripts with suggestions, hover help, Go to Definition, and errors on the exact word (also with Unfunkable's extension installed) | ✓ | ✓ errors with line, column and a hint |
| Give a gametype what a script needs (options, traits, stats, widgets, labels) | ✓ when linking | ✓ |
| Build, and hot reload into a running game | ✓ | ✓ |
| Restore an earlier build with the script and settings that made it | ✓ | ✓ |
| Make a one-time Forge copy | ✓ | ✓ |
| Get the script out of a gametype | ✓ | ✓ |
| Compare two gametypes; copy settings between them | | ✓ |
| Look up how Bungie's own scripts do something, if you have the Editing Kit | | ✓ |
| Show you as the author in MCC, not 343 Industries | ✓ by itself for new ones, **Set to me** for others | ✓ |

- **Projects** link a script, its settings and the gametype they build. They're listed in their real folders, which you can search and hide.
- Settings files are JSON that can have comments. Exports always have the same order, so a diff shows only what changed.
- A script limit that's nearly full shows in the status bar and the Overview.

## Maps

| | VS Code | AI |
|---|---|---|
| See a map's objects, names, labels, budget and base map | ✓ | ✓ |
| A picture without starting the game | ✓ | ✓ |
| Check a map with a gametype: labels and spawn points | ✓ | ✓ |
| Find what's outside a map's invisible barrier or safe zone, and spawn points in its kill zones | | ✓ |
| Make an empty map on a base map | ✓ | ✓, or a copy of a map |
| Add, change and remove objects | in Halo Map Studio, one click away | ✓ position, rotation, label, spawn sequence, team, color, physics, zone, respawn time, spare clips, teleporters |

- Nothing is tied to one gametype: you say what the map needs, or the AI reads it in the script.
- Object names, pictures, ground height and 3D editing need Sopitive's Halo Map Studio. An empty map can't be opened in it until something is on it.

## Files and playlists

- Every map and gametype in the workspace, Saved, Recents and Built-in, by in-game title, with search and filters.
- Change titles and descriptions safely (a map's on its page, a gametype's in Edit Settings), and repair files that older String Editor versions damaged.
- **Alphabetize** renames files to match their titles, shows every rename first, and can be undone. Projects and playlists follow the new names.
  MCC's own maps and gametypes stay first, then yours in Built-in (`zz` in front of the file name; titles stay the same), then Saved.
- **Playlists:** see and change what the Custom Games Browser plays, keep your own, and only be offered maps the gametype allows. MCC saves its own
  copy over the file while it's open, so changes wait until it closes. Entries lost to a rename can be fixed. Names keep to MCC's 15 characters.
- **Backups:** everything that was replaced, newest first, with Restore.

## Setup

- `setup.cmd` checks what's there, then gets what's missing after asking once: Python (its own, so nobody has to install it), ReachVariantTool, Halo Map Studio, the script reference and
  the VS Code extension. It can also connect Claude Code in every folder. `--check` changes nothing.
- VS Code tells you once when a new version is out, with an **Update** button. Setup updates everything, keeps your own files, and puts everything back if it can't finish. Downloads are checked against a known SHA-256.
- It makes a **Reach Workshop** file that opens it in VS Code and remembers every folder you add. The guide has a step to save your workspace, too.
- An old copy in another folder: it switches VS Code and the AI apps to the new one, brings its backups over, and never deletes the folder.
- MCC is found in any Steam library, or in the Xbox app's folder on any drive.
- [AGENTS.md](AGENTS.md) tells an AI where to start: it test compiles first, shows one plan, and carries it out after one yes.

## The ReachVariantTool build it uses

[v2.3.4-hotreload.2](https://github.com/JoeCuddlefish/ReachVariantEditor/releases/tag/v2.3.4-hotreload.2), an unofficial build based on David J.
Cobb's v2.3.4. It adds:

- **Hot Reload in MCC** (F5) in the File menu, and **Compile + Hot Reload** in the script editor.
- **Export** and **Import Settings** as JSON in the File menu.
- A command line without windows (`ReachVariantTool.exe --help`).
- A fix for some fields changing on a plain re-save
  ([reported upstream](https://github.com/DavidJCobb/ReachVariantEditor/issues/34)).

## Not done yet

- Firefight gametypes: settings can't be exported or imported as JSON.
- Official Megalo source (Bungie's `.txt` format) can be read, but not compiled. For that, see [MegaloEvolved](https://github.com/craftycodie/MegaloEvolved).
- The Xbox app's version of MCC hasn't been tested, and the extension isn't in the VS Code Marketplace.
- Uploading to File Share happens in the game, online, with Easy Anti-Cheat on.
