"""Exercise the packaged Caddy with loopback and a synthetic non-controller upstream."""
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import secrets


class Echo(BaseHTTPRequestHandler):
    def do_GET(self):
        ok=self.headers.get("X-V2-Proxy")==secret
        if self.headers.get("Host","").endswith(".ts.net"):
            ok=(self.headers.get("Host")==remote_host and self.headers.get("X-V2-Proxy")==remote_key
                and self.headers.get("X-V2-Peer")=="100.65.0.1" and not self.headers.get("Tailscale-User-Login"))
        self.send_response(200 if ok and
                           not any(k.lower().startswith(("forwarded","x-forwarded-")) for k in self.headers) else 422)
        self.end_headers()

    def log_message(self,*args):
        pass


secret=secrets.token_hex(32)
server=HTTPServer(("127.0.0.1",8765),Echo)
threading.Thread(target=server.serve_forever,daemon=True).start()
with tempfile.TemporaryDirectory() as d:
    # Simulate an installed IP-only site, then upgrade using its existing CA.
    for old in (True,False):
        path=Path(d)/"Caddyfile"
        text=Path("deploy/pi/Caddyfile").read_text().replace("@KEY@",secret)
        if old:
            text=text.replace("https://trimlight.local, ","")
        path.write_text(text.replace("bind 192.168.22.63","bind 127.0.0.1").replace("192.168.22.0/24","127.0.0.1/32"))
        proc=subprocess.Popen(["caddy","run","--adapter","caddyfile","--config",str(path)],
                              env={"HOME":d,"XDG_DATA_HOME":d,"PATH":"/usr/bin:/bin"})
        try:
            ca=Path(d)/"caddy/pki/authorities/local/root.crt"
            host="192.168.22.63"
            def request(*extra, name=None):
                target=name or host
                return subprocess.run(["curl","-so","/dev/null","-w","%{http_code}",
                   "--max-time","2","--connect-to",target+":443:127.0.0.1:443","--cacert",str(ca),
                   *extra,"https://"+target+"/"],capture_output=True,text=True).stdout
            for _ in range(60):
                if proc.poll() is not None:
                    raise AssertionError("Caddy exited")
                if ca.exists() and request()=="200":
                    break
                time.sleep(.2)
            assert request()=="200"
            if old:
                original=ca.read_bytes()
                host="trimlight.local"
                assert request()=="000"
                continue
            assert ca.read_bytes()==original
            for host in ("trimlight.local","192.168.22.63","trimlight.local"):
                for _ in range(50):
                    if request()=="200":
                        break
                    time.sleep(.2)
                assert request()=="200",host
                assert request("-H","Host: foreign.invalid")=="403"
                for spoof in ("X-V2-Proxy","Forwarded","X-Real-IP","X-Forwarded-For","X-Forwarded-Host","X-Forwarded-Proto","X-Forwarded-Port"):
                    assert request("-H",spoof+": attacker")=="403",spoof
                assert request("--interface","127.0.0.2")=="403"
                print("HTTPS trusted CA, backend headers, spoof and peer checks passed",host)
            with ThreadPoolExecutor(max_workers=2) as pool:
                both=[pool.submit(request,name=n) for n in ("trimlight.local","192.168.22.63")]
                assert [task.result() for task in both]==["200","200"]
            assert ca.read_bytes()==original
        finally:
            proc.terminate()
            proc.wait(timeout=10)

# Real packaged Unix Caddy gateway, simulated Serve HTTP after TLS termination.
import access
import json
with tempfile.TemporaryDirectory() as d:
    remote_host="pi.synthetic.ts.net"
    access.SOCKET=Path(d)/"http.sock"
    remote_key=secrets.token_hex(32)
    config=Path(d)/"gateway.json"
    config.write_text(json.dumps(access.gateway(remote_host,remote_key)))
    proc=subprocess.Popen(["caddy","run","--config",str(config)],
                          env={"HOME":d,"XDG_DATA_HOME":d,"PATH":"/usr/bin:/bin"})
    try:
        def via(name=remote_host,proto="https",extra=()):
            args=["curl","--unix-socket",str(access.SOCKET),"-so","/dev/null","-w","%{http_code}",
                  "--max-time","2","-H","X-Forwarded-For: 100.65.0.1","-H","X-Forwarded-Host: "+name,
                  "-H","X-Forwarded-Proto: "+proto,"-H","Tailscale-User-Login: synthetic"]
            return subprocess.run([*args,*extra,"http://localhost/"],capture_output=True,text=True).stdout
        for _ in range(40):
            if proc.poll() is not None:
                raise AssertionError("Remote Caddy exited")
            if access.SOCKET.is_socket():
                break
            time.sleep(.2)
        assert via()=="200",via()
        for header in ("X-V2-Proxy","X-V2-Peer","Tailscale-Funnel-Request","Forwarded","X-Real-IP"):
            assert via(extra=("-H",header+": attacker"))=="403",header
        assert via(proto="http")=="403"
        assert via(name="other.synthetic.ts.net")=="403"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
