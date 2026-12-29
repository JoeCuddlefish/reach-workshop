# How it works

For people who want to change Reach Workshop, or check what it does to their files.

```mermaid
flowchart LR
  VS[VS Code extension<br/>vscode/reach-workshop] --> S[MCP server<br/>build/reach-workshop.exe]
  AI[AI app] --> S
  S -->|gametypes| RVT[ReachVariantTool<br/>no window]
  S -->|names, ground, pictures| HMS[Halo Map Studio<br/>no window]
  S -->|reads and writes| F[(MCC's map, gametype,<br/>playlist and hot reload files)]
```

The extension is a client of the same server an AI uses, so both get the same results, backups and refusals. Nothing touches the running game.

The server is one program, written in Rust, with nothing to install next to it. Setup, the command line and packaging the extension are in it too.

| File in `mcp/src` | What it does |
|---|---|
| `tools/tools.json` | Every tool's name, description and arguments, as an AI app gets them |
| `tools/*.rs` | What each tool does, and its checks |
| `protocol.rs`, `main.rs` | The MCP server itself, and the command line |
| `setup.rs`, `package.rs` | What `setup.cmd` runs: checking, downloading, updating and switching apps; and making the extension's file |
| `config.rs` | Where MCC, ReachVariantTool and the other folders are |
| `rvt.rs` | Runs ReachVariantTool and reads its report |
| `bungie.rs` | Searches Bungie's scripts in the user's Editing Kit |
| `script_fit.rs` | Works out what a script needs from its gametype |
| `projects.rs` | Writes project files, and adds folders to VS Code |
| `old_settings.rs` | Updates settings files from before 0.5.1 when they're built |
| `hotreload.rs` | Converts a gametype to the file that MCC hot reloads |
| `mapfile.rs`, `bits.rs` | Reads and writes map files, bit by bit |
| `map_edit.rs` | The map tools' rules: finding, changing and checking objects |
| `mapstudio.rs` | Runs Halo Map Studio for names, ground height and pictures |
| `basemap.rs`, `geometry.rs` | Reads a base map's barrier, kill volumes and safe zones from the game's `.map` file |
| `mcc_strings.rs`, `playlists.rs`, `mccopen.rs`, `backups.rs` | Titles and repairs, playlists, backups |

It ran on Python before 0.5.0. What's left of that is small: `mcp/rvt_mcp_server.py` and `tools/setup.py` start the program for old settings and old
versions, and `mcp/rvt_mcp` lets people's own Python scripts call the tools.

## Gametypes

ReachVariantTool does all of the reading, compiling and saving, through the command line in
[this build](https://github.com/JoeCuddlefish/ReachVariantEditor/tree/headless-json-cli): `--headless`, `--import-json`, `--export-json`,
`--recompile`, `--decompile`, `--inline-ifs`, `--report`, `--describe-json` and `--hot-reload`. It's the official v2.3.4 plus these additions and one
bug fix ([reported upstream](https://github.com/DavidJCobb/ReachVariantEditor/issues/34)).

The settings JSON holds everything that isn't script. Starting from stock Slayer, importing a large gametype's settings and compiling its
script gives a file that is identical to the original, byte for byte (`tools/tests/mcp_reproduce_reference.py`).

**Settings files have a version.** Up to 0.5.0 (`format_version` 1), the names of a stat's `sort_order` were one step off: "descending" was saved as
Ignored. ReachVariantTool still reads those files the old way, so a gametype stays the same. A build then puts the right names in the file, backs it up
first, and says so in `settings_note`. A file without a version is read with the right names.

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

`mapfile.rs` reads a `.mvar` completely and writes back whatever wasn't changed bit for bit. After every save it reads the file again and
compares. The format's details, and what the game cares about, are in [ai-notes.md](ai-notes.md#how-map-files-work).

## Build the server yourself

You need [Rust](https://rustup.rs) and Visual Studio 2022 with C++. In `mcp`:

```powershell
cargo build --release
```

Then `mcp\target\release\reach-workshop.exe setup` puts it in `build`, where VS Code and AI apps start it.

## Build ReachVariantTool yourself

You need Visual Studio 2022 with C++, CMake, Ninja, and Qt 6.11 for MSVC in `deps\Qt`.

```powershell
git clone -b headless-json-cli https://github.com/JoeCuddlefish/ReachVariantEditor src/rvt
```

```powershell
tools\build-rvt.cmd
```

Setup gets it from the release that `RVT` in `mcp/src/setup.rs` names, with its checksum. People who have an older one only get a new one if
`rvt_problem` there can tell them apart. It does that by the `format_version` in `--describe-json`.

## Tests

They work on copies in a temp folder, and need MCC, what setup downloads, Python 3.12 or newer, and Node. They test the last `cargo build --release`, or
else the program in `build`. To test another one, set `REACH_SERVER` to it. The last two take files of yours; each file's first lines say how to run it.

| Run | What it checks |
|---|---|
| `cargo clippy --locked --all-targets` in `mcp` | Risky or sloppy Rust. It takes a few seconds and needs none of the above. Before every commit that changes Rust code |
| `cargo test` in `mcp` | Each part by itself. Every map in your MCC folders saves back unchanged, Halo Map Studio's decoder agrees on every object, and each base map's barrier, kill volumes and safe zones can be read |
| `python tools\tests\compare_with_python.py` | About 750 calls give the same answers and leave the same files, byte for byte, as 0.4.9, the last version in Python. For changes that aren't meant to change anything |
| `python tools\tests\test_maps.py` | Each map tool |
| `python tools\tests\test_setup.py` | `setup.cmd`: getting the program, updating (also from versions that ran on Python), what it replaces, keeps and backs up, and downloads that are damaged or incomplete |
| `python tools\tests\test_own_scripts.py` | What people's own Python scripts can use |
| `python tools\tests\test_bungie.py` | Searching Bungie's scripts, with a made-up Editing Kit |
| `python tools\tests\test_playlists.py` | Playlist changes wait while MCC is open, and go in when it closes |
| `python tools\tests\test_projects.py` | Making and linking projects, what they refuse to replace, earlier builds, and authors |
| `python tools\tests\test_hot_reload.py` | The hot reload file is complete, also when a gametype is nearly full |
| `node vscode\reach-workshop\test\unit.js` | The extension's own parts, against the real server |
| `node vscode\reach-workshop\test\run-integration.js` | The extension inside a separate, throwaway VS Code |
| `tools\tests\roundtrip_json.py` | Settings survive export and import, for a folder of gametypes |
| `tools\tests\mcp_reproduce_reference.py` | Rebuilds a gametype from stock Slayer and compares the bytes |

To package the extension: `build\reach-workshop.exe package`.

## Make a release

1. Put the new version in `mcp/Cargo.toml`, `mcp/rvt_mcp/__init__.py` and `vscode/reach-workshop/package.json` (twice).
2. `python tools\release.py build` builds the program and puts its version, address and checksum in `setup.cmd`. Commit.
3. `python tools\release.py pack` makes the release's three files from that commit, in `build\release`.

All three are needed, on a tag named `v` + the version + `-beta.1`:

- `ReachWorkshop.zip` is what people download, and what an update gets.
- `reach-workshop.exe` is what `setup.cmd` gets when it isn't there: in a Git copy, and when a version before 0.5.0 updates, which gets GitHub's own zip.
- The `.vsix` is for installing the extension by hand.
