# Guide for AI agents

You are working with Reach Workshop: tools that make Halo: Reach (MCC) custom gametypes and Forge maps by working on their files. This page
tells you which tool does what and where to look things up. Read it before your first gametype or map.

## First

1. You need the `rvt` MCP server (tools named `rvt_*`, `mcc_*` and `map_*`). If you don't have them, run `.\setup.cmd --check`
   in this folder: it says what's missing, and how to add the server to an AI app. Ask the user before you run it with `--yes`, which downloads and
   installs things.
2. Ask what the user wants, in their words. For a gametype: how it's played, scored and won. For a map: which base map, and what the gametype
   needs on it.

## Rules

- Offline play with Easy Anti-Cheat off only. Work on files. Never read or write the game's memory.
- **The user decides what a gametype or map needs.** A map loads with anything on it; only the gametype's script decides which labels, spawn
  sequences, teams and zones make it work. Ask, or read the script. Don't assume one gametype's rules for another.
- You can't play the result. Say it's untested until someone has tried it in MCC, and tell them what to do and what should happen.
- MCC's own files are protected. Everything else a tool replaces is backed up first (`mcc_list_backups`, `mcc_restore_backup`).
- Don't upload or share the user's gametypes, maps or scripts unless they ask.

## Which tool

| The user wants to | Use | Read |
|---|---|---|
| Make a gametype | `rvt_new_gametype`, then `rvt_compile` | [Gametypes](#make-or-change-a-gametype) |
| Give a script and its gametype a project in VS Code | `rvt_create_project` | [Projects](#projects) |
| Change a script | `rvt_decompile` (or their script file), then `rvt_compile` with `check_only`; [building is up to the user](#a-script-thats-already-linked) | [Script reference](#script-reference) |
| Change settings (score, time, traits, loadouts, teams…) | `rvt_get_settings`, `rvt_set_settings`; `rvt_settings_schema` for every key | |
| Show them as the author in MCC (not "343 Industries") | `mcc_author`, then the settings file or `rvt_set_settings` | [docs/ai-notes.md](docs/ai-notes.md) |
| Copy settings to another gametype | `rvt_copy_settings` | |
| Put a script into a gametype it wasn't written for | `rvt_fit_script` | [docs/ai-notes.md](docs/ai-notes.md) |
| Make a Forge version of a gametype | `rvt_make_forge_copy` (once; never synced afterwards) | |
| See a change in a running game | `rvt_hot_reload`, then the user picks Load Game Variant in the pause menu, and OK | |
| Make a map | `map_new`, `map_items`, `map_edit`, `map_check`, `map_picture` | [Maps](#make-or-change-a-map) |
| Edit a map by hand, in 3D | `map_open` | |
| Know what's on a map, or why a gametype doesn't work on it | `map_info`, `map_check` | |
| Find, retitle or rename files | `mcc_list_files`, `mcc_set_strings`, `mcc_rename_file`, `mcc_alphabetize` | |
| Fix a map or gametype MCC no longer shows | `mcc_repair_file` | |
| Set up a Custom Games playlist | `mcc_read_playlist`, `mcc_set_playlist`, `mcc_fix_playlist`; with MCC open, changes wait until it closes | [docs/ai-notes.md](docs/ai-notes.md) |
| Undo something | `mcc_list_backups`, `mcc_restore_backup` | |

Every tool, one line each: [docs/tools.md](docs/tools.md). The exact arguments are in each tool's own description.

## Make or change a gametype

**Do the work, show one plan, then carry it out.** Write the script and test compile it first: `check_only` saves nothing. Then tell the user what
you'll do next, with the real names and folders, and ask once: "OK, or change anything?" After a yes, do all of it without more questions, and
say what you made and how to try it.

- One question for the whole plan, not one per step. Fill in the defaults below, so they only speak up to change something.
- If they already said what they want ("make it and put it in my game"), that's the yes: say what you're doing, and do it. Still ask if it would
  replace a gametype they didn't name.
- Hot reload only does something while they're in a game, and you can't see whether they are. Offer it: "Are you in a game? I can hot reload it too."

Then see which of these it is. A script is linked if a `.reach.json` file next to it names it as its `script`.

### A new gametype

1. Look up every function you're going to use in the [script reference](#script-reference). Megalo looks like Lua, but it isn't.
2. Write the script, and test it against a stock gametype (`slayer_054.bin` is the plainest) with `check_only`, until there are no errors: they
   come with line and column, and often a hint. Pass it as `script`, so there's no file yet. If it uses its own options, traits, widgets or labels,
   pass them as `settings` in the same call.
3. Show the plan:
   - **Project:** the folder for the script and settings. Suggest one, such as next to their other scripts.
   - **Gametype:** its title, and that it goes in Built-in, where it shows up after the game's menu is refreshed. `saved` (shows up after MCC
     restarts; File Share uploads from it) or another `folder` if they want that.
   - **VS Code:** adding the folder to their workspace. Leave it out if they don't use VS Code, or the folder is already in it.
4. After the yes: save the script in the folder as `.rvt`, `rvt_new_gametype` (`location: built_in`), `rvt_compile` for real with the settings, then
   `rvt_create_project`.

### A script that isn't linked yet

1. Find the gametype that fits best: same or similar name, in the script's folder or in MCC (`mcc_list_files`). Test compile the script against it.
2. Show the plan: link it to that gametype, and that builds replace the script in it, with the old file backed up every time. If nothing fits,
   suggest a new gametype in Built-in: `rvt_fit_script` gives it the options, traits, widgets and labels the script needs. Say they can also
   leave it unlinked. Include the change they asked for, and whether you'll build it.
3. After the yes: make the change, then `rvt_create_project` (the script as `script_file`, no `folder`). From then on it's linked.

Ask once per chat. If they only have a question about the script, just answer it.

### A script that's already linked

The gametype it builds into may be the one they play, so **the user decides when it changes.**

1. Change the script, and settings in the project's settings file.
2. `rvt_compile` with `check_only`, until there are no errors. Take `variant`, `settings_file` and `inline_ifs` from the `.reach.json`
   (`variant`, `settings`, `inline_ifs`), so the check matches the build VS Code makes.
3. The first time in a chat, say what changed and that it compiles, and ask whether to build it into the gametype, and hot reload it if they're in
   a game. They can also do it with **Build** or **Build and Hot Reload** in VS Code. After that, keep doing what they chose, without asking.

Build to the project's `output`.

### Limits

1024 actions, 512 conditions, 320 triggers, and a fixed file size. `rvt_variant_info` shows how much is used.

### Projects

A project is a folder with the script, its settings and a `.reach.json` file that links them to the gametype they build into. Without it, the
VS Code extension only lists the script with a Link button, and no Build or Hot Reload buttons. So every gametype you make gets one.

- Set `add_to_vscode` only if they said yes.
- The project has its own copy of a gametype that isn't in MCC's folders. From then on use that copy (`gametype` in the
  result), with `settings_file` set to the project's settings file, so your builds match the ones VS Code makes.
- Settings live in `<name>.reach-settings.json`. VS Code applies it on every build, so change settings there, not only in the gametype.

## Make or change a map

1. Find out what the gametype needs: the user, `rvt_variant_info` (its Forge labels) and `rvt_decompile` (what the script does with them).
2. `map_new` on a base map, for example "Forge World".
3. `map_edit` adds everything in one call. Leave `z` out to put an object on the ground. Add spawn points (`spawning_respawn`).
   **Every map you build gets an initial camera** (`spawning_camera`), aimed at the best view of it.
4. `map_check` against the gametype, then `map_picture`, and look at the picture.

Steps in full, and what goes wrong: [docs/ai-notes.md](docs/ai-notes.md). For anything bigger than a test map, read its
[Big builds](docs/ai-notes.md#big-builds) part first. Look these up instead of guessing:

- Exact sizes of the building pieces: [docs/forge-pieces.md](docs/forge-pieces.md)
- Each map's soft ceiling, how far out objects can go, and building above the ceiling: [docs/map-boundaries.md](docs/map-boundaries.md)
- How far and how high a player can jump: [Big builds](docs/ai-notes.md#big-builds), near the end

## Script reference

[rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs) is the whole ReachVariantTool documentation, made for AI: every script function
with its arguments, 29 commented gametypes, and community snippets. `setup.cmd` puts a copy in `rvt-ai-docs/` in this folder. If that's not
there, read the same paths under `https://raw.githubusercontent.com/JoeCuddlefish/rvt-ai-docs/main/`.

| To find | Read |
|---|---|
| What a function is called, and its arguments | `api/quick-reference.md` (one line each; search it, don't load everything) |
| How one function behaves | its page in `docs/script/api/` |
| The language itself | `docs/script/syntax.md`, then `docs/script/best-practices.md` |
| Real code that uses a function | `examples/usage-index.md`, then the script in `examples/gametypes/` |
| Something the API has no function for (coordinates, raycasts, velocity…) | `snippets/README.md` |
| How a built-in mode works | `examples/README.md`; for modes that aren't there, or Bungie's own comments, `rvt_bungie_scripts` with `guides/bungie-scripts.md` |
| Every page | `llms.txt` |

For anything hard, start with the community's snippets and gametypes: they go much further than Bungie's modes. Bungie's own scripts (from the
Editing Kit) are in a different language, which these tools don't compile. For someone who wants to write that one, point to
[MegaloEvolved](https://github.com/craftycodie/MegaloEvolved).

`llms-full.txt` is very large. Use it only for a knowledge base.

## This repository

| Folder | What's in it |
|---|---|
| `mcp/` | The AI tools: an MCP server in Rust, `build/reach-workshop.exe`. `src/tools/` has every tool. `rvt_mcp/` lets Python scripts call them. |
| `vscode/reach-workshop/` | The VS Code extension. It runs the same tools. |
| `docs/` | [setup](docs/setup.md), [tools](docs/tools.md), [lessons for AI](docs/ai-notes.md), [how it works](docs/how-it-works.md) |
| `tools/` | Setup, command line and tests |

Changing the code? Read [docs/how-it-works.md](docs/how-it-works.md) first. Keep the tools generic (nothing built around one gametype), and never
commit anyone's gametypes, maps or scripts. After changing Rust code, run `cargo clippy --locked --all-targets` in `mcp` before you commit, and fix what it
says about the lines you changed; don't silence it. When you learn something the hard way, add it to [docs/ai-notes.md](docs/ai-notes.md).
