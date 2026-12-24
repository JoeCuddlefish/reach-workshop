# Reach Workshop

**Make Halo: Reach custom gametypes for MCC in VS Code: write the script, change any setting, and hot reload it into your running game.**
It makes Forge maps and playlists too, and an AI can use the same tools.

> **Beta.** It works and it backs up your files, but expect rough edges. Please [report problems](https://github.com/JoeCuddlefish/reach-workshop/issues).

[![Watch the tutorial on YouTube: install Reach Workshop, make a gametype, and hot reload it into the game](docs/images/video.jpg)](https://youtu.be/HHzZNy9ov6o)

| Write scripts, with suggestions and help | Change every gametype setting |
|---|---|
| ![A gametype project in VS Code: its script, settings and gametype files on the left, and suggestions while typing the script](docs/images/script-editor.png) | ![The settings form in VS Code, showing King of the Hill's General page](docs/images/settings-form.png) |

A gametype is a `.bin` file with two things in it: its settings, and a script with the rules. Reach Workshop keeps both as files in a project in
VS Code. Edit them, press **F5**, and it builds the gametype and sends it to your game.

## What it does

- **Gametypes:** start from any gametype or from default settings, change any setting, and write scripts with suggestions and errors by line. Then
  compile and hot reload to test it in your game right away, without leaving the match.
- **Projects:** a script, its settings and the gametype they build, kept together. Already have `.lua` scripts? Add their folder and link them.
- **Organizing:** retitle, rename and sort gametypes and maps, repair damaged ones, set up playlists, and go back to any earlier build.
- **Maps:** see what's on a map, check that it has what your gametype needs, and make new ones.

There are two ways to use it: the **Reach Workshop extension** for VS Code, and **35 tools for AI apps** (an MCP server). Both do the same work
underneath, so you can switch between them.

## What you need

| | | |
|---|---|---|
| Windows 10 or 11 | Required | |
| Halo: The Master Chief Collection, with Halo: Reach | Required | Tested with the Steam version |
| [VS Code](https://code.visualstudio.com) | To use it by hand | Setup installs the extension |
| [Python](https://www.python.org/downloads/) 3.10 or newer | Required | Setup offers to install it |
| [ReachVariantTool](https://github.com/JoeCuddlefish/ReachVariantEditor/releases), the build with hot reload | Required | Setup downloads it |
| [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) | For making maps, and pictures of them | Setup downloads it |
| An AI app that can use MCP tools, such as [Claude Code](https://claude.com/claude-code) | To use it with AI | |

## Set it up

1. Download **ReachWorkshop.zip** from the [newest release](https://github.com/JoeCuddlefish/reach-workshop/releases) and extract it somewhere you'll keep it.
2. Double-click **`setup.cmd`** in that folder. It shows what's ready and what's missing, and asks once before downloading anything.
3. Double-click **Reach Workshop** (the file with the VS Code icon) in that folder, then click the Reach icon. Or open the folder in your AI app.

**To update later,** click **Update** when VS Code says there's a new version, or double-click `setup.cmd` again. It offers the new version when there is one, and your own files stay.

Setting it up without `setup.cmd`, other AI apps, and fixes for common problems: **[docs/setup.md](docs/setup.md)**.

## Use it

### In VS Code

1. Double-click **Reach Workshop** in its folder, then click the Reach icon on the left. A short guide opens.
2. Add a folder for your scripts. An empty one is fine. That file remembers it: double-click it next time, and everything is back.
3. Click **New Project from a Gametype** and pick one to start from, such as Slayer. Or link a script you already have.
4. Edit the script and the settings, then click **Build and Hot Reload**, or press **F5**.

Your maps, playlists and backups are in the same sidebar. More in the [extension's guide](vscode/reach-workshop/README.md).

### See a change in a running game

1. Start MCC with Easy Anti-Cheat off, and start a custom game with your gametype.
2. Press **F5** in VS Code, or ask the AI to hot reload it.
3. In the game: pause menu → **Load Game Variant** → **OK**.

### With AI

Open the folder in Claude Code and say what you want. It finds the tools and [its guide](AGENTS.md) by itself. For example:

- *"Make King of the Hill where the hill moves every 30 seconds, and a small map to test it on."*
- *"Make a Slayer variant to 25 kills where everyone has a jetpack, and put it in my game."*
- *"Here's my script. Why won't it compile?"*
- *"My gametype needs an object labeled `goal` for each team. Does this map have that?"*

It writes the script, fixes its own compile errors, and puts the gametype in your game. You play it, say what to change, and hot reload.

**You decide what a gametype or map needs.** If you know which labels, spawn sequences, teams or zones your gametype uses, say so. If you
don't, the AI can read them from the script.

### Maps

Click a map in the sidebar to see what's on it, get a picture of it without starting the game, or check it with a gametype. To move things around
in 3D, open it in Halo Map Studio from there.

An AI can also build one from a description. This is **Ringfall**, 620 objects on Forge World:

> *"Build a giant Halo ring standing in the lagoon on Forge World. Put a Forerunner citadel in the middle, with a spiral bridge up the tower and
> floating islands around it. Fill the sky with Pelicans and Sabres fighting Phantoms. Use at least 500 objects, and make it work for King of the
> Hill and Slayer."*

![Ringfall: a huge Halo ring over Forge World's lagoon with a Forerunner tower inside it, ships fighting around it, and Forge World's own Halo ring in the sky](docs/images/map-picture.jpg)

![Ringfall's main deck, with the spiral bridge, light columns, a few of the floating islands, and the waterfall behind](docs/images/map-deck.jpg)

The AI placed everything, took pictures of it, and fixed what looked wrong over a few rounds. The pictures are from Halo Map Studio.

## Is it safe?

- It only works on files. It never reads or changes the game's memory.
- It's for **offline play with Easy Anti-Cheat off**. Hot reload refuses to run while MCC is open with Easy Anti-Cheat.
- MCC's own files can't be changed, and everything else is backed up before it's replaced. You can undo any of it.
- Nothing is uploaded. An AI app does send what it reads to the company that runs it, as with any other file you show it.

## More

| | |
|---|---|
| [The extension's guide](vscode/reach-workshop/README.md) | Everything in VS Code: projects, scripts, settings, maps and playlists |
| [docs/setup.md](docs/setup.md) | Setting up, other AI apps, options, common problems |
| [FEATURES.md](FEATURES.md) | Everything it can do, and what's not done yet |
| [docs/how-it-works.md](docs/how-it-works.md) | How the parts fit together, building from source, tests |
| [THIRD-PARTY.md](THIRD-PARTY.md) | Whose work this is built on |

## For AI agents

Start with **[AGENTS.md](AGENTS.md)**: which tool does what, the steps for a gametype and for a map, and where to look things up. It links to:

- [rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs): the whole script language and function reference, made for AI, with 29 commented gametypes
- [docs/ai-notes.md](docs/ai-notes.md): what usually goes wrong, and what fixes it
- [docs/map-boundaries.md](docs/map-boundaries.md) and [docs/forge-pieces.md](docs/forge-pieces.md): each map's limits, and exact sizes of the building pieces
- [docs/tools.md](docs/tools.md): every tool, one line each

**Want to write Megalo the way Bungie did?** Get [MegaloEvolved](https://github.com/craftycodie/MegaloEvolved), an editor for the official `.txt`
format of the Halo: Reach Editing Kit. Reach Workshop uses ReachVariantTool's language instead, and doesn't open those scripts.

## Credits and license

Built on [ReachVariantTool](https://github.com/DavidJCobb/ReachVariantEditor) by DavidJCobb, and on [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio) and
[Universal Gametype Editor](https://github.com/Sopitive/UniversalGametypeEditor) by Sopitive. None of them made or support this project, so please report problems here.

Free for noncommercial use: [PolyForm Noncommercial 1.0.0](LICENSE.md). Not affiliated with or endorsed by Microsoft or Halo Studios. Halo is a
trademark of the Microsoft group of companies.
