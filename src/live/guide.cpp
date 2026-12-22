#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#undef CreateSymbolicLink
#else
#include "app/host_window.h"
#endif
#include <atomic>
#include <cstdlib>
#include <string_view>
#include "guide.h"
#include "app/app.h"
#include "core/input.h"
#include "gpu/backend.h"
#include <rex/ui/ui_system.h>
#include <rexglue_guide/guide.h>
#include "../../third_party/rexliveless/src/guest.h"
#include "../../third_party/rexliveless/src/input.h"
#include "../../third_party/rexliveless/src/live.h"
#include "../../third_party/rexliveless/src/live_sessions.h"

namespace bodycount::live {
namespace {
rex::ui::IUISystem ui;
std::atomic<bool> installed{false};
}

void Window(void*) {
    const char* enabled = std::getenv("BODYCOUNT_REXLIVELESS");
    if (enabled && std::string_view(enabled) == "0") return;
    std::lock_guard lock(app::UiLock());
    auto* fonts = ImGui::GetIO().Fonts;
    if (fonts->Fonts.empty()) fonts->AddFontDefault();
    rexglue_guide::ConfigureFonts(fonts);
    rexglue_guide::Config config;
    config.title_name = "Bodycount";
    const int instance = app::Instance();
    config.data_dir = app::ExeDir() / (instance > 1 ? "hdd" + std::to_string(instance) : "hdd") / "rexliveless";
    config.sign_in_at_startup = [] { return false; };
    config.create_texture = [](uint32_t width, uint32_t height, const uint8_t* rgba) {
        return ImTextureID(gpu::CreateUiTexture(width, height, rgba));
    };
    config.destroy_texture = [](ImTextureID texture) { gpu::DestroyUiTexture(uint64_t(texture)); };
    rexglue_guide::Install(ui, std::move(config));
    rexglue_guide::guest::InstallExports();
    installed = true;
    LOGR("RexLiveless Guide installed (F10), local profile active");
}

void Draw(double) {
    if (installed) ui.Draw();
}

bool IsOpen() { return installed && rexglue_guide::IsOpen(); }

void Pad(int port, input::Pad& pad) {
    if (!installed) return;
#ifdef _WIN32
    const auto window = static_cast<HWND>(app::Window());
    const bool focused = window == GetForegroundWindow() && !IsIconic(window);
#else
    const auto window = static_cast<app::HostWindow>(app::Window());
    const bool focused = window == app::FocusedWindow() && app::Visible(window) && !app::Minimized(window);
#endif
    const auto p = focused ? pad : input::Pad{};
    rexglue_guide::ObservePad(port, p.buttons, p.left_trigger, p.right_trigger, p.lx, p.ly, 0);
    if (IsOpen()) pad = {.connected = pad.connected};
}

bool Message(uint32_t msg, uintptr_t key) {
    if (!installed) return false;
    if (msg == WM_KEYDOWN || msg == WM_KEYUP || msg == WM_SYSKEYDOWN || msg == WM_SYSKEYUP)
        return key == VK_F10 || (key != VK_F4 && IsOpen());
    return IsOpen() && (msg == WM_CHAR || (msg >= WM_MOUSEFIRST && msg <= WM_MOUSELAST));
}

void Shutdown() {
    if (!installed) return;
    rexglue_guide::LiveSnapshot primary;
    {
        std::lock_guard lock(app::UiLock());
        if (!installed.exchange(false)) return;
        primary = rexglue_guide::live::Snapshot();
        rexglue_guide::Shutdown();
    }
    rexglue_guide::sessions::WithdrawHosted(primary);
    rexglue_guide::guest::Shutdown();
}
}
