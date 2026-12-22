#include "common/prompts.h"
#include "common/bindings.h"
#include "gpu/texturedumper.h"

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstring>
#include <string_view>

namespace bodycount::prompts {
namespace {
using namespace gpu::texturedumper;
std::atomic<bool> keyboard_mouse{true};
std::atomic<bool> gameplay{false};
constexpr uint32_t kMenu = 1, kPad = 2, kPlaying = 3;
constexpr uint64_t kAtlas = 0xF32E337A85EE4ACCull;

// The texture thread samples the bindings once. Keep Generate on that frame's
// layout even if the input thread publishes another change during a draw.
thread_local bindings::Keys layout = bindings::defaults;
thread_local uint32_t generation = kPlaying;
uint32_t Variant() {
    if (!keyboard_mouse) return kPad;
    if (!gameplay) return kMenu;
    const auto snapshot = bindings::Snapshot();
    if (layout != snapshot) {
        layout = snapshot;
        if (++generation < kPlaying) generation = kPlaying;
    }
    return generation;
}

// TU1 82D67D98 decodes localized prompt characters. 82D23680 reads the
// corresponding UV quads from 83286540..832869D0 in gui_global.
// Images use the binding's virtual key, plus two composite stick diagrams.
enum class Icon : uint32_t {
    Left = 1, Right = 2, Middle = 4, Side1 = 5, Side2 = 6, Backspace = 8, Tab = 9, Enter = 13,
    Shift = 16, Ctrl = 17, Alt = 18, CapsLock = 20, Escape = 27, Space = 32,
    PageUp = 33, PageDown, End, Home, ArrowLeft, ArrowUp, ArrowRight, ArrowDown,
    Insert = 45, Delete = 46, One = '1', A = 'A', B = 'B', C = 'C', E = 'E', G = 'G',
    Q = 'Q', R = 'R', T = 'T', V = 'V', W = 'W', X = 'X', Z = 'Z',
    WheelUp = 256, WheelDown, Move, Look
};
struct Key {
    int x, y, w, h;
    Icon icon;
    bindings::Action action = bindings::Count;
};
// The localized X glyph and pickup quad are interactions. hud_prompts.xml
// gives only the reload quad a spare transparent region of the same atlas.
constexpr Key reload{112, 112, 48, 48, Icon::R, bindings::Reload};
constexpr Key interact{416, 208, 48, 48, Icon::R, bindings::Activate};
constexpr Key keys[] = {
    {320, 208, 48, 48, Icon::Space, bindings::Jump}, {368, 208, 48, 48, Icon::Escape, bindings::Melee},
    interact,                                      {464, 208, 48, 48, Icon::Q, bindings::Switch},
    {352, 160, 80, 48, Icon::Z, bindings::Mine},     {432, 160, 80, 48, Icon::E, bindings::Grenade},
    {384, 112, 64, 48, Icon::Tab},                  {448, 112, 64, 48, Icon::Enter},
    {384, 64, 64, 48, Icon::Right, bindings::Aim},   {448, 64, 64, 48, Icon::Left, bindings::Fire},
    {320, 0, 64, 64, Icon::Shift, bindings::Sprint}, {384, 0, 64, 64, Icon::Move},
    {448, 0, 64, 64, Icon::Look},                   {320, 64, 64, 64, Icon::V, bindings::Crouch},
    reload,
};

bool Box(float x, float y, float w, float h, float radius) {
    float a = std::max(std::abs(x) - w + radius, 0.f);
    float b = std::max(std::abs(y) - h + radius, 0.f);
    return a * a + b * b < radius * radius;
}

bool Ring(float x, float y, float inner, float outer) {
    float d = x * x + y * y;
    return inner * inner < d && d < outer * outer;
}

// Five-bit rows for the remaining legends. Use the same key face and ink
// for function keys, keypad digits and punctuation as for the original art.
bool Label(std::string_view text, float x, float y) {
    constexpr std::string_view chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ;=,-./\x60[\\]'<>*+";
    static constexpr uint8_t font[][7] = {
        {14,17,19,21,25,17,14}, {4,12,4,4,4,4,14}, {14,17,1,2,4,8,31}, {30,1,1,14,1,1,30},
        {2,6,10,18,31,2,2}, {31,16,16,30,1,1,30}, {14,16,16,30,17,17,14}, {31,1,2,4,8,8,8},
        {14,17,17,14,17,17,14}, {14,17,17,15,1,1,14},
        {14,17,17,31,17,17,17}, {30,17,17,30,17,17,30}, {15,16,16,16,16,16,15},
        {30,17,17,17,17,17,30}, {31,16,16,30,16,16,31}, {31,16,16,30,16,16,16},
        {15,16,16,23,17,17,15}, {17,17,17,31,17,17,17}, {31,4,4,4,4,4,31},
        {7,2,2,2,2,18,12}, {17,18,20,24,20,18,17}, {16,16,16,16,16,16,31},
        {17,27,21,21,17,17,17}, {17,25,25,21,19,19,17}, {14,17,17,17,17,17,14},
        {30,17,17,30,16,16,16}, {14,17,17,17,21,18,13}, {30,17,17,30,20,18,17},
        {15,16,16,14,1,1,30}, {31,4,4,4,4,4,4}, {17,17,17,17,17,17,14},
        {17,17,17,17,10,10,4}, {17,17,17,21,21,21,10}, {17,17,10,4,10,17,17},
        {17,17,10,4,4,4,4}, {31,1,2,4,8,16,31},
        {0,6,6,0,6,6,4}, {0,0,31,0,31,0,0}, {0,0,0,0,6,6,4}, {0,0,0,31,0,0,0},
        {0,0,0,0,0,6,6}, {1,1,2,4,8,16,16}, {8,4,2,0,0,0,0}, {14,8,8,8,8,8,14},
        {16,16,8,4,2,1,1}, {14,2,2,2,2,2,14}, {6,6,4,0,0,0,0},
        {0,2,4,8,4,2,0}, {0,8,4,2,4,8,0}, {0,21,14,31,14,21,0}, {0,4,4,31,4,4,0}
    };
    static_assert(std::size(font) == chars.size());
    const float width = float(text.size() * 6 - 1);
    const float col = x / std::min(4.f, 32.f / width) + width / 2;
    if (col < 0 || col >= width || std::abs(y) >= 10.5f) return false;
    const auto glyph = chars.find(text[int(col) / 6]);
    return glyph != chars.npos && (font[glyph][int((y + 10.5f) / 3)] & (16 >> (int(col) % 6)));
}

bool Arrow(float x, float y) {
    return (std::abs(x) < 2.7f && y > -8 && y < 12) ||
           (std::abs(x) < 11 && std::abs(y + 9 - std::abs(x)) < 3);
}

// The guest scales most keycaps down to about 24 pixels. Keep the symbols
// heavy, with generous space around the strokes.
bool Legend(Icon icon, float x, float y) {
    float u = std::abs(x), v = std::abs(y);
    switch (icon) {
        case Icon::Space:
            return u < 14 && y > -5 && y < 5 && (y > 0 || u > 9);
        case Icon::Escape:
            return (Ring(x - 2, y - 2, 7.3f, 11.4f) && (x + y > -6 || std::abs(x - y) > 10)) ||
                   (u <= 12 && v <= 12 && ((x < 0 && y < 0 && (x < -8 || y < -8)) ||
                                            (std::abs(x - y) < 3 && x + y < 5)));
        case Icon::Enter:
            return (x > 10 && x < 15 && y > -11 && y < 5) ||
                   (x > -10 && x < 15 && std::abs(y - 3) < 2.5f) ||
                   (x < -5 && std::abs(std::abs(y - 3) - x - 15) < 3 && x > -15);
        case Icon::Tab:
            return (x > 11 && x < 15 && v < 11) || (x > -15 && x < 5 && v < 2.5f) ||
                   (x > -2 && x < 9 && std::abs(x + v - 9) < 3);
        case Icon::Shift:
            return (u < 6 && y > 0 && y < 12) || (y < 2 && u < y + 14);
        case Icon::Ctrl: return Label("CTRL", x, y);
        case Icon::Alt: return Label("ALT", x, y);
        case Icon::Insert: return Label("INS", x, y);
        case Icon::Delete: return Label("DEL", x, y);
        case Icon::ArrowUp: return Arrow(x, y);
        case Icon::ArrowDown: return Arrow(x, -y);
        case Icon::ArrowLeft: return Arrow(y, x);
        case Icon::ArrowRight: return Arrow(y, -x);
        case Icon::PageUp: case Icon::PageDown: {
            float h = icon == Icon::PageUp ? y : -y;
            return (u < 11 && h > -13 && h < -9) || Arrow(x, (h - 3) * 1.3f);
        }
        case Icon::Home: case Icon::End: {
            float h = icon == Icon::Home ? x : -x;
            return (v < 11 && h > -14 && h < -10) || Arrow(y, (h - 3) * 1.3f);
        }
        case Icon::Backspace:
            return v < 10 && x > v - 15 && x < 14 &&
                   (x < v - 10 || x > 10 || v > 6 || (v < 5 && std::abs(std::abs(x - 3) - v) < 2));
        case Icon::CapsLock:
            return (u < 6 && y >= 0 && y < 5) || (y < 0 && u < y + 13) ||
                   (u < 7 && y > 8 && y < 12);
        case Icon::A:
            return v < 11 && (std::abs(u - 6 - y * .34f) < 2.8f || (u < 8 && y > 1 && y < 5));
        case Icon::B:
            return (x > -9 && x < -4 && v < 11) ||
                   (Box(x, v - 5, 9, 6, 5) && !Box(x - 1, v - 5, 3, 2, 2));
        case Icon::C:
            return Ring(x, y, 6.5f, 11.5f) && (x < 0 || v > 4);
        case Icon::G:
            return (Ring(x, y, 6.5f, 11.5f) && (x < 0 || y < -4 || y > 0)) ||
                   (x > 0 && x < 11 && y > -1 && y < 3);
        case Icon::T:
            return v < 11 && (u < 2.8f || (u < 10 && y < -6));
        case Icon::W:
            return v < 11 && (std::abs(u - 8 + y * .24f) < 2.4f ||
                             (y > -5 && std::abs(u - (y + 5) * .36f) < 2.4f));
        case Icon::X:
            return v < 11 && std::abs(u - v * .75f) < 3;
        case Icon::One:
            return v < 11 && (u < 2.6f || (u < 8 && y > 6.5f) ||
                             (x > -8 && x < 0 && std::abs(x + y + 9) < 2.7f));
        case Icon::Q:
            return Ring(x + 1, y + 1, 6.5f, 11.5f) ||
                   (std::abs(x - y) < 3.5f && x + y > 4 && x + y < 23);
        case Icon::R:
            return (x > -9 && x < -4 && v < 11) ||
                   (Box(x, y + 4, 9, 7, 6) && !Box(x, y + 4, 4, 2.5f, 2)) ||
                   (y > 0 && y < 11 && std::abs(x - y * 0.63f) < 3);
        case Icon::E:
            return u < 9 && v < 11 && (v > 6.5f || x < -4 || (v < 2.25f && x < 6));
        case Icon::Z:
            return u < 9 && v < 11 && (v > 6.5f || std::abs(x + y * 0.84f) < 3);
        case Icon::V:
            return v < 11 && std::abs(u - 5.6f + y * 0.34f) < 3;
        default: break;
    }
    const auto vk = uint32_t(icon);
    if ((vk >= 'A' && vk <= 'Z') || (vk >= '0' && vk <= '9')) {
        const char letter = char(vk);
        return Label({&letter, 1}, x, y);
    }
    if (vk >= 96 && vk <= 111) {
        // A small grid separates the keypad from the number row.
        constexpr std::string_view pad = "0123456789*+,-./";
        if (x < -5) return x > -16 && v < 9 && (x < -12 || x > -9) && (v < 2 || v > 5);
        return Label(pad.substr(vk - 96, 1), (x - 6) * 1.1f, y);
    }
    if (vk >= 112 && vk <= 123) {
        constexpr std::string_view fn[] = {"F1","F2","F3","F4","F5","F6","F7","F8","F9","F10","F11","F12"};
        return Label(fn[vk - 112], x, y);
    }
    if (vk >= 186 && vk <= 192) return Label(std::string_view(";=,-./\x60").substr(vk - 186, 1), x, y);
    if (vk >= 219 && vk <= 222) return Label(std::string_view("[\\]'").substr(vk - 219, 1), x, y);
    return vk == 226 && Label("<>", x, y);
}

// The fetch swaps red and blue. AARRGGBB words below are stored little-endian.
constexpr uint32_t kInk = 0xFF081621;
constexpr uint32_t kCyan = 0xFF1ACBFF;
uint32_t Keycap(float x, float y, float w, float h, bool orange, bool ink) {
    if (!Box(x, y, w, h, 6)) return 0;
    if (!Box(x, y - 1, w - 2, h - 2, 4)) return kInk;
    if (!Box(x, y + 2, w - 3, h - 5, 4)) {
        if (y > h - 4) return orange ? 0xFFC94E08 : 0xFF007FAE;
        return orange ? 0xFFFF912E : kCyan;
    }
    if (ink) return kInk;
    if (y < 2 - h) return 0xFFFFFFFF;
    if (y > h - 10) return orange ? 0xFFEDC698 : 0xFFB2D3E4;
    return y < -2 ? 0xFFFCFEFF : 0xFFE4F1F8;
}

uint32_t Button(Icon icon, float x, float y, float width) {
    float u = std::abs(x), v = std::abs(y);
    if (icon == Icon::Look || icon == Icon::Left || icon == Icon::Right || icon == Icon::Middle ||
        icon == Icon::Side1 || icon == Icon::Side2 || icon == Icon::WheelUp || icon == Icon::WheelDown) {
        if (icon == Icon::Look && u > 19 && u + v < 30) return kCyan;
        if (icon == Icon::Side1 || icon == Icon::Side2) {
            if (Box(x + 16, y - 2, 6, 14, 4)) {
                const bool active = (y > 2) == (icon == Icon::Side1);
                if (Box(x + 16, y > 2 ? y - 8.5f : y + 4.5f, 4, 5.5f, 2))
                    return active ? 0xFFFF982F : 0xFFD3E1EC;
                return kInk;
            }
        }
        if (!Box(x, y, 17, 23, 15)) return 0;
        if (!Box(x, y, 15, 21, 13)) return kInk;
        if (!Box(x, y, 12, 18, 10)) return 0xFFF0F8FF;
        if (y > -3 && y < 0) return 0xFFF0F8FF;
        const bool wheel = icon == Icon::WheelUp || icon == Icon::WheelDown;
        if (wheel && Arrow(x * 1.5f, (y - 9) * (icon == Icon::WheelUp ? 1.5f : -1.5f))) return kCyan;
        if (Box(x, y + 11, 3.5f, 6, 2)) return icon == Icon::Middle || wheel ? 0xFFFF982F : 0xFFD3E1EC;
        if (y < -3 && u > 4 && ((icon == Icon::Left && x < 0) || (icon == Icon::Right && x > 0)))
            return kCyan;
        return 0xFF14273B;
    }
    const bool wide = icon == Icon::Tab || icon == Icon::Enter || icon == Icon::Shift ||
                      icon == Icon::CapsLock || icon == Icon::Ctrl;
    if (icon == Icon::Space) return Keycap(x, y, 23, 14, false, Legend(icon, x, y + 2));
    return Keycap(x, y, wide ? std::min(28.f, width - 1) : 21.f, 22, icon == Icon::Escape, Legend(icon, x, y + 2));
}

uint32_t Move(const bindings::Keys& map, float x, float y) {
    using namespace bindings;
    const Action action = y < 0 ? Forward : x < -10 ? Left : x > 10 ? Right : Backward;
    float k = action == Left ? x + 21 : action == Right ? x - 21 : x;
    if (map[action] != defaults[action]) {
        if (std::abs(k) > 10 || std::abs(y) > 22) return 0;
        return Button(Icon(map[action]), k * 2.15f, (y < 0 ? y + 11 : y - 11) * 2.1f, 22);
    }
    // Retain the hand-drawn WASD legends at the cluster's smaller scale.
    float a = std::abs(k), b = y - 9, v = std::abs(y);
    if (y < 0) return Keycap(x, y + 11, 10, 11, false,
        v > 8 && v < 18 && (std::abs(a - 4 - (v - 13) / 5) < 1.4f || (v < 14 && a < 2)));
    bool ink;
    if (x < -10) ink = std::abs(b) < 5 && (std::abs(a - 3 - b * .32f) < 1.4f || std::abs(b - 1) < 1);
    else if (x > 10) ink = Box(k, b, 4.6f, 5.5f, 3) && !Box(k, b, 1.8f, 3, 1);
    else ink = a < 4 && std::abs(b) < 5 &&
               (std::abs(b) > 3 || std::abs(b) < 1 || (b < 0 ? k < -1.5f : k > 1.5f));
    return Keycap(k, y - 11, 10, 11, false, ink);
}

void Paint(Level& atlas, Key key, const bindings::Keys& map) {
    // The OSB cells are smaller than the 48-unit keycap artwork.
    const float scale = std::max(1.f, 48.f / key.w);
    for (int j = 0; j < key.h; j++) {
        for (int i = 0; i < key.w; i++) {
            // Four samples per texel, preserving straight alpha for the GUI shader.
            unsigned r = 0, g = 0, b = 0, n = 0;
            for (int s = 0; s < 4; ++s) {
                float x = i - key.w / 2 + ((s & 1) ? .25f : .75f);
                float y = j - key.h / 2 + ((s & 2) ? .25f : .75f);
                uint32_t c = key.icon == Icon::Move ? Move(map, x, y)
                    : Button(key.icon, x * scale, y * scale, key.w * scale / 2.f);
                if (!c) continue;
                r += (c >> 16) & 255;
                g += (c >> 8) & 255;
                b += c & 255;
                n++;
            }
            uint32_t pixel = n ? ((n * 255 / 4) << 24) | (r / n << 16) | (g / n << 8) | (b / n) : 0;
            std::memcpy(&atlas.px[(key.y + j) * atlas.pitch + (key.x + i) * 4], &pixel, 4);
        }
    }
}

bool CoversAtlas(const xenos::TextureFetch& t, DXGI_FORMAT format) {
    return t.width == 512 && t.height == 256 && format == DXGI_FORMAT_R8G8B8A8_UNORM;
}

bool Generate(uint32_t variant, uint64_t key, const Level& top, Image& out) {
    if (key != kAtlas || top.pitch != 512 * 4 || top.px.size() != top.pitch * 256) return false;
    if (variant != kMenu && variant != kPad && variant != generation) return false;
    out = {DXGI_FORMAT_R8G8B8A8_UNORM, 512, 256, {top}};
    if (variant == kPad) {
        // Both controller actions still use the original X image.
        for (int j = 0; j < reload.h; ++j)
            std::memcpy(&out.levels.front().px[(reload.y + j) * top.pitch + reload.x * 4],
                        &top.px[(interact.y + j) * top.pitch + interact.x * 4], reload.w * 4);
        return true;
    }
    const auto& map = variant == kMenu ? bindings::defaults : layout;
    for (Key k : keys) {
        if (variant != kMenu && k.action != bindings::Count) k.icon = Icon(map[k.action]);
        Paint(out.levels.front(), k, map);
    }
    if (variant != kMenu) {
        // hud_osb.xml uses a transparent 64x64 area, left blank for controllers.
        const Key upgrades[] = {
            {98, 26, 32, 32, Icon(map[bindings::Adrenaline])}, {130, 26, 32, 32, Icon(map[bindings::Explosive])},
            {98, 58, 32, 32, Icon(map[bindings::Airstrike])},  {130, 58, 32, 32, Icon(map[bindings::Pulse])},
        };
        for (Key k : upgrades) Paint(out.levels.front(), k, map);
    }
    return true;
}
}  // namespace

void Install() {
    gpu::texturedumper::SetRuntimePack({Variant, CoversAtlas, Generate});
}

bool KeyboardMouse() { return keyboard_mouse.load(); }
void SetKeyboardMouse(bool active) { keyboard_mouse.store(active); }
void SetGameplay(bool active) { gameplay.store(active); }
}  // namespace bodycount::prompts
