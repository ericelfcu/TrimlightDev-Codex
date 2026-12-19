"""Exercise the packaged Caddy with loopback and a synthetic non-controller upstream."""
from http.server import BaseHTTPRequestHandler,HTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import time
import secrets


class Echo(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200 if self.headers.get("X-V2-Proxy")==secret and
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
        path.write_text(text.replace("192.168.22.63","127.0.0.1").replace("192.168.22.0/24","127.0.0.1/32"))
        proc=subprocess.Popen(["caddy","run","--adapter","caddyfile","--config",str(path)],
                              env={"HOME":d,"XDG_DATA_HOME":d,"PATH":"/usr/bin:/bin"})
        try:
            ca=Path(d)/"caddy/pki/authorities/local/root.crt"
            host="127.0.0.1"
            def request(*extra):
                return subprocess.run(["curl","-so","/dev/null","-w","%{http_code}",
                   "--max-time","2","--resolve",host+":443:127.0.0.1","--cacert",str(ca),
                   *extra,"https://"+host+"/"],capture_output=True,text=True).stdout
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
            for host in ("trimlight.local","127.0.0.1","trimlight.local"):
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
        finally:
            proc.terminate()
            proc.wait(timeout=10)
