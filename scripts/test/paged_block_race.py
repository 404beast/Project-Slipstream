"""A title's own pager swapping pages under other threads, with the runtime's vm_paged.h.

No game, GPU or private inputs. --before-fix maps by committing and copying, as
the runtime did, to show that the test catches the fault.
"""
import argparse
import os
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--before-fix', action='store_true')
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream')).resolve()
work = root / 'scratch/paged-block-race'
work.mkdir(parents=True, exist_ok=True)
batch = work / 'build.cmd'
batch.write_text('@echo off\n'
    + 'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    + '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /TC /O2 /MD /D_CRT_SECURE_NO_WARNINGS '
    + ('/DBEFORE_FIX ' if args.before_fix else '')
    + f'/I"{runtime}/runtime/memory" /Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/paged_block_race.c"\n')
subprocess.run(['cmd', '/c', str(batch)], cwd=root, check=True)
raise SystemExit(subprocess.run([str(work / 'test.exe')], timeout=300).returncode)
