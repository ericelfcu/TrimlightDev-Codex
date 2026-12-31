"""Allowlisted portable source bundle for private practice installation."""
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import sys

FILES = """ARCHITECTURAL.md StartTrimlight.cmd V2_HOUSEHOLD.md v2/desktop.py v2/matter.py v2/pi.py v2/remote.py V2.md V2_LIVE.md V2_ACCEPTANCE.md requirements-companion.txt center_backup.py trimlight_automation.py
trimlight_companion.py trimlight_edge.py trimlight_library.py trimlight_offline.py
trimlight_safety.py trimlight_simulator.py trimlight_storage.py trimlight_week.py
v2/__init__.py v2/__main__.py v2/optimization.py v2/architecture.py v2/designer.py v2/engine.py v2/production.py v2/platform.py v2/web.py v2/settings.py v2/native.py v2/scheduling.py v2/lighting.py v2/archives.py
v2/static/architecture.js v2/static/settings.js v2/static/schedules.css v2/static/schedules.js v2/static/designer.js
v2/static/home.css v2/static/home.js v2/static/index.html deploy/v2/install.sh
deploy/v2/trimlight-v2.service deploy/v2/practice.ps1""".split()

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    with ZipFile(sys.argv[1],"x",compression=ZIP_DEFLATED) as archive:
        for name in FILES:
            archive.write(root/name,name)
