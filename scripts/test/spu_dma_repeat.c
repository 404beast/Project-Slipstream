/* Test for the repeated-transfer watchdog in the runtime's mfc_do_transfer.
 * The block under test (watchdog.inc) is cut from runtime/spu/spu_dma.h by
 * spu_dma_repeat.py. Game-free. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include "spu_context.h"
#include "spu_dma.h"

uint8_t* vm_base;
uint8_t g_vm_page_bitmap[65536 / 8];   /* only the halt dump reads it */
static spu_context g_spu;
static int g_halts;
void spu_halt(spu_context* ctx) { (void)ctx; g_halts++; }

static void transfer(uint32_t cmd, uint32_t lsa, uint64_t ea, uint32_t size)
{
    spu_context* spu = &g_spu;
#include "watchdog.inc"
}

static int g_fail;
static void check(int ok, const char* what)
{
    printf("%s: %s\n", ok ? "ok  " : "FAIL", what);
    if (!ok) g_fail = 1;
}

int main(void)
{
    /* A job polls the RSX's label, sees it set, and clears it from the same
     * buffer. (Gran Turismo 6, first drive.) */
    for (int i = 0; i < 1000; i++) transfer(MFC_GET_CMD, 0x1000, 0x03000530, 4);
    check(g_halts == 0, "1000 polls of one word do not halt the SPU");
    transfer(MFC_PUT_CMD, 0x1000, 0x03000530, 4);
    check(g_halts == 0, "the PUT that ends the wait does not halt it");

    /* The watchdog still does its job. */
    g_halts = 0;
    for (int i = 0; i < 1000; i++) transfer(MFC_PUT_CMD, 0x1000, 0x03000530, 4);
    check(g_halts > 0, "one PUT repeated for ever is halted");
    g_halts = 0;
    for (int i = 0; i < 1000; i++) transfer(MFC_GET_CMD, 0x1000, 0x03000800, 0x400);
    check(g_halts > 0, "one large GET repeated for ever is halted");
    return g_fail;
}
