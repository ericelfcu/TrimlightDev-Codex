"""Build only from the reviewed file manifest. Never walk a household directory."""
from pathlib import Path
import sys
from zipfile import ZipFile, ZIP_DEFLATED

RELEASE = "Trimlight-Home-2.0.0-rc.1"
FILES = """
HOME2.md HomeService.ps1 home_service.py
FAMILY.md CONTROL_CENTER.md MOBILE.md OFFLINE.md COMPANION.md
InstallHome.cmd StartMyHome.cmd PairPhone.cmd TrimlightHome.cmd HomeAdmin.cmd trimlight-home.service
portable_home.py home_network.py family_host.py center_backup.py companion_app.py companion_config.py
control_center.py mobile_app.py trimlight_automation.py trimlight_companion.py
trimlight_edge.py trimlight_home.py trimlight_library.py trimlight_mobile.py
trimlight_offline.py trimlight_safety.py trimlight_simulator.py trimlight_storage.py
trimlight_week.py requirements-companion.txt
family/home.css family/home.js family/index.html family/light.svg
trimlight-web/center.html trimlight-web/companion.html trimlight-web/dashboard.html
trimlight-web/mobile-login.html trimlight-web/simulator.html trimlight-web/data/animations.json
trimlight-web/static/center.css trimlight-web/static/center.js
trimlight-web/static/companion.css trimlight-web/static/companion.js
trimlight-web/static/dashboard.css trimlight-web/static/dashboard.js
trimlight-web/static/library.css trimlight-web/static/library.js trimlight-web/static/photos.js
trimlight-web/static/simulator.css trimlight-web/static/simulator.js
""".split()


def build(output):
    root = Path(__file__).resolve().parent
    files = [root/name for name in FILES]
    if any(p.resolve() != p or not p.is_file() or p.stat().st_nlink != 1 for p in files):
        raise ValueError("Missing or linked package file")
    with ZipFile(output,"x",compression=ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, RELEASE+"/"+path.relative_to(root).as_posix())


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv)>1 else RELEASE+".zip")
