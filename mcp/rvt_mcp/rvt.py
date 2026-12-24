"""Thin wrapper around ReachVariantTool's headless command line.

Every call runs RVT with --report, so results (load warnings, JSON import errors, compiler
messages with line/column, file space used, files written) come back as structured data
rather than console text.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

from . import config


class RVTError(Exception):
    def __init__(self, message, report=None, output=""):
        super().__init__(message)
        self.report = report or {}
        self.output = output


def _env():
    env = dict(os.environ)
    if config.QT_BIN.is_dir():
        env["PATH"] = str(config.QT_BIN) + os.pathsep + env.get("PATH", "")
    return env


def check_installed():
    if not config.RVT_EXE.is_file():
        raise RVTError(
            f"ReachVariantTool.exe was not found at {config.RVT_EXE}. Run setup.cmd in {config.REPO_ROOT} to "
            "download it, or set the RVT_EXE environment variable."
        )


def run(variant, *args, timeout=180):
    """Runs `ReachVariantTool --headless <variant> <args...> --report <tmp>`; returns (ok, report, output)."""
    check_installed()
    with tempfile.TemporaryDirectory(prefix="rvt-") as tmp:
        report_path = Path(tmp) / "report.json"
        cmd = [str(config.RVT_EXE), "--headless", str(variant), *map(str, args), "--report", str(report_path)]
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=_env(), timeout=timeout)
        output = (p.stdout or "") + (p.stderr or "")
        report = {}
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except ValueError:
                pass
        if p.returncode != 0 and not report:
            # RVT crashed or failed before it could write a report (e.g. a damaged file).
            report = {"ok": False, "failed_stage": "load", "errors": [f"ReachVariantTool exited with code {p.returncode}: {output.strip()[-400:]}"]}
        return p.returncode == 0, report, output


def export_settings(variant):
    """Returns the variant's full settings as a dict (the --export-json format)."""
    with tempfile.TemporaryDirectory(prefix="rvt-") as tmp:
        out = Path(tmp) / "settings.json"
        ok, report, output = run(variant, "--export-json", out, "--no-save")
        if not ok:
            raise RVTError(_summarize(report) or "Export failed.", report, output)
        return json.loads(out.read_text(encoding="utf-8")), report


def export_with_script(variant):
    """The settings and the decompiled script, from one run. The script is None if it can't be decompiled."""
    with tempfile.TemporaryDirectory(prefix="rvt-") as tmp:
        out, script = Path(tmp) / "settings.json", Path(tmp) / "script.megalo"
        ok, _, _ = run(variant, "--export-json", out, "--decompile", script, "--no-save")
        if ok:
            return json.loads(out.read_text(encoding="utf-8")), script.read_text(encoding="utf-8")
    return export_settings(variant)[0], None


def decompile(variant):
    with tempfile.TemporaryDirectory(prefix="rvt-") as tmp:
        out = Path(tmp) / "script.megalo"
        ok, report, output = run(variant, "--decompile", out, "--no-save")
        if not ok:
            raise RVTError(_summarize(report) or "Decompile failed.", report, output)
        return out.read_text(encoding="utf-8"), report


def apply(variant, outputs=(), settings=None, script_path=None, check_only=False, inline_ifs=None):
    """Imports settings (a dict or list of dicts) and/or compiles a script, then saves to each output.

    Nothing is saved if any step fails, or if check_only is set.
    """
    if isinstance(settings, dict):
        settings = [settings]
    with tempfile.TemporaryDirectory(prefix="rvt-") as tmp:
        args = []
        for i, s in enumerate(settings or []):
            p = Path(tmp) / f"settings{i}.json"
            p.write_text(json.dumps(s, ensure_ascii=False), encoding="utf-8")
            args += ["--import-json", p]
        if script_path:
            args += ["--recompile", script_path]
            if inline_ifs is not None:
                args += ["--inline-ifs", "on" if inline_ifs else "off"]
        if check_only:
            args.append("--no-save")
        else:
            for o in outputs:
                args += ["--dst", o]
        return run(variant, *args)


_schema_cache = None


def schema():
    global _schema_cache
    if _schema_cache is None:
        check_installed()
        p = subprocess.run([str(config.RVT_EXE), "--describe-json"], capture_output=True, text=True, encoding="utf-8", env=_env(), timeout=60)
        if p.returncode != 0:
            raise RVTError("Couldn't get the settings schema from ReachVariantTool: " + (p.stderr or p.stdout)[-400:])
        _schema_cache = json.loads(p.stdout)
    return _schema_cache


def _summarize(report):
    parts = list(report.get("errors", []))
    imp = report.get("import", {})
    parts += imp.get("errors", [])
    comp = report.get("compile", {})
    for key in ("fatal", "errors"):
        for e in comp.get(key, []):
            parts.append(f"line {e.get('line')} col {e.get('col')}: {e.get('message')}")
    return "; ".join(parts)
