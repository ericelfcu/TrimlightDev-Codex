from trimlight_safety import open_http, read_credentials, require_live

require_live()

import base64
import hashlib
import hmac
import json
import sys
import time
import urllib.request
from pathlib import Path

BASE_URL = "https://trimlight.ledhue.com/trimlight/v1"

credentials_path = Path.home() / ".config/trimlight/credentials.json"

credentials = read_credentials(credentials_path)

client_id = credentials["client_id"]
client_secret = credentials["client_secret"]

def api_get(endpoint):
    require_live()
    timestamp = str(int(time.time() * 1000))
    message = f"Trimlight|{client_id}|{timestamp}"

    signature = base64.b64encode(
        hmac.new(
            client_secret.encode(),
            message.encode(),
            hashlib.sha256
        ).digest()
    ).decode()

    headers = {
        "Authorization": signature,
        "S-ClientId": client_id,
        "S-Timestamp": timestamp
    }

    request = urllib.request.Request(
        f"{BASE_URL}/{endpoint}",
        headers=headers
    )

    with open_http(request) as response:
        result = json.load(response)

    if result.get("code") != 0:
        raise RuntimeError(
            f"API error: {result.get('code')} {result.get('desc')}"
        )

    return result.get("payload") or {}

def api_post(endpoint, device_id, payload):
    require_live()
    timestamp = str(int(time.time() * 1000))
    message = f"Trimlight|{client_id}|{timestamp}"

    signature = base64.b64encode(
        hmac.new(
            client_secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256
        ).digest()
    ).decode("ascii")

    headers = {
        "Authorization": signature,
        "S-ClientId": client_id,
        "S-Timestamp": timestamp,
        "Content-Type": "application/json"
    }

    body = json.dumps({
        "deviceId": device_id,
        "payload": payload
    }).encode("utf-8")

    request = urllib.request.Request(
        f"{BASE_URL}/oauth/resources/{endpoint}",
        data=body,
        headers=headers,
        method="POST"
    )

    with open_http(request) as response:
        result = json.load(response)

    if result.get("code") != 0:
        raise RuntimeError(
            f"API error: {result.get('code')} {result.get('desc')}"
        )

    return result


def status():
    payload = api_get("oauth/resources/devices")
    devices = payload.get("data") or []

    if not devices:
        print("No Trimlight controllers found.")
        return

    for device in devices:
        print("\nController:", device.get("name"))
        print("Online:", device.get("connectivity") == 1)
        print("Firmware:", device.get("fwVersionName"))

        mode = {
            0: "Off",
            1: "Manual",
            2: "Timer"
        }.get(device.get("switchState"), "Unknown")

        print("Mode:", mode)

def list_presets():
    preset_path = Path.home() / ".config/trimlight/presets.json"

    with preset_path.open(encoding="utf-8-sig") as f:
        presets = json.load(f)

    print(f"\\nTrimlight Presets ({len(presets)}):\\n")

    for name, config in presets.items():
        print(f"{name}")
        print(f"  Description: {config.get('Description', '')}")
        print(f"  Brightness: {config.get('Brightness', '')}")
        print()



def activate_zone_preset(name, preset):
    zone_path = Path.home() / ".config/trimlight/zones.json"

    with zone_path.open(encoding="utf-8-sig") as f:
        zones = json.load(f)

    colors = {
        "Red": 16711680,
        "Green": 65280,
        "Blue": 255,
        "White": 16777215,
        "Yellow": 16776960,
        "Purple": 8388736,
        "Orange": 16753920,
        "Off": 0
    }

    if len(zones) != 18 or len(preset["Zones"]) != 18:
        raise RuntimeError("Expected exactly 18 zones.")

    pixels = []

    for zone in sorted(zones, key=lambda z: int(z["Zone"])):
        number = int(zone["Zone"])
        color_name = preset["Zones"][str(number)]

        pixels.append({
            "index": number - 1,
            "count": int(zone["Count"]),
            "color": colors[color_name],
            "disable": False
        })

    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    print(f"Activating zone preset: {name}")

    api_post("device/update", device_id, {
        "switchState": 1
    })

    time.sleep(2)

    effect = {
        "category": 1,
        "mode": 0,
        "speed": 127,
        "brightness": int(preset.get("Brightness", 255)),
        "pixels": pixels
    }

    api_post("device/effect/preview", device_id, effect)
    save_active_effect(name, "preset", effect)

    print(f"Zone preset activated: {name}")
    print("Controller mode: Manual")
    print("Existing timer schedules were not edited.")


def activate_preset(name):
    preset_path = Path.home() / ".config/trimlight/presets.json"

    with preset_path.open(encoding="utf-8-sig") as f:
        presets = json.load(f)

    matches = [
        (key, value) for key, value in presets.items()
        if key.lower() == name.lower()
    ]

    if not matches:
        print(f"Preset not found: {name}")
        return

    preset_name, preset = matches[0]

    if preset.get("Type") != "Pattern":
        return activate_zone_preset(preset_name, preset)

    colors = {
        "Red": 16711680,
        "Green": 65280,
        "Blue": 255,
        "White": 16777215,
        "Yellow": 16776960,
        "Purple": 8388736,
        "Orange": 16753920,
        "Off": 0
    }

    pixels = []

    for index, color in enumerate(preset["Colors"]):
        pixels.append({
            "index": index,
            "count": int(preset.get("BulbsPerColor", 1)),
            "color": colors[color],
            "disable": False
        })

    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError(
            f"Expected one controller; found {len(devices)}."
        )

    device_id = devices[0]["deviceId"]

    print(f"Activating preset: {preset_name}")

    api_post("device/update", device_id, {
        "switchState": 1
    })

    time.sleep(2)

    effect = {
        "category": 1,
        "mode": int(preset.get("Mode", 0)),
        "speed": int(preset.get("Speed", 127)),
        "brightness": int(preset.get("Brightness", 255)),
        "pixels": pixels
    }

    api_post("device/effect/preview", device_id, effect)
    save_active_effect(preset_name, "preset", effect)

    print(f"Preset activated: {preset_name}")
    print("Controller mode: Manual")
    print("Your saved timer schedule was not edited.")



def set_timer_mode():
    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    api_post("device/update", device_id, {
        "switchState": 2
    })

    print("Controller switched to Timer mode.")
    print("Existing schedules were not modified.")



def show_schedule():
    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    result = api_post("device/get", device_id, {})
    payload = result.get("payload") or {}

    schedules = payload.get("daily") or []
    effects = payload.get("effects") or []

    effect_names = {
        e["id"]: e.get("name", f"Effect {e['id']}")
        for e in effects
        if "id" in e
    }

    def format_time(value):
        hour = int(value.get("hours", 0))
        minute = int(value.get("minutes", 0))
        suffix = "AM" if hour < 12 else "PM"
        display_hour = hour % 12 or 12
        return f"{display_hour}:{minute:02d} {suffix}"

    print("\nTrimlight Daily Schedules")
    print("-------------------------")

    if not schedules:
        print("No daily schedules returned.")
        return

    for schedule in schedules:
        schedule_id = schedule.get("id", 0)
        enabled = "Enabled" if schedule.get("enable") else "Disabled"
        effect_id = schedule.get("effectId")
        effect_name = effect_names.get(effect_id, f"Effect {effect_id}")

        print(f"\nSchedule {schedule_id + 1}: {enabled}")
        print(f"  Effect: {effect_name} (ID {effect_id})")
        print(f"  Start: {format_time(schedule.get('startTime') or {})}")
        print(f"  End: {format_time(schedule.get('endTime') or {})}")
        print(f"  Repetition: {schedule.get('repetition')}")



def view_saved_effect(effect_id):
    """Activate an existing controller-saved effect by ID."""
    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    result = api_post("device/get", device_id, {})
    if result.get("code") != 0:
        raise RuntimeError("Unable to retrieve controller effects.")

    effects = (result.get("payload") or {}).get("effects") or []

    matching = [
        effect for effect in effects
        if effect.get("id") == effect_id
    ]

    if len(matching) != 1:
        raise RuntimeError(
            f"Effect ID {effect_id} not found on controller."
        )

    effect_name = matching[0].get("name", str(effect_id))

    result = api_post("device/update", device_id, {
        "switchState": 1
    })
    if result.get("code") != 0:
        raise RuntimeError("Unable to switch to Manual mode.")

    result = api_post("device/effect/view", device_id, {
        "id": effect_id
    })
    if result.get("code") != 0:
        raise RuntimeError("Unable to activate saved effect.")

    saved = matching[0]

    effect = {
        key: saved[key]
        for key in ("category", "mode", "speed", "brightness", "pixels")
    }

    save_active_effect(effect_name, "saved_effect", effect)

    print(f"Activated saved effect: {effect_name} (ID {effect_id})")



def load_zone_configuration():
    """Load and validate the 18 configured lighting zones."""
    zone_path = Path.home() / ".config/trimlight/zones.json"

    with zone_path.open(encoding="utf-8-sig") as f:
        zones = json.load(f)

    if len(zones) != 18:
        raise RuntimeError("Expected exactly 18 zones.")

    zones = sorted(zones, key=lambda z: int(z["Zone"]))

    expected_start = 1

    for expected_number, zone in enumerate(zones, start=1):
        number = int(zone["Zone"])
        start = int(zone["Start"])
        end = int(zone["End"])
        count = int(zone["Count"])

        if number != expected_number:
            raise RuntimeError("Zone numbering is invalid.")

        if start != expected_start:
            raise RuntimeError("Zone ranges have a gap or overlap.")

        if count != end - start + 1:
            raise RuntimeError("Zone bulb count does not match range.")

        expected_start = end + 1

    if expected_start != 388:
        raise RuntimeError("Expected exactly 387 bulbs.")

    return zones



def read_current_zone_state():
    """Read current controller colors and animation settings."""
    zones = load_zone_configuration()

    devices = api_get("oauth/resources/devices").get("data") or []
    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    result = api_post("device/get", devices[0]["deviceId"], {})
    if result.get("code") != 0:
        raise RuntimeError("Unable to read controller state.")

    payload = result.get("payload") or {}
    effect = payload.get("currentEffect") or {}
    pixels = effect.get("pixels") or []

    colors = {}

    for pixel in pixels:
        index = pixel.get("index")
        if type(index) is not int or not 0 <= index < 18:
            continue

        if pixel.get("disable") is True:
            continue

        color = pixel.get("color")
        if type(color) is not int or not 0 <= color <= 16777215:
            continue

        if int(pixel.get("count", 0)) != int(zones[index]["Count"]):
            continue

        if index in colors:
            raise RuntimeError("Duplicate active zone segment.")

        colors[index] = color

    if len(colors) != 18:
        raise RuntimeError(
            "Cannot preserve current colors: the controller's "
            "current effect is not an 18-zone static configuration. "
            "No lighting changes were made. "
            "Choose Start with All Zones Off instead."
        )

    return {
        "mode": effect.get("mode"),
        "speed": effect.get("speed"),
        "brightness": effect.get("brightness"),
        "switchState": payload.get("switchState"),
        "colors": [colors[i] for i in range(18)]
    }



def initialize_zone_mode(start_mode):
    """Initialize zone control with exclusive access."""
    with zone_control_lock():
        return _initialize_zone_mode_unlocked(start_mode)


def _initialize_zone_mode_unlocked(start_mode):
    """Initialize independent control of all 18 zones."""
    if start_mode not in ("preserve", "off"):
        raise RuntimeError("Invalid zone starting mode.")

    zones = load_zone_configuration()

    if start_mode == "preserve":
        state = read_current_zone_state()

        mode = state["mode"]
        speed = state["speed"]
        brightness = state["brightness"]
        colors = state["colors"]

        if any(
            type(value) is not int or not 0 <= value <= 255
            for value in (mode, speed, brightness)
        ):
            raise RuntimeError(
                "Current effect settings are invalid."
            )

    else:
        mode = 0
        speed = 127
        brightness = 255
        colors = [0] * 18

    pixels = []

    for index, zone in enumerate(zones):
        pixels.append({
            "index": index,
            "count": int(zone["Count"]),
            "color": colors[index],
            "disable": False
        })

    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    result = api_post("device/update", device_id, {
        "switchState": 1
    })

    if result.get("code") != 0:
        raise RuntimeError("Unable to enter Manual mode.")

    time.sleep(2)

    result = api_post("device/effect/preview", device_id, {
        "category": 1,
        "mode": mode,
        "speed": speed,
        "brightness": brightness,
        "pixels": pixels
    })

    if result.get("code") != 0:
        raise RuntimeError(
            "Unable to initialize zone lighting."
        )

    state_path = (
        Path.home() /
        ".config/trimlight/zone-control-state.json"
    )

    # Preserve the last non-black color of every zone.
    previous_memory = [16777215] * 18

    if state_path.exists():
        with state_path.open(encoding="utf-8") as f:
            previous_state = json.load(f)

        remembered = previous_state.get("lastOnColors")

        if (
            isinstance(remembered, list)
            and len(remembered) == 18
            and all(
                type(value) is int and 1 <= value <= 16777215
                for value in remembered
            )
        ):
            previous_memory = remembered.copy()

        else:
            previous_colors = previous_state.get("colors", [])

            if isinstance(previous_colors, list) and len(previous_colors) == 18:
                previous_memory = [
                    value if type(value) is int and 0 < value <= 16777215
                    else 16777215
                    for value in previous_colors
                ]

    # Any currently illuminated zone becomes its own remembered color.
    last_on_colors = [
        color if color != 0 else previous_memory[index]
        for index, color in enumerate(colors)
    ]

    state_data = {
        "active": True,
        "mode": mode,
        "speed": speed,
        "brightness": brightness,
        "colors": colors,
        "lastOnColors": last_on_colors
    }

    import os
    import tempfile

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_path.parent,
            prefix=".zone-control-",
            suffix=".tmp",
            delete=False
        ) as f:
            temporary_path = Path(f.name)
            os.chmod(temporary_path, 0o600)
            json.dump(state_data, f, indent=2)
            f.write("\n")

        os.replace(temporary_path, state_path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    print("Zone Control Mode initialized.")
    print("Starting configuration:", start_mode)
    print("Zones:", len(colors))
    print("Controller mode: Manual")
    print("Existing schedules were not modified.")



def update_zone_color(zone_number, color):
    """Change one zone with exclusive access to its saved state."""
    with zone_control_lock():
        return _update_zone_color_unlocked(zone_number, color)


def _update_zone_color_unlocked(zone_number, color):
    """Change one zone while preserving all other zone settings."""
    import os
    import tempfile

    zones = load_zone_configuration()

    if type(zone_number) is not int or not 1 <= zone_number <= 18:
        raise RuntimeError("Zone number must be 1 through 18.")

    if type(color) is not int or not 0 <= color <= 16777215:
        raise RuntimeError("Invalid RGB color value.")

    state_path = (
        Path.home() /
        ".config/trimlight/zone-control-state.json"
    )

    with state_path.open(encoding="utf-8") as f:
        state = json.load(f)

    if state.get("active") is not True:
        raise RuntimeError(
            "Enter Zone Control Mode before changing zones."
        )

    colors = state.get("colors")

    if not isinstance(colors, list) or len(colors) != 18:
        raise RuntimeError("Invalid saved zone configuration.")

    colors = colors.copy()
    colors[zone_number - 1] = color

    pixels = [
        {
            "index": index,
            "count": int(zone["Count"]),
            "color": colors[index],
            "disable": False
        }
        for index, zone in enumerate(zones)
    ]

    devices = api_get("oauth/resources/devices").get("data") or []

    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    device_id = devices[0]["deviceId"]

    controller = api_post("device/get", device_id, {})
    if controller.get("code") != 0:
        raise RuntimeError("Unable to read controller mode.")

    controller_state = controller.get("payload") or {}

    if controller_state.get("switchState") != 1:
        raise RuntimeError(
            "Controller is not in Manual mode. "
            "Re-enter Zone Control Mode first."
        )

    result = api_post("device/effect/preview", device_id, {
        "category": 1,
        "mode": state["mode"],
        "speed": state["speed"],
        "brightness": state["brightness"],
        "pixels": pixels
    })

    if result.get("code") != 0:
        raise RuntimeError("Controller rejected zone update.")

    state["colors"] = colors

    remembered = state.get("lastOnColors")

    if not isinstance(remembered, list) or len(remembered) != 18:
        remembered = [
            value if value != 0 else 16777215
            for value in colors
        ]

    if color != 0:
        remembered[zone_number - 1] = color

    state["lastOnColors"] = remembered

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_path.parent,
            prefix=".zone-control-",
            suffix=".tmp",
            delete=False
        ) as f:
            temporary_path = Path(f.name)
            os.chmod(temporary_path, 0o600)
            json.dump(state, f, indent=2)
            f.write("\n")

        os.replace(temporary_path, state_path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)

    print(
        f"Zone {zone_number} updated to #{color:06X}."
    )
    print("Other 17 zone colors preserved.")



from contextlib import contextmanager

@contextmanager
def zone_control_lock():
    """Prevent simultaneous zone-control operations."""
    import fcntl

    lock_path = (
        Path.home() /
        ".config/trimlight/zone-control.lock"
    )

    with lock_path.open("a+") as lock_file:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)



def turn_zone_on(zone_number):
    """Restore a zone's last non-black color."""
    if type(zone_number) is not int or not 1 <= zone_number <= 18:
        raise RuntimeError("Zone number must be 1 through 18.")

    state_path = (
        Path.home() /
        ".config/trimlight/zone-control-state.json"
    )

    with zone_control_lock():
        with state_path.open(encoding="utf-8") as f:
            state = json.load(f)

        if state.get("active") is not True:
            raise RuntimeError("Enter Zone Control Mode first.")

        remembered = state.get("lastOnColors")

        if not isinstance(remembered, list) or len(remembered) != 18:
            raise RuntimeError("Remembered zone colors are unavailable.")

        color = remembered[zone_number - 1]

        if type(color) is not int or not 1 <= color <= 16777215:
            raise RuntimeError("Invalid remembered zone color.")

        _update_zone_color_unlocked(zone_number, color)



def start_animated_zone_control():
    """Initialize animated control using the last recorded effect."""
    import copy

    with zone_control_lock():
        config = Path.home() / ".config/trimlight"
        active_path = config / "active-effect.json"

        if not active_path.exists():
            raise RuntimeError(
                "No recorded effect. Activate a supported effect first."
            )

        with active_path.open(encoding="utf-8-sig") as f:
            active = json.load(f)

        state = build_animated_zone_state(active)
        preview = build_animated_zone_preview(state)

        devices = api_get("oauth/resources/devices").get("data") or []

        if len(devices) != 1:
            raise RuntimeError("Expected exactly one controller.")

        device_id = devices[0]["deviceId"]

        controller = api_post("device/get", device_id, {})
        payload = controller.get("payload") or {}

        if payload.get("switchState") != 1:
            raise RuntimeError(
                "Controller must be in Manual mode."
            )

        # Reapply the recorded original effect before saving zone state.
        api_post("device/effect/preview", device_id, preview)

        save_animated_zone_state(state)

        print("Animated Zone Control initialized.")
        print("Effect:", state["effectName"])
        print("Zones:", len(state["disabledZones"]))
        print("Original animation preserved.")


def set_animated_zone_color(zone_number, color):
    """Apply an RGB color while retaining the animation."""
    import copy

    if type(zone_number) is not int or not 1 <= zone_number <= 18:
        raise RuntimeError("Zone must be 1 through 18.")

    if color is not None and (
        type(color) is not int or not 0 <= color <= 16777215
    ):
        raise RuntimeError("Invalid RGB color.")

    with zone_control_lock():
        config = Path.home() / ".config/trimlight"

        with (config / "animated-zone-state.json").open(
            encoding="utf-8-sig"
        ) as f:
            state = json.load(f)

        with (config / "active-effect.json").open(
            encoding="utf-8-sig"
        ) as f:
            active = json.load(f)

        if (
            state.get("activatedAt") != active.get("activatedAt")
            or state.get("originalEffect") != active.get("effect")
        ):
            raise RuntimeError(
                "Effect changed. Restart Animated Zone Control."
            )

        updated = copy.deepcopy(state)
        updated.setdefault("colorOverrides", [None] * 18)
        updated["colorOverrides"][zone_number - 1] = color

        preview = build_animated_zone_preview(updated)

        devices = api_get("oauth/resources/devices").get("data") or []
        if len(devices) != 1:
            raise RuntimeError("Expected exactly one controller.")

        device_id = devices[0]["deviceId"]

        controller = api_post("device/get", device_id, {})
        if (controller.get("payload") or {}).get("switchState") != 1:
            raise RuntimeError("Controller must be in Manual mode.")

        api_post("device/effect/preview", device_id, preview)
        save_animated_zone_state(updated)

        if color is None:
            print(f"Zone {zone_number}: Original animated color restored.")
        else:
            print(f"Zone {zone_number}: Animated color #{color:06X} applied.")


def main():
    if len(sys.argv) < 2:
        print("Usage: trimlight status")
        return

    command = sys.argv[1].lower()

    if command == "status":
        status()
    elif command == "presets":
        list_presets()
    elif command == "timer":
        set_timer_mode()
    elif command == "view-effect":
        if len(sys.argv) != 3:
            raise SystemExit(
                "Usage: python ~/trimlight-cli.py view-effect ID"
            )
        try:
            effect_id = int(sys.argv[2])
        except ValueError:
            raise SystemExit("Effect ID must be an integer.")
        view_saved_effect(effect_id)
    elif command == "animated-zone-start":
        start_animated_zone_control()

    elif command in ("animated-zone-color", "animated-zone-restore"):
        if command == "animated-zone-color":
            if len(sys.argv) != 4:
                raise SystemExit(
                    "Usage: animated-zone-color ZONE RRGGBB"
                )
            zone = int(sys.argv[2])
            color = int(sys.argv[3].lstrip("#"), 16)
        else:
            if len(sys.argv) != 3:
                raise SystemExit(
                    "Usage: animated-zone-restore ZONE"
                )
            zone = int(sys.argv[2])
            color = None

        set_animated_zone_color(zone, color)

    elif command in ("animated-zone-off", "animated-zone-on"):
        if len(sys.argv) != 3:
            raise SystemExit(
                "Usage: animated-zone-off|animated-zone-on ZONE"
            )

        try:
            zone_number = int(sys.argv[2])
        except ValueError:
            raise SystemExit("Invalid zone number.")

        set_animated_zone_enabled(
            zone_number,
            command == "animated-zone-on"
        )

    elif command == "zone-on":
        if len(sys.argv) != 3:
            raise SystemExit(
                "Usage: python ~/trimlight-cli.py zone-on ZONE"
            )

        try:
            zone_number = int(sys.argv[2])
        except ValueError:
            raise SystemExit("Zone number must be an integer.")

        turn_zone_on(zone_number)

    elif command == "zone-set":
        if len(sys.argv) != 4:
            raise SystemExit(
                "Usage: python ~/trimlight-cli.py zone-set ZONE RRGGBB"
            )

        try:
            zone_number = int(sys.argv[2])
            color = int(sys.argv[3].lstrip("#"), 16)
        except ValueError:
            raise SystemExit("Invalid zone number or RGB color.")

        update_zone_color(zone_number, color)

    elif command == "zone-start":
        if len(sys.argv) != 3 or sys.argv[2] not in ("preserve", "off"):
            raise SystemExit(
                "Usage: python ~/trimlight-cli.py zone-start preserve|off"
            )
        initialize_zone_mode(sys.argv[2])
    elif command == "schedule":
        show_schedule()
    elif command == "activate":
        if len(sys.argv) < 3:
            print("Usage: python ~/trimlight-cli.py activate NAME")
            return
        activate_preset(" ".join(sys.argv[2:]))
    else:
        print("Unknown command:", command)



def capture_current_effect():
    """Read the controller's complete active effect without changing it."""
    import copy

    devices = api_get("oauth/resources/devices").get("data") or []
    if len(devices) != 1:
        raise RuntimeError("Expected exactly one controller.")

    result = api_post("device/get", devices[0]["deviceId"], {})
    if result.get("code") != 0:
        raise RuntimeError("Unable to read controller effect.")

    payload = result.get("payload") or {}

    if payload.get("switchState") != 1:
        raise RuntimeError(
            "Controller must be in Manual mode to capture its active effect."
        )

    effect = payload.get("currentEffect") or {}

    required = ("category", "mode", "speed", "brightness", "pixels")
    if any(field not in effect for field in required):
        raise RuntimeError("Current effect is incomplete.")

    pixels = effect["pixels"]
    if not isinstance(pixels, list) or not pixels:
        raise RuntimeError("Current effect has no pixel configuration.")

    captured = {
        "category": effect["category"],
        "mode": effect["mode"],
        "speed": effect["speed"],
        "brightness": effect["brightness"],
        "pixels": copy.deepcopy(pixels)
    }

    if any(
        type(captured[key]) is not int
        for key in ("category", "mode", "speed", "brightness")
    ):
        raise RuntimeError("Invalid effect settings.")

    return captured


def save_active_effect(name, source, effect):
    """Atomically record the last successfully activated effect."""
    import os
    import tempfile
    from datetime import datetime, timezone

    if not isinstance(name, str) or not name.strip():
        raise RuntimeError("Invalid effect name.")

    if source not in ("preset", "saved_effect"):
        raise RuntimeError("Invalid effect source.")

    required = ("category", "mode", "speed", "brightness", "pixels")

    if not isinstance(effect, dict) or any(
        key not in effect for key in required
    ):
        raise RuntimeError("Incomplete effect configuration.")

    if not isinstance(effect["pixels"], list):
        raise RuntimeError("Invalid effect pixel configuration.")

    state_path = (
        Path.home() /
        ".config/trimlight/active-effect.json"
    )

    state_data = {
        "name": name,
        "source": source,
        "activatedAt": datetime.now(timezone.utc).isoformat(),
        "effect": {
            key: effect[key]
            for key in required
        }
    }

    state_path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_path.parent,
            prefix=".active-effect-",
            suffix=".tmp",
            delete=False
        ) as f:
            temporary_path = Path(f.name)
            os.chmod(temporary_path, 0o600)
            json.dump(state_data, f, indent=2)
            f.write("\n")

        os.replace(temporary_path, state_path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)





def build_animated_zone_state(active_effect):
    """Prepare independently controllable zones from a saved effect."""
    import copy

    zones = load_zone_configuration()

    if not isinstance(active_effect, dict):
        raise RuntimeError("Invalid active-effect record.")

    effect = active_effect.get("effect")

    if not isinstance(effect, dict):
        raise RuntimeError("Missing original effect configuration.")

    required = ("category", "mode", "speed", "brightness", "pixels")

    if any(key not in effect for key in required):
        raise RuntimeError("Incomplete original effect.")

    if type(effect["mode"]) is not int or effect["mode"] == 0:
        raise RuntimeError("Effect is not animated.")

    pixels = effect["pixels"]

    if not isinstance(pixels, list):
        raise RuntimeError("Invalid effect pixels.")

    active_pixels = [
        pixel for pixel in pixels
        if isinstance(pixel, dict)
        and type(pixel.get("count")) is int
        and pixel["count"] > 0
    ]

    if len(active_pixels) != 18:
        raise RuntimeError(
            "This animation does not have 18 independent zone segments."
        )

    for index, (pixel, zone) in enumerate(zip(active_pixels, zones)):
        if (
            type(pixel.get("index")) is not int
            or pixel["index"] != index
            or pixel["count"] != int(zone["Count"])
            or pixel.get("disable") is not False
        ):
            raise RuntimeError(
                f"Animation segment {index + 1} does not match Zone {index + 1}."
            )

    return {
        "active": True,
        "type": "animated",
        "effectName": active_effect.get("name"),
        "activatedAt": active_effect.get("activatedAt"),
        "originalEffect": copy.deepcopy(effect),
        "disabledZones": [False] * 18,
        "colorOverrides": [None] * 18
    }


def build_animated_zone_preview(state):
    """Build an animated preview while preserving original settings."""
    import copy

    if not isinstance(state, dict) or state.get("type") != "animated":
        raise RuntimeError("Invalid animated-zone state.")

    original = state.get("originalEffect")
    disabled = state.get("disabledZones")

    if not isinstance(original, dict):
        raise RuntimeError("Missing original animation.")

    if (
        not isinstance(disabled, list)
        or len(disabled) != 18
        or any(type(value) is not bool for value in disabled)
    ):
        raise RuntimeError("Invalid disabled-zone configuration.")

    effect = copy.deepcopy(original)
    zones = load_zone_configuration()

    active_pixels = [
        pixel for pixel in effect["pixels"]
        if isinstance(pixel, dict)
        and type(pixel.get("count")) is int
        and pixel["count"] > 0
    ]

    if len(active_pixels) != 18:
        raise RuntimeError("Animation layout is incompatible.")

    for index, (pixel, zone) in enumerate(zip(active_pixels, zones)):
        if (
            pixel.get("index") != index
            or pixel.get("count") != int(zone["Count"])
        ):
            raise RuntimeError("Animation zone layout has changed.")

        pixel["disable"] = disabled[index]

        overrides = state.get("colorOverrides", [None] * 18)

        if (
            not isinstance(overrides, list)
            or len(overrides) != 18
            or any(
                value is not None
                and (type(value) is not int or not 0 <= value <= 16777215)
                for value in overrides
            )
        ):
            raise RuntimeError("Invalid animated color overrides.")

        if overrides[index] is not None:
            pixel["color"] = overrides[index]

    return effect


def save_animated_zone_state(state):
    """Atomically save animated-zone control state."""
    import os
    import tempfile

    if not isinstance(state, dict) or state.get("type") != "animated":
        raise RuntimeError("Invalid animated-zone state.")

    # Validate the complete state before writing anything.
    build_animated_zone_preview(state)

    state_path = (
        Path.home() /
        ".config/trimlight/animated-zone-state.json"
    )

    state_path.parent.mkdir(parents=True, exist_ok=True)

    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_path.parent,
            prefix=".animated-zone-",
            suffix=".tmp",
            delete=False
        ) as f:
            temporary_path = Path(f.name)
            os.chmod(temporary_path, 0o600)
            json.dump(state, f, indent=2)
            f.write("\n")

        os.replace(temporary_path, state_path)

    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def set_animated_zone_enabled(zone_number, enabled):
    """Turn an animated zone on/off without rebuilding its effect."""
    import copy

    if type(zone_number) is not int or not 1 <= zone_number <= 18:
        raise RuntimeError("Zone number must be 1 through 18.")

    if type(enabled) is not bool:
        raise RuntimeError("Enabled must be True or False.")

    with zone_control_lock():
        config = Path.home() / ".config/trimlight"
        state_path = config / "animated-zone-state.json"
        active_path = config / "active-effect.json"

        if not state_path.exists():
            raise RuntimeError(
                "Animated Zone Control has not been initialized."
            )

        with state_path.open(encoding="utf-8-sig") as f:
            state = json.load(f)

        with active_path.open(encoding="utf-8-sig") as f:
            active = json.load(f)

        if (
            state.get("activatedAt") != active.get("activatedAt")
            or state.get("originalEffect") != active.get("effect")
        ):
            raise RuntimeError(
                "The selected effect has changed. "
                "Restart Animated Zone Control."
            )

        # Validate the original state before changing anything.
        build_animated_zone_preview(state)

        updated = copy.deepcopy(state)
        updated["disabledZones"][zone_number - 1] = not enabled

        preview = build_animated_zone_preview(updated)

        devices = api_get("oauth/resources/devices").get("data") or []

        if len(devices) != 1:
            raise RuntimeError("Expected exactly one controller.")

        device_id = devices[0]["deviceId"]

        controller = api_post("device/get", device_id, {})
        payload = controller.get("payload") or {}

        if payload.get("switchState") != 1:
            raise RuntimeError(
                "Controller is not in Manual mode."
            )

        api_post("device/effect/preview", device_id, preview)

        save_animated_zone_state(updated)

        print(
            f"Animated Zone {zone_number} "
            f"{'ON' if enabled else 'OFF'}."
        )
        print("Original animation settings preserved.")


if __name__ == "__main__":
    main()
