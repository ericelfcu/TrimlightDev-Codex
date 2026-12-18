"""Portable distribution entry point. Household files live outside versioned code."""
import os
from pathlib import Path
import sys

import control_center
import family_host
import trimlight_library as lib


def location():
    if "TRIMLIGHT_HOME_DATA" in os.environ:
        return lib.data_root()
    source = Path(__file__).resolve().parent
    if any((source/name).exists() for name in (".simulator-data",".companion-plans")):
        raise SystemExit("Existing installation detected. Use ControlCenter.cmd or follow FAMILY.md to migrate first.")
    root = Path.home()/".trimlight-home"
    root.mkdir(mode=0o700,exist_ok=True)
    lib.LibraryStore(root).check()
    os.environ["TRIMLIGHT_HOME_DATA"] = str(root)
    return root


def existing(folder, settings):
    """Select a verified existing root only. No setup, restore or sample fallback."""
    filename = "manual-home.json"
    prefs = lib.LibraryStore(folder)
    prefs.check()
    configured = os.environ.get("TRIMLIGHT_HOME_DATA")
    saved = (folder / filename).exists() or (folder / filename).is_symlink()
    if saved:
        record = prefs._load(filename, 16384)
        if record.get("version") != 1 or not isinstance(record.get("data"), str):
            raise SystemExit("Invalid manual-home.json. Check the saved launch preference.")
        path = record["data"]
        if configured is not None and Path(configured) != Path(path):
            raise SystemExit("TRIMLIGHT_HOME_DATA differs from the remembered folder. Check your account and path.")
    else:
        path = configured if configured is not None else input(
            "Paste the existing household folder containing .simulator-data: ").strip().strip('"')
    if not path or path.startswith(("//", chr(92)*2)) or not Path(path).is_absolute():
        raise SystemExit("Use an absolute local path to the parent of .simulator-data.")
    root = Path(path)
    store = lib.LibraryStore(root / ".simulator-data")
    try:
        lib.LibraryStore(root).check()
        store.check()
        if not root.is_dir() or not store.directory.is_dir() or not any(store.directory.iterdir()):
            raise SystemExit("No saved library at " + str(store.directory) +
                             ". Check the domain account and original TRIMLIGHT_HOME_DATA folder.")
        doc = store.read()["document"]
    except (OSError, ValueError) as exc:
        raise SystemExit("Cannot verify existing household. Check private folder permissions and library recovery.") from exc
    layout = lib.revision(lib.zones(doc["zones"]))
    if not any(pin.endswith(":"+layout) for pin in settings["pins"]):
        raise SystemExit("No matching controller approval. Check the original Windows account and household folder.")
    print("Household", root, len(doc["zones"]), "zones,", doc["zones"][-1]["End"], "bulbs,",
          len(doc["presets"]), "local presets")
    if not saved:
        if input("Verify the folder and counts. Type START to remember this folder and launch: ") != "START":
            raise SystemExit("Canceled. Nothing saved.")
        control_center.save_private(folder, filename, dict(version=1, data=str(root)))
    os.environ.setdefault("TRIMLIGHT_HOME_DATA", str(root))
    return lib.data_root()


def main(args):
    if not sys.stdin.isatty():
        raise SystemExit("Use a private interactive terminal.")
    folder = Path.home()/".config"/"trimlight-control-center"
    if args == ["existing"]:
        settings = control_center.load(folder)
        existing(folder, settings)
        return family_host.launch(folder, settings)
    root = location()
    if args == ["pair"]:
        import home_network as lan
        config = family_host.configuration(folder)
        if not lan.matches(config):
            raise SystemExit("Reconnect to the approved network or use setup option 6.")
        card = lan.show_pairing(config)
        if card:
            try:
                input("Press Enter when your phone has connected.")
            finally:
                card.unlink(missing_ok=True)
        return
    if args == ["admin"]:
        return control_center.main()
    if args in (["backup"],["restore"]):
        import center_backup
        path = Path(input("Private archive path (.tlbackup): ").strip().strip('"')).expanduser().absolute()
        if path.suffix != ".tlbackup":
            raise SystemExit("Choose a .tlbackup file.")
        if args == ["backup"]:
            center_backup.backup(root,path)
            center_backup.read(path)
            print("Verified household backup. Export photos separately.")
        else:
            target = root.with_name(root.name+"-restored")
            center_backup.restore(path,target)
            print("Verified restore into",target,". Follow FAMILY.md before switching.")
        return
    if args:
        raise SystemExit("Use admin, pair, backup, restore or no arguments.")
    settings = control_center.load(folder)
    if not (folder/family_host.CONFIG).exists():
        family_host.wizard(folder,settings)
        settings = control_center.load(folder)
    family_host.launch(folder,settings)


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except KeyboardInterrupt:
        print("Stopped.")
    except Exception:
        raise SystemExit("Home could not start. Check your account, private folders, wiring and network in administrator setup (option 6).") from None
