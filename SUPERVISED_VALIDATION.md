# Supervised Edge validation • preparation only

**Stop before any network call.** This release authorizes no physical test. No tests on Nelson Lights or any other household. Do not start household changes while the native app fails. Never change an existing design or schedule, reset, pair, perform cloud backup or restore controller configuration. Returning playback means a lighting command only. No rollback runs automatically.

## Windows setup and historical comparison — offline now

Use a private Windows account and a new folder outside Git and cloud sync. Protect the snapshot folder with account-only permissions and disk encryption. The program inherits Windows folder permissions. With Python 3.14 and the ZIP in Downloads, in PowerShell:

```powershell
$Tool = 'C:\TrimlightDev\Validation-V2'
if (Test-Path -LiteralPath $Tool) { throw 'Choose a new empty destination' }
Expand-Archive -LiteralPath "$HOME\Downloads\TrimlightValidation.zip" -DestinationPath $Tool
Set-Location -LiteralPath $Tool
py -3.14 -B -S -m unittest -v test_controller_diagnostics test_validation_lab
py -3.14 -B -S validation_lab.py
```

No arguments lists operations locally. Search the actual snapshot tree including hidden subfolders. If multiple candidates appear, check the paths and dates locally. Never choose the most recent household by default.

```powershell
$Root = 'C:\TrimlightDev\ControllerSnapshots'
$Files = @(Get-ChildItem -LiteralPath $Root -File -Force -Recurse -ErrorAction Stop |
    Where-Object { $_.Name -like '*20261212*' -or $_.LastWriteTime.Date -eq [datetime]'2026-12-12' })
$Files | Format-Table FullName,Length,LastWriteTime -AutoSize -Wrap
$Old = @($Files | Where-Object { $_.Name -eq 'controller-full-snapshot-20261212-070953.json' })
if ($Old.Count -eq 1) {
    Get-FileHash -LiteralPath $Old[0].FullName -Algorithm SHA256
    py -3.14 -B -S validation_lab.py sanitize --file "$($Old[0].FullName)"
} else { Write-Warning 'Stop. Check the listing and your original PC or offline backup.' }
```

Only open the printed Historical-…\SHARE.json locally in Notepad and check it before uploading that single file in chat. Do not upload an archive, raw JSON, paths, console transcript, account data or journal. The numeric allowlist retains patterns and some firmware/settings, omits names, identifiers, times and unknown structures. Patterns may be recognizable. Compare firmware, field presence, segment counts, modes, pixel values and enable flags to a fresh SHARE export. Check identity, complete rules and references privately. A missing projected field proves nothing about the raw response. An unknown wrapper, ambiguous payload, UTF-16 file or multiple matches requires local review. Never use the historical file as a restore image.

## Rules for later individually approved runs

Use the same tool directory. Each row below is one PowerShell command. **Do not paste a batch.** Approval applies only to the named action. Do not bypass offline mode. Interactive credentials are masked and never supplied as command arguments. Do not record the terminal. Verify the owner against an independent trusted controller ID before typing the displayed challenge. The fixed local reference is Diagnostics\MY-CONTROLLER-20261218-211103-896402Z\PRIVATE-raw.json with 23 entries including whole house and Deck Lighting. An earlier MY label was ambiguous. Stop on any mismatch. No fallback or alternate controller selector. The reference and journal must be trusted and unmodified.

Each network invocation uses the existing signed HTTPS transport on trimlight.ledhue.com under /trimlight/v1/oauth/resources/. GET devices then G = POST device/get with the pinned deviceId and empty payload. No currentDate or shadow update. U = POST device/update with switchState only. V = POST device/effect/view with id. P = POST device/effect/preview with complete category 1 pattern. W = POST device/effect/save. D = POST device/effect/delete. Writes use the same deviceId/payload envelope. Each allowed lighting change requires an observer, working independent recovery, occupant consent, no other writers or pending events, a verified private baseline, a 30-minute quiet window away from timer boundaries, --allow-change and a fresh typed confirmation. Inspect the printed payload. Confirm exact wiring before areas. Avoid motion for sensitive occupants. No physical strobe.

One session per owner. G → explicit confirmation → G recheck → one command → G. All non-clock fields must match before dispatch. No automatic mode switch, second command or retries. Mode transitions reject currentEffect drift. Archive each raw G privately under Diagnostics\Validation-… . Record local and UTC times, test, API acknowledgment, readback, observer result, native UI and invariant checks separately. Treat delayed or incomplete readback, timeout, cloud lag, drift or unexplained changes as unresolved. Stop, take only approved status reads, preserve pending.json and all evidence. Never clear locks, edit receipts or repeat commands. Use an independent safe recovery method with owner supervision if necessary. An expired or quarantined session needs separate review before another write. Cloud snapshots cannot exclude races after the final check. No invocation restores controller configuration.

## One action at a time

Read-only rows require owner read approval. On read failure stop with no cleanup or retry. For every lighting row apply the rules above. After each isolated case or approved sequence use 11 only if ownership remains verified. Otherwise stop for independent recovery. Verify unchanged effects, ports and both native rule collections throughout.

|Step and prerequisite|PowerShell command|Operation, pass evidence and stop condition|
|---|---|---|
|1 Fresh capture, trusted reference| `py -3.14 -B -S validation_lab.py capture` |G. Inspect full private file, clock, firmware, all IDs and both rule sets. Preserve SHARE separately. Creates baseline once. A later capture saves evidence without replacing baseline.|
|2 Power and effect| `py -3.14 -B -S validation_lab.py status` |G. Compare 0 Off, 1 Manual or 2 Timer and active definition to observer. Timer alone cannot prove lit or dark.|
|3 Native definitions| `py -3.14 -B -S validation_lab.py definitions` |G.effects. Inspect each raw id, name, category, mode, speed, brightness, ordered pixels or built-in length and reverse. Check duplicate IDs, missing fields and padding. Incomplete definitions stay reference-only.|
|4a Only if Off or Timer| `py -3.14 -B -S validation_lab.py manual --allow-change` |U 1. May illuminate immediately. Confirm Manual with unchanged currentEffect before proceeding.|
|4b Manual, verify 9 is safe static first| `py -3.14 -B -S validation_lab.py activate --number 9 --allow-change` |V 9. Require exact saved ID and meaningful definition plus observed colors. Refuse unsupported or changed effect.|
|5 Manual| `py -3.14 -B -S validation_lab.py preview --allow-change` |P mode 0, speed 64, brightness 64, indexed red ×3 then white ×3, disable false. Observe repeat and verify no saved changes.|
|11a Only after separate approval, Manual with unchanged ownership| `py -3.14 -B -S validation_lab.py return-playback --allow-change` |U 0 or 2 for original Off or Timer. Original Manual uses V for exact stored identity or P for captured custom definition. No guarantee of original animation phase or hidden Timer memory.|
|11b Verify| `py -3.14 -B -S validation_lab.py verify-original` |G. Match original mode, configuration and Manual definition. Check physical output and next native event separately. Never force an uncertain return.|
|12 Manual, one mode per approval| `py -3.14 -B -S validation_lab.py movement --mode 1 --allow-change` |P as 5 changing mode only. Record direction, phase, cycle and readability. Individually substitute 2–4 chase, 5 stars, 6 breath, 7–10 comet, 11–14 wave or 16 solid fade. 15 strobe excluded. No extrapolation to other firmware or modes 18/19.|
|13 Manual, verified 18 ranges and permission to darken remainder| `py -3.14 -B -S validation_lab.py areas --allow-change` |P static whole frame. Bulbs 1–10 red, 11–20 white, 21–35 blue, 36–49 green, 50–387 black. Check neighbors and ends. No independent animation implied.|
|14a Compare to 12 mode 1| `py -3.14 -B -S validation_lab.py global --speed 128 --brightness 64 --allow-change` |P mode 1, measure cycle interval at multiple points.|
|14b Compare to 14a| `py -3.14 -B -S validation_lab.py global --speed 128 --brightness 96 --allow-change` |P same pattern. Check global brightness, movement and timing separately.|
|15 Read before any scheduling assessment| `py -3.14 -B -S validation_lab.py conflicts` |G. Both daily slots must be known and disabled and calendar explicitly empty to clear the basic conflict check. Inspect referenced IDs and time windows privately. Unknown blocks Pi. Never disable a native rule.|
|16N Native only, existing enabled rule and Timer, no Pi writer| `py -3.14 -B -S validation_lab.py native-edge` |One G per invocation. Separately observe before, just after start and just after end on multiple days. Compare controller time, expected effect and visible darkness. No U or schedule write.|
|16P Future Pi only, isolated rig, 15 clear, no native authority| `py -3.14 -B -S validation_lab.py pi-edge` |One G per invocation at those same boundaries. Future scheduler must separately demonstrate one validated start and Off, override through reboot, deduplication and journal agreement. Blocked until engine and rig are approved. No event generation here.|

For 16, record timezone and clock drift. Missed or wrong start, late Off or conflicting ownership fails the case. Stop the trial and request supervised recovery. No automated intervention or schedule cleanup. A G observation alone cannot establish execution reliability.

## Disposable preset procedure — synthetic rehearsal only

No approved disposable device exists. The household CLI refuses these tests even with write flags. These commands use a fake in a fresh local synthetic-rehearsal folder, no keys or network. A future physical run requires separate lab enrollment, review of rollback coverage, owner approval and verified vendor semantics. Do not substitute a household device. Start with `py -3.14 -B -S rehearse_lab.py capture` (synthetic Off, free slot, no competing timers). Each line below is independent.

|Step|PowerShell rehearsal|Proposed operation and verification|
|---|---|---|
|6 Persistent| `py -3.14 -B -S rehearse_lab.py create --allow-change` |W id −1, fresh TLV- random name and step 5 pattern. Require new returned payload.id absent from baseline and exact G delta.|
|7 Read| `py -3.14 -B -S rehearse_lab.py verify-saved` |G. Require exact recorded saved entry. Repeat separately after 8.|
|8 Persistent| `py -3.14 -B -S rehearse_lab.py modify --allow-change` |W only for proven new ID and name, brightness 96. Verify same ID, changed definition and unchanged baseline excluding that entry.|
|9 Observation| `py -3.14 -B -S rehearse_lab.py app-check` |G only. Future operator with restored app connectivity checks exact unique name, count and changed brightness without tapping activation or save. Mark blocked without app access.|
|10 Destructive| `py -3.14 -B -S rehearse_lab.py delete --allow-change` |D exact receipt ID only, after rechecking full entry and no active, daily, calendar, combined or overlay references. G must match baseline.|
|11 Read| `py -3.14 -B -S rehearse_lab.py verify-original` |G and compare all original settings and Off. No configuration restore.|

For 6–10 cleanup is only step 10 after verified success and independent approval. On missing ID, mismatch, uncertain outcome or external change preserve all receipts, quarantine and stop even if a test entry remains. Never delete by name, list position or guessed ID. Mock success is not physical evidence.
