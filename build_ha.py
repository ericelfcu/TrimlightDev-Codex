"""Build a reproducible source bundle from the release allowlist only."""
from pathlib import Path
import gzip
import io
import tarfile
from build_home import FILES

ROOT = Path(__file__).resolve().parent
BUNDLE = ROOT/"ha_home"/"platform.tgz"


def bundle():
    output = io.BytesIO()
    with tarfile.open(fileobj=output,mode="w") as archive:
        for name in sorted(FILES):
            if not (name.startswith(("trimlight-web/","family/")) or name.endswith(".py")):
                continue
            path = ROOT/name
            if not path.is_file() or path.resolve()!=path or path.stat().st_nlink!=1:
                raise ValueError(name)
            raw = path.read_bytes().replace(b"\r\n",b"\n")
            info = tarfile.TarInfo(name)
            info.size = len(raw)
            archive.addfile(info,io.BytesIO(raw))
    return gzip.compress(output.getvalue(),mtime=0,compresslevel=9)


if __name__=="__main__":
    BUNDLE.write_bytes(bundle())
