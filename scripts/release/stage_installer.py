#!/usr/bin/env python3
"""Collect what the setup program installs, and nothing from the game.

    python scripts/release/stage_installer.py --out out/installer/app [--launcher EXE] [--worktree]

Takes the tracked files of HEAD (--worktree: the working tree, for testing),
less the development-only ones, and the pinned ps3recomp with this repo's
patch as runtime/ps3recomp. Every file then goes through the checks of
scripts/check_no_game_files.py; one refusal stops the build.
"""
import argparse
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from check_no_game_files import verdict  # noqa: E402

# Not needed to build or play.
SKIP = (".github/", ".githooks/", "docs/", "scripts/test/", "scripts/release/", "scripts/ghidra/",
        "scripts/diag/", "patches/", "packaging/", "launcher/modern/", "launcher/rust/")
SKIP_FILES = {"AGENTS.md", "CLAUDE.md", "ROADMAP.md", "CHANGELOG.md", ".gitignore", ".gitattributes",
              "Setup and play.cmd", "Slipstream Launcher.cmd", "play.cmd"}
# fw_spu/ holds PS3 firmware modules (*.prx). Upstream carries them; this must not.
SKIP_RUNTIME = ("fw_spu/", "scratch/", "docs/", "tests/", "templates/", "packaging/", ".github/")

SOURCE = (".c", ".h", ".cpp", ".hpp", ".inc", ".py", ".txt", ".md")


def git(path, *args, **kw):
    # Line endings as in a normal Windows checkout: the runtime patch is made against that.
    return subprocess.run(["git", "-C", str(path), "-c", "core.autocrlf=true", *args],
                          check=True, capture_output=True, **kw).stdout


def unpack(data, dest):
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(dest, filter="data")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--runtime", type=Path, default=Path(os.environ.get("PS3RECOMP_DIR") or ROOT.parent / "ps3recomp-slipstream"),
                    help="any clone of ps3recomp that holds the pinned commit; only read")
    ap.add_argument("--launcher", type=Path, default=ROOT / "launcher/rust/target/release/slipstream-launcher.exe")
    ap.add_argument("--worktree", action="store_true", help="use uncommitted files too (testing only)")
    a = ap.parse_args()
    out = a.out.resolve()
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)

    if a.worktree:
        for name in git(ROOT, "ls-files", "-z", "--cached", "--others", "--exclude-standard").decode().split("\0"):
            if name and (ROOT / name).is_file():
                (out / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, out / name)
    else:
        unpack(git(ROOT, "archive", "--format=tar", "HEAD"), out)
    for p in sorted(out.rglob("*")):
        name = p.relative_to(out).as_posix()
        if p.is_file() and (name.startswith(SKIP) or name in SKIP_FILES):
            p.unlink()

    pin = json.loads((ROOT / "config/ps3recomp.json").read_text())
    runtime = out / "runtime/ps3recomp"
    runtime.mkdir(parents=True)
    unpack(git(a.runtime, "archive", "--format=tar", pin["commit"]), runtime)
    # Outside any repository: inside one, git apply skips every path without saying so.
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(runtime.parent)}
    subprocess.run(["git", "-c", "core.autocrlf=true", "apply", "--whitespace=nowarn", str(ROOT / pin["patch"])],
                   cwd=runtime, env=env, check=True)
    for p in sorted(runtime.rglob("*")):
        if p.is_file() and p.relative_to(runtime).as_posix().startswith(SKIP_RUNTIME):
            p.unlink()

    if not a.launcher.is_file():
        raise SystemExit(f"Launcher missing: {a.launcher} (cargo build --release in launcher/rust)")
    refused = []
    for p in sorted(out.rglob("*")):
        if p.is_file():
            data = p.read_bytes()
            name = p.relative_to(out).as_posix()
            if name.startswith("runtime/ps3recomp/") and p.suffix in SOURCE and b"\0" not in data:
                continue      # text source; libs/input/ and the 1 MB renderer are the runtime's own
            why = verdict(name, len(data), data[:4096])
            if why:
                refused.append(f"{p.relative_to(out)}: {why}")
    if refused:
        raise SystemExit("Refused, may be game data:\n" + "\n".join(refused))
    shutil.copyfile(a.launcher, out / "slipstream-launcher.exe")
    for p in sorted((d for d in out.rglob("*") if d.is_dir()), reverse=True):
        if not any(p.iterdir()):
            p.rmdir()
    files = [p for p in out.rglob("*") if p.is_file()]
    print(f"{len(files)} files, {sum(p.stat().st_size for p in files) / 2**20:.1f} MB -> {out}")


if __name__ == "__main__":
    main()
