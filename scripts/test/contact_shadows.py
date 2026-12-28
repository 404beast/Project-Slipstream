"""Game-free test of the contact shadows (RSX_AO, libs/video/rsx_ao.inc).

Runs the renderer's own shaders in Windows' software Direct3D 11 over a made-up
scene: flat ground, a box standing on it, sky. The ground in the open and the
sky must stay untouched, the ground at the box's foot must darken, the
shadow must end within its radius, and neither the ground behind the box's upper
edge nor the ground at grazing angles may get a dark line. A second time as the
cars get them: the depth without the box is kept first (ps_keep), then only the
box may change, darkest where it meets the ground and never below 0.55. Also: the camera is
read from a real kind of matrix (field of view, near distance), and a flat or
broken one is refused. --runtime picks another runtime folder.
"""
import argparse, subprocess, sys, tempfile
from pathlib import Path

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--runtime", type=Path, default=Path(__file__).resolve().parents[3] / "ps3recomp-slipstream")
ap.add_argument("--inc", type=Path); ap.add_argument("--picture", type=Path, help="write the shadows as a PGM file")
a = ap.parse_args()
inc = (a.inc or a.runtime / "libs/video/rsx_ao.inc").resolve()
text = inc.read_text(encoding="utf-8")
# getenv_cache.h keeps one name per call site: a helper that takes the name must go round it.
if "(getenv)(name)" not in text or " getenv(name)" in text: sys.exit("FAILED: a setting is read through the per-site getenv cache")
C = r'''
#define COBJMACROS
#include <windows.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <math.h>
#include <stdio.h>
#pragma comment(lib, "d3d11.lib")
#pragma comment(lib, "d3dcompiler.lib")
#pragma comment(lib, "dxguid.lib")
#define AO_TEST 1
#include INC
#define W 960
#define H 540
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); return 1; } } while (0)
static float z[W * H], bare[W * H], dist_[W * H], got[W * H], again[W * H]; static int what[W * H];   /* 0 sky, 1 ground, 2 box front, 3 box top */
static float hitx[W * H], hitz[W * H];
static ID3D11Device* dev; static ID3D11DeviceContext* ctx;
static ID3D11PixelShader* ps(const char* name, int ms, int* ok) {
    D3D_SHADER_MACRO m[] = { {"N","12"}, {"T","5"}, {ms ? "MS" : NULL, "1"}, {NULL, NULL} };
    ID3DBlob *b = NULL, *e = NULL; ID3D11PixelShader* p = NULL;
    HRESULT hr = D3DCompile(ao_hlsl, sizeof ao_hlsl - 1, "ao", m, NULL, name, "ps_5_0", D3DCOMPILE_OPTIMIZATION_LEVEL3, 0, &b, &e);
    if (FAILED(hr)) { printf("%s: %s\n", name, e ? (char*)ID3D10Blob_GetBufferPointer(e) : "?"); *ok = 0; return NULL; }
    ID3D11Device_CreatePixelShader(dev, ID3D10Blob_GetBufferPointer(b), ID3D10Blob_GetBufferSize(b), NULL, &p); return p; }
static ID3D11Texture2D* tex(int w, int h, DXGI_FORMAT f, const void* d, int pitch, ID3D11ShaderResourceView** sv, ID3D11RenderTargetView** rv) {
    D3D11_TEXTURE2D_DESC t = {0}; t.Width = w; t.Height = h; t.MipLevels = t.ArraySize = 1; t.Format = f; t.SampleDesc.Count = 1;
    t.BindFlags = D3D11_BIND_SHADER_RESOURCE | (rv ? D3D11_BIND_RENDER_TARGET : 0);
    D3D11_SUBRESOURCE_DATA s = { d, pitch, 0 }; ID3D11Texture2D* x = NULL;
    ID3D11Device_CreateTexture2D(dev, &t, d ? &s : NULL, &x);
    ID3D11Device_CreateShaderResourceView(dev, (ID3D11Resource*)x, NULL, sv);
    if (rv) ID3D11Device_CreateRenderTargetView(dev, (ID3D11Resource*)x, NULL, rv);
    return x; }
int main(int argc, char** argv)
{
    /* The camera, as GT6 gives it: a rotated view, 16:9, near 0.0952, clip depth -1 to 1. */
    const float fx = 1.1803f, fy = 2.0983f, A = 1.000099f, B = -0.1905f, sc[1] = {0.5f}, of[1] = {0.5f};
    const float t = 0.7f, cs = cosf(t), sn = sinf(t);
    float m[16] = { fx * cs, 0, fx * sn, 30, 0, fy, 0, -12, -A * sn, 0, A * cs, A * 50 + B, -sn, 0, cs, 50 };
    AoCam c; CHECK(ao_camera(m, sc, of, &c));
    CHECK(fabsf(c.fx - fx) < 1e-3 && fabsf(c.fy - fy) < 1e-3 && fabsf(c.a - A) < 1e-5 && fabsf(c.b - B) < 1e-3);
    float flat[16] = { 0.0156f,0,0,-1, 0,-0.0278f,0,1, 0,0,0,0, 0,0,0,1 }; AoCam no; CHECK(!ao_camera(flat, sc, of, &no));
    float zero[16] = {0}; CHECK(!ao_camera(zero, sc, of, &no));
    float bad[16]; memcpy(bad, m, sizeof m); bad[8] += 0.1f; CHECK(!ao_camera(bad, sc, of, &no));
    /* 1.5 m over the ground, a box 1.4 m high and 2 m wide, its front 6 m ahead, 3 m deep. */
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) {
        const float dx = ((x + 0.5f) / W * 2 - 1) / fx, dy = -((y + 0.5f) / H * 2 - 1) / fy; const int i = y * W + x;
        float w = 1e9f; what[i] = 0;
        if (dy < 0) { w = 1.5f / -dy; what[i] = 1; }
        bare[i] = w <= 900 ? (A + B / w) * 0.5f + 0.5f : 1.0f;
        if (fabsf(dx * 6) < 1 && 1.5f + dy * 6 < 1.4f && 1.5f + dy * 6 > 0) { w = 6; what[i] = 2; }
        else if (dy < 0) { const float q = 0.1f / -dy; if (q > 6 && q < 9 && fabsf(dx * q) < 1) { w = q; what[i] = 3; } }
        if (what[i] && w > 900) { what[i] = 0; w = 1e9f; }
        hitx[i] = dx * w; hitz[i] = w; dist_[i] = w;
        z[i] = what[i] ? (A + B / w) * 0.5f + 0.5f : 1.0f; }
    D3D_FEATURE_LEVEL fl = D3D_FEATURE_LEVEL_11_0;
    CHECK(SUCCEEDED(D3D11CreateDevice(NULL, D3D_DRIVER_TYPE_WARP, NULL, 0, &fl, 1, D3D11_SDK_VERSION, &dev, NULL, &ctx)));
    int ok = 1; ID3D11PixelShader *p0 = ps("ps_dist", 0, &ok), *p1 = ps("ps_ao", 0, &ok), *p2 = ps("ps_out", 0, &ok), *p3 = ps("ps_keep", 0, &ok);
    ps("ps_dist", 1, &ok); ps("ps_out", 1, &ok); ps("ps_keep", 1, &ok); CHECK(ok);
    const D3D_SHADER_MACRO vm[] = { {"N","12"}, {"T","5"}, {NULL, NULL} };
    ID3DBlob* vb = NULL; ID3D11VertexShader* vs = NULL;
    CHECK(SUCCEEDED(D3DCompile(ao_hlsl, sizeof ao_hlsl - 1, "ao", vm, NULL, "vs", "vs_5_0", 0, 0, &vb, NULL)));
    ID3D11Device_CreateVertexShader(dev, ID3D10Blob_GetBufferPointer(vb), ID3D10Blob_GetBufferSize(vb), NULL, &vs);
    ID3D11ShaderResourceView *sz, *sb, *sw, *sa, *sk, *so; ID3D11RenderTargetView *rw, *ra, *rk, *ro;
    tex(W, H, DXGI_FORMAT_R32_FLOAT, z, W * 4, &sz, NULL); tex(W, H, DXGI_FORMAT_R32_FLOAT, bare, W * 4, &sb, NULL); tex(W, H, DXGI_FORMAT_R32_FLOAT, NULL, 0, &sk, &rk); tex(W / 2, H / 2, DXGI_FORMAT_R32_FLOAT, NULL, 0, &sw, &rw);
    tex(W / 2, H / 2, DXGI_FORMAT_R8_UNORM, NULL, 0, &sa, &ra); ID3D11Texture2D* out = tex(W, H, DXGI_FORMAT_R32G32B32A32_FLOAT, NULL, 0, &so, &ro);
    const float R = 0.7f; float k[16] = { c.fx, c.fy, c.a, c.b, 0.5f, 0.5f, R, 1, 0, 0, W, H, W / 2, H / 2, H / 16.0f, 0 };
    D3D11_BUFFER_DESC bd = { sizeof k, D3D11_USAGE_DEFAULT, D3D11_BIND_CONSTANT_BUFFER, 0, 0, 0 }; D3D11_SUBRESOURCE_DATA sd = { k, 0, 0 };
    ID3D11Buffer* cb; ID3D11Device_CreateBuffer(dev, &bd, &sd, &cb);
    ID3D11DeviceContext_PSSetConstantBuffers(ctx, 0, 1, &cb); ID3D11DeviceContext_VSSetShader(ctx, vs, NULL, 0);
    ID3D11DeviceContext_IASetPrimitiveTopology(ctx, D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    D3D11_TEXTURE2D_DESC td; ID3D11Texture2D_GetDesc(out, &td); td.Usage = D3D11_USAGE_STAGING; td.BindFlags = 0; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    ID3D11Texture2D* st; ID3D11Device_CreateTexture2D(dev, &td, NULL, &st);
    for (int run = 0; run < 2; run++) {   /* 1: the cars' way, after the depth without the box was kept */
        k[15] = (float)run; k[7] = run ? 0.8f : 1; ID3D11DeviceContext_UpdateSubresource(ctx, (ID3D11Resource*)cb, 0, NULL, k, 0, 0);
        for (int p = run ? -1 : 0; p < 3; p++) {
            ID3D11ShaderResourceView *s[4] = { p < 0 ? sb : sz, p > 0 ? sw : NULL, p > 1 ? sa : NULL, p < 0 ? NULL : sk }, *none[4] = {0};
            ID3D11RenderTargetView* r = p < 0 ? rk : p == 0 ? rw : p == 1 ? ra : ro;
            D3D11_VIEWPORT v = { 0, 0, p == 2 || p < 0 ? W : W / 2, p == 2 || p < 0 ? H : H / 2, 0, 1 };
            ID3D11DeviceContext_PSSetShaderResources(ctx, 0, 4, none);
            ID3D11DeviceContext_OMSetRenderTargets(ctx, 1, &r, NULL); ID3D11DeviceContext_PSSetShaderResources(ctx, 0, 4, s);
            ID3D11DeviceContext_RSSetViewports(ctx, 1, &v); ID3D11DeviceContext_PSSetShader(ctx, p < 0 ? p3 : p == 0 ? p0 : p == 1 ? p1 : p2, NULL, 0);
            ID3D11DeviceContext_Draw(ctx, 3, 0); }
        ID3D11DeviceContext_CopyResource(ctx, (ID3D11Resource*)st, (ID3D11Resource*)out);
        D3D11_MAPPED_SUBRESOURCE ms; CHECK(SUCCEEDED(ID3D11DeviceContext_Map(ctx, (ID3D11Resource*)st, 0, D3D11_MAP_READ, 0, &ms)));
        float* to = run ? again : got;
        for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) to[y * W + x] = ((float*)((char*)ms.pData + y * ms.RowPitch))[x * 4];
        ID3D11DeviceContext_Unmap(ctx, (ID3D11Resource*)st, 0); }
    if (argc > 1) { FILE* f = fopen(argv[1], "wb"); if (f) { fprintf(f, "P5 %d %d 255\n", W, H);
        for (int i = 0; i < W * H; i++) fputc((int)(got[i] * 255 + 0.5f), f); fclose(f); } }
    float sky = 1, open_ = 1, foot = 0, past = 1, top = 1, front = 1; int nfoot = 0;
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { const int i = y * W + x; const float g = got[i];
        if (!what[i]) { if (g < sky) sky = g; continue; }
        const float gx = fabsf(hitx[i]), gz = hitz[i];
        if (what[i] == 1) {
            if (gz < 6 && gz > 5.85f && gx < 0.8f) { foot += g; nfoot++; }
            else if (gz < 6 - R - 0.1f && gz > 2) { if (g < open_) open_ = g; }
            else if (gz > 9.2f + R || gx > 1.1f + R) { if (g < past) past = g; } }
        else if (what[i] == 3 && gz > 6.3f) { if (g < top) top = g; }
        else if (what[i] == 2 && 1.5f - 6 * ((y + 0.5f) / H * 2 - 1) / fy > R + 0.1f) { if (g < front) front = g; } }
    foot /= nfoot ? nfoot : 1;
    printf("sky %.3f; ground in front %.3f, at the foot of the box %.3f (%d pixels), beside and behind %.3f; box top %.3f, upper front %.3f\n", sky, open_, foot, nfoot, past, top, front);
    float other = 1, low = 0, least = 1, high = 1; int nlow = 0;
    for (int y = 0; y < H; y++) for (int x = 0; x < W; x++) { const int i = y * W + x; const float g = again[i];
        if (what[i] < 2) { if (g < other) other = g; continue; }
        if (g < least) least = g;
        const float up = 1.5f - 6 * ((y + 0.5f) / H * 2 - 1) / fy;
        if (what[i] == 2 && up < 0.12f && fabsf(hitx[i]) < 0.8f) { low += g; nlow++; }
        else if (what[i] == 2 && up > R + 0.1f && g < high) high = g; }
    low /= nlow ? nlow : 1;
    printf("only what is new: ground and sky %.3f; box where it stands %.3f (%d pixels), upper front %.3f, least %.3f\n", other, low, nlow, high, least);
    CHECK(other == 1); CHECK(nlow > 100 && low < 0.9f); CHECK(high > 0.95f); CHECK(least > 0.55f);
    CHECK(sky == 1); CHECK(open_ > 0.97f); CHECK(nfoot > 100 && foot < 0.75f && foot > 0.1f); CHECK(past > 0.9f); CHECK(top > 0.9f); CHECK(front > 0.95f);
    return 0;
}
'''
with tempfile.TemporaryDirectory() as td:
    td = Path(td); (td / "t.c").write_text(C.replace("INC", '"' + inc.as_posix() + '"', 1), encoding="utf-8")
    r = subprocess.run([r"C:\Program Files\LLVM\bin\clang-cl.exe", "/nologo", "/O2", "-w", "/D_CRT_SECURE_NO_WARNINGS", str(td / "t.c"),
                        f"/Fo{td / 't.obj'}", f"/Fe{td / 't.exe'}"], capture_output=True, text=True)
    if r.returncode: sys.exit((r.stdout + r.stderr)[:4000])
    q = subprocess.run([str(td / "t.exe")] + ([str(a.picture)] if a.picture else []), capture_output=True, text=True, timeout=60)
    print(q.stdout.strip()); print("PASS" if q.returncode == 0 else "FAILED"); sys.exit(q.returncode)
