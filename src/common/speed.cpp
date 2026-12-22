#include "cpu/ppc_ops.h"
#include "core/log.h"
#include "kernel/kernel.h"
#include "xdk/xaudio2.h"

#include <bit>
#include <cmath>

void BodycountRealtime(PPCContext& ctx, uint8_t*) {
    // Mode 1 takes the elapsed guest time at 82772EB4. The engine still
    // applies its time scale, long-frame limit and pause gate.
    ctx.r[4] = 1;
}

void BodycountPhysicsRate(PPCContext& ctx, uint8_t*) {
    // TU1 clamps the reciprocal step at 500 Hz, stretching shorter frames
    // to 2 ms. Keep its existing substeps on long frames.
    if (ctx.f[12] == 500 && ctx.f[0] > ctx.f[12]) ctx.f[12] = ctx.f[0];
}

void BodycountRadarLoop(PPCContext& ctx, uint8_t* base) {
    // Preserve the remainder only for the two three-key radar clips.
    // Other UI animations may rely on restarting exactly at key zero.
    const uint32_t clip = ctx.r[11], p = ctx.r[30];
    if (ctx.r[4] != p + 740 || PPC_LD32(p + 744) != clip) return;
    const uint32_t end = PPC_LD32(clip + 12);
    if (end - PPC_LD32(clip + 8) != 24 || PPC_LDF32(end - 8) != 2.f) return;
    const uint32_t tail = PPC_LD32(p + 796);
    // Inline names "radargA" and "radargb" in guest byte order.
    if (PPC_LD32(p + 792) == 0x72616461 && (tail == 0x72674100 || tail == 0x72676200))
        ctx.f[0] = std::fmod(ctx.f[1], 2.);
}

bool BodycountMissingRadarMarker(PPCContext& ctx, uint8_t*) {
    return uint32_t(ctx.r[31]) == 0;
}

void BodycountRadarSweep(PPCContext& ctx, uint8_t* base) {
    // f25 advances from the negative range (f0) to zero in one second.
    // Wrap before the multiply-add so the guest keeps the fractional step.
    const float dt = PPC_LDF32(0x831469E8);
    if (dt < 0 || !std::isfinite(dt)) return;
    ctx.f[13] = -dt;
    if (ctx.f[0] < 0 && ctx.f[25] > ctx.f[0] * dt) ctx.f[25] += ctx.f[0];
}

void BodycountCloudStep(PPCContext& ctx, uint8_t*) {
    const auto displacement = std::bit_cast<PPCf32x4>(ctx.v[12]);
    ctx.v[12] = std::bit_cast<PPCVec>(displacement * (30.f * float(ctx.f[1])));
}

void BodycountCameraProgress(PPCContext& ctx, uint8_t* base) {
    if (ctx.f[8] < 1.) return;
    // Convert overshoot to seconds before applying the next key's speed.
    // Leave the last interval to TU1 so its completion callback still runs.
    const auto count = PPC_LD32(ctx.r[30] + 4);
    uint32_t key = ctx.r[11];
    double rate = ctx.f[9];
    while (ctx.f[8] >= 1. && key + 2 < count && rate > 0.) {
        const float next = PPC_LDF32(ctx.r[10] + (key + 1) * 48 + 32);
        if (!(next > 0.) || !std::isfinite(next)) break;
        ctx.f[8] = float((ctx.f[8] - 1.) * next / rate);
        rate = next;
        ++key;
    }
    ctx.r[11] = key;
    PPC_ST32(ctx.r[31] + 1152, key);
}

void BodycountWakeMixer(PPCContext&, uint8_t* base) {
    // 8273AF60 waits for the TU1 audio command list. Have its normal
    // consumer run on the mixer thread even between host buffer releases.
    constexpr uint32_t pending = 0x8324DA23;
    if (!PPC_LD8(pending)) return;
    xaudio2::RequestMixerWork([](PPCContext& mixer) {
        // The regular pass at 827425A8 may already have processed this list.
        if (kernel::R8(pending)) kernel::CallGuest(mixer, 0x8273AB38, {});
    });
}

void BodycountStreamDrain(PPCContext& ctx, uint8_t* base) {
    // GetState can report an empty queue before the mixer delivers the
    // final OnBufferEnd. Keep the owner attached for another sound tick
    // so 82B5D340 can release both the cache entry and the owner's ref.
    const auto owner = uint32_t(ctx.r[31]);
    if (uint32_t(ctx.r[3]) || !PPC_LD32(owner + 660)) return;
    // Paired with the mixer's stwcx. Only the zero test matters here.
    auto* refs = reinterpret_cast<const uint32_t*>(base + owner + 656);
    if (__atomic_load_n(refs, __ATOMIC_ACQUIRE)) ctx.r[3] = 1;
}

void BodycountStreamSubmit(PPCContext& ctx, uint8_t* base) {
    // A rejected buffer gets no callback. Balance the two references
    // acquired before the call using TU1's atomic release routine.
    if (int32_t(ctx.r[3]) >= 0) return;
    const auto slot = PPC_LD32(ctx.r[1] + 112);
    LOGE("stream: SubmitSourceBuffer failed %08X for %08X", uint32_t(ctx.r[3]), slot);
    kernel::CallGuest(ctx, 0x82B5D038, {uint32_t(ctx.r[31]), slot});
}
