"""A callback made from inside another one gets its own part of the stack.

The movie decoders call into the game from threads with a small stack of their
own. A second callback made from inside the first started at the top of that
stack again and wrote over the first one's frames: GT6's opening movie lost the
address of a picture and stood still. Compiles ppu_guest_call_sp() as it stands
in the runtime.

    python scripts/test/callback_nesting.py [ppu_loader.cpp]
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = Path(os.environ.get("PS3RECOMP_DIR", ROOT.parent / "ps3recomp-slipstream"))

HEAD = r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#define PPU_THREAD_LOCAL thread_local
struct ppu_context { uint64_t gpr[32]; };
static PPU_THREAD_LOCAL ppu_context* g_active_ctx;
static PPU_THREAD_LOCAL uint32_t s_guest_cb_sp = 0;
extern "C" uint32_t ppu_alloc_scratch_stack(uint32_t) { return 0x50000000u; }
'''
MAIN = r'''
static int bad;
static void want(const char* what, uint32_t got, uint32_t expect)
{
    if (got != expect) { printf("FAIL %s: %08X, expected %08X\n", what, got, expect); bad = 1; }
}
int main(void)
{
    want("a host thread without a stack", ppu_guest_call_sp(), 0x5000FE00u);
    s_guest_cb_sp = 0x45DADE00u;                    /* a decoder thread */
    want("the first callback", ppu_guest_call_sp(), 0x45DADE00u);
    ppu_context outer = {};
    outer.gpr[1] = 0x45DADAB0u;                     /* inside it, some frames down */
    g_active_ctx = &outer;
    want("a callback inside it", ppu_guest_call_sp(), 0x45DAD6B0u);
    g_active_ctx = nullptr;
    want("the next first one", ppu_guest_call_sp(), 0x45DADE00u);
    s_guest_cb_sp = 0;                              /* a game thread */
    outer.gpr[1] = 0xD02B2BB0u;
    g_active_ctx = &outer;
    want("a game thread", ppu_guest_call_sp(), 0xD02B27B0u);
    if (!bad) puts("PASS callback_nesting");
    return bad;
}
'''


def main():
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else RUNTIME / "runtime/ppu/ppu_loader.cpp"
    text = source.read_text(encoding="utf-8", errors="replace")
    start = text.index("static uint32_t ppu_guest_call_sp(void)")
    body = text[start:text.index("\n}\n", start) + 3]
    clang = shutil.which("clang++") or r"C:\Program Files\LLVM\bin\clang++.exe"
    env = {k: v for k, v in os.environ.items() if not k.startswith("PPU_CB_")}
    with tempfile.TemporaryDirectory() as tmp:
        code, exe = Path(tmp, "test.cpp"), Path(tmp, "test.exe")
        code.write_text(HEAD + body + MAIN, encoding="utf-8")
        subprocess.run([clang, "-O1", "-D_CRT_SECURE_NO_WARNINGS", str(code), "-o", str(exe)], check=True)
        return subprocess.run([str(exe)], env=env).returncode


if __name__ == "__main__":
    sys.exit(main())
