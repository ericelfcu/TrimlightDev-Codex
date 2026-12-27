# V2 practice acceptance register

Baseline `7e69721`. Synthetic data only. Implemented means available in the practice build. Suite links identify related evidence and review scope, not individual hardware or owner sign-off. See V2.md for upgrade and rollback. The PR checks and browser artifacts are the run-specific results.

| ID | Acceptance requirement | Practice disposition | Related suite |
|---|---|---|---|
| V2-001 | Provide household import during initial browser setup. | Admin V1 archive, empty household only | [test_v2_archives](test_v2_archives.py) |
| V2-002 | Support independent zone animation in simulation while preserving legacy definitions. Do not falsely claim physical support. | Practice tracks only. Legacy definitions retained, limited editing | [test_v2_studio](test_v2_studio.py) |
| V2-003 | Replace generic error messages with specific, actionable explanations. | Partial · field errors improved, unknown inputs still use a safe fallback | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-004 | Add miniature lighting previews to preset cards. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-005 | Display animation type and zone coverage. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-006 | Provide appropriate Edit, Duplicate and Delete actions. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-007 | Improve visual lighting status on Home. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-008 | Display upcoming scheduled actions in readable language. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-009 | Clear obsolete errors following successful actions. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-010 | CandyCane fidelity is verified. Preserve the actual saved two-red/two-white definition rather than trusting its inconsistent description. | Synthetic two red, two white fixture | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-011 | Label physical zones clearly in previews. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-012 | Use a dedicated preview modal or equivalent rather than accumulating previews. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-013 | Provide interactive preview brightness and speed controls. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-014 | Implement actual animated playback in simulated previews. | Illustrative, flashing disabled | [test_v2_studio](test_v2_studio.py) |
| V2-015 | Integrate house photograph mapping and lighting previews. | Host JPEG, mapped paths | [test_v2_settings](test_v2_settings.py) |
| V2-016 | Clearly distinguish simulation from verified physical controller capability. | No firmware verification | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-017 | Add preset categories and filtering. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-018 | Improve empty Favorites presentation. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-019 | Redesign Create as a guided, consumer-friendly experience. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-020 | Use appropriate brightness and speed sliders. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-021 | Provide common color swatches and custom color selection. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-022 | Hide individual zone selection when Whole House is selected. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-023 | Support named lighting groups within a preset. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-024 | Display assigned and unassigned zones and bulb counts. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-025 | Prevent overlapping assignments or explain conflicts clearly. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-026 | Validate inputs immediately with specific explanations. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-027 | Explicitly support personal and shared presets. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-028 | Place technical parameters under Advanced settings. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-029 | Provide live previews while editing. | Debounced simulator only | [test_v2_studio](test_v2_studio.py) |
| V2-030 | Allow lighting groups to expand and collapse. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-031 | Provide Select All, Clear All and Remaining Areas shortcuts. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-032 | Visually distinguish assigned and available areas. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-033 | Display lit and unlit bulb counts. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-034 | Provide configurable named area shortcuts such as Front, Back and Peaks. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-035 | Use readable AM/PM time presentation. | Summaries in AM/PM. Native input format may vary | [test_v2_schedule](test_v2_schedule.py) |
| V2-036 | Provide a weekly visual calendar. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-037 | Distinguish individual schedule enablement from global automation status. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-038 | Describe the next scheduled action in plain language. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-039 | Implement and clearly communicate manual override policy. | Manual through next effective boundary | [test_v2_schedule](test_v2_schedule.py) |
| V2-040 | Make schedule conflict priority understandable. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-041 | Display native controller scheduling separately from application scheduling. | Review required, no native changes | [test_v2_schedule](test_v2_schedule.py) |
| V2-042 | Display Central Time or the appropriate household time zone alongside technical identifiers. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-043 | Implement browser-based administrative pause/resume controls. This is a release blocker. | Administrator only, practice only | [test_v2_schedule](test_v2_schedule.py) |
| V2-044 | Allow schedule names independent of preset names. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-045 | Show preset thumbnails in schedule selection. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-046 | Provide Every Day, Weekdays and Weekends shortcuts. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-047 | Simplify year-round and seasonal scheduling. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-048 | Explain normal, seasonal and special-event precedence. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-049 | Provide readable schedule summaries. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-050 | Detect and explain conflicts before saving. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-051 | Support optional sunrise/sunset scheduling and offsets with explicit location configuration. | Approximate solar times, configured site required | [test_v2_schedule](test_v2_schedule.py) |
| V2-052 | Provide Cancel in the schedule editor. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-053 | Verify overnight windows and cross-year seasonal ranges. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-054 | Organize administrative Settings into logical sections. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-055 | Persist private household photographs locally on the application host. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-056 | Support multiple house photographs for different sides. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-057 | Provide guided photograph-to-zone mapping. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-058 | Support safe zone splitting, merging and bulb-count corrections with impact review. | Contiguous boundaries only. Reject unsafe lighting changes | [test_v2_settings](test_v2_settings.py) |
| V2-059 | Provide existing household member management. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-060 | Support password changes, administrative resets and account disabling. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-061 | Enforce all permissions server-side. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-062 | Provide controller connection and capability information. | Mock only | [test_v2_settings](test_v2_settings.py) |
| V2-063 | Provide automation ownership and safety information. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-064 | Provide browser-based backup, verification and recovery. | New isolated recovery copy | [test_v2_archives](test_v2_archives.py) |
| V2-065 | Provide readable, searchable activity history. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-066 | Investigate and correct the malformed or excessively spaced Recent activity display. | Compact layout. Original display cause unconfirmed | [test_v2_settings](test_v2_settings.py) |
| V2-067 | Provide version information and safe update management. | Partial · manual side-by-side upgrade, no automatic updater | [test_v2_settings](test_v2_settings.py) |
| V2-068 | Share administrator-defined house mappings across household accounts. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-069 | Provide a mobile-first family dashboard. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-070 | Provide prominent power controls. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-071 | Preserve and improve one-touch favorite activation. | Confirmation still required for physical writes | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-072 | Clearly display the active preset or custom lighting state. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-073 | Place individual area controls in a collapsible section. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-074 | Clearly display manual override status and expiration. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-075 | Provide role-appropriate navigation and Settings. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-076 | Use brightness percentages consistently. | Percent on controls. Raw diagnostic retained | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-077 | Disable unnecessary or inappropriate power controls. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-078 | Provide a personal settings page. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-079 | Allow users to change their own passwords. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-080 | Support personal default activation brightness. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-081 | Provide Light, Dark and System appearance preferences. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-082 | Display shared administrator-managed house photographs. | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-083 | Provide personal favorites management. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-084 | Record schedule changes, including who changed them, when and previous state. Provide clear enable/disable controls. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-085 | Improve scheduling status messages, including No Enabled Schedules. | Implemented | [test_v2_schedule](test_v2_schedule.py) |
| V2-086 | CLOSED. Favorite functionality works. Do not introduce unnecessary corrections. | Previously closed, preserved | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-087 | Approved enhancement: selected favorites must use a prominent yellow filled star. Unselected favorites use a neutral outlined star. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-088 | Verify immediate Home favorites updates without requiring a forced browser refresh. | Same session. Refresh other clients | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-089 | Favorites isolation and restart persistence passed. Add regression coverage. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-090 | Display preset creator and ownership information. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-091 | Allow authorized owners to change sharing status safely. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-092 | Enforce preset ownership permissions server-side. | Implemented | [test_v2_studio](test_v2_studio.py) |
| V2-093 | Provide All, My Presets, Shared and Favorites filters. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-094 | Investigate and correct individual area modification within existing lighting patterns. | Practice frame independent of wire budget | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-095 | Validate brightness compatibility before applying individual area changes. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-096 | Preserve existing lighting patterns outside the selected area. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-097 | Explain controller limitations when combining area effects. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-098 | Retain and synchronize individual area controls after successful activation. | Session cache, verified against bulb frame | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-099 | Implement an application-controlled color picker consistent across browsers. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-100 | Provide one-touch common color swatches. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-101 | Support custom RGB and hexadecimal color selection. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-102 | Support recently used and personal saved colors. | Recent area colors and personal palette | [test_v2_settings](test_v2_settings.py) |
| V2-103 | Provide live color and brightness previews. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-104 | Reuse the same color picker throughout the application. | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-105 | Keep pending preset choice until Apply Preset | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-106 | Remember separate area color and brightness when switching areas | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-107 | Paused status explains skipped actions | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-108 | Apply Preset honors saved level unless overridden | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-109 | Shared picker replaces browser-specific controls | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-110 | Halloween plus green bulbs 1–20 retains 367 outside bulbs | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-111 | Browser 5 PM start, 7 PM manual, 11 PM Off, next day start | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-112 | Redact private active pattern and prevent partial copying | Implemented | [test_v2_acceptance](test_v2_acceptance.py) |
| V2-113 | Protect schema 2 upgrade with verified snapshot | Implemented | [test_v2_archives](test_v2_archives.py) |
| V2-114 | Accept browser JPEG ICC profiles | Implemented | [test_v2_settings](test_v2_settings.py) |
| V2-115 | Reject manual commands racing a due event | Implemented | [test_v2_schedule](test_v2_schedule.py) |

## Review and residual risks

- Scheduling review found that a late manual command could advance the cursor past a due Off. Dispatch now refuses that race. The deterministic browser scenario crosses 5 PM, 7 PM, 11 PM and the next 5 PM. Engine tests cover DST, stale events and uncertain delivery. Pausing disables automatic Off. A missed action or outage can leave lights on. Review before resuming.
- Authorization review covered member actions, account revocation, cross-user requests and private preset references. Active personal patterns are redacted and partial edits by other accounts rejected. Solar coordinates stay out of family responses. Household administrators with file or backup access remain trusted.
- Storage review covered interrupted upgrade, invalid input, duplicate startup and recovery isolation. Archive integrity checks are not authentication or encryption. Use trusted, private copies. No automatic rollback or self-update. Do not run old and new copies simultaneously.
- Controller review traced the Halloween failure to applying the physical encoder to a practice frame. One green run and 367 alternating runs require 368 runs in that representation. The Edge format budget is 30. Both 128 and 255 area levels now work in practice without changing other bulbs. This does not demonstrate an alternative physical encoding. Use a simpler static pattern for future supervised validation.
- Browser review covered mobile and desktop, accessible control names, overflow and interaction. JPEG canvas color profiles required explicit support. Firefox rejected intercepted navigation in emulated offline mode, so context routing fulfills only the synthetic origin and aborts everything else. No real listener is needed. Automated checks are not a full screen-reader, device, or WCAG audit.
- Hardware acceptance remains blocked. Native app connectivity is unresolved. Independent motion is simulated, movement sketches are illustrative, flashing previews suppressed and undocumented modes unverified. Physical automation remains prohibited. HA regression checks do not constitute a deployment.
- Remaining usability work includes precise field messages for every malformed request, richer editing of legacy effects and automatic cross-device refresh. Activity spacing was reviewed with synthetic records only. Fresh installations still require a host-created administrator. Manual update and rollback instructions are in V2.md.
