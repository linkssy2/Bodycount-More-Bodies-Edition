#include "app/host_window.h"
#include "common/look.h"
#include "common/mouse.h"
#include "common/pointer.h"
#include "common/prompts.h"
#include "core/log.h"
#include "live/guide.h"
#include <imgui.h>

#include <algorithm>
#include <array>
#include <atomic>
#include <mutex>

namespace bodycount::mouse {
namespace {
std::atomic<bool> requested{}, in_menu{}, invert_y{};
std::atomic<uint32_t> sensitivity{100};
std::mutex buttons;
struct {
    Buttons held;
    std::array<uint64_t, VK_XBUTTON2 + 1> until{};
    uint64_t wheel_up = 0, wheel_down = 0;
} pressed;

void ClearButtons() {
    std::lock_guard lock(buttons);
    pressed = {};
}

// Only the SDL event thread changes cursor state and relative mode.
bool active = false, owns_cursor = false;
SDL_Cursor* pointer = nullptr;
int pointer_size = 0;

void DestroyPointer() {
    if (!pointer) return;
    if (SDL_GetCursor() == pointer) SDL_SetCursor(SDL_GetDefaultCursor());
    SDL_DestroyCursor(pointer);
    pointer = nullptr;
}

void Resize(SDL_Window* window) {
    int w, h;
    app::HostDrawableSize(w, h);
    if (w > 0 && h > 0) look::Resize(w, h);
    const int size = std::clamp(int(SDL_GetWindowDisplayScale(window) * 32.f + .5f), 32, 96);
    if (size == pointer_size) return;
    pointer_size = size;
    DestroyPointer();
    auto* surface = SDL_CreateSurface(size, size, SDL_PIXELFORMAT_ARGB8888);
    if (!surface) return;
    for (int y = 0; y < size; ++y) {
        auto* row = static_cast<uint8_t*>(surface->pixels) + y * surface->pitch;
        for (int x = 0; x < size; ++x)
            reinterpret_cast<uint32_t*>(row)[x] = PointerPixel(x, y, size, false);
    }
    pointer = SDL_CreateColorCursor(surface, 0, 0);
    SDL_DestroySurface(surface);
}

bool Focused(SDL_Window* window) {
    return app::FocusedWindow() == window && app::Visible(window) && !app::Minimized(window);
}

void Sync(SDL_Window* window, bool release = false) {
    const bool own = !release && Focused(window) && !live::IsOpen();
    const bool play = own && requested && look::Active();
    if (play != active || (!play && SDL_GetWindowRelativeMouseMode(window))) {
        // Some remote displays do not support relative mode. Their ordinary
        // motion events still contain deltas, and buttons must stay usable.
        if (!SDL_SetWindowRelativeMouseMode(window, play)) {
            static bool logged = false;
            if (!logged) LOGE("SDL mouse capture failed: %s", SDL_GetError());
            logged = true;
        }
    }
    // A press can arrive before the first timer tick enables relative mode.
    if (!play && (active || release)) {
        look::Reset();
        ClearButtons();
    }
    active = play;
    if (own != owns_cursor) {
        auto& flags = ImGui::GetIO().ConfigFlags;
        if (own) flags |= ImGuiConfigFlags_NoMouseCursorChange;
        else {
            flags &= ~ImGuiConfigFlags_NoMouseCursorChange;
            SDL_SetCursor(SDL_GetDefaultCursor());
            SDL_ShowCursor();
        }
        owns_cursor = own;
    }
    if (!own) return;
    if (in_menu && !active) {
        auto* cursor = pointer ? pointer : SDL_GetDefaultCursor();
        if (SDL_GetCursor() != cursor) SDL_SetCursor(cursor);
        if (!SDL_CursorVisible()) SDL_ShowCursor();
    } else if (SDL_CursorVisible()) {
        SDL_HideCursor();
    }
}
}  // namespace

void Init(void* handle) {
    auto* window = static_cast<SDL_Window*>(handle);
    Resize(window);
    Sync(window);
}

void Tick(bool show_pointer, bool playing) {
    in_menu = show_pointer;
    const bool want = playing && app::FocusedWindow() && !live::IsOpen();
    if (requested.exchange(want) && !want) ClearButtons();
}

void GuideVisibility(bool open) {
    if (open && requested.exchange(false)) ClearButtons();
}

bool Message(void* handle, uint32_t msg, uintptr_t wp, intptr_t lp, intptr_t* result) {
    auto* window = static_cast<SDL_Window*>(handle);
    if (!window) return false;
    if (msg == WM_DESTROY || msg == WM_KILLFOCUS) {
        requested = false;
        Sync(window, true);
        if (msg == WM_DESTROY) DestroyPointer();
        return false;
    }
    if (msg == WM_SIZE || msg == WM_MOVE) Resize(window);
    // The host sends this tick even when loading or the guest stops polling.
    if (msg == WM_TIMER || msg == WM_SETFOCUS) {
        Sync(window);
        *result = 0;
        return true;
    }
    if (msg != WM_INPUT && (msg < WM_MOUSEFIRST || msg > WM_MOUSELAST)) return false;
    if (!requested || !Focused(window) || live::IsOpen() || !look::Active()) return false;
    *result = 0;
    if (msg == WM_INPUT) {
        // Borrowed for this callback only. The event thread supplies SDL xrel/yrel.
        const auto* delta = reinterpret_cast<const float*>(lp);
        if (delta && (delta[0] || delta[1])) {
            prompts::SetKeyboardMouse(true);
            const float radians = .001f * sensitivity.load() / 100.f;
            look::Add(delta[0] * radians, (invert_y ? -delta[1] : delta[1]) * radians);
        }
        return true;
    }
    if (msg == WM_MOUSEMOVE) return true;
    std::lock_guard lock(buttons);
    if (!requested) return false;
    const auto now = app::HostTicks();
    auto button = [now](unsigned key, bool down) {
        pressed.held[key] = down;
        if (down) pressed.until[key] = now + 55;
    };
    switch (msg) {
        case WM_LBUTTONDOWN: case WM_LBUTTONUP: button(VK_LBUTTON, msg != WM_LBUTTONUP); break;
        case WM_RBUTTONDOWN: case WM_RBUTTONUP: button(VK_RBUTTON, msg != WM_RBUTTONUP); break;
        case WM_MBUTTONDOWN: case WM_MBUTTONUP: button(VK_MBUTTON, msg != WM_MBUTTONUP); break;
        case WM_XBUTTONDOWN: case WM_XBUTTONUP:
            button(GET_XBUTTON_WPARAM(wp) == XBUTTON1 ? VK_XBUTTON1 : VK_XBUTTON2, msg != WM_XBUTTONUP);
            break;
        case WM_MOUSEWHEEL:
            if (const int delta = GET_WHEEL_DELTA_WPARAM(wp))
                (delta > 0 ? pressed.wheel_up : pressed.wheel_down) = now + 75;
            break;
        default: return false;
    }
    if (msg != WM_LBUTTONUP && msg != WM_RBUTTONUP && msg != WM_MBUTTONUP && msg != WM_XBUTTONUP &&
        (msg != WM_MOUSEWHEEL || GET_WHEEL_DELTA_WPARAM(wp)))
        prompts::SetKeyboardMouse(true);
    return true;
}

void ClearTaps() {
    std::lock_guard lock(buttons);
    pressed.until.fill(0);
    pressed.wheel_up = pressed.wheel_down = 0;
}

Buttons ReadButtons() {
    std::lock_guard lock(buttons);
    if (!requested) return {};
    Buttons down = pressed.held;
    const auto now = app::HostTicks();
    for (size_t i = 1; i < pressed.until.size(); ++i) if (pressed.until[i] > now) down.set(i);
    down[bindings::WheelUp] = pressed.wheel_up > now;
    down[bindings::WheelDown] = pressed.wheel_down > now;
    return down;
}

void SetSensitivity(uint32_t percent) { sensitivity = percent; }
void SetInvert(bool invert) { invert_y = invert; }
}  // namespace bodycount::mouse
