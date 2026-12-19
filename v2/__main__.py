import argparse
import os
from pathlib import Path
import signal
import threading

from .platform import open_engine, enroll, migrate, backup, restore_household


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["serve","prepare-live","enroll","migrate","status","admin","backup","restore-household"])
    parser.add_argument("--root",type=Path,default=Path.home()/".trimlight-v2")
    parser.add_argument("--mode",choices=["practice","observe","control"],default="practice")
    parser.add_argument("--archive",type=Path)
    parser.add_argument("--plan")
    args=parser.parse_args()
    if args.action == "prepare-live":
        from .platform import prepare_live
        if not args.archive or args.mode != "practice":
            parser.error("Use prepare-live --archive PRACTICE_BACKUP --root NEW_ROOT")
        return prepare_live(args.root,args.archive)
    if args.action == "enroll":
        return enroll()
    if os.name=="posix" and args.action=="serve" and args.mode!="practice":
        from .pi import singleton
        with singleton(args.root.absolute()):
            return run(args)
    return run(args)


def run(args):
    engine=open_engine(args.root,args.mode)
    if args.action == "migrate":
        return migrate(engine,args.archive,args.plan)
    if args.action == "backup":
        return backup(engine,args.archive)
    if args.action == "restore-household":
        return restore_household(engine,args.archive)
    if args.action == "status":
        with engine.session() as state:
            print("Scheduling:",state["authority"],"Recent:",state["history"][:5])
        return
    from .web import bootstrap, create
    if args.action == "admin":
        return bootstrap(engine)
    from waitress import create_server
    server=create_server(create(engine,args.mode),host="127.0.0.1",port=8765)
    stop=threading.Event()

    def worker():
        while not stop.is_set():
            try:
                engine.tick()
            except Exception:
                print("Scheduler storage failure. Check household permissions and free space.",flush=True)
                os._exit(1)
            stop.wait(2)

    thread=threading.Thread(target=worker)
    signal.signal(signal.SIGTERM,lambda *_: server.close())
    thread.start()
    try:
        server.run()
    finally:
        stop.set()
        thread.join()


if __name__ == "__main__":
    main()
