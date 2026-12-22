"""RSX_TEX_WW_PAGES: hashing only the written pages finds every change.

Compiles the renderer's own held-texture check (no game files, no GPU) against a
stand-in GetWriteWatch and real memory. After random writes, some of which store
the bytes already there, each answer is compared with the bytes that were there
at the texture's last upload: changed must be reported, unchanged must not.
--runtime picks another runtime folder.
"""
import argparse, os, re, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/video/rsx_d3d12_backend.c").read_text(encoding="utf-8")
i = src.index("static u32 tex_csum("); j = src.index("static int tex_slot_unchanged(VPTexSlot* c, u32 off, u32 w, u32 h, u32 fmt, u32 nb)\n{", i)
code = src[i:src.index("\n}\n", j) + 3]
HEAD = r'''
#include <windows.h>
#include <intrin.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define VP_TEX_SLOTS 2048
typedef struct { u32 off, csum, dsum, ww_gen, ww_skips; int cube; u64 dsum_frame; } VPTexSlot;
static struct { u64 frame_count; VPTexSlot vp_tex[VP_TEX_SLOTS]; } s_d3d;
uint8_t* vm_base; static u8 dirty[1u << 20];
static UINT fake_ww(DWORD fl, PVOID b, SIZE_T n, PVOID* o, ULONG_PTR* c, DWORD* g) {
    ULONG_PTR k = 0; u32 p = (u32)(((uintptr_t)b - (uintptr_t)vm_base) >> 12);
    for (u32 i = 0; i < (u32)(n >> 12) && k < *c; i++) if (dirty[p + i]) { o[k++] = (PVOID)(vm_base + ((u64)(p + i) << 12)); if (fl) dirty[p + i] = 0; }
    *c = k; *g = 4096; return 0; }
#define GetWriteWatch fake_ww
'''
TAIL = r'''
static const u8* tex_src(u32 off, u32 nb) { (void)nb; return vm_base + off; }
static u32 R = 2463534242u; static u32 rnd(void) { R ^= R << 13; R ^= R >> 17; R ^= R << 5; return R; }
enum { N = 120, MB = 48 }; static struct { u32 nb; u8* was; } t[N];
static void upload(int k) { VPTexSlot* c = &s_d3d.vp_tex[k]; const u32 g = tex_ww_harvest(c->off, t[k].nb);
    memcpy(t[k].was, vm_base + c->off, t[k].nb); c->csum = tex_csum_timed(vm_base + c->off, t[k].nb);
    c->dsum = tex_pages_store(k, c->off, vm_base + c->off, t[k].nb, g); c->dsum_frame = s_d3d.frame_count; c->ww_gen = g; c->ww_skips = 0; }
int main(void) {
    u8* mem = (u8*)malloc((size_t)MB << 20); for (u32 i = 0; i < (u32)MB << 20; i += 4) *(u32*)(mem + i) = rnd();
    mem = (u8*)(((uintptr_t)mem + 4095) & ~(uintptr_t)4095); const u32 lo = 0x20000000u, span = ((u32)MB << 20) - 8192u; vm_base = mem - lo;
    for (int k = 0; k < N; k++) { u32 z = 1u << (4 + rnd() % 17); z += rnd() % z & ~3u; t[k].nb = z; t[k].was = (u8*)malloc(z);
        s_d3d.vp_tex[k].off = lo + (rnd() % (span - z) & ~127u); }
    s_d3d.frame_count = 1; for (int k = 0; k < N; k++) upload(k);
    long same = 0, changed = 0, missed = 0, needless = 0, touched = 0;
    for (int fr = 0; fr < 12000; fr++) {
        s_d3d.frame_count++;
        for (u32 w = rnd() % 5; w; w--) {
            const int k = rnd() % N; u32 at = s_d3d.vp_tex[k].off + rnd() % t[k].nb, n = 1 + rnd() % (rnd() % 8 ? 64 : 20000);
            if (at + n > lo + span) n = lo + span - at;
            const int keep = rnd() % 2;   /* written, but with the same bytes */
            for (u32 q = at >> 12; q <= (at + n - 1) >> 12; q++) dirty[q] = 1;
            if (!keep) vm_base[at + rnd() % n] ^= (u8)(1 + rnd() % 255); }
        for (int m = 0; m < 40; m++) { const int k = rnd() % N; VPTexSlot* c = &s_d3d.vp_tex[k]; const u32 g0 = c->ww_gen;
            const int truth = !memcmp(t[k].was, vm_base + c->off, t[k].nb), got = tex_slot_unchanged(c, c->off, 1, 1, 0x86, t[k].nb);
            if (got && c->ww_gen != g0) touched++;
            if (got && !truth) missed++; if (!got && truth) needless++; if (got) same++; else { changed++; upload(k); } } }
    printf("same %ld (of them written over: %ld) changed %ld missed %ld needless %ld", same, touched, changed, missed, needless);
    fprintf(stderr, "hashed MB: written %.1f safety %.1f rolling %.1f", s_tww_hash_dirty / 1048576.0, s_tww_hash_safety / 1048576.0, s_tww_hash_roll / 1048576.0);
    return missed || needless || changed < 1000 || touched < 1000; }
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(HEAD + "static const u8* tex_src(u32 off, u32 nbytes);\n" + code + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    out = []
    for v in ("0", "1"):
        e = {**{k: x for k, x in os.environ.items() if not k.startswith(("RSX_", "PS3_"))}, "RSX_TEX_WW_PAGES": v}
        q = subprocess.run([str(td / "t.exe")], env=e, capture_output=True, text=True, timeout=200)
        print("RSX_TEX_WW_PAGES=" + v, q.stdout.strip(), "|", q.stderr.strip()[-200:]); out.append((q.returncode, q.stdout))
ok = all(c == 0 for c, _ in out) and out[0][1] == out[1][1]
print("tex_ww_pages:", "passed" if ok else "FAILED"); sys.exit(0 if ok else 1)
