#include "look.h"
#include "options.h"
#include "cpu/ppc_ops.h"
#include "kernel/kernel.h"

#include <algorithm>
#include <array>
#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstring>
#include <limits>
#include <mutex>
#include <numbers>

namespace {
using Clock = std::chrono::steady_clock;
constexpr auto kInputTimeout = std::chrono::milliseconds(120);

// Only the local player input pass may consume the next angle vector.
thread_local uint32_t aim = 0;
std::atomic<uint32_t> playerPhysics{};
std::atomic<unsigned> horizontalFov{80};
constexpr float kNativeAspect = 16.f / 9;
// Settings persist the index. Keep Match Display and the original five presets in place.
constexpr std::array kAspects{0.f, kNativeAspect, 16.f / 10, 4.f / 3, 21.f / 9, 32.f / 9, 24.f / 10, 32.f / 10};
std::atomic<float> requestedAspect{};
std::atomic<float> windowAspect{kNativeAspect};
std::atomic<float> cameraAspect{kNativeAspect};
std::atomic<float> cameraScale{1.f};
std::atomic<uint32_t> playerActor{};
std::atomic<uint32_t> playerCamera{};
std::atomic<uint32_t> muzzleTransform{};
struct Turn {
    uint32_t body;
    float interval;
    float velocity;
};
std::atomic<Turn> pending{};
std::mutex lookLock;
Clock::time_point lastTick{};
float yaw = 0;
float pitch = 0;

uint32_t Cameras(uint8_t* base) {
    const auto manager = PPC_LD32(0x8327B9C4);
    return manager ? PPC_LD32(manager + 24) : 0;
}

bool ScriptedCamera(uint8_t* base) {
    // TU1 selects slot 2 at 82B936E0 and clears its track at 82B93070.
    const auto cameras = Cameras(base);
    if (!cameras || PPC_LD8(cameras + 40) || PPC_LD32(cameras + 28) != 2) return false;
    const auto camera = PPC_LD32(cameras + 12);
    return camera && PPC_LD32(camera + 1160);
}
}

namespace bodycount::look {
void SetFov(unsigned degrees) { horizontalFov = degrees; }
unsigned Fov() { return horizontalFov.load(); }

bool Active() {
    std::lock_guard lock(lookLock);
    return Clock::now() - lastTick < kInputTimeout;
}

void SetAspect(unsigned index) {
    requestedAspect = index < kAspects.size() ? kAspects[index] : 0.f;
}

// Keep the projection stable through a slow draw or frame capture. Input's
// timeout can expire between the world and HUD passes of the same frame.
float PresentAspect() { return cameraAspect.load(); }
void MenuAspect() { cameraAspect = kNativeAspect; }

void Resize(unsigned width, unsigned height) {
    if (width && height) windowAspect = float(width) / height;
}

const uint8_t* DrawConstants(uint64_t vertexShader, uint32_t count, const uint8_t* vs, float* scale) {
    // TU1 guest microcode hashes, independent of renderer and shader compilation.
    if (vertexShader == 0x223AD39AE3055762ull || vertexShader == 0x5F7CEE83882BE224ull) {
        const float aspect = PresentAspect();
        if (aspect > kNativeAspect) scale[0] *= kNativeAspect / aspect;
        if (aspect < kNativeAspect) scale[1] *= aspect / kNativeAspect;
    }
    // Both gun passes and the hands' colour pass use c4..7. The hands'
    // depth pass uses c36..39. Other meshes share the skinned shaders.
    unsigned projection = 4;
    if (vertexShader == 0xF5A1A86BACAF1038ull || vertexShader == 0xD9D371868FB7CB0Eull) {
        if (count != 17796) return vs;
        if (vertexShader == 0xF5A1A86BACAF1038ull) projection = 36;
    } else if (vertexShader != 0x7B7E2F9D7010FBF0ull && vertexShader != 0xA760F6929AC85DA2ull) return vs;
    // Cancel only the additional world FOV. Keep native ADS, aspect,
    // skinning and matching projected lighting coordinates.
    const auto ratio = cameraScale.load();
    if (ratio == 1.f || ppc_ldf32(vs + (projection + 2) * 16 + 12) != -1.f) return vs;
    thread_local uint8_t weapon[256 * 16];
    std::memcpy(weapon, vs, sizeof(weapon));
    for (auto offset : {projection * 16, (projection + 1) * 16 + 4})
        ppc_stf32(weapon + offset, ppc_ldf32(vs + offset) * ratio);
    return weapon;
}

void Add(float dx, float dy) {
    if (!std::isfinite(dx) || !std::isfinite(dy)) return;
    std::lock_guard lock(lookLock);
    if (Clock::now() - lastTick >= kInputTimeout) return;
    yaw += dx;
    pitch += dy;
}

void Reset() {
    std::lock_guard lock(lookLock);
    yaw = pitch = 0;
}
}

void BodycountLookInput(PPCContext& ctx, uint8_t* base) {
    // 82D2FC7C excludes modes 10 and 23. 82B88E20 requires the player's
    // camera flag before evaluating the look delta.
    const auto player = uint32_t(ctx.r[28]);
    const bool enabled = ctx.r[27] && ctx.f[30] > 0 && PPC_LD8(player + 0x6F2);
    const auto actor = enabled ? PPC_LD32(player + 72) : 0;
    if (playerActor.exchange(actor) != actor) muzzleTransform = 0;
    const auto movement = actor ? PPC_LD32(actor + 524) : 0;
    const uint32_t physics = movement ? PPC_LD32(movement + 236) : 0;
    if (playerPhysics.exchange(physics) != physics) pending.store({});
    aim = enabled ? player + 0x100 : 0;
    if (!enabled) {
        bodycount::look::MenuAspect();
        std::lock_guard lock(lookLock);
        lastTick = {};
        yaw = pitch = 0;
    }
}

void BodycountLookAngles(PPCContext& ctx, uint8_t* base) {
    if (!aim || uint32_t(ctx.r[3]) != aim) return;
    aim = 0;
    const auto delta = uint32_t(ctx.r[4]);
    const auto now = Clock::now();
    float dx = 0, dy = 0;
    {
        std::lock_guard lock(lookLock);
        // A loading screen or pause can suspend guest input ticks altogether.
        if (now - lastTick < kInputTimeout) {
            dx = yaw;
            dy = pitch;
        }
        yaw = pitch = 0;
        lastTick = now;
    }
    // The existing stick delta already includes sensitivity, acceleration
    // and elapsed time. Mouse counts are angular displacements.
    if (dx) PPC_STF32(delta, PPC_LDF32(delta) - dx);
    if (dy) PPC_STF32(delta + 4, PPC_LDF32(delta + 4) - dy);
}

void BodycountYawDelta(PPCContext& ctx, uint8_t* base) {
    // TU1 accumulates yaw through multiple revolutions. The actor reports
    // its current heading in [-pi, pi]. Turn along the shorter arc.
    if (!ctx.r[3] || uint32_t(ctx.r[3]) != playerPhysics.load()) return;
    if (std::abs(ctx.f[12]) > std::numbers::pi && std::isfinite(ctx.f[12]))
        ctx.f[12] = float(std::remainder(ctx.f[12], 2 * std::numbers::pi));
    // 82CB4A54 checks dt > 0. The game writes this velocity at 8262ED8C
    // and integrates it on the next physics tick, potentially on another thread.
    pending.store({PPC_LD32(ctx.r[3] + 8), float(ctx.f[31]), float(ctx.f[12] / ctx.f[31])});
}

void BodycountYawStep(PPCContext& ctx, uint8_t*) {
    auto turn = pending.load();
    if (!turn.body || turn.body != uint32_t(ctx.r[30])) return;
    if (!pending.compare_exchange_strong(turn, {})) return;
    // Consume only the player's unchanged yaw command. A different frame
    // duration here would amplify mouse motion in proportion to the jitter.
    if (turn.velocity == ctx.f[8] && ctx.f[1] > 0)
        ctx.f[1] = turn.interval;
}

void BodycountBobStep(PPCContext& ctx, uint8_t* base) {
    // TU1's Bob_speed is in radians per 30 Hz update. Keep its walking
    // and sprint speed factors and advance phase on the gameplay clock.
    const float dt = PPC_LDF32(0x831469E8);
    if (dt >= 0 && std::isfinite(dt)) ctx.f[9] *= 30.f * dt;
}

void BodycountViewDistance(PPCContext& ctx, uint8_t* base) {
    const auto percent = bodycount::options::ViewDistance();
    if (percent == 100) return;
    const auto view = uint32_t(ctx.r[3]);
    // Main scene only. Leave shadows, reflections and the weapon pass alone.
    if (PPC_LD32(view + 432) != 0x217FF || !PPC_LD8(view + 436)) return;
    // 8268BAD0 divides projected object size by this copy of the lens angle.
    // Reducing it keeps smaller objects visible without changing projection.
    PPC_STF32(view + 384, PPC_LDF32(view + 384) * (100.f / percent));
}

// Airborne tracks repeatedly clip ground-level PVS boxes. Use TU1's
// out-of-zone path, preserving frustum, size, fog and mesh selection.
void BodycountScriptedZones(PPCContext& ctx, uint8_t* base) {
    if (ctx.r[25] && ScriptedCamera(base)) ctx.r[25] = 0;
}

void BodycountScriptedZoneList(PPCContext& ctx, uint8_t* base) {
    // A negative first zone ends the worker's list at 82679210. TU1
    // rechecks the camera position on the next frame at 8269E8F8.
    if (ScriptedCamera(base)) PPC_ST32(ctx.r[30], 0xFFFFFFFFu);
}

void BodycountMeshDetail(PPCContext& ctx, uint8_t*) {
    // Both selectors compare f1 after the caller saves the real size for
    // fading. Keep the game's mesh residency checks and damage variants.
    using bodycount::options::Lod;
    switch (bodycount::options::LevelOfDetail()) {
    case Lod::Original: break;
    case Lod::High: ctx.f[1] *= 2.; break;
    case Lod::Full: ctx.f[1] = std::numeric_limits<float>::max(); break;
    }
}

void BodycountShadowDistance(PPCContext& ctx, uint8_t* base) {
    // TU1 fits the last 1040-byte camera to the outer split and uses it
    // again for culling and fading. Leave all inner boundaries unchanged.
    const auto cameras = PPC_LD32(ctx.r[28] + 52);
    if (uint32_t(ctx.r[8]) + 1040 != PPC_LD32(cameras + 8)) return;
    using bodycount::options::Lod;
    switch (bodycount::options::ShadowDistance()) {
    case Lod::Original: break;
    case Lod::High: ctx.f[2] *= 1.5; break;
    case Lod::Full:
        ctx.f[2] *= 2.;
        // At 140 m the rounded width can jump from two units to three as
        // the camera bobs. Refine the extent grid for the largest 4096-wide
        // atlas tile. TU1 still snaps the center separately at 82DA09BC.
        ctx.f[3] *= 4096.;
        break;
    }
}

void BodycountFlareCoverage(PPCContext& ctx, uint8_t* base) {
    // The reflection pass bypasses the occlusion test. Only the scene pass
    // measures samples against a projected area in the original 720p view.
    if (PPC_LD32(ctx.r[1] + 100) || ctx.f[12] == 0) return;
    const float scale = app::RenderScale(720);
    const auto samples = std::max(1u, app::Get().msaa);
    ctx.f[12] /= scale * scale * samples;
}

void BodycountFlareHistory(PPCContext& ctx, uint8_t* base) {
    // TU1 retains 90% of the previous visibility per 30 Hz step. The next
    // instruction computes the complementary weight for the new sample.
    const float steps = 30.f * PPC_LDF32(0x831469E8);
    if (steps == 1.f || steps < 0.f || !std::isfinite(steps)) return;
    auto weight = std::bit_cast<PPCf32x4>(ctx.v[63]);
    weight[3] = std::pow(weight[3], steps);
    ctx.v[63] = std::bit_cast<PPCVec>(weight);
}

void BodycountAimPitch(PPCContext& ctx, uint8_t*) {
    // TU1 combines the base pitch with a weapon-specific zoom adjustment.
    if (bodycount::options::CenteredReticle() && uint32_t(ctx.r[30]) == playerActor.load()) {
        ctx.f[13] = 0;
        ctx.f[12] = 0;
    }
}

void BodycountAimZoom(PPCContext& ctx, uint8_t*) {
    if (bodycount::options::CenteredReticle() && uint32_t(ctx.r[24]) == playerActor.load())
        ctx.f[31] = 0;
}

void BodycountReticleOffset(PPCContext& ctx, uint8_t*) {
    if (bodycount::options::CenteredReticle()) {
        ctx.f[0] = 0;
        return;
    }
    // TU1 aims below centre at a fixed angle. Project its HUD offset through
    // the same lens as the world and undo DrawConstants' vertical HUD fit.
    const float aspect = bodycount::look::PresentAspect();
    const float hudScale = aspect < kNativeAspect ? aspect / kNativeAspect : 1.f;
    ctx.f[0] /= cameraScale.load() * hudScale;
}

// 82D55B48 surrounds rotations with the aspect matrices from view+800
// and view+864. The HUD uses a 1280x720 canvas even on wider displays.
// Adjust only the Y diagonal in the local rows (guest Y is host lane 2).
static void SetHudAspect(PPCVec& row, float aspect) {
    auto values = std::bit_cast<PPCf32x4>(row);
    values[2] = aspect;
    row = std::bit_cast<PPCVec>(values);
}

void BodycountHudRotationIn(PPCContext& ctx, uint8_t*) {
    SetHudAspect(ctx.v[59], 1.f / kNativeAspect);
}

void BodycountHudRotationOut(PPCContext& ctx, uint8_t*) {
    SetHudAspect(ctx.v[40], kNativeAspect);
}

void BodycountHudChildRotationOut(PPCContext& ctx, uint8_t*) {
    SetHudAspect(ctx.v[43], kNativeAspect);
}

void BodycountMuzzleSource(PPCContext& ctx, uint8_t* base) {
    const auto weapon = uint32_t(ctx.r[31]);
    const auto owner = PPC_LD32(weapon + 280);
    if (!owner || owner != playerActor.load() || !PPC_LD8(weapon + 2368)) return;
    // The particle system retains the transform pointer, including for the secondary flash.
    muzzleTransform = uint32_t(ctx.r[5]);
}

namespace {
void ProjectMuzzle(uint8_t* base, uint32_t transform, PPCVec& translation) {
    if (!transform || transform != muzzleTransform.load()) return;
    const float ratio = cameraScale.load();
    if (ratio == 1.f || !bodycount::look::Active()) return;
    // Follow the same current-camera lookup as TU1's muzzle light at 82C4DC30.
    const auto cameras = Cameras(base);
    if (!cameras) return;
    auto camera = PPC_LD8(cameras + 40) ? PPC_LD32(cameras + 8) : 0;
    if (!camera) camera = PPC_LD32(cameras + 4 * (PPC_LD32(cameras + 28) + 1));
    if (!camera || camera + 96 != playerCamera.load()) return;

    // Apply the gun's lens correction in the view plane. Retain the particle
    // depth so the barrel still occludes the back of the flash.
    const auto axis = std::bit_cast<PPCf32x4>(ppc_lvx(base, camera + 544));
    const auto eye = std::bit_cast<PPCf32x4>(ppc_lvx(base, camera + 560));
    auto p = std::bit_cast<PPCf32x4>(translation);
    const auto delta = (p - eye) * axis;
    const float depth = delta[1] + delta[2] + delta[3];
    if (!(depth < 0.f && depth > -3.f)) return;
    for (int i = 1; i < 4; ++i)
        p[i] += (p[i] - eye[i] - depth * axis[i]) * (ratio - 1.f);
    translation = std::bit_cast<PPCVec>(p);
}
}

void BodycountMuzzleSprite(PPCContext& ctx, uint8_t* base) {
    ProjectMuzzle(base, uint32_t(ctx.r[8]), ctx.v[40]);
}

void BodycountMuzzleMesh(PPCContext& ctx, uint8_t* base) {
    ProjectMuzzle(base, uint32_t(ctx.r[11]), ctx.v[0]);
}

void BodycountFieldOfView(PPCContext& ctx, uint8_t* base) {
    const bool active = bodycount::look::Active();
    float aspect = active ? requestedAspect.load() : kNativeAspect;
    // Borderless and manually resized windows can differ from the render resolution.
    if (!aspect) aspect = windowAspect.load();
    // r3 is PlayerCam + 96. Rebuild its projection and frustum even if
    // the vertical FOV is unchanged. Keep f1 intact for the native lens.
    const auto view = uint32_t(ctx.r[3]);
    playerCamera = active ? view : 0;
    if (PPC_LDF32(view + 784) != aspect) {
        PPCContext setter = ctx;
        setter.f[1] = aspect;
        kernel::CallGuest(setter, 0x826E7740, {view});
    }
    cameraAspect = aspect;
    const auto degrees = bodycount::look::Fov();
    const double vertical = ctx.f[1];
    if (!active || degrees == 80 || !(vertical > 0 && vertical < std::numbers::pi)) {
        cameraScale = 1.f;
        return;
    }

    // 82CA9A10 converts the 80-degree horizontal lens to vertical FOV.
    // Scale its final tangent to preserve each weapon's relative zoom.
    constexpr double half = std::numbers::pi / 360.;
    const double ratio = std::tan(degrees * half) / std::tan(80 * half);
    cameraScale = float(ratio);
    ctx.f[1] = float(2 * std::atan(std::tan(vertical * .5) * ratio));
}
