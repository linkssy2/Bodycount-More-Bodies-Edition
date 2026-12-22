// From the project root:
// clang++ -std=c++20 -march=x86-64-v2 -Isdk/runtime tools/fps/check_ragdoll.cpp src/common/ragdoll.cpp -o check_ragdoll.exe
#include "cpu/ppc_ops.h"

#include <algorithm>
#include <bit>
#include <cassert>
#include <cmath>
#include <cstdio>
#include <initializer_list>
#include <limits>
#include <thread>

void BodycountRagdollTime(PPCContext&, uint8_t*);
void BodycountRagdollSample(PPCContext&, uint8_t*);
void BodycountRagdollMotion(PPCContext&, uint8_t*);
void BodycountRagdollDelay(PPCContext&, uint8_t*);
void BodycountRagdollLifetime(PPCContext&, uint8_t*);
void BodycountRootMotionLength(PPCContext&, uint8_t*);
void BodycountDirectionCosine(PPCContext&, uint8_t*);

static void checkMotion() {
    PPCContext ctx{};
    // The street scout's idle clip produced 0x000000A2 after squaring.
    for (uint32_t bits : {0u, 0xA2u, 0x007FFFFFu, 0x00800000u, 0x3F800000u}) {
        ctx.v[61] = std::bit_cast<PPCVec>(PPCu32x4{bits, bits, bits, bits});
        BodycountRootMotionLength(ctx, nullptr);
        for (int i = 0; i < 4; ++i)
            assert(std::bit_cast<PPCu32x4>(ctx.v[61])[i] == (bits < 0x00800000u ? 0u : bits));
    }
    for (float dot : {-1.00000012f, -1.f, -0.2f, 0.f, 0.9f, 1.f, 1.00000012f}) {
        ctx.v[46] = std::bit_cast<PPCVec>(PPCf32x4{dot, dot, dot, dot});
        BodycountDirectionCosine(ctx, nullptr);
        for (int i = 0; i < 4; ++i)
            assert(std::bit_cast<PPCf32x4>(ctx.v[46])[i] == std::clamp(dot, -1.f, 1.f));
    }
}

// Replay TU1's tests and increments around the production hooks. Each case
// starts on a fresh manager thread with no fractional ticks carried over.
static void check(const char* name, std::initializer_list<double> intervals) {
    PPCContext ctx{};
    unsigned age = 0, delay = 0, motion = 0, samples = 0;
    const double maxFrame = *std::max_element(intervals.begin(), intervals.end());
    double elapsed = 0, baseline = 0, longestError = 0;
    while (age <= 150) {
        for (double dt : intervals) {
            elapsed += dt;
            assert(elapsed < 6);
            ctx.f[1] = dt;
            BodycountRagdollTime(ctx, nullptr);
            if (!motion) baseline = elapsed;
            ctx.r[11] = motion;
            BodycountRagdollSample(ctx, nullptr);
            if (ctx.r[11] == 10) {
                longestError = std::max(longestError, std::abs(elapsed - baseline - 10.0 / 30));
                motion = 0;
                ++samples;
            } else {
                ++ctx.r[11];
                BodycountRagdollMotion(ctx, nullptr);
                motion = ctx.r[11];
                assert(motion <= 10);
            }
            if (delay < 15) {
                ctx.r[11] = delay + 1;
                BodycountRagdollDelay(ctx, nullptr);
                delay = ctx.r[11];
                if (delay >= 15) assert(std::abs(elapsed - 0.5) <= maxFrame + 1e-9);
            }
            ctx.r[11] = age + 1;
            BodycountRagdollLifetime(ctx, nullptr);
            age = ctx.r[11];
            assert(age <= elapsed * 30 + 1e-9 && elapsed * 30 - age <= 1 + 1e-9);
            if (age > 150) break;
        }
    }
    assert(delay == 15 && age == 151 && samples == 13);
    assert(std::abs(elapsed - 151.0 / 30) <= maxFrame + 1e-9);
    assert(longestError <= maxFrame + 1e-9);
    std::printf("%s: watchdog %.6fs, delay %u ticks, %u motion checks, max error %.6fs\n",
                name, elapsed, delay, samples, longestError);
}

int main() {
    checkMotion();
    auto run = [](const char* name, std::initializer_list<double> dt) {
        std::thread(check, name, dt).join();
    };
    run("30 FPS", {1.0 / 30});
    run("60 FPS", {1.0 / 60});
    run("144 FPS", {1.0 / 144});
    run("700 FPS", {1.0 / 700});
    run("varying", {1.0 / 60, 1.0 / 700, 0, 1.0 / 144, 1.0 / 30, 1.0 / 240});

    // A hitch must reach the equality check instead of skipping over 10.
    PPCContext ctx{};
    ctx.f[1] = 0.1;
    BodycountRagdollTime(ctx, nullptr);
    ctx.r[11] = 9 + 1;
    BodycountRagdollMotion(ctx, nullptr);
    assert(ctx.r[11] == 10);
    for (double dt : {0.0, -0.01, std::numeric_limits<double>::quiet_NaN(), 1.0 / 700}) {
        ctx.f[1] = dt;
        BodycountRagdollTime(ctx, nullptr);
        BodycountRagdollSample(ctx, nullptr);
        assert(ctx.r[11] != 10);
        ++ctx.r[11];
        BodycountRagdollMotion(ctx, nullptr);
        assert(ctx.r[11] == 10);
    }
    ctx.f[1] = 1.0 / 30;
    BodycountRagdollTime(ctx, nullptr);
    BodycountRagdollSample(ctx, nullptr);
    assert(ctx.r[11] == 10);
    std::puts("long frame: held at 10 until next tick");
}
