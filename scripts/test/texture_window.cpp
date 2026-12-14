// Draws with production window sampling on WARP and checks what was read.
// The surface is 64x64. A 16x8 window in it holds 0 (clamp) or 1 (border);
// everything beside it holds 1000.
#include <windows.h>
#include <d3d11.h>
#include <d3dcompiler.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
typedef unsigned u32;
#define RSX_TEX_UNITS 16
static int fp_interp_cfg(void) { return 0; }
static u32 s_pso_border, s_pso_border_col[16], fp_addr;
static char hlsl[65536];
#include "extracted.inc"

#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
static const char program[] =
    "cbuffer C : register(b1) { float4 rsx_texscale[4]; };\n"
    "cbuffer D : register(b0) { float4 uv0; };\n"   /* start and size of the coordinates */
    "Texture2D rsx_tex[16] : register(t0); SamplerState rsx_samp[16] : register(s0);\n"
    "struct PSInput { float4 p : SV_POSITION; float4 tc0 : TEXCOORD0; };\n"
    "PSInput vs(uint i : SV_VertexID) { PSInput o; float2 q = float2((i << 1) & 2, i & 2);\n"
    " o.p = float4(q * float2(2, -2) + float2(-1, 1), 0, 1); o.tc0 = float4(uv0.xy + q * uv0.zw, 0, 1); return o; }\n"
    "float4 main(PSInput input) : SV_TARGET { float4 _v = (float4)(rsx_tex[0].Sample(rsx_samp[0], ((input.tc0).xyzw).xy)); return _v; }\n";
static ID3D11Device* dev; static ID3D11DeviceContext* ctx;

static ID3D11Buffer* constants(const float* f, UINT n)
{
    D3D11_BUFFER_DESC d = {}; d.ByteWidth = n * 4; d.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    D3D11_SUBRESOURCE_DATA s = { f }; ID3D11Buffer* b = nullptr;
    CHECK(SUCCEEDED(dev->CreateBuffer(&d, &s, &b))); return b;
}
static std::vector<float> draw(int wy, float inside, const float uv[4], const float scale[4], int w, int h)
{
    std::vector<float> texels(64 * 64 * 4, 1000.0f);
    for (int y = wy; y < wy + 8; y++) for (int x = 0; x < 16 * 4; x++) texels[y * 256 + x] = inside;
    D3D11_TEXTURE2D_DESC td = {}; td.Width = td.Height = 64; td.MipLevels = td.ArraySize = 1;
    td.Format = DXGI_FORMAT_R32G32B32A32_FLOAT; td.SampleDesc.Count = 1; td.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    D3D11_SUBRESOURCE_DATA sd = { texels.data(), 1024 };
    ID3D11Texture2D *tex, *rt, *st; ID3D11ShaderResourceView* srv; ID3D11RenderTargetView* rtv;
    CHECK(SUCCEEDED(dev->CreateTexture2D(&td, &sd, &tex))); CHECK(SUCCEEDED(dev->CreateShaderResourceView(tex, nullptr, &srv)));
    td.Width = w; td.Height = h; td.BindFlags = D3D11_BIND_RENDER_TARGET;
    CHECK(SUCCEEDED(dev->CreateTexture2D(&td, nullptr, &rt))); CHECK(SUCCEEDED(dev->CreateRenderTargetView(rt, nullptr, &rtv)));
    td.BindFlags = 0; td.Usage = D3D11_USAGE_STAGING; td.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    CHECK(SUCCEEDED(dev->CreateTexture2D(&td, nullptr, &st)));
    ID3DBlob *v = nullptr, *p = nullptr, *e = nullptr;
    HRESULT hr = D3DCompile(hlsl, strlen(hlsl), "window", nullptr, nullptr, "vs", "vs_5_0", 0, 0, &v, &e);
    if (SUCCEEDED(hr)) hr = D3DCompile(hlsl, strlen(hlsl), "window", nullptr, nullptr, "main", "ps_5_0", 0, 0, &p, &e);
    if (FAILED(hr)) { printf("%s\n%s\n", hlsl, e ? (char*)e->GetBufferPointer() : ""); exit(1); }
    ID3D11VertexShader* vs; ID3D11PixelShader* ps; ID3D11SamplerState* ss;
    CHECK(SUCCEEDED(dev->CreateVertexShader(v->GetBufferPointer(), v->GetBufferSize(), nullptr, &vs)));
    CHECK(SUCCEEDED(dev->CreatePixelShader(p->GetBufferPointer(), p->GetBufferSize(), nullptr, &ps)));
    D3D11_SAMPLER_DESC s = {}; s.Filter = D3D11_FILTER_ANISOTROPIC; s.MaxAnisotropy = 16; s.MaxLOD = 99;
    s.AddressU = s.AddressV = s.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP; s.ComparisonFunc = D3D11_COMPARISON_NEVER;
    CHECK(SUCCEEDED(dev->CreateSamplerState(&s, &ss)));
    float sc[16] = { scale[0], scale[1], scale[2], scale[3] };
    ID3D11Buffer *b0 = constants(uv, 4), *b1 = constants(sc, 16);
    D3D11_VIEWPORT vp = { 0, 0, (float)w, (float)h, 0, 1 };
    ctx->RSSetViewports(1, &vp); ctx->OMSetRenderTargets(1, &rtv, nullptr);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(vs, nullptr, 0); ctx->PSSetShader(ps, nullptr, 0); ctx->VSSetConstantBuffers(0, 1, &b0);
    ctx->PSSetConstantBuffers(1, 1, &b1); ctx->PSSetShaderResources(0, 1, &srv); ctx->PSSetSamplers(0, 1, &ss);
    ctx->Draw(3, 0); ctx->CopyResource(st, rt);
    D3D11_MAPPED_SUBRESOURCE m; CHECK(SUCCEEDED(ctx->Map(st, 0, D3D11_MAP_READ, 0, &m)));
    std::vector<float> out;
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) out.push_back(((float*)((char*)m.pData + y * m.RowPitch))[x * 4]);
    ctx->Unmap(st, 0); return out;
}

int main(int argc, char** argv)
{
    const char* off = argc > 1 ? argv[1] : "";
    CHECK(SUCCEEDED(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_WARP, nullptr, 0, nullptr, 0, D3D11_SDK_VERSION,
                                      &dev, nullptr, &ctx)));
    /* Clamp: a 4:1 reduction in its last row. The row below, there only for the
     * slope, is clamped to nearly the same place, as in the game's glow. */
    if (!strcmp(off, "") || !strcmp(off, "RSX_TEX_WINDOW_ANISO")) {
        strcpy(hlsl, program);
        CHECK(fp_scale_unit(hlsl, sizeof hlsl, 0, 0, nullptr) == 1);
        const float uv[4] = { 0.5f, 4.9f, 16, 5 };
        const float sc[4] = { 1 / 64.0f, 1 / 64.0f, -15.5f / 64, -7.5f / 64 };
        std::vector<float> r = draw(0, 0.0f, uv, sc, 4, 1);
        float worst = 0; for (float f : r) worst = fmaxf(worst, fabsf(f));
        CHECK(*off ? worst > 1.0f : worst == 0.0f);
        printf("%s: largest value read from a black window: %g\n", *off ? "old (anisotropic)" : "clamp", worst);
    }
    /* Border: a window that starts at row 8, read from 8 texels before it to 8
     * after it. Colour 0 outside, 1 inside, a blend at the edge, never 1000. */
    if (!strcmp(off, "") || !strcmp(off, "RSX_TEX_WINDOW_BORDER")) {
        strcpy(hlsl, program);
        s_pso_border = 0x10001u; s_pso_border_col[0] = 0;
        CHECK(fp_scale_unit(hlsl, sizeof hlsl, 0, 0, nullptr) == 1);
        apply_border();
        const float uv[4] = { -8, -8, 32, 24 };
        const float ox = *off ? 0.0f : -(8388608.0f + 16), oy = *off ? 8 / 64.0f : -(8388608.0f + 8 * 4096 + 8);
        const float sc[4] = { 1 / 64.0f, 1 / 64.0f, ox, oy };
        std::vector<float> r = draw(8, 1.0f, uv, sc, 32, 24);
        float worst = 0; for (float f : r) worst = fmaxf(worst, f);
        if (!*off) {
            for (int y = 0; y < 24; y++) for (int x = 0; x < 32; x++) {
                const bool in = x >= 8 && x < 24 && y >= 8 && y < 16;
                CHECK(fabsf(r[y * 32 + x] - (in ? 1.0f : 0.0f)) < 1e-4f);
            }
            /* Half a texel over the edge: half of each. */
            const float uv2[4] = { 15.5f, 4, 1, 0 };
            CHECK(fabsf(draw(8, 1.0f, uv2, sc, 1, 1)[0] - 0.5f) < 0.01f);
        } else CHECK(worst > 1.0f);
        printf("%s: largest value read: %g\n", *off ? "old (surface edges)" : "border", worst);
    }
    puts("PASS");
    return 0;
}
