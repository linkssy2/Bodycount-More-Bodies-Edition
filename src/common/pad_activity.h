#pragma once
#include "core/input.h"
#include <cstdlib>

namespace bodycount {
// Use a circular dead zone so a diagonal tilt takes focus just as quickly.
constexpr int64_t StickLengthSq(int x, int y) {
    return int64_t(x) * x + int64_t(y) * y;
}
constexpr int kStickStart = 8192;
constexpr int kStickRelease = 6000;

// Observe the physical report before keyboard and mouse actions are merged.
// An unmoving stick, a release or jitter near the dead zone cannot steal focus.
struct PadActivity {
    bool connected = false;
    uint16_t buttons = 0;
    int left = 0, right = 0, lx = 0, ly = 0, rx = 0, ry = 0;

    static bool TriggerChanged(int& anchor, int value) {
        if (value <= 20) {
            anchor = 0;
            return false;
        }
        if (value < 31) return false;
        const bool moved = !anchor || value >= anchor + 32;
        if (moved || value < anchor) anchor = value;
        return moved;
    }

    static bool StickChanged(int& x, int& y, int nextX, int nextY) {
        const auto length = StickLengthSq(nextX, nextY);
        if (length <= kStickRelease * kStickRelease) {
            x = y = 0;
            return false;
        }
        if (length < kStickStart * kStickStart) return false;
        const auto previous = StickLengthSq(x, y);
        // Don't retake focus from the mouse as a held stick returns to center.
        const bool moved = !previous || (StickLengthSq(nextX - x, nextY - y) >= 4096 * 4096 &&
                           (length >= previous || int64_t(x) * nextX + int64_t(y) * nextY <= 0));
        if (moved || length < previous) {
            x = nextX;
            y = nextY;
        }
        return moved;
    }

    bool Sample(const input::Pad& pad, bool present) {
        if (!present) {
            if (connected) *this = {};
            return false;
        }
        // A new connection selects controller prompts once, without pressing a button.
        bool active = !connected || (pad.buttons & ~buttons) != 0;
        connected = true;
        buttons = pad.buttons;
        active |= TriggerChanged(left, pad.left_trigger);
        active |= TriggerChanged(right, pad.right_trigger);
        active |= StickChanged(lx, ly, pad.lx, pad.ly);
        active |= StickChanged(rx, ry, pad.rx, pad.ry);
        return active;
    }
};

// Keep a diagonal tilt on one axis until it changes direction clearly.
inline uint16_t MenuDirection(int x, int y, uint16_t prior, bool immediate = false) {
    using namespace input;
    const int ax = std::abs(x), ay = std::abs(y);
    if (immediate) {
        const auto length = StickLengthSq(x, y);
        if (prior ? length <= kStickRelease * kStickRelease : length < kStickStart * kStickStart)
            return 0;
        if (std::abs(ax - ay) < 4000 && prior)
            return prior & (kDpadUp | kDpadDown) ? (y > 0 ? kDpadUp : kDpadDown)
                                                : (x > 0 ? kDpadRight : kDpadLeft);
        return ay >= ax ? (y > 0 ? kDpadUp : kDpadDown) : (x > 0 ? kDpadRight : kDpadLeft);
    }
    if (prior & (kDpadUp | kDpadDown)) {
        if (ay > 10000 && ax < ay + 4000) return y > 0 ? kDpadUp : kDpadDown;
    } else if (prior && ax > 10000 && ay < ax + 4000) {
        return x > 0 ? kDpadRight : kDpadLeft;
    }
    if (ay >= 17000 && ay >= ax) return y > 0 ? kDpadUp : kDpadDown;
    if (ax >= 17000) return x > 0 ? kDpadRight : kDpadLeft;
    return 0;
}

inline void NavigateMenu(input::Pad& pad, uint16_t& stick, bool bothSticks = false) {
    using namespace input;
    // Resolve simultaneous tilts once. Physical D-pad presses take priority.
    const bool right = bothSticks && StickLengthSq(pad.rx, pad.ry) > StickLengthSq(pad.lx, pad.ly);
    stick = MenuDirection(right ? pad.rx : pad.lx, right ? pad.ry : pad.ly, stick, bothSticks);
    if (!(pad.buttons & (kDpadUp | kDpadDown | kDpadLeft | kDpadRight))) pad.buttons |= stick;
    pad.lx = pad.ly = 0;
    if (bothSticks) pad.rx = pad.ry = 0;
}
}  // namespace bodycount
