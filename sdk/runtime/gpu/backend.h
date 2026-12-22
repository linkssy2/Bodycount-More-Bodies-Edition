#pragma once
#include <algorithm>
#include <atomic>
#include <bit>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <functional>
#include <memory>
#include <string>

#include "app/app.h"
#include "gpu/shader_object.h"
#include "gpu/state.h"

namespace gpu {

inline const uint8_t* VertexConstants(const State& s, const DrawArgs& a, float* ndc_scale) {
    return app::kGame.draw_constants ? app::kGame.draw_constants(s.vs->hash, a.count, s.consts, ndc_scale) : s.consts;
}

// Texture fetch offsets follow host texels. Give a manual filter the matching
// width for its interpolation weights without changing the guest's constant bank.
template <class Lookup>
const uint8_t* PixelConstants(const State& s, Lookup lookup) {
    constexpr uint32_t bytes = 256 * 16;
    const uint8_t* ps = s.consts + bytes;
    uint32_t slot = 0, component = 0;
    if (!s.ps || !s.fetch || !app::kGame.shadow_filter || !app::kGame.shadow_filter(s.ps->hash, slot, component) ||
        slot >= s.ps->info.textures.size() || component >= bytes / 4) return ps;
    const auto* atlas = lookup(s.ps->info.textures[slot], slot);
    if (!atlas || atlas->width != atlas->height || atlas->scale == 1.f) return ps;
    auto be = [](float value) { return __builtin_bswap32(std::bit_cast<uint32_t>(value)); };
    uint32_t guest = be(float(atlas->width));
    if (std::memcmp(ps + component * 4, &guest, 4)) return ps;
    uint32_t host = be(std::ceil(atlas->width * atlas->scale));
    thread_local uint8_t adjusted[bytes];
    std::memcpy(adjusted, ps, bytes);
    std::memcpy(adjusted + component * 4, &host, 4);
    if (app::kGame.shadow_bias) app::kGame.shadow_bias(adjusted, atlas->scale);
    return adjusted;
}

constexpr uint32_t kQuerySlots = 4096;  // occlusion query numbers wrap at this

// Only the host allocation changes. EDRAM addressing and span clears still
// use the sample count the guest assigned to this surface.
template <class Surface>
uint32_t HostSamples(const Surface& sf, bool depth, uint32_t msaa) {
    if (sf.samples > 1) return msaa;
    if (msaa > 1 && app::kGame.multisample && app::kGame.multisample(sf.pitch, sf.base, depth)) return msaa;
    return sf.samples;
}

// The 8K limit applies to the sampled atlas. Its backing surface may have row padding.
inline float ShadowResolveScale(float base, float source, uint32_t width, uint32_t height) {
    if (source <= base) return source;
    return std::max(base, std::min(source, 8192.f / std::max(width, height)));
}

template <class Surface>
float ShadowScale(const Surface& sf, bool depth, float base) {
    if (!depth || !app::kGame.shadow_scale) return base;
    float scale = app::kGame.shadow_scale(sf.pitch, sf.base, depth);
    return scale > 0.f ? scale : base;
}

// An independently sized shadow atlas can keep the slope offset in host texels.
// Preserve guest-pixel offsets on scene geometry and other depth passes.
template <class Bound>
float SlopeBiasScale(const Bound& bound) {
    if (app::kGame.shadow_bias && bound.scale > 1.f && !bound.rt && bound.ds &&
        ShadowScale(bound.ds->surface, true, 0.f) > 0.f) return 1.f;
    return bound.scale;
}

// Resolve colour across all covered samples. For host-only MSAA, take
// depth from sample zero to match the stencil ID at geometry edges.
template <class Target>
float ResolveSamples(const Target& src) {
    return src.depth && src.surface.samples == 1 ? 1.f : float(src.samples);
}

// what the title's Direct3D hands the renderer: CreateShader and Info on the title's thread, the rest in order on the
// render thread once Threaded wraps it; calls other than Info come one at a time
class Backend {
public:
    virtual ~Backend() = default;
    // the title's back buffer size, the output window may differ
    virtual bool Init(uint32_t width, uint32_t height) = 0;
    // the title's microcode in host order, kept for the title's life whichever renderer draws it; State::ps may be
    // null for depth only draws
    Shader* CreateShader(ShaderStage stage, const uint32_t* code, size_t dwords);
    const ShaderInfo& Info(const Shader* s) const { return s->info; }
    // each shader CreateShader made, with its HLSL at default options: the renderer sets its ShaderHost
    virtual void Adopt(Shader& /*s*/, const std::string& /*hlsl*/) {}
    virtual void Draw(const State& s, const DrawArgs& a) = 0;
    // count draws in order, which the renderer may record on several threads; get fills draw i, once each, in order.
    // finish, when given, completes draw i's own state on whichever thread draws it, right before it
    using DrawSource = std::function<void(size_t, const State*&, const DrawArgs*&)>;
    using DrawFinish = std::function<void(size_t)>;
    // whether DrawBatch records on several threads now, so gathering draws for it pays
    virtual bool BatchesDraws() const { return false; }
    virtual void DrawBatch(size_t count, const DrawSource& get, const DrawFinish& finish = {}) {
        for (size_t i = 0; i < count; i++) {
            const State* s = nullptr;
            const DrawArgs* a = nullptr;
            get(i, s, a);
            if (finish) finish(i);
            Draw(*s, *a);
        }
    }
    // flags kClear*; rect in the target's pixels, null for the whole target, either within the scissor
    virtual void Clear(const State& s, uint32_t flags, const float color[4], float z, uint32_t stencil,
                       const Rect* rect) = 0;
    virtual void Resolve(const State& s, const ResolveArgs& r) = 0;
    // the title copies a texture through guest memory, which holds no resolve the renderer keeps; with no destination
    // the title's CPU reads src from now on, so resolves to it land in guest memory
    virtual void Copy(const CopyArgs&) {}
    // front: the frame buffer's texture fetch constant, host order
    virtual void Present(const uint32_t front[6]) = 0;
    // occlusion: pixels passing between Begin and End, false while the GPU is not past them; the caller numbers them
    virtual void BeginQuery(uint32_t query) = 0;
    virtual void EndQuery(uint32_t query) = 0;
    virtual bool QueryResult(uint32_t query, uint32_t& samples) = 0;
    // a big endian fence stored at where once the commands before have run, as the GPU writes one; never lowered
    virtual void Signal(uint32_t* where, uint32_t value) { *where = value; }
    // the title waits on a fence: every one signalled so far passes now
    virtual void PassSignals() {}
    // job runs on the renderer after the commands before it, with the fences passed by then; it may read the title's
    // fenced buffers, so a fence wait waits for it
    virtual void Run(std::function<void(Backend&, uint64_t)> job) { job(*this, 0); }
    // the GPU was removed, hung or reset: nothing drawn shows again; any thread
    virtual bool Lost() { return false; }
    // Only the active renderer can allocate native ImGui texture handles.
    virtual uint64_t MakeUiTexture(uint32_t, uint32_t, const uint8_t*) { return 0; }
    virtual void QueueUiTextureDelete(uint64_t) {}
};

// Stable UI IDs survive a renderer change. Create inside the UI draw callback.
uint64_t CreateUiTexture(uint32_t width, uint32_t height, const uint8_t* rgba);
void DestroyUiTexture(uint64_t texture);

std::unique_ptr<Backend> CreateBackend();  // Direct3D 12
std::unique_ptr<Backend> CreateD3D11Backend();
std::unique_ptr<Backend> CreateVulkanBackend();
// the renderer a setting gets: always Direct3D 12 with an extension, which is written for it
app::Renderer Renderer(app::Renderer setting);
// the GPU has what the renderer needs; checked once, any thread
bool Supported(app::Renderer r);
// each renderer's checks and result, at a run's start
void LogSupport();
// Renderer(setting)'s backend, null for one this build lacks
std::unique_ptr<Backend> CreateRenderer(app::Renderer setting);
// records on the title's thread and runs the renderer on a render thread (threaded.cpp); a present that finds the
// setting naming another renderer swaps to it, and one that fails to start or loses the GPU gives way to the first of
// the others that starts
std::unique_ptr<Backend> Threaded(app::Renderer renderer);
// tells the player no renderer starts on this PC, then quits
[[noreturn]] void NoRenderer();

// F3: save the next frame, every draw and target, under diag::CaptureDir
inline std::atomic<bool> g_capture{false};

}  // namespace gpu
