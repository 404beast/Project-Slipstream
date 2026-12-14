"""The SPU DMA watchdog must not halt a job at the PUT that ends a long poll.

Cuts the watchdog block out of the runtime's spu_dma.h and drives it alone.
The same test is then built with the old rule (address and local store only),
which must fail: that shows the test can see the bug. No game code is used.
"""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get("PS3RECOMP_DIR", root.parent / "ps3recomp-slipstream")).resolve()
(root / "scratch").mkdir(exist_ok=True)
source = (runtime / "runtime/spu/spu_dma.h").read_text(encoding="utf-8")
start = source.index("    { static _Thread_local uint32_t s_last_ea")
tail = "s_rep = 0; } }\n"
new = source[start:source.index(tail, start) + len(tail)]
rule = " && cmd == s_last_cmd && size == s_last_size"
if new.count(rule) != 1:
    sys.exit("FAIL: the watchdog no longer compares the command and size")


def run(name, block):
    folder = Path(tempfile.mkdtemp(prefix=f"spu-dma-repeat-{name}-", dir=root / "scratch"))
    (folder / "watchdog.inc").write_text(block, encoding="utf-8")
    batch = folder / "build.cmd"
    batch.write_text(
        '@echo off\nset "PATH=C:\\Program Files (x86)\\Microsoft Visual Studio\\Installer;%PATH%"\n'
        'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
        '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /O2 /MD /w /D_CRT_SECURE_NO_WARNINGS /DSPU_LS_NO_PROBES '
        f'-msse4.1 /I"{runtime}/runtime/spu" /I"{folder}" /Fo"{folder}/" /Fe"{folder}/test.exe" '
        f'"{root}/scripts/test/spu_dma_repeat.c"\n')
    subprocess.run(["cmd", "/c", str(batch)], check=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("SPU_DMA_")}
    print(f"-- {name} rule", flush=True)
    return subprocess.run([str(folder / "test.exe")], env=env, stderr=subprocess.DEVNULL, timeout=60).returncode


fixed, old = run("current", new), run("old", new.replace(rule, ""))
if fixed != 0 or old != 1:
    sys.exit(f"FAIL: current rule exit {fixed} (want 0), old rule exit {old} (want 1)")
print("PASS: the current rule passes and the old rule fails, as they should")
