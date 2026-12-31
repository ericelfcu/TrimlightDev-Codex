# Architectural lighting in V2

Open **Settings → Architectural lighting** as an administrator. This feature has no background actions. Ordinary household members can use shared presets through existing permissions.

1. Expand **Roof anchors**. Select a mapped photo and tap near the apex or enter the one-based bulb number. Check the highlighted position against the installation. Photo paths interpolate bulb positions and cannot measure the actual apex. For a gap, enter the lower number and check **Between this bulb and next**. Name and add each point, including multiple points per physical zone. Select an existing point to move it. Save anchors before editing a pattern.
2. Start with **Christmas Classic** or **Architectural Glow**. Choose Continuous, Restart at each zone (physical wiring zones), or Peak aligned. With no anchors the examples start in Continuous. Both are static templates. They are only added to the library when you save.
3. Set color runs, percentages, zone levels or individual bulb adjustments. Preview the complete strip, inspect specific bulbs, and expand House views for mapped photos. A change invalidates the preview. Save a shared preset, then use Presets for normal preview, favorites and deliberate activation. A preview-only design can be stored but cannot run on Edge or in a physical schedule. Try fewer transitions, continuous alignment or longer runs and preview again.
4. Reopen through **Presets → Edit**. Anchor positions are copied into the design so later roof changes cannot silently alter scheduled lighting. Choose **Use current household anchors** to refresh the copy. For a scheduled preset save a new version and change the schedule separately.

## Geometry and intensity

Christmas Classic uses pure red and green, six bulbs apiece. On a gap the red run puts three bulbs on each side. On a bulb there is also a red center, making seven. Glow uses one RGB (255,150,30) bulb at 90% followed by two (140,120,255) bulbs at 35%. A gap gets two amber bulbs for symmetry. Peak alignment centers the first color at each anchor in physical bulb order. Between anchors it fits an integral number of repeats, mirroring intermediate bands and distributing the remaining bulbs across the last color. When an even number of spaces leaves an odd remainder the central accent gains one bulb. Outside the anchors it repeats outward to each end. Overlapping, touching or out-of-range peak runs must be corrected. Manual overrides and differing zone levels can break visual symmetry.

Color, zone and bulb levels multiply. A bulb replacement changes the source RGB before those levels. Each channel is rounded once to the nearest 8-bit value. At full master, Glow encodes #E6871B and #312A59. Master is a separate global 0–255 setting. Screen brightness is illustrative. Low levels lose precision and equal mathematical levels need not look equally bright.

## Controller evidence and limits

The existing Edge preview serializer and readback parser in trimlight_edge.py and the pattern encoder in trimlight_simulator.py use packed 24-bit RGB, count, index and disable. The three available sanitized snapshots contained 87 pixel-bearing records, each with 30 entries and those four pixel fields. No per-segment brightness was evidenced. This does not exclude undocumented capabilities. No new wire fields are sent. The existing integration accepts up to 30 segments of up to 60 bulbs each. V2 tests for the shortest exact static repetition and decodes compatible output against every calculated bulb. Both continuous examples take two segments without edits. Anchors can make even short patterns non-repeating.

Existing shared animation modes remain available in the ordinary designer. Observed movement settings do not prove that accents stay at fixed bulbs during motion. Architectural designs therefore use mode 0 only. No independent movement, physical brightness calibration or new hardware behavior has been verified.

## Data and validation

Use the existing verified household backup before upgrading. Old households need no conversion. The optional roofAnchors list stores twice each bulb number, with odd values representing gaps. Version 1 architectural recipes and their compiled presets travel together in V2 backups and portable transfers. Restore to an empty compatible V2 installation using the existing paused recovery procedure. Keep the pre-upgrade backup for older software that cannot interpret the new recipes. Do not overwrite newer household work with an old backup.

Offline tests use synthetic layouts, controller encoding and photographs. Only after separate approval, compare a known gap and bulb anchor with the real roof, check dim color reproduction and segment boundaries, and verify ordinary activation and return to prior playback. No live tests are part of installation.

## Optimized peak alignment (issue #13)

In Settings → Architectural lighting → Roof anchors, select the photo, tap near a bulb, and check the nearby numbers. Step forward or back if the dots are crowded. For a gap select the lower ID and check the gap box. White rings identify its two endpoints and a green ring marks their midpoint. If both bulbs are not mapped use the physical numbers. Set priority, add or update the anchor, then save the household list. Photographs interpolate paths and can be inaccurate. Never infer an apex from a zone boundary alone.

Start a template or edit a saved architectural preset. Refresh its anchor copy if appropriate. Choose **Optimized peak alignment → Find compatible patterns**. Inspect up to three distinct results. The strip outlines the anchor bulbs. Select an option and press **Preview complete pattern** for the full frame, individual bulb inspection and mapped house views. Check each peak before saving. Saving and activation are separate. Changes to lighting invalidate the selection. For scheduled designs save a new version and review assignments separately.

### How to read the results

* Lower weighted error is better. Each peak targets half the first color run per side, rounded up for a gap and down for a bulb with its own center. Error adds absolute left and right count deviations, their absolute difference and four for missing the center. Priority weights are 9, 3 and 1 for high, normal and low. A gap needs both neighbors. The comparison uses the final scaled RGB against the intended accent at the local zone level. A dark or overridden bulb can interrupt a run.
* Ties prefer lower mean absolute final-color spacing deviation (hundredths of a bulb), then fewer wire segments, then stable generation order. For exact spacing the mean uses complete interior last-color runs. For motifs it uses one full cycle. Zero peak error does not mean the background stayed unchanged.
* The solver tries the original exact method first. It also rotates whole repeat units (phase is the number of bulbs skipped at the start, including cuts inside a run), varies the last color by up to four bulbs either way within 1–60, and tries longer motifs with a corrective first spacer. Depending on parity, one or two leading accents can each gain a bulb. Rotations for longer motifs pin either of the first two accents to up to eight highest-priority anchors. Motifs contain at most floor(30 / palette size) cycles. All anchors contribute to scoring.
* The deterministic search stops at the smallest of 1,200 candidates, floor(450,000 / bulb count) and floor(100,000 / anchor count). Partial results are possible. No result means no distinct-color, compatible candidate in that search. Try longer runs or fewer local changes. Global optimality is not claimed.
* The encoder finds the shortest exact repeating prefix of the complete RGB array, splits runs at 60 and rejects more than 30 segments. The normal Edge compiler decodes each finalist back to the whole installation before presentation. No partial-loop encoding or motion is assumed. Only the selected motif is stored, with its original colors, controls and copied anchors. Loading never reranks a saved design. Old anchors default to normal. Existing designs use their original alignment.

### Regression example

The repository fixture has 387 bulbs across 18 physical zones. **372/373 and 382/383 are provisional gaps**, not verified roof peaks. Do not configure them without checking your installation. Christmas Classic exact placement needs 65 segments. Continuous uses two. The selected alternatives below each give three red bulbs on both sides of both gaps.

| Rank | Motif before rotation | Phase | Segments | Mean spacing change |
|---|---|---:|---:|---:|
| 1 | 6 red, 4 green, then 13 pairs of 6 red and 6 green | 129 | 29 | 0.14 |
| 2 | Same first pair, then 12 ordinary pairs | 93 | 27 | 0.15 |
| 3 | Same first pair, then 11 ordinary pairs | 57 | 25 | 0.17 |

### Upgrade and rollback from 9e91574

Only after approval, follow the in-place procedure in PI.md under Update from e356875 using the new application tarball and matching checksum. Keep the installed Matter bridge and the existing household. Do not run enrollment again. Avoid due boundaries since an already approved scheduler may resume. Verify approval, HTTPS, remote access, schedules, counts and prior presets before saving new anchors.

For rollback, pause scheduling, confirm nothing is pending and take a second backup. The former build cannot validate priority or optimized recipe fields. Run this guarded check before switching code. If it fails, keep this release and both backups. Never overwrite newer household data.

```sh
old=/opt/trimlight-v2/releases/9e91574b9a6d2a87b34ac26697a89323780d3cb2
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```
