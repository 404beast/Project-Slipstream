#!/usr/bin/env python3
"""Check scripts/spu_vecloop.py and src/gt6_spu_vec.h without game files.

1. Every vector operation against its spu_helpers.h helper (built with FMA),
   on random bits, ordinary floats and edge values.
2. A made-up lifted loop: patched and plain, the same registers and local
   store for many random states and pass counts; patching twice changes
   nothing and --restore's stripping gives the original text back."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import spu_vecloop as vl  # noqa: E402

RUNTIME = Path(os.environ.get("PS3RECOMP_DIR") or (ROOT.parent / "ps3recomp-slipstream"))
CLANG = r"C:\Program Files\LLVM\bin\clang-cl.exe"

LOOP = '''#include "spu_context.h"
#include "spu_helpers.h"

void gt6_bTEST_spu_func_00001000(spu_context* ctx) {
loc_00001000:
        ctx->gpr[10] = spu_ls_read128(ctx, ctx->gpr[3]._u32[0] + ctx->gpr[5]._u32[0]);
        /* branch hint (ignored) */;
        ctx->gpr[11] = spu_shufb(ctx->gpr[10], ctx->gpr[12], ctx->gpr[20]);
        ctx->gpr[12] = spu_shufb(ctx->gpr[10], ctx->gpr[11], ctx->gpr[13]);
        ctx->gpr[11] = spu_shufb(ctx->gpr[11], ctx->gpr[11], ctx->gpr[23]);
        ctx->gpr[14] = spu_cuflt(ctx->gpr[11], 163);
        ctx->gpr[15] = spu_fma(ctx->gpr[14], ctx->gpr[21], ctx->gpr[22]);
        ctx->gpr[16] = spu_cfltu(ctx->gpr[15], 141);
        ctx->gpr[13] = spu_absdb(ctx->gpr[16], ctx->gpr[10]);
        ctx->gpr[17] = spu_sumb(ctx->gpr[13], ctx->gpr[12]);
        ctx->gpr[4] = spu_ai(ctx->gpr[4], -1);
        ctx->gpr[17] = spu_selb(ctx->gpr[17], ctx->gpr[16], ctx->gpr[20]);
        ctx->gpr[3] = spu_ai(ctx->gpr[3], 16);
        spu_ls_write128(ctx, ctx->gpr[3]._u32[0] + -0x10, ctx->gpr[17]);
        if (ctx->gpr[4]._u32[0] != 0) goto loc_00001000;
        ctx->gpr[18] = spu_a(ctx->gpr[17], ctx->gpr[12]);
}
'''

TWO = [o for o in vl.TWO if o != "fi"]
IMM = {"ai": (-1, 0, 16), "rotqbii": (0, 2, 4, 7), "shlqbii": (0, 2, 7), "rotqbyi": (0, 2, 15),
       "cuflt": (123, 129, 145, 147, 155), "cfltu": (134, 141, 173)}


def main_c():
    chk = []
    for o in TWO:
        chk.append(f'{"F" if o in ("fm", "fa", "fs") else "T"}("{o}", spu_{o}(a, b), v_{o}(A, B));')
    for o in vl.THREE:
        chk.append(f'{"F" if o in ("fma", "fms", "fnms") else "T"}("{o}", spu_{o}(a, b, c), v_{o}(A, B, C));')
    for o, ns in IMM.items():
        guard = "if (!nan) " if o == "cfltu" else ""   # a NaN's conversion is undefined in the helper
        chk += [f'{guard}T("{o}", spu_{o}(a, {n}), v_{o}(A, {n}));' for n in ns]
    for o in vl.ONE:
        chk.append(f'T("{o}", spu_{o}(a), v_{o}(A));')
    chk.append('{ v_shuf p = v_prep(C); T("shufp", spu_shufb(a, b, c), v_shufp(A, B, p)); T("shufs", spu_shufb(a, a, c), v_shufs(A, p)); if (v_nok(p)) { T("shufz", spu_shufb(a, b, c), v_shufz(A, B, p)); T("shufsz", spu_shufb(a, a, c), v_shufsz(A, p)); } }')
    chk.append('{ u128 e = spu_frest(a); T("frest+fi", held(spu_fi(a, e)), v_fi(A, v_in(e))); T("fi", held(spu_fi(a, b)), v_fi(A, B)); }')
    return '''#include "spu_context.h"
#include "spu_helpers.h"
#include "HDR"
#include <stdio.h>
#include <stdlib.h>
int g_spu_ls_probe; volatile int g_gt6_spu_vecloop = 1; int gt6_spu_vecloop_init(void) { return 1; }
void plain(spu_context*); void hooked(spu_context*);
static uint64_t s = 88172645463325252ull;
static uint32_t rn(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (uint32_t)(s >> 16); }
static const uint32_t edge[] = { 0, 0x80000000, 0x3F800000, 0xBF800000, 0x7F7FFFFF, 0xFF7FFFFF, 0x7F800000, 0xFF800000,
    0x00800000, 0x00000001, 0xFFFFFFFF, 0x7FFFFFFF, 0x80808080, 0xC0C0C0C0, 0xE0E0E0E0, 0x00010203, 0x10111213, 0x4F800000 };
static u128 rv(int k) { u128 r; for (int i = 0; i < 4; i++) { uint32_t x = rn();
    if (k == 1) { float f = (float)((int)(rn() % 200001) - 100000) / 4096.0f; memcpy(&x, &f, 4); }
    if (k == 2) x = edge[rn() % (sizeof edge / 4)];
    if (k == 3) x &= 0x1F1F1F1F;
    r._u32[i] = x; } return r; }
static u128 held(u128 r) { for (int i = 0; i < 4; i++) if ((r._u32[i] & 0x7FFFFFFF) > 0x7F7FFFFF) r._u32[i] = (r._u32[i] & 0x80000000) | 0x7F7FFFFF; return r; }
static long bad, n; static const char* last;
/* float results: which of two NaNs an operation passes on depends on the order the compiler gives the operands */
static void F(const char* o, u128 h, __m128i v);
static void T(const char* o, u128 h, __m128i v) { u128 w = v_out(v); n++; if (memcmp(&h, &w, 16)) { bad++; if (o != last) {
    last = o; printf("%s: helper %08X %08X %08X %08X vector %08X %08X %08X %08X\\n", o, h._u32[0], h._u32[1], h._u32[2], h._u32[3], w._u32[0], w._u32[1], w._u32[2], w._u32[3]); } } }
static void F(const char* o, u128 h, __m128i v) { u128 w = v_out(v); for (int i = 0; i < 4; i++)
    if ((h._u32[i] & 0x7FFFFFFF) > 0x7F800000 && (w._u32[i] & 0x7FFFFFFF) > 0x7F800000) h._u32[i] = w._u32[i]; T(o, h, v_in(w)); }
static spu_context x, y;
int main(void) {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    for (int t = 0; t < 1000000; t++) {
        const u128 a = rv(t & 3), b = rv((t >> 2) & 3), c = rv((t >> 4) & 3); const __m128i A = v_in(a), B = v_in(b), C = v_in(c);
        int nan = 0; for (int i = 0; i < 4; i++) nan |= (a._u32[i] & 0x7FFFFFFF) > 0x7F800000;
        CHK
    }
    long lb = 0, ln = 0;
    for (int t = 0; t < 4000; t++) {
        for (int i = 0; i < 128; i++) x.gpr[i] = rv(1);
        x.gpr[20] = x.gpr[13] = rv(3); x.gpr[23] = rv(t % 8 ? 3 : 0);   /* every 8th: constant bytes, so the copy must decline */
        x.gpr[3]._u32[0] = rn(); x.gpr[5]._u32[0] = rn(); x.gpr[4]._u32[0] = 1 + t % 40;
        for (uint32_t i = 0; i < SPU_LS_SIZE; i += 4) { uint32_t r = rn(); memcpy(x.ls_store + i, &r, 4); }
        memcpy(&y, &x, sizeof x); x.ls = x.ls_store; y.ls = y.ls_store; plain(&x); hooked(&y); ln++;
        if (memcmp(x.gpr, y.gpr, sizeof x.gpr) || memcmp(x.ls_store, y.ls_store, SPU_LS_SIZE)) lb++;
    }
    printf("operations: %ld compared, %ld differ; loop: %ld states, %ld differ\\n", n, bad, ln, lb);
    return bad || lb; }
'''.replace("HDR", (ROOT / "src/gt6_spu_vec.h").as_posix()).replace("CHK", "\n        ".join(chk))


def main():
    loops = [(0x1000, 4, [])]
    once = vl.patch(LOOP, "bTEST", loops)
    assert vl.patch(once, "bTEST", loops) == once, "patching twice changes the file"
    assert "\n".join(vl.strip(once)) == LOOP, "restore does not give the original back"
    try:
        vl.patch(LOOP.replace("spu_absdb", "spu_unknown"), "bTEST", loops)
        raise SystemExit("an unknown operation was accepted")
    except ValueError:
        pass
    name = "gt6_bTEST_spu_func_00001000"
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "plain.c").write_text(LOOP.replace(name, "plain"))
        (d / "hooked.c").write_text(once.replace(vl.HEADER, (ROOT / "src/gt6_spu_vec.h").as_posix()).replace(name, "hooked"))
        (d / "main.c").write_text(main_c())
        # -mfma in the plain copies: the helper's fused form is what the vector code matches
        r = subprocess.run([CLANG, "/nologo", "/O2", "/std:c17", "/w", "-mavx2", "-mfma", "-DSPU_CODEGEN_HELPERS", "-DSPU_LS_NO_PROBES",
                            "-D_CRT_SECURE_NO_WARNINGS", f"/I{RUNTIME / 'runtime/spu'}", f"/I{RUNTIME / 'include'}",
                            "main.c", "plain.c", "hooked.c", "/Fet.exe"], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(r.stdout + r.stderr)
        return subprocess.run([str(d / "t.exe")]).returncode


if __name__ == "__main__":
    sys.exit(main())
