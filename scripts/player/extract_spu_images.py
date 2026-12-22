#!/usr/bin/env python3
"""Write the SPU images the lifter needs, from the player's own EMAIN.ELF.

They used to be captured by running the game once per image (SPU_DUMP_MISS).
All of GT6's are plain slices of the executable, so config/spu_images_*.json
lists address, size and fingerprint and this copies them out. A slice whose
fingerprint differs stops the run: that is another executable.

    python scripts/player/extract_spu_images.py [--elf input/EMAIN.ELF] [--out analysis/spu]
"""
import argparse
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parents[2]


def fingerprint(data):
    """The runtime's spu_workload_fingerprint (FNV-1a-64 with its own seed)."""
    h = 1469598103934665603
    for c in data:
        h = ((h ^ c) * 1099511628211) & 0xFFFFFFFFFFFFFFFF
    return h


def segments(elf):
    if elf[:4] != b"\x7fELF":
        raise SystemExit("Not a decrypted executable (no ELF header).")
    phoff, = struct.unpack_from(">Q", elf, 0x20)
    count, = struct.unpack_from(">H", elf, 0x38)
    for i in range(count):
        kind, _, off, va, _, size, _, _ = struct.unpack_from(">IIQQQQQQ", elf, phoff + 56 * i)
        if kind == 1:
            yield off, va, size


def extract(elf, images, out):
    segs = list(segments(elf))
    found = []
    for folder, ea, size, fp in images:
        ea = int(ea, 16)
        at = next((off + ea - va for off, va, n in segs if va <= ea and ea + size <= va + n), None)
        data = elf[at:at + size] if at is not None else b""
        if len(data) != size or fingerprint(data) != int(fp, 16):
            raise SystemExit(f"SPU image at 0x{ea:08X} does not match: this is not the supported executable.")
        found.append((Path(out) / folder / f"spujob_{fp}_{size}.bin", data))
    for path, data in found:        # nothing is written unless all match
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return len(found)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--elf", type=Path, default=ROOT / "input/EMAIN.ELF")
    ap.add_argument("--out", type=Path, default=ROOT / "analysis/spu")
    ap.add_argument("--list", type=Path, default=ROOT / "config/spu_images_bcus98296.json")
    a = ap.parse_args()
    n = extract(a.elf.read_bytes(), json.loads(a.list.read_text())["images"], a.out)
    print(f"{n} SPU images taken from {a.elf.name}")
