"""When a WWS job list starts without a kick (SPURS_WWS_EARLY), with the code of cellSpurs.c.

No game, GPU or private inputs.
"""
import os
from pathlib import Path
import subprocess

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream')).resolve()
work = root / 'scratch/wws-early'
work.mkdir(parents=True, exist_ok=True)
source = (runtime / 'libs/spurs/cellSpurs.c').read_text(encoding='utf-8')
def between(start, end):
    a = source.index(start)
    return source[a:source.index(end, a)]
(work / 'block.inc').write_text(
    between('static u32 wws_job_waiting(', '/* SPURS_WWS_RECALL (default on; with'), encoding='utf-8')
batch = work / 'build.cmd'
batch.write_text('@echo off\n'
    + 'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    + '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /TC /O2 /MD /D_CRT_SECURE_NO_WARNINGS '
    + f'/I"{work}" /Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/wws_early.c"\n')
subprocess.run(['cmd', '/c', str(batch)], cwd=root, check=True)
raise SystemExit(subprocess.run([str(work / 'test.exe')], timeout=60).returncode)
