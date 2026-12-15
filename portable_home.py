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


def main(args):
    if not sys.stdin.isatty():
        raise SystemExit("Use a private interactive terminal.")
    root = location()
    folder = Path.home()/".config"/"trimlight-control-center"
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
