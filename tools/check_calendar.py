"""Validate calendar/contests.json (used by deploy.sh and update-calendar.sh). Exit 1 on problems."""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend" / "app"))
import contests  # noqa: E402

path = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else "calendar/contests.json")
try:
    cal = json.loads(path.read_text())
except ValueError as e:
    sys.exit(f"{path}: not valid JSON ({e})")
errs = contests.validate(cal)
for e in errs:
    print("  -", e)
if errs:
    sys.exit(f"{path}: {len(errs)} problem(s); fix them before publishing")
print(f"    {path}: {len(cal['contests'])} contests, OK")
