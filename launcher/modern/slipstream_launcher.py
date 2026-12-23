#!/usr/bin/env python3
"""Project Slipstream launcher.

A local web UI (launcher/modern/ui) served on 127.0.0.1 and shown in a
chromeless Microsoft Edge window. It does three things:

* First-time setup: takes the player's own disc copy (an .iso, or the
  extracted folder), checks it is the locked target (docs/TARGET.md), and
  puts what the engine reads in place under the game root:
      input/EMAIN.ELF            decrypted executable (SHA-256 checked)
      input/pkg/PARAM.SFO
      input/pkg/USRDIR/GT.VOL    hard link when possible, else a copy
      input/target               "BCUS98296"
  The decrypted EMAIN.ELF comes from the player, or RPCS3 makes it from a
  temporary copy (--decrypt): the player's own rpcs3.exe, or the official
  build pinned in config/slipstream-player.json, which setup downloads, checks
  (SHA-256), uses once and deletes. RPCS3 holds the PS3 keys; none are here.
* Settings: reads and edits gt6_settings.toml line by line, keeping comments
  and keys it does not know. settings_schema.json lists what it shows.
* Play: starts build/gt6.exe with GT6_ROOT and GT6_SETTINGS set.

Python standard library only. Run it with:
    python launcher/modern/slipstream_launcher.py [--root DIR] [--exe PATH]
           [--browser | --no-window] [--port N]
"""
from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import os
import re
import secrets
import shutil
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
UI_DIR = HERE / "ui"
REPO = HERE.parent.parent
SCHEMA_FILE = HERE / "settings_schema.json"
PINS_FILE = REPO / "config" / "slipstream-player.json"
SYSTEM32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
VERSION = "1.0.0"

# The locked target, from docs/TARGET.md. Change both together.
TARGET = {
    "title_id": "BCUS98296",
    "region": "US",
    "app_ver": "01.00",
    "self_bytes": 8_843_160,
    "self_sha256": "a6e344cc539a1e806e4af5640dc48d62b838a07a16ef3ef15e05d71e60e728a1",
    "elf_bytes": 22_371_400,
    "elf_sha256": "fc834ef41709d38081a6aa01e5156a8295200600ae9214b87646da2f44f24f3f",
    "gtvol_bytes": 15_407_310_848,
}

CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def sha256_file(path: Path, chunk: int = 4 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def local_app_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "ProjectSlipstream"


def read_sfo(path: Path) -> dict:
    """Parse a PS3 PARAM.SFO into {key: str|int}."""
    data = Path(path).read_bytes()
    if len(data) < 20 or data[:4] != b"\0PSF":
        raise ValueError("not a PARAM.SFO file")
    key_start, data_start, count = struct.unpack_from("<III", data, 8)
    if count > 256 or 20 + count * 16 > len(data):
        raise ValueError("PARAM.SFO is damaged")
    out: dict = {}
    for i in range(count):
        koff, fmt, dlen, _dmax, doff = struct.unpack_from("<HHIII", data, 20 + i * 16)
        k0 = key_start + koff
        k1 = data.find(b"\0", k0)
        if k1 < 0:
            raise ValueError("PARAM.SFO is damaged")
        key = data[k0:k1].decode("ascii", "replace")
        raw = data[data_start + doff: data_start + doff + dlen]
        if fmt == 0x0404 and len(raw) >= 4:
            out[key] = struct.unpack("<I", raw[:4])[0]
        else:
            out[key] = raw.split(b"\0", 1)[0].decode("utf-8", "replace")
    return out


def same_volume(a: Path, b: Path) -> bool:
    try:
        return os.path.splitdrive(str(a.resolve()))[0].lower() == os.path.splitdrive(str(b.resolve()))[0].lower()
    except OSError:
        return False


def human_bytes(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if abs(n) < 1024 or unit == "TB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} TB"


class SetupError(Exception):
    """A problem the player can fix; the message is shown as is."""


# --------------------------------------------------------------------------
# Disc images (.iso): mounted read-only with Windows' own Mount-DiskImage
# --------------------------------------------------------------------------

def _powershell(script: str, env_extra: dict) -> subprocess.CompletedProcess:
    env = dict(os.environ, **env_extra)
    return subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, env=env, timeout=120, creationflags=CREATE_NO_WINDOW)


def mount_iso(iso: Path) -> tuple[Path, bool]:
    """Returns (drive root, mounted_by_us). The path goes through an
    environment variable, never into the script text."""
    if os.name != "nt":
        raise SetupError("Opening .iso files needs Windows. Extract the image and choose the folder instead.")
    script = (
        "$ErrorActionPreference='Stop';"
        "$img = Get-DiskImage -ImagePath $env:SLIPSTREAM_ISO;"
        "$ours = $false;"
        "if (-not $img.Attached) { $img = Mount-DiskImage -ImagePath $env:SLIPSTREAM_ISO -Access ReadOnly -StorageType ISO -PassThru; $ours = $true };"
        "$letter = $null;"
        "for ($i = 0; $i -lt 20 -and -not $letter; $i++) { $letter = ($img | Get-Volume).DriveLetter; if (-not $letter) { Start-Sleep -Milliseconds 250 } };"
        "Write-Output \"$letter|$ours\""
    )
    r = _powershell(script, {"SLIPSTREAM_ISO": str(iso)})
    out = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not out or "|" not in out[-1] or not out[-1].split("|")[0]:
        detail = (r.stderr or r.stdout or "").strip().splitlines()
        raise SetupError("Windows could not open the disc image. " + (detail[0] if detail else "")
                         + " Extract it with 7-Zip and choose the folder instead.")
    letter, ours = out[-1].split("|", 1)
    return Path(f"{letter.strip()}:\\"), ours.strip().lower() == "true"


def dismount_iso(iso: Path) -> None:
    try:
        _powershell("Dismount-DiskImage -ImagePath $env:SLIPSTREAM_ISO | Out-Null", {"SLIPSTREAM_ISO": str(iso)})
    except Exception:
        pass


# --------------------------------------------------------------------------
# Finding and checking the player's disc copy
# --------------------------------------------------------------------------

def find_ps3_game(folder: Path) -> Path | None:
    """The folder holding PARAM.SFO and USRDIR: PS3_GAME itself, the dump
    root above it, or one folder further down."""
    candidates = [folder, folder / "PS3_GAME"]
    try:
        candidates += [c / "PS3_GAME" for c in sorted(folder.iterdir()) if c.is_dir()]
    except OSError:
        pass
    for c in candidates:
        if (c / "PARAM.SFO").is_file() and (c / "USRDIR").is_dir():
            return c
    return None


def find_decrypted_elf(usrdir: Path) -> Path | None:
    for name in ("EMAIN.ELF", "EMAIN.elf", "emain.elf"):
        p = usrdir / name
        if p.is_file():
            return p
    return None


def inspect_game_dir(game: Path) -> dict:
    """Checks one PS3_GAME folder against the target. Returns a report; the
    UI shows each check. Hashes only the small files (SELF and ELF)."""
    checks = []
    report = {"game_dir": str(game), "checks": checks, "ok": False, "needs_executable": True}

    try:
        sfo = read_sfo(game / "PARAM.SFO")
    except (OSError, ValueError) as e:
        checks.append({"id": "sfo", "label": "Game information", "ok": False, "detail": f"PARAM.SFO could not be read ({e})."})
        return report
    title_id = str(sfo.get("TITLE_ID", ""))
    report.update(title_id=title_id, title=str(sfo.get("TITLE", "")),
                  version=str(sfo.get("VERSION", "")), app_ver=str(sfo.get("APP_VER", "")))
    id_ok = title_id == TARGET["title_id"]
    checks.append({"id": "title", "label": "Game and region", "ok": id_ok,
                   "detail": f"{title_id} ({TARGET['region']} disc)" if id_ok else
                   f"This copy is {title_id or 'unknown'}. Only the {TARGET['region']} disc, {TARGET['title_id']}, is supported."})
    ver_ok = report["app_ver"] in ("", TARGET["app_ver"])
    checks.append({"id": "version", "label": "Disc version", "ok": ver_ok,
                   "detail": f"Version {report['app_ver'] or report['version']}" if ver_ok else
                   f"Version {report['app_ver']}; only {TARGET['app_ver']} is supported."})

    usrdir = game / "USRDIR"
    vol = usrdir / "GT.VOL"
    vol_size = vol.stat().st_size if vol.is_file() else -1
    report["gtvol_path"] = str(vol)
    vol_ok = vol_size == TARGET["gtvol_bytes"]
    checks.append({"id": "volume", "label": "Game data (GT.VOL)", "ok": vol_ok,
                   "detail": human_bytes(vol_size) if vol_ok else
                   ("GT.VOL is missing from USRDIR." if vol_size < 0 else
                    f"GT.VOL is {vol_size:,} bytes; the disc's is {TARGET['gtvol_bytes']:,}. The copy is incomplete or damaged.")})

    selfp = usrdir / "EMAIN.SELF"
    self_ok = False
    if selfp.is_file():
        if selfp.stat().st_size == TARGET["self_bytes"] and sha256_file(selfp) == TARGET["self_sha256"]:
            self_ok = True
            detail = "Matches the retail disc"
        else:
            detail = "EMAIN.SELF does not match the retail disc. The dump may be damaged or encrypted."
    else:
        detail = "EMAIN.SELF is missing from USRDIR."
    report["self_path"] = str(selfp) if selfp.is_file() else ""
    checks.append({"id": "self", "label": "Game executable", "ok": self_ok, "detail": detail})

    elf = find_decrypted_elf(usrdir)
    report["elf_path"] = ""
    if elf and elf.stat().st_size == TARGET["elf_bytes"] and sha256_file(elf) == TARGET["elf_sha256"]:
        report["elf_path"] = str(elf)
        report["needs_executable"] = False
    checks.append({"id": "decrypted", "label": "Decrypted executable", "ok": True, "optional": True,
                   "found": bool(report["elf_path"]),
                   "detail": "Found beside the disc files" if report["elf_path"] else
                   "Not found. Setup can make it for you, next."})

    report["ok"] = id_ok and ver_ok and vol_ok and self_ok
    return report


def check_elf(path: Path) -> dict:
    if not path.is_file():
        return {"ok": False, "detail": "That file does not exist."}
    size = path.stat().st_size
    if size != TARGET["elf_bytes"] or sha256_file(path) != TARGET["elf_sha256"]:
        head = path.open("rb").read(4)
        if head == b"SCE\0":
            return {"ok": False, "detail": "That is the encrypted EMAIN.SELF. Choose the decrypted EMAIN.ELF, or let setup make it for you."}
        return {"ok": False, "detail": f"This executable does not match the {TARGET['title_id']} {TARGET['app_ver']} disc executable."}
    return {"ok": True, "detail": "Matches the expected decrypted executable"}


def check_rpcs3(path: Path) -> dict:
    if not path.is_file() or path.name.lower() != "rpcs3.exe":
        return {"ok": False, "detail": "Choose rpcs3.exe from your RPCS3 folder."}
    return {"ok": True, "detail": "RPCS3 will decrypt a temporary copy of EMAIN.SELF"}


# --------------------------------------------------------------------------
# Game root: where the engine looks for input/ and gamedata/
# --------------------------------------------------------------------------

class Paths:
    def __init__(self, root: Path, exe: Path | None):
        self.root = root.resolve()
        self.exe = (exe or self.root / "build" / "gt6.exe").resolve()

    @property
    def input(self) -> Path: return self.root / "input"
    @property
    def elf(self) -> Path: return self.input / "EMAIN.ELF"
    @property
    def pkg(self) -> Path: return self.input / "pkg"
    @property
    def sfo(self) -> Path: return self.pkg / "PARAM.SFO"
    @property
    def gtvol(self) -> Path: return self.pkg / "USRDIR" / "GT.VOL"
    @property
    def target_file(self) -> Path: return self.input / "target"
    @property
    def settings(self) -> Path: return self.root / "gt6_settings.toml"
    @property
    def logs(self) -> Path: return self.root / "logs"
    @property
    def shadercache(self) -> Path: return self.root / "shadercache"
    @property
    def gamedata(self) -> Path: return self.root / "gamedata"


def installed_state(paths: Paths, deep: bool = False) -> dict:
    """What is in place. deep=True also hashes the ELF (22 MB, ~0.1 s)."""
    items = []

    def add(id_, label, ok, detail):
        items.append({"id": id_, "label": label, "ok": ok, "detail": detail})

    elf_ok = paths.elf.is_file() and paths.elf.stat().st_size == TARGET["elf_bytes"]
    if elf_ok and deep:
        elf_ok = sha256_file(paths.elf) == TARGET["elf_sha256"]
    add("elf", "Executable", elf_ok, "In place" if elf_ok else "Missing or does not match")
    sfo_ok = False
    try:
        sfo_ok = read_sfo(paths.sfo).get("TITLE_ID") == TARGET["title_id"]
    except (OSError, ValueError):
        pass
    add("sfo", "Game information", sfo_ok, "In place" if sfo_ok else "Missing")
    vol_ok = paths.gtvol.is_file() and paths.gtvol.stat().st_size == TARGET["gtvol_bytes"]
    add("volume", "Game data", vol_ok, "In place" if vol_ok else "Missing or incomplete")
    ready = elf_ok and sfo_ok and vol_ok
    return {"ready": ready, "items": items}


# --------------------------------------------------------------------------
# Settings: a line-based TOML editor that keeps comments and unknown keys
# --------------------------------------------------------------------------

_SECTION = re.compile(r"^\s*\[([A-Za-z0-9_.-]+)\]\s*(#.*)?$")
_KEYLINE = re.compile(r"^(\s*)([A-Za-z0-9_-]+)(\s*=\s*)(.*)$")
_VALUE = re.compile(r'^("(?:[^"\\]|\\.)*"|\'[^\']*\'|[^#\s][^#]*?)(\s*(#.*)?)$')


def toml_parse_value(raw: str):
    raw = raw.strip()
    m = _VALUE.match(raw)
    tok = m.group(1).strip() if m else raw
    if tok.startswith('"'):
        try:
            return json.loads(tok)
        except ValueError:
            return tok.strip('"')
    if tok.startswith("'"):
        return tok[1:-1]
    if tok in ("true", "false"):
        return tok == "true"
    try:
        return int(tok)
    except ValueError:
        pass
    try:
        return float(tok)
    except ValueError:
        return tok


def toml_literal(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    s = str(value)
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def toml_read(text: str) -> dict:
    """{"section.key": value} for every key = value line."""
    out = {}
    section = ""
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = _SECTION.match(line)
        if m:
            section = m.group(1)
            continue
        m = _KEYLINE.match(line)
        if m and section:
            out[f"{section}.{m.group(2)}"] = toml_parse_value(m.group(4))
    return out


def toml_set(text: str, dotted: str, value) -> str:
    """Set one key, keeping everything else (comments included) as it was.
    A missing key is added at the end of its section; a missing section at
    the end of the file."""
    section, key = dotted.rsplit(".", 1)
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith(("\n", "\r")):
        lines[-1] += "\n"
    literal = toml_literal(value)
    current = ""
    last_in_section = None
    for i, line in enumerate(lines):
        body = line.rstrip("\r\n")
        m = _SECTION.match(body)
        if m:
            current = m.group(1)
            if current == section:
                last_in_section = i
            continue
        if current != section:
            continue
        if body.strip():
            last_in_section = i
        if body.lstrip().startswith("#"):
            continue
        km = _KEYLINE.match(body)
        if km and km.group(2) == key:
            vm = _VALUE.match(km.group(4).strip())
            trailing = vm.group(2) if vm and vm.group(3) else ""
            eol = line[len(body):] or "\n"
            lines[i] = f"{km.group(1)}{key}{km.group(3)}{literal}{trailing}{eol}"
            return "".join(lines)
    if last_in_section is None:
        if lines and lines[-1].strip():
            lines.append("\n")
        lines.append(f"[{section}]\n{key} = {literal}\n")
    else:
        lines.insert(last_in_section + 1, f"{key} = {literal}\n")
    return "".join(lines)


SETTINGS_HEADER = (
    "# Gran Turismo 6 (ps3recomp) settings, written by the Project Slipstream launcher.\n"
    "# Read when the game starts. Keys not listed here keep the game's defaults;\n"
    "# the game fills in the rest the first time it saves from its F1 menu.\n"
)


def load_schema() -> dict:
    return json.loads(SCHEMA_FILE.read_text(encoding="utf-8"))


def mark_available(schema: dict, folder: Path) -> dict:
    """Drops "unavailable" from settings whose files are all beside the engine."""
    for c in schema["categories"]:
        for s in c["settings"]:
            needs = s.pop("needs", None)
            if needs and all((folder / n).is_file() for n in needs):
                s.pop("unavailable", None)
    return schema


def schema_index(schema: dict) -> dict:
    return {s["key"]: s for c in schema["categories"] for s in c["settings"]}


def validate_setting(spec: dict, value, schema: dict):
    """Returns the value to write, or raises ValueError."""
    t = spec["type"]
    if t == "toggle":
        if not isinstance(value, bool):
            raise ValueError("must be on or off")
        return value
    if t == "choice":
        for c in spec["choices"]:
            if c["value"] == value and type(c["value"]) is type(value):
                return value
            if isinstance(c["value"], float) and isinstance(value, (int, float)) and not isinstance(value, bool) \
                    and abs(c["value"] - value) < 1e-9:
                return c["value"]
        raise ValueError("is not one of the choices")
    if t == "range":
        if isinstance(value, bool) or not isinstance(value, (int, float)) or int(value) != value:
            raise ValueError("must be a whole number")
        value = int(value)
        if not spec["min"] <= value <= spec["max"]:
            raise ValueError(f"must be {spec['min']} to {spec['max']}")
        return value
    if t == "key":
        if value not in schema["keys"]:
            raise ValueError("is not a key the game can use")
        return value
    if t == "text":
        if not isinstance(value, str) or len(value) > spec.get("maxlength", 200) or any(ord(ch) < 32 for ch in value):
            raise ValueError("is not valid text")
        if spec.get("pattern") and not re.match(spec["pattern"], value):
            raise ValueError("has characters the game cannot show")
        return value
    raise ValueError("unknown setting type")


class Settings:
    def __init__(self, paths: Paths):
        self.paths = paths
        self.lock = threading.Lock()

    def read(self) -> dict:
        schema = load_schema()
        path = self.paths.settings
        text = path.read_text(encoding="utf-8") if path.is_file() else ""
        current = toml_read(text)
        values = {}
        for key, spec in schema_index(schema).items():
            values[key] = current.get(key, spec["default"])
            try:
                values[key] = validate_setting(spec, values[key], schema)
            except ValueError:
                values[key] = spec["default"]
        return {"schema": mark_available(schema, self.paths.exe.parent), "values": values,
                "path": str(path), "exists": path.is_file()}

    def write(self, changes: dict) -> dict:
        schema = load_schema()
        index = schema_index(schema)
        clean = {}
        for key, value in changes.items():
            spec = index.get(key)
            if not spec:
                raise ValueError(f"{key} is not a setting the launcher knows")
            try:
                clean[key] = validate_setting(spec, value, schema)
            except ValueError as e:
                raise ValueError(f"{spec['label']} {e}") from None
        with self.lock:
            path = self.paths.settings
            text = path.read_text(encoding="utf-8") if path.is_file() else SETTINGS_HEADER
            for key, value in clean.items():
                text = toml_set(text, key, value)
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(path.name + ".tmp")
            tmp.write_text(text, encoding="utf-8", newline="\n")
            os.replace(tmp, path)
        return self.read()


# --------------------------------------------------------------------------
# Setup job
# --------------------------------------------------------------------------

STEPS = [
    ("check", "Checking your game copy"),
    ("executable", "Preparing the game executable"),
    ("data", "Placing the game data"),
    ("finish", "Finishing up"),
]


class Cancelled(Exception):
    pass


def pinned_tools() -> dict:
    """The tools setup may download, and their expected size and SHA-256."""
    v = json.loads(PINS_FILE.read_text(encoding="utf-8"))
    pins = {n: {k: v[f"{n}_{k}"] for k in ("url", "sha256", "bytes")} for n in ("rpcs3", "sevenzip")}
    # A local copy of the same archive, for offline use. It is checked too.
    pins["archive"] = os.environ.get("SLIPSTREAM_RPCS3_ARCHIVE", "")
    return pins


def matches_pin(file: Path, pin: dict) -> bool:
    return file.is_file() and file.stat().st_size == pin["bytes"] and sha256_file(file) == pin["sha256"]


class SetupJob:
    def __init__(self, paths: Paths, source: str, elf: str, rpcs3: str, mode: str,
                 fetch: bool = False):
        self.paths = paths
        self.source = Path(source)
        self.elf = Path(elf) if elf else None
        self.rpcs3 = Path(rpcs3) if rpcs3 else None
        self.fetch = fetch
        self.mode = mode if mode in ("auto", "link", "copy") else "auto"
        self.cancel_flag = threading.Event()
        self.lock = threading.Lock()
        self.state = {
            "running": True, "done": False, "error": "", "cancelled": False,
            "steps": [{"id": i, "label": l, "status": "pending", "detail": ""} for i, l in STEPS],
            "progress": 0.0, "bytes_done": 0, "bytes_total": 0, "rate": 0.0, "eta": None,
            "log": [], "started": time.time(),
        }
        self.thread = threading.Thread(target=self._run, daemon=True)

    # -- reporting
    def snapshot(self) -> dict:
        with self.lock:
            return json.loads(json.dumps(self.state))

    def _log(self, msg: str):
        with self.lock:
            self.state["log"].append({"t": round(time.time() - self.state["started"], 1), "msg": msg})

    def _step(self, sid: str, status: str, detail: str = ""):
        with self.lock:
            for s in self.state["steps"]:
                if s["id"] == sid:
                    s["status"] = status
                    if detail:
                        s["detail"] = detail
        if detail:
            self._log(detail)

    def _progress(self, done: int, total: int, rate: float):
        with self.lock:
            self.state.update(bytes_done=done, bytes_total=total, rate=rate,
                              progress=(done / total) if total else 0.0,
                              eta=((total - done) / rate) if rate > 0 else None)

    def _check_cancel(self):
        if self.cancel_flag.is_set():
            raise Cancelled()

    # -- work
    def _run(self):
        mounted = False
        current = "check"
        try:
            game, mounted, from_iso = self._open_source()
            report = inspect_game_dir(game)
            bad = [c for c in report["checks"] if not c["ok"]]
            if bad:
                raise SetupError(bad[0]["detail"])
            self._step("check", "done", f"{report['title_id']} version {report['app_ver'] or report['version']}: all checks passed")
            self._check_cancel()

            current = "executable"
            self._step("executable", "active")
            self._prepare_executable(game, report)
            self._check_cancel()

            current = "data"
            self._step("data", "active")
            self._place_data(game, from_iso)

            current = "finish"
            self._step("finish", "active")
            self.paths.target_file.write_text(TARGET["title_id"] + "\n", encoding="ascii")
            self.paths.gamedata.mkdir(exist_ok=True)
            state = installed_state(self.paths, deep=True)
            if not state["ready"]:
                raise SetupError("The files were placed but a final check failed: "
                                 + ", ".join(i["label"] for i in state["items"] if not i["ok"]) + ".")
            self._step("finish", "done", "Setup complete")
            with self.lock:
                self.state.update(done=True, progress=1.0)
        except Cancelled:
            self._step(current, "failed", "Cancelled")
            with self.lock:
                self.state["cancelled"] = True
        except SetupError as e:
            self._step(current, "failed", str(e))
            with self.lock:
                self.state["error"] = str(e)
        except Exception as e:  # unexpected: keep the message for the log
            msg = f"{type(e).__name__}: {e}"
            self._step(current, "failed", msg)
            with self.lock:
                self.state["error"] = msg
        finally:
            if mounted:
                dismount_iso(self.source)
                self._log("Disc image closed")
            with self.lock:
                self.state["running"] = False

    def _open_source(self) -> tuple[Path, bool, bool]:
        self._step("check", "active")
        src = self.source
        if src.is_file() and src.suffix.lower() == ".iso":
            self._log("Opening the disc image")
            drive, ours = mount_iso(src)
            game = find_ps3_game(drive)
            if not game:
                if ours:
                    dismount_iso(src)
                raise SetupError("The disc image has no PS3_GAME folder. Is it a PS3 disc?")
            return game, ours, True
        if not src.is_dir():
            raise SetupError("Choose your disc image (.iso) or the folder you extracted it to.")
        game = find_ps3_game(src)
        if not game:
            raise SetupError("No PS3_GAME folder (with PARAM.SFO and USRDIR) was found in that folder.")
        return game, False, False

    def _prepare_executable(self, game: Path, report: dict):
        dest = self.paths.elf
        dest.parent.mkdir(parents=True, exist_ok=True)
        candidates = []
        if self.elf:
            candidates.append(("the file you chose", self.elf))
        if report.get("elf_path"):
            candidates.append(("beside the disc files", Path(report["elf_path"])))
        if dest.is_file():
            candidates.append(("the existing setup", dest))
        for where, path in candidates:
            if check_elf(path)["ok"]:
                if path.resolve() != dest.resolve():
                    tmp = dest.with_name("EMAIN.ELF.part")
                    shutil.copyfile(path, tmp)
                    os.replace(tmp, dest)
                self._step("executable", "done", f"Decrypted executable from {where}")
                return
            if where == "the file you chose":
                raise SetupError(check_elf(path)["detail"])
        if self.rpcs3 and not check_rpcs3(self.rpcs3)["ok"]:
            raise SetupError(check_rpcs3(self.rpcs3)["detail"])
        if not self.rpcs3 and not self.fetch:
            raise SetupError("A decrypted EMAIN.ELF is needed. Let setup make it, or choose your own.")
        tmp = Path(tempfile.mkdtemp(prefix="slipstream-decrypt-"))
        try:
            rpcs3 = self.rpcs3 or self._fetch_rpcs3(tmp)
            self._decrypt_in(tmp, game, rpcs3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)  # our own temporary folder
        if tmp.exists():
            self._log(f"Could not delete the temporary folder {tmp}; you can delete it yourself")
            self._step("executable", "done", "Decrypted")
        else:
            self._step("executable", "done", "Decrypted with your RPCS3" if self.rpcs3
                       else "Decrypted; the temporary RPCS3 was deleted")

    def _run_tool(self, args: list, cwd: Path, name: str, limit: float, tick=lambda: None) -> int:
        """Runs a helper with its output in logs/<name>.out and .err. Cancelling
        setup, or running past the limit, stops it. tick runs while it works."""
        self.paths.logs.mkdir(exist_ok=True)
        with open(self.paths.logs / f"{name}.out", "w") as out, open(self.paths.logs / f"{name}.err", "w") as err:
            child = subprocess.Popen([str(a) for a in args], cwd=str(cwd), stdin=subprocess.DEVNULL,
                                     stdout=out, stderr=err, creationflags=CREATE_NO_WINDOW)
            t0 = time.time()
            while True:
                try:
                    return child.wait(0.1)
                except subprocess.TimeoutExpired:
                    pass
                late = time.time() - t0 > limit
                if late or self.cancel_flag.is_set():
                    child.kill()  # the helper we started
                    child.wait()
                    if late:
                        raise SetupError(f"Setup gave up after {limit / 60:.0f} minutes. See logs\\{name}.err.")
                    raise Cancelled()
                tick()

    def _download(self, what: str, pin: dict, folder: Path, name: str):
        """Downloads one pinned file into folder and checks it."""
        file = folder / name
        t0 = time.time()

        def tick():
            done = min(file.stat().st_size if file.exists() else 0, pin["bytes"])
            self._progress(done, pin["bytes"], done / max(time.time() - t0, 1e-3))
        try:
            code = self._run_tool(
                [SYSTEM32 / "curl.exe", "--fail", "--location", "--silent", "--show-error",
                 "--proto", "=https", "--proto-redir", "=https", "--connect-timeout", "30",
                 "--speed-limit", "1000", "--speed-time", "60", "--retry", "2",
                 "--user-agent", "slipstream-setup", "--output", name, pin["url"]], folder, "download", 3600, tick)
        finally:
            self._progress(0, 0, 0)
        if code != 0:
            raise SetupError(f"{what} could not be downloaded. Check your internet connection and try again, or choose "
                             "your own EMAIN.ELF or rpcs3.exe. Details are in logs\\download.err.")
        if not matches_pin(file, pin):
            raise SetupError(f"The {what} download was incomplete or is not the expected file, so it was not used. Try again.")

    def _fetch_rpcs3(self, tmp: Path) -> Path:
        """Fetches, checks and unpacks RPCS3 under tmp. Returns its rpcs3.exe."""
        pins = pinned_tools()
        folder = tmp / "rpcs3"
        folder.mkdir()
        if pins["archive"]:
            if not matches_pin(Path(pins["archive"]), pins["rpcs3"]):
                raise SetupError(f"{pins['archive']} is not the RPCS3 build this launcher expects.")
            shutil.copyfile(pins["archive"], tmp / "rpcs3.7z")
        else:
            self._step("executable", "active", "Downloading RPCS3 from its official GitHub page")
            self._download("RPCS3", pins["rpcs3"], tmp, "rpcs3.7z")
        self._step("executable", "active", "Unpacking RPCS3")
        exe = folder / "rpcs3.exe"
        # Relative names: some Windows versions of tar cannot open paths with
        # letters outside the system code page, such as a user name.
        if (SYSTEM32 / "tar.exe").is_file():
            self._run_tool([SYSTEM32 / "tar.exe", "-xf", "../rpcs3.7z"], folder, "unpack", 600)
        if not exe.is_file():  # Windows 10's tar cannot read .7z
            self._download("The 7-Zip extractor", pins["sevenzip"], tmp, "7zr.exe")
            self._run_tool([tmp / "7zr.exe", "x", "-y", "../rpcs3.7z"], folder, "unpack", 600)
        if not exe.is_file():
            raise SetupError("RPCS3 could not be unpacked. See logs\\unpack.err, and check the free space on your system drive.")
        return exe

    def _decrypt_in(self, tmp: Path, game: Path, rpcs3: Path):
        self._step("executable", "active", "Decrypting a temporary copy of the executable")
        shutil.copyfile(game / "USRDIR" / "EMAIN.SELF", tmp / "EMAIN.SELF")
        # RPCS3 refuses to run from a temporary folder without the switch.
        args = [rpcs3] + ([] if self.rpcs3 else ["--allow-any-location"]) + ["--decrypt", tmp / "EMAIN.SELF"]
        code = self._run_tool(args, rpcs3.parent, "decrypt", 600)
        if code == 0xC0000135:  # STATUS_DLL_NOT_FOUND
            raise SetupError("RPCS3 needs the Microsoft Visual C++ runtime, which this PC does not have. Install it from "
                             "https://aka.ms/vs/17/release/vc_redist.x64.exe and try again.")
        produced = next((p for p in tmp.iterdir() if p.suffix.lower() == ".elf"), None)
        if code != 0 or not produced:
            raise SetupError("RPCS3 could not decrypt EMAIN.SELF. See logs\\decrypt.err.")
        res = check_elf(produced)
        if not res["ok"]:
            raise SetupError("RPCS3 produced an executable that does not match: " + res["detail"])
        part = self.paths.elf.with_name("EMAIN.ELF.part")
        shutil.copyfile(produced, part)
        os.replace(part, self.paths.elf)

    def _place_data(self, game: Path, from_iso: bool):
        src_vol = game / "USRDIR" / "GT.VOL"
        dest_vol = self.paths.gtvol
        dest_vol.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(game / "PARAM.SFO", self.paths.sfo)

        if dest_vol.is_file():
            try:
                if os.path.samefile(src_vol, dest_vol):
                    self._step("data", "done", "Game data already linked")
                    return
            except OSError:
                pass
            if dest_vol.stat().st_size == TARGET["gtvol_bytes"]:
                self._step("data", "done", "Game data already in place")
                return

        can_link = not from_iso and same_volume(src_vol, dest_vol.parent)
        if self.mode in ("auto", "link") and can_link:
            tmp = dest_vol.with_name("GT.VOL.link")
            if tmp.exists():
                tmp.unlink()
            try:
                os.link(src_vol, tmp)
                if dest_vol.exists():
                    dest_vol.unlink()
                os.replace(tmp, dest_vol)
                self._step("data", "done", "Game data linked (no extra disk space used)")
                return
            except OSError as e:
                if self.mode == "link":
                    raise SetupError(f"Could not link GT.VOL ({e.strerror}). Choose Copy instead.")
                self._log(f"Linking was not possible ({e.strerror}); copying instead")
        elif self.mode == "link":
            raise SetupError("Linking needs the extracted disc folder on the same drive as the game. Choose Copy instead.")

        total = src_vol.stat().st_size
        free = shutil.disk_usage(dest_vol.parent).free
        if free < total + (256 << 20):
            raise SetupError(f"Not enough free space: copying needs {human_bytes(total)}, "
                             f"the drive has {human_bytes(free)} free.")
        self._log(f"Copying {human_bytes(total)} of game data")
        part = dest_vol.with_name("GT.VOL.part")
        done = 0
        t0 = time.time()
        last = 0.0
        try:
            with open(src_vol, "rb") as fi, open(part, "wb") as fo:
                while True:
                    self._check_cancel()
                    buf = fi.read(16 << 20)
                    if not buf:
                        break
                    fo.write(buf)
                    done += len(buf)
                    now = time.time()
                    if now - last > 0.25:
                        last = now
                        self._progress(done, total, done / max(now - t0, 1e-3))
            if done != total:
                raise SetupError("The copy ended early. The disc copy may be damaged.")
            os.replace(part, dest_vol)
        except BaseException:
            try:
                part.unlink()
            except OSError:
                pass
            raise
        self._progress(total, total, 0)
        self._step("data", "done", f"Game data copied ({human_bytes(total)})")


# --------------------------------------------------------------------------
# The game process
# --------------------------------------------------------------------------

class Game:
    def __init__(self, paths: Paths):
        self.paths = paths
        self.proc: subprocess.Popen | None = None
        self.started = 0.0
        self.last_exit: int | None = None
        self.build: subprocess.Popen | None = None
        self.lock = threading.Lock()

    def status(self) -> dict:
        with self.lock:
            running = self.proc is not None and self.proc.poll() is None
            if self.proc is not None and not running:
                self.last_exit = self.proc.returncode
                self.proc = None
            return {"running": running, "uptime": time.time() - self.started if running else 0,
                    "last_exit": self.last_exit}

    def building(self) -> bool:
        return self.build is not None and self.build.poll() is None

    def start_build(self) -> None:
        """Open scripts/player/build_game.ps1 in its own console window."""
        script = self.paths.root / "scripts" / "player" / "build_game.ps1"
        if not script.is_file():
            raise ValueError("The build files are missing. Run setup again.")
        if self.status()["running"]:
            raise ValueError("Close the game before building it.")
        if self.building():
            raise ValueError("The build window is already open.")
        if not installed_state(self.paths)["ready"]:
            raise ValueError("Game files are not set up yet.")
        self.build = subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
                                      cwd=str(self.paths.root), creationflags=0x00000010)   # CREATE_NEW_CONSOLE

    def start(self) -> dict:
        if self.status()["running"]:
            raise ValueError("The game is already running.")
        if not self.paths.exe.is_file():
            raise ValueError("The game is not built yet. Choose Build the game first.")
        if self.building():
            raise ValueError("Wait until the game is built.")
        if not installed_state(self.paths)["ready"]:
            raise ValueError("Game files are not set up yet.")
        self.paths.logs.mkdir(exist_ok=True)
        env = dict(os.environ)
        env["GT6_ROOT"] = str(self.paths.root)
        env["GT6_SETTINGS"] = str(self.paths.settings)
        env.setdefault("PS3_VERBOSE", "0")
        env.pop("PS3_HEADLESS", None)
        out = open(self.paths.logs / "play.out", "wb")
        err = open(self.paths.logs / "play.err", "wb")
        try:
            with self.lock:
                self.proc = subprocess.Popen([str(self.paths.exe)], cwd=str(self.paths.root), env=env,
                                             stdout=out, stderr=err, creationflags=CREATE_NO_WINDOW)
                self.started = time.time()
                self.last_exit = None
        finally:
            out.close()
            err.close()
        return self.status()


# --------------------------------------------------------------------------
# Native file pickers (a separate process, so Tk never shares our threads)
# --------------------------------------------------------------------------

_TK_PICKER = r"""
import sys, tkinter as tk
from tkinter import filedialog
mode, title, start = sys.argv[1], sys.argv[2], sys.argv[3]
root = tk.Tk(); root.withdraw(); root.attributes('-topmost', True)
kw = dict(parent=root, title=title, initialdir=start or None)
if mode == 'folder':
    p = filedialog.askdirectory(mustexist=True, **kw)
else:
    types = {'iso': [('Disc image', '*.iso'), ('All files', '*.*')],
             'elf': [('EMAIN.ELF or rpcs3.exe', '*.elf *.exe'), ('All files', '*.*')]}[mode]
    p = filedialog.askopenfilename(filetypes=types, **kw)
sys.stdout.write(p or '')
"""

PICK_TITLES = {
    "iso": "Choose your disc image (.iso)",
    "folder": "Choose the folder you extracted your disc to",
    "elf": "Choose EMAIN.ELF or rpcs3.exe",
}


def pick_path(mode: str, start: str = "") -> str:
    if mode not in PICK_TITLES:
        raise ValueError("unknown picker")
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        console = exe[:-len("pythonw.exe")] + "python.exe"
        exe = console if os.path.isfile(console) else exe
    r = subprocess.run([exe, "-I", "-c", _TK_PICKER, mode, PICK_TITLES[mode], start],
                       capture_output=True, text=True, creationflags=CREATE_NO_WINDOW)
    if r.returncode == 0:
        return os.path.normpath(r.stdout.strip()) if r.stdout.strip() else ""
    raise ValueError("No file picker is available. Paste the path into the box instead.")


def open_in_explorer(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(path))  # noqa: S606 - a local folder of ours
    else:
        subprocess.Popen(["xdg-open", str(path)])


# --------------------------------------------------------------------------
# Remembered launcher state (outside the repo)
# --------------------------------------------------------------------------

class Memory:
    def __init__(self, path: Path):
        self.path = path
        try:
            self.data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def update(self, **kw):
        self.data.update({k: v for k, v in kw.items() if isinstance(v, (str, bool, int, float))})
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        except OSError:
            pass


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------

STATIC_TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
                ".ico": "image/x-icon", ".json": "application/json", ".woff2": "font/woff2"}


class App:
    def __init__(self, paths: Paths, token: str, memory: Memory):
        self.paths = paths
        self.token = token
        self.memory = memory
        self.settings = Settings(paths)
        self.game = Game(paths)
        self.job: SetupJob | None = None
        self.last_ping = time.time()
        self.port = 0

    def busy(self) -> bool:
        return bool(self.job and self.job.snapshot()["running"])

    def hero_image(self) -> Path | None:
        for name in ("Project Slipstream Racing Banner.png", "banner.png"):
            p = REPO / "assets" / name
            if p.is_file():
                return p
        return None

    # -- API
    def api(self, method: str, route: str, body: dict) -> tuple[int, dict]:
        p = self.paths
        if route == "ping":
            self.last_ping = time.time()
            return 200, {"ok": True}
        if route == "state" and method == "GET":
            inst = installed_state(p)
            return 200, {
                "version": VERSION, "target": TARGET, "installed": inst,
                "engine": {"path": str(p.exe), "exists": p.exe.is_file(), "building": self.game.building(),
                           "built": time.strftime("%Y-%m-%d %H:%M", time.localtime(p.exe.stat().st_mtime)) if p.exe.is_file() else None},
                "root": str(p.root), "settings_path": str(p.settings),
                "game": self.game.status(), "setup_running": self.busy(),
                "memory": self.memory.data,
            }
        if route == "inspect" and method == "POST":
            src = Path(str(body.get("source", "")).strip().strip('"'))
            if not str(src) or str(src) == ".":
                return 400, {"error": "Choose your disc image or folder first."}
            if src.is_file() and src.suffix.lower() == ".iso":
                drive, ours = mount_iso(src)
                try:
                    game = find_ps3_game(drive)
                    if not game:
                        return 200, {"ok": False, "checks": [{"id": "layout", "label": "Disc layout", "ok": False,
                                                               "detail": "The image has no PS3_GAME folder."}]}
                    rep = inspect_game_dir(game)
                finally:
                    if ours:
                        dismount_iso(src)
                rep.update(source_kind="iso", can_link=False, game_dir="")
            elif src.is_dir():
                game = find_ps3_game(src)
                if not game:
                    return 200, {"ok": False, "checks": [{"id": "layout", "label": "Disc layout", "ok": False,
                                                           "detail": "No PS3_GAME folder (with PARAM.SFO and USRDIR) in that folder."}]}
                rep = inspect_game_dir(game)
                rep.update(source_kind="folder", can_link=same_volume(game, p.root))
            else:
                return 200, {"ok": False, "checks": [{"id": "exists", "label": "Location", "ok": False,
                                                       "detail": "That path is not a folder or an .iso file."}]}
            rep["free_bytes"] = shutil.disk_usage(p.root).free
            rep["already_installed"] = installed_state(p)["ready"]
            self.memory.update(last_source=str(src))
            return 200, rep
        if route == "check-elf" and method == "POST":
            return 200, check_elf(Path(str(body.get("path", "")).strip().strip('"')))
        if route == "check-rpcs3" and method == "POST":
            return 200, check_rpcs3(Path(str(body.get("path", "")).strip().strip('"')))
        if route == "pick" and method == "POST":
            return 200, {"path": pick_path(str(body.get("mode", "")), str(body.get("start", "")))}
        if route == "setup/start" and method == "POST":
            if self.busy():
                return 409, {"error": "Setup is already running."}
            if self.game.status()["running"]:
                return 409, {"error": "Close the game before running setup."}
            if self.game.building():
                return 409, {"error": "Wait until the game is built."}
            self.job = SetupJob(p, str(body.get("source", "")).strip().strip('"'),
                                str(body.get("elf", "")).strip().strip('"'),
                                str(body.get("rpcs3", "")).strip().strip('"'), str(body.get("mode", "auto")),
                                fetch=body.get("fetch") is True)
            self.job.thread.start()
            return 200, self.job.snapshot()
        if route == "setup/status" and method == "GET":
            return 200, self.job.snapshot() if self.job else {"running": False, "idle": True}
        if route == "setup/cancel" and method == "POST":
            if self.job:
                self.job.cancel_flag.set()
            return 200, {"ok": True}
        if route == "settings" and method == "GET":
            return 200, self.settings.read()
        if route == "settings" and method == "POST":
            changes = body.get("changes")
            if not isinstance(changes, dict):
                return 400, {"error": "No changes sent."}
            return 200, self.settings.write(changes)
        if route == "settings/reset" and method == "POST":
            schema = load_schema()
            cat = next((c for c in schema["categories"] if c["id"] == body.get("category")), None)
            if not cat:
                return 400, {"error": "Unknown category."}
            return 200, self.settings.write({s["key"]: s["default"] for s in cat["settings"]})
        if route == "play" and method == "POST":
            if self.busy():
                return 409, {"error": "Wait for setup to finish."}
            return 200, self.game.start()
        if route == "build" and method == "POST":
            if self.busy():
                return 409, {"error": "Wait for setup to finish."}
            self.game.start_build()
            return 200, {"ok": True}
        if route == "game" and method == "GET":
            return 200, self.game.status()
        if route == "open" and method == "POST":
            targets = {"logs": p.logs, "root": p.root, "shadercache": p.shadercache, "saves": p.gamedata}
            what = body.get("what")
            if what not in targets:
                return 400, {"error": "Unknown folder."}
            open_in_explorer(targets[what])
            return 200, {"ok": True}
        if route == "memory" and method == "POST":
            self.memory.update(**{k: v for k, v in body.items() if k in ("theme", "reduce_motion", "sound")})
            return 200, {"ok": True, "memory": self.memory.data}
        return 404, {"error": "Not found."}


def make_handler(app: App):
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "Slipstream"

        def log_message(self, fmt, *args):  # quiet
            pass

        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: dict):
            self._send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def _host_ok(self) -> bool:
            # Only our own origin: stops DNS-rebinding pages from reaching us.
            return self.headers.get("Host", "") in (f"127.0.0.1:{app.port}", f"localhost:{app.port}")

        def _handle(self, method: str):
            if not self._host_ok():
                return self._send(403, b"Forbidden", "text/plain")
            url = urllib.parse.urlsplit(self.path)
            path = urllib.parse.unquote(url.path)
            if path.startswith("/api/"):
                if not secrets.compare_digest(self.headers.get("X-Slipstream-Token", ""), app.token):
                    return self._json(403, {"error": "Forbidden"})
                body = {}
                if method == "POST":
                    n = int(self.headers.get("Content-Length") or 0)
                    if n > 1 << 20:
                        return self._json(413, {"error": "Too large"})
                    try:
                        body = json.loads(self.rfile.read(n) or b"{}")
                    except ValueError:
                        return self._json(400, {"error": "Bad JSON"})
                    if not isinstance(body, dict):
                        return self._json(400, {"error": "Bad JSON"})
                try:
                    code, obj = app.api(method, path[5:], body)
                except (ValueError, SetupError) as e:
                    code, obj = 400, {"error": str(e)}
                except Exception as e:
                    code, obj = 500, {"error": f"{type(e).__name__}: {e}"}
                return self._json(code, obj)
            if method != "GET":
                return self._send(405, b"", "text/plain")
            if path == "/hero.png":
                img = app.hero_image()
                if img:
                    return self._send(200, img.read_bytes(), "image/png", {"Cache-Control": "max-age=3600"})
                return self._send(404, b"", "text/plain")
            if path == "/icon.ico":
                ico = REPO / "assets" / "branding" / "slipstream.ico"
                if ico.is_file():
                    return self._send(200, ico.read_bytes(), "image/x-icon")
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (UI_DIR / rel).resolve()
            if UI_DIR.resolve() not in target.parents or not target.is_file():
                return self._send(404, b"Not found", "text/plain")
            csp = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                   "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            return self._send(200, target.read_bytes(), STATIC_TYPES.get(target.suffix, "application/octet-stream"),
                              {"Content-Security-Policy": csp})

        def do_GET(self):
            self._handle("GET")

        def do_POST(self):
            self._handle("POST")

    return Handler


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False


def find_edge() -> str | None:
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if p.is_file():
                return str(p)
    return shutil.which("msedge")


def open_window(url: str, mode: str) -> subprocess.Popen | None:
    if mode == "none":
        return None
    edge = find_edge() if mode == "app" else None
    if edge:
        profile = local_app_dir() / "launcher-window"
        return subprocess.Popen([edge, f"--app={url}", f"--user-data-dir={profile}", "--window-size=1366,820",
                                 "--no-first-run", "--no-default-browser-check", "--disable-features=Translate",
                                 "--disable-sync", "--force-dark-mode", "--disable-background-timer-throttling",
                                 "--disable-renderer-backgrounding"])
    webbrowser.open(url)
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Project Slipstream launcher")
    ap.add_argument("--root", help="Game root holding input/ and gamedata/ (default: GT6_ROOT, else the repository)")
    ap.add_argument("--exe", help="Engine executable (default: <root>/build/gt6.exe)")
    ap.add_argument("--port", type=int, default=0, help="Port on 127.0.0.1 (default: any free port)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--browser", action="store_true", help="Open in the default browser instead of an app window")
    g.add_argument("--no-window", action="store_true", help="Open nothing; print the address (development)")
    args = ap.parse_args(argv)

    root = Path(args.root or os.environ.get("GT6_ROOT") or REPO)
    paths = Paths(root, Path(args.exe) if args.exe else None)
    token = secrets.token_urlsafe(24)
    app = App(paths, token, Memory(local_app_dir() / "launcher.json"))
    server = Server(("127.0.0.1", args.port), make_handler(app))
    app.port = server.server_address[1]
    url = f"http://127.0.0.1:{app.port}/#token={token}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Project Slipstream launcher at {url}", flush=True)

    mode = "none" if args.no_window else "browser" if args.browser else "app"
    window = open_window(url, mode)
    app.last_ping = time.time()
    try:
        while True:
            time.sleep(1)
            if mode == "none":
                continue
            # Close when the window has gone. Our own Edge window: when its
            # process ends. A browser tab, or an Edge that handed the window
            # to one already running: when the heartbeat stops (background
            # tabs may only tick once a minute). Never in the middle of setup.
            if window is not None and window.poll() is None:
                continue
            if time.time() - app.last_ping > 150 and not app.busy():
                break
    except KeyboardInterrupt:
        pass
    server.shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())
