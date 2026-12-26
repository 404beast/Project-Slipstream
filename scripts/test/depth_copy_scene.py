"""The depth copy the motion blur reads (own_depth_for, dz_copy_due): with a window-sized
scene it is taken from whichever of the four scene targets was drawn, never from a
cube face with the same depth surface. Native, without a game or a GPU."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream'))
(root / 'scratch').mkdir(exist_ok=True)
folder = Path(tempfile.mkdtemp(prefix='depth-copy-', dir=root / 'scratch'))
source = (runtime / 'libs/video/rsx_d3d12_backend.c').read_text(encoding='utf-8', errors='replace')


def cut(first, last):
    start = source.index(first)
    return source[start:source.index(last, start)]


due = cut('static u32 s_dz_want;', 'static ID3D12PipelineState* s_depth_resolve_pso;')
own = cut('static int own_depth_for(', '\n}\n') + '\n}\n'
harness = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned u32; typedef unsigned long long u64;
typedef struct { int is_clear, is_vp, zonly; u32 rt_off, rt_w, rt_h, zeta_off; } D3D12DrawRecord;
static struct { u32 width, height; u64 frame_count; struct { u32 off, w, h; void* ms; } off_rt[8]; } s_d3d;
static struct { D3D12DrawRecord draws[16]; u32 draw_count; } s_fr, *FR = &s_fr;
#define ZB_MAX 4
static struct { void* res; u32 off, w, h; } s_zb[ZB_MAX];
static u32 s_gw = 1920, s_gh = 1080;
static int rt_own_depth_on(void) { return 1; }
static int off_rt_find(u32 off) { for (int i = 0; i < 8; i++) if (s_d3d.off_rt[i].off == off) return i; return -1; }
''' + due + own + r'''
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); return 1; } } while (0)
enum { Z = 0x1980000, CUBE = 0x4165000 };
static const u32 scene[4] = { 0x1, 0x660000, 0xCC0000, 0x1320000 };
static void draw(u32 rt, u32 w, u32 h, u32 z) {
    D3D12DrawRecord* d = &FR->draws[FR->draw_count++]; memset(d, 0, sizeof *d);
    d->is_vp = 1; d->rt_off = rt; d->rt_w = w; d->rt_h = h; d->zeta_off = z; }
int main(int argc, char** argv)
{
    const int old = argc > 1; int stale = 0, sh, z; (void)argv;
    if (old) _putenv("RSX_DZ_SCENE=0");
    s_d3d.width = 1920; s_d3d.height = 1080;
    for (int i = 0; i < 4; i++) { s_d3d.off_rt[i].off = scene[i]; s_d3d.off_rt[i].w = 1920; s_d3d.off_rt[i].h = 1080; }
    s_d3d.off_rt[4].off = CUBE; s_d3d.off_rt[4].w = 516; s_d3d.off_rt[4].h = 1058;
    s_zb[0].res = &s_zb; s_zb[0].off = Z; s_zb[0].w = 516; s_zb[0].h = 1058;   /* the face's own depth */
    s_dz_src = CUBE;                       /* the first target ever seen with Z */
    /* no draw and no earlier reader tells which target it was: the hint does */
    draw(0x2200002, 1296, 972, 0);
    CHECK(own_depth_for(0, Z, 1368, 1026, &sh, 0) == -1 && sh == -1);
    CHECK(own_depth_for(0, Z, 1368, 1026, &sh, scene[2]) == -1 && sh == 2);
    for (int f = 0; f < 40; f++) {
        s_d3d.frame_count++;
        const u32 rt = scene[f % 4];
        FR->draw_count = 0;
        draw(CUBE, 258, 529, Z);
        if (f % 2) {                       /* the blur in the batch after the scene */
            draw(rt, 1440, 1080, Z);
            const int due = dz_copy_due(f % 4, -1, Z);
            s_d3d.frame_count++; FR->draw_count = 0;
            draw(0x2200002, 1296, 972, 0);
            z = own_depth_for(0, Z, 1368, 1026, &sh, 0);
            CHECK(z == -1 && sh >= 0 && sh < 4);       /* any of the four: only its size counts */
            stale += !due;
        } else {                           /* in the same one: bound before anything is replayed */
            draw(rt, 1440, 1080, Z);
            draw(0x2200002, 1296, 972, 0);
            z = own_depth_for(2, Z, 1368, 1026, &sh, 0);
            CHECK(z == -1 && sh == f % 4);
            s_dz_want = Z; s_dz_scene = z < 0 && sh >= 0 && dz_scene_on(); s_dz_asked = s_d3d.frame_count;
            CHECK(old || !dz_copy_due(4, 0, Z));       /* the cube face is not the scene */
            stale += !dz_copy_due(f % 4, -1, Z);
        }
    }
    if (old) { CHECK(stale == 40); puts("PASS rollback: RSX_DZ_SCENE=0 never copies the scene's depth here"); return 0; }
    CHECK(stale == 0);
    CHECK(!dz_copy_due(0, -1, 0x2900000));             /* another depth surface */
    CHECK(!dz_copy_due(4, -1, Z));                     /* a target that is not window-sized */
    s_d3d.frame_count += 1000; CHECK(!dz_copy_due(0, -1, Z));   /* nobody has asked for long */
    /* a scene that is not window-sized has its own buffer, as before */
    for (int i = 0; i < 4; i++) s_d3d.off_rt[i].w = 1440;
    s_zb[1].res = &s_zb; s_zb[1].off = Z; s_zb[1].w = 1440; s_zb[1].h = 1080;
    FR->draw_count = 0; draw(scene[0], 1440, 1080, Z); draw(0x2200002, 1296, 972, 0);
    CHECK(own_depth_for(1, Z, 1368, 1026, &sh, 0) == 1 && sh == -1);
    puts("PASS depth copy: the scene's depth in every frame, no cube face, none when nobody reads it");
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
env = {k: v for k, v in os.environ.items() if k != 'RSX_DZ_SCENE'}
subprocess.run([str(folder / 'test.exe')], check=True, env=env)
subprocess.run([str(folder / 'test.exe'), 'old'], check=True, env=dict(env, RSX_DZ_SCENE='0'))
