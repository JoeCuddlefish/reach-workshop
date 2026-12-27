# Reach Workshop

See, edit, compile and hot reload Halo: Reach gametypes and maps in VS Code, by hand or with an AI. It runs on the same tools an AI uses, so you
both get the same results, backups and safety checks.

For **offline play with Easy Anti-Cheat off**. It only works on files; nothing reads or changes the game's memory.

## Setup

The extension needs the rest of [Reach Workshop](https://github.com/JoeCuddlefish/reach-workshop#set-it-up): download it, and run `setup.cmd` in
its folder. Setup tells the extension where that folder is. If you move it, run `setup.cmd` again, or run
**Reach: Locate Reach Workshop Folder…**.

A short guide opens with VS Code until you have a project. To see it again, run **Reach: Get Started**.

## The Reach sidebar

| | |
|---|---|
| **Projects** | Your scripts and the gametypes they build, in the folders they're in. Projects have a blue icon and Build buttons; other scripts have a Link button. Right-click a folder to hide it or take it out of the window. |
| **Gametypes** and **Maps** | What's in this workspace, Saved (My Files), Recents (from other players' games) and Built-in, by title. MCC's own files are protected. Click one for its Overview. |
| **Playlists** | What the Custom Games Browser plays, and playlists of your own. |
| **Backups** | Every file that was replaced or renamed, with Restore. |

The buttons above each list search, filter, sort and add. **+** on Maps makes a new empty map; on Projects, a new project.

## Gametypes

**Start a project** in one of two ways:

- **New Project from Gametype…** (right-click any gametype, or use the button and pick one from the list) makes a folder with its script, its settings and a copy to start from.
- **Link** (🔗 next to a script) connects a script you have to a gametype. Pick one you already have and builds save over it, backed up every
  time. Or pick **New gametype…**: Built-in is best while testing (no restart needed); only Saved can be uploaded to File Share.

A script can only use the options, traits, stats, widgets and Forge labels its gametype defines. So it's test compiled before linking, and a new
gametype gets whatever the script uses.

**Write the script.** You get suggestions, hover help, F12 to go to where a name is made, and errors underlined when you save. The status bar
shows how much of the script limits is used. You can keep Unfunkable's
[Reach Variant Tool](https://marketplace.visualstudio.com/items?itemName=unfunkable.reachvarianttool) extension installed: scripts use Reach
Workshop's suggestions and colors.

**Change settings** with **Edit Settings** (the gearwheel): every setting as a form, with search. For a project it edits the settings file, and
the next build applies it. For a gametype on its own, choose **Save to Gametype**. **Set to me** makes you the author in MCC.

**Build and play:**

| | |
|---|---|
| **Build** (Ctrl+Shift+B) | Puts the script and settings in the gametype. |
| **Build and Hot Reload** (F5) | Also sends it to MCC. Then in the game: pause menu → **Load Game Variant** → **OK**. |
| **Restore an Earlier Build…** (right-click a project) | Puts back an older gametype with the script and settings that made it. |
| **Make Forge Copy…** (right-click a gametype) | A one-time Forge version, separate from then on. |

## Maps

Click a map to see its picture, budget, Forge labels and every object on it. From there:

- **Show Picture** draws it without starting the game (about ten seconds).
- **Check with a Gametype…** shows which of the gametype's labels are on the map, how many spawn points it has, and what's missing.
- **Edit in Halo Map Studio** opens it in 3D, backed up first. The page updates when you save there.

**+** makes an empty map on a base map you pick. Fill it in Forge, or ask an AI to.

Object names, pictures and 3D editing use Sopitive's [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio), which setup downloads.

## Titles, names and playlists

- **Titles and descriptions:** a map's are on its page (**Edit Title and Description**), a gametype's on the first page of **Edit Settings**. **Repair** fixes files that older String Editor versions damaged.
- **Alphabetize** (the sort button) renames files to match their titles, because MCC sorts by file name. It shows every rename first, can be
  undone, and can run by itself. Your own Built-in files get `zz` in front, so MCC's own maps and gametypes come first.
- **Playlists:** click **In MCC now** to change what MCC plays, or make your own and choose **Make Current in MCC**. While MCC is open, changes
  wait and go in when it closes. **Fix Renamed Files** repairs entries lost to renames.

## With an AI

VS Code's own chat gets the tools by itself. For Claude Code and others in another folder, run **Reach: Set Up AI Access for This Folder**.

## Project files

A project is a small `<name>.reach.json` file next to the script:

```json
{
  "variant": "base/My Gametype.bin",
  "script": "my_gametype.rvt",
  "settings": "My Gametype.reach-settings.json",
  "output": "My Gametype.bin",
  "inline_ifs": false
}
```

`variant` is what builds start from and `output` is what they save. `inline_ifs` is the compiler's "inline if-blocks" option, which decides
whether some large scripts fit; leave it out to use ReachVariantTool's own setting. The settings file takes `//` comments, and gets suggestions
and checking of its own.

## Options

| Setting | Default | |
|---|---|---|
| `reachWorkshop.toolsFolder` | (found automatically) | The folder you put Reach Workshop in. |
| `reachWorkshop.python` | (Reach Workshop's own) | The full path of another Python (3.10 or newer) to use. |
| `reachWorkshop.haloMapStudio` | (found automatically) | Halo Map Studio's folder. |
| `reachWorkshop.checkOnSave` | `true` | Test compile scripts when you save them. |
| `reachWorkshop.sounds` | `true` | Quiet sounds when a build finishes, reaches MCC or fails. |
| `reachWorkshop.detectMegaloInLua` | `true` | Open `.lua` files that contain Megalo as Megalo. |
| `reachWorkshop.inlineIfs` | `null` | "Inline if-blocks" for projects that don't set it. |
| `reachWorkshop.excludeFolders` | `build`, `dist`, `node_modules`… | Folder names left out of the lists. |
| `reachWorkshop.autoAlphabetize` | `null` (asks once) | Keep file names matching titles. |
| `reachWorkshop.alphabetizeFolders` | all four | Which folders Alphabetize covers. |
| `reachWorkshop.officialFirst` | `true` | Alphabetize puts `zz` in front of your own Built-in files' names, so MCC's own maps and gametypes come first. |
| `reachWorkshop.defaultGametype` | `slayer_054.bin` | What **Default settings** copies for a new gametype. |

## Credits

- [ReachVariantTool](https://github.com/DavidJCobb/ReachVariantEditor) by DavidJCobb: the compiler, decompiler and file format.
- Hot reload follows the approach of [Universal Gametype Editor](https://github.com/Sopitive/UniversalGametypeEditor) by Sopitive.
- Title and description editing follows the MCC Map/Gametype String Editor by JoeCuddlefish.
- Map contents are read by `hms-mvar.js` from [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) by Sopitive, included unchanged in `lib/vendor/hms-mvar` under the PolyForm Noncommercial License 1.0.0 (its `LICENSE.md` is there too). Required Notice: Copyright (c) 2026 Sopitive — Halo Map Studio. Noncommercial use only; commercial use requires a license from the copyright holder (see COMMERCIAL-LICENSE.md).
