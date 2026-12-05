"""Ingest RBN daily zips into local storage for development and the end-to-end test.

    .venv/bin/python tools/ingest_local.py ~/Downloads/20261128.zip ~/Downloads/20261129.zip

Writes to .localdata/ (STORAGE_MODE=local). Then: .venv/bin/python -m pytest tests
"""
import os
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
os.environ.setdefault("STORAGE_MODE", "local")
os.environ.setdefault("LOCAL_ROOT", str(ROOT / ".localdata"))
sys.path.insert(0, str(ROOT / "backend" / "app"))
import ingest  # noqa: E402

for f in sys.argv[1:]:
    r = ingest.ingest(pathlib.Path(f).expanduser(), pathlib.Path(f).name)
    print(f, "->", r.get("day"), r["status"], r.get("rows", ""), r.get("message", ""))
