"""Interactive host launcher. Network and controller opt-in are never persisted."""
from getpass import getpass
import os
from pathlib import Path
import re
import sys
import tempfile
import warnings

import trimlight_library as library
from trimlight_safety import require_live
from trimlight_mobile import MobileAccess
import trimlight_storage as storage

VERSION = "2.0.0-rc.1"
DEFAULT = dict(version=1, pins=[], host="", clients=[], caddy="")


def validate(settings):
    if (not isinstance(settings, dict) or settings.keys() not in (DEFAULT.keys(), DEFAULT.keys() | {"https_network"})
            or type(settings["version"]) is not int or settings["version"] != 1):
        raise ValueError("Invalid preferences")
    pins = settings["pins"]
    if not isinstance(pins, list) or len(pins) > 32 or any(
            not isinstance(pair, str) or not re.fullmatch("[0-9a-f]{64}:[0-9a-f]{64}", pair)
            for pair in pins) or len({p[:64] for p in pins}) != len(pins):
        raise ValueError("Invalid controller approvals")
    if (not all(isinstance(settings[key], str) for key in ("host","caddy"))
            or not isinstance(settings["clients"], list)):
        raise ValueError("Invalid address settings")
    if "https_network" in settings and not isinstance(settings["https_network"],dict):
        raise ValueError("Invalid network policy")
    if "https_network" in settings or settings["host"] or settings["clients"] or settings["caddy"]:
        if (settings["caddy"].replace(chr(92), "/").startswith("//")
                or not Path(settings["caddy"]).is_absolute()
                or not all(isinstance(ip, str) for ip in settings["clients"])):
            raise ValueError("Invalid Caddy or client list")
        access_for(settings, "validation"*4)
    return settings


def load(folder):
    store = library.LibraryStore(folder)
    store.check()
    file = folder / "settings.json"
    if not file.exists() and not file.is_symlink():
        return dict(DEFAULT)
    return validate(store._load(file.name, 16384))


def save(folder, settings):
    validate(settings)
    save_private(folder, "settings.json", settings)


def save_private(folder, filename, settings):
    store = library.LibraryStore(folder)
    store.check()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    store.check()
    payload = library.encode(settings)
    if len(payload) > 16384:
        raise ValueError("Oversize preferences")
    with storage.exclusive(folder):
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
            temp = Path(f.name)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        try:
            storage.publish(temp, folder / filename)
            if os.name == "posix":
                fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        finally:
            temp.unlink(missing_ok=True)


def password(kind, reset=False):
    vault = None
    if os.name == "nt":
        from keyring.backends.Windows import WinVaultKeyring
        vault = WinVaultKeyring()
        if not reset:
            stored = vault.get_password("Trimlight Control Center", kind)
            if stored:
                return stored
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        value = getpass(f"{kind} password (32–128 random letters and digits): ")
    if not re.fullmatch("[a-zA-Z0-9_-]{32,128}", value):
        raise ValueError("Invalid password format")
    if vault and input("Remember this password in Windows Credential Manager? [y/N] ").lower() == "y":
        vault.set_password("Trimlight Control Center", kind, value)
    return value


def access_for(settings,secret):
    return MobileAccess(settings["host"],settings["clients"],secret,policy=settings.get("https_network"))


def audience(settings):
    policy = settings.get("https_network",{})
    if policy.get("mode")=="subnet":
        return "All devices on "+policy["range"]+" (login required)"
    return "Selected devices "+" ".join(settings["clients"])


def setup(folder, old):
    import home_network as lan
    selection = None
    print("Blank keeps existing approvals. Type CLEAR to remove them.")
    pins = input("Reviewed controller:layout fingerprint pairs, separated by spaces: ").strip()
    settings = dict(old)
    if pins:
        settings["pins"] = [] if pins == "CLEAR" else pins.split()
    choice = input("Update administrator HTTPS? y / clear / Enter to keep: ").strip().lower()
    if choice == "y":
        selection = lan.choose()
        policy = {k:selection[k] for k in ("host","profile","range")}
        print("Administrator address https://"+policy["host"]+":8443/")
        print("Every device on",policy["range"],"could reach the login page, including guests on that network.")
        print("A separate strong administrator password and trusted HTTPS are always required.")
        scope = input("Type SUBNET to allow this entire network, or Enter to list devices: ").strip()
        if scope not in ("","SUBNET"):
            raise SystemExit("Canceled. No network change approved.")
        policy["mode"] = "subnet" if scope else "devices"
        settings.update(host=policy["host"],https_network=policy,
                        clients=[] if scope else input("Allowed device IPv4 addresses: ").split(),
                        caddy=input("Full path to trusted Caddy: ").strip().strip('"'))
    elif choice == "clear":
        settings.pop("https_network",None)
        settings.update(host="", clients=[], caddy="")
    validate(settings)
    print("Approved controllers:", len(settings["pins"]), "Home host:", settings["host"] or "none")
    if settings["host"]:
        print(audience(settings))
    if input("Type SAVE to replace preferences: ") == "SAVE":
        if selection:
            access_for(settings,"validation"*4).check_network()
            lan.firewall(selection,https=True,caddy=settings["caddy"],clients=settings["clients"],
                         approved_subnet=policy["range"] if policy["mode"]=="subnet" else None)
        elif choice=="clear" and old.get("https_network"):
            lan.firewall(https=True)
        save(folder, settings)


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Use a private interactive terminal.")
    print("Trimlight Control Center", VERSION)
    print("1 Preview only  |  2 Desktop control  |  3 Home HTTPS  |  4 Setup")
    print("5 Trimlight Home (family)  |  6 Set up my household or disable family access")
    choice = input("Choose [1]: ").strip() or "1"
    if choice == "1":
        os.environ["TRIMLIGHT_OFFLINE"] = "1"
        os.environ["TRIMLIGHT_SIMULATOR_TOKEN"] = password("simulator")
        from trimlight_offline import create_dashboard
        print("Open http://127.0.0.1:5002/ as simulator")
        create_dashboard(center=True).run(host="127.0.0.1", port=5002, debug=False,
                                          use_reloader=False, load_dotenv=False)
        return
    folder = Path.home() / ".config" / "trimlight-control-center"
    settings = load(folder)
    if choice == "4":
        setup(folder, settings)
        return
    if choice in ("5", "6"):
        from family_host import wizard, launch
        if choice == "6":
            wizard(folder, settings)
        else:
            launch(folder, settings)
        return
    if choice not in ("2", "3"):
        return
    require_live()
    os.environ["TRIMLIGHT_COMPANION_TOKEN"] = password("companion")
    os.environ["TRIMLIGHT_EDGE_PINS"] = " ".join(settings["pins"])
    os.environ["TRIMLIGHT_LIVE"] = "1"
    if choice == "2":
        from companion_app import main as desktop
        print("Open http://127.0.0.1:5003/ as companion")
        desktop()
    else:
        from mobile_app import launch
        if not settings["host"]:
            raise SystemExit("Run Setup first. See MOBILE.md.")
        secret = password("mobile")
        if secret == os.environ["TRIMLIGHT_COMPANION_TOKEN"]:
            raise SystemExit("Choose a separate mobile password.")
        # The saved path is never executed without interactive review.
        print("Proxy:", settings["caddy"], "Address:", settings["host"], audience(settings))
        if input("Type ENABLE to allow these clients for this run: ") == "ENABLE":
            launch(access_for(settings,secret), settings["caddy"])


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopping Control Center.")
    except Exception:
        raise SystemExit("Startup blocked. Check offline flags, permissions, password format, enrollment and approved layout.") from None
