#!/usr/bin/env python3
"""GT6_SPU_EDGE (src/gt6_spu_native.c, hooked in by scripts/spu_native_patch.py): by default both
functions hand the row to the console's own filter and change nothing. With 0 the row is copied, the
first byte of every pixel 0xFF as the filter leaves it, and nothing else in the local store or the
registers changes. No game files needed."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = Path(os.environ.get("PS3RECOMP_DIR") or (ROOT.parent / "ps3recomp-slipstream"))
CLANG = r"C:\Program Files\LLVM\bin\clang-cl.exe"
MAIN = r'''
#include "spu_context.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
int g_spu_ls_probe; int g_spu_ls_watch_n;
int gt6_spu_edge_mark(spu_context*, int);
int gt6_spu_edge_blend(spu_context*, int);
void spurs_share_hold(void) {}   /* the runtime's, not under test here */
void spurs_share_took(void) {}
volatile int g_spu_exp;
int gt6_spu_edge_row(spu_context* c, int fused) { (void)c; (void)fused; return 0; }   /* src/gt6_spu_edge.c: spu_edge_row.py */
static uint64_t s = 88172645463325252ull;
static uint32_t rn(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (uint32_t)(s >> 16); }
static spu_context a, b;
int main(void) {
    const char* e = getenv("GT6_SPU_EDGE"); const int off = e && *e == '0';
    long bad = 0, copied = 0, n = 0;
    for (int t = 0; t < 3000; t++) {
        for (int i = 0; i < 128; i++) for (int k = 0; k < 4; k++) a.gpr[i]._u32[k] = rn();
        const uint32_t in = t % 4 ? rn() & 0x3FFF0 : rn();                      /* any address wraps */
        uint32_t lines = t % 7 == 0 ? 0 : t % 7 == 1 ? 288 : rn() % 480;
        const uint32_t out = in + 16u * (480u + rn() % 4096u);                  /* apart from the input */
        if (t % 50 == 49) lines = 16385 + rn() % 1000;                          /* more than the local store */
        a.gpr[7]._u32[0] = in; a.gpr[3]._u32[0] = out; a.gpr[4]._u32[0] = lines;
        for (uint32_t i = 0; i < SPU_LS_SIZE; i += 4) { uint32_t r = rn(); memcpy(a.ls_store + i, &r, 4); }
        memcpy(&b, &a, sizeof a); a.ls = a.ls_store; b.ls = b.ls_store;
        const int want = off && lines <= 16384;
        if (gt6_spu_edge_mark(&b, t & 1) != off) bad++;
        if (gt6_spu_edge_blend(&b, t & 1) != want) bad++;
        if (want) for (uint32_t i = 0; i < 16 * lines; i++)
            a.ls_store[((out & ~15u) + i) & (SPU_LS_SIZE - 1)] = i % 4 ? a.ls_store[((in & ~15u) + i) & (SPU_LS_SIZE - 1)] : 0xFF;
        copied += want && lines; n++;
        if (memcmp(a.gpr, b.gpr, sizeof a.gpr) || memcmp(a.ls_store, b.ls_store, SPU_LS_SIZE)) bad++;
    }
    printf("GT6_SPU_EDGE=%s: %ld rows, %ld copied, %ld wrong\n", e ? e : "(default)", n, copied, bad);
    return bad != 0 || (off ? copied == 0 : copied != 0);
}
'''


def main():
    hooks = json.loads((ROOT / "config/targets.json").read_text())["BCUS98296"]["spu_native_hooks"]
    for want in (["b012F2D00", "0x6A28", "gt6_spu_edge_mark", "RET"], ["b012F2D00", "0x6390", "gt6_spu_edge_blend", "RET"]):
        assert want in hooks, f"config/targets.json lacks the hook {want}"
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "main.c").write_text(MAIN)
        r = subprocess.run([CLANG, "/nologo", "/O2", "/std:c17", "/w", "-msse4.1", "-DSPU_CODEGEN_HELPERS", "-DSPU_LS_NO_PROBES",
                            "-D_CRT_SECURE_NO_WARNINGS", f"/I{RUNTIME / 'runtime/spu'}", f"/I{RUNTIME / 'include'}",
                            "main.c", str(ROOT / "src/gt6_spu_native.c"), "/Fet.exe"], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(r.stdout + r.stderr)
        rc = 0
        for mode in (None, "1", "0"):
            env = {k: v for k, v in os.environ.items() if k != "GT6_SPU_EDGE"}
            if mode is not None:
                env["GT6_SPU_EDGE"] = mode
            rc |= subprocess.run([str(d / "t.exe")], env=env).returncode
        return rc


if __name__ == "__main__":
    sys.exit(main())
