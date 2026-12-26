#!/usr/bin/env python3
"""RSX_SPX_FAST: the SPUs' stored pixels found 32 units at a time, same runs.

Compiles the renderer's own row scan (no game files) and gives the fast and the
old way the same random bits: rows full, empty, with holes and with edges in the
middle of a word, at row widths that are and are not a multiple of 32 units.
Both must find the same runs and leave the same bits. A third part stores bits
from another thread meanwhile: none may be lost.

    python scripts/test/spu_pixels_fast.py [runtime folder]
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
SRC = (RT / "libs/video/rsx_d3d12_backend.c").read_text(encoding="latin-1").replace("\r\n", "\n")


def between(a, b):
    i = SRC.index(a)
    return SRC[i:SRC.index(b, i)]


HEAD = r'''
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <intrin.h>
typedef uint32_t u32;
#define SPU_VRAM_SHIFT 4
#define SPU_VRAM_UNITS (1u << 16)
static volatile LONG s_spu_vram_bits[SPU_VRAM_UNITS / 32u];
static int g_fast;
'''
MAIN = r'''
static u32 seed = 3; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 7; }
static volatile LONG quit; static volatile LONG64 stored;
static DWORD WINAPI writer(LPVOID p)
{
    u32 r = 77; LONG64 n = 0; (void)p;
    while (!quit) { r = r * 1664525u + 1013904223u; const u32 a = (r >> 8) % 4096u; const LONG m = (LONG)(1u << (a & 31u));
        if (!(_InterlockedOr(&s_spu_vram_bits[a >> 5], m) & m)) n++; }
    stored = n; return 0;
}
int main(void)
{
    static LONG keep[SPU_VRAM_UNITS / 32u], after[SPU_VRAM_UNITS / 32u]; long bad = 0, rows = 0, runs = 0, full = 0;
    for (int r = 0; r < 300000; r++) {
        const u32 per = 1u + rnd() % 480u, l0 = r % 50 ? rnd() % 32000u : SPU_VRAM_UNITS - 1u - rnd() % 500u;   /* some run over the end */
        const u32 w0 = l0 >> 5, w1 = (l0 + per + 31u) >> 5 < SPU_VRAM_UNITS / 32u ? (l0 + per + 31u) >> 5 : SPU_VRAM_UNITS / 32u - 1u;
        for (u32 w = w0; w <= w1; w++) { u32 k = rnd() % 5; keep[w] = k < 2 ? -1 : k == 2 ? 0 : k == 3 ? (LONG)(rnd() * 131u) : (LONG)(~0u << (rnd() & 31u)); }
        int A[8][2], B[8][2]; memset(A, 0, sizeof A); memset(B, 0, sizeof B);
        for (u32 w = w0; w <= w1; w++) s_spu_vram_bits[w] = keep[w];
        g_fast = 0; const int na = scan(l0, per, A);
        for (u32 w = w0; w <= w1; w++) { after[w] = s_spu_vram_bits[w]; s_spu_vram_bits[w] = keep[w]; }
        g_fast = 1; const int nb = scan(l0, per, B);
        rows++; runs += na; full += na == 1 && A[0][0] == 0 && A[0][1] == (int)per;
        int d = na != nb || memcmp(A, B, sizeof A);
        for (u32 w = w0; w <= w1; w++) d |= after[w] != s_spu_vram_bits[w];
        for (u32 w = w0; w <= w1; w++) s_spu_vram_bits[w] = 0;
        bad += d;
    }
    printf("%ld rows, %ld runs, %ld whole rows, %ld differ\n", rows, runs, full, bad);
    LONG64 got = 0; HANDLE t = CreateThread(0, 0, writer, 0, 0, 0); const ULONGLONG t0 = GetTickCount64();
    g_fast = 1;
    while (GetTickCount64() - t0 < 1500) for (u32 l = 0; l < 4096u; l += l < 4000u ? 50u : 96u) got += count(l, l < 4000u ? 50u : 96u);   /* rows that share words */
    quit = 1; WaitForSingleObject(t, INFINITE);
    for (u32 l = 0; l < 4096u; l += 64u) got += count(l, 64u);
    for (g_fast = 0; g_fast < 2; g_fast++) {   /* a 1440 pixel wide picture, 368 units a row, 324 of them stored */
        LARGE_INTEGER a, b, f; int out[8][2]; double us = 0;
        for (int k = 0; k < 40; k++) {
            for (u32 y = 0; y < 170u; y++) for (u32 x = 18; x < 342u; x++) { const u32 l = 8u + y * 368u + x; s_spu_vram_bits[l >> 5] |= (LONG)(1u << (l & 31u)); }
            QueryPerformanceCounter(&a); for (u32 y = 0; y < 170u; y++) scan(8u + y * 368u, 368u, out); QueryPerformanceCounter(&b);
            QueryPerformanceFrequency(&f); us += (double)(b.QuadPart - a.QuadPart) * 1e6 / (double)f.QuadPart;
        }
        printf("RSX_SPX_FAST=%d: %.1f us for 1080 rows\n", g_fast, us / 40 * 1080 / 170);
    }
    printf("stored beside the scan %lld, found %lld\n", (long long)stored, (long long)got);
    return bad || got != stored || full < 100 || stored < 1000;
}
'''


def main():
    fns = between("static int spx_take(u32 line)", "static void spx_record(")
    loop = between("struct { u32 a, b; } run[8]; int nr = 0;", "            for (int k = 0; k < no; ) {")
    if "int look = y < gh;" in loop:   # which rows are looked at: spu_pixels_pages.py
        loop = loop[:loop.index("int look = y < gh;")] + "{" + loop[loop.index("if (look) {") + len("if (look) {"):]
    loop = loop.replace("if (y < gh) {", "{").replace("const u32 l0 = (off + y * pitch) >> SPU_VRAM_SHIFT;", "")
    take = "static int spx_fast(void) { return g_fast; }\n" + fns
    scan = ("static int scan(u32 l0, u32 per, int out[8][2])\n{\n" + loop +
            "\n    for (int i = 0; i < nr; i++) { out[i][0] = (int)run[i].a; out[i][1] = (int)run[i].b; }\n    return nr;\n}\n")
    # The counting variant: every unit found, with no limit on runs.
    cnt = loop.replace("run[8]", "run[64]").replace("nr < 8", "nr < 64")
    scan += ("static int count(u32 l0, u32 per)\n{\n" + cnt +
             "\n    int n = 0; for (int i = 0; i < nr; i++) n += (int)(run[i].b - run[i].a);\n    return n;\n}\n")
    cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
    with tempfile.TemporaryDirectory() as t:
        c = pathlib.Path(t) / "t.c"
        exe = pathlib.Path(t) / "t.exe"
        c.write_text(HEAD + take + scan + MAIN, encoding="latin-1")
        subprocess.run([cc, "-O2", "-w", "-o", str(exe), str(c)], check=True)
        bad = subprocess.run([str(exe)]).returncode
    print("FAIL" if bad else "PASS")
    return bad


if __name__ == "__main__":
    sys.exit(main())
