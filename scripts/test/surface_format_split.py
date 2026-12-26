"""A surface address drawn in half-float and 8-bit colour keeps a target for each
(rt_fmt_key, off_rt_find_tex, off_rt_find_in). Native, without a game or a GPU."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream'))
(root / 'scratch').mkdir(exist_ok=True)
folder = Path(tempfile.mkdtemp(prefix='format-split-', dir=root / 'scratch'))
source = (runtime / 'libs/video/rsx_d3d12_backend.c').read_text()


def cut(first, last):
    start = source.index(first)
    return source[start:source.index(last, start)]


keys = cut('#define RT_FP16_KEY 2u', '/* RSX_CUBE_SCALE (2;')
finds = cut('static u32 s_rt_ix[MAX_OFF_RTS];', "/* The draw's border-addressed units")
harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <emmintrin.h>
typedef unsigned u32; typedef unsigned char u8; typedef unsigned long long u64;
enum { DXGI_FORMAT_R32G32B32A32_FLOAT = 2, DXGI_FORMAT_R16G16B16A16_FLOAT = 10, DXGI_FORMAT_R8G8B8A8_UNORM = 28 };
#define MAX_OFF_RTS 64
typedef struct { void* res; u32 off, w, h, dxgi, pitch, aa; } OffRT;
static struct { u64 frame_count; OffRT off_rt[MAX_OFF_RTS]; } s_d3d;
''' + keys + finds + r'''
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); return 1; } } while (0)
static void put(int i, u32 off, u32 dxgi) {
    OffRT r = {&s_d3d, off, 1280, 972, dxgi, 8192, 0}; s_d3d.off_rt[i] = r; s_rt_ix_ok = 0; }
int main(int argc, char** argv)
{
    const u32 F16 = 0x14B, RGBA = 0x148, T16 = 0xFA, T8 = 0xE5, A = 0x02200000, B = 0x03500000, C = 0x04000000;
    const int on = argc < 2; u32 x = 9, y = 9; (void)argv;
    /* One format only: the plain address, for ever. */
    for (int f = 0; f < 9; f++) { s_d3d.frame_count = f; CHECK(rt_fmt_key(B, F16) == B); }
    /* Two formats, but far apart: an address the title reuses. */
    s_d3d.frame_count = 10; CHECK(rt_fmt_key(C, F16) == C);
    s_d3d.frame_count = 50; CHECK(rt_fmt_key(C, RGBA) == C);
    /* Both within a frame: split from then on, 8-bit keeps the address. */
    s_d3d.frame_count = 60;
    CHECK(rt_fmt_key(A, F16) == A); CHECK(rt_fmt_key(A, RGBA) == A);
    CHECK(rt_fmt_key(A, F16) == (on ? (A | RT_FP16_KEY) : A)); CHECK(rt_fmt_key(A, RGBA) == A);
    /* Many other surfaces must not push a split address out. */
    for (u32 i = 1; i < 300; i++) rt_fmt_key(0x10000000u + i * 0x1000u, RGBA);
    CHECK(rt_fmt_key(A, F16) == (on ? (A | RT_FP16_KEY) : A));
    CHECK(rt_fmt_key(0, F16) == 0 && rt_fmt_key(1, F16) == 1);   /* display keys */
    if (!on) { puts("PASS rollback: one key per address"); return 0; }
    /* Textures find the target of their own format, whole or inside it, in either slot order. */
    for (int o = 0; o < 2; o++) {
        put(o, A, DXGI_FORMAT_R8G8B8A8_UNORM); put(!o, A | RT_FP16_KEY, DXGI_FORMAT_R16G16B16A16_FLOAT);
        CHECK(off_rt_find_tex(A, T16) == !o && off_rt_find_tex(A, T8) == o);
        CHECK(off_rt_find_in(A + 324 * 8192 + 80, T16, &x, &y) == !o && x == 10 && y == 324);
        CHECK(off_rt_find_in(A + 324 * 8192 + 80, T8, &x, &y) == o && x == 20 && y == 324);
    }
    /* An unsplit half-float target still serves either format. */
    memset(s_d3d.off_rt, 0, sizeof s_d3d.off_rt); put(0, B, DXGI_FORMAT_R16G16B16A16_FLOAT);
    CHECK(off_rt_find_tex(B, T16) == 0 && off_rt_find_tex(B, T8) == 0);
    CHECK(off_rt_find_in(B + 8192, T16, &x, &y) == 0 && x == 0 && y == 1);
    CHECK(off_rt_find_in(B + 8192, T8, &x, &y) == 0);
    puts("PASS format split: keys, whole and inner lookups, unsplit targets unchanged");
    return 0;
}
'''
(folder / 'test.c').write_text(harness)
batch = folder / 'build.cmd'
batch.write_text('@echo off\nset "PATH=C:\\Program Files (x86)\\Microsoft Visual Studio\\Installer;%PATH%"\n'
    'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    'if errorlevel 1 exit /b 1\n'
    '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /O2 /MD /std:c17 /D_CRT_SECURE_NO_WARNINGS '
    f'/Fo"{folder}/test.obj" /Fe"{folder}/test.exe" "{folder}/test.c"\n')
subprocess.run(['cmd', '/c', str(batch)], check=True)
env = {k: v for k, v in os.environ.items() if k != 'RSX_RT_FMT_SPLIT'}
subprocess.run([str(folder / 'test.exe')], env=env, check=True)
subprocess.run([str(folder / 'test.exe'), 'off'], env=dict(env, RSX_RT_FMT_SPLIT='0'), check=True)
