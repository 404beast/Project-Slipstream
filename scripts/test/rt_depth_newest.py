#!/usr/bin/env python3
"""Which surface a texture reads when a colour target and a depth surface share
its address (RT_DEPTH_NEWEST), without the game.

The order stamps and the decision are taken from the runtime's own source. Random
batches of colour draws, depth draws and reads at one address are run through
them; a read must get whichever was drawn last. A batch that also draws the
colour target is left out: the rule is not asked there.

    python scripts/test/rt_depth_newest.py [runtime folder]
"""
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
SRC = (RT / "libs/video/rsx_d3d12_backend.c").read_text(encoding="latin-1").replace("\r\n", "\n")


def take(pattern, what):
    m = re.findall(pattern, SRC)
    if len(m) != 1:
        sys.exit(f"FAIL: {what}: found {len(m)} times in the source")
    return m[0]


CARRY = take(r"(for \(int _i = 0; _i < nzs; _i\+\+\) \{ zs\[_i\]\.before = .*?\})\n", "stamps carried to the next batch")
DEPTH = take(r"if \(k < nzs\) (\{ zs\[k\]\.drawn = .*?_d \+ 1; \})\n", "a depth draw's stamp")
COLOUR = take(r"if \(_sl >= 0\) (s_d3d\.off_rt\[_sl\]\.drawn = .*?;)\n", "a colour draw's stamp")
RULE = take(r"if \((!dn \|\| .*?)\) rt = -1;\n", "the decision")

C = r'''
#include <stdio.h>
#include <stdint.h>
typedef uint32_t u32; typedef uint64_t u64;
static struct { u64 drawn, before; u32 first; } zs[8];
static struct { struct { u64 drawn; } off_rt[4]; } s_d3d;
static u32 seed = 5; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 8; }
int main(void)
{
    const int nzs = 1, k = 0, _sl = 0, rt = 0;
    u64 z_batch = 0; int last = 0; long n[2][3] = {{0}}, bad[2] = {0};
    for (int b = 0; b < 400000; b++) {
        u32 kind[24]; const u32 count = 1 + rnd() % 24; int used = 0;
        const u32 mix = rnd() % 4;      /* 0: reads only, 1: depth, 2: colour, 3: both */
        for (u32 i = 0; i < count; i++) {
            const u32 r = rnd() % 5;
            kind[i] = r == 0 && (mix & 2) ? 1 : r == 1 && (mix & 1) ? 2 : r < 4 ? 3 : 0;
            used |= kind[i] == 1;
        }
        z_batch++;
        @CARRY@
        for (u32 _d = 0; _d < count; _d++) {
            if (kind[_d] == 1) { @COLOUR@ }
            if (kind[_d] == 2) @DEPTH@
        }
        for (u32 _d = 0; _d < count; _d++) {
            if (kind[_d] == 1 || kind[_d] == 2) last = (int)kind[_d];
            if (kind[_d] != 3 || used || !last) continue;
            for (int dn = 0; dn < 2; dn++) {
                const int got = (@RULE@) ? 2 : 1;
                n[dn][last]++; bad[dn] += got != last;
            }
        }
    }
    printf("reads: %ld of colour, %ld of depth; wrong with the rule %ld, without it %ld\n",
           n[1][1], n[1][2], bad[1], bad[0]);
    return !(n[1][1] > 1000 && n[1][2] > 1000 && bad[1] == 0 && bad[0] > 1000);
}
'''
for name, text in (("CARRY", CARRY), ("COLOUR", COLOUR), ("DEPTH", DEPTH), ("RULE", RULE)):
    C = C.replace(f"@{name}@", text)

clang = shutil.which("clang-cl") or r"C:\Program Files\LLVM\bin\clang-cl.exe"
with tempfile.TemporaryDirectory() as tmp:
    src = pathlib.Path(tmp) / "t.c"
    src.write_text(C, encoding="utf-8")
    exe = pathlib.Path(tmp) / "t.exe"
    r = subprocess.run([clang, "/nologo", "/O2", str(src), f"/Fe{exe}", f"/Fo{tmp}\\"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("FAIL: does not compile\n" + r.stdout + r.stderr)
    r = subprocess.run([str(exe)], capture_output=True, text=True)
print(r.stdout.strip())
print("FAIL" if r.returncode else "PASS")
sys.exit(r.returncode)
