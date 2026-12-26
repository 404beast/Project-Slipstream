/* The SPU operations of the runtime's spu_helpers.h on __m128i values, for lifted loops whose
 * registers stay in host registers (scripts/spu_vecloop.py). AVX2 + FMA; the caller checks the CPU.
 *
 * Same results as the helpers compiled with FMA, with one deliberate difference in v_fi(): see there.
 * scripts/test/spu_vecloop.py compares every operation with its helper. Include after spu_helpers.h. */
#ifndef GT6_SPU_VEC_H
#define GT6_SPU_VEC_H
#include <immintrin.h>
#pragma clang attribute push (__attribute__((target("avx2,fma"))), apply_to = function)
#define VI static inline __attribute__((always_inline)) __m128i
#define VF(x) _mm_castsi128_ps(x)
#define VB(x) _mm_castps_si128(x)
VI v_in(u128 a){ __m128i r; memcpy(&r,&a,16); return r; }
static inline __attribute__((always_inline)) u128 v_out(__m128i a){ u128 r; memcpy(&r,&a,16); return r; }
VI v_fma(__m128i a,__m128i b,__m128i c){ return VB(_mm_fmadd_ps(VF(a),VF(b),VF(c))); }
VI v_fms(__m128i a,__m128i b,__m128i c){ return VB(_mm_fmsub_ps(VF(a),VF(b),VF(c))); }
VI v_fnms(__m128i a,__m128i b,__m128i c){ return VB(_mm_fnmadd_ps(VF(a),VF(b),VF(c))); }
VI v_fm(__m128i a,__m128i b){ return VB(_mm_mul_ps(VF(a),VF(b))); }
VI v_fa(__m128i a,__m128i b){ return VB(_mm_add_ps(VF(a),VF(b))); }
VI v_fs(__m128i a,__m128i b){ return VB(_mm_sub_ps(VF(a),VF(b))); }
VI v_a(__m128i a,__m128i b){ return _mm_add_epi32(a,b); }
VI v_ai(__m128i a,int i){ return _mm_add_epi32(a,_mm_set1_epi32(i)); }
VI v_ah(__m128i a,__m128i b){ return _mm_add_epi16(a,b); }
VI v_sfh(__m128i a,__m128i b){ return _mm_sub_epi16(b,a); }
VI v_avgb(__m128i a,__m128i b){ return _mm_avg_epu8(a,b); }
VI v_absdb(__m128i a,__m128i b){ return _mm_sub_epi8(_mm_max_epu8(a,b),_mm_min_epu8(a,b)); }
VI v_clgt(__m128i a,__m128i b){ return _mm_xor_si128(_mm_cmpeq_epi32(_mm_max_epu32(a,b),b),_mm_set1_epi32(-1)); }
VI v_clgth(__m128i a,__m128i b){ return _mm_xor_si128(_mm_cmpeq_epi16(_mm_max_epu16(a,b),b),_mm_set1_epi32(-1)); }
VI v_selb(__m128i a,__m128i b,__m128i c){ return _mm_or_si128(_mm_andnot_si128(c,a),_mm_and_si128(b,c)); }
VI v_sumb(__m128i a,__m128i b){ const __m128i o8=_mm_set1_epi8(1),o16=_mm_set1_epi16(1);
  return _mm_or_si128(_mm_madd_epi16(_mm_maddubs_epi16(a,o8),o16),_mm_slli_epi32(_mm_madd_epi16(_mm_maddubs_epi16(b,o8),o16),16)); }
VI v_gb(__m128i a){ static const uint8_t rev[16]={0,8,4,12,2,10,6,14,1,9,5,13,3,11,7,15};
  return _mm_cvtsi32_si128(rev[_mm_movemask_ps(VF(_mm_slli_epi32(a,31)))]); }
#define v_rotqbii(a,n) ((n)&7 ? _mm_or_si128(_mm_slli_epi32(a,(n)&7),_mm_srli_epi32(_mm_shuffle_epi32(a,0x39),32-((n)&7))) : (a))
#define v_shlqbii(a,n) ((n)&7 ? _mm_or_si128(_mm_slli_epi32(a,(n)&7),_mm_srli_epi32(_mm_srli_si128(a,4),32-((n)&7))) : (a))
VI v_rotqbyi(__m128i a,int n){ return v_in(spu_rotqbyi(v_out(a),n)); }
VI v_cuflt(__m128i v,int i8){ const float sc=spu__pow2f(i8-155);   /* (high half * 65536 + low half) * sc, rounded once */
  return VB(_mm_fmadd_ps(_mm_cvtepi32_ps(_mm_srli_epi32(v,16)),_mm_set1_ps(65536.0f*sc),
                         _mm_mul_ps(_mm_cvtepi32_ps(_mm_blend_epi16(v,_mm_setzero_si128(),0xAA)),_mm_set1_ps(sc)))); }
VI v_cfltu(__m128i a,int i8){ const __m128 t31=_mm_set1_ps(2147483648.0f);
  const __m128 s=_mm_max_ps(_mm_mul_ps(VF(a),_mm_set1_ps(spu__pow2f(173-i8))),_mm_setzero_ps());
  const __m128 big=_mm_cmpge_ps(s,t31),sat=_mm_cmpge_ps(s,_mm_set1_ps(4294967296.0f));
  __m128i v=_mm_cvttps_epi32(_mm_sub_ps(s,_mm_and_ps(big,t31)));
  v=_mm_xor_si128(v,_mm_slli_epi32(VB(big),31)); return _mm_or_si128(v,VB(sat)); }
/* v_cuflt(v_cfltu(a,i),k): the number between them is s without its fraction, or 0xFFFFFFFF, which rounds to 2^32 */
VI v_clamp(__m128i a,int i8,int k8){ const float sc=spu__pow2f(k8-155);
  const __m128 s=_mm_max_ps(_mm_mul_ps(VF(a),_mm_set1_ps(spu__pow2f(173-i8))),_mm_setzero_ps());
  return VB(_mm_min_ps(_mm_mul_ps(_mm_floor_ps(s),_mm_set1_ps(sc)),_mm_set1_ps(4294967296.0f*sc))); }
VI v_frest(__m128i v){ const __m128i sign=_mm_and_si128(v,_mm_set1_epi32((int)0x80000000u)),ex=_mm_and_si128(_mm_srli_epi32(v,23),_mm_set1_epi32(0xFF));
  const __m128i d=_mm_max_epi32(_mm_sub_epi32(_mm_set1_epi32(253),ex),_mm_setzero_si128());
  /* the 32-entry table as four 8-entry permutes; bits 21 and 22 of v choose between them */
  const __m256i ix=_mm256_castsi128_si256(_mm_srli_epi32(v,18)); const __m256i* const t=(const __m256i*)spu_frest_fraction_lut;
#define V_T(n) _mm_castsi128_ps(_mm256_castsi256_si128(_mm256_permutevar8x32_epi32(_mm256_loadu_si256(t+n),ix)))
  const __m128 b3=VF(_mm_slli_epi32(v,10)),b4=VF(_mm_slli_epi32(v,9));
  const __m128i fr=VB(_mm_blendv_ps(_mm_blendv_ps(V_T(0),V_T(1),b3),_mm_blendv_ps(V_T(2),V_T(3),b3),b4));
#undef V_T
  return _mm_or_si128(sign,_mm_blendv_epi8(_mm_or_si128(_mm_slli_epi32(d,23),fr),_mm_set1_epi32(0x7FFFFFFF),_mm_cmpeq_epi32(ex,_mm_setzero_si128()))); }
/* The SPU has no infinity or NaN: 1/0 is its largest number. Held to the PC's largest here, so a
 * following multiply and conversion clamp as the SPU's do (a NaN's conversion is undefined in C). */
static __attribute__((noinline,cold)) __m128i v_fi_slow(__m128i a,__m128i b){ return v_in(spu_fi_scalar(v_out(a),v_out(b))); }
VI v_fi(__m128i a,__m128i b){ __m128i r; const __m128i ex=_mm_and_si128(_mm_srli_epi32(b,23),_mm_set1_epi32(0xFF));
  if(__builtin_expect(_mm_movemask_epi8(_mm_cmplt_epi32(ex,_mm_set1_epi32(14))),0)) r=v_fi_slow(a,b); else {
  const __m128 base=VF(_mm_and_si128(b,_mm_set1_epi32((int)0xFFFFFC00u))),scale=VF(_mm_slli_epi32(_mm_sub_epi32(ex,_mm_set1_epi32(13)),23));
  __m128 st=_mm_mul_ps(_mm_cvtepi32_ps(_mm_and_si128(b,_mm_set1_epi32(0x3FF))),scale);
  st=_mm_xor_ps(st,_mm_and_ps(_mm_cmplt_ps(base,_mm_setzero_ps()),_mm_set1_ps(-0.0f)));
  const __m128 y=_mm_mul_ps(_mm_cvtepi32_ps(_mm_and_si128(a,_mm_set1_epi32(0x7FFFF))),_mm_set1_ps(1.0f/524288.0f));
  r=VB(_mm_sub_ps(base,_mm_mul_ps(st,y))); }
  const __m128i s=_mm_set1_epi32((int)0x80000000u); r=_mm_or_si128(_mm_and_si128(r,s),_mm_min_epu32(_mm_andnot_si128(s,r),_mm_set1_epi32(0x7F7FFFFF)));
  return r; }
/* v_fi(a,v_frest(a)). The table's value is worked on as a number from 1 to 2, and the exponent, 253 less a's, and the
 * sign are put in after. a = 0 (and what counts as 0) gives the largest number, exponents over 220, where a product would fall below the smallest number, take the long way. */
VI v_rfi(__m128i a){ const __m128i em=_mm_set1_epi32(0x7F800000),e=_mm_and_si128(a,em);
  if(__builtin_expect(_mm_movemask_epi8(_mm_cmpgt_epi32(e,_mm_set1_epi32(220<<23))),0)) return v_fi(a,v_frest(a));
  const __m256i ix=_mm256_castsi128_si256(_mm_srli_epi32(a,18)); const __m256i* const t=(const __m256i*)spu_frest_fraction_lut;
#define V_T(n) _mm_castsi128_ps(_mm256_castsi256_si128(_mm256_permutevar8x32_epi32(_mm256_loadu_si256(t+n),ix)))
  const __m128 b3=VF(_mm_slli_epi32(a,10)),b4=VF(_mm_slli_epi32(a,9)),one=_mm_set1_ps(1.0f);
  const __m128i fr=VB(_mm_blendv_ps(_mm_blendv_ps(V_T(0),V_T(1),b3),_mm_blendv_ps(V_T(2),V_T(3),b3),b4));
#undef V_T
  const __m128 base=_mm_or_ps(VF(_mm_andnot_si128(_mm_set1_epi32(0x3FF),fr)),one);
  const __m128 st=_mm_mul_ps(_mm_cvtepi32_ps(_mm_and_si128(fr,_mm_set1_epi32(0x3FF))),_mm_cvtepi32_ps(_mm_and_si128(a,_mm_set1_epi32(0x7FFFF))));
  const __m128i r=_mm_add_epi32(VB(_mm_fnmadd_ps(st,_mm_set1_ps(1.0f/4294967296.0f),base)),_mm_sub_epi32(_mm_set1_epi32(126<<23),e));
  return _mm_or_si128(_mm_blendv_epi8(r,_mm_set1_epi32(0x7F7FFFFF),_mm_cmpeq_epi32(e,_mm_setzero_si128())),_mm_and_si128(a,_mm_set1_epi32((int)0x80000000u))); }
/* a, b: the bytes taken from each source; s: from both when they are the same register; k: the constant
 * bytes 0xFF and 0x80. v_shufz and v_shufsz leave k out: only for a control without such bytes (v_nok). */
typedef struct { __m128i a,b,s,k; } v_shuf;
static inline v_shuf v_prep(__m128i C){ v_shuf p; const __m128i z=_mm_set1_epi8((char)0x80),idx=_mm_and_si128(_mm_xor_si128(C,_mm_set1_epi8(3)),_mm_set1_epi8(0x0F));
  const __m128i sp=_mm_cmpgt_epi8(_mm_setzero_si128(),C),fb=_mm_cmpeq_epi8(_mm_and_si128(C,_mm_set1_epi8(0x10)),_mm_set1_epi8(0x10));
  p.a=_mm_or_si128(idx,_mm_and_si128(_mm_or_si128(sp,fb),z)); p.b=_mm_or_si128(idx,_mm_and_si128(_mm_or_si128(sp,_mm_xor_si128(fb,_mm_set1_epi8(-1))),z));
  p.s=_mm_or_si128(idx,_mm_and_si128(sp,z)); u128 o; memset(&o,0,16); p.k=v_in(spu_shufb(o,o,v_out(C))); return p; }
#define v_shufp(x,y,p) _mm_or_si128(_mm_or_si128(_mm_shuffle_epi8(x,(p).a),_mm_shuffle_epi8(y,(p).b)),(p).k)
#define v_shufz(x,y,p) _mm_or_si128(_mm_shuffle_epi8(x,(p).a),_mm_shuffle_epi8(y,(p).b))
#define v_shufs(x,p) _mm_or_si128(_mm_shuffle_epi8(x,(p).s),(p).k)
#define v_shufsz(x,p) _mm_shuffle_epi8(x,(p).s)
#define v_nok(p) _mm_testz_si128((p).k,(p).k)
VI v_shufb(__m128i a,__m128i b,__m128i c){ return v_in(spu_shufb(v_out(a),v_out(b),v_out(c))); }
#define V_SW _mm_setr_epi8(3,2,1,0,7,6,5,4,11,10,9,8,15,14,13,12)
#define v_rd(a) _mm_shuffle_epi8(_mm_loadu_si128((const __m128i*)(ls+((uint32_t)(a)&(SPU_LS_MASK&~15u)))),V_SW)
#define v_wr(a,x) _mm_storeu_si128((__m128i*)(ls+((uint32_t)(a)&(SPU_LS_MASK&~15u))),_mm_shuffle_epi8(x,V_SW))
#define W0(x) ((uint32_t)_mm_cvtsi128_si32(x))
/* The same operations for two passes of a loop at once: the low half belongs to the first pass, the
 * high half to the second. Every one works within its half, so each is its v_ form twice. */
#define V2I static inline __attribute__((always_inline)) __m256i
#define VF2(x) _mm256_castsi256_ps(x)
#define VB2(x) _mm256_castps_si256(x)
#define v2_all(x) _mm256_broadcastsi128_si256(x)
#define v2_two(a,b) _mm256_inserti128_si256(_mm256_castsi128_si256(a),b,1)
#define v2_0(x) _mm256_castsi256_si128(x)
#define v2_1(x) _mm256_extracti128_si256(x,1)
#define v2_prev(before,now) _mm256_permute2x128_si256(before,now,0x21)   /* what the pass before each one left */
V2I v2_fma(__m256i a,__m256i b,__m256i c){ return VB2(_mm256_fmadd_ps(VF2(a),VF2(b),VF2(c))); }
V2I v2_fms(__m256i a,__m256i b,__m256i c){ return VB2(_mm256_fmsub_ps(VF2(a),VF2(b),VF2(c))); }
V2I v2_fnms(__m256i a,__m256i b,__m256i c){ return VB2(_mm256_fnmadd_ps(VF2(a),VF2(b),VF2(c))); }
V2I v2_fm(__m256i a,__m256i b){ return VB2(_mm256_mul_ps(VF2(a),VF2(b))); }
V2I v2_fa(__m256i a,__m256i b){ return VB2(_mm256_add_ps(VF2(a),VF2(b))); }
V2I v2_fs(__m256i a,__m256i b){ return VB2(_mm256_sub_ps(VF2(a),VF2(b))); }
V2I v2_a(__m256i a,__m256i b){ return _mm256_add_epi32(a,b); }
V2I v2_ai(__m256i a,int i){ return _mm256_add_epi32(a,_mm256_set1_epi32(i)); }
V2I v2_ah(__m256i a,__m256i b){ return _mm256_add_epi16(a,b); }
V2I v2_sfh(__m256i a,__m256i b){ return _mm256_sub_epi16(b,a); }
V2I v2_avgb(__m256i a,__m256i b){ return _mm256_avg_epu8(a,b); }
V2I v2_absdb(__m256i a,__m256i b){ return _mm256_sub_epi8(_mm256_max_epu8(a,b),_mm256_min_epu8(a,b)); }
V2I v2_clgt(__m256i a,__m256i b){ return _mm256_xor_si256(_mm256_cmpeq_epi32(_mm256_max_epu32(a,b),b),_mm256_set1_epi32(-1)); }
V2I v2_clgth(__m256i a,__m256i b){ return _mm256_xor_si256(_mm256_cmpeq_epi16(_mm256_max_epu16(a,b),b),_mm256_set1_epi32(-1)); }
V2I v2_selb(__m256i a,__m256i b,__m256i c){ return _mm256_or_si256(_mm256_andnot_si256(c,a),_mm256_and_si256(b,c)); }
V2I v2_sumb(__m256i a,__m256i b){ const __m256i o8=_mm256_set1_epi8(1),o16=_mm256_set1_epi16(1);
  return _mm256_or_si256(_mm256_madd_epi16(_mm256_maddubs_epi16(a,o8),o16),_mm256_slli_epi32(_mm256_madd_epi16(_mm256_maddubs_epi16(b,o8),o16),16)); }
V2I v2_gb(__m256i a){ static const uint8_t rev[16]={0,8,4,12,2,10,6,14,1,9,5,13,3,11,7,15};
  const int m=_mm256_movemask_ps(VF2(_mm256_slli_epi32(a,31))); return v2_two(_mm_cvtsi32_si128(rev[m&15]),_mm_cvtsi32_si128(rev[m>>4])); }
#define v2_rotqbii(a,n) ((n)&7 ? _mm256_or_si256(_mm256_slli_epi32(a,(n)&7),_mm256_srli_epi32(_mm256_shuffle_epi32(a,0x39),32-((n)&7))) : (a))
#define v2_shlqbii(a,n) ((n)&7 ? _mm256_or_si256(_mm256_slli_epi32(a,(n)&7),_mm256_srli_epi32(_mm256_srli_si256(a,4),32-((n)&7))) : (a))
#define V_RB(p,n) ((((((p)^3)+(n))&15))^3)
#define v2_rotqbyi(a,n) _mm256_shuffle_epi8(a,v2_all(_mm_setr_epi8(V_RB(0,n),V_RB(1,n),V_RB(2,n),V_RB(3,n),V_RB(4,n),V_RB(5,n),V_RB(6,n),V_RB(7,n), \
  V_RB(8,n),V_RB(9,n),V_RB(10,n),V_RB(11,n),V_RB(12,n),V_RB(13,n),V_RB(14,n),V_RB(15,n))))
V2I v2_cuflt(__m256i v,int i8){ const float sc=spu__pow2f(i8-155);
  return VB2(_mm256_fmadd_ps(_mm256_cvtepi32_ps(_mm256_srli_epi32(v,16)),_mm256_set1_ps(65536.0f*sc),
                         _mm256_mul_ps(_mm256_cvtepi32_ps(_mm256_blend_epi16(v,_mm256_setzero_si256(),0xAA)),_mm256_set1_ps(sc)))); }
V2I v2_cfltu(__m256i a,int i8){ const __m256 t31=_mm256_set1_ps(2147483648.0f);
  const __m256 s=_mm256_max_ps(_mm256_mul_ps(VF2(a),_mm256_set1_ps(spu__pow2f(173-i8))),_mm256_setzero_ps());
  const __m256 big=_mm256_cmp_ps(s,t31,_CMP_GE_OS),sat=_mm256_cmp_ps(s,_mm256_set1_ps(4294967296.0f),_CMP_GE_OS);
  __m256i v=_mm256_cvttps_epi32(_mm256_sub_ps(s,_mm256_and_ps(big,t31)));
  v=_mm256_xor_si256(v,_mm256_slli_epi32(VB2(big),31)); return _mm256_or_si256(v,VB2(sat)); }
V2I v2_clamp(__m256i a,int i8,int k8){ const float sc=spu__pow2f(k8-155);
  const __m256 s=_mm256_max_ps(_mm256_mul_ps(VF2(a),_mm256_set1_ps(spu__pow2f(173-i8))),_mm256_setzero_ps());
  return VB2(_mm256_min_ps(_mm256_mul_ps(_mm256_floor_ps(s),_mm256_set1_ps(sc)),_mm256_set1_ps(4294967296.0f*sc))); }
V2I v2_frest(__m256i v){ const __m256i sign=_mm256_and_si256(v,_mm256_set1_epi32((int)0x80000000u)),ex=_mm256_and_si256(_mm256_srli_epi32(v,23),_mm256_set1_epi32(0xFF));
  const __m256i d=_mm256_max_epi32(_mm256_sub_epi32(_mm256_set1_epi32(253),ex),_mm256_setzero_si256());
  const __m256i ix=_mm256_srli_epi32(v,18); const __m256i* const t=(const __m256i*)spu_frest_fraction_lut;
#define V_T(n) VF2(_mm256_permutevar8x32_epi32(_mm256_loadu_si256(t+n),ix))
  const __m256 b3=VF2(_mm256_slli_epi32(v,10)),b4=VF2(_mm256_slli_epi32(v,9));
  const __m256i fr=VB2(_mm256_blendv_ps(_mm256_blendv_ps(V_T(0),V_T(1),b3),_mm256_blendv_ps(V_T(2),V_T(3),b3),b4));
#undef V_T
  return _mm256_or_si256(sign,_mm256_blendv_epi8(_mm256_or_si256(_mm256_slli_epi32(d,23),fr),_mm256_set1_epi32(0x7FFFFFFF),_mm256_cmpeq_epi32(ex,_mm256_setzero_si256()))); }
static __attribute__((noinline,cold,target("avx2,fma"))) void v2_fi_slow(__m256i* r,const __m256i* a,const __m256i* b){ *r=v2_two(v_fi(v2_0(*a),v2_0(*b)),v_fi(v2_1(*a),v2_1(*b))); }
V2I v2_fi(__m256i a,__m256i b){ const __m256i ex=_mm256_and_si256(_mm256_srli_epi32(b,23),_mm256_set1_epi32(0xFF));
  if(__builtin_expect(_mm256_movemask_epi8(_mm256_cmpgt_epi32(_mm256_set1_epi32(14),ex)),0)) { __m256i r; v2_fi_slow(&r,&a,&b); return r; }
  const __m256 base=VF2(_mm256_and_si256(b,_mm256_set1_epi32((int)0xFFFFFC00u))),scale=VF2(_mm256_slli_epi32(_mm256_sub_epi32(ex,_mm256_set1_epi32(13)),23));
  __m256 st=_mm256_mul_ps(_mm256_cvtepi32_ps(_mm256_and_si256(b,_mm256_set1_epi32(0x3FF))),scale);
  st=_mm256_xor_ps(st,_mm256_and_ps(_mm256_cmp_ps(base,_mm256_setzero_ps(),_CMP_LT_OS),_mm256_set1_ps(-0.0f)));
  const __m256 y=_mm256_mul_ps(_mm256_cvtepi32_ps(_mm256_and_si256(a,_mm256_set1_epi32(0x7FFFF))),_mm256_set1_ps(1.0f/524288.0f));
  const __m256i r=VB2(_mm256_sub_ps(base,_mm256_mul_ps(st,y))),s=_mm256_set1_epi32((int)0x80000000u);
  return _mm256_or_si256(_mm256_and_si256(r,s),_mm256_min_epu32(_mm256_andnot_si256(s,r),_mm256_set1_epi32(0x7F7FFFFF))); }
static __attribute__((noinline,cold,target("avx2,fma"))) void v2_rfi_slow(__m256i* r,const __m256i* a){ *r=v2_two(v_fi(v2_0(*a),v_frest(v2_0(*a))),v_fi(v2_1(*a),v_frest(v2_1(*a)))); }
V2I v2_rfi(__m256i a){ const __m256i em=_mm256_set1_epi32(0x7F800000),e=_mm256_and_si256(a,em);
  if(__builtin_expect(_mm256_movemask_epi8(_mm256_cmpgt_epi32(e,_mm256_set1_epi32(220<<23))),0)) { __m256i r; v2_rfi_slow(&r,&a); return r; }
  const __m256i ix=_mm256_srli_epi32(a,18); const __m256i* const t=(const __m256i*)spu_frest_fraction_lut;
#define V_T(n) VF2(_mm256_permutevar8x32_epi32(_mm256_loadu_si256(t+n),ix))
  const __m256 b3=VF2(_mm256_slli_epi32(a,10)),b4=VF2(_mm256_slli_epi32(a,9)),one=_mm256_set1_ps(1.0f);
  const __m256i fr=VB2(_mm256_blendv_ps(_mm256_blendv_ps(V_T(0),V_T(1),b3),_mm256_blendv_ps(V_T(2),V_T(3),b3),b4));
#undef V_T
  const __m256 base=_mm256_or_ps(VF2(_mm256_andnot_si256(_mm256_set1_epi32(0x3FF),fr)),one);
  const __m256 st=_mm256_mul_ps(_mm256_cvtepi32_ps(_mm256_and_si256(fr,_mm256_set1_epi32(0x3FF))),_mm256_cvtepi32_ps(_mm256_and_si256(a,_mm256_set1_epi32(0x7FFFF))));
  const __m256i r=_mm256_add_epi32(VB2(_mm256_fnmadd_ps(st,_mm256_set1_ps(1.0f/4294967296.0f),base)),_mm256_sub_epi32(_mm256_set1_epi32(126<<23),e));
  return _mm256_or_si256(_mm256_blendv_epi8(r,_mm256_set1_epi32(0x7F7FFFFF),_mm256_cmpeq_epi32(e,_mm256_setzero_si256())),_mm256_and_si256(a,_mm256_set1_epi32((int)0x80000000u))); }
typedef struct { __m256i a,b,s,k; } v2_shuf;
static inline v2_shuf v2_prep(v_shuf p){ v2_shuf q; q.a=v2_all(p.a); q.b=v2_all(p.b); q.s=v2_all(p.s); q.k=v2_all(p.k); return q; }
#define v2_shufp(x,y,p) _mm256_or_si256(_mm256_or_si256(_mm256_shuffle_epi8(x,(p).a),_mm256_shuffle_epi8(y,(p).b)),(p).k)
#define v2_shufz(x,y,p) _mm256_or_si256(_mm256_shuffle_epi8(x,(p).a),_mm256_shuffle_epi8(y,(p).b))
#define v2_shufs(x,p) _mm256_or_si256(_mm256_shuffle_epi8(x,(p).s),(p).k)
#define v2_shufsz(x,p) _mm256_shuffle_epi8(x,(p).s)
V2I v2_shufb(__m256i a,__m256i b,__m256i c){ const __m256i ix=_mm256_xor_si256(c,_mm256_set1_epi8(3));
  const __m256i sp=v2_all(_mm_setr_epi8(0,0,0,0,0,0,0,0,0,0,0,0,(char)0xFF,(char)0xFF,(char)0x80,(char)0x80));
  const __m256i r=_mm256_blendv_epi8(_mm256_shuffle_epi8(a,ix),_mm256_shuffle_epi8(b,ix),_mm256_slli_epi16(c,3));
  return _mm256_blendv_epi8(r,_mm256_shuffle_epi8(sp,_mm256_and_si256(_mm256_srli_epi16(c,4),_mm256_set1_epi8(0x0F))),c); }
#define V_AT(a) ((uint32_t)(a)&(SPU_LS_MASK&~15u))
#define v2_rd(a0,a1) _mm256_shuffle_epi8(v2_two(_mm_loadu_si128((const __m128i*)(ls+V_AT(a0))),_mm_loadu_si128((const __m128i*)(ls+V_AT(a1)))),v2_all(V_SW))
#define v2_rd2(a) _mm256_shuffle_epi8(_mm256_loadu_si256((const __m256i*)(ls+V_AT(a))),v2_all(V_SW))   /* a and the line after it: v_over */
#define v2_put(a,x) _mm256_storeu_si256((__m256i*)(ls+V_AT(a)),x)
#define v2_sw(x) _mm256_shuffle_epi8(x,v2_all(V_SW))
/* The 16 lines from address a as controls for v2_shuft; 0 if one holds a constant byte (0x80 and up). Without those
 * the two sources and a bit saying which are all there is to a shuffle. */
static inline int v_table(const uint8_t* ls,uint32_t a,__m128i t[16]){ __m128i any=_mm_setzero_si128();
  for(uint32_t i=0;i<16;i++){ const __m128i c=v_rd(a+16*i); any=_mm_or_si128(any,c); t[i]=_mm_xor_si128(c,_mm_set1_epi8(3)); } return !_mm_movemask_epi8(any); }
#define v2_shuft(a,b,c) _mm256_blendv_epi8(_mm256_shuffle_epi8(a,c),_mm256_shuffle_epi8(b,c),_mm256_slli_epi16(c,3))
/* the larger word 0 of the two halves */
static inline uint32_t v2_most(__m256i m){ return W0(_mm_max_epu32(v2_0(m),v2_1(m))); }
/* w, r: a write's and a read's address in one pass, both 16 further every pass. Does the read hit, up to
 * `passes` passes later, what the write wrote? */
static inline int v_ahead(uint32_t w,uint32_t r,uint32_t passes){ const uint32_t d=(V_AT(w)-V_AT(r))&SPU_LS_MASK; return d<=16*passes; }
/* do two writes, a pass apart, go to the same line? */
static inline int v_next(uint32_t w,uint32_t x){ const uint32_t d=(V_AT(w)-V_AT(x)+16)&SPU_LS_MASK; return d==0||d==32; }
/* do `bytes` from a run over the end of local store? */
static inline int v_over(uint32_t a,uint32_t bytes){ return bytes>SPU_LS_SIZE||V_AT(a)>SPU_LS_SIZE-bytes; }
/* a write over `bytes` from w: can it touch a table read at t to t + most? One line of 16 spare on each side */
static inline int v_within(uint32_t w,uint32_t bytes,uint32_t t,uint32_t most){ const uint32_t d=(V_AT(t)-V_AT(w)+16)&SPU_LS_MASK,e=(V_AT(w)-V_AT(t)+16)&SPU_LS_MASK;
  return most>=SPU_LS_SIZE/2||bytes>=SPU_LS_SIZE/2||d<bytes+48||e<most+48; }
#define v_put(a,x) _mm_storeu_si128((__m128i*)(ls+V_AT(a)),x)
#pragma clang attribute pop
#endif
