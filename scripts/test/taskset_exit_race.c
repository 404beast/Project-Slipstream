/* Tasks created four at a time while earlier ones exit (a movie picture).
 * Built by taskset_exit_race.py around the production code in block.inc.
 * Checks: nothing hangs, and every task is started exactly once. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

uint8_t* vm_base;
uint32_t g_ydkj_real_taskset_ea, g_ydkj_real_taskid;
static uint32_t vm_read32(uint32_t a) { uint32_t v; memcpy(&v, vm_base + a, 4); return _byteswap_ulong(v); }
static void vm_write32(uint32_t a, uint32_t v) { v = _byteswap_ulong(v); memcpy(vm_base + a, &v, 4); }
static void vm_write64(uint32_t a, uint64_t v) { vm_write32(a, (uint32_t)(v >> 32)); vm_write32(a + 4, (uint32_t)v); }
static size_t spu_elf_image_size(const uint8_t* p, size_t n) { (void)p; (void)n; return 64; }

/* Same steps as the runtime's spurs_taskset_add_task: info, enabled, ready. */
static void set_bit(uint32_t ea, uint32_t t) { ea += t / 32 * 4; vm_write32(ea, vm_read32(ea) | (0x80000000u >> (t % 32))); }
void spurs_taskset_add_task(uint32_t ts, uint32_t t, uint64_t elf, uint64_t ctx,
                            const uint32_t* arg, const uint32_t* lsp)
{
    (void)arg; (void)lsp;
    vm_write64(ts + 0x80 + 0x30 * t + 0x10, elf);
    vm_write64(ts + 0x80 + 0x30 * t + 0x18, ctx);
    set_bit(ts + 0x30, t); YieldProcessor(); set_bit(ts + 0x10, t);
}
int spu_workload_dispatch_async(const uint8_t* image, uint32_t size, uint32_t args);
#include "block.inc"

#define TS 0x1000u
#define ELF 0x8000u
static volatile LONG s_started[128], s_failed, s_round;
static DWORD WINAPI task(LPVOID p)
{
    uint32_t t = (uint32_t)(uintptr_t)p;
    spu_taskset_mark(TS, t, 1);
    for (int n = (int)(__rdtsc() >> 4 & 2047); n > 0; n--) YieldProcessor();
    spu_taskset_task_exited(TS, t);
    return 0;
}
static int start_task(uint32_t ts, uint32_t t)
{
    spu_taskset_mark(ts, t, 1);              /* SPURS_TASK_MARK_EARLY */
    InterlockedIncrement(&s_started[t]);
    return QueueUserWorkItem(task, (PVOID)(uintptr_t)t, WT_EXECUTELONGFUNCTION);
}
int spu_workload_dispatch_async(const uint8_t* image, uint32_t size, uint32_t args)
{ (void)image; (void)size; (void)args; return start_task(g_ydkj_real_taskset_ea, g_ydkj_real_taskid); }
#ifndef BEFORE_FIX
static int spu_dispatch_async_for(const uint8_t* image, uint32_t size, uint32_t args, uint32_t ts, uint32_t t)
{ (void)image; (void)size; (void)args; return start_task(ts, t); }
#endif

static DWORD WINAPI watchdog(LPVOID p)
{
    (void)p;
    for (LONG last = -1;;) {
        Sleep(5000);
        if (s_round == last) { printf("FAIL: stuck at round %ld\n", last); fflush(stdout); ExitProcess(1); }
        last = s_round;
    }
}
int main(void)
{
    vm_base = (uint8_t*)calloc(1, 0x10000);
    freopen("NUL", "w", stderr);
    CreateThread(NULL, 0, watchdog, NULL, 0, NULL);
    for (int r = 0; r < 60000; r++) {
        InterlockedIncrement(&s_round);
        for (uint32_t t = 0; t < 4; t++) s_started[t] = 0;
        for (uint32_t t = 0; t < 4; t++) {
            uint32_t id = 0;
            while (vm_base[TS + 0x30] & (0x80u >> id)) id++;   /* first free id, as CreateTask */
            if (id != t && id > 3) { printf("FAIL: round %d: id %u\n", r, id); return 1; }
#ifdef BEFORE_FIX
            spurs_taskset_add_task(TS, id, ELF, 0, NULL, NULL);
#else
            spu_taskset_task_add(TS, id, ELF, 0, NULL, NULL);
#endif
            g_ydkj_real_taskset_ea = TS; g_ydkj_real_taskid = id;
            spu_workload_dispatch_async(vm_base + ELF, 64, 0);
        }
        for (uint32_t t = 0; t < 4; t++)
            while (*(volatile uint8_t*)(vm_base + TS + 0x30) & (0x80u >> t)) YieldProcessor();
        LONG n = 0;
        for (uint32_t t = 0; t < 4; t++) n += s_started[t];
        if (n != 4) { printf("FAIL: round %d: %ld starts for 4 tasks\n", r, n); return 1; }
    }
    printf("PASS: 60000 rounds of 4 tasks, each started once\n");
    return 0;
}
