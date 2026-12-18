# Trimlight Home 2.0 RC · installation and operations

## Windows daily use and issue #11

**One enabled native daily rule blocks physical host scheduling even when the lights are Off.** The app has no verified, approved way to disable that rule or coordinate two independent writers. Leave ownership on Native. You can still control lights manually, return to Native Timer, save local plans and project their behavior. No native schedule edits are sent.

### Start the existing household

1. Back up using the current working account and data path as described below. Keep the old program and data. Pause automation and stop the previous host before starting this one. Extract the Windows package in a separate private folder and run InstallHome.cmd there once. Use the same Windows account, including the domain. Leave existing background tasks alone and never run two hosts.
2. Double-click **StartMyHome.cmd**. On first use it takes the current TRIMLIGHT_HOME_DATA if set. Otherwise paste the full original folder path that contains .simulator-data and any .companion-plans. In your working PowerShell window, display just that path with `$env:TRIMLIGHT_HOME_DATA`. Check the displayed path and counts against your records (for this household 18 zones, 387 bulbs and 11 local presets). Type START only if correct. Matching layout alone cannot distinguish two copies of a library.
3. The shortcut remembers just the path in your private .config/trimlight-control-center/manual-home.json. It never sets up a new library. Missing data, conflicting paths and unapproved layouts stop startup. To correct a path, stop the host, move only manual-home.json aside and reopen the shortcut. TrimlightHome.cmd remains available for initial setup.
4. Keep the window open. Use your existing password prompts and type ENABLE for simultaneous HTTPS admin when prompted. Use the displayed addresses. For the reported installation, open https://192.168.22.86:8443/ for administration and http://192.168.22.86:5088/ for Family on trusted home Wi-Fi. Keep the same browser profile and origin for photos. Never enter admin secrets on Family HTTP. Do not bypass certificate warnings.

### Phone check

* Use Chrome or Safari directly, allow cookies, open one Family tab and enter your family PIN if set. Tap Refresh. If an administrator disconnected, multiple controllers match, or approval is missing, resolve that once in Control Center. If automation is armed, the administrator must pause it before Family can take control.
* Preview draws a simulated frame. **Light up** on a supported design or inside its preview requires confirmation and affects the house. If the controller lacks a readable starting effect, close Preview and explicitly use Lights on first. This resumes the last Manual effect, which may be dark. Check readback and then choose Light up. Adjust brightness in Manual. Lights off leaves the rules saved. Return to Native Timer resumes the controller routine when Native ownership and enabled rules are verified.
* After a confirmed command check both readback and the actual lights. On error, check lights and tap Refresh. Never repeat an uncertain action blindly. A stale review requires fresh confirmation. For locked playback, an administrator must review Dashboard → Playback recovery and reconcile the prior state. Report the ACT stage only. If access expires reopen the exact address and sign in again. Keep one host running on the approved network.

### Administrator schedule check

1. Review current state. Open Schedules → Weekly schedules. Select Native ownership while native rules remain enabled. Choose the local time zone, e.g. America/Chicago. Add daily 5 PM – 11 PM and select a supported preset or reviewed controller effect. Enabled includes it in the draft. Uncheck days to narrow the week. Add other windows as needed. Use different priorities for overlaps. Higher wins.
2. Simulate weekly draft to see the eight-day projection. Save local plan and review the next action. Saving leaves physical automation paused. The separate test windows and simulator timers never run the house.
3. If the official app is unavailable, ask Trimlight support for a supported independent way to disable the native rules. Until then stop here. After independent disablement, review again for zero enabled rules, Off or Manual mode, approved layout and no outstanding playback snapshot. Resolve recovery deliberately. Choose Dashboard ownership, save, then explicitly Arm. This may immediately apply an active window. Keep Windows awake. Pause stops future actions without changing current playback. Restart always requires review and rearming. If the host goes down it cannot send Off or notify a disconnected phone. Treat a disconnected page as stale.

### What was reproduced

The original preview only drew a frame and closed. It gave no direct activation choice. A missing starting effect can block a combined transition before dispatch, and generic errors hid the stage. A saved weekly plan with a native rule cannot arm. The old launcher could default to a different folder when launched outside the configured shell. Tests reproduce these conditions with synthetic data. The original phone failure and the browser-specific admin refusal have no captured request or controller trace, so their exact causes remain unknown.


This guide supersedes the separate launch instructions in the earlier guides. Use **one host per controller**. Do not run another desktop, Pi, CLI or preview server against the same installation. The integrated server reserves loopback 5003 before discovery, uses one command lock and one scheduler, and reserves the selected private address on 5088 for Family. Another host on a different computer cannot be excluded by a local port lock. Check the controller before every handoff.

## Preserve the installation first

1. In each existing administrator browser and origin, open Zone Manager, save views and export the photo archive. Keep originals and copies. HTTPS, localhost, different ports and different browser profiles have separate storage. Legacy simulator timers are in memory. Record them before stopping the old process. Where available, download each simulator draft before shutdown. The new code cannot retrieve a dead process's memory.
2. Pause automation, inspect playback and restore if needed. Stop all old hosts. Preserve the complete original folder, its private settings and the original Windows account. Keep credentials in their original OS store. Do not upload household data to Git or copy credentials into an archive.
3. Follow [Family migration](FAMILY.md#existing-windows-installation-upgrade-and-rollback). Source data normally lives beside the original code. A package normally uses the hidden .trimlight-home folder in the user's home. Check for a TRIMLIGHT_HOME_DATA override first. Use the original environment for backup and the new environment for verification. For example, from a source checkout with a private unused archive destination, run

       .\.venv\Scripts\python.exe center_backup.py backup ..\before.tlbackup
       .\.venv\Scripts\python.exe center_backup.py verify ..\before.tlbackup

   In a fresh installation run InstallHome.cmd, then dry-run the migration into an unused private directory. Substitute your own absolute paths.

       .\.venv\Scripts\python.exe center_backup.py restore C:\Private\before.tlbackup --into C:\Private\trial
       $env:TRIMLIGHT_HOME_DATA = 'C:\Private\trial'
       .\HomeAdmin.cmd

   Restore validates the versioned archive, both snapshots and plan schemas, then compares the staged records before publication. It refuses a populated target. Review in option 1 first. Compare every preset and identity, the original 18 zones and 387 bulbs if applicable, logical groups and motions. Import a verified photo archive as a draft, check coordinates and save explicitly. Export any preexisting destination views first. Verify the saved plan list per controller during authorized read-only review. Host archives exclude OS credentials, approvals, browser photos and runtime history. Keep a private cold copy of the old data directory too.
4. For rollback stop and remove the new task, separately archive later work, and return to the untouched old code, matching data and settings. New calendar rules require 2.0. Never point an older release at newer plans. Do not mix a source checkout with an empty package data root.

## Choose who can reach the administrator login

1. Stop the old host first. Run **HomeAdmin.cmd → 4** under the household owner's account. Leave the controller approvals blank to keep them. Choose **y** for administrator HTTPS. Choose your trusted Private Ethernet or Wi-Fi entry. Confirm the displayed address and detected range. Never select guest or shared Wi-Fi. The host IP should be reserved on the router.
2. **Selected devices** is the default. Press Enter and enter only the allowed device IPv4 addresses, separated by spaces. For **all devices on this one network**, type **SUBNET** instead. For example, choosing Ethernet 4 at 192.168.22.86/24 permits clients on 192.168.22.0/24 to reach https://192.168.22.86:8443/ without registering individual addresses. The detected range cannot be edited or widened. The supported range is one private IPv4 /24 through /30.
3. Supply the trusted local Caddy executable path. Check the scope summary, type **SAVE** and on Windows approve the separate HTTPS firewall prompt and elevation. The managed rule limits inbound Private TCP 8443 to that program, adapter, local address and approved peers. Do not approve blanket Python or Caddy permissions. Retire older broad or manually created rules separately. Existing rules from other software are outside Home's control. No router or public access is configured.
4. Start the host as described below. Every new device still needs verified CA trust and a separate strong administrator login. Anyone sharing the approved subnet can attempt login, even a guest or compromised device. Prefer selected devices when the LAN is shared. A subnet never grants a session, reveals credentials or changes the Family PIN or port. The Family QR remains for Family only.
5. To narrow access, stop the host and repeat option 4 using selected devices. Choose **clear** and **SAVE** to remove managed HTTPS preferences and its Windows rule. Do not remove the Family rule. Changes require restarting the host and re-enrolling background access. An interface, address, profile or prefix change requires review. Existing device lists remain device-only until explicitly changed.

For Windows background hosting remove the stopped task before changing policy and reinstall with **-Https** or **-AdminOnly**. Recheck the displayed scope before BACKGROUND. The task cannot grant subnet access itself. On Pi use option 4 under the service account, choose the active NetworkManager connection and repeat the prepare step below. Linux firewall management remains local to the administrator. Restrict inbound TCP 8443 to the selected interface, destination IP and approved source range or device list, denying other sources. Do not expose 5003. Verify login from an allowed device and denial from an isolated network before use.

## Start both screens

* Keep the original approved layout. Run HomeAdmin.cmd option 6 for household setup as needed. Skip credential replacement and enrollment for an already approved installation. Select your trusted Private Ethernet or Wi-Fi adapter. Accept only the scoped Family permission. See [FAMILY.md](FAMILY.md) for PIN, QR, shortcuts and HTTP risks. Never use a guest network.
* Follow [MOBILE.md](MOBILE.md) for Caddy verification and device trust. Use the guided option 4 above instead of the legacy manual firewall and launch steps. No purchased domain is needed. Use separate random 32–128 character administrator passwords. On Windows remember them in Credential Manager under the household account.
* Start TrimlightHome.cmd or menu 5 with the correct data root. Confirm ENABLE for HTTPS when prompted. The host may perform read-only controller discovery. Use http://127.0.0.1:5003/ on that PC with user companion. Use https://HOST:8443/ on approved administrator devices. Copy only Caddy's public root.crt via trusted transfer and verify its SHA-256 checksum. Install as a trusted CA using device settings, including full trust on iOS. Never bypass a certificate warning or transfer a private key. Protect the CA account. Mobile sessions expire after 30 minutes.
* Open Family Home from administrator navigation or scan the Family QR. The household link uses http://HOST:5088/ and an optional PIN. This traffic can be read or altered on the network. Never enter administrator credentials here. Keep the administrator URL in a separate trusted bookmark. Do not forward ports or share a controller login. Standalone desktop, preview and advanced mobile launchers remain available when the unified host is stopped.
* Changes are checked every four seconds on visible connected administrator tabs and every five seconds in Family. Controller polling runs separately. Network latency and review locks can delay refresh. Stale writes are rejected server-side. Reload after a session change. Recovery and manual controls stay locked while automation is armed.

## Background operation

**Windows 11.** Complete an interactive run and save both passwords first. Stop it. Use Windows PowerShell as the same household owner, elevated for task registration if required. Review and independently verify the script and follow local execution policy. Do not bypass policy. Run from the installation directory, replacing the example path with the verified data directory.

    .\HomeService.ps1 Install -Data 'C:\Private\trial' -Https
    .\HomeService.ps1 Status
    .\HomeService.ps1 Restart
    .\HomeService.ps1 Stop
    .\HomeService.ps1 Start
    .\HomeService.ps1 Remove

Use -AdminOnly instead for desktop and HTTPS without a Family listener or announcement. Select the trusted network explicitly. Omit both switches for desktop plus Family. Confirm the data path, device list and proxy before typing BACKGROUND. Supply your Windows account password to the Windows credential prompt, never a PIN or API key. Task Scheduler uses password logon and a limited token at boot. Passwordless accounts and policies denying batch logon may prevent installation. It ignores duplicate starts and attempts ten restarts one minute apart. A failed health check requires checking Task Scheduler history, the profile, saved vault entries and reserved address. Remove a failed registration before reinstalling. Changed paths, executable digest, administrator preferences or Family policy require fresh enrollment. Removal leaves data, firewall permissions and credentials intact. Disable Family separately in option 6 and remove the dedicated HTTPS permission when retiring.

**Raspberry Pi.** Follow [Family service preparation](FAMILY.md#raspberry-pi-service-plan) through step 3. For HTTPS, configure option 4 and add a root-only mobile password file alongside administrator and a systemd service override with LoadCredential=mobile:/etc/trimlight/mobile under [Service]. Restrict the firewall to approved local clients. As the service account in the current code directory run the following before enabling the included unit. Use admin instead of https to omit the Family listener, or local for desktop plus Family.

    .venv/bin/python home_service.py prepare /var/lib/trimlight/house https

Use systemctl enable --now trimlight-home after installing the unit and reloading systemd. Use systemctl status, restart, stop and disable --now as needed. Re-enroll after version-link or settings changes. The boot check verifies a recent heartbeat, authenticated listener challenge and live workers. Check the Family QR and actual trusted HTTPS login separately. A heartbeat cannot prove controller availability, certificate trust or visible playback.

Sleeping, disconnected or powered-off machines cannot reliably execute windows. Keep a single powered host with an accurate clock. No wake timer is installed. On a crash, review the last attempted window, controller and actual lights. Restart leaves Home automation paused and does not recover volatile playback snapshots.

## Schedule ownership

1. Review the approved controller and enabled native daily count. **If a native timer is enabled, leave Native Timer in charge.** Saving a dashboard plan never edits native rules. There is no verified native timer editor here. If the owner cannot independently disable and verify native rules using a supported controller tool, leave Home automation paused. No bypass is provided.
2. In Schedules, create up to 32 windows per controller. Select local preset, reviewed controller preset or Lights off. Static target ranges darken the remainder. Use an editable local preset for brightness override. Controller actions are pinned to the full saved definition and ID. Missing or changed definitions require review. A controller-owned preset remains read-only.
3. To copy Ella's Choice, use the simulator timer's export link then Copy simulator schedule. Select the file. Check the local name, daily 17:00–23:00 and time zone. Copies start disabled. If the old process has ended, select the existing local preset and enter those times manually. Only recurring simulator slots with a compatible local identity can transfer. Recreate one-time slots with matching first and last dates.
4. Choose an IANA zone, weekdays of window start, optional inclusive first/last dates or annual month/day range. Earlier end times cross midnight. Annual ranges may span New Year. Highest priority wins, from 0 to 99. A lower window resumes if still applicable. Give potential overlaps different priorities, including annual rules. Simulate eight days around the relevant date. A forecast is a timing projection, not a live effect test. Wall-clock gaps are skipped. A repeated hour can re-enter a window after an intervening end. Continuous occurrences are not restarted.
5. Explicitly enable chosen rules, save dashboard ownership, review and confirm Arm. The server verifies fresh state, approved wiring, unchanged plan and library, absent playback snapshot, zero enabled native daily timers and Off or Manual. This requires a separate owner action if the controller is still in Timer. A saved or enabled rule alone does not run. Check the current window and next change. At the end of all applicable windows Home turns lights off. Outside windows at initial arming it leaves the existing state alone.
6. The worker checks every 30 seconds. It reconciles the current occurrence after a temporary outage only after matching state and ownership. It skips expired windows. Unexpected changes or uncertain writes pause automation. Review first and never retry blindly. Recent attempts and results retain 32 log entries per controller, including pending checks. To return ownership, pause, save native ownership and separately review and confirm Timer. Home cannot re-enable a disabled native rule. Confirm on the controller.

## Simulator and live capability matrix

The detailed existing control index remains in FEATURE_AUDIT.md in the repository. This release uses the same library compiler and keeps physical actions separate.

|Function|Simulation and authoring|Control Center and Edge boundary|
|---|---|---|
|Local preset CRUD, favorites, tags, categories, import, export, merge, rollback|Shared library and versioned store|Local only. No device preset save, delete or sync|
|Native collection and copies|Exact local copies when representable|Read saved definitions, view verified supported entries. Unknown or partial definitions stay references|
|Static, colors, spacing, brightness and per-bulb patterns|Full preview|Validated custom preview, at most 30 lossless segments. No permanent save assumed|
|Animation catalog, motion, direction, speed, timing|Local animation and experiments|Supported built-in or compiled effects only. Catalog appearance, arbitrary timing and layered animation remain unverified|
|Zone editor, split, merge, noncontiguous groups, wiring|Local assignments, impact review, backups|Approved layout only. Static coverage where representable. No rewiring or independently animated partial zones|
|Manual bulbs, multiple areas, dim, Off, restore|Simulated states and preview snapshots|Explicit confirmations and readback. Arbitrary bulb tests stay in preview. Playback snapshots are volatile|
|Photos and coordinates|Origin-local views, verified export/import|Browser visualization only. No controller photo capability|
|Daily slots, simulated clock, eight-day projection|Preview and disabled draft transfer|Host evaluates saved windows. Native timer settings read only. No physical clock manipulation|
|Native Timer, controller discovery, diagnostics|No actual controller in preview|Authenticated administrator review, explicit mode commands, recovery and ACT diagnostics. No automatic physical retries|
|Household lighting and PIN|Isolated family previews|Limited shared actions. No plan ownership, credentials or administrative endpoints|

**Acceptance still required.** Test real Windows boot, password logon, Caddy trust on each device, scoped firewall, QR and recovery after sleep. Test Pi reboot independently. Verify the original library, photo coordinates and native rule in read-only review first. Only the owner should authorize supervised physical activation and restoration. Confirm visual results separately from API readback. Never test Home automation against an enabled native schedule.
