/* When a WWS job list starts without a kick (wws_early.py).
 * The functions under test are cut out of the runtime's cellSpurs.c unchanged. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define CELL_SPURS_MAX_WORKLOAD 16
static u8 mem[0x100000];
static u32 vm_read32(u32 a) { return (u32)mem[a] << 24 | (u32)mem[a + 1] << 16 | (u32)mem[a + 2] << 8 | mem[a + 3]; }
static u32 vm_read16(u32 a) { return (u32)mem[a] << 8 | mem[a + 1]; }
static void vm_write32(u32 a, u32 v) { mem[a] = (u8)(v >> 24); mem[a + 1] = (u8)(v >> 16); mem[a + 2] = (u8)(v >> 8); mem[a + 3] = (u8)v; }
static int wws_addr_ok(u32 ea, u32 size) { return ea >= 0x10000 && ea + size <= sizeof mem; }
#include "block.inc"

#define HD 0x20000u
#define LIST 0x30000u
static int fails;
static void check(const char* what, int ok) { printf("%s %s\n", ok ? "ok  :" : "FAIL:", what); fails += !ok; }
/* Queue 0: `head` published, `next` the next command to take, of this type. */
static void list(u32 type, u32 next, u32 head)
{
    memset(mem, 0, sizeof mem);
    vm_write32(HD + 0x30, LIST);
    vm_write32(HD + 0x40, head << 16 | next);
    vm_write32(LIST + 8 * next, type); vm_write32(LIST + 8 * next + 4, 0x40000u);
}
int main(void)
{
    _putenv("SPURS_WWS_EARLY=5");
    list(1, 3, 8);
    check("a published job nobody took starts the list", wws_early(5, HD));
    check("once: lanes that leave it are not sent back at once", !wws_early(5, HD) && !wws_early(5, HD));
    vm_write32(HD + 0x40, 8u << 16 | 4u); vm_write32(LIST + 8 * 4, 1);
    check("the next job starts it again", wws_early(5, HD) && !wws_early(5, HD));
    vm_write32(HD + 0x40, 8u << 16 | 8u);
    check("a list with everything taken does not", !wws_early(5, HD));
    vm_write32(LIST + 8 * 8, 1);
    check("a job written past the head does", wws_early(5, HD) && !wws_early(5, HD));
    vm_write32(LIST + 8 * 8, 0); (void)wws_early(5, HD); vm_write32(LIST + 8 * 9, 1);
    check("but not one behind an empty place", !wws_early(5, HD));
    vm_write32(HD + 0x40, 8u << 16 | 4u);
    check("the same place in a list used again does", wws_early(5, HD));
    s_wws_early_last[5] = 0;
    check("and after a kick", wws_early(5, HD));
    list(5, 3, 3); vm_write32(0x40000u, 0x00010000u);
    check("a wait (type 5) that is not over does not", !wws_early(5, HD) && !wws_early(5, HD));
    vm_write32(0x40000u, 0);
    check("and does once its flag is clear", wws_early(5, HD) && !wws_early(5, HD));
    list(2, 0, 1); vm_write32(0x40000u, 0x00010505u);
    check("the same for type 2, not over", !wws_early(5, HD));
    vm_write32(0x40000u, 0x00000505u);
    check("and over", wws_early(5, HD));
    list(4, 3, 8);
    check("other commands are left to the kick", !wws_early(5, HD));
    list(1, 3, 8);
    check("another workload is left alone", !wws_early(4, HD) && !wws_early(0, HD));
    list(1, 0, 0x1FFF);
    check("a queue not used yet is left alone", !wws_early(5, HD));
    list(1, 0, 4); vm_write32(HD + 0x30, 0x10u);
    check("a list pointer that is no address is left alone", !wws_early(5, HD));
    check("nor a header that is not one", !wws_early(5, 0) && !wws_early(5, HD + 4));
    printf("%s\n", fails ? "FAIL" : "PASS");
    return fails != 0;
}
