#!/usr/bin/env python3
"""The race picture's edge filter and glow step (src/gt6_spu_edge.c) without game files.

Both work on eight pixels at once and skip what cannot change. Here they run on made-up rows (smooth, stripes, a
flat edge, noise, almost black, almost white) next to a plain version that does one pixel at a time and skips
nothing, written from the formulas. Row, running sums and everything else in the local store must be the same.
Rows that overlap what is still to be read, or do not fit, must be left alone (the lifted code does those)."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = Path(os.environ.get("PS3RECOMP_DIR") or (ROOT.parent / "ps3recomp-slipstream"))
CLANG = r"C:\Program Files\LLVM\bin\clang-cl.exe"
MAIN = r'''#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "spu_context.h"
#include "spu_helpers.h"
#include "gt6_spu_vec.h"
volatile int g_gt6_spu_vecloop = 2, g_spu_exp = 1;
int gt6_spu_vecloop_init(void) { return g_gt6_spu_vecloop; }
int gt6_spu_edge_row(spu_context*, int);
int gt6_spu_glow_row(spu_context*, int);
static uint64_t s = 88172645463325252ull;
static uint32_t rn(void) { s ^= s << 13; s ^= s >> 7; s ^= s << 17; return (uint32_t)(s >> 16); }
static uint8_t* m;
static int lum(const uint8_t* p) { return p[1] + 2 * p[2] + p[3]; }
static void avg(uint8_t* o, const uint8_t* a, const uint8_t* b) { for (int i = 0; i < 4; i++) o[i] = (uint8_t)((a[i] + b[i] + 1) >> 1); }
static void dif(uint8_t* o, const uint8_t* a, const uint8_t* b) { for (int i = 0; i < 4; i++) o[i] = (uint8_t)abs(a[i] - b[i]); }
static int contrast(const uint8_t* a, const uint8_t* b, const uint8_t* c) { uint8_t t[4]; avg(t, a, b); dif(t, t, c); return lum(t); }
static uint32_t dif32(uint32_t a, uint32_t b) { uint32_t r = 0; for (int i = 0; i < 32; i += 8) r |= (uint32_t)abs((int)(a >> i & 255) - (int)(b >> i & 255)) << i; return r; }
__attribute__((target("avx2,fma"))) static float inv(float x) { __m128 v = _mm_set1_ps(x); return _mm_cvtss_f32(_mm_castsi128_ps(v_rfi(_mm_castps_si128(v)))); }
static float unit(float x) { double v = (double)x * 4294967296.0; if (!(v > 0)) v = 0; if (v > 4294967295.0) v = 4294967295.0; return (float)((double)(uint32_t)v / 4294967296.0); }
static float num(int b) { uint32_t u = 0x3F800000u | (uint32_t)b << 8; float f; memcpy(&f, &u, 4); return f; }
static uint8_t byte2(float f) { uint32_t u; memcpy(&u, &f, 4); return (uint8_t)(u >> 8); }
static uint32_t rd32(const uint8_t* p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
static void wr32(uint8_t* p, uint32_t v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }
static uint32_t half(uint32_t a, uint32_t b, int sub) { return sub ? ((a >> 16) - (b >> 16)) << 16 | ((a - b) & 0xFFFF) : ((a >> 16) + (b >> 16)) << 16 | ((a + b) & 0xFFFF); }

static void plain_edge(const uint32_t a[10])
{
    const int n = 4 * a[1];
    static uint8_t out[8192];
    static uint32_t al[2100], co[2100];
    const uint8_t *r5 = m + a[2], *A = m + a[3], *C = m + a[4], *B = m + a[5], *r9 = m + a[6], *in = m + a[7];
    for (int x = 0; x < n; x++) {
        al[x] = 0;
        for (int k = x - 11; k <= x + 4; k++) if (k >= 0) { int e = contrast(A + 4 * k, B + 4 * k, C + 4 * k); al[x] += (uint32_t)lum(C + 4 * k) << 16 | (e < 63 ? e : 63); }
        int e = contrast(in + 4 * x - 4, in + 4 * x + 4, in + 4 * x); if (e > 63) e = 63;
        const uint32_t w = (uint32_t)lum(in + 4 * x) << 16 | e;
        co[x] = half(half(rd32(m + a[9] + 4 * x), rd32(m + a[8] + 4 * x), 1), w, 0);
        wr32(m + a[9] + 4 * x, co[x]); wr32(m + a[8] + 4 * x, w);
    }
    for (int x = 0; x < n; x += 4) {
        uint32_t hv[4], hh[4], d[4], S[4]; const uint8_t *n1[4], *n2[4];
        for (int i = 0; i < 4; i++) {
            const uint8_t* c = C + 4 * (x + i); const int col = (co[x + i] & 0xFFFF) > (al[x + i] & 0xFFFF);
            hv[i] = contrast(A + 4 * (x + i), B + 4 * (x + i), c); hh[i] = contrast(c - 4, c + 4, c);
            S[i] = col ? co[x + i] : al[x + i]; n1[i] = col ? c + 4 : B + 4 * (x + i); n2[i] = col ? c - 4 : A + 4 * (x + i);
            d[i] = dif32(((uint32_t)lum(n2[i]) << 16 | lum(n1[i])) << 6, ((uint32_t)lum(c) << 16 | lum(c)) << 6);
        }
        for (int i = 0; i < 4; i++) {
            const uint8_t* c = C + 4 * (x + i); const int j = (i + 1) & 3; uint8_t u[4], v[4];
            const uint32_t p = hh[i] << 16 | hv[i], q = hv[i] << 16 | hh[j]; const int across = q > p;
            if (across) { avg(u, c - 4, c + 4); avg(v, c - 8, c + 8); } else { avg(u, A + 4 * (x + i), B + 4 * (x + i)); avg(v, r5 + 4 * (x + i), r9 + 4 * (x + i)); }
            avg(u, u, v);
            const float w1 = unit(fmaf((float)(across ? q : p) / 67108864.0f, 3.0f, -0.1f) * inv((float)lum(u) / 1024.0f)) * 0x1.555556p-1f;
            const uint32_t r = d[i] << 16 | d[j] >> 16; const uint8_t* nb = d[i] > r ? n2[i] : n1[i];
            const uint32_t far = dif32(S[i] << 2 | S[j] >> 30, ((uint32_t)lum(c) << 16 | lum(c)) << 6);
            const float w2 = unit(inv((float)(d[i] > r ? d[i] : r) / 4294967296.0f) * ((float)far / 4294967296.0f));
            const float t = unit((float)(S[i] & 0xFFFF) / 512.0f - 1.0f);
            out[4 * (x + i)] = 0xFF;
            for (int b = 1; b < 4; b++) {
                const float o = num(c[b]), f1 = fmaf(num(u[b]) - o, w1, o), f2 = fmaf(num(nb[b]) - o, w2, o);
                out[4 * (x + i) + b] = byte2(fmaf(f2 - f1, t, f1));
            }
        }
    }
    memcpy(m + a[0], out, 4 * n);
}

static float K[6];
static void plain_glow(uint32_t px, uint32_t lines, uint32_t r5, uint32_t r6, uint32_t p, const uint32_t st[4], float y)
{
    const float lo = y * 128.0f, lo9 = y * 129.0f, hi = 128.0f - lo, hi9 = 129.0f - lo9; const float one1 = 0x1.000002p0f;
    for (uint32_t i = 0; i < lines; i++, p += st[0]) {
        const uint32_t w[4] = { p + st[0], ((p & 0xFF000000u) | (p & 0xFFFF)) + st[1], ((p << 8 & 0xFF000000u) | (p & 0xFFFF)) + st[2], ((p << 16 & 0xFF000000u) | (p & 0xFFFF)) + st[3] };
        const uint32_t at = ((w[1] >> 24) << 8 | w[2] >> 24) << 4;
        for (int j = 0; j < 4; j++) {
            const uint32_t v = (j ? w[j] >> 8 & 0xFFFF : w[3] >> 24) << 2; uint8_t* c = m + px + 16 * i + 4 * j;
            const uint8_t *g0 = m + r5 + at + 4 * (v >> 8), *g1 = m + r6 + at + 4 * (v >> 8);
            const float x = (float)c[0] / 256.0f, d = fmaf(x, fmaf(x, fmaf(x, K[0], K[1]), K[2]), 1.0f), r = inv(d);
            const float n = fmaf(x, fmaf(x, K[3], K[4]), K[5]) * r, g = fmaf(fmaf(-d, r, one1), n, n), fx = num(v & 255);
            for (int b = 1; b < 4; b++) {
                float f = fmaf(fmaf(-fx, hi, hi9), num(g0[b]), -one1);
                f = fmaf(fmaf(fx, hi, -hi), num(g0[b + 4]), f); f = fmaf(fmaf(-fx, lo, lo9), num(g1[b]), f); f = fmaf(fmaf(fx, lo, -lo), num(g1[b + 4]), f);
                float q = (fmaf(num(c[b]), g, -g) + f) * 32768.0f; c[b] = !(q > 0) ? 0 : q >= 255 ? 255 : (uint8_t)q;
            }
            c[0] = 0;
        }
    }
}

static spu_context c;
static void put_number(uint32_t hi, uint32_t lo, float f) { uint32_t u; memcpy(&u, &f, 4); wr32(m + hi, 0x82u << 23 | (u >> 16) << 7 | 15); wr32(m + lo, 0xC1u << 23 | (u & 0xFFFF) << 7 | 15); }
int main(void)
{
    m = _aligned_malloc(SPU_LS_SIZE, 64); uint8_t *before = malloc(SPU_LS_SIZE), *want = malloc(SPU_LS_SIZE); c.ls = m;
    long bad = 0, left = 0, wrongly = 0; static const uint16_t at[6][2] = { { 0x6D08, 0x6D18 }, { 0x6D10, 0x6D20 }, { 0x6D28, 0x6D40 }, { 0x6DA0, 0x6DB0 }, { 0x6DA8, 0x6DB8 }, { 0x6E00, 0x6E10 } };
    static const float coef[6] = { 900.5f, 2100.25f, 300.75f, 2500.125f, 700.5f, 9.3125f };
    for (int k = 0; k < 6000; k++) {
        const uint32_t lines = k % 40 == 7 ? 324 : 2 + rn() % 150, st = 16 * lines + 32 + 16 * (rn() % 4); const int kind = k % 6;
        memset(m, 0, SPU_LS_SIZE);
        for (int i = 0; i < 6; i++) { K[i] = coef[i]; put_number(at[i][0], at[i][1], coef[i]); }
        const uint32_t base = 0x8010; const int lo = kind == 5 ? 250 : 0, hi = kind == 3 ? 3 : 255;
        for (int y = 0; y < 6; y++) for (int x = -4; x < (int)(4 * lines + 8); x++) for (int b = 0; b < 4; b++)
            m[base + y * st + 4 * x + b] = (uint8_t)(kind == 0 ? 100 + (x + y) / 8 + b * 5 : kind == 1 ? ((x + 4) * 3 + y * 40) % 97 < 40 ? 200 - 9 * b : 40 + 3 * b : kind == 2 ? y < 3 ? 180 : 30 + (rn() & 3) : lo + rn() % (hi - lo + 1));
        const uint32_t sums = base + 7 * st, old = sums + 16 * lines, out = old + 16 * lines;   /* rows of sums right behind each other */
        for (uint32_t x = 0; x < 4 * lines; x++) { const uint32_t e = rn() % 64, l = rn() % 1021; wr32(m + old + 4 * x, l << 16 | e); wr32(m + sums + 4 * x, (l + rn() % 15000) << 16 | (e + rn() % (k & 1 ? 940 : 240))); }
        uint32_t a[10] = { out, lines, base, base + st, base + 2 * st, base + 3 * st, base + 4 * st, base + 5 * st, old, sums };
        const int no = k % 50 == 49;                 /* one that must be refused */
        if (no) switch (k / 50 % 5) { case 0: a[0] = a[4] + 16; break; case 1: a[0] += 4; break; case 2: a[1] = 513; break; case 3: a[9] = a[8]; break; default: a[2] = SPU_LS_SIZE - 32; }
        for (int i = 0; i < 128; i++) for (int j = 0; j < 4; j++) c.gpr[i]._u32[j] = rn();
        for (int i = 0; i < 10; i++) c.gpr[3 + i]._u32[0] = a[i];
        memcpy(before, m, SPU_LS_SIZE);
        if (!no) plain_edge(a);
        memcpy(want, m, SPU_LS_SIZE); memcpy(m, before, SPU_LS_SIZE);
        const int did = gt6_spu_edge_row(&c, 1); left += !did; wrongly += did == no;
        if (memcmp(m, want, SPU_LS_SIZE)) bad++;

        /* the glow: the rows of noise serve as the smaller picture */
        for (uint32_t i = 0x20000; i < 0x26000; i++) m[i] = (uint8_t)rn();
        const uint32_t g5 = 0x20000, g6 = 0x23000, step = 0x2000 + rn() % 0x6000, from = rn() % 0x20000; uint32_t px = 0x30000;
        const uint32_t sv[4] = { step, step / 4, step / 2, step / 4 * 3 }; const float y = (float)(rn() & 0xFFFF) / 65536.0f;
        if (no) switch (k / 50 % 3) { case 0: px = g5 + 32; break; case 1: px += 8; break; default: px = SPU_LS_SIZE - 16; }
        c.gpr[3]._u32[0] = px; c.gpr[4]._u32[0] = lines; c.gpr[5]._u32[0] = g5; c.gpr[6]._u32[0] = g6; c.gpr[7]._u32[0] = from;
        for (int j = 0; j < 4; j++) { c.gpr[8]._u32[j] = sv[j]; c.gpr[9]._f32[j] = y; if (j) c.gpr[7]._u32[j] = 0; }
        if (!no) for (uint32_t i = 0; i < 16 * lines; i++) m[px + i] = (uint8_t)rn();
        memcpy(before, m, SPU_LS_SIZE);
        if (!no) plain_glow(px, lines, g5, g6, from, sv, y);
        memcpy(want, m, SPU_LS_SIZE); memcpy(m, before, SPU_LS_SIZE);
        const int glow = gt6_spu_glow_row(&c, 1); left += !glow; wrongly += glow == no;
        if (memcmp(m, want, SPU_LS_SIZE)) bad++;
    }
    if (gt6_spu_edge_row(&c, 0) || gt6_spu_glow_row(&c, 0)) wrongly++;       /* a copy of the job without fused sums */
    printf("12000 rows: %ld differ, %ld left to the lifted code, %ld wrongly taken or left\n", bad, left, wrongly);
    return bad || wrongly;
}
'''


def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "main.c").write_text(MAIN)
        r = subprocess.run([CLANG, "/nologo", "/O2", "/MD", "/std:c17", "/w", "-mavx2", "-mfma", "/clang:-ffp-contract=off", "-DSPU_LS_NO_PROBES",
                            "-D_CRT_SECURE_NO_WARNINGS", f"/I{ROOT / 'src'}", f"/I{RUNTIME / 'runtime/spu'}", f"/I{RUNTIME / 'include'}",
                            "main.c", str(ROOT / "src/gt6_spu_edge.c"), "/Fet.exe"], cwd=d, capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(r.stdout + r.stderr)
        rc = subprocess.run([str(d / "t.exe")]).returncode
        off = subprocess.run([str(d / "t.exe")], env=dict(os.environ, GT6_SPU_EDGE_FAST="0"), capture_output=True, text=True).stdout
        print("GT6_SPU_EDGE_FAST=0:", off.strip())
        rc |= "12000 left to the lifted code" not in off
        print("PASSED" if not rc else "FAILED")
        return rc


if __name__ == "__main__":
    sys.exit(main())
