# Household collections for Trimlight V2

For the Pi administrator on 0eaca17. No application upgrade, browser, credentials, controller API or scheduler restart needed. Use a quiet period. The existing worker can still run previously scheduled events.

Download seasonal_import.py and seasonal/christmas.json from the same trusted commit. Verify their supplied checksums before running any code. From their download directory in Bash:

```bash
files=$PWD
cd /opt/trimlight-v2/current
collection() {
    sudo -u trimlight-v2 env -i PATH=/usr/bin:/bin "$PWD/env/bin/python" -E -s -B -c "$(cat "$files/seasonal_import.py")" "$@" < "$files/christmas.json"
}
collection
```

The first operation is a dry run. Check all 18 physical numbers, physical and logical names, inclusive ranges, bulb counts and group memberships against your installation. Confirm that both names on each row actually identify the intended location. The software cannot determine which roofline a cable illuminates. Stop for any discrepancy. Names may differ for an existing equivalent shortcut. The compiler checks every bulb of the starting pattern, global controls and segment count. No hardware is queried. To import the reviewed selection use the printed 16-character preview code in place of CODE.

```bash
collection --apply CODE
sudo trimlight check
```

A verified private archive of the exact prior household is created under /var/lib/trimlight-v2/snapshots before the single database write. Retain it. If an operation is interrupted, preview again before proceeding. Existing identical definitions are skipped, differing same-name definitions block the batch. A changed collection or layout requires fresh review. No duplicate presets on normal reruns. If you rename an imported preset it becomes a distinct design for later imports. Refresh Presets after import. Shared presets are administered like other household designs. No schedule or favorite is created.

For static alternatives run `collection --static` followed by `collection --static --apply CODE` with its own preview code. This explicitly creates separately named Static copies of the four moving designs and reuses Santa's Workshop. Stars and Breath use shared Edge modes 5 and 6. Their appearance and confinement to areas have not been physically established. Static verifies the initial colors without motion. Brightness and speed percentages round half up to 0–255. All offsets are zero. Patterns continue in physical bulb order across the selected areas, skipping the other areas without consuming steps.

## New collections

Copy christmas.json and change the category, names, groups and presets. Use JSON only, up to 64 KiB, version 1, explicit total zones and bulbs, up to 32 named groups of one-based physical zone numbers and up to 32 shared presets per batch. Groups can overlap in the catalog. Each preset must cover every physical zone once. Each zone must match one logical area by exact range. Choose Static, Stars or Breath, whole percentages and lists of [color, run length] with 1–60 bulbs per step. The importer rejects extra fields, duplicate JSON keys, ambiguous assignments and incompatible frames. Reuse the same trusted Python tool, changing only the JSON filename in the shell function. Never execute code supplied as collection data.

## Align the original five Christmas designs in place

Install the alignment-capable Pi release first. Use the matching seasonal_import.py and unchanged christmas.json. Back up before upgrading and verify the installed release and household health. Choose a quiet time with no pending commands. In the same Bash session as the collection function above, use these **instead of** the normal creation commands.

```bash
collection --align-christmas
# Check all 18 physical zone names, ranges, counts, colors and schedule references.
collection --align-christmas --apply CODE
sudo trimlight check && sudo trimlight health
```

Use the preview code for CODE. This update requires the original five shared presets and matching shortcuts. If a preset was changed or removed the update stops. It never recreates a missing preset. The tool validates all bulbs against the installed layout, checks the actual wire encoding and writes a verified backup before updating. It does not send commands. Current playback can continue until the next normal activation. Scheduling remains authorized as before. Refresh open browsers. Older releases cannot read aligned drafts, so do not downgrade with these drafts present.

In Create or Edit, choose Custom Areas and set Pattern alignment for each group. Continuous runs through selected bulbs. Restart at each zone starts the sequence at each physical zone boundary. Alternate by zone uses one palette entry per selected physical zone in ascending number order, skipping unselected zones. It keeps lengths and bulb offsets for switching back but ignores them when alternating. Individual bulb overrides still take precedence. Older drafts with range resets retain that behavior until changed. Alignment governs the base frame. Moving effects can change the visible colors.

For the reference counts, the first three designs each require 14 segments, Jewel Box 9 and Silent Night 8. The original continuous frames contain interior changes but no isolated single-bulb RGB reversals on the reference layout. For a persistent stray light, record the zone, bulb number and whether the discrepancy appears in the still preview or only during motion. Avoid adjusting wiring or mapping to compensate without evidence.
