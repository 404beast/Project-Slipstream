#!/usr/bin/env python3
"""A snapshot that copies only what was drawn into since the last one
(RSX_SELF_DIRTY), without the game.

rt_dirty_all, sd_op, sd_before_copy, sd_after_copy, sd_drawn and
off_rt_self_capture_box are taken from the runtime's own source and run on
small pictures in memory, in the order the replay calls them: draws through a
scissor, draws that read their own target, clears, draws with no known scissor,
copies into the target, writers from outside the walk, targets that change
places. After every snapshot it must equal its target. With RSX_SELF_DIRTY=0
every snapshot must copy the whole target.

    python scripts/test/self_read_dirty.py [runtime folder]
"""
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
SRC = (RT / "libs/video/rsx_d3d12_backend.c").read_text(encoding="latin-1").replace("\r\n", "\n")


def between(a, b, start=0):
    i = SRC.index(a, start)
    return SRC[i:SRC.index(b, i)]


RULE = between("static int self_dirty_on(void)\n", "static D3D12_CPU_DESCRIPTOR_HANDLE off_rt_rtv_(int slot);")
COPY = between("static void off_rt_self_capture_box(int slot, const D3D12_BOX* box)\n{", "\n}\n") + "\n}\n"

# The wiring: who marks, and in which order the replay calls.
bad = []
walk = SRC[SRC.index("int bb_dirty = 1;"):]
order = ["for (int i = 0; i < MAX_OFF_RTS; i++) rt_dirty_all(i);", "rt_sheet_gather(want, cur_rt);", "sd_op(want); sc_set = 0;",
         "rt_dirty_all(wantm[_m]);", "vp_valid = 1; sc_set = 1;", "sd_before_copy();", "sd_after_copy();",
         "DrawIndexedInstanced(", "sd_drawn(cur_rt, sc_set ? &last_sc : NULL);"]
at = 0
for o in order:
    k = walk.find(o, at)
    if k < 0:
        bad.append(f"the replay no longer has, in this order: {o}")
        break
    at = k
if "if (to == D3D12_RESOURCE_STATE_COPY_DEST) rt_dirty_all(slot);" not in between("static void off_rt_transition(int slot, D3D12_RESOURCE_STATES to)\n{", "\n}\n"):
    bad.append("a copy into a target does not mark it")
if "{ rt_dirty_all(slot); return off_rt_rtv_(slot); }" not in SRC:
    bad.append("off_rt_rtv does not mark the target")
if "rt_dirty_all(slot);" not in between("static ID3D12Resource* off_rt_self_ensure(int slot)\n{", "\n}\n"):
    bad.append("a new snapshot is not marked")
first = SRC.index("int bb_dirty = 1;")
if "off_rt_rtv_(" in SRC[SRC.index("static D3D12_CPU_DESCRIPTOR_HANDLE off_rt_rtv_(int slot)   /*") + 60:first]:
    bad.append("a function outside the replay draws through off_rt_rtv_")
for b in bad:
    print("FAIL:", b)

C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef unsigned char u8; typedef unsigned u32; typedef unsigned long long u64; typedef long LONG; typedef long long LONG64;
typedef unsigned UINT; typedef int DXGI_FORMAT; typedef int D3D12_RESOURCE_STATES;
typedef struct { LONG left, top, right, bottom; } D3D12_RECT;
typedef struct { UINT left, top, front, right, bottom, back; } D3D12_BOX;
enum { W = 24, H = 16, MAX_OFF_RTS = 4 };
typedef struct { u8 px[W * H]; } ID3D12Resource;
typedef struct { int Type, Flags; struct { ID3D12Resource* pResource; int StateBefore, StateAfter, Subresource; } Transition; } D3D12_RESOURCE_BARRIER;
typedef struct { ID3D12Resource* pResource; int Type, SubresourceIndex; } D3D12_TEXTURE_COPY_LOCATION;
enum { D3D12_RESOURCE_BARRIER_TYPE_TRANSITION, D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES, D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX,
       D3D12_RESOURCE_STATE_RENDER_TARGET, D3D12_RESOURCE_STATE_RESOLVE_SOURCE, D3D12_RESOURCE_STATE_PIXEL_SHADER_RESOURCE,
       D3D12_RESOURCE_STATE_RESOLVE_DEST, D3D12_RESOURCE_STATE_COPY_SOURCE, D3D12_RESOURCE_STATE_COPY_DEST };
typedef struct { ID3D12Resource *res, *self, *ms; u32 off, w, h, dxgi; int ms_dirty, st, self_ok; D3D12_RECT self_d; } OffRT;
static long whole, part;
struct vt; typedef struct { struct vt* lpVtbl; } CL;
struct vt { void (*ResourceBarrier)(CL*, UINT, D3D12_RESOURCE_BARRIER*);
            void (*ResolveSubresource)(CL*, ID3D12Resource*, UINT, ID3D12Resource*, UINT, DXGI_FORMAT);
            void (*CopyTextureRegion)(CL*, D3D12_TEXTURE_COPY_LOCATION*, UINT, UINT, UINT, D3D12_TEXTURE_COPY_LOCATION*, const D3D12_BOX*);
            void (*CopyResource)(CL*, ID3D12Resource*, ID3D12Resource*); };
static void v_b(CL* c, UINT n, D3D12_RESOURCE_BARRIER* b) { (void)c; (void)n; (void)b; }
static void v_r(CL* c, ID3D12Resource* d, UINT a, ID3D12Resource* s, UINT b, DXGI_FORMAT f) { (void)c; (void)a; (void)b; (void)f; *d = *s; }
static void v_c(CL* c, D3D12_TEXTURE_COPY_LOCATION* d, UINT x, UINT y, UINT z, D3D12_TEXTURE_COPY_LOCATION* s, const D3D12_BOX* b)
{ (void)c; (void)z; part++; for (UINT j = b->top; j < b->bottom; j++) for (UINT i = b->left; i < b->right; i++)
      d->pResource->px[(y + j - b->top) * W + x + i - b->left] = s->pResource->px[j * W + i]; }
static void v_a(CL* c, ID3D12Resource* d, ID3D12Resource* s) { (void)c; whole++; *d = *s; }
static struct vt vt = { v_b, v_r, v_c, v_a }; static CL cl = { &vt };
static struct { OffRT off_rt[MAX_OFF_RTS]; CL* cmd_list; } s_d3d;
static LONG s_self_copies, s_self_resolved; static LONG64 s_self_bytes; static u32 s_dt_why;
static void InterlockedIncrement(LONG* p) { ++*p; }
static void InterlockedExchangeAdd64(LONG64* p, LONG64 v) { *p += v; }
static int rsx_dxgi_bpp_bytes(DXGI_FORMAT f) { (void)f; return 1; }
static int self_resolve_on(void) { return 1; }
static void self_check(int slot) { (void)slot; }
static void rt_dirty_all(int slot);
static void off_rt_transition(int slot, int to)
{ OffRT* r = &s_d3d.off_rt[slot]; if (to == D3D12_RESOURCE_STATE_COPY_DEST) rt_dirty_all(slot); 
  if (r->ms) { if (to != D3D12_RESOURCE_STATE_RENDER_TARGET && r->ms_dirty) { *r->res = *r->ms; r->ms_dirty = 0; } } r->st = to; }
@RULE@
@COPY@
static u32 seed = 11; static u32 rnd(u32 n) { seed = seed * 1664525u + 1013904223u; return (seed >> 8) % n; }
static void paint(ID3D12Resource* p, D3D12_RECT r) { for (LONG y = r.top < 0 ? 0 : r.top; y < r.bottom && y < H; y++) for (LONG x = r.left < 0 ? 0 : r.left; x < r.right && x < W; x++) if (rnd(4)) p->px[y * W + x] = (u8)rnd(256); }
int main(void)
{
    static ID3D12Resource mem[12]; long bad = 0, reads = 0; const D3D12_RECT all = { 0, 0, W, H };
    s_d3d.cmd_list = &cl;
    for (int i = 0; i < 4; i++) { OffRT* r = &s_d3d.off_rt[i]; r->res = &mem[i]; r->self = &mem[4 + i]; r->w = W; r->h = H; if (i == 3) r->ms = &mem[8]; }
    for (int batch = 0; batch < 20000; batch++) {
        for (int i = 0; i < MAX_OFF_RTS; i++) rt_dirty_all(i);
        for (int op = 0; op < 30; op++) {
            const u32 what = rnd(24); const int t = (int)rnd(4), m = rnd(6) ? -1 : (int)rnd(3);
            OffRT* r = &s_d3d.off_rt[t]; ID3D12Resource* to = r->ms ? r->ms : r->res;
            if (what == 0) { off_rt_transition(t, D3D12_RESOURCE_STATE_COPY_DEST); paint(r->res, all); if (r->ms) *r->ms = *r->res; continue; }   /* an upload, a sheet's parts */
            if (what == 1) { rt_dirty_all(t); paint(to, all); r->ms_dirty = 1; continue; }              /* a pass of the runtime's own */
            if (what == 2 && t < 3) { const int u = (int)rnd(3); OffRT q = *r; *r = s_d3d.off_rt[u]; s_d3d.off_rt[u] = q; continue; }   /* a parked one comes back */
            D3D12_RECT sc = { (LONG)rnd(W + 4) - 4, (LONG)rnd(H + 4) - 4, 0, 0 };
            sc.right = sc.left + (LONG)rnd(10); sc.bottom = sc.top + (LONG)rnd(8);
            sd_op(t); if (m >= 0) rt_dirty_all(m);
            off_rt_transition(t, D3D12_RESOURCE_STATE_RENDER_TARGET);
            if (what == 3) { paint(to, all); r->ms_dirty = 1; continue; }                                /* a clear */
            if (what == 4) continue;                                                                     /* left out */
            if (what & 1) {                                                                              /* reads its own target */
                sd_before_copy(); off_rt_self_capture_box(t, NULL); sd_after_copy(); if (m >= 0) rt_dirty_all(m);
                reads++; bad += memcmp(r->self, to, sizeof *to) != 0;
            }
            const int known = rnd(8) != 0;
            paint(to, known ? sc : all); r->ms_dirty = 1; if (m >= 0) paint(s_d3d.off_rt[m].res, all);
            sd_drawn(t, known ? &sc : NULL);
        }
    }
    printf("snapshots %ld, wrong %ld; whole copies %ld, parts %ld\n", reads, bad, whole, part);
    const int off = getenv("RSX_SELF_DIRTY") != NULL;
    return bad || reads < 1000 || (off ? part != 0 : part < 1000);
}
'''.replace("@RULE@", RULE).replace("@COPY@", COPY)

cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
fail = bool(bad)
with tempfile.TemporaryDirectory() as t:
    c = pathlib.Path(t) / "t.c"
    exe = pathlib.Path(t) / "t.exe"
    c.write_text(C, encoding="utf-8")
    subprocess.run([cc, "-O1", "-w", "-o", str(exe), str(c)], check=True)
    env = {k: v for k, v in os.environ.items() if k != "RSX_SELF_DIRTY"}
    for e in ({}, {"RSX_SELF_DIRTY": "0"}):
        fail |= subprocess.run([str(exe)], env={**env, **e}).returncode != 0
    # Broken on purpose: a draw that forgets its scissor must be noticed.
    c.write_text(C.replace("    r->self_d = d; r->self_ok = 1;\n", "    r->self_d = s_sd.d; r->self_ok = 1;\n"), encoding="utf-8")
    subprocess.run([cc, "-O1", "-w", "-o", str(exe), str(c)], check=True)
    if subprocess.run([str(exe)], env=env, capture_output=True).returncode == 0:
        print("FAIL: a broken rule passes")
        fail = True
print("FAIL" if fail else "PASS")
sys.exit(int(fail))
