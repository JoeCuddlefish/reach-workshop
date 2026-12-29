# Notes for AI agents: Halo: Reach maps and gametypes

What went wrong while building these with AI, and what fixed it. Start with [AGENTS.md](../AGENTS.md); read this before making a map or
gametype. Last updated
2026-12-23, with Halo Map Studio 1.8.0 and RVT 2.3.4.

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
   (`spawning_respawn`). Add an [initial camera](#the-initial-camera) too, on every map you build.
5. `map_check` against the gametype, then `map_picture`, and look at the picture.
6. Tell the user what to do in the game, and what should happen.

For many objects, write the changes to a JSON file with a script and pass `changes_file`.

### Things to know

- Forge World has water, cliffs and a ceiling. "On the ground" means the first surface below the starting height, which can be a roof or
  the bottom of a lake. Always check the picture.
- Every map has an invisible barrier (the soft ceiling) well inside the space where objects can go. Where it is on each map, and building above it on
  purpose: [map-boundaries.md](map-boundaries.md). Pictures don't show it: `map_check` lists what's outside. Run it while you lay out a route, not only
  at the end.
- A blank map is made by emptying a map that's on the PC. MCC has none of its own on some base maps, such as Tempest: the user has to save one there
  in Forge first. An empty one is enough.
- `map_picture` doesn't draw zones. Check their sizes in what `map_edit` returns.
- Yaw 0 faces +x and yaw 90 faces +y. Distances are in world units. A shape's `top` and `bottom` are measured from the object.
- Slot numbers change when objects are removed. Find objects again with `where`.
- Two maps with the same title can be different versions with different slot numbers.

### The initial camera

`spawning_camera` is Forge's Initial Loadout Camera: what players see while they pick a loadout, before they spawn. **Put one on every map you
build**, also a small test map, unless the user doesn't want it. On a map someone else made, ask first.

- One is enough: team `neutral`, no label, `physics: fixed` so it stays in the air. Some maps have one per team as well.
- It looks where its yaw points, and a negative pitch looks down. To look from the camera at a point, with dx, dy and dz the way there:
  `yaw = atan2(dy, dx)`, `pitch = atan2(dz, hypot(dx, dy))`, in degrees.
- Give it a `z`: 5 to 10 units above the ground, looking slightly down at the middle of the map or its best view.
- Check it with `map_picture`: `camera` is its position, and `look_at` the point it looks at. Nothing should be in the way.
  The see-through rings in the middle of that picture are the camera object itself.

### Big builds

What worked for a map with 620 objects: a ring 100 units across, a tower inside it, bridges, floating islands and ships.

1. **Agree on the idea and its main view first.** Take pictures of the empty map from several places, low and high, and pick the one with the best
   background. Build toward that camera.
2. **Rough it out with a few dozen big pieces**, take pictures, and fix the size and angle before adding detail.
3. **Write a script that makes the `changes_file`**, with one function per part (ring, tower, islands). Change a number, run it again, look again.
4. **Not sure which piece looks best?** Put four choices side by side on a throwaway map, and take one picture.
5. **Then make it playable** (below), with the [initial camera](#the-initial-camera) at the main view from step 1, run `map_check`, and look at close-ups from where players stand.

**Limits.** A map holds 651 objects. Maps people play go right up to that, with as many as 340 of one piece. Every object has to be inside the map's
`bounds` in `map_info`: on Forge World that's up to `z` 117.8. If `bounds` says -20000 to 20000, that file has no real limits saved: use
[map-boundaries.md](map-boundaries.md).

**Sizes.** Exact sizes of 120 pieces: [forge-pieces.md](forge-pieces.md). A piece's position isn't always its middle. The biggest plain piece is
`wall_coliseum`, 10 × 12. For a piece that's not there, or another base map:

```
hms-app --dump-palette "<full path to the .map>" --variants       lists obj=0x… for every item
hms-app --dump-parts "<full path to the .map>" 0x…                 bounds min and max of each part; use the obj number, not mode
```

**Turning pieces.** Work out where the piece's own +x (`forward`) and +z (`up`) should point, and let the code find the angles. Both have to be one unit long,
and at a right angle to each other:

```python
import sys; sys.path.insert(0, "mcp")               # or its full path
from rvt_mcp import mapfile, tools
yaw, pitch, roll = mapfile.angles(forward, up)      # for map_edit
tools.call("map_edit", map="My Map", changes_file="changes.json")   # any tool, from the same script
```

That's for a PC with Python. In another language: `yaw = atan2(fy, fx)`, `pitch = asin(fz)`, `left = unit(cross((0,0,1), forward))`, and
`roll = atan2(dot(up, left), dot(up, cross(forward, left)))`.

**Circles.** Pieces of length `L` around a circle of radius `R`: use `2 * pi * R / L` of them, rounded. For a standing ring with a level axis `A`, let
`H = cross((0,0,1), A)`. At angle `t` the outward direction is `r = H*cos(t) + (0,0,1)*sin(t)`, and along the ring it's `s = -H*sin(t) + (0,0,1)*cos(t)`.
Floor on the inside: position `center + r*R`, forward `s`, up `-r`.

**Looks.** `block_5x1_flat` and `block_3x1_flat` have a checkered top, which looks like a candy cane in a row. `bridge_2x5` makes clean edges and rims.
`walkway_cover` makes good ribs, `brace_large` good fins. The `ff_thorage_` ships (Pelican, Phantom, Sabre…) can hang in the air with `physics: fixed`.

**Playable.** Check each of these; a picture from far away doesn't show them:

- No spawn point inside a piece: compare positions with the sizes. Face them toward the middle.
- Room above a ramp where it goes up through a floor: leave that part of the floor out.
- A way back up for anyone who falls: a `teleporter_2way` on the ground and one above, on the same `channel`.
- Pieces that shouldn't move need `physics: fixed`.
- Rooms with walls and a roof: take pictures from inside each one. A wall that slid over a ledge doesn't show from outside, and passed every other check.

**Can a player make that jump?** A Spartan with default traits, by the numbers in the game's own files:

| | |
|---|---|
| Body | 0.65 tall (0.5 crouched), 0.35 wide, eyes at 0.6 |
| Highest jump | 0.63 |
| Running speed | 2.2 units a second; 3.57 after a second of sprint |
| Steepest slope they can walk on | 50 degrees |
| Longest running jump, landing 0.5 higher | 1.7 |
| Landing 0.25 higher | 2.1 |
| Landing at the same height | 2.4 |
| Landing 1 lower | 3.1 |
| Landing 2.5 lower | 3.9 |

The jumps are worked out from those numbers, not tried in the game: `speed * (2.3 + sqrt(2.3² - 2 * 4.1713 * height)) / 4.1713`. They're the limit, from
edge to edge, so keep normal jumps well under them. Elites jump higher (0.84) and are taller (0.79). A gametype can change speed, jump height and gravity.

## Make or change a gametype

Use the `rvt_*` tools, not the file format. The compiler is the judge: compile, read the errors, fix, repeat.

| What you see | What is happening | What to do |
|---|---|---|
| "Too many actions" for a script the user can compile. | RVT's "inline if-blocks" option changes the output, and theirs is set the other way. | Try the other `inline_ifs` value before shortening the script. |
| A script won't compile into another gametype. | Widgets, traits and Forge labels are referred to by number and must already exist there. | Run `rvt_fit_script` first. |
| The script finds nothing for a label that is on the map. | Labels of the gametype you started from can have rules of their own, and giving one a new name keeps them. `slayer_054.bin`'s second label only accepts health packs. | Write out every field of every label in the settings, not only `name`. `map_check` shows a label's rules. |
| "Expected the start of a new condition", but the condition looks right. | It starts with a variable called `n` or `no`, which the compiler takes for the start of `not`. | Give it another name. |
| A build's result has a `settings_note`. | The settings file is from before 0.5.1, when the names of a stat's `sort_order` were one step off. The build put the right names in it. | Tell the user, and read the file again before changing it. |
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

`rvt_hot_reload` writes a file. The user then picks Load Game Variant in MCC's pause menu, and OK without changing the name.

## Playlists: MCC must be closed

MCC keeps its Custom Games Browser playlist in memory and saves it over `PlaylistVariants.json` while it's open. A playlist written
then is gone within minutes, and restarting MCC doesn't bring it back. (Seen 2026-12-20: the old playlist, with its old entry ID, was back
in the file less than two minutes after a write.)

- `mcc_set_playlist`, `mcc_fix_playlist`, renames and restores handle this: with MCC open the change waits, and goes in by itself once MCC
  is closed. No script of your own is needed, and the chat can end.
- When a result says `waiting`, tell the user: close MCC completely, wait about 5 seconds, open it again.
- To switch between a few maps or gametypes without closing MCC, the user can pick the entry on MCC's Create Match screen and use Edit.
- An entry's name can have 15 characters, MCC's own limit. Leave it out to get the start of the gametype's title.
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
| A picture is one flat color. | The camera points exactly straight down. | Move it a little to the side, so it looks down at an angle. |
| Far things fade into blue. | The map's fog. | Go closer, or set `HMS_NOFOG=1`. |
| `HMS_FOV` changes nothing. | It only works with `HMS_SHOT`. In scripts the view is always 70 degrees high. | Move the camera. |
| Pieces look black in the shade. | The normal light is simple. | Set `HMS_RTGI=1` for a nicer picture. |
| Taking many pictures is slow. | Loading the map takes 5 to 10 seconds, each picture almost none. | Put many `camera` and `screenshot` lines in one script. |
| `place … onface` and `get` don't know a piece's size. | In `--script` mode every piece counts as a 1-unit cube. | Use [forge-pieces.md](forge-pieces.md). |
| `hms_load.log` shows up in the project. | It writes logs into the folder it's run from. | Run it from a temp folder. |
| Python stops with `UnicodeEncodeError` when it prints the log. | The log has arrows in it. | Set `PYTHONUTF8=1`. |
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
- An initial camera placed by `map_edit` works: players see the view it's aimed at (2026-12-21, on the 621-object map from
  [Big builds](#big-builds), which loads fine).
- Not tried in the game yet: a blank map made from one of MCC's own maps (what you get on a PC with no saved Forge map), and teleporters, weapons with spare clips, and symmetry or "not at start" set by `map_edit`. They do read back correctly in two
  separate decoders.
