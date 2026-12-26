#!/usr/bin/env python3
"""A draw's texture views are found through DRAW_SRV(d), never from DRAW_SRV_BASE.

The per-draw view slots are kept twice, and each batch of draws uses the other
half (s_rp_srv0). Code that works out a draw's slot from DRAW_SRV_BASE itself
always reads the first half: views left by another batch, whose textures may be
gone. The shader interpreter did, and the GPU hung on a race's first frame.

    python scripts/test/draw_view_slot.py [runtime folder]
"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
RT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT.parent / "ps3recomp-slipstream"
FILES = ["rsx_d3d12_backend.c", "rsx_fp_interp_backend.inc", "rsx_vp_interp_backend.inc"]


def wrong(text):
    """Lines that add something to DRAW_SRV_BASE, outside the macros."""
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group().count("\n"), text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    return [(i, l.strip()) for i, l in enumerate(text.split("\n"), 1)
            if re.search(r"DRAW_SRV_BASE\s*\+", l) and not l.lstrip().startswith("#define")]


assert wrong("x(DRAW_SRV_BASE + draw_i * RSX_TEX_UNITS + u);"), "the check itself does not work"
assert not wrong("#define DRAW_SRV(d) (DRAW_SRV_BASE + (d))\n/* DRAW_SRV_BASE + d*4 */ y(DRAW_SRV(d) + u);")
bad = 0
uses = 0
for name in FILES:
    text = (RT / "libs/video" / name).read_text(encoding="latin-1").replace("\r\n", "\n")
    uses += len(re.findall(r"\bDRAW_SRV\(", text))
    for line, code in wrong(text):
        bad += 1
        print(f"FAIL {name}:{line}: {code}")
if uses < 5:
    sys.exit(f"FAIL only {uses} uses of DRAW_SRV() found: has it been renamed?")
print(f"{'FAIL' if bad else 'PASS'} {uses} uses of DRAW_SRV(), {bad} slots worked out without it")
sys.exit(1 if bad else 0)
