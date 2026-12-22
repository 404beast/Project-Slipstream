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
#pragma clang attribute pop
#endif
