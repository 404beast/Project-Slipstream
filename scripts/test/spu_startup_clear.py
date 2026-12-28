#!/usr/bin/env python3
"""gt6_spu_startup_clear (src/gt6_spu_native.c) against the fill loop it is
hooked into (FILL_LOOP in scripts/spu_native_patch.py): the same registers
and local store for random and edge starts, lengths and values, and with
GT6_SPU_NATIVE=0. No game files needed."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import spu_native_patch as np  # noqa: E402

RUNTIME = Path(os.environ.get("PS3RECOMP_DIR") or (ROOT.parent / "ps3recomp-slipstream"))
CLANG = r"C:\Program Files\LLVM\bin\clang-cl.exe"
MAIN = r'''
#include "spu_context.h"
#include "spu_helpers.h"
#include <stdio.h>
#include <stdlib.h>
#include <windows.h>
int g_spu_ls_probe; int g_spu_ls_watch_n;
void gt6_spu_startup_clear(spu_context*);
void spurs_share_hold(void) {}   /* the runtime's, not under test here */
void spurs_share_took(void) {}
volatile int g_spu_exp;
int gt6_spu_edge_row(spu_context* c, int fused) { (void)c; (void)fused; return 0; }   /* src/gt6_spu_edge.c: spu_edge_row.py */
static __declspec(noinline) void lifted(spu_context* ctx) {
LOOP
}
static uint64_t s = 88172645463325252ull;
static uint32_t rn(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (uint32_t)(s >> 16); }
static spu_context a, b;
int main(void) {
    static const uint32_t len[] = { 0, 1, 15, 16, 17, 31, 32, 33, 48, 4096, 65536, 262128, 262144, 262145, 300000, 0xFFFFFFF0u };
    long bad = 0, n = 0, moved = 0;
    for (int t = 0; t < 6000; t++) {
        for (int i = 0; i < 128; i++) for (int k = 0; k < 4; k++) a.gpr[i]._u32[k] = rn();
        const uint32_t cur = t % 3 ? rn() & 0x3FFFF : rn(), l = t % 2 ? len[(t / 2) % 16] : rn() % 70000;
        a.gpr[3]._u32[0] = cur; a.gpr[4]._u32[0] = cur + l;
        if (a.gpr[4]._u32[0] > 0xFFFFFFE0u) continue;      /* the loop itself would run 2^28 passes or never end */
        if (t % 4) memset(&a.gpr[5], 0, 16);
        if (t % 5) a.gpr[126]._u32[0] = 0;
        for (uint32_t i = 0; i < SPU_LS_SIZE; i += 4) { uint32_t r = rn(); memcpy(a.ls_store + i, &r, 4); }
        memcpy(&b, &a, sizeof a); a.ls = a.ls_store; b.ls = b.ls_store;
        lifted(&a);
        gt6_spu_startup_clear(&b); moved += memcmp(b.gpr, a.gpr, 64) == 0 ? 0 : b.gpr[3]._u32[0] != cur; lifted(&b); n++;
        if (memcmp(a.gpr, b.gpr, sizeof a.gpr) || memcmp(a.ls_store, b.ls_store, SPU_LS_SIZE)) bad++;
    }
    double ns[2];
    for (int v = 0; v < 2; v++) {
        LARGE_INTEGER q0, q1, f; QueryPerformanceFrequency(&f); double best = 1e9;
        for (int r = 0; r < 200; r++) {
            b.gpr[3]._u32[0] = 0x10000; b.gpr[4]._u32[0] = 0x20000; b.gpr[126]._u32[0] = 0; memset(&b.gpr[5], 0, 16);
            QueryPerformanceCounter(&q0); if (v) gt6_spu_startup_clear(&b); lifted(&b); QueryPerformanceCounter(&q1);
            double d = (double)(q1.QuadPart - q0.QuadPart) / f.QuadPart * 1e9; if (d < best) best = d;
        }
        ns[v] = best;
    }
    const char* e = getenv("GT6_SPU_NATIVE"); const int off = e && *e == '0';
    printf("%s: %ld states, %ld differ, %ld advanced natively; 64 KB: lifted %.0f ns, hooked %.0f ns\n", off ? "off" : "on", n, bad, moved, ns[0], ns[1]);
    return bad != 0 || (off ? moved != 0 : moved == 0);
}
'''


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "main.c").write_text(MAIN.replace("LOOP", np.FILL_LOOP.format(0x4124)))
        r = subprocess.run([CLANG, "/nologo", "/O2", "/std:c17", "/w", "-msse4.1", "-DSPU_CODEGEN_HELPERS", "-DSPU_LS_NO_PROBES",
                            "-D_CRT_SECURE_NO_WARNINGS", f"/I{RUNTIME / 'runtime/spu'}", f"/I{RUNTIME / 'include'}",
                            "main.c", str(ROOT / "src/gt6_spu_native.c"), "/Fet.exe"], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(r.stdout + r.stderr)
        rc = 0
        for mode in ("1", "0"):
            rc |= subprocess.run([str(d / "t.exe")], env=dict(os.environ, GT6_SPU_NATIVE=mode)).returncode
        return rc


if __name__ == "__main__":
    sys.exit(main())
