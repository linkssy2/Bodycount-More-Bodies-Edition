#include "options.h"
#include "audio/xaudio2.h"
#include "bindings.h"
#include "core/diag.h"
#include "core/log.h"
#include "cpu/ppc_ops.h"
#include "kernel/kernel.h"
#include "fps.h"
#include "look.h"
#include "mouse.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <cmath>
#include <cstdio>
#include <numeric>
#include <span>
#include <string_view>

namespace {
using namespace bodycount::bindings;
using bodycount::options::Lod;
bool timing, invert, centered_reticle;
uint32_t binding_flags = 0;
Keys saved{};
uint32_t volume = 100, sensitivity = 100, fov = 80, aspect = 0;
uint32_t lod = 0, distance = 100, reticle = 100;
std::atomic<Lod> active_lod{Lod::Original};
constexpr uint32_t shadow_sizes[] = {1024, 1536, 2048, 3072, 4096, 6144, 8192};
uint32_t shadows = 0, shadow_res = shadow_sizes[0];
std::atomic<Lod> active_shadows{Lod::Original};
std::atomic<uint32_t> active_shadow_res{shadow_sizes[0]};
std::atomic<uint32_t> active_distance{100}, active_reticle{100};
std::atomic<bool> active_centered_reticle{false};

// Older profiles used E for grenades. Keep other custom bindings in place.
constexpr void AddActivate(Keys& keys) {
    auto available = [&](uint32_t key) {
        static_assert(Count <= 'Z' - 'G' + 1);
        while (std::ranges::find(keys, key) != keys.end()) ++key;
        return key;
    };
    if (keys[Grenade] == 'E') keys[Grenade] = available('G');
    keys[Activate] = available('E');
}

struct List {
    std::string_view name;
    std::span<const uint32_t> choices;
    uint32_t (*read)();
    void (*write)(uint32_t);
};

template<uint32_t First, uint32_t Last>
constexpr auto SliderValues() {
    std::array<uint32_t, Last - First + 1> values{};
    std::iota(values.begin(), values.end(), First);
    return values;
}
constexpr uint32_t caps[] = {30, 60, 90, 120, 144, 0};
constexpr auto angles = SliderValues<60, 120>();
constexpr auto reticle_sizes = SliderValues<50, 150>();
constexpr uint32_t scale[] = {75, 100, 125, 150, 200};
constexpr uint32_t lod_levels[] = {0, 1, 2};
constexpr uint32_t distances[] = {100, 125, 150, 175, 200, 250, 300, 350, 400};
constexpr uint32_t aspects[] = {0, 1, 2, 3, 4, 5, 6, 7};
constexpr uint32_t msaa[] = {0, 2, 4};
constexpr uint32_t renderers[] = {
#ifdef _WIN32
    uint32_t(app::Renderer::D3D12), uint32_t(app::Renderer::D3D11),
#endif
    uint32_t(app::Renderer::Vulkan)};
constexpr uint32_t displays[] = {uint32_t(app::DisplayMode::Windowed), uint32_t(app::DisplayMode::Borderless),
                                 uint32_t(app::DisplayMode::Fullscreen)};
constexpr app::Mode modes[] = {
    {0, 0}, {1024, 768}, {1280, 720}, {1280, 800}, {1366, 768}, {1600, 900},
    {1680, 720}, {1680, 1050}, {1920, 800}, {1920, 1080}, {1920, 1200}, {2560, 800},
    {2560, 1080}, {2560, 1440}, {2560, 1600}, {3200, 900}, {3440, 1440}, {3840, 1080},
    {3840, 1200}, {3840, 1600}, {3840, 2160}, {5120, 1440}, {5120, 1600}, {5120, 2160},
    {7680, 2160}
};
constexpr auto resolutions = [] {
    std::array<uint32_t, std::size(modes)> ids{};
    std::iota(ids.begin(), ids.end(), 0u);
    return ids;
}();
constexpr uint32_t toggle[] = {0, 1};
constexpr uint32_t filter[] = {0, 2, 4, 8, 16};
constexpr uint32_t levels[] = {0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100};
constexpr uint32_t outputs[] = {audio::kOutputAuto, audio::kOutputStereo, audio::kOutputSurround,
                                audio::kOutputSurround71, audio::kOutputMono};
constexpr uint32_t speeds[] = {25, 50, 75, 100, 125, 150, 175, 200, 225, 250, 275, 300};

// Shared by the front end and the pause menu. Each list uses the game's own
// selection, text update and LIChange event. Only the values belong to the PC.
const List lists[] = {
    {"pcRenderer", renderers, [] { return uint32_t(app::Get().renderer); },
     [](uint32_t v) { app::Get().renderer = app::Renderer(v); }},
    {"pcCap", caps, [] { return app::Get().fps_cap; }, [](uint32_t v) { app::Get().fps_cap = v; }},
    {"pcScale", scale, [] { return app::Get().render_percent; }, [](uint32_t v) { app::Get().render_percent = v; }},
    {"pcVsync", toggle, [] { return uint32_t(app::Get().vsync); }, [](uint32_t v) { app::Get().vsync = v != 0; }},
    {"pcTiming", toggle, [] { return uint32_t(timing); }, [](uint32_t v) { bodycount::fps::SetEnabled(timing = v != 0); }},
    {"pcLod", lod_levels, [] { return lod; }, [](uint32_t v) { active_lod = Lod(lod = v); }},
    {"pcResolution", resolutions, [] {
            const auto& s = app::Get();
            for (auto i : resolutions)
                if (modes[i].width == s.width && modes[i].height == s.height) return i;
            return 0u;
        }, [](uint32_t i) {
            auto& s = app::Get();
            s.width = modes[i].width;
            s.height = modes[i].height;
            app::ApplyDisplay();
        }},
    {"pcAspect", aspects, [] { return aspect; }, [](uint32_t v) { bodycount::look::SetAspect(aspect = v); }},
    {"pcWindow", displays, [] { return uint32_t(app::Get().display_mode); },
        [](uint32_t v) {
            app::Get().display_mode = app::DisplayMode(v);
            app::ApplyDisplay();
        }},
    {"pcDistance", distances, [] { return distance; }, [](uint32_t v) { active_distance = distance = v; }},
    {"pcShadows", lod_levels, [] { return shadows; }, [](uint32_t v) { active_shadows = Lod(shadows = v); }},
    {"pcShadowRes", shadow_sizes, [] { return shadow_res; },
        [](uint32_t v) { active_shadow_res = shadow_res = v; }},
    {"pcFov", angles, [] { return fov; }, [](uint32_t v) { bodycount::look::SetFov(fov = v); }},
    {"pcMsaa", msaa, [] { return app::Get().msaa; }, [](uint32_t v) { app::Get().msaa = v; }},
    {"pcFilter", filter, [] { return app::Get().aniso; }, [](uint32_t v) { app::Get().aniso = v; }},
    {"pcMaster", levels, [] { return volume; }, [](uint32_t v) { audio::SetMasterVolume(volume = v); }},
    {"pcOutput", outputs, [] { return app::Get().audio_output; },
        [](uint32_t v) { audio::SetOutputMode(app::Get().audio_output = v); }},
    {"pcMouse", speeds, [] { return sensitivity; }, [](uint32_t v) { bodycount::mouse::SetSensitivity(sensitivity = v); }},
    {"pcInvert", toggle, [] { return uint32_t(invert); }, [](uint32_t v) { bodycount::mouse::SetInvert(invert = v != 0); }},
    {"pcWheel", toggle, [] { return uint32_t(!WheelSwap()); },
        [](uint32_t off) { wheel_swap = !off; binding_flags = off << 9; }},
    {"pcReticle", reticle_sizes, [] { return reticle; }, [](uint32_t v) { active_reticle = reticle = v; }},
    {"pcReticlePos", toggle, [] { return uint32_t(centered_reticle); },
        [](uint32_t v) { active_centered_reticle = centered_reticle = v != 0; }},
};

void OptionEvent(PPCContext& ctx, uint8_t* base, bool changed) {
    const auto row = uint32_t(ctx.r[31]);
    auto name = reinterpret_cast<const char*>(base + row + 32);
    if (name[0] != 'p' || name[1] != 'c') return;
    const auto action = Find(std::string_view(name, strnlen(name, 16)));
    if (action != Count) {
        if (auto entry = Label(row, action, false, false)) PPC_ST32(row + 512, entry);
        return;
    }
    constexpr uint32_t stride = 304;  // 82D7C900 and 82D7CA2C
    for (const auto& list : lists) {
        if (std::strncmp(name, list.name.data(), 16)) continue;
        auto begin = PPC_LD32(row + 492);
        auto end = PPC_LD32(row + 496);
        if (!begin || end < begin || end - begin != list.choices.size() * stride) {
            LOGE("Unexpected option list size for %.16s", name);
            return;
        }
        if (!changed) {
            auto pos = std::find(list.choices.begin(), list.choices.end(), list.read());
            if (pos != list.choices.end()) PPC_ST32(row + 512, begin + stride * uint32_t(pos - list.choices.begin()));
            return;
        }
        auto selected = PPC_LD32(row + 512);
        if (selected < begin || selected >= end || (selected - begin) % stride) return;
        auto value = list.choices[(selected - begin) / stride];
        if (value != list.read()) {
            list.write(value);
            app::Save();
        }
        return;
    }
}
}

namespace bodycount::bindings {
bool Supported(uint32_t k) {
    // F10 opens the Guide. Only development builds reserve F3 for frame capture.
    return k == 1 || k == 2 || (k >= 4 && k <= 6) || k == 8 || k == 9 || k == 13 ||
           (k >= 16 && k <= 18) || k == 20 || (k >= 32 && k <= 40) || k == 45 || k == 46 ||
           (k >= '0' && k <= '9') || (k >= 'A' && k <= 'Z') ||
           (k >= 96 && k <= 123 && (diag::kShipping || k != 114) && k != 121) ||
           (k >= 186 && k <= 192) || (k >= 219 && k <= 222) || k == 226 ||
           k == WheelUp || k == WheelDown;
}

void Assign(Action action, uint32_t key) {
    if (action >= Count || !Supported(key) || saved[action] == key) return;
    // Swap conflicts so both actions remain reachable.
    auto previous = std::find(saved.begin(), saved.end(), key);
    if (previous != saved.end()) *previous = saved[action];
    saved[action] = key;
    Publish(saved);
    app::Save();
}

uint32_t Label(uint32_t row, Action action, bool waiting, bool invalid) {
    // TU1's text entry owns a 256-byte tag at +12. Keep its string ownership,
    // list metadata and any non-text entries intact.
    const uint32_t first = kernel::R32(row + 492);
    if (!first || kernel::R32(row + 496) - first != 2 * 304) return 0;
    const auto entry = first + (waiting ? 304 : 0);
    if (kernel::R32(entry + 4) != 256 || kernel::R32(entry + 8) != entry + 12 || kernel::R32(entry + 288)) return 0;
    char tag[24];
    if (waiting) std::snprintf(tag, sizeof(tag), "%s", invalid ? "PCKEYINVALID" : "PCKEYWAIT");
    else std::snprintf(tag, sizeof(tag), "PCKEY%u", saved[action]);
    auto text = reinterpret_cast<char*>(kernel::HostPtr(entry + 12));
    if (!std::strncmp(text, tag, sizeof(tag)) && kernel::R32(row + 512) == entry) return 0;
    std::memcpy(text, tag, std::strlen(tag) + 1);
    return entry;
}
}  // namespace bodycount::bindings

namespace bodycount::options {
Lod LevelOfDetail() { return active_lod.load(); }
Lod ShadowDistance() { return active_shadows.load(); }
float ShadowScale(uint32_t pitch, uint32_t base, bool depth) {
    // TU1's 1024-square sun atlas shares the scene's pitch. Scene depth starts at tile 585.
    return depth && pitch == 1040 && base == 0 ? active_shadow_res.load() / 1024.f : 0.f;
}
uint32_t ViewDistance() { return active_distance.load(); }
uint32_t ReticleSize() { return active_reticle.load(); }
bool CenteredReticle() { return active_centered_reticle.load(); }

std::vector<app::Option> Settings() {
    std::vector<app::Option> result{{"master_volume", nullptr, &volume}, {"mouse_sensitivity", nullptr, &sensitivity},
            {"input_bindings", nullptr, &binding_flags},
            {"mouse_invert_y", &invert, nullptr}, {"show_frame_time", &timing, nullptr},
            {"horizontal_fov", nullptr, &fov}, {"aspect_ratio", nullptr, &aspect},
            {"level_of_detail", nullptr, &lod},
            {"shadow_distance", nullptr, &shadows}, {"shadow_resolution", nullptr, &shadow_res},
            {"view_distance", nullptr, &distance}, {"reticle_size", nullptr, &reticle},
            {"centered_reticle", &centered_reticle, nullptr}};
    constexpr std::array names{"key_forward", "key_left", "key_backward", "key_right", "key_sprint",
        "key_crouch", "key_melee", "key_reload", "key_activate", "key_switch", "key_grenade", "key_mine",
        "key_fire", "key_aim", "key_jump", "key_adrenaline", "key_explosive_rounds", "key_airstrike", "key_pulse"};
    static_assert(names.size() == Count);
    for (size_t i = 0; i < names.size(); ++i) result.push_back({names[i], nullptr, &saved[i]});
    return result;
}

void Init() {
    // Import the previous two-choice layout once, before any key was saved.
    if (saved == Keys{}) {
        saved = defaults;
        std::fill(saved.begin() + Adrenaline, saved.end(), 0);
        if (binding_flags & 1) { std::swap(saved[Forward], saved[Mine]); std::swap(saved[Left], saved[Switch]); }
        if (binding_flags & 2) std::swap(saved[Fire], saved[Aim]);
        if (binding_flags & 4) saved[Reload] = 'T';
        if (binding_flags & 8) saved[Switch] = '1';
        if (binding_flags & 32) saved[Mine] = 'X';
        if (binding_flags & 64) saved[Crouch] = 'C';
        if (binding_flags & 128) saved[Sprint] = 20;
        if (binding_flags & 256) saved[Melee] = 'B';
    } else if (!saved[Activate]) {
        AddActivate(saved);
    }
    // Older profiles can already use number keys. Keep those bindings and
    // fill only missing OSB actions, preferring the original arrow direction.
    constexpr uint32_t arrows[] = {38, 39, 40, 37};
    for (unsigned i = Adrenaline; i < Count; ++i) {
        if (saved[i]) continue;
        auto key = defaults[i];
        if (std::ranges::find(saved, key) != saved.end()) key = arrows[i - Adrenaline];
        if (std::ranges::find(saved, key) != saved.end()) {
            key = 'A';
            while (std::ranges::find(saved, key) != saved.end()) ++key;
        }
        saved[i] = key;
    }
    for (auto key : saved) {
        if (Supported(key) && std::count(saved.begin(), saved.end(), key) == 1) continue;
        LOGE("Invalid or duplicate key mapping, restoring defaults");
        saved = defaults;
        break;
    }
    Publish(saved);
    binding_flags &= 512;
    wheel_swap = binding_flags == 0;
    audio::SetMasterVolume(volume = std::min(volume, 100u));
    mouse::SetSensitivity(sensitivity = std::clamp(sensitivity, 25u, 300u));
    mouse::SetInvert(invert);
    if (lod >= std::size(lod_levels)) lod = 0;
    active_lod = Lod(lod);
    if (shadows >= std::size(lod_levels)) shadows = 0;
    active_shadows = Lod(shadows);
    // Import the old render-relative setting at the player's saved output size.
    if (shadow_res == 100 || shadow_res == 150 || shadow_res == 200) {
        const float pixels = 1024.f * app::RenderScale(720) * (shadow_res / 100.f);
        shadow_res = std::ranges::min(shadow_sizes, {}, [pixels](uint32_t size) { return std::abs(pixels - size); });
    }
    if (std::ranges::find(shadow_sizes, shadow_res) == std::end(shadow_sizes)) shadow_res = shadow_sizes[0];
    active_shadow_res = shadow_res;
    if (std::ranges::find(distances, distance) == std::end(distances)) distance = 100;
    active_distance = distance;
    active_centered_reticle = centered_reticle;
    active_reticle = reticle = std::clamp(reticle, reticle_sizes.front(), reticle_sizes.back());
    look::SetFov(fov = std::clamp(fov, angles.front(), angles.back()));
    if (aspect >= std::size(aspects)) aspect = 0;
    look::SetAspect(aspect);
    fps::SetEnabled(timing);
}
}

void BodycountListOpen(PPCContext& ctx, uint8_t* base) { OptionEvent(ctx, base, false); }
void BodycountListChange(PPCContext& ctx, uint8_t* base) { OptionEvent(ctx, base, true); }
