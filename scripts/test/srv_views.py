"""RSX_SRV_VIEWS: copied texture views equal freshly created ones.

Compiles the renderer's own view-writing code (no game files, no GPU) against a
stand-in device whose descriptors are plain records. Random writes, including
released textures whose address comes back as a different one, must leave
exactly the view asked for in the draw slot and the interpreter's mirror, with the
cache on and off, and must not keep unused textures alive. --runtime picks another runtime.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/video/rsx_d3d12_backend.c").read_text(encoding="utf-8")
i = src.index("typedef struct { ID3D12Resource* res; u32 fmt, map; u8 cube, valid; } SrvSlot;")
code = src[i:src.index("static void srv_write(u32 heap_slot, ID3D12Resource* res", i)]
HEAD = r'''
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d12.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint32_t u32; typedef uint64_t u64;
#define DRAW_SRV_BASE 80u
#define SLOTS 640u
#define SRV_HEAP_SIZE (DRAW_SRV_BASE + SLOTS)
static struct { ID3D12Device* device; ID3D12DescriptorHeap* srv_heap; u32 srv_inc; u64 frame_count; } s_d3d;
static int perf_on(void) { return 0; } static double perf_now(void) { return 0; }
static double s_perf_srvw; static u64 s_perf_nsrvw, s_perf_nsrvnull;
'''
TAIL = r'''
typedef struct { u64 id; u32 fmt, dim, map, levels, pad; } Desc;
typedef struct { ID3D12DescriptorHeapVtbl* v; Desc d[8192]; } Heap;
typedef struct { ID3D12ResourceVtbl* v; long refs; u64 id; u32 mips, dim; } Res;
static ID3D12DescriptorHeapVtbl hv; static ID3D12ResourceVtbl rv; static ID3D12DeviceVtbl dv;
static Heap H[3]; static long made_heaps, creates, copies, freed; static struct { ID3D12DeviceVtbl* v; } dev = { &dv };
static D3D12_CPU_DESCRIPTOR_HANDLE* STDMETHODCALLTYPE hstart(ID3D12DescriptorHeap* h, D3D12_CPU_DESCRIPTOR_HANDLE* o) { o->ptr = (SIZE_T)((Heap*)h)->d; return o; }
static ULONG STDMETHODCALLTYPE radd(ID3D12Resource* r) { return (ULONG)++((Res*)r)->refs; }
static ULONG STDMETHODCALLTYPE rrel(ID3D12Resource* r) { Res* q = (Res*)r; if (--q->refs == 0) freed++; if (q->refs < 0) { printf("released twice\n"); exit(2); } return (ULONG)q->refs; }
static D3D12_RESOURCE_DESC* STDMETHODCALLTYPE rdesc(ID3D12Resource* r, D3D12_RESOURCE_DESC* o) { Res* q = (Res*)r; memset(o, 0, sizeof *o);
    o->MipLevels = (UINT16)q->mips; o->Dimension = (D3D12_RESOURCE_DIMENSION)q->dim; o->Format = DXGI_FORMAT_R8_UNORM; return o; }
static void STDMETHODCALLTYPE dsrv(ID3D12Device* d, ID3D12Resource* r, const D3D12_SHADER_RESOURCE_VIEW_DESC* s, D3D12_CPU_DESCRIPTOR_HANDLE h) {
    Desc* o = (Desc*)h.ptr; (void)d; creates++; if (r && ((Res*)r)->refs <= 0) { printf("view of a freed texture\n"); exit(2); }
    memset(o, 0, sizeof *o); o->id = r ? ((Res*)r)->id : 0; o->fmt = s->Format; o->dim = s->ViewDimension; o->map = s->Shader4ComponentMapping; o->levels = s->Texture2D.MipLevels; }
static void STDMETHODCALLTYPE dcopy(ID3D12Device* d, UINT n, D3D12_CPU_DESCRIPTOR_HANDLE t, D3D12_CPU_DESCRIPTOR_HANDLE f, D3D12_DESCRIPTOR_HEAP_TYPE k) { (void)d; (void)k; copies++; memcpy((void*)t.ptr, (void*)f.ptr, n * sizeof(Desc)); }
static HRESULT STDMETHODCALLTYPE dheap(ID3D12Device* d, const D3D12_DESCRIPTOR_HEAP_DESC* h, REFIID i, void** o) { (void)d; (void)i; if (h->NumDescriptors > 8192) return E_FAIL; made_heaps++; *o = &H[2]; return S_OK; }
static u32 R = 12345; static u32 rnd(void) { R ^= R << 13; R ^= R >> 17; R ^= R << 5; return R; }
int main(void) {
    hv.GetCPUDescriptorHandleForHeapStart = hstart; rv.AddRef = radd; rv.Release = rrel; rv.GetDesc = rdesc;
    dv.CreateShaderResourceView = dsrv; dv.CopyDescriptorsSimple = dcopy; dv.CreateDescriptorHeap = dheap;
    for (int i = 0; i < 3; i++) H[i].v = &hv;
    s_d3d.device = (ID3D12Device*)&dev; s_d3d.srv_heap = (ID3D12DescriptorHeap*)&H[0]; s_d3d.srv_inc = sizeof(Desc);
    s_srv_mirror = (ID3D12DescriptorHeap*)&H[1]; s_srv_mirror_n = SRV_HEAP_SIZE - 40;   /* some slots past it */
    enum { N = 300 }; static Res t[N]; u64 id = 1;
    static const DXGI_FORMAT F[4] = { DXGI_FORMAT_R8G8B8A8_UNORM, DXGI_FORMAT_BC1_UNORM, DXGI_FORMAT_BC3_UNORM, DXGI_FORMAT_R8_UNORM };
    static u8 owned[N]; long reused = 0;
    for (int k = 0; k < 600000; k++) {
        if (k % 20 == 0) s_d3d.frame_count++;
        const u32 n = rnd() % N; Res* r = &t[n];
        if (!owned[n]) {
            if (r->refs) {           /* its owner let it go, a view still holds it: the address is not free yet */
                srv_write_ex(DRAW_SRV_BASE + rnd() % SLOTS, NULL, F[0], 0x1688, 0); continue; }
            if (r->id) reused++;     /* the same address, another texture */
            r->v = &rv; r->refs = 1; owned[n] = 1; r->id = id++; r->mips = 1 + rnd() % 9; r->dim = rnd() % 12 ? 3 : 4; }
        const u32 slot = DRAW_SRV_BASE + rnd() % SLOTS, x = rnd(), y = rnd();
        const int null = x % 7 == 0, cube = !null && y % 9 == 0 && r->dim == 3, vol = !null && r->dim == 4;
        const DXGI_FORMAT f = F[(x >> 8) & 3]; const u32 map = (x >> 12) & 1 ? 0x1688 : 0x1000;
        if (x % 50 == 0) srv_slot_forget(slot);
        srv_write_ex(slot, null ? NULL : (ID3D12Resource*)r, f, map, cube);
        const Desc* a = &H[0].d[slot];
        if (a->id != (null ? 0 : r->id) || a->map != map || a->levels != (null ? 1 : r->mips) || a->fmt != (u32)(vol ? DXGI_FORMAT_R8_UNORM : f) ||
            a->dim != (u32)(cube ? D3D12_SRV_DIMENSION_TEXTURECUBE : vol ? D3D12_SRV_DIMENSION_TEXTURE3D : D3D12_SRV_DIMENSION_TEXTURE2D)) { printf("slot holds the wrong view (write %d)\n", k); return 2; }
        if (slot < s_srv_mirror_n && memcmp(a, &H[1].d[slot], sizeof *a)) { printf("mirror differs (write %d)\n", k); return 2; }
        if (y % 97 == 0) { owned[n] = 0; rrel((ID3D12Resource*)r); }
    }
    for (int n = 0; n < N; n++) if (owned[n]) { owned[n] = 0; rrel((ID3D12Resource*)&t[n]); }
    for (u32 s = DRAW_SRV_BASE; s < SRV_HEAP_SIZE; s++) srv_write_ex(s, NULL, F[0], 0x1688, 0);
    for (int f = 0; f < 800; f++) { s_d3d.frame_count++; for (u32 s = 0; s < 2; s++) srv_write_ex(DRAW_SRV_BASE, NULL, F[(f + s) & 3], 0x1688, 0); }
    long held = 0; for (int i = 0; i < N; i++) if (t[i].refs > 0) held++;
    printf("creates %ld copies %ld reused %ld held %ld\n", creates, copies, reused, held); return held || reused < 100; }
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(HEAD + code + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    out = []
    for v in ("0", "1"):
        q = subprocess.run([str(td / "t.exe")], env={**os.environ, "RSX_SRV_VIEWS": v}, capture_output=True, text=True, timeout=120)
        print("RSX_SRV_VIEWS=" + v, q.stdout.strip(), q.returncode); out.append((q.returncode, q.stdout.strip()))
ok = all(c == 0 for c, _ in out)
print("srv_views:", "passed" if ok else "FAILED"); sys.exit(0 if ok else 1)
