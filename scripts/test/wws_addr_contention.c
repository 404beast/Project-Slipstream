/* Does checking a job list's address hold up threads that map and unmap memory?
 * (wws_addr_contention.py). wws_addr_ok is cut out of cellSpurs.c unchanged. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <windows.h>
typedef uint8_t u8; typedef uint32_t u32;
static uint8_t* vm_base;
uint8_t g_vm_page_bitmap[65536 / 8];
#include "addr.inc"

static volatile LONG stop;
static volatile LONGLONG checks;
static double now(void) { LARGE_INTEGER f, c; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&c); return (double)c.QuadPart * 1000.0 / (double)f.QuadPart; }
/* Gives up after 20 s: one map can wait for longer than that behind the old check. */
static DWORD WINAPI checker(LPVOID p) { (void)p; const double t = now(); while (!stop && now() - t < 20000) { wws_addr_ok(0x41681E00u, 0x80); InterlockedIncrement64(&checks); } return 0; }
/* Up to 400 rounds or 20 s; returns how many were done. */
static int remap(double* avg, double* worst)
{
    double sum = 0, top = 0; int i = 0;
    for (; i < 400 && sum < 20000; i++) {
        uint8_t* at = vm_base + 0x46D00000u;
        const double t = now();
        VirtualAlloc(at, 0x100000, MEM_COMMIT, PAGE_READWRITE); at[0] = 1;
        VirtualFree(at, 0x100000, MEM_DECOMMIT);
        const double d = now() - t; sum += d; if (d > top) top = d;
    }
    *avg = sum / i; *worst = top;
    return i;
}
int main(void)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    vm_base = VirtualAlloc(NULL, 0x100000000ull, MEM_RESERVE | MEM_WRITE_WATCH, PAGE_NOACCESS);
    if (!vm_base || !VirtualAlloc(vm_base + 0x40000000u, 0x6000000, MEM_COMMIT, PAGE_READWRITE)) return 2;
    memset(vm_base + 0x40000000u, 1, 0x6000000);
    int bad = 0;
    if (!wws_addr_ok(0x41681E00u, 0x80)) { puts("FAIL: a committed address is refused"); bad = 1; }
    if (wws_addr_ok(0x48000000u, 16) || wws_addr_ok(0x45FFFFF8u, 16)) { puts("FAIL: an absent page is accepted"); bad = 1; }
    MEMORY_BASIC_INFORMATION m;
    if (!VirtualQuery(vm_base + 0x48000000u, &m, sizeof m) || m.State == MEM_COMMIT) { puts("FAIL: the check committed a page"); bad = 1; }
    const double t = now(); for (int i = 0; i < 300; i++) wws_addr_ok(0x41681E00u, 0x80);
    const double us = (now() - t) * 1000.0 / 300;
    double a0, w0, a1, w1; const int n0 = remap(&a0, &w0);
    printf("one check %.1f us; map+unmap of 1 MB alone: %d rounds, %.2f ms each (worst %.1f)\n", us, n0, a0, w0);
    HANDLE th = CreateThread(NULL, 0, checker, NULL, 0, NULL); Sleep(50);
    const int n1 = remap(&a1, &w1); stop = 1; WaitForSingleObject(th, INFINITE);
    printf("while checking: %d rounds, %.2f ms each (worst %.1f)\n", n1, a1, w1);
    if (n1 < 400 || w1 > 1000) { puts("FAIL: mapping is held up"); bad = 1; }
    if (us > 20) { puts("FAIL: the check is slow"); bad = 1; }
    puts(bad ? "FAIL" : "PASS");
    return bad;
}
