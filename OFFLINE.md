# Offline Edge development

Use Python 3.9+ from the repository root. No installation, configuration files,
credentials, server, or internet access are needed.

```sh
export TRIMLIGHT_OFFLINE=1
python3 -B -m unittest -v test_trimlight_safety test_trimlight_simulator
```

Set the variable **before starting Python**. Its presence (even an empty
value or 0) blocks all four live entry points before setup. The tests inspect
those guards as source and never import the applications. Keep the flag set
in the development shell.

## Required application dependency

Keep `trimlight_safety.py` in the repository root alongside `trimlight.py`,
`trimlight-details.py` and `trimlight-cli.py`, one directory above
`trimlight-web/app.py`. All four entry points require this module, even when
the environment variable is unset. Include it with the application and keep
this relative layout. A missing module must stop startup. Never catch the
import error and continue with unguarded live operations.

With the variable completely absent, the guards pass calls through unchanged.
The module checks the current process environment again before credential
file access, HTTP dispatch, external CLI loading, controller calls and
subprocess launches. Flask rejects new requests with HTTP 503 if offline mode
is enabled inside an already loaded process. Exporting a flag in a shell does
not change another process's environment or cancel work already dispatched.
The guards cover this checkout only. They are not an operating system network
sandbox. Never run the live scripts for offline testing.

Tests use mock dispatch functions and block common network, credential file
and process APIs during simulator import and operations. Source checks inspect
the live files without executing them. Tests of the unset flag use a
mock environment and simulated dependencies. Capture and fingerprint tests
check the web payload contract without importing Flask. No Flask request or controller command is sent.

Use a fresh Controller in each test or pass it to code expecting the CLI's
api_get and api_post methods. The simulator is always offline, even without
the flag. It has no live fallback. The existing CLI and Flask server are
disabled in offline mode. They do not run against this test double.

```python
from trimlight_simulator import Controller, DEVICE_ID, pattern

edge = Controller()
edge.set_zone(18, 0x00FF00)
assert edge.frame()[-10:] == [0x00FF00] * 10

def post(endpoint, data):
    return edge.api_post("device/" + endpoint, DEVICE_ID, data)["payload"]

post("update", {"switchState": 1})
post("effect/view", {"id": 2})
assert edge.frame(0) != edge.frame(1)
post("effect/preview", pattern([0xFF0000, 0x00FF00], brightness=128))
assert edge.frame()[0] == 0x800000

slot = post("get", {})["daily"][0]
slot["enable"] = True
post("daily/save", slot)
post("update", {"switchState": 2})
edge.now = edge.now.replace(hour=19)
assert edge.frame() == [0xFFFFFF] * 387
```

## Simulation rules

- Discovery uses `api_get("oauth/resources/devices")`. Only the mock device
  ID is accepted. State lives in memory per instance. Unsupported endpoints
  raise ValueError. No saved files or production configurations are used.
- Modes 0, 1 and 2 mean off, manual and timer. Synthetic presets are White
  (1) and Chase (2). Preview and preset selection require manual mode.
  Setting a zone switches to a static manual effect with exactly 18 segments.
  For multicolor effects, each untouched zone takes its first bulb's rendered
  color at tick 0. Only frame() expands the effect into individual bulbs.
- Zones 1–18 occupy consecutive runs of 20, 29, 16, 30, 44, 24, 29, 11,
  13, 13, 11, 17, 51, 33, 13, 13, 10 and 10 bulbs. Pixel runs repeat in
  list order across 387 bulbs. Disabled pixels are black. Brightness scales
  each RGB channel by brightness/255, rounded down.
- Category 0 built-ins use moving synthetic color bands for modes 0–179.
  pixelLen sets the band width (1–90) and reverse changes direction.
  Controller responses populate omitted pixelLen and reverse with 10 and false.
  Category 1 accepts 1–30 sequential segments with counts of 0–60. Zero-count
  padding is skipped. An all-padding effect renders black.
  Custom mode 0 is static, 2 pulses and
  other nonzero modes chase. Speed 127 advances one step per tick.
  Supply ticks explicitly. No background tasks or firmware timing are emulated.
- The simulated clock starts Monday 2026-01-05 at noon. Assign a datetime
  to edge.now to change it. Both slots start disabled, 18:00–22:00.
  Slot 0 wins overlaps. Start is inclusive and end exclusive. Overnight
  windows use the starting day. Repetition 0 uses the simulated save date
  (ignoring client currentDate), 1 runs daily, 2 weekdays and 3 weekends.

## Separate future issue — restoring built-in animation sessions

In `trimlight-web/app.py`, `_animation_preview_capture` saves category 0
manual effects with `pixelLen` and `reverse`. The existing
`_read_animation_preview_session` requires `pixels` for every saved manual
effect. A valid built-in session can therefore fail validation before restoration.
This issue predates the simulator changes. The simulator returns the category 0
fields without inventing a pixel list.

In a separate change, make session validation category-aware and cover saved
manual sessions for both categories, including incomplete records. Use mock
sessions and verify that invalid records cannot dispatch a controller operation.
