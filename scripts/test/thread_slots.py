"""A thread nobody will join gives its slot back when it ends (sys_ppu_thread.c).

sys_ppu_thread_create's flags say whether a thread will be joined. They were
ignored, so every thread made without the flag kept one of the 64 slots for
good. GT6 makes one or so per track load, and about ten loads later no thread
could be made any more: the picture froze. Compiles the real file.

    python scripts/test/thread_slots.py [sys_ppu_thread.c]
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = Path(os.environ.get("PS3RECOMP_DIR", ROOT.parent / "ps3recomp-slipstream"))

MAIN = r'''
#include THREAD_SOURCE
#undef NDEBUG
#include <assert.h>
/* The rest of the runtime, which threads do not need here. */
uint8_t* vm_base;
uint32_t g_sc_inflight[256];
uint32_t ppu_prof_resolve_host(void* p) { (void)p; return 0; }
uint32_t ppu_vm_size;
uint32_t vm_read32(uint64_t a) { (void)a; return 0; }
void ppu_resv_register(ppu_context* c) { (void)c; }
int ps3_intr_is_handler(unsigned long long t) { (void)t; return 0; }
int ps3_intr_wait(unsigned long long t) { (void)t; return 0; }

static volatile LONG ran, wrong;
static HANDLE hold;                 /* closed: threads wait before they end */
static void body(ppu_context* c)
{
    ppu_context e = *c;
    if (hold) WaitForSingleObject(hold, INFINITE);
    if (c->gpr[3] != e.gpr[3]) InterlockedIncrement(&wrong);
    InterlockedIncrement(&ran);
    if (c->gpr[3] & 1) { e.gpr[3] = 7; sys_ppu_thread_exit(&e); }   /* else: returns */
}
static int64_t make(uint64_t arg, uint64_t flags, uint64_t* tid)
{
    ppu_context c; memset(&c, 0, sizeof c);
    c.thread_id = 1; c.gpr[3] = 0x1000; c.gpr[4] = 0x20000; c.gpr[5] = arg; c.gpr[6] = 1000; c.gpr[7] = 0x4000; c.gpr[8] = flags;
    int64_t r = sys_ppu_thread_create(&c);
    *tid = vm_base[0x1007];
    return r;
}
static int64_t call(int64_t (*f)(ppu_context*), uint64_t tid)
{
    ppu_context c; memset(&c, 0, sizeof c); c.thread_id = 1; c.gpr[3] = tid;
    return f(&c);
}
static int taken(void) { int n = 0; for (int i = 0; i < PPU_THREAD_MAX; i++) n += g_ppu_threads[i].state != PPU_THREAD_STATE_FREE; return n; }
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s (slots taken %d)\n", __LINE__, #x, taken()); fflush(stdout); _exit(1); } } while (0)
static void settle(int want) { for (int i = 0; i < 1000 && taken() != want; i++) Sleep(1); CHECK(taken() == want); }
int main(void)
{
    uint64_t t, held[4];
    vm_base = VirtualAlloc(NULL, 0x100000000ull, MEM_RESERVE, PAGE_NOACCESS);
    assert(vm_base && VirtualAlloc(vm_base, 0x100000, MEM_COMMIT, PAGE_READWRITE));
    assert(VirtualAlloc(vm_base + VM_STACK_BASE, 0x4000000, MEM_COMMIT, PAGE_READWRITE));
    vm_stack_alloc_init(&g_vm_stack_alloc);
    g_ppu_thread_entry_trampoline = body;
    ppu_thread_register_main();

    /* Not joinable: 600 of them, by return and by exit, fit in 64 slots. */
    for (int i = 0; i < 600; i++) { if (i % 16 == 0) settle(1); CHECK(make(i, 0, &t) == CELL_OK); }
    settle(1); CHECK(ran == 600);

    /* Nobody may join or detach one, while it runs. */
    hold = CreateEventA(NULL, TRUE, FALSE, NULL);
    CHECK(make(2, 0, &t) == CELL_OK);
    CHECK(call(sys_ppu_thread_join, t) == (int32_t)CELL_EINVAL); CHECK(call(sys_ppu_thread_detach, t) == (int32_t)CELL_EINVAL);
    SetEvent(hold); settle(1);

    /* Joinable: the slot is kept until the join. */
    for (int i = 0; i < 4; i++) CHECK(make(i, 1, &held[i]) == CELL_OK);
    Sleep(50); CHECK(taken() == 5);
    for (int i = 0; i < 4; i++) CHECK(call(sys_ppu_thread_join, held[i]) == CELL_OK);
    CHECK(taken() == 1);

    /* Joinable, then detached: at once, while it ends, and after its end. */
    for (int i = 0; i < 3000; i++) {
        CHECK(make(i, 1, &t) == CELL_OK);
        if (i % 3 == 1) for (int k = 0; k < i % 97; k++) YieldProcessor();
        if (i % 3 == 2) while (g_ppu_threads[t - 1].state == PPU_THREAD_STATE_RUNNING) SwitchToThread();
        CHECK(call(sys_ppu_thread_detach, t) == CELL_OK);
        if (i % 32 == 0) settle(1);
    }
    settle(1); CHECK(!wrong);
    printf("PASS: %ld threads through %d slots\n", ran, PPU_THREAD_MAX);
    fflush(stdout); _exit(0);
}
'''


def main():
    src = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else RUNTIME / "runtime/syscalls/sys_ppu_thread.c"
    clang = shutil.which("clang-cl") or r"C:\Program Files\LLVM\bin\clang-cl.exe"
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        base = [clang, "/nologo", "/O2", "/w", "/D_CRT_SECURE_NO_WARNINGS", f'/DTHREAD_SOURCE="{src.as_posix()}"',
                f"/I{RUNTIME / 'runtime/syscalls'}", f"/I{RUNTIME / 'include'}", f"/I{RUNTIME / 'runtime'}"]
        (d / "t.c").write_text(MAIN, encoding="utf-8")
        r = subprocess.run(base + [str(d / "t.c"), f"/Fe{d / 't.exe'}", f"/Fo{d / 't.obj'}"], capture_output=True, text=True)
        if r.returncode:
            sys.exit("does not compile:\n" + r.stdout + r.stderr)
        r = subprocess.run([str(d / "t.exe")], capture_output=True, text=True, timeout=60)
        print(r.stdout.strip() or f"FAIL: ended with {r.returncode:#x}")
        sys.exit(0 if r.returncode == 0 and "PASS" in r.stdout else 1)


main()
