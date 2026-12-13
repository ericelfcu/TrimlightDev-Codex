import sys
from pathlib import Path

# Direct execution puts only the web directory on the application search path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
try:
    from trimlight_safety import (offline, live_call, load_live_cli, offline_response,
                                  require_live, run_controller)
    # Latch the selection. Never load a live fallback after a simulator error.
    simulation = offline()
    if simulation:
        from trimlight_offline import create_dashboard
    else:
        require_live()
finally:
    sys.path.pop(0)

from flask import Flask, jsonify, render_template_string, request
from importlib.metadata import version

# Keep live handlers on a separate route table, never on the simulator.
_live = Flask(__name__)


@_live.before_request
def block_offline_requests():
    if simulation:
        return jsonify(error="Live dashboard disabled"), 503
    return offline_response(jsonify)


HTML = (Path(__file__).resolve().parent / "dashboard.html").read_text(encoding="utf-8")

@_live.route("/")
def home():
    return render_template_string(HTML, simulation=False, api_base="/api/", asset_base="/static/")


@_live.route("/api/controller")
def controller():
    try:
        cli = load_live_cli()

        response = live_call(cli.api_get, "oauth/resources/devices")
        devices = response.get("data") or []

        if not devices:
            return jsonify({
                "online": False,
                "message": "No controllers found"
            })

        device = devices[0]

        mode = {
            0: "Off",
            1: "Manual",
            2: "Timer"
        }.get(device.get("switchState"), "Unknown")

        return jsonify({
            "name": device.get("name"),
            "online": device.get("connectivity") == 1,
            "firmware": device.get("fwVersionName"),
            "mode": mode
        })

    except Exception:
        app.logger.exception("Controller request failed")
        return jsonify({
            "error": "Unable to retrieve controller status"
        }), 502




def _zone_session_path():
    return Path.home() / ".config/trimlight/dashboard-zone-session.json"


def _invalidate_zone_session():
    _zone_session_path().unlink(missing_ok=True)


def _activate_zone_session(control_type):
    import json
    import os
    import tempfile

    path = _zone_session_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=".dashboard-zone-session-",
        delete=False
    ) as f:
        temporary = Path(f.name)
        json.dump({"controlType": control_type}, f)
        f.write("\n")

    os.replace(temporary, path)


def _current_zone_session():
    import json

    path = _zone_session_path()

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as f:
        state = json.load(f)

    return state.get("controlType")


@_live.route("/api/preset/christmas", methods=["GET", "POST"])
def christmas_animation_settings():
    import json
    import os
    import tempfile

    path = Path.home() / ".config/trimlight/presets.json"

    try:
        with path.open(encoding="utf-8-sig") as f:
            presets = json.load(f)

        christmas = presets.get("Christmas")

        if not isinstance(christmas, dict):
            return jsonify({"error": "Christmas preset missing"}), 404

        if request.method == "GET":
            return jsonify({
                "success": True,
                "mode": int(christmas.get("Mode", 0)),
                "speed": int(christmas.get("Speed", 127)),
                "brightness": int(christmas.get("Brightness", 255))
            })

        data = request.get_json(silent=True) or {}

        mode = data.get("mode")
        speed = data.get("speed")
        brightness = data.get("brightness")

        if type(mode) is not int or mode not in (0, 1, 5):
            return jsonify({"error": "Invalid animation mode"}), 400

        for value, name in (
            (speed, "speed"),
            (brightness, "brightness")
        ):
            if type(value) is not int or not 1 <= value <= 255:
                return jsonify({
                    "error": f"Invalid {name}"
                }), 400

        christmas["Mode"] = mode
        christmas["Speed"] = speed
        christmas["Brightness"] = brightness

        directory = path.parent

        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=directory,
            prefix=".presets-",
            suffix=".tmp",
            delete=False
        ) as temp:
            json.dump(presets, temp, indent=2)
            temp.write("\n")
            temp_path = Path(temp.name)

        try:
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)

        return jsonify({
            "success": True,
            "message": "Christmas animation settings saved"
        })

    except Exception:
        app.logger.exception("Christmas preset settings failed")
        return jsonify({
            "error": "Unable to process Christmas settings"
        }), 500




@_live.route("/api/animation-presets", methods=["GET"])
def get_animation_preset_names():
    import json

    path = Path.home() / ".config/trimlight/presets.json"

    try:
        with path.open(encoding="utf-8") as f:
            presets = json.load(f)

        if not isinstance(presets, dict):
            raise ValueError("Preset file is not an object")

        return jsonify({
            "success": True,
            "presets": sorted(presets.keys())
        })

    except Exception:
        app.logger.exception("Unable to read preset names")
        return jsonify({
            "success": False,
            "error": "Unable to read preset names"
        }), 500


@_live.route("/api/animations", methods=["GET"])
def get_animation_catalog():
    import json

    catalog_path = (
        Path.home()
        / "trimlight-web"
        / "data"
        / "animations.json"
    )

    try:
        with catalog_path.open(encoding="utf-8") as f:
            catalog = json.load(f)

        return jsonify({
            "success": True,
            "custom": catalog.get("custom", []),
            "builtin": catalog.get("builtin", [])
        })

    except Exception:
        app.logger.exception("Unable to load animation catalog")
        return jsonify({
            "success": False,
            "error": "Unable to load animation catalog"
        }), 500


@_live.route("/api/action", methods=["POST"])
def action():
    from flask import request
    import subprocess
    import sys

    data = request.get_json(silent=True) or {}
    command = data.get("command")

    allowed_presets = {
        "Everyday", "Nebraska", "Christmas",
        "Halloween", "CandyCane", "ChristmasMagic"
    }

    if command == "preset":
        name = data.get("name")

        if name not in allowed_presets:
            return jsonify({"error": "Invalid preset"}), 400

        args = [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            "activate",
            name
        ]

    elif command == "saved_effect":
        effect_id = data.get("effectId")

        if type(effect_id) is not int or not 1 <= effect_id <= 60:
            return jsonify({"error": "Invalid effect ID"}), 400

        args = [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            "view-effect",
            str(effect_id)
        ]

    elif command == "timer":
        args = [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            "timer"
        ]

    else:
        return jsonify({"error": "Invalid command"}), 400

    try:
        result = run_controller(
            args,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            app.logger.error(
                "Trimlight command failed: %s",
                result.stderr
            )
            return jsonify({
                "error": "Trimlight command failed"
            }), 502

        _invalidate_zone_session()

        return jsonify({
            "success": True,
            "message": result.stdout.strip()
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Trimlight command timed out"
        }), 504






@_live.route("/api/zone/start", methods=["POST"])
def start_zone_mode():
    import subprocess
    import sys
    from flask import request

    data = request.get_json(silent=True) or {}
    mode = data.get("mode")

    if mode not in ("preserve", "off"):
        return jsonify({"error": "Invalid starting mode"}), 400

    args = [
        sys.executable,
        str(Path.home() / "trimlight-cli.py"),
        "zone-start",
        mode
    ]

    try:
        result = run_controller(
            args,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            return jsonify({
                "error": result.stderr.strip()
                         or "Unable to start Zone Control Mode"
            }), 502

        _activate_zone_session("static")

        return jsonify({
            "success": True,
            "message": result.stdout.strip()
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Zone initialization timed out"
        }), 504



@_live.route("/api/zone/on", methods=["POST"])
def api_zone_on():
    if _current_zone_session() == "animated":
        return jsonify(
            success=False,
            error="Static color commands are disabled during animated control."
        ), 409

    import sys

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone number"), 400

    result = run_controller(
        [sys.executable, str(Path.home() / "trimlight-cli.py"),
         "zone-on", str(zone)],
        capture_output=True,
        text=True,
        timeout=45
    )

    if result.returncode != 0:
        return jsonify(
            success=False,
            error=result.stderr.strip() or result.stdout.strip()
        ), 500

    return jsonify(success=True, zone=zone)


@_live.route("/api/zone/set", methods=["POST"])
def set_zone_color():
    if _current_zone_session() == "animated":
        return jsonify(
            success=False,
            error="Static color commands are disabled during animated control."
        ), 409

    import subprocess
    import sys
    from flask import request

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")
    color = data.get("color")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify({"error": "Invalid zone number"}), 400

    if not isinstance(color, str) or len(color) != 7:
        return jsonify({"error": "Invalid color format"}), 400

    if not color.startswith("#"):
        return jsonify({"error": "Color must start with #"}), 400

    try:
        color_value = int(color[1:], 16)
    except ValueError:
        return jsonify({"error": "Invalid RGB color"}), 400

    args = [
        sys.executable,
        str(Path.home() / "trimlight-cli.py"),
        "zone-set",
        str(zone),
        f"{color_value:06X}"
    ]

    try:
        result = run_controller(
            args,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            return jsonify({
                "error": result.stderr.strip()
                         or "Zone update failed"
            }), 502

        return jsonify({
            "success": True,
            "zone": zone,
            "color": f"#{color_value:06X}",
            "message": result.stdout.strip()
        })

    except subprocess.TimeoutExpired:
        return jsonify({
            "error": "Zone update timed out"
        }), 504





def _run_animated_zone_command(*arguments):
    import sys

    result = run_controller(
        [
            sys.executable,
            str(Path.home() / "trimlight-cli.py"),
            *arguments
        ],
        capture_output=True,
        text=True,
        timeout=45
    )

    if result.returncode:
        return jsonify({
            "success": False,
            "error": result.stderr.strip()
                     or result.stdout.strip()
                     or "Animated zone command failed"
        }), 502

    return jsonify({
        "success": True,
        "message": result.stdout.strip()
    })



def _friendly_animated_zone_error(response):
    """Convert known compatibility errors to readable messages."""
    if isinstance(response, tuple):
        flask_response, status = response[:2]
    else:
        flask_response = response
        status = response.status_code

    if status < 400:
        return response

    payload = flask_response.get_json(silent=True) or {}
    error = str(payload.get("error", ""))

    if "does not have 18 independent zone segments" in error:
        return jsonify(
            success=False,
            error=(
                "This animation does not support independent zone "
                "control. Select an effect with 18 zone-aligned "
                "segments, such as ChristmasSparkle, and try again."
            )
        ), 409

    return response


@_live.route("/api/zone/animated/start", methods=["POST"])
def api_animated_zone_start():
    result = _run_animated_zone_command("animated-zone-start")
    result = _friendly_animated_zone_error(result)

    if isinstance(result, tuple):
        return result

    if result.status_code != 200:
        return result

    payload = result.get_json(silent=True) or {}

    if payload.get("success") is not True:
        return result

    _activate_zone_session("animated")
    return result


@_live.route("/api/zone/animated/off", methods=["POST"])
def api_animated_zone_off():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    return _run_animated_zone_command(
        "animated-zone-off", str(zone)
    )


@_live.route("/api/zone/animated/on", methods=["POST"])
def api_animated_zone_on():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    return _run_animated_zone_command(
        "animated-zone-on", str(zone)
    )


@_live.route("/api/zone/animated/color", methods=["POST"])
def api_animated_zone_color():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")
    color = data.get("color")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    import re

    if not isinstance(color, str) or not re.fullmatch(
        r"#[0-9A-Fa-f]{6}", color
    ):
        return jsonify(success=False, error="Invalid RGB color"), 400

    return _run_animated_zone_command(
        "animated-zone-color", str(zone), color[1:]
    )


@_live.route("/api/zone/animated/restore", methods=["POST"])
def api_animated_zone_restore():
    if _current_zone_session() != "animated":
        return jsonify(
            success=False,
            error="Start Animated Zone Control first."
        ), 409

    data = request.get_json(silent=True) or {}
    zone = data.get("zone")

    if type(zone) is not int or not 1 <= zone <= 18:
        return jsonify(success=False, error="Invalid zone"), 400

    return _run_animated_zone_command(
        "animated-zone-restore", str(zone)
    )


@_live.route("/api/zone/state")
def get_zone_state():
    import json

    animated_path = (
        Path.home() /
        ".config/trimlight/animated-zone-state.json"
    )

    if _current_zone_session() == "animated" and animated_path.exists():
        try:
            with animated_path.open(encoding="utf-8-sig") as f:
                animated = json.load(f)

            if animated.get("active") is True:
                disabled = animated.get("disabledZones", [])

                if len(disabled) == 18:
                    return jsonify({
                        "active": True,
                        "controlType": "animated",
                        "effectName": animated.get("effectName"),
                        "disabledZones": disabled,
                        "colors": [
                            "#{:06X}".format(
                                (
                                    animated.get("colorOverrides")
                                    or [None] * 18
                                )[i]
                                if (
                                    animated.get("colorOverrides")
                                    or [None] * 18
                                )[i] is not None
                                else [
                                    p for p in
                                    animated["originalEffect"]["pixels"]
                                    if p.get("count", 0) > 0
                                ][i]["color"]
                            )
                            for i in range(18)
                        ]
                    })
        except Exception:
            app.logger.exception("Unable to read animated state")

    state_path = (
        Path.home() /
        ".config/trimlight/zone-control-state.json"
    )

    try:
        with state_path.open(encoding="utf-8") as f:
            state = json.load(f)

        colors = state.get("colors")

        if not isinstance(colors, list) or len(colors) != 18:
            return jsonify({
                "error": "Invalid zone configuration"
            }), 500

        if any(
            type(color) is not int or not 0 <= color <= 16777215
            for color in colors
        ):
            return jsonify({
                "error": "Invalid zone color values"
            }), 500

        return jsonify({
            "active": (
                state.get("active") is True
                and _current_zone_session() == "static"
            ),
            "controlType": "static",
            "mode": state.get("mode"),
            "speed": state.get("speed"),
            "brightness": state.get("brightness"),
            "colors": [
                f"#{color:06X}" for color in colors
            ]
        })

    except Exception:
        app.logger.exception("Unable to read zone state")
        return jsonify({
            "error": "Unable to read zone state"
        }), 500


@_live.route("/api/zones")
def get_zones():
    import json

    try:
        zone_path = Path.home() / ".config/trimlight/zones.json"

        with zone_path.open(encoding="utf-8-sig") as f:
            zones = json.load(f)

        if len(zones) != 18:
            return jsonify({
                "error": "Expected exactly 18 zones"
            }), 500

        return jsonify({"zones": zones})

    except Exception:
        app.logger.exception("Unable to retrieve zones")
        return jsonify({
            "error": "Unable to retrieve zones"
        }), 500


@_live.route("/api/schedules")
def schedules():
    try:
        cli = load_live_cli()

        devices = live_call(cli.api_get, "oauth/resources/devices").get("data") or []

        if len(devices) != 1:
            return jsonify({"error": "Controller not found"}), 502

        device_id = devices[0]["deviceId"]
        result = live_call(cli.api_post, "device/get", device_id, {})

        if result.get("code") != 0:
            return jsonify({"error": "Schedule retrieval failed"}), 502

        payload = result.get("payload") or {}
        effects = payload.get("effects") or []

        names = {
            e["id"]: e.get("name", "Unknown")
            for e in effects if "id" in e
        }

        daily = []
        for item in payload.get("daily") or []:
            effect_id = item.get("effectId")
            daily.append({
                "id": item.get("id"),
                "enabled": item.get("enable"),
                "effect": names.get(effect_id, f"Effect {effect_id}"),
                "effectId": effect_id,
                "start": item.get("startTime"),
                "end": item.get("endTime"),
                "repetition": item.get("repetition")
            })

        effect_options = [
            {
                "id": effect.get("id"),
                "name": effect.get("name", f"Effect {effect.get('id')}")
            }
            for effect in effects
            if effect.get("id") is not None
        ]

        current_datetime = payload.get("currentDatetime") or {}

        return jsonify({
            "schedules": daily,
            "effects": effect_options,
            "currentDate": {
                "month": current_datetime.get("month"),
                "day": current_datetime.get("day")
            },
            "controllerDateTime": current_datetime
        })

    except Exception:
        app.logger.exception("Schedule retrieval failed")
        return jsonify({"error": "Unable to retrieve schedules"}), 502



@_live.route("/api/schedules/save", methods=["POST"])
def save_schedule():

    def valid_time(value):
        return (
            isinstance(value, dict)
            and type(value.get("hours")) is int
            and type(value.get("minutes")) is int
            and 0 <= value["hours"] <= 23
            and 0 <= value["minutes"] <= 59
        )

    def schedule_fields(item):
        return {
            "id": item.get("id"),
            "enable": item.get("enable"),
            "effectId": item.get("effectId"),
            "repetition": item.get("repetition"),
            "startTime": item.get("startTime"),
            "endTime": item.get("endTime")
        }

    try:
        # Only accept JSON requests from this local dashboard.
        if request.mimetype != "application/json":
            return jsonify({"error": "JSON required"}), 415

        origin = request.headers.get("Origin")
        expected_origin = "http://127.0.0.1:5001"

        if origin != expected_origin:
            return jsonify({
                "error": "Request origin not authorized"
            }), 403

        data = request.get_json(silent=True)

        if not isinstance(data, dict):
            return jsonify({"error": "Invalid JSON request"}), 400

        proposed = data.get("proposed")
        original = data.get("original")

        if not isinstance(proposed, dict) or not isinstance(original, dict):
            return jsonify({"error": "Missing schedule information"}), 400

        schedule_id = proposed.get("id")

        if type(schedule_id) is not int or schedule_id not in (0, 1):
            return jsonify({"error": "Invalid schedule ID"}), 400

        if original.get("id") != schedule_id:
            return jsonify({"error": "Schedule ID mismatch"}), 400

        if type(proposed.get("enable")) is not bool:
            return jsonify({"error": "Invalid enabled status"}), 400

        if type(proposed.get("effectId")) is not int:
            return jsonify({"error": "Invalid effect ID"}), 400

        if (
            type(proposed.get("repetition")) is not int
            or proposed["repetition"] not in (0, 1, 2, 3)
        ):
            return jsonify({"error": "Invalid repetition"}), 400

        if not valid_time(proposed.get("startTime")):
            return jsonify({"error": "Invalid start time"}), 400

        if not valid_time(proposed.get("endTime")):
            return jsonify({"error": "Invalid end time"}), 400

        cli = load_live_cli()

        devices = live_call(cli.api_get, "oauth/resources/devices").get("data") or []

        if len(devices) != 1:
            return jsonify({"error": "Controller not found"}), 502

        device_id = devices[0]["deviceId"]

        before = live_call(cli.api_post, "device/get", device_id, {}).get("payload") or {}

        matching = [
            item for item in before.get("daily") or []
            if item.get("id") == schedule_id
        ]

        if len(matching) != 1:
            return jsonify({"error": "Schedule not found"}), 409

        current = schedule_fields(matching[0])

        if current != schedule_fields(original):
            return jsonify({
                "error": "Schedule changed on controller. Refresh before saving."
            }), 409

        available_effects = {
            effect.get("id")
            for effect in before.get("effects") or []
            if type(effect.get("id")) is int
        }

        if proposed["effectId"] not in available_effects:
            return jsonify({"error": "Effect is not stored on controller"}), 400

        controller_time = before.get("currentDatetime") or {}
        month = controller_time.get("month")
        day = controller_time.get("day")

        if (
            type(month) is not int
            or type(day) is not int
            or not 1 <= month <= 12
            or not 1 <= day <= 31
        ):
            return jsonify({"error": "Controller date unavailable"}), 409

        # Compare controller date against the phone's submitted date.
        client_date = data.get("clientDate")

        if not isinstance(client_date, dict):
            return jsonify({"error": "Phone date is required"}), 400

        if (
            type(client_date.get("year")) is not int
            or type(client_date.get("month")) is not int
            or type(client_date.get("day")) is not int
        ):
            return jsonify({"error": "Invalid phone date"}), 400

        controller_year = controller_time.get("year")

        if type(controller_year) is not int:
            return jsonify({"error": "Controller year unavailable"}), 409

        if controller_year < 100:
            controller_year += 2000

        if (
            controller_year != client_date["year"]
            or month != client_date["month"]
            or day != client_date["day"]
        ):
            return jsonify({
                "error": "Controller date does not match phone date. "
                         "Check controller clock before saving."
            }), 409

        save_payload = {
            **schedule_fields(proposed),
            "currentDate": {"month": month, "day": day}
        }

        live_call(cli.api_post, "device/daily/save", device_id, save_payload)

        after = live_call(cli.api_post, "device/get", device_id, {}).get("payload") or {}

        verified = [
            item for item in after.get("daily") or []
            if item.get("id") == schedule_id
        ]

        if len(verified) != 1 or (
            schedule_fields(verified[0]) != schedule_fields(proposed)
        ):
            return jsonify({
                "error": "Save sent, but controller verification did not match."
            }), 502

        return jsonify({
            "success": True,
            "verified": True,
            "message": "Schedule saved and verified on controller."
        })

    except Exception:
        app.logger.exception("Schedule save failed")
        return jsonify({
            "error": "Schedule operation failed. Check controller before retrying."
        }), 502


@_live.route("/api/health")
def health():
    return jsonify({
        "status": "ok",
        "application": "Trimlight Control",
        "flask_version": version("flask")
    })





# === ANIMATION PREVIEW SESSION SUPPORT ===

def _animation_preview_session_path():
    return (
        Path.home()
        / ".config/trimlight/animation-preview-session.json"
    )


def _read_animation_preview_session():
    import json

    path = _animation_preview_session_path()

    if not path.exists():
        return None

    with path.open(encoding="utf-8") as f:
        session = json.load(f)

    if not isinstance(session, dict):
        raise RuntimeError("Invalid animation preview session.")

    if session.get("version") != 1:
        raise RuntimeError("Unsupported preview session version.")

    if session.get("originalMode") not in (0, 1, 2):
        raise RuntimeError("Invalid original controller mode.")

    if session["originalMode"] == 1:
        effect = session.get("originalEffect")
        required = (
            "category", "mode", "speed",
            "brightness", "pixels"
        )

        if not isinstance(effect, dict):
            raise RuntimeError("Missing original effect.")

        if any(key not in effect for key in required):
            raise RuntimeError("Incomplete original effect.")

    return session


def _save_animation_preview_session(session):
    import json
    import os
    import tempfile

    path = _animation_preview_session_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    temporary = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=path.parent,
            prefix=".animation-preview-",
            suffix=".tmp",
            delete=False
        ) as f:
            temporary = Path(f.name)
            os.chmod(temporary, 0o600)
            json.dump(session, f, indent=2)
            f.write("\n")

        os.replace(temporary, path)

    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _clear_animation_preview_session():
    _animation_preview_session_path().unlink(
        missing_ok=True
    )

# === END ANIMATION PREVIEW SESSION SUPPORT ===



# === ANIMATION PREVIEW STATUS API ===

@_live.route("/api/animation-preview/status", methods=["GET"])
def animation_preview_status():
    try:
        session = _read_animation_preview_session()

        if session is None:
            return jsonify({
                "active": False,
                "restoreAvailable": False,
                "originalMode": None
            })

        mode = session["originalMode"]

        return jsonify({
            "active": True,
            "restoreAvailable": True,
            "originalMode": {
                0: "Off",
                1: "Manual",
                2: "Timer"
            }[mode]
        })

    except Exception:
        app.logger.exception(
            "Unable to read animation preview session"
        )
        return jsonify({
            "error": "Unable to read preview session"
        }), 500

# === END ANIMATION PREVIEW STATUS API ===



# === ANIMATION PREVIEW VALIDATION ===

def _validate_animation_preview(data):
    if not isinstance(data, dict):
        raise ValueError("Invalid preview request.")

    category = data.get("category")
    mode = data.get("mode")
    speed = data.get("speed")
    brightness = data.get("brightness")

    if type(category) is not int or category not in (0, 1):
        raise ValueError("Invalid animation category.")

    maximum_mode = 179 if category == 0 else 16

    if (
        type(mode) is not int
        or not 0 <= mode <= maximum_mode
    ):
        raise ValueError("Invalid animation mode.")

    for name, value in (
        ("speed", speed),
        ("brightness", brightness)
    ):
        if type(value) is not int or not 0 <= value <= 255:
            raise ValueError("Invalid " + name + ".")

    result = {
        "category": category,
        "mode": mode,
        "speed": speed,
        "brightness": brightness
    }

    if category == 0:
        pixel_len = data.get("pixelLen", 10)
        reverse = data.get("reverse", False)

        if (
            type(pixel_len) is not int
            or not 1 <= pixel_len <= 90
        ):
            raise ValueError("Invalid built-in pixel length.")

        if type(reverse) is not bool:
            raise ValueError("Invalid reverse setting.")

        result["pixelLen"] = pixel_len
        result["reverse"] = reverse

    else:
        pixels = data.get("pixels")

        if (
            not isinstance(pixels, list)
            or not 1 <= len(pixels) <= 30
        ):
            raise ValueError("Invalid custom pixel configuration.")

        validated = []

        for index, pixel in enumerate(pixels):
            if not isinstance(pixel, dict):
                raise ValueError("Invalid pixel segment.")

            if pixel.get("index") != index:
                raise ValueError("Pixel indices must be sequential.")

            count = pixel.get("count")
            color = pixel.get("color")
            disabled = pixel.get("disable")

            if type(count) is not int or not 0 <= count <= 60:
                raise ValueError("Invalid pixel count.")

            if (
                type(color) is not int
                or not 0 <= color <= 16777215
            ):
                raise ValueError("Invalid pixel color.")

            if type(disabled) is not bool:
                raise ValueError("Invalid pixel disable flag.")

            validated.append({
                "index": index,
                "count": count,
                "color": color,
                "disable": disabled
            })

        result["pixels"] = validated

    return result

# === END ANIMATION PREVIEW VALIDATION ===



# === LIVE ANIMATION PREVIEW API ===

_animation_preview_lock = __import__("threading").Lock()


def _animation_preview_cli():
    return load_live_cli("trimlight_preview_cli")


def _animation_preview_controller(cli):
    devices = (
        live_call(cli.api_get, "oauth/resources/devices").get("data") or []
    )

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    result = live_call(cli.api_post, "device/get", device_id, {})
    payload = result.get("payload") or {}

    mode = payload.get("switchState")

    if type(mode) is not int or mode not in (0, 1, 2):
        raise RuntimeError("Unknown controller operating mode.")

    return device_id, payload


def _animation_preview_capture(payload):
    import copy

    mode = payload["switchState"]
    session = {
        "version": 1,
        "originalMode": mode,
        "originalEffect": None,
        "lastPreview": None
    }

    if mode == 1:
        effect = payload.get("currentEffect")

        if not isinstance(effect, dict):
            raise RuntimeError(
                "Cannot capture the current Manual effect."
            )

        category = effect.get("category")
        required = [
            "category", "mode", "speed", "brightness"
        ]

        if category == 0:
            required += ["pixelLen", "reverse"]
        elif category == 1:
            required += ["pixels"]
        else:
            raise RuntimeError("Unknown current effect category.")

        if any(key not in effect for key in required):
            raise RuntimeError(
                "Current effect is incomplete; preview refused."
            )

        captured = {
            key: copy.deepcopy(effect[key])
            for key in required
        }

        # Validate the captured effect before saving it.
        session["originalEffect"] = (
            _validate_animation_preview(captured)
        )

    return session


@_live.route("/api/animation-preview/start", methods=["POST"])
def animation_preview_start():
    import copy

    data = request.get_json(silent=True)

    try:
        effect = _validate_animation_preview(data)
    except ValueError as exc:
        return jsonify(
            success=False,
            error=str(exc)
        ), 400

    if not _animation_preview_lock.acquire(blocking=False):
        return jsonify(
            success=False,
            error="Another animation preview is in progress."
        ), 409

    try:
        cli = _animation_preview_cli()
        device_id, payload = _animation_preview_controller(cli)

        session = _read_animation_preview_session()

        if session is None:
            session = _animation_preview_capture(payload)
            _save_animation_preview_session(session)

        else:
            if not _animation_preview_matches_controller(
                session, payload
            ):
                return jsonify(
                    success=False,
                    error=(
                        "Controller effect changed outside the "
                        "preview session. Preview refused."
                    )
                ), 409

        if payload["switchState"] != 1:
            live_call(cli.api_post,
                "device/update",
                device_id,
                {"switchState": 1}
            )

        live_call(cli.api_post,
            "device/effect/preview",
            device_id,
            effect
        )

        session["lastPreview"] = copy.deepcopy(effect)
        _save_animation_preview_session(session)

        _invalidate_zone_session()

        return jsonify(
            success=True,
            message="Animation preview activated.",
            mode="Manual",
            restoreAvailable=True
        )

    except Exception:
        app.logger.exception("Animation preview failed")
        return jsonify(
            success=False,
            error=(
                "Animation preview failed. "
                "Check controller status before retrying."
            )
        ), 502

    finally:
        _animation_preview_lock.release()

# === END LIVE ANIMATION PREVIEW API ===



# === ANIMATION PREVIEW RESTORE API ===

@_live.route("/api/animation-preview/restore", methods=["POST"])
def animation_preview_restore():

    if not _animation_preview_lock.acquire(blocking=False):
        return jsonify(
            success=False,
            error="Another preview operation is in progress."
        ), 409

    try:
        session = _read_animation_preview_session()

        if session is None:
            return jsonify(
                success=False,
                error="No previous animation preview to restore."
            ), 409

        cli = _animation_preview_cli()
        device_id, payload = _animation_preview_controller(cli)

        original_mode = session["originalMode"]

        if not _animation_preview_matches_controller(
            session, payload
        ):
            return jsonify(
                success=False,
                error=(
                    "Controller effect no longer matches the "
                    "preview session. Automatic restore refused."
                )
            ), 409

        if original_mode == 1:
            effect = session["originalEffect"]

            if not isinstance(effect, dict):
                raise RuntimeError(
                    "Original Manual effect is missing."
                )

            effect = _validate_animation_preview(effect)

            if payload["switchState"] != 1:
                live_call(cli.api_post,
                    "device/update",
                    device_id,
                    {"switchState": 1}
                )

            live_call(cli.api_post,
                "device/effect/preview",
                device_id,
                effect
            )

            message = "Previous Manual effect restored."

        elif original_mode == 2:
            live_call(cli.api_post,
                "device/update",
                device_id,
                {"switchState": 2}
            )

            message = "Controller returned to Timer mode."

        elif original_mode == 0:
            live_call(cli.api_post,
                "device/update",
                device_id,
                {"switchState": 0}
            )

            message = "Controller returned to Off mode."

        else:
            raise RuntimeError("Invalid original controller mode.")

        _clear_animation_preview_session()
        _invalidate_zone_session()

        return jsonify(
            success=True,
            message=message,
            restoreAvailable=False
        )

    except Exception:
        app.logger.exception(
            "Animation preview restoration failed"
        )
        return jsonify(
            success=False,
            error=(
                "Unable to restore previous controller state. "
                "Preview session has been preserved."
            )
        ), 502

    finally:
        _animation_preview_lock.release()

# === END ANIMATION PREVIEW RESTORE API ===



# === ANIMATION PREVIEW EFFECT VERIFICATION ===

def _animation_effect_fingerprint(effect):
    import hashlib
    import json

    if not isinstance(effect, dict):
        raise ValueError("Invalid controller effect.")

    category = effect.get("category")

    if category == 0:
        fields = (
            "category", "mode", "speed",
            "brightness", "pixelLen", "reverse"
        )
    elif category == 1:
        fields = (
            "category", "mode", "speed",
            "brightness", "pixels"
        )
    else:
        raise ValueError("Unknown effect category.")

    normalized = {
        key: effect.get(key)
        for key in fields
    }

    if any(value is None for value in normalized.values()):
        raise ValueError("Incomplete controller effect.")

    encoded = json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":")
    ).encode("utf-8")

    return hashlib.sha256(encoded).hexdigest()


def _animation_preview_matches_controller(session, payload):
    if not isinstance(session, dict):
        return False

    expected = session.get("lastPreview")

    if not isinstance(expected, dict):
        return False

    if payload.get("switchState") != 1:
        return False

    actual = payload.get("currentEffect")

    if not isinstance(actual, dict):
        return False

    fields = ("category", "mode", "speed", "brightness")

    if any(expected.get(k) != actual.get(k) for k in fields):
        return False

    if expected.get("category") == 0:
        return (
            expected.get("pixelLen") == actual.get("pixelLen")
            and expected.get("reverse") == actual.get("reverse")
        )

    if expected.get("category") != 1:
        return False

    expected_pixels = expected.get("pixels")
    actual_pixels = actual.get("pixels")

    if not isinstance(expected_pixels, list):
        return False

    if not isinstance(actual_pixels, list):
        return False

    if len(actual_pixels) < len(expected_pixels):
        return False

    if actual_pixels[:len(expected_pixels)] != expected_pixels:
        return False

    extra = actual_pixels[len(expected_pixels):]

    return all(
        isinstance(pixel, dict)
        and pixel.get("count") == 0
        for pixel in extra
    )


# === END ANIMATION PREVIEW EFFECT VERIFICATION ===




# trimlight-preset-details-v1
@_live.route("/api/animation-preview/preset")
def animation_preview_preset_details():
    import json

    name = request.args.get("name", "")
    path = Path.home() / ".config/trimlight/presets.json"

    try:
        presets = json.loads(path.read_text())
        preset = presets.get(name)

        if not isinstance(preset, dict):
            return jsonify(success=False, error="Preset not found"), 404

        colors = preset.get("Colors")

        if not colors:
            zones = preset.get("Zones", {})
            colors = list(dict.fromkeys(zones.values()))

        count = preset.get("BulbsPerColor", 1)

        if (
            not isinstance(colors, list)
            or not colors
            or type(count) is not int
            or count < 1
        ):
            raise ValueError("Invalid preset configuration")

        return jsonify(
            success=True,
            colors=colors,
            bulbsPerColor=count
        )

    except (OSError, ValueError, TypeError, AttributeError):
        return jsonify(
            success=False,
            error="Unable to read preset configuration"
        ), 500

app = create_dashboard() if simulation else _live

if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5002 if simulation else 5001,
        debug=False,
        load_dotenv=not simulation,
        use_reloader=False
    )
