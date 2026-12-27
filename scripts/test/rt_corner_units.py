#!/usr/bin/env python3
"""A texture on units 4-15 that is only a corner of a render target reads that
corner, not the whole target (RSX_RT_WIN_HI), without the game.

rtwin_size, rtwin_get and rtwin_refresh are taken from the runtime's own source
and compiled against a small stand-in for Direct3D that really copies texels:
  * GT6's dust (480x360 or 600x450 of a 1440x1080 surface held in 1920x1080
    pixels) gets a texture of 640x360 or 800x450 with the corner's texels;
  * a texture as large as the target, or larger, gets none;
  * it is copied again only after the target was drawn, and never from a target
    the draw writes;
  * places are reused, never one that a batch in flight may still name.

    python scripts/test/rt_corner_units.py [runtime folder]
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
SRC = (RT / "libs/video/rsx_d3d12_backend.c").read_text(encoding="utf-8").replace("\r\n", "\n")


def between(a, b):
    if SRC.count(a) != 1:
        sys.exit(f"FAIL: {a!r} is there {SRC.count(a)} times")
    i = SRC.index(a)
    return SRC[i:SRC.index(b, i)]


CODE = between("typedef struct { u32 off, w, h, dxgi; ID3D12Resource* res; u64 used, seq; } RtWin;",
               "/* The units a fragment program reads at a level of its own (TXL). */")
for text in ("dr->tex_win = 0;", "dr->tex_win |= (u16)(1u << wi);", "did |= rtwin_refresh(wi, cur_rt, cur_m);"):
    if SRC.count(text) != 1:
        sys.exit(f"FAIL: the renderer does not have {text!r} once")
if SRC.index("did |= rtwin_refresh(") > SRC.index("int rt = dr->tex_rt[_u];\n"):
    sys.exit("FAIL: the copy is not made before the draw's textures are bound")

C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d12.h>
typedef unsigned char u8; typedef unsigned short u16; typedef unsigned int u32; typedef unsigned long long u64;
/* A texture of the stand-in: the pointer the code sees is really a Tex*. */
typedef struct { u32 w, h, state; int live; u32* px; } Tex;
typedef struct { u32 off, w, h, dxgi; ID3D12Resource* res; u64 drawn_seq; } OffRT;
#define MAX_OFF_RTS 4
static int errors; static long copies, made, dropped;
#define CHECK(c) do { if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); errors++; } } while (0)
static HRESULT STDMETHODCALLTYPE make(ID3D12Device* d, const D3D12_HEAP_PROPERTIES* hp, D3D12_HEAP_FLAGS f, const D3D12_RESOURCE_DESC* td,
                                      D3D12_RESOURCE_STATES st, const D3D12_CLEAR_VALUE* cv, REFIID id, void** out)
{
    (void)d; (void)hp; (void)f; (void)cv; (void)id;
    Tex* t = calloc(1, sizeof *t); t->w = (u32)td->Width; t->h = td->Height; t->state = st; t->live = 1;
    t->px = calloc((size_t)t->w * t->h, 4); *out = t; made++; return S_OK;
}
static void STDMETHODCALLTYPE barrier(ID3D12GraphicsCommandList* l, UINT n, const D3D12_RESOURCE_BARRIER* b)
{
    (void)l;
    for (UINT i = 0; i < n; i++) { Tex* t = (Tex*)b[i].Transition.pResource;
        CHECK(t->state == (u32)b[i].Transition.StateBefore); t->state = b[i].Transition.StateAfter; }
}
static void STDMETHODCALLTYPE copy(ID3D12GraphicsCommandList* l, const D3D12_TEXTURE_COPY_LOCATION* d, UINT x, UINT y, UINT z,
                                   const D3D12_TEXTURE_COPY_LOCATION* s, const D3D12_BOX* b)
{
    (void)l; (void)z; Tex* a = (Tex*)d->pResource; Tex* t = (Tex*)s->pResource;
    CHECK(a->live && t->live && a->state == D3D12_RESOURCE_STATE_COPY_DEST && t->state == D3D12_RESOURCE_STATE_COPY_SOURCE);
    CHECK(!x && !y && b->right <= t->w && b->bottom <= t->h && b->right - b->left == a->w && b->bottom - b->top == a->h);
    for (u32 r = b->top; r < b->bottom; r++) memcpy(a->px + (size_t)(r - b->top) * a->w, t->px + (size_t)r * t->w + b->left, 4u * a->w);
    copies++;
}
static ID3D12DeviceVtbl dv; static ID3D12Device dev = { &dv };
static ID3D12GraphicsCommandListVtbl lv; static ID3D12GraphicsCommandList list = { &lv };
static struct { ID3D12Device* device; ID3D12GraphicsCommandList* cmd_list; u64 frame_count; OffRT off_rt[MAX_OFF_RTS]; } s_d3d;
static int off_rt_find(u32 off) { for (int i = 0; i < MAX_OFF_RTS; i++) if (s_d3d.off_rt[i].res && s_d3d.off_rt[i].off == off) return i; return -1; }
static void off_rt_transition(int i, D3D12_RESOURCE_STATES to) { ((Tex*)s_d3d.off_rt[i].res)->state = to; }
static void off_rt_defer_release(ID3D12Resource* r) { ((Tex*)r)->live = 0; dropped++; }
#define DRED_MARK_COPY(l) ((void)0)
static const char* g_env;
#define getenv(n) g_env
@CODE@
#undef getenv
static void target(int i, u32 off, u32 w, u32 h)
{
    Tex* t = calloc(1, sizeof *t); t->w = w; t->h = h; t->live = 1; t->px = calloc((size_t)w * h, 4);
    s_d3d.off_rt[i].off = off; s_d3d.off_rt[i].w = w; s_d3d.off_rt[i].h = h; s_d3d.off_rt[i].dxgi = 28; s_d3d.off_rt[i].res = (ID3D12Resource*)t;
}
static u64 seq;
static void draw(int i, u32 v) { Tex* t = (Tex*)s_d3d.off_rt[i].res; for (u32 p = 0; p < t->w * t->h; p++) t->px[p] = v + p; s_d3d.off_rt[i].drawn_seq = ++seq; }
static int same(int win, int i)
{
    const Tex* a = (Tex*)s_rtwin[win].res; const Tex* t = (Tex*)s_d3d.off_rt[i].res;
    for (u32 y = 0; y < a->h; y++) if (memcmp(a->px + (size_t)y * a->w, t->px + (size_t)y * t->w, 4u * a->w)) return 0;
    return a->state == D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE;
}
int main(int argc, char** argv)
{
    g_env = argc > 1 ? argv[1] : NULL;
    if (g_env) { CHECK(!rtwin_on()); printf(errors ? "" : "off\n"); return errors != 0; }
    CHECK(rtwin_on());
    dv.CreateCommittedResource = make; lv.ResourceBarrier = barrier; lv.CopyTextureRegion = copy;
    s_d3d.device = &dev; s_d3d.cmd_list = &list; s_d3d.frame_count = 100;
    u32 w = 0, h = 0; const int none[3] = { -1, -1, -1 };
    CHECK(rtwin_size(480, 360, 1440, 1080, 1920, 1080, &w, &h) && w == 640 && h == 360);
    CHECK(rtwin_size(600, 450, 1440, 1080, 1920, 1080, &w, &h) && w == 800 && h == 450);
    CHECK(rtwin_size(480, 360, 1920, 1080, 1920, 1080, &w, &h) && w == 480 && h == 360);
    CHECK(!rtwin_size(1440, 1080, 1440, 1080, 1920, 1080, &w, &h) && !rtwin_size(2048, 360, 1440, 1080, 1920, 1080, &w, &h));
    CHECK(!rtwin_size(480, 2160, 1440, 1080, 1920, 1080, &w, &h) && !rtwin_size(0, 360, 1440, 1080, 1920, 1080, &w, &h));
    target(0, 0x2200000, 1920, 1080); target(1, 0xCC0000, 1920, 1080);
    draw(0, 5);
    const int a = rtwin_get(0, 480, 360);
    CHECK(a >= 0 && rtwin_refresh(a, 1, none) == 1 && same(a, 0) && copies == 1);
    CHECK(rtwin_refresh(a, 1, none) == 0 && copies == 1);            /* nothing drawn since */
    draw(0, 99); CHECK(!same(a, 0) && rtwin_refresh(a, 1, none) == 1 && same(a, 0));
    draw(0, 7); { const int m[3] = { 0, -1, -1 };
        CHECK(!rtwin_refresh(a, 0, none) && !rtwin_refresh(a, 1, m) && copies == 2); }  /* the draw writes it */
    CHECK(rtwin_get(0, 480, 360) == a && made == 1);
    s_d3d.off_rt[0].res = NULL; CHECK(!rtwin_refresh(a, 1, none)); target(0, 0x2200000, 1920, 1080);
    /* The dust's size follows how much there is: places run out, none in use is taken. */
    for (u32 i = 1; i < RTWIN_MAX; i++) CHECK(rtwin_get(0, 480 + i, 360) >= 0);
    CHECK(rtwin_get(0, 900, 360) < 0 && !dropped);
    s_d3d.frame_count += 7; CHECK(rtwin_get(0, 480, 360) == a && rtwin_get(0, 900, 360) < 0);
    s_d3d.frame_count += 1; { const int n = rtwin_get(0, 900, 360); CHECK(n >= 0 && n != a && dropped == 1); draw(0, 3); CHECK(rtwin_refresh(n, 1, none) == 1 && same(n, 0)); }
    if (!errors) printf("sizes, texels, %ld copies, reuse: right\n", copies);
    return errors != 0;
}
'''

clang = next((c for c in (shutil.which("clang"), r"C:\Program Files\LLVM\bin\clang.exe") if c and os.path.exists(c)), None)
if not clang:
    sys.exit("FAIL: clang not found")
with tempfile.TemporaryDirectory() as d:
    src, exe = pathlib.Path(d) / "t.c", pathlib.Path(d) / "t.exe"
    src.write_text(C.replace("@CODE@", CODE), encoding="utf-8")
    r = subprocess.run([clang, "-O1", "-Wno-deprecated-declarations", "-Wno-incompatible-pointer-types", str(src), "-o", str(exe), "-ldxguid"], capture_output=True, text=True)
    if r.returncode:
        sys.exit("FAIL: does not compile\n" + r.stderr[-3000:])
    for args in ([], ["0"]):
        r = subprocess.run([str(exe), *args], capture_output=True, text=True, timeout=60)
        print(r.stdout, end="")
        if r.returncode:
            sys.exit("FAIL")
print("PASS")
