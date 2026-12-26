"""RSX_REPLAY_OVERLAP: a batch may be replayed while the GPU is on the one before.

Compiles the renderer's own hand-over and batch-start code (no game files)
against a stand-in GPU of random speed. The GPU reads, from start to end of a
batch, what that batch was given: its upload buffers, its command allocator,
its half of the view slots, something all batches share, and, in a batch that
ends in a present, what only those use. None may be written meanwhile. And a
batch that shows nothing must not name a buffer to show, left in its set by an
earlier one. Checked
with the overlap off (0) and on (1), with RSX_PRESENT_OVERLAP off and on, and
with it broken in six ways, each of which has to be noticed. --runtime picks another
runtime folder.
"""
import argparse, os, re, subprocess, sys, tempfile
from pathlib import Path
ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
a = ap.parse_args()
src = (a.runtime / "libs/video/rsx_d3d12_backend.c").read_bytes().decode("latin-1").replace("\r\n", "\n")
def func(head):
    i = src.index(head + "\n{"); return src[i:src.index("\n}\n", i) + 3]
submit = func("static void rt_submit(void)")
submit = submit[:submit.index("    if (s_rt_n++ == 0)")] + "}\n"
enum = re.search(r"enum \{ RPD_PRESENT.*?\};", src).group(0)
swap = re.search(r"    if \(s_rp_alloc\) \{ ID3D12CommandAllocator\* a = s_d3d\.cmd_allocators\[fi\];.*", src).group(0)
sets = re.search(r"#define FRAME_SETS \d+", src).group(0)
re.search(r"    if \(t_fr && t_fr->overlap && !t_fr->present\) \{", src).group(0)
code = "\n".join([func("static int rp_overlap_mode(void)"), func("static void rt_wait_idle(void)"), submit,
                  func("static void rp_drain(int why)"), "static int s_rp_prev_present;", func("static int present_overlap_on(void)"), func("static void rp_begin(void)")])
HEAD = r'''
#include <windows.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
typedef uint32_t u32; typedef uint64_t u64;
#define MAX_DRAWS 12288
static u32 s_draw_cap = 6144;
typedef struct { int draw_count, parity, overlap, present, disp_src, shader_pending, oneshot, rb_late, snap_n, ts_n, ts_upto, ext_set; u64 fv;
  u32 ext_vb, ext_ib, ext_vraw, vper_lo, vper_hi; float clear_color[4]; struct { u32 nbytes; } snap[1]; struct { int n; } mv; } FrameSet;
@SETS@
static FrameSet s_frs[FRAME_SETS]; static FrameSet* s_fr_rec = s_frs; static __declspec(thread) FrameSet* t_fr;
#define FR (t_fr ? t_fr : s_fr_rec)
typedef int ID3D12CommandAllocator; static int allocs[4] = { 0, 1, 2, 3 };
/* the fence */
typedef struct Fence Fence; typedef struct { u64 (*GetCompletedValue)(Fence*); HRESULT (*SetEventOnCompletion)(Fence*, u64, HANDLE); } FenceV;
struct Fence { FenceV* lpVtbl; volatile LONG64 v; }; static CRITICAL_SECTION cs; static struct { u64 v; HANDLE e; } want_ev[8];
static u64 fv_get(Fence* f) { return (u64)InterlockedCompareExchange64(&f->v, 0, 0); }
static HRESULT fv_ev(Fence* f, u64 v, HANDLE e) { EnterCriticalSection(&cs); if (fv_get(f) >= v) SetEvent(e); else for (int i = 0; i < 8; i++) if (!want_ev[i].e) { want_ev[i].v = v; want_ev[i].e = e; break; } LeaveCriticalSection(&cs); return 0; }
static FenceV fvt = { fv_get, fv_ev }; static Fence fence = { &fvt, 0 }; static Fence* s_rt_fence = &fence;
typedef struct Dev Dev; typedef struct { HRESULT (*GetDeviceRemovedReason)(Dev*); } DevV; struct Dev { DevV* lpVtbl; };
static HRESULT ok_(Dev* d) { (void)d; return 0; } static DevV dvt = { ok_ }; static Dev dev = { &dvt };
static struct { Dev* device; HWND hwnd; int tex_bound, tex_ready, tex_dirty, vp_ready, dump_frames_left; u32 vb_offset, vp_vb_offset; ID3D12CommandAllocator* cmd_allocators[2]; } s_d3d = { &dev, 0, 0, 1, 0, 1, 0, 0, 0, { &allocs[0], &allocs[1] } };
static ID3D12CommandAllocator *s_rp_alloc = &allocs[2], *s_copy_alloc_b = &allocs[3];
static int s_device_lost, g_tl_on, s_vram_on = 1, s_lrb_n, s_rt_title_new; static char s_rt_title[256]; static SRWLOCK s_rt_title_lock;
static uint64_t ps3_tl_us(void) { return 0; } static void ps3_tl(char k, u32 x, u32 y) { (void)k; (void)x; (void)y; } static void ps3_tl_rec(char k, u32 x, u32 y) { (void)k; (void)x; (void)y; }
static double perf_now(void) { return GetTickCount64() / 1000.0; } static int dt_on(void) { return 0; } static int fg_want_mode(void) { return 0; }
static void rsx_d3d12_backend_pump_messages(void) {} static void win_set_title(const char* t) { (void)t; } static void renderer_fail(const char* w, HRESULT h) { (void)h; puts(w); exit(9); }
static void ix_frame_reset(void) {} static void xf_frame_end(void) {} static void vc_frame_end(void) {}
static u32 s_vp_ib_off, s_vraw_off, s_vper_dirty_lo, s_vper_dirty_hi; static double s_rt_t_idle, s_rt_t_gpu;
static volatile LONG s_rt_busy; static HANDLE s_rt_go, s_rt_done, s_rt_fev; static FrameSet* s_rt_job; static volatile u64 s_rt_fv_sub; static u64 s_rt_fv;
@ENUM@
static int s_rp_over, s_rp_pend_wide; static u32 s_rp_n, s_rp_overlapped, s_rp_drained[RPD_N], s_rp_batch, s_rp_srv0;
static void wait_for_gpu(void) { if (t_fr) s_rp_over = 0; while (fv_get(&fence) < s_rt_fv) SwitchToThread(); }
'''
TAIL = r'''
static volatile LONG set_stamp[FRAME_SETS], alloc_stamp[4], half_stamp[2], shared_stamp, shown_stamp, bad[6], overlapped_really, shown_over;
typedef struct { int set, al, half, pres; } Job; static Job q[1 << 16]; static volatile LONG q_put; static int busy_us;
static void spin(int us) { LARGE_INTEGER f, a, b; QueryPerformanceFrequency(&f); QueryPerformanceCounter(&a); do { YieldProcessor(); QueryPerformanceCounter(&b); } while ((b.QuadPart - a.QuadPart) * 1000000 / f.QuadPart < us); }
static DWORD WINAPI gpu(LPVOID p) { u32 r = 7; (void)p; for (LONG i = 0;; i++) { while (q_put <= i) SwitchToThread();
    const Job j = q[i]; const LONG s = set_stamp[j.set], al = alloc_stamp[j.al], h = half_stamp[j.half], sh = shared_stamp, pr = shown_stamp;
    r = r * 1664525u + 1013904223u; spin((r >> 16) % (busy_us * 2));
    if (set_stamp[j.set] != s) bad[0]++; if (alloc_stamp[j.al] != al) bad[1]++; if (half_stamp[j.half] != h) bad[2]++; if (shared_stamp != sh) bad[3]++; if (j.pres && shown_stamp != pr) bad[4]++;
    EnterCriticalSection(&cs); InterlockedIncrement64(&fence.v); for (int k = 0; k < 8; k++) if (want_ev[k].e && want_ev[k].v <= (u64)fence.v) { SetEvent(want_ev[k].e); want_ev[k].e = 0; } LeaveCriticalSection(&cs); } }
static DWORD WINAPI replay(LPVOID p) { u32 r = 3, fi = 0; (void)p; for (;;) { WaitForSingleObject(s_rt_go, INFINITE); FrameSet* j = s_rt_job; t_fr = j;
    rp_begin(); r = r * 1664525u + 1013904223u;
@SWAP@
    const int al = *s_d3d.cmd_allocators[fi], half = s_rp_srv0 ? 1 : 0; alloc_stamp[al]++; half_stamp[half]++;
    spin((r >> 16) % 60);
    if ((r >> 8) % 5 == 0) { rp_drain(RPD_TEX); shared_stamp++; }
    if (j->present) shown_stamp++; else if (j->disp_src) bad[5]++;
    if (fv_get(&fence) < s_rt_fv) { overlapped_really++; shown_over += j->present; }
    q[q_put].set = j->parity; q[q_put].al = al; q[q_put].half = half; q[q_put].pres = j->present; InterlockedIncrement(&q_put);
    s_rt_fv++; const int pres = j->present, over = j->overlap;
    if (!(over && !pres)) while (fv_get(&fence) < s_rt_fv - (pres ? 1u : 0u)) SwitchToThread();   /* move_to_next_frame */
    if (pres) fi ^= 1; j->fv = s_rt_fv; s_rt_fv_sub = s_rt_fv; t_fr = NULL; InterlockedExchange(&s_rt_busy, 0); SetEvent(s_rt_done); } }
int main(int c, char** v) { (void)c; busy_us = atoi(v[1]); InitializeCriticalSection(&cs); for (int i = 0; i < FRAME_SETS; i++) { s_frs[i].parity = i; s_frs[i].present = 1; }
    s_rt_go = CreateEventA(0, 0, 0, 0); s_rt_done = CreateEventA(0, 0, 0, 0); s_rt_fev = CreateEventA(0, 0, 0, 0); CreateThread(0, 0, gpu, 0, 0, 0); CreateThread(0, 0, replay, 0, 0, 0);
    u32 r = 1; for (int b = 0; b < 12000; b++) { r = r * 1664525u + 1013904223u; for (int k = 0; k < 3; k++) { set_stamp[FR->parity]++; spin((r >> 16) % 12); }
        FR->draw_count = (r >> 9) % 40 == 0 ? 7000 : 100; FR->present = b % 5 == 4 || b % 35 == 3;   /* now and then two in a row */ if (FR->present) FR->disp_src = 1; const int shown = FR->present; rt_submit(); if (shown) FR->disp_src = 0; }
    rt_wait_idle(); wait_for_gpu();
    printf("overlapped %ld of 12000; written while the GPU read them: upload sets %ld, allocators %ld, view halves %ld, shared %ld, only for presents %ld; old buffers to show %ld; presents that overlapped %ld", overlapped_really, bad[0], bad[1], bad[2], bad[3], bad[4], bad[5], shown_over);
    { const char* e = getenv("RSX_PRESENT_OVERLAP"); if (e && e[0] == '0' && shown_over) return 2; if (overlapped_really > 1500 && (!e || e[0] != '0') && shown_over < 200) return 3; }
    return (bad[0] || bad[1] || bad[2] || bad[3] || bad[4] || bad[5]) ? 1 : overlapped_really > 1500 ? 10 : 0; }
'''
def build(td, name, edits=()):
    t = (HEAD.replace("@SETS@", sets).replace("@ENUM@", enum) + code + TAIL.replace("@SWAP@", swap))
    for x, y in edits:
        assert t.count(x) >= 1, x
        t = t.replace(x, y)
    (td / f"{name}.c").write_text(t, encoding="latin-1")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / f"{name}.c"),
                        f"/Fo{td / (name + '.obj')}", f"/Fe{td / (name + '.exe')}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    return td / f"{name}.exe"
def run(exe, mode, us=60, shown="1"):
    q = subprocess.run([str(exe), str(us)], env={**os.environ, "RSX_REPLAY_OVERLAP": mode, "RSX_PRESENT_OVERLAP": shown}, capture_output=True, text=True, timeout=120)
    return q.returncode, q.stdout.strip()
ok = True
with tempfile.TemporaryDirectory() as td:
    td = Path(td); good = build(td, "good")
    rc, out = run(good, "1", 60, "0"); ok &= rc == 10
    print(f"{'PASS' if rc == 10 else 'FAIL'} overlap 1, not for presents: {out}")
    for mode, us, want in (("0", 60, 0), ("1", 60, 10), ("1", 200, 10), ("1", 15, None)):
        rc, out = run(good, mode, us); fine = rc == want if want is not None else rc in (0, 10); ok &= fine
        print(f"{'PASS' if fine else 'FAIL'} overlap {mode}, GPU {us} us a batch: {out}")
    for name, edits in (("two sets", [(sets, "#define FRAME_SETS 2"), ("nxt->fv : s_rt_fv_sub", "0 : s_rt_fv_sub")]),
                        ("one allocator", [("if (s_rp_alloc) { ID3D12", "if (0) { ID3D12")]),
                        ("one half of the view slots", [("turn ^= 1u;", "")]),
                        ("no wait before shared data", [("rp_drain(RPD_TEX);", "")]),
                        ("one present right after another", [("s_rp_prev_present = FR->present;", "")]),
                        ("a set keeps its buffer to show", [("nxt->disp_src = 0;", "")])):
        rc, out = run(build(td, "bad" + name[:3].strip(), edits), "1"); fine = rc == 1; ok &= fine
        print(f"{'PASS' if fine else 'FAIL'} broken on purpose ({name}) is noticed: {out}")
sys.exit(0 if ok else 1)
