"""The refresh clock that waits while drawing is held up (GCM_VBLANK_HOLD), with the code of cellGcmSys.c.

No game, GPU or private inputs.
"""
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream')).resolve()
work = root / 'scratch/vblank-hold'
work.mkdir(parents=True, exist_ok=True)
source = (runtime / 'libs/video/cellGcmSys.c').read_text(encoding='utf-8')
def between(start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]
(work / 'block.inc').write_text(
    between('typedef struct { LONG drew;', 'void cellGcmTickVBlank(void)'), encoding='utf-8')
batch = work / 'build.cmd'
batch.write_text('@echo off\n'
    + 'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    + '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /TC /O2 /MD /D_CRT_SECURE_NO_WARNINGS '
    + f'/I"{work}" /Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/vblank_hold.c"\n')
subprocess.run(['cmd', '/c', str(batch)], cwd=root, check=True)
raise SystemExit(subprocess.run([str(work / 'test.exe')], timeout=60).returncode)
