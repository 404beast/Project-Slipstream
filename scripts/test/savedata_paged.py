"""A save read into memory the title pages itself, with the production cellSaveData.c.

No game, GPU or private inputs. --before-fix hands the absent pages to the C
library, as the runtime did, to show that the test catches the fault.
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
work = root / 'scratch/savedata-paged'
work.mkdir(parents=True, exist_ok=True)
batch = work / 'build.cmd'
batch.write_text('@echo off\n'
    + 'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    + '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /O2 /MD /D_CRT_SECURE_NO_WARNINGS '
    + ('/DBEFORE_FIX ' if args.before_fix else '')
    + f'/I"{runtime}/libs/system" /I"{runtime}/include" /I"{runtime}" '
    + f'/Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/savedata_paged.c" /link /OPT:REF\n')
subprocess.run(['cmd', '/c', str(batch)], cwd=root, check=True)
raise SystemExit(subprocess.run([str(work / 'test.exe'), str(work / 'save')], timeout=60).returncode)
