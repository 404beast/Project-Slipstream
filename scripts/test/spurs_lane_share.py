"""SPURS_LANE_SHARE: five lanes take one job each before any takes a second.

Compiles the runtime's own sharing code (no game files) and runs real threads
over a made-up job list that, like the WWS job manager, takes the next job while
the one before runs. Also: no job is lost or run twice, a lane that never comes
or finds nothing holds the others no longer than the limit, and =0 changes nothing.
SPURS_SHARE_CALL: the same with the jobs published after every lane has looked and
sleeps, or has left (Gran Turismo 6's order in a short frame).
--runtime picks another runtime folder.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/spurs/cellSpurs.c").read_text(encoding="utf-8")
i = src.index("#define SHARE_MAX_US "); code = src[i:src.index("/* end of SPURS_LANE_SHARE */", i)]
i = src.index("/* A lane's sleep before it looks again"); watch = src[i:src.index("static void spurs_lane_run_body", i)]
HEAD = r'''
#include <windows.h>
#pragma comment(lib, "winmm.lib")
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint8_t u8; typedef uint16_t u16; typedef uint32_t u32; typedef uint64_t u64;
#define CELL_SPURS_MAX_WORKLOAD 16
static volatile LONG held_max; static void ps3_tl(char k, u32 a, u32 us) { (void)a; LONG m; if (k == 'h') while ((LONG)us > (m = held_max) && InterlockedCompareExchange(&held_max, us, m) != m) ; }
'''
MID = r'''
struct spurs_pm_worker_arg { u32 wid, spu_num; u64 arg; HANDLE kick_ev; volatile LONG* kick_wait; };
'''
TAIL = r'''
static volatile LONG next_job, ran[16], count[8]; static int jobs, missing; static HANDLE go[5], done[5]; static volatile LONG quit;
/* late passes: a lane that finds nothing sleeps up to 1 ms and looks again, or leaves (lane 0 and 4, half the time) and only a call brings it back */
static volatile LONG late, published, out[5], waits[5], over; static HANDLE kick[5]; static double t_pub, last_start; static SRWLOCK sl = SRWLOCK_INIT;
static void spurs_share_wake(u32 wid) { (void)wid; if (!late) return;
    for (int i = 0; i < 5; i++) { if (InterlockedExchange(&out[i], 0)) SetEvent(kick[i]); else if (waits[i] && InterlockedExchange(&waits[i], 0)) SetEvent(kick[i]); } }
static double now(void) { LARGE_INTEGER f, t; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t); return 1e6 * t.QuadPart / f.QuadPart; }
static void spin(double us) { const double t = now() + us; while (now() < t) YieldProcessor(); }
static int take(void) { spurs_share_hold(); for (;;) { LONG n = next_job; if (n >= jobs || (late && !published)) return -1; if (InterlockedCompareExchange(&next_job, n + 1, n) == n) { spurs_share_took(); return (int)n; } } }
static DWORD WINAPI lane(LPVOID p) { const int i = (int)(intptr_t)p;
    for (;;) { WaitForSingleObject(go[i], INFINITE); if (quit) return 0;
        if (i != missing) { if (i) spin(200); spurs_share_enter(5, i);
            int j = take(); while (j >= 0) { const int nx = take(); InterlockedIncrement(&ran[j]); InterlockedIncrement(&count[i]); spin(1500); j = nx; }
            spurs_share_leave(); }
        SetEvent(done[i]); } }
static DWORD WINAPI late_lane(LPVOID p) { const int i = (int)(intptr_t)p; struct spurs_pm_worker_arg a = { 5, (u32)i, 0x1000, kick[i], &waits[i] };
    for (;;) { WaitForSingleObject(go[i], INFINITE); if (quit) return 0;
        while (!over) { int worked = 0; spurs_share_enter(5, i);
            int j = take(); while (j >= 0) { const int nx = take(); worked = 1; const double t = now(); AcquireSRWLockExclusive(&sl); if (t > last_start) last_start = t; ReleaseSRWLockExclusive(&sl);
                InterlockedIncrement(&ran[j]); InterlockedIncrement(&count[i]); spin(1500); j = nx; }
            const int again = spurs_share_leave(); if (worked) break; if (again) continue;
            if (!(i & 3) && (late & 1)) { InterlockedExchange(&out[i], 1); while (out[i] && !over && next_job < jobs) WaitForSingleObject(kick[i], 1); InterlockedExchange(&out[i], 0); if (over || next_job >= jobs) break; continue; }
            if (published && next_job >= jobs) break;
            InterlockedExchange(&waits[i], 1); spurs_share_sleep(&a); InterlockedExchange(&waits[i], 0); }
        SetEvent(done[i]); } }
static int late_pass(int n) { jobs = 5; next_job = 0; published = 0; over = 0; last_start = 0; late = 2 + (n & 1); for (int i = 0; i < 16; i++) ran[i] = 0; for (int i = 0; i < 8; i++) count[i] = 0;
    spurs_share_begin(5, 31); for (int i = 0; i < 5; i++) SetEvent(go[i]);
    spin(300 + n * 37 % 2700); t_pub = now(); InterlockedExchange(&published, 1);
    WaitForMultipleObjects(5, done, TRUE, INFINITE); over = 1;
    for (int i = 0; i < 5; i++) if (ran[i] != 1) { printf("late job %d ran %ld times\n", i, ran[i]); exit(3); }
    int even = 1; for (int i = 0; i < 5; i++) if (count[i] != 1) even = 0; return even; }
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
    if (on) { const int call = spurs_share_call(); int le = 0; double sum = 0; quit = 0; timeBeginPeriod(1);
        for (int i = 0; i < 5; i++) { ResetEvent(go[i]); ResetEvent(done[i]); kick[i] = CreateEventW(0, 0, 0, 0); th[i] = CreateThread(0, 0, late_lane, (LPVOID)(intptr_t)i, 0, 0); }
        for (int n = 0; n < 300; n++) { le += late_pass(n); sum += last_start - t_pub; }
        quit = 1; for (int i = 0; i < 5; i++) SetEvent(go[i]); WaitForMultipleObjects(5, th, TRUE, INFINITE);
        printf("; call %d, jobs late: even in %d of 300, the last starts %.0f us after they are there", call, le, sum / 300);
        if (call && le < 285) return 5; }
    if (spurs_lane_share(4) || spurs_lane_share(0)) return 4;
    return on ? !(even >= 190) : !(even <= 20 && !h5 && !held_max); }
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(HEAD + code + MID + watch + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    ok = True
    for v, c in (("0", "0"), ("5", "0"), ("5", "1")):
        q = subprocess.run([str(td / "t.exe")], env={**os.environ, "SPURS_LANE_SHARE": v, "SPURS_SHARE_CALL": c}, capture_output=True, text=True, timeout=120)
        print(q.stdout.strip(), "| exit", q.returncode); ok &= q.returncode == 0
print("spurs_lane_share:", "passed" if ok else "FAILED"); sys.exit(0 if ok else 1)
