"""For AI apps that still start Reach Workshop's tools with Python, as before 0.5.0. It only starts build/reach-workshop.exe, which has them
now and needs no Python. setup.cmd switches the apps it knows to that."""
import subprocess
import sys
from pathlib import Path

exe = Path(__file__).resolve().parents[1] / "build" / "reach-workshop.exe"
if not exe.is_file():
    sys.exit(f"{exe} isn't there. Run setup.cmd in {exe.parents[1]} to get it.")
sys.exit(subprocess.run([str(exe), *sys.argv[1:]]).returncode)
