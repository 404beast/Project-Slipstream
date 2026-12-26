#!/usr/bin/env python3
"""RSX_VFAST_SIMD: whole vertex attributes at once, bit for bit as one by one.

Compiles the renderer's own vplan_fetch and vplan_get (no game files) and
compares them for every format, 1 to 4 components, random bytes and chosen half
floats (zeros, denormals, infinities, NaNs), instanced and plain, constant
attributes, and attributes at the very end of a page. Also prints the time a
vertex attribute takes each way.

    python scripts/test/vertex_simd.py [runtime folder]
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
SRC = (RT / "libs/video/rsx_d3d12_backend.c").read_text(encoding="latin-1").replace("\r\n", "\n")
FETCH = (RT / "libs/video/rsx_vertex_fetch.c").read_text(encoding="latin-1").replace("\r\n", "\n")


def between(text, a, b):
    i = text.index(a)
    return text[i:text.index(b, i)]


HEAD = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <emmintrin.h>
#include <windows.h>
typedef uint32_t u32; typedef uint8_t u8; typedef uint16_t u16; typedef int16_t s16;
typedef struct { float vertex_data4f[16][4]; } rsx_state;
static u8* vm_base;
u32 cellGcmResolveLocated(int local, u32 off) { return off + (local ? 0u : 0x400000u); }
'''
MAIN = r'''
static u32 seed = 5; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 7; }
int main(void)
{
    vm_base = (u8*)malloc(0x900000); rsx_state st; long n = 0, bad = 0, nonzero = 0;
    for (u32 i = 0; i < 0x900000; i++) vm_base[i] = (u8)rnd();
    static const u16 odd[] = { 0, 0x8000, 1, 0x83FF, 0x7C00, 0xFC00, 0x7C01, 0xFFFF, 0x3C00, 0x0400, 0x7BFF };
    for (u32 i = 0; i < 0x40000; i += 2) { u16 h = odd[rnd() % 11]; vm_base[i] = h >> 8; vm_base[i + 1] = (u8)h; }
    for (int i = 0; i < 64; i++) ((float*)st.vertex_data4f)[i] = (float)rnd() * 0.001f;
    for (int r = 0; r < 4000000; r++) {
        VtxPlan p; memset(&p, 0, sizeof p);
        p.idx = rnd() % 16; p.fetch = rnd() % 8 != 0; p.type = 1 + rnd() % 8; p.n = 1 + rnd() % 4; p.stride = 4 + rnd() % 60;
        if (rnd() % 3 == 0) { p.freq = 2 + rnd() % 9; p.modulo = rnd() & 1; }
        p.main = rnd() & 1; p.page = ~0u;
        p.off = rnd() % 3 ? rnd() % 0x3E0000u : ((1u + rnd() % 3) << 20) - rnd() % 40u;
        VtxPlan q = p; const u32 vi = rnd() % 1000; float a[4], b[4];
        vplan_fetch(&p, &st, vi, a); _mm_storeu_ps(b, vplan_get(&q, &st, vi));
        n++; nonzero += a[0] != 0.0f;
        if (memcmp(a, b, 16) && ++bad < 10)
            printf("type %u n %u fetch %d: %08X %08X %08X %08X against %08X %08X %08X %08X\n", p.type, p.n, p.fetch,
                   ((u32*)b)[0], ((u32*)b)[1], ((u32*)b)[2], ((u32*)b)[3], ((u32*)a)[0], ((u32*)a)[1], ((u32*)a)[2], ((u32*)a)[3]);
    }
    printf("%ld attributes, %ld not zero, %ld differ\n", n, nonzero, bad);
    LARGE_INTEGER f, t0, t1, t2; QueryPerformanceFrequency(&f);
    static float out[4096][4];
    for (int type = 2; type < 5; type++) {
        VtxPlan p; memset(&p, 0, sizeof p); p.fetch = 1; p.type = type; p.n = 3; p.stride = 24; p.page = ~0u; p.off = 0x100;
        QueryPerformanceCounter(&t0);
        for (int r = 0; r < 4000; r++) for (u32 v = 0; v < 4096; v++) vplan_fetch(&p, &st, v, out[v]);
        QueryPerformanceCounter(&t1);
        for (int r = 0; r < 4000; r++) for (u32 v = 0; v < 4096; v++) _mm_storeu_ps(out[v], vplan_get(&p, &st, v));
        QueryPerformanceCounter(&t2);
        printf("format %d: %.2f -> %.2f ns an attribute\n", type, 1e9 * (t1.QuadPart - t0.QuadPart) / f.QuadPart / 16384000.0,
               1e9 * (t2.QuadPart - t1.QuadPart) / f.QuadPart / 16384000.0);
    }
    return bad != 0 || nonzero < 1000000;
}
'''


def main():
    halves = between(FETCH, "float rsx_rd_half_be(", "void rsx_fetch_attrib(")
    plan = between(SRC, "typedef struct {\n    int idx;           /* attribute slot */", "static VtxPlan s_vplan[16];")
    code = between(SRC, "static inline float vf_bef(", "static void read_vp_vertex_fast(")
    cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
    with tempfile.TemporaryDirectory() as t:
        c = pathlib.Path(t) / "t.c"
        exe = pathlib.Path(t) / "t.exe"
        c.write_text(HEAD + halves + plan + code + MAIN, encoding="latin-1")
        subprocess.run([cc, "-O2", "-msse4.1", "-w", "-o", str(exe), str(c)], check=True)
        bad = subprocess.run([str(exe)]).returncode
    print("FAIL" if bad else "PASS")
    return bad


if __name__ == "__main__":
    sys.exit(main())
