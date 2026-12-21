# Reach Workshop

One place to see, edit, compile and hot reload Halo: Reach gametypes and maps, by hand or with an AI agent. Everything runs through [ReachVariantTool](https://github.com/DavidJCobb/ReachVariantEditor)'s headless mode and the ReachVariantTool MCP server, the same tools an agent uses, so you and the agent always get the same results, backups and safety checks.

Hot reload is for **offline play with Easy Anti-Cheat off**. It only writes a file to MCC's hot reload folder (as Universal Gametype Editor does); nothing reads or changes the game's memory, and it refuses while MCC is running with Easy Anti-Cheat.

## What it does

- **Reach sidebar**
  - **Projects**: your gametype projects and Megalo scripts (`.megalo`, `.rvt`, and `.lua` files that contain Megalo), in the folders they're in on your PC. A project shows where its script is, because its gametype is usually in MCC's folder.
    - **Projects** have a blue icon, and Build and Build + Hot Reload buttons. Open one for its script, settings and gametype. Scripts that aren't in a project yet have a Link button.
    - Folders start closed unless a project is right inside them, so archives stay out of the way. What you open or close is remembered. Right-click a folder for **Hide Folder**: it moves to **Hidden folders** at the bottom, and nothing in it is changed.
    - The **search** button narrows the list by name or folder as you type, hidden folders included.
    - The **folder** button adds a folder to the window; **+** makes a new project. Right-click a top folder for **Remove Folder from Workspace**, which takes it out of the window without deleting anything.
  - **Gametypes (.bin)** and **Maps (.mvar)**, each in four groups, with a file count on each:
    - **This Workspace**: files in the folders open in VS Code, by folder. Folders named in `reachWorkshop.excludeFolders` (build output and the like) are left out.
    - **Saved (My Files)**: your MCC Local Files. Only these can be uploaded to File Share.
    - **Recents**: MCC's temporary copies of maps and gametypes from other players' games, newest first, with the date MCC saved each one.
    - **Built-in**: MCC's install folder. Stock files are protected.

    Each file shows its in-game title, sorted A to Z. Files damaged by an earlier title edit get a warning icon and a Repair action. The **search** button finds any map or gametype by title, file name or description, and opens its Overview; its top row picks which folders it searches (Recents are left out until you check them). The **filter** button narrows the lists themselves: type text, and uncheck folders to hide them (hidden folders are remembered).
  - **Backups** (collapsed at the bottom of the sidebar): every file the tools have replaced or renamed, newest first, with Restore. For a project, **Restore an Earlier Build…** on its right-click menu is quicker.
  - **Playlists**: MCC's Custom Games Browser playlist as MCC has it now (each entry's gametype and maps), and your own playlists (`*.reach-playlist.json`). Edit one in a small editor (entries, a gametype each, maps with counts; the pickers search as you type, and only offer maps the gametype allows) and **Make Current in MCC** to send it. Click **In MCC now** to edit MCC's playlist itself, then **Save to MCC**. If MCC is open, the playlist waits and goes in once MCC closes: MCC would save its own copy over it. Renames keep playlists pointing at the right files, and **Fix Renamed Files** repairs ones lost to earlier renames.
- **Alphabetize** (the sort button on Gametypes and Maps): MCC lists maps and gametypes by file name, so this renames files to match their titles.
  - Checkboxes choose the folders: Saved gametypes, Saved maps, Built-in gametypes and Built-in maps (all four by default). Stock MCC files and Recents are never renamed.
  - It shows every rename before doing it. Each run is one backup that Undo (or Backups) reverses, and linked projects are updated to the new names.
  - When several files share a title, the one already named after it (or the oldest) keeps the plain name and the others get the date they were saved: `My Gametype 2026-12-19 1154.bin`.
  - **Automatic renaming** (the preview's **Rename and Turn On Auto** button, or the `reachWorkshop.autoAlphabetize` setting): checks when VS Code opens, when you refresh, and after you build, copy or retitle into MCC. The first time the extension finds MCC files out of order, it asks.
- **Overview panel** for any gametype: title, description, authors, file space used, script limits (triggers, conditions, actions, strings, options and more against their maximums), scripted options, traits, stats and Forge labels, and buttons for everything you can do with it. Maps show their title, description and damage check, and their **contents**: base map, budget, Forge labels (and which labels your project gametypes need that the map lacks), object types, and every object with its name, label, team, spawn sequence, respawn time, physics and position, with a filter. Object names need Sopitive's [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) on this PC (setting `reachWorkshop.haloMapStudio`); without it, objects show a number. Double-clicking an `.mvar` in VS Code's Explorer opens it there too.
- **Megalo editing**
  - Syntax highlighting for `.megalo` files. `.rvt` files, and `.lua` files that contain Megalo, open as Megalo too.
  - **Suggestions** as you type: functions, variables and your own aliases, functions and enums, going by what's before the dot. Only conditions show up between `if` and `then`. Arguments suggest the values they take (object types, sounds, incidents, icons…).
  - **Hover** over anything for what it does, its arguments, and a link to the documentation. For an alias: what it stands for, and the comment next to it. **F12** goes to where it's made.
  - Works alongside Unfunkable's [Reach Variant Tool](https://marketplace.visualstudio.com/items?itemName=unfunkable.reachvarianttool) extension. When it's installed, detected scripts open in its `rvt` language, which has its own suggestions for built-in names; Reach Workshop then adds only what it leaves out, so nothing is listed twice. You don't need it.
  - Compile errors and warnings are underlined as you save, using RVT's own compiler, and listed in the Problems panel.
  - The status bar shows the actions, conditions and file space used.
- **Settings editing**: a project's settings file (`*.reach-settings.json`) gets autocomplete, hover help, allowed values and range checks for every setting RVT can edit. RVT's import errors are underlined on the exact key.
- **Edit Settings**: every setting as a form, with **Set to me** on Created by and Modified by (Title and Description) for older gametypes (MCC shows the author by Xbox ID; without yours it says 343 Industries; new gametypes and builds of your own set it by themselves), like RVT's own editor (right-click a gametype or project, the gearwheel on a settings file, or the Overview). Dropdowns, checked number ranges, color pickers, per-language names, RVT's names instead of numbers (category, icon, loadout names, maps, every lobby option on Option Visibility), search across all sections, and the script's options, trait sets, stats, widgets, Forge labels and strings by name, with add and remove. On a settings file it edits the file in place, comments and all, saving as you go, and shows the gametype's values for anything the file leaves out; Build or Build + Hot Reload from the form, Export (for RVT), and a Build Options page for inline if-blocks. The gametype icon shows its picture. On a gametype, changes wait for **Save to Gametype**, which backs it up first.
- **Build** (Ctrl+Shift+B in a script) applies the settings and compiles the script into the output gametype. **Build and Hot Reload** (F5) also sends it to MCC. Then, in game: pause menu → Hot Reload → OK. Each build is kept with the script and settings that made it: **Restore an Earlier Build…** (right-click a project) puts all three back together, can compare the script with yours first, and can be undone. A quiet, low sound plays when a build finishes, reaches MCC, or fails (`reachWorkshop.sounds` turns them off).
- **Make Forge Copy…** (right-click a gametype, or its Overview): a one-time copy with the same script and settings as a Forge gametype. From then on it's a separate gametype to change for Forge; builds of the original don't touch it. Hot reload the Forge copy while in a Forge game.
- **Titles and descriptions** for maps and gametypes, edited safely (the String Editor's features, with backups), plus **Repair** for files damaged by older String Editor versions.
- **AI access**
  - VS Code's own chat agent gets all of the tools automatically.
  - **Reach: Set Up AI Access for This Folder** writes a `.mcp.json`, so Claude Code and other agents can use them in that folder too.

## Projects

New here? A short guide opens with VS Code until you have a project. To see it again, run **Reach: Get Started** (or open it from the **…** menu of the Projects view).

**New Project from Gametype…** (on any gametype, or in the Projects view) creates a folder:

```
My Gametype/
  My Gametype.reach.json            the project
  My Gametype.megalo                the script, decompiled; edit it
  My Gametype.reach-settings.json   the settings; edit them, or delete any you don't want to manage here
  base/<original>.bin               a copy of the gametype that builds start from; never changed
  My Gametype.bin                   the build output
```

Already have a script? Click 🔗 next to it in **Projects** (or right-click it, or run **Reach: Link Script to a Gametype…**), then:

- **Pick a gametype you already have**, and you're done: builds save over it, and the old file is backed up every time. Its settings, title and description are kept; its script is replaced. **Browse…** takes any `.bin` on your PC. Below it are gametypes whose names match the script's (shared words, the title's initials such as `TK_main.lua` for "Team King", or one in the same folder), then your other ones. Linked ones say what they're linked to. Recents aren't listed.
- **Pick New gametype…**, and it asks where it goes, what it starts from, and its title. The file is named after the title. It can go in:
  - **Built-in**: shows up in-game without restarting MCC, best while testing.
  - **Saved (My Files)**: the only place File Share uploads from.
  - **Next to the script**, or a **custom location**: stays out of MCC's menus. Hot reload still works.
- **Pick one of MCC's own gametypes**, and it makes a new one from it, because those can't be changed.

The settings are kept in a `.reach-settings.json` file next to the script, which every build applies. It's "JSON with Comments": `//` and `/* */` comments and trailing commas are fine.

**Reach: Link Script to a New Gametype…** (also on the script's right-click menu) goes straight to making a new gametype. The new file is only created once you've answered everything. The "start from" list begins with **Default settings**: a copy of MCC's stock Slayer (the game's default settings, every map, empty description; pick another with the `reachWorkshop.defaultGametype` setting), then Browse, then every gametype. A new gametype also gets whatever the script uses (its scripted options, player traits, stats, HUD widgets and Forge labels): copied from the gametype the script best matches, or blank numbered ones to name in **Edit Settings**. Default settings leaves out Slayer's own options and labels.

Before linking, it checks that the script compiles into the gametype. A script can only use the options, player traits, stats, HUD widgets and Forge labels its gametype defines (in RVT, those live in the gametype, not the code), so an existing script needs the gametype it was written for; if it doesn't fit, you see the errors and can pick another gametype or link anyway.

If a script sits next to a gametype with the same file name, you're offered the link when you add the folder or open VS Code. You're asked once per script.

It writes `<script name>.reach.json` next to the script, so several scripts can share one folder.

The game only ever sees the files in MCC's folders. Your project folder can be anywhere. Builds go to `output`, and every file a build replaces is backed up first. Hot reload doesn't need the gametype installed: it sends the build straight to the game.

The project file is plain JSON:

```json
{
  "variant": "base/My Gametype.bin",
  "script": "my_gametype.lua",
  "settings": "My Gametype.reach-settings.json",
  "output": "My Gametype.bin",
  "inline_ifs": false
}
```

`inline_ifs` sets the compiler's "inline if-blocks" option, which changes the compiled output (and whether a large script fits). Leave it out to use the setting from ReachVariantTool's Options window.

## Setup

The extension needs the rest of [Reach Workshop](https://github.com/JoeCuddlefish/reach-workshop#set-it-up): download it, and run `setup.cmd` in its folder. The extension finds that folder automatically when it's open in VS Code, or one level above an open folder. Otherwise run **Reach: Locate ReachVariantTool AI Tools Folder…** and pick it. It also needs Python 3.10 or newer (the `reachWorkshop.python` setting, default `python`).

## Settings

| Setting | Default | |
|---|---|---|
| `reachWorkshop.toolsFolder` | (found automatically) | The folder you put Reach Workshop in. |
| `reachWorkshop.python` | `python` | Python 3 command for the tools server. |
| `reachWorkshop.checkOnSave` | `true` | Compile-check scripts when saved. Nothing is written to the gametype. |
| `reachWorkshop.detectMegaloInLua` | `true` | Open `.lua` files that contain Megalo as Megalo. |
| `reachWorkshop.inlineIfs` | `null` | Default "inline if-blocks" option for projects that don't set one. |
| `reachWorkshop.excludeFolders` | `build`, `CMakeFiles`, `node_modules`, `.git`, `.vs`, `dist`, `backups` | Folder names left out of **This Workspace** and the scripts list. |
| `reachWorkshop.autoAlphabetize` | `null` (asks once) | Keep MCC file names matching their titles automatically. |
| `reachWorkshop.alphabetizeFolders` | all four | Which of Saved/Built-in gametypes/maps alphabetize covers. |
| `reachWorkshop.defaultGametype` | `slayer_054.bin` | What **Default settings** copies for a new gametype: a file name in Built-in, or a full path. |

## Credits

- [ReachVariantTool](https://github.com/DavidJCobb/ReachVariantEditor) by DavidJCobb: the compiler, decompiler and file format.
- Hot reload follows the approach of [Universal Gametype Editor](https://github.com/Sopitive/UniversalGametypeEditor) by Sopitive.
- Title and description editing follows the MCC Map/Gametype String Editor by JoeCuddlefish.
- Map contents are read by `hms-mvar.js` from [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) by Sopitive, included unchanged in `lib/vendor/hms-mvar` under the PolyForm Noncommercial License 1.0.0 (its `LICENSE.md` is there too). Required Notice: Copyright (c) 2026 Sopitive — Halo Map Studio. Noncommercial use only; commercial use requires a license from the copyright holder (see COMMERCIAL-LICENSE.md).
