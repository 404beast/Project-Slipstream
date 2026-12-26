"""get_build_tools.py against small made-up archives and a local server; nothing is downloaded.

    python scripts/test/build_tools.py
"""
import contextlib
import hashlib
import http.server
import io
import json
from pathlib import Path
import sys
import tarfile
import tempfile
import threading
import urllib.parse
import zipfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/player"))
import get_build_tools as g  # noqa: E402

# The real list: our own rules about it.
real = json.loads(g.TOOLS.read_text(encoding="utf-8"))
assert len({t["id"] for t in real}) == len(real)
for t in real:
    url = urllib.parse.urlsplit(t["url"])
    assert url.scheme == "https" and t["license"].startswith("https://") and t["size"] > 0, t["id"]
    assert len(t.get("sha256", "")) == 64 or len(t.get("sha512", "")) == 128, t["id"]
    if t["publisher"] == "Microsoft":
        assert url.hostname in ("download.visualstudio.microsoft.com", "api.nuget.org"), t["id"]

z = io.BytesIO()
with zipfile.ZipFile(z, "w") as f:
    f.writestr("a/lib/x64/one%2B.lib", b"one")
    f.writestr("a/lib/x64/store/two.lib", b"two")
    f.writestr("a/inc/sub/h.h", b"h" * 300000)
    f.writestr("a/inc/../../evil.h", b"evil")
    f.writestr("other.txt", b"other")
t = io.BytesIO()
with tarfile.open(fileobj=t, mode="w:xz") as f:
    def add(name, data=b"", link=None, kind=tarfile.SYMTYPE):
        i = tarfile.TarInfo(name)
        if link:
            i.type, i.linkname = kind, link
            f.addfile(i)
        else:
            i.size = len(data)
            f.addfile(i, io.BytesIO(data))
    add("top/bin/clang-cl.exe", link="clang.exe")
    add("top/bin/clang.exe", b"compiler")
    add("top/bin/lld-link.exe", link="top/bin/clang.exe", kind=tarfile.LNKTYPE)
FILES = {"/x%2B.zip": z.getvalue(), "/y.tar.xz": t.getvalue()}
TAR = "/y.tar.xz"
try:
    from compression import zstd        # Python 3.14, which the players' build uses
    with tarfile.open(fileobj=io.BytesIO(t.getvalue())) as f:
        plain = f.fileobj.seek(0) or f.fileobj.read()
    TAR, C = "/y.tar.zst", zstd.CompressionParameter
    c = zstd.ZstdCompressor(options={C.window_log: 30, C.enable_long_distance_matching: 1})     # as LLVM does
    FILES[TAR] = c.compress(plain) + c.flush()
except ImportError:
    pass


class Server(http.server.BaseHTTPRequestHandler):
    cut = True      # the first answer breaks off, as a bad connection does

    def do_GET(self):
        data, start = FILES[self.path], 0
        if r := self.headers.get("Range"):
            start = int(r[6:-1])
            self.send_response(206)
        else:
            self.send_response(200)
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        data = data[start:]
        if Server.cut:
            Server.cut = False
            data = data[:len(data) // 2]
        self.wfile.write(data)

    def log_message(self, *a):
        pass


def run(*args):
    sys.argv = ["get_build_tools.py", *map(str, args)]
    with contextlib.redirect_stdout(io.StringIO()):
        return g.main()


g.time.sleep = lambda s: None
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    dest = d / "build-tools"

    def tool(id, path, extract, **kw):
        return dict(id=id, url=f"http://127.0.0.1:{srv.server_port}{path}", size=len(FILES[path]),
                    sha256=hashlib.sha256(FILES[path]).hexdigest(), extract=extract, **kw)
    tools = [tool("zip", "/x%2B.zip", [["a/lib/x64/*", "lib/"], ["a/inc/", "inc/"]]),
             tool("tar", TAR, [["bin/clang-cl.exe", "bin/clang-cl.exe"], ["bin/lld-link.exe", "bin/lld-link.exe"]], strip=1)]
    g.TOOLS = d / "tools.json"
    g.TOOLS.write_text(json.dumps(tools))
    assert run("--dest", dest, "--check") == 1
    assert run("--dest", dest) == 0
    got = {p.relative_to(dest).as_posix(): p.read_bytes() for p in dest.rglob("*") if p.is_file() and "installed" not in p.parts}
    assert got == {"lib/one+.lib": b"one", "inc/sub/h.h": b"h" * 300000, "bin/clang-cl.exe": b"compiler",
                   "bin/lld-link.exe": b"compiler"}, got.keys()
    assert not (d / "evil.h").exists() and not (dest / "downloads").exists() and not Server.cut
    assert run("--dest", dest, "--check") == 0
    # A new pin fetches that one again; a wrong file is refused and leaves no stamp.
    tools[0]["sha256"] = "0" * 64
    g.TOOLS.write_text(json.dumps(tools))
    assert [x["id"] for x in g.missing(tools, dest)] == ["zip"]
    try:
        run("--dest", dest)
        raise AssertionError("a wrong digest was accepted")
    except SystemExit as e:
        assert "not the expected file" in str(e)
    assert [x["id"] for x in g.missing(tools, dest)] == ["zip"] and not (dest / "downloads/x+.zip").exists()
srv.shutdown()
# A script named like a standard module replaces it for every script beside it.
clash = [p.name for d in ("scripts", "scripts/player") for p in (ROOT / d).glob("*.py") if p.stem in sys.stdlib_module_names]
assert not clash, f"named like a standard module: {clash}"
print("PASS: list, dropped connection, unpacking, links, wrong file, repeat run; archive " + TAR[3:])
