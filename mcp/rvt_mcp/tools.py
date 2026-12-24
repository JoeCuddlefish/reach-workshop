"""MCP tool definitions."""
import functools
import json
import re
import shutil
import tempfile
import time
from pathlib import Path

from . import __version__, backups, bungie, config, hotreload, map_edit, mapfile, mapstudio, mcc_strings, playlists, projects, rvt, jsonc, script_fit
from .protocol import Server, ToolError

INSTRUCTIONS = """\
Tools for building Halo: Reach custom gametypes headlessly with ReachVariantTool (RVT).

Do the work, show one plan, then carry it out: write the script and test compile it (rvt_compile with check_only=true saves
nothing; errors come with line and column), tell the user what you'll do next with real names and folders, and ask once.
After a yes, do all of it without more questions. If they already asked for a step, that's the yes: just say you're doing it.
 - A new gametype: test against a stock one (slayer_054.bin) with the script passed as text. The plan: a project folder for
   the script (suggest one), the gametype in MCC's built_in folder, and adding the folder to their VS Code workspace. Then
   save the script, rvt_new_gametype(location="built_in"), rvt_compile for real, rvt_create_project.
 - A script that isn't linked (no .reach.json next to it names it): the plan is to link it to the gametype that fits best, or
   a new one in built_in, and that builds save over it (backed up). Then rvt_create_project(variant, script_file=...).
 - A linked script: change it and test compile it. The first time in a chat, ask whether to build it, and to hot reload it
   if they're in a game; then keep doing what they chose. The user decides when their gametype changes.
Settings: rvt_get_settings / rvt_set_settings (JSON; see rvt_settings_schema). rvt_set_settings is a patch: only the keys
you pass change. rvt_copy_settings copies them between gametypes without passing them through you. A linked script's
settings are in its project's settings file: change them there.
rvt_hot_reload(variant) sends a gametype to MCC (offline, Easy Anti-Cheat off); rvt_install_gametype copies it into MCC's
saved gametypes.
Maps (.mvar): map_new, map_items, map_edit, map_info, map_check and map_picture make and check maps, for example one to
test a gametype on. A map loads whatever is on it; what makes a gametype work there (Forge labels, spawn sequences, teams,
zones, spawn points) depends on that gametype's script. Ask the user, or read the script; don't assume one gametype's rules
for another. Keep test maps small, and say they're untested until someone has played them.
mcc_* tools list, retitle, redescribe and rename map (.mvar) and gametype (.bin/.dat) files
with the MCC String Editor's limits (title 1-32, description 1-127 characters); mcc_repair_file fixes files
damaged by older String Editor saves. Every tool
that overwrites or renames a file backs it up first; see mcc_list_backups / mcc_restore_backup.
Before writing a Megalo script or making a map, read the guide for AI agents: """ + str(config.REPO_ROOT / "AGENTS.md") + """
It says which tool does what, where the script language and function reference is, and what usually goes wrong.
"""

server = Server("rvt-mcp", __version__, INSTRUCTIONS)

LOCATIONS = ("built_in", "saved", "recents", "downloaded", "workspace")  # "downloaded" is the old name for recents


# --- helpers -------------------------------------------------------------------------------

def _folders(kind):
    folders = config.locations(kind)
    config.WORKSPACE.mkdir(parents=True, exist_ok=True)
    folders["workspace"] = config.WORKSPACE
    if "downloaded" in folders:
        folders["recents"] = folders["downloaded"]
    return folders


def _resolve_variant(path, must_exist=True):
    """Absolute path, a path relative to the workspace, or a bare file name in a known MCC folder."""
    p = Path(path)
    candidates = [p] if p.is_absolute() else [config.WORKSPACE / p, Path.cwd() / p]
    if not p.is_absolute() and len(p.parts) == 1:
        names = [p.name] if p.suffix else [p.name + ".bin", p.name]
        for folder in _folders("gametypes").values():
            candidates += [folder / n for n in names]
    for c in candidates:
        if c.is_file():
            return c.resolve()
    if must_exist:
        raise ToolError(f"Gametype not found: {path}. Give an absolute path, a path in the workspace ({config.WORKSPACE}), "
                        "or the file name of a gametype listed by mcc_list_files.")
    return (p if p.is_absolute() else config.WORKSPACE / p).resolve()


def _output_path(output, default):
    out = _resolve_variant(output, must_exist=False) if output else default
    if mcc_strings.is_protected(out) and out.exists():
        raise ToolError(f"{out.name} is a protected built-in file; save to another name.")
    return out


def _backup_if_exists(operation, *paths):
    existing = [p for p in paths if Path(p).is_file()]
    return backups.backup_files(operation, existing) if existing else None


def _me():
    """(xuid as "0x...", gamertag or None) of the user, or None when MCC's Local Files folder isn't found."""
    xuid = config.player_xuid()
    if not xuid:
        return None
    return xuid, mcc_strings.gamertag(int(xuid, 16), [config.saved_folder("gametypes"), config.saved_folder("maps")])


def _with_author(settings, previous=None):
    """Settings with the user as author, so MCC doesn't say 343 Industries. A new file (previous=None) gets them as creator and editor,
    now. One they made (previous's creator is them) keeps its creator and gets them as editor, now. Anyone else's is left alone, and
    so is a creator the settings name themselves."""
    me = _me()
    if not me:
        return settings
    xuid, name = me
    meta = dict((settings or {}).get("metadata") or {})
    try:
        asked = int(str((meta.get("created_by") or {}).get("xuid", "0")), 16)
    except ValueError:
        asked = 0
    if asked and asked != int(xuid, 16):
        return settings
    def person(when, gamertag=None):
        return {"is_online_id": True, "xuid": xuid, "timestamp": when, **({"name": gamertag or name} if gamertag or name else {})}
    now = int(time.time())
    if previous is None:
        created = person(now)
    else:
        before = mcc_strings.authors(previous)
        if not before or before["created_by"]["xuid"] != int(xuid, 16):
            return settings if not asked else {**settings, "metadata": {**meta, "modified_by": person(now)}}
        created = person(before["created_by"]["timestamp"], before["created_by"]["name"])
    if asked:
        created = {**created, **meta["created_by"], "xuid": xuid}
    return {**(settings or {}), "metadata": {**meta, "created_by": created, "modified_by": person(now)}}


def _load_settings_arg(settings, settings_file):
    if settings is not None and settings_file is not None:
        raise ToolError("Pass either settings or settings_file, not both.")
    if settings_file is not None:
        try:
            return jsonc.loads(Path(settings_file).read_text(encoding="utf-8"))  # comments and trailing commas allowed
        except (OSError, ValueError) as e:
            raise ToolError(f"Couldn't read {settings_file}: {e}")
    if isinstance(settings, str):
        try:
            return jsonc.loads(settings)
        except ValueError as e:
            raise ToolError(f"settings is not valid JSON: {e}")
    return settings


def _select(obj, paths):
    """Keeps only the given dotted paths, e.g. ["general", "script.options", "map_and_game.base_player_traits"]."""
    out = {}
    for path in paths:
        if path == "*":
            return obj
        parts = path.split(".")
        src = obj
        for part in parts:
            if not isinstance(src, dict) or part not in src:
                raise ToolError(f"No such settings section: {path}. Top-level sections: {', '.join(sorted(obj))}")
            src = src[part]
        dst = out
        for part in parts[:-1]:
            dst = dst.setdefault(part, {})
        dst[parts[-1]] = src
    return out


def _report_view(report):
    """The parts of an RVT report worth showing an agent."""
    view = {"ok": report.get("ok", False)}
    for key in ("failed_stage", "errors", "load_warnings", "import", "compile", "saved", "size"):
        if report.get(key):
            view[key] = report[key]
    size = view.get("size")
    if size:
        view["size"] = {"percent_used": size.get("percent_used"), "bits_used": size.get("bits_used"),
                        "bits_available": size.get("bits_available"),
                        "counts": {k: f"{v['used']}/{v['max']}" for k, v in size.get("counts", {}).items()}}
    return view


# What to try when a compile fails a known way. Given with the error only, so it costs nothing until then.
_COMPILE_HINTS = (
    (r"but no (widgets|scripted player traits|Forge labels) are defined|but (only indices up to|the maximum defined index is)",
     "The gametype doesn't define the scripted widgets, player traits or Forge labels this script uses. rvt_fit_script adds "
     "them (copied from a gametype the script was written for, given as `donors`, or as blank placeholders) and compiles."),
    (r"maximum of \d+ are allowed",
     "Over the limit. The 'inline if-blocks' option changes how many actions and conditions a script compiles to: try the "
     "other inline_ifs value before shortening the script."),
)


def _hints(report):
    text = " ".join(str(e.get("message", e)) if isinstance(e, dict) else str(e) for e in ((report.get("compile") or {}).get("errors") or []))
    return [hint for pattern, hint in _COMPILE_HINTS if re.search(pattern, text)]


def _sanitize_name(name):
    name = mcc_strings.sanitize_title(name).strip().rstrip(".")
    if not name:
        raise ToolError("That name has no usable characters.")
    return name if name.lower().endswith(".bin") else name + ".bin"


# --- RVT tools -----------------------------------------------------------------------------

VARIANT_ARG = {"type": "string", "description": "Gametype .bin: absolute path, path relative to the workspace, or the file name of a built-in/saved gametype."}
SETTINGS_ARG = {"type": "object", "description": "Settings to apply, in rvt_get_settings format. Only the keys present are changed."}


@server.tool("rvt_new_gametype",
             "Create a new gametype by copying a base gametype (e.g. a stock one like slayer_054.bin), optionally setting "
             "its title and description. It goes in the workspace, or straight into MCC's built_in folder (shows up in-game "
             "after refreshing the menu) or saved folder (shows up after restarting MCC). Returns the new file's path.",
             {"type": "object", "properties": {
                 "base": VARIANT_ARG,
                 "name": {"type": "string", "description": "File name for the new gametype. MCC lists files by name, so match the title."},
                 "title": {"type": "string", "description": "Optional title (max 127 characters; MCC menus show about 32)."},
                 "description": {"type": "string", "description": "Optional description (max 127 characters)."},
                 "location": {"type": "string", "enum": ["workspace", "built_in", "saved"], "default": "workspace"},
                 "folder": {"type": "string", "description": "Put it in this folder (full path) instead of a location."},
                 "overwrite": {"type": "boolean", "default": False},
             }, "required": ["base", "name"]})
def rvt_new_gametype(base, name, title=None, description=None, location="workspace", folder=None, overwrite=False):
    src = _resolve_variant(base)
    if folder:
        folder = Path(folder)
        if not folder.is_absolute():
            raise ToolError("folder must be a full path.")
    elif location == "workspace":
        folder = config.WORKSPACE
    elif location in ("built_in", "saved"):
        folder = (config.builtin_folder if location == "built_in" else config.saved_folder)("gametypes")
        if not folder:
            raise ToolError(f"Couldn't find MCC's {'install' if location == 'built_in' else 'saved content'} folder on this PC.")
    else:
        raise ToolError("location must be workspace, built_in or saved.")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / _sanitize_name(name)
    if mcc_strings.is_protected(out):
        raise ToolError(f"{out.name} is a stock MCC file name; pick another name.")
    if out.exists() and not overwrite:
        raise ToolError(f"{out} already exists. Pass overwrite=true, or pick another name.")
    meta = {}
    if title is not None:
        meta["title"] = title
    if description is not None:
        meta["description"] = description
    backup = _backup_if_exists("new_gametype", out)
    ok, report, _ = rvt.apply(src, outputs=[out], settings=_with_author({"metadata": meta}))
    if not ok:
        raise ToolError("Couldn't create the gametype.", _report_view(report))
    return {"path": str(out), "base": str(src), "backup_of_overwritten_file": backup, **_report_view(report),
            "next": "Once its script compiles, make it a project with rvt_create_project, so it shows up in VS Code."}


@server.tool("rvt_create_project",
             "Make a project: one folder with a script, its settings and a *.reach.json file that links them to the gametype "
             "they build into. The VS Code extension then lists it under Projects, with Build and Hot Reload buttons. Use it "
             "for every gametype you make or take over, once its script compiles; it also links a script the user already "
             "has. Tell the user first what it links and where it goes, and get a yes. "
             "A gametype in MCC's built_in or saved folder is linked where it is. Any other (the workspace, a stock file) is "
             "copied into the project folder, and builds go over the copy. Existing settings files are kept. Says whether "
             "the script compiles into the gametype.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "script_file": {"type": "string", "description": "The script. Copied into `folder` if it's somewhere else. Default: the "
                                 "gametype's own script, decompiled."},
                 "folder": {"type": "string", "description": "Project folder, made if needed. Default: the folder the script is in."},
                 "name": {"type": "string", "description": "Project name, used for its files. Default: the script's file name, else the folder's."},
                 "settings_file": {"type": "string", "description": "Settings to apply on every build, as JSON; copied into the project. "
                                   "Default: all of the gametype's settings."},
                 "inline_ifs": {"type": "boolean", "description": "The compiler option this project builds with, if the script needs one."},
                 "add_to_vscode": {"type": "boolean", "default": False, "description": "Add the folder to the VS Code window used last. "
                                   "Only if the user said yes."},
                 "overwrite": {"type": "boolean", "default": False, "description": "Replace files already in the folder (backed up first)."},
             }, "required": ["variant"]})
def rvt_create_project(variant, script_file=None, folder=None, name=None, settings_file=None, inline_ifs=None, add_to_vscode=False,
                       overwrite=False):
    source = _resolve_variant(variant)
    script = Path(script_file).resolve() if script_file else None
    if script and not script.is_file():
        raise ToolError(f"Script file not found: {script_file}")
    if not script and not folder:
        raise ToolError("Pass script_file, folder, or both.")
    if folder:
        home = Path(folder)
        home = (home if home.is_absolute() else config.WORKSPACE / home).resolve()
    else:
        home = script.parent
    if home.exists() and not home.is_dir():
        raise ToolError(f"{home} is a file, not a folder.")
    name = projects.safe_name(name or (script.stem if script else home.name))
    if not name:
        raise ToolError("That name has no usable characters.")

    # Where everything goes, and what is in the way: nothing is written until all of it is fine.
    project_file = home / (name + projects.PROJECT_SUFFIX)
    settings_out = home / (name + projects.SETTINGS_SUFFIX)
    script_out = home / script.name if script else home / (name + ".rvt")
    in_mcc = [f.resolve() for f in (config.builtin_folder("gametypes"), config.saved_folder("gametypes")) if f]
    stays = not mcc_strings.is_protected(source) and (source.parent in in_mcc or source.is_relative_to(home))
    gametype = source if stays else home / (name + ".bin")
    if mcc_strings.is_protected(gametype):
        raise ToolError(f"{gametype.name} is a stock MCC file name; pick another project name.")
    new_settings = None
    if settings_file:
        new_settings = Path(settings_file).resolve()
        if not isinstance(_load_settings_arg(None, new_settings), dict):
            raise ToolError("Settings must be a JSON object.")
        if new_settings == settings_out:
            new_settings = None  # already in place
    replaced = [project_file]
    if script != script_out:
        replaced.append(script_out)
    if gametype != source:
        replaced.append(gametype)
    if new_settings:
        replaced.append(settings_out)
    replaced = [p for p in replaced if p.exists()]
    if replaced and not overwrite:
        raise ToolError(f"Already in {home}: {', '.join(p.name for p in replaced)}. Pick another name or folder, or pass "
                        "overwrite=true to replace them (backed up first).")
    exported = source_text = None
    try:
        if not script:
            source_text, _ = rvt.decompile(source)
        if not new_settings and not settings_out.exists():
            exported = {k: v for k, v in rvt.export_settings(source)[0].items() if k != "advanced"}
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))

    backup = _backup_if_exists("create_project", *replaced)
    home.mkdir(parents=True, exist_ok=True)
    if source_text is not None:
        script_out.write_text(source_text, encoding="utf-8")
    elif script != script_out:
        shutil.copyfile(script, script_out)
    if gametype != source:
        shutil.copyfile(source, gametype)
    if new_settings:
        shutil.copyfile(new_settings, settings_out)
    elif exported is not None:
        settings_out.write_text(json.dumps(exported, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    projects.write(project_file, name, gametype, script_out, settings_out, gametype, inline_ifs)

    ok, report, _ = rvt.apply(gametype, outputs=[gametype], settings=_load_settings_arg(None, settings_out), script_path=script_out,
                              check_only=True, inline_ifs=inline_ifs)
    result = {"project_file": str(project_file), "folder": str(home), "script": str(script_out), "settings": str(settings_out),
              "gametype": str(gametype), "backup": backup, "compiles": bool(ok)}
    if not ok:
        result["problems"] = _report_view(report)
        if _hints(report):
            result["hints"] = _hints(report)
    if gametype != source:
        result["note"] = (f"Builds go to the project's own copy. Change and hot reload {gametype}, not {source}. The gametype isn't in "
                          "MCC's menus from there; rvt_install_gametype copies it to saved.")
    if add_to_vscode:
        result["vscode"] = projects.add_to_vscode(home)
    return result


@server.tool("rvt_fit_script",
             "Give a gametype the scripted options, player traits, stats, HUD widgets and Forge labels a script uses, so "
             "the script compiles into it (in RVT these live in the gametype; the code only refers to them by number or, for "
             "labels, by name). Tries in order: the gametype as it is (with clear=true, its own scripted content removed "
             "first: use that for a fresh start from a stock gametype); a copy of the scripted content of each `donors` "
             "gametype in turn (exact names and values: give the gametype the script was written for); blank numbered "
             "placeholders. Every try is a compile check. Saves the gametype with the script compiled in (the old script has to "
             "go in the same step, since RVT won't remove options it still uses). With check_only, saves nothing.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "script_file": {"type": "string"},
                 "donors": {"type": "array", "items": {"type": "string"}, "description": "Gametypes to copy scripted content from, best first."},
                 "clear": {"type": "boolean", "default": False},
                 "check_only": {"type": "boolean", "default": False},
                 "output": {"type": "string", "description": "Where to save; defaults to overwriting the gametype (backed up)."},
                 "inline_ifs": {"type": "boolean", "description": "Compile with inline ifs (default off: fewer actions)."},
             }, "required": ["variant", "script_file"]})
def rvt_fit_script(variant, script_file, donors=None, clear=False, check_only=False, output=None, inline_ifs=None):
    path = _resolve_variant(variant)
    if not Path(script_file).is_file():
        raise ToolError(f"Script file not found: {script_file}")
    donor_paths = []
    for d in donors or []:
        try:
            donor_paths.append(_resolve_variant(d))
        except ToolError:
            pass  # a donor that's gone isn't a reason to fail
    try:
        p = script_fit.plan(path, script_file, donor_paths, clear=clear)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    result = {"fits": p["fits"], "source": p["source"], "donor": p["donor"], "added": p["added"]}
    if not p["fits"]:
        raise ToolError("The script doesn't compile into this gametype, even with placeholders: see the errors.",
                        dict(result, compile={"errors": p["errors"]}))
    if check_only:
        return dict(result, path=None, backup=None)
    out = _output_path(output, path)
    backup = _backup_if_exists("fit_script", out)
    ok, report, _ = rvt.apply(path, outputs=[out], settings=script_fit.as_imports(p["data"]) if p["data"] is not None else None,
                              script_path=script_file, inline_ifs=bool(inline_ifs))
    if not ok:
        raise ToolError("Couldn't save the gametype.", _report_view(report))
    return dict(result, path=str(out), backup=backup)


@server.tool("rvt_get_settings",
             "Read a gametype's settings as JSON: metadata, general/respawn/social/map/team/loadout options, player traits, "
             "Title Update settings, option visibility, scripted options/traits/stats/widgets, Forge labels, strings, map "
             "permissions, rating params, and raw headers ('advanced'). Use `sections` to fetch only what you need "
             "(dotted paths, e.g. [\"general\", \"script.options\"]); by default everything except 'advanced' is returned. "
             "Use `save_to` to write the JSON to a file instead of returning it.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "sections": {"type": "array", "items": {"type": "string"}, "description": "Dotted paths to include, or [\"*\"] for everything."},
                 "save_to": {"type": "string", "description": "Optional path to write the (selected) settings to, as JSON."},
             }, "required": ["variant"]})
def rvt_get_settings(variant, sections=None, save_to=None):
    path = _resolve_variant(variant)
    try:
        settings, _ = rvt.export_settings(path)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    if sections:
        settings = _select(settings, sections)
    else:
        settings = {k: v for k, v in settings.items() if k != "advanced"}
    if save_to:
        Path(save_to).parent.mkdir(parents=True, exist_ok=True)
        Path(save_to).write_text(json.dumps(settings, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"saved_to": str(Path(save_to).resolve()), "sections": sorted(settings)}
    return settings


@server.tool("rvt_set_settings",
             "Change a gametype's settings. `settings` is a patch in rvt_get_settings format: only the keys present change "
             "(e.g. {\"general\": {\"score_to_win\": 50}}). Lists (teams, loadouts, script options, strings...) are updated "
             "index by index. Invalid keys or values are rejected with their JSON path, and nothing is saved. Saves over the "
             "input (after a backup) unless `output` is given.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "settings": SETTINGS_ARG,
                 "settings_file": {"type": "string", "description": "Alternatively, a JSON file of settings."},
                 "output": {"type": "string", "description": "Where to save; defaults to overwriting the input."},
             }, "required": ["variant"]})
def rvt_set_settings(variant, settings=None, settings_file=None, output=None):
    path = _resolve_variant(variant)
    data = _load_settings_arg(settings, settings_file)
    if not isinstance(data, dict):
        raise ToolError("Settings must be a JSON object.")
    out = _output_path(output, path)
    backup = _backup_if_exists("set_settings", out)
    ok, report, _ = rvt.apply(path, outputs=[out], settings=data)
    if not ok:
        raise ToolError("Settings were not applied.", _report_view(report))
    return {"path": str(out), "backup": backup, **_report_view(report)}


@server.tool("rvt_copy_settings",
             "Copy settings from one gametype to another without passing them through the conversation. `sections` picks "
             "what to copy (dotted paths; default: everything, including raw headers, which reproduces the source exactly "
             "apart from its script). Combine with rvt_compile to also bring the script.",
             {"type": "object", "properties": {
                 "source": VARIANT_ARG,
                 "target": VARIANT_ARG,
                 "sections": {"type": "array", "items": {"type": "string"}},
                 "output": {"type": "string", "description": "Where to save; defaults to overwriting the target."},
             }, "required": ["source", "target"]})
def rvt_copy_settings(source, target, sections=None, output=None):
    src = _resolve_variant(source)
    dst = _resolve_variant(target)
    try:
        settings, _ = rvt.export_settings(src)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    if sections:
        settings = _select(settings, sections)
    out = _output_path(output, dst)
    backup = _backup_if_exists("copy_settings", out)
    ok, report, _ = rvt.apply(dst, outputs=[out], settings=settings)
    if not ok:
        raise ToolError("Settings were not copied.", _report_view(report))
    return {"path": str(out), "copied_sections": sorted(settings), "backup": backup, **_report_view(report)}


# What makes a gametype a Forge gametype, from MCC's own Basic Editing next to its Slayer: the Forge variant type and
# its Forge Settings, "Forge / None" as the category, and the headers' activity and engine (4 and 1 rather than 3 and 2).
FORGE_STOCK = "00_basic_editing_054.bin"
FORGE_DEFAULTS = {"flags": 2, "edit_mode_type": 0, "respawn_time": 5}
_ZERO64 = "0x0000000000000000"


def forge_title(title):
    """`title` + " Editing", shortened to fit the 32-character title limit."""
    return title[:32 - len(" Editing")].rstrip() + " Editing"


def forge_patch(title=None, description=None, forge=None):
    """The settings patch that turns a Multiplayer gametype into a Forge one. Forge Settings are `forge` if given,
    otherwise MCC's own (from Basic Editing), otherwise RVT's defaults."""
    if forge is None:
        stock = config.builtin_folder("gametypes")
        if stock and (Path(stock) / FORGE_STOCK).is_file():
            try:
                forge = rvt.export_settings(Path(stock) / FORGE_STOCK)[0].get("forge")
            except rvt.RVTError:
                pass
    if forge is None:
        forge = dict(FORGE_DEFAULTS)
    header = {"activity": 4, "engine": 1, "unk08": _ZERO64, "unk10": _ZERO64, "unk18": _ZERO64}
    metadata = {"engine_category": -1}
    if title is not None:
        metadata["title"] = title
    if description is not None:
        metadata["description"] = description
    return {"variant_type": "forge", "forge": forge, "metadata": metadata,
            "advanced": {"content_header": dict(header), "variant_header": dict(header)}}


@server.tool("rvt_make_forge_copy",
             "Save a Forge copy of a Multiplayer gametype, to test its script in Forge: the same script and settings, as a "
             "Forge gametype (with MCC's default Forge Settings, as in Basic Editing). To hot reload in Forge, send the "
             "Forge copy. It's a one-time copy: nothing links it to the gametype afterwards, so its script and settings "
             "can be changed for Forge. `title` (1 to 32 characters) defaults to the gametype's title + \" Editing\"; "
             "`output` defaults to a file named after the title next to the gametype. An existing file is only replaced "
             "with `overwrite` (after a backup).",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "title": {"type": "string"},
                 "output": {"type": "string"},
                 "overwrite": {"type": "boolean", "default": False},
             }, "required": ["variant"]})
def rvt_make_forge_copy(variant, title=None, output=None, overwrite=False):
    path = _resolve_variant(variant)
    try:
        current, _ = rvt.export_settings(path)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    if current.get("variant_type") == "forge":
        raise ToolError(f"{path.name} is already a Forge gametype.")
    out = _output_path(output, None) if output else None
    if title is None:
        title = forge_title((current.get("metadata") or {}).get("title") or path.stem)
    if not 1 <= len(title) <= 32:
        raise ToolError(f"The title must be 1 to 32 characters ({len(title)}).")
    if out is None:
        out = _output_path(None, path.with_name(mcc_strings.sanitize_title(title) + ".bin"))
    if out.resolve() == path.resolve():
        raise ToolError("The Forge copy needs its own file; give another `output`.")
    if out.exists() and not overwrite:
        raise ToolError(f"{out.name} already exists. Give another title or `output`, or pass overwrite=true to replace it.")
    backup = _backup_if_exists("forge_copy", out)
    ok, report, _ = rvt.apply(path, outputs=[out], settings=_with_author(forge_patch(title), path))
    if not ok:
        raise ToolError("The Forge copy wasn't made.", _report_view(report))
    return {"path": str(out), "title": title, "backup": backup, **_report_view(report),
            "next": "Hot reload this file (not the Multiplayer one) while in a Forge game."}


@server.tool("rvt_settings_schema",
             "Describe the settings JSON: every key's type, range, allowed names, and import rules. Pass `section` (dotted "
             "path, e.g. \"map_and_game.base_player_traits\") to get one part.",
             {"type": "object", "properties": {"section": {"type": "string"}}})
def rvt_settings_schema(section=None):
    schema = rvt.schema()
    if not section:
        top = {k: (v.get("description") or v.get("type")) for k, v in schema["properties"].items()}
        return {"sections": top, "import_semantics": schema.get("import_semantics"),
                "hint": "Call again with section=<name> for the full description of a section."}
    node = schema
    for part in section.split("."):
        props = node.get("properties") or node.get("items", {}).get("properties") or {}
        if part not in props:
            raise ToolError(f"No such section: {section}")
        node = props[part]
    return node


@server.tool("rvt_compile",
             "Compile Megalo script into a gametype. Optionally apply `settings` first (applied before compiling, so the "
             "script can use new options/traits/strings). Returns compiler errors/warnings with line and column, and the "
             "file space used. Nothing is saved if anything fails. With hot_reload=true, the result is also sent to MCC's "
             "hot reload folder.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "script_file": {"type": "string", "description": "Path to the script (.rvt, .lua, .megalo, .txt...)."},
                 "script": {"type": "string", "description": "Alternatively, the Megalo source text."},
                 "settings": SETTINGS_ARG,
                 "settings_file": {"type": "string", "description": "Alternatively, a JSON file of settings to apply first."},
                 "output": {"type": "string", "description": "Where to save; defaults to overwriting the input."},
                 "check_only": {"type": "boolean", "default": False, "description": "Compile but don't save."},
                 "hot_reload": {"type": "boolean", "default": False},
                 "inline_ifs": {"type": "boolean", "description": "The compiler's 'inline if-blocks' option, which changes the compiled "
                                "output. Default: the setting saved in ReachVariantTool's Options window. The result says which was used."},
             }, "required": ["variant"]})
def rvt_compile(variant, script_file=None, script=None, settings=None, settings_file=None, output=None, check_only=False, hot_reload=False,
                inline_ifs=None):
    path = _resolve_variant(variant)
    if (script_file is None) == (script is None):
        raise ToolError("Pass exactly one of script_file or script.")
    settings = _load_settings_arg(settings, settings_file)
    # A check saves nothing, so it works on stock files too.
    out = (_resolve_variant(output, must_exist=False) if output else path) if check_only else _output_path(output, path)
    with tempfile.TemporaryDirectory(prefix="rvt-") as tmp:
        if script is not None:
            script_file = Path(tmp) / "script.megalo"
            script_file.write_text(script, encoding="utf-8")
        elif not Path(script_file).is_file():
            raise ToolError(f"Script file not found: {script_file}")
        if not check_only:
            settings = _with_author(settings, out if out.is_file() else None)
        backup = None
        if not check_only and out.is_file():
            # With the script that made it, if this script's last build did.
            backup = backups.backup_files("compile", [out], made_by=backups.last_build(script_file, out) if script is None else None)
        ok, report, _ = rvt.apply(path, outputs=[out], settings=settings, script_path=script_file, check_only=check_only,
                                  inline_ifs=inline_ifs)
    if not ok and backup:
        backups.discard(backup)  # nothing was saved over it
        backup = None
    if ok and not check_only and script is None:
        try:
            backups.remember_build(script_file, settings_file, out)
        except OSError:
            pass  # the build itself worked
    result = {"path": None if check_only else str(out), "backup": backup, **_report_view(report)}
    if not ok and _hints(report):
        result["hints"] = _hints(report)
    if not ok:
        raise ToolError("Compile failed; nothing was saved." if report.get("failed_stage") == "compile" else "Failed; nothing was saved.", result)
    if hot_reload and not check_only:
        try:
            result["hot_reload"] = hotreload.install(out)
        except (RuntimeError, ValueError) as e:
            result["hot_reload"] = {"error": str(e)}
    return result


@server.tool("rvt_decompile",
             "Decompile a gametype's script to Megalo source. Returns the source, or writes it to `output_file` and returns "
             "the path (better for large scripts).",
             {"type": "object", "properties": {"variant": VARIANT_ARG, "output_file": {"type": "string"}}, "required": ["variant"]})
def rvt_decompile(variant, output_file=None):
    path = _resolve_variant(variant)
    try:
        source, _ = rvt.decompile(path)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    if output_file:
        Path(output_file).parent.mkdir(parents=True, exist_ok=True)
        Path(output_file).write_text(source, encoding="utf-8")
        return {"output_file": str(Path(output_file).resolve()), "lines": source.count("\n") + 1}
    return source


@server.tool("rvt_variant_info",
             "Summary of a gametype: title, description, authors, type, file space used, and counts of triggers, conditions, "
             "actions, strings, options, traits, stats, widgets and Forge labels against their limits.",
             {"type": "object", "properties": {"variant": VARIANT_ARG}, "required": ["variant"]})
def rvt_variant_info(variant):
    path = _resolve_variant(variant)
    try:
        s, report = rvt.export_settings(path)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    md = s["metadata"]
    sc = s["script"]

    def strref(i):
        strings = sc["strings"]
        if isinstance(i, int) and 0 <= i < len(strings):
            v = strings[i]
            return v if isinstance(v, str) else v.get("english")
        return i
    return {
        "path": str(path), "variant_type": s["variant_type"], "title": md["title"], "description": md["description"],
        "created_by": md["created_by"], "modified_by": md["modified_by"],
        "script_options": [strref(o["name"]) for o in sc["options"]],
        "script_traits": [strref(t["name"]) for t in sc["traits"]],
        "script_stats": [strref(t["name"]) for t in sc["stats"]],
        "forge_labels": [strref(t["name"]) for t in sc["forge_labels"]],
        "load_warnings": report.get("load_warnings", []),
        **{k: v for k, v in _report_view(report).items() if k == "size"},
    }


@server.tool("rvt_hot_reload",
             "Send a gametype to MCC's hot reload folder (as Universal Gametype Editor does). Offline use only: refuses while "
             "Easy Anti-Cheat is running. The player then reloads it from the in-game pause menu.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "keep_named_copy": {"type": "boolean", "default": False, "description": "Also keep <name>.mglo in the folder, like UGE's option."},
             }, "required": ["variant"]})
def rvt_hot_reload(variant, keep_named_copy=False):
    path = _resolve_variant(variant)
    try:
        return hotreload.install(path, keep_named_copy=keep_named_copy)
    except (RuntimeError, ValueError) as e:
        raise ToolError(str(e))


@server.tool("rvt_install_gametype",
             "Copy a gametype into MCC's saved gametypes folder (LocalLow/MCC/LocalFiles/<id>/HaloReach/GameType), so it shows "
             "up in the game. Backs up any file it replaces.",
             {"type": "object", "properties": {
                 "variant": VARIANT_ARG,
                 "file_name": {"type": "string", "description": "Name in the GameType folder; defaults to the current name."},
                 "overwrite": {"type": "boolean", "default": False},
             }, "required": ["variant"]})
def rvt_install_gametype(variant, file_name=None, overwrite=False):
    path = _resolve_variant(variant)
    folder = config.saved_folder("gametypes")
    if not folder:
        raise ToolError("Couldn't find MCC's saved content folder (LocalLow/MCC/LocalFiles). Has MCC been run on this PC?")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / _sanitize_name(file_name or path.name)
    if target.exists() and not overwrite:
        raise ToolError(f"{target} already exists. Pass overwrite=true to replace it (it will be backed up).")
    backup = _backup_if_exists("install", target)
    shutil.copyfile(path, target)
    return {"installed": str(target), "backup": backup}


def _blocks(data):
    out, off = [], 0
    while off + 12 <= len(data):
        sig = data[off:off + 4].decode("latin1")
        size = int.from_bytes(data[off + 4:off + 8], "big")
        out.append((off, sig, size))
        if size <= 0 or sig == "_eof" or off + size > len(data):
            break
        off += size
    return out


def _region(blocks, offset, length):
    for off, sig, size in blocks:
        if off <= offset < off + size:
            rel = offset - off
            if sig == "chdr":
                fields = [(0x0C, "build"), (0x10, "content_type"), (0x14, "file_length"), (0x18, "unk08/unk10/unk18/unk20"),
                          (0x38, "activity/game_mode/engine/map_id/engine_category"), (0x48, "created_by"), (0x6C, "modified_by"),
                          (0x90, "title"), (0x190, "description"), (0x290, "hopper_id/engine_icon/unk284/campaign/unk2A8")]
                name = [n for start, n in fields if rel >= start][-1] if rel >= 0x0C else "block header"
                return f"chdr.{name}"
            if sig == "mpvr":
                return "mpvr.sha1_hash" if 0x0C <= rel < 0x20 else ("mpvr.header" if rel < 0x2C else "mpvr.data (bit-packed settings and script)")
            return sig.strip() or "unknown block"
    return "after the last block" if offset >= length else "unknown"


def _json_diff(a, b, path=""):
    if type(a) != type(b):
        return [path or "(root)"]
    if isinstance(a, dict):
        out = []
        for k in sorted(set(a) | set(b)):
            p = f"{path}.{k}" if path else k
            out += [p] if (k not in a or k not in b) else _json_diff(a[k], b[k], p)
        return out
    if isinstance(a, list):
        out = [f"{path} (length {len(a)} vs {len(b)})"] if len(a) != len(b) else []
        for i, (x, y) in enumerate(zip(a, b)):
            out += _json_diff(x, y, f"{path}[{i}]")
        return out
    return [] if a == b else [path]


FIELD_EXPLANATIONS = [
    ("advanced.content_header.build_", "the game build that saved the file. Stock MCC gametypes say 65535.0, files saved in MCC say 0.65535. It comes from the base file; copy it from the other file to match."),
    ("advanced.engine_version", "a build stamp inside the settings data (4294967295 in stock MCC files, 0 in files saved in MCC). It comes from the base file."),
    ("advanced.content_header.file_length", "the file's length, recomputed on save."),
    ("metadata.created_by", "author name, XUID and creation timestamp, kept from whoever first saved the file."),
    ("metadata.modified_by", "the last editor's name, XUID and timestamp; MCC rewrites these when it saves the file."),
    ("advanced.content_header.unk", "unidentified header fields (IDs the game writes on save); copy them to match."),
    ("advanced.variant_header", "the copy of the content header stored inside the settings data."),
    ("advanced.blam_header", "the file header's unidentified fields."),
    ("script.strings", "the string table: same text in a different order or with unused entries changes the bytes, though not the game."),
    ("script", "scripted options, traits, stats, widgets or labels."),
]


@server.tool("rvt_compare",
             "Compare two gametypes: whether they're byte-identical, which file regions differ, which settings differ (JSON "
             "paths), and whether their scripts differ.",
             {"type": "object", "properties": {"a": VARIANT_ARG, "b": VARIANT_ARG}, "required": ["a", "b"]})
def rvt_compare(a, b):
    pa, pb = _resolve_variant(a), _resolve_variant(b)
    da, db = pa.read_bytes(), pb.read_bytes()
    result = {"a": str(pa), "b": str(pb), "sizes": [len(da), len(db)], "byte_identical": da == db}
    if da == db:
        return result
    blocks = _blocks(da)
    diffs = [i for i in range(min(len(da), len(db))) if da[i] != db[i]]
    regions = {}
    for i in diffs:
        r = _region(blocks, i, len(da))
        regions[r] = regions.get(r, 0) + 1
    if len(da) != len(db):
        regions["length difference"] = abs(len(da) - len(db))
    result["differing_bytes"] = len(diffs)
    result["regions"] = regions
    try:
        ja, _ = rvt.export_settings(pa)
        jb, _ = rvt.export_settings(pb)
        changed = _json_diff(ja, jb)
        result["settings_that_differ"] = [c for c in changed if not c.startswith("rvt_version")][:200]
        sa, _ = rvt.decompile(pa)
        sb, _ = rvt.decompile(pb)
        result["scripts_identical"] = sa == sb
    except rvt.RVTError as e:
        result["settings_compare_error"] = str(e)
    hints = []
    changed = result.get("settings_that_differ", [])
    remaining = list(changed)
    for prefix, why in FIELD_EXPLANATIONS:
        hit = [c for c in remaining if c.startswith(prefix)]
        remaining = [c for c in remaining if c not in hit]
        if hit:
            hints.append(f"{', '.join(hit[:4])}{' ...' if len(hit) > 4 else ''}: {why}")
    if "mpvr.sha1_hash" in regions:
        hints.append("mpvr.sha1_hash: a checksum of the settings data, so it changes whenever any setting does.")
    if not changed and result.get("scripts_identical"):
        hints.append("Settings and scripts match; the bytes differ only in layout (e.g. data after the end-of-file block that RVT doesn't keep).")
    if hints:
        result["explanations"] = hints
    return result


# --- String Editor tools -------------------------------------------------------------------

@server.tool("mcc_list_files",
             "List map (.mvar) or gametype (.bin/.dat) files with their titles and descriptions. `location`: built_in (MCC "
             "install), saved (your LocalFiles), recents (MCC's temporary copies of content from other players' games; "
             "'downloaded' also works), workspace, or a folder path. Each file has a `modified` time; maps also have `base_map_id` "
             "(the map they're built on: 3006 Forge World, 1000 Sword Base…).",
             {"type": "object", "properties": {
                 "kind": {"type": "string", "enum": ["gametypes", "maps"]},
                 "location": {"type": "string", "description": "built_in | saved | recents | workspace | <folder path>"},
                 "filter": {"type": "string", "description": "Optional case-insensitive text to match in file name or title."},
             }, "required": ["kind", "location"]})
def mcc_list_files(kind, location, filter=None):
    if location in LOCATIONS:
        folder = _folders(kind).get(location)
        if not folder:
            raise ToolError(f"The {location} folder for {kind} wasn't found on this PC.")
    else:
        folder = Path(location)
        if not folder.is_dir():
            raise ToolError(f"Not a folder: {location}")
    files = mcc_strings.list_files(folder)
    if filter:
        f = filter.lower()
        files = [x for x in files if f in x["file_name"].lower() or f in (x.get("title") or "").lower()]
    return {"folder": str(folder), "count": len(files), "files": files}


@server.tool("mcc_read_strings", "Read a map or gametype file's title and description (as the String Editor shows them).",
             {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]})
def mcc_read_strings(path):
    p = Path(path)
    if not p.is_file():
        p = _resolve_variant(path)
    return mcc_strings.read_strings(p)


@server.tool("mcc_set_strings",
             "Retitle and/or redescribe a map (.mvar) or gametype (.bin/.dat) file, like the String Editor's Save Changes: "
             "title 1-32 characters, description 1-127. Protected built-in files are refused. The file is backed up first.",
             {"type": "object", "properties": {
                 "path": {"type": "string"},
                 "title": {"type": "string"},
                 "description": {"type": "string"},
             }, "required": ["path"]})
def mcc_set_strings(path, title=None, description=None):
    try:
        return mcc_strings.set_strings(path, title, description)
    except (ValueError, PermissionError, FileNotFoundError) as e:
        raise ToolError(str(e))


@server.tool("mcc_repair_file",
             "Repair a map or gametype damaged by an older String Editor save: text saved with a different length shifted the "
             "rest of the file, so its end-of-file marker is out of place (mcc_list_files reports this under 'damage'). Such "
             "files can fail to show up in MCC's saved content. The file is backed up first; dry_run shows what would change.",
             {"type": "object", "properties": {
                 "path": {"type": "string"},
                 "dry_run": {"type": "boolean", "default": False},
             }, "required": ["path"]})
def mcc_repair_file(path, dry_run=False):
    try:
        return mcc_strings.repair_file(path, dry_run)
    except (ValueError, FileNotFoundError) as e:
        raise ToolError(f"Not repaired: {e}")


@server.tool("mcc_rename_file",
             "Rename a map or gametype file (not its title). Protected built-in files are refused; existing files are only "
             "replaced with overwrite=true. The rename is recorded so mcc_restore_backup can undo it.",
             {"type": "object", "properties": {
                 "path": {"type": "string"},
                 "new_name": {"type": "string", "description": "New file name, including extension."},
                 "overwrite": {"type": "boolean", "default": False},
             }, "required": ["path", "new_name"]})
def mcc_rename_file(path, new_name, overwrite=False):
    try:
        result = mcc_strings.rename_file(path, new_name, overwrite)
    except (ValueError, PermissionError, FileExistsError, FileNotFoundError) as e:
        raise ToolError(str(e))
    if result.get("renamed"):
        _follow_renames(result, [(result["from"], result["to"])])
    return result


def _follow_renames(result, renames):
    """Keeps MCC's playlist pointing at renamed files (its IDs come from file names)."""
    try:
        changed = playlists.retarget(renames)
    except Exception as e:  # the renames happened; say what couldn't follow them
        result["playlist_warning"] = f"MCC's playlist couldn't be updated for the new names: {e}"
        return
    if changed["files"]:
        result["playlist_updated"] = changed["files"]
        if changed["waiting"]:
            result["playlist_waiting"] = playlists.WAITING_NOTE


@server.tool("mcc_read_playlist",
             "MCC's Custom Games Browser playlist (PlaylistVariants.json in Local Files), as MCC has it now: each entry's "
             "name and gametype, with its maps and how many times each is listed (more often = picked more often). Files "
             "are matched by ID; an entry whose gametype or map was renamed or deleted is marked missing. `waiting` is a "
             "changed playlist that goes in once MCC is closed.",
             {"type": "object", "properties": {}})
def mcc_read_playlist():
    return playlists.read()


@server.tool("mcc_fix_playlist",
             "Point MCC's playlist at the new names of gametypes and maps it lost because they were renamed (by "
             "Alphabetize or a rename; found in the backups' rename records). Backs up the playlist first.",
             {"type": "object", "properties": {}})
def mcc_fix_playlist():
    return playlists.fix()


def _playlist_mode(path):
    try:
        return playlists.MODE_FORGE if rvt.export_settings(path)[0].get("variant_type") == "forge" else playlists.MODE_MATCHMAKING
    except rvt.RVTError:
        return playlists.MODE_MATCHMAKING


@server.tool("mcc_set_playlist",
             "Replace MCC's Custom Games Browser playlist. `entries`: [{name, gametype: path, maps: [path or {path, "
             "count}]}], in order; gametypes and maps must be in Built-in or Saved (My Files). `name` is what MCC shows, 15 characters "
             "at most; without one it's the start of the gametype's title. A map with count 2 is picked "
             "twice as often. Backs up the old playlist first (mcc_restore_backup undoes). MCC saves its own copy over the file "
             "while it's open, so then the change waits (`waiting` in the result) and goes in by itself once MCC is closed: "
             "tell the user to close MCC completely, wait about 5 seconds, and open it again. Pass only `cancel_waiting` to drop a waiting one.",
             {"type": "object", "properties": {
                 "entries": {"type": "array", "items": {"type": "object", "properties": {
                     "name": {"type": "string", "maxLength": playlists.NAME_LIMIT},
                     "gametype": {"type": "string"},
                     "maps": {"type": "array", "items": {"anyOf": [
                         {"type": "string"},
                         {"type": "object", "properties": {"path": {"type": "string"}, "count": {"type": "integer", "minimum": 1, "maximum": 99}}, "required": ["path"]},
                     ]}},
                 }, "required": ["gametype", "maps"]}},
                 "cancel_waiting": {"type": "boolean", "default": False},
             }})
def mcc_set_playlist(entries=None, cancel_waiting=False):
    if cancel_waiting:
        if entries is not None:
            raise ToolError("Pass entries or cancel_waiting, not both.")
        return {"cancelled": playlists.cancel()}
    if entries is None:
        raise ToolError("Pass entries: the playlist MCC should have.")
    resolved = []
    for e in entries:
        e = dict(e)
        e["gametype"] = str(_resolve_variant(e["gametype"])) if e.get("gametype") else e.get("gametype")
        resolved.append(e)
    try:
        return playlists.write(resolved, mode_of=_playlist_mode)
    except (ValueError, OSError) as e:
        raise ToolError(str(e))


@server.tool("mcc_alphabetize",
             "Rename map and gametype files so each file name is its in-game title (MCC lists files by file name). Covers "
             "the given locations (default saved and built_in) for the given kinds (default both). Stock built-in files are "
             "never renamed. Repeat-safe: a second run changes nothing. When files share a title, the one already named "
             "after it (or else the oldest) keeps the plain name and the others get their last-saved date, e.g. "
             "'Title 2026-12-19 1154.bin'. official_first puts 'zz ' in front of the file names of the user's own files in Built-in, "
             "so MCC lists its own maps and gametypes before them (it always lists Built-in before Saved); titles stay the same, and a "
             "run without it takes the 'zz ' away again. "
             "dry_run (default true) only returns the plan; a real run makes one backup "
             "that mcc_restore_backup undoes. Each rename lists from_path/to_path, to update anything that points at a file.",
             {"type": "object", "properties": {
                 "locations": {"type": "array", "items": {"type": "string", "enum": ["saved", "built_in", "workspace"]},
                               "default": ["saved", "built_in"]},
                 "kinds": {"type": "array", "items": {"type": "string", "enum": ["gametypes", "maps"]},
                           "default": ["gametypes", "maps"]},
                 "folders": {"type": "array", "items": {"type": "string"}, "description": "Extra folder paths to include."},
                 "official_first": {"type": "boolean", "default": False},
                 "dry_run": {"type": "boolean", "default": True},
             }})
def mcc_alphabetize(locations=("saved", "built_in"), kinds=("gametypes", "maps"), folders=None, official_first=False, dry_run=True):
    targets = []
    for kind in kinds:
        found = _folders(kind)
        for loc in locations:
            if loc in found and found[loc] not in targets:
                targets.append(found[loc])
    for f in folders or []:
        p = Path(f)
        if not p.is_dir():
            raise ToolError(f"Not a folder: {f}")
        targets.append(p)
    if not targets:
        raise ToolError("None of those folders were found on this PC.")
    built_in = [f.resolve() for f in (config.locations(k).get("built_in") for k in ("gametypes", "maps")) if f] if official_first else []
    result = mcc_strings.alphabetize(targets, lambda f: mcc_strings.AFTER_OFFICIAL if Path(f).resolve() in built_in else "", dry_run)
    result["folders"] = [str(t) for t in targets]
    if not dry_run and result.get("renamed"):
        _follow_renames(result, [(r["from_path"], r["to_path"]) for r in result["renames"]])
    return result


@server.tool("mcc_alphabetize_folder",
             "Alphabetize one folder (the String Editor's 'Alphabetize Folder', with an optional prefix): same rules as "
             "mcc_alphabetize. dry_run (default true) only shows the plan; renames can be undone with mcc_restore_backup.",
             {"type": "object", "properties": {
                 "folder": {"type": "string", "description": "Folder path, or saved/built_in/recents/workspace with kind."},
                 "kind": {"type": "string", "enum": ["gametypes", "maps"], "description": "Needed when folder is a location name."},
                 "prefix": {"type": "string", "default": ""},
                 "dry_run": {"type": "boolean", "default": True},
             }, "required": ["folder"]})
def mcc_alphabetize_folder(folder, kind=None, prefix="", dry_run=True):
    if folder in LOCATIONS:
        if not kind:
            raise ToolError("Pass kind (gametypes or maps) with a location name.")
        path = _folders(kind).get(folder)
        if not path:
            raise ToolError(f"The {folder} folder for {kind} wasn't found.")
    else:
        path = Path(folder)
    if not path.is_dir():
        raise ToolError(f"Not a folder: {folder}")
    result = mcc_strings.alphabetize_folder(path, prefix, dry_run)
    if not dry_run and result.get("renames"):
        folder_path = Path(result["folder"])
        _follow_renames(result, [(folder_path / r["from"], folder_path / r["to"]) for r in result["renames"]])
    return result


# --- maps ----------------------------------------------------------------------------------

MAP_ARG = {"type": "string", "description": "Map .mvar: absolute path, path relative to the workspace, or the file name of a built-in/saved map."}
WHERE_ARG = "slots (list), label, item (part of its name), team, sequence (all given must match), or all: true"


def _map_errors(fn):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (mapfile.MapError, mapstudio.StudioError) as e:
            raise ToolError(str(e))
        except ValueError as e:
            raise ToolError(f"The map can't be read: {e}")
    return run


def _resolve_map(path):
    p = Path(path)
    candidates = [p] if p.is_absolute() else [config.WORKSPACE / p, Path.cwd() / p]
    if not p.is_absolute() and len(p.parts) == 1:
        candidates += [folder / n for folder in _folders("maps").values() for n in (p.name, p.name + ".mvar")]
    for c in candidates:
        if c.is_file():
            return c.resolve()
    raise ToolError(f"Map not found: {path}. Give an absolute path, a path in the workspace ({config.WORKSPACE}), or the file name of "
                    "a map listed by mcc_list_files.")


def _new_map_path(name, location, overwrite):
    folder = config.WORKSPACE if location == "workspace" else (config.builtin_folder if location == "built_in" else config.saved_folder)("maps")
    if not folder:
        raise ToolError(f"Couldn't find MCC's {location} maps folder on this PC.")
    folder.mkdir(parents=True, exist_ok=True)
    name = mcc_strings.sanitize_title(name.removesuffix(".mvar")).strip().rstrip(".")
    if not name:
        raise ToolError("That name has no usable characters.")
    out = folder / (name + ".mvar")
    if mcc_strings.is_protected(out):
        raise ToolError(f"{out.name} is a stock MCC file name; pick another name.")
    if out.exists() and not overwrite:
        raise ToolError(f"{out} already exists. Pass overwrite=true, or pick another name.")
    return out


def _write_map(path, data, operation):
    backup = _backup_if_exists(operation, path)
    path.write_bytes(data)
    if mapfile.MapFile.load(path.read_bytes()).save() != data:
        raise ToolError(f"{path} didn't read back the same after saving." + (f" The old one is in backup {backup}." if backup else ""))
    return backup


@server.tool("map_new",
             "Create a map (.mvar) to edit: an empty one on a base map (base = e.g. \"Forge World\"), or a copy of an existing map "
             "(base = its file). Put it straight in built_in to see it in-game after refreshing the menu. An empty map has no spawn "
             "points and no initial camera: add them with map_edit. Every map you build gets one spawning_camera (what players see before "
             "they spawn): a few units above the ground, physics fixed, yaw and pitch toward the best view.",
             {"type": "object", "properties": {
                 "base": {"type": "string", "description": "A base map's name, or a map file (path, or file name of a built-in/saved map)."},
                 "name": {"type": "string", "description": "File name. MCC lists files by name, so match the title."},
                 "title": {"type": "string", "description": "1-32 characters. Default: the name."},
                 "description": {"type": "string", "description": "1-127 characters."},
                 "clear": {"type": "boolean", "default": False, "description": "When copying a map: leave its objects out."},
                 "location": {"type": "string", "enum": ["workspace", "built_in", "saved"], "default": "workspace"},
                 "overwrite": {"type": "boolean", "default": False},
             }, "required": ["base", "name"]})
@_map_errors
def map_new(base, name, title=None, description=None, clear=False, location="workspace", overwrite=False):
    out = _new_map_path(name, location, overwrite)
    map_id = mapstudio.find_base_map(base)
    if map_id is None:
        src = _resolve_map(base)
        m = mapfile.MapFile.load(src.read_bytes())
    else:
        src, m = _blank_source(map_id)
        clear = True
    _, notes = map_edit.edit(m, src, remove=[{"all": True}] if clear and m.objects() else [],
                             title=title or out.stem[:32], description=description or (f"A map on {mapstudio.base_map_name(map_id)}." if map_id is not None else None))
    backup = _write_map(out, m.save(), "map_new")
    return {"path": str(out), "made_from": str(src), "base_map": mapstudio.base_map_name(m.map_id), "title": m.title,
            "objects": len(m.objects()), "notes": notes, "backup_of_overwritten_file": backup}


def _blank_source(map_id):
    """A map on this base map to empty. Maps that came with the game can be in an older format that knows fewer items, so the one
    with the longest item list wins, then the one with the biggest budget, then the one with the least on it."""
    found = []
    for folder in ("built_in", "saved", "recents"):
        for p in sorted(_folders("maps").get(folder, Path("-")).glob("*.mvar")):
            data = p.read_bytes()
            if mcc_strings.base_map_id(data) != map_id:
                continue
            try:
                m = mapfile.MapFile.load(data)
            except ValueError:
                continue
            found.append((-len(m.quotas), -m.budget, m.repaired, len(m.objects()), p, m))
    if found:
        return min(found, key=lambda f: f[:4])[4:]
    raise ToolError(f"There's no map on {mapstudio.base_map_name(map_id)} here to start from. Save one in Forge (it can be empty), then use it as base.")


@server.tool("map_info",
             "What's on a map: title, base map, labels and items with how many objects use each, and the space objects can be in. "
             "Give `where` to also list matching objects in full (position, rotation, label, sequence, team, physics, shape…).",
             {"type": "object", "properties": {
                 "map": MAP_ARG,
                 "where": {"type": "object", "description": "List these objects: " + WHERE_ARG + "."},
                 "limit": {"type": "integer", "default": 60, "description": "Most objects to list."},
             }, "required": ["map"]})
@_map_errors
def map_info(map, where=None, limit=60):
    path = _resolve_map(map)
    m = mapfile.MapFile.load(path.read_bytes())
    names = map_edit._names(m)
    out = {"path": str(path), **map_edit.summary(m, names)}
    if m.repaired:
        out["damaged"] = "An old String Editor save moved the end of this file. It's read correctly here; mcc_repair_file fixes the file."
    if not names:
        out["note"] = "Items are shown by number because Halo Map Studio, which names them, wasn't found."
    if where:
        slots = map_edit.select(m, where, names)
        out["matching"] = len(slots)
        out["listed"] = [map_edit.describe(m, s, m.slots[s], names) for s in slots[:limit]]
    return out


@server.tool("map_items",
             "Names of the objects that can be placed on a base map, for map_edit's `item`. Use `filter` (part of a name): there are "
             "hundreds. Needs Halo Map Studio.",
             {"type": "object", "properties": {
                 "map": {"type": "string", "description": "A base map's name (\"Forge World\"), or a map file."},
                 "filter": {"type": "string", "description": "For example block, ramp, spawning, teleporter, obj_, rifle."},
             }, "required": ["map"]})
@_map_errors
def map_items(map, filter=None):
    map_id = mapstudio.find_base_map(map)
    if map_id is None:
        map_id = mapfile.MapFile.load(_resolve_map(map).read_bytes()).map_id
    names = [n for n in mapstudio.item_names(map_id).values() if not filter or filter.lower() in n.lower()]
    return {"base_map": mapstudio.base_map_name(map_id), "count": len(names), "items": names}


_OBJECT_FIELDS = (
    "x, y, z (world units; leave z out to put it on the ground, or on whatever is first below `drop_from`, default the top of the map); "
    "yaw, pitch, roll (degrees; yaw 0 faces +x, 90 faces +y); label; sequence (-100 to 100); team (red, blue, green, orange, purple, "
    "gold, brown, pink, neutral, none); color; physics (normal, fixed, phased); symmetry (both, symmetric, asymmetric, never); "
    "at_start (bool); respawn (seconds); shape ({type: sphere, radius} | {type: cylinder, radius, top, bottom} | {type: box, width, length, "
    "top, bottom}; top and bottom are distances above and below the object); spare_clips (weapons); channel and users (teleporters)")


@server.tool("map_edit",
             "Add, change and remove objects on a map, in one step that either all works or changes nothing. Saves the labels, zones, physics "
             "and everything else into the file, reads it back, and returns the objects as saved. Works on files: load the map in MCC to see "
             "it. Find out what the gametype needs first (labels, sequences, teams, zones): ask the user or read its script.",
             {"type": "object", "properties": {
                 "map": MAP_ARG,
                 "add": {"type": "array", "items": {"type": "object"}, "description": "New objects: item (name from map_items), x, y, and any of: " + _OBJECT_FIELDS + "."},
                 "change": {"type": "array", "items": {"type": "object"}, "description": "{where, set, move}: where = " + WHERE_ARG + "; set = the fields above (drop_from puts it on the ground); move = {x, y, z} to shift by."},
                 "remove": {"type": "array", "items": {"type": "object"}, "description": "Objects to take off, each: " + WHERE_ARG + ". Runs first."},
                 "changes_file": {"type": "string", "description": "Instead of the three above, a JSON file with add, change and remove. Best for many objects: write it with a script."},
                 "title": {"type": "string"}, "description": {"type": "string"},
                 "output": {"type": "string", "description": "Save as this path instead of over the map (which is backed up first)."},
                 "overwrite": {"type": "boolean", "default": False, "description": "Let output replace a file."},
                 "check_only": {"type": "boolean", "default": False, "description": "Try it and report, but save nothing."},
             }, "required": ["map"]})
@_map_errors
def map_edit_tool(map, add=None, change=None, remove=None, changes_file=None, title=None, description=None, output=None, overwrite=False, check_only=False):
    path = _resolve_map(map)
    if changes_file is not None:
        if add or change or remove:
            raise ToolError("Give changes_file, or add, change and remove, not both.")
        try:
            given = jsonc.loads(Path(changes_file).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise ToolError(f"Couldn't read {changes_file}: {e}")
        if not isinstance(given, dict) or set(given) - {"add", "change", "remove"}:
            raise ToolError("changes_file must be a JSON object with add, change and/or remove.")
        add, change, remove = (given.get(k) for k in ("add", "change", "remove"))
    if not any((add, change, remove, title, description)):
        raise ToolError("Nothing to do: give add, change, remove, changes_file, title or description.")
    out = path
    if output:
        out = Path(output) if Path(output).is_absolute() else config.WORKSPACE / output
        out = out if out.suffix.lower() == ".mvar" else out.with_name(out.name + ".mvar")
        if out.exists() and not overwrite and not check_only:
            raise ToolError(f"{out} already exists. Pass overwrite=true, or pick another name.")
    if mcc_strings.is_protected(out) and not check_only:
        raise ToolError(f"{out.name} is a stock MCC map; give another output.")
    m = mapfile.MapFile.load(path.read_bytes())
    before = len(m.objects())
    done, notes = map_edit.edit(m, path, add or [], change or [], remove or [], title, description)
    data = m.save()
    result = {"path": str(out), "saved": not check_only, "objects_before": before, "objects_now": len(m.objects()), "notes": notes}
    if not check_only:
        out.parent.mkdir(parents=True, exist_ok=True)
        result["backup"] = _write_map(out, data, "map_edit")
    result["added_or_changed"] = done[:60]
    if len(done) > 60:
        result["notes"] = notes + [f"{len(done) - 60} more objects were added or changed than are listed here"]
    return result


map_edit_tool.__name__ = "map_edit"


@server.tool("map_check",
             "Compare a map with a gametype: which of the gametype's Forge labels the map has objects for, which it lacks, any minimum the "
             "gametype sets, and whether there are spawn points. It can't tell what a label does; that's in the script. Also says which spawn "
             "points and labeled objects are outside the base map's barrier (soft ceiling) or safe zone, above it (players fall back in) or beside "
             "it, and which spawn points are in its kill volumes.",
             {"type": "object", "properties": {"map": MAP_ARG, "gametype": VARIANT_ARG}, "required": ["map", "gametype"]})
@_map_errors
def map_check(map, gametype):
    m = mapfile.MapFile.load(_resolve_map(map).read_bytes())
    path = _resolve_variant(gametype)
    try:
        settings, script = rvt.export_with_script(path)
    except rvt.RVTError as e:
        raise ToolError(str(e), _report_view(e.report))
    return map_edit.check(m, settings, script)


@server.tool("map_picture",
             "Save a picture (PNG) of a map, markers included, to look at before anyone plays it: is anything underwater, inside a wall or "
             "floating? Shows everything on it from above unless given a camera. Zones aren't drawn. Needs Halo Map Studio; takes about ten seconds.",
             {"type": "object", "properties": {
                 "map": MAP_ARG,
                 "output": {"type": "string", "description": "PNG path. Default: next to the workspace's maps, named after this one."},
                 "camera": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] to look from."},
                 "look_at": {"type": "array", "items": {"type": "number"}, "description": "[x, y, z] to look at."},
                 "size": {"type": "array", "items": {"type": "integer"}, "default": [1280, 720]},
             }, "required": ["map"]})
@_map_errors
def map_picture(map, output=None, camera=None, look_at=None, size=(1280, 720)):
    path = _resolve_map(map)
    m = mapfile.MapFile.load(path.read_bytes())
    if bool(camera) != bool(look_at):
        raise ToolError("Give both camera and look_at, or neither.")
    for v, n in ((camera, 3), (look_at, 3), (size, 2)):
        if v and (len(v) != n or not all(isinstance(c, (int, float)) for c in v)):
            raise ToolError(f"camera and look_at are 3 numbers; size is 2.")
    if not camera:
        camera, look_at = map_edit.camera_for(m)
    out = Path(output) if output else config.WORKSPACE / (path.stem + ".png")
    out = out if out.is_absolute() else config.WORKSPACE / out
    if out.suffix.lower() != ".png":
        raise ToolError("output must end in .png")
    out.parent.mkdir(parents=True, exist_ok=True)
    outside = mapstudio.picture(path, out, camera, look_at, [int(v) for v in size])
    return {"picture": str(out), "camera": [round(c, 2) for c in camera], "look_at": [round(c, 2) for c in look_at],
            "objects_outside_playable_space": outside}


@server.tool("map_open",
             "Open a map in Halo Map Studio, for the user to edit by hand in 3D. Backs it up first, because Halo Map Studio saves over "
             "the file itself. Only when the user wants its window; to change a map yourself, use map_edit.",
             {"type": "object", "properties": {"map": MAP_ARG}, "required": ["map"]})
@_map_errors
def map_open(map):
    path = _resolve_map(map)
    if mcc_strings.is_protected(path):
        raise ToolError(f"{path.name} is one of MCC's own maps. Copy it with map_new first, and open the copy.")
    mapstudio.find_exe()
    if not any(mapfile.MapFile.load(path.read_bytes()).slots):
        raise ToolError("Halo Map Studio doesn't open an empty map. Add something first (map_edit, or in Forge), such as a spawn point.")
    backup = backups.backup_files("map_open", [path])
    mapstudio.open_map(path)
    return {"opened": str(path), "backup": backup, "note": "Loading takes up to a minute. Its File menu saves the map. Built-in maps show up in the game after leaving the menu and coming back."}


@server.tool("rvt_bungie_scripts",
             "Read Bungie's own commented scripts for Halo: Reach's built-in modes (King of the Hill, CTF, Invasion, Oddball…), from the Editing "
             "Kit on this PC. Use it to see how a built-in mode does something. For anything the game doesn't do itself, the community "
             "snippets and gametypes in rvt-ai-docs go much further: look there first. These are in another language, which rvt_compile "
             "doesn't accept: translate with guides/bungie-scripts.md in rvt-ai-docs. They're Microsoft's: don't copy them into anything shared. "
             "No arguments lists the files.",
             {"type": "object", "properties": {
                 "search": {"type": "string", "description": "Words a line must all have, for example 'hud_widget_set_text' or 'trigger hill'."},
                 "file": {"type": "string", "description": "Read this file, or search only in it. For example koth or simple/koth/1."},
                 "offset": {"type": "integer", "default": 1, "description": "First line to read."},
                 "limit": {"type": "integer", "default": bungie.LINES}}})
def rvt_bungie_scripts(search=None, file=None, offset=1, limit=bungie.LINES):
    try:
        if search and search.strip():
            found, total = bungie.search(search, file)
            return {"matches": found, "total": total, **({"note": "Some were left out. Search in one file, or with more words."} if total > len(found) else {})}
        if file:
            name, path = bungie.find_file(file)
            text = bungie.lines(path)
            offset, limit = max(1, int(offset)), max(1, min(int(limit), 1000))
            part = text[offset - 1:offset - 1 + limit]
            end = offset - 1 + len(part)
            return {"file": name, "lines": len(text), "from": offset, "text": "\n".join(part), **({"next_offset": end + 1} if end < len(text) else {})}
        names = list(bungie.files())
        return {"folder": str(bungie.folder()), "start_with": "simple/slayer/1 and simple/koth/1 to 6: short, and each adds one thing",
                "scripts": [n for n in names if "/" not in n], "tutorials": [n for n in names if n.startswith("simple/")],
                "included_by_scripts": [n for n in names if n.startswith(("includes/", "object_lists/"))]}
    except bungie.NotInstalled as e:
        raise ToolError(str(e))
    except (ValueError, OSError) as e:
        raise ToolError(str(e))


@server.tool("mcc_author",
             "The user's own Xbox ID (XUID) and gamertag, ready to use as a gametype's or map's created_by and modified_by. MCC shows a "
             "file's author by its XUID: a file made by a tool has none, so MCC says \"343 Industries\". Put `metadata` in the project's "
             "settings file (or pass it to rvt_set_settings), then build. Only ever use the user's own XUID, never one from someone else's file.",
             {"type": "object", "properties": {}})
def mcc_author():
    xuid = config.player_xuid()
    if not xuid:
        raise ToolError("MCC's Local Files folder wasn't found, so the user's Xbox ID isn't known. Ask them to save any gametype in MCC "
                        "once, or for their XUID.")
    name = mcc_strings.gamertag(int(xuid, 16), [config.saved_folder("gametypes"), config.saved_folder("maps")])
    person = {"is_online_id": True, "xuid": xuid, **({"name": name} if name else {})}
    return {"xuid": xuid, "gamertag": name, "metadata": {"created_by": dict(person), "modified_by": dict(person)},
            "note": "Times are left as they are. MCC still marks the file UNTRUSTED FILE: that's about signing, not the author."
                    + ("" if name else " No saved file had their gamertag, so the name is left as it is: MCC shows the one it finds by XUID.")}


@server.tool("mcc_list_backups",
             "List backups made by these tools (newest first). With `script` and `output` (a project's script and gametype), lists that "
             "project's earlier builds instead. A build's backup has the gametype with the script and settings that made it.",
             {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}, "script": {"type": "string"},
                                               "output": {"type": "string"}}})
def mcc_list_backups(limit=20, script=None, output=None):
    if (script is None) != (output is None):
        raise ToolError("Pass script and output together.")
    if script:
        return {"backup_folder": str(config.BACKUP_DIR), **backups.list_builds(script, output, limit)}
    return {"backup_folder": str(config.BACKUP_DIR), "backups": backups.list_backups(limit)}


@server.tool("mcc_restore_backup",
             "Restore a backup: undo its renames and copy its files back to where they were. The current state is backed up "
             "first, so a restore can itself be undone. A build's backup puts back the gametype, its script and its settings together.",
             {"type": "object", "properties": {"backup_id": {"type": "string"}, "output": {
                 "type": "string", "description": "For a build: where its gametype goes, if it was renamed since."}}, "required": ["backup_id"]})
def mcc_restore_backup(backup_id, output=None):
    try:
        result = backups.restore(backup_id, output)
    except FileNotFoundError as e:
        raise ToolError(str(e))
    if playlists.restored(result["restored"]):
        result["playlist_waiting"] = playlists.WAITING_NOTE
    undone = result.get("renames_undone") or []
    if undone:
        _follow_renames(result, playlists.net_renames([(r["to"], r["from"]) for r in undone]))  # in the order undone
    return result
