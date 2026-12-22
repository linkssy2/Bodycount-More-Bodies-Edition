#pragma once
#include "gpu/shaders.h"

namespace bodycount::shadows {

inline constexpr uint64_t kAmbient = 0xF079B3A0A4A724C6ull;

struct Hooks final : gpu::ShaderHooks {
    InstructionHook PixelInstructions(uint64_t hash) const override {
        return hash == kAmbient ? Blend : nullptr;
    }

    static std::string Blend(uint32_t address, gpu::ShaderTarget target) {
        // TU1 has finished projecting the receiver. Save view X in the now
        // unused r7.w before the cube lookup reuses r2.y. View Y/Z survive.
        if (address == 75) return "r[7].w = r[2].y;";
        // r5.w is the bilinear depth comparison, before the cloud and distance masks.
        if (address != 95) return {};
        std::string code = R"(
        {
            float3 local = r[7].zyx;
            float3 margin = min(local, 1 - local);
            float edge = min(margin.x, min(margin.y, margin.z));
            [branch] if (r[4].x == 0 && edge < 0.08) {
                // The middle tile is top right. Hand it off to the bottom
                // left tile, and the top left (near) tile to the middle.
                bool outer = r[1].y >= c[17].y;
                float4 pos = float4(r[7].w, r[2].w, r[3].x, 1);
                float4 tile = outer ? c[24] : c[17];
                float4 h = outer
                    ? float4(dot(c[20], pos), dot(c[21], pos), dot(c[22], pos), dot(c[23], pos))
                    : float4(dot(c[13], pos), dot(c[14], pos), dot(c[15], pos), dot(c[16], pos));
                float3 q = 0.5 + h.xyz * float3(c[11].x, -c[11].y, 0.5) / max(h.w, 1e-6);
                [branch] if (h.w > 0 && all(q >= 0) && all(q <= 1)) {
                    // Match the guest's four point taps, packed depth, bias and weights.
                    float2 texel = (q.xy * tile.x + tile.yz) * c[253].z;
                    float2 f = frac(texel);
                    float4 lit;
                    [unroll] for (int tap = 0; tap < 4; ++tap) {
                        int2 xy = int2(texel) + int2(tap & 1, tap >> 1);
                        float4 depth = t3.Load(int3(xy, 0));
)";
        if (target == gpu::ShaderTarget::Dxbc) code += "                        depth = Swizzled(depth, 3);\n";
        return code + R"(
                        lit[tap] = step(q.z - tile.w, dot(depth.zxy, c[255].xyz));
                    }
                    float visibility = lerp(lerp(lit.x, lit.y, f.x), lerp(lit.z, lit.w, f.x), f.y);
                    if (outer) {
                        float3 fade = min(q, 1 - q) / max(c[12].yzw, 1e-6);
                        visibility = saturate(visibility + 1 - saturate(min(fade.x, min(fade.y, fade.z))));
                    }
                    r[5].w = lerp(visibility, r[5].w, smoothstep(0, 0.08, edge));
                }
            }
        })";
    }
};

}  // namespace bodycount::shadows
