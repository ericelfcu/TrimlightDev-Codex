"""Only Supervisor ingress may assert user identity. No host port or proxy fallback."""
import hashlib
import ipaddress
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from flask import Response, abort, g, redirect, request

from trimlight_home import network

SUPERVISOR = "172.30.32.2"
CORE = "172.30.32.1"
TTL = 1800


class Ingress:
    ingress = True

    def __init__(self, options, clock=time.monotonic):
        self.origin = options["ha_origin"]
        url = urlsplit(self.origin)
        if (not re.fullmatch(r"https://[a-z0-9.-]+(?::[1-9][0-9]{0,4})?", self.origin)
                or not url.hostname or url.port == 0):
            raise ValueError("Use the exact direct HTTPS origin of Home Assistant")
        self.host, self.authority = url.hostname, url.netloc
        self.address = options["home_address"]
        self.lan = network(self.address,options["home_subnet"])
        self.admins = self.ids(options["administrator_ids"])
        self.family = self.ids(options["family_ids"])
        if self.admins & self.family:
            raise ValueError("Choose separate administrator and family accounts")
        self.clock = clock
        self.lock = threading.Lock()
        self.sessions = {}

    @staticmethod
    def ids(values):
        if (type(values) is not list or len(values)>64 or
                any(not isinstance(v,str) or not re.fullmatch("[0-9a-f]{32}",v) for v in values)):
            raise ValueError("Use Home Assistant user IDs")
        return set(values)

    def identify(self):
        h = request.headers
        path = h.get("X-Ingress-Path","")
        uid = h.get("X-Remote-User-Id","")
        cookie = request.cookies.get("ingress_session","")
        if (request.remote_addr != SUPERVISOR or h.get("X-Hass-Source") != "core.ingress"
                or not re.fullmatch(r"/api/hassio_ingress/[a-zA-Z0-9_-]{16,256}",path)
                or not cookie or h.get("X-Forwarded-Proto") != "https"
                or h.get("X-Forwarded-Host") != self.authority
                or h.get("Host") != self.authority
                or any(k in h for k in ("Forwarded","X-Real-IP","X-Companion-Gateway","X-Companion-Peer"))
                or request.method not in ("GET","POST")
                or h.get("Sec-Fetch-Site") not in (None,"same-origin","none")
                or (request.method=="POST" and h.get("Origin")!=self.origin)):
            abort(403)
        # Core appends its direct client. Supervisor appends Core on TCP,
        # but does not append anything for the Unix socket transport.
        chain = [part.strip() for part in h.get("X-Forwarded-For","").split(",")]
        if len(chain)>1 and chain[1:] != [CORE]:
            abort(403)
        try:
            peer = ipaddress.IPv4Address(chain[0])
        except ValueError:
            abort(403)
        if peer not in self.lan.hosts():
            abort(403)
        if uid in self.admins and "system-admin" in h.get("X-Remote-User-Groups","").split(","):
            g.owner = True
        elif uid in self.family:
            g.owner = False
        else:
            abort(403)
        g.prefix = path
        g.binding = hashlib.sha256(repr((uid,cookie,path,str(peer))).encode()).hexdigest()

    def authorize(self, login=None):
        self.identify()
        if not g.owner:
            if request.method=="GET" and request.path=="/":
                return redirect(g.prefix+"/house/")
            abort(403)
        now = self.clock()
        with self.lock:
            self.sessions = {k:v for k,v in self.sessions.items() if v[0]>now}
            if request.method=="GET" and request.path=="/" and g.binding not in self.sessions:
                if len(self.sessions)>=64:
                    abort(429)
                self.sessions[g.binding] = (now+TTL,secrets.token_urlsafe(32))
            if g.binding not in self.sessions:
                abort(401)
            g.mobile_csrf = self.sessions[g.binding][1]
            if request.method=="POST":
                token = request.headers.get("X-CSRF-Token","")
                if not secrets.compare_digest(token.encode(),g.mobile_csrf.encode()):
                    abort(403)
                if request.path=="/mobile/logout":
                    self.sessions.pop(g.binding)
                    return Response(status=204)

    def recheck(self):
        with self.lock:
            expiry, token = self.sessions.get(g.binding,(0,None))
            if token != g.mobile_csrf or expiry<=self.clock():
                abort(401)
