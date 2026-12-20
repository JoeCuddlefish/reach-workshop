# Guide for AI agents

You are working with Reach Workshop: tools that make Halo: Reach (MCC) custom gametypes and Forge maps by working on their files. This page
tells you which tool does what and where to look things up. Read it before your first gametype or map.

## First

1. You need the `rvt` MCP server (tools named `rvt_*`, `mcc_*` and `map_*`). If you don't have them, run `python tools/setup.py --check`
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
| Change a script | `rvt_decompile` (or their script file), then `rvt_compile` | [Script reference](#script-reference) |
| Change settings (score, time, traits, loadouts, teams…) | `rvt_get_settings`, `rvt_set_settings`; `rvt_settings_schema` for every key | |
| Copy settings to another gametype | `rvt_copy_settings` | |
| Put a script into a gametype it wasn't written for | `rvt_fit_script` | [docs/ai-notes.md](docs/ai-notes.md) |
| Make a Forge version of a gametype | `rvt_make_forge_copy` (once; never synced afterwards) | |
| See a change in a running game | `rvt_hot_reload`, then the user picks Hot Reload in the pause menu | |
| Make a map | `map_new`, `map_items`, `map_edit`, `map_check`, `map_picture` | [Maps](#make-or-change-a-map) |
| Know what's on a map, or why a gametype doesn't work on it | `map_info`, `map_check` | |
| Find, retitle or rename files | `mcc_list_files`, `mcc_set_strings`, `mcc_rename_file`, `mcc_alphabetize` | |
| Fix a map or gametype MCC no longer shows | `mcc_repair_file` | |
| Set up a Custom Games playlist | `mcc_read_playlist`, `mcc_set_playlist`, `mcc_fix_playlist` | |
| Undo something | `mcc_list_backups`, `mcc_restore_backup` | |

Every tool, one line each: [docs/tools.md](docs/tools.md). The exact arguments are in each tool's own description.

## Make or change a gametype

1. Ask, in one go, where the project should go and whether to add that folder to their VS Code workspace ([Projects](#projects)).
2. `rvt_new_gametype` from a stock base (`slayer_054.bin` is the plainest), or start from the user's file.
3. Look up every function you're going to use in the [script reference](#script-reference). Megalo looks like Lua, but it isn't.
4. `rvt_compile` with `check_only` until there are no errors: they come with line and column, and often a hint.
5. `rvt_compile` for real, with the settings in the same call if there are any.
6. `rvt_create_project`, with the answers from step 1.
7. Put it where the game sees it: `location: built_in` shows up after the menu is refreshed, `saved` only after MCC restarts (File Share
   uploads from `saved`). Or send it to a running game with `rvt_hot_reload`.

Limits: 1024 actions, 512 conditions, 320 triggers, and a fixed file size. `rvt_variant_info` shows how much is used.

### Projects

A project is a folder with the script, its settings and a `.reach.json` file that links them to the gametype they build into. Without it, the
VS Code extension only lists the script under **Scripts not linked yet**, with no Build or Hot Reload buttons. So every gametype you make gets one.

- **Ask once, before you start:** where the folder should go (suggest a place, such as next to their other scripts), and whether to add it to
  their VS Code workspace. Set `add_to_vscode` only if they said yes. If they don't use VS Code, skip that question.
- The project has its own copy of a gametype that isn't in MCC's folders. From then on compile and hot reload that copy (`gametype` in the
  result), with `settings_file` set to the project's settings file, so your builds match the ones VS Code makes.
- Settings live in `<name>.reach-settings.json`. VS Code applies it on every build, so change settings there, not only in the gametype.
- To link a script the user already has, pass it as `script_file` and leave `folder` out.

## Make or change a map

1. Find out what the gametype needs: the user, `rvt_variant_info` (its Forge labels) and `rvt_decompile` (what the script does with them).
2. `map_new` on a base map, for example "Forge World".
3. `map_edit` adds everything in one call. Leave `z` out to put an object on the ground. Add spawn points (`spawning_respawn`).
4. `map_check` against the gametype, then `map_picture`, and look at the picture.

Steps in full, and what goes wrong: [docs/ai-notes.md](docs/ai-notes.md).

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
| Every page | `llms.txt` |

`llms-full.txt` is very large. Use it only for a knowledge base.

## This repository

| Folder | What's in it |
|---|---|
| `mcp/` | The AI tools (an MCP server; Python, nothing to install). `rvt_mcp/tools.py` defines every tool. |
| `vscode/reach-workshop/` | The VS Code extension. It runs the same tools. |
| `docs/` | [setup](docs/setup.md), [tools](docs/tools.md), [lessons for AI](docs/ai-notes.md), [how it works](docs/how-it-works.md) |
| `tools/` | Setup, command line and tests |

Changing the code? Read [docs/how-it-works.md](docs/how-it-works.md) first. Keep the tools generic (nothing built around one gametype), and never
commit anyone's gametypes, maps or scripts. When you learn something the hard way, add it to [docs/ai-notes.md](docs/ai-notes.md).
