"""The surfaces drawn into lately (drawn_note, drawn_find): the scene is still found
for its copy after many other surfaces were drawn in the same batch. Native, without
a game or a GPU."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream'))
(root / 'scratch').mkdir(exist_ok=True)
folder = Path(tempfile.mkdtemp(prefix='drawn-surfaces-', dir=root / 'scratch'))
source = (runtime / 'libs/video/rsx_d3d12_backend.c').read_text(encoding='utf-8', errors='replace')


def cut(first, last):
    start = source.index(first)
    return source[start:source.index(last, start)]


table = cut('typedef struct { u32 off, pitch, w, h; u64 batch', '/* One-off pictures (RSX_PSO_WAIT_ONESHOT')
find = cut('static u32 drawn_rows(u32 rt_h)', '    return 1;\n}\n') + '    return 1;\n}\n'
harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned u32; typedef unsigned char u8; typedef unsigned long long u64;
typedef struct { int is_clear, is_vp; u32 rt_off, rt_pitch, rt_w, rt_h; } D3D12DrawRecord;
static u32 s_gh = 1080;
static u32 rt_key_off(u32 key) { return key < 64u ? 0u : key & ~7u; }
''' + table + find + r'''
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); return 1; } } while (0)
static void draw(u32 off, u32 pitch, u32 w, u32 h) {
    D3D12DrawRecord d = {0}; d.is_vp = 1; d.rt_off = off; d.rt_pitch = pitch; d.rt_w = w; d.rt_h = h; drawn_note(&d); }
int main(int argc, char** argv)
{
    const u32 scene = 0xCC0000, copy = 0xD11120;   /* a copy starts inside the scene */
    const int small = argc > 1; D3D12DrawRecord out; int lost = 0; (void)argv;
    for (int frame = 0; frame < 200; frame++) {
        /* 40 small surfaces and the scene, in an order that changes; all in one batch */
        for (int i = 0; i < 40; i++) {
            draw(0x4000000u + (u32)((i * 7 + frame) % 40) * 0x10000u, 1280, 256, 256);
            if (i == 10 + frame % 20) draw(scene, 6144, 1440, 1080);
        }
        if (!drawn_find(copy, 6144, &out)) lost++;
        else CHECK(out.rt_off == scene && out.rt_w == 1440 && out.rt_h == 1080);
        s_cut_epoch++;
    }
    if (small) { CHECK(lost > 0); printf("PASS rollback: 16 entries lose the scene in %d of 200 frames\n", lost); return 0; }
    CHECK(lost == 0);
    s_cut_epoch += 3; CHECK(!drawn_find(copy, 6144, &out));   /* too long ago: as before */
    puts("PASS drawn surfaces: the scene is found in every frame, old draws are not");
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
env = {k: v for k, v in os.environ.items() if k != 'RSX_DRAWN_SURFACES'}
subprocess.run([str(folder / 'test.exe')], check=True, env=env)
subprocess.run([str(folder / 'test.exe'), 'small'], check=True, env=dict(env, RSX_DRAWN_SURFACES='16'))
