"""Entry point.

  python -m rvt_mcp [serve]
      Run the MCP server on stdio (what an MCP client launches).

  python -m rvt_mcp compile <gametype.bin> <script> [--dst <out.bin>] [--settings <json>]... [--inline-ifs on|off]
                           [--no-hot-reload]
      Compile a script into a gametype and, if it compiles, send it to MCC's hot reload
      folder. This is the "compile + hot reload" command for running by hand.

  python -m rvt_mcp hot-reload <gametype.bin>
      Send an existing gametype to MCC's hot reload folder.
"""
import argparse
import json
import sys

from . import hotreload, rvt


def _print_compile_report(report):
    comp = report.get("compile", {})
    if "inline_ifs" in comp:
        print(f"Compiler option 'inline if-blocks': {'on' if comp['inline_ifs'] else 'off'}")
    for key, label in (("fatal", "FATAL"), ("errors", "ERROR"), ("warnings", "WARN "), ("notices", "NOTE ")):
        for e in comp.get(key, []):
            print(f"[{label}] line {e['line']} col {e['col']}: {e['message']}")
    for e in report.get("import", {}).get("errors", []):
        print(f"[SETTINGS] {e}")
    for e in report.get("errors", []):
        print(f"[ERROR] {e}")
    size = report.get("size")
    if size:
        print(f"File space used: {size['percent_used']}% ({size['bits_used']} of {size['bits_available']} bits)")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] == "serve":
        from .tools import server
        server.serve_stdio()
        return 0

    ap = argparse.ArgumentParser(prog="python -m rvt_mcp")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("compile", help="compile a script into a gametype, then hot reload it")
    c.add_argument("variant")
    c.add_argument("script")
    c.add_argument("--dst", help="save here instead of overwriting the input")
    c.add_argument("--settings", action="append", default=[], help="JSON settings file to apply before compiling")
    c.add_argument("--inline-ifs", choices=["on", "off"], help="override the compiler's inline if-blocks option")
    c.add_argument("--no-hot-reload", action="store_true")
    h = sub.add_parser("hot-reload", help="send a gametype to MCC's hot reload folder")
    h.add_argument("variant")
    a = ap.parse_args(argv)

    if a.command == "compile":
        settings = [json.load(open(p, encoding="utf-8")) for p in a.settings]
        out = a.dst or a.variant
        inline = None if a.inline_ifs is None else a.inline_ifs == "on"
        ok, report, _ = rvt.apply(a.variant, outputs=[out], settings=settings or None, script_path=a.script, inline_ifs=inline)
        _print_compile_report(report)
        if not ok:
            print("Failed; nothing was saved.")
            return 1
        print(f"Saved {out}")
        if a.no_hot_reload:
            return 0
        variant = out
    else:
        variant = a.variant

    try:
        result = hotreload.install(variant)
    except (RuntimeError, ValueError) as e:
        print(f"Hot reload: {e}")
        return 1
    print(f"Hot reload file written: {result['hot_reload_file']}")
    print(f"Next, in game: {result['next_step_in_game']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
