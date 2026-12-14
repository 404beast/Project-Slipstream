"""Checking a WWS job list's address must not hold up memory mapping; with the code of cellSpurs.c.

No game, GPU or private inputs. --before-fix measures the VirtualQuery check (expected to fail).
"""
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream')).resolve()
work = root / 'scratch/wws-addr-contention'
work.mkdir(parents=True, exist_ok=True)
source = (runtime / 'libs/spurs/cellSpurs.c').read_text(encoding='utf-8')
start = source.index('static int wws_addr_ok(u32 ea, u32 size)')
(work / 'addr.inc').write_text(source[start:source.index('/* 1 when a WWS job list header at hd', start)], encoding='utf-8')
batch = work / 'build.cmd'
batch.write_text('@echo off\n'
    + 'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    + '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /TC /O2 /MD /D_CRT_SECURE_NO_WARNINGS '
    + f'/I"{work}" /Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/wws_addr_contention.c"\n')
subprocess.run(['cmd', '/c', str(batch)], cwd=root, check=True)
env = dict(os.environ)
if '--before-fix' in sys.argv:
    env['SPURS_WWS_QUERY'] = '1'
raise SystemExit(subprocess.run([str(work / 'test.exe')], timeout=600, env=env).returncode)
