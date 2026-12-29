# Setting up

Most people only need `setup.cmd`: double-click it, and press Enter when it asks. This page is for the rest.

`setup.cmd --check` shows what's ready and whether there's a newer version, and changes nothing. Running setup again is always fine.

## What setup gets

Everything goes inside this folder, so deleting the folder removes it. Only the VS Code extension is installed elsewhere, and
`AppData\LocalLow\Reach Workshop` has a note that tells it where this folder is.

| What | Where it goes | Needed for |
|---|---|---|
| [ReachVariantTool v2.3.4-hotreload.3](https://github.com/JoeCuddlefish/ReachVariantEditor/releases/tag/v2.3.4-hotreload.3) | `build\rvt` | Everything with gametypes. The official ReachVariantTool doesn't have the command line this uses. |
| Reach Workshop extension | VS Code | Using it in VS Code |
| [Halo Map Studio 1.8.0](https://github.com/Sopitive/HaloMapStudio/releases/tag/v1.8.0) | `Halo Map Studio` | Adding objects to maps, object names, map pictures |
| [rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs) | `rvt-ai-docs` | AI looking up script functions without the internet |

Reach Workshop itself is one program, `build\reach-workshop.exe`. It's in ReachWorkshop.zip, and `setup.cmd` downloads it if it isn't there. It needs
nothing else on your PC.

To do it yourself: extract ReachVariantTool's zip and Halo Map Studio's zip so that `build\rvt\ReachVariantTool.exe` and `Halo Map Studio\hms-app.exe` exist. For the extension,
download the `.vsix` from the [latest release](https://github.com/JoeCuddlefish/reach-workshop/releases), then in VS Code open Extensions → **…** → **Install from VSIX…**.

## VS Code

Double-click **Reach Workshop** (`Reach Workshop.code-workspace`, made by setup) in this folder, then click the Reach icon on the left. Your own scripts
can be in any folder: add it with **Add Folder to Workspace**. The file remembers every folder you add, so it opens them all again next time. In VS Code,
**File > Open Workspace from File…** does the same.

If you opened VS Code another way, save your folders once with **File > Save Workspace As…**. Without that, VS Code forgets them when you open another folder.

If you installed VS Code after running setup, run setup again to get the extension.

## Connect an AI app

**Claude Code, in this folder:** open the folder and allow the `rvt` server when it asks. That's all.

**Claude Code, in every folder:** say yes when setup asks, or run this once with your own path.

```powershell
claude mcp add --scope user rvt -- "C:\Reach Workshop\build\reach-workshop.exe"
```

**VS Code's own chat:** it gets the tools from the extension.

**Other apps that use MCP:** add a local (stdio) server. Many apps take this form:

```json
{
  "mcpServers": {
    "rvt": {
      "command": "C:\\Reach Workshop\\build\\reach-workshop.exe",
      "args": []
    }
  }
}
```

Before 0.5.0 this was Python with `rvt_mcp_server.py`. An app that's still set up that way goes on working as long as that Python is there. Setup
switches the apps it knows; in others, change it to the above.

Outside this folder, the AI is told where [AGENTS.md](../AGENTS.md) is, but it may need permission to read it.

## Common problems

| What you see | What to do |
|---|---|
| Windows warns about `setup.cmd`. | That's because it was downloaded. Read it first if you like (it's short), then choose **More info** → **Run anyway**. |
| "Reach Workshop's program is not here yet", or VS Code says it isn't in its folder | Run `setup.cmd` and press Enter: it downloads it. If that doesn't work, or your antivirus removed it, get [ReachWorkshop.zip](https://github.com/JoeCuddlefish/reach-workshop/releases), which has it in `build`. |
| "The tools server stopped (exit code 9009)" | That's version 0.4.7 or older without Python on your PC's PATH. Run `setup.cmd` to update. |
| MCC isn't found. | Set `MCC_INSTALL` (below) to the folder that has `haloreach` in it. |
| Saved gametypes aren't found. | Save any gametype in Halo: Reach once. MCC makes the folder then. |
| ReachVariantTool is there but doesn't start. | Install the [Microsoft Visual C++ runtime](https://aka.ms/vs/17/release/vc_redist.x64.exe). |
| The AI doesn't have the tools. | Restart the AI app, or reconnect its `rvt` server. It only reads the list when it starts. |
| A new map or gametype isn't in the game. | Built-in ones show up when you leave the menu and come back. Saved ones need MCC to restart. |
| "There's no map on … here to start from" | Open that map in Forge and save it once. It can be empty. |
| Load Game Variant isn't in the pause menu. | Start MCC with Easy Anti-Cheat off, and be in a custom game that uses the gametype. |
| MCC says a hot reload "contains bad data". | Version 0.4.8 and older could do that when a gametype was more than about 95% full. Run `setup.cmd` to update. |
| My folders are gone from VS Code. | Your files are safe, only the list is gone. Double-click **Reach Workshop** in its folder, and add the ones that are missing. |
| VS Code says it can't find the Reach Workshop folder. | Run `setup.cmd` again, for example after moving the folder. Or click **Choose Folder…** and pick this folder. |

## Options

Set these as environment variables if the defaults don't suit you.

| Variable | Default | |
|---|---|---|
| `MCC_INSTALL` | Found through Steam or the Xbox app | MCC's folder |
| `RVT_EXE` | `build\rvt\ReachVariantTool.exe` | ReachVariantTool |
| `REACH_HALO_MAP_STUDIO` | `Halo Map Studio`, in or next to this folder | Halo Map Studio's folder |
| `REACH_EDITING_KIT` | `HREK` in any Steam library | The Halo: Reach Editing Kit, if you have it. Lets AI look things up in Bungie's scripts. |
| `RVT_MCP_WORKSPACE` | `workspace` | Where new gametypes and maps go if you don't say |
| `RVT_MCP_BACKUP_DIR` | `backups` | Where backups go |

## Updating

When there's a new version, VS Code tells you once a day until you have it: click **Update**. Or double-click `setup.cmd`. Then press Enter when it offers the new version. It downloads the [latest release](https://github.com/JoeCuddlefish/reach-workshop/releases),
replaces Reach Workshop's own files, and updates the VS Code extension and the script reference. Then reload VS Code and start a new AI chat.

- Your gametypes, scripts, `workspace` and `backups` stay as they are. Files it replaces are copied to `backups` first, in case you had changed one.
- If the update can't finish, everything is put back.
- In a Git copy, it leaves the files alone: use `git pull`, then run setup.
- VS Code asks GitHub for the list of releases at most once a day, and sends nothing about you. To turn it off: `reachWorkshop.checkForUpdates`.
- **From 0.3.0 or older**, get the new version once by hand, because those versions can't update themselves: download
  [ReachWorkshop.zip](https://github.com/JoeCuddlefish/reach-workshop/releases), extract it to a new folder, and run its `setup.cmd`.

### An old copy in another folder

When setup finds one, it asks once, then:

- switches VS Code, Claude Code, Claude Desktop and Cursor from the old copy to this one, if they used it. Their settings are backed up first.
- copies the old copy's backups here, so you can still restore them.
- tells you what's yours in the old folder. It never deletes that folder: move out what you want to keep, then delete it yourself.

`setup.cmd --check` shows what it found and changes nothing. It leaves Git copies alone.

## Without AI or VS Code

Compile a script into a gametype and send it to the game:

```powershell
tools\compile-hot-reload.cmd "My Gametype.bin" "my_gametype.rvt"
```

Options: `--dst out.bin`, `--settings changes.json` (can be repeated), `--inline-ifs on|off`, `--no-hot-reload`.
