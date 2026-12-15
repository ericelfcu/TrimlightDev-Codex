"""Host-only setup, listener construction and unattended household service."""
from getpass import getpass
import os
from pathlib import Path
import re
import secrets
import signal
import threading
import warnings

import control_center as center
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
        raise SystemExit("No devices found. Check account and Wi-Fi.")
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


def wizard(folder, settings):
    print("Use a private host. Stop any other copy before setup.")
    if input("Type OFF to disable Family, or Enter to set up: ") == "OFF":
        center.save_private(folder, CONFIG, {"enabled":False})
        print("Family disabled. Stop any running Family process now.")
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
    print("Use Desktop for private administration. Use Home Wi-Fi for authenticated HTTPS.")
    print("Family HTTP grants lighting and new-design access to the selected network.")
    print("A PIN deters casual use only. Others on Wi-Fi can intercept or alter commands, PINs and sessions.")
    print("Use a trusted isolated LAN with a private firewall rule. Never forward ports.")
    if input("Type FAMILY to enable local HTTP, or Enter to disable: ") != "FAMILY":
        center.save_private(folder,CONFIG,{"enabled":False})
        return
    host = input("This computer's reserved home IPv4 address: ").strip()
    allowed = input("Trusted IPv4 network including prefix, e.g. 192.168.1.0/24: ").strip()
    network(host,allowed)
    alias = input("Existing host name ending in .local (optional, Enter for IP only): ").strip().lower()
    hostnames(dict(host=host,alias=alias))
    salt = secrets.token_hex(16)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        pin = getpass("Separate 6–12 digit family PIN (blank for all trusted devices): ")
    digest = pin_digest(pin,salt) if pin else ""
    print("Use http://"+host+":5088 on",allowed,"with PIN" if digest else "WITHOUT a PIN")
    if input("Type ENABLE to permit this listener when Family starts: ") == "ENABLE":
        center.save_private(folder,CONFIG,dict(enabled=True,host=host,range=allowed,salt=salt,digest=digest,alias=alias))
        print("Start option 5. For weekly schedules use administrator > Schedules.")
        print("Native schedules stay unchanged. Alexa is not available yet.")


def configuration(folder):
    store = lib.LibraryStore(folder)
    store.check()
    if not (folder/CONFIG).exists():
        raise SystemExit("Choose 6 to set up your home before starting Family.")
    config = store._load(CONFIG,4096)
    if config.get("enabled") is not True:
        raise SystemExit("Family disabled. Choose 6 to set up your home.")
    hostnames(config)
    lib.require(set(config) - {"alias"} == {"enabled","host","range","salt","digest"} and
                re.fullmatch("[a-f0-9]{32}",config["salt"]) and
                re.fullmatch("(?:[a-f0-9]{64})?",config["digest"]), "Invalid Family settings.")
    network(config["host"],config["range"])
    return config


def serve(admin, config):
    from waitress import create_server
    service = admin.extensions["companion"]
    home = Household(service)
    options = dict(clear_untrusted_proxy_headers=True, expose_tracebacks=False,
                   max_request_header_size=16384, threads=4)
    # Separate dispatcher maps so either listener can be shut down independently.
    local = create_server(admin, host="127.0.0.1", port=5003, map={},
                          max_request_body_size=65536, **options)
    try:
        family = create_server(family_app(home,config), host=config["host"], port=5088,
                               map={}, max_request_body_size=4096, **options)
        try:
            print("Trimlight Home at http://"+config["host"]+":5088", flush=True)
            if config.get("alias"):
                print("On networks with local DNS try http://"+config["alias"]+":5088",flush=True)
            print("Administrator at http://127.0.0.1:5003 on the host only.", flush=True)
            home.poll()
            for target in (local.run, home.run, service.run):
                threading.Thread(target=target,daemon=True).start()
            family.run()
        finally:
            home.stop.set()
            family.close()
    finally:
        local.close()


def launch(folder, settings, *, unattended=False):
    require_live()
    config = configuration(folder)
    if not settings["pins"]:
        raise SystemExit("Run option 6 to approve your controller first.")
    store = lib.LibraryStore()
    if not store.directory.is_dir() or not any(store.directory.iterdir()):
        raise SystemExit("Household library missing. Restore it or complete option 6.")
    if unattended:
        token = (Path(os.environ["CREDENTIALS_DIRECTORY"])/"administrator").read_text().strip()
    else:
        token = center.password("companion")
    os.environ.update(TRIMLIGHT_COMPANION_TOKEN=token, TRIMLIGHT_LIVE="1",
                      TRIMLIGHT_EDGE_PINS=" ".join(settings["pins"]))
    serve(create_companion(center=True,store=store),config)


if __name__ == "__main__":
    def stop(*_):
        raise SystemExit
    signal.signal(signal.SIGTERM,stop)
    folder = Path.home()/".config"/"trimlight-control-center"
    launch(folder,center.load(folder),unattended=True)
