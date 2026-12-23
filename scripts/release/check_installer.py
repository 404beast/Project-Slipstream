#!/usr/bin/env python3
"""Install the setup program silently in a temporary folder, check it, uninstall it.

    python scripts/release/check_installer.py Project-Slipstream-Setup-0.1.0.exe

Checks that the files needed to build are there, that no game file is, that
an update replaces old files, that a save survives both, and that nothing else is left. It does not build
or start the game.
"""
from pathlib import Path
import subprocess
import sys
import tempfile
import time

NEEDED = ("slipstream-launcher.exe", "CMakeLists.txt", "LICENSE", "scripts/build.cmd",
          "scripts/player/build_game.ps1", "scripts/player/build_game.py",
          "scripts/player/get_build_tools.py", "config/build_tools.json", "config/spu_images_bcus98296.json",
          "runtime/ps3recomp/tools/ppu_lifter.py", "runtime/ps3recomp/LICENSE")
BAD = {".elf", ".self", ".sprx", ".prx", ".bin", ".pkg", ".vol", ".iso", ".sfo", ".rap", ".edat"}


def main():
    setup = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "With Space" / "Slipstream"
        install = [str(setup), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS",
                        f"/DIR={app}", f"/LOG={Path(tmp) / 'install.log'}"]
        subprocess.run(install, check=True, timeout=300)
        missing = [n for n in NEEDED if not (app / n).is_file()]
        bad = [str(p) for p in app.rglob("*") if p.suffix.lower() in BAD]
        assert not missing, f"missing: {missing}"
        assert not bad, f"game or firmware files: {bad}"
        save = app / "gamedata/save.txt"
        save.parent.mkdir()
        save.write_text("keep")
        (app / "build").mkdir()
        (app / "build/gt6.exe").write_text("made by the build")
        (app / "scripts/old.py").write_text("from an earlier version")
        subprocess.run(install, check=True, timeout=300)          # an update over it
        assert save.is_file(), "the update removed a save"
        assert not (app / "build").exists() and not (app / "scripts/old.py").exists(), "the update kept old files"
        (app / "build").mkdir()
        (app / "build/gt6.exe").write_text("made by the build")
        subprocess.run([str(app / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], check=True, timeout=300)
        for _ in range(60):          # the uninstaller finishes from a copy of itself
            left = sorted(p.relative_to(app).as_posix() for p in app.rglob("*") if p.is_file())
            if left == ["gamedata/save.txt"]:
                break
            time.sleep(0.5)
        assert left == ["gamedata/save.txt"], f"left after uninstalling: {left[:20]}"
    print("PASS: installs, holds no game files, updates, uninstalls and keeps saves")


if __name__ == "__main__":
    main()
