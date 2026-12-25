# Trimlight Household for Raspberry Pi 5

**Upgrading from e356875 or 6c292f8?** Use [Autonomous scheduling recovery](#autonomous-scheduling-recovery). This supersedes the earlier missed-start policy.

**Upgrading from e356875?** Follow [Advanced area groups](#advanced-area-groups). The matrix and household checks below apply to this release.

**Updating bd1add5?** Use [Scheduling reliability and live areas](#scheduling-reliability-and-live-areas). No new designation, enrollment or routine scheduling confirmation is required.

**Upgrading production from 2c682af?** Follow [Everyday Pi control](#everyday-pi-control). The earlier supervised procedures below are historical or optional diagnostics.

For **a3836bb** use [Scheduling verification upgrade](#scheduling-verification-upgrade). Start with the short supervised test.

For **0292e7e** use [Primary application scheduling](#primary-application-scheduling). The optional flag trials elsewhere in this guide are a separate alternative. Skip those trials for mode-based scheduling.

For **666019d** start with [Guarded scheduling upgrade](#guarded-scheduling-upgrade). Leave native timers in charge until recovery is independently proven.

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
4. In SSH run `sudo trimlight control`, read the warning and type `DESIGNATE PI` only if true. Check `sudo trimlight health`. This grants manual operation to approved accounts. It never takes schedule ownership. On reboot the chosen service mode persists. Without explicit Pi authority a fresh controller review is required.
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

3. Compare counts and fingerprint. Test https://trimlight.local and https://192.168.22.63, then the existing remote URL from cellular with Tailscale connected. Use Home → Review controller and check the selected device, mode and native counts. Stop on differences. With all other writers stopped use `sudo trimlight control`, confirm DESIGNATE PI only if true and run `sudo trimlight health`. Sign in again and review. Schedules remain paused by default.

### Focused owner checks

- Check Home in each mode during supervised use. Switch to Manual may turn on prior lighting. Turn off can interrupt native playback. Return to Native Timer is on Home when outside Timer and Pi scheduling is paused. No saved timer is edited.
- Create → Accent lighting sets the current sequence to warm white ×1 and Black / Off ×3. Adjust both counts, brightness and wrapping right offset. At offset zero expect bulbs 1, 5, 9 through 385 lit, 97 of 387. Custom Areas restart per range unless continuous is checked (ascending selected bulbs per group). Advanced bulb edits use absolute or area-relative numbers and can override unselected areas. Restore pattern removes the selected edits. Save and reopen. Check shared and personal visibility.
- Only with owner approval, compare a static accent physically at two brightness levels, especially the last bulb and boundaries. Black uses active RGB zero with positive count, never padding. Check readback and visually confirm dark gaps. Test movement separately under supervision. Positions move with the pattern. Controller mode-specific behavior is unverified. Stop on disagreement. Preview-only designs retain their exact draft when more than 30 runs of up to 60 bulbs are needed. No independent physical animation.
- Verify Settings → Household members. Schedule switches are an optional additional grant for live family members. They cannot transfer ownership, edit windows or change an active window. Review history after changes. Refresh Home after events to see the latest readback.

### Optional physical scheduling handoff — separate owner decision

Use the [guarded procedure](#guarded-scheduling-upgrade) in this version. Older builds do not have these recovery checks.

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

3. Check both LAN URLs, approved remote address, certificate fingerprint, accounts, favorites, photos, 18 zones, 387 bulbs, preset and schedule counts. Review controller on Home and verify identity and original settings. With no other writers running, use `sudo trimlight control`, confirm DESIGNATE PI only if true, check health and sign in again. Review before any physical action.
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

See [API findings](#api-findings) for the contract and physical limits.

### Focused owner acceptance

- First inspect the retained preset without saving. Confirm 98 lit, 289 unlit, 196 / 30 and Preview only. Try a personal copy. Restore the three positions in the copy and check 97 lit and two segments. Check a zone-relative edit against its house number.
- Optional supervised hardware test only with independent recovery available, no other writers, no timer boundary nearby and a known safe original mode/effect. In a **new** whole-house static design enter black ×1, red ×1, warm white ×1, black ×1, warm white ×1, black ×3, warm white ×1, black ×3, warm white ×1, black ×3. Use #FFE0A0 and 50% brightness. Verify ten segments. After explicit Manual selection confirm activation once. Check bulbs 1–4, 17–20, across the installed boundaries and 385–387 (black, red, warm white). Compare readback with visual output.
- Restore the original reviewed effect and mode explicitly, confirm daily and calendar state, and leave Pi automation locked. Stop on uncertain results. Review and reconcile before any further action. Do not retry a write automatically.

## Guarded scheduling upgrade

**Normal upgrade stops before any native write.** No reenrollment, import, network reconfiguration, certificate replacement, automatic timer change or new scheduler permission. Keep the native controller in charge at this house. Its app is unavailable and a second proven way to reverse a failed save has not been established. A JSON file by itself cannot write a slot back.

1. Keep other writers stopped, arrange manual Off coverage and choose a quiet interval. In SSH check `readlink /opt/trimlight-v2/current`, `sudo trimlight health`, `timedatectl`, `df -h /var/lib` and `sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256`. Expect 666019d, pending False, automation locked True and approved True. Resolve discrepancies before continuing. Pause app schedules first. Run `sudo trimlight backup` and follow section 6 for protected off-device copy and restore-test. Keep original data and binaries.
2. Use section 1 Windows transfer only, with the new tarball SHA from PR #12. Skip all fresh-host preparation. In SSH use the exact filename from the PR. Extract into an unused folder.

```sh
cd ~/trimlight-inbox
read -r -p 'New tar.gz filename: ' pkg
dir=$(mktemp -d) &&
sha256sum -c "$pkg.sha256" &&
tar xzf "$pkg" -C "$dir" &&
sudo sh "$dir/${pkg%.tar.gz}/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe && sudo trimlight health
```

3. Stop on any failure. Verify the fingerprint and both LAN addresses, then `sudo trimlight remote refresh` if configured. Check the approved remote address. Compare household counts, photographs, overrides, presets, favorites, schedule plan and approvals. Sign in locally and Review controller. Compare mode, identity and wiring without switching modes. To restore everyday manual access only, run `sudo trimlight control`, confirm DESIGNATE PI only when true and run `sudo trimlight health`. Sign in again and review. Refresh after changes. Do not open a native window for ordinary operation.
4. **Code rollback** requires no outstanding commands, trials, changed flags or Pi ownership. Finish J first if applicable. Close the gate, retain the current backup and use the previous verified reader. Old code cannot reconcile new native changes.

```sh
old=/opt/trimlight-v2/releases/666019d2060161bda1ff3d8cddf4fc4582c90193
sudo trimlight native-window off &&
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe && sudo trimlight health
```

Repeat step 3. Never clear a pending journal by downgrading or importing an earlier household.

## API findings

Source: [Edge OAuth API 1.4.0, sections 4–5, 15–17 and 25](https://github.com/djmattyb206/TrimlightHomeAssistant/blob/4b4eff166d0dd43708a14fd9dfd6550d3df1ccbc/docs/Trimlight_Edge_API_Documentation%201.4.0%209262024.pdf). Signed POST under /trimlight/v1/oauth/resources/ with the existing deviceId and payload envelope.

- device/get returns code, description and payload including daily (slots 0 and 1), calendar (up to 60), effects, switchState and currentDatetime. The published example includes currentDate on the read. V2 retains its working empty payload read. device/update switchState 0 Off, 1 Manual, 2 Timer is a separate physical action. A mode change proves nothing about enabled flags.
- device/daily/save example, **not a command**:

```json
{"deviceId":"<selected>","payload":{"id":1,"enable":true,"effectId":1,"repetition":1,"startTime":{"hours":10,"minutes":1},"endTime":{"hours":11,"minutes":1},"currentDate":{"month":1,"day":1}}}
```

Response example `{"code":0,"desc":"success"}` only acknowledges. No PATCH, version precondition, independent persistence receipt or atomic two-slot operation is documented. Only toggle enable, resending that entire unchanged slot. No extra fields, duplicate IDs, unknown effects or combined 200. As conservative application limits require a single matching saved ID 1–199 and integer repetition 0–3 (legacy editor subset, no new meaning inferred). The published time table's 1–24 and 1–60 conflicts with observed zero minutes and midnight. Only existing 00–23 and 00–59 values are copied without conversion. Verify this on the intended firmware. currentDate is integer month/day inside payload. The API does not specify timezone conversion. Use synchronized Pi time in the household IANA zone, require the same controller date and within 120 seconds of its local clock, and regenerate before sending. Avoid midnight, clock changes and upcoming events.
- device/calendar/save takes id, effectId, startDate/endDate (month/day), startTime/endTime (hours/minutes), returning code/desc and payload.id. device/calendar/delete removes an entry. Neither provides a reversible enable flag. Any calendar entry blocks the workflow. No calendar writes, preset edits or general-purpose restore endpoint.
- The three sanitized captures showed two daily slots, one enabled, no observed calendar entries. Redacted fields do not establish equivalence. Prior physical mode and lighting results do not validate daily writes. The [legacy editor](trimlight-web/app.py) uses month/day. Public [Java client](https://github.com/jesse-bonzo/trimlight-edge-client) calendar writes and [HA client](https://github.com/djmattyb206/TrimlightHomeAssistant) and [alternate integration](https://github.com/Michael-Civitillo/trimlight-edge-ha) read examples do not demonstrate reversible daily handoff. Cloud shadow data may be stale even on two matching reads. No interlock with another external writer is possible between check and save.

## Supervised acceptance and recovery

Use only the owner's authorized controller, preferably an isolated spare with independently proven recovery. Never a friend's device. Stop other writers. Record observed results at every stage. A–B perform reads and local backups only. **Stop after B at the current installation.** C–J require a separate owner decision, independent means of observing and restoring the device (for example a vendor-assisted verified recovery procedure), a safe test load and continuous supervision. Do not assume the official app works. A second query against the same cloud shadow is insufficient.

**A · Read.** On home Wi-Fi use https://trimlight.local as administrator in control mode. Schedules → Review controller. Check approved fingerprint, 18 zones, 387 bulbs, controller mode, firmware, selected household timezone (America/Chicago here), dates, preset numbers, repetition, both flags and times, calendar entries and read time. Compare independent diagnostic device/get. Keep Native Timer for the initial baseline. Verify `timedatectl show -p NTPSynchronized --value` says yes. Any calendar, uncertain slot, drift or wrong identity means stop.

**B · Protect.** Schedules → Back up native timers. Expand Original. Compare the displayed schedule checksum to stderr from native-export. The verified baseline includes the full private household, account hashes, controller fingerprint, wiring approval, settings digest, zone, mode, both collections and capture time. Protect it like a password. The file digest below covers the entire archive and differs from the schedule checksum.

```sh
umask 077
snapshot=$(sudo trimlight native-export) &&
out=$(mktemp "$HOME/trimlight-timers-XXXXXXXX.json") &&
sudo -u trimlight-v2 cat "$snapshot" > "$out" &&
sudo trimlight restore-test < "$out" &&
sha256sum "$out"
```

On Windows, in a private encrypted location, use the printed basename and compare SHA-256.

```powershell
$file=Read-Host 'Exact trimlight-timers-XXXXXXXX.json basename'
if ($file -notmatch '^trimlight-timers-[A-Za-z0-9]{8}\.json$' -or (Test-Path $file)) {throw 'Check destination'}
scp "trimlight:$file" .
if ($LASTEXITCODE) {throw 'Copy failed'}
Get-FileHash -Algorithm SHA256 $file
```

**C · Trial.** Only with the prerequisites above. Home → Turn off (or explicitly select Manual, which may relight a pattern). Verify visually and review. The local SSH owner opens a 15-minute window using the **schedule** checksum. No terminal command here writes to the controller.

```sh
read -r -p 'Schedule checksum: ' key
sudo trimlight native-window test "$key"
```

Type AUTHORIZE test only if ready. Refresh Schedules. Choose Review disable on one originally enabled slot. Inspect every proposed field including currentDate. Type the displayed phrase, e.g. DISABLE 0, exactly once. A trial on a disabled spare slot would instead require ENABLE and its ID. Never enable an unwanted rule. Do not leave a trial open.

**D · Verify.** Review again. Compare both daily definitions, calendar, mode, wiring and saved effects. Only one flag may differ. Check independently with vendor support or a proven independent observation method including persistence after restart on a spare. Acknowledgement and paired readback are not proof of execution.

**E · Reverse.** In the test window choose Review restoration for that slot. Check the original fields and type RESTORE followed by its ID. Review again, compare exactly and independently verify persistence. Reopen the same test window if expired. Repeat C–E separately for each originally enabled slot. An ambiguous round trip does not earn proof. Close with `sudo trimlight native-window off`. To end testing, explicitly return to Native Timer on Home and verify the original rules and actual next event. Creating a new baseline resets proofs.

**F · Handoff.** Only after successful physical acceptance on the target. Check plan dates, conflicts, priorities, next seven days, compatible shared or native actions and Off coverage. Confirm Manual or Off separately. Run `sudo trimlight native-window accepted "$key"` and type AUTHORIZE accepted only after independently verifying recovery. Refresh. Review disable, confirm and verify **one proven enabled slot at a time**. Require two disabled, calendar empty and correct mode. Review then Approve Pi scheduling and type PI OWNS LIGHTS. This approves future physical boundaries across reboot. Close the window. Closing it prevents new native saves and handoffs, it does not stop approved scheduling. Pause automation stops future events including Off without changing playback.

**G–I · Observe.** Prepare a short supervised window before approval. Check readback, visible start and end, History and Home after refresh. For 17:00 Christmas, choose another preset as a permitted family member at 19:00. Reboot between events with no command pending. Confirm the manual selection persists until 23:00 Off and next day's 17:00 start. Resume Schedule is an explicit admin command to apply the current winner now, or Off if none. Higher priority wins and the underlying window can return when the winner ends. A single boundary less than 60 seconds old may still run. Multiple or older boundaries, unsafe clocks, external changes or unavailable verification stop automation. No blind catch-up Off. Check the actual lights, manually turn off if needed once reconciled and reapprove only after correction.

**J · Return.** Pause Pi automation. Resolve pending playback in Settings. Review in Manual or Off. Reopen accepted window if needed. Restore each changed slot individually as in E. Compare both original definitions, flags and empty calendar. Close window. Home → Return to Native Timer, review then Schedules → Verify native ownership. Confirm Native Controller and observe the next actual event. If ownership was never transferred and no flags are outstanding the ordinary Home button remains sufficient.

**Stop on any discrepancy.** Close the window, preserve all copies and inspect the actual lights. For an interrupted native save use Review controller. Only with independent confirmation of the exact before or after result use Reconcile native result and type CHECKED INDEPENDENTLY. This rereads without resending. Review again. Restore known changed flags separately. An unknown outcome, unrelated drift or loss of independent access requires vendor help. Do not guess, reset, delete or replay. If just the original file is missing, compare its protected file hash first. With the app stopped and no other writers, `sudo trimlight native-reattach < "$out"` validates the matching archive and restores only the missing file. Existing files are never overwritten. Resume observation, verify and return to control as above.

**Safety review.** Checks cover stale proposals, concurrent administrators, remote versus LAN scopes, role separation, expired grant, missing backup, stale ACK, drift and interruption. Native intent is committed before delivery. Only two clean trial legs qualify. Schedules cannot resume on a pending intent. The worker never writes native configuration. History retains 500 entries, newest 50 shown. The root gate is host-local, disappears on reboot and does not replace app authentication. There is no automatic rescue if power, network or cloud service fails. This is a code and mock review, not independent physical certification.

## Editing existing presets

Open Presets → Edit. For another member's shared design use Duplicate to make a personal copy. Controller entries offer Save local copy only for exact conversions. Editing the copy never updates the native definition. Built-ins have firmware-defined colors. Adjust available parameters without inventing a palette.

- Change the color or bulb count, move a step up or down, add or remove colors, then wait for the segment count. Disabled imported segments retain their flags and lengths. Expand a named physical zone to change its base color or layer an area pattern. An existing area effect takes precedence over the base. Add group assigns a new pattern to the selected logical area's current physical ranges. Edit assigned bulbs to change coverage. Remove the original ranges when replacing an assignment. Overlapping custom ranges are rejected.
- For designer presets reopen the groups and individual bulb strip. For imported definitions new individual paints are saved as custom areas. Reopen that area to change its color or remove it to restore the original pattern. An independent animated area can make a design preview-only. Keep the original if an exact transfer is unavailable.
- Save Changes retains the identifier and schedule references, including on rename. Leave visibility unchanged to keep sharing. Save as New Preset requires a new name and creates a personal variation. In-place scheduled edits require a paused scheduler, administrator confirmation and a shared, physically supported result. Check all affected windows before reapproving. Editing does not send a physical command.

## Primary application scheduling

This path uses operating modes. It never calls daily/save, calendar/save or delete. It does not require the official app or a native schedule disable trial. Leave the advanced native flag workflow closed. Never mix the two workflows.

### Upgrade from 0292e7e

1. Check `readlink /opt/trimlight-v2/current`, `sudo trimlight health`, `timedatectl`, disk space and the certificate fingerprint. Expect 0292e7e, approved True, pending False and automation locked True. Resolve any pending commands and finish any native flag restoration first. Stop other writers. Take `sudo trimlight backup` and the tested private off-device copy in section 6. Preserve the old package. Use section 1's Windows transfer block with this release's tar hash from PR #12. Skip all fresh installation and enrollment steps.
2. In SSH install once from a clean folder. Stop on errors.

```sh
cd ~/trimlight-inbox
read -r -p 'New tar.gz filename: ' pkg
dir=$(mktemp -d) &&
sha256sum -c "$pkg.sha256" &&
tar xzf "$pkg" -C "$dir" &&
sudo sh "$dir/${pkg%.tar.gz}/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe && sudo trimlight health
```

3. Compare both LAN URLs, fingerprint, counts, users, photos, presets, schedules, favorites, mappings and wiring. Run `sudo trimlight remote refresh` for an existing remote gateway. At https://trimlight.local sign in as administrator and **Review controller**. Confirm the selected device, mode and clock. In SSH run `sudo trimlight control` and type **DESIGNATE PI** once, only with Windows and other writers stopped. Run `sudo trimlight health` and review again. This approves manual access only.
4. This designation binds to the board serial, OS machine ID, controller fingerprint and approved wiring. Missing identifiers fail closed. The same approved board can resume control after observe without retyping. Reboot normally with no shell steps. Future compatible installers using this protocol resume a running approved control service and its previously approved plan. Avoid boundaries during upgrades. Do not repeat the first-install observe step on a running authorized scheduler, as observation pauses scheduling. Check Home and history after maintenance.
5. If hardware, wiring or controller approval changes, return authority first and release the old installation. Restore only via supported private restore tools, never by swapping live database files. Reverify, designate and approve again. Reenrollment clears host approval. Administrator credential and role changes can pause schedules. The binding guards against inadvertent transfer, not a malicious root user or a cloned board identity.

### Validate modes without changing native rules

[Edge OAuth 1.4.0](https://github.com/djmattyb206/TrimlightHomeAssistant/blob/4b4eff166d0dd43708a14fd9dfd6550d3df1ccbc/docs/Trimlight_Edge_API_Documentation%201.4.0%209262024.pdf) sections 4 and 5 document switchState 0 Off, 1 Manual, 2 Timer. A Timer read can contain an effect while lights are off. These definitions and observed successful mode changes do not guarantee suppression of daily or calendar boundaries, persistence across a controller power loss, or cloud freshness. The tests model mode isolation. They cannot prove firmware behavior.

- **If native rules are present**, leave app scheduling paused. Record enabled times, current mode and flags via Review controller. Choose a safe interval with someone present. Before an existing native start, explicitly switch to Manual, select a visibly distinct known preset and observe it through the native start and stop. Review again after each boundary. On another occurrence leave the lights Off across those boundaries. Check actual bulbs and reported mode both times. Include applicable calendar events if any. Keep a manual Off option and avoid other writers. Return to Timer between tests if appropriate. No native rule edits or third-party app access are needed.
- If native lighting interrupts either test, the mode changes unexpectedly, the applicable boundaries cannot be observed or the result is unclear, **do not attest isolation**. Check vendor guidance for this firmware. The alternative is the separately guarded reversible daily-flag procedure only with proven independent recovery and no calendar entries. With an interfering calendar and no supported pause there is no safe unattended alternative in this API. Do not delete it.
- With both daily slots disabled and calendar empty, no isolation attestation is needed. Never change a flag simply to take this path.

### Supervised short schedule and daily use

1. In Schedules as local admin, confirm America/Chicago and forecast. Create two nonoverlapping windows with shared compatible actions, e.g. start in five minutes, end twelve minutes later, second start five minutes after the first ends. Avoid native boundaries during this first trial. Leave enough time for restart. Confirm no other scheduler writes. Review controller for scheduling. Confirm **Enable Application Scheduling** with ISOLATION VERIFIED only after actual observation above, or PI OWNS LIGHTS when no native events exist. This takes a verified private backup and authorizes future events, including after reboot. No immediate mode change. Native Timer may run until the first boundary.
2. Start in Native Timer. At the first boundary verify Manual then the intended pattern visually, review Home and Activity history. Verify the mode and native rules. Have an authorized family member select another preset. Observe it without periodic reapplication. Reboot the Pi between boundaries after confirming no pending command. Check the override persists, the scheduled end turns off and the next window activates. Watch its end too. Compare daily and calendar entries after the exercise. If a separate authorized action put the controller in Timer, the next approved boundary can reclaim it. No continuous enforcement or immediate takeover.
3. Pause stops future actions including Off and leaves playback alone. Resume Application Scheduling approves future boundaries again. Home's Resume Schedule explicitly applies the current winner immediately. **Return to Native Timer** relinquishes approval before attempting the mode change. Check readback and actual lights. Verify the next Pi boundary does nothing. Enable again only after explicit review. Use local HTTPS for ownership changes. Remote family access keeps its existing permissions.
4. The worker verifies the selection, wiring, unchanged native settings, stable playback across two reads, synchronized clock and freshness. A stable external playback change is adopted only at the boundary. A changing response, failed transition or changed configuration halts scheduling. Confirmed Manual precedes effect transmission. History records the intent and readback. Acknowledgement or cloud state alone cannot certify actual bulbs.
5. One unattempted event less than 60 seconds old can still run after restart. Multiple or stale events, loss of verification and uncertain writes pause automation. No automatic resend. If Off is unconfirmed inspect the lights immediately. Review and reconcile any outstanding command before intervening manually. Refresh Home, correct the cause and reapprove future events. No notification can be delivered by a powered-down Pi. There is no device-side transaction against a competing app between read and send.

### Transfer and rollback

For Windows fallback, return to Native Timer while the Pi is operational, reconcile, back up and run `sudo trimlight release`. Type RELEASE PI. Verify the Pi services are inactive and the release completed before starting Windows. Never run two writers. To return, stop Windows first and repeat observation and designation. A restored household starts paused and requires new authorization.

To downgrade only after release and with a verified current backup:

```sh
old=/opt/trimlight-v2/releases/0292e7e5b75fd1ab1364e9a074d4781aed3367c0
cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe && sudo trimlight health
```

Verify household counts, addresses, remote gateway, CA, identity and readback again. The old build uses its own WINDOWS STOPPED prompt. Never downgrade to bypass a pending command.

## Scheduling verification upgrade

### What happened on December 20

Both interactive and scheduled V2 switches used the same signed Edge POST device/update with switchState, same controller and credentials, same 12-second connection timeout and same device/get reads. Both used waits of 2, 1, 1 seconds, continuing only on completely unchanged old playback. A single read error stopped that loop. A successful interactive Manual switch can resume playback. A subsequent button press starts a separate reviewed request. The scheduled path checks two stable controller reads, verifies time and configuration ownership, then needs unchanged raw currentEffect across the switch before sending the effect (device/effect/preview or device/effect/view). It cannot treat resumed lighting as proof of the requested preset.

ACT-03 at 17:00:08 means verification after the switch failed before Laura 1 was sent. Six elapsed seconds include API time. They do not establish whether all polls ran. Old logs cannot distinguish a stale read, cloud error, invalid mode or a competing change. The native start at 17:00 is a possible contributor. The later interactive success cannot resolve that question.

The shared V2 switch sends one update. It reads up to six times after waits of 2, 1, 1, 2, 2, 2 seconds. Only unchanged previous state or transient unavailability permits another read. The 20-second verification deadline excludes write time. An in-flight read may return later and cannot authorize an effect then. Authentication failure, refusal with API error code, malformed state, unexpected mode, changed configuration or changed activation playback stop the sequence. An HTTP failure without a specific rejection code can be ambiguous. The event must still be less than a minute old before each write. ACT-02 covers mode delivery, ACT-03 mode readback, ACT-04 intervening playback, ACT-05 effect dispatch or expiry, ACT-06/07 effect readback and comparison. Activity history uses fixed labels. No write retries. A stale but consistent cloud response and a change between final read and write cannot always be detected.

### Upgrade an already designated Pi

1. Use local HTTPS. Pause scheduling well away from a boundary, verify actual lights and reconcile pending commands. Pausing cancels app Off. Keep other writers stopped. Confirm pending False and automation locked True. Keep a private off-device copy per section 6. Save your current release path and certificate fingerprint.
2. Use section 1's Windows PowerShell transfer only. Use the **tar** hash from this release. In SSH substitute the downloaded filename below. Stop on any error.

```sh
cd ~/trimlight-inbox
readlink /opt/trimlight-v2/current
sudo trimlight check && sudo trimlight health
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
sudo trimlight backup
```

After checking those results and securing the backup run

```sh
pkg=trimlight-pi-REPLACE_WITH_12_DIGIT_COMMIT.tar.gz
dir=$(mktemp -d) &&
sha256sum -c "$pkg.sha256" &&
tar xzf "$pkg" -C "$dir" &&
sudo sh "$dir/${pkg%.tar.gz}/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```

3. An active approved control service should resume with scheduling still paused. Compare the release, counts, both LAN URLs and certificate fingerprint. For an existing remote gateway run `sudo trimlight remote refresh` and check remote login. No migration, release of designation, credential entry or native rule edits. If services report stopped, use `sudo trimlight observe` then health, sign in and review before `sudo trimlight control` on the existing approved board. Stop on unexpected approval prompts.
4. Review controller for scheduling. An older already reconciled incident may still show Recovery Required because its schedule alert survived reconciliation. Check the actual lights and use **Acknowledge reviewed alert** if offered. This leaves automation paused. New reconciliation clears the associated alert and retains history. Pending commands, timer changes and configuration drift still require separate resolution.

### Supervised acceptance

- Stay present with manual control available. Use a local administrator, synchronized clocks and the correct plan timezone. Choose 15 minutes with no native start or end within five minutes on either side. All enabled daily times count. Native calendar entries, unknown times or a daylight saving transition block testing. No current app window may be active. Avoid the 17:00 and 23:00 boundaries.
- Start with verified Off. For example at 14:00 arrange a short app window for Laura 1 from 14:04 to 14:09, with no overlaps. Verify these are the next two effective events. Use an available interval and preserve existing rules. Start at least one minute ahead, run at least two minutes and finish within 14 minutes of approval.
- On Schedules choose **Review controller for scheduling**, check the forecast, then **Start supervised test** and type **SUPERVISE ONCE**. No immediate change. Do not select permanent approval. Observe Manual and Laura 1 visually, compare Activity history, optionally apply another known preset manually, then verify physical Off and automatic pause. Refresh after each event. Recheck the native rule times and flags. Remove only the temporary app rule. Explicitly return to Native Timer if desired, which may change lighting immediately.
- **Restart, pause, expiry or failure cancels remaining commands including Off.** Inspect the lights, review and reconcile before any manual fallback. Never repeat uncertain commands blindly. The test neither establishes isolation at a native boundary nor authorizes permanent operation. Keep unattended scheduling paused until the separate isolation checks above pass.

### Roll back to a3836bb

Pause and reconcile first. No active test or pending command may remain. Back up again. This selects the previous installed code without restoring old household data.

```sh
old=/opt/trimlight-v2/releases/a3836bb144950efc92c84af255ef6d945a9fee92
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```

Repeat the address, remote and data checks above. If validation fails stop and retain both releases and backups. Do not overwrite the live database.

## Everyday Pi control

### Upgrade from 2c682af

Keep the existing approved Pi running in control mode, Windows stopped and other writers idle. Use a quiet interval away from starts and stops. If scheduling is already running, a compatible restart retains it and can apply a missed effective boundary. For the first transition, pause app scheduling before maintenance if any test windows are enabled. Pausing cancels scheduled Off. Manually check actual lighting. Do not leave a supervised trial running.

In SSH check the previous version, current household counts and local HTTPS. Retain these for comparison. Resolve pending operations on the current version first in Settings by reviewing actual lighting and reconciling only if understood. Never clear the database to get past the installer.

```sh
readlink /opt/trimlight-v2/current
sudo trimlight check && sudo trimlight health
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
sudo trimlight backup
```

Keep the backup private and follow section 6 for a separate copy. Download Trimlight-Pi-aarch64.zip. Use section 1's PowerShell transfer with this release's inner tar SHA-256. After transfer run the following on the Pi, pasting the filename and tar hash from the release report. Stop on any error.

```sh
cd ~/trimlight-inbox
printf 'Package filename including .tar.gz? '
read -r pkg
printf 'Expected tar SHA-256? '
read -r hash
dir=$(mktemp -d) &&
printf '%s  %s\n' "$hash" "$pkg" | sha256sum -c - &&
tar xzf "$pkg" -C "$dir" &&
sudo sh "$dir/${pkg%.tar.gz}/deploy/pi/install.sh" &&
readlink /opt/trimlight-v2/current &&
sudo trimlight check && sudo trimlight health
```

The installer validates the package and existing state, stops services, verifies a private pre-upgrade archive by rereading it and comparing the full household, then activates the compatible release. It retains the existing SQLite database, current enabled flags, personal and shared data, records, mappings, credentials, certificates, backups, private gateway and host-bound designation. No new enrollment, restoration, designation or routine observe/control commands. If control fails to resume, stop and check the existing designation and service health. Do not transfer ownership as a workaround. An unapproved or deliberately stopped service must not be silently promoted.

Repeat the certificate and count checks. For an existing Tailscale gateway run `sudo trimlight remote refresh` and test an authorized login. Confirm both https://trimlight.local and https://192.168.22.63 work. Sessions restart. Sign in again.

### One transition for a paused household

1. Open Schedules over local HTTPS as administrator. Check timezone, existing windows and enabled flags. Remove temporary tests and retain intentional disables. If an old alert remains, use Advanced scheduling and diagnostics to review and acknowledge it only after checking the lights. Use Settings for unresolved intents.
2. Select **Use application schedules** once, or accept the first local save that starts the enabled plan. Review the whole forecast including overlapping windows before accepting. An active winner applies immediately. Existing approved running mode schedules retain authority automatically. Optional supervised windows expire separately.
3. Subsequent enabled windows run after saving. An edit to the winning time, preset, brightness or active shared preset applies now, including Off if no winner remains. Renaming a schedule or changing unrelated future windows keeps an override. Family members need live permission and a separate grant to toggle enabled flags. They cannot edit definitions. Maintenance pause, security revocation, real faults and Native Timer fallback remain distinct from an idle schedule.
4. Use Home to choose a preset directly from Off or Timer. Initial playback may be briefly visible when switching. Turn on resumes prior lighting. Current adjustments are temporary. Select Save as New Preset for an exact personal copy when possible. A manual change lasts until the next effective boundary. Area edits require known static lighting at full brightness or Off. A Timer's visible output cannot be inferred. Native patterns use returned segments. Animation timing is illustrative. Firmware-defined effects with no exposed pattern have no invented preview. Mode and speed editing requires a supported custom pattern.
5. Settings → Controller and automation safety → Use Native Timer releases application ownership. A subsequent preset activation reclaims the previously active automatic plan only with the same approval and configuration. Use the separate release procedure before moving control to Windows. Never run two writers. First-time OS provisioning, encrypted enrollment and host designation still require the trusted host administrator. Ordinary users never receive shell privileges.

### Failure analysis and diagnostics

Both paths share the same process, serialized engine, selected fingerprint, systemd credential source, signed requests, fresh HTTPS connections, 12-second timeout and strict response parser. Waitress handles interactive actions. The service's main loop checks minute boundaries. SQLite connections belong to individual locked sessions. Both use devices then device/get, device/update for switchState only when switching, readback, then one device/effect/preview or device/effect/view and effect verification. Scheduled actions also require a synchronized clock, stable two-read evidence, host/plan binding, a current winning action and no intervening native configuration change. No deliberate API difference explains the incidents.

The first ACT-03 identifies a mode-read failure before preview. The second incident has no captured stage. The old minute worker could permanently pause after an unavailable read or stale boundary and skip future Off. That is a reproducible failure mechanism. The 17:50 observation alone cannot establish whether that happened. A native boundary is not necessary for this failure. No firmware-specific equivalence is assumed.

The worker checks the current winner after reconnect or restart, avoids reapplying exact matched playback and never iterates historical commands. Transient pre-delivery failures use backoff up to five minutes, evaluated on minute ticks. A gap over 370 days, clock reversal, configuration changes or ambiguous outcomes can require intervention. The service records intent before writes. Automatic pending checks use two matching reads and at most four recovery probes per uninterrupted session. Only a known unsent effect following inconclusive mode visibility can continue after exact raw Manual verification, including another stable pair before dispatch. Contradictory evidence stops continuation. A lost write response never triggers a blind resend. If a warning remains, inspect actual lights, review and reconcile in Settings. Verify Off manually whenever a failure could have interrupted it.

For support open Settings → Recent activity → Download safe diagnostics. This exports bounded operation identifiers, timestamps and fixed stage descriptions, excluding the full activity log, household names, controller identifiers, configuration and secrets. Record the actual wall time and observed lighting separately.

The Pi has priority at application events. Native daily/calendar definitions remain unchanged. No documented atomic ownership primitive excludes another writer between read and write. Whether Manual and Off suppress every native boundary on firmware 1.17.79 still requires observation. If native interference occurs, pause automation, retain the original rule backups and seek separate approval for a supported handoff. Do not disable rules automatically.

### Short physical acceptance

Use a quiet interval outside native boundaries and stay present. Start Off and activate a known preset. Try a native preset from Timer, verify its preview when available, then adjust a custom pattern from Home. Confirm equivalent family access. Save a short window starting several minutes ahead, watch the physical start, choose another preset and verify the scheduled end turns off. During another active window change the winner and verify the immediate result. Restart the Pi well before the end with no pending action and verify approval, override and subsequent Off. Check the daily and calendar entries. Readback alone cannot establish physical success. Export diagnostics if anything differs.

### Roll back to 2c682af

Pause scheduling, resolve pending commands and verify actual lighting. Confirm the previous release is still installed. Keep the current household and a fresh backup. No destructive database restore.

```sh
old=/opt/trimlight-v2/releases/2c682af1d4c13ee3ae6501c5ce2b89051e9234b7
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```

Compare the release path, household, certificate and remote access again. The earlier version uses the earlier approval workflow. Leave scheduling paused if verification fails.

## Scheduling reliability and live areas

### December 21 findings

The scheduled start c9a0059c57 and interactive On 10d898e1e7 both reached Physical.transition. The minute worker and authenticated HTTP handler use the same serialized engine, household file lock, SQLite transaction handling, approved controller, signed device/update with switchState 1, new HTTPS connection, 12-second request timeout and mode verification. The worker additionally checks the plan, time, isolation, two stable controller reads and freshness. Going directly to a preset also checks for intervening playback changes before preview. On alone resumes playback.

At 17:00 the mode call returned without a reported API rejection. All six reads still showed Off. The preview stage was planned but never transmitted. Four later probes could not verify the intent. At 17:46 the second read showed Manual. The morning start needed no mode change. The capture cannot distinguish delayed or ignored delivery, stale cloud reads or interference near the native 17:00 rule. API acceptance and elapsed milliseconds now appear separately from playback evidence. More polling alone would not guarantee delivery.

Previously, dispatch failure cleared authority, saving also stopped worker ticks, and manual reconciliation left that flag off. That explains the interactive labels and missing Off. The export does not establish exactly how the pending intent was cleared. An intact bound production grant can now survive or recover from that flag loss. Pause and release revoke the grant. Check Home before relying on automation. A previously approved plan may resume on upgrade and apply a boundary crossed during downtime.

The worker decides the current winner at each boundary. A later opposite intent can supersede an unresolved write only with matching authorization and fresh stable evidence. Contradictory evidence blocks unsafe dispatch. Four stable prior-mode recovery pairs over at least three minutes after a mode timeout with no preview retire that start as missed. This never proves that a delayed write cannot arrive. No blind command retries. A verified delayed Manual permits continuation only after rechecking playback and the current winner. Native rules are neither modified nor disabled.

### In-place upgrade

Use a quiet period away from boundaries. Avoid concurrent changes. Download the Pi artifact for this exact commit, unzip on Windows and copy the tar.gz and matching .sha256 to ~/trimlight-inbox. In SSH check the release, counts and pending status. Stop if pending is True or backup fails. Keep the previous release installed.

```sh
readlink /opt/trimlight-v2/current
sudo trimlight check && sudo trimlight backup
```

Set pkg to the downloaded archive filename. Compare the digest with the release report as well as the sidecar.

```sh
cd ~/trimlight-inbox
pkg=trimlight-pi-REPLACE_WITH_FIRST_12_COMMIT_CHARACTERS.tar.gz
dir=$(mktemp -d) &&
sha256sum -c "$pkg.sha256" &&
tar xzf "$pkg" -C "$dir" &&
sudo sh "$dir/${pkg%.tar.gz}/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```

Confirm the running approved Pi resumed control, the counts match, and both local HTTPS addresses work. For existing Tailscale access run `sudo trimlight remote refresh` and check the remote login. If services remain stopped, stop here and inspect authorization and service health. Do not repeat enrollment. Home separates enabled windows from worker health. A missing heartbeat, missed start or unresolved Off requires checking actual lights. Download safe diagnostics from Settings → Recent activity. A disconnected browser cannot provide live warnings.

### Household check

1. While present, use an existing safe window outside a native boundary if possible. Start Off. Verify actual start and readback. Compare with the next ordinary 17:00 start and 23:00 Off. Keep a manual fallback during validation.
2. Choose an editable custom color effect. In Home → Quick controls → Individual areas select several areas, add colors or dark bulbs and lengths, then Set selected areas. Inspect the combined frame and budget before Apply combined lighting. Reset individual areas or all, then apply. Save combined preset creates a personal design without changing the source.
3. Each mapped range starts its sequence anew. Motion, speed and brightness are global. Moving colors can cross boundaries. The known API accepts one pattern, up to 30 segments of up to 60 bulbs each. No independent overlay operation has been verified. The static optimizer checks exact repeating prefixes. Local exceptions may prevent compression. Try a solid base or longer runs. Preview-only designs cannot run physically.
4. Confirm Home shows an override until the next boundary. Close browsers and verify actual Off and next day's activation. The saved design survives, the temporary adjustment expires. Record discrepancies with time and safe diagnostics.

### Rollback to bd1add5

Pause application schedules explicitly before rollback because the older release can miss Off. Confirm no pending command and keep the new backup. This switches code without restoring an older household.

```sh
old=/opt/trimlight-v2/releases/bd1add5d6f2cd56d8f3b6b4c4a08e5c38c2b40aa
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```

Verify release, household, both local addresses and remote login again. Keep a manual Off plan.

### Sunrise and sunset

In Schedules, open **Household location** as administrator. Enter decimal degrees once, with negative longitude for locations west of Greenwich. Check the displayed household timezone. Use **Save household location**. The first solar window can also set these values inline. This setting is shared by all schedules. Family responses and safe diagnostics omit the coordinates. Protect household backups.

Choose **Add window** or **Edit**. Select **Fixed Time**, **Sunrise** or **Sunset** independently for Start and End. For solar times choose **At event**, **Before** or **After** with 1–180 whole minutes. For example, use sunset 17 minutes before and sunrise 9 minutes after. Give each enabled solar window a distinct priority because overlaps change through the year. Higher priority wins. Saving a changed active window or location on an authorized Pi recalculates the current outcome immediately. Paused schedules remain subject to the existing ownership controls.

The Pi uses a local NOAA approximation rounded to the nearest minute, standard atmospheric refraction, latitude −60° through 60° and longitude −180° through 180°. No geolocation or external solar service is used. Local terrain and weather can shift visible daylight. The household timezone handles seasonal clock changes. Fixed times in a spring gap advance to the next valid minute. Repeated fixed times use the first occurrence. Solar offsets are elapsed minutes. End times earlier than the start are recalculated for the next day. Equal instants have no duration. Weekday selection belongs to the nominal start day.

Next seven days lists enabled windows by actual local start date, including overnight end dates. Upcoming effective changes reflect priority. A manual override expires at the next effective boundary. Check the forecast after location or seasonal edits, especially if solar times can cross a fixed time.

## Advanced area groups

### Update from e356875

Use a quiet period away from scheduled changes. Do not remove your existing Pi designation or enroll again. Confirm `sudo trimlight check` reports the expected household, approved controller and no pending command. Take a verified `sudo trimlight backup` and retain it separately. Stop if either check fails. Copy the verified tar.gz and matching .sha256 from the Pi artifact to ~/trimlight-inbox and substitute the actual filename.

```sh
cd ~/trimlight-inbox
pkg=trimlight-pi-FIRST12.tar.gz
dir=$(mktemp -d) &&
sha256sum -c "$pkg.sha256" &&
tar xzf "$pkg" -C "$dir" &&
sudo sh "$dir/${pkg%.tar.gz}/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```

Compare counts, approval, scheduler status, local addresses and certificate fingerprint. For existing Tailscale access use `sudo trimlight remote refresh` and verify login. A resumed approved worker can act on due events. Native rules are untouched. Keep the previous release and backup. Group-specific offsets are an additive draft field. Older releases cannot validate drafts with that field. Before any downgrade back up again and run the older version's check against the current household. If validation fails, stay on this build and keep the newer data. Never overwrite the active household with an earlier snapshot.

### Household guide

1. As administrator open Settings → Areas and shortcuts → Reusable area groups. Create up to 32 named selections. Existing shortcuts are already available. These groups select the existing mapped areas without changing wiring, ranges or photographs. Overlap between saved selections is allowed.
2. Choose Create → Custom Areas, or Edit a designer preset. Select reusable groups or individual areas. Selecting another group adds its members. For conflicts choose Move to this group or Add only unused areas. Each area has one color sequence. Reassign or remove any emptied group. Moving a group up or down changes its display order, never physical bulb order. Duplicate group copies the pattern with no assigned areas.
3. Add color steps, set bulbs per color and use Black / Off for dark positions. Group offset rotates the pattern right in addition to the overall offset. Continue across selected areas follows bulb order within each group. Otherwise each range restarts. Individual bulb edits take precedence. Save as New Preset keeps the original. Imported definitions retain their own editor with reusable group range shortcuts. Verify any existing range overlaps before saving.
4. Group selections are copied into the design. Editing or deleting a reusable group does not alter saved presets. Add supported shared presets to fixed or solar schedules as usual. Personal designs remain private. Favorites keep the same preset identity on edit.
5. Home → Quick controls → Individual areas applies temporary overrides to a custom pattern. From Off use Group lighting from Off for a dark base. Applying from Off requests Manual. A controller may briefly resume prior playback. Use Reset and then Apply to remove an override. The next effective application boundary replaces temporary adjustments. Save combined preset makes a personal copy.
6. House views automatically chooses the photograph covering the most selected areas. Choose All mapped photographs for stills of the same combined frame on each mapped view. Motion in the main preview is illustrative. No photos are sent to the controller.
7. The segment display checks the exact requested design. Expand a proposed variation for its strip, colors and count. Only Use this variation in Create changes the draft. Save separately before activation. Changing run lengths or using the first color per group changes the pattern. No suggested variation is automatically applied. Some designs have no fitting suggestion.

### Controller capability matrix

Source: [Edge OAuth API v1.4.0, 26 September 2024](https://github.com/djmattyb206/TrimlightHomeAssistant/blob/4b4eff166d0dd43708a14fd9dfd6550d3df1ccbc/docs/Trimlight_Edge_API_Documentation%201.4.0%209262024.pdf), sections 4, 10–11, 18–26 and appendices 4–5. Compared with prior sanitized field summaries for firmware 1.17.79. The original three sanitized files were unavailable for fresh parsing. The two reported December 18 controllers included saved custom modes beyond static, including 1, 5 and 6, combined IDs 1 and 6 and no reported active overlay definitions. Saved modes prove storage only. IDs above 16 observed in the friend's list are outside the documented custom preview contract.

|Capability|Documented representation|Simulator or editor|Physical evidence and limits|
|---|---|---|---|
|0 Static|One repeating pixel list|Exact RGB frame before brightness|Owner verified CandyCane and Nebraska. New group layouts need visual validation|
|1–4 Chase forward, backward, middle out, outside in|Global mode|Moves colors across boundaries|No verified boundary confinement|
|5 Stars, 6 Breath|Global mode|Keeps color positions and changes intensity|Boundary retention unverified on hardware|
|7–10 Comet and 11–14 Wave, same four directions|Global mode|Moves or alters colors across boundaries|Crossing possible. No per-area guarantee|
|15 Strobe|Global mode|No flashing preview|Physical position behavior unverified|
|16 Solid fade|Global mode|Cycles colors across the house|No guarantee of preserving positions|
|Built-ins 0–179|Category 0, firmware palette and length|No exact editable group palette|Cannot encode arbitrary group colors|
|Independent motion or speed|No field per pixel or area in custom preview|Independent tracks are simulation only|Blocked from activation and live schedules|
|Independent brightness|One global value 0–255|Legacy static intensity can be encoded into RGB|No independently controllable group dimmers|
|Combined effects, controller groups and overlays|Sequences of saved effects, sets of devices, Lightning or Snow overlays|No arbitrary layered writes|No documented localized pattern compression or per-group playback|

Custom preview accepts indices 0–29, counts up to 60, one global speed and brightness. For static output a valid repeated sequence must start with the requested frame's prefix. The shortest repeating prefix minimizes the number of capped runs because extending it cannot reduce the count. For movement, shortening the cycle can alter animation, so the compiler preserves the full requested cycle. A synthetic 387-bulb regression uses 309 bulbs of red/white triples followed by 78 blue bulbs. That needs 103 alternating runs plus two blue runs. This reproduces 105 segments without assuming the household's exact sunroom mapping. No verified alternate encoding bypasses the 30-entry limit.

### Owner acceptance

Compare the previous counts, photographs, sign-ins and solar forecast. Preview a duplicated group and check overlap resolution without activating. Try a supported static group, inspect boundaries, then test one shared motion while present. Verify that Quick changes show the expected override expiration and that the next scheduled action and Off actually occur. The automated fixtures cannot prove physical output.

## Autonomous scheduling recovery

### December 22 investigation

The three scheduled Off → Manual requests returned API acceptance in 350, 355 and 314 ms. Each had six unchanged Off reads. No effect was sent. The interactive request returned acceptance in 319 ms, verified Manual on read two and matched its effect. Scheduled Off was accepted in 305 ms and verified on the first read. The earlier 04:08 success needed no mode switch. These morning failures do not require a coincident evening timer event. No capture establishes the cause inside the cloud or firmware.

Interactive and background actions share the same controller client, signed device/update payload with switchState 1, fresh HTTPS requests, pinned identity, credentials, transaction and locks. Browser authentication gates user actions. The Pi minute loop runs independently of the browser, with additional ownership, clock, schedule and stability checks. No separate background authentication or HTTP timeout was found.

Review refreshes discovery, current playback, wiring and the native catalog. Reconcile reads again and can accept different playback on explicit administrator instruction. Neither sends lighting commands. The interactive activation was a new write. Previously, four recovery probes could retire a start as missed without attempting a correction. A 60-second delay calculated after each read could skip the next minute tick. The 06:50 operation reached that terminal path. The other two had one and two recorded probes respectively. The export cannot establish the exact intervening operator actions.

### Recovery policy

* A mode acknowledgement is not execution proof. A timed-out verification with no effect sent can qualify for correction. Two stable read pairs on separate cycles must still show the prior guarded state. The worker checks the current winner, clock, plan approval, controller, wiring, native configuration and fresh stable playback again before dispatch.
* The worker allows up to three additional absolute mode requests at nominal intervals of 2, 5 and 15 minutes from the previous attempt's minute. Connectivity, startup and verification can delay them. A matching delayed Manual transition can continue to the still-due preview without repeating Manual. An ambiguous transport failure or potentially delivered effect does not qualify for blind retransmission.
* Pending intent, correction budget and deadlines survive service restarts. A new effective boundary supersedes stale work. When Off already matches after an abandoned Manual transition, the worker can watch for the exact late transition for three further checks. There is no firmware cancellation primitive or guaranteed delivery deadline.
* A verified manual change cancels queued correction and lasts until the next effective boundary. Pausing revokes scheduled writes. An unresolved in-flight operation can temporarily block manual changes. Configuration drift, competing playback, rejected credentials or persistent failure can require intervention. Check the actual lights, especially after an unconfirmed Off. Use Settings → Recent activity → Download safe diagnostics before troubleshooting.
* Home shows worker health separately from the plan and manual override. The main loop signals systemd every 30 seconds. A five-minute watchdog and restart-on-failure cover hangs and unexpected failure, subject to systemd rate limits. A disconnected browser cannot report an outage. Use `sudo systemctl status trimlight-v2 --no-pager` if the site is unavailable.

### In-place installation and acceptance

Use the [advanced groups upgrade steps](#update-from-e356875) with this release's archive. Keep the existing household, Pi designation and certificates. Save the backup filename, check pending is False, and choose a quiet period. Never reinstall credentials or restore an old household over live data. Verify both HTTPS addresses, Tailscale, counts, prior authorization and the next event after installation. An already authorized worker may execute a due transition on restart.

Observe a normal start from Off with browsers closed. Verify actual color and subsequent Off. If a start is delayed, allow automatic review and inspect diagnostics afterward. Do not induce a controller failure. Verify one manual change persists until the next scheduled event. Do not rely on unattended Off until the physical check passes.

For rollback, pause scheduling, wait for pending work to clear, back up again, and use the original installed release directory. Run its household check first. If an older version rejects new group offsets, keep this release and preserve the newer data.

```sh
old=/opt/trimlight-v2/releases/e3568751b4e603afd83bc97888b1608c6b483ba4
sudo trimlight backup && cd "$old" &&
sudo -u trimlight-v2 ./env/bin/python -E -s -B -m v2.pi check &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight health
```
