/* A WWS job list's wait on a flag whose memory was reused (wws_dead_flag.py).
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
#define FLAG 0x40F78u
static int fails;
static void check(const char* what, int ok) { printf("%s %s\n", ok ? "ok  :" : "FAIL:", what); fails += !ok; }
/* One queue: `head` published, every SPU at `at`, entry `at` a command. */
static void list(u32 type, u32 flag_word, u32 at, u32 head)
{
    memset(mem, 0, sizeof mem);
    vm_write32(HD + 0x30, LIST);
    for (u32 q = 0; q < 4; q++) for (u32 k = 0; k < 4; k++) vm_write32(HD + 0x40 + 16 * q + 4 * k, 0xFFFFFFFFu);
    vm_write32(HD + 0x40, head << 16 | at);
    for (u32 q = 1; q < 4; q++) vm_write32(HD + 0x40 + 16 * q, 0);
    vm_write32(LIST + 8 * at, type); vm_write32(LIST + 8 * at + 4, FLAG);
    vm_write32(FLAG, flag_word);
}
#define TARGET(at) vm_read32(LIST + 8 * (at) + 4)

int main(void)
{
    list(2, 0x00010505u, 0, 2);
    check("a live flag is left alone", !wws_dead_flag(5, HD) && !wws_dead_flag(5, HD) && TARGET(0) == FLAG);
    vm_write32(FLAG, 0x00000505u);
    check("a released flag is left to the job manager", !wws_dead_flag(5, HD) && !wws_dead_flag(5, HD) && TARGET(0) == FLAG);
    vm_write32(FLAG, 0x65292429u);
    check("a reused flag is not believed the first time", !wws_dead_flag(5, HD) && TARGET(0) == FLAG);
    check("seen twice, the wait is pointed at a zero word", wws_dead_flag(5, HD) && TARGET(0) == WWS_ZERO_EA && vm_read16(TARGET(0)) == 0);
    check("and only once", !wws_dead_flag(5, HD) && !wws_dead_flag(5, HD));
    list(2, 0x65292429u, 3, 7);
    (void)wws_dead_flag(5, HD); vm_write32(FLAG, 0x00010505u);
    check("a flag that is live again starts over", !wws_dead_flag(5, HD) && TARGET(3) == FLAG);
    vm_write32(FLAG, 0x65292429u); (void)wws_dead_flag(5, HD); vm_write32(HD + 0x40, 7u << 16 | 4u);
    check("nor is a command the list has passed touched", !wws_dead_flag(5, HD) && TARGET(3) == FLAG);
    list(5, 0x65292429u, 0, 2);
    check("type 5 (a GPU report) is left alone", !wws_dead_flag(5, HD) && !wws_dead_flag(5, HD) && TARGET(0) == FLAG);
    list(2, 0x65292429u, 0, 0);
    check("an empty queue is left alone", !wws_dead_flag(5, HD) && !wws_dead_flag(5, HD) && TARGET(0) == FLAG);
    list(2, 0x65292429u, 0, 2); vm_write32(WWS_ZERO_EA, 1);
    check("nothing is changed if the zero word is not zero", !wws_dead_flag(5, HD) && !wws_dead_flag(5, HD) && TARGET(0) == FLAG);
    printf("%s\n", fails ? "FAIL" : "PASS");
    return fails != 0;
}
