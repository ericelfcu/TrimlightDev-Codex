"""Use the actual 1.106.6 client against an isolated Unix LocalAPI fixture only."""
import json
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import socketserver
import subprocess
import sys
import tempfile
import threading
import access

host="pi.synthetic.ts.net"


class Local(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        if self.path.startswith("/localapi/v0/status"):
            body=dict(BackendState="Running",Self=dict(DNSName=host+".",Online=True,
                      CapMap={"https":None},Capabilities=["https"]),CertDomains=[host],
                      CurrentTailnet=dict(MagicDNSSuffix="synthetic.ts.net",MagicDNSEnabled=True))
        elif self.path=="/localapi/v0/serve-config":
            body=self.server.config
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        assert self.path=="/localapi/v0/serve-config"
        if self.headers.get("Transfer-Encoding")=="chunked":
            chunks=[]
            while size:=int(self.rfile.readline(),16):
                chunks.append(self.rfile.read(size))
                assert self.rfile.read(2)==b"\r\n"
            assert self.rfile.readline()==b"\r\n"
            raw=b"".join(chunks)
        else:
            raw=self.rfile.read(int(self.headers["Content-Length"]))
        self.server.config=json.loads(raw)
        self.send_response(200)
        self.end_headers()


with tempfile.TemporaryDirectory() as tmp:
    sock=str(Path(tmp)/"localapi.sock")
    with socketserver.UnixStreamServer(sock,Local) as server:
        server.config=None
        threading.Thread(target=server.serve_forever,daemon=True).start()
        def cli(*args):
            return subprocess.check_output([sys.argv[1],"--socket="+sock,*args],timeout=10)
        assert cli("version").splitlines()[0].strip()==b"1.106.6"
        access.execute=lambda _,*args:cli(*args)
        assert access.identity()==host
        assert access.current()=={}
        cli("serve","--bg","--https=443","unix:"+str(access.SOCKET))
        assert access.current()==server.config==access.serve_config(host)
        cli("serve","--https=443","off")
        assert access.current()=={}
        server.shutdown()
        print("::notice::Tailscale 1.106.6 ARM64 CLI passed with fake LocalAPI")
