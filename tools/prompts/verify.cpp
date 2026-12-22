// Isolated test against the user's SDK texture dump, with no game or GPU startup.
#include "common/prompts.h"
#include "common/pad_activity.h"
#include "common/bindings.h"
#include "gpu/texturedumper.h"
#include <cassert>
#include <cstring>
#include <fstream>
#include <set>

using namespace gpu::texturedumper;
RuntimePack source;
void gpu::texturedumper::SetRuntimePack(RuntimePack pack) { source = pack; }

void CheckController() {
    using namespace input;
    bodycount::PadActivity activity;
    Pad pad{.connected = true};
    // A keyboard-owned guest port remains connected even without hardware.
    assert(!activity.Sample(pad, false));
    assert(activity.Sample(pad, true) && !activity.Sample(pad, true));
    assert(!activity.Sample(pad, false));
    assert(activity.Sample(pad, true) && !activity.Sample(pad, true));
    for (auto key : {kA, kB, kX, kY, kLeftShoulder, kRightShoulder, kLeftThumb, kRightThumb,
                     kStart, kBack, kDpadUp, kDpadDown, kDpadLeft, kDpadRight}) {
        pad.buttons = key;
        assert(activity.Sample(pad, true) && !activity.Sample(pad, true));
        pad.buttons = 0;
        assert(!activity.Sample(pad, true));
    }
    for (auto* axis : {&pad.lx, &pad.ly, &pad.rx, &pad.ry}) {
        *axis = -26000;
        assert(activity.Sample(pad, true) && !activity.Sample(pad, true));
        *axis = 0;
        assert(!activity.Sample(pad, true));
    }
    pad.left_trigger = 128;
    assert(activity.Sample(pad, true) && !activity.Sample(pad, true));
    pad.left_trigger = 0;
    assert(!activity.Sample(pad, true));
    pad.lx = 8000;
    assert(!activity.Sample(pad, true));
    pad.lx = 11000;
    assert(activity.Sample(pad, true));
    for (int x : {8950, 9100, 10200, 10500}) {
        pad.lx = int16_t(x);
        assert(!activity.Sample(pad, true));
    }
    pad.lx = 25000;
    assert(activity.Sample(pad, true));
    pad.buttons = kStart;
    assert(activity.Sample(pad, true) && !activity.Sample(pad, true));
    pad.buttons = 0;
    assert(!activity.Sample(pad, true));
    pad.lx = -32768;
    assert(activity.Sample(pad, true));
    pad.lx = 0;
    pad.right_trigger = 30;
    assert(!activity.Sample(pad, true));
    pad.right_trigger = 31;
    assert(activity.Sample(pad, true));
    pad.right_trigger = 29;
    assert(!activity.Sample(pad, true));
    pad.right_trigger = 32;
    assert(!activity.Sample(pad, true));
    pad.right_trigger = 200;
    assert(activity.Sample(pad, true));
    using bodycount::MenuDirection;
    assert(MenuDirection(0, 14000, 0) == 0);
    assert(MenuDirection(0, 21000, 0) == kDpadUp);
    assert(MenuDirection(20000, 19000, kDpadUp) == kDpadUp);
    assert(MenuDirection(28000, 18000, kDpadUp) == kDpadRight);
    assert(MenuDirection(-32768, 0, kDpadRight) == kDpadLeft);
    assert(MenuDirection(0, -28000, kDpadLeft) == kDpadDown);
    assert(MenuDirection(0, 5000, kDpadDown) == 0);
    uint16_t stick = 0;
    pad = {.connected = true, .buttons = kA, .ly = -24000, .rx = 21000};
    bodycount::NavigateMenu(pad, stick);
    assert(pad.buttons == (kA | kDpadDown) && !pad.ly && pad.rx == 21000);
    pad = {.connected = true, .buttons = kDpadUp, .lx = 26000};
    bodycount::NavigateMenu(pad, stick);
    assert(pad.buttons == kDpadUp && !pad.lx);
    // In main and pause menus, the very first tilt switches prompts and moves
    // the selected row on the same report. Neither stick needs a button.
    for (bool right : {false, true}) {
        pad = {.connected = true};
        activity = {};
        assert(activity.Sample(pad, true));
        stick = 0;
        auto tilt = [&](int16_t x, int16_t y, bool takeover, uint16_t expected) {
            Pad report{.connected = true};
            (right ? report.rx : report.lx) = x;
            (right ? report.ry : report.ly) = y;
            assert(activity.Sample(report, true) == takeover);
            bodycount::NavigateMenu(report, stick, true);
            assert(report.buttons == expected && !report.lx && !report.ly && !report.rx && !report.ry);
        };
        tilt(0, 8191, false, 0);
        tilt(0, 8192, true, kDpadUp);
        tilt(0, 8200, false, kDpadUp);
        tilt(0, 6000, false, 0);
        tilt(6000, -6100, true, kDpadDown);
        tilt(0, 0, false, 0);
        tilt(-32768, 0, true, kDpadLeft);
        tilt(32767, 0, true, kDpadRight);
        tilt(0, 0, false, 0);
    }
    pad = {.buttons = kDpadDown, .ly = 22000, .rx = 29000};
    bodycount::NavigateMenu(pad, stick, true);
    assert(pad.buttons == kDpadDown && !pad.ly && !pad.rx);
}

int main(int argc, char** argv) {
    CheckController();
    assert(argc == 3 || argc == 4);
    std::ifstream in(argv[1], std::ios::binary);
    char header[128];
    Level top{std::vector<uint8_t>(512 * 256 * 4), 512 * 4};
    in.read(header, sizeof(header));
    in.read(reinterpret_cast<char*>(top.px.data()), top.px.size());
    assert(in && std::memcmp(header, "DDS ", 4) == 0);
    bodycount::prompts::Install();
    assert(source.variant() == 1);
    bodycount::prompts::SetKeyboardMouse(false);
    assert(!bodycount::prompts::KeyboardMouse());
    const auto padVariant = source.variant();
    assert(padVariant && padVariant != 1);
    bodycount::prompts::SetKeyboardMouse(true);
    assert(bodycount::prompts::KeyboardMouse());
    assert(source.variant() == 1);
    xenos::TextureFetch t;
    t.width = 512;
    t.height = 256;
    assert(source.covers(t, DXGI_FORMAT_R8G8B8A8_UNORM));
    assert(!source.covers(t, DXGI_FORMAT_BC3_UNORM));
    t.width *= 2;
    assert(!source.covers(t, DXGI_FORMAT_R8G8B8A8_UNORM));
    Image result;
    constexpr uint64_t key = 0xF32E337A85EE4ACCull;
    assert(!source.generate(1, key ^ 1, top, result));
    assert(!source.generate(1, key, {}, result));
    assert(source.generate(1, key, top, result));
    bodycount::prompts::SetGameplay(true);
    Image playing;
    assert(source.variant() != padVariant && source.generate(source.variant(), key, top, playing));
    assert(playing.levels[0].px != result.levels[0].px);
    assert(result.width == 512 && result.height == 256 && result.levels.size() == 1);
    const Level& level = result.levels[0];
    assert(level.pitch == top.pitch && level.px.size() == top.px.size());
    for (int y = 0; y < 256; y++) {
        const int row = y * top.pitch;
        const bool reload = y >= 112 && y < 160;
        assert(!std::memcmp(&level.px[row], &top.px[row], (reload ? 112 : 320) * 4));
        if (reload) assert(!std::memcmp(&level.px[row + 160 * 4], &top.px[row + 160 * 4], 160 * 4));
    }
    assert(std::memcmp(&level.px[232 * top.pitch + 320 * 4], &top.px[232 * top.pitch + 320 * 4], 192 * 4));

    using namespace bodycount::bindings;
    struct Cell { int x, y, w, h; Action action; };
    constexpr Cell cells[] = {
        {320, 208, 48, 48, Jump}, {368, 208, 48, 48, Melee}, {416, 208, 48, 48, Activate},
        {464, 208, 48, 48, Switch}, {352, 160, 80, 48, Mine}, {432, 160, 80, 48, Grenade},
        {384, 112, 64, 48, Count}, {448, 112, 64, 48, Count}, {320, 0, 64, 64, Sprint},
        {384, 0, 64, 64, Forward}, {448, 0, 64, 64, Count}, {320, 64, 64, 64, Crouch},
        {384, 64, 64, 48, Aim}, {448, 64, 64, 48, Fire}, {112, 112, 48, 48, Reload},
        {98, 26, 32, 32, Adrenaline}, {130, 26, 32, 32, Explosive},
        {98, 58, 32, 32, Airstrike}, {130, 58, 32, 32, Pulse}
    };
    auto generate = [&](const Keys& keys) {
        Publish(keys);
        auto variant = source.variant();
        assert(source.variant() == variant);
        Publish(defaults);  // Generation must use the frame's snapshot.
        Image image;
        assert(source.generate(variant, key, top, image));
        return image;
    };
    auto cell = [&](const Image& image, Cell c) {
        std::vector<uint8_t> bytes;
        for (int y = c.y; y < c.y + c.h; ++y) {
            auto start = image.levels[0].px.begin() + y * top.pitch + c.x * 4;
            bytes.insert(bytes.end(), start, start + c.w * 4);
        }
        return bytes;
    };
    auto exchanged = defaults;
    std::swap(exchanged[Reload], exchanged[Activate]);
    auto changed = generate(exchanged);
    assert(cell(playing, cells[2]) != cell(playing, cells[14]));
    assert(cell(playing, cells[2]) == cell(changed, cells[14]));
    assert(cell(playing, cells[14]) == cell(changed, cells[2]));
    std::set<std::vector<uint8_t>> upgrades;
    for (Cell c : cells) {
        if (c.action < Adrenaline || c.action == Count) continue;
        auto blank = cell(result, c);
        for (size_t i = 3; i < blank.size(); i += 4) assert(blank[i] == 0);
        assert(upgrades.insert(cell(playing, c)).second);
    }
    assert(upgrades.size() == 4);
    constexpr Keys alternate{'Z', 'Q', 'S', 'D', 20, 'C', 'B', 'T', 'F', '1', 'G', 'X', 2, 1, 17, 38, 39, 40, 37};
    for (int a = 0; a < Count; ++a) {
        auto keys = defaults;
        keys[a] = 'P';
        auto image = generate(keys);
        for (Cell c : cells)
            assert((cell(image, c) != cell(playing, c)) == (c.action == (a <= Right ? Forward : a)));
    }
    auto swapped = generate(alternate);
    assert(cell(swapped, cells[12]) == cell(playing, cells[13]));
    assert(cell(swapped, cells[13]) == cell(playing, cells[12]));
    std::set<std::vector<uint8_t>> seen;
    for (auto [first, last] : {std::pair{1,2}, {4,6}, {8,9}, {13,13}, {16,18}, {20,20}, {32,40},
                              {45,46}, {48,57}, {65,90}, {96,123}, {186,192}, {219,222}, {226,226}, {256,257}}) {
        for (int vk = first; vk <= last; ++vk) {
            auto keys = defaults;
            keys[Jump] = vk;
            assert(seen.insert(cell(generate(keys), cells[0])).second);
        }
    }
    assert(generate(defaults).levels[0].px == playing.levels[0].px);
    Publish(alternate);
    bodycount::prompts::SetKeyboardMouse(false);
    assert(source.variant() == padVariant);
    Image controller;
    assert(source.generate(padVariant, key, top, controller));
    assert(cell(controller, cells[2]) == cell(controller, cells[14]));
    for (int y = 112; y < 160; ++y)
        std::memset(&controller.levels[0].px[y * top.pitch + 112 * 4], 0, 48 * 4);
    assert(controller.levels[0].px == top.px);
    Image unused;
    assert(!source.generate(0, key, top, unused));
    bodycount::prompts::SetKeyboardMouse(true);
    bodycount::prompts::SetGameplay(false);
    assert(source.variant() == 1 && generate(alternate).levels[0].px == level.px);
    bodycount::prompts::SetGameplay(true);
    // Save a top-level DDS in the shader's channel order for visual inspection.
    const uint32_t masks[] = {0x00FF0000, 0x0000FF00, 0x000000FF};
    std::memcpy(header + 92, masks, sizeof(masks));
    const uint32_t mips = 1;
    std::memcpy(header + 28, &mips, sizeof(mips));
    std::ofstream out(argv[2], std::ios::binary);
    out.write(header, sizeof(header));
    out.write(reinterpret_cast<const char*>(level.px.data()), level.px.size());
    out.close();
    assert(out);
    if (argc == 4) {
        // Menu, default gameplay and four rebound layouts at 2:1 reduction.
        auto arrows = generate({38,37,40,39,17,18,5,6,13,WheelUp,WheelDown,112,4,2,123,'T','Y','U','I'});
        auto pad = generate({104,100,101,102,18,33,45,46,103,35,36,34,17,20,8,97,98,99,96});
        auto custom = generate({'I','J','K','L',16,'U',219,221,'A',190,'G','M',5,6,113,2,4,WheelUp,WheelDown});
        const Image* rows[] = {&result, &playing, &swapped, &arrows, &pad, &custom};
        std::vector<uint32_t> preview(512 * 256);
        for (int row = 0; row < 6; ++row) for (int i = 0; i < std::size(cells); ++i) {
            auto [left, top_y, w, h, action] = cells[i];
            const auto& bytes = rows[row]->levels.front().px;
            for (int y = 0; y < h / 2; y++) for (int x = 0; x < w / 2; x++) {
                uint32_t color = 0;
                for (int c = 0; c < 4; ++c) {
                    int j = (top_y + 2 * y) * level.pitch + 4 * (left + 2 * x) + c;
                    unsigned v = bytes[j] + bytes[j + 4] + bytes[j + level.pitch] + bytes[j + level.pitch + 4];
                    color |= (v / 4) << (8 * c);
                }
                const int center = i < 15 ? 20 + 29 * i : 448 + 18 * (i - 15);
                if (color >> 24) preview[(23 + row * 42 + y - h / 4) * 512 + center + x - w / 4] = color;
            }
        }
        std::ofstream sheet(argv[3], std::ios::binary);
        sheet.write(header, sizeof(header));
        sheet.write(reinterpret_cast<const char*>(preview.data()), preview.size() * sizeof(uint32_t));
        sheet.close();
        assert(sheet);
    }
}
