"""CI-only Windows endpoints of the synthetic Windows -> ARM64 -> Windows test."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch
from test_v2_pi import ApplianceTests
from v2 import archives, desktop, platform
from v2.engine import Engine


def main(direction):
    with tempfile.TemporaryDirectory() as work:
        root=Path(work).resolve()
        e=Engine(root/"edge",platform.Physical(None))
        source=Path("ci-win.json")
        if direction=="send":
            fixture=ApplianceTests()
            fixture.setUp()
            try:
                with e.session() as s:
                    s.update(fixture.s)
                    s["photos"]=[dict(s["photos"][0],name=f"View {i}",
                        points=[[[i,i],[9999,9999]] for _ in range(18)]) for i in range(15)]
                    e.save(s)
                with patch.object(desktop,"check_port"):
                    desktop.cold_backup(root,source)
            finally:
                fixture.doCleanups()
        elif direction=="return":
            before=archives.read_archive(source,False)
            platform.restore_household(e,Path("ci-return.json"))
            with e.session() as s:
                for field in ("record","owners","private","photos","plan"):
                    assert before[field]==s[field],field
                assert before["history"][0] in s["history"]
                assert s["source"]==before["pin"]
                assert not any(s.get(k) for k in ("pin","approvedWiring","review","authority","pending"))
                assert set(before["users"])==set(s["users"])
                for name,member in s["users"].items():
                    original=before["users"][name]
                    assert original.pop("token")!=member.pop("token")
                    assert original==member
        else:
            raise ValueError("Unknown fixture step")


if __name__=="__main__":
    main(sys.argv[1])
