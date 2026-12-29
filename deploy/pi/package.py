"""Build on native Trixie arm64 with the release's predownloaded wheels."""
from pathlib import Path
from hashlib import sha256
import runpy
import sys
import tarfile
import tempfile
import shutil
import re

root=Path(__file__).resolve().parents[2]
files=runpy.run_path(str(root/"deploy/v2/package.py"))["FILES"]
files=[f for f in files if f.startswith("v2/") or f.endswith(".py")]
files+=["ARCHITECTURAL.md","PI.md","TAILSCALE.md","deploy/pi/access.py","deploy/pi/trimlight","deploy/pi/install.sh","deploy/pi/Caddyfile"]
files+=sorted(str(p.relative_to(root)) for p in (root/"deploy/pi").glob("trimlight-*.*")
              if p.suffix in (".service",".timer"))


def checksum(p):
    return sha256(p.read_bytes()).hexdigest()+"  "+p.name+"\n"


def build(version,wheels,out):
    if not re.fullmatch("[0-9a-f]{40}",version) or not list(wheels.glob("*.whl")):
        raise ValueError("Release revision or wheels missing")
    out.mkdir(exist_ok=True)
    name="trimlight-pi-"+version[:12]
    path=out/(name+".tar.gz")
    with tempfile.TemporaryDirectory() as d:
        tree=Path(d)/name
        for f in files:
            (tree/f).parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(root/f,tree/f)
        (tree/"wheels").mkdir()
        for wheel in wheels.glob("*.whl"):
            shutil.copyfile(wheel,tree/"wheels"/wheel.name)
        (tree/"VERSION").write_text(version+"\n")
        manifest="".join(sha256(f.read_bytes()).hexdigest()+"  "+str(f.relative_to(tree))+"\n"
                         for f in sorted(tree.rglob("*")) if f.is_file())
        (tree/"MANIFEST.sha256").write_text(manifest)
        with tarfile.open(path,"w:gz") as tar:
            tar.add(tree,arcname=name)
    path.with_suffix(".gz.sha256").write_text(checksum(path))
    shutil.copyfile(root/"PI.md",out/"PI.md")
    shutil.copyfile(root/"TAILSCALE.md",out/"TAILSCALE.md")
    print(checksum(path))


if __name__=="__main__":
    build(sys.argv[1],Path(sys.argv[2]),Path(sys.argv[3]))
