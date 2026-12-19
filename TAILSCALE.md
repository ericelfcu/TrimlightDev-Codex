# Optional private remote access

The dedicated Pi retains both LAN origins and the household CA. Remote access defaults to off. The remote endpoint uses Tailscale Serve over HTTPS, a protected Unix socket and an isolated Caddy gateway. A separate credential binds that gateway to the approved MagicDNS host. No new LAN port, second lighting process, router rule, Funnel or scheduler is needed.

## 1. Upgrade the running Pi from fe30cf8

Use the usual Windows SSH alias `trimlight` on your home LAN. Leave the Windows lighting server stopped. Finish pending commands and ask everyone to pause changes. Keep the current household and certificates. **Skip first installation, import, enrollment and certificate installation.** Use [PI.md](PI.md) section 6 to keep a protected off-device recovery copy. In the Pi shell:

```sh
readlink /opt/trimlight-v2/current
sudo trimlight health
sudo trimlight backup
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
df -h /var/lib/trimlight-v2
```

Record the fingerprint and counts. Stop on failures, pending writes or a different starting revision. Use the PowerShell block at the beginning of PI.md to verify the new download and copy it to the Pi. Use only the extraction and installer block in section 1, skipping apt setup and all fresh installation steps. The installer stops the two local services, verifies a backup, checks existing data and switches the versioned code. The optional gateway stays off. Then:

```sh
sudo trimlight check && sudo trimlight observe
sleep 10
sudo trimlight health
sudo trimlight certificate | openssl x509 -noout -fingerprint -sha256
```

Check the root fingerprint is unchanged and both addresses work. Sign in at https://trimlight.local or https://192.168.22.63 and choose **Review controller**. Confirm the existing identity, layout, household counts, photos, favorites and native timer state. Stop if anything is wrong. With other writers stopped, run `sudo trimlight control`, type `WINDOWS STOPPED` if true, then `sudo trimlight health`. Sign in again and review. No lighting command or change to native rules is needed. V2 physical automation remains locked. Test local access before starting the optional steps.

## 2. Accounts, cost and privacy

Create a private household tailnet at [Tailscale](https://login.tailscale.com/start) with an individual account through a supported identity provider. Enable MFA there. An existing tailnet administrator can instead invite you. Select the intended network when signing in. Use the [admin console](https://login.tailscale.com/admin) for administration. A free Personal offering is intended for qualifying noncommercial personal use. Count each person separately and check the current [plan terms, user and device limits](https://tailscale.com/pricing) and [Personal plan](https://tailscale.com/kb/1154/free-plans-discounts) before inviting people. Additional users, business use or advanced controls may require a different plan. Pricing pages were unavailable during development, so no fixed quota or price is assumed. There is no Trimlight requirement for a paid domain or a separate web certificate purchase.

Use a dedicated tailnet if possible. Everyone needs their own invited Tailscale identity, authorized device and separate Trimlight account. Family members should be ordinary members in Tailscale and family users in Trimlight. A Tailscale administrator is a trusted network operator. Do not share the owner's account, SSH key, app password or device authorization links.

## 3. Restrict access before connecting the Pi

In **Access controls**, save a private copy of the current policy. For a **new dedicated tailnet**, replace the default allow-all policy with the example below. Substitute the actual login identifiers before saving. For a solo installation omit the family group and its reference until the invited member exists. For an existing network review all ACLs, grants, SSH rules and node attributes first. Permissions add together. This policy cannot cancel another broad allow. Do not remove rules needed for other installations. If uncertain use a separate tailnet.

```json
{
  "groups": {
    "group:lighting-admins": ["owner@example.com"],
    "group:lighting-family": ["member@example.com"]
  },
  "tagOwners": {"tag:trimlight": ["group:lighting-admins"]},
  "grants": [
    {
      "src": ["group:lighting-admins", "group:lighting-family"],
      "dst": ["tag:trimlight"],
      "ip": ["tcp:443"]
    },
    {
      "src": ["group:lighting-admins"],
      "dst": ["tag:trimlight"],
      "ip": ["tcp:22"]
    }
  ],
  "tests": [
    {"src":"member@example.com","accept":["tag:trimlight:443"],"deny":["tag:trimlight:22","tag:trimlight:8765"]},
    {"src":"owner@example.com","accept":["tag:trimlight:443","tag:trimlight:22"],"deny":["tag:trimlight:8765"]}
  ]
}
```

Use the console policy validator. Omit the member test too for solo use. Apply the tag only to the Pi. Keep phones and computers user-owned. Do not grant Funnel capability, approve routes, enable exit nodes, advertise a subnet or turn on Tailscale SSH. No router rule is needed. In **Users → Invite users** invite each family member as a regular member and update the group with their exact login. Enable device approval in the admin console and approve only recognized devices under Machines. See [grants](https://tailscale.com/kb/1324/grants), [policy syntax](https://tailscale.com/kb/1337/acl-syntax), [tags](https://tailscale.com/kb/1068/acl-tags) and [device approval](https://tailscale.com/kb/1099/device-approval).

## 4. Install on the dedicated Pi

Use the [stable Debian Trixie repository](https://pkgs.tailscale.com/stable/#debian-trixie) on Raspberry Pi OS Lite 64-bit. If already installed, check version and existing policy/Serve configuration first. Never reset an existing configuration. In the SSH shell:

```sh
. /etc/os-release
echo "$VERSION_CODENAME"
dpkg --print-architecture
```

Proceed only for trixie and arm64. For a new installation:

```sh
(
  set -eu
  d=$(mktemp -d)
  curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg -o "$d/tailscale.gpg"
  curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list -o "$d/tailscale.list"
  sudo install -m 0644 "$d/tailscale.gpg" /usr/share/keyrings/tailscale-archive-keyring.gpg
  sudo install -m 0644 "$d/tailscale.list" /etc/apt/sources.list.d/tailscale.list
  sudo apt-get update
  sudo apt-get install tailscale
  sudo systemctl enable --now tailscaled
  tailscale version
)
```

Use the latest stable version supporting HTTPS Serve over Unix sockets. The implementation targets [v1.106.7 CLI semantics](https://github.com/tailscale/tailscale/blob/v1.106.7/cmd/tailscale/cli/serve_v2.go) and its [Serve proxy behavior](https://github.com/tailscale/tailscale/blob/v1.106.7/ipn/ipnlocal/serve.go). A version without this support cannot be substituted with a public listener.

From the admin console **DNS**, enable [MagicDNS](https://tailscale.com/kb/1081/magicdns) and [HTTPS certificates](https://tailscale.com/kb/1153/enabling-https). Certificate Transparency logs can publicly reveal the machine and tailnet DNS name. Choose neutral names first. This does not publish the application. Serve manages the publicly trusted leaf certificate and renewal. A client with a current standard trust store needs no household CA for this URL. The private CA still applies to both LAN addresses.

On the new Pi Tailscale installation:

```sh
sudo tailscale up --accept-routes=false --accept-dns=false --ssh=false
```

Open the one-time sign-in link privately on Windows. Authorize the intended machine in the correct tailnet. In **Machines**, approve the Pi and edit its ACL tags to add only **tag:trimlight**. Verify no subnet routes, exit node, Funnel or Tailscale SSH is enabled. The Pi keeps its existing DNS resolver. Client devices should use Tailscale DNS. Run:

```sh
sudo tailscale status
sudo tailscale serve status
sudo tailscale status --json --peers=false | python3 -c 'import json,sys; print(json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))'
```

Confirm the printed fully qualified hostname matches the Pi in Machines. Serve should have no existing configuration. Stop if this Pi already runs unrelated Serve or Funnel services. In the following command enter the exact hostname without https://, path, port or trailing dot.

```sh
read -r -p 'Verified Pi name ending in .ts.net: ' tsname
sudo trimlight remote on "$tsname"
sudo tailscale serve status
sudo systemctl is-active trimlight-remote.service trimlight-access.timer
sudo trimlight health
```

Confirm **tailnet only** and the Unix target. Never use Funnel. Open **Settings → Remote Access** as a Trimlight administrator. Refresh status after about a minute and copy the private URL. The browser has no command execution privileges. Changing remote access requires administrator SSH or a local console. The same login database serves all three origins with separate host-bound cookies and CSRF tokens. Log in separately on each.

## 5. Connect and test

- Windows: install [Tailscale for Windows](https://tailscale.com/download/windows), sign in through the tray icon, choose the household network, approve the device, select no exit node and use Tailscale DNS. Open the copied HTTPS URL in Edge or Chrome.
- Samsung and other Android devices: install the official Tailscale app from Google Play, sign in, accept the Android VPN prompt, approve the device and toggle Connected. Open the copied URL in Chrome. Use Add to Home screen if desired.
- iPhone and iPad: install Tailscale from the App Store, sign in and allow the VPN configuration. Approve the device and connect. Use Safari and Share → Add to Home Screen. Other VPNs or managed-device restrictions may prevent connection.
- Each user signs in to Trimlight with their own password. Use existing household live permissions. No Tailscale identity header grants application permissions.
- Administrator SSH uses existing OpenSSH, separate from Tailscale SSH. From an enrolled administrator computer in PowerShell run `ssh -o HostName=YOUR-PI.YOUR-TAILNET.ts.net trimlight` after replacing the sample name. Verify the SSH host key against the known local Pi. The existing alias provides the username and identity file. Do not disable host-key checking. Keep SSH accounts and authorized keys limited to administrators. Tailnet grants govern the VPN path only; review LAN SSH separately. Never grant household members shell accounts or sudo.

### Owner acceptance checklist

1. Verify both LAN URLs and the old CA fingerprint. Compare the existing 18 zones, 387 bulbs, current accounts, photos, mappings, approvals, schedules and favorites. Do not change lighting for this test.
2. Turn phone Wi-Fi off. With Tailscale disconnected the remote login must be inaccessible. Connect over cellular and require a trusted HTTPS page at the exact copied URL. Never bypass warnings.
3. Confirm wrong Trimlight passwords fail. Confirm a family account cannot see Remote Access, enrollment, permanent mapping or administrator actions. Verify the family identity cannot reach SSH or 8765 using the policy tests. Check an unapproved device cannot reach 443.
4. Keep local and remote sessions open together. Check the same readback, sign out remotely and confirm LAN access remains available. Check the previous URL cannot reuse that session.
5. From LAN SSH disable remote access below. Check the existing remote tab cannot refresh and LAN HTTPS remains available. Re-enable explicitly. At a safe maintenance window, check reboot recovery, existing physical mode and unchanged native rules. Verify V2 scheduling is locked. No physical command is part of this checklist.

## 6. Disable, revoke and troubleshoot

From local SSH or an administrator console:

```sh
sudo trimlight remote off
sudo trimlight health
sudo tailscale serve status
```

The gateway stops independently. In-flight writes may already have been delivered. Review before any further action. If tailscaled was offline, a stale Serve entry may remain pointed at the closed socket. After reconnection, only if that exact Trimlight-only entry remains, run `sudo tailscale serve --https=443 off`. Do not reset or remove unrelated configurations. To leave Tailscale entirely on a dedicated Pi, first confirm LAN SSH works, then use `sudo tailscale logout`, remove the machine in the console and optionally `sudo apt-get remove tailscale`. This is not needed to disable just Trimlight.

For a lost phone revoke the machine immediately in Machines, remove the person's grant or suspend their user if needed, and disable or reset their Trimlight account to revoke app sessions. Revoke identity-provider sessions and SSH keys if applicable. Use remote off from LAN for emergency containment. Review [key expiry](https://tailscale.com/kb/1028/key-expiry) in Machines. Tagged machines can have expiry disabled by default. Choose an explicit rotation policy. For an expired client sign in again. For an expired Pi use local SSH and `sudo tailscale up --force-reauth --accept-routes=false --accept-dns=false --ssh=false` on this dedicated configuration. Recheck device approval, tag and hostname before enabling. Do not remove the local recovery path.

If unavailable inspect `sudo tailscale status`, `sudo tailscale serve status`, `sudo systemctl status trimlight-remote trimlight-access.timer --no-pager` and `sudo trimlight health` locally. Verify the clock, device approval, DNS, certificates, grants, selected network, app role and sign-in. Do not share unredacted output. An offline Pi, expired key, changed DNS name, unexpected Serve configuration or stale report blocks remote access. After correcting an issue, run `sudo trimlight remote refresh` and refresh Settings. For a renamed Pi disable and explicitly approve the new name. If a lock is busy wait for maintenance to finish. Internet loss does not disable local HTTPS, though Edge cloud operations may be unavailable. No automatic retry of physical commands is added.

### Roll back to fe30cf8

Use LAN SSH, resolve pending actions, take an off-device backup and stop new commands. Disable the optional gateway and its periodic health timer before invoking the previous version's installer. The household format is unchanged.

```sh
old=/opt/trimlight-v2/releases/fe30cf86d3a81f0510db550c82455b7d656784ea
test -f "$old/deploy/pi/install.sh" &&
sudo trimlight backup &&
sudo trimlight remote off &&
sudo systemctl disable --now trimlight-access.timer &&
sudo systemctl stop trimlight-access.service &&
sudo sh "$old/deploy/pi/install.sh" &&
sudo trimlight check && sudo trimlight observe
```

Verify local health, CA fingerprint, data and controller readback, then repeat the supervised control step. If a step fails check `readlink /opt/trimlight-v2/current` before proceeding. Never delete household data to force a rollback.

## Security and test boundaries

[Serve](https://tailscale.com/kb/1312/serve) terminates private TLS. The gateway accepts only the private Unix socket under a mode 0700 runtime directory. Serve supplies the original hostname, HTTPS protocol and source address. Caddy rejects Funnel indicators and spoofed gateway headers and strips identity metadata. The loopback backend independently checks the gateway secret, permitted Tailscale address ranges, exact hostname, origin, session and roles. Local Caddy retains its own key and LAN peer check. The root status task checks the node and exact exclusive Serve config roughly every 30 seconds. Reports expire after 95 seconds. This check does not measure external certificate validity, cellular connectivity or policy correctness. Protect root, local service identities, tailscaled and the tailnet administrator account. Service recovery cannot provide continuous remote availability during outages.

Tests use mocked status and requests, real isolated Caddy processes, synthetic ARM64 households and simulated system management. They do not join a tailnet, issue public certificates or verify the owner's network, phones, real boot or physical lights.
