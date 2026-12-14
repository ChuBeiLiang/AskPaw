"""Launcher, also supports deterministic offline QA without account access."""
import os
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
RUNTIME = BASE / "runtime"
_dll_handles = []
if RUNTIME.exists():
    if os.name == "nt":
        for folder in (RUNTIME, RUNTIME / "DLLs", RUNTIME / "Library" / "bin"):
            if folder.exists():
                _dll_handles.append(os.add_dll_directory(str(folder)))
    os.environ["QT_PLUGIN_PATH"] = str(RUNTIME / "Library" / "plugins")
    os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(RUNTIME / "Library" / "plugins" / "platforms")

if os.environ.get("ASKPAW_SMOKE") == "1" and "--smoke-test" not in sys.argv:
    sys.argv.append("--smoke-test")
if "--smoke-test" in sys.argv:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"

from askpaw.ui_v2 import run

if __name__ == "__main__":
    sys.exit(run(BASE))
