#!/usr/bin/env python3
"""A target bound on a unit the program does not sample is not made ready for
reading (RSX_RT_USED), without the game.

rt_drop_unused is taken from the runtime's own source and compiled against small
stand-ins, with the runtime's own rsx_fp_texture_mask on made-up programs:
  * a target on a sampled unit stays, on any other unit it goes;
  * a program that changes from one batch to the next is read again;
  * an unknown program address keeps every unit; RSX_RT_USED=0 keeps them all;
  * the replay still takes what it makes ready from tex_rt.

    python scripts/test/rt_used_units.py [runtime folder]
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
VID = RT / "libs/video"
SRC = (VID / "rsx_d3d12_backend.c").read_text(encoding="latin-1").replace("\r\n", "\n")


def between(a, b):
    if SRC.count(a) != 1:
        sys.exit(f"FAIL: {a!r} is there {SRC.count(a)} times")
    i = SRC.index(a)
    return SRC[i:SRC.index(b, i)]


FN = between("static int rt_used_on(void)\n", "static void prepass_pipeline(")
if "    rt_drop_unused(dr);\n" not in between("static void prepass_pipeline(", "\nstatic void render_frame_body_inner"):
    sys.exit("FAIL: the pre-pass does not call rt_drop_unused")
if "int rt = dr->tex_rt[_u];\n" not in SRC:
    sys.exit("FAIL: the replay no longer takes what it makes ready from tex_rt")

C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
#include "rsx_fp_decompiler.h"
#define RSX_TEX_UNITS 16
#define FP_UCODE_MAX 4096
typedef struct { u32 fp_addr; int tex_rt[RSX_TEX_UNITS]; } D3D12DrawRecord;
static struct { u64 frame_count; } s_d3d;
static u8 mem[1 << 20]; u8* vm_base = mem;
static int unknown;
u32 cellGcmResolveLocated(int local, u32 off) { (void)local; return unknown ? 0xFFFFFFFFu : off; }
static const char* g_env;
#define getenv(n) g_env
@FN@
#undef getenv
/* A program of n TEX instructions on the units of `mask`, no constants. */
static void word(u32 a, u32 v) { mem[a] = (u8)(v >> 8); mem[a + 1] = (u8)v; mem[a + 2] = (u8)(v >> 24); mem[a + 3] = (u8)(v >> 16); }
static void program(u32 a, u32 mask)
{
    u32 last = a;
    memset(mem + a, 0, 512);
    word(a, 0x01u << 24); word(a + 4, 0); a += 16;             /* MOV */
    for (u32 u = 0; u < 16; u++) if (mask >> u & 1u) { word(a, 0x17u << 24 | u << 17); last = a; a += 16; }
    word(a, 0x01u << 24 | 1u); (void)last;                     /* MOV, end */
}
static u32 seed = 3; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 8; }
int main(int argc, char** argv)
{
    g_env = argc > 1 ? argv[1] : NULL;
    const int off = g_env && g_env[0] == '0';
    long kept = 0, gone = 0, bad = 0; u32 prog[8];
    for (int batch = 0; batch < 20000; batch++) {
        s_d3d.frame_count = (u64)batch;
        for (int p = 0; p < 8; p++) if (batch == 0 || rnd() % 3 == 0) { prog[p] = rnd() & 0xFFFFu; program(0x1000u * (p + 1), prog[p]); }
        for (int d = 0; d < 8; d++) {
            const u32 p = rnd() % 8; D3D12DrawRecord r; int was[16];
            unknown = 0;
            if (rsx_fp_texture_mask(mem + 0x1000u * (p + 1), FP_UCODE_MAX) != prog[p]) { printf("FAIL: made-up program\n"); return 1; }
            r.fp_addr = 0x1000u * (p + 1) | 1u;
            for (int u = 0; u < 16; u++) was[u] = r.tex_rt[u] = rnd() % 3 ? -1 : (int)(rnd() % 64);
            rt_drop_unused(&r);
            for (int u = 0; u < 16; u++) {
                const int want = off || (prog[p] >> u & 1u) ? was[u] : -1;
                bad += r.tex_rt[u] != want; kept += was[u] >= 0 && want >= 0; gone += was[u] >= 0 && want < 0;
            }
        }
    }
    unknown = 1; s_d3d.frame_count++;
    D3D12DrawRecord r; r.fp_addr = 0x1001u; for (int u = 0; u < 16; u++) r.tex_rt[u] = u;
    rt_drop_unused(&r); for (int u = 0; u < 16; u++) bad += r.tex_rt[u] != u;
    printf("RSX_RT_USED %s: kept %ld, let go %ld, wrong %ld\n", off ? "0" : "on", kept, gone, bad);
    return bad || kept < 1000 || (off ? gone != 0 : gone < 1000);
}
'''.replace("@FN@", FN)

cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
bad = 0
with tempfile.TemporaryDirectory() as t:
    c = pathlib.Path(t) / "t.c"
    exe = pathlib.Path(t) / "t.exe"
    c.write_text(C, encoding="utf-8")
    subprocess.run([cc, "-O2", "-w", f"-I{VID}", f"-I{RT / 'include'}", "-o", str(exe), str(c),
                    str(VID / "rsx_fp_decompiler.c")], check=True)
    for arg in ([], ["0"]):
        bad |= subprocess.run([str(exe), *arg]).returncode != 0
print("FAIL" if bad else "PASS")
sys.exit(int(bad))
