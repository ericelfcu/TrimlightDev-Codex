# Windows live household upgrade

For an already enrolled, verified Windows 11 live installation. No practice import, new account, enrollment or controller changes. Install each release in a fresh application directory. Keep the previous app and its virtual environment. Never run two writers.

## Upgrade once

Sign out, close prior tabs and stop the previous server with Ctrl+C. Resolve pending commands in the previous version first. Download the **Trimlight-V2-Household** artifact from the reviewed Actions run. Keep the default filename in Downloads. Use a fresh, ordinary PowerShell window under the same Windows login. This build shares the existing live data folder. For later releases use a different new application directory each time.

```powershell
$ErrorActionPreference = 'Stop'
$app = 'C:\TrimlightDev\Trimlight-V2-Household'
$live = "$HOME\Trimlight-V2-Live"
$zip = "$HOME\Downloads\Trimlight-V2-Household.zip"
if (Test-Path $app) { throw 'Use a new application folder.' }
if (!(Test-Path "$live\edge\household.sqlite" -PathType Leaf)) { throw 'Check live database path.' }
Expand-Archive -LiteralPath $zip -DestinationPath $app
Set-Location $app
if (Test-Path .\Trimlight-V2-Household.zip) {
    Expand-Archive -LiteralPath .\Trimlight-V2-Household.zip -DestinationPath $app
}
if (!(Test-Path .\StartTrimlight.cmd)) { throw 'Check download.' }
py -3.14 -m venv .venv
if ($LASTEXITCODE) { throw 'Python setup failed.' }
$py = "$app\.venv\Scripts\python.exe"
& $py -m pip install -r requirements-companion.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
$backup = "$live\before-household-$(Get-Date -Format yyyyMMdd-HHmmss).json"
& $py -E -s -B -m v2.desktop backup $backup
if ($LASTEXITCODE) { throw 'Backup failed. Do not start the upgrade.' }
Write-Host "Verified backup saved at $backup"
& .\StartTrimlight.cmd
```

Keep a separate protected copy of that verified file. It contains password hashes, photographs and private household data. It does not contain the Windows vault secret. Backups are checksummed, not encrypted or signed. Restore only trusted originals. Keep your original live folder, which also contains older backup files. No schema conversion is needed from e1399fa.

## Daily use

Right-click StartTrimlight.cmd in the new folder, choose **Show more options → Send to → Desktop (create shortcut)**. Rename the shortcut Trimlight. Double-click it instead of running PowerShell. Leave its console open. Stop with Ctrl+C. If port 8765 is occupied, check the original window. Do not sign in to an unknown listener. Startup binds only to 127.0.0.1 and opens http://127.0.0.1:8765/ without reading the controller or sending commands. The first explicit controller request uses the existing Windows Credential Manager entry. If an offline flag is set, the shortcut refuses to start. Use your normal live Windows session. Do not bypass offline policy.

1. Sign in as administrator. Choose Review controller. Confirm the expected household, controller, wiring and native mode. No approval is required again unless the binding changed. Never approve unexpected wiring.
2. In Settings → Household members choose Allow live control for each trusted member. Confirm. Permission changes end that member's sessions. Disabled or demoted accounts lose the grant. Use Revoke live control to remove access. Personal design ownership and favorites remain intact.
3. Sign out of the admin account. A granted member signs in with their own application account and chooses Review controller after restart. They may control only the verified controller. If another client changes the lights, refresh and review again. Administrative settings, recovery and schedules are protected. Live access includes all three mode buttons.
4. To turn on from Off or Native Timer, confirm Switch to Manual. The last pattern may immediately light up. Separately confirm a preset or favorite. Use the brightness and supported custom animation speed controls. Use individual areas only with static custom output at full global and area brightness within 30 segments. Another member's personal pattern stays private. Choose your own or a shared preset before adjusting it.
5. Off and Manual can interrupt native timer operation. Confirm Return to Native Timer when desired. Stopping the app does not change the lights. V2 automatic physical scheduling remains locked. Never retry uncertain writes. Have an administrator review actual playback and reconcile if necessary. No router or remote access changes.

## Rollback

Stop the new window and close its tabs. If no pending operation exists, the previous release can use the same unchanged schema. Start it in a fresh live shell. This preserves new edits and returns to admin-only physical control.

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Manual
& .\.venv\Scripts\python.exe -B -m v2 serve --mode control --root "$HOME\Trimlight-V2-Live"
```

For data recovery, first resolve any uncertain physical outcome and check the actual lights. Restoring older data also restores old permissions and passwords. Use a separate directory. Do not replace the live database. In a fresh live shell run the following with the exact saved backup path when prompted.

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Manual
$backup = Read-Host 'Full path to verified pre-upgrade JSON without quotation marks'
$recovered = "$HOME\Trimlight-V2-Recovered"
if (Test-Path $recovered) { throw 'Choose a new recovery root.' }
& .\.venv\Scripts\python.exe -B -m v2 restore-household --mode observe --root $recovered --archive $backup
if ($LASTEXITCODE) { throw 'Restore failed. Do not start.' }
& .\.venv\Scripts\python.exe -B -m v2 serve --mode observe --root $recovered
```

Verify accounts, layout, designs and controller state. If accepted, stop and repeat the last command with control instead of observe. The desktop shortcut always uses the original live root. Do not use it for the recovery copy. Restoring a database never resets the physical device or changes native schedules.
