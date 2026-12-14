/* A title's pager swaps a page while other threads read it (paged_block_race.py).
 *
 * The pager fills a block at a staging address, unmaps it there and maps it at
 * the address everyone reads, then takes it out again the same way. A reader
 * must find either a complete page or a fault, never zeros. Uses the runtime's
 * vm_paged.h; /DBEFORE_FIX maps by committing and copying, as the runtime did. */
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "vm_paged.h"

#define PAGE_EA    0x6FFD0000u
#define STAGE_EA   0x6FFE0000u
#define SIZE       0x10000u
#define ROUNDS     20000
#define READERS    4

static uint8_t* base;
static volatile LONG stop, zeros, good, faults, odd;
static volatile LONG mapped;          /* 1 while the page is meant to be in */
static DWORD fault_slot;

static LONG CALLBACK on_fault(EXCEPTION_POINTERS* ep)
{
    const EXCEPTION_RECORD* r = ep->ExceptionRecord;
    if (r->ExceptionCode != EXCEPTION_ACCESS_VIOLATION) return EXCEPTION_CONTINUE_SEARCH;
    uintptr_t at = (uintptr_t)r->ExceptionInformation[1];
    if (at < (uintptr_t)base + PAGE_EA || at >= (uintptr_t)base + PAGE_EA + SIZE) return EXCEPTION_CONTINUE_SEARCH;
    if (stop) ExitThread(0);
    InterlockedIncrement(&faults);
    SwitchToThread();
    return EXCEPTION_CONTINUE_EXECUTION;
}

static DWORD WINAPI reader(LPVOID arg)
{
    unsigned x = (unsigned)(uintptr_t)arg * 7919u + 1u;
    while (!stop) {
        x = x * 1103515245u + 12345u;
        uint32_t v = *(volatile uint32_t*)(base + PAGE_EA + ((x >> 8) & 0xFFFCu));
        if (v == 0) InterlockedIncrement(&zeros);
        else if ((v >> 16) == 0xB10C) InterlockedIncrement(&good);
        else InterlockedIncrement(&odd);
    }
    return 0;
}

#ifdef BEFORE_FIX
static uint8_t* saved;
static void map_at(uint32_t ea)   { VirtualAlloc(base + ea, SIZE, MEM_COMMIT, PAGE_READWRITE);
                                    if (saved) { memcpy(base + ea, saved, SIZE); free(saved); saved = NULL; }
                                    else memset(base + ea, 0, SIZE); }
static void unmap_at(uint32_t ea) { saved = (uint8_t*)malloc(SIZE); memcpy(saved, base + ea, SIZE);
                                    memset(base + ea, 0, SIZE); VirtualFree(base + ea, SIZE, MEM_DECOMMIT); }
static void block_new(void)  { free(saved); saved = NULL; }
static void block_free(void) { free(saved); saved = NULL; }
static int reserve(void) { base = (uint8_t*)VirtualAlloc(NULL, (SIZE_T)1 << 32, MEM_RESERVE, PAGE_NOACCESS); return base != NULL; }
#else
static HANDLE section;
static void map_at(uint32_t ea)   { if (!vm_paged_map(base, ea, SIZE, section)) { printf("FAIL: map\n"); exit(1); } }
static void unmap_at(uint32_t ea) { vm_paged_unmap(base, ea, SIZE); }
static void block_new(void)  { section = CreateFileMappingW(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, SIZE, NULL); }
static void block_free(void) { CloseHandle(section); }
static int reserve(void)
{
    uint8_t* p = (uint8_t*)VirtualAlloc(NULL, (SIZE_T)2 << 32, MEM_RESERVE, PAGE_NOACCESS);
    uint8_t* at = (uint8_t*)(((uintptr_t)p + 0xFFFFFFFFull) & ~(uintptr_t)0xFFFFFFFFull);
    VirtualFree(p, 0, MEM_RELEASE);
    _putenv("PS3_VM_PAGED_AREAS=30000000,60000000");
    if (vm_paged_areas_wanted() != 0x48u) { printf("FAIL: area list\n"); exit(1); }
    if (!vm_paged_reserve(at, vm_paged_areas_wanted(), MEM_WRITE_WATCH)) { printf("FAIL: reserve (%lu)\n", GetLastError()); return 0; }
    base = at;
    /* The rest behaves like one ordinary reservation with write tracking. */
    static const uint32_t ordinary[] = { 0x00010000u, 0x2FFF0000u, 0x40000000u, 0x5FFF0000u, 0x70000000u, 0xD0000000u, 0xFFFF0000u };
    for (int i = 0; i < 7; i++) {
        PVOID hit[16]; ULONG_PTR n = 16; DWORD gran = 0;
        if (!VirtualAlloc(base + ordinary[i], SIZE, MEM_COMMIT, PAGE_READWRITE)) { printf("FAIL: commit 0x%08X\n", ordinary[i]); return 0; }
        base[ordinary[i] + 0x3000] = 1;
        if (GetWriteWatch(WRITE_WATCH_FLAG_RESET, base + ordinary[i], SIZE, hit, &n, &gran) || n != 1 ||
            hit[0] != base + ordinary[i] + 0x3000) { printf("FAIL: write watch 0x%08X\n", ordinary[i]); return 0; }
    }
    /* Nothing else can put a page into a paged area. */
    if (VirtualAlloc(base + PAGE_EA, SIZE, MEM_COMMIT, PAGE_READWRITE)) { printf("FAIL: a plain commit took a paged address\n"); return 0; }
    /* Blocks larger than one unit, next to each other, remapped in another shape. */
    for (int round = 0; round < 3; round++) {
        HANDLE a = CreateFileMappingW(INVALID_HANDLE_VALUE, NULL, PAGE_READWRITE, 0, 0x100000, NULL);
        if (!vm_paged_map(base, 0x30000000u + round * SIZE, 0x100000, a)) return 0;
        base[0x30000000u + round * SIZE + 0xFFFFF] = 7;
        vm_paged_unmap(base, 0x30000000u + round * SIZE, 0x100000);
        if (!vm_paged_map(base, 0x3FF00000u, 0x100000, a) || base[0x3FFFFFFFu] != 7) { printf("FAIL: contents lost\n"); return 0; }
        vm_paged_unmap(base, 0x3FF00000u, 0x100000);
        CloseHandle(a);
    }
    return 1;
}
#endif

int main(void)
{
    if (!reserve()) return 1;
    AddVectoredExceptionHandler(1, on_fault);
    HANDLE t[READERS];
    for (int i = 0; i < READERS; i++) t[i] = CreateThread(NULL, 0, reader, (LPVOID)(uintptr_t)(i + 1), 0, NULL);
    LARGE_INTEGER f, a, b; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a);
    for (uint32_t r = 0; r < ROUNDS; r++) {
        block_new();
        map_at(STAGE_EA);
        for (uint32_t o = 0; o < SIZE; o += 4) *(uint32_t*)(base + STAGE_EA + o) = 0xB10C0000u | (r & 0xFFFFu);
        unmap_at(STAGE_EA);
        map_at(PAGE_EA);
        for (int k = 0; k < 2000; k++) YieldProcessor();
        unmap_at(PAGE_EA);
        map_at(STAGE_EA);
        for (uint32_t o = 0; o < SIZE; o += 4)
            if (*(uint32_t*)(base + STAGE_EA + o) != (0xB10C0000u | (r & 0xFFFFu))) { printf("FAIL: round %u lost its contents\n", r); return 1; }
        unmap_at(STAGE_EA);
        block_free();
    }
    QueryPerformanceCounter(&b);
    stop = 1;
    WaitForMultipleObjects(READERS, t, TRUE, 5000);
    printf("%s: %d swaps, reads: %ld complete, %ld zero, %ld other, %ld faults, %.1f us per swap\n",
           zeros || odd || !good ? "FAIL" : "PASS", ROUNDS, good, zeros, odd, faults,
           (double)(b.QuadPart - a.QuadPart) * 1e6 / f.QuadPart / ROUNDS);
    return zeros || odd || !good;
}
