import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend" / "app"))
os.environ.setdefault("STORAGE_MODE", "local")
os.environ.setdefault("LOCAL_ROOT", str(ROOT / ".localdata"))
