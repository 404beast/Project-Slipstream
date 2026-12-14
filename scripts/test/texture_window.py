"""Reads of a picture that is a window into a larger surface stay inside it
(fp_scale_unit, fp_border_unit). Production shader rewriting, run on WARP,
without a game."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream'))
(root / 'scratch').mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(prefix='texture-window-', dir=root / 'scratch'))
source = (runtime / 'libs/video/rsx_d3d12_backend.c').read_text(encoding='utf-8')


def cut(first, last, after=''):
    start = source.index(first, source.index(after) if after else 0)
    return source[start:source.index(last, start)]


functions = cut('static int tex_window_clamp_on(void)\n{', '/* Wrap every sample of unit `u` in rsx_dz')
functions += cut('static int tex_window_border_on(void)\n{', 'static int tex_border_on(void)\n')
border = cut('    if (s_pso_border) {\n        int np = 0;', '    /* Units bound to the depth copy')
(work / 'extracted.inc').write_text(functions + 'static void apply_border(void)\n{\n' + border + '}\n', encoding='utf-8')
(work / 'build.cmd').write_text(f'''@echo off
set "PATH=C:\\Program Files (x86)\\Microsoft Visual Studio\\Installer;%PATH%"
call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /O2 /MD /EHsc /D_CRT_SECURE_NO_WARNINGS /I"{work}" /Fo"{work}/test.obj" /Fe"{work}/test.exe" "{root}/scripts/test/texture_window.cpp" /link d3d11.lib d3dcompiler.lib
''')
subprocess.run(['cmd', '/c', str(work / 'build.cmd')], check=True)
env = {k: v for k, v in os.environ.items() if not k.startswith('RSX_TEX_WINDOW')}
subprocess.run([str(work / 'test.exe')], env=env, check=True)
for switch, value in (('RSX_TEX_WINDOW_ANISO', '1'), ('RSX_TEX_WINDOW_BORDER', '0')):
    subprocess.run([str(work / 'test.exe'), switch], env=dict(env, **{switch: value}), check=True)
