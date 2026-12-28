/* The race picture's edge filter (GT6, SPU job body 0x012F2D00, function LS 0x6390), written for the PC.
 *
 * One call blends one row of the scene copy across its edges. The lifted code does the whole sum for every
 * pixel; most pixels have no edge and come out as they went in. Here a first look at eight pixels tells whether
 * any of them changes, and only those eight get the rest. Same bytes as the lifted code, in the row and in the
 * two rows of running sums (scripts/test/spu_edge.py).
 *
 * In: r7 the row, r6 and r8 the ones above and below, r5 and r9 two above and below, r10 the row that enters the
 * column sums, r11 that row's old contribution, r12 the column sums, r4 lines of four pixels, r3 the result.
 * A pixel is four bytes; the first is not a colour and comes out as 0xFF. "Brightness" is b1 + 2*b2 + b3, 0..1020.
 *
 * GT6_SPU_EDGE_FAST=0 runs the lifted code; 3 only while g_spu_exp is set (SPU_EXP_AB=1 flips it). */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "spu_context.h"
#include "spu_helpers.h"
#include "gt6_spu_vec.h"

extern int gt6_spu_vecloop_init(void);
extern volatile int g_gt6_spu_vecloop;
extern volatile int g_spu_exp;
static volatile int s_fast = -1;

#define EDGE_LINES 512u            /* most lines of four pixels a call may have */
#pragma clang attribute push (__attribute__((target("avx2,fma"))), apply_to = function)

V2I e_ld(const uint8_t* p) { return _mm256_loadu_si256((const __m256i*)p); }
V2I e_lum(__m256i x) { return _mm256_madd_epi16(_mm256_maddubs_epi16(x, _mm256_set1_epi32(0x01020100)), _mm256_set1_epi16(1)); }
V2I e_or(__m256i a, __m256i b) { return _mm256_or_si256(a, b); }
V2I e_swap(__m256i x) { return _mm256_shuffle_epi8(x, v2_all(V_SW)); }
/* a colour byte as the float 1 + b/32768, which the filter works on */
V2I e_num(__m256i bits15to8) { return e_or(_mm256_and_si256(bits15to8, _mm256_set1_epi32(0xFF00)), _mm256_set1_epi32(0x3F800000)); }

static __attribute__((noinline)) __m256i e_blend(const uint8_t* const row[5], uint32_t at, __m256i C, __m256i L, __m256i R,
                                                 __m256i hv, __m256i hh, __m256i lumC, __m256i S, __m256i dir, int is_short, int is_long)
{
    const __m256i A = e_ld(row[1] + at), B = e_ld(row[3] + at);
    const __m256i c[3] = { e_num(C), e_num(_mm256_srli_epi32(C, 8)), e_num(_mm256_srli_epi32(C, 16)) };
    __m256i o[3] = { c[0], c[1], c[2] };
    if (is_short) {
        const __m256i a = e_or(_mm256_slli_epi32(hh, 16), hv);
        const __m256i b = e_or(_mm256_slli_epi32(hv, 16), _mm256_shuffle_epi32(hh, 0x39));
        const __m256i m = _mm256_cmpgt_epi32(b, a);
        const __m256i near4 = _mm256_blendv_epi8(_mm256_avg_epu8(A, B), _mm256_avg_epu8(L, R), m);
        const __m256i far4 = _mm256_avg_epu8(_mm256_blendv_epi8(e_ld(row[0] + at), e_ld(row[2] + at - 8), m),
                                             _mm256_blendv_epi8(e_ld(row[4] + at), e_ld(row[2] + at + 8), m));
        const __m256i U = _mm256_avg_epu8(near4, far4);
        const __m256i e = v2_fma(v2_cuflt(_mm256_max_epi32(a, b), 129), _mm256_set1_epi32(0x40400000), _mm256_set1_epi32((int)0xBDCCCCCD));
        const __m256i w = v2_fm(v2_clamp(v2_fm(e, v2_rfi(v2_cuflt(e_lum(U), 145))), 141, 123), _mm256_set1_epi32(0x3F2AAAAB));
        for (int i = 0; i < 3; i++)
            o[i] = v2_fma(v2_fs(e_num(_mm256_srl_epi32(U, _mm_cvtsi32_si128(8 * i))), c[i]), w, c[i]);
    }
    if (is_long) {
        const __m256i n1 = _mm256_blendv_epi8(B, R, dir), n2 = _mm256_blendv_epi8(A, L, dir);
        const __m256i own = _mm256_slli_epi32(e_or(_mm256_slli_epi32(lumC, 16), lumC), 6);
        const __m256i d = v2_absdb(_mm256_slli_epi32(e_or(_mm256_slli_epi32(e_lum(n2), 16), e_lum(n1)), 6), own);
        const __m256i r = e_or(_mm256_slli_epi32(d, 16), _mm256_srli_epi32(_mm256_shuffle_epi32(d, 0x39), 16));
        const __m256i most = _mm256_max_epu32(d, r);
        const __m256i N = _mm256_blendv_epi8(n2, n1, _mm256_cmpeq_epi32(most, r));
        const __m256i w = v2_clamp(v2_fm(v2_rfi(v2_cuflt(most, 123)), v2_cuflt(v2_absdb(v2_rotqbii(S, 2), own), 123)), 141, 123);
        const __m256i t = v2_clamp(v2_fs(v2_cuflt(_mm256_and_si256(S, _mm256_set1_epi32(0xFFFF)), 146), _mm256_set1_epi32(0x3F800000)), 141, 123);
        for (int i = 0; i < 3; i++) {
            const __m256i l = v2_fma(v2_fs(e_num(_mm256_srl_epi32(N, _mm_cvtsi32_si128(8 * i))), c[i]), w, c[i]);
            o[i] = v2_fma(v2_fs(l, o[i]), t, o[i]);
        }
    }
    const __m256i k = _mm256_set1_epi32(0xFF00);
    return e_or(e_or(_mm256_set1_epi32(0xFF), _mm256_and_si256(o[0], k)),
                e_or(_mm256_slli_epi32(_mm256_and_si256(o[1], k), 8), _mm256_slli_epi32(_mm256_and_si256(o[2], k), 16)));
}

static __attribute__((noinline)) void edge_row(const uint8_t* const row[5], const uint8_t* in, uint8_t* old, uint8_t* sums,
                                               uint8_t* out, uint32_t lines)
{
    /* sum[x + 16]: contrast against the rows above and below (at most 63; low half) and brightness (high half),
     * added up from the row's start. Differences of it are sums over 16 pixels; what overflows cancels. */
    __declspec(align(32)) uint32_t sum[EDGE_LINES * 4 + 48];
    __declspec(align(32)) uint32_t across[EDGE_LINES * 4 + 24], own[EDGE_LINES * 4 + 24];
    const __m256i k63 = _mm256_set1_epi32(63);
    __m256i run = _mm256_setzero_si256();
    memset(sum, 0, 64);
    for (uint32_t i = 0; i <= lines; i += 2) {
        const uint32_t at = 16 * i;
        const __m256i C = e_ld(row[2] + at), hv = e_lum(v2_absdb(_mm256_avg_epu8(e_ld(row[1] + at), e_ld(row[3] + at)), C)), lum = e_lum(C);
        __m256i h = e_or(_mm256_slli_epi32(lum, 16), _mm256_min_epi32(hv, k63));
        h = _mm256_add_epi32(h, _mm256_slli_si256(h, 4));
        h = _mm256_add_epi32(h, _mm256_slli_si256(h, 8));
        h = _mm256_add_epi32(h, _mm256_shuffle_epi32(_mm256_permute2x128_si256(h, h, 0x08), 0xFF));
        run = _mm256_add_epi32(h, run);
        _mm256_store_si256((__m256i*)(sum + 16 + 4 * i), run);
        run = _mm256_permutevar8x32_epi32(run, _mm256_set1_epi32(7));
        _mm256_store_si256((__m256i*)(across + 4 * i), hv);
        _mm256_store_si256((__m256i*)(own + 4 * i), lum);
    }
    for (uint32_t i = 0; i < lines; i += 2) {
        const uint32_t at = 16 * i, x = 4 * i;
        const __m256i E = e_ld(in + at);
        const __m256i hw = e_lum(v2_absdb(_mm256_avg_epu8(e_ld(in + at - 4), e_ld(in + at + 4)), E));
        const __m256i enter = e_or(_mm256_slli_epi32(e_lum(E), 16), _mm256_min_epi32(hw, k63));
        const __m256i col = _mm256_add_epi16(_mm256_sub_epi16(e_swap(e_ld(sums + at)), e_swap(e_ld(old + at))), enter);
        const __m256i along = _mm256_sub_epi32(e_ld((const uint8_t*)(sum + 16 + x + 4)), e_ld((const uint8_t*)(sum + 16 + x - 12)));
        const __m256i k16 = _mm256_set1_epi32(0xFFFF);
        const __m256i cl = _mm256_and_si256(col, k16), al = _mm256_and_si256(along, k16);
        const __m256i C = e_ld(row[2] + at), L = e_ld(row[2] + at - 4), R = e_ld(row[2] + at + 4);
        const __m256i hv = _mm256_load_si256((const __m256i*)(across + x)), hh = e_lum(v2_absdb(_mm256_avg_epu8(L, R), C));
        const int is_short = _mm256_movemask_epi8(_mm256_cmpgt_epi32(_mm256_max_epi32(hv, hh), _mm256_set1_epi32(34)));
        const int is_long = _mm256_movemask_epi8(_mm256_cmpgt_epi32(_mm256_max_epi32(cl, al), _mm256_set1_epi32(512)));
        __m256i o;
        if (is_short | is_long) {
            const __m256i dir = _mm256_cmpgt_epi32(cl, al);
            o = e_blend(row, at, C, L, R, hv, hh, _mm256_load_si256((const __m256i*)(own + x)), _mm256_blendv_epi8(along, col, dir), dir, is_short, is_long);
        } else o = e_or(C, _mm256_set1_epi32(0xFF));
        if (i + 1 < lines) {
            _mm256_storeu_si256((__m256i*)(sums + at), e_swap(col));
            _mm256_storeu_si256((__m256i*)(old + at), e_swap(enter));
            _mm256_storeu_si256((__m256i*)(out + at), o);
        } else {
            _mm_storeu_si128((__m128i*)(sums + at), v2_0(e_swap(col)));
            _mm_storeu_si128((__m128i*)(old + at), v2_0(e_swap(enter)));
            _mm_storeu_si128((__m128i*)(out + at), v2_0(o));
        }
    }
}

/* The same job's last step, LS 0x6D00: a row gets its brightness and the glow. The first byte of a pixel says how
 * bright it is to be: a curve of that byte alone, so a table of its 256 values. The glow comes from a smaller
 * picture, enlarged by blending four of its pixels.
 *
 * In: r3 the row (in and out), r4 lines of four pixels, r5 and r6 the two rows of the glow, r7 where in them the row
 * starts and r8 how far four pixels go (both in lines, 16.16, with each pixel's own start), r9 how much of r6. */
static float s_gain[256];
static volatile int s_gain_ready;

/* The curve's numbers are in the job's own code, as pairs of instructions that load the two halves. */
static int gain_table(const uint8_t* ls)
{
    static const uint16_t at[6][2] = { { 0x6D08, 0x6D18 }, { 0x6D10, 0x6D20 }, { 0x6D28, 0x6D40 }, { 0x6DA0, 0x6DB0 }, { 0x6DA8, 0x6DB8 }, { 0x6E00, 0x6E10 } };
    __m128i k[6];
    for (int i = 0; i < 6; i++) {
        uint32_t hi, lo;
        memcpy(&hi, ls + at[i][0], 4); memcpy(&lo, ls + at[i][1], 4);
        hi = _byteswap_ulong(hi); lo = _byteswap_ulong(lo);
        if (hi >> 23 != 0x82 || lo >> 23 != 0xC1) return 0;                    /* ilhu, iohl */
        k[i] = _mm_set1_epi32((int)((hi >> 7 & 0xFFFF) << 16 | (lo >> 7 & 0xFFFF)));
    }
    const __m128i one = _mm_set1_epi32(0x3F800000), one1 = _mm_set1_epi32(0x3F800001);
    float t[256];
    for (int i = 0; i < 256; i += 4) {
        const __m128i x = v_cuflt(_mm_setr_epi32(i, i + 1, i + 2, i + 3), 147);
        const __m128i d = v_fma(x, v_fma(x, v_fma(x, k[0], k[1]), k[2]), one);
        const __m128i r = v_rfi(d), n = v_fm(v_fma(x, v_fma(x, k[3], k[4]), k[5]), r);
        _mm_storeu_ps(t + i, VF(v_fma(v_fnms(d, r, one1), n, n)));
    }
    memcpy(s_gain, t, sizeof t);
    _ReadWriteBarrier();
    s_gain_ready = 1;
    return 1;
}

V2I e_byte(__m256i v) { return _mm256_min_epi32(_mm256_cvttps_epi32(_mm256_max_ps(_mm256_mul_ps(VF2(v), _mm256_set1_ps(32768.0f)), _mm256_setzero_ps())), _mm256_set1_epi32(255)); }

static __attribute__((noinline)) int glow_row(uint8_t* ls, uint8_t* px, uint32_t lines, uint32_t r5, uint32_t r6, u128 start, u128 step, u128 below)
{
    __declspec(align(16)) uint8_t part[(EDGE_LINES + 1) * 16];
    uint32_t from[EDGE_LINES + 1];
    const __m128i st = v_in(step), keep = _mm_setr_epi32(-1, 0xFFFF, 0xFFFF, 0xFFFF);
    const __m128i spread = _mm_setr_epi8(0,1,2,3, -1,-1,-1,3, -1,-1,-1,2, -1,-1,-1,1), split = _mm_setr_epi8(15,-1,-1,-1, 5,6,-1,-1, 9,10,-1,-1, 13,14,-1,-1);
    __m128i any = _mm_setzero_si128();
    uint32_t p = start._u32[0], most = 0;
    for (uint32_t i = 0; i < lines; i++, p += step._u32[0]) {
        const __m128i q = _mm_set1_epi32((int)p);
        const __m128i w = _mm_add_epi32(_mm_or_si128(_mm_and_si128(q, keep), _mm_shuffle_epi8(q, spread)), st);
        const __m128i v = _mm_shuffle_epi8(w, split);
        const uint32_t o = ((uint32_t)_mm_extract_epi8(w, 7) << 8 | (uint32_t)_mm_extract_epi8(w, 11)) << 4;
        any = _mm_or_si128(any, v);
        if (o > most) most = o;
        from[i] = o;
        _mm_store_si128((__m128i*)(part + 16 * i), v);
    }
    from[lines] = from[lines - 1];
    _mm_store_si128((__m128i*)(part + 16 * lines), _mm_setzero_si128());
    if (_mm_movemask_epi8(_mm_cmpgt_epi32(any, _mm_set1_epi32(0x3F)))) { /* the pixel left of a point: at most the 7th from the address */
        for (uint32_t i = 0; i < 4 * lines; i++) if (((const uint32_t*)part)[i] >= 7u << 6) return 0;
    }
    const uint32_t len = 16 * lines, span = most + 48;
    const uint32_t at = (uint32_t)(px - ls);
    if (r5 > SPU_LS_SIZE - span || r6 > SPU_LS_SIZE - span || most > SPU_LS_SIZE / 2) return 0;
    if (at - r5 + len + 32 < len + 32 + span || at - r6 + len + 32 < len + 32 + span) return 0;
    if (!s_gain_ready && !gain_table(ls)) return 0;

    const __m256i one = _mm256_set1_epi32(0x3F800000), one1 = _mm256_set1_epi32(0x3F800001);
    const __m256i b = v2_all(v_in(below)), k128 = _mm256_set1_epi32(0x43000000), k129 = _mm256_set1_epi32(0x43010000);
    const __m256i b128 = v2_fm(b, k128), b129 = v2_fm(b, k129), a128 = v2_fs(k128, b128), a129 = v2_fs(k129, b129);
    /* colour 1, 2 and 3 of each pixel moved to bits 8 to 15, the rest 0 */
    const __m256i ctl[3] = { v2_all(_mm_setr_epi8(-1,1,-1,-1, -1,5,-1,-1, -1,9,-1,-1, -1,13,-1,-1)),
                             v2_all(_mm_setr_epi8(-1,2,-1,-1, -1,6,-1,-1, -1,10,-1,-1, -1,14,-1,-1)),
                             v2_all(_mm_setr_epi8(-1,3,-1,-1, -1,7,-1,-1, -1,11,-1,-1, -1,15,-1,-1)) };
    for (uint32_t i = 0; i < lines; i += 2) {
        const __m256i C = e_ld(px + 16 * i), v = _mm256_slli_epi32(e_ld(part + 16 * i), 2);
        const uint8_t *q0 = ls + from[i], *q1 = ls + from[i + 1];
        const __m256i left = _mm256_srli_epi32(v, 8), right = _mm256_add_epi32(left, _mm256_set1_epi32(1));
        const __m256i l1 = _mm256_permute4x64_epi64(left, 0x4E), r1 = _mm256_permute4x64_epi64(right, 0x4E);
        const __m256i a0 = e_ld(q0 + r5), a1 = e_ld(q1 + r5), b0 = e_ld(q0 + r6), b1 = e_ld(q1 + r6);
#define FOUR(x, i0, y, i1) _mm256_inserti128_si256(_mm256_permutevar8x32_epi32(x, i0), v2_0(_mm256_permutevar8x32_epi32(y, i1)), 1)
        const __m256i t00 = FOUR(a0, left, a1, l1), t01 = FOUR(a0, right, a1, r1);
        const __m256i t10 = FOUR(b0, left, b1, l1), t11 = FOUR(b0, right, b1, r1);
#undef FOUR
        const __m256i fx = e_or(_mm256_slli_epi32(_mm256_and_si256(v, _mm256_set1_epi32(0xFF)), 8), one);
        const __m256i w00 = v2_fnms(fx, a128, a129), w01 = v2_fms(fx, a128, a128), w10 = v2_fnms(fx, b128, b129), w11 = v2_fms(fx, b128, b128);
        const __m256i g = VB2(_mm256_i32gather_ps(s_gain, _mm256_and_si256(C, _mm256_set1_epi32(0xFF)), 4));
        __m256i o = _mm256_setzero_si256();
        for (int c = 0; c < 3; c++) {
            const __m256i k = ctl[c];
            __m256i s = v2_fms(w00, e_or(_mm256_shuffle_epi8(t00, k), one), one1);
            s = v2_fma(w01, e_or(_mm256_shuffle_epi8(t01, k), one), s);
            s = v2_fma(w10, e_or(_mm256_shuffle_epi8(t10, k), one), s);
            s = v2_fma(w11, e_or(_mm256_shuffle_epi8(t11, k), one), s);
            const __m256i own = v2_fms(e_num(_mm256_srl_epi32(C, _mm_cvtsi32_si128(8 * c))), g, g);
            o = e_or(o, _mm256_sll_epi32(e_byte(v2_fa(own, s)), _mm_cvtsi32_si128(8 * c + 8)));
        }
        if (i + 1 < lines) _mm256_storeu_si256((__m256i*)(px + 16 * i), o);
        else _mm_storeu_si128((__m128i*)(px + 16 * i), v2_0(o));
    }
    return 1;
}
#pragma clang attribute pop

static int fast_on(int fused)
{
    if (s_fast < 0) {
        const char* e = getenv("GT6_SPU_EDGE_FAST");
        const int m = e && e[0] ? atoi(e) : 1;
        s_fast = (g_gt6_spu_vecloop >= 0 ? g_gt6_spu_vecloop : gt6_spu_vecloop_init()) ? m : 0;
    }
    return s_fast && fused && (s_fast != 3 || g_spu_exp);
}

int gt6_spu_glow_row(spu_context* ctx, int fused)
{
    if (!fast_on(fused)) return 0;
    const uint32_t px = ctx->gpr[3]._u32[0], lines = ctx->gpr[4]._u32[0], r5 = ctx->gpr[5]._u32[0], r6 = ctx->gpr[6]._u32[0];
    if (lines < 1 || lines > EDGE_LINES || ((px | r5 | r6) & 15u) || px > SPU_LS_SIZE - 16u * lines - 32u || r5 >= SPU_LS_SIZE || r6 >= SPU_LS_SIZE) return 0;
    return glow_row(ctx->ls, ctx->ls + px, lines, r5, r6, ctx->gpr[7], ctx->gpr[8], ctx->gpr[9]);
}

/* 1: done. 0: the lifted code has to do it (switched off, no AVX2 and FMA, or rows this version does not take). */
int gt6_spu_edge_row(spu_context* ctx, int fused)
{
    if (!fast_on(fused)) return 0;
    const uint32_t lines = ctx->gpr[4]._u32[0], len = 16u * lines;
    if (lines < 2 || lines > EDGE_LINES) return 0;
    uint32_t a[10];                                   /* r3..r12 */
    uint32_t bad = 0;
    for (int i = 0; i < 10; i++) {
        a[i] = ctx->gpr[3 + i]._u32[0];
        if (i != 1) bad |= (a[i] & 15u) | (a[i] < 16u) | (a[i] > SPU_LS_SIZE - len - 64u);
    }
    if (bad) return 0;
    /* What is written must not be read again for another pixel: the lifted code keeps older values in registers. */
    static const int wr[3] = { 0, 8, 9 };
    for (int w = 0; w < 3; w++)
        for (int i = 0; i < 10; i++) {
            if (i == 1 || i == wr[w]) continue;
            const uint32_t n = len + (i == 0 || i > 7 ? 0u : 16u);      /* the rows are read up to two pixels past either end */
            if (a[wr[w]] - a[i] + n - 1u < 2u * n - 1u) return 0;
        }
    uint8_t* const ls = ctx->ls;
    const uint8_t* const row[5] = { ls + a[2], ls + a[3], ls + a[4], ls + a[5], ls + a[6] };
    edge_row(row, ls + a[7], ls + a[8], ls + a[9], ls + a[0], lines);
    return 1;
}
