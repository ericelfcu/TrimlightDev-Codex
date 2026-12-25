# Windows live manual control

Owner-operated, local Windows 11, Python 3.14. No automated physical scheduling. Administrators can grant individual family members live control. For existing live households follow [the upgrade guide](V2_HOUSEHOLD.md) instead of repeating enrollment. Sign out and close earlier dashboard tabs. Stop the acceptance server with Ctrl+C. Do not run another controller writer. Choose a private, nonsynced account and drive. Only use your own known-good household. The app never needs your credentials in a file or command.

## Install and copy once

Download the Trimlight-V2-Manual Actions artifact into Downloads. Keep the original app and acceptance household. Use a fresh PowerShell window. This block copies only the stopped practice directory to temporary staging under the new private data directory. It validates a backup from that copy and creates a new edge store. No controller, network discovery or vault access occurs during conversion. Pip needs Internet access.

```powershell
$ErrorActionPreference = 'Stop'
$app = 'C:\TrimlightDev\Trimlight-V2-Manual'
$old = "$HOME\Trimlight-V2-Practice-Acceptance"
$live = "$HOME\Trimlight-V2-Live"
$zip = "$HOME\Downloads\Trimlight-V2-Manual.zip"
if ((Test-Path $app) -or (Test-Path $live)) { throw 'Destination exists. Do not overwrite.' }
if (!(Test-Path "$old\practice\household.sqlite" -PathType Leaf)) { throw 'Check acceptance household path.' }
$env:TRIMLIGHT_OFFLINE = '1'
Expand-Archive -LiteralPath $zip -DestinationPath $app
Set-Location $app
if (Test-Path .\Trimlight-V2-Practice.zip) {
    Expand-Archive -LiteralPath .\Trimlight-V2-Practice.zip -DestinationPath $app
}
if (!(Test-Path .\V2_LIVE.md)) { throw 'Check the application download.' }
py -3.14 -m venv .venv
if ($LASTEXITCODE) { throw 'Python failed.' }
$py = "$app\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-companion.txt
if ($LASTEXITCODE) { throw 'Dependency setup failed.' }
New-Item -ItemType Directory -Path "$live\stage" -Force | Out-Null
Copy-Item -LiteralPath "$old\practice" -Destination "$live\stage\practice" -Recurse -Force
if ((Get-FileHash "$old\practice\household.sqlite").Hash -ne (Get-FileHash "$live\stage\practice\household.sqlite").Hash) { throw 'Copy mismatch.' }
& $py -B -m v2 backup --mode practice --root "$live\stage" --archive "$live\practice-copy.json"
if ($LASTEXITCODE) { throw 'Backup failed. Stop.' }
& $py -B -m v2 prepare-live --root $live --archive "$live\practice-copy.json"
if ($LASTEXITCODE) { throw 'Preparation failed. Stop.' }
```

The staging folder and archive include password hashes and private photos. Protect them like the original. No automatic synchronization occurs. The copy retains accounts, preferences, favorites, designs, maps and schedule definitions. Session tokens are rotated. Simulated state, selection, approval and automation authority are cleared. Never copy the live SQLite file over practice. If setup fails, preserve both folders and diagnose before retrying.

## Enroll once and observe

Use a new, private PowerShell window under the same Windows account. Only proceed if you intend to enable live access for this process. Removing the offline flag below affects only the current shell. Credentials are entered invisibly and saved in Windows Credential Manager under Trimlight V2 / edge. Do not use PowerShell transcripts. Existing V2 credentials require explicit replacement. Skip enroll on subsequent starts.

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Manual
Remove-Item Env:TRIMLIGHT_OFFLINE -ErrorAction SilentlyContinue
$py = '.\.venv\Scripts\python.exe'
& $py -B -m v2 enroll
if ($LASTEXITCODE) { throw 'Enrollment incomplete.' }
& $py -B -m v2 serve --mode observe --root "$HOME\Trimlight-V2-Live"
```

1. Open http://127.0.0.1:8765 on this PC with the existing admin account. Check LIVE · read only. If you see an empty household, stop.
2. Open Settings → Controller and automation safety → Find controllers. Choose only your own matching name and fingerprint suffix. A migrated source binding must match. Do not guess, bypass a mismatch or select another installation.
3. Review state. Compare name, firmware, areas, bulb count and output ranges. A 1–600 port span is capacity, not proof of actual wiring. Independently confirm the 18 areas and 387 installed lights before Verify controller and layout. Check native counts on Home. If anything is wrong, stop.
4. No switch, preset activation or automatic scheduling is allowed in observation. Close the tab and stop with Ctrl+C.

## Start live manual control

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Manual
Remove-Item Env:TRIMLIGHT_OFFLINE -ErrorAction SilentlyContinue
& .\.venv\Scripts\python.exe -B -m v2 serve --mode control --root "$HOME\Trimlight-V2-Live"
```

Use the same local address and admin login. Confirm LIVE · physical lights. Use Home → Review controller after every start. A changed layout requires re-verification. The verified association persists. Review checks current playback and configuration again before each write. Do not use multiple writers.

- If Off or Native Timer, choose Switch to Manual and confirm. This may immediately light the previous pattern and interrupt timer operation. Only the mode changes. Inspect the result before selecting a separate effect. In Manual use Home → Choose preset → Apply Preset, or Presets → Activate for a supported local or native entry.
- Use Apply brightness or Apply speed for a supported moving custom effect. Select movement and colors through Create, save locally, then activate separately. Adjustments send temporary previews. They do not edit a saved controller effect.
- Individual areas require static custom playback, global and area brightness at 100%, and an exact result within 30 segments. Start with a solid static preset. Independent area motion and oversized designs remain simulation-only.
- Turn off and Return to Native Timer are separate confirmed mode commands. Off and Manual may interrupt native scheduling. Return explicitly to Timer and verify before leaving if native rules should operate. Closing the program does not restore Timer. No V2 automatic Off will occur.
- Readback is not visual verification. Confirm with your eyes. Dashboard refresh only reloads stored state. Review controller reads the device. If a command or connection fails, do not repeat it. Review state, inspect the actual lights and native rules. For a pending result use Settings → Controller and automation safety → Reconcile only after those checks. Reconciliation accepts reviewed playback without replaying a command. If state cannot be verified, stop. Recheck service connectivity and enrollment in observe mode. Do not reset or re-pair.

## Return to practice

After checking the desired physical mode, stop the live process with Ctrl+C and close its browser tabs. In a fresh PowerShell window run

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Acceptance
$env:TRIMLIGHT_OFFLINE = '1'
& .\.venv\Scripts\python.exe -B -m v2 serve --mode practice --root "$HOME\Trimlight-V2-Practice-Acceptance"
```

Confirm Practice · simulated lights. Owner hardware acceptance is still required. This build does not repair native app connectivity.
