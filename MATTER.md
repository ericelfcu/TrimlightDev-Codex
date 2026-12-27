# Optional local Matter bridge · development build

This is an opt-in interoperability trial on an already approved, designated Pi in control mode. Keep the existing browser controls available. No Home Assistant, IFTTT, Docker runtime, public relay or port forwarding. Matter between the commissioner and bridge is local. The existing Edge client still needs its normal cloud connectivity, and Alexa speech processing may also need internet access.

## Architecture decision

We evaluated npm metadata for [Matterbridge 3.11.9](https://www.npmjs.com/package/matterbridge/v/3.11.9) (Node 22.13–22.x, 24.x or 26.x), [Matter.js 0.18.2](https://github.com/matter-js/matter.js) and the same-version @project-chip/matter.js. The first two are Apache-2.0. A plugin host adds administration and dependencies that V2 already supplies. We chose @matter/main directly, with @matter/nodejs requiring Node 20.19–20.x or >=22.13. Use a security-maintained Debian build or maintained Node 22/24 LTS. The installer accepts majors 20, 22 and 24 at those minima. Node 20 requires distributor security support. The Pi bundle includes the locked npm dependency tree with its licenses, including MIT qrcode. It excludes Node itself and all commissioning data.

Evidence is limited to software testing. On a simulated LAN a second Matter.js node discovered and commissioned the bridge with a development setup code and sent authenticated commands. This is same-stack evidence, not Alexa certification or cross-vendor testing. The Amazon documentation endpoint returned HTTP 403 from development. Check [Amazon Matter support](https://developer.amazon.com/en-US/docs/alexa/smarthome/matter-support.html) and [Amazon developer documentation](https://developer.amazon.com/en-US/docs/alexa/) before pairing. Current Alexa development registration, test VID eligibility, Echo-specific limits, routine discovery, rename/removal refresh and supported virtual-device policy remain unverified. No Amazon registration is needed for the isolated Matter.js tests. Do not assume that applies to Alexa. This is an IP bridge, not a Thread device.

Development VID 0xFFF1 and PID 0x8000 and SDK development attestation are for private tests only. A commissioner may refuse the device. Do not bypass attestation or lower network security. Before commercial distribution obtain the appropriate CSA membership, assigned vendor/product identities, production attestation chain, accredited testing, [certification](https://csa-iot.org/certification/) and DCL listing, review platform programs including Works with Alexa and trademark rules, retain all required licenses and notices, and arrange security maintenance. Neither this project nor this package conveys certification.

## Trust and behavior

The existing service owns all control, scheduler and credential state. A dedicated unprivileged trimlight-matter user has its own private storage. The only gateway is a protected Unix socket. V2 checks the kernel peer UID, installation and approving account, selected endpoint, current revision and a single-use short-lived ticket. The daemon is trusted to authenticate fabrics using Matter.js. Treat a compromise of its OS account as access to every exposed action. No browser sessions, controller credentials or personal preset catalog are sent to the daemon. The existing engine lock, operation journal and readback checks remain authoritative. A blocked command is never queued for later delivery. A client timeout can precede an Edge readback. Check Home before repeating a command.

* Exterior House Lights is a dimmable light. On resumes Manual, Off switches off, absolute level adjusts verified current Manual lighting. Turn on before dimming. Continuous dimming, transitions and toggle are unsupported. Level zero is rejected. Timer or unknown playback has no reliable on/off or level to report. No single color attribute is published for a pattern. For a solid color choose an administrator-defined RGB action (six hex digits, full brightness). There is no continuous Alexa color picker.
* Selected shared compatible presets and RGB actions are experimental On/Off Plug-in Unit endpoints. On triggers the action and the displayed state remains off. Off is inert. A controller may cache this or hide these endpoints. Do not attach safety-critical routines. Try a routine action only after discovery and successful direct tests.
* Areas and reusable groups are On/Off Lights. On paints white and Off paints black with the existing global brightness. The remaining bulbs are preserved through the area compiler. Moving, personal, unsupported or over-budget frames are refused. Mixed areas display on if any selected bulb is lit. No independent zone brightness or motion.
* One house endpoint plus at most 15 selections is a project limit. IDs persist with the preset identity or exact covered ranges until reset. Edits to a selected shared preset affect future calls. Layout changes may require reselection. Saving a new endpoint set rebuilds the node and can briefly interrupt service. Try rediscovery before re-pairing. No platform-specific dynamic endpoint guarantee.
* The daemon polls the last verified V2 playback every three seconds. This does not independently probe the controller. A physical change outside V2 can remain unknown until V2 reviews it. Calls during a transition may fail. Manual overrides expire at the next applicable scheduled boundary. No automatic scheduling permission is granted.
* Only an authenticated local HTTPS administrator can configure the bridge. Family and Tailscale sessions cannot open pairing. Every authorized administrator of a paired fabric may control exposed devices and may delegate access through Matter. Use only a trusted ecosystem. Device overlap with Alexa schedules can cause additional manual commands.

## Owner installation

Use the matching V2 Pi release first following PI.md. Back up and check for no pending operations before either restart. Verify checksums against the release report before extracting. Keep the prior release installed. The core upgrade alone leaves Matter off on a first installation. For the separate bundle use the same release suffix as the Pi tarball.

1. On the Pi use `ip -br addr` to identify the physical home interface (often eth0). This installer requires one private IPv4 subnet /16 or smaller, LAN IPv6 link-local, systemd with cgroup BPF network filtering and a trusted residential LAN. Keep phones, supported Echo and Pi on that LAN. Permit IPv6, mDNS UDP 5353 and Matter UDP 5540 on the home LAN only. Do not forward ports, bridge guest networks, advertise subnet routes or use Funnel. The unit limits interfaces and addresses to loopback, link-local, multicast, the selected subnet and IPv6 ULA. Global IPv6 source addresses are intentionally blocked. If systemd cannot enforce filtering, stop the service. Do not use it across an untrusted network.
2. Install the Debian runtime if necessary with `sudo apt update && sudo apt install --no-install-recommends nodejs`. Verify `/usr/bin/node --version`. No npm installation on the Pi.
3. In the inbox with both verified files, set rev to the first twelve characters of the installed release. Substitute the actual wired interface for eth0.

```sh
cd ~/trimlight-inbox
rev=$(basename "$(readlink -f /opt/trimlight-v2/current)" | cut -c1-12)
pkg=trimlight-matter-$rev.tar.gz
work=$(mktemp -d) &&
sha256sum -c "$pkg.sha256" &&
tar xzf "$pkg" -C "$work" &&
sudo sh "$work/trimlight-matter-$rev/install.sh" eth0 &&
sudo trimlight health
sudo systemctl is-active trimlight-v2 trimlight-matter
```

The installer restarts V2 to create its socket. Startup issues no Matter lighting commands. Existing authorized scheduling can act on due events. Confirm both local HTTPS addresses, Tailscale and scheduler status. If operation is in observe mode the socket is unavailable. The optional service automatically restarts on exit. Open local Settings → Matter and refresh after a few seconds. Service connected means polling was observed, not proof of ecosystem reachability. Download diagnostics there. No credentials, pairing payload or fabric IDs belong in support tickets.

## Pair and accept

1. Use a Matter-enabled Echo with current software and a supported Alexa app. Sign into your own account. Ensure the phone has local network permissions. Keep the Pi wired. This bridge has no BLE onboarding or Wi-Fi provisioning.
2. In Settings → Matter select a small number of shared presets, areas and optional colors. Enable and save. Open pairing for three minutes. Wait about five seconds and choose Show pairing code. Use a separate trusted display for QR or enter the code manually. Never publish screenshots of this screen.
3. In Alexa try Devices → + → Add Device → Matter (labels vary). Scan the code. If development hardware is rejected or enrollment is requested, stop and check current Amazon requirements. Do not force a connection. Pairing is only opened locally for an unpaired bridge. Commissioned administrators may use their ecosystem's supported multi-admin flow. Apple Home, Google Home and SmartThings remain untested.
4. Refresh status and verify a fabric appears. Check actual On, Off, absolute brightness after On, and browser-to-app feedback. Try a preset On and confirm it does not stay latched. Check an RGB action. Check an area in a simple static scene and verify unrelated bulbs. Confirm motion rejects partial operation. Confirm routine discovery, rename and removal if supported.
5. Confirm a 17:00 scheduled preset, 19:00 manual preset, 20:00 brightness, 23:00 scheduled Off and next-day start. Verify loss of connectivity reports uncertainty, without deliberately disrupting an important schedule. Verify reboot retains pairing and no duplicate endpoint appears. Compare physical output, V2 history and Alexa. These checks require the owner.

## Backup, reset and rollback

Use `sudo trimlight backup` for household records. A restored copy drops Matter authorization. Fabric secrets are private to /var/lib/trimlight-matter and are intentionally excluded. Prefer fresh commissioning after disaster recovery. If retaining the Pi for same-machine recovery, stop trimlight-matter and use an encrypted offline system backup preserving ownership and permissions, including that directory. Never clone a paired identity, roll back fabric counters or run two restored copies. If storage integrity or freshness is uncertain, reset and commission again. Reset in Settings revokes endpoints immediately and rotates the storage generation. Keep the daemon online to erase the prior generation. Remove the old bridge from Alexa separately.

Disable in Settings to stop new commands while keeping pairing. To remove the optional service entirely, reset first if retiring the pairing, wait for the bridge to poll, check no pending command, then run:

```sh
sudo systemctl disable --now trimlight-matter
sudo rm -f /etc/systemd/system/trimlight-v2.service.d/matter.conf /etc/systemd/system/trimlight-matter.service
sudo systemctl daemon-reload
sudo systemctl restart trimlight-v2
sudo trimlight health
```

This leaves household files, certificates and backups in place. For a core downgrade follow PI.md using the prior ac04c16 release and its own validation after disabling the bridge. Preserve the newest household if any validation fails.
