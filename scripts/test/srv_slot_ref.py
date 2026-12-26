#!/usr/bin/env python3
"""RSX_SRV_SLOT_REF=0 (the default): view slots without references of their own.

Compiles the renderer's own slot and view caches (no game files) against a
stand-in device. Batches write random views into random slots; owners let go of
textures at any time, and a new texture often gets the address of a freed one.
After each write the slot's descriptor must be the view asked for, and a texture
a slot was given in this batch or the four before must not have been freed. At
the end nothing may be leaked. Run with few view entries, so that they are
replaced all the time, and both with and without the slots' references. A copy
of the code with the serial check taken out must be caught.

    python scripts/test/srv_slot_ref.py [runtime folder]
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
#define COBJMACROS
#include <windows.h>
#include <d3d12.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
typedef uint32_t u32; typedef uint8_t u8; typedef uint64_t u64;
#define DRAW_SRV_BASE 16u
#define SRV_HEAP_SIZE (16u + 512u)
static struct { ID3D12Device* device; ID3D12DescriptorHeap* srv_heap; u64 frame_count; u32 srv_inc; } s_d3d;
static int perf_on(void) { return 0; } static double perf_now(void) { return 0; }
static double s_perf_srvw; static u64 s_perf_nsrvw, s_perf_nsrvnull;
static const GUID my_iid;
#define IID_ID3D12DescriptorHeap my_iid
'''
MAIN = r'''
typedef struct { ID3D12ResourceVtbl* lpVtbl; int refs, live; u32 id; u64 last; } Res;   /* id: which texture lives at this address */
static ID3D12ResourceVtbl rv; static Res pool[600]; static u32 ids; static long early, bad, neg;
static ULONG STDMETHODCALLTYPE r_add(ID3D12Resource* t) { return ++((Res*)t)->refs; }
static ULONG STDMETHODCALLTYPE r_rel(ID3D12Resource* t) { Res* r = (Res*)t; if (!r->live) neg++;
    if (!--r->refs) { if (s_d3d.frame_count - r->last <= 4) early++; r->live = 0; } return r->refs; }
static D3D12_RESOURCE_DESC* STDMETHODCALLTYPE r_desc(ID3D12Resource* t, D3D12_RESOURCE_DESC* d) { (void)t; memset(d, 0, sizeof *d); d->Dimension = D3D12_RESOURCE_DIMENSION_TEXTURE2D; d->MipLevels = 1; return d; }
typedef struct { u32 id, fmt, map, cube; } Desc;
typedef struct { ID3D12DescriptorHeapVtbl* lpVtbl; Desc d[8192]; } Heap;
static ID3D12DescriptorHeapVtbl hv; static Heap vis, cpu;
static D3D12_CPU_DESCRIPTOR_HANDLE* STDMETHODCALLTYPE h_start(ID3D12DescriptorHeap* t, D3D12_CPU_DESCRIPTOR_HANDLE* o) { o->ptr = (SIZE_T)((Heap*)t)->d; return o; }
static ID3D12DeviceVtbl dv; static ID3D12Device dev = { &dv };
static HRESULT STDMETHODCALLTYPE d_heap(ID3D12Device* t, const D3D12_DESCRIPTOR_HEAP_DESC* d, REFIID i, void** o) { (void)t; (void)d; (void)i; *o = &cpu; return 0; }
static void STDMETHODCALLTYPE d_srv(ID3D12Device* t, ID3D12Resource* r, const D3D12_SHADER_RESOURCE_VIEW_DESC* v, D3D12_CPU_DESCRIPTOR_HANDLE h)
{ (void)t; Desc* d = (Desc*)h.ptr; d->id = r ? ((Res*)r)->id : 0; d->fmt = v->Format; d->map = v->Shader4ComponentMapping; d->cube = v->ViewDimension == D3D12_SRV_DIMENSION_TEXTURECUBE; }
static void STDMETHODCALLTYPE d_copy(ID3D12Device* t, UINT n, D3D12_CPU_DESCRIPTOR_HANDLE to, D3D12_CPU_DESCRIPTOR_HANDLE from, D3D12_DESCRIPTOR_HEAP_TYPE y) { (void)t; (void)n; (void)y; *(Desc*)to.ptr = *(Desc*)from.ptr; }
static u32 seed = 9; static u32 rnd(void) { seed = seed * 1664525u + 1013904223u; return seed >> 7; }
int main(void)
{
    rv.AddRef = r_add; rv.Release = r_rel; rv.GetDesc = (void*)r_desc; hv.GetCPUDescriptorHandleForHeapStart = (void*)h_start;
    dv.CreateDescriptorHeap = d_heap; dv.CreateShaderResourceView = d_srv; dv.CopyDescriptorsSimple = d_copy;
    vis.lpVtbl = cpu.lpVtbl = &hv; s_d3d.device = &dev; s_d3d.srv_heap = (ID3D12DescriptorHeap*)&vis; s_d3d.srv_inc = sizeof(Desc); s_d3d.frame_count = 100;
    static int own[600]; long writes = 0, reused = 0;
    for (int batch = 0; batch < 30000; batch++, s_d3d.frame_count++) {
        for (int k = 0; k < 60; k++) {   /* owners come and go; an owner waits for the GPU no longer than the slots do */
            const u32 i = rnd() % 600; Res* r = &pool[i];
            if (own[i]) { if (s_d3d.frame_count - r->last > 1 || rnd() % 4 == 0) { own[i] = 0; r_rel((ID3D12Resource*)r); } }
            else if (!r->live) { reused += r->id != 0; r->lpVtbl = &rv; r->live = 1; r->refs = 1; r->id = ++ids; r->last = 0; own[i] = 1; }
        }
        const u32 base = DRAW_SRV_BASE + (batch & 1) * 256u, n = 40u + rnd() % 200u;
        for (u32 q = 0; q < n; q++) {
            const u32 i = rnd() % (rnd() % 3 ? 40u : 600u); Res* r = own[i] ? &pool[i] : NULL;
            const u32 fmt = 70u + rnd() % 2u, map = 1u + rnd() % 2u; const int cube = rnd() % 8 == 0;
            srv_write_ex(base + q, (ID3D12Resource*)r, (DXGI_FORMAT)fmt, map, cube); writes++;
            if (r) r->last = s_d3d.frame_count;
            const Desc* d = &vis.d[base + q];
            bad += d->id != (r ? r->id : 0u) || d->fmt != fmt || d->map != map || d->cube != (u32)cube;
        }
    }
    const u64 skipped = s_srvc_skip;
    for (int i = 0; i < 600; i++) if (own[i]) { own[i] = 0; r_rel((ID3D12Resource*)&pool[i]); }
    for (u32 i = DRAW_SRV_BASE; i < SRV_HEAP_SIZE; i++) srv_slot_forget(i);
    s_d3d.frame_count += 100000; for (u32 i = 0; i < VIEWC_SETS * VIEWC_WAYS; i++) viewc_drop(&s_viewc[i]);
#ifdef HAVE_LATE
    viewc_late(s_d3d.frame_count);
#endif
    long left = 0; for (int i = 0; i < 600; i++) left += pool[i].live;
    printf("%ld writes (%llu already there), %ld addresses used again: %ld wrong, %ld freed too early, %ld freed twice, %ld leaked\n",
           writes, (unsigned long long)skipped, reused, bad, early, neg, left);
    return bad || early || neg || left || reused < 1000 || !skipped;
}
'''


def main():
    slots = between("/* ref = 0: the slot leans", "/* CPU-only copy of the per-draw")
    code = between("static ID3D12DescriptorHeap* s_srv_mirror;", "static void srv_write(u32 heap_slot, ID3D12Resource* res,")
    assert "(u32)(h >> 54) * VIEWC_WAYS" in code
    code = code.replace("(u32)(h >> 54) * VIEWC_WAYS", "(u32)(h >> 54) % SETS_USED * VIEWC_WAYS")
    check = "if (!s_viewc || s_viewc[c->ve].ser != c->ser) return 0;"
    assert code.count(check) == 1
    cc = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
    fail = 0
    with tempfile.TemporaryDirectory() as t:
        for name, body, ref, sets, want in (("no references", code, "0", 512, 0), ("no references, 32 entries", code, "0", 8, 0),
                                            ("references", code, "1", 512, 0), ("broken: no serial check", code.replace(check, ""), "0", 8, 1)):
            c = pathlib.Path(t) / "t.c"
            exe = pathlib.Path(t) / ("t%d%s%d.exe" % (want, ref, sets))
            c.write_text(HEAD + "#define HAVE_LATE\n#define SETS_USED %du\n" % sets + slots + body + MAIN, encoding="latin-1")
            subprocess.run([cc, "-O1", "-w", "-o", str(exe), str(c)], check=True)
            r = subprocess.run([str(exe)], capture_output=True, text=True, env={"RSX_SRV_SLOT_REF": ref, "SystemRoot": r"C:\Windows"})
            ok = (r.returncode != 0) == bool(want)
            fail |= not ok
            print("[%s] %s: %s" % ("ok" if ok else "FAIL", name, r.stdout.strip() or "exit %d" % r.returncode))
    print("FAIL" if fail else "PASS")
    return int(fail)


if __name__ == "__main__":
    sys.exit(main())
