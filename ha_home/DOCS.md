# Install Trimlight Home on Home Assistant OS

This is a review build for a Raspberry Pi 5 running 64-bit Home Assistant OS. It does not install Debian, an integration, a second Home Assistant, Caddy, an MQTT broker or any automations. The app uses Supervisor's internal Ingress port only. Do not run the standalone Pi installer or expose port 8099.

## Check before starting

* Sign in from home using your **existing trusted local HTTPS address** for Home Assistant. The example in Configuration is https://192.168.22.9:8123. Replace it with the exact origin shown in the browser, including any nonstandard port, without a trailing slash or path. A local DNS name with a valid certificate also works. Do not accept certificate warnings.
* If the Pi currently offers only plain HTTP, **stop here**. Ingress authenticates users but cannot encrypt the browser connection itself. This release requires HTTPS directly on Home Assistant, without another forwarding proxy, public tunnel or remote cloud route. An existing trusted HTTPS setup avoids separate device certificates for Trimlight. This app does not change Home Assistant's TLS settings. Keep using Windows if these prerequisites are unmet.
* In Home Assistant, create a backup, download it and keep the recovery key safe. Use separate Home Assistant accounts for household members. In Settings → People → Users, open the owner account and copy the 32-character user ID, not the person or display name. Enable Advanced Mode in your profile if needed. Protect administrator accounts with MFA.
* Keep the PC and Pi on one trusted private network. The example wired address is 192.168.22.9 on 192.168.22.0/24. Reserve the host IP. Do not use guest or shared networks.

## Preserve the Windows household

1. In **each original browser profile** open Zone Manager, save views, then export the photo archive. Keep the source photographs too. Take note of every schedule and its owner and time zone. Export recurring simulator timers as disabled drafts if needed. Unsaved preview timers and playback restoration points live in memory.
2. Pause Control Center automation, review and resolve any temporary playback, then stop the Windows host and prevent it from automatically restarting. Leave the controller's Native Timer and existing Home Assistant automations unchanged. Never run two controller hosts. If another automation drives these same lights, do not arm Home automation.
3. For the packaged version open TrimlightHome.cmd with the backup option using the Windows Run box, for example enter the full quoted path to TrimlightHome.cmd followed by a space and **backup**. Choose an unused private .tlbackup file. The launcher verifies it. In an existing source checkout use the original environment and the backup and verify instructions in HOME2.md instead. Never start a new empty package to back up an old source checkout. Keep the original Windows directory, preferences and Credential Manager entries intact.
4. The archive contains current and previous library definitions, logical groups, motions, stable IDs and saved controller-specific scheduling plans. It excludes API credentials, controller approvals, Family PIN, execution journals, physical native timers, controller-owned presets and browser photos. It is checksummed, **not encrypted or signed**. Transport it privately and use only your own trusted archive.

## Install from the app store

1. Open **Settings → Apps → Install app** (on older screens, **Add-ons → Add-on Store**). Open the three-dot menu → **Repositories**.
2. Add this entire review URL, including the branch suffix.

       https://github.com/ericelfcu/TrimlightDev-Codex#feature/trimlight-control-center-v1

   Refresh the store, open **Trimlight Home** and check the version is 2.0.0-rc.2. If the client strips the branch suffix or shows a different version, stop. The default branch may not yet contain this app. This is a development branch. Review changes before updating and leave automatic updates off.
3. Select **Install**. Supervisor builds locally for aarch64 and needs outbound registry and Python package access. Leave Protection mode enabled. No host filesystem share, privileged mode, Supervisor token grant, host network or published port is needed.
4. Open **Configuration**. Check home_address and home_subnet. Set ha_origin to the address verified above. Add your administrator user ID to administrator_ids. Leave family_ids empty for administrator only, or add the user IDs of authorized family accounts. Never put passwords, PINs, API credentials or Home Assistant access tokens in these fields. Save and start. Enable **Start on boot** and **Watchdog**. Enable **Show in sidebar** if desired.
5. Select **Open Web UI**. On the first run, choose the .tlbackup file, select **Review archive** and check for **18 zones, 387 bulbs, 11 local presets** and the expected count of saved schedule rules, including disabled ones. Stop on differences or unresolved references. Review is read-only. Select **Import this household** only when correct. The app rechecks the checksum and reviewed digest, stages a restore, compares every restored record, then publishes to an unused directory. Restart **only Trimlight Home**. Repeat import into a populated installation is blocked.
6. Inspect the Preset Library, 18 wiring ranges, logical groups and Preview without connecting. In Zone Manager import the photo archive as a draft, check bulb coordinates and **Save views**. Each browser and origin has separate storage. Export any existing destination views before replacing them. Do not share the administrator browser profile with family members. A browser's local photo storage is not an authorization boundary.

## Enroll and verify

* From Control Center open **Home Assistant setup**. Only a listed HA administrator can enroll. The password fields send the controller client ID and secret to the app over the existing protected Ingress session. They are never echoed back. Do not put them in app options, support requests, logs or source files. The app stores them in a private file under /data/private. This is filesystem protection, not a hardware vault. Protect the Pi, Supervisor administrator accounts and all backups. Existing credentials and approvals cannot be overwritten through enrollment.
* After confirming the PC host is stopped, use **Read available controllers**. Match the physical controller and verify every wiring range. Stop if the name is ambiguous. Approve the matching controller, then restart the app. The app verifies identity and layout and can monitor by reading the approved controller. No lighting command is part of enrollment. Allow up to 30 seconds for monitoring. On later wiring or account changes, pause and back up first. This release requires a clean re-enrollment for a new identity or layout.
* Only after checking the connected controller, library and all saved schedules should the owner separately authorize any physical test. Verify the enabled daily rule and timer mode first. With the owner's existing enabled native timer, leave **Native Timer** in charge. Saving rules never edits the native schedule. Arming is blocked until native rules are verifiably disabled independently, mode is Off or Manual and playback is reviewed. Restart always pauses the worker. No automatic replay of missed commands.
* To enable Family access, add household users in Configuration, restart, and set a 6–12 digit PIN in Home Assistant setup. Restart again. Each approved household member signs in to their own HA account, opens the same app and enters the PIN. The administrator can use the Family link. Existing Windows PIN files do not migrate. Remove an account in Configuration and restart to revoke access. To disable Family clear family_ids. Sign out of Home Assistant when done on a shared device.

## Security and functionality compared with Windows

|Area|Managed app|Windows|
|---|---|---|
|Administrator|Direct HTTPS to HA, Supervisor session, explicit user ID and system-admin group, session-bound CSRF, 30-minute application session|Loopback login or Caddy HTTPS and separate mobile password|
|Family|Listed HA accounts plus PIN, separate routes and secure scoped cookie under Ingress|Local HTTP with optional PIN and QR|
|Networking|No host ports. Supervisor peer only. Validated origin, attached user, session cookie and direct private client chain|Private adapter approval and scoped Windows firewall|
|Controller|One shared lock, session, worker, live readback and recovery|Same controller implementation|
|Schedules|Up to 32 saved windows per controller, priority, date ranges, annual holidays, weekdays, DST, overnight, brightness, native references and Off|Same local plan format and ownership checks|
|Design|Same per-bulb simulator, animation editor, zone mapping and preview. Unsupported effects remain preview-only|Same design tools|
|Persistence|App-owned /data/private and encrypted HA backups. Browser photos separate|Private data directory, OS credential store and browser photos|
|Recovery|Start on boot, Supervisor watchdog and paused physical automation|Scheduled Task or interactive launch|

The panel must allow household users to reach the app, so panel_admin is false. That setting alone grants no app permissions. Supervisor validates the session and strips caller identity headers. The app independently checks Supervisor as the TCP peer, the direct forwarded chain, user ID and administrator group, and requires its own CSRF token on administrative writes. The HA session is the outer security boundary. Other trusted frontend code on the same HA origin can access same-origin data. Do not install untrusted frontend code. The Close button invalidates this app session. Opening the app again uses the signed-in HA session.

The integration targets the [Core 2026.1.1 Ingress proxy](https://github.com/home-assistant/core/blob/2026.1.1/homeassistant/components/hassio/ingress.py), [session creation](https://github.com/home-assistant/core/blob/2026.1.1/homeassistant/components/hassio/websocket_api.py) and [Supervisor 2026.12.2 Ingress handling](https://github.com/home-assistant/supervisor/blob/2026.12.2/supervisor/api/ingress.py). Missing trusted headers or an unexpected proxy chain fail closed. On access denied check the user ID and role, configured origin, HTTPS, local subnet and HA session. Do not bypass checks or add router forwarding.

## Backup, uninstall and rollback

Use **Home Assistant setup → Download verified archive** for portable lighting data. Separately export photos. In HA Settings → System → Backups include the app and its data in a protected, encrypted backup and keep the recovery key separately. The portable archive cannot restore secrets or approvals.

Pause automation and inspect actual playback. Stop the app and turn off Start on boot and Watchdog. Restore the app and its data from a matching HA backup using a selective restore, or uninstall just Trimlight Home and install again for a clean archive import. Uninstall may delete app data. Never restore the whole HA installation just to revert Trimlight. Remove the repository entry only after uninstall if desired. To return to Windows, keep the Pi app stopped, use the preserved matching Windows folder and settings, review state and verify schedules before arming. Do not simultaneously run two copies.

## Acceptance still required

Confirm local HTTPS, actual Supervisor headers, sidebar access from both roles, backup restore on a spare instance, startup after reboot and denial of unauthorized accounts. Check actual counts, stored photos, firmware, daily rules and readback before any supervised owner test. Container tests and synthetic Windows fixtures cannot establish real controller compatibility. No installation or hardware change is required to review this code.
