# Reach Workshop

**Make Halo: Reach custom gametypes and Forge maps for MCC by telling an AI what you want, or by hand in VS Code.**

> **Beta.** It works and it backs up your files, but expect rough edges. Please [report problems](https://github.com/JoeCuddlefish/reach-workshop/issues).

You say *"Make King of the Hill where the hill moves every 30 seconds, and a small map to test it on."* The AI writes the script, fixes
its own compile errors, builds the map, checks that the two fit together, and puts both in your game. You play it, say what to change, and
hot reload the gametype without leaving the match.

| A map made by AI, checked before anyone loads it | Every gametype setting, in VS Code |
|---|---|
| ![A Forge World clearing with three hill markers, six spawn points and a floating block](docs/images/map-picture.jpg) | ![The settings form in VS Code, showing King of the Hill's General page](docs/images/settings-form.png) |

## What it does

- **Gametypes:** create them, change any setting, write and compile scripts, and see errors by line.
- **Maps:** build a Forge map from nothing or change one: objects, labels, spawn sequences, teams, zones and physics.
- **Testing:** hot reload a gametype into a running custom game, and check that a map has what a gametype needs.
- **Organizing:** retitle, rename and sort maps and gametypes, repair damaged ones, and set up playlists.

There are two ways in: **35 tools for AI apps** (an MCP server), and the **Reach Workshop extension** for VS Code, which runs on the same tools.

## What you need

| | | |
|---|---|---|
| Windows 10 or 11 | Required | |
| Halo: The Master Chief Collection, with Halo: Reach | Required | Tested with the Steam version |
| [Python](https://www.python.org/downloads/) 3.10 or newer | Required | Setup offers to install it |
| [ReachVariantTool](https://github.com/JoeCuddlefish/ReachVariantEditor/releases), the build with hot reload | Required | Setup downloads it |
| [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) | For making maps | Setup downloads it |
| An AI app that can use MCP tools, such as [Claude Code](https://claude.com/claude-code) | To use it with AI | |
| [VS Code](https://code.visualstudio.com) | To use it by hand | Setup installs the extension |

## Set it up

1. Download **ReachWorkshop.zip** from the [newest release](https://github.com/JoeCuddlefish/reach-workshop/releases) and extract it somewhere you'll keep it.
2. Double-click **`setup.cmd`** in that folder. It shows what's ready and what's missing, and asks once before downloading anything.
3. Open the folder in your AI app or in VS Code.

**To update later,** double-click `setup.cmd` again. It offers the new version when there is one, and your own files stay.

Other AI apps, doing it by hand, and fixes for common problems: **[docs/setup.md](docs/setup.md)**.

## Use it

### With AI

Open this folder in Claude Code and say what you want. It finds the tools and [its guide](AGENTS.md) by itself. For example:

- *"Make a Slayer variant to 25 kills where everyone has a jetpack, and put it in my game."*
- *"Here's my script. Why won't it compile?"*
- *"Make an empty Forge World map with 4 spawns and 3 hills, to test my gametype."*
- *"My gametype needs an object labeled `goal` for each team. Does this map have that?"*
- *"Sort my saved maps and gametypes by title."*

**You decide what a gametype or map needs.** If you know which labels, spawn sequences, teams or zones your gametype uses, say so. If you
don't, the AI can read them from the script.

### In VS Code

Open the folder, then click the Reach icon on the left. Your gametypes, maps, playlists and backups are there. Right-click one to see what
you can do with it. More in the [extension's guide](vscode/reach-workshop/README.md).

### See a change in a running game

1. Start MCC with Easy Anti-Cheat off, and start a custom game with your gametype.
2. Ask the AI to hot reload it, or press **F5** in the script.
3. In the game: pause menu → **Hot Reload** → **OK**.

## Is it safe?

- It only works on files. It never reads or changes the game's memory.
- It's for **offline play with Easy Anti-Cheat off**. Hot reload refuses to run while MCC is open with Easy Anti-Cheat.
- MCC's own files can't be changed, and everything else is backed up before it's replaced. You can undo any of it.
- Nothing is uploaded. An AI app does send what it reads to the company that runs it, as with any other file you show it.

## For AI agents

Start with **[AGENTS.md](AGENTS.md)**: which tool does what, the steps for a gametype and for a map, and where to look things up. It links to:

- [rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs): the whole script language and function reference, made for AI, with 29 commented gametypes
- [docs/ai-notes.md](docs/ai-notes.md): what usually goes wrong, and what fixes it
- [docs/tools.md](docs/tools.md): every tool, one line each

## More

| | |
|---|---|
| [docs/setup.md](docs/setup.md) | Setting up, other AI apps, options, common problems |
| [FEATURES.md](FEATURES.md) | Everything it can do, and what's not done yet |
| [docs/how-it-works.md](docs/how-it-works.md) | How the parts fit together, building from source, tests |
| [THIRD-PARTY.md](THIRD-PARTY.md) | Whose work this is built on |

**Want to write Megalo the way Bungie did?** Get [MegaloEvolved](https://github.com/craftycodie/MegaloEvolved), an editor for the official `.txt`
format of the Halo: Reach Editing Kit. Reach Workshop uses ReachVariantTool's language instead, and doesn't open those scripts.

## Credits and license

Built on [ReachVariantTool](https://github.com/DavidJCobb/ReachVariantEditor) by DavidJCobb, and on [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) and
[Universal Gametype Editor](https://github.com/Sopitive/UniversalGametypeEditor) by Sopitive. None of them made or support this project, so please report problems here.

Free for noncommercial use: [PolyForm Noncommercial 1.0.0](LICENSE.md). Not affiliated with or endorsed by Microsoft or Halo Studios. Halo is a
trademark of the Microsoft group of companies.
