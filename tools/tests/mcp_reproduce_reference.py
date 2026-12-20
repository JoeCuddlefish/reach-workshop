"""The challenge test: starting from a stock gametype, use only MCP tools to recreate the
reference gametype's settings and compile the script, then check the result against the
reference byte for byte.

usage: python mcp_reproduce_reference.py <reference.bin> <script> <stock-base-name> <transcript.json>
"""
import json
import sys
from pathlib import Path

from mcp_client import Client


def main(reference, script, base, transcript):
    c = Client()
    info = c.initialize()
    print("server:", info["serverInfo"], "protocol", info["protocolVersion"])
    tools = c.request("tools/list")["tools"]
    print("tools:", ", ".join(t["name"] for t in tools))

    def step(_tool, **args):
        err, value = c.call(_tool, **args)
        shown = json.dumps(value)[:300] if not isinstance(value, str) else value[:300]
        print(f"\n> {_tool}({', '.join(f'{k}={v!r}' for k, v in args.items())})\n  {'ERROR ' if err else ''}{shown}")
        if err:
            raise SystemExit(1)
        return value

    step("mcc_list_files", kind="gametypes", location="built_in", filter=base.replace(".bin", ""))
    new = step("rvt_new_gametype", base=base, name="Rebuilt.bin", overwrite=True)["path"]
    # Read every setting of the reference into a file (too large to pass through a conversation
    # comfortably), then apply that file to the new gametype while compiling the script.
    settings_file = step("rvt_get_settings", variant=reference, sections=["*"], save_to=str(Path(__file__).resolve().parents[2] / "workspace" / "reference_settings.json"))["saved_to"]
    result = step("rvt_compile", variant=new, script_file=script, settings_file=settings_file)
    print("\ncompile:", json.dumps(result.get("compile"), indent=None)[:400])
    print("compiler option 'inline if-blocks' used (from ReachVariantTool's saved options):", result["compile"].get("inline_ifs"))
    cmp = step("rvt_compare", a=new, b=reference)
    print("\nRESULT:", "BYTE-IDENTICAL" if cmp["byte_identical"] else json.dumps(cmp, indent=1))
    c.close()
    with open(transcript, "w", encoding="utf-8") as f:
        json.dump(c.log, f, indent=1, ensure_ascii=False)
    return 0 if cmp["byte_identical"] else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
