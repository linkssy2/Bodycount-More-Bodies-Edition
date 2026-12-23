#include "fps.h"
#include "look.h"
#include "options.h"
#include "app/app.h"
#include "cpu/ppc_ops.h"

#include <algorithm>
#include <array>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <mutex>
#include <string_view>

namespace {
using Clock = std::chrono::steady_clock;
std::mutex timingLock;
bool enabled = false;
// Each HUD segment shows the slowest of three consecutive presents. A
// one-frame hitch stays visible for the full 180-frame history.
struct Timing {
    Clock::time_point start{}, last{};
    uint32_t cap = 0;
    unsigned frames = 0, samples = 0;
    std::array<float, 60> peaks{};
    char rate[16]{}, interval[16]{}, target[32]{};
} timing;

// TU1 hashes the XML section and entry names at 82C605E8.
constexpr uint32_t Id(std::string_view name) {
    uint32_t hash = 5381;
    for (unsigned char c : name) hash = hash * 33 + c;
    return hash;
}
}

namespace bodycount::fps {
void SetEnabled(bool value) {
    std::lock_guard lock(timingLock);
    if (value == enabled) return;
    enabled = value;
    timing = {};
}

void Present() {
    std::lock_guard lock(timingLock);
    if (!enabled) return;
    if (!look::Active()) {
        timing = {};
        return;
    }
    const auto now = Clock::now();
    const auto cap = app::Get().fps_cap;
    auto& t = timing;
    if (t.cap != cap || t.last == Clock::time_point{} || now - t.last > std::chrono::milliseconds(250)) {
        t = {};
        t.cap = cap;
        t.start = t.last = now;
        if (cap > app::kFpsCapRefresh)
            std::snprintf(t.target, sizeof(t.target), "TARGET  %.1f ms", 1000.0 / cap);
        else
            std::strcpy(t.target, cap ? "DISPLAY" : "UNLIMITED");
        return;
    }
    const float ms = std::chrono::duration<float, std::milli>(now - t.last).count();
    auto& peak = t.peaks[t.samples / 3];
    peak = t.samples % 3 ? std::max(peak, ms) : ms;
    t.samples = (t.samples + 1) % (3 * t.peaks.size());
    t.last = now;
    ++t.frames;
    const double seconds = std::chrono::duration<double>(now - t.start).count();
    if (seconds < 0.5) return;
    std::snprintf(t.rate, sizeof(t.rate), "%.1f", t.frames / seconds);
    std::snprintf(t.interval, sizeof(t.interval), "%.1f", 1000.0 * seconds / t.frames);
    t.start = now;
    t.frames = 0;
}
}

void BodycountKeyedReticle(PPCContext& ctx, uint8_t* base) {
    const auto clip = uint32_t(ctx.r[31]);
    if (PPC_LD32(clip + 656) != Id("pcControls") || PPC_LD32(clip + 660) != Id("pcReticle")) return;
    PPC_STF32(ctx.r[1] + 80, float(bodycount::options::ReticleSize()));
    ctx.r[3] = 1;
}

bool BodycountFrameClip(PPCContext& ctx, uint8_t* base) {
    if (uint32_t(ctx.r[4]) == Id("pcVideo") && uint32_t(ctx.r[5]) == Id("pcBloodFit")) {
        // Undo the centered HUD fit only on the vignette. Frame 4 is neutral.
        const float ratio = bodycount::look::PresentAspect() / (16.f / 9.f);
        const float offset = ratio < 1.f ? 1.f - 1.f / ratio : ratio - 1.f;
        PPC_STF32(ctx.r[6], 4.f + offset);
        ctx.r[3] = 1;
        return true;
    }
    if (uint32_t(ctx.r[4]) == Id("pcVideo") && uint32_t(ctx.r[5]) == Id("pcFov")) {
        PPC_STF32(ctx.r[6], bodycount::look::Fov());
        ctx.r[3] = 1;
        return true;
    }
    if (uint32_t(ctx.r[4]) == Id("pcControls") && uint32_t(ctx.r[5]) == Id("pcReticle")) {
        PPC_STF32(ctx.r[6], float(bodycount::options::ReticleSize()));
        ctx.r[3] = 1;
        return true;
    }
    if (uint32_t(ctx.r[4]) != Id("pcTiming")) return false;
    const uint32_t entry = ctx.r[5];
    std::lock_guard lock(timingLock);
    const auto& t = timing;
    float value = 0;
    if (entry == Id("visible")) {
        value = t.rate[0] ? 1.f : 0.f;
    } else if (entry == Id("target")) {
        if (t.cap >= 20) value = 1000.f / t.cap;
    } else {
        // bar00..bar59. The last two characters are base-33 digits in the hash.
        const auto digits = entry - Id("bar00");
        if (digits / 33 >= 6 || digits % 33 >= 10) return false;
        const auto column = (digits / 33) * 10 + digits % 33;
        const auto oldest = (t.samples + 2) / 3;
        const float peak = t.peaks[(oldest + column) % t.peaks.size()];
        value = peak > 50.f ? 51.f : peak;
    }
    PPC_STF32(ctx.r[6], value);
    ctx.r[3] = 1;
    return true;
}

bool BodycountFrameText(PPCContext& ctx, uint8_t* base) {
    // 82D79368 copies at most 16 bytes of formatString. 82D74F88 and
    // 82D750DC pass it in r5 and the output string object in r6.
    const auto format = uint32_t(ctx.r[5]);
    if (!format || PPC_LD8(format) != 'B') return false;
    const auto tag = reinterpret_cast<const char*>(base + format);
    const char* text;
    if (!std::strcmp(tag, "BC_RATE")) text = timing.rate;
    else if (!std::strcmp(tag, "BC_MS")) text = timing.interval;
    else if (!std::strcmp(tag, "BC_TARGET")) text = timing.target;
    else if (!std::strcmp(tag, "BC_FPS_UNIT")) text = "FPS";
    else if (!std::strcmp(tag, "BC_MS_UNIT")) text = "ms";
    else if (!std::strcmp(tag, "BC_RANGE")) text = "0 - 50 ms";
    else return false;
    const auto out = uint32_t(ctx.r[6]);
    if (!out) return false;
    const auto capacity = PPC_LD32(out + 4);
    const auto data = PPC_LD32(out + 8);
    if (!capacity || !data) return false;
    std::lock_guard lock(timingLock);
    if (!timing.rate[0]) text = "";
    const auto bytes = std::strlen(text) + 1;
    if (bytes <= capacity) std::memcpy(base + data, text, bytes);
    else PPC_ST8(data, 0);
    return true;
}
