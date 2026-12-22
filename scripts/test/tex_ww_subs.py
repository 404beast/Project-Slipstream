"""RSX_TEX_WW_SUBS: skipping clean 256 KB sub-blocks never changes an answer.

Compiles the renderer's own texture write-watch code (no game files, no GPU)
against a stand-in GetWriteWatch. Random writes and random texture ranges must
give, with the skipping on and off, exactly the answers of a plain list of when
each page was last written. --runtime picks another runtime folder.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/video/rsx_d3d12_backend.c").read_text(encoding="utf-8")
i = src.index("#define TEX_WW_PAGES "); code = src[i:src.index("static void tex_ww_stats_maybe(void)", i)]
HEAD = r'''
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
static struct { u64 frame_count; } s_d3d;
uint8_t* vm_base = (uint8_t*)0x100000000000ull;   /* never read: only addresses are used */
static u8 dirty[1u << 20]; static u64 asked;
static UINT fake_ww(DWORD fl, PVOID b, SIZE_T n, PVOID* o, ULONG_PTR* c, DWORD* g) {
    ULONG_PTR k = 0; u32 p = (u32)(((uintptr_t)b - (uintptr_t)vm_base) >> 12); asked++;
    for (u32 i = 0; i < (u32)(n >> 12) && k < *c; i++) if (dirty[p + i]) { o[k++] = (PVOID)(vm_base + ((u64)(p + i) << 12)); if (fl) dirty[p + i] = 0; }
    *c = k; *g = 4096; return 0; }
#define GetWriteWatch fake_ww
'''
TAIL = r'''
static u32 R = 2463534242u; static u32 rnd(void) { R ^= R << 13; R ^= R >> 17; R ^= R << 5; return R; }
static u64 wrote[1u << 20];   /* the plain truth: when each page was last written */
enum { N = 400 }; static struct { u32 off, nb, gen; u64 at; } t[N];
int main(int argc, char** argv) {
    u64 now = 1; long clean = 0, stale = 0, wrong = 0, early = 0;
    for (int i = 0; i < N; i++) { u32 sz = 1u << (8 + rnd() % 15); t[i].off = 0x10000000u + (rnd() % 0x10000000u & ~127u); t[i].nb = sz + (rnd() % sz & ~3u); }
    if (argc > 1) {   /* time: nothing written, every texture checked in every batch */
        LARGE_INTEGER f, a, b; QueryPerformanceFrequency(&f); u64 n = 0, ok = 0; double sum = 0;
        for (int fr = 0; fr < 2000; fr++) { s_d3d.frame_count++; for (int i = 0; i < N; i++) tex_ww_harvest(t[i].off, t[i].nb);
            QueryPerformanceCounter(&a); for (int i = 0; i < N; i++) { u32 g = tex_ww_harvest(t[i].off, t[i].nb); ok += tex_ww_clean_since(t[i].off, t[i].nb, g); n++; }
            QueryPerformanceCounter(&b); sum += (double)(b.QuadPart - a.QuadPart) / f.QuadPart; }
        printf("%.0f ns per check (%llu clean)\n", 1e9 * sum / n, ok); return 0; }
    for (int fr = 0; fr < 6000; fr++) {
        s_d3d.frame_count += 1 + (rnd() % 40 == 0);
        for (u32 w = rnd() % 12; w; w--) {   /* writes land near textures, some at their very edges */
            const int k = rnd() % N; u32 p = (t[k].off >> 12) + rnd() % ((t[k].nb >> 12) + 2) - (rnd() % 8 == 0);
            for (u32 q = 1 + (rnd() % 10 == 0) * (rnd() % 200); q; q--, p++) { dirty[p] = 1; wrote[p] = ++now; } }
        for (u32 m = 60 + rnd() % 60; m; m--) {
            const int k = rnd() % N; const u32 g = tex_ww_harvest(t[k].off, t[k].nb);
            if (!g) { printf("harvest failed\n"); return 2; }
            if (t[k].gen) {
                int truth = 1; for (u32 p = t[k].off >> 12; p <= (t[k].off + t[k].nb - 1) >> 12; p++) if (wrote[p] > t[k].at) truth = 0;
                int got = tex_ww_clean_since(t[k].off, t[k].nb, t[k].gen), plain = 1;
                for (u32 p = t[k].off >> 12; p <= (t[k].off + t[k].nb - 1) >> 12; p++) if (s_tww_page_gen[p] > t[k].gen) plain = 0;
                if (got != plain || (got && !truth)) wrong++;      /* never clean after a write; the same as page by page */
                if (!got && truth) early++;                        /* allowed: the page was scanned after this texture's check */
                if (got) clean++; else stale++; }
            t[k].gen = g; t[k].at = now; } }
    printf("clean %ld stale %ld cautious %ld wrong %ld scans %llu\n", clean, stale, early, wrong, asked);
    return wrong || clean < 10000 || stale < 1000; }
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(HEAD + code + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    out = []
    for v in ("0", "1"):
        e = {**{k: x for k, x in os.environ.items() if not k.startswith(("RSX_", "PS3_"))}, "RSX_TEX_WW_SUBS": v}
        q = subprocess.run([str(td / "t.exe")], env=e, capture_output=True, text=True, timeout=120)
        t = subprocess.run([str(td / "t.exe"), "t"], env=e, capture_output=True, text=True, timeout=120)
        print("RSX_TEX_WW_SUBS=" + v, q.stdout.strip(), "|", t.stdout.strip()); out.append((q.returncode, q.stdout))
ok = all(c == 0 for c, _ in out) and out[0][1] == out[1][1]
print("tex_ww_subs:", "passed" if ok else "FAILED"); sys.exit(0 if ok else 1)
