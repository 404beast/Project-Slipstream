/* GT6's render bodies: the FMA/AVX2 copies are on without a setting, and stay
 * off with GT6_SPU_FMA=0, on an older CPU, or when the memory is not this
 * title's. Inert entries: no AVX instruction runs here. */
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <intrin.h>
static unsigned caps = (1u << 12) | (1u << 27) | (1u << 28), caps7 = 1u << 5;
static int top_leaf = 13;
static unsigned long long state = 6;
static void test_cpuid(int* out, int leaf, int)
{
    memset(out, 0, 16);
    if (leaf == 0) out[0] = top_leaf;
    if (leaf == 1) out[2] = (int)caps;
    if (leaf == 7) out[1] = (int)caps7;
}
static unsigned long long test_xgetbv(unsigned) { return state; }
#define __cpuidex test_cpuid
#define _xgetbv test_xgetbv
#include "../../src/gt6_audio_native.cpp"
static bool other_title, one_short;
static unsigned char guest[0x1400000];
extern "C" unsigned char* vm_base = guest;
static const struct { uint64_t fp; int id; uint32_t ea, span; const char* name; } bodies[] = {
#define SPU_IMAGE(name, fp, id, ea, span) {fp, id, ea, span, #name},
#define AUDIO_IMAGE(name, fp, id)
#include "gt6_audio_images.inc"
#undef SPU_IMAGE
#undef AUDIO_IMAGE
};
enum { BODIES = sizeof bodies / sizeof bodies[0] };
static int installed[BODIES], hashed;
extern "C" uint64_t spu_workload_fingerprint(const void* p, size_t n)
{
    ++hashed;
    for (const auto& b : bodies)
        if (guest + b.ea == p) { assert(n == b.span); return other_title ? b.fp ^ 1 : b.fp; }
    assert(!"a body that is not listed"); return 0;
}
extern "C" int spu_override_function(int image, uint32_t addr, spu_lifted_fn fn)
{
    for (int i = 0; i < BODIES; i++)
        if (bodies[i].id == image) {
            if (one_short && i == 1 && addr) return 0;
            if (fn) installed[i]++;
            return 1;
        }
    assert(!"an image that is not listed"); return 0;
}
extern "C" spu_lifted_entry_fn spu_workload_find_img(uint64_t, int*) { return nullptr; }
extern "C" void spu_workload_register_img(uint64_t, spu_lifted_entry_fn, int, const char*) { assert(0); }
static void inert(spu_context*) {}
#define SPU_IMAGE(name, fp, id, ea, span) \
    extern "C" void gt6_audio_##name##_spu_recomp_register(void) \
    { gt6_audio_register_function(0x4000, inert); gt6_audio_register_function(0x4100, inert); }
#define AUDIO_IMAGE(name, fp, id)
#include "gt6_audio_images.inc"
static int run(const char* setting)
{
    memset(installed, 0, sizeof installed);
    _putenv_s("GT6_SPU_FMA", setting);     /* "" unsets it */
    gt6_audio_select_native();
    int n = 0;
    for (int v : installed) { assert(v == 0 || v == 2); n += v == 2; }
    return n;
}
int main()
{
    assert(run("") == BODIES);
    assert(run("1") == BODIES);
    hashed = 0; assert(run("0") == 0 && !hashed);
    assert(run(bodies[0].name) == 1 && installed[0] == 2);
    caps = (1u << 27) | (1u << 28); assert(run("") == 0);  caps |= 1u << 12;   /* no FMA */
    caps7 = 0;    assert(run("") == 0);  caps7 = 1u << 5;                       /* no AVX2 */
    top_leaf = 6; assert(run("") == 0);  top_leaf = 13;
    state = 2;    assert(run("") == 0);  state = 6;                             /* Windows keeps no AVX state */
    other_title = true; assert(run("") == 0);  other_title = false;
    one_short = true; assert(run("") == BODIES - 1 && !installed[1]);           /* never half a body */
    printf("%d bodies: on by default, off when they must be\n", (int)BODIES);
}
