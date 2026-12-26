#!/usr/bin/env python3
"""The large readbacks' fast ways write what the plain one writes.

Compiles the renderer's own lrb_flush (no game files, no GPU) and runs it for
copies of every shape GT6 has and some it has not: targets of the title's size
and of another one, 8 and 16 bits a channel, places that are and are not 16-byte
aligned. RSX_LRB_SIMD=0 with RSX_LRB_STREAM=0 is the reference; the whole guest
memory must be the same with either of them on, and with both. Also prints how
long GT6's three pieces take, at the title's size and with the glow at twice it.

    python scripts/test/readback_rows.py [runtime folder]
"""
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
SRC = (RT / "libs/video/rsx_d3d12_backend.c").read_text(encoding="latin-1").replace("\r\n", "\n")


def cut(a, b):
    i = SRC.index(a)
    return SRC[i:SRC.index(b, i)]


HEAD = r'''
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <emmintrin.h>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
static int g_tl_on; static uint64_t ps3_tl_us(void) { LARGE_INTEGER f, t; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t); return (uint64_t)(1e6 * t.QuadPart / f.QuadPart); }
#define ps3_tl(k, x, y) ((void)0)
#define ps3_tl_rec(k, x, y) ((void)0)
typedef struct { SIZE_T Begin, End; } D3D12_RANGE;
typedef struct ID3D12Resource ID3D12Resource;
typedef struct { HRESULT (*Map)(ID3D12Resource*, u32, const D3D12_RANGE*, void**); void (*Unmap)(ID3D12Resource*, u32, const D3D12_RANGE*); } Vtbl;
struct ID3D12Resource { const Vtbl* lpVtbl; u8* mem; };
static HRESULT map_(ID3D12Resource* r, u32 s, const D3D12_RANGE* g, void** p) { (void)s; (void)g; *p = r->mem; return 0; }
static void unmap_(ID3D12Resource* r, u32 s, const D3D12_RANGE* g) { (void)r; (void)s; (void)g; }
static const Vtbl VT = { map_, unmap_ };
uint8_t* vm_base;
static int lrb_dbg(int* n) { (void)n; return 0; } static int rbw_on(void) { return 0; } static void rbw_arm(const u8* p, u32 a, u32 b, int c) { (void)p; (void)a; (void)b; (void)c; }
static struct { u32 ea, size, wh; } s_rbw_next;
#define LRB_MAX 8
#define LRB_MAX_SIDE 2048u
'''
MAIN = r'''
#define MEM 0x2400000u
static u32 seed = 11; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 8; }
static ID3D12Resource g_buf[3];
static u32 ceil_(float f) { const u32 i = (u32)f; return i + ((float)i < f); }
static void piece(int k, u32 x, u32 y, u32 w, u32 h, u32 ea, u32 pitch, u32 dst, u32 dpitch, float sc, u32 bpp)
{
    const u32 hx = (u32)(x * sc), hw = ceil_((x + w) * sc) - hx, hy = (u32)(y * sc);
    s_lrb[k].buf = &g_buf[k]; s_lrb[k].cap = 1u << 26; s_lrb[k].w = w; s_lrb[k].h = h; s_lrb[k].ea = ea; s_lrb[k].pitch = pitch;
    s_lrb[k].dst_ea = dst; s_lrb[k].dst_pitch = dpitch; s_lrb[k].gx = x; s_lrb[k].gy = y; s_lrb[k].hx = hx; s_lrb[k].hy = hy;
    s_lrb[k].kx = s_lrb[k].ky = sc; s_lrb[k].bpp = bpp; s_lrb[k].row = (hw * bpp + 255u) & ~255u;
}
int main(void)
{
    vm_base = VirtualAlloc(0, MEM, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
    for (int k = 0; k < 3; k++) { g_buf[k].lpVtbl = &VT; g_buf[k].mem = VirtualAlloc(0, 1u << 26, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        for (u32 i = 0; i < 1u << 24; i++) ((u32*)g_buf[k].mem)[i] = rnd() << 12 ^ rnd(); }
    static const float SC[] = { 1, 1.3333334f, 1.5f, 2, 2.25f, 3 };
    u64 sum = 1469598103934665603ull;
    for (int t = 0; t < 72; t++) {
        const float sc = SC[t % 6]; const u32 bpp = t / 6 % 2 ? 8 : 4, off = t / 12 % 3 * 4u;   /* 0, 4, 8: not always aligned */
        const u32 w = t < 36 ? 1024 : 1 + rnd() % 700, h = t < 36 ? 300 : 1 + rnd() % 200;
        memset(vm_base, 0x5A, MEM);
        piece(0, 0, 0, w, h, 0x100000 + off, 5248, 0x1000000, w * 4, sc, bpp);
        piece(1, w, 0, 272, h, 0x100000 + off + w * 4, 5248, 0x1600000 + off, 272 * 4, sc, bpp);
        piece(2, 3, 5, 480, 270, 0x900000, 1920, t % 2 ? 0x900000 : 0x1A00000, 1920, sc, bpp);   /* also: both places the same */
        s_lrb_n = 3; lrb_flush();
        for (u32 i = 0; i < MEM / 8; i++) sum = (sum ^ ((u64*)vm_base)[i]) * 1099511628211ull;
    }
    double ms[2];
    for (int r = 0; r < 2; r++) { uint64_t us = 0;
        for (int i = 0; i < 60; i++) {
            piece(0, 0, 0, 1024, 972, 0x100000, 5248, 0x1000000, 4096, 1, 4); piece(1, 1024, 0, 272, 972, 0x101000, 5248, 0x1600000, 1088, 1, 4);
            piece(2, 0, 0, 480, 270, 0x900000, 1920, 0x1A00000, 1920, r ? 2.0f : 1.0f, 8);
            s_lrb_n = 3; const uint64_t t0 = ps3_tl_us(); lrb_flush(); us += ps3_tl_us() - t0; }
        ms[r] = us / 60000.0; }
    printf("%016llX %.2f %.2f\n", (unsigned long long)sum, ms[0], ms[1]);
    return 0;
}
'''
code = (HEAD + cut("static struct {\n    ID3D12Resource* buf; u64 cap;", "/* RSX_BLIT_READBACK_DBG=1 logs")
        + cut("/* RSX_LRB_STREAM (on;", "static void lrb_flush(void)\n{")
        + cut("static void lrb_flush(void)\n{", "\n}\n") + "\n}\n" + MAIN)
with tempfile.TemporaryDirectory() as td:
    td = pathlib.Path(td)
    (td / "t.c").write_text(code, encoding="latin-1")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode:
        sys.exit((r.stdout + r.stderr)[:4000])
    ref, ok = None, True
    for simd, stream in (("0", "0"), ("1", "0"), ("0", "1"), ("1", "1")):
        q = subprocess.run([str(td / "t.exe")], env={**os.environ, "RSX_LRB_SIMD": simd, "RSX_LRB_STREAM": stream},
                           capture_output=True, text=True, timeout=120)
        if q.returncode:
            sys.exit(f"FAIL: exit {q.returncode}")
        got, a, b = q.stdout.split()
        ref = ref or got
        ok &= got == ref
        print(f"RSX_LRB_SIMD={simd} RSX_LRB_STREAM={stream}: guest memory {got} {'same' if got == ref else 'DIFFERENT'}; three pieces {a} ms, glow at twice the size {b} ms")
print("PASS" if ok else "FAIL")
sys.exit(0 if ok else 1)
