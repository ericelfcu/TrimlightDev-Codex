"""Explicit unattended enrollment. Only paths and verification hashes are persisted."""
import hashlib
import os
from pathlib import Path
import sys
import time
import signal

import control_center as center
import family_host as host
import trimlight_library as lib
from trimlight_safety import require_live

PROFILE = "background.json"
HEALTH = "host-health.json"
STOP = "host-stop.json"
CODE = Path(__file__).resolve().parent


def signature(settings, config, https):
    digest = None
    if https:
        binary = Path(settings["caddy"])
        if (str(binary).replace(chr(92),"/").startswith("//") or not binary.is_absolute()
                or not binary.is_file() or binary.resolve()!=binary):
            raise ValueError("Choose a local Caddy executable.")
        with binary.open("rb") as stream:
            digest = hashlib.file_digest(stream,"sha256").hexdigest()
    return lib.revision([settings,config,digest])


def prepare(folder,settings,root,https,admin_only=False):
    require_live()
    if admin_only:
        chosen = host.lan.choose()
        config = {k:chosen[k] for k in ("profile","range","host")}
    else:
        config = host.configuration(folder)
    if not host.lan.matches(config):
        raise SystemExit("Return to the approved home network.")
    store = lib.LibraryStore(root/".simulator-data")
    if not store.directory.is_dir() or not any(store.directory.iterdir()):
        raise SystemExit("No existing household library here. Check the selected directory.")
    doc = store.read()["document"]
    if not any(pin.endswith(":"+lib.revision(lib.zones(doc["zones"]))) for pin in settings["pins"]):
        raise SystemExit("The saved layout needs local controller approval.")
    print("Household directory",root,"·",len(doc["presets"]),"local presets")
    print("Home address",config["host"])
    if https:
        print("Trust this Caddy executable for background administration?",settings["caddy"])
        print(center.audience(settings))
        center.access_for(settings,"validation"*4).check_network(config)
        if config["host"] != settings["host"]:
            raise SystemExit("Check HTTPS preferences and selected network.")
    profile = dict(version=1,code=str(CODE),data=str(root),https=https,
                   admin_network=config if admin_only else None,
                   signature=signature(settings,config,https))
    if input("Type BACKGROUND to start this household automatically with read-only connection: ") != "BACKGROUND":
        raise SystemExit("Canceled.")
    center.save_private(folder,PROFILE,profile)


def verify(folder,settings):
    record = lib.LibraryStore(folder)._load(PROFILE,16384)
    admin = record.get("admin_network")
    if admin is not None and (set(admin)!={"profile","range","host"} or not record["https"]):
        raise SystemExit("Invalid private network approval.")
    if (record.get("version")!=1 or record.get("code")!=str(CODE)
            or type(record.get("https")) is not bool
            or record["signature"]!=signature(settings,admin or host.configuration(folder),record["https"])):
        raise SystemExit("Background preferences changed. Review and enroll again.")
    if os.environ.setdefault("TRIMLIGHT_HOME_DATA",record["data"])!=record["data"]:
        raise SystemExit("Household directory changed.")
    lib.data_root()
    return record["https"],admin


def healthy(folder):
    try:
        data=lib.LibraryStore(folder)._load(HEALTH,2048)
        if data["code"]==str(CODE) and 0 <= time.time()-data["time"] < 15:
            return data
    except (OSError,ValueError,KeyError,TypeError):
        pass
    return None


def monitor(folder,workers,proxy):
    """Check the actual listeners and workers, never just task registration."""
    import http.client
    import secrets
    instance=secrets.token_hex(16)
    try:
        while True:
            if any(not worker.is_alive() for worker in workers) or (proxy and proxy.poll() is not None):
                raise RuntimeError("A required worker stopped.")
            if (folder/STOP).exists() and lib.LibraryStore(folder)._load(STOP,2048).get("instance")==instance:
                return
            conn=http.client.HTTPConnection("127.0.0.1",5003,timeout=5)
            try:
                conn.request("GET","/")
                response=conn.getresponse()
                if response.status!=401 or not response.getheader("WWW-Authenticate"):
                    raise RuntimeError("Local authentication health check failed.")
            finally:
                conn.close()
            center.save_private(folder,HEALTH,dict(code=str(CODE),instance=instance,time=time.time(),
                                                   pid=os.getpid(),https=bool(proxy)))
            time.sleep(4)
    finally:
        (folder/HEALTH).unlink(missing_ok=True)


def main(args):
    folder=Path.home()/".config"/"trimlight-control-center"
    if args in (["health"],["stop"],["ready"]):
        for _ in range(60 if args==["ready"] else 1):
            data=healthy(folder)
            if data:
                if args==["stop"]:
                    center.save_private(folder,STOP,dict(instance=data["instance"]))
                else:
                    print("Home running · PID",data["pid"],"· HTTPS proxy",data["https"])
                return
            time.sleep(1)
        raise SystemExit("Home health has not been verified.")
    settings=center.load(folder)
    if args and args[0]=="prepare" and len(args)==3 and args[2] in ("local","https","admin"):
        root=Path(args[1])
        if not root.is_absolute() or root.resolve()!=root or not root.is_dir():
            raise SystemExit("Supply an absolute existing household data path.")
        prepare(folder,settings,root,args[2]!="local",args[2]=="admin")
    elif args==["run"]:
        require_live()
        def stop(*_):
            raise SystemExit
        signal.signal(signal.SIGTERM,stop)
        https,admin = verify(folder,settings)
        host.launch(folder,settings,unattended=True,https=https,supervised=True,admin_network=admin)
    else:
        raise SystemExit("Choose prepare DATA local|https|admin, run, ready, health or stop.")


if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except Exception:
        raise SystemExit("Service failed. Verify saved login, approved configuration and listener health.") from None
