#include "cpu/ppc_ops.h"

#include <algorithm>
#include <bit>
#include <cmath>

void BodycountRootMotionLength(PPCContext& ctx, uint8_t*) {
    // The squared length is replicated across v61. RSQRTPS treats subnormals
    // as zero, but TU1's refinement can still multiply by the tiny input.
    // Give both steps the same zero so the native stationary case wins.
    if (std::bit_cast<PPCu32x4>(ctx.v[61])[3] < 0x00800000u) ctx.v[61] = {};
}

void BodycountDirectionCosine(PPCContext& ctx, uint8_t*) {
    // A one-ulp overshoot for parallel vectors makes TU1 evaluate 0 * rsqrt(0).
    const float dot = std::bit_cast<PPCf32x4>(ctx.v[46])[3];
    if (!std::isfinite(dot) || std::abs(dot) <= 1.f) return;
    const float unit = std::copysign(1.f, dot);
    ctx.v[46] = std::bit_cast<PPCVec>(PPCf32x4{unit, unit, unit, unit});
}

// The manager passes the same elapsed game time to every actor in its loop.
// Keep the original counters in 30 Hz units without slowing bone updates.
static thread_local uint32_t ragdollTicks = 1;

void BodycountRagdollTime(PPCContext& ctx, uint8_t*) {
    static thread_local double fraction = 0;
    const double dt = ctx.f[1];
    ragdollTicks = 0;
    if (!(dt > 0) || !std::isfinite(dt)) return;
    fraction += std::min(151.0, dt * 30.0);
    ragdollTicks = uint32_t(fraction);
    fraction -= ragdollTicks;
}

void BodycountRagdollSample(PPCContext& ctx, uint8_t*) {
    // Defer the equality test until the next tick. The store below clamps
    // the temporary value back to 10, keeping the pending sample intact.
    if (!ragdollTicks && ctx.r[11] == 10) ctx.r[11] = 11;
}

void BodycountRagdollMotion(PPCContext& ctx, uint8_t*) {
    // The displacement test uses equality, so a long frame must land on 10.
    ctx.r[11] = std::min(10u, uint32_t(ctx.r[11]) - 1 + ragdollTicks);
}

void BodycountRagdollLifetime(PPCContext& ctx, uint8_t*) {
    // The watchdog puts the actor to sleep once its age exceeds 150.
    ctx.r[11] = uint32_t(ctx.r[11]) - 1 + ragdollTicks;
}

void BodycountRagdollDelay(PPCContext& ctx, uint8_t*) {
    // Alternate mode waits 15 ticks. Its -1 sentinel bypasses this store.
    ctx.r[11] = uint32_t(ctx.r[11]) - 1 + ragdollTicks;
}
