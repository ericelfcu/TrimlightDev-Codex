# Trimlight Companion — controlled live operation

Use the [Control Center launcher](CONTROL_CENTER.md#installation) for v1.0. The manual launcher instructions below remain available.

The opt-in Companion serves one installation on **http://127.0.0.1:5003/**.
The original [offline launcher](OFFLINE.md) on port 5002 has no Edge routes.
Use a separate terminal for Companion. Never change the simulator's offline
flag to switch modes in a running process. No account or controller access
occurs at Companion startup.

## Local setup

Start from a private checkout with a trusted parent directory. Use one
Companion process. Stop any old dashboard using this library before switching
launchers. They use the same transactional `.simulator-data` directory.
Export a library backup first. If using a fresh checkout, import the v1
backup via Preset Studio. Avoid cloud-synced or network directories.

Use a password manager to make a separate, random **64-character hexadecimal**
dashboard password. Keep it private and use it for HTTP Basic login with
username **companion**. This password and your Trimlight API keys are different.
Do not put either in Git, browser storage, scripts, command arguments or chat.

### Windows 11 (Python 3.13+, local NTFS, PowerShell)

From the repository root in a private, interactive terminal:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-companion.txt
Remove-Item Env:TRIMLIGHT_OFFLINE -ErrorAction SilentlyContinue
.\.venv\Scripts\python.exe companion_config.py
$env:TRIMLIGHT_COMPANION_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Dashboard password' -AsSecureString)).Password
$env:TRIMLIGHT_LIVE = '1'
.\.venv\Scripts\python.exe companion_app.py
```

The enrollment tool stores a single JSON entry in Windows Credential Manager
via the Windows Vault backend for your login. Re-run enrollment to rotate.
Use Credential Manager to remove the Trimlight Companion entry. Keep this
checkout private to the same user. Windows write-through moves have the
power-loss limitations described in OFFLINE.md.

### Ubuntu and Raspberry Pi OS (Bash, Python 3.10+)

Run under a dedicated unprivileged account with a private home directory,
local storage and a working timezone database. Install Python venv support
and CA certificates using the OS package manager if needed.

```bash
umask 077
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-companion.txt
unset TRIMLIGHT_OFFLINE
.venv/bin/python companion_config.py
read -rs -p 'Dashboard password: ' TRIMLIGHT_COMPANION_TOKEN
export TRIMLIGHT_COMPANION_TOKEN TRIMLIGHT_LIVE=1
.venv/bin/python companion_app.py
```

Enrollment stores the client ID and secret in
`~/.config/trimlight-companion/edge.json` (0600, directory 0700). This is
permission-protected plaintext. Use full-disk encryption and protected backups.
Companion never imports the production CLI or reads its credential file.
The enrollment tool uses hidden prompts for locally supplied API credentials,
requires explicit SAVE confirmation, and makes no network request. Do not
use your official app login password as an API secret.

Use the password and launch steps on subsequent starts. Enrollment and
dependency installation are one-time steps. Any presence of
`TRIMLIGHT_OFFLINE`, including 0 or false, prevents live access. Close the
shell after stopping to clear its environment. For optional home Wi-Fi access
use the separate [secure mobile launcher](MOBILE.md). Keep the standard
launchers on loopback. Never forward their ports or publish a tunnel.

## Controlled connection and lighting test

1. Open the loopback address above. Check the local wiring order, names and
   counts. The original installation has 18 contiguous zones
   and 387 bulbs. Names and boundaries come from your library. Never approve
   a sample layout unless independently verified. Another installation needs
   its own account, checkout, local library, credentials and controller pins.
2. **Discover controllers** performs a signed read. Select the intended Edge
   using its name, firmware, connectivity and fingerprint. The pin shown is
   SHA-256 of the exact device ID string, a colon, and SHA-256 of the
   normalized local layout. Independently compare identity with your trusted
   device inventory or account records. Do not approve an ambiguous device.
   No device ID or credential is required in the browser. No API field in the
   reference scripts proves physical bulb count or wiring. Check these by
   inspection before trusting the layout hash.
3. Stop Companion (Ctrl+C). Set the displayed pin in that terminal and restart.
   For Windows use `$env:TRIMLIGHT_EDGE_PINS = 'paste-the-reviewed-pair-here'`.
   For Bash use `export TRIMLIGHT_EDGE_PINS='paste-the-reviewed-pair-here'`.
   Multiple controller/layout pairs can be space separated. These pins are
   local configuration. Recheck and repin after a layout change. Discovery
   remains possible without pins, selection and writes do not.
4. Discover and **Connect read-only**. Check the reported controller name,
   firmware, operating mode, available native effects, active brightness
   (Manual) and enabled daily rule count. Status refreshes every 30 seconds.
   No command has changed the lights. Read failures lock the controls. Check
   credentials, system clock and connectivity, then review current state.
5. Choose a quiet test window with no official app changes or native timer
   transitions. Record the original state independently. In Preset Studio
   create or select a preset, preview locally, then save. **Play saved** and
   the entire simulator below the live panel always act locally. In the top
   panel choose **Review current state**, select the saved preset again and
   verify its name. To send it, press **Activate on lights** and confirm the
   physical command. Test a low-brightness static preset first.
6. Require both the readback confirmation and a visual match at the house.
   Compare the physical zone boundaries and colors. A successful API
   response alone is insufficient. If the result is uncertain, stop and use
   **Review current state**. Do not repeat the command blindly.
7. **Restore previous state** returns to the initial Off/Timer mode or
   captured Manual effect if the last verified playback still matches.
   Mode restoration cannot rewind the native timer clock. The snapshot is
   in memory only and shared across authorized tabs. It holds playback,
   excludes schedules and saved presets, and cannot recover configuration.
   Each verified command advances the expected controller state while
   keeping the original playback. Switch modes or activate another preset
   directly. Only a verified restore, explicit discard, disconnect or
   process exit clears the snapshot.
   Disconnect pauses automation and clears the snapshot without sending
   any lighting command. Already in-flight commands may finish first.

## Diagnosing activation in Companion

Record the ACT code, label and category before choosing **Review current
state**. This reads the controller without sending a lighting command.
Automatic status polling stops on an error until review. A diagnostic
contains only fixed text and an allowlisted exception category. No additional
log files, device data or raw exception strings are needed.

| Code | Meaning |
|---|---|
| ACT-01 | Initial state or transition baseline could not be validated. No lighting command sent. |
| ACT-02 | Mode request failed. Check whether dispatch was attempted. No effect sent. |
| ACT-03 | Mode readback failed or did not confirm the requested mode. No effect sent. |
| ACT-04 | Mode confirmed. Native settings changed or the P4-1 playback check failed. No effect sent. |
| ACT-05 | Preview or saved-effect request failed. The message distinguishes preparation failure from uncertain delivery. |
| ACT-06 | The effect request returned successfully but readback failed. |
| ACT-07 | Final playback or native settings could not be matched to expectations. |

Once HTTP transmission is attempted, a timeout cannot establish whether the
controller acted. Companion never replays a failed write. Scheduled failures
pause automation.

### Custom preview verification on Edge

**What is known.** On firmware 1.17.79 the operator observed both a repeating
three-red/three-white pattern and alternating red/white while Companion
reported Manual, Custom 0 and brightness 255. The displayed number is the
animation mode. Many different patterns share it. The dashboard now labels
it **Custom mode**. A successful preview response alone confirms neither
the pattern nor permanent storage.

Companion compiles the preset into the validated effect sent once to
`device/effect/preview`. It compares the complete normalized Manual playback
with that target. The existing parser omits metadata outside its playback
fields and trims validated trailing zero-count padding. Category, mode,
speed, brightness and every remaining ordered segment's index, color, count
and disable flag must match. Missing fields are never filled from the target.
Static frames that merely look similar do not justify merging, reordering or
rescaling segments. The raw state hash still includes metadata for P4-1,
recovery and conflict detection.

**Timing and diagnostics.** After one second, a matching readback verifies
reported playback. Only a custom preview that still reports the exact
pre-preview Manual state (including native lists and raw effect) permits
up to two extra reads, one second apart plus network time. No write is
repeated. A read failure stops at ACT-06. ACT-07 reports a mode, native
settings, effect type, brightness, animation or pixel mismatch, incomplete
or invalid information, or an unchanged previous state. Any new conflicting
observation ends verification immediately. Saved-effect and built-in commands
retain one readback. Identical before/after playback cannot prove which
command caused it. Always check the physical lights.

**What remains unknown.** No actual 1.17.79 API response was available.
Delayed visibility, missing fields, firmware normalization and a genuine
conflict are hypotheses. During a controlled test record only the diagnostic
label and category, visual match, and whether a later **Review current state**
changes the displayed summary. If further analysis is needed, compare field
presence, types, segment counts and which parameters differ locally at first
and later readback. A matching summary cannot resolve segment differences.
Do not share raw replies, headers, identifiers, credentials or configuration.

### Continue after a delayed or uncertain command

A reported ACT-03 followed later by Manual on firmware 1.17.79 is consistent
with delayed visibility. It does not establish a firmware timing guarantee
or exclude a transport failure. Companion issues one mode command and reads
after two seconds. Only an exact match to the previous mode, raw effect,
daily rules and saved effects permits another read, up to two more at
one-second intervals plus network time. Any conflicting observation or
read error stops the operation. When Manual appears, P4-1 still requires
unchanged playback and native settings before any chained effect write.

1. Choose **Review current state**. Check mode, brightness when available,
   native daily count and the actual lights. Wait until stable. If another
   client is active, stop here. Reviewing alone never claims control.
2. If playback was unverified or changed, select **Continue from reviewed
   playback** only when ready to take control. Companion reads again and
   requires a match to the review and the original native settings. This
   local confirmation keeps the original playback, invalidates older tabs
   and sends no lighting command. Reload other tabs before using them.
3. Confirm the next desired command separately. For example, if Manual is
   already active, activate the preset directly. To return to the starting
   mode use **Restore previous state**. A matching controller readback
   verifies reported playback. Check physical colors visually.
4. If native settings changed or are unavailable, continuing is blocked.
   Investigate first. Discard playback only if deliberately abandoning the
   restore point. No recovery action edits native schedules or saved effects.

The simulator returns separate scheduled and Manual effects in
`Controller._current` (see `trimlight_simulator.py`). A Timer → Manual
switch can therefore change `currentEffect` in simulation. No firmware
1.17.79 guarantee was found in the repository. Manual / Custom 0 / 255
after an uncertain activation cannot identify which request ran. Even an
ACT-04 playback result cannot distinguish firmware resumption from an
external action. Keep P4-1 enabled. For a separately authorized test in a
quiet window, select **Manual on** alone, review its readback and the lights,
then separately confirm activation only if safe.

## API capability matrix

The evidence below is the existing development source and mocked protocol
tests. Hardware behavior and vendor support still need the above local test.
All requests use the fixed HTTPS origin and HMAC-SHA256 timestamp signature
from `trimlight-cli.py` (`api_get`, `api_post`). No bearer refresh flow is
documented there. Each request reloads local keys and signs afresh. Clock
skew, expired authorization and rejected keys require operator review.

| Operation under /trimlight/v1/oauth/resources/ | Companion behavior | Evidence or limit |
|---|---|---|
| GET devices | Discovery and identity check before each operation | CLI status |
| POST device/get | Read mode, current effect, daily schedules and saved effects | CLI show_schedule, capture_current_effect |
| POST device/update | Only switchState 0 Off, 1 Manual, 2 Timer | CLI set_timer_mode and app preview/restore |
| POST device/effect/preview | Temporary pattern or built-in animation in Manual mode | CLI activate_preset and app animation preview validation |
| POST device/effect/view | Activate one existing effect by verified numeric ID | CLI view_saved_effect |
| Device-side permanent effect save | Unverified, disabled | Presets are owned by the transactional dashboard library |
| Native daily schedule save | Never called | Dashboard-owned automation only |
| Firmware, resets, deletions, unknown configuration | Unsupported | No transport methods |

The six original named presets and Test Blue are ordinary local records.
Import the user's actual files or backup. No installation-specific definition
is embedded here. Activations bind to the immutable identity, library version,
connection session, plan and observed device state. Edits never send writes.

Custom effects use modes 0–16 and up to 30 segments of up to 60 bulbs.
Repeating patterns follow physical order across zone boundaries. Built-ins
use modes 0–179. Brightness resends the validated current Manual effect.
For static zone overrides and selected-zone changes, brightness is baked
into RGB, using the exact 387-bulb frame. Off starts from black. Partial
changes require representable static Manual lighting or Off. Independent
animated zones, incompatible mixed effects and frames requiring more than
30 segments are refused, never silently simplified. Unknown Manual effect
shapes must be resolved in the official app before Companion can take control.

## Schedule ownership and other clients

- Native ownership is the default. Saving a plan is local only. Select
  Dashboard ownership, add enabled windows with start weekdays and save.
  Times use IANA America/Chicago by default. Earlier ends cross midnight.
  Intervals include the start and exclude the end. Enabled overlaps and
  equal endpoints are rejected. Local wall time follows DST, so skipped
  minutes are absent and repeated minutes follow the local clock.
- Disable conflicting native automation yourself in the official app.
  Dashboard arming requires reported disabled daily rules, Off or Manual
  mode, no pending restoration, a matching pin and a separate confirmation.
  Check for any vendor automations outside the reported daily data as well.
- Plans are atomically stored per fingerprint in the private
  `.companion-plans/` directory. **Arm saved plan** authorizes lighting
  writes including the currently active window. The local worker checks
  every 30 seconds while armed, applies a preset at entry and turns Off at
  exit. Contiguous windows switch directly. Leave the host running. The
  browser can close. Pause leaves lights as they are. After restart, review
  and explicitly re-arm. Missed windows are not replayed and lights left
  on during downtime may need manual cleanup.
- Failed reads are retried while armed. Identity, plan, library revision
  and previously observed state must match before resuming. Observed app
  changes pause automation. Failed or ambiguous writes pause without retry.
  Storage recovery blocks new live operations. Reassign missing presets
  after deletions or full imports. An edited preset with the same identity
  uses the updated definition on the next approved activation.
- For Off or Timer → Manual followed by preview, restoration or saved-effect
  activation, Companion requires readable current playback and native lists
  before switching. After the delay it requires Manual and unchanged raw
  `currentEffect`, `daily` and `effects`. Even firmware resuming a different
  effect looks like interference. Companion stops before the effect write.
  Manual alone allows the device to resume playback without a second write.
- If the baseline is unavailable, select Manual separately, inspect playback
  and confirm a new action. If a write was attempted, the mode may already
  have changed. Follow the review and confirmation steps above. Companion never retries or rolls back an
  uncertain write automatically. Automation pauses. Native list changes
  during effect readback also invalidate the result.
- There is no verified remote compare-and-swap, exclusive controller lease
  or physical feedback. Cached reads, changes reverted between observations,
  commands with identical reported state and changes after the last check
  can escape detection. Do not operate both clients simultaneously.

## Verification without hardware

Install the test dependencies listed in the CI workflow, including Chromium,
and run `python -m unittest discover -v`. Tests use a fake Edge, temporary
libraries and plans, an intercepted browser and synthetic credentials.
Never run an unattended hardware smoke test. CI has no live secrets.

### Controller presets in the unified library

Connection and read-only state review use the existing device/get effects
list. There is no independently verified single-effect definition fetch in
this integration. device/effect/view is a lighting command. It is used only
for confirmed activation by saved ID, never to fill missing fields.

The library keeps native IDs separate from local identities. Local copies
require a validated definition that compiles back to the same normalized
playback parameters. Built-ins retain mode, speed, brightness, pixel length
and direction. Custom patterns keep their ordered colors and bulb grouping.
Variable lengths or disabled groups use v2 Segments, one [count, disabled]
pair per color. In Studio, 3, x2, 4 means three bulbs, two disabled bulbs,
then four bulbs. Only trailing zero-count padding is normalized away.

An unsupported field prevents copying. An incomplete or unsupported playback
definition also blocks activation when readback cannot be verified. No colors
or timing are inferred from names or current playback. Availability depends
on the actual per-entry response. No claim is made that all firmware versions
return full saved definitions or that factory and user designs are distinguishable.
