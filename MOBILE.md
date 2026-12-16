# Trimlight Companion on home Wi-Fi

**Home 2.0** supports either selected devices or one explicitly approved subnet. Use [guided HTTPS setup](HOME2.md#choose-who-can-reach-the-administrator-login) and the certificate instructions below. The following manual launcher and firewall instructions are for legacy per-device access only.

Use the [Control Center launcher](CONTROL_CENTER.md#installation) for v1.0. The manual launcher instructions below remain available.

Use this guide after [Companion works on your PC](COMPANION.md), including
your reviewed controller and layout pin. The standard PC launcher still
works by itself. Mobile access is optional and lasts only while you run
the mobile launcher. It gives each approved phone full dashboard access,
including real lighting, automation and the shared local preset library.

**Use only trusted personal devices and a private home network.** This setup
requires a private IPv4 home network with a 255.255.255.0 subnet mask.
Never open a router port, use a public tunnel, disable the firewall or
bypass a certificate warning. Leave mobile access off if you cannot protect
the PC or verify the certificate. No changes to controller settings are
needed to enable access.

## Windows 11

### 1. Prepare the computer once

1. Finish any playback recovery and pause dashboard automation before stopping
   the old Companion with Ctrl+C. Stopping loses in-memory playback history.
   Keep the same PowerShell window and folder with your normal Companion
   settings. In a new terminal, follow the Windows steps in COMPANION.md
   to set the dashboard password, live flag and previously reviewed pin.
   Skip enrollment if already set up. Do not start the normal launcher.
2. Download the latest patched **Caddy 2** standard Windows build from
   [Caddy's official site](https://caddyserver.com/download). Use the
   correct processor type, usually amd64. Verify the official release
   checksum. Put the executable in a private folder named Caddy under
   your user folder and name it **caddy.exe**. Use a dedicated Windows
   login if you already use Caddy for other sites. Never run Companion
   as administrator.
3. In the Companion folder update dependencies once.

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -r requirements-companion.txt
   ```

4. Make a **new random 48-character letters-and-digits mobile password**
   with a password manager. Save it there for the PC prompt and phone.
   Keep it separate from the PC dashboard password and API keys.
5. Open **Settings → Network & internet → Wi-Fi → your home network**
   (or Ethernet). Confirm the network is your own, set the profile to
   **Private** and note the IPv4 address. On the phone open Wi-Fi settings,
   tap the connected network's info or gear icon and find its IP address.
   The first three numbers must match, for example PC 192.168.1.10 and
   phone 192.168.1.20. Use your real addresses. Reserve these addresses
   in your home router if possible. Address changes require a restart
   with the new values and an updated firewall rule.
6. In **Windows Defender Firewall with Advanced Security → Inbound Rules**
   select **New Rule → Custom**. Select the exact caddy.exe, TCP, local
   port **8443**. In Scope restrict local IP to the PC address and remote
   IPs to the individual phone and tablet addresses. Allow the connection
   on **Private only**. Name it **Companion home HTTPS**. Decline any
   broader app permission prompt. Never allow inbound Python, 5002 or 5003.

### 2. Start mobile access

Run this in the normal Companion PowerShell window each time.

```powershell
.\.venv\Scripts\python.exe mobile_app.py --enable-mobile --caddy "$HOME\Caddy\caddy.exe"
```

Enter the PC IPv4 address, then the approved mobile addresses separated by
spaces, then the mobile password at the hidden prompt. Leave this window
open. Copy the printed **Phone address** exactly, including **https://** and
**:8443**. The PC continues to use **http://127.0.0.1:5003/** with its
usual PC dashboard login. Both share one server. Keep the PC awake.

### 3. Trust the home certificate once

Caddy creates a private certificate authority (CA). Trusting this CA allows
it to authenticate other sites too. Protect the PC account and its Caddy
folder with private permissions and disk encryption. Use a trusted cable
or authenticated local transfer. **Only transfer root.crt**. Never transfer
a .key file, the whole Caddy folder or a certificate from an unverified site.

In a second PowerShell window locate the public certificate and its SHA-256
file checksum.

```powershell
$root = "$env:APPDATA\Caddy\pki\authorities\local\root.crt"
Get-FileHash $root -Algorithm SHA256
explorer.exe /select,$root
```

Verify the transferred file against that checksum before installing.
If the file is absent check the launcher and Caddy data folder. Do not
download an alternative certificate.

- **iPhone/iPad** — Open the file, allow the downloaded profile and install
  it under Settings → General → VPN & Device Management. In General →
  About → Certificate Trust Settings enable full trust for this CA only.
- **Android** — Search Settings for **Install a certificate**. Choose
  **CA certificate**, select the verified file and confirm. Names vary.
  Managed phones can prohibit private CAs. Respect that restriction.

### 4. Use the dashboard

1. Join the same home Wi-Fi. Open the printed HTTPS phone address in
   Safari or Chrome. Stop if there is any certificate or privacy warning.
2. Enter the mobile password. Sign-in forms expire after five minutes.
   Reload for a fresh form. Five failed passwords in one minute temporarily
   block new logins. Each signed-in browser expires after 30 minutes even
   while open. Reload to sign in again.
3. Select **Discover controllers** and **Connect read-only** if needed.
   If already connected choose **Review current state**. Check the intended
   controller, mode and daily rule count. The amber Live controller panel
   changes physical lights after confirmation. The teal Offline simulation
   section previews locally. Local library edits are shared.
4. Choose **Activate on lights** for a saved preset, or open **Physical
   zones**, check zones, pick colors and apply. Confirm only intended
   actions. Follow [the recovery guide](COMPANION.md#continue-after-a-delayed-or-uncertain-command)
   after an uncertain result. Never blindly repeat a write.
5. Add the root address to your home screen with **Share → Add to Home
   Screen** in Safari or **⋮ → Add to Home screen** in Chrome. Open the
   shortcut and sign in again if prompted. No password belongs in the URL.

If another screen changes playback, review again before sending. Reload
when the connection session changes. **Sign out** ends only this browser's
mobile session. **Disconnect to simulator** disconnects everyone and clears
the playback snapshot after confirmation. Signing out or closing a screen
does not stop automation or cancel commands already in flight.

### 5. Disable access

Use Sign out. Pause automation and resolve playback recovery first if needed.
Press Ctrl+C in the launch window. Confirm the phone address stops working.
Disable the **Companion home HTTPS** firewall rule. Use the original
`companion_app.py` for PC-only control. If retiring access, remove the CA
profile/trust from every device. If a phone is lost, stop the launcher,
choose a fresh password, remove its IP from the firewall and restart without
that phone. If a CA key is compromised remove trust immediately.

If the phone cannot connect, check the two IP addresses, router guest
isolation, the Private firewall rule, the PC sleep setting, certificate
trust and port 8443. A guest network may deliberately isolate devices.
Do not weaken network isolation. If the proxy exits, check that no other
Companion or Caddy instance owns either port.

## Raspberry Pi OS and future access

Use the Linux virtual environment, dedicated unprivileged user, trusted
pins and private directories in COMPANION.md. Install current standard
Caddy 2 for the Pi architecture from the official repository. Disable any
separate default Caddy site/service before using this dedicated host. Allow
only the approved mobile IPs to TCP 8443 on the home interface, deny other
inbound access to Companion and keep 5003 on loopback. Use a private home
directory and run as the Companion user, with the same environment as the
desktop launcher.

```bash
umask 077
.venv/bin/python mobile_app.py --enable-mobile --caddy /usr/bin/caddy
```

Use the same phone setup. The public CA file defaults to
`~/.local/share/caddy/pki/authorities/local/root.crt` under the launching
user (or the configured XDG data directory). Verify with `sha256sum`.
Never use the service account of a public web server.

## Security boundary and verification limits

Caddy binds one RFC1918 IPv4 address and uses internal TLS, explicit client
IP filters, no HTTP redirect listener, no admin endpoint and no retry loop.
IP filters alone cannot establish identity. The loopback Waitress backend
checks a per-run proxy marker, exact authority, mobile password, expiring
server-side session, origin and session CSRF. It ignores forwarded identity
and scheme claims. Desktop Basic authentication stays on loopback. A shared
lock and generation-bound review prevent replay across clients. Physical
writes never retry automatically. Independent clients outside Companion
can still race between read and write. Keep the official app idle during
physical changes.

Testing uses synthetic credentials, an intercepted HTTPS browser and a
mocked proxy launcher. Verify actual certificate trust, approved and denied
devices, absence of a plaintext dashboard, sign-out and shutdown locally
before physical operation. A future Tailscale-only listener needs its own
private interface, ACL, TLS identity, exact origin and separate security
review. No Tailscale, Funnel, public DNS or router mapping is enabled.
