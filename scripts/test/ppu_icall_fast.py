"""PPU_ICALL_FAST: the short indirect-call path behaves like the long one.

Compiles the runtime's own lookup and indirect-call code (no game files) into a
small program and runs the same random call trees with the path on and off:
nested calls, tail calls, null, unknown and swapped targets, and recursion past
the depth cap. Every call's target, arguments, depth and record must agree.
--time also measures both. --runtime picks another runtime folder.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
ap.add_argument("--time", action="store_true")
a = ap.parse_args()
src = (a.runtime / "runtime/ppu/ppu_loader.cpp").read_text(encoding="utf-8")
def cut(b, e, start=0):
    i = src.index(b, start); return src[i:src.index(e, i)]
lookup = cut("#define PPU_HASH_BITS", "/* Host-RA -> guest-function") + \
         cut("static ppu_fn ppu_lookup_table(uint32_t a);\n", 'extern "C" uint32_t ppu_function_count')
calls = cut("static void ps3_indirect_call_impl(ppu_context* ctx);\n", "    /* Garbage virtual-call guard")
HEAD = r'''
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
struct ppu_context { uint64_t gpr[32], lr, ctr, thread_id; };
typedef void (*ppu_fn)(ppu_context*);
static uint8_t* vm_base = nullptr;
static uint32_t vm_read32(uint32_t) { return 0; }
static thread_local ppu_context* g_active_ctx;
static thread_local void (*g_trampoline_fn)(void*) = nullptr;
static thread_local uint32_t g_vcall_stk[128];
static thread_local int g_vcall_sp = 0;
#define BCTRL_RING_N 512
static uint32_t g_bctrl_ring[16][BCTRL_RING_N]; static unsigned g_bctrl_pos[16];
static uint32_t g_bc_last[64]; static uint64_t g_bc_cnt[64];
static struct { uint32_t addr; void* func; } function_table[1]; static uint64_t function_table_count = 0;
static void ppu_guest_caller(char* o, size_t n) { if (n) *o = 0; }
static void ppu_dump_guest_stack(ppu_context*, const char*) {}
static int ppu_thread_stack_owner(uint32_t, char* o, size_t n) { if (n) *o = 0; return 0; }
static uint32_t ppu_prof_resolve_host(void*) { return 0; }
static unsigned long long g_unknown = 0;
'''
TAIL = r'''
    g_unknown++; ctx->gpr[3] = 0;
}
static unsigned long long H = 1469598103934665603ull, N = 0; static uint32_t R = 1; static int budget, quiet;
static void mix(unsigned long long v) { H = (H ^ v) * 1099511628211ull; }
static uint32_t rnd() { R ^= R << 13; R ^= R >> 17; R ^= R << 5; return R; }
enum { K = 600 };
static uint32_t at(int i) { return 0x10000u + (uint32_t)i * 0x1234u * 4u; }
static void aim(ppu_context* c) {
    uint32_t r = rnd() % 100; c->gpr[2] = 0x20000000u;
    if (r < 4) c->ctr = 0; else if (r < 8) c->ctr = 0x20000000u + (rnd() & 0xFFFC);
    else if (r < 12) { c->ctr = 0x21000000u; c->gpr[2] = at(rnd() % K); } else c->ctr = at(rnd() % K); }
template <int I> static void body(ppu_context* c) {
    if (quiet) { c->gpr[3] += I; return; }
    N++; mix(I); mix(c->gpr[3]); mix(c->gpr[2]); mix(c->ctr); mix(ppu_indirect_depth_get()); mix(g_vcall_sp);
    mix(g_active_ctx == c); if (g_vcall_sp > 0 && g_vcall_sp <= 128) mix(g_vcall_stk[g_vcall_sp - 1]);
    c->gpr[3] = c->gpr[3] * 31 + I;
    for (uint32_t n = rnd() % 4; n && budget > 0; n--) { budget--; aim(c); ps3_indirect_call(c); mix(c->gpr[3]); }
    if (rnd() % 3 == 0 && budget > 0) { budget--; aim(c); ps3_indirect_tail(c); } }
static int deepest;
static void deep(ppu_context* c) { int d = ppu_indirect_depth_get(); if (d > deepest) deepest = d; c->ctr = 0x900000; ps3_indirect_call(c); }
template <int I> struct Reg { static void go() { ppu_register_function(at(I), body<I % 40>); Reg<I - 1>::go(); } };
template <> struct Reg<-1> { static void go() {} };
int main(int argc, char** argv) {
    Reg<K - 1>::go(); ppu_register_function(0x900000, deep);
    static ppu_context c; c.thread_id = 1;
    if (argc > 1) { quiet = 1; LARGE_INTEGER f, t0, t1; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t0);
        const int n = 50000000; for (int i = 0; i < n; i++) { c.ctr = at((i * 7) % K); ps3_indirect_call(&c); }
        QueryPerformanceCounter(&t1); printf("%.2f ns per call\n", 1e9 * (t1.QuadPart - t0.QuadPart) / f.QuadPart / n); return 0; }
    for (int s = 1; s <= 20000; s++) { R = (uint32_t)s * 2654435761u | 1; budget = 200; aim(&c); ps3_indirect_call(&c);
        mix(g_vcall_sp); mix(ppu_indirect_depth_get()); mix(g_trampoline_fn != 0); }
    c.ctr = 0x900000; ps3_indirect_call(&c);
    unsigned long long ring = 0; for (unsigned v : g_bctrl_pos) ring += v;
    printf("calls %llu unknown %llu deepest %d left %d/%d hash %016llx|%llu\n", N, g_unknown, deepest, ppu_indirect_depth_get(), g_vcall_sp, H, ring);
    return 0; }
'''
def run(exe, *args, **env):
    e = {k: v for k, v in os.environ.items() if not k.startswith(("PPU_", "PS3_", "BCTRL"))}; e.update(env)
    return subprocess.run([str(exe), *args], env=e, capture_output=True, text=True, check=True, timeout=300).stdout.strip()
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.cpp").write_text(HEAD + lookup + calls + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "/std:c++17", "-w", "/D_CRT_SECURE_NO_WARNINGS",
                        str(td / "t.cpp"), f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}", "/link", "/STACK:134217728"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    exe = td / "t.exe"
    off, on, diag = run(exe, PPU_ICALL_FAST="0"), run(exe), run(exe, BCTRL_RING="1")
    print("off ", off); print("on  ", on)
    ok = off == on and off.split("|")[0] == diag.split("|")[0] and int(diag.split("|")[1]) > 0 and "left 0/0" in on
    if a.time: print("time off", run(exe, "t", PPU_ICALL_FAST="0"), "| on", run(exe, "t"))
    print("ppu_icall_fast:", "passed" if ok else "FAILED"); sys.exit(0 if ok else 1)
