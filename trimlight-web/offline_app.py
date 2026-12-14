"""Dedicated loopback simulator entry point. Never import the production dashboard."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from trimlight_safety import OfflineError, offline
    if not offline():
        raise OfflineError("Set TRIMLIGHT_OFFLINE before starting the simulator")
    from trimlight_offline import create_dashboard, PORT
finally:
    sys.path.pop(0)

app = create_dashboard(center=True)

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=PORT, debug=False, use_reloader=False, load_dotenv=False)
