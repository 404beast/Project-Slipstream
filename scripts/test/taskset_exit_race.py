"""SPURS task creation against task exit, with the production code of spu_workload.c.

No game, GPU or private inputs. --before-fix REV takes the code from that
revision of the runtime checkout instead, to show that the test catches the fault.
"""
import argparse
import os
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--before-fix', metavar='REV')
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream')).resolve()
work = root / 'scratch/taskset-exit-race'
work.mkdir(parents=True, exist_ok=True)
name = 'runtime/spu/spu_workload.c'
if args.before_fix:
    source = subprocess.run(['git', '-C', str(runtime), 'show', f'{args.before_fix}:{name}'],
                            check=True, capture_output=True).stdout.decode('utf-8')
else:
    source = (runtime / name).read_text(encoding='utf-8')
source = source.replace('\r\n', '\n')
block = source[source.index('#define TS_TRACK 8'):source.index('static void spu_async_run(')]
(work / 'block.inc').write_text(block, encoding='utf-8')
batch = work / 'build.cmd'
batch.write_text('@echo off\n'
    + 'call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul\n'
    + '"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /TC /O2 /MD /D_CRT_SECURE_NO_WARNINGS '
    + ('/DBEFORE_FIX ' if args.before_fix else '')
    + f'/I"{work}" /Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/taskset_exit_race.c"\n')
subprocess.run(['cmd', '/c', str(batch)], cwd=root, check=True)
raise SystemExit(subprocess.run([str(work / 'test.exe')], timeout=300).returncode)
