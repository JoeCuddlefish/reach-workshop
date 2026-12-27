# How it works

For people who want to change Reach Workshop, or check what it does to their files.

```mermaid
flowchart LR
  VS[VS Code extension<br/>vscode/reach-workshop] --> S[MCP server<br/>mcp/rvt_mcp]
  AI[AI app] --> S
  S -->|gametypes| RVT[ReachVariantTool<br/>no window]
  S -->|names, ground, pictures| HMS[Halo Map Studio<br/>no window]
  S -->|reads and writes| F[(MCC's map, gametype,<br/>playlist and hot reload files)]
```

The extension is a client of the same server an AI uses, so both get the same results, backups and refusals. Nothing touches the running game.

| File in `mcp/rvt_mcp` | What it does |
|---|---|
| `tools.py` | Every tool: its name, description, arguments and checks |
| `protocol.py`, `__main__.py` | The MCP server itself, and the command line |
| `config.py` | Where MCC, ReachVariantTool and the other folders are |
| `rvt.py` | Runs ReachVariantTool and reads its report |
| `bungie.py` | Searches Bungie's scripts in the user's Editing Kit |
| `script_fit.py` | Works out what a script needs from its gametype |
| `projects.py` | Writes project files, and adds folders to VS Code |
| `hotreload.py` | Converts a gametype to the file that MCC hot reloads |
| `mapfile.py` | Reads and writes map files, bit by bit |
| `map_edit.py` | The map tools' rules: finding, changing and checking objects |
| `mapstudio.py` | Runs Halo Map Studio for names, ground height and pictures |
| `basemap.py` | Reads a base map's barrier, kill volumes and safe zones from the game's `.map` file |
| `mcc_strings.py`, `playlists.py`, `mccopen.py`, `backups.py` | Titles and repairs, playlists, backups |

## Gametypes

ReachVariantTool does all of the reading, compiling and saving, through the command line in
[this build](https://github.com/JoeCuddlefish/ReachVariantEditor/tree/headless-json-cli): `--headless`, `--import-json`, `--export-json`,
`--recompile`, `--decompile`, `--inline-ifs`, `--report`, `--describe-json` and `--hot-reload`. It's the official v2.3.4 plus these additions and one
bug fix ([reported upstream](https://github.com/DavidJCobb/ReachVariantEditor/issues/34)).

The settings JSON holds everything that isn't script. Starting from stock Slayer, importing a large gametype's settings and compiling its
script gives a file that is identical to the original, byte for byte (`tools/tests/mcp_reproduce_reference.py`).

**The compiler option that changes output.** ReachVariantTool's Options window has an "inline if-blocks" setting, and it changes the compiled
bytes. A large script can fit the 1024-action limit with it one way and not the other. The tools use the saved setting unless given `inline_ifs`,
and every result says which was used.

## Hot reload

It works the way [Universal Gametype Editor](https://github.com/Sopitive/UniversalGametypeEditor) does: the gametype is converted to a bare `.mglo`
file in `%USERPROFILE%\AppData\LocalLow\MCC\Temporary\HaloReach\HotReload`, and MCC reads it when the player picks Load Game Variant and OK. It refuses while MCC
and Easy Anti-Cheat are both running.

MCC says the file "contains bad data" when it's over 20,480 bytes, or when the gametype needs even one bit more than the file has. Universal
Gametype Editor always sends 19,222 bytes, which is too few for a gametype that's more than about 95% full. Those are sent whole.

## Titles

A title is stored twice: in the file's header, and packed into the data block as big-endian UTF-16. `mcc_set_strings` writes both by position and
shifts the rest inside the block, so the file's size never changes. Older String Editor versions could move the end of the file instead. MCC may
stop showing such a file; `mcc_repair_file` puts the end back.

## Maps

`mapfile.py` reads a `.mvar` completely and writes back whatever wasn't changed bit for bit. After every save it reads the file again and
compares. The format's details, and what the game cares about, are in [ai-notes.md](ai-notes.md#how-map-files-work).

## Build ReachVariantTool yourself

You need Visual Studio 2022 with C++, CMake, Ninja, and Qt 6.11 for MSVC in `deps\Qt`.

```powershell
git clone -b headless-json-cli https://github.com/JoeCuddlefish/ReachVariantEditor src/rvt
```

```powershell
tools\build-rvt.cmd
```

## Tests

They work on copies in a temp folder, and need MCC, what setup downloads, and a normal Python 3.10 or newer. Set `REACH_PYTHON` to `build\python\python.exe` to run the server on setup's own. The last two take files of yours; each file's first lines say how to run it.

| Run | What it checks |
|---|---|
| `python tools\tests\test_maps.py` | Every map in your MCC folders saves back unchanged, Halo Map Studio's decoder agrees on every object, each base map's barrier, kill volumes and safe zones can be read, and each map tool works |
| `python tools\tests\test_setup.py` | `setup.cmd`: getting Python, updating, what it replaces, keeps and backs up, and downloads that are damaged or incomplete |
| `python tools\tests\test_bungie.py` | Searching Bungie's scripts, with a made-up Editing Kit |
| `python tools\tests\test_playlists.py` | Playlist changes wait while MCC is open, and go in when it closes |
| `python tools\tests\test_projects.py` | Making and linking projects, what they refuse to replace, and the command that adds a folder to VS Code |
| `python tools\tests\test_hot_reload.py` | The hot reload file is complete, also when a gametype is nearly full |
| `node vscode\reach-workshop\test\unit.js` | The extension's own parts, against the real server |
| `node vscode\reach-workshop\test\run-integration.js` | The extension inside a separate, throwaway VS Code |
| `tools\tests\roundtrip_json.py` | Settings survive export and import, for a folder of gametypes |
| `tools\tests\mcp_reproduce_reference.py` | Rebuilds a gametype from stock Slayer and compares the bytes |

To package the extension: `python vscode\reach-workshop\scripts\package.py`.

A release has two files: the `.vsix`, and `ReachWorkshop.zip`, which people download to set it up. Make the zip from the release's commit:
`git archive --format=zip --prefix="Reach Workshop/" -o vscode/reach-workshop/dist/ReachWorkshop.zip HEAD`. Updates use GitHub's own source zip.
