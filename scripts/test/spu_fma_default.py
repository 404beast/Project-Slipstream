"""GT6's FMA/AVX2 copies of SPU job bodies (spu_fma_images in config/targets.json):
the list fits the registry in src/gen, and the start-up check falls back when it must.
No game files."""
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream'))
target = json.loads((root / 'config/targets.json').read_text())['BCUS98296']
entries = target['spu_fma_images']
assert target['spu_fma_default'] is True and len({e[0] for e in entries}) == len(entries)
registry = (root / target['spu_registry']).read_text()
known = {m[2]: (int(m[1]), int(m[3], 16), int(m[4])) for m in re.finditer(
    r'spu_begin_image\((\d+)\);\s*gt6_(b\w+?)_spu_recomp_register\(\);\s*'
    r'spu_overlay_register_region\(0x(\w+)u, (\d+)u, \d+\)', registry)}
for name, fingerprint, image, ea, span in entries:
    assert known[name] == (image, int(ea, 16), span), f'{name}: the registry says {known[name]}'
    assert re.fullmatch(r'0x[0-9A-F]{16}', fingerprint)
(root / 'scratch').mkdir(exist_ok=True)
folder = Path(tempfile.mkdtemp(prefix='spu-fma-', dir=root / 'scratch'))
(folder / 'gt6_audio_images.inc').write_text(''.join(
    f'SPU_IMAGE({n}, {fp}ULL, {i}, {ea}, {span})\n' for n, fp, i, ea, span in entries))
clang = r'C:\Program Files\LLVM\bin\clang++.exe'
subprocess.run([clang, '-O2', '-std=c++20', '-w', '-UNDEBUG', '-D_CRT_SECURE_NO_WARNINGS', '-DGT6_HAVE_AUDIO_NATIVE=1',
                '-DGT6_SPU_FMA_DEFAULT=1', f'-I{runtime / "runtime/spu"}', f'-I{folder}',
                str(root / 'scripts/test/spu_fma_default.cpp'), '-o', str(folder / 't.exe')], check=True)
out = subprocess.run([str(folder / 't.exe')], capture_output=True, text=True, timeout=30)
print(out.stdout.strip().splitlines()[-1] if out.returncode == 0 else out.stdout + out.stderr)
raise SystemExit(out.returncode)
