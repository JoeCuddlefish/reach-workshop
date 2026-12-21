# Notes for AI agents: Halo: Reach maps and gametypes

What went wrong while building these with AI, and what fixed it. Start with [AGENTS.md](../AGENTS.md); read this before making a map or
gametype. Last updated
2026-12-21, with Halo Map Studio 1.8.0 and RVT 2.3.4.

## Ground rules

- Offline only, with Easy Anti-Cheat off.
- Work on files. Never read or write MCC's memory.
- **The user defines the requirements.** A map loads with anything on it. Whether a gametype works there depends on that gametype: which
  labels it looks for, what the spawn sequences mean, which teams and zones it expects. Ask, or read the script. Don't carry one
  gametype's rules over to another.
- Keep a test map to the smallest thing that tests the mode.
- You can't play the result. Say it is untested until someone has tried it in MCC.

## Make a map to test a gametype

1. **Find out what the gametype needs.** Ask the user. If they don't know, `rvt_variant_info` lists its Forge labels and
   `rvt_decompile` shows what the script does with each one. Useful searches: `with label`, `spawn_sequence`, `team`, `shape`.
2. **Look at a map that already works with it**, if there is one: `map_info` with `where: {label: …}` shows how its objects are set up.
3. `map_new` with a base map's name for an empty map. Use `location: built_in`, so it shows up after refreshing the menu.
4. `map_edit` to add everything in one call. Leave `z` out to put an object on the ground. An empty map has no spawn points: add some
   (`spawning_respawn`).
5. `map_check` against the gametype, then `map_picture`, and look at the picture.
6. Tell the user what to do in the game, and what should happen.

For many objects, write the changes to a JSON file with a script and pass `changes_file`.

### Things to know

- Forge World has water, cliffs and a ceiling. "On the ground" means the first surface below the starting height, which can be a roof or
  the bottom of a lake. Always check the picture.
- A blank map is made by emptying a map that's on the PC. MCC has none of its own on some base maps, such as Tempest: the user has to save one there
  in Forge first. An empty one is enough.
- `map_picture` doesn't draw zones. Check their sizes in what `map_edit` returns.
- Yaw 0 faces +x and yaw 90 faces +y. Distances are in world units. A shape's `top` and `bottom` are measured from the object.
- Slot numbers change when objects are removed. Find objects again with `where`.
- Two maps with the same title can be different versions with different slot numbers.

## Make or change a gametype

Use the `rvt_*` tools, not the file format. The compiler is the judge: compile, read the errors, fix, repeat.

| What you see | What is happening | What to do |
|---|---|---|
| "Too many actions" for a script the user can compile. | RVT's "inline if-blocks" option changes the output, and theirs is set the other way. | Try the other `inline_ifs` value before shortening the script. |
| A script won't compile into another gametype. | Widgets, traits and Forge labels are referred to by number and must already exist there. | Run `rvt_fit_script` first. |
| Options, stats or labels vanished after changing settings. | Lists are replaced whole. | Send the complete list, not only the changed items. (Teams and loadouts are patched.) |
| The script and gametype work, but VS Code lists the script without Build buttons. | Nothing links them: there's no `.reach.json` file. | Run `rvt_create_project`. A settings file needs the name `<name>.reach-settings.json`. |
| A string can't be removed. | Something still uses it. The gametype's own name is in the same table. | Change the lists that use it first. |
| The Forge version doesn't match the normal one. | It can be meant to have its own script and settings. | Don't sync them. `rvt_make_forge_copy` is only a starting point. |

### MCC says the gametype was made by "343 Industries"

MCC doesn't show the author name stored in the file. It looks the author up by Xbox ID (XUID), and a file made by a tool has none
(`0x0000000000000000`).

New gametypes get it by themselves: `rvt_new_gametype`, a Forge copy, and a build into a file that doesn't exist yet make the user
creator and editor, now. A build into a gametype the user made keeps its creator and creation time, and sets the editor and edit time.
Anyone else's gametype is left alone. For one made earlier, or by another tool:

1. `mcc_author` gives the user's XUID (from the name of their `LocalFiles\<XUID>` folder) and their gamertag (from files they saved
   in MCC), as `created_by` and `modified_by`.
2. Put its `metadata` in the project's `.reach-settings.json`, or pass it to `rvt_set_settings`. Keep `is_online_id` true.
3. Build. MCC shows the new author in the gametype's Summary. In VS Code, **Set to me** on Created by and Modified by in Edit Settings does steps 1 and 2.

Only ever use the user's own XUID. Never copy one from a downloaded file: MCC would show that person as the author. The "UNTRUSTED
FILE" warning stays: it's about signing, not the author. Map variants (`.mvar`) probably work the same way, but that hasn't been tested.

`rvt_hot_reload` writes a file. The user then picks Hot Reload in MCC's pause menu.

## Playlists: MCC must be closed

MCC keeps its Custom Games Browser playlist in memory and saves it over `PlaylistVariants.json` while it's open. A playlist written
then is gone within minutes, and restarting MCC doesn't bring it back. (Seen 2026-12-20: the old playlist, with its old entry ID, was back
in the file less than two minutes after a write.)

- `mcc_set_playlist`, `mcc_fix_playlist`, renames and restores handle this: with MCC open the change waits, and goes in by itself once MCC
  is closed. No script of your own is needed, and the chat can end.
- When a result says `waiting`, tell the user: close MCC completely, wait about 5 seconds, open it again.
- To switch between a few maps or gametypes without closing MCC, the user can pick the entry on MCC's Create Match screen and use Edit.
- Never write `PlaylistVariants.json` yourself.

## How map files work

For changing `mapfile.py`. Each of these was checked against about 100 real maps.

- The game never leaves gaps in the list of objects. Close them after removing any.
- Every object on them has its 2-bit flags set to 1. Halo Map Studio's source says the game won't spawn one that has 0 there, or that has
  neither symmetry bit (placement bits 2 and 3).
- Every object stores a type number (weapon, spawn point, teleporter…). It goes with the object's name, so `item_types` learns it from the
  maps on the PC. Teleporters, weapons and named locations have extra fields that are only there for those types.
- The file also counts the objects of each kind. The "maximum" stored with each count follows how many were placed; it isn't a limit.
- Some maps that came with the game use an older list of objects (89 kinds on Forge World, against 145 in maps saved by MCC today). A
  blank map made from one wouldn't know the newer items, so `map_new` picks the fullest one it finds.
- Labels take up compressed text once there are 128 bytes of it or more.
- Maps saved by old versions of the String Editor can have their end moved. They still read correctly.

## Halo Map Studio traps

The map tools only use it for names, ground height and pictures. If you script it directly:

| What you see | What is happening | What to do |
|---|---|---|
| A label or zone size you set shows in its window, but isn't in the saved map. No error. | A bug in 1.8.0 on Reach maps: labels and shapes set by script are never written. | Use `map_edit`. |
| New pieces have normal physics. | A script can't change physics. | Use `map_edit`. |
| A load or move seems ignored, with the window open. | It is applied after the script returns. | Send it, then ask with `get` until the value is right. |
| Saving fails with no window. | `--script` mode can't save Reach maps. | Use `map_edit`. |
| A picture is missing spawns, hills and other markers. | They are hidden in `--script` mode. | Set `HMS_SHOW_MARKERS=1`. |
| An object sinks or floats after `settle`. | The drop test is unreliable on terrain. | Look straight down and `place` something, then read its height. |
| The file was saved under a different name. | `save as` drops the word "as" from the path, and repeated spaces become one. `screenshot` paths can't have spaces. | Work in a temp folder with plain names. |
| It opens, but not on the map in `HMS_MVAR`. | It opens that map only after a base map has loaded, and loads none by itself. In a window that's in the background, loading takes most of a minute. | `map_open` also sets `HMS_MAP` to the base map's `.map` file. |
| An empty map never opens, and Save stays off. | It takes "no objects" for "not ready yet". | Put one object on it first. |
| `--dump-palette` fails for a map name. | It needs the full path to the `.map` file. | Give the full path. |

## Other tools

| Tool | Use it for | Limits |
|---|---|---|
| **[MegaloEvolved](https://github.com/craftycodie/MegaloEvolved)** | Writing official Megalo: Bungie's `.txt` source format, from the Halo: Reach Editing Kit. | A different language from ReachVariantTool's. Don't mix them: these tools don't compile it. |
| **[Mjolnir](https://github.com/Waffle1434/Mjolnir-Forge-Editor)** (Blender) | Building by hand: arrays, curves, prefabs. | Reads and writes MCC's memory during a live Forge session. It can't open `.mvar` files. Its own warning says it can crash MCC or corrupt a map. |
| **Blender MCP servers** | Letting an AI control Blender. Not used here for now. | They know nothing about Halo; getting a Forge map in or out still goes through Mjolnir. [Blender's own](https://projects.blender.org/lab/blender_mcp) needs Blender 5.1 or newer; the [community one](https://github.com/ahujasid/mcp-for-blender) says 3.0 or newer. Both run AI-written code inside Blender. |
| **[Foundry](https://github.com/ILoveAGoodCrisp/Foundry)** (Blender) | New levels, models and animations for the Halo Reach Editing Kit. | Not for Forge maps. Needs Blender 5.3 or newer and the Editing Kit. |

## Tested in MCC

- A map made from nothing with `map_new` and `map_edit` works in the game: King of the Hill played normally on it, so labels, zones, spawn points
  and physics written this way are right (2026-12-19).
- Not tried in the game yet: a blank map made from one of MCC's own maps (what you get on a PC with no saved Forge map), and teleporters, weapons with spare clips, and symmetry or "not at start" set by `map_edit`. They do read back correctly in two
  separate decoders.
