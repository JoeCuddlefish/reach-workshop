# Other people's work in Reach Workshop

Thank you to everyone here. None of them made or support Reach Workshop.

## Included in this repository

| Work | By | License | Where it is |
|---|---|---|---|
| [Halo Map Studio](https://github.com/Sopitive/HaloMapStudio): `hms-mvar.classic.js`, unchanged | Sopitive | [PolyForm Noncommercial 1.0.0](vscode/reach-workshop/lib/vendor/hms-mvar/LICENSE.md) | `vscode/reach-workshop/lib/vendor/hms-mvar` |
| Halo Map Studio: the Reach map format, learned from its source | Sopitive | PolyForm Noncommercial 1.0.0 | `mcp/src/mapfile.rs` is based on it |
| [ReachVariantTool](https://github.com/DavidJCobb/ReachVariantEditor): its description of the settings, and its lists of names | DavidJCobb | GPL-3.0 | `vscode/reach-workshop/schemas`, `vscode/reach-workshop/lib/rvtNames.js` |
| ReachVariantTool's script documentation, by way of [rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs) | DavidJCobb | CC0 | `vscode/reach-workshop/lib/megalo-api.json` |
| Gametype icons from Halo: Reach, as shown in ReachVariantTool | Microsoft | [Game Content Usage Rules](https://www.xbox.com/en-US/developers/rules) | `vscode/reach-workshop/media/gametype-icons` |
| [MCC Map & Gametype String Editor](https://github.com/JoeCuddlefish/MCC-Map-Gametype-String-Editor): title rules and the protected file list | JoeCuddlefish | MIT | `mcp/src/mcc_strings.rs`, `protected_files.json` |
| Rust libraries: regex, serde_json, flate2 with zlib, and others | Their authors | MIT, zlib and others: all of them in [LICENSES.txt](mcp/LICENSES.txt) | Inside `reach-workshop.exe` |

Required Notice: Copyright (c) 2026 Sopitive - Halo Map Studio. Noncommercial use only; commercial use requires a license from the copyright
holder (see COMMERCIAL-LICENSE.md in https://github.com/Sopitive/HaloMapStudio).

## Followed, not included

[Universal Gametype Editor](https://github.com/Sopitive/UniversalGametypeEditor) by Sopitive worked out how MCC's file-based hot reload can be
used. `mcp/src/hotreload.rs` makes the same file with its own code.

## Downloaded by setup, not included

| Program | By | License |
|---|---|---|
| [ReachVariantTool, build with hot reload](https://github.com/JoeCuddlefish/ReachVariantEditor/tree/headless-json-cli) | DavidJCobb, with additions by JoeCuddlefish | GPL-3.0 |
| Halo Map Studio | Sopitive | PolyForm Noncommercial 1.0.0 |
| [rvt-ai-docs](https://github.com/JoeCuddlefish/rvt-ai-docs) | DavidJCobb's documentation, arranged by JoeCuddlefish | CC0, except the community scripts and snippets |

Pictures of Halo: Reach in this repository were made from the game's content under Microsoft's Game Content Usage Rules. Reach Workshop isn't
endorsed by or affiliated with Microsoft.
