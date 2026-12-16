"""Opt-in Companion ingress. Only the loopback proxy speaks to the WSGI server."""
from hashlib import sha256
from ipaddress import IPv4Address, IPv4Network
import re
import secrets
from threading import Lock
import time

from flask import Response, abort, g, jsonify, redirect, render_template_string, request

PRIVATE = tuple(map(IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
COOKIE = "__Host-companion"
LOGIN = "__Host-companion-login"
TTL = 1800
MARKER = "X-Companion-Gateway"


def address(value):
    ip = IPv4Address(value)
    if not any(ip in network for network in PRIVATE) or ip.packed[-1] in (0, 255):
        raise ValueError("Use a private home IPv4 address.")
    return ip


class MobileAccess:
    def __init__(self, host, clients, password):
        ip = address(host)
        self.host = str(ip)
        self.authority = f"{ip}:8443"
        self.origin = "https://" + self.authority
        self.clients = {address(client) for client in clients}
        if not self.clients or ip in self.clients or any(
                client not in IPv4Network((ip, 24), strict=False) for client in self.clients):
            raise ValueError("Choose phones on the same home /24 as this PC.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", password):
            raise ValueError("Use a separate random mobile password of 32 to 128 letters and digits.")
        self.digest = sha256(password.encode()).digest()
        self.gateway = secrets.token_hex(32)
        self.lock = Lock()
        self.sessions = {}
        self.network_guard = None
        self.failures = []

    def config(self):
        # Values interpolated here are canonical IPv4 addresses and random hex.
        peers = " ".join(map(str, sorted(self.clients)))
        return f"""{{
    admin off
    persist_config off
    auto_https disable_redirects
    skip_install_trust
    servers {{
        protocols h1 h2
    }}
}}
{self.origin} {{
    bind {self.host}
    tls internal
    @blocked not remote_ip {peers}
    respond @blocked 403
    reverse_proxy 127.0.0.1:5003 {{
        header_up {MARKER} {self.gateway}
        header_up -Authorization
        lb_retries 0
        transport http {{
            keepalive off
        }}
    }}
}}
"""

    def recheck(self):
        # A queued physical action may outlive a logout or session expiry.
        if g.get("mobile_csrf"):
            with self.lock:
                entry = self.sessions.get(request.cookies.get(COOKIE))
                if not entry or entry[0] <= time.monotonic() or entry[1] != g.mobile_csrf:
                    abort(401)

    def authorize(self, login):
        if (request.environ.get("HTTP_HOST") != self.authority
                or not secrets.compare_digest(request.headers.get(MARKER, "").encode(), self.gateway.encode())):
            abort(403)
        if request.method == "POST" and request.headers.get("Origin") != self.origin:
            abort(403)
        if self.network_guard and not self.network_guard(force=request.method == "POST"):
            abort(403)
        now = time.monotonic()
        sid = request.cookies.get(COOKIE, "")
        with self.lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v[0] > now}
            if request.path == "/mobile/login" and request.method == "POST":
                if request.mimetype != "application/x-www-form-urlencoded":
                    abort(415)
                nonce = request.cookies.get(LOGIN, "")
                if not nonce or not secrets.compare_digest(nonce.encode(), request.form.get("nonce", "").encode()):
                    abort(403)
                self.failures = [t for t in self.failures if now - t < 60]
                if len(self.failures) >= 5:
                    abort(429)
                supplied = request.form.get("password", "")
                if not secrets.compare_digest(sha256(supplied.encode()).digest(), self.digest):
                    self.failures.append(now)
                    return Response("Sign-in failed. Go back and try again.", 401)
                self.sessions.pop(sid, None)
                if len(self.sessions) >= 16:
                    abort(429)
                sid = secrets.token_urlsafe(32)
                self.sessions[sid] = (now + TTL, secrets.token_urlsafe(32))
                response = redirect("/", code=303)
                response.delete_cookie(LOGIN, secure=True, httponly=True, samesite="Strict")
                response.set_cookie(COOKIE, sid, secure=True, httponly=True, samesite="Strict", max_age=TTL)
                return response
            if sid not in self.sessions:
                if request.path == "/" and request.method == "GET":
                    g.signin = secrets.token_urlsafe(24)
                    nonce = secrets.token_urlsafe(32)
                    response = Response(render_template_string(login, nonce=nonce, style_nonce=g.signin), mimetype="text/html")
                    response.set_cookie(LOGIN, nonce, secure=True, httponly=True, samesite="Strict", max_age=300)
                    return response
                return jsonify(error="Mobile session expired. Reload to sign in."), 401
            g.mobile_csrf = self.sessions[sid][1]
            if request.method == "POST":
                token = request.headers.get("X-CSRF-Token", "").encode()
                if not secrets.compare_digest(token, g.mobile_csrf.encode()):
                    abort(403)
                if request.path == "/mobile/logout":
                    del self.sessions[sid]
                    response = Response(status=204)
                    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="Strict")
                    return response
