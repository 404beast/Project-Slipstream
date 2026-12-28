#!/usr/bin/env python3
"""Turn the player's own EMAIN.ELF into build/gt6.exe, on the player's PC.

The setup program installs the port's own code only. This does the rest, in
the order scripts/release/clean_build.py uses: check the executable, take the
SPU images out of it, lift the PPU and SPU code, patch, compile. Compilers are
found by scripts/player/build_game.ps1, which starts this.

    python scripts/player/build_game.py [--jobs N] [--no-downloads] [--lift-only]

The previous build/gt6.exe is only replaced when the new one links. Output
goes to logs/build_game.log as well. Standard library only.
"""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
TARGET = "BCUS98296"
ELF_SHA256 = "fc834ef41709d38081a6aa01e5156a8295200600ae9214b87646da2f44f24f3f"
LOG = ROOT / "logs/build_game.log"
STAMP = ROOT / "generated/lift-complete.txt"
PATCHES = ("spin_patch", "ui_mask_patch", "script_error_patch", "guest_eh_patch",
           "spu_native_patch", "spu_regpromo", "spu_region", "spu_vecloop",
           "spu_pm_chain")


def runtime_dir():
    """The runtime setup installed, else PS3RECOMP_DIR, else a developer's sibling checkout."""
    bundled = ROOT / "runtime/ps3recomp"
    if bundled.is_dir():
        return bundled
    return Path(os.environ.get("PS3RECOMP_DIR") or ROOT.parent / "ps3recomp-slipstream")


def free_memory_gb():
    """What programs can still ask for: the lower of free memory and free memory plus page file."""
    class Status(ctypes.Structure):
        _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
            (n, ctypes.c_ulonglong) for n in ("total", "avail", "pt", "pa", "vt", "va", "ext")]
    s = Status(length=ctypes.sizeof(Status))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
    return min(s.avail, s.pa) / 2**30


def default_jobs(cpus, gb):
    """The lifted files are ~35 MB of C++ each and take 2.5 GB to compile: leave 2 GB alone."""
    return max(1, min(cpus, int((gb - 2) / 2.6)))


def source_id(runtime):
    """Changes when the lifter, its settings or the executable do, so an update lifts again."""
    h = hashlib.sha256(ELF_SHA256.encode())
    files = [p for d in (ROOT / "scripts", ROOT / "config", runtime / "tools") for p in d.rglob("*")
             if p.suffix in (".py", ".json") and "test" not in p.parts and "release" not in p.parts]
    for p in sorted(files):
        h.update(p.name.encode() + b"\0" + p.read_bytes())
    return h.hexdigest()


def compiler_changed(tools):
    """CMake keeps the compiler of the last build, and drops our options when another one is passed."""
    cache = ROOT / "build/CMakeCache.txt"
    if not cache.is_file():
        return False
    m = re.search(r"^CMAKE_CXX_COMPILER:\w+=(.*)$", cache.read_text(encoding="utf-8", errors="replace"), re.M)
    want = Path(tools, "llvm/bin") if tools else Path("C:/Program Files/LLVM/bin")
    return not m or Path(m[1]).parent != want


class Builder:
    def __init__(self, log):
        self.log, self.start = log, time.monotonic()
        self.step_no, self.steps = 0, 0

    def say(self, text):
        print(text, flush=True)
        self.log.write(text + "\n")
        self.log.flush()

    def step(self, text):
        self.step_no += 1
        self.say(f"\n[{self.step_no}/{self.steps}] {text}  ({(time.monotonic() - self.start) / 60:.0f} min so far)")

    def run(self, *args, env, show=False, optional=False, retry=False):
        """False when an optional step failed, or a step to retry ran out of memory."""
        seen = self.log.tell()
        self.log.write("+ " + " ".join(map(str, args)) + "\n")
        self.log.flush()
        p = subprocess.Popen([str(a) for a in args], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             text=True, encoding="utf-8", errors="replace")
        for line in p.stdout:
            self.log.write(line)
            if show and line.startswith("["):       # Ninja's [12/345]
                print("\r  " + line.strip()[:70].ljust(72), end="", flush=True)
        if show:
            print()
        if p.wait():
            if optional:
                self.say("  Not available, continuing without it.")
                return False
            self.log.flush()
            if retry:
                with open(LOG, encoding="utf-8", errors="replace") as f:
                    f.seek(seen)
                    if any("out of memory" in line or "bad_alloc" in line for line in f):
                        return False
            tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-25:]
            print("\n".join(tail))
            raise SystemExit(f"\nThat step failed. The full log is {LOG}")
        return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=0, help="files compiled at once (default: from cores and free memory)")
    ap.add_argument("--no-downloads", action="store_true", help="do not fetch SDL2, FFmpeg and DXC")
    ap.add_argument("--lift-only", action="store_true", help="stop before compiling")
    a = ap.parse_args()

    elf, runtime = ROOT / "input/EMAIN.ELF", runtime_dir()
    if not elf.is_file():
        raise SystemExit("Your game is not set up yet: open the Project Slipstream launcher and do First-time setup.")
    if hashlib.sha256(elf.read_bytes()).hexdigest() != ELF_SHA256:
        raise SystemExit("input\\EMAIN.ELF is not the supported version (US disc BCUS98296, 01.00).")
    if not (runtime / "tools/ppu_lifter.py").is_file():
        raise SystemExit(f"The runtime is missing: {runtime}. Run setup again.")

    jobs = a.jobs or default_jobs(os.cpu_count() or 4, free_memory_gb())
    # A developer's diagnostic switches must not change the result.
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("PPU_", "SPU_", "GT6_", "RSX_", "GCM_", "PS3_", "PAD_"))}
    env.update(PS3RECOMP_DIR=str(runtime), GT6_TARGET=TARGET, CMAKE_BUILD_PARALLEL_LEVEL=str(jobs),
               PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    py, tools = sys.executable, runtime / "tools"
    cfg = json.loads((ROOT / "config/targets.json").read_text())[TARGET]

    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "w", encoding="utf-8", errors="replace") as log:
        b = Builder(log)
        want = source_id(runtime)
        lifted = STAMP.is_file() and STAMP.read_text().strip() == want
        b.steps = (0 if lifted else 3) + (0 if a.no_downloads else 1) + (0 if a.lift_only else 1)
        if not a.no_downloads:
            b.step("Fetching controller, movie and shader libraries (SDL2, FFmpeg, DXC)")
            third = ROOT / "third_party"
            shell = ("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File")
            if not (third / "dxc/dxcompiler.dll").is_file():
                b.run(py, "scripts/get_dxc.py", env=env, optional=True)
            if not (third / "ffmpeg/include/libavcodec/avcodec.h").is_file():
                b.run(*shell, "scripts/get_ffmpeg.ps1", env=env, optional=True)
            if not (third / "SDL2.dll").is_file():
                b.run(*shell, "scripts/get_sdl2.ps1", env=env, optional=True)
        if lifted:
            b.say("Your game's code is already converted; only compiling what changed.")
        else:
            STAMP.unlink(missing_ok=True)
            (ROOT / "input/target").write_text(TARGET + "\n", encoding="ascii")
            b.step("Reading your game's executable")
            b.run(py, "scripts/player/extract_spu_images.py", env=env)
            b.run(py, "scripts/jumptables.py", "--write", env=env)
            b.run(py, "scripts/code_labels.py", "--write", env=env)
            b.run(py, tools / "find_functions.py", "input/EMAIN.ELF", "--json", "--seed-json", cfg["seeds"],
                  "--output", "analysis/functions.json", env=env)
            functions = json.loads((ROOT / "analysis/functions.json").read_text())
            end = int(cfg["code_end"], 16)
            (ROOT / "analysis/functions_code.json").write_text(
                json.dumps([f for f in functions if int(f["start"], 16) < end]))
            b.run(py, "scripts/gen_hle_stubs.py", "input/EMAIN.ELF", "analysis/hle_stubs.json", env=env)
            b.step("Converting the main program")
            extra = ["--insn-patches", cfg["insn_patches"]] if cfg.get("insn_patches") else []
            b.run(py, tools / "ppu_lifter.py", "input/EMAIN.ELF", "--functions", "analysis/functions_code.json",
                  "--output", "generated", "--code-end", cfg["code_end"], "--header-name", "ppu_recomp.h",
                  "--source-name", "ppu_recomp.c", "--hle-stubs", "analysis/hle_stubs.json", *extra, env=env)
            b.run(py, "scripts/setjmp_patch.py", env=env)
            b.step("Converting the graphics, physics and sound jobs")
            b.run(py, "scripts/lift_spu_jobs.py", env=env)
            for name in PATCHES:
                b.run(py, f"scripts/{name}.py", env=env)
            # src/gen/ppu_hle_nids.cpp is not made here: it depends on the runtime only and ships as tested.
            # The lift rewrites seeds and registries under config/ and src/: hash what it left.
            STAMP.write_text(source_id(runtime) + "\n")
        if not a.lift_only:
            b.step(f"Compiling, {jobs} files at a time (the long part)")
            private = env.get("SLIPSTREAM_BUILD_TOOLS")
            fresh = ["--fresh"] if compiler_changed(private) else []
            while not b.run("cmd", "/d", "/c", r"scripts\build.cmd", f"-DGT6_TARGET={TARGET}", "-DGT6_ENABLE_SPU=ON",
                            *fresh, env=env, show=True, retry=jobs > 1):
                jobs, fresh = max(1, jobs // 2), []       # finished files are kept
                env["CMAKE_BUILD_PARALLEL_LEVEL"] = str(jobs)
                b.say(f"  Memory ran out. Going on with {jobs} at a time; closing other programs helps.")
            if private:       # nothing installed Microsoft's C++ runtime on this PC
                for dll in Path(private, "msvc/redist").glob("*.dll"):
                    shutil.copy2(dll, ROOT / "build" / dll.name)
            exe = ROOT / "build/gt6.exe"
            if not exe.is_file():
                raise SystemExit(f"The build ended without {exe}. The full log is {LOG}")
        b.say(f"\nDone in {(time.monotonic() - b.start) / 60:.0f} minutes.")


if __name__ == "__main__":
    main()
