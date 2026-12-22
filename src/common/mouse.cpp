#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <imgui.h>

#include "app/app.h"
#include "common/mouse.h"
#include "common/look.h"
#include "common/pointer.h"
#include "common/prompts.h"
#include "core/log.h"
#include "live/guide.h"

#include <atomic>
#include <mutex>

namespace bodycount::mouse {
namespace {
constexpr UINT kSync = WM_APP + 0x42;
constexpr UINT_PTR kReleaseTimer = 0x424D;
std::atomic<HWND> window{};
std::atomic<bool> requested{};
std::atomic<bool> in_menu{};
std::atomic<uint32_t> sensitivity{100};
std::atomic<bool> invert_y{false};

struct Button {
    bool held = false;
    ULONGLONG until = 0;
    void Set(bool down) {
        held = down;
        if (down) until = GetTickCount64() + 55;
    }
    bool Down(ULONGLONG now) const { return held || until > now; }
};
std::mutex buttons;
std::array<Button, VK_XBUTTON2 + 1> pressed{};
ULONGLONG wheel_up = 0, wheel_down = 0;

void ClearButtons() {
    std::lock_guard lock(buttons);
    pressed = {};
    wheel_up = wheel_down = 0;
}

// Only the window thread owns the clip, cursor visibility and timer.
bool captured = false;
bool modal = false;
HCURSOR pointer = nullptr;
bool owns_cursor_flag = false;
RECT clip{};
POINT absolute{};
bool have_absolute = false;

void Release(HWND hwnd) {
    requested = false;
    if (!captured) return;
    captured = false;
    KillTimer(hwnd, kReleaseTimer);
    RECT current;
    if (GetClipCursor(&current) && EqualRect(&current, &clip)) ClipCursor(nullptr);
    ShowCursor(TRUE);
    have_absolute = false;
    look::Reset();
    ClearButtons();
}

bool Foreground(HWND hwnd) {
    return hwnd == GetForegroundWindow() && IsWindowVisible(hwnd) && !IsIconic(hwnd);
}

void RemovePointer() {
    const auto current = GetCursor();
    if ((pointer && current == pointer) || (owns_cursor_flag && !current))
        SetCursor(LoadCursorW(nullptr, IDC_ARROW));
    if (pointer) DestroyCursor(pointer);
    pointer = nullptr;
    if (owns_cursor_flag) {
        std::lock_guard lock(app::UiLock());
        ImGui::GetIO().ConfigFlags &= ~ImGuiConfigFlags_NoMouseCursorChange;
        owns_cursor_flag = false;
    }
}

HCURSOR ClientCursor() {
    // FMVs and scripted cameras release raw input but still hide the pointer.
    if (!in_menu || captured) return nullptr;
    return pointer ? pointer : LoadCursorW(nullptr, IDC_ARROW);
}

void UpdatePointer(HWND hwnd) {
    if (modal || !Foreground(hwnd) || GetFocus() != hwnd || live::IsOpen()) {
        RemovePointer();
        return;
    }
    if (in_menu && !pointer) {
        const int size = GetSystemMetricsForDpi(SM_CXCURSOR, GetDpiForWindow(hwnd));
        if (size > 0) pointer = CreateMenuPointer(size);
    }
    if (!owns_cursor_flag) {
        // The Guide's Win32 backend sees WM_SETCURSOR before the title.
        std::lock_guard lock(app::UiLock());
        auto& flags = ImGui::GetIO().ConfigFlags;
        owns_cursor_flag = !(flags & ImGuiConfigFlags_NoMouseCursorChange);
        flags |= ImGuiConfigFlags_NoMouseCursorChange;
    }
    // A stationary mouse receives no WM_SETCURSOR when a movie starts or ends.
    POINT p;
    RECT client;
    if (GetCursorPos(&p) && WindowFromPoint(p) == hwnd && ScreenToClient(hwnd, &p) &&
        GetClientRect(hwnd, &client) && PtInRect(&client, p)) SetCursor(ClientCursor());
}

void Sync(HWND hwnd) {
    if (!requested || modal || !Foreground(hwnd) || GetFocus() != hwnd || live::IsOpen() || !look::Active()) {
        Release(hwnd);
        return;
    }
    RECT rect;
    if (!GetClientRect(hwnd, &rect) || IsRectEmpty(&rect)) {
        Release(hwnd);
        return;
    }
    MapWindowPoints(hwnd, nullptr, reinterpret_cast<POINT*>(&rect), 2);
    if (captured && EqualRect(&clip, &rect)) return;
    if (!ClipCursor(&rect)) {
        Release(hwnd);
        return;
    }
    // Windows can trim the requested rectangle for a partly off-screen window.
    if (!GetClipCursor(&clip)) clip = rect;
    // A pause or loading screen may stop guest polling entirely.
    if (!captured) {
        if (!SetTimer(hwnd, kReleaseTimer, 50, nullptr)) {
            ClipCursor(nullptr);
            requested = false;
            return;
        }
        ShowCursor(FALSE);
        captured = true;
    }
}

void Movement(LPARAM data) {
    RAWINPUT raw{};
    UINT bytes = sizeof(raw);
    if (GetRawInputData(reinterpret_cast<HRAWINPUT>(data), RID_INPUT, &raw, &bytes, sizeof(RAWINPUTHEADER)) ==
        UINT(-1) || raw.header.dwType != RIM_TYPEMOUSE) return;
    const RAWMOUSE& mouse = raw.data.mouse;
    float x = float(mouse.lLastX), y = float(mouse.lLastY);
    if (mouse.usFlags & MOUSE_MOVE_ABSOLUTE) {
        // Some remote desktops send normalized absolute positions.
        POINT previous = absolute;
        absolute = {mouse.lLastX, mouse.lLastY};
        if (!have_absolute) {
            have_absolute = true;
            return;
        }
        bool desktop = mouse.usFlags & MOUSE_VIRTUAL_DESKTOP;
        x = (x - previous.x) * GetSystemMetrics(desktop ? SM_CXVIRTUALSCREEN : SM_CXSCREEN) / 65535.f;
        y = (y - previous.y) * GetSystemMetrics(desktop ? SM_CYVIRTUALSCREEN : SM_CYSCREEN) / 65535.f;
    } else {
        have_absolute = false;
    }
    if (!x && !y) return;
    prompts::SetKeyboardMouse(true);
    float radians = 0.001f * sensitivity.load() / 100.f;
    look::Add(x * radians, (invert_y ? -y : y) * radians);
}
}  // namespace

void Init(void* handle) {
    auto hwnd = static_cast<HWND>(handle);
    RAWINPUTDEVICE mouse{1, 2, 0, hwnd};  // foreground only, keep standard menu messages
    if (!RegisterRawInputDevices(&mouse, 1, sizeof(mouse))) {
        LOGE("Mouse registration failed (%lu)", GetLastError());
        return;
    }
    window = hwnd;
    PostMessageW(hwnd, kSync, 0, 0);
}

void GuideVisibility(bool open) {
    // The Guide can open or close while the guest isn't polling input.
    static bool previous = false;
    if (open == previous) return;
    if (auto hwnd = window.load(); hwnd && PostMessageW(hwnd, kSync, 0, 0)) previous = open;
}

void Tick(bool show_pointer, bool playing) {
    HWND hwnd = window.load();
    if (!hwnd) return;
    bool want = playing && !live::IsOpen() && Foreground(hwnd);
    const bool menu_changed = in_menu.exchange(show_pointer) != show_pointer;
    const bool changed = requested.exchange(want) != want;
    if (changed && !want) ClearButtons();
    if ((changed || menu_changed) && !PostMessageW(hwnd, kSync, 0, 0)) {
        requested = false;
        in_menu = false;
    }
}

bool Message(void* handle, uint32_t msg, uintptr_t wp, intptr_t lp, intptr_t* result) {
    auto hwnd = static_cast<HWND>(handle);
    if (!hwnd || window.load() != hwnd) return false;
    if (msg == WM_DESTROY) {
        window = nullptr;
        in_menu = false;
        RemovePointer();
        RAWINPUTDEVICE mouse{1, 2, RIDEV_REMOVE, nullptr};
        RegisterRawInputDevices(&mouse, 1, sizeof(mouse));
        Release(hwnd);
        return false;
    }
    if (msg == WM_ENTERMENULOOP || msg == WM_ENTERSIZEMOVE) modal = true;
    if (msg == WM_EXITMENULOOP || msg == WM_EXITSIZEMOVE) modal = false;
    if (modal || msg == WM_CANCELMODE || msg == WM_KILLFOCUS || (msg == WM_ACTIVATEAPP && !wp) ||
        (msg == WM_ACTIVATE && LOWORD(wp) == WA_INACTIVE)) {
        Release(hwnd);
        RemovePointer();
        return false;
    }
    if (msg == WM_DPICHANGED) RemovePointer();
    if (msg == WM_SETFOCUS || msg == WM_DPICHANGED || msg == WM_EXITMENULOOP || msg == WM_EXITSIZEMOVE)
        UpdatePointer(hwnd);
    if (msg == WM_SETCURSOR && LOWORD(lp) == HTCLIENT && !modal && !live::IsOpen() &&
        Foreground(hwnd) && GetFocus() == hwnd) {
        SetCursor(ClientCursor());
        *result = TRUE;
        return true;
    }
    if (msg == kSync || (msg == WM_TIMER && wp == kReleaseTimer)) {
        Sync(hwnd);
        if (msg == kSync) UpdatePointer(hwnd);
        *result = 0;
        return true;
    }
    if (!captured) return false;
    if (msg == WM_SIZE || msg == WM_MOVE) Sync(hwnd);
    if (msg != WM_INPUT && (msg < WM_MOUSEFIRST || msg > WM_MOUSELAST)) return false;
    if (!requested || !Foreground(hwnd) || live::IsOpen() || !look::Active()) {
        Release(hwnd);
        return false;
    }
    *result = 0;
    if (msg == WM_INPUT) {
        if (GET_RAWINPUT_CODE_WPARAM(wp) == RIM_INPUT) Movement(lp);
        *result = DefWindowProcW(hwnd, msg, wp, lp);  // WM_INPUT cleanup
        return true;
    }
    if (msg == WM_MOUSEMOVE) return true;
    std::lock_guard lock(buttons);
    if (!requested) return false;
    switch (msg) {
        case WM_LBUTTONDOWN: case WM_LBUTTONDBLCLK: case WM_LBUTTONUP:
            pressed[VK_LBUTTON].Set(msg != WM_LBUTTONUP);
            break;
        case WM_RBUTTONDOWN: case WM_RBUTTONDBLCLK: case WM_RBUTTONUP:
            pressed[VK_RBUTTON].Set(msg != WM_RBUTTONUP);
            break;
        case WM_MBUTTONDOWN: case WM_MBUTTONDBLCLK: case WM_MBUTTONUP:
            pressed[VK_MBUTTON].Set(msg != WM_MBUTTONUP);
            break;
        case WM_XBUTTONDOWN: case WM_XBUTTONDBLCLK: case WM_XBUTTONUP:
            pressed[GET_XBUTTON_WPARAM(wp) == XBUTTON1 ? VK_XBUTTON1 : VK_XBUTTON2].Set(msg != WM_XBUTTONUP);
            *result = TRUE;
            break;
        case WM_MOUSEWHEEL:
            if (const int delta = GET_WHEEL_DELTA_WPARAM(wp))
                (delta > 0 ? wheel_up : wheel_down) = GetTickCount64() + 75;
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
    for (auto& button : pressed) button.until = 0;
    wheel_up = wheel_down = 0;
}

Buttons ReadButtons() {
    Buttons down;
    if (!requested) return down;
    const auto now = GetTickCount64();
    std::lock_guard lock(buttons);
    for (size_t i = 1; i < pressed.size(); ++i) down[i] = pressed[i].Down(now);
    down[bindings::WheelUp] = wheel_up > now;
    down[bindings::WheelDown] = wheel_down > now;
    return down;
}

void SetSensitivity(uint32_t percent) { sensitivity = percent; }
void SetInvert(bool invert) { invert_y = invert; }
}  // namespace bodycount::mouse
