"""Live-only boundaries. Never cache the process's offline setting."""

import importlib.util
import json
import os
import subprocess
import urllib.request
from pathlib import Path


class OfflineError(RuntimeError):
    """A live operation was requested in an offline process."""


def offline():
    return "TRIMLIGHT_OFFLINE" in os.environ


def require_live():
    if offline():
        raise OfflineError("Live Trimlight access disabled. Use trimlight_simulator.Controller.")


def live_call(operation, *args, **kwargs):
    """Check at dispatch, including for previously obtained callables."""
    require_live()
    return operation(*args, **kwargs)


def read_credentials(path):
    with live_call(path.open, "r") as stream:
        return live_call(json.load, stream)


def open_http(request):
    return live_call(urllib.request.urlopen, request, timeout=20)


def run_controller(args, **options):
    return live_call(subprocess.run, args, **options)


def offline_response(jsonify):
    """Flask before-request decision, with the response factory supplied by the caller."""
    if offline():
        return jsonify({"error": "Live Trimlight access disabled"}), 503
    return None


class LiveController:
    """Keep the runtime check on calls to an already loaded external CLI."""

    def __init__(self, module):
        self._module = module

    def api_get(self, endpoint):
        return live_call(self._module.api_get, endpoint)

    def api_post(self, endpoint, device_id, payload):
        return live_call(self._module.api_post, endpoint, device_id, payload)


def load_live_cli(name="trimlight_cli"):
    require_live()
    path = Path.home() / "trimlight-cli.py"
    spec = live_call(importlib.util.spec_from_file_location, name, str(path))
    cli = live_call(importlib.util.module_from_spec, spec)
    live_call(spec.loader.exec_module, cli)
    return LiveController(cli)
