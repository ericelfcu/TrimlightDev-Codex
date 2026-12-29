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
