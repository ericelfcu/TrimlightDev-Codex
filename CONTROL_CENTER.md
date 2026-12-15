# Trimlight Control Center v1.0 · release candidate

## Stage A · source inventory and migration contract

Baseline 226021a (main, PR 9). Inventory is of tracked sources and formats,
not private files. There is no tracked personal library, house photo, complete
native effect inventory or firmware response. Do not initialize an existing
installation from samples or infer saved content from six shortcut names.

| Source / existing capability | Destination | Preservation contract |
|---|---|---|
| dashboard.html, dashboard.js controller, mode, brightness, power, timer, messages | Dashboard and Preview | Physical commands stay in the authenticated Edge channel. Legacy dashboard actions simulate only |
| Preset shortcuts, saved effect picker, White and Chase simulator IDs 1–2, Christmas editor | Library and Preview tools | Keep quick actions and legacy local editor with revision checks |
| simulator.html, simulator.js and trimlight_simulator.py wiring strips, count, highlight, per-bulb color, animated frame, master dimming, run/pause, manual clock, reset, backup | Preview and Studio | Preserve original renderer and simulated clock. No transport |
| Static zone sessions, preserve/off, animated on/off/color/restore, region overrides | Zone Manager and Studio | Distinguish physical contiguous runs, software groups and preview-only combinations |
| library.js, trimlight_library.py name, description, duplicate, rename, delete, draft/play, house editor, import/export and recovery | Library, Studio, Zones, Settings | Preserve raw legacy values and immutable local identities. No renumbering of retained designs |
| data/animations.json 17 custom modes, 180 built-ins, search/filter, animation draft controls, preset colors, reverse/pixel length, restore | Studio | Catalog entries are resources, not 197 saved presets. Rendering is approximate |
| Two simulated daily timer slots, day masks, edit, validation, review, clock | Schedules | RAM only, separate from weekly plans and native schedules |
| trimlight_automation.py IANA weekly plans with enabled days, overnight, overlaps, owner, arm and pause | Schedules | One local plan per pinned device. No native schedule writes |
| trimlight_companion.py and trimlight_edge.py discovery, layout pin, state review, native references, presets, built-ins, brightness, physical zones, modes | Dashboard, Library, Zones | Keep explicit confirmation, P4-1, ACT-01…07, no retry, exact readback and conflict checks |
| In-memory physical restore, review/continue, discard and disconnect | Dashboard | Never conflate playback, a configuration backup and simulation restore |
| trimlight_safety.py, companion_config.py, companion_app.py, offline_app.py | Startup and Settings | Separate offline and live processes. Credential enrollment stays local |
| mobile_app.py, trimlight_mobile.py, mobile-login.html | Same navigation on HTTPS | Retain Caddy private address allowlist, Waitress loopback, mobile sessions, CSRF, expiry, logout and generation checks |
| trimlight.py, trimlight-details.py, trimlight-cli.py, trimlight-web/app.py | Separate original administrative tools | No new launch/import path. Production API, session files and CLI left untouched |
| trimlight_storage.py, LibraryStore, library.legacy and previous.legacy | Settings / recovery | Keep Windows/POSIX locks, validated immutable files and current/previous manifest |
| 124 tests across browser, companion, library, mobile, offline, safety, simulator and storage, GitHub offline-simulator workflow | Release validation | Synthetic Linux/Windows and intercepted browser runs. No physical proof |

### Data sources and migration

* Portable library v1 stores zones, presets and numeric IDs. A private snapshot
  adds identities and a generation. Raw zones.json and presets.json are
  operator-selected imports only. Patterns use Colors, BulbsPerColor, Mode,
  Speed and Brightness. Zones and ZoneEffects may have zero-padded keys.
  Examples are Everyday, Nebraska, Christmas, Halloween, CandyCane and
  ChristmasMagic. Other names must be discovered from the loaded document.
* Legacy active-effect, zone-control, animated-zone and animation-preview
  session files represent transient controller observations. They are not
  read as definitions. Preserve originals separately. Native references come
  from device readback only. No assumption of permanent preview storage.
* Keep portable v1 untouched on read. Store new metadata and logical ranges
  in a versioned extension on explicit save. Validate a candidate before
  atomic commit. Group edits leave stored physical targets unchanged. A full
  portable replacement differs from restoring the private directory because
  imports create fresh identities. Preserve .simulator-data and
  .companion-plans together. Never copy plaintext secrets into exports.
* Existing gaps include geometry constants, separate control panels, volatile
  startup variables, no searchable metadata or photograph mapping, no
  upcoming action summary and stale cross-tab edits. A physical layout edit
  can invalidate pins or change the interpretation of every zoned design.
  Keep explicit review and use fresh approval after wiring changes.

### Architecture

One browser shell organizes the existing components. Library operations and
drafts use only /offline/api with the existing authorization, queue and
storage boundary. A local renderer consumes the same RGB frame for strips
and photo paths. Only explicit live controls use /edge/api under the existing
identity, session, revision, playback and automation locks. Native playback
is external state. Never infer real playback from the preview.

## Windows upgrade from the previous release candidate

1. On the existing instance, record the local preset list, physical ranges,
   approved device and layout, weekly rules and current native ownership.
   Export the local library and map. Preserve your original photographs.
   Pause dashboard automation and finish any playback recovery before
   stopping with Ctrl+C. Leave the native timer untouched.
2. Retain the complete old directory privately. In PowerShell, from the old
   folder, choose a **new** archive name in an existing private directory.
   Do not upload that archive to GitHub.

   ```powershell
   .\.venv\Scripts\python.exe center_backup.py backup ..\before-views.tlbackup
   .\.venv\Scripts\python.exe center_backup.py verify ..\before-views.tlbackup
   ```

3. Install the updated branch in a **new sibling folder** under the same
   Windows account. Follow Installation below for its venv. From that new
   folder restore to an unused directory.

   ```powershell
   .\.venv\Scripts\python.exe center_backup.py restore ..\before-views.tlbackup --into ..\verified-views
   ```

   Using File Explorer copy the restored .simulator-data and, if present,
   .companion-plans into the new folder only if neither is already there.
   Never combine two installations. Keep the private preferences directory,
   credential vault, Caddy installation and trust settings in place. Do not
   re-enroll, repin or change the network address merely for this update.
4. Launch Preview only first. Check every local original and variation,
   all 18 zones, 387 bulbs and old paths against your inventory. Start
   Desktop control separately after stopping Preview. Review read-only,
   compare controller counts and confirm weekly rules, owner, approved
   wiring and native timer before considering physical operations.
5. To roll back stop the new version, keep its data and photos backed up,
   and resume from the untouched older folder. Older clients cannot edit
   the new Sections or originalMap fields. Do not point them at new data.
   The same browser profile retains its separate photo store.

## House photos and paths

**Zone Manager → Map house photos** opens the manager. Save zone changes
first. If you see Original paths, these were copied from the old map with
their existing bulb numbers. No earlier version recorded the image itself.
Select that paths-only view. Under **Edit selected view**, use **Replace or attach photo, keeping paths** to choose the exact
original picture and inspect alignment. Never attach an unrelated image.
A boundary change also preserves the original path-bearing map in the
library. Detached paths remain available after a split or merge.

Under **Create a new view**, enter a unique name and choose a new photo.
**Photograph to display** switches pictures. **Zone to draw on this photo**
chooses the bulbs. To rename, change **View name** under **Edit selected
view** and click **Rename view** once. The warning stays until **Save views**
succeeds. Reset photo draft discards all photo edits since the last save.
Keyboard users can enter percentages from the left and top and press
**Add point** for each corner. For pointer input, tap in
ascending bulb order, starting and ending at the outermost bulbs. Include
every turn. At least two distinct points are required for a multi-bulb
path. Bulbs follow distance along the displayed segments. The spacing
assumes uniform distance in the image and does not correct perspective.
Select another zone for another path. A physical bulb can appear once
per view and in multiple views. Use numbers, zoom and scroll to check
detail. Undo applies to path edits in the active view. Clear path explicitly
removes whole intersecting paths. Reset draft reloads all saved views.

**Save views** asks before keeping photos in IndexedDB on this device.
Return in the same non-private browser profile at the exact same address
and port. Browser profiles, mobile HTTPS, desktop and offline preview
have separate storage. No photograph is uploaded to the host or controller.
Use only a trusted, encrypted personal device. Browser data is accessible
to the profile owner. Logout does not erase it. Removing a photo keeps
its paths. The prior saved version can still contain the photo.

Use **Private backup and photo removal → Export views** regularly and
before clearing browser data, changing devices, changing address or
upgrading. Protect this private JSON as a house photograph. Import only
your own archive, inspect the draft, then save. A SHA-256 checksum detects
accidental corruption, not a malicious replacement. Review previous views
can recover the previous collection. If storage is damaged, export the
recovered draft to a new private profile. A stale tab cannot replace a
newer saved collection. Export that tab's work before reloading.

Up to 32 views share a 32 MB serialized limit subject to browser quota.
Input images are JPEG, PNG or WebP up to 12 MiB. The manager stores a JPEG
render up to 2000 pixels on the long edge. Keep original photographs.
Photos and their new paths require their own backup alongside the host
archive. The application does not automatically synchronize devices.

Use Preview on a library card, then House view. Switching views preserves
the animation. Photo and LED strip use the same simulated frame, speed,
play state and preview brightness. These controls never activate lights.

## Collection and schedule review

The old and new controller selectors require integer IDs 0–255 for native
activation. Previously records failing that check were omitted. Review
controller now shows the returned row count, valid IDs and reference-only
entries. Clear search, choose All sources, All categories and All effects
(the All option) to compare counts. Unrecognized IDs remain visible and
cannot trigger writes. Duplicate numeric IDs still block ambiguous review.
If the reported count itself is 23, no missing 24th item can be inferred.
Controller definitions missing required parameters cannot be reconstructed.
Sort by source or name without changing IDs. Review again after editing
the library. If a read fails, physical commands lock. Pause automation
if applicable. Disconnect requires confirmation and releases the playback
snapshot. Prefer review and restoration first when safe.

In Preview, **Test one simulated bulb** temporarily darkens other simulated
bulbs. Choose a wiring number and color, then **Preview one bulb**.
Use **Restore original** to return to the initial simulation snapshot.
This test cannot send a physical command.

In Studio choose **Zone colors and independent effects** and add one
logical effect per roofline. For example use red and green Chase above and
white Breath below. Each range restarts the sequence. These assignments
are stored by fixed bulb ranges and take priority over physical overrides.
Overlapping logical effects are rejected. Mixed motion is preview-only.
Save variation leaves the original intact.

**Schedules → Simulate eight days** accepts multiple disposable weekly test
windows. Select start weekdays, an IANA time zone and a date. The agenda
shows initial state and transitions with local AM/PM time, zone abbreviation and UTC offset. The total is elapsed time across eight local dates, including daylight-saving changes. Use Preview to see
a preset. The connected weekly editor has a separate Simulate weekly draft
button that tests unsaved rules using the same date and their configured
zone. The calculation uses the same weekly clock rules as automation.
No simulation saves a plan, changes ownership or arms the worker. Save and
arm are separate authorized operations. Local test windows are temporary.
The native schedule is never copied into the test timeline.

## Installation

Use a local, private, trusted checkout. Stop earlier versions after pausing
automation and resolving playback. Before upgrading, keep a cold copy of the
original checkout and its private data in encrypted storage. Never delete a
missing or corrupt primary to make the application boot.

### Windows 11

Use Python 3.13 with the Windows launcher. Open PowerShell in the checkout.
Install once under your Windows account on local NTFS.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-companion.txt
```

Double-click **ControlCenter.cmd** for each start. Use a password manager to
generate different 64-character random hexadecimal passwords for simulator,
companion and mobile. Record them in your manager. Only choose Remember on a
trusted single-user account. Windows Credential Manager stores each choice
under Trimlight Control Center. To rotate, stop the host, remove that saved
entry and supply a fresh password next launch. Keep API enrollment separate.

### Linux and future Raspberry Pi

Use a dedicated unprivileged account and a private home on local storage.
Install Python 3.13, venv support and CA certificates. Run interactively.

```sh
umask 077
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-companion.txt
.venv/bin/python control_center.py
```

Use a password manager for prompts on each start. Linux API enrollment is
permission-protected plaintext, so use disk encryption. Do not put secrets
in service files. An interactive launcher keeps live and LAN opt-in explicit.
Unattended boot, Raspberry Pi hardware and ARM Caddy are pending validation.

### Start and stop

1. **Preview only** is the default. Browse to http://127.0.0.1:5002/ and
   sign in as **simulator**. No live routes are installed. Start here to
   migrate the library and check the bulb map.
2. **Desktop control** uses http://127.0.0.1:5003/ and **companion**.
   Use a separate clean terminal for live use. Any TRIMLIGHT_OFFLINE flag
   blocks it. Previous API enrollment is reused. For first enrollment only,
   run companion_config.py with the venv Python in a private terminal as
   described in [Companion](COMPANION.md). Discover read-only, independently
   check identity and wiring, then stop and use **4 Setup** to save the
   reviewed fingerprint pair. Restart with **2** and review before use.
3. **Home Wi-Fi** starts the PC and phone on the same instance. First use
   **4 Setup** to save host and allowed phone IPv4 addresses and the absolute
   path of a locally installed, checksum-verified Caddy executable. Confirm
   all values every launch. Follow [Mobile](MOBILE.md) for private firewall,
   CA verification, phone trust, home screen and removal. Menu 3 replaces
   the manual environment and launcher commands. Use the printed HTTPS
   address on your phone. Never bypass TLS warnings or forward ports.
4. **Setup** stores nonsecret preferences under
   `~/.config/trimlight-control-center/settings.json`. Blank keeps approvals.
   CLEAR removes them. Recheck pins after a physical layout change. Preserve
   this file separately under private permissions or repeat setup on a new
   host. Never transfer approvals without reviewing identity and paths.
5. Pause automation, review playback, restore if desired, sign out on
   phones, then press Ctrl+C on the host. Close the private browser window
   to clear cached Basic authentication. Stopping ends mobile access and
   loses volatile timers and snapshots. It sends no lighting command.

## Daily use

* **Dashboard** shows the last review, unique matching definitions where
  possible, upcoming local windows and recent controller activity. Review
  refreshes state. A match describes reported settings only. The same
  Custom 0 label may cover many different effects. Verify visually.
* **Zone Manager** uses one-based inclusive ranges such as `1-5, 11-15`.
  Split at the first bulb of the second part. Merge selected rows, reorder
  with arrows or add a row and reassign its bulbs. Resolve overlap, gaps and
  duplicate names. Undo steps back through the draft. Review before saving.
  Logical definitions never write wiring. Existing designs retain absolute
  bulbs. Keep them, cancel the map change or explicitly retarget a variation.
  A wiring boundary edit can move legacy per-run overrides. Review affected
  designs and schedules and reapprove the layout before live operation.
* To map a house, pick a local PNG, WebP or JPEG. Select each zone, tap
  points in ascending bulb order, then Save views and export a private backup.
  Review placement after geometry changes.
* **Preset Library** searches name, description, category and tags. Star a
  preset in Studio to pin it. Connect and review to include Controller cards alongside Local cards.
  Search by name or #ID. Controller names may repeat. Use the ID and
  source label before confirming activation. Disconnect removes the remote
  cards. Save as Local Preset creates an independent, uniquely named design
  in Studio. Preview, edit and schedule the copy like any other local preset.
  Review again after saving before physical use. Controller originals are
  never replaced. Only local copies are included in library backups. Preview is local even in a connected session.
* **Animation Studio** opens saved static designs for further editing.
  Select a mode, spacing, colors, speed and brightness. Save animation
  stores a reusable custom mode and speed. Use animation copies those
  values into a draft. Save variation preserves the old definition.
  Built-ins expose pixel length and reverse. Their colors and motion are
  illustrative. Zone overrides and masks with motion are preview-only.
  Static targets switch unselected bulbs off. Complex scenes that cannot
  be encoded exactly are blocked. Use a simpler scene or keep it local.
* **Preview** renders individual LEDs and mapped paths from the same frame.
  Play, pause, restart and change preview rate independently of the test
  clock. The simulator is shared across tabs. Coordinate preview work.
* **Schedules** separates two volatile simulator timers from persistent
  local weekly windows. Choose an IANA zone, days, start, end, preset and
  enable status. An earlier end crosses midnight. Disable or move overlapping
  windows before saving. Native Timer retains ownership by default. Leave it
  there with any enabled or unknown native automation. Never arm both.
  Dashboard ownership requires independently disabled native automation,
  verified Manual or Off and explicit arming. The worker checks every 30 s.
  Active windows apply on arming. Adjacent windows transition directly,
  otherwise exit turns lights off. Skipped DST minutes do not run, repeated
  wall times can re-enter a window. No missed-window replay. Restart pauses
  automation. Check lights after downtime. The activity list retains the
  last 32 service events in memory. See COMPANION.md for recovery.
* **Settings** supports portable export, merge and previous-version review.
  Do not paste credentials. If a stale revision is reported, keep unsaved
  work separately and reload. If a physical result is uncertain, stop,
  inspect the lights, review state and native settings. Retry no command
  blindly. Continue from reviewed playback is an explicit handoff. Restore
  previous state is a playback operation, never a library restore.

## Migration, backup and rollback

The original v1 documents remain readable. New project features write v2
only on save. V2 keeps zones, presets and ids, adding groups and motions.
Groups contain name, description, ranges and normalized points (0–10000).
Presets may add Category, Tags, Favorite, Targets or a Builtin definition.
A different installation requires a reviewed v2 document with its matching
contiguous physical runs and complete logical partition. Application limits
are 30 segments of at most 60 bulbs each, 253 user IDs and 48 KiB canonical
library size. These are conservative software limits, not firmware claims.

1. Inventory each original export, including extra preset names and separate
   animation resources. Retain untouched copies. Use the legacy house importer
   for matching zones.json and presets.json containing the six required names.
   Review every collision because that operation replaces incoming names and
   wiring. Prefer Merge for portable libraries. Conflicting names, layouts or
   motions block merge. Resolve explicitly in a separate preview copy.
2. Compare names, counts, ordering, spacing, colors, motion, overrides and
   schedule references before enabling control. Full portable replacement
   assigns new private identities. Reassign dependent rules first. Private
   backups preserve identities. Previous library review swaps one generation
   at a time. Inspect the previous export before rollback, including map and
   animation changes.
3. With the host stopped, use the venv Python from the checkout. Choose
   unused paths under a trusted private directory outside the checkout.

```sh
python center_backup.py backup ../before.tlbackup
python center_backup.py verify ../before.tlbackup
python center_backup.py restore ../before.tlbackup --into ../verified
```

4. The utility validates the current and previous snapshots, plan files,
   checksum and restored contents. No prior saved data needs no archive.
   Preserve any damaged store for recovery. A checksum detects corruption
   but cannot prove authenticity. Keep archives encrypted and private.
   No photo, password, key, device configuration or volatile playback is
   included. Protect the separate settings copy as well.
5. Restore into a fresh private checkout by copying the verified
   `.simulator-data` and, if present, `.companion-plans` together while
   stopped. Never overlay an active store. Review offline before reconnecting.
   For downgrade use the original checkout and its pre-upgrade v1 backup.
   Older versions cannot consume v2. Preserve later edits in a separate
   archive. If recovery is required, use Settings to restore the validated
   previous snapshot, then check every rule before arming.
