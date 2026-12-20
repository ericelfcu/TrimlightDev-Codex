# Trimlight Household for Raspberry Pi 5

For **fadf5ee** start with [Exact pattern upgrade](#exact-pattern-upgrade-from-fadf5ee) at the end.

For an existing **92d8289** household use the upgrade and acceptance section at the end of this guide. Leave the existing remote gateway enrolled.

For the optional private remote gateway and the in-place upgrade from ad2c549 or fe30cf8, follow [TAILSCALE.md](TAILSCALE.md). Local-only households can leave Tailscale uninstalled.

Dedicated Raspberry Pi OS Lite (64-bit Trixie, Python 3.13), ext4, Ethernet, host trimlight, reserved 192.168.22.63/24. No HA, Docker or Python 3.14 on the Pi. Use the existing SSH alias trimlight. Run only on the dedicated host. No router changes, UPnP, public DNS or external admin site. Do not install on the Home Assistant machine.

## 1 · Transfer and install

Download the **Trimlight-Pi-aarch64** artifact from the reviewed GitHub Actions run to Downloads. Extract and check the inner tarball against the SHA-256 in the PR/run (a bundled checksum alone cannot authenticate a download).

Windows PowerShell, once per release, choosing a fresh extraction destination:

```powershell
$ErrorActionPreference = 'Stop'
$release = "$HOME\Downloads\TrimlightPi-$(Get-Date -Format yyyyMMdd-HHmmss)"
Expand-Archive "$HOME\Downloads\Trimlight-Pi-aarch64.zip" $release
Set-Location $release
$tar = Get-Item .\trimlight-pi-*.tar.gz
$hash = (Get-FileHash -Algorithm SHA256 $tar.FullName).Hash
$expected = (Read-Host 'Paste the 64-character SHA256 from the release report').Trim()
if ($hash -ne $expected) { throw 'Package mismatch' }
ssh trimlight 'umask 077; mkdir -p ~/trimlight-inbox'
if ($LASTEXITCODE) { throw 'SSH failed' }
scp $tar.FullName "$($tar.FullName).sha256" trimlight:trimlight-inbox/
if ($LASTEXITCODE) { throw 'Transfer failed' }
$tar.BaseName
ssh trimlight
```

On the Pi check the reserved address, host, synchronized clock and free space. For a **fresh dedicated Pi only**, first verify no previous proxy, listener on 80/443/8765, or existing Trimlight installation. If another application is using these ports stop and investigate. Mask Debian's stock Caddy units before installing Caddy to prevent a default public listener. Do not disable an existing proxy on a shared host.

```sh
hostname
ip -4 -br address
timedatectl
df -h /var/lib
sudo ss -ltnp
sudo systemctl mask caddy.service caddy-api.service
sudo apt-get update
sudo apt-get install -y caddy avahi-daemon
sudo systemctl enable --now avahi-daemon
sudo ss -ltnp
```

Confirm the stock proxy is not listening on ports 80 or 443. For installation and future upgrades, choose the exact newly downloaded filename. Run these commands in the Pi SSH shell. Keep each extracted tree for rollback.

```sh
cd ~/trimlight-inbox
ls trimlight-pi-*.tar.gz
read -r -p 'Exact tar.gz filename: ' pkg
sha256sum -c "$pkg.sha256" && tar xzf "$pkg" && sudo sh "${pkg%.tar.gz}/deploy/pi/install.sh"
```

Require “Installed” or “Already installed”. Application code is root-owned under /opt/trimlight-v2/releases/COMMIT. The current link selects the virtual environment. All Python wheels are bundled. The services are stopped on first install. No secrets, enrollment or commands are generated for Edge. Repeating the identical installation verifies the package without restarting a running server.

## 2 · Cold transfer of your existing live household

On Windows resolve any uncertain commands, check native rules and make a note of mode and schedule times. Sign out and stop the Windows app using Ctrl+C. Keep it stopped from this point. Keep the full original Windows household intact. Do not transfer the database, Credential Manager contents, lock files, practice store or the whole data folder.

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Household
$backup = "$HOME\Trimlight-V2-Live\pi-$(Get-Date -Format yyyyMMdd-HHmmss).json"
& .\.venv\Scripts\python.exe -E -s -B -m v2.desktop backup $backup
if ($LASTEXITCODE) { throw 'Resolve backup failure first' }
Get-FileHash -Algorithm SHA256 $backup
ssh trimlight 'umask 077; mkdir -m 700 ~/trimlight-transfer'
if ($LASTEXITCODE) { throw 'Check for an existing transfer before proceeding' }
scp $backup trimlight:trimlight-transfer/windows.json
if ($LASTEXITCODE) { throw 'Transfer failed' }
ssh trimlight
```

Pi, compare the printed digest with Windows before importing:

```sh
cd ~/trimlight-transfer
chmod 600 windows.json
sha256sum windows.json
sudo trimlight restore-test < windows.json
sudo trimlight import < windows.json
sudo trimlight check
```

The rehearsal uses a disposable database. Import refuses a nonempty destination, a practice archive, bad checksum, invalid records, unknown schema or pending commands. Check counts including 18 zones and 387 bulbs, member and preset totals, photo and schedule counts. The restore compares all persisted fields and runs SQLite integrity checks. Verify favorites, private ownership, grouped effects, photo paths, account roles and the enabled flags against Windows during observation. No automatic synchronization occurs.

Only the verified logical household crosses platforms. Login hashes, family live grants, history and the archived library are retained. Sessions rotate. Controller selection, approval, prior manual and scheduler cursors, simulated/current playback, discovery and native caches are invalidated. The source fingerprint remains a constraint against selecting a different controller. Native definitions are reread from Edge. Browser-only photos, old backup folders, Windows paths outside the logical household and secrets are not transferred. Keep any originals. Treat archives as private, signed-in household data including password hashes. Checksums detect damage, not authorship. After verification remove the private transfer copy from the inbox or keep it under restricted access.

## 3 · Masked enrollment and observation

In a private interactive SSH session (no transcript, screen sharing or recorded terminal), as ericee:

```sh
sudo trimlight enroll
sudo trimlight observe
sudo trimlight health
sudo systemctl status trimlight-v2 trimlight-https --no-pager
```

Enter Client ID and Client Secret only at the two hidden prompts. No secrets belong in the shell, proxy, archive or browser. Enrollment uses systemd-creds with the host key and installs encrypted material atomically under /etc/credstore.encrypted/trimlight-v2. Only the backend unit receives decrypted Edge credentials. Replacement uses the same commands and stops service first. If the host key is lost, re-enroll. No plaintext fallback. Host encryption does not protect against root or theft of an unencrypted disk with its host key. Secure the SSD and restrict sudo.

Use **https://trimlight.local** or **https://192.168.22.63** on the same Pi, at the same time. No command is needed to switch URLs. Allow a few seconds for Caddy to issue certificates. Health checks verify both TLS names against the existing household root without contacting Edge. They bypass name resolution. If only the name fails on a client, check avahi-daemon, multicast and guest isolation.

Sign in separately at each address with the same household account. Each has a host-only secure cookie, session, and CSRF token. Signing out on one leaves the other signed in. Refresh before taking over from another screen. Earlier releases selected just one TLS site and one allowed origin. The legacy address argument to observe is still accepted but both URLs now work. Calling observe restarts the service in read-only mode.

Neither the hostname nor the IP should be forwarded through your router. Do not use public DNS, a tunnel, HTTP or port 8765. Only clients on 192.168.22.0/24 should be able to reach the private IPv4 TLS listener. Isolate guests and do not NAT other networks into this subnet.

## 4 · Household certificate trust

Caddy renews the short-lived server certificate under its local authority. Export **only the public root** using the trusted SSH session:

```sh
umask 077
sudo trimlight certificate | openssl x509 -outform DER -out ~/trimlight-home.cer
sha256sum ~/trimlight-home.cer
```

On Windows:

```powershell
scp trimlight:trimlight-home.cer "$HOME\Downloads\trimlight-home.cer"
Get-FileHash "$HOME\Downloads\trimlight-home.cer" -Algorithm SHA256
```

Compare that hash with the trusted SSH output. Only after an exact match, install for the current Windows user:

```powershell
Import-Certificate -FilePath "$HOME\Downloads\trimlight-home.cer" -CertStoreLocation Cert:\CurrentUser\Root
```

- Windows Chrome and Edge normally use this trust store. Firefox may need a separate Authorities import or enterprise roots enabled.
- Transfer the verified .cer privately by USB or a trusted device transfer. On Android search Settings for **Install a certificate → CA certificate**, choose the file and confirm with the device PIN. Samsung menu names vary. Some apps ignore user roots. Use a browser that honors them.
- On iPhone or iPad open the verified certificate, install the downloaded profile in Settings → General → VPN & Device Management, then enable full trust in General → About → Certificate Trust Settings. Use Safari. Managed devices may prohibit this.
- Confirm a clean HTTPS connection without clicking through a warning. Sign in individually. Add to Home Screen from the browser menu or Safari Share sheet. Never distribute the private CA key. An installed CA can vouch for other domains too. Protect the Pi and remove trust from every device after compromise, decommissioning or CA replacement. Leaf renewal requires no phone action. A rebuilt CA requires a new verified root distribution.

## 5 · Supervised cutover

1. Use the chosen HTTPS URL. Check **LIVE · read only** with the existing admin login. Compare accounts, groups, 18 areas, 387 bulbs, favorites, photo paths and enabled/disabled rules before controller selection.
2. Settings → Controller and automation safety → Find controllers. Select only your own matching controller. Review state. Check name, fingerprint suffix, firmware and port ranges against Windows. Port capacity is not proof of bulb layout. Confirm **Verify controller and layout** only after checking the installation. Missing or inconsistent state is a stop condition.
3. Record the native mode, enabled daily count and calendar entries. Keep the Windows instance stopped, close other writers and disable unattended Windows startup if configured. No cross-host lock exists. Recheck that there are no pending outcomes.
4. In SSH run `sudo trimlight control`, read the warning and type `WINDOWS STOPPED` only if true. Check `sudo trimlight health`. This grants manual operation to approved accounts. It never takes schedule ownership. On reboot the chosen service mode persists. Without explicit Pi authority a fresh controller review is required.
5. Sign in again and **Review controller**. Confirm one supervised transition to Manual if needed. The prior effect may turn on. Separately activate one supported design such as CandyCane. Check readback and actual lights. Check one authorized family account, confirm access restrictions, then return explicitly to the desired mode (Native Timer for native rules). Recheck daily and calendar counts. The command guard compares complete native schedule structures. Counts alone cannot prove equality. For a full independent comparison use your read-only diagnostic snapshots before/after. Never change native schedules to make a test pass.
6. Reboot only when safe with no pending command. Check health, sign in, review state and confirm no unintended playback. Test a phone on trusted Wi-Fi and deny access from outside the subnet. On an uncertain outcome, never replay automatically. Inspect actual lights, have an administrator review and reconcile. Do not move a pending intent to another host to clear it. No claim of native app repair.

Operational commands on the Pi:

```sh
sudo trimlight health
sudo systemctl list-timers trimlight-backup.timer
sudo journalctl -u trimlight-v2 -u trimlight-https -u trimlight-backup -n 60 --no-pager
sudo systemctl restart trimlight-v2
sudo trimlight stop
```

Use these independently. Restart signs everyone out. Stop disables the lighting server across reboot and resets startup to observation, leaving backups enabled. Neither changes physical mode. Use observe again to start. If startup repeatedly fails, inspect local logs privately, confirm time/address, available disk, credentials and installed revision, fix the problem and use `sudo systemctl reset-failed trimlight-v2 trimlight-https` before starting observation. Never paste private journals, archives or proxy configuration into support chats.

## 6 · Backups and disaster recovery

The systemd timer runs at 03:15 local time with up to five minutes jitter, including a catch-up after downtime. It runs without controller credentials or a network. Default retention is the most recent 14 successful daily snapshots. Manual, portable and pre-upgrade files are separate and not pruned. Watch disk space and check timer failures. Set a daily count of 1–365, for example:

```sh
echo KEEP=30 | sudo tee /etc/trimlight-v2/retention
sudo systemctl start trimlight-backup.service
sudo journalctl -u trimlight-backup -n 10 --no-pager
sudo trimlight backup
sudo ls -lt /var/lib/trimlight-v2/snapshots
```

A local SSD backup cannot protect against SSD or Pi loss. Keep encrypted off-device copies and periodically test restore. On the Pi, with no pending commands, create an export for disaster recovery or return to Windows. This creates a new private file rather than overwriting an earlier export.

```sh
umask 077
snapshot=$(sudo trimlight portable) &&
out=$(mktemp "$HOME/trimlight-export-XXXXXXXX.json") &&
sudo -u trimlight-v2 cat "$snapshot" > "$out" &&
sudo trimlight restore-test < "$out" &&
sha256sum "$out"
```

Check the counts. The rehearsal uses a separate temporary private database and does not switch the running household. Never transport an unresolved write to clear it. Keep the printed basename and SHA256. On Windows in PowerShell:

```powershell
$file = Read-Host 'Exact trimlight-export-XXXXXXXX.json basename'
if ($file -notmatch '^trimlight-export-[A-Za-z0-9]{8}\.json$') { throw 'Check filename' }
$copy = Join-Path $HOME $file
if (Test-Path $copy) { throw 'Choose a fresh destination' }
scp "trimlight:$file" $copy
if ($LASTEXITCODE) { throw 'Transfer failed' }
if ((Get-FileHash -Algorithm SHA256 $copy).Hash -ne (Read-Host 'SHA256 printed by the Pi').Trim()) { throw 'Hash mismatch' }
```

Protect the result with disk encryption and a restricted account. Clean up the transfer copies after verification. A portable copy excludes Edge credentials and cannot restore the Pi certificate authority. A new Pi needs fresh enrollment and distribution of its own CA. Keep the release package independently of temporary Actions storage.

**Pi recovery:** For a new SSD install the package and use the import steps with the trusted portable archive. To recover on the same Pi, first stop all writers and resolve any uncertainty, retain a copy of the current data, and use the following in the directory containing the chosen verified transfer. This leaves the original edge folder available for investigation.

```sh
read -r -p 'Verified private backup path: ' file
sudo trimlight restore-test < "$file"
```

Only after checking the results and accepting loss of edits since the snapshot:

```sh
sudo trimlight stop &&
sudo systemctl stop trimlight-backup.timer trimlight-backup.service &&
sudo mv -T /var/lib/trimlight-v2/edge "/var/lib/trimlight-v2/previous-$(date +%s)" &&
sudo trimlight import < "$file"
```

If any step fails keep the saved directories, do not run control. Review permissions and accounts again. Repeat enrollment if required, then observation, identity verification and explicit cutover. An older backup restores older passwords and permissions. Change or revoke them before granting household access.

**Windows fallback:** If you need the latest Pi edits, first stop family use, resolve pending work, run `sudo trimlight stop`, then export the final portable copy and transfer it as above. If the Pi has failed, isolate it so it cannot restart while Windows controls the lights. Use a fresh Windows directory in a private PowerShell window. The old desktop shortcut always targets the old database.

```powershell
Set-Location C:\TrimlightDev\Trimlight-V2-Household
$copy = Read-Host 'Full verified portable JSON path'
$dest = "$HOME\Trimlight-V2-Recovered"
if (Test-Path $dest) { throw 'Use an empty recovery destination' }
$py = '.\.venv\Scripts\python.exe'
& $py -B -m v2 restore-household --mode observe --root $dest --archive $copy
if ($LASTEXITCODE) { throw 'Restore failed. Stop.' }
& $py -B -m v2 serve --mode observe --root $dest
```

Use http://127.0.0.1:8765 locally, with your existing Windows vault entry or fresh Windows enrollment. Verify the controller and wiring again. Only when the Pi is stopped, close observation and deliberately use the same serve command with `--mode control`. If no Pi edits need saving, the original untouched Windows installation is an alternative after stopping the Pi. Do not run both.

### House photographs

Settings → House photographs supports 15 shared views. Swipe the thumbnail row to choose a view. Each view has its own paths, even for the same area. Administrators can select a new file and choose Map new photograph, edit View name or paths, or select a replacement. Check alignment after every replacement, including crops and rotations. Save photograph and paths commits the edit. Save before moving a view earlier or later. Removal deletes that view and its paths after confirmation. At capacity, replace a view or remove one before adding another.

The browser accepts JPEG, PNG or WebP up to 12 MiB, scales to 1600 pixels on the longest side and submits one JPEG at a time (2 MiB maximum after conversion). The server retains its 1920 pixel bound. Only the selected photo and small thumbnails are normally transferred. Visible legacy thumbnails can require an initial full read until an administrator saves that view. Archives now accept 80 MiB to accommodate base64 images and mappings. Check SSD space for retained backups. SQLite still stores the household as one document, so large collections increase host memory and disk work. Use a matching or newer Windows build for recovery.

## 7 · Upgrade and rollback

Record the active release with `readlink /opt/trimlight-v2/current`. Check health, resolve pending work and take an off-device backup first. Inform other users and stop new commands. Follow section 1 with the new reviewed checksum and filename, skipping OS setup. Versioned code and offline wheels are staged separately. On a change of version, the installer disables both services, stops the backup timer, creates a verified upgrade backup with the outgoing software, and requires the incoming code to validate the database before switching the current symlink. It leaves controller service stopped in observation configuration. Check `sudo trimlight check`, then `sudo trimlight observe`, health and controller review. Repeat explicit manual cutover. No native mode or scheduling changes are performed by the installer.

To roll back code, repeat section 1 with the saved previous tarball and checksum. Do not manually point old code at an incompatible database. An unknown schema or failed backup stops the operation. Check the current link, logs and timer state. If the link did not change, start observation with the current compatible version and re-enable the timer with `sudo systemctl enable --now trimlight-backup.timer`. If data rollback is necessary, use the previous version's compatible pre-upgrade snapshot and isolated recovery procedure. Keep the failed database and all newer backups.

## Deployment review and limits

The previous 90ec8ae release supports at most four views and 32 MiB per archive. Test rollback before adding views. Never delete data to force a downgrade. If newer changes are incompatible, stay on this release and keep both backups. For compatible data use the already installed trusted release directory as the installer source. This selects the earlier IP-only deployment if the runtime was originally IP-based. Explicitly select the IP when starting old observation.

```sh
old=/opt/trimlight-v2/releases/90ec8ae707c3a3a9a85aa400ed3141bf2f0ca7dd
sudo trimlight backup && sudo sh "$old/deploy/pi/install.sh" &&
  sudo trimlight check && sudo trimlight observe 192.168.22.63
```

Verify health and review before manual cutover. The installer never removes the existing TLS directory. Compare the public root fingerprint before and after the upgrade with `sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256`. Stop on any change.

The Windows lighting logic and native controller write formats are unchanged. Only Pi control mode can run approved physical schedules. The gateway is a separate identity, has no Edge credential and supplies a private marker to a loopback-only backend. Exact HTTPS origins, secure host cookies, CSRF and authorization remain enforced. Background backup jobs have no network access. Root, the service account and users with filesystem or sudo access remain trusted. Same-host process locking does not coordinate the vendor app or a second host. Health checks are on demand. There is no external outage notification.

CI exercises real ARM64 Debian containers and Windows with synthetic households, a local TLS test backend and simulated service management. It does not prove PID 1 startup, reboot, mDNS, firewall behavior, mobile trust enrollment, actual device readback or your data. Test those items before relying on the Pi. Leave schedules paused until owner acceptance of the handoff below.

## Upgrade and acceptance from 92d8289

Use local SSH. Keep Windows and other lighting writers stopped. Never share backups, credentials or private controller details. No Tailscale setup, enrollment, household import, certificate replacement or physical change is part of this upgrade.

1. Resolve pending commands. If updating again later, pause Pi automation first. Arrange manual Off coverage during maintenance. Check disk space, counts, release and certificate fingerprint. Save the verified backup off the Pi following the backup section above.

```sh
readlink /opt/trimlight-v2/current
df -h /var/lib
sudo trimlight health
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
sudo trimlight backup
timedatectl show -p NTPSynchronized --value
```

2. Download the matching ARM64 artifact. Follow only the Windows transfer and Pi extraction/installer blocks in section 1. Skip fresh host configuration. Check for successful installation before proceeding.

```sh
sudo trimlight check && sudo trimlight observe
sudo trimlight health
sudo trimlight remote refresh
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
```

3. Compare counts and fingerprint. Test https://trimlight.local and https://192.168.22.63, then the existing remote URL from cellular with Tailscale connected. Use Home → Review controller and check the selected device, mode and native counts. Stop on differences. With all other writers stopped use `sudo trimlight control`, confirm WINDOWS STOPPED only if true and run `sudo trimlight health`. Sign in again and review. Schedules remain paused by default.

### Focused owner checks

- Check Home in each mode during supervised use. Switch to Manual may turn on prior lighting. Turn off can interrupt native playback. Return to Native Timer is on Home when outside Timer and Pi scheduling is paused. No saved timer is edited.
- Create → Accent lighting sets the current sequence to warm white ×1 and Black / Off ×3. Adjust both counts, brightness and wrapping right offset. At offset zero expect bulbs 1, 5, 9 through 385 lit, 97 of 387. Custom Areas restart per range unless continuous is checked (ascending selected bulbs per group). Advanced bulb edits use absolute or area-relative numbers and can override unselected areas. Restore pattern removes the selected edits. Save and reopen. Check shared and personal visibility.
- Only with owner approval, compare a static accent physically at two brightness levels, especially the last bulb and boundaries. Black uses active RGB zero with positive count, never padding. Check readback and visually confirm dark gaps. Test movement separately under supervision. Positions move with the pattern. Controller mode-specific behavior is unverified. Stop on disagreement. Preview-only designs retain their exact draft when more than 30 runs of up to 60 bulbs are needed. No independent physical animation.
- Verify Settings → Household members. Schedule switches are an optional additional grant for live family members. They cannot transfer ownership, edit windows or change an active window. Review history after changes. Refresh Home after events to see the latest readback.

### Optional physical scheduling handoff — separate owner decision

Until explicitly authorized leave the controller on its existing schedule. There is no verified live daily/calendar write or automatic restore contract here. The simulator's daily/save operation is insufficient evidence. Do not experiment with writes. If the official app is unavailable, calendar entries exist or a native rule cannot be safely restored, **stop and retain native ownership**.

1. With other writers stopped, check clock synchronization (yes), time zone, dates, weekday selection, seasonal repeats, overnight windows, priorities, solar coordinates and offsets. Review the forecast. Use shared compatible designs or reviewed native IDs. Higher priority wins and an underlying window may resume. The last window ends in Off. The forecast covers Pi events only.
2. In Schedules review then Back up native timers. This verifies a private archive under /var/lib/trimlight-v2/edge/backups including the approved controller reference, daily and calendar rows and switch state. Check Settings backups and record original enabled flags and times separately. Keep a protected copy. Only after separate physical approval and with a verified way back may the owner disable the two daily rules as needed in the official app. Never delete rules. Confirm empty calendar, both rules disabled and explicitly choose Manual or Off. Review again.
3. Approve Pi scheduling as admin only when ready to allow unattended physical writes including Off → Manual. Type PI OWNS LIGHTS. Approval verifies the backup and live state, snapshots the household and begins with future boundaries. Resume Schedule on Home explicitly applies the winning window now or Off outside a window. Pause stops future events including Off without changing playback. To return ownership, pause first, restore the recorded flags in the official app, review and explicitly Return to Native Timer. Verify the original rows and playback. No other scheduler should run concurrently.
4. Supervise a short start, family change and end. For a 17:00–23:00 window a 19:00 household change persists until 23:00 Off. Check next day's start. Verify reboot between boundaries with no immediate replay, then check the next event. Only the approved Pi instance retains ownership across ordinary restarts. Backups restore paused. A fresh controller comparison is required before every delivery. External app changes can pause execution. There is no distributed lock against an outside writer between read and send.
5. A single event under 60 seconds old may still run after restart. Multiple or stale events, failed reads, unsafe timers, clock failures and ambiguous writes pause automation. Never assume Off ran. Inspect lights, review and reconcile pending outcomes in Settings, explicitly turn off if needed and reapprove future events only after correcting the problem. Read retries are bounded. Writes are never retried. There is no offline delivery or external alert. Check the Pi clock and event history regularly.

### Rollback to 92d8289

Pause automation, resolve pending outcomes and back up again. Older code cannot validate extended drafts. Before switching, verify the current data with the older reader. Stop on any failure. Keep the newer installation and all backups intact if incompatible. Use isolated recovery of the pre-upgrade copy in that case, with explicit owner approval for any loss of subsequent edits.

```sh
old=/opt/trimlight-v2/releases/92d8289a94be2c2862dc2a707a92b1df43bc205d
sudo trimlight backup &&
cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe
```

Recheck HTTPS, remote status, certificate, data and controller before manual cutover. Code rollback does not restore native timer flags.

## Exact pattern upgrade from fadf5ee

This update does not change the household schema, enrollment, gateway, authentication or scheduling defaults. Existing saved effects are not bulk rewritten. **Do not transfer schedule ownership for this test.** Use the existing LAN SSH alias and keep the other lighting writers stopped.

1. Review pending work and pause any Pi automation before maintenance. A pending result requires physical inspection, controller review and administrator reconciliation. Do not clear it by deleting a file. Follow the backup, fingerprint and transfer steps in the 92d8289 section above using this release's two hashes from PR #12. Skip fresh installation, import, certificate and Tailscale setup.
2. Use the exact new archive from the release. From the Pi inbox the following verifies, installs and starts observation. Stop if any check fails.

```sh
cd ~/trimlight-inbox
read -r -p 'New tar.gz filename: ' pkg
sha256sum -c "$pkg.sha256" && tar xzf "$pkg" &&
sudo sh "${pkg%.tar.gz}/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe && sudo trimlight health
sudo trimlight remote refresh
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
```

3. Check both LAN URLs, approved remote address, certificate fingerprint, accounts, favorites, photos, 18 zones, 387 bulbs, preset and schedule counts. Review controller on Home and verify identity and original settings. With no other writers running, use `sudo trimlight control`, confirm WINDOWS STOPPED only if true, check health and sign in again. Review before any physical action.
4. To roll back, pause and reconcile first. Run from local SSH with a current protected backup. Use the previous verified reader before switching. Never force an incompatible downgrade. Retain newer data, backups and both release folders.

```sh
old=/opt/trimlight-v2/releases/fadf5ee0251e65d37d02c1a96251056bbff35edf
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe && sudo trimlight health
```

Recheck the gateway and household before the same explicit manual cutover. A draft saved with optimized output may report its previous segment count on older code. New drafts submitted outside the UI without the continuity field may fail old validation if the old literal encoding exceeded budget. Keep the current version and use isolated recovery if the check fails.

### Encoding findings and independent verification

The [mirrored Trimlight V2 OAuth API 1.4.0 guide](https://github.com/djmattyb206/TrimlightHomeAssistant/blob/4b4eff166d0dd43708a14fd9dfd6550d3df1ccbc/docs/Trimlight_Edge_API_Documentation%201.4.0%209262024.pdf) sections 4, 11 and 12 describe a custom effect with global movement (0–16), speed and brightness (0–255) and ordered pixels. Index 0–29, count 0–60, decimal RGB and disable are documented. The compiler emits only positive counts with disable false. RGB zero is intentional black. Section 18 combines stored effects at an interval. Section 26 describes lightning and snow overlays. Neither defines a spatial prefix, loop start, arbitrary overlay mask, nested repeat or per-output pattern. These limits apply to the supported format. They do not establish an absolute hardware limitation.

Across three sanitized captures, 23, 38 and 23 saved definitions respectively exposed only index, count, color and disable on pixels. Positive-count enabled black appeared in all three. Sanitization may omit fields. The owner visually verified a global 1+3 cycle at 25%, 50% and 100% across 387 bulbs. Captures and software tests do not establish per-port phase, moving black behavior or independent zone effects.

For a static frame the optimizer finds the shortest prefix that repeats through the installed length, allowing an incomplete final cycle. Every shorter candidate mismatches some bulb. Longer valid lists can only append to that prefix, so cannot reduce the number of constant-color runs split every 60 bulbs. Adjacent equal colors are merged before splitting. A separate cursor decoder checks generated RGB values before dimming. Tests independently enumerate all period lengths and price the runs using grouping. Movement cycles are not inferred from one still frame.

- **Accent Override Test** has warm white at 5, 9, …, 385 plus red at 2 and warm white at 3. That gives 98 lit and 289 dark. Only a one-bulb suffix matches the prefix. Red at 2 never recurs. The shortest period is 386, ending in black, then bulb 387 repeats black. Both literal and minimum encoding require 196 segments. The retained draft stays editable and previewable. No activation, publication or approximation.
- A normal 1+3 accent costs two. The same three edits explicitly repeated every 16 positions cost ten. This second design changes other bulbs and is never substituted. Use a separate variation. Older preview-only area drafts can be reopened and saved as variations when exact compression fits.
- Selected areas can mix solid colors, black and unequal patterns. The entire resulting frame must fit. Unselected design areas start dark. Live area changes instead preserve the reviewed static frame outside the selection and require global brightness 100%. No independent physical speed, brightness or movement. Tests slice one numbered sequence at synthetic boundaries. This does not imply separate port control. Keep existing approved wiring.

### Native ownership evidence

Section 4 device/get lists two daily slots and a calendar (up to 60 entries). The three captures contain two daily rows each and no observed calendar entries. Section 15 device/daily/save includes enable, effectId, repetition, times, id and currentDate. A disable appears representable, but returned fields do not establish the correct date to resend, atomicity, shadow freshness or exact rollback. Sections 16–17 describe calendar save and delete without a reversible enable switch. Never delete calendar entries to simulate pausing. A successful response or switch to Manual cannot verify ownership. Keep native scheduling unless the owner can separately restore flags via the official app as described above. For future automation require vendor confirmation and reversible testing on spare hardware with exact before/after readbacks of both collections and timed observation after restart. No new schedule requests are implemented.

### Focused owner acceptance

- First inspect the retained preset without saving. Confirm 98 lit, 289 unlit, 196 / 30 and Preview only. Try a personal copy. Restore the three positions in the copy and check 97 lit and two segments. Check a zone-relative edit against its house number.
- Optional supervised hardware test only with independent recovery available, no other writers, no timer boundary nearby and a known safe original mode/effect. In a **new** whole-house static design enter black ×1, red ×1, warm white ×1, black ×1, warm white ×1, black ×3, warm white ×1, black ×3, warm white ×1, black ×3. Use #FFE0A0 and 50% brightness. Verify ten segments. After explicit Manual selection confirm activation once. Check bulbs 1–4, 17–20, across the installed boundaries and 385–387 (black, red, warm white). Compare readback with visual output.
- Restore the original reviewed effect and mode explicitly, confirm daily and calendar state, and leave Pi automation locked. Stop on uncertain results. Review and reconcile before any further action. Do not retry a write automatically.
