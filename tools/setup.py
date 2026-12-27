"""For copies of Reach Workshop from when it ran on Python: they start this after they've updated their files. setup.cmd does the rest."""
import subprocess
import sys
from pathlib import Path

sys.exit(subprocess.run([str(Path(__file__).resolve().parents[1] / "setup.cmd"), *sys.argv[1:]]).returncode)
