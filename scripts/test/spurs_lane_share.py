"""SPURS_LANE_SHARE: five lanes take one job each before any takes a second.

Compiles the runtime's own sharing code (no game files) and runs real threads
over a made-up job list that, like the WWS job manager, takes the next job while
the one before runs. Also: no job is lost or run twice, a lane that never comes
or finds nothing holds the others no longer than the limit, and =0 changes nothing.
--runtime picks another runtime folder.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/spurs/cellSpurs.c").read_text(encoding="utf-8")
i = src.index("#define SHARE_MAX_US "); code = src[i:src.index("/* end of SPURS_LANE_SHARE */", i)]
HEAD = r'''
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint8_t u8; typedef uint32_t u32;
#define CELL_SPURS_MAX_WORKLOAD 16
static volatile LONG held_max; static void ps3_tl(char k, u32 a, u32 us) { (void)k; (void)a; LONG m; while ((LONG)us > (m = held_max) && InterlockedCompareExchange(&held_max, us, m) != m) ; }
'''
TAIL = r'''
static volatile LONG next_job, ran[16], count[8]; static int jobs, missing; static HANDLE go[5], done[5]; static volatile LONG quit;
static double now(void) { LARGE_INTEGER f, t; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t); return 1e6 * t.QuadPart / f.QuadPart; }
static void spin(double us) { const double t = now() + us; while (now() < t) YieldProcessor(); }
static int take(void) { spurs_share_hold(); for (;;) { LONG n = next_job; if (n >= jobs) return -1; if (InterlockedCompareExchange(&next_job, n + 1, n) == n) { spurs_share_took(); return (int)n; } } }
static DWORD WINAPI lane(LPVOID p) { const int i = (int)(intptr_t)p;
    for (;;) { WaitForSingleObject(go[i], INFINITE); if (quit) return 0;
        if (i != missing) { if (i) spin(200); spurs_share_enter(5, i);
            int j = take(); while (j >= 0) { const int nx = take(); InterlockedIncrement(&ran[j]); InterlockedIncrement(&count[i]); spin(1500); j = nx; }
            spurs_share_leave(); }
        SetEvent(done[i]); } }
static int pass(int nj, int miss) { jobs = nj; missing = miss; next_job = 0; for (int i = 0; i < 16; i++) ran[i] = 0; for (int i = 0; i < 8; i++) count[i] = 0;
    if (spurs_lane_share(5)) spurs_share_begin(5, 31);
    for (int i = 0; i < 5; i++) SetEvent(go[i]); WaitForMultipleObjects(5, done, TRUE, INFINITE);
    for (int i = 0; i < nj; i++) if (ran[i] != 1) { printf("job %d ran %ld times\n", i, ran[i]); exit(3); }
    int even = 1; for (int i = 0; i < 5; i++) if (count[i] != 1) even = 0; return even; }
int main(void) { HANDLE th[5]; const int on = spurs_lane_share(5); int even = 0;
    for (int i = 0; i < 5; i++) { go[i] = CreateEventW(0, 0, 0, 0); done[i] = CreateEventW(0, 0, 0, 0); th[i] = CreateThread(0, 0, lane, (LPVOID)(intptr_t)i, 0, 0); }
    for (int n = 0; n < 200; n++) even += pass(5, -1);
    const LONG h5 = held_max; held_max = 0;
    for (int n = 0; n < 40; n++) pass(1 + n % 12, -1);      /* fewer and more jobs than lanes */
    for (int n = 0; n < 40; n++) pass(5, 4);                /* one lane never comes */
    quit = 1; for (int i = 0; i < 5; i++) SetEvent(go[i]); WaitForMultipleObjects(5, th, TRUE, INFINITE);
    printf("share %d: one job a lane in %d of 200 passes; longest wait %ld us, with a lane missing %ld us", on, even, h5, held_max);
    if (spurs_lane_share(4) || spurs_lane_share(0)) return 4;
    return on ? !(even >= 190) : !(even <= 20 && !h5 && !held_max); }
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(HEAD + code + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    ok = True
    for v in ("0", "5"):
        q = subprocess.run([str(td / "t.exe")], env={**os.environ, "SPURS_LANE_SHARE": v}, capture_output=True, text=True, timeout=120)
        print(q.stdout.strip(), "| exit", q.returncode); ok &= q.returncode == 0
print("spurs_lane_share:", "passed" if ok else "FAILED"); sys.exit(0 if ok else 1)
