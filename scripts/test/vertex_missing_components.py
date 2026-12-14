"""Components an enabled vertex array does not supply are 0, 0, 0, 1.

A disabled array feeds the constant vertex register; an enabled one with fewer
than four components must not take its missing ones from there.
"""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile

root=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--runtime',type=Path,default=Path(os.environ.get('PS3RECOMP_DIR',root.parent/'ps3recomp-slipstream')))
runtime=parser.parse_args().runtime.resolve()
(root/'scratch').mkdir(exist_ok=True)
work=Path(tempfile.mkdtemp(prefix='vertex-missing-',dir=root/'scratch'))
(work/'t.c').write_text(r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "rsx_vertex_fetch.h"
static u8 mem[4096]; u8* vm_base=mem;
u32 cellGcmResolveLocated(int l,u32 o){(void)l;return o;}
u32 cellGcmResolveOffset(u32 o){return o;}
static rsx_state st;
static int same(const float* a,float x,float y,float z,float w){return a[0]==x&&a[1]==y&&a[2]==z&&a[3]==w;}
int main(int argc,char** argv){
    const int old=argc>1; float o[4]; int bad=0;
    const u8 f[12]={0x40,0,0,0, 0x40,0x40,0,0, 0x40,0x80,0,0};            /* 2, 3, 4 big-endian */
    memcpy(mem+64,f,12);
    for(int k=0;k<4;k++) st.vertex_data4f[0][k]=k==3?0.0f:9.0f;           /* w = 0 left by an earlier draw */
    st.vertex_attribs[0].enabled=1; st.vertex_attribs[0].type=2; st.vertex_attribs[0].stride=16; st.vertex_attribs[0].offset=64;
    st.vertex_attribs[0].size=3; rsx_fetch_attrib(&st,0,0,o); bad|=!same(o,2,3,4,old?0.0f:1.0f);
    st.vertex_attribs[0].size=1; rsx_fetch_attrib(&st,0,0,o); bad|=old?!same(o,2,9,9,0):!same(o,2,0,0,1);
    st.vertex_attribs[0].enabled=0; rsx_fetch_attrib(&st,0,0,o); bad|=!same(o,9,9,9,0);
    puts(bad?"FAIL":"ok"); return bad;
}
''',encoding='ascii')
(work/'build.cmd').write_text(f'''@echo off
set "PATH=C:\\Program Files (x86)\\Microsoft Visual Studio\\Installer;%PATH%"
call "C:\\Program Files\\Microsoft Visual Studio\\2022\\Community\\VC\\Auxiliary\\Build\\vcvars64.bat" >nul
if errorlevel 1 exit /b 1
"C:\\Program Files\\LLVM\\bin\\clang-cl.exe" /nologo /O2 /MD /D_CRT_SECURE_NO_WARNINGS /I"{runtime}/include" /I"{runtime}/libs/video" /Fo"{work}/" /Fe"{work}/t.exe" "{work}/t.c" "{runtime}/libs/video/rsx_vertex_fetch.c"
''',encoding='ascii')
subprocess.run(['cmd','/c',str(work/'build.cmd')],check=True)
env={k:v for k,v in os.environ.items() if k!='RSX_VTX_FILL'}
subprocess.run([str(work/'t.exe')],env=env,check=True)
subprocess.run([str(work/'t.exe'),'old'],env=dict(env,RSX_VTX_FILL='0'),check=True)
print('PASS missing components: 0,0,0,1 from an array, the register without one, RSX_VTX_FILL=0 as before')
