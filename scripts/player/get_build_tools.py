#!/usr/bin/env python3
"""Fetch the compiler and its files into build-tools/, without installing anything.

    python scripts/player/get_build_tools.py [--from DIR] [--check]

config/build_tools.json pins each file: its publisher's own address, size and
digest. Only the parts the build uses are unpacked. Microsoft's files may not
be passed on, so every PC fetches them from Microsoft and its user accepts the
terms (build_game.ps1 asks). Deleting build-tools/ removes everything.

Needs Python 3.14 for LLVM's .tar.zst; build_game.ps1 fetches that one first.
--from DIR takes files already downloaded; --check only says what is missing.
Standard library only.
"""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sys
import tarfile
import time
import urllib.parse
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[2]
DEST = ROOT / "build-tools"
TOOLS = ROOT / "config/build_tools.json"
CHUNK = 1 << 20


def pin(tool):
    """Changes with the file or with what is taken from it."""
    return hashlib.sha256(json.dumps([tool.get("sha256"), tool.get("sha512"), tool["extract"]]).encode()).hexdigest()


def missing(tools, dest):
    def have(t):
        stamp = dest / "installed" / t["id"]
        return stamp.is_file() and stamp.read_text().strip() == pin(t)
    return [t for t in tools if not have(t)]


def matches(tool, path):
    kind = "sha256" if "sha256" in tool else "sha512"
    if path.stat().st_size != tool["size"]:
        return False
    with open(path, "rb") as f:
        return hashlib.file_digest(f, kind).hexdigest() == tool[kind]


def download(tool, path, tries=5):
    """To path, going on from a part left by a dropped connection."""
    for n in range(tries):
        have = path.stat().st_size if path.is_file() else 0
        if have >= tool["size"]:
            break
        try:
            req = urllib.request.Request(tool["url"], headers={"User-Agent": "build-tools-fetch"})
            if have:
                req.add_header("Range", f"bytes={have}-")
            with urllib.request.urlopen(req, timeout=60) as r, open(path, "ab" if r.status == 206 else "wb") as f:
                while data := r.read(CHUNK):
                    f.write(data)
                    print(f"\r  {f.tell() / 1e6:5.0f} of {tool['size'] / 1e6:.0f} MB", end="", flush=True)
            print()
        except OSError as e:
            print(f"\n  Connection problem ({e}).")
            if n + 1 < tries:
                time.sleep(2 ** n)
    if not path.is_file() or path.stat().st_size < tool["size"]:
        raise SystemExit(f"Could not download {tool['id']}. Check the internet connection and try again.")


def target(tool, name):
    """Where an archive member goes below build-tools/, or None. 'dir/*' takes no subfolders."""
    name = urllib.parse.unquote(name)
    parts = PurePosixPath(name).parts[tool.get("strip", 0):]
    if not parts or ".." in parts or ":" in name or "\\" in name:
        return None
    name = "/".join(parts)
    for src, dst in tool["extract"]:
        if src.endswith("*"):
            if name.startswith(src[:-1]) and "/" not in name[len(src) - 1:]:
                return dst + name[len(src) - 1:]
        elif src.endswith("/"):
            if name.startswith(src):
                return dst + name[len(src):]
        elif name == src:
            return dst
    return None


@contextlib.contextmanager
def open_tar(path):
    if path.suffix != ".zst":
        with tarfile.open(path) as tar:
            yield tar
        return
    from compression import zstd
    # LLVM packs with a window above the default limit, which tarfile reports as "not a zstd file".
    window = zstd.DecompressionParameter.window_log_max
    with zstd.open(path, options={window: window.bounds()[1]}) as f, tarfile.open(fileobj=f, mode="r:") as tar:
        yield tar


def unpack(tool, archive, dest):
    count = 0

    def put(f, rel):
        nonlocal count
        out = dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "wb") as g:
            shutil.copyfileobj(f, g, CHUNK)
        count += 1

    if ".tar" in tool["url"]:
        links = {}
        with open_tar(archive) as tar:
            for m in tar:
                rel = target(tool, m.name)
                if rel and m.isfile():
                    with tar.extractfile(m) as f:
                        put(f, rel)
                elif rel and (m.issym() or m.islnk()):
                    links[rel] = m
            for rel, m in links.items():      # clang-cl.exe can be a link to clang.exe
                with tar.extractfile(m) as f:
                    put(f, rel)
    else:
        with zipfile.ZipFile(archive) as z:
            for i in z.infolist():
                rel = None if i.is_dir() else target(tool, i.filename)
                if rel:
                    with z.open(i) as f:
                        put(f, rel)
    for src, dst in tool["extract"]:
        if not (any((dest / dst).iterdir()) if dst.endswith("/") and (dest / dst).is_dir() else (dest / dst).is_file()):
            raise SystemExit(f"{tool['id']}: {src} is not in the archive")
    return count


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="source", type=Path, help="folder with files already downloaded")
    ap.add_argument("--dest", type=Path, default=DEST, help=argparse.SUPPRESS)
    ap.add_argument("--check", action="store_true", help="only list what is missing")
    a = ap.parse_args()
    tools = json.loads(TOOLS.read_text(encoding="utf-8"))
    if Path(sys.executable).resolve().parent == (a.dest / "python").resolve():
        # build_game.ps1 checked and unpacked the one running this.
        (a.dest / "installed").mkdir(exist_ok=True)
        (a.dest / "installed/python").write_text(pin(next(t for t in tools if t["id"] == "python")) + "\n")
    todo = missing(tools, a.dest)
    if a.check:
        for t in todo:
            print(f"{t['id']}: {t['size'] / 1e6:.0f} MB")
        return len(todo) > 0
    a.dest.mkdir(parents=True, exist_ok=True)
    for n, t in enumerate(todo, 1):
        name = urllib.parse.unquote(t["url"].rsplit("/", 1)[1])
        print(f"[{n}/{len(todo)}] {t['id']} from {urllib.parse.urlsplit(t['url']).hostname}", flush=True)
        if a.source:
            path = a.source / name
        else:
            path = a.dest / "downloads" / name
            path.parent.mkdir(exist_ok=True)
            download(t, path)
        if not path.is_file() or not matches(t, path):
            if not a.source:
                path.unlink(missing_ok=True)
            raise SystemExit(f"{name} is not the expected file, so it was not used. Try again; if it happens "
                             "again, please report it.")
        print(f"  {unpack(t, path, a.dest)} files unpacked", flush=True)
        stamp = a.dest / "installed" / t["id"]
        stamp.parent.mkdir(exist_ok=True)
        stamp.write_text(pin(t) + "\n")
        if not a.source:
            path.unlink()
    if (a.dest / "downloads").is_dir() and not any((a.dest / "downloads").iterdir()):
        os.rmdir(a.dest / "downloads")
    return 0


if __name__ == "__main__":
    sys.exit(main())
