#include "cpu/ppc_ops.h"

#include <bit>
#include <cmath>

namespace {
PPCf32x4 Floats(PPCVec v) { return std::bit_cast<PPCf32x4>(v); }

// The stored displacement d is velocity per 30 Hz step. After n such
// steps, position advances by n*d + n*(n+1)*a/2 and displacement by n*a.
// Keep that velocity convention for the next frame's drag calculation.
// The guest multiply-add immediately following each hook adds the force.
void Advance(float dt, PPCVec& position, PPCVec& previous, PPCVec& scale, PPCVec displacement, PPCVec force) {
    const float n = 30.f * dt;
    if (n == 1 || n < 0 || !std::isfinite(n)) return;
    auto p = Floats(previous);
    auto q = Floats(position);
    auto s = Floats(scale);
    const auto d = Floats(displacement);
    const auto f = Floats(force);
    // Host lane zero is the guest W component, including remaining life.
    for (int i = 1; i < 4; ++i) {
        q[i] = p[i] + n * d[i];
        p[i] += (n - 1.f) * (d[i] + .5f * n * f[i] * s[i]);
        s[i] *= .5f * n * (n + 1.f);
    }
    position = std::bit_cast<PPCVec>(q);
    previous = std::bit_cast<PPCVec>(p);
    scale = std::bit_cast<PPCVec>(s);
}
}

void BodycountParticleJob(PPCContext& ctx, uint8_t*) {
    // The worker broadcasts the elapsed seconds at 82B36EE4.
    auto& v = ctx.v;
    Advance(Floats(v[126])[3], v[9], v[10], v[11], v[124], v[1]);
}

void BodycountParticleInline(PPCContext& ctx, uint8_t* base) {
    // The synchronous path has already stored the old position at 8229A728.
    auto& v = ctx.v;
    const auto particle = uint32_t(ctx.r[30]);
    auto previous = ppc_lvx(base, particle);
    Advance(float(ctx.f[30]), v[51], previous, v[52], v[59], v[0]);
    ppc_stvx(base, particle, previous);
}
