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
