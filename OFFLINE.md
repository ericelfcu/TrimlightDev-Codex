# Offline Edge development

Use the [Control Center launcher](CONTROL_CENTER.md#installation) for v1.0. The manual launcher instructions below remain available.

Use Python 3.9+ from the repository root. The standalone simulator and safety
tests need only the standard library. Use Flask 3.1.x for the dashboard tests
(tested with 3.1.3). Tests use mock authorization and require no server.

```sh
export TRIMLIGHT_OFFLINE=1
python3 -B -m unittest -v test_trimlight_safety test_trimlight_simulator
```

Set the variable **before starting Python**. Its presence (even an empty
value or 0) blocks live operations in all four entry points. The dashboard selects the
isolated simulator when the flag is present at startup. The tests inspect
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
check the web payload contract without importing Flask. The dashboard suite uses an in-memory Flask client. No controller command is sent.

Use a fresh Controller in each test or pass it to code expecting the CLI's
api_get and api_post methods. The simulator is always offline, even without
the flag. It has no live fallback. The CLI remains disabled in offline mode.

## Dashboard simulation

Use **only** `trimlight-web/offline_app.py` as the simulator entry point.
Running a server requires separate authorization. This launcher does not import
`app.py` or register any production handlers. It refuses to start without
`TRIMLIGHT_OFFLINE`. All present values, including an empty string, 0 and false,
select simulation. Removing the variable in a running simulator blocks requests
with 503. The production-compatible `app.py` still selects live behavior if
started without the flag. Never use it as an offline service launcher.

Supply the following in the simulator process environment before launch.
Do not use dotenv, source control, URLs or command-line arguments for secrets.

- Set `TRIMLIGHT_OFFLINE=1`.
- Set `TRIMLIGHT_SIMULATOR_TOKEN` to a separate random secret, for example
  32 random bytes encoded as 64 hexadecimal characters. The server requires
  32–128 URL-safe letters, digits, underscores or hyphens. Generate this in
  a password manager. Never reuse a controller credential.

The browser must use the exact IPv4 loopback host `127.0.0.1` on port 5002
over HTTP. Use the HTTP Basic username `simulator` and the simulator token as
the password. Treat browser profiles with cached authentication as authorized.
Use a separate profile and close it after use. Rotate the token and restart
the service to revoke cached access. Basic credentials must stay on the local
machine or inside an encrypted tunnel.

All routes require authorization, a loopback peer and the exact host and port.
Writes require the exact same origin, the per-process CSRF header supplied by
the authenticated page and a JSON object, even for empty commands. Reload
after a restart. Look for **OFFLINE SIMULATION**. The dashboard uses the
explicit `/offline/api/` base and packaged assets under `/offline/assets/`.
The simulator refuses startup if a required asset is missing. Keep the shared
`dashboard.html`, `static/dashboard.css` and `static/dashboard.js` with
the production web directory as well. Production uses its existing port 5001
and `/api/` paths.

Use the map to select a numbered zone, then apply a color or turn it off.
Master brightness scales the full rendered frame. The regular dashboard below
the map provides the preset editor, animation library, zone controls and
schedule editor. On first use the six named palettes are samples.
Import lighting-only files in Preset studio to replace the samples and generic
zone names. The map shows wiring order, not physical placement. Animated
zone colors are fixed overlays. Restore removes the overlay. Starting animated
zone control without an active animation selects Chase.

Use Timer after enabling a schedule. The valid local date range is January 1,
2000 through December 31, 2099 at minute precision. Automatic advancement uses
elapsed monotonic time at one simulated minute per second. The single server
process updates shared time on requests, including elapsed time while tabs
were closed. The clock stops at the upper boundary. Tabs do not send periodic
clock increments. Animation ticks advance separately in each visible tab.

Scheduled playback uses a snapshot for each active occurrence. Edits take
effect on the next activation. An overnight run keeps its original snapshot
across midnight. The first preview saves playback, zone overlays and master
brightness. Further previews, zone changes, preset selections and timer changes
keep that backup. Restore returns to the original playback mode at the current
simulated time without undoing saved preset or schedule edits. A reassigned
timer uses its current preset. If the saved manual preset was deleted or
replaced, restoration turns the simulated lights off and clears its overlays.
Discard keeps
the current output. Reset requires confirmation to discard an existing backup.
Playback and schedules are shared across authorized tabs and lost on restart.
Saved library definitions and the previous library backup survive a restart.

## Preset studio and local storage

The simulator never looks in the live configuration directory. Use copies
containing lighting data only. Do not upload an account export, token, private
key or file containing credentials. Names and descriptions are plain text and
are included in local exports. The repository does not ship private house data.

1. Under **Preset studio → Import, export and backups**, choose the two
   lighting-only files, then **Import house**. This is one validated transaction.
   It replaces the layout and Everyday, Nebraska, Christmas, Halloween,
   CandyCane and ChristmasMagic. Other custom definitions stay in the library.
   A changed layout requires inactive zone controls and no pending restoration.
2. **House configuration** allows renaming zones and editing counts. Ranges
   are calculated in order. Use the bulb map or the zone controls to inspect them.
3. Use **New**, **Save preset**, **Duplicate**, **Delete** and **Play saved**
   to manage local presets. Duplicate copies the saved definition. Choose
   **Preview draft** to test unsaved changes. **Restore original** returns to
   prior playback. Reset does not remove the library. Changing a saved
   definition does not alter a running effect. Rename retains a simulator ID
   and an immutable local identity. A duplicated or recreated preset gets a
   new identity even if the numeric slot is reused. Schedule reviews bind
   the selection to its identity and library revision. Reopen stale editors.
   Reassign even disabled timer slots before deleting a referenced preset.
4. A pattern repeats each color for BulbsPerColor consecutive bulbs across
   zone boundaries. Activation, previews and timers share the same compiler. A zone
   layout uses one base color per zone. Optional per-zone effects override the
   specified region with their own palette, motion, grouping, brightness and
   speed. Use multiple colors for visible chase motion.
5. **Export library** downloads a version 1 or 2 document. **Download previous
   version** retrieves the most recent backup. **Import library** restores a
   complete document after confirmation. Full imports generate new local
   identities. First reassign all timer slots referencing library presets
   to White or Chase, including disabled slots. Export important versions separately
   because the next successful change replaces the single previous backup.
   Refresh other tabs after changing the house layout. Stale library writes
   are rejected and must be reapplied after reloading.

### File formats

- `zones.json` is a list of 18 objects with `Zone`, `Name`, `Start`, `End`,
  and `Count`. Zones 1–18 cover every bulb 1–387 exactly once, with inclusive
  ranges. Import accepts integers or decimal strings for legacy numeric fields.
- `presets.json` maps the six names to settings. A `Pattern` uses `Colors`
  and `BulbsPerColor`. A `Zone` or `Zones` preset uses a `Zones` map with
  keys "1" through "18". Optional fields include `Description`, `Mode` (0–16),
  `Speed` and `Brightness` (0–255). The importer keeps accepted source settings
  and numeric types. Playback compiles a separate copy with defaults for absent
  settings. Unknown fields cause rejection. Custom colors support #RRGGBB and
  Red, Green, Blue, White, Yellow, Orange, Purple and Off. Patterns accept 1–30
  colors and 1–60 bulbs per color.
- `ZoneEffects` is an optional simulator extension keyed by zone number. Each
  entry takes pattern fields. For example, this synthetic preset uses a white
  base and a separate two-color chase in zone 2.

```json
{
  "Type": "Pattern", "Colors": ["White"], "BulbsPerColor": 1,
  "Mode": 0, "Speed": 127, "Brightness": 180,
  "ZoneEffects": {
    "2": {"Colors": ["Blue", "Off"], "Mode": 1, "Speed": 100, "Brightness": 200, "BulbsPerColor": 3}
  }
}
```

Legacy zone numbers can have leading zeros in the layout, `Zones` and
`ZoneEffects`. Each physical zone may appear only once per map. The editor
preserves original keys on description-only edits and writes decimal keys
when changing a map. Reload other tabs after edits to refresh their preset
buttons. Stale preset activations are rejected.

The version 1 library contains `version`, `zones`, `presets` and local `ids`.
Identities and generation revisions are private simulator metadata. Imported
files use UTF-8. The browser sends each JSON value directly so duplicate keys
remain detectable and the 48 KiB canonical export fits the 64 KiB request cap.
Excess formatting in external files can exceed that cap.

### Storage and recovery

Use one dashboard process for shared in-memory playback. Independent writers
serialize their storage transactions and recheck the generation under the
lock. Keep the project in a trusted, private, local directory. Do not use a
network drive, a synchronized folder or a directory writable by other users.
Keep production files outside this tree. The fixed, ignored store is
`.simulator-data/`. First publication stages a complete private directory
beside it (`.library-*/`). The simulator accepts no client paths.

**Linux and Raspberry Pi.** The store uses 0700 directories and 0600 files,
checks ownership and link counts, opens paths with no-follow flags and
locks the stable parent directory with flock. File fsync, atomic rename and
directory fsync protect snapshot and manifest publication.

**Native Windows.** Use Python 3.13 or later on local NTFS. Python 3.13
creates 0700 staging directories with a restricted Windows ACL for the
current user and administrators. Windows ignores most POSIX mode bits.
Keep the parent and any existing or restored store private using Windows
ACLs. The application does not audit custom ACLs. It rejects reparse points
and multiply linked data files. A persistent sibling file,
`.trimlight-storage.lock`, is opened with exclusive sharing during each
transaction. Closing its handle or process exit releases the lock. Do not
delete the file to unlock it. Contention times out after ten seconds and
the write fails. All file contents are flushed with os.fsync before closing
the writer. Same-volume MoveFileExW with MOVEFILE_WRITE_THROUGH publishes
each snapshot, manifest and staged directory. Windows has no portable
equivalent of POSIX directory fsync. Write-through requests cannot guarantee
the same metadata ordering after a sudden power loss. Maintain separate
backups. Publication errors are reported without a weaker fallback.

Each save checks the on-disk generation under a lock, publishes immutable
SHA-256-named snapshots, then atomically replaces `manifest.json` with
both current and previous references using the platform operations above. Only then can old generations be pruned. The first
successful migration retires the older simulator-only `library.json` and
`previous.json` as `.legacy` files. Export separate backups for longer
retention. If a storage error occurs during publication, restart and check
the saved version before retrying. A final sync failure has uncertain
durability even when the new pair is visible.

**First save and interruption (W1).** An absent directory and an empty
directory both mean there is no committed library. Both yield the same
in-memory samples. The first commit becomes visible when the complete
staging directory moves to the store path. On Windows, under the same
exclusive lock used for the revision check, the simulator must first
remove an empty destination. This operation fails on a nonempty directory.
It cannot remove an existing manifest, generation or legacy backup.

If that move fails, the caller receives an error and the first edit remains
unsaved. Restarting after a crash before the move looks like a first run.
There is no persistent attempt marker. A crash can leave a private
`.library-*` sibling containing uncommitted data. It is never loaded or
promoted automatically. Preserve it privately for inspection if needed.
If the process exits immediately after the move, check the saved library
before retrying. The new revision can already be visible even when the
caller did not receive confirmation. These rules cover process interruption,
not physical power loss or external removal of the entire store.

Run `python -m unittest -v test_trimlight_storage.InitialPublicationTests`
on Windows or Linux to reproduce the failure and process-exit cases in
temporary directories.

If the current snapshot in a nonempty store is damaged or missing, restart
to enter read-only recovery.
**Restore validated backup** rechecks the previous snapshot under lock and
publishes a new generation. If the manifest or both versions are unusable,
startup fails closed. Stop the simulator, preserve the directory privately
and restore a trusted complete directory backup before restarting.
Do not delete individual snapshots or reuse production paths.

### Future synchronization boundary

`trimlight_library.change` edits validated definitions, `LibraryStore` persists
them and `compile_preset` converts them for local playback. `plan_changes`
compares two versions without I/O. It returns content revisions and name sets
for additions, updates and removals. A layout change marks shared names for
re-evaluation. A rename appears as a removal and addition. This comparison is
informational only. There is no controller client, sync worker, remote ID
mapping or outbound operation in this feature.

A future separately authorized service should consume validated snapshots,
keep its own last-confirmed revision and remote ID mapping, and verify the
controller's supported list, persistent save, update, delete and read-back
operations before enabling any writes. Treat unsupported zone effects,
conflicts, renames and removals as requiring explicit resolution. Never infer
a permanent save from `device/effect/preview`. Require read-back verification,
idempotent retries and rollback before advancing the confirmed revision.
Keep that service outside the simulator's account and network boundary.

## Isolated validation

Run the backend tests with Flask available. The optional browser test requires
Playwright and Chromium. It intercepts browser requests in an offline context
and passes them to the in-memory client. Check for a skip if Playwright is
absent. The launcher test mocks server startup. No test runs production scripts.

```sh
TRIMLIGHT_OFFLINE=1 python3 -B -m unittest -v test_trimlight_safety test_trimlight_simulator test_trimlight_offline test_trimlight_library
TRIMLIGHT_OFFLINE=1 python3 -B -m unittest -v test_trimlight_browser
```

## Future Raspberry Pi isolation

This is a deployment design only. No service has been installed or deployed.

- Keep the existing production account, home, directory and port 5001 separate.
  Give simulation its own unprivileged account, virtual environment and root-owned
  read-only directory such as `/opt/trimlight-simulator`. Include only the
  offline launcher, adapter, simulator, trimlight_library.py, safety module, packaged HTML, JS, CSS
  and animation catalog. Exclude production scripts and configuration.
- Deny the simulator access to production files and user homes, including
  through shared groups or symlinks. Use a dedicated service manager secret
  source with restrictive permissions. Do not inherit production environment
  variables. Consider `ProtectHome=yes`, `ProtectSystem=strict`, `PrivateTmp=yes`
  and `NoNewPrivileges=yes`. Keep playback in memory. Pre-create the private
  `.simulator-data` directory as a separate writable exception owned by the
  simulator account. Keep code and assets read-only.
- Use a single worker with a locked-down WSGI server and the offline entry
  point, with debugging, dotenv and reload disabled. Bind only to IPv4 loopback
  port 5002. Keep any remote use inside an authenticated SSH tunnel that
  preserves the exact host and port. Never expose Basic authentication over
  plaintext LAN or public HTTP.
- Enforce outbound isolation at the OS level for the simulator account.
  Permit replies on established inbound loopback connections. Deny new outbound
  connections, including loopback port 5001, the controller LAN, DNS, internet
  and IPv6. Do not share controller sockets, devices or privileged groups.
  A loopback listener alone does not restrict outbound access.
- Before approving use, verify restrictions with synthetic fixtures and mock
  destinations. Test a missing flag, missing token, rejected requests, restart
  behavior, resource limits and multi-tab load without probing real services.

## Standalone simulator example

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
