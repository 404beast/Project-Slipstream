"""A texture window on a scaled target stops before rows its draws may have
left alone (tex_window_edge). Production code, plain C, without a game."""
import os
from pathlib import Path
import subprocess
import tempfile

root = Path(__file__).resolve().parents[2]
runtime = Path(os.environ.get('PS3RECOMP_DIR', root.parent / 'ps3recomp-slipstream'))
(root / 'scratch').mkdir(exist_ok=True)
work = Path(tempfile.mkdtemp(prefix='texture-window-edge-', dir=root / 'scratch'))
source = (runtime / 'libs/video/rsx_d3d12_backend.c').read_text(encoding='utf-8')
start = source.index('static float tex_window_edge(')
function = source[start:source.index('\n}\n', start) + 3]
(work / 'test.c').write_text('''#include <math.h>
#include <stdio.h>
typedef unsigned u32;
''' + function + '''
/* Every row the edge sample gives weight to has its centre at or before the
 * guest's last texel centre, so the draw that covers that texel covers it. */
static int past(float e, u32 n, float guest, u32 host)
{
    const double y = (double)e * host - 0.5, r = floor(y + 0.5);
    const int last = fabs(y - r) < 0.004 ? (int)r : (int)floor(y) + 1;
    return last + 0.5 > ((double)n - 0.5) * host / guest + 1e-2;
}
int main(void)
{
    static const u32 hosts[] = { 1080, 1440, 1620, 2160 };
    int bad = 0;
    for (int k = 0; k < 4; k++)
        for (u32 n = 1; n < 1080; n++) {
            const float e = tex_window_edge(n, 1080.0f, hosts[k]);
            if (past(e, n, 1080.0f, hosts[k])) { printf("%u rows: window %u reads past its edge\\n", hosts[k], n); bad++; }
            /* and no further back than two host rows */
            if (((double)n - 0.5) / 1080.0 - e > 2.0 / hosts[k]) { printf("%u rows: window %u cut short\\n", hosts[k], n); bad++; }
            if (hosts[k] == 1080 && e != ((float)n - 0.5f) / 1080.0f) { printf("window %u changed on an unscaled target\\n", n); bad++; }
        }
    if (!bad) puts("texture window edge: ok");
    return bad != 0;
}
''', encoding='utf-8')
subprocess.run([r'C:\Program Files\LLVM\bin\clang.exe', '-O1', '-D_CRT_SECURE_NO_WARNINGS',
                '-o', str(work / 'test.exe'), str(work / 'test.c')], check=True)
subprocess.run([str(work / 'test.exe')], check=True)
