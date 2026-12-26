"""RSX_READBACK_MODE: the scene's copies go out together and nobody reads them early.

Compiles the renderer's own group code (no game files) against a stand-in
present thread and GPU, with four threads that read the pixels the way SPU
transfers do. Checks, for modes 0 to 3: three copies are one batch; what is
waited for is in when the walker goes on; with modes 2 and 3 it goes on earlier
(3: before the batch is replayed), but only after 60 like groups that start in a display buffer and are no one-off
picture; and no reader ever gets the picture before. --runtime picks another
runtime folder.
"""
import argparse, os, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/video/rsx_d3d12_backend.c").read_text(encoding="utf-8")
i = src.index("#define RB_HOLD_MAX "); code = src[i:src.index("/* end of RSX_READBACK_MODE */", i)]
HEAD = r'''
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
typedef uint32_t u32; typedef uint64_t u64;
static int g_tl_on; static uint64_t ps3_tl_us(void) { LARGE_INTEGER f, t; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&t); return (uint64_t)(1e6 * t.QuadPart / f.QuadPart); }
static void ps3_tl(char k, u32 x, u32 y) { (void)k; (void)x; (void)y; } static void ps3_tl_rec(char k, u32 x, u32 y) { (void)k; (void)x; (void)y; }
static struct { int present, rb_late, oneshot; u32 draw_count; } s_fr = { 1, 0, 0, 0 }, *FR = &s_fr;
static struct { int initialized; } s_d3d = { 1 }; static int s_device_lost; static HANDLE s_rt_thr = (HANDLE)1;
volatile int g_spu_gate_on; void (*g_spu_gate_hook)(uint32_t, uint32_t);
int cellGcmOffsetIsDisplay(u32 o) { return o == 0x1000; } static void rsx_d3d12_backend_pump_messages(void) {}
static volatile LONG batches, recorded, drawn, guest[3]; static volatile LONG busy; static HANDLE go, idle; static volatile int job_late; static volatile LONG job_pic;
static void rt_wait_idle(void) { while (busy) WaitForSingleObject(idle, 1); }
static void render_frame(void) { rt_wait_idle(); batches++; job_late = FR->rb_late; job_pic = recorded; FR->rb_late = 0; busy = 1; SetEvent(go); }
static void wait_for_gpu(void) { Sleep(2); } static void wb_flush(void) {}
static void lrb_flush(void) { for (int k = 0; k < 3; k++) guest[k] = drawn; }
'''
TAIL = r'''
static DWORD WINAPI present(LPVOID p) { (void)p; for (;;) { WaitForSingleObject(go, INFINITE); if (job_late == 2) { job_late = 3; SetEvent(s_rb_sent); } Sleep(1); drawn = job_pic; if (job_late) rb_late_finish(job_late == 3); InterlockedExchange(&busy, 0); SetEvent(idle); } }
static volatile LONG told, early, reads, quit;   /* told: the last picture the title was told of */
static DWORD WINAPI spu(LPVOID p) { u32 k = (u32)(uintptr_t)p; while (!quit) { const LONG t = told; const u32 ea = 0x100000u * (1 + k % 3);
    if (g_spu_gate_on) g_spu_gate_hook(ea + 64, 128);
    if (guest[k % 3] < t) InterlockedIncrement(&early); InterlockedIncrement(&reads); k++; if (!(k & 63)) Sleep(0); } return 0; }
static int group(u32 surface, u32 w) { recorded++; rb_hold(surface, w, 8, 4096, 0x100000, 4096, 0xC0000000u); rb_hold(surface, 16, 8, 4096, 0x200000, 4096, 0xC0010000u); rb_hold(0x9000, 48, 8, 2048, 0x300000, 2048, 0xC0020000u);
    rsx_d3d12_readbacks_go(); told = recorded; return guest[2] == recorded; }   /* 1: in when the walker goes on */
int main(void) { go = CreateEventA(0, 0, 0, 0); idle = CreateEventA(0, 0, 0, 0); CreateThread(0, 0, present, 0, 0, 0); HANDLE r[4];
    const int m = rb_mode(); if (!m) { puts("mode 0: groups are off"); return 0; }
    for (int i = 0; i < 4; i++) r[i] = CreateThread(0, 0, spu, (LPVOID)(uintptr_t)i, 0, 0);
    int first = 0, later = 0, other = 0, one = 0, plain = 0, again = 0;
    for (int i = 0; i < 60; i++) first += group(0x1000, 1024);
    for (int i = 0; i < 100; i++) later += group(0x1000, 1024);
    for (int i = 0; i < 20; i++) other += group(0x1000, 512);              /* another group: from the start */
    for (int i = 0; i < 60; i++) again += group(0x1000, 1024);
    FR->oneshot = 1; for (int i = 0; i < 20; i++) one += group(0x1000, 1024); FR->oneshot = 0;
    for (int i = 0; i < 80; i++) plain += group(0x2000, 1024);             /* no display buffer */
    rt_wait_idle(); quit = 1; WaitForMultipleObjects(4, r, TRUE, INFINITE);
    printf("mode %d: %ld batches for 340 groups; in at once: first %d/60, later %d/100, other %d/20, again %d/60, one-off %d/20, no display buffer %d/80; %ld reads, %ld too early\n",
           m, batches, first, later, other, again, one, plain, reads, early);
    return !(batches == 340 && first == 60 && other == 20 && again == 60 && one == 20 && plain == 80 && !early && reads > 1000 && (m >= 2 ? later < 10 : later == 100)); }
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(HEAD + code + TAIL, encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    ok = True
    for v in ("0", "1", "2", "3"):
        q = subprocess.run([str(td / "t.exe")], env={**os.environ, "RSX_READBACK_MODE": v}, capture_output=True, text=True, timeout=120)
        print(q.stdout.strip(), "| exit", q.returncode); ok &= q.returncode == 0
sys.exit(0 if ok else 1)
