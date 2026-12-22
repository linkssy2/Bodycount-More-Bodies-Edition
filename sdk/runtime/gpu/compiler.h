#pragma once
#include <array>
#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <span>
#include <string>
#include <vector>

#include "gpu/shaders.h"

// HLSL to DXIL or SPIR-V through dxcompiler.dll and dxil.dll beside the exe, or to DXBC through Windows'
// d3dcompiler_47.dll; each target's results kept in a file of its own under cache
namespace gpu {

// Optional, before renderer startup. Both hashes cover whole driver-neutral files.
void SetShaderPreload(ShaderTarget target, const std::filesystem::path& dir, uint64_t shaders_hash);
void SetD3D12Preload(const std::filesystem::path& dir, uint64_t shaders_hash, uint64_t pipelines_hash);
// Merge missing DXIL into the shader cache and return the pipeline file for D3D12 startup.
std::vector<uint8_t> PreloadD3D12();
// Setup only, before the game window or guest runtime exists.
bool PrepareShaderCaches();
bool PrepareD3D12PassShaders();
bool PrepareD3D11PassShaders();
bool PrepareVulkanPassShaders();
struct PipelineInput {
    std::span<const uint8_t> vs, ps;
    std::array<uint32_t, 20> state; // PipelineKey after its two shader hashes
};
bool PrepareD3D12Pipelines(std::span<const PipelineInput> inputs = {});

bool CompileHlsl(const std::string& hlsl, const wchar_t* profile, std::vector<uint8_t>& code,
                 ShaderTarget target = ShaderTarget::Dxil);
// the cached code only: false when the compiler is needed
bool FindHlsl(const std::string& hlsl, const wchar_t* profile, std::vector<uint8_t>& code,
              ShaderTarget target = ShaderTarget::Dxil);

// a translation's place in cache\shaders.bin, so its DXIL is found again without the HLSL
struct HlslKey {
    uint64_t key = 0;
    uint64_t check = 0;
};
HlslKey KeyHlsl(const std::string& hlsl, const wchar_t* profile);
bool FindDxil(const HlslKey& k, std::vector<uint8_t>& code, ShaderTarget target = ShaderTarget::Dxil);

// runs job on a shader build thread; first puts it ahead of the jobs waiting
void Post(std::function<void()> job, bool first = false);

// fast 64 bit hash for the caches
uint64_t Hash64(const void* data, size_t n, uint64_t seed = 0);

}  // namespace gpu
