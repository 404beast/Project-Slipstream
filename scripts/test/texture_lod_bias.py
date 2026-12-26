#!/usr/bin/env python3
"""The texture LOD bias (RSX_LOD_BIAS) follows the samples a pixel is shaded with.

Takes rsx_ss_lod_bias() out of the runtime's renderer and runs it: the value is
for four samples, two get half, eight one and a half times it, and there is none
without multisampling, with per-pixel shading (RSX_SSAA=0), with DLSS or DLAA,
or for a value that makes no sense. --runtime picks another runtime checkout."""
import argparse, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
src = (ap.parse_args().runtime / "libs/video/rsx_d3d12_backend.c").read_text(encoding="utf-8", errors="replace")
def func(sig):
    at = src.index(sig + "\n{"); return src[at:src.index("\n}", at) + 3]
if "q->MipLODBias = rsx_ss_lod_bias();" not in src: sys.exit("FAIL the samplers do not use it")
code = """#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned u32; enum { SLIPSTREAM_UPSCALE_OFF = 0 };
static int dlss_want_mode(void) { return atoi(getenv("T_DLSS")); }
""" + func("static u32 rsx_msaa_samples(void)") + func("static float rsx_ss_lod_bias(void)") + """
int main(void) { rsx_ss_lod_bias(); printf("%.3f", rsx_ss_lod_bias()); return 0; }
"""
cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
CASES = [  # RSX_LOD_BIAS, RSX_MSAA, RSX_SSAA, DLSS mode, wanted
    ("-1", "4", None, "0", -1.0), ("-1", None, None, "0", -1.0), ("-1", "2", None, "0", -0.5), ("-1", "8", None, "0", -1.5),
    ("-0.5", "4", "1", "0", -0.5), ("-1", "1", None, "0", 0.0), ("-1", "0", None, "0", 0.0), ("-1", "4", "0", "0", 0.0),
    ("-1", "4", None, "1", 0.0), (None, "4", None, "0", 0.0), ("0", "4", None, "0", 0.0), ("-9", "4", None, "0", 0.0),
    ("nan", "4", None, "0", 0.0), ("junk", "4", None, "0", 0.0)]
ok = True
with tempfile.TemporaryDirectory() as td:
    c, exe = Path(td) / "t.c", Path(td) / "t.exe"
    c.write_text(code); subprocess.run([cc, "-O1", "-w", "-D_CRT_SECURE_NO_WARNINGS", str(c), "-o", str(exe)], check=True)
    for bias, msaa, ssaa, dlss, want in CASES:
        env = {k: v for k, v in os.environ.items() if not k.startswith("RSX_")}
        env.update({k: v for k, v in (("RSX_LOD_BIAS", bias), ("RSX_MSAA", msaa), ("RSX_SSAA", ssaa), ("T_DLSS", dlss)) if v is not None})
        got = float(subprocess.run([str(exe)], env=env, capture_output=True, text=True, timeout=20).stdout)
        good = abs(got - want) < 1e-6; ok &= good
        print(f"{'PASS' if good else 'FAIL'} bias {bias}, MSAA {msaa}, SSAA {ssaa}, DLSS {dlss}: {got} (wanted {want})")
print("PASS" if ok else "FAIL"); sys.exit(not ok)
