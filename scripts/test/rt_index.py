#!/usr/bin/env python3
"""The renderer's target index and its large-readback copy, without the game.

Both are taken from the runtime's own source and compiled against small
stand-ins:
  * off_rt_find (RSX_RT_INDEX) must give what the plain scan gives while slots
    are filled, moved and emptied at random;
  * every statement of the source that gives a target slot a resource or an
    address, or takes one away, must also clear s_rt_ix_ok;
  * the four-at-a-time copy (RSX_LRB_SIMD, RSX_LRB_STREAM) must write what the one-by-one copy
    writes, for every width, with the two destinations apart, equal or
    overlapping.

    python scripts/test/rt_index.py [runtime folder]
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

HEAD = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <emmintrin.h>
typedef uint32_t u32; typedef uint8_t u8; typedef uint64_t u64;
#define MAX_OFF_RTS 64
static struct { struct { void* res; char pad[90]; u32 off; } off_rt[MAX_OFF_RTS]; } s_d3d;
static const char* g_env = "1";
#define getenv(n) g_env
static int s_lrb_stream;
'''

MAIN = r'''
static u32 seed = 7; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 8; }
static __declspec(align(16)) uint8_t A[1 << 16], B[1 << 16];
int main(void)
{
    long bad = 0, hits = 0, n = 0;
    for (int r = 0; r < 200000; r++) {
        const int s = rnd() % MAX_OFF_RTS;
        if (rnd() & 1) { s_d3d.off_rt[s].res = (rnd() & 3) ? (void*)1 : 0; s_d3d.off_rt[s].off = (rnd() % 90) << 24 | 0x100u; s_rt_ix_ok = 0; }
        const u32 q = rnd() % 9 ? (rnd() % 90) << 24 | 0x100u : 0u;
        const int a = off_rt_find(q), b = q ? off_rt_find_scan(q) : -1;
        n++; hits += b >= 0; bad += a != b;
    }
    printf("look-ups %ld, found %ld, wrong %ld\n", n, hits, bad);
    if (hits < 1000 || n - hits < 1000) bad++;
    u32 px[80]; for (int i = 0; i < 80; i++) px[i] = rnd() << 12 ^ rnd();
    long cbad = 0, cn = 0;
    for (u32 w = 0; w <= 70; w++) for (int gap = -300; gap <= 300; gap += 4) {
        for (u32 i = 0; i < sizeof A; i++) B[i] = (uint8_t)(i * 31u);
        copy_row(B, px, w, 4096, 4096 + gap, 0);
        for (s_lrb_stream = 0; s_lrb_stream < 2; s_lrb_stream++) {
            for (u32 i = 0; i < sizeof A; i++) A[i] = (uint8_t)(i * 31u);
            copy_row(A, px, w, 4096, 4096 + gap, 1); _mm_sfence();
            cn++; cbad += memcmp(A, B, sizeof A) != 0;
        }
    }
    printf("copies %ld, wrong %ld\n", cn, cbad);
    return bad || cbad;
}
'''


def between(a, b):
    i = SRC.index(a)
    return SRC[i:SRC.index(b, i)]


def main():
    bad = 0
    fns = between("static u32 s_rt_ix[MAX_OFF_RTS];", "/* The target a texture at `raw` reads")
    loop = between("const u32* q = (const u32*)(b + (u64)hr * s_lrb[k].row) + hx0;", "memcpy(vm_base + s_lrb[k].ea")
    loop = loop[:loop.rindex("}")]
    for a, b in (("(const u32*)(b + (u64)hr * s_lrb[k].row) + hx0", "px"),
                 ("vm_base + s_lrb[k].ea + y * s_lrb[k].pitch", "mem + ea"),
                 ("static int simd = -1;", "int simd = use;"), ("continue;", "return;")):
        if a not in loop:
            print("FAIL: the copy loop no longer has:", a)
            return 1
        loop = loop.replace(a, b)
    copy = ("static void copy_row(uint8_t* mem, const u32* px, u32 n, u32 dst, u32 ea, int use)\n{\n    u8* d = mem + dst;\n    "
            + loop + "\n    memmove(mem + ea, d, (size_t)n * 4u);\n}\n")

    # Every write to a slot's resource or address, in the functions that make and free targets.
    # The blocks that fill `*r` or `off_rt[..]` are found by what they assign.
    n = 0
    for no, line in enumerate(SRC.split("\n"), 1):
        code = line.split("/*")[0]
        hit = re.search(r"off_rt\[[^]]*\]\.(res|off)\s*=[^=]", code) or \
            re.search(r"\br->off = off;", code) or re.search(r"\*r = q;", code) or \
            re.search(r"memset\(&s_d3d,", code)
        if not hit and re.search(r"(?<![\w>.])r->res\s*=[^=]", code):
            hit = True
        if hit:
            n += 1
            if "s_rt_ix_ok = 0" not in code:
                print(f"FAIL: line {no} changes a target slot and leaves the index: {line.strip()[:100]}")
                bad = 1
    print("places that change a slot:", n)
    if n < 8:
        print("FAIL: expected at least 8 of them")
        bad = 1

    cc = shutil.which("clang") or shutil.which("gcc") or r"C:\Program Files\LLVM\bin\clang.exe"
    with tempfile.TemporaryDirectory() as t:
        c = pathlib.Path(t) / "t.c"
        exe = pathlib.Path(t) / "t.exe"
        c.write_text(HEAD + fns + copy + MAIN, encoding="latin-1")
        subprocess.run([cc, "-O2", "-w", "-o", str(exe), str(c)], check=True)
        bad |= subprocess.run([str(exe)]).returncode != 0
    print("FAIL" if bad else "PASS")
    return int(bad)


if __name__ == "__main__":
    sys.exit(main())
