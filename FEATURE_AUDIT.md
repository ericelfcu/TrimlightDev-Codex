# Trimlight Control Center 1.0.0-rc.1 · functional audit

**Decision — keep PR #10 open for review. Production acceptance is outstanding.** Development baseline 09e52f3109a527df24efdb2535ae73efe278260c. Audit scope includes the unified shell, embedded original dashboard, stand-alone launchers, private stores, controller service and legacy compatibility boundary. No real account, installation files, photographs, credentials or lighting equipment were used.

## How to read the matrix

Each control in the index inherits its workflow row, including preconditions, data, source, status and limits. Repeated controls are indexed by generator, not by an assumed number of presets or zones. The request index maps each operation to its exact path, inputs and observed status. Catalog IDs are listed separately. Test names omit the test_ prefix. Find a test with `git grep 'def test_NAME(' -- 'test*.py'`. Run discovery in an isolated environment with TRIMLIGHT_OFFLINE=1 as in .github/workflows/offline-simulator.yml. Tests use temporary directories, in-process Flask clients, synthetic HTTP responses, isolated Chromium and spawned writers.

* **Verified** means the stated software behavior has execution evidence. **Corrected** includes a change and regression evidence in this review. Neither implies all input permutations or visual appearance were verified.
* **Hardware Validation Required** includes working mock paths that depend on Edge, OS security, device trust or actual mobile operation. **Unsupported** marks capabilities outside the release. An untraced control has no independent interaction sign-off even when its workflow passed.
* **L** is a local browser or host operation. **S** uses shared simulated state under /offline/api through trimlight_offline.py and trimlight_simulator.py. **R** is an account or controller read. **P** can change real lights. **A** is host automation with potential P. R/P/A use /edge/api via trimlight_companion.py and trimlight_edge.py. All R/P evidence below uses a fake. POST alone does not imply a physical command.
* UI names refer to trimlight-web templates and static scripts of the same name. center.js moves the same DOM controls between views. Simulator and legacy tools use simulator.js and dashboard.js. Library writes use library.js and trimlight_library.py. Offline and connected views share local data, never the physical command channel. All app screens require authenticated access. Local mutations require valid CSRF and origin. Library writes also require the expected revision.

## Dashboard, connection and recovery

|Location and implementation|Conditions, expected action and data|Execution evidence|Status and boundary|
|---|---|---|---|
|center navigation, brand, installation and next-window links|L · Open Dashboard, Zone Manager, Preset Library, Animation Studio, Schedules, Preview or Settings. Hash aliases library and sim-map route to designs and preview. Keep editor drafts in the same document.|center_browser, preview_shortcuts, mobile_chromium|Verified · seven views. No real touch device|
|Dashboard totals, current mode, brightness, unique design match, next event, favorites, recent activity and Settings diagnostics|L/R · Load groups and bulb total from library. Show last reviewed state, avoid inferring identity from Custom 0, show paused status and local plan time. Errors invalidate playback and catalog.|center_browser, review_failure_disconnect, controller_controls, weekly_reference_and_next_event|Corrected · recent activity is volatile. Exact human-visible rendering of every message unverified|
|companion discovery, device list, identity, wiring, firmware, connect, review, poll, disconnect|R · Local info obtains session, discovery lists account devices. Select approved online fingerprint, read fresh status, compare layout. Review discards schedule edits only with consent. A failed read locks controls. Explicit disconnect checks session and generation, drops playback backup and pauses without sending a light command.|discovery_pins_and_disconnect, review_failure_disconnect, collection_counts_sort_reconnect|Hardware Validation Required · corrected failed-review escape. Multi-device dropdown with several real controllers unverified|
|Dashboard preset picker, favorites and card Activate|P · Select current stable identity, reject preview-only effects. Confirm device and action. Send validated preset. Partial targets darken the remainder.|center_browser, stale_selection_invalid_json_external_change_and_uncertain_write, nonuniform_layout_and_all_bulbs|Hardware Validation Required|
|Manual, Off, Native Timer and Apply brightness|P · Confirm switchState 1, 0 or 2. Brightness requires readable Manual playback. Preserve original mode and native configuration.|controller_controls, manual_restore_and_native_transition, activation_diagnostics_and_native_timer_preservation|Hardware Validation Required · corrected dimming eligibility|
|Controller effects & animations disclosure|P · Choose saved numeric ID and view it or select built-in mode, speed, desired brightness, length and reverse. Confirm and compare reread effect, never infer by name.|controller_controls, native_changed_between_review_and_activation, native_collection_roundtrip_and_unsupported|Hardware Validation Required · firmware normalization unknown|
|Zone Manager physical zones, generated checkboxes, color and level per wiring run, select all, clear, fill, apply or dark|L then P · Fill edits fields only. Confirm physical changes. Partial sets require Off or static custom Manual. Serialize exact frame if representable, reject overflow.|controller_controls, browser_live_session_with_fake_controller, unsupported_mixed_motion_and_segment_overflow|Hardware Validation Required · corrected invalid-selection gating. This replaces playback, not wiring|
|Dashboard playback panel, Restore previous state, Continue from reviewed playback, Discard playback snapshot|P/L · First attempted write captures original playback. Keep across authorized switches. Restore only owned state. Continue explicitly accepts reviewed drift with unchanged native configuration. Discard releases only RAM backup. No persistence guarantee after exit.|delayed_timer_to_manual_consecutive_presets_and_restore, recovery_checks_reviewed_state_and_native_settings, ambiguous_preview_recovery_does_not_resend, controller_controls|Hardware Validation Required · not a controller backup|
|Command confirmations, locks, conflicts and diagnostic output|P · Session, layout, state, library and plan checks before dispatch. ACT-01 baseline, 02 mode send, 03 mode read, 04 transition consistency, 05 preview, 06 effect read, 07 comparison. Bounded reads only. Reject intervening changes. Review uncertain writes manually.|transition_interference_stops_both_effect_routes, activation_diagnostics_and_native_timer_preservation, custom_readback_conflicts_stop_before_later_match, final_readback_rejects_native_drift, concurrent_submission_and_uncertain_write|Hardware Validation Required · races between final read and dispatch and invisible external changes cannot be ruled out|
|Edge HTTPS transport and signatures|R/P · GET devices, POST device/get for details, device/update for mode, device/effect/preview for transient playback, device/effect/view for saved ID. Authenticate with fresh signature, reject redirects, redact errors and never auto-resend writes.|signature_headers_paths_envelope_and_fresh_timestamp, no_redirect_or_retry_and_error_redaction, dispatch_boundary_and_safe_transport_category|Hardware Validation Required · no endpoint here saves native effects or schedules|

## Library, Studio and generated editors

|Location and implementation|Conditions, expected action and data|Execution evidence|Status and boundary|
|---|---|---|---|
|Library cards, source summary, search, source, category, All/Static/Animated/Favorites, sort, refresh|L/R · Combine local document and reviewed native rows. Match name, description, category, tags or native ID. Sort by source or natural name order. Refresh on review. Remove remote cards on disconnect.|collection_counts_sort_reconnect, native_library_browser, motion_reuse_filters|Corrected · categories and favorites belong to local designs. Unknown definitions cannot be classified reliably|
|Local card Edit, Preview, Test schedule, Schedule and Activate|L/S/P · Edit loads by name, preview sends draft to simulator. Offline test creates a temporary rule. Connected scheduling creates a disabled draft. Physical activation separately confirmed. Require reviewed revision.|native_library_browser, offline_forecast_browser, center_browser|Corrected · actual activation requires hardware|
|Native cards, reference explanation, Activate, Save as Local Preset prompt|R/L/P · Preserve name and ID even across name collisions. Only copy complete definitions that compile back exactly. Use a new name. Remote original unchanged. Unsupported or invalid IDs remain informational. Reject ambiguous repeated valid IDs.|native_count_discrepancy, native_library_browser, native_collection_roundtrip_and_unsupported|Verified for projection and copying. Hardware Validation Required for actual collection and playback|
|Studio saved selector, New, Play saved, Duplicate prompt, Delete confirmation, Reload, draft name and description|L/S · Create, select, rename, duplicate saved version or delete after dependency checks. New drafts cannot play or delete saved data. Guard draft abandonment. Reload reads latest library.|simulator_dashboard, competing_edits_rename_delete_and_recovery, stale_activation_two_tabs, center_browser|Verified · deleting referenced designs can require changing schedules first|
|Studio Category, Tags, Favorite, Save preset, Save variation, Preview draft|L/S · Save metadata, confirm overwrite with schedule impact, preserve identity on edit, use new identity for variation. Draft changes trigger delayed simulation only. Warn before leaving dirty editor.|motion_reuse_filters, logical_studio_variation, center_browser|Verified · no auto-save. Not every dismissal path exercised|
|library.js generated Pattern fields and segment rows|L/S · Choose mode, speed, brightness, named/hex color sequence and physical bulbs per color. Where present preserve per-color counts and disabled flags. Compile same pattern for preview and saved play.|segment_validation, exact_spacing_all_paths, native_library_browser, import_exact_legacy_definitions_and_wiring|Verified · hardware encoding limited to supported segments|
|Color per zone, physical override enable, generated per-run color and effect fields|L/S · Preserve decimal and padded key equivalence. Reject duplicates. Apply color, spacing, mode, brightness and speed to selected run. Retain unchanged settings on description-only edit.|zone_identifier_edits, padded_maps_and_collisions, zone_effects_preview_without_writes_and_scheduling|Verified · mixed motion preview only|
|Target logical zones, checkbox per group, replacement confirmation, Whole house|L/S · Pin fixed ranges, darken unselected bulbs. Explicitly replace or remove targets, retain physical numbers after regrouping.|map_controls_portable, variable_wiring_noncontiguous_targets|Verified · partial motion unsupported physically|
|Zone colors and independent effects, logical selector, Add zone effect and Remove dialog|L/S · Per-section mode, speed, brightness, color and spacing follow fixed ranges. Reject overlap. Sections override wiring colors.|logical_studio_variation, independent_logical_motion|Verified · independent White Breath and red/green Chase are simulation only|
|Reusable animation selector, Save animation prompt and Use animation|L · Store named mode and speed separately in project. Reapply to draft without overwriting design. Save separately.|motion_reuse_filters|Corrected · no separate reusable motion delete or rename UI|
|Built-in layout, catalog selection, reverse, pixel length, speed and brightness|L/S · Whole house only. Hide incompatible pattern fields and masks. Save editable variation.|builtin_variation, preview_shortcuts, center_preview_without_transport|Verified for editing and encoding, Hardware Validation Required for appearance|
|Studio animation catalog disclosure, category, family, effect, color preset, speed, brightness, preview, restore and timer|S · Filter modes, select named palette when applicable, play a temporary effect and preserve original snapshot. Restore or use simulated timer.|every_catalog_entry_and_nested_preview, legacy_edit_and_catalog, simulator_dashboard|Verified for submission and restoration. No exact visual fidelity claim|
|Library simulator shortcuts and Christmas editor disclosure|S/L · Everyday, Nebraska, Christmas, Halloween, CandyCane, ChristmasMagic where present. Expand all saved effects including simulator White and Chase. Play by ID or return to simulated timer. Open, cancel or confirm revision-checked Christmas mode/speed/brightness save.|preview_shortcuts, legacy_edit_and_catalog, stale_christmas, stale_activation_by_name_and_number|Corrected · reload editor revision and choices after local change|

### Count investigation

Owner evidence currently describes **10 local + 23 controller = 33** with 23 valid IDs and zero reference-only. The 10 and 23 test is synthetic. In f9057a0 and at the baseline, native_effects in trimlight_companion.py accepts integer IDs 0–255 and rejects repeated valid IDs. Earlier selectors omitted invalid records. A synthetic response of 24 containing one non-integer ID can give 23 selectable rows. It cannot explain a current reported total of 23 and zero references by itself. The separate 7 + 24 test verifies the earlier display size, not historical controller contents. Local IDs, the two simulator defaults and 197 animation modes are separate namespaces. There is no comparable earlier raw list in the evidence. **Cause unresolved, no evidence of deletion.** Compare the same approved device with filters cleared and review counts locally. Do not activate effects to count them or share private responses.

## Zone Manager, house photographs and Preview

|Location and implementation|Conditions, expected action and data|Execution evidence|Status and boundary|
|---|---|---|---|
|center.js logical rows, select checkbox, name, description, comma-separated inclusive ranges, count, bands and impact|L · Generate groups from wiring when absent. Reject duplicates, overlap, missing coverage and out-of-bounds entries. Show affected designs and fixed bulb assignments. Never remap schedules or physical wiring automatically.|map_validation_and_migration, center_browser, variable_wiring_noncontiguous_targets|Verified · inspect schedule dependencies of affected designs separately|
|Add, Split at prompted first bulb, Merge selected, up/down, Delete, Undo, Reset draft|L · Edit logical draft. Confirm merge, removal or reset. Reassign uncovered bulbs before save. Restore editable state after undo.|map_controls_portable, center_browser|Corrected · bounded undo history. No automatic split of photo geometry|
|Design for selection, Review and save map, Export map and Import map|L · Use saved ranges as Studio targets. Archive original geometry on map changes. Save project with motions and revision. Validate portable group file against bulb count. Import stages draft only.|map_controls_portable, legacy_detached_paths, center_browser|Corrected · map files do not carry the browser album|
|Physical wiring disclosure, generated Name and Bulbs inputs, ranges, total and Save zones|L · Maintain contiguous order and total, warn about per-run presets and affected schedules, confirm. Changed layout needs new host approval. Never write device wiring.|merge_and_wiring, custom_layout_and_legacy_editor_survive_reset|Verified for synthetic layouts only|
|Simulated wiring controls, Show zones, starting configuration and Initialize, expandable run cards, on/off, color, apply and restore|S · Use animated recorded effect or solid preserve/all off. Toggle zones, set static color or animated mask and restore individual override.|preview_shortcuts, simulator_dashboard, zone_ranges_color_and_restore, animated_masks|Verified at API level. Not every generated card clicked|
|photos.js Map house photos, Create a new view, new name suggestions, file chooser and photograph selector|L · Decode local raster, scale to JPEG, reject duplicate view names, switch views independently from zone selector. No upload.|photo_manager, photo_edit_recovery_keyboard|Corrected · real camera orientation and device memory untested|
|Edit selected view, View name, Rename view, replace/attach and Remove photo confirmations|L · One typed name, no second prompt. Retain numbered paths when replacing. Remove image but keep mapped paths. Empty view can be removed. Detached Original paths require the matching historical image.|photo_edit_recovery_keyboard, legacy_detached_paths|Corrected · changed framing requires manual alignment review|
|Zone to draw, pointer canvas, keyboard X and Y percentages, Add point, Undo path edit, Clear path|L · Select saved logical group. Tap in ascending physical order along straight or multi-turn paths. Interpolate by path distance. Confirm removal of entire intersecting paths. Undo within current view.|photo_manager, photo_edit_recovery_keyboard|Corrected · no perspective correction. Keyboard mapping tested, full screen-reader audit pending|
|Photograph display in Zones, Studio and Preview, zoom, scroll, numbers, coverage, playback, rate, brightness and LED strips link|L/S · Same indexed frame feeds strips and paths. Redraw after motion, show bulb numbers on demand. Photo changes never send light commands.|photo_manager, photo_edit_recovery_keyboard, independent_logical_motion, simulator_tools_and_daily_editor|Verified for synthetic frames and paths. Exact appearance of each animation on each photo unverified|
|Save views, unsaved notice, reset, previous views, private export/import|L · Explicit consent stores album and previous version in origin-specific IndexedDB. Validate digest, revision and structure. Do not rotate a damaged current version over a good backup. Import or previous review creates draft. Save separately.|photo_storage_failure, photo_manager, photo_edit_recovery_keyboard|Corrected · quota and corruption injected. Browser restart after process termination and real user profiles unverified|
|Preview and Studio strip, mode buttons, click generated row, Target, color, Apply, dark, master brightness|S · Display every physical LED in order. Highlight wiring run, paint one or all runs, dim frame, change Off/Manual/Timer. No Edge transport.|simulator_tools_and_daily_editor, zone_ranges_color_and_restore, exact_spacing_all_paths, manual_brightness_and_reset|Verified · synthetic 18 runs and 387 positions plus variable-layout tests|
|Test one simulated bulb, number, color, run label and Preview one bulb|S · Validate 1 through actual total. Isolate selected bulb, black out others temporarily, retain original snapshot.|bulb_and_december|Corrected · not a permanent individual pixel editor|
|Animation play/pause, Restart, rate and House view|S · Change browser frame ticks, not clock. Prefer reduced motion initially. Photo and strip share rate.|simulator_tools_and_daily_editor, photo_manager, speed_and_brightness_extremes|Verified for events and simulated frames, quantitative frame rate unmeasured|
|Simulator details, controller summary, clock value, Set time, minute/hour/day increments, Run/Pause clock and Reset simulator|S · Inspect simulated state. Shared bounded clock advances from host monotonic time. Confirm reset of volatile playback and timers. Persistent library unaffected.|simulator_tools_and_daily_editor, shared_monotonic_clock, clock_bounds_and_overnight, manual_brightness_and_reset|Verified · different tabs share playback|
|Original playback indicator, Restore original and Discard backup confirmation|S · Preserve first simulation snapshot through temporary previews, manual and timer operations. Validate identities before restoring. Discard releases restore point.|timer_restore_reused_slot_and_unchanged_occurrence, deleted_manual_snapshot_never_restores_recycled_effect, legacy_edit_and_catalog|Verified · separate from live recovery and disk backup|

## Scheduling, operations and security

|Location and implementation|Conditions, expected action and data|Execution evidence|Status and boundary|
|---|---|---|---|
|Schedules simulated daily timers, generated slot Edit, preset, start/end, repetition, enabled, Cancel, Review and Confirm|S · Two volatile rules. Today, daily, weekdays or weekends. Review original and proposed values. Require fresh identity and revision. Timer follows simulated time including overnight and latches an active occurrence.|simulator_tools_and_daily_editor, schedule_review_timer_and_clock, stale_schedule_after_reuse, scheduled_effect_latches_until_next_activation|Verified · no native timer edits|
|Test windows and Simulate weekly draft, first date, IANA zone, preset, times, weekday checks, Add, Remove, eight-day agenda and per-event Preview|L/S · trimlight_week.py walks UTC minutes between local midnights. Display initial state and changes with local date, abbreviation, offset and elapsed hours. Reject overlap and stale designs. Forecast never arms or persists.|offline_forecast_browser, weekly_projection_and_overlaps, bulb_and_december, dst_elapsed_hours|Corrected · Chicago Dec 15–22 2026 daily 18–22 yields 32 hours. Four local hours over DST yielded three or five elapsed|
|Weekly schedules, ownership, timezone, Add window, enabled, preset, weekday toggles, times, Remove and Save local plan|L/R · trimlight_automation.py stores revision-checked per-controller plan. Reject invalid days, conflicts, missing references and unsupported enabled designs. Confirmation saves locally while paused. Next event appears on Dashboard.|plan_arm_pause_browser, center_browser, conflicts_native_ownership_and_end, weekly_reference_and_next_event|Verified with synthetic controller. Actual account requires validation|
|Arm, pause, restart, drift and execution history|A/P · Dashboard ownership, enabled rule, saved revision, matched layout, no snapshot, zero enabled native daily rules and Off or Manual required. Confirm arming. Check every 30 seconds. Enter current window, change directly at adjacent boundary or turn off at exit. Do not replay missed windows. Pause on drift/failure and restart unarmed. Pause does not turn off lights.|plan_arm_pause_browser, schedule_restart_reconnect_and_app_override, pause_if_schedule_write_fails_and_no_automatic_replay, scheduler_never_retries_interrupted_transition|Hardware Validation Required · host must stay awake. No durable execution journal, no guarantee after power failure|
|Settings portable library and backup chooser, Export library, Download previous, Merge, Import, zones.json + presets.json Import house, Review previous, rollback and recovery|L · Validate bounded strict JSON, exact zone layout, aliases, IDs, colors and metadata. Merge compatible records only. Full replace creates identities. Keep old generation and reject broken references. Explicit recovery from validated previous record.|merge_and_wiring, legacy_edit_and_catalog, crud_revision_backup_export_restore, export_roundtrip_at_limit, reject_invalid_imports_without_partial_changes, center_browser|Verified · synthetic files only. No private configuration validation|
|LibraryStore, trimlight_storage.py and center_backup.py|L · Validate checksums, prevent stale competing writes, lock across processes, publish immutable records and manifest. Migrate old store only after validation. Cold backup, verify and restore library and plans to new directory.|transaction_fault_matrix, process_lock_first_save_and_update, legacy_migration_retires_stale_files, private_backup_restore_and_corruption, failed_native_move_aborts_only_first_edit|Verified for injected faults. Windows write-through differs from POSIX directory sync. Real power cut and upgrade on owner disk untested|
|ControlCenter.cmd and control_center.py options 1 and 2, blank default, prompts and shutdown|L/R · Preview on loopback 5002 or deliberately select desktop 5003. Separate simulator and Companion passwords. Offline flag blocks live startup. Stop with Ctrl+C after pausing. Standalone offline_app.py, companion_app.py retained.|launcher_defaults_to_isolated_preview, launcher_live_requires_explicit_choice_and_absent_flag, launcher_is_offline_only, default_launcher_rejects_proxy_and_mobile_routes|Hardware Validation Required · mocked startup, no listener or Windows double-click test|
|Option 4 Setup, keep/clear pins, Wi-Fi settings, password storage or rotation, SAVE and companion_config.py enrollment|L · Restrict fingerprints, addresses, allowed client list and proxy path to host. Private preferences, Windows Credential Manager or restricted local storage as documented. Hidden secrets never in browser.|private_preferences, private_synthetic_enrollment_and_rotation, discovery_pins_and_disconnect|Hardware Validation Required · no OS password vault or private approval access attempted|
|Option 3 Home Wi-Fi, mobile_app.py and trimlight_mobile.py|L/R · Confirm ENABLE, use trusted Caddy, private bind 8443, internal TLS, exact peer list, loopback upstream, gateway check, no proxy retries. No public access.|private_tls_configuration, launcher_reserves_loopback_and_isolates_proxy, no_forwarded_trust_or_unauthenticated_access|Hardware Validation Required · real TLS, firewall, certificate installation, phone shortcut and removal pending|
|Mobile login form, nonce, password, sign in, expiry and logout|L · Origin and nonce checks, throttling, host-only secure session, 30-minute expiry, per-session CSRF, recheck queued authority. Logout leaves automation and lights unchanged.|mobile_chromium, expiry_logout_origin_and_cross_client_csrf, concurrent_submission_and_uncertain_write, two_clients_restore_and_reject_same_state_replay|Verified with fake HTTPS requests. Samsung acceptance explicitly deferred|
|All views, CSS, feedback, busy, focus and confirmation dialogs|L · Responsive nav, collapsed secondary controls, pending feedback and errors. Confirmation before consequential edits and physical operations. Session and generation checks prevent stale commands.|mobile_chromium, photo_edit_recovery_keyboard, stale_activation_two_tabs, review_failure_disconnect|Hardware Validation Required · Chromium layout tests only. No iOS, real touch, full keyboard or assistive technology certification|
|Offline isolation, assets, authentication, origin and request boundaries|L/S · trimlight_safety.py treats any present offline flag conservatively. No live fallback. Restrict host, CSP, asset names, JSON types/keys/size, CSRF and concurrent writes. No real transport.|fail_closed, no_fallback, auth_host_origin_csrf_and_content_type, csp_and_assets, missing_resources_abort_startup, strict_shapes_and_atomic_writes, cached_dispatch_rechecks_after_enable|Verified for tested attacks, not a penetration test|
|Legacy scripts and routes|Standalone trimlight.py, trimlight-details.py and trimlight-cli.py include discovery/status, details, preset listing and activation, timer, schedule display, saved view, static/animated zones and recorded effect state. Original app.py routes below are separate from this product. Do not run for acceptance.|live_template_contract_without_running_app, entry_points_and_boundaries, simulator_errors_never_try_live_operations|Unsupported as Control Center actions. Source and isolation inspection only|
|Native rule programming, controller preset editing/deletion, unrestricted private effect retrieval, independent hardware animation layers, remote internet access and automatic cross-device photo sync|No control or authorized endpoint. Use supported local copies, local simulation and private manual backups.|unsupported_mixed_motion_and_segment_overflow, native_collection_roundtrip_and_unsupported, no_fallback|Unsupported|

## Defects and remaining risks

Severity reflects user impact in this product. No new critical or high-severity defect was reproduced. This does not rule out vulnerabilities.

|Severity|Finding and disposition|Regression or remaining check|
|---|---|---|
|Medium|A failed read left prior playback visible and the shared disconnect lacked its generation. Corrected with an unverified label, disabled writes, local pause and a session-checked local information request before confirmed disconnect.|review_failure_disconnect, two_clients_restore_and_reject_same_state_replay|
|Medium|Controls offered actions that would be rejected for stale library state, unsuitable mode, empty selection, native ownership or disabled windows. Corrected card, dimming, zone and arm eligibility and explanations. Server checks remain authoritative.|controller_controls, plan_arm_pause_browser, native_library_browser|
|Medium|Rotating a damaged photo store could replace its recovery point. Verify the prior checksum and revision before promotion. Corruption requires private recovery, never a silent reset.|photo_storage_failure, photo_edit_recovery_keyboard|
|Medium|Photo creation, replacement, view choice and zone selection were conflated. Split controls, label detached paths, consume the entered rename once, show unsaved warning until explicit save, add keyboard mapping and protect unavailable actions.|photo_manager, legacy_detached_paths, photo_edit_recovery_keyboard|
|Medium|Malformed range text could export the previous valid map. Full undo could still block targeting. Corrected export, undo, reset, selection and move eligibility.|map_controls_portable|
|Medium|Legacy Christmas saves could leave the main library stale. Refresh after save and protect unsaved drafts. Reusable motion saves now advance shortcut revisions too.|legacy_edit_and_catalog, stale_christmas, motion_reuse_filters|
|Low|Sorting was absent, map arrows lacked distinct names, selecting an effect destination could mark a draft edited, single-bulb testing was cumbersome. Added stable name orders, accessible move labels, draft exclusions and temporary isolation.|collection_counts_sort_reconnect, map_controls_portable, bulb_and_december. Exact screen-reader output unverified|
|Low|Forecast lacked a clear local abbreviation and total elapsed time. Corrected event formatting and calculated durations on the UTC timeline.|bulb_and_december, dst_elapsed_hours|
|Medium remaining|Host sleep, restart, network loss or simultaneous external control can leave unexpected playback. Restoring ownership without review would be unsafe.|Keep native ownership for unattended use. Review before further actions. No automated retries|
|Medium remaining|Browser data loss or a changed origin can make photos inaccessible. Portable library replacement can change identities. A drive or browser failure is outside transaction tests.|Keep separate protected archives, validate in a fresh location, retain original installation|
|Low remaining|Historic count has no definitive evidence. Animation timing, perspective, native rule times, hardware fidelity and mobile ergonomics cannot be inferred from software tests.|Owner checklist below. Do not alter the collection to reconcile counts|

## Consolidated owner acceptance

1. Stop the old host and preserve it. Follow [the upgrade guide](CONTROL_CENTER.md) for a verified private host archive and restore into a new empty location. From each trusted profile export views separately, retain original photos and verify a private import before replacing browser data. Never send keys, account responses, images or pins with a bug report.
2. Start Preview only. Check installation counts, designs and physical order against your records. In a test copy edit a variation, preview two independent motions, check a photo at the first and last mapped bulbs and restore the original simulation. Check local dates and the 32-hour December example. Do not arm.
3. Only when ready, start desktop control. Check approved identity, layout, firmware, enabled native rule count and source totals by read-only review. Clear library filters and compare again. Stop on any mismatch.
4. During a supervised window with no other operator, record original mode privately. Confirm one known design, then a second. Compare readback and actual appearance separately. If safe, check dimming, one approved static zone and one known native preset. Restore previous state and verify Native Timer and its rule count. On uncertainty stop, note the sanitized ACT code and review before any further action. Never disable a native rule for this test.
5. Leave automation paused. Verify disconnect and reconnect. Defer real mobile acceptance until scheduled. Then use private HTTPS on the approved phone, verify certificate, login, touch layout, read-only review, expiry and logout. Do not expose ports publicly. Raspberry Pi, iOS and supervised automation need separate sign-off before relying on them.

## Evidence scope

161 synthetic tests passed in the local instrumented run. The following appendices index 190 template elements, 78 application HTTP method/path combinations, separate legacy routes and 197 modes. Events were captured in a temporary test harness using a Chromium context initialization listener and Flask request_finished. No input values, authentication material or response bodies were used in the inventory. Shared selectors and generated aliases can aggregate evidence. The mobile form and hidden nonce are exercised by submission and authentication tests rather than direct clicks. A disclosure may have been opened to reach its contents without separately checking collapse. Template lines refer to this revision. For exact hosted OS results use the checks attached to PR #10.


## Control index

Read each row with its workflow above. Paths below are relative to trimlight-web. A source line identifies each instance, even where two links have the same destination. A Chromium trace recorded click, input or change by ID or shared key during synthetic unittest discovery. Names omit test_ and show up to three examples. A hit proves event dispatch, not every value, a successful result or pixel fidelity. Links with identical destinations share evidence. **No direct trace** means no uniquely attributable event, including controls without keys, file chooser or scripted values. These have only workflow evidence or source inspection. Do not count those individual interactions as independently accepted. Physical actions always require hardware validation. Native dialogs and generated controls are itemized by family above.

|Template line|Element and identifier or action|Event evidence|
|---|---|---|
| center.html:4 | a #home | center_browser, collection_counts_sort_reconnect, controller_controls |
| center.html:6 | a #home | center_browser, collection_counts_sort_reconnect, controller_controls |
| center.html:6 | a #zones | center_browser, controller_controls, legacy_detached_paths |
| center.html:6 | a #designs | center_browser, center_preview_without_transport, collection_counts_sort_reconnect |
| center.html:7 | a #studio | center_preview_without_transport, legacy_edit_and_catalog, mobile_chromium |
| center.html:7 | a #plans | bulb_and_december, mobile_chromium, navigation_refresh_and_cancel |
| center.html:7 | a #preview | bulb_and_december, mobile_chromium, navigation_refresh_and_cancel |
| center.html:7 | a #settings | center_browser, legacy_edit_and_catalog, merge_and_wiring |
| center.html:16 | a #zones | center_browser, controller_controls, legacy_detached_paths |
| center.html:18 | a #plans | bulb_and_december, mobile_chromium, navigation_refresh_and_cancel |
| center.html:21 | a #designs | center_browser, center_preview_without_transport, collection_counts_sort_reconnect |
| center.html:27 | input search cc-search | collection_counts_sort_reconnect, logical_studio_variation, mobile_chromium |
| center.html:28 | select cc-filter | center_preview_without_transport, motion_reuse_filters |
| center.html:29 | select cc-source | native_library_browser |
| center.html:30 | select cc-category-filter | motion_reuse_filters |
| center.html:31 | select cc-sort | collection_counts_sort_reconnect |
| center.html:32 | button cc-review | navigation_refresh_and_cancel |
| center.html:32 | button cc-new | center_browser, center_preview_without_transport, mobile_chromium |
| center.html:36 | summary Simulator shortcuts and Christmas editor | legacy_edit_and_catalog, preview_shortcuts |
| center.html:39 | button cc-to-map | preview_shortcuts |
| center.html:42 | button cc-add | center_browser |
| center.html:42 | button cc-merge | center_browser |
| center.html:43 | button cc-undo | center_browser, map_controls_portable |
| center.html:43 | button cc-revert | map_controls_portable |
| center.html:43 | button cc-save-map | center_browser, legacy_detached_paths, photo_manager |
| center.html:45 | button cc-use | map_controls_portable |
| center.html:45 | button cc-map-export | map_controls_portable |
| center.html:46 | input file cc-map-import | map_controls_portable |
| center.html:50 | summary Simulated wiring controls | preview_shortcuts |
| center.html:53 | a #designs | center_browser, center_preview_without_transport, collection_counts_sort_reconnect |
| center.html:54 | summary Animation catalog · 197 modes and preview controls | legacy_edit_and_catalog |
| center.html:63 | input date cc-date | bulb_and_december, offline_forecast_browser |
| center.html:64 | input cc-timezone | bulb_and_december |
| center.html:66 | button cc-add-window | bulb_and_december |
| center.html:67 | button cc-forecast | bulb_and_december, offline_forecast_browser |
| center.html:70 | summary Simulator only · test daily timers | navigation_refresh_and_cancel |
| center.html:72 | summary Test one simulated bulb | bulb_and_december |
| center.html:74 | input number cc-bulb | bulb_and_december |
| center.html:75 | input color cc-lamp | bulb_and_december |
| center.html:76 | button cc-isolate | bulb_and_december |
| center.html:77 | summary Simulator details | preview_shortcuts |
| center.html:80 | button cc-rollback | center_browser |
| center.html:86 | select cc-views | photo_manager |
| center.html:87 | input range cc-zoom | photo_edit_recovery_keyboard |
| center.html:88 | input checkbox cc-numbers | photo_manager |
| center.html:92 | input cc-new-name | photo_manager |
| center.html:94 | input file cc-image | center_browser, photo_edit_recovery_keyboard, photo_manager |
| center.html:98 | input cc-view-name | photo_edit_recovery_keyboard, photo_manager, photo_storage_failure |
| center.html:99 | button cc-rename-photo | photo_edit_recovery_keyboard, photo_manager, photo_storage_failure |
| center.html:100 | input file cc-replace-photo | legacy_detached_paths, photo_edit_recovery_keyboard |
| center.html:101 | select cc-path | photo_manager |
| center.html:102 | button cc-undo-path | photo_manager |
| center.html:102 | button cc-clear-path | photo_manager |
| center.html:104 | summary Place a point with the keyboard | photo_edit_recovery_keyboard |
| center.html:105 | input number cc-x | photo_edit_recovery_keyboard |
| center.html:106 | input number cc-y | photo_edit_recovery_keyboard |
| center.html:107 | button cc-add-point | photo_edit_recovery_keyboard |
| center.html:109 | button cc-save-photos | center_browser, legacy_detached_paths, photo_edit_recovery_keyboard |
| center.html:109 | button cc-reset-photos | photo_edit_recovery_keyboard, photo_storage_failure |
| center.html:110 | summary Private backup and photo removal | photo_edit_recovery_keyboard, photo_manager, photo_storage_failure |
| center.html:112 | button cc-export-photos | photo_manager |
| center.html:113 | input file cc-import-photos | photo_manager |
| center.html:114 | button cc-previous-photos | photo_edit_recovery_keyboard, photo_storage_failure |
| center.html:114 | button cc-delete-photo | photo_edit_recovery_keyboard |
| center.html:117 | canvas cc-canvas | center_browser, photo_manager |
| companion.html:5 | button edge-logout | mobile_chromium |
| companion.html:6 | button edge-discover | browser_live_session_with_fake_controller, center_browser, collection_counts_sort_reconnect |
| companion.html:7 | button edge-refresh | browser_live_session_with_fake_controller, mobile_chromium, native_library_browser |
| companion.html:8 | button edge-stop | browser_live_session_with_fake_controller, collection_counts_sort_reconnect, native_library_browser |
| companion.html:14 | select edge-device | navigation_refresh_and_cancel |
| companion.html:16 | button edge-connect | browser_live_session_with_fake_controller, center_browser, collection_counts_sort_reconnect |
| companion.html:19 | button edge-pause | plan_arm_pause_browser |
| companion.html:26 | button edge-resume | browser_live_session_with_fake_controller |
| companion.html:27 | button edge-forget | controller_controls |
| companion.html:32 | button edge-on | controller_controls |
| companion.html:32 | button edge-off | controller_controls, mobile_chromium |
| companion.html:33 | button edge-timer | browser_live_session_with_fake_controller, controller_controls |
| companion.html:34 | button edge-restore | browser_live_session_with_fake_controller, center_browser, controller_controls |
| companion.html:37 | input number edge-brightness | controller_controls |
| companion.html:38 | button edge-dim | controller_controls |
| companion.html:41 | select edge-preset | browser_live_session_with_fake_controller, mobile_chromium |
| companion.html:42 | button edge-send | browser_live_session_with_fake_controller, mobile_chromium |
| companion.html:44 | a #library | preview_shortcuts |
| companion.html:45 | summary Controller effects & animations | controller_controls, navigation_refresh_and_cancel |
| companion.html:46 | select edge-native | navigation_refresh_and_cancel |
| companion.html:47 | button edge-view | controller_controls |
| companion.html:48 | select edge-animation | controller_controls |
| companion.html:49 | input number edge-speed | controller_controls |
| companion.html:50 | input number edge-length | controller_controls |
| companion.html:51 | input checkbox edge-reverse | controller_controls |
| companion.html:52 | button edge-animate | controller_controls |
| companion.html:54 | summary Physical zones | browser_live_session_with_fake_controller |
| companion.html:56 | button edge-all | controller_controls |
| companion.html:56 | button edge-none | controller_controls |
| companion.html:57 | input color edge-color | controller_controls |
| companion.html:57 | button edge-fill | controller_controls |
| companion.html:59 | button edge-apply | browser_live_session_with_fake_controller, controller_controls, mobile_chromium |
| companion.html:59 | button edge-dark | controller_controls |
| companion.html:62 | summary Weekly schedules | browser_live_session_with_fake_controller |
| companion.html:65 | select edge-owner | plan_arm_pause_browser |
| companion.html:66 | input edge-tz | plan_arm_pause_browser |
| companion.html:68 | button edge-add | browser_live_session_with_fake_controller, plan_arm_pause_browser |
| companion.html:68 | button edge-save | browser_live_session_with_fake_controller, center_browser, native_library_browser |
| companion.html:69 | button edge-arm | plan_arm_pause_browser |
| dashboard.html:33 | button Everyday | preview_shortcuts, simulator_dashboard, stale_activation_two_tabs |
| dashboard.html:34 | button Nebraska | preview_shortcuts |
| dashboard.html:35 | button Christmas | preview_shortcuts |
| dashboard.html:36 | button Halloween | preview_shortcuts |
| dashboard.html:37 | button CandyCane | preview_shortcuts |
| dashboard.html:38 | button ChristmasMagic | preview_shortcuts |
| dashboard.html:42 | button edit-christmas-animation | legacy_edit_and_catalog, preview_shortcuts |
| dashboard.html:56 | select christmas-animation-mode | legacy_edit_and_catalog |
| dashboard.html:66 | input range christmas-animation-speed | legacy_edit_and_catalog |
| dashboard.html:77 | input range christmas-animation-brightness | legacy_edit_and_catalog |
| dashboard.html:85 | button saveChristmasAnimation | legacy_edit_and_catalog |
| dashboard.html:89 | button closeChristmasAnimationEditor | preview_shortcuts |
| dashboard.html:99 | button toggle-all-presets | stale_activation_two_tabs |
| dashboard.html:110 | button returnToTimer | preview_shortcuts |
| dashboard.html:127 | select animation-category | simulator_dashboard |
| dashboard.html:138 | select animation-family | legacy_edit_and_catalog |
| dashboard.html:157 | select animation-effect | simulator_dashboard |
| dashboard.html:163 | select animation-color-preset | simulator_dashboard |
| dashboard.html:169 | input range animation-speed | legacy_edit_and_catalog |
| dashboard.html:177 | input range animation-brightness | legacy_edit_and_catalog |
| dashboard.html:191 | button button animation-preview-button | legacy_edit_and_catalog, simulator_dashboard |
| dashboard.html:198 | button button animation-restore-button | legacy_edit_and_catalog |
| dashboard.html:205 | button button animation-timer-button | legacy_edit_and_catalog |
| dashboard.html:225 | button toggle-zones | preview_shortcuts, simulator_dashboard |
| dashboard.html:235 | select zone-start-mode | preview_shortcuts |
| dashboard.html:256 | button initialize-zones | preview_shortcuts, simulator_dashboard |
| dashboard.html:281 | select edit-effect | simulator_tools_and_daily_editor |
| dashboard.html:284 | input time edit-start | simulator_tools_and_daily_editor |
| dashboard.html:287 | input time edit-end | simulator_tools_and_daily_editor |
| dashboard.html:290 | select edit-repeat | simulator_tools_and_daily_editor |
| dashboard.html:298 | input checkbox edit-enabled | simulator_dashboard, simulator_tools_and_daily_editor |
| dashboard.html:302 | button reviewScheduleChanges | simulator_dashboard, simulator_tools_and_daily_editor |
| dashboard.html:307 | button closeScheduleEditor | navigation_refresh_and_cancel |
| dashboard.html:319 | button button schedule-confirm-button | simulator_dashboard, simulator_tools_and_daily_editor |
| mobile-login.html:20 | form /mobile/login | No direct trace |
| mobile-login.html:21 | input hidden nonce | No direct trace |
| mobile-login.html:22 | input password password | mobile_chromium |
| mobile-login.html:23 | button submit Sign in | mobile_chromium |
| simulator.html:1 | a #sim-map | navigation_refresh_and_cancel |
| simulator.html:1 | a #library | preview_shortcuts |
| simulator.html:8 | button 0 | preview_shortcuts |
| simulator.html:8 | button 1 | simulator_dashboard |
| simulator.html:9 | button 2 | preview_shortcuts |
| simulator.html:10 | input range sim-level | simulator_tools_and_daily_editor |
| simulator.html:12 | button sim-play | simulator_tools_and_daily_editor |
| simulator.html:16 | button sim-restore | bulb_and_december, simulator_dashboard |
| simulator.html:17 | button sim-discard | legacy_edit_and_catalog |
| simulator.html:21 | select sim-target | simulator_tools_and_daily_editor |
| simulator.html:22 | input color sim-color | simulator_tools_and_daily_editor |
| simulator.html:23 | button sim-apply | simulator_dashboard, simulator_tools_and_daily_editor |
| simulator.html:24 | button sim-dark | simulator_tools_and_daily_editor |
| simulator.html:27 | input datetime-local sim-time | simulator_tools_and_daily_editor |
| simulator.html:28 | button sim-set | simulator_tools_and_daily_editor |
| simulator.html:29 | button 1 | simulator_dashboard |
| simulator.html:29 | button 60 | simulator_tools_and_daily_editor |
| simulator.html:30 | button 1440 | preview_shortcuts |
| simulator.html:31 | button sim-run | simulator_dashboard |
| simulator.html:32 | button sim-reset | simulator_tools_and_daily_editor |
| simulator.html:40 | button button lib-recover | simulator_dashboard |
| simulator.html:43 | select lib-list | center_preview_without_transport, simulator_dashboard, stale_activation_two_tabs |
| simulator.html:44 | button lib-play | simulator_dashboard, stale_activation_two_tabs |
| simulator.html:45 | button lib-new | browser_live_session_with_fake_controller, simulator_dashboard |
| simulator.html:46 | button lib-copy | simulator_dashboard |
| simulator.html:47 | button lib-delete | simulator_dashboard |
| simulator.html:48 | button lib-reload | navigation_refresh_and_cancel |
| simulator.html:51 | input lib-name | browser_live_session_with_fake_controller, center_browser, center_preview_without_transport |
| simulator.html:52 | input lib-description | simulator_dashboard, zone_identifier_edits |
| simulator.html:53 | select lib-type | center_preview_without_transport, preview_shortcuts |
| simulator.html:56 | select lib-builtin | center_preview_without_transport |
| simulator.html:57 | input number lib-length | preview_shortcuts |
| simulator.html:58 | input checkbox lib-reverse | center_preview_without_transport, preview_shortcuts |
| simulator.html:64 | summary Zone colors and independent effects | simulator_dashboard |
| simulator.html:68 | select lib-section | logical_studio_variation |
| simulator.html:68 | button lib-add-section | logical_studio_variation |
| simulator.html:74 | button lib-preview | browser_live_session_with_fake_controller, center_browser, center_preview_without_transport |
| simulator.html:75 | button lib-save | browser_live_session_with_fake_controller, center_browser, center_preview_without_transport |
| simulator.html:79 | summary Wiring names and boundaries | merge_and_wiring |
| simulator.html:82 | button lib-layout | merge_and_wiring |
| simulator.html:85 | summary Import, export and backups | simulator_dashboard, zone_identifier_edits |
| simulator.html:88 | input file lib-zones | simulator_dashboard, zone_identifier_edits |
| simulator.html:89 | input file lib-presets | simulator_dashboard, zone_identifier_edits |
| simulator.html:90 | button lib-import-house | simulator_dashboard, zone_identifier_edits |
| simulator.html:93 | input file lib-file | merge_and_wiring, simulator_dashboard |
| simulator.html:94 | button lib-import | simulator_dashboard |
| simulator.html:95 | button lib-export | simulator_dashboard |
| simulator.html:96 | button lib-backup | legacy_edit_and_catalog |

## Request inventory

Each authenticated path uses the workflow, storage and safety contract above. The Flask test-client trace records response codes only, with one example test per code. 2xx means the handler returned successfully, not that every side effect was checked. No trace denotes inspection only. No external calls. Mobile authorization handles login and logout before route dispatch. Static assets are restricted to the packaged set. Edge fields below omit common session, confirmation, generation and revision fields (trimlight_companion.py Companion). Simulator schemas are in trimlight_offline.py parse_command, query and command.

|Method and path|Operation-specific fields or resource|HTTP evidence|
|---|---|---|
| GET / | authorized shell or mobile sign-in | 200 activation_diagnostics_and_native_timer_preservation, 401 auth_host_origin_csrf_and_content_type, 403 default_launcher_rejects_proxy_and_mobile_routes, 503 fail_closed |
| POST /mobile/login | nonce, password | 303 concurrent_submission_and_uncertain_write, 401 no_forwarded_trust_or_unauthenticated_access, 403 no_forwarded_trust_or_unauthenticated_access, 429 no_forwarded_trust_or_unauthenticated_access |
| POST /mobile/logout | mobile session | 204 expiry_logout_origin_and_cross_client_csrf |
| GET /offline/assets/center.css | packaged resource | 200 bulb_and_december |
| GET /offline/assets/center.js | packaged resource | 200 bulb_and_december |
| GET /offline/assets/companion.css | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/assets/companion.js | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/assets/dashboard.css | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/assets/dashboard.js | packaged resource | 200 browser_live_session_with_fake_controller, 401 auth_host_origin_csrf_and_content_type |
| GET /offline/assets/library.css | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/assets/library.js | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/assets/photos.js | packaged resource | 200 bulb_and_december |
| GET /offline/assets/simulator.css | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/assets/simulator.js | packaged resource | 200 browser_live_session_with_fake_controller |
| GET /offline/api/health | read health | 200 fail_closed |
| GET /offline/api/controller | read controller | 200 browser_live_session_with_fake_controller |
| GET /offline/api/zones | read zones | 200 browser_live_session_with_fake_controller |
| GET /offline/api/zone/state | read zone/state | 200 animated_masks |
| GET /offline/api/schedules | read schedules | 200 browser_live_session_with_fake_controller |
| GET /offline/api/animations | read animations | 200 browser_live_session_with_fake_controller |
| GET /offline/api/animation-presets | read animation-presets | 200 browser_live_session_with_fake_controller |
| GET /offline/api/animation-preview/preset | read animation-preview/preset | 200 import_exact_legacy_definitions_and_wiring |
| GET /offline/api/animation-preview/status | read animation-preview/status | 200 browser_live_session_with_fake_controller |
| GET /offline/api/preset/christmas | read preset/christmas | 200 custom_layout_and_legacy_editor_survive_reset |
| GET /offline/api/library | read library | 200 browser_live_session_with_fake_controller, 401 authentication_still_required |
| GET /offline/api/library/backup | read library/backup | 200 center_browser |
| GET /offline/api/frame | read frame | 200 animated_masks, 401 auth_host_origin_csrf_and_content_type, 503 fail_closed |
| POST /offline/api/action | preset by name / saved_effect by ID with revision and identity / timer | 200 deleted_manual_snapshot_never_restores_recycled_effect, 400 invalid_commands_preserve_state |
| POST /offline/api/animation-preview/discard | — | 200 legacy_edit_and_catalog |
| POST /offline/api/animation-preview/restore | — | 200 bulb_and_december, 400 every_catalog_entry_and_nested_preview |
| POST /offline/api/animation-preview/start | named revision or effect fields | 200 every_catalog_entry_and_nested_preview, 400 invalid_commands_preserve_state |
| POST /offline/api/brightness | value | 200 manual_brightness_and_reset, 400 invalid_commands_preserve_state |
| POST /offline/api/clock | running or advance or value | 200 clock_bounds_and_overnight, 400 clock_bounds_and_overnight |
| POST /offline/api/library/create | revision, name, preset | 200 all_presets_crud_readback_manual_restore, 400 crud_revision_backup_export_restore, 403 authentication_still_required, 409 missing_legacy_primary_requires_recovery, 503 transaction_fault_matrix |
| POST /offline/api/library/delete | revision, name, confirm | 200 all_presets_crud_readback_manual_restore, 400 competing_edits_rename_delete_and_recovery, 409 competing_edits_rename_delete_and_recovery, 503 failed_publication_preserves_both_versions |
| POST /offline/api/library/duplicate | revision, source, name | 200 all_presets_crud_readback_manual_restore |
| POST /offline/api/library/edit | revision, source, name, preset | 200 all_presets_crud_readback_manual_restore, 400 competing_edits_rename_delete_and_recovery |
| POST /offline/api/library/house | revision, zones, presets | 200 exact_spacing_all_paths, 400 reject_invalid_imports_without_partial_changes |
| POST /offline/api/library/import | revision, document | 200 crud_revision_backup_export_restore, 400 export_roundtrip_at_limit |
| POST /offline/api/library/merge | revision, document | 200 merge_and_wiring |
| POST /offline/api/library/preview | revision, preset | 200 browser_live_session_with_fake_controller |
| POST /offline/api/library/project | revision, groups, motions | 200 center_browser |
| POST /offline/api/library/recover | revision | 200 competing_edits_rename_delete_and_recovery, 400 missing_legacy_primary_requires_recovery |
| POST /offline/api/library/rollback | revision | 200 center_browser |
| POST /offline/api/library/zones | revision, zones | 200 custom_layout_and_legacy_editor_survive_reset, 400 custom_layout_and_legacy_editor_survive_reset |
| POST /offline/api/map/validate | version, bulbs, groups | 200 map_controls_portable |
| POST /offline/api/paint | zone, color | 200 concurrent_writes_are_serialized, 400 invalid_commands_preserve_state |
| POST /offline/api/power | mode | 200 clock_bounds_and_overnight, 400 invalid_commands_preserve_state, 409 missing_legacy_primary_requires_recovery |
| POST /offline/api/preset/christmas | revision, mode, brightness, speed | 200 custom_layout_and_legacy_editor_survive_reset, 400 stale_christmas |
| POST /offline/api/reset | optional discardBackup | 200 crud_revision_backup_export_restore, 400 auth_host_origin_csrf_and_content_type, 401 auth_host_origin_csrf_and_content_type, 403 auth_host_origin_csrf_and_content_type, 409 restore_after_manual_transitions_and_discard, 413 auth_host_origin_csrf_and_content_type, 415 auth_host_origin_csrf_and_content_type, 503 fail_closed |
| POST /offline/api/schedules/save | revision, identity, original, proposed | 200 clock_bounds_and_overnight, 400 competing_edits_rename_delete_and_recovery, 409 competing_edits_rename_delete_and_recovery |
| POST /offline/api/solid | color | 200 auth_host_origin_csrf_and_content_type, 400 invalid_commands_preserve_state |
| POST /offline/api/week/forecast | revision, plan, date | 200 bulb_and_december |
| POST /offline/api/zone/animated/color | zone, color | 200 animated_masks |
| POST /offline/api/zone/animated/off | zone and optional black | 200 animated_masks |
| POST /offline/api/zone/animated/on | zone | 200 animated_masks |
| POST /offline/api/zone/animated/restore | zone | 200 animated_masks |
| POST /offline/api/zone/animated/start | optional mode | 200 animated_masks, 400 strict_shapes_and_atomic_writes |
| POST /offline/api/zone/on | zone | 200 zone_ranges_color_and_restore, 400 invalid_commands_preserve_state |
| POST /offline/api/zone/set | zone, color | 200 zone_ranges_color_and_restore |
| POST /offline/api/zone/start | mode | 200 preview_shortcuts |
| POST /edge/api/arm | — | 200 conflicts_native_ownership_and_end, 409 conflicts_native_ownership_and_end |
| POST /edge/api/brightness | brightness | 200 all_presets_crud_readback_manual_restore, 409 ambiguous_preview_recovery_does_not_resend |
| POST /edge/api/builtin | mode, speed, brightness, pixelLen, reverse | 200 all_presets_crud_readback_manual_restore |
| POST /edge/api/connect | key | 200 activation_diagnostics_and_native_timer_preservation, 409 discovery_pins_and_disconnect |
| POST /edge/api/disconnect | — | 200 browser_live_session_with_fake_controller, 409 two_clients_restore_and_reject_same_state_replay |
| POST /edge/api/discover | — | 200 browser_live_session_with_fake_controller, 400 no_startup_access_session_and_security, 401 no_startup_access_session_and_security, 403 no_startup_access_session_and_security, 409 recovery_blocks_edge_and_rejects_stale_plans |
| POST /edge/api/forget | — | 200 activation_diagnostics_and_native_timer_preservation |
| POST /edge/api/info | — | 200 activation_diagnostics_and_native_timer_preservation, 401 expiry_logout_origin_and_cross_client_csrf, 403 expiry_logout_origin_and_cross_client_csrf |
| POST /edge/api/mode | mode | 200 ambiguous_preview_recovery_does_not_resend, 400 stale_selection_invalid_json_external_change_and_uncertain_write, 409 concurrent_submission_and_uncertain_write |
| POST /edge/api/native | id | 200 all_presets_crud_readback_manual_restore, 409 final_readback_rejects_native_drift |
| POST /edge/api/pause | — | 200 conflicts_native_ownership_and_end |
| POST /edge/api/preset | identity | 200 all_presets_crud_readback_manual_restore, 409 activation_diagnostics_and_native_timer_preservation |
| POST /edge/api/restore | — | 200 all_presets_crud_readback_manual_restore, 409 exhausted_mode_reads_then_confirmed_recovery |
| POST /edge/api/resume | — | 200 ambiguous_preview_recovery_does_not_resend, 409 recovery_checks_reviewed_state_and_native_settings |
| POST /edge/api/save | plan | 200 browser_live_session_with_fake_controller, 409 conflicts_native_ownership_and_end |
| POST /edge/api/status | — | 200 activation_diagnostics_and_native_timer_preservation, 409 discovery_pins_and_disconnect, 503 no_startup_access_session_and_security |
| POST /edge/api/zones | changes | 200 browser_live_session_with_fake_controller |

### Standalone legacy dashboard

Unsupported as a Control Center command route. These separate app.py routes serve the old dashboard or its controller operations and original files. Same operation names above describe the associated tools, but their /api version may directly operate hardware. No execution, credential loading or migration of its private runtime state. Only template compatibility and safety guards were tested.

|app.py line|Route|Methods|
|---|---|---|
| 34 | / | GET |
| 39 | /api/controller | GET |
| 121 | /api/preset/christmas | GET, POST |
| 201 | /api/animation-presets | GET |
| 227 | /api/animations | GET |
| 256 | /api/action | POST |
| 340 | /api/zone/start | POST |
| 387 | /api/zone/on | POST |
| 420 | /api/zone/set | POST |
| 544 | /api/zone/animated/start | POST |
| 564 | /api/zone/animated/off | POST |
| 583 | /api/zone/animated/on | POST |
| 602 | /api/zone/animated/color | POST |
| 629 | /api/zone/animated/restore | POST |
| 648 | /api/zone/state | GET |
| 738 | /api/zones | GET |
| 762 | /api/schedules | GET |
| 826 | /api/schedules/save | POST |
| 1010 | /api/health | GET |
| 1109 | /api/animation-preview/status | GET |
| 1325 | /api/animation-preview/start | POST |
| 1411 | /api/animation-preview/restore | POST |
| 1621 | /api/animation-preview/preset | GET |

## Catalog ledger

Source trimlight-web/data/animations.json. Each pair is an independent mode ID and display name within its family. Animation catalog and Studio read these through GET animations. every_catalog_entry_and_nested_preview submits every mode to animation-preview/start, checks a non-dark frame at tick 1, then restores the original. Verified for simulated acceptance and output only. This does not test every mode via each dropdown, compare distinct waveforms, prove reverse direction or verify device appearance. Hardware Validation Required for all physical reproduction. These are not saved effects.

|Custom (category 1)|Built-in (category 0)|
|---|---|
| 0 · Static | 0 · Rainbow Gradual Chase |
| 1 · Chase Forward | 1 · Rainbow Comet |
| 2 · Chase Backward | 2 · Rainbow Segment |
| 3 · Chase Middle to Out | 3 · Rainbow Wave |
| 4 · Chase Out to Middle | 4 · Rainbow Meteor |
| 5 · Stars | 5 · Rainbow Gradual |
| 6 · Breath | 6 · Rainbow Jump |
| 7 · Comet Forward | 7 · Rainbow Stars |
| 8 · Comet Backward | 8 · Rainbow Fade In Out |
| 9 · Comet Middle to Out | 9 · Rainbow Spin |
| 10 · Comet Out to Middle | 10 · Red Stacking |
| 11 · Wave Forward | 11 · Green Stacking |
| 12 · Wave Backward | 12 · Blue Stacking |
| 13 · Wave Middle to Out | 13 · Yellow Stacking |
| 14 · Wave Out to Middle | 14 · Cyan Stacking |
| 15 · Strobe | 15 · Purple Stacking |
| 16 · Solid Fade | 16 · White Stacking |
| — | 17 · Full Color Stack |
| — | 18 · Red to Green Stack |
| — | 19 · Green to Blue Stack |
| — | 20 · Blue to Yellow Stack |
| — | 21 · Yellow to Cyan Stack |
| — | 22 · Cyan to Purple Stack |
| — | 23 · Purple to White Stack |
| — | 24 · Red Comet |
| — | 25 · Green Comet |
| — | 26 · Blue Comet |
| — | 27 · Yellow Comet |
| — | 28 · Cyan Comet |
| — | 29 · Purple Comet |
| — | 30 · White Comet |
| — | 31 · Red Meteor |
| — | 32 · Green Meteor |
| — | 33 · Blue Meteor |
| — | 34 · Yellow Meteor |
| — | 35 · Cyan Meteor |
| — | 36 · Purple Meteor |
| — | 37 · White Meteor |
| — | 38 · Red Wave |
| — | 39 · Green Wave |
| — | 40 · Blue Wave |
| — | 41 · Yellow Wave |
| — | 42 · Cyan Wave |
| — | 43 · Purple Wave |
| — | 44 · White Wave |
| — | 45 · Red Green Wave |
| — | 46 · Red Blue Wave |
| — | 47 · Red Yellow Wave |
| — | 48 · Red Cyan Wave |
| — | 49 · Red Purple Wave |
| — | 50 · Red White Wave |
| — | 51 · Green Blue Wave |
| — | 52 · Green Yellow Wave |
| — | 53 · Green Cyan Wave |
| — | 54 · Green Purple Wave |
| — | 55 · Green White Wave |
| — | 56 · Blue Yellow Wave |
| — | 57 · Blue Cyan Wave |
| — | 58 · Blue Purple Wave |
| — | 59 · Blue White Wave |
| — | 60 · Yellow Cyan Wave |
| — | 61 · Yellow Purple Wave |
| — | 62 · Yellow White Wave |
| — | 63 · Cyan Purple Wave |
| — | 64 · Cyan White Wave |
| — | 65 · Purple White Wave |
| — | 66 · Red Dot Pulse |
| — | 67 · Green Dot Pulse |
| — | 68 · Blue Dot Pulse |
| — | 69 · Yellow Dot Pulse |
| — | 70 · Cyan Dot Pulse |
| — | 71 · Purple Dot Pulse |
| — | 72 · White Dot Pulse |
| — | 73 · Red Green Blank Pulse |
| — | 74 · Green Blue Blank Pulse |
| — | 75 · Blue Yellow Blank Pulse |
| — | 76 · Yellow Cyan Blank Pulse |
| — | 77 · Cyan Purple Blank Pulse |
| — | 78 · Purple White Blank Pulse |
| — | 79 · Red with Purple Pulse |
| — | 80 · Green with Cyan Pulse |
| — | 81 · Blue with Yellow Pulse |
| — | 82 · Yellow with Blue Pulse |
| — | 83 · Cyan with Green Pulse |
| — | 84 · Purple with Purple Pulse |
| — | 85 · Red Comet Spin |
| — | 86 · Green Comet Spin |
| — | 87 · Blue Comet Spin |
| — | 88 · Yellow Comet Spin |
| — | 89 · Cyan Comet Spin |
| — | 90 · Purple Comet Spin |
| — | 91 · White Comet Spin |
| — | 92 · Red Dot Spin |
| — | 93 · Green Dot Spin |
| — | 94 · Blue Dot Spin |
| — | 95 · Yellow Dot Spin |
| — | 96 · Cyan Dot Spin |
| — | 97 · Purple Dot Spin |
| — | 98 · White Dot Spin |
| — | 99 · Red Segment Spin |
| — | 100 · Green Segment Spin |
| — | 101 · Blue Segment Spin |
| — | 102 · Yellow Segment Spin |
| — | 103 · Cyan Segment Spin |
| — | 104 · Purple Segment Spin |
| — | 105 · White Segment Spin |
| — | 106 · Red Green Gradual Snake |
| — | 107 · Red Blue Gradual Snake |
| — | 108 · Red Yellow Gradual Snake |
| — | 109 · Red Cyan Gradual Snake |
| — | 110 · Red Purple Gradual Snake |
| — | 111 · Red White Gradual Snake |
| — | 112 · Green Blue Gradual Snake |
| — | 113 · Green Yellow Gradual Snake |
| — | 114 · Green Cyan Gradual Snake |
| — | 115 · Green Purple Gradual Snake |
| — | 116 · Green White Gradual Snake |
| — | 117 · Blue Yellow Gradual Snake |
| — | 118 · Blue Cyan Gradual Snake |
| — | 119 · Blue Purple Gradual Snake |
| — | 120 · Blue White Gradual Snake |
| — | 121 · Yellow Cyan Gradual Snake |
| — | 122 · Yellow Purple Gradual Snake |
| — | 123 · Yellow White Gradual Snake |
| — | 124 · Cyan Purple Gradual Snake |
| — | 125 · Cyan White Gradual Snake |
| — | 126 · Purple White Gradual Snake |
| — | 127 · Red White Blank Snake |
| — | 128 · Green White Blank Snake |
| — | 129 · Blue White Blank Snake |
| — | 130 · Yellow White Blank Snake |
| — | 131 · Cyan White Blank Snake |
| — | 132 · Purple White Blank Snake |
| — | 133 · Green Yellow White Snake |
| — | 134 · Red Green White Snake |
| — | 135 · Red Yellow Snake |
| — | 136 · Red White Snake |
| — | 137 · Green White Snake |
| — | 138 · Red Stars |
| — | 139 · Green Stars |
| — | 140 · Blue Stars |
| — | 141 · Yellow Stars |
| — | 142 · Cyan Stars |
| — | 143 · Purple Stars |
| — | 144 · White Stars |
| — | 145 · Red Background Stars |
| — | 146 · Green Background Stars |
| — | 147 · Blue Background Stars |
| — | 148 · Yellow Background Stars |
| — | 149 · Cyan Background Stars |
| — | 150 · Purple Background Stars |
| — | 151 · Red White Background Stars |
| — | 152 · Green White Background Stars |
| — | 153 · Blue White Background Stars |
| — | 154 · Yellow White Background Stars |
| — | 155 · Cyan White Background Stars |
| — | 156 · Purple White Background Stars |
| — | 157 · White White Background Stars |
| — | 158 · Red Breath |
| — | 159 · Green Breath |
| — | 160 · Blue Breath |
| — | 161 · Yellow Breath |
| — | 162 · Cyan Breath |
| — | 163 · Purple Breath |
| — | 164 · White Breath |
| — | 165 · Red Yellow Fire |
| — | 166 · Red Purple Fire |
| — | 167 · Green Yellow Fire |
| — | 168 · Green Cyan Fire |
| — | 169 · Blue Purple Fire |
| — | 170 · Blue Cyan Fire |
| — | 171 · Red Strobe |
| — | 172 · Green Strobe |
| — | 173 · Blue Strobe |
| — | 174 · Yellow Strobe |
| — | 175 · Cyan Strobe |
| — | 176 · Purple Strobe |
| — | 177 · White Strobe |
| — | 178 · Red Blue White Strobe |
| — | 179 · Full Color Strobe |
