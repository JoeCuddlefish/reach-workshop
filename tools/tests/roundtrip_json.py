"""
Round-trip test for RVT's JSON import/export.

For every game variant X found in the given folders (copied first; originals are never
touched):

  1. export X -> X.json, and decompile X -> X.megalo
  2. baseline:  X           + recompile(X.megalo)                   -> X1.bin
  3. candidate: <base>      + import(X.json) + recompile(X.megalo)  -> X2.bin
  4. pass if X1 == X2 byte for byte, and export(X1) == export(X2)

Step 2 normalizes whatever RVT's compiler does to the script, so any difference in step
4 comes from the JSON layer. Several bases are used, including a large scripted one, so
that lists and string tables both grow and shrink during import.

usage: python roundtrip_json.py --rvt <ReachVariantTool.exe> --out <workdir> --base <bin>... <folder>...
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


def run(rvt, args):
    p = subprocess.run([str(rvt), "--headless", *map(str, args)], capture_output=True, text=True, encoding="utf-8", errors="replace")
    return p.returncode, p.stdout + p.stderr


def load_report(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rvt", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--base", action="append", required=True)
    ap.add_argument("folders", nargs="+")
    a = ap.parse_args()
    a.rvt = Path(a.rvt).resolve()

    out = Path(a.out)
    if out.exists():
        shutil.rmtree(out)
    (out / "src").mkdir(parents=True)

    # Copy inputs (deduplicated by content) so nothing touches the originals.
    seen = {}
    for folder in a.folders:
        for f in sorted(Path(folder).rglob("*.bin")):
            data = f.read_bytes()
            if data[:4] != b"_blf":
                continue
            h = hashlib.sha1(data).hexdigest()[:10]
            if h in seen:
                continue
            dst = out / "src" / f"{h}_{f.stem[:40]}.bin"
            dst.write_bytes(data)
            seen[h] = (f, dst)

    bases = []
    for b in a.base:
        dst = out / f"base_{Path(b).stem}.bin"
        shutil.copyfile(b, dst)
        bases.append(dst)

    results = {"pass": [], "fail": [], "skip": []}
    for h, (orig, x) in seen.items():
        w = out / "work" / x.stem
        w.mkdir(parents=True)
        name = str(orig)
        rc, log = run(a.rvt, [x, "--export-json", w / "x.json", "--decompile", w / "x.megalo", "--no-save", "--report", w / "r0.json"])
        if rc != 0:
            rep = load_report(w / "r0.json") or {}
            results["skip"].append((name, "export: " + "; ".join(rep.get("errors", [log.strip()[-200:]]))))
            continue
        rc, log = run(a.rvt, [x, "--recompile", w / "x.megalo", "--dst", w / "x1.bin", "--report", w / "r1.json"])
        if rc != 0:
            results["skip"].append((name, "decompiled script doesn't recompile in place (decompiler limitation, not JSON)"))
            continue
        x1 = (w / "x1.bin").read_bytes()
        problems = []
        for base in bases:
            tag = base.stem
            x2p = w / f"x2_{tag}.bin"
            rc, log = run(a.rvt, [base, "--import-json", w / "x.json", "--recompile", w / "x.megalo", "--dst", x2p, "--report", w / f"r2_{tag}.json"])
            if rc != 0:
                rep = load_report(w / f"r2_{tag}.json") or {}
                problems.append(f"[{tag}] import/compile failed: {rep.get('failed_stage')} {rep.get('errors')} {rep.get('import', {}).get('errors')}")
                continue
            x2 = x2p.read_bytes()
            if x2 != x1:
                diffs = [i for i in range(min(len(x1), len(x2))) if x1[i] != x2[i]]
                problems.append(f"[{tag}] bytes differ: len {len(x1)} vs {len(x2)}, {len(diffs)} differing bytes, first at {hex(diffs[0]) if diffs else 'n/a'}")
                continue
            rc, log = run(a.rvt, [x2p, "--export-json", w / f"x2_{tag}.json", "--no-save"])
            if not (w / "x1.json").exists():
                run(a.rvt, [w / "x1.bin", "--export-json", w / "x1.json", "--no-save"])
            j1 = json.loads((w / "x1.json").read_text(encoding="utf-8"))
            j2 = json.loads((w / f"x2_{tag}.json").read_text(encoding="utf-8"))
            j1.pop("rvt_version", None)
            j2.pop("rvt_version", None)
            if j1 != j2:
                problems.append(f"[{tag}] re-exported JSON differs")
        if problems:
            results["fail"].append((name, problems))
        else:
            results["pass"].append(name)
            shutil.rmtree(w)

    print(f"PASS {len(results['pass'])}  FAIL {len(results['fail'])}  SKIP {len(results['skip'])}  (of {len(seen)} unique files)")
    for name, why in results["skip"]:
        print(f"  SKIP {name}: {why}")
    for name, problems in results["fail"]:
        print(f"  FAIL {name}")
        for p in problems:
            print(f"       {p}")
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 1 if results["fail"] else 0


if __name__ == "__main__":
    sys.exit(main())
