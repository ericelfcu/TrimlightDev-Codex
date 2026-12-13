"""Local, interactive key enrollment. Never connects to Trimlight."""
from getpass import getpass
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
import warnings

from trimlight_safety import require_live


def save(raw):
    require_live()
    if os.name == "nt":
        from keyring.backends.Windows import WinVaultKeyring
        WinVaultKeyring().set_password("Trimlight Companion", "edge", raw)
        return
    root = Path.home() / ".config" / "trimlight-companion"
    if root.resolve() != root:
        raise ValueError("Linked directory")
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Unsafe configuration directory")
    stream = tempfile.NamedTemporaryFile(dir=root, delete=False)
    path = Path(stream.name)
    try:
        with stream:
            stream.write(raw.encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(path, root / "edge.json")
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        path.unlink(missing_ok=True)


def main():
    require_live()
    if not sys.stdin.isatty():
        raise SystemExit("Run setup in a private interactive terminal.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error")
            client = getpass("Local Trimlight client ID (hidden): ")
            secret = getpass("Local Trimlight client secret (hidden): ")
        raw = json.dumps(dict(client_id=client, client_secret=secret), ensure_ascii=False)
        if not re.fullmatch("[!-~]{1,256}", client) or not secret or len(raw.encode()) > 2048:
            raise ValueError("Invalid keys")
        if input("Replace the local Companion credentials? Type SAVE: ") == "SAVE":
            save(raw)
            print("Stored locally. No controller request was made.")
    except Exception:
        raise SystemExit("Enrollment failed. Check the private directory or Windows keyring and input.") from None


if __name__ == "__main__":
    main()
