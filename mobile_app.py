"""Explicit home-network launcher. Never imported by the standard launchers."""
import argparse
from contextlib import contextmanager
from getpass import getpass
import os
from pathlib import Path
import subprocess
import threading

from trimlight_companion import create_companion
from trimlight_edge import enabled
from trimlight_mobile import MobileAccess


@contextmanager
def gateway(access, executable):
    access.check_network()
    binary = Path(executable)
    if (str(executable).replace(chr(92), "/").startswith("//")
            or not binary.is_absolute() or not binary.is_file()):
        raise ValueError("Supply the absolute path to the trusted Caddy executable.")
    # Pass neither API keys nor dashboard passwords to the proxy. Never put
    # the per-process gateway marker on disk, in argv, or in proxy logs.
    allowed = {"SYSTEMROOT", "WINDIR", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
               "HOME", "TMP", "TEMP", "TMPDIR", "XDG_DATA_HOME", "XDG_CONFIG_HOME"}
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    with subprocess.Popen([str(binary), "run", "--config", "-", "--adapter", "caddyfile"],
                          env=env, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL) as proxy:
        try:
            proxy.stdin.write(access.config().encode("ascii"))
            proxy.stdin.close()
            try:
                proxy.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
            else:
                raise RuntimeError("Caddy failed to start. Check the IP, Caddy version and port.")
            yield proxy
        finally:
            if proxy.poll() is None:
                proxy.terminate()



def launch(access, executable):
    from waitress import create_server

    app = create_companion(mobile=access, center=True)
    # Reserve the loopback backend before starting the only LAN listener.
    server = create_server(app, host="127.0.0.1", port=5003, threads=6,
                           clear_untrusted_proxy_headers=True, expose_tracebacks=False,
                           max_request_body_size=65536, max_request_header_size=16384)
    try:
        with gateway(access, executable) as proxy:
            threading.Thread(target=server.run, daemon=True).start()
            threading.Thread(target=app.extensions["companion"].run, daemon=True).start()
            print("Phone address:", access.origin + "/")
            print("PC address: http://127.0.0.1:5003/   Stop both with Ctrl+C.")
            proxy.wait()
            raise RuntimeError("Caddy stopped. Restart to restore mobile access.")
    finally:
        server.close()
def main():
    parser = argparse.ArgumentParser(description="Enable private Wi-Fi access for this run only.")
    parser.add_argument("--enable-mobile", action="store_true", required=True)
    parser.add_argument("--caddy", required=True)
    args = parser.parse_args()
    enabled()
    host = input("PC home IPv4 address: ").strip()
    clients = input("Approved phone/tablet IPv4 addresses, separated by spaces: ").split()
    password = getpass("Separate mobile password (32+ random letters and digits): ")
    if password == os.environ.get("TRIMLIGHT_COMPANION_TOKEN"):
        raise ValueError("Choose a different mobile password.")
    launch(MobileAccess(host, clients, password), args.caddy)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopping Companion.")
