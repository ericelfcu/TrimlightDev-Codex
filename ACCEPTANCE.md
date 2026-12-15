# 1.0.0-rc.1 · engineering acceptance record

See the [current control and API audit, corrections and owner checklist](FEATURE_AUDIT.md) for the latest validation scope. Physical and Samsung acceptance remain pending.

Candidate for review. Owner acceptance pending. The [inventory](CONTROL_CENTER.md)
maps the original files and data. Automated results apply only to synthetic
fixtures. Run the offline-simulator workflow on the exact PR head for the
Windows and Ubuntu evidence. It uses Python 3.13, Chromium, startup checks
and unittest discovery, and rejects skips. For a local development copy
install the workflow dependencies and Chromium in an isolated test venv.
Set TRIMLIGHT_OFFLINE=1 and run `python -B -m unittest discover -v`.
Chromium requests are intercepted by in-process clients. No real keys,
server, device, home network or house files are needed.

## Functional acceptance matrix

Pass means the stated automated behavior passed locally. Partial means the
specified check covers part of the workflow. The final column identifies
required real-world or remaining manual checks. Test names omit test_.

| Original → location | Expected result | Evidence | Result | Remaining verification |
|---|---|---|---|---|
| Offline launcher → default menu | Loopback only, no live routes or live preferences | launcher_defaults_to_isolated_preview, center_preview_without_transport | Pass | Windows double-click |
| Companion startup → Setup | Persist validated approvals, refuse even offline=0 | private_preferences, launcher_live_requires_explicit_choice_and_absent_flag | Pass | Host vault and account |
| Enrollment → host only | Protect keys, refuse wrong permissions | private_synthetic_enrollment_and_rotation, safety suite | Pass | Real OS credential prompts |
| Discovery → Dashboard | Read-only discovery, pinned controller and layout before writes | discovery_pins_and_disconnect, identity_and_offline_guard | Pass | Edge identity and wiring |
| Controller state → Dashboard | Show reviewed mode, matches, brightness and rule status | center_browser, mobile_chromium | Partial | Real readback and unique match |
| Local presets → Library | Search, filter, favorite, preview and reopen | center_browser, center_preview_without_transport, mobile_chromium | Pass | Personal content reconciliation |
| Preset Studio → Studio | Create, copy, edit, rename, confirm deletion and preserve references | crud_revision_backup_export_restore, stale_schedule_after_reuse, center_browser | Pass | None |
| Static patterns → Studio | Add motion, set speed, preview, save, activate, restore and schedule same ID | center_browser | Pass | Edge playback |
| Catalog → Studio | Browse and preview custom and built-in modes, direction and pixel length | every_catalog_entry_and_nested_preview, builtin_variation, center_preview_without_transport | Partial | Reusable motion prompts and visual fidelity |
| Legacy scenes and overrides → Studio | Respect padded keys and bulb spacing in preview, timer and playback | zone_identifier_edits, exact_spacing_all_paths, zone_effects_preview_without_writes_and_scheduling | Pass | Actual file formats |
| Zone sessions → Zone Manager | Static, animated, preserve, darken, restore | animated_masks, zone_ranges_color_and_restore | Pass | Physical static controls only |
| Wiring → Zone Manager | Validate variable geometry, preserve absolute bulb masks | variable_wiring_noncontiguous_targets, nonuniform_layout_and_all_bulbs | Pass | Installation boundaries |
| Logical map → Zone Manager | Add, merge, undo, split, rename, validate and assess impact | center_browser, map_validation_and_migration | Partial | Reorder, delete and portable map exchange by hand |
| Photo → Zone Manager and Preview | Verify distance, numbering, multi-view persistence, undo, checksum, reload, stale writes and detached paths | photo_manager, legacy_detached_paths | Partial | Actual alignment and touch precision |
| LED simulator → Preview | 387 individual bulbs, selection, masks, animation and brightness | simulator_dashboard, speed_and_brightness_extremes, center_browser | Partial | Visual rate and restart |
| Daily timers → Schedules | Overnight windows, paused shared clock and correct restore | clock_bounds_and_overnight, shared_monotonic_clock, timer_restore_reused_slot_and_unchanged_occurrence | Pass | None |
| Weekly automation → Schedules | Reject overlap, preserve owner, next event across DST, pause on drift and restart | weekly_projection_and_overlaps, offline_forecast_browser, weekly_reference_and_next_event, conflicts_native_ownership_and_end, schedule_restart_reconnect_and_app_override | Pass | Clock and optional supervised window |
| Live operations → Dashboard and Zones | Confirm modes, presets, brightness, native selection and static zones | browser_live_session_with_fake_controller, mobile_chromium, all_presets_crud_readback_manual_restore | Pass | Edge |
| Playback snapshot → Dashboard | Continue after review, restore Native Timer, stop after conflicting changes | delayed_timer_to_manual_consecutive_presets_and_restore, recovery_checks_reviewed_state_and_native_settings | Pass | Edge |
| Error and retry boundary → Dashboard | ACT stage, no automatic resend, stop on changed native state | activation_diagnostics_and_native_timer_preservation, ambiguous_preview_recovery_does_not_resend, scheduler_never_retries_interrupted_transition | Pass | Incomplete firmware responses |
| Private proxy → mobile | Require gateway, TLS origin, login, logout, CSRF and expiry | private_tls_configuration, expiry_logout_origin_and_cross_client_csrf, no_forwarded_trust_or_unauthenticated_access | Pass | Caddy, CA and LAN |
| Browser navigation → all seven views | Fit 375 and 768 CSS px, edit a preset on touch, cancel and confirm physical commands | mobile_chromium | Pass | Android and Safari |
| Shared state → desktop and phone | Reject concurrent submissions and stale buttons even with numeric reuse | concurrent_submission_and_uncertain_write, two_clients_restore_and_reject_same_state_replay, stale_activation_two_tabs | Pass | Real simultaneous devices |
| Library import → Settings | Preserve original source, reject conflicts, migrate explicitly, roll back both directions | map_validation_and_migration, center_browser, export_roundtrip_at_limit, legacy_migration_retires_stale_files | Pass | Personal data |
| Storage → host backup | Verify cold restore and detect damage, preserve early plans | private_backup_restore_and_corruption, backup_plans_before_first_library_edit | Pass | Private destination ACL |
| Atomic storage → recovery | Fault handling, exclusive writers and manifest integrity | transaction_fault_matrix, process_lock_first_save_and_update, process_exit_either_side_of_directory_move | Pass | Power loss on actual disk |

## Security and reliability assessment

* The local account, checkout and OS are trusted. Review Caddy's executable
  and CA independently. Setup accepts local absolute paths. The proxy process
  uses a restricted environment. No credentials belong in backups or client
  storage. Mobile users have full shared control, with 30-minute sessions.
  Restrict the firewall and IP allowlist, rotate passwords on loss and
  remove the CA when retiring access. Keep loopback servers private.
* Exact origin, host, authorization, CSRF and strict request shapes remain
  required. The CSP continues to prohibit external resources. Photo decoding
  stays in the browser. User text uses DOM text nodes. Import limits, duplicate
  key checks, snapshot validation, private paths and exclusive commits apply.
  The checksum is for accidental damage. Accept only trusted files.
* Reviews bind playback, connection, generation, plan, library and layout.
  Commands consume a review under the shared lock. Writes are never retried
  automatically. Handoff requires human review. The controller offers no
  demonstrated atomic compare-and-set. Do not operate another host in parallel.
  Treat uncertain delivery as a potential physical change.
* This is source review and synthetic regression testing. It is not a
  penetration test, firmware attestation or proof of network isolation on a
  particular PC. Retain original data until all migration checks pass.

## Known issues and limits

| Severity | Limit | Mitigation |
|---|---|---|
| Release gate | Owner data, actual firmware, mobile TLS and device browsers unverified | Complete checklist before daily use |
| High impact external risk | An undetectable competing device write could occur after verification | Single operator, no parallel automation, inspect and stop on drift |
| Medium operational | Power failure, host sleep or exit can leave lights active and lose RAM playback snapshots | Review after restart, retain native ownership when unattended |
| Medium operational | Trusted host compromise or leaked home CA could expose local control | Dedicated login, disk encryption, private ACLs and CA removal |
| Medium compatibility | Preview cannot guarantee built-in appearance or precise timing. Masked motion and complex frames cannot be transmitted safely | Preview only where refused, confirm supported designs visually |
| Low | Activity is bounded and volatile. Photos are per browser profile and need a separate backup. Native times may be unavailable | Keep originals, review enabled count and do not infer native timing |
| Low | Raspberry Pi OS, WebKit and actual touch devices are outside desktop Chromium CI | Validate before adopting those platforms |

## Consolidated owner checklist

1. Stop other instances. Back up and verify a restore in a new location.
   Check every original name, definition, ID, schedule and range against
   private originals. Confirm the 18 runs and 387 bulbs independently.
2. In preview mode verify strip boundaries, direction, map, color spacing,
   scene variations, merge/undo and timers. Check no physical response.
3. Verify local enrollment and pins read-only. Record firmware, initial
   mode, native enabled count and current lighting. Stop on discrepancies.
4. Verify the home certificate fingerprint, approved phone login and
   rejection from an unapproved device. Test all views, sign-out and expiry.
   Open PC and phone together. Check a stale review requires refresh.
5. With an observer and a safe window, confirm one low-brightness static
   command. Compare acknowledgement, reviewed state and visible output
   separately. Check first and last bulbs of selected runs and intended dark
   bulbs. Verify a supported animation and change presets without discarding
   the original snapshot. For verified original designs check CandyCane
   three red then three white and Nebraska alternating red and white.
6. Review after each operation. On uncertainty record only the sanitized
   stage, inspect lights and stop further activation until resolved.
   Restore the original mode. Verify Native Timer and enabled rules are
   unchanged. Never alter a native rule to satisfy this test.
7. Test plan editing while paused. Only if native automation is already
   independently confirmed disabled and separate automation testing is
   desired, observe one supervised short window, end and pause. Otherwise
   leave native ownership and mark physical scheduling unverified.
8. Verify clean shutdown, closed LAN listener and paused restart. Record
   platform, build, observations and outstanding failures without secrets.
   Keep the prior version available until formal acceptance.

### Unified controller library addition

The native_library_browser fixture combines seven local and 24 controller
entries. It covers duplicate names, canceled and confirmed ID activation,
restoration, independent copying, animation editing, preview, local schedule
assignment, collection refresh and disconnect. API tests exercise changed
definitions, duplicate IDs, incomplete records, unknown fields and exact
built-in and custom conversion. Owner acceptance still requires read-only
comparison of the actual controller list and available copy actions.
