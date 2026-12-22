#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#undef CreateSymbolicLink
#else
#include "app/host_window.h"
#endif
#include "common/look.h"
#include "common/bindings.h"
#include "common/menu_mouse.h"
#include "common/pad_activity.h"
#include "common/prompts.h"
#include "app/app.h"
#include "core/input.h"
#include "kernel/kernel.h"

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <string_view>

namespace bodycount::menu {
namespace {
#ifdef _WIN32
uint64_t HostTicks() { return GetTickCount64(); }
#else
using app::HostTicks;
#endif
using kernel::R32;
using kernel::R8;
using namespace input;
using bindings::Action;
constexpr auto none = bindings::Count;

// All state is protected by the keyboard lock. Never inspect guest menus
// on the window thread.
struct Pointer {
    uint32_t screen = 0, tablet = 0, cache = 0, target = 0, drag = 0;
    float x = 0, y = 0;
    bool motion = false, click = false, held = false, back = false;
    int wheel = 0, index = -1;
    bool missions = false, multiplayer = false, popup = false, title = false;
    uint32_t missionBox = 0;
    int clickedRow = -1;
    uint64_t wheelNext = 0;
    double scrollFraction = 0;
    uint16_t pulse = 0;
    uint64_t release = 0, next = 0, deadline = 0;
    // The window thread receives a copy of the native button rectangles.
    // Guest rows and text are only accessed in the game's poll/update.
    struct Hit { uint32_t node = 0; float x = 0, y = 0; };
    std::array<Hit, bindings::Count> bindings{};
    Action focused = none, editing = none;
    uint32_t pending = 0;
    bool keys_page = false, refresh = false, invalid = false;
    uint16_t stick = 0, swallow = 0;
} mouse;

struct MenuPoint {
    float x, y;
    constexpr bool Inside() const { return x >= 0 && x < 1280 && y >= 0 && y < 720; }
};

constexpr MenuPoint ToMenuPoint(int width, int height, int x, int y) {
    // Match the presenter's centered 16:9 menu. Dragging past an edge needs the unclamped point.
    constexpr float aspect = 16.f / 9;
    const float w = std::min(float(width), height * aspect), h = w / aspect;
    return {(x - (width - w) * .5f) * 1280 / w, (y - (height - h) * .5f) * 720 / h};
}
static_assert(!ToMenuPoint(3440, 1440, 439, 720).Inside() && ToMenuPoint(3440, 1440, 440, 720).Inside());
static_assert(ToMenuPoint(5120, 1440, 3839, 720).Inside() && !ToMenuPoint(5120, 1440, 3840, 720).Inside());
static_assert(!ToMenuPoint(1920, 1200, 960, 59).Inside() && ToMenuPoint(1920, 1200, 960, 60).Inside());

bool Heap(uint32_t p, uint32_t n) {
    return p >= mem::kLargeBase && p <= mem::kLargeEnd - n && !(p & 3) &&
           mem::IsCommitted(p) && mem::IsCommitted(p + n - 1);
}

// Only the first logo and title accept an automatic press. TU1 displays
// profile and autosave dialogs on top of startMenu, so stop at any popup.
void SkipIntro(Pad& pad, uint32_t menu, std::string_view name) {
    static bool enabled = [] {
        const char* flag = std::getenv("BODYCOUNT_SKIP_INTRO");
        return flag && std::string_view(flag) == "1";
    }();
    if (!enabled || name == "legalTitleMenu") return;
    const bool logo = name == "gameEntry";
    if ((!logo && name != "startMenu") || pad.buttons || R32(0x832D9F20)) {
        enabled = false;
        return;
    }
    if (!R8(menu + 340)) return;
    // Wait for the menu to start accepting input. Keep a short pulse across
    // capabilities and vibration polls without carrying it to another screen.
    static uint64_t press = 0;
    static bool onLogo = false;
    const auto now = HostTicks();
    if (!press || onLogo != logo) {
        onLogo = logo;
        press = now + 300;
    }
    if (now >= press && now < press + 55) pad.buttons |= logo ? kA : kStart;
    if (!logo && now >= press + 55) enabled = false;
}

std::string_view MenuName(uint32_t addr) {
    const auto text = reinterpret_cast<const char*>(kernel::HostPtr(addr));
    return {text, strnlen(text, 16)};
}

bool Multiplayer(std::string_view screen) {
    return screen.starts_with("MP_") || screen.starts_with("results") || screen.starts_with("deathScreen");
}

uint32_t Screen(Pad* pad = nullptr) {
    if (!kernel::g_base || !mem::IsCommitted(0x8327B6B0) || look::Active()) return 0;
    auto mgr = R32(0x8327B6B0);
    if (!Heap(mgr, 0x114) || R32(mgr) != 0x8211974C) return 0;
    auto start = R32(mgr + 0x10C), end = R32(mgr + 0x110);
    if (start >= end || end - start > 256 || !Heap(end - 4, 4)) return 0;
    auto menu = R32(end - 4);
    if (!Heap(menu, 341)) return 0;  // Includes the input-ready byte at +340.
    // Loading videos, splash screens and HUDs can also have a menu stack.
    const auto name = MenuName(menu + 8);
    if (pad) SkipIntro(*pad, menu, name);
    if (Multiplayer(name)) return menu;
    constexpr std::string_view screens[] = {
        "startMenu", "firstTimeMenu", "mainMenu", "campaignMenu", "difficultyMenu", "optionsMenu",
        "multi_PopUp", "arcadeMode", "videoMenu", "audioMenu", "controlsMenu", "creditsMenu",
        "configMenu", "pcKeysMenu", "pauseKeysMenu", "pauseAudioMenu", "pauseVideoMenu", "pauseCtrlsMenu", "pauseOptsMenu",
        "pauseMenu", "stgCompleteMenu"
    };
    for (auto screen : screens) if (name == screen) return menu;
    return 0;
}

// The Network tablet and weapon cache live outside the front-end/pause stack.
uint32_t Hud() {
    if (!kernel::g_base || !mem::IsCommitted(0x8327B6EC)) return 0;
    auto hud = R32(0x8327B6EC);
    return Heap(hud, 6637) ? hud : 0;
}

uint32_t WeaponCache(uint32_t hud) {
    if (!hud || !R8(hud + 6636)) return 0;
    auto panel = R32(hud + 6632);
    return Heap(panel, 20) ? panel : 0;
}

uint32_t Tablet(uint32_t hud) {
    if (!hud || !R8(hud + 6628)) return 0;
    auto tabs = R32(hud + 6624);
    if (!Heap(tabs, 72) || R32(tabs) != 3 || R32(tabs + 4) != 3 ||
        R32(tabs + 8) != tabs + 12 || R32(tabs + 48) >= 3) return 0;
    return tabs;
}

struct Row {
    uint32_t node = 0;
    float x = 0, y = 0;
    int count = 0, index = 0;
};

bool IsSlider(uint32_t item) {
    auto name = reinterpret_cast<const char*>(kernel::HostPtr(item + 32));
    return !std::strncmp(name, "pcFov", 16) || !std::strncmp(name, "pcReticle", 16);
}

Row ReadRow(uint32_t menu, uint32_t node) {
    auto e = R32(node + 24);
    if (!Heap(e, 168) || R32(e + 160) != menu || !R8(e + 166) || !R8(e + 167)) return {};
    auto c = R32(e + 24);
    if (!Heap(c, 88)) return {};
    Row row{node, std::bit_cast<float>(R32(c + 80)) * 1280, std::bit_cast<float>(R32(c + 84)) * 720};
    if (!(row.x >= 0 && row.x < 1280 && row.y >= 0 && row.y < 720)) return {};
    if (R32(e) == 0x821196DC && Heap(e, 516)) {
        auto first = R32(e + 492), end = R32(e + 496), cur = R32(e + 512);
        if (cur < first || cur >= end || end - first > 304 * 512 ||
            (end - first) % 304 || (cur - first) % 304) return {};
        row.count = int((end - first) / 304);
        row.index = int((cur - first) / 304);
    } else if (R32(e) != 0x821196C4) return {};
    return row;
}

bool HitRow(std::string_view screen, std::string_view tag, const Row& row, float x, float y) {
    // TU1's lobby buttons share an origin. The visible labels are positioned
    // inside each composite, so the parent's normal rectangle overlaps them all.
    if ((screen == "MP_Screen" || screen == "MP_S_lobby_priv") && tag.size() > 3) {
        const bool party = screen == "MP_Screen";
        constexpr std::string_view modes[] = {"DM_Button", "TDM_Button", "COOP_Button", "PRIV_Button"};
        for (int i = 0; i < (party ? 4 : 3); ++i) {
            if (tag.substr(3) != modes[i]) continue;
            // The text's baseline sits 12 px below its rendered center.
            const float top = (party ? 234.f : 214.f) + i * 26;
            return x >= 285 && x < 580 && y >= top && y < top + 26;
        }
    }
    if (tag.starts_with("MP_P") && tag.find("_Sel") != tag.npos && tag[4] >= '1' && tag[4] <= '9') {
        int player = tag[4] - '0';
        if (tag[5] >= '0' && tag[5] <= '9') player = player * 10 + tag[5] - '0';
        if (player > 12) return false;
        // Team lobbies leave a gap for the second team heading.
        const float offset = tag.ends_with("_t") ? (player > 6 ? 86.f : 52.f) :
                             tag.ends_with("_p") ? 57.f : 60.f;
        const float center = row.y + offset - 12 + 27 * (player - 1);
        return x >= 720 && x < 1120 && y >= center - 13.5f && y < center + 13.5f;
    }
    if (tag.starts_with("DM_Gamer"))
        return x >= row.x - 12 && x < 1110 && y >= row.y - 14 && y < row.y + 14;
    if (tag.starts_with("TDM_Game"))
        return x >= row.x && x < 1110 && y >= row.y + 8 && y < row.y + 34;
    if (tag.starts_with("Coop_Gmr"))
        return x >= row.x && x < row.x + 360 && y >= row.y && y < row.y + 330;
    if (screen == "MP_TeamSelect") return false; // This page listens for Left/Right directly.
    float dx = x - row.x, dy = y - row.y;
    return dx >= -8 && dx < 265 && dy >= 0 && dy < (row.count ? 66 : 46);
}

uint16_t MultiplayerButton(std::string_view screen, float x, float y) {
    // Pending join/matchmaking pages have no controls of their own.
    if (screen.ends_with("_Pop") || screen.ends_with("_PopUp")) return 0;
    const bool lobby = screen == "MP_Screen" || screen.starts_with("MP_S_");
    const bool roster = screen == "MP_ScrPlyrList" || screen.ends_with("_PList");
    const bool leaderboard = screen.starts_with("MP_LeaderBrd");
    if (y >= 180 && y < 625) {
        if (screen == "MP_TeamSelect") {
            if (x >= 285 && x < 552) return kDpadLeft;
            if (x >= 818 && x < 1085) return kDpadRight;
        }
        // The two panes are separate menus. Switch with the title's own
        // tab action before permitting a subsequent click on a player.
        if ((lobby || leaderboard) && x >= (leaderboard ? 580 : 711) && x < 1135) return kRightShoulder;
        if (roster && x >= 280 && x < 556) return kLeftShoulder;
    }
    if (lobby || roster) {
        // Stable, non-overlapping rows from tools/menu/pc.py lobby_legends.
        if (y >= 628 && y < 663) {
            const float shift = roster ? 100.f : 0.f;
            if (x >= (roster ? 175 : 380) && x < 580 - shift) return kY;
            if ((lobby || screen == "MP_ScrPlyrList") && x >= 580 - shift && x < 805 - shift) return kX;
            if (x >= 805 - shift && x < 1005) return kA;
            if (x >= 1005 && x < 1165) return kB;
        } else if (y >= 663 && y < 700) {
            if (lobby && x >= 85 && x < 510) return kLeftThumb;
            if (lobby && x >= 510 && x < 800) return kRightThumb;
            if (x >= 800 && x < 1235) return roster ? kLeftShoulder : kRightShoulder;
        }
        return 0;
    }
    if (screen.starts_with("results")) {
        const float bottom = screen == "resultsDM" ? 640.f : 660.f;
        const float card = screen == "resultsDM" ? 920.f : screen == "resultsTDM" ? 780.f : 420.f;
        if (y >= bottom - 30 && y < bottom + 10) {
            if (x >= card - 177 && x < card + 5) return kY;
            if (x >= 930 && x < 1090) return kA;
        }
        return 0;
    }
    if (y < 627 || y >= 679) return 0;
    if (x >= 1010 && x < 1130) return kB;
    if (leaderboard && x >= 740 && x < 990) return kRightShoulder;
    if (x >= 858 && x < 1000) return kA;
    return 0;
}

void Press(Pad& pad, uint16_t button, uint64_t now) {
    pad.buttons |= button;
    mouse.pulse = button;
    // Capabilities and vibration also poll. Provide one press and a release
    // window before reading the guest's updated highlight or list cursor.
    mouse.release = now + 55;
    mouse.next = now + 105;
}

bool OverList() {
    if (mouse.missions) return mouse.x >= 292 && mouse.x < 1132 && mouse.y >= 165 && mouse.y < 563;
    if (mouse.cache) return mouse.x >= 280 && mouse.x < 674 && mouse.y >= 250 && mouse.y < 539;
    return mouse.tablet && mouse.x >= 300 && mouse.x < 695 && mouse.y >= 242 && mouse.y < 560;
}

void PollList(Pad& pad) {
    const auto now = HostTicks();
    if (now < mouse.release) pad.buttons |= mouse.pulse;
    if (now < mouse.next) return;
    const float x = mouse.x, y = mouse.y;
    const auto page = mouse.tablet ? R32(mouse.tablet + 48) : 0;
    const bool tabs = mouse.tablet && x >= 290 && x < 1070 && y >= 172 && y < 232;
    const bool footer = mouse.tablet && x >= 730 && x < 1055 && y >= 582 && y < 622;
    const bool slots = mouse.cache && y >= 545 && y < 584;
    const bool missions = mouse.missions && y >= 623 && y < 670;
    if (mouse.back || (mouse.click && ((footer && x >= 950) || (slots && x >= 865 && x < 960) ||
                                       (missions && x >= 1020 && x < 1130)))) {
        mouse.back = mouse.motion = mouse.click = false;
        mouse.clickedRow = -1;
        mouse.wheel = 0;
        Press(pad, kB, now);
    } else if (mouse.missions) {
        if (mouse.click && missions && x >= 880 && x < 1010) Press(pad, kA, now);
        if (!OverList()) mouse.motion = mouse.click = false;
    } else if (mouse.click && slots) {
        mouse.motion = mouse.click = false;
        mouse.wheel = 0;
        // Let TU1 check unlocks and assign the highlighted weapon to the slot.
        if (x >= 280 && x < 400) Press(pad, kA, now);
        if (x >= 475 && x < 635) Press(pad, kX, now);
    } else if (mouse.click && (tabs || footer)) {
        mouse.motion = mouse.click = false;
        mouse.wheel = 0;
        const auto dest = uint32_t((x - 290) / 260);
        if (footer || dest != page) {
            bool right = footer ? x >= 825 : dest == (page + 1) % 3;
            Press(pad, right ? kRightShoulder : kLeftShoulder, now);
        }
    } else if (!mouse.cache && std::abs(mouse.wheel) >= WHEEL_DELTA) {
        bool up = mouse.wheel > 0;
        mouse.wheel += up ? -WHEEL_DELTA : WHEEL_DELTA;
        if (tabs || page == 1) Press(pad, up ? kLeftShoulder : kRightShoulder, now);
        else Press(pad, up ? kDpadUp : kDpadDown, now);
    } else if (page == 1 || !OverList()) {
        mouse.motion = mouse.click = false;
    }
}

void BeginBinding(Action action, bool from_pad = false) {
    mouse.editing = action;
    mouse.target = mouse.bindings[action].node;
    mouse.deadline = HostTicks() + 2500;
    mouse.drag = mouse.pending = mouse.wheel = 0;
    mouse.index = -1;
    mouse.held = mouse.motion = mouse.click = mouse.invalid = false;
    mouse.refresh = true;
    if (!from_pad) prompts::SetKeyboardMouse(true);
}

void ChangeColumn(uint32_t menu, int direction) {
    // Use the live list positions. Audio and the last bindings column are shorter.
    const auto current = R32(menu + 336);
    if (!Heap(current, 28)) return;
    const auto from = ReadRow(menu, current);
    if (!from.count) return;
    const auto end = menu + 0x11C;
    auto node = R32(end + 4);
    float closest = 1e9f;
    for (int i = 0; i < 128 && node != end && Heap(node, 28); ++i, node = R32(node + 4)) {
        const auto row = ReadRow(menu, node);
        if (!row.count) continue;
        float dx = (row.x - from.x) * direction;
        if (std::abs(dx) < 8) continue;
        if (dx < 0) dx += 1280;
        const float distance = dx * 1024 + std::abs(row.y - from.y);
        if (distance >= closest) continue;
        closest = distance;
        mouse.target = row.node;
        mouse.index = -1;
        mouse.deadline = HostTicks() + 450;
    }
}

bool Capture(uint32_t msg, uintptr_t wp, intptr_t lp) {
    uint32_t key = 0;
    switch (msg) {
    case WM_KEYDOWN: case WM_SYSKEYDOWN:
        if (msg == WM_SYSKEYDOWN && wp == VK_F4) return false;
        if (lp & (1u << 30)) return true;
        key = uint32_t(wp);
        break;
    case WM_LBUTTONDBLCLK: case WM_LBUTTONDOWN: key = VK_LBUTTON; break;
    case WM_RBUTTONDOWN: key = VK_RBUTTON; break;
    case WM_MBUTTONDOWN: key = VK_MBUTTON; break;
    case WM_XBUTTONDOWN: key = GET_XBUTTON_WPARAM(wp) == XBUTTON1 ? VK_XBUTTON1 : VK_XBUTTON2; break;
    case WM_MOUSEWHEEL: key = GET_WHEEL_DELTA_WPARAM(wp) > 0 ? bindings::WheelUp : bindings::WheelDown; break;
    default: return msg >= WM_MOUSEFIRST && msg <= WM_MOUSELAST;
    }
    if (!mouse.pending) {
        prompts::SetKeyboardMouse(true);
        mouse.invalid = key != VK_ESCAPE && !bindings::Supported(key);
        mouse.refresh = true;
        if (!mouse.invalid) mouse.pending = key;
    }
    return true;
}
}  // namespace

void Reset() { mouse = {}; }
bool ChoosingKey() { return mouse.editing != none; }

void CancelPointer() {
    // Preserve the screen, binding editor and current guest selection.
    mouse.motion = mouse.click = mouse.held = mouse.back = false;
    mouse.target = mouse.drag = mouse.pulse = 0;
    mouse.index = mouse.clickedRow = -1;
    mouse.wheel = 0;
    mouse.scrollFraction = 0;
    mouse.release = mouse.next = mouse.deadline = mouse.wheelNext = 0;
}

bool PointerVisible() {
    if (mouse.tablet || mouse.cache) return true;
    return mouse.screen && !mouse.title;
}

Hover PendingHover(uint32_t menu) {
    if (mouse.popup || (mouse.multiplayer && R32(0x832D9F20))) return {};
    if (mouse.refresh && menu == mouse.screen && R8(menu + 340) && Screen() == menu) {
        for (unsigned i = 0; i < mouse.bindings.size(); ++i) {
            auto node = mouse.bindings[i].node;
            if (!Heap(node, 28) || ReadRow(menu, node).count != 2) continue;
            auto item = R32(node + 24);
            if (std::strncmp(reinterpret_cast<const char*>(kernel::HostPtr(item + 32)), bindings::rows[i].data(), 16))
                continue;
            if (auto entry = bindings::Label(item, Action(i), mouse.editing == i, mouse.invalid))
                return {item, -1, entry};
        }
        mouse.refresh = false;
    }
    if (!mouse.target || menu != mouse.screen || mouse.motion || mouse.back ||
        HostTicks() >= mouse.deadline || !R8(menu + 340) || Screen() != menu) return {};
    const auto current = R32(menu + 336);
    if (!Heap(current, 28) || !ReadRow(menu, current).node || !Heap(mouse.target, 28)) return {};
    const Row row = ReadRow(menu, mouse.target);
    if (!row.node) return {};
    const auto item = R32(row.node + 24);
    if (row.node != current) return {item};
    if (mouse.index >= 0 && mouse.index < row.count && mouse.index != row.index && IsSlider(item)) {
        mouse.target = 0;
        return {item, mouse.index};
    }
    return {};
}

bool TakeCachePrimary(uint32_t panel) {
    if (mouse.clickedRow < 0 || !panel || panel != mouse.cache) return false;
    const auto target = uint32_t(mouse.clickedRow);
    mouse.clickedRow = -1;
    if (mouse.back || panel != WeaponCache(Hud())) return false;
    auto box = R32(panel + 4);
    return Heap(box, 1108) && R32(box + 1104) == target;
}

bool TakeMissionClick(uint32_t box) {
    // TU1 resolves arcadeLevels by name before polling Select. Use that exact
    // scroll box for hit testing, and confirm only its acknowledged selection.
    if (!mouse.missions || !Heap(box, 1108) || R32(box) != 0x82119418) return false;
    const auto previous = mouse.missionBox;
    mouse.missionBox = box;
    if (mouse.clickedRow < 0) return false;
    const auto target = uint32_t(mouse.clickedRow);
    mouse.clickedRow = -1;
    return previous == box && !mouse.back && Screen() == mouse.screen && R8(box + 1064) &&
           target < R32(box + 916) && R32(box + 1104) == target;
}

void ListScroll(uint32_t box, double seconds, double distance, double& step) {
    if (!(seconds > 0 && seconds < 1)) return;
    if (mouse.missions) {
        if (box != mouse.missionBox) return;
    } else if (!mouse.cache || mouse.cache != WeaponCache(Hud()) || R32(mouse.cache + 4) != box) return;
    // TU1 takes 20% per frame and truncates. Carry subpixel travel across frames.
    if (distance * mouse.scrollFraction < 0) mouse.scrollFraction = 0;
    const auto travel = distance * (1 - std::exp(-17 * seconds)) + mouse.scrollFraction;
    step = std::trunc(travel);
    mouse.scrollFraction = travel - step;
}

int ListHover(uint32_t box) {
    const bool scroll = (mouse.cache || mouse.missions) && std::abs(mouse.wheel) >= WHEEL_DELTA;
    if (mouse.back || (!scroll && (!mouse.motion || !OverList()))) return -1;
    if (mouse.missions) {
        if (box != mouse.missionBox || Screen() != mouse.screen) return -1;
    } else {
        auto panel = mouse.cache;
        if (panel) {
            if (panel != WeaponCache(Hud())) return -1;
        } else {
            if (!mouse.tablet || mouse.tablet != Tablet(Hud())) return -1;
            const auto page = R32(mouse.tablet + 48);
            if (page == 1) return -1;
            panel = R32(mouse.tablet + 20 + 12 * page);
        }
        if (!Heap(panel, 8) || R32(panel + 4) != box) return -1;
    }
    if (!Heap(box, 1108) || R32(box) != 0x82119418 || !R8(box + 1064)) return -1;
    const bool click = mouse.click;
    mouse.motion = mouse.click = false;
    const auto count = R32(box + 916), rows = R32(box + 920), current = R32(box + 1104);
    if (current >= count || count > 64 || !Heap(rows, 4 * count)) return -1;
    if (scroll) {
        // Consume notches on the list update, independent of the pad's repeat timer.
        const auto now = HostTicks();
        if (now < mouse.wheelNext) return -1;
        const int dir = mouse.wheel > 0 ? -1 : 1;
        const int target = int(current) + dir;
        if (target < 0 || target >= int(count)) {
            mouse.wheel = 0;
            return -1;
        }
        mouse.wheel += dir * WHEEL_DELTA;
        mouse.wheelNext = now + 60;
        return target;
    }
    // Mission cards use a centered origin. The two HUD lists use top edges.
    for (unsigned i = 0; i < count; ++i) {
        auto row = R32(rows + 4 * i);
        if (!Heap(row, 1161) || !R8(row + 902) || !R8(row + 1160)) continue;
        const float offset = std::bit_cast<float>(R32(row + 164)) * 720;
        if (mouse.missions) {
            if (std::abs(mouse.y - (80 + offset)) >= 63) continue;
            if (click) mouse.clickedRow = int(i);
            return int(i);
        }
        float top = (mouse.cache ? 190 : 179) + offset;
        if (mouse.x < (mouse.cache ? 657 : 676)) {
            if (mouse.y >= top && mouse.y < top + 56) {
                if (mouse.cache && click) mouse.clickedRow = int(i);
                return int(i);
            }
        } else if (click && i == current) {
            return std::clamp(int(i) + (mouse.y < top + 28 ? -1 : 1), 0, int(count) - 1);
        }
    }
    return -1;
}

bool Message(void* handle, uint32_t msg, uintptr_t wp, intptr_t lp) {
    // Windows can resend the last client position on cursor and focus changes.
    static intptr_t lastPoint = -1;
    const bool press = msg == WM_LBUTTONDOWN || msg == WM_LBUTTONDBLCLK;
    if (msg == WM_MOUSEMOVE && lastPoint == lp) return false;
    if (msg == WM_MOUSEMOVE || press) lastPoint = lp;
    if (!mouse.screen && !mouse.tablet && !mouse.cache) return false;
    if (ChoosingKey() && !press) return Capture(msg, wp, lp);
    if (msg == WM_KEYDOWN && (wp == VK_RETURN || wp == VK_SPACE) && mouse.focused != none) {
        if (!(lp & (1u << 30))) BeginBinding(mouse.focused);
        return true;
    }
    const bool list = mouse.cache || mouse.missions || mouse.multiplayer || mouse.popup;
    if (msg == WM_RBUTTONDOWN) mouse.back = true;
    else if (msg == WM_MOUSEWHEEL) {
        if (list && mouse.click) return true;
        const int delta = GET_WHEEL_DELTA_WPARAM(wp);
        if (!delta) return true;
        if (list && mouse.wheel * delta < 0) {
            mouse.wheel = 0;
            mouse.wheelNext = 0;
        }
        mouse.wheel = std::clamp(mouse.wheel + delta, -1200, 1200);
        mouse.target = 0;
        mouse.motion = mouse.click = false;
    } else if (msg == WM_LBUTTONUP) {
        mouse.drag = 0;
        mouse.held = false;
        return true;
    } else if (msg == WM_MOUSEMOVE || press) {
        if (list && msg == WM_MOUSEMOVE &&
            (mouse.click || (mouse.multiplayer && mouse.target && mouse.index >= 0))) return true;
#ifdef _WIN32
        RECT r{};
        if (!GetClientRect(static_cast<HWND>(handle), &r) || IsRectEmpty(&r)) return false;
#else
        app::HostRect r{};
        if (!app::ClientRect(static_cast<app::HostWindow>(handle), &r) || r.right <= 0 || r.bottom <= 0) return false;
#endif
        const auto point = ToMenuPoint(r.right, r.bottom, short(LOWORD(lp)), short(HIWORD(lp)));
        if (press && !mouse.title && !point.Inside()) return true;
        if (ChoosingKey()) return Capture(msg, wp, lp);
        if (list && press) mouse.wheel = 0;
        mouse.x = point.x;
        mouse.y = point.y;
        if (mouse.keys_page && msg != WM_MOUSEMOVE) {
            for (unsigned i = 0; i < mouse.bindings.size(); ++i) {
                const auto& hit = mouse.bindings[i];
                if (hit.node && mouse.x >= hit.x - 5 && mouse.x < hit.x + 265 &&
                    mouse.y >= hit.y && mouse.y < hit.y + 66) {
                    BeginBinding(Action(i));
                    return true;
                }
            }
        }
        if (msg != WM_MOUSEMOVE) mouse.click = mouse.held = true;
        else if (!(wp & MK_LBUTTON)) {
            mouse.drag = 0;
            mouse.held = false;
        }
        mouse.motion = true;
    } else return false;
    prompts::SetKeyboardMouse(true);
    return true;
}

bool Poll(input::Pad& pad) {
    using namespace input;
    static uint16_t previous = 0;
    const auto pressed = pad.buttons & ~previous;
    previous = pad.buttons;
    auto menu = Screen(&pad);
    auto hud = menu ? 0 : Hud();
    auto cache = WeaponCache(hud);
    auto tablet = cache ? 0 : Tablet(hud);
    const auto screen = menu ? MenuName(menu + 8) : std::string_view{};
    const bool popup = (Multiplayer(screen) || screen == "mainMenu") && R32(0x832D9F20);
    if (menu != mouse.screen || tablet != mouse.tablet || cache != mouse.cache || popup != mouse.popup) {
        Reset();
        mouse.screen = menu;
        mouse.missions = screen == "arcadeMode";
        mouse.multiplayer = Multiplayer(screen);
        mouse.popup = popup;
        mouse.tablet = tablet;
        mouse.cache = cache;
    }
    // Only the bare title movie accepts Start anywhere. The autosave prompt can cover it.
    mouse.title = screen == "startMenu" && !R32(0x832D9F20);
    // Apply one navigation path to native menus and lists. The tactical map
    // keeps the original analog axes for panning.
    if (menu || cache || (tablet && R32(tablet + 48) != 1)) {
        const bool bothSticks = screen == "mainMenu" || screen == "pauseMenu";
        if (bothSticks && prompts::KeyboardMouse()) {
            // A held stick cannot scroll through the next mouse selection.
            mouse.stick = 0;
            pad.lx = pad.ly = pad.rx = pad.ry = 0;
        } else {
            NavigateMenu(pad, mouse.stick, bothSticks);
        }
    }
    if (tablet || cache || mouse.missions) {
        PollList(pad);
        return true;
    }
    if (!menu) return false;
    const bool options = screen == "pcKeysMenu" || screen == "pauseKeysMenu" ||
                         screen == "videoMenu" || screen == "pauseVideoMenu" ||
                         screen == "audioMenu" || screen == "pauseAudioMenu";
    if (options) {
        mouse.swallow &= pad.buttons;
        pad.buttons &= ~mouse.swallow;
        if (!ChoosingKey() && R8(menu + 340) && !R32(0x832D9F20)) {
            const int step = !!(pressed & kRightShoulder) - !!(pressed & kLeftShoulder);
            if (step) ChangeColumn(menu, step);
        }
        pad.buttons &= ~(kLeftShoulder | kRightShoulder);
    }
    auto name = reinterpret_cast<const char*>(kernel::HostPtr(menu + 8));
    if (!mouse.keys_page && (!std::strncmp(name, "pcKeysMenu", 16) || !std::strncmp(name, "pauseKeysMenu", 16))) {
        const auto sentinel = menu + 0x11C;
        auto node = R32(sentinel + 4);
        int valid = 0;
        for (int i = 0; i < 128 && node != sentinel && Heap(node, 28); ++i, node = R32(node + 4)) {
            auto row = ReadRow(menu, node);
            if (row.count != 2) continue;
            auto tag = reinterpret_cast<const char*>(kernel::HostPtr(R32(node + 24) + 32));
            auto action = bindings::Find(std::string_view(tag, strnlen(tag, 16)));
            if (action == none) continue;
            mouse.bindings[action] = {node, row.x, row.y};
            ++valid;
        }
        mouse.keys_page = valid == bindings::Count;
        mouse.refresh = true;
    }
    if (mouse.keys_page) {
        mouse.focused = none;
        const auto current = R32(menu + 336);
        for (unsigned i = 0; i < mouse.bindings.size(); ++i)
            if (current && mouse.bindings[i].node == current) mouse.focused = Action(i);
        if (!ChoosingKey() && mouse.focused != none && R8(menu + 340) && !R32(0x832D9F20)) {
            // Binding rows contain a label and a waiting state, not two choices.
            pad.buttons &= ~(kDpadLeft | kDpadRight);
            if (pressed & kA) {
                mouse.swallow |= kA;
                BeginBinding(mouse.focused, true);
            }
        }
        if (ChoosingKey()) {
            if (mouse.pending || (pad.buttons & kB)) {
                mouse.swallow |= pad.buttons & kB;
                if (mouse.pending && mouse.pending != VK_ESCAPE) bindings::Assign(mouse.editing, mouse.pending);
                mouse.pending = 0;
                mouse.editing = none;
                mouse.refresh = true;
            }
            pad = {.connected = pad.connected};
            return true;
        }
    }
    auto now = HostTicks();
    if (now < mouse.release) pad.buttons |= mouse.pulse;
    if (now < mouse.next) return true;
    if (popup) {
        // The network notice can sit over a menu with no active row. Only
        // route actions to its visible buttons and never through to the lobby.
        const auto left = MenuName(0x832D9280 + 152), right = MenuName(0x832D9280 + 216);
        const bool cancel = !left.empty() && left != "EMPTY_STRING";
        const bool accept = !right.empty() && right != "EMPTY_STRING";
        const bool hit = mouse.click && mouse.y >= 450 && mouse.y < 510;
        if (mouse.back) Press(pad, !cancel && right == "POP_OK" ? kA : kB, now);
        else if (cancel && hit && mouse.x >= 330 && mouse.x < 515) Press(pad, kB, now);
        else if (accept && hit && mouse.x >= 770 && mouse.x < 950) Press(pad, kA, now);
        mouse.back = mouse.motion = mouse.click = false;
        mouse.wheel = 0;
        return true;
    }
    if (mouse.back) {
        Reset();
        mouse.screen = menu;
        mouse.multiplayer = Multiplayer(screen);
        Press(pad, kB, now);
        return true;
    }
    bool start = !std::strncmp(name, "startMenu", 16);
    if (start) mouse.wheel = 0;  // Underlying debug level list is hidden.
    if (std::abs(mouse.wheel) >= WHEEL_DELTA) {
        bool up = mouse.wheel > 0;
        mouse.wheel += up ? -WHEEL_DELTA : WHEEL_DELTA;
        if (screen == "resultsCoop") Press(pad, up ? kDpadLeft : kDpadRight, now);
        else Press(pad, up ? kDpadUp : kDpadDown, now);
        return true;
    }
    if (!mouse.motion && !mouse.target) return true;
    bool click = mouse.click;
    mouse.click = false;
    if (click && mouse.multiplayer) {
        if (const auto button = MultiplayerButton(screen, mouse.x, mouse.y)) {
            mouse.motion = false;
            mouse.target = 0;
            Press(pad, button, now);
            return true;
        }
    }
    // The autosave notice can overlay either setup or the title screen.
    bool ok = mouse.x >= 820 && mouse.x <= 970 && mouse.y >= 440 && mouse.y <= 520;
    bool text = mouse.x >= 315 && mouse.x <= 965 && mouse.y >= 178 && mouse.y <= 365;
    if (start || (click && !std::strncmp(name, "firstTimeMenu", 16) && (ok || text))) {
        if (click) Press(pad, (ok || text) ? kA : kStart, now);
    } else if (click && !mouse.multiplayer && mouse.y >= 615 && mouse.y < 710 && mouse.x >= 850 && mouse.x < 1230) {
        Press(pad, mouse.x >= 1020 ? kB : kA, now);
    } else {
        auto current = R32(menu + 0x150), sentinel = menu + 0x11C;
        bool motion = mouse.motion;
        mouse.motion = false;
        Row selected, target;
        auto node = R32(sentinel + 4);
        for (int i = 0; i < 128 && node != sentinel && Heap(node, 28); ++i, node = R32(node + 4)) {
            Row row = ReadRow(menu, node);
            if (!row.node) continue;
            if (node == current) selected = row;
            const auto tag = mouse.multiplayer ? MenuName(R32(node + 24) + 32) : std::string_view{};
            bool hit = HitRow(screen, tag, row, mouse.x, mouse.y);
            if (motion ? (mouse.drag ? node == mouse.drag : hit) : node == mouse.target) target = row;
        }
        if (motion) {
            mouse.target = target.node;
            mouse.deadline = now + 2500;
            mouse.index = -1;
            if (click && !mouse.multiplayer && !target.node && !selected.node) Press(pad, kA, now);
            else if (click || mouse.drag) {
                if (!target.count) mouse.index = 0;
                else if (mouse.multiplayer) mouse.index = mouse.x < target.x + 120 ? 0 : 1;
                else {
                    float dx = mouse.x - target.x;
                    if (dx < 27 && !mouse.drag) mouse.index = std::max(0, target.index - 1);
                    else if (dx > 202 && !mouse.drag) mouse.index = std::min(target.count - 1, target.index + 1);
                    else if (target.count == 2) mouse.index = 1 - target.index;
                    else {
                        mouse.index = int(std::clamp((dx - 27) / 175, 0.f, 1.f) * (target.count - 1) + .5f);
                        if (mouse.held) mouse.drag = target.node;
                    }
                }
            }
        }
        if (!target.node || !selected.node || now >= mouse.deadline) mouse.target = 0;
        // PendingHover moves focus directly. Only activate once the game
        // acknowledges the new row, including a click with no prior motion.
        else if (target.node != selected.node) return true;
        else if (mouse.multiplayer && target.count && mouse.index >= 0) {
            // These are wrapping selectors, not percentage sliders.
            Press(pad, mouse.index ? kDpadRight : kDpadLeft, now);
            mouse.target = 0;
        }
        else if (mouse.index >= 0 && target.count && mouse.index != target.index) {
            if (!IsSlider(R32(target.node + 24)))
                Press(pad, mouse.index < target.index ? kDpadLeft : kDpadRight, now);
        } else {
            if (!target.count && mouse.index == 0) {
                const bool player = screen.starts_with("results") || screen.starts_with("deathScreen");
                Press(pad, player ? kY : kA, now);
            }
            mouse.target = 0;
        }
        return true;
    }
    mouse.motion = false;
    mouse.target = 0;
    return true;
}
}  // namespace bodycount::menu
