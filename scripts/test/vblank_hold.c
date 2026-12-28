/* The refresh clock that waits while drawing is held up (GCM_VBLANK_HOLD). See vblank_hold.py. */
#include <stdio.h>
#include <string.h>
typedef unsigned int u32; typedef long LONG;
#include "block.inc"

static int bad;
static void check(const char* what, u32 got, u32 want)
{
    printf("%-58s %5u%s\n", what, got, got == want ? "" : "  WRONG");
    if (got != want) { printf("  expected %u\n", want); bad = 1; }
}

int main(void)
{
    GcmClock c; u32 r, n, i; LONG drew = 0;

    memset(&c, 0, sizeof c);
    for (n = i = 0; i < 1000; i++) n += gcm_clock_tick(&c, 60, i / 30, 0, &r);
    check("one release every 30 refreshes: all of 1000 count", n, 1000);

    memset(&c, 0, sizeof c);
    for (n = i = 0; i < 160; i++) n += gcm_clock_tick(&c, 60, 0, 0, &r);
    check("held up for 160 refreshes: 60 count", n, 60);
    check("  the next one, after a release, counts", gcm_clock_tick(&c, 60, 1, 0, &r), 1);
    check("  and reports the ones left out", r, 100);
    check("  once", (gcm_clock_tick(&c, 60, 2, 0, &r), r), 0);

    memset(&c, 0, sizeof c);
    for (n = i = 0; i < 5000; i++) n += gcm_clock_tick(&c, 60, 0, 1, &r);
    check("the walker waits for the title: all of 5000 count", n, 5000);

    memset(&c, 0, sizeof c);
    for (n = i = 0; i < 5000; i++) n += gcm_clock_tick(&c, 60, 0, 0, &r);
    check("never goes on: only 1800 of 5000 are left out", n, 3200);

    memset(&c, 0, sizeof c);
    for (n = i = 0; i < 500; i++) n += gcm_clock_tick(&c, 0, 0, 0, &r);
    check("0: off", n, 500);

    /* The title's rule: late by 128 or more (one byte) is taken for "in the future". */
    for (int hold = 0; hold <= 60; hold += 60) {
        u32 worst = 0;
        for (u32 len = 1; len <= 1500; len++) {
            u32 late = 0; memset(&c, 0, sizeof c);
            for (i = 0; i < len; i++) late += gcm_clock_tick(&c, (u32)hold, drew, 0, &r);
            if (late > worst) worst = late;
        }
        check(hold ? "worst lateness, held up for 1 to 1500 refreshes" : "  the same without it", worst, hold ? 60 : 1500);
    }
    puts(bad ? "FAILED" : "PASSED");
    return bad;
}
