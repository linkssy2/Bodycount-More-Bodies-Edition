#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#undef CreateSymbolicLink
#else
#include "app/host_window.h"
#endif
#include <algorithm>
#include <atomic>
#include <fstream>
#include <array>
#include <cstring>
#include <mutex>
#include "app/app.h"
#include "core/input.h"
#include "core/log.h"
#include "cpu/ppc_ops.h"
#include "gpu/compiler.h"
#include "kernel/kernel.h"
#include "live/guide.h"
#include "common/bindings.h"
#include "common/prompts.h"
#include "common/options.h"
#include "common/look.h"
#include "common/shadows.h"
#include "common/fps.h"
#include "common/mouse.h"
#include "common/menu_mouse.h"
#include "common/pad_activity.h"

extern const char kImageSha1[];
namespace bodycount { int PrepareShaders(const std::filesystem::path& assets); }

namespace {
namespace fs = std::filesystem;

#ifdef _WIN32
uint64_t HostTicks() { return GetTickCount64(); }
#else
using app::HostTicks;
#endif
std::mutex keys_lock;
std::array<bool, 256> held{};
std::array<uint64_t, 256> until{};
// TU1 action IDs registered at 82D08928, 82D089F8 and 82D08A28.
constexpr uint32_t kReload = 2, kActivate = 15, kReloadPickup = 18;
constexpr uint32_t kKeyboardX = 1u << 31;
std::atomic<uint32_t> keyboard_actions{};

bool escape_pauses = false;
bool Message(void* hwnd, uint32_t msg, uintptr_t key, intptr_t lp, intptr_t* result) {
#ifdef _WIN32
    if (msg == WM_SIZE && key != SIZE_MINIMIZED) bodycount::look::Resize(LOWORD(lp), HIWORD(lp));
#else
    if ((msg == WM_KEYDOWN || msg == WM_KEYUP) && (key == VK_LMENU || key == VK_RMENU)) key = VK_MENU;
#endif
    if (bodycount::mouse::Message(hwnd, msg, key, lp, result)) return true;
    std::lock_guard lock(keys_lock);
    const bool press = msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN;
    const bool release = msg == WM_KEYUP || msg == WM_SYSKEYUP;
    if (release && key < held.size()) held[key] = false;
    if (bodycount::menu::Message(hwnd, msg, key, lp)) {
        if (press && key < held.size()) {
            held[key] = false;
            until[key] = 0;
        }
        *result = 0;
        return true;
    }
    if (msg == WM_LBUTTONDOWN && !bodycount::look::Active() && !bodycount::live::IsOpen()) {
        // Briefings have a Continue action but no interactive menu rows.
        bodycount::prompts::SetKeyboardMouse(true);
        until[VK_SPACE] = HostTicks() + 75;
        *result = 0;
        return true;
    }
    if (msg == WM_KILLFOCUS || msg == WM_CANCELMODE || (msg == WM_ACTIVATEAPP && !key) ||
        (msg == WM_ACTIVATE && LOWORD(key) == WA_INACTIVE)) {
        held.fill(false);
        until.fill(0);
        keyboard_actions = 0;
        bodycount::menu::Reset();
    } else if (msg == WM_SYSCHAR && held[VK_MENU] && bodycount::look::Active()) {
        // An Alt-bound action plus Space must not open the window menu.
        *result = 0;
        return true;
    } else if (key < held.size()) {
        // A repeated key after binding capture or focus loss is not a new press.
        if (press && !(lp & (1LL << 30))) {
            bodycount::menu::CancelPointer();
            bodycount::prompts::SetKeyboardMouse(true);
            if (key == VK_ESCAPE && !held[key])
                escape_pauses = bodycount::look::Active() && !bodycount::menu::PointerVisible();
            // Capabilities and rumble also poll the pad. Keep short taps through
            // a gameplay tick even if one of those calls samples them first.
            if (!held[key]) until[key] = HostTicks() + 75;
            held[key] = true;
        }
        if (key == VK_MENU && (press || release)) {
            *result = 0;  // Alt is bindable. Keep Alt+F4 on the system path.
            return true;
        }
    }
    return false;
}

void Poll(int port, input::Pad& pad) {
    bodycount::live::Pad(port, pad);
    std::lock_guard lock(keys_lock);
    if (port != input::KeyboardPort() || unsigned(port) >= app::kPorts) return;
    static bodycount::PadActivity controller;
    if (bodycount::live::IsOpen()) {
        keyboard_actions = 0;
        held.fill(false);
        until.fill(0);
        bodycount::menu::Reset();
        return;
    }
    // The guest port stays connected for the keyboard even with no physical pad.
    const bool connected = input::PadConnected(app::Get().players[port].pad);
    if (controller.Sample(pad, connected) && (!bodycount::menu::ChoosingKey() || (pad.buttons & input::kB))) {
        bodycount::menu::CancelPointer();
        if (bodycount::prompts::KeyboardMouse()) {
            // Drop tap extensions, while still allowing mixed held inputs.
            until.fill(0);
            bodycount::mouse::ClearTaps();
            bodycount::prompts::SetKeyboardMouse(false);
        }
    } else if (!connected && !bodycount::prompts::KeyboardMouse()) {
        bodycount::prompts::SetKeyboardMouse(true);
    }
    const bool menu = bodycount::menu::Poll(pad);
    if (menu) bodycount::look::MenuAspect();
    const bool playing = !menu && bodycount::look::Active();
    if (!playing) keyboard_actions = 0;
    bodycount::mouse::Tick(bodycount::menu::PointerVisible() && bodycount::prompts::KeyboardMouse(), playing);
    bodycount::prompts::SetGameplay(playing);
    if (menu && bodycount::menu::ChoosingKey()) {
        held.fill(false);
        until.fill(0);
        pad = {.connected = pad.connected};
        return;
    }
    // Held gameplay keys must not navigate a controller-opened pause menu.
    if (!playing && !bodycount::prompts::KeyboardMouse()) return;

    using namespace input;
    using namespace bodycount::bindings;
    const auto keys = playing ? Snapshot() : defaults;
    const auto mouse = playing ? bodycount::mouse::ReadButtons() : bodycount::mouse::Buttons{};
    const auto now = HostTicks();
    auto down = [&](uint32_t key) {
        return (key < held.size() && (held[key] || now < until[key])) ||
               (key < mouse.size() && mouse[key]);
    };
    // Menus keep their fixed navigation. Explicit gameplay bindings win
    // over the keyboard-only controller shortcuts and wheel fallback.
    auto shortcut = [&](uint32_t key) {
        return down(key) && (!playing || std::find(keys.begin(), keys.end(), key) == keys.end());
    };
    if (shortcut(VK_RETURN)) pad.buttons |= kStart;
    if (shortcut(VK_TAB)) pad.buttons |= kBack;
    if (down(VK_ESCAPE)) pad.buttons |= escape_pauses ? kStart : kB;
    if (down(playing ? keys[Adrenaline] : VK_UP)) pad.buttons |= kDpadUp;
    if (down(playing ? keys[Explosive] : VK_RIGHT)) pad.buttons |= kDpadRight;
    if (down(playing ? keys[Airstrike] : VK_DOWN)) pad.buttons |= kDpadDown;
    if (down(playing ? keys[Pulse] : VK_LEFT)) pad.buttons |= kDpadLeft;
    if (down(keys[Jump])) pad.buttons |= kA;
    if (down(keys[Melee]) || shortcut(VK_BACK)) pad.buttons |= kB;
    if (playing) {
        // The box and cylinder trigger scripts query Reload_PickUp directly
        // (821B7A80, 82DE99DC). Preserve a physical X held on the same port.
        const bool activate = down(keys[Activate]);
        keyboard_actions = (uint32_t(down(keys[Reload])) << kReload) |
                           (uint32_t(activate) << kActivate) |
                           (activate && !(pad.buttons & kX) ? kKeyboardX : 0);
        if (activate) pad.buttons |= kX;
    } else if (down('R')) pad.buttons |= kX;
    if (down(keys[Switch]) || (playing && WheelSwap() && (shortcut(WheelUp) || shortcut(WheelDown))))
        pad.buttons |= kY;
    if (down(keys[Mine])) pad.buttons |= kLeftShoulder;
    if (down(playing ? keys[Grenade] : 'E')) pad.buttons |= kRightShoulder;
    if (down(keys[Sprint])) pad.buttons |= kLeftThumb;
    if (down(keys[Crouch])) pad.buttons |= kRightThumb;
    if (down(keys[Aim]) || shortcut(VK_CONTROL)) pad.left_trigger = 255;
    if (down(keys[Fire])) pad.right_trigger = 255;
    auto axis = [](bool positive, bool negative, int16_t& value) {
        if (positive != negative) value = positive ? 32767 : -32767;
    };
    axis(down(keys[Right]), down(keys[Left]), pad.lx);
    axis(down(keys[Forward]), down(keys[Backward]), pad.ly);
    axis(shortcut('L'), shortcut('J'), pad.rx);
    axis(shortcut('I'), shortcut('K'), pad.ry);
}

#if defined(_WIN32) && !defined(BODYCOUNT_SHIPPING)
void SetShaderCaches(const fs::path& assets) {
    gpu::SetD3D12Preload(assets / "pc/d3d12", 0xcc85120e6cfe3ff7ULL, 0xffb5da6343473ff2ULL);
    gpu::SetShaderPreload(gpu::ShaderTarget::Dxbc, assets / "pc", 0xc354081b2251368eULL);
    gpu::SetShaderPreload(gpu::ShaderTarget::Spirv, assets / "pc", 0x39ad6d0f38e8d6e2ULL);
}
#endif

fs::path InstalledAssets(const fs::path& assets) {
#ifdef BODYCOUNT_SHIPPING
    // Portable setup leaves the user's source media in the outer folder.
    if (!assets.empty()) return assets / "installed";
#endif
    return assets;
}

bool FindBodycount(const fs::path& folder, app::GameFiles& game) {
    const auto assets = InstalledAssets(folder);
    bodycount::prompts::Install();
    bodycount::prompts::SetKeyboardMouse(input::KeyboardPort() >= 0);
    const auto update = assets / "update";
    game.dir = assets / "disc";
    auto verify = [&](const fs::path& name, const char* sha, std::vector<uint8_t>& bytes) {
        std::ifstream file(name, std::ios::binary);
        if (file) {
            bytes.assign(std::istreambuf_iterator<char>(file), {});
            if (app::Sha1(bytes) == sha) return true;
        }
        LOGE("Missing or invalid game file: %s", name.string().c_str());
        return false;
    };
    std::vector<uint8_t> data;
    std::error_code ec;
    if (assets.empty() || !fs::is_regular_file(game.dir / "data_x360/config_platform.dat", ec) ||
        !fs::is_regular_file(assets / "pc/gui/menus/in_game/pc_menus.xml", ec) ||
        !fs::is_regular_file(assets / "pc/gui/gui_composite_groups.xml", ec) ||
        !fs::is_regular_file(assets / "pc/gui/composite_groups/hud/hud_prompts.xml", ec) ||
        !fs::is_regular_file(assets / "pc/gui/composite_groups/hud/pc_osb.xml", ec) ||
        !fs::is_regular_file(assets / "pc/system/memory_map_update.dat", ec) ||
        !verify(assets / "pc/platform/config_platform.dat", "3b84adb7915bdc91b2a33aa0d310e0b5b6376f1a", data) ||
        !verify(update / "default.xex", kImageSha1, game.xex) ||
        !verify(update / "nefs/x360_000.000", "d1b09ad56dd138e2b5ea979b246b705cddab4f4c", data) ||
        !verify(update / "nefs/x360_000.nfs", "3be7a3e29183f4deee4338a428666464abff56e0", data) ||
        !verify(update / "system/memory_map_application.dat", "ca0c9f87e9fc788f692d10340e478941b86b9905", data) ||
        !verify(assets / "pc/mission/x360_000.040", "0f461c75e9f5f8f8990033c10de0b998d0bdc203", data)) {
#ifdef _WIN32
        MessageBoxW(nullptr, app::kGame.missing, app::kGame.short_title, MB_ICONERROR);
#else
        LOGE("Missing game files. Run Bodycount setup with the disc and TU1.");
#endif
        return false;
    }
    LOGR("Bodycount TU1: %s, sha1 %s", update.string().c_str(), kImageSha1);
#if defined(_WIN32) && !defined(BODYCOUNT_SHIPPING)
    SetShaderCaches(assets);
#endif
    kernel::MountFolder("\\Device\\Update", update.string());
    kernel::MountFolder("\\Device\\Update\\gui", (assets / "pc/gui").string());
    kernel::MountDiscOverlay("data\\system", (assets / "pc/system").string());
    kernel::MountDiscOverlay("data_x360\\NeFS", (assets / "pc/mission").string());
    kernel::MountDiscOverlay("data_x360", (assets / "pc/platform").string());
    return kernel::CreateSymbolicLink("\\??\\update:", "\\Device\\Update");
}
}  // namespace

void BodycountKeyboardAction(PPCContext& ctx, uint8_t* base) {
    const auto action = uint32_t(ctx.r[27]);
    if (action != kReload && action != kActivate && action != kReloadPickup) return;
    const auto port = PPC_LD32(ctx.r[31] + 1328);
    if (port >= app::kPorts || int(port) != input::KeyboardPort()) return;
    const auto keys = keyboard_actions.load();
    // Don't let the script button also reload the player's weapon.
    if ((keys & kKeyboardX) && action != kActivate) ctx.r[9] = 0;
    // Merge before the gameplay gate. TU1 generates press, hold and release.
    ctx.r[9] |= (keys >> action) & 1u;
}

void BodycountPickupTargets(PPCContext& ctx, uint8_t* base) {
    // PlayerTemplate aims intel and health one metre left and ammo one
    // metre right. Both the flight and collection test use these vectors.
    const uint32_t intel = ctx.r[28], ammo = ctx.r[27], health = ctx.r[26];
    if (PPC_LDF32(intel) != 1.f || PPC_LDF32(ammo) != -1.f || PPC_LDF32(health) != 1.f) return;
    PPC_STF32(intel, 0.f);
    PPC_STF32(ammo, 0.f);
    PPC_STF32(health, 0.f);
}

void BodycountCachePrimary(PPCContext& ctx, uint8_t*) {
    if (ctx.r[30] != 0) return;
    std::lock_guard lock(keys_lock);
    if (bodycount::menu::TakeCachePrimary(ctx.r[27])) ctx.r[3] = 1;
}

void BodycountMissionClick(PPCContext& ctx, uint8_t*) {
    std::lock_guard lock(keys_lock);
    if (bodycount::menu::TakeMissionClick(ctx.r[31])) ctx.r[3] = 1;
}

void BodycountListScroll(PPCContext& ctx, uint8_t*) {
    std::lock_guard lock(keys_lock);
    bodycount::menu::ListScroll(ctx.r[31], ctx.f[31], ctx.f[11], ctx.f[10]);
}

void BodycountListHover(PPCContext& ctx, uint8_t*) {
    const uint32_t box = ctx.r[31];
    std::lock_guard lock(keys_lock);
    if (uint8_t(ctx.r[27]) || uint8_t(ctx.r[26])) return;
    int target = bodycount::menu::ListHover(box);
    if (target < 0) return;
    const int current = int(kernel::R32(box + 1104));
    if (current == target) return;
    // One native selection step updates the highlight, description and clipping.
    bool up = target < current;
    kernel::W32(box + 1104, target + (up ? 1 : -1));
    ctx.r[up ? 27 : 26] = 1;
}

void BodycountMenuHover(PPCContext& ctx, uint8_t*) {
    if (ctx.r[28] != 6) return;  // Keyboard, wheel or controller navigation wins.
    const uint32_t menu = ctx.r[29];
    bodycount::menu::Hover hover;
    {
        std::lock_guard lock(keys_lock);
        hover = bodycount::menu::PendingHover(menu);
    }
    if (!hover.element) return;
    if (hover.entry) {
        kernel::CallGuest(ctx, 0x82D7C390, {hover.element, hover.entry});
        return;
    }
    if (hover.slider >= 0) {
        // Start one entry away so TU1 applies even a long drag as a single
        // list change, updating arrows, sound, settings and text together.
        const auto item = hover.element;
        const auto first = kernel::R32(item + 492);
        const bool right = hover.slider > 0;
        kernel::W32(item + 512, first + 304 * (hover.slider + (right ? -1 : 1)));
        kernel::CallGuest(ctx, 0x82D7C980, {item, right ? 3u : 2u});
        return;
    }
    // Focus by name clears the old highlight. Event 1 starts the same
    // lens flare and highlight as directional navigation at 82D734B4.
    const auto key = hover.element + 32;
    if (kernel::CallGuest(ctx, 0x82D5A310, {menu, key}))
        kernel::CallGuest(ctx, 0x82D6F1F0, {menu, 1, key, 0});
}

void BodycountQuitDesktop(PPCContext& ctx, uint8_t*) {
    if (kernel::ReadCString(ctx.r[5], 16) != "pcQuitBtn" ||
        kernel::ReadCString(ctx.r[3] + 8, 16) != "mainMenu") return;
    // Use the same window-thread shutdown path as Alt+F4.
#ifdef _WIN32
    PostMessageW(static_cast<HWND>(app::Window()), WM_CLOSE, 0, 0);
#else
    app::PostHostMessage(static_cast<app::HostWindow>(app::Window()), WM_CLOSE, 0, 0);
#endif
}

const app::GameInfo app::kGame = {
    .title = L"Bodycount",
    .short_title = L"Bodycount",
    .name = L"Bodycount",
    .log = "bodycount",
    .settings = "settings.toml",
    .splash = L"splash",
    .missing = L"Bodycount requires the extracted disc, title update 1 and prepared PC assets. Choose Prepare game in the launcher.",
    .images = {{"default.xex", "Bodycount"}},
    .options = bodycount::options::Settings(),
    .init = [] {
        static const bodycount::shadows::Hooks hooks;
        gpu::g_shader_hooks = &hooks;
        bodycount::options::Init();
    },
    .loaded = [] {
        constexpr auto path = "/gui/menus/in_game/pc_menus.xml";
        if (kernel::ReadCString(0x821180A8) == "/gui/menus/in_game/in_game_menus.xml")
            std::memcpy(kernel::HostPtr(0x821180A8), path, std::strlen(path) + 1);
    },
    .window = [](void* hwnd) {
        bodycount::mouse::Init(hwnd);
        bodycount::live::Window(hwnd);
    },
    .message = Message,
    .ui = [](double fps) {
        bodycount::fps::Present();
        bodycount::live::Draw(fps);
        bodycount::mouse::GuideVisibility(bodycount::live::IsOpen());
    },
    .pad = Poll,
    .shutdown = bodycount::live::Shutdown,
    .filter = bodycount::live::Message,
    .languages = {app::kEnglish, app::kFrench, app::kGerman, app::kSpanish, app::kItalian},
    .find_game = FindBodycount,
    .prepare_shaders = [](const fs::path& folder) {
        return bodycount::PrepareShaders(InstalledAssets(folder));
    },
    // TU1 uses a 1040-pixel pitch for its 1024-wide scene. The shadow
    // map shares this pitch but uses depth tile zero.
    .multisample = [](uint32_t pitch, uint32_t base, bool depth) {
        return pitch == 1040 && base == (depth ? 585u : 0u);
    },
    .present_aspect = bodycount::look::PresentAspect,
    .draw_constants = bodycount::look::DrawConstants,
    .shadow_scale = bodycount::options::ShadowScale,
    .shadow_filter = [](uint64_t shader, uint32_t& slot, uint32_t& component) {
        // TU1 ambient pass uses four taps from t3 and frac(uv * c253.z) for their weights.
        if (shader != bodycount::shadows::kAmbient) return false;
        slot = 3;
        component = 253 * 4 + 2;
        return true;
    },
    .shadow_bias = [](uint8_t* ps, float scale) {
        // TU1's far tile uses c24.w both in the main comparison and in the blend.
        // Keep its 1024-wide bias in texels, with a floor for grazing surfaces above 4096.
        auto* far_bias = ps + 24 * 16 + 3 * 4;
        ppc_stf32(far_bias, ppc_ldf32(far_bias) / std::clamp(scale, 1.f, 4.f));
    },
};
