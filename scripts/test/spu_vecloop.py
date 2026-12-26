#!/usr/bin/env python3
"""Check scripts/spu_vecloop.py and src/gt6_spu_vec.h without game files.

1. Every vector operation against its spu_helpers.h helper (built with FMA),
   on random bits, ordinary floats and edge values; the forms for two passes
   at once against the one-pass forms.
2. A made-up lifted loop with a running sum, delayed copies and a table
   look-up: plain, one pass and two passes at once give the same registers and
   local store for many random states and pass counts, also where the output
   runs into the input or the table; patching twice changes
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
        ctx->gpr[32] = spu_cfltu(ctx->gpr[14], 141);
        ctx->gpr[33] = spu_cuflt(ctx->gpr[32], 123);
        ctx->gpr[16] = spu_a(ctx->gpr[16], ctx->gpr[33]);
        ctx->gpr[13] = spu_absdb(ctx->gpr[16], ctx->gpr[10]);
        ctx->gpr[26] = spu_shufb(ctx->gpr[10], ctx->gpr[10], ctx->gpr[25]);
        ctx->gpr[26] = spu_ls_read128(ctx, ctx->gpr[27]._u32[0] + ctx->gpr[26]._u32[0]);
        ctx->gpr[19] = spu_ah(ctx->gpr[19], ctx->gpr[26]);
        ctx->gpr[17] = spu_sumb(ctx->gpr[13], ctx->gpr[12]);
        ctx->gpr[4] = spu_ai(ctx->gpr[4], -1);
        ctx->gpr[17] = spu_selb(ctx->gpr[17], ctx->gpr[16], ctx->gpr[20]);
        ctx->gpr[17] = spu_ah(ctx->gpr[17], ctx->gpr[19]);
        ctx->gpr[34] = spu_gb(ctx->gpr[10]);
        ctx->gpr[34] = spu_rotqbii(ctx->gpr[34], 4);
        ctx->gpr[35] = spu_ls_read128(ctx, ctx->gpr[36]._u32[0] + ctx->gpr[34]._u32[0]);
        ctx->gpr[37] = spu_shufb(ctx->gpr[10], ctx->gpr[12], ctx->gpr[35]);
        ctx->gpr[38] = spu_frest(ctx->gpr[15]);
        ctx->gpr[39] = spu_fi(ctx->gpr[15], ctx->gpr[38]);
        ctx->gpr[17] = spu_a(ctx->gpr[17], ctx->gpr[37]);
        ctx->gpr[39] = spu_cfltu(ctx->gpr[39], 160);
        ctx->gpr[17] = spu_ah(ctx->gpr[17], ctx->gpr[39]);
        ctx->gpr[30] = spu_rotqbii(ctx->gpr[29], 0);
        ctx->gpr[29] = spu_ai(ctx->gpr[28], 0);
        ctx->gpr[28] = spu_rotqbii(ctx->gpr[3], 0);
        ctx->gpr[3] = spu_ai(ctx->gpr[3], 16);
        spu_ls_write128(ctx, ctx->gpr[30]._u32[0] + ctx->gpr[31]._u32[0], ctx->gpr[17]);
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
    # two passes at once: the low half from (a, b, c), the high half from (b, c, a)
    two = lambda o, n, x="": f'W("{o}", v2_{o}({", ".join(["A2", "B2", "C2"][:n])}{x}), v_{o}({", ".join("ABC"[:n])}{x}), v_{o}({", ".join("BCA"[:n])}{x}));'
    chk += [two(o, 2) for o in vl.TWO] + [two(o, 3) for o in vl.THREE] + [two(o, 1) for o in vl.ONE]
    chk += [two(o, 1, f", {n}") for o, ns in IMM.items() for n in ns]
    chk.append('{ v_shuf p = v_prep(C); v2_shuf q = v2_prep(p);' + "".join(
        f' W("{o}", v2_{o}(A2, B2, q), v_{o}(A, B, p), v_{o}(B, C, p));' for o in ("shufp", "shufz")) + "".join(
        f' W("{o}", v2_{o}(A2, q), v_{o}(A, p), v_{o}(B, p));' for o in ("shufs", "shufsz")) + ' }')
    # a number and back as one operation, for every pair of scales the loops can name
    chk += [f'W("clamp", v2_clamp(A2, {n}, {m}), v_cuflt(v_cfltu(A, {n}), {m}), v_cuflt(v_cfltu(B, {n}), {m}));'
            for n in IMM["cfltu"] for m in IMM["cuflt"]]
    chk.append('{ u128 e = spu_frest(a); T("frest+fi", held(spu_fi(a, e)), v_fi(A, v_in(e))); T("fi", held(spu_fi(a, b)), v_fi(A, B)); }')
    chk.append('T("rfi", v_out(v_fi(A, v_frest(A))), v_rfi(A)); W("rfi", v2_rfi(A2), v_rfi(A), v_rfi(B));')
    chk.append('{ const __m128i c3 = _mm_and_si128(C, _mm_set1_epi8(0x7F)), x3 = _mm_xor_si128(c3, _mm_set1_epi8(3)); W("shuft", v2_shuft(A2, B2, v2_all(x3)), v_shufb(A, B, c3), v_shufb(B, C, c3)); }')
    return '''#include "spu_context.h"
#include "spu_helpers.h"
#include "HDR"
#include <stdio.h>
#include <stdlib.h>
long went, undone; int g_spu_ls_probe; volatile int g_gt6_spu_vecloop = 1; int gt6_spu_vecloop_init(void) { return 1; }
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
static void W(const char* o, __m256i w, __m128i lo, __m128i hi) { F(o, v_out(lo), v2_0(w)); F(o, v_out(hi), v2_1(w)); }
static spu_context x, y, z;
int main(void) {
    _mm_setcsr(_mm_getcsr() | 0x8040);
    for (int t = 0; t < 1000000; t++) {
        const u128 a = rv(t & 3), b = rv((t >> 2) & 3), c = rv((t >> 4) & 3); const __m128i A = v_in(a), B = v_in(b), C = v_in(c); const __m256i A2 = v2_two(A, B), B2 = v2_two(B, C), C2 = v2_two(C, A);
        int nan = 0; for (int i = 0; i < 4; i++) nan |= (a._u32[i] & 0x7FFFFFFF) > 0x7F800000;
        CHK
    }
    long lb = 0, ln = 0;
    for (int t = 0; t < 4000; t++) {
        for (int i = 0; i < 128; i++) x.gpr[i] = rv(1);
        x.gpr[20] = x.gpr[13] = rv(3); x.gpr[23] = rv(t % 8 ? 3 : 0);   /* every 8th: constant bytes, so the copy must decline */
        x.gpr[3]._u32[0] = rn(); x.gpr[5]._u32[0] = rn(); x.gpr[4]._u32[0] = 1 + t % 90;
        x.gpr[31]._u32[0] = rn(); x.gpr[27]._u32[0] = rn(); for (int i = 0; i < 4; i++) x.gpr[25]._u32[i] = t & 1 ? 0x80800003 : 0x80808003;
        if (t % 5 == 1) x.gpr[31]._u32[0] = x.gpr[5]._u32[0] + 16 * (rn() % 24) - 128;      /* output on input */
        if (t % 5 == 2) x.gpr[27]._u32[0] = x.gpr[3]._u32[0] + x.gpr[31]._u32[0] + 16 * (rn() % 120) - 960;    /* on the table */
        for (uint32_t i = 0; i < SPU_LS_SIZE; i += 4) { uint32_t r = rn(); memcpy(x.ls_store + i, &r, 4); }
        x.gpr[36]._u32[0] = rn(); if (t % 16) for (int i = 0; i < 256; i++) x.ls_store[(((x.gpr[36]._u32[0] & SPU_LS_MASK & ~15u) + i) & SPU_LS_MASK)] &= 0x7F;   /* the shuffles' table */
        x.ls = x.ls_store; memcpy(&z, &x, sizeof x); plain(&x); ln++;
        for (g_gt6_spu_vecloop = 1; g_gt6_spu_vecloop <= 2; g_gt6_spu_vecloop++) {
            memcpy(&y, &z, sizeof y); y.ls = y.ls_store; hooked(&y);
            if (memcmp(x.gpr, y.gpr, sizeof x.gpr) || memcmp(x.ls_store, y.ls_store, SPU_LS_SIZE)) lb++; }
    }
    printf("operations: %ld compared, %ld differ; loop: %ld states, %ld differ; two at once: %ld done, %ld put back\\n", n, bad, ln, lb, went, undone);
    return bad || lb || went < 500 || undone < 20; }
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
        told = once.replace("        return;\n    }\n    ctx->gpr", "        { extern long undone; undone++; } return;\n    }\n    { extern long went; went++; }\n    ctx->gpr")
        assert told != once, "the put-back step is missing"
        (d / "hooked.c").write_text(told.replace(vl.HEADER, (ROOT / "src/gt6_spu_vec.h").as_posix()).replace(name, "hooked"))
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
