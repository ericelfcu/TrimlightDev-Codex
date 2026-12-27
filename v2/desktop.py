"""Loopback-only Windows launcher and cold live backup. No discovery on startup."""
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
from contextlib import closing

import trimlight_storage as storage
from . import archives
from .platform import open_engine
from .web import create

ADDRESS = ("127.0.0.1", 8765)
URL = "http://127.0.0.1:8765/"


class StartupError(Exception):
    pass


def existing(root):
    path = root / "edge" / "household.sqlite"
    if (not path.is_file() or path.resolve()!=path.absolute()
            or not storage.safe_entry(path.parent.stat())
            or (os.name=="nt" and not storage.safe_entry(path.lstat()))):
        raise StartupError("Live database missing or unsafe. Check your Windows account and Trimlight-V2-Live folder.")
    return path


def check_port():
    with socket.socket() as probe:
        if os.name == "nt":
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(ADDRESS)
        except OSError:
            raise StartupError("Trimlight may already be running or port 8765 is busy. Check the existing window first.") from None


def cold_backup(root, destination):
    """No engine startup, state mutation, vault access or network client."""
    check_port()
    path = existing(root)
    with storage.exclusive(path), closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.execute("BEGIN")
        if db.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
            raise StartupError("Database integrity check failed. Keep the current installation.")
        state = json.loads(db.execute("SELECT body FROM household WHERE id=1").fetchone()[0])
        if state.get("pending") or state["authority"]:
            raise StartupError("Resolve pending commands and pause automation in the existing version before upgrading.")
        archives.write_archive(destination,state,False)
        if archives.read_archive(destination,False)!=state:
            raise StartupError("Backup mismatch. Do not upgrade.")


def launch(root, factory, open_browser):
    if "TRIMLIGHT_OFFLINE" in os.environ:
        raise StartupError("Offline safety flag present. Start from a fresh Windows desktop session.")
    if os.getenv("V2_ORIGIN",URL.rstrip("/")) != URL.rstrip("/") or os.getenv("SSLKEYLOGFILE"):
        raise StartupError("This shortcut requires local access and TLS key logging disabled.")
    existing(root)
    check_port()
    # Bind before opening the engine. An occupied port must not clear another session's review.
    def handler(environ,start_response):
        return app(environ,start_response)
    server = factory(handler,host=ADDRESS[0],port=ADDRESS[1])
    try:
        engine = open_engine(root,"control")
        with engine.session() as s:
            if not s.get("record") or not s.get("users") or not s.get("pin") or not s.get("approvedWiring"):
                raise StartupError("Live setup incomplete. Use observe mode to verify the household and wiring.")
        app = create(engine,"control")
        print("Trimlight LIVE at",URL," Keep this window open. Press Ctrl+C to stop.",flush=True)
        try:
            open_browser(URL)
        except OSError:
            print("Open the local address above in your browser.")
        # Live automation is locked. No worker or controller read is needed.
        server.run()
    finally:
        server.close()


def main():
    root=Path.home()/"Trimlight-V2-Live"
    try:
        if len(sys.argv)==3 and sys.argv[1]=="backup":
            cold_backup(root,Path(sys.argv[2]))
            print("Live backup verified.")
        elif len(sys.argv)==1:
            from waitress import create_server
            launch(root,create_server,os.startfile)
        else:
            raise StartupError("Use StartTrimlight.cmd or the documented backup command.")
    except KeyboardInterrupt:
        return 0
    except StartupError as error:
        print(error)
        return 1
    except Exception as error:
        print("Startup or backup failed ("+type(error).__name__+"). Check dependencies, port 8765, disk space and folder permissions.")
        return 1
    return 0


if __name__=="__main__":
    sys.exit(main())
