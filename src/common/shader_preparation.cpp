#include <algorithm>
#include <array>
#include <atomic>
#include <fstream>
#include <span>
#include <thread>

#include "common/shader_recipes.h"
#include "common/shadows.h"
#include "core/log.h"
#include "gpu/compiler.h"

namespace bodycount {
namespace {
using namespace warmup;
using gpu::ShaderStage;
using gpu::ShaderTarget;
using Bytes = std::vector<uint8_t>;

struct Program {
    ShaderStage stage;
    std::span<const uint32_t> words;
};

bool Compile(const Program& source, const ShaderRecipe& recipe, Bytes& dxil) {
    std::vector<uint32_t> code(source.words.begin(), source.words.end());
    const bool vertex = source.stage == ShaderStage::Vertex;
    gpu::ShaderInfo info;
    if (recipe.layout) {
        if (!vertex) return false;
        // Reproduce the TU1 vertex declaration linker. This declaration also
        // exchanges fetches 7 and 8 before applying the component selections.
        if (recipe.source == 637) {
            if (code.size() < 30) return false;
            std::swap_ranges(code.begin() + 21, code.begin() + 24, code.begin() + 24);
        }
        gpu::TranslateShader(source.stage, code.data(), code.size(), {}, info);
        const auto& layout = kLayouts[recipe.layout];
        if (info.fetches.size() != layout.count) return false;
        for (size_t i = 0; i < layout.count; ++i) {
            const size_t word = 3 * info.fetches[i].address + 1;
            if (word >= code.size()) return false;
            code[word] = (code[word] & ~0xfffu) | layout.swizzles[i];
        }
    }
    auto build = [&](ShaderTarget target, Bytes& result) {
        gpu::ShaderOptions options;
        options.vpos_reg = recipe.vpos;
        options.sampler_heap = target == ShaderTarget::Dxil;
        const auto hlsl = gpu::TranslateShader(source.stage, code.data(), code.size(), options, info, target);
        const auto* profile = target == ShaderTarget::Dxbc ? (vertex ? L"vs_5_0" : L"ps_5_0")
                                                          : (vertex ? L"vs_6_0" : L"ps_6_0");
        return !info.unknown && !info.memexport && gpu::CompileHlsl(hlsl, profile, result, target);
    };
    Bytes code_out;
#ifdef _WIN32
    if (!build(ShaderTarget::Dxil, dxil) || !build(ShaderTarget::Dxbc, code_out)) return false;
#endif
    return build(ShaderTarget::Spirv, code_out);
}
}  // namespace

int PrepareShaders(const std::filesystem::path& assets) {
    // The recipe indices refer to this exact ordered library, extracted by setup.
    std::ifstream file(assets / "pc/shader-inputs.dat", std::ios::binary);
    std::vector<uint32_t> words(592080 / 4);
    if (!file.read(reinterpret_cast<char*>(words.data()), words.size() * 4) || file.peek() != EOF ||
        gpu::Hash64(words.data(), words.size() * 4) != 0xc337428f59e770f4ULL) return 1;
    std::span<const uint32_t> data(words);
    std::vector<Program> library;
    while (!data.empty()) {
        if (data.size() < 2 || data[0] > 1 || !data[1] || data[1] % 12 || data[1] / 4 > data.size() - 2) return 1;
        library.push_back({ShaderStage(data[0]), data.subspan(2, data[1] / 4)});
        data = data.subspan(2 + data[1] / 4);
    }
    static const shadows::Hooks hooks;
    gpu::g_shader_hooks = &hooks;
    // Use the runtime's own compiler and lookup keys. A repeat setup only
    // compiles missing or damaged records and keeps variants learned in play.
    std::array<Bytes, std::size(kVariants) + 1> dxil;
    std::atomic<size_t> next = 0;
    std::atomic<bool> failed = false;
    auto work = [&] {
        while (!failed) {
            const size_t i = next++;
            if (i >= std::size(kVariants)) break;
            const auto& recipe = kVariants[i];
            if (recipe.source >= library.size() || !Compile(library[recipe.source], recipe, dxil[i + 1])) {
                LOGE("Could not prepare Bodycount shader variant %zu", i);
                failed = true;
            }
        }
    };
    std::vector<std::thread> workers;
    const unsigned count = std::clamp(std::thread::hardware_concurrency() / 2, 1u, 6u);
    for (unsigned i = 1; i < count; ++i) workers.emplace_back(work);
    work();
    for (auto& worker : workers) worker.join();
    if (failed || !gpu::PrepareVulkanPassShaders()) return 1;
#ifdef _WIN32
    if (!gpu::PrepareD3D12PassShaders() || !gpu::PrepareD3D11PassShaders()) return 1;
#endif
    if (!gpu::PrepareShaderCaches()) return 1;
#ifdef _WIN32
    std::vector<gpu::PipelineInput> pipelines;
    for (const auto& draw : kDraws) {
        auto state = kStates[draw.state];
        for (uint32_t samples = 1; samples <= (draw.multisample ? 4u : 1u); samples *= 2) {
            state[5] = samples;
            pipelines.push_back({dxil[draw.vs], dxil[draw.ps], state});
        }
    }
    // A D3D11 or Vulkan machine may have no D3D12 device or driver blob support.
    if (!gpu::PrepareD3D12Pipelines(pipelines)) return 2;
#endif
    return 0;
}
}  // namespace bodycount
