"""Host-only setup, listener construction and unattended household service."""
from getpass import getpass
import os
from contextlib import nullcontext
from mobile_app import gateway
from pathlib import Path
import re
import secrets
import signal
import threading
import warnings

import control_center as center
import home_network as lan
import trimlight_library as lib
from trimlight_companion import create_companion
from trimlight_edge import EdgeAPI, fingerprint
from trimlight_home import Household, family_app, hostnames, network, pin_digest
from trimlight_safety import require_live

CONFIG = "family.json"


def new_house(rows, name, color):
    zones = []
    end = 0
    for i, (area, count) in enumerate(rows, 1):
        start = end + 1
        end += count
        zones.append(dict(Zone=i, Name=area, Start=start, End=end, Count=count))
    layout = lib.zones(zones)
    doc = dict(version=2, zones=layout, groups=lib.initial_groups(layout), motions={},
               presets={name:dict(Colors=[color], Favorite=True)}, ids={name:3})
    return lib.validate(doc)


def configure_layout(store):
    current = store.read()
    if store.directory.exists() and any(store.directory.iterdir()):
        print("Keeping your existing library and wiring. Use Zone Manager for changes.")
        return current
    print("New household. Use the installer’s actual wiring order. Do not guess.")
    rows = []
    while len(rows) < lib.MAX_SEGMENTS:
        area = input("Area name, or Enter when finished: ").strip()
        if not area:
            break
        rows.append((area, int(input("Number of bulbs in this run: "))))
    name = input("Name your first favorite: ").strip()
    color = input("First color, e.g. White, Red or #ff8844 [White]: ").strip() or "White"
    doc = new_house(rows, name, color)
    for run in doc["zones"]:
        print(run["Name"], run["Start"], "to", run["End"])
    if input("Check these against the installation. Type SAVE to create this household: ") != "SAVE":
        raise SystemExit("No layout saved.")
    record = lib.snapshot(doc,current,"import")
    store.commit(current,record)
    return record


def approve(settings, layout, api):
    devices = api.discover()
    keys = list(devices)
    for i, key in enumerate(keys, 1):
        # This display is local to the administrator's terminal.
        print(i, ascii(devices[key]["name"]), key)
    if not keys:
        raise SystemExit("No devices found. Check account and network connection.")
    index = int(input("Choose the number of your verified controller: "))
    lib.require(1 <= index <= len(keys), "Choose a listed controller.")
    key = keys[index-1]
    device = devices[key]
    lib.require(device["online"] and fingerprint(device["id"]) == key, "Check controller identity.")
    api.read(device["id"])
    for run in layout:
        print(run["Name"], run["Start"], "to", run["End"])
    if input("Verify device identity AND every bulb range. Type APPROVE to authorize this pair: ") != "APPROVE":
        raise SystemExit("No new approval.")
    others = [pair for pair in settings["pins"] if pair.split(":")[0] != key]
    return center.validate(dict(settings, pins=others+[key+":"+lib.revision(layout)]))


def disable(folder):
    center.save_private(folder, CONFIG, {"enabled":False})
    print("Family disabled for future starts. Stop any running Family process now.")
    lan.firewall()


def pair(folder):
    print("Step 2 · Connect family phones")
    print("Use only your trusted home network (Ethernet or Wi-Fi). Other people on this network could see or change")
    print("what you send, even a PIN. A PIN helps keep out casual visitors, not eavesdroppers.")
    print("For stronger protection choose Home Wi-Fi HTTPS from the administrator menu.")
    if input("Allow everyday lighting controls over your home network? [y/N] ").strip().lower() != "y":
        raise SystemExit("No changes made to phone access. Choose OFF to disable existing access.")
    selected = lan.choose()
    print("Step 3 · Choose who can control the lights")
    salt = secrets.token_hex(16)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        while True:
            pin = getpass("New family PIN, 6–12 digits (Enter for everyone on this network): ")
            if not pin:
                digest = ""
                break
            if not (pin.isascii() and pin.isdecimal() and 6 <= len(pin) <= 12):
                print("Use 6 to 12 digits. Never use an administrator password.")
                continue
            if pin == getpass("Enter the same PIN again: "):
                digest = pin_digest(pin,salt)
                break
            print("Those entries did not match. Try again.")
    config = dict(enabled=True, host=selected["host"], range=selected["range"],
                  profile=selected["profile"], salt=salt, digest=digest,
                  alias="lights-"+secrets.token_hex(2)+".local")
    print("Network:", selected["label"], "· PIN required" if digest else "· Anyone on this network")
    if input("Enable Family on this network? [y/N] ").strip().lower() != "y":
        raise SystemExit("Canceled. Previous settings unchanged.")
    if not lan.matches(config):
        raise SystemExit("The network changed. Start setup again.")
    lan.firewall(selected)
    center.save_private(folder, CONFIG, config)
    print("Family ready. Start Trimlight Home to see the phone QR code.")


def wizard(folder, settings):
    print("Step 1 · Your home. Stop any running copy before setup.")
    if input("Type OFF to disable Family, or Enter to set up: ").strip().upper() == "OFF":
        disable(folder)
        return
    record = configure_layout(lib.LibraryStore())
    layout = lib.zones(record["document"]["zones"])
    print("For more designs use Preview only > Settings to import a compatible library.")
    if input("Set up controller access now? [y/N] ").lower() == "y":
        require_live()
        if input("Enroll or replace your API credentials on this host? [y/N] ").lower() == "y":
            import companion_config
            companion_config.main()
        if input("Type DISCOVER for a read-only account lookup: ") == "DISCOVER":
            os.environ["TRIMLIGHT_LIVE"] = "1"
            settings = approve(settings,layout,EdgeAPI())
            center.save(folder,settings)
    if not any(pair.endswith(":"+lib.revision(layout)) for pair in settings["pins"]):
        print("Preview is ready. Run setup again to approve a matching controller before Family use.")
        return
    pair(folder)


def configuration(folder):
    store = lib.LibraryStore(folder)
    store.check()
    if not (folder/CONFIG).exists():
        raise SystemExit("Choose 6 to set up your home before starting Family.")
    config = store._load(CONFIG,4096)
    if config.get("enabled") is not True:
        raise SystemExit("Family disabled. Choose 6 to set up your home.")
    if not re.fullmatch("[a-f0-9]{64}",config.get("profile","")):
        raise SystemExit("One-time upgrade: open HomeAdmin, choose 6 and select your trusted network.")
    hostnames(config)
    lib.require(set(config) == {"enabled","host","range","alias","profile","salt","digest"} and
                re.fullmatch("[a-f0-9]{32}",config["salt"]) and
                re.fullmatch("(?:[a-f0-9]{64})?",config["digest"]), "Invalid Family settings.")
    network(config["host"],config["range"])
    return config


def serve(admin, config, executable=None, supervisor=None):
    from waitress import create_server
    trusted = lan.NetworkGuard(config)
    if not trusted():
        raise SystemExit("Home network unavailable or address changed. Reconnect via Ethernet or Wi-Fi or choose option 6.")
    service = admin.extensions["companion"]
    home = Household(service)
    access = service.mobile
    if access:
        subnet = network(config["host"], config["range"])
        if access.host != config["host"] or any(ip not in subnet.hosts() for ip in access.clients):
            raise SystemExit("HTTPS devices must use the selected home subnet.")
        access.check_network(config)
        access.network_guard = trusted
    shared = config.get("enabled") is True
    service.family_url = lan.address(config) if shared else None
    service.trusted = trusted
    options = dict(clear_untrusted_proxy_headers=True, expose_tracebacks=False,
                   max_request_header_size=16384, threads=4)
    # Separate dispatcher maps so either listener can be shut down independently.
    local = create_server(admin, host="127.0.0.1", port=5003, map={},
                          max_request_body_size=65536, **options)
    try:
        family = create_server(family_app(home,config,trusted=trusted), host=config["host"], port=5088,
                               map={}, max_request_body_size=4096, **options) if shared else None
        card = None
        try:
            print("Administrator at http://127.0.0.1:5003 on the host only.", flush=True)
            tunnel = gateway(access, executable) if access else nullcontext()
            announcement = lan.advertise(config) if shared else nullcontext()
            with tunnel as proxy, announcement:
                if proxy:
                    print("Control Center:",access.origin,flush=True)
                home.poll()
                if shared and supervisor is None and os.isatty(1):
                    card = lan.show_pairing(config)
                elif shared:
                    print("Family address",lan.address(config),flush=True)
                targets = [local.run, home.run, service.run]
                if family:
                    targets.append(family.run)
                workers = [threading.Thread(target=target,daemon=True) for target in targets]
                for worker in workers:
                    worker.start()
                if supervisor:
                    from home_service import monitor
                    monitor(supervisor,workers,proxy)
                else:
                    while workers[-1].is_alive():
                        workers[-1].join(timeout=2)
                        if not all(worker.is_alive() for worker in workers):
                            raise SystemExit("Home worker stopped. Check the lights and restart. Schedules require review.")
                        if proxy and proxy.poll() is not None:
                            raise RuntimeError("Administrator gateway stopped.")
        finally:
            if card:
                card.unlink(missing_ok=True)
            home.stop.set()
            with service.lock:
                service.disabled = True
                service.armed = None
            if family:
                family.close()
    finally:
        local.close()


def background_password(kind):
    if os.name == "nt":
        from keyring.backends.Windows import WinVaultKeyring
        value = WinVaultKeyring().get_password("Trimlight Control Center",kind)
    else:
        name = "administrator" if kind=="companion" else "mobile"
        value = (Path(os.environ["CREDENTIALS_DIRECTORY"])/name).read_text().strip()
    if not value or not re.fullmatch("[A-Za-z0-9_-]{32,128}",value):
        raise SystemExit("Missing or invalid saved administrator password.")
    return value


def launch(folder, settings, *, unattended=False, https=False, supervised=False, admin_network=None):
    require_live()
    config = configuration(folder) if admin_network is None else admin_network
    if not settings["pins"]:
        raise SystemExit("Run option 6 to approve your controller first.")
    store = lib.LibraryStore()
    if not store.directory.is_dir() or not any(store.directory.iterdir()):
        raise SystemExit("Household library missing. Restore it or complete option 6.")
    if unattended:
        token = background_password("companion")
    else:
        token = center.password("companion")
    os.environ.update(TRIMLIGHT_COMPANION_TOKEN=token, TRIMLIGHT_LIVE="1",
                      TRIMLIGHT_EDGE_PINS=" ".join(settings["pins"]))
    access = None
    if unattended and https:
        secret = background_password("mobile")
        if secret == token:
            raise SystemExit("Use separate administrator passwords.")
        access = center.access_for(settings,secret)
    if settings["host"] and not unattended:
        print("HTTPS administrator access via",settings["caddy"],"for",center.audience(settings))
        if input("Type ENABLE for simultaneous secure administration, or Enter for desktop only: ") == "ENABLE":
            secret = center.password("mobile")
            if secret == token:
                raise SystemExit("Use separate administrator passwords.")
            access = center.access_for(settings,secret)
    serve(create_companion(center=True,store=store,mobile=access),config,settings["caddy"],folder if supervised else None)


if __name__ == "__main__":
    def stop(*_):
        raise SystemExit
    signal.signal(signal.SIGTERM,stop)
    folder = Path.home()/".config"/"trimlight-control-center"
    launch(folder,center.load(folder),unattended=True)
