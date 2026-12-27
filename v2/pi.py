"""Linux appliance commands. Edge requires a household command or an approved Pi schedule."""
from contextlib import contextmanager, closing
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
import re
import secrets
import signal
import socket
import time
import sqlite3
import sys
import tempfile
import threading
import subprocess

import trimlight_storage as storage
import trimlight_library as lib
from . import archives, platform
from .engine import Engine
from .archives import require

ROOT = Path("/var/lib/trimlight-v2")
DAILY = re.compile(r"daily-[0-9]{8}T[0-9]{12}Z-[a-f0-9]{16}\.json")
HOSTS = ("trimlight.local", "192.168.22.63")


@contextmanager
def singleton(root):
    import fcntl
    archives.private_directory(root)
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def read_state(root):
    path = root / "edge" / "household.sqlite"
    require(path.resolve()==path and path.is_file() and path.stat().st_nlink==1,
            "Missing or unsafe live database")
    archives.private_directory(path.parent)
    with storage.exclusive(path), closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        db.execute("BEGIN")
        require(db.execute("PRAGMA integrity_check").fetchall()==[("ok",)], "Database integrity failed")
        body, = db.execute("SELECT body FROM household WHERE id=1").fetchone()
        return archives.validate_state(archives.parse(body))


def portable(original):
    """Retain the source fingerprint as a restriction, never as permission."""
    s=deepcopy(archives.validate_state(original))
    require(not s["pending"] and not s.get("nativeIntent"), "Reconcile the outstanding command on the source first")
    require(not s.get("nativeChanged") and not s.get("piManaged"), "Finish native recovery before moving hosts")
    require(s["record"] and any(u["admin"] and not u.get("disabled") for u in s["users"].values()),
            "A configured household and enabled administrator are required")
    if s["pin"]:
        require(not s.get("source") or s["source"]==s["pin"], "Conflicting controller references")
        s["source"]=s["pin"]
    s.update(hostApproval=None,piApproval=None,isolation=None,pin=None, authority=False, review=None, playback=None, activeIdentity=None,
             manual=None, cursor=0, baseline=None, simulated=None, devices=[], native=[],
             nativeRaw=[], approvedWiring=None, reviewWiring=None, controllerInfo=None,
             conflict=True, playbackOwner=None, held="Imported. Select and verify the controller.")
    for account in s["users"].values():
        account["token"]=secrets.token_hex(16)
    return archives.validate_state(s)


def receive(root, stream):
    with tempfile.TemporaryDirectory(dir=root) as work:
        source=Path(work)/"incoming.json"
        data=stream.read(archives.LIMIT+1)
        require(len(data)<=archives.LIMIT, "Transfer exceeds archive limit")
        with source.open("xb") as out:
            os.fchmod(out.fileno(),0o600)
            out.write(data)
        return archives.read_archive(source,False)


def restore_new(root,s):
    # Stage, validate every field and publish only to a nonexistent destination.
    with singleton(root):
        dest=root/"edge"
        require(not os.path.lexists(dest), "Destination already exists")
        with tempfile.TemporaryDirectory(dir=root) as work:
            folder=Path(work)
            e=Engine(folder/"edge",platform.Physical(None))
            with e.session() as state:
                archives.restore(e,state,s)
            require(read_state(folder)==state, "Restore verification failed")
            with directory(root):
                storage.publish(folder/"edge",dest,initial=True)


@contextmanager
def directory(root):
    fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
        yield
        os.fsync(fd)
    finally:
        os.close(fd)


def recover_native_file(root,stream):
    """Only reattach a missing copy. Never replace household state or contact Edge."""
    from . import native
    with singleton(root):
        s=read_state(root)
        folder=archives.private_directory(root/"edge"/"backups")
        target=folder/native.filename(s)
        require(not os.path.lexists(target),"Existing recovery file. Preserve it and investigate.")
        candidate=receive(root,stream)
        native.validate_copy(s,candidate)
        with tempfile.TemporaryDirectory(dir=folder) as stage,directory(folder):
            file=Path(stage)/"copy"
            archives.write_archive(file,candidate,False)
            os.link(file,target)
            file.unlink()
        native.validate_copy(s,archives.read_archive(target,False))


def backup(root,kind,keep=14):
    require(kind in ("daily","manual","upgrade","portable") and 1<=keep<=365,
            "Invalid retention or backup type")
    folder=archives.private_directory(root/"snapshots")
    with storage.exclusive(folder/"job"):
        state=read_state(root)
        if kind=="upgrade":
            upgrade_safe(state)
        if kind=="portable":
            state=portable(state)
        stamp=datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        path=folder/f"{kind}-{stamp}-{secrets.token_hex(8)}.json"
        with tempfile.TemporaryDirectory(dir=folder) as stage, directory(folder):
            tmp=Path(stage)/"snapshot"
            archives.write_archive(tmp,state,False)
            require(not os.path.lexists(path))
            storage.publish(tmp,path)
        require(archives.read_archive(path,False)==state)
        if kind=="daily":
            # A clock reversal must never delete the just-verified backup.
            old=sorted(p for p in folder.iterdir() if DAILY.fullmatch(p.name) and p!=path)
            for item in old[:max(0,len(old)+1-keep)]:
                if not item.is_symlink() and item.is_file():
                    item.unlink()
        return path


def summary(s):
    doc=s["record"]["document"]
    print("Zones",len(doc["zones"]),"bulbs",doc["zones"][-1]["End"],
          "presets",len(doc["presets"]),"members",len(s["users"]),
          "photos",len(s.get("photos",[])),"rules",len(s["plan"]["rules"]),
          "approved",bool(s.get("approvedWiring")),"pending",bool(s["pending"] or s.get("nativeIntent")),
          "automation locked",not s["authority"],flush=True)


def synchronized():
    try:
        status=subprocess.run(["/usr/bin/timedatectl","show","-p","NTPSynchronized","--value"],
                              check=True,timeout=3,capture_output=True)
        return status.stdout.strip()==b"yes"
    except (OSError,subprocess.SubprocessError):
        return False


def host_key(state):
    """No portable authorization. Require the Pi board and OS installation."""
    import hashlib
    serial=Path("/sys/firmware/devicetree/base/serial-number").read_bytes().rstrip(b"\0").strip()
    machine=Path("/etc/machine-id").read_bytes().strip()
    require(re.fullmatch(rb"[0-9a-fA-F]{8,32}",serial) and re.fullmatch(rb"[0-9a-f]{32}",machine)
            and state.get("pin") and state.get("approvedWiring"),"Verify Pi hardware and controller approval.")
    return hashlib.sha256(b"pi-control-v1:"+machine+b":"+serial+b":"+state["pin"].encode()
                          +b":"+state["approvedWiring"].encode()).hexdigest()


def authorized(state):
    try:
        return bool(state.get("hostApproval")) and state["hostApproval"]==host_key(state)
    except (OSError,ValueError,AttributeError):
        return False


def designate(root,enable):
    with singleton(root):
        state=read_state(root)
        require(not state["pending"] and not state.get("nativeIntent") and not state["authority"]
                and not state.get("nativeChanged") and not state.get("piManaged"),
                "Pause schedules and reconcile before transfer.")
        if enable:
            require(state["review"] and state.get("reviewWiring")==state.get("approvedWiring")
                    and not state.get("conflict"),"Review in observation first.")
        state.update(automatic=False,retryAt=None,fallback=None,recalculate=False,hostApproval=host_key(state) if enable else None,piApproval=None,
                     isolation=None,revision=state["revision"]+1)
        path=root/"edge"/"household.sqlite"
        with storage.exclusive(path), closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA synchronous=FULL")
            with db:
                result=db.execute("UPDATE household SET body=? WHERE id=1 AND json_extract(body,'$.revision')=?",
                                  (lib.encode(state).decode(),state["revision"]-1))
                require(result.rowcount==1,"Household changed. Review again.")


def upgrade_safe(state):
    require(not state.get("trial") and not state["pending"] and not state.get("nativeIntent") and not state.get("nativeChanged")
            and not state.get("piManaged") and (not state["authority"] or
            state.get("isolation") and authorized(state)), "Pause or reconcile before upgrade.")


def watchdog():
    """The main scheduling loop alone signals progress to the systemd supervisor."""
    endpoint=os.environ.get("NOTIFY_SOCKET")
    if not endpoint or not os.environ.get("WATCHDOG_USEC"):
        return
    if endpoint.startswith("@"):
        endpoint="\0"+endpoint[1:]
    with socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM) as sock:
        sock.settimeout(2)
        sock.sendto(b"WATCHDOG=1",endpoint)


def serve(root,mode):
    from waitress import create_server
    from .web import create
    require(mode in ("observe","control") and os.environ["V2_ORIGIN"] in
            {"https://"+name for name in HOSTS}, "Missing secure mode or origin")
    credentials=Path(os.environ["CREDENTIALS_DIRECTORY"])
    token=(credentials/"proxy").read_text().strip()
    require(re.fullmatch("[0-9a-f]{64}",token) and (credentials/"edge").is_file())
    os.environ["V2_PROXY_KEY"]=token
    with singleton(root):
        state=read_state(root)
        require(state["record"] and not state["simulated"])
        if mode=="control":
            require(state["pin"] and state.get("approvedWiring"), "Verify in observation first")
            if not authorized(state):
                print("Control locked. Review hardware and designate this installation.",flush=True)
                mode="observe"
        engine=platform.open_engine(root,mode,pi_scheduler=True)
        require(not engine.controller.automation_allowed)
        engine.controller.clock_ready=synchronized
        if mode=="control" and os.environ.get("TRIMLIGHT_MATTER_SOCKET")=="1":
            from . import matter
            try:
                matter.serve(engine)
            except (OSError, KeyError):
                print("Optional Matter socket unavailable", flush=True)
        app=create(engine,mode,pi_hosts=HOSTS)
        server=create_server(app,host="127.0.0.1",port=8765,
                             max_request_body_size=13*1024*1024)
        stopping=threading.Event()
        worker=threading.Thread(target=server.run,daemon=True)
        signal.signal(signal.SIGTERM,lambda *_: stopping.set())
        worker.start()
        print("Trimlight ready:",mode,"loopback only",flush=True)
        try:
            minute=None
            notify_at=0
            while not stopping.wait(1):
                # All boundaries (including solar offsets) are minute-aligned.
                current=int(engine.clock().timestamp()//60)
                if mode=="control" and current!=minute:
                    from .production import maintain
                    engine.heartbeat=engine.clock()
                    maintain(engine, startup=minute is None)
                    if engine.running:
                        engine.tick()
                    minute=current
                if not worker.is_alive():
                    raise RuntimeError("HTTP listener exited")
                if time.monotonic()>=notify_at:
                    watchdog()
                    notify_at=time.monotonic()+30
        finally:
            # Do not interrupt an in-flight delivery. Later requests must fail closed.
            with engine.lock:
                engine.controller.writable=False
            server.close()


def main(args):
    os.umask(0o077)
    command,*rest=args
    root=archives.private_directory(ROOT)
    if command=="serve":
        return serve(root,os.environ["MODE"])
    if command in ("designate","release"):
        return designate(root,command=="designate")
    if command=="authorized":
        if not authorized(read_state(root)):
            raise SystemExit(1)
        return
    if command=="import":
        restore_new(root,portable(receive(root,sys.stdin.buffer)))
    elif command=="restore-test":
        with tempfile.TemporaryDirectory(dir=root) as work:
            dest=Path(work)
            restore_new(dest,receive(root,sys.stdin.buffer))
            return summary(read_state(dest))
    elif command=="backup":
        require(len(rest) in (1,2))
        print(backup(root,rest[0],int(rest[1]) if len(rest)==2 else 14),flush=True)
        return
    elif command=="native-reattach":
        recover_native_file(root,sys.stdin.buffer)
    elif command=="native-export":
        from types import SimpleNamespace
        from . import native
        state=read_state(root)
        native.baseline(SimpleNamespace(root=root/"edge"),state)
        print(state["nativeChecksum"],file=sys.stderr)
        print(root/"edge"/"backups"/state["timerBackup"])
        return
    elif command=="upgrade-check":
        state=read_state(root)
        upgrade_safe(state)
    elif command=="ready":
        state=read_state(root)
        require(state["pin"] and state.get("approvedWiring") and state.get("reviewWiring")==state["approvedWiring"]
                and state["review"] and not state["pending"] and not state.get("conflict")
                and not state["authority"], "Review and verify in observation before cutover")
    elif command!="check":
        raise SystemExit("Unknown operation")
    summary(read_state(root))


if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except Exception as problem:
        print("Trimlight operation failed ("+type(problem).__name__+"). Check setup, state, permissions and storage.",file=sys.stderr)
        raise SystemExit(1)
