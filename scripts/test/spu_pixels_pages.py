#!/usr/bin/env python3
"""RSX_SPX_FAST: the SPUs' stored pixels found by written pages, same rectangles.

Compiles the renderer's own spu_vram_note and rsx_d3d12_spu_pixels (no game
files). The fast and the plain search get the same random stores into and around
several display buffers, some sharing a page or lying across each other: both
must record the same rectangles and leave the same units. Then threads store
beside the search, and no unit may be lost.

    python scripts/test/spu_pixels_pages.py [runtime folder]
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
typedef uint32_t u32; typedef uint8_t u8; typedef uint64_t u64;
#define FRAME_SETS 3
typedef struct ID3D12Resource ID3D12Resource;
static struct { int initialized; struct { int ms, dxgi; u32 w, h; } off_rt[8]; } s_d3d = { 1 };
static int s_device_lost, g_fast;
static struct { u32 off, pitch, w, h; } B[8];
int cellGcm_display_buffer(u32 i, u32* off, u32* pitch, u32* w, u32* h) { *off = B[i].off; *pitch = B[i].pitch; *w = B[i].w; *h = B[i].h; return B[i].pitch != 0; }
void (*g_spu_vram_hook)(uint32_t ea, uint32_t size);
static int disp_split(void) { return 1; } static u32 disp_key(u32 o) { return o; } static int off_rt_find(u32 k) { return 0; }
static int dxgi_is_rgba8_class(u32 d) { return 1; } static u32 rt_gw(int s) { return s_d3d.off_rt[s].w; } static u32 rt_gh(int s) { return s_d3d.off_rt[s].h; }
static int sw_slot(int s) { return 0; }
typedef struct { u32 key, x, y, w, h; } Rec; static Rec rec[2][60000]; static u32 nrec[2]; static long long units;
static void spx_record(u32 key, u32 base, u32 pitch, u32 x, u32 y, u32 w, u32 h, int slot)
{ Rec r = { key, x, y, w, h }; units += (long long)(w / 4u) * h; if (nrec[g_fast] < 60000) rec[g_fast][nrec[g_fast]++] = r; }
'''
MAIN = r'''
static u32 seed = 3; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 7; }
#define WORDS (0x2000000u >> 9)   /* the units of the first 32 MB */
static LONG keep[WORDS], left[WORDS];
static volatile LONG quit, made;
static DWORD WINAPI writer(LPVOID p)
{
    const u32 id = (u32)(uintptr_t)p;   /* a quarter of the width each, left to right: the search keeps 8 pieces a row */
    for (u32 y = 0; y < 1080u; y++) for (u32 k = 0; k < 20u; k++) {
        spu_vram_note(0xC0000000u + 0x660000u + y * 5888u + 64u + (id * 21u + k) * 64u, 64u); InterlockedAdd(&made, 4); if (!(k % 10u)) YieldProcessor(); }
    return 0;
}
int main(void)
{
    static const u32 pit[4] = { 5888, 5120, 7680, 3968 }; long bad = 0, recs = 0, quiet = 0;
    s_d3d.off_rt[0].w = 1440; s_d3d.off_rt[0].h = 1080;
    g_spu_vram_hook = spu_vram_note;
    for (int r = 0; r < 1500; r++) {
        memset(B, 0, sizeof B);
        const u32 nb = 1u + rnd() % 5u; u32 at = 128u * (rnd() % 200u);
        for (u32 i = 0; i < nb; i++) { B[i].off = at; B[i].pitch = pit[rnd() % 4]; B[i].w = 1440; B[i].h = 40u + rnd() % 300u;
            at += rnd() % 4 ? B[i].h * B[i].pitch : 128u * (rnd() % 3000u); }   /* side by side, or across each other */
        for (int pass = 0; pass < 3; pass++) {   /* what one search leaves, the next starts from */
            struct { u32 ea, n; } st[60]; const u32 ns = rnd() % 60u;
            for (u32 i = 0; i < ns; i++) { st[i].ea = 0xC0000000u + 16u * (rnd() % (at / 16u + 4000u)); st[i].n = rnd() % 3 ? 16u * (1u + rnd() % 400u) : 1u + rnd() % 40000u; }
            for (g_fast = 0; g_fast < 2; g_fast++) {
                nrec[g_fast] = 0;
                if (!g_fast) memcpy(keep, (void*)s_spu_vram_bits, sizeof keep); else memcpy((void*)s_spu_vram_bits, keep, sizeof keep);
                for (u32 i = 0; i < ns; i++) spu_vram_note(st[i].ea, st[i].n);
                s_spu_vram_seen = s_spu_vram_gen - 1; rsx_d3d12_spu_pixels();
                if (!g_fast) memcpy(left, (void*)s_spu_vram_bits, sizeof left);
            }
            bad += nrec[0] != nrec[1] || memcmp(rec[0], rec[1], nrec[0] * sizeof(Rec)) || memcmp(left, (void*)s_spu_vram_bits, sizeof left);
            recs += nrec[0]; quiet += !nrec[0];
        }
        memset((void*)s_spu_vram_bits, 0, sizeof s_spu_vram_bits);
    }
    printf("4500 searches, %ld rectangles, %ld without any, %ld differ\n", recs, quiet, bad);
    memset(B, 0, sizeof B); for (int i = 0; i < 4; i++) { B[i].off = 0x660000u * i; B[i].pitch = 5888; B[i].w = 1440; B[i].h = 1080; }
    long lost = 0;
    for (int r = 0; r < 60; r++) {
        HANDLE t[4]; units = 0; made = 0; g_fast = 1;
        for (int i = 0; i < 4; i++) t[i] = CreateThread(0, 0, writer, (LPVOID)(uintptr_t)i, 0, 0);
        while (WaitForMultipleObjects(4, t, TRUE, 0) == WAIT_TIMEOUT) rsx_d3d12_spu_pixels();
        rsx_d3d12_spu_pixels(); for (int i = 0; i < 4; i++) CloseHandle(t[i]);
        lost += made - (long)units;
    }
    printf("60 pictures stored by 4 threads beside the search, %ld units each, %ld lost\n", made, lost);
    for (int kind = 0; kind < 2; kind++) for (g_fast = 0; g_fast < 2; g_fast++) {
        LARGE_INTEGER a, b, f; QueryPerformanceFrequency(&f); double us = 0;
        for (int k = 0; k < 60; k++) {
            if (kind) for (u32 y = 200; y < 260; y++) spu_vram_note(0xC0000000u + 0x660000u + y * 5888u + 288u, 5184u); else spu_vram_note(0xCF000000u, 128u);
            QueryPerformanceCounter(&a); rsx_d3d12_spu_pixels(); QueryPerformanceCounter(&b); us += (double)(b.QuadPart - a.QuadPart) * 1e6 / (double)f.QuadPart; }
        printf("%s, RSX_SPX_FAST=%d: %.1f us\n", kind ? "60 rows written in one of four buffers" : "nothing written in them", g_fast, us / 60);
    }
    return bad || lost || recs < 1000 || quiet > 4000;
}
'''


def main():
    body = between("#define SPU_VRAM_SHIFT 4", "static void spx_record(") + between("void rsx_d3d12_spu_pixels(void)\n", "static void spx_replay(")
    i = body.index("static int spx_fast(void)")
    body = body[:i] + "static int spx_fast(void) { return g_fast; }\n" + body[body.index("\n}\n", i) + 3:]
    cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
    with tempfile.TemporaryDirectory() as t:
        c = pathlib.Path(t) / "t.c"
        exe = pathlib.Path(t) / "t.exe"
        c.write_text(HEAD + body + MAIN, encoding="latin-1")
        subprocess.run([cc, "-O2", "-w", "-o", str(exe), str(c)], check=True)
        bad = subprocess.run([str(exe)]).returncode
    print("FAIL" if bad else "PASS")
    return bad


if __name__ == "__main__":
    sys.exit(main())
