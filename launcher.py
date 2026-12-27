"""Launch the newest locally installed version of Project Money."""
import subprocess
import sys
from pathlib import Path

from updater import data_directory, launch_directory

if __name__ == "__main__":
    directory = launch_directory(Path(__file__).resolve().parent, data_directory())
    raise SystemExit(subprocess.call([sys.executable, str(directory / "app.py")], cwd=directory))
