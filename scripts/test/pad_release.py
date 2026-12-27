"""A key let go is let go at once, in every word the title reads (libs/input/cellPad.c).

With no controller and no SDL2.dll the state of port 0 was only cleared when the
empty XInput slot was looked at again, once a second. The digital bit went, the
pressure word stayed at 255, and GT6 reads the pressure: the throttle stayed
down for up to a second. Compiles the real cellPad.c with a made-up key.

    python scripts/test/pad_release.py [cellPad.c]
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
#include PAD_SOURCE
#include <assert.h>
uint8_t* vm_base;
/* The rest of the runtime, which the pad does not need here. */
int g_resv_store_active; uint32_t g_ww_lo, g_ww_hi;
void ppu_resv_break_store(uint64_t a) { (void)a; }
int spu_coh_is_reserved(uint32_t a) { (void)a; return 0; }
void spu_lockline_lock(void) {}
void spu_lockline_unlock(void) {}
void spu_coh_notify_write(uint32_t a) { (void)a; }
void ps3_ww_report_inline(uint32_t a, uint64_t v, int w) { (void)a; (void)v; (void)w; }
u32 cellGcm_flip_request_count(void) { return 0; }
static uint8_t ram[0x2000];
static int word(int i) { return ram[0x1004 + i * 2] << 8 | ram[0x1005 + i * 2]; }
int cellOskDialog_host_box_open(void) { return 0; }
static u16 key;
static void hook(PadExtraInput* x) { x->buttons = key; }
static DWORD WINAPI no_pad(DWORD i, XINPUT_STATE* s) { (void)i; (void)s; return ERROR_DEVICE_NOT_CONNECTED; }
static void get(void) { Sleep(25); assert(cellPadGetData(0, (CellPadData*)0x1000) == CELL_OK); }
int main(void)
{
    static const struct { u16 bit; int word; } k[] = {
        { CELL_PAD_CTRL_CROSS, CELL_PAD_BTN_OFFSET_PRESS_CROSS }, { CELL_PAD_CTRL_SQUARE, CELL_PAD_BTN_OFFSET_PRESS_SQUARE },
        { CELL_PAD_CTRL_R2, CELL_PAD_BTN_OFFSET_PRESS_R2 }, { CELL_PAD_CTRL_UP, CELL_PAD_BTN_OFFSET_PRESS_UP } };
    vm_base = ram;
    assert(cellPadInit(7) == CELL_OK);
    cellPadSetPortSetting(0, CELL_PAD_SETTING_PRESS_ON);
    p_xi_get_state = no_pad;
    g_pad_extra_hook = hook;
    int bad = 0;
    get();
    for (int i = 0; i < 4; i++) {
        key = k[i].bit; get(); get();
        if (word(k[i].word) != 255) { printf("button %04X: pressure %d while held\n", k[i].bit, word(k[i].word)); bad = 1; }
        key = 0; get();
        if (word(k[i].word) || word(CELL_PAD_BTN_OFFSET_DIGITAL1) || word(CELL_PAD_BTN_OFFSET_DIGITAL2)) {
            printf("button %04X: pressure %d after it was let go\n", k[i].bit, word(k[i].word)); bad = 1; }
    }
    fflush(stdout);
    ExitProcess(bad);
}
'''


def main():
    src = Path(sys.argv[1] if len(sys.argv) > 1 else RUNTIME / "libs/input/cellPad.c").resolve()
    clang = shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe"
    with tempfile.TemporaryDirectory() as d:
        c, exe = Path(d) / "t.c", Path(d) / "t.exe"
        c.write_text(MAIN)
        inc = RUNTIME / "libs/input"
        subprocess.run([clang, "-w", "-O1", f'-DPAD_SOURCE="{src.as_posix()}"', f"-I{inc}", f"-I{RUNTIME}", f"-I{RUNTIME / 'include'}",
                        str(c), "-o", str(exe), "-luser32"], check=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("PAD_", "PS3_"))}
        r = subprocess.run([str(exe)], cwd=d, env=env, timeout=30, capture_output=True, text=True)
    print("\n".join(x for x in r.stdout.splitlines() if x.startswith("button")), r.stderr[-600:])
    if r.returncode:
        raise SystemExit("FAIL: a key stays pressed")
    print("PASS: a key let go is let go at the next poll")


if __name__ == "__main__":
    main()
