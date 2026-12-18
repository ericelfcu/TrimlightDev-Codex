"""Supervisor-owned process. The only listener is internal Ingress."""
import json
import os
from pathlib import Path
import re
import secrets
import signal
import tempfile
import threading

from flask import Flask, Response, abort, g, jsonify, redirect, render_template_string, request
from werkzeug.middleware.dispatcher import DispatcherMiddleware

import center_backup
import control_center
import trimlight_library as lib
from trimlight_automation import Plans
from trimlight_companion import create_companion
from trimlight_edge import EdgeAPI, fingerprint
from trimlight_home import Household, family_app, pin_digest
from trimlight_safety import require_live
from ha_home.ingress import Ingress, SUPERVISOR

HERE = Path(__file__).resolve().parent


def private(folder):
    folder.mkdir(mode=0o700, exist_ok=True)
    store = lib.LibraryStore(folder)
    store.check()
    return store


def inventory(payload):
    record = payload["current"]
    doc = record["document"]
    layout = lib.zones(doc["zones"])
    rules = [rule for plan in payload["plans"].values() for rule in plan["rules"]]
    missing = sum(r["identity"] not in record["identities"].values()
                  and r["identity"]!="off" and not r["identity"].startswith("native:") for r in rules)
    return dict(zones=len(layout), bulbs=layout[-1]["End"], presets=len(doc["presets"]),
                schedules=len(rules), unmatched=missing, digest=lib.revision(payload))


def migrate(raw, root, expected=None):
    # Restore only to a new household. Never replace an installed library.
    if root.exists() or root.is_symlink():
        raise ValueError
    with tempfile.TemporaryDirectory(dir=root.parent) as tmp:
        archive = Path(tmp)/"upload"
        with archive.open("xb") as out:
            out.write(raw)
        if os.name=="posix":
            archive.chmod(0o600)
        data = center_backup.read(archive)
        summary = inventory(data)
        if expected is not None:
            if expected != summary["digest"]:
                raise ValueError
            center_backup.restore(archive,root)
        return summary


class Deployment:
    def __init__(self,folder,options,api=None):
        require_live()
        self.folder = folder
        self.gate = gate = Ingress(options)
        self.root = folder/"house"
        self.lock = threading.RLock()
        self.workers = []
        self.home = self.service = None
        self.api = api or EdgeAPI()
        self.pending = {}
        config = private(folder)
        self.enrolled = (folder/"account.json").exists()
        self.approval = config._load("approval.json",4096) if (folder/"approval.json").exists() else {}
        self.pin = config._load("pin.json",4096) if (folder/"pin.json").exists() else None
        self.installed = self.root.is_dir()
        self.portal = self.setup()
        mounts = {"/manage":self.portal}
        default = self.portal
        if self.installed:
            lib.LibraryStore(self.root).check()
            store = lib.LibraryStore(self.root/".simulator-data")
            if not store.directory.is_dir() or not any(store.directory.iterdir()):
                raise ValueError("Missing installation. Restore an app backup.")
            os.environ.update(TRIMLIGHT_COMPANION_TOKEN=secrets.token_urlsafe(36),
                              TRIMLIGHT_HOME_DATA=str(self.root),
                              TRIMLIGHT_EDGE_PINS=self.approval.get("pin",""))
            default = create_companion(store=store,plans=Plans(self.root/".companion-plans"),
                                       api=self.api,mobile=gate,center=True)
            self.service = s = default.extensions["companion"]
            self.lock = s.lock
            self.home = Household(s)
            if self.pin and gate.family:
                if not (re.fullmatch("[0-9a-f]{32}",self.pin["salt"]) and
                        re.fullmatch("[0-9a-f]{64}",self.pin["digest"])):
                    raise ValueError("Invalid PIN storage")
                config = dict(host=gate.address,range=str(gate.lan),**self.pin)
                mounts["/house"] = family_app(self.home,config,trusted=lambda **kw: True,ingress=gate)
                s.family_url = "house/"
        self.router = DispatcherMiddleware(default,mounts)

    def __call__(self,environ,start):
        if environ["PATH_INFO"]=="/health":
            ok = (environ.get("REMOTE_ADDR")==SUPERVISOR and
                  all(t.is_alive() for t in self.workers))
            return Response(status=200 if ok else 503)(environ,start)
        return self.router(environ,start)

    def setup(self):
        app = Flask("home_setup",static_folder=None)
        app.config["MAX_CONTENT_LENGTH"] = center_backup.MAXIMUM
        gate = self.gate

        @app.before_request
        def protect():
            result = gate.authorize()
            if not g.owner:
                abort(403)
            return result

        @app.after_request
        def secure(response):
            response.headers.update({"Cache-Control":"no-store","Referrer-Policy":"no-referrer",
                "X-Content-Type-Options":"nosniff","X-Frame-Options":"SAMEORIGIN",
                "Content-Security-Policy":"default-src 'none'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"})
            return response

        @app.get("/")
        def index():
            if not request.script_root:
                return redirect(g.prefix+"/manage/")
            return render_template_string((HERE/"setup.html").read_text(),ready=self.installed,
                    enrolled=self.enrolled,approved=bool(self.approval),family=bool(gate.family),
                    pin=bool(self.pin),csrf=g.mobile_csrf,prefix=g.prefix)

        @app.get("/setup.js")
        @app.get("/setup.css")
        def asset():
            return Response((HERE/request.path[1:]).read_text(),
                            mimetype="text/javascript" if request.path.endswith("js") else "text/css")

        @app.post("/<op>")
        def action(op):
            with self.lock:
                gate.recheck()
                try:
                    if op in ("inspect","restore") and not self.installed:
                        if request.mimetype!="application/octet-stream":
                            abort(415)
                        expected = request.headers.get("X-Review","") if op=="restore" else None
                        return jsonify(migrate(request.get_data(),self.root,expected))
                    if not self.installed or request.content_length is None or request.content_length>4096:
                        abort(409)
                    if request.mimetype!="application/json":
                        abort(415)
                    body = json.loads(request.get_data(),object_pairs_hook=lib.unique_object)
                    if not isinstance(body,dict):
                        abort(400)
                    return self.manage(op,body)
                except (ValueError,KeyError,TypeError,RecursionError,OSError,RuntimeError):
                    return jsonify(error="Unable to verify request. Check archive, storage and setup state."),409
        return app

    def manage(self,op,body):
        s = self.service
        if op=="backup" and not body:
            with tempfile.TemporaryDirectory(dir=self.folder) as tmp:
                file=Path(tmp)/"house.tlbackup"
                center_backup.backup(self.root,file)
                return Response(file.read_bytes(),mimetype="application/octet-stream")
        if op=="pin" and self.gate.family and not self.pin and set(body)=={"pin"}:
            salt=secrets.token_hex(16)
            pin=dict(salt=salt,digest=pin_digest(body["pin"],salt))
            control_center.save_private(self.folder,"pin.json",pin)
            self.pin=pin
            return jsonify(saved=True)
        if self.approval or s.armed or s.edge.selected is not None:
            abort(409)
        if op=="enroll" and self.enrolled:
            abort(409)
        if op=="enroll" and not self.enrolled and set(body)=={"client_id","client_secret"}:
            if (not re.fullmatch("[!-~]{1,256}",body["client_id"]) or
                    not isinstance(body["client_secret"],str) or not 1<=len(body["client_secret"])<=2048):
                abort(400)
            import companion_config
            if (Path.home()/".config"/"trimlight-companion"/"edge.json").exists():
                abort(409)
            companion_config.save(json.dumps(body))
            control_center.save_private(self.folder,"account.json",dict(version=1))
            self.enrolled=True
            return jsonify(saved=True)
        if not self.enrolled:
            abort(409)
        sim=s.adapter()
        s.store.verify(sim.record)
        layout=lib.revision(sim.zones)
        if op=="discover" and not body:
            devices=self.api.discover()
            self.pending={secrets.token_hex(16):(key,layout,g.binding) for key,row in devices.items()
                          if row["online"] and fingerprint(row["id"])==key}
            return jsonify(devices=[dict(name=devices[key]["name"],ticket=ticket)
                                    for ticket,(key,_,_) in self.pending.items()],zones=sim.zones)
        if op=="approve" and set(body)=={"ticket","confirm"} and body["confirm"] is True:
            key,reviewed,binding=self.pending.pop(body["ticket"])
            if reviewed!=layout or binding!=g.binding:
                abort(409)
            row=self.api.discover()[key]
            if not row["online"] or fingerprint(row["id"])!=key:
                abort(409)
            self.api.read(row["id"])
            self.gate.recheck()
            approval=dict(pin=key+":"+layout)
            control_center.save_private(self.folder,"approval.json",approval)
            self.approval=approval
            return jsonify(saved=True)
        abort(400)


def main():
    from waitress import create_server
    require_live()
    os.umask(0o077)
    os.environ.pop("SUPERVISOR_TOKEN",None)
    os.environ.update(HOME="/data/private",TRIMLIGHT_LIVE="1")
    options=json.loads(Path("/data/options.json").read_bytes(),object_pairs_hook=lib.unique_object)
    app=Deployment(Path.home(),options)
    # No host port mapping. Keep original headers for exact ingress checks.
    server=create_server(app,host="0.0.0.0",port=8099,threads=6,clear_untrusted_proxy_headers=False,
                         expose_tracebacks=False,max_request_body_size=center_backup.MAXIMUM)
    def stop(*_):
        raise SystemExit
    signal.signal(signal.SIGTERM,stop)
    try:
        if app.service:
            app.workers=[threading.Thread(target=target,daemon=True)
                         for target in (app.service.run,app.home.run)]
            for worker in app.workers:
                worker.start()
        server.run()
    finally:
        if app.home:
            app.home.stop.set()
            with app.lock:
                app.service.disabled=True
                app.service.armed=None
        server.close()


if __name__=="__main__":
    main()
