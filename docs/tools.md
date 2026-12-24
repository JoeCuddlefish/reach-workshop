# The tools

All 35 tools of the `rvt` MCP server. Each tool's own description has its exact arguments.

Every tool that replaces or renames a file backs it up first. MCC's own files are protected.

## Gametypes

| Tool | What it does |
|---|---|
| `rvt_new_gametype` | Makes a gametype from a copy of another, such as `slayer_054.bin`. Goes to the workspace, or straight into MCC. |
| `rvt_create_project` | Puts a script, its settings and its gametype in one linked folder, which VS Code lists under Projects. Can add the folder to your VS Code workspace. |
| `rvt_variant_info` | Title, authors, space used, and counts of everything in the script against its limits. |
| `rvt_decompile` | Gets the script out of a gametype. |
| `rvt_compile` | Compiles a script into a gametype, with settings in the same step if you like. Errors have line and column. Nothing is saved unless it compiles. |
| `rvt_fit_script` | Gives a gametype the options, traits, stats, widgets and Forge labels that a script needs, then compiles the script into it. |
| `rvt_get_settings` | Settings as JSON: all, or the parts you ask for. |
| `rvt_set_settings` | Changes only the settings you pass. A wrong name or value is refused, and nothing is saved. |
| `rvt_copy_settings` | Copies settings from one gametype to another. |
| `rvt_settings_schema` | What every setting is called, its range, and its allowed values. |
| `rvt_compare` | What differs between two gametypes: bytes, settings and script. |
| `rvt_make_forge_copy` | A one-time Forge version of a gametype, separate from then on. |
| `rvt_hot_reload` | Sends a gametype to a running game. The player then picks Load Game Variant in the pause menu. |
| `rvt_bungie_scripts` | Searches and reads Bungie's own scripts, if the Halo: Reach Editing Kit is on this PC. |
| `rvt_install_gametype` | Copies a gametype into MCC's saved gametypes. |

## Maps

The map tools know nothing about any particular gametype. The person asking says what the map needs, or the AI reads it in the script.

| Tool | What it does |
|---|---|
| `map_new` | An empty map on a base map, or a copy of a map. |
| `map_items` | The names of the objects you can place on a base map. |
| `map_edit` | Adds, changes and removes objects in one step that all works or changes nothing: position, rotation, label, spawn sequence, team, color, physics, zone, respawn time, spare clips and teleporters. |
| `map_info` | What's on a map, and the full details of the objects you ask about. |
| `map_check` | A map's labels against the ones a gametype uses, plus spawn points. Also what's outside the base map's [barrier or safe zone](map-boundaries.md), above it or beside it, and spawn points in its kill volumes. |
| `map_picture` | A picture of a map, markers included, without starting the game. |
| `map_open` | Opens a map in Halo Map Studio's window, for a person to edit by hand. Backed up first. |

`map_items`, `map_picture`, `map_open` and adding objects need Halo Map Studio.

## Files, titles and playlists

| Tool | What it does |
|---|---|
| `mcc_list_files` | Maps or gametypes in Built-in, Saved, Recents, the workspace or any folder, with their titles and any damage. |
| `mcc_read_strings` | A file's title and description. |
| `mcc_set_strings` | Changes them: title 1–32 characters, description 1–127. |
| `mcc_rename_file` | Renames a file (not its title). |
| `mcc_alphabetize` | Renames files to match their titles, because MCC sorts by file name. Shows the plan first. |
| `mcc_alphabetize_folder` | The same, for one folder. |
| `mcc_repair_file` | Repairs a file that an old String Editor version damaged. |
| `mcc_read_playlist` | MCC's Custom Games Browser playlist. |
| `mcc_set_playlist` | Replaces it. An entry's name can have 15 characters. If MCC is open, the change waits until it closes; `cancel_waiting` drops it. |
| `mcc_fix_playlist` | Points it at files that were renamed. |
| `mcc_author` | The user's Xbox ID and gamertag, as a gametype's author, so MCC doesn't show "343 Industries". New gametypes and builds of the user's own get it by themselves. |
| `mcc_list_backups` | Backups, newest first. With a project's script and gametype: its earlier builds. |
| `mcc_restore_backup` | Puts one back. A build comes back with the script and settings that made it. The restore is backed up too. |
