#pragma once

#include <array>
#include <atomic>
#include <cstdint>
#include <string_view>

namespace bodycount::bindings {
enum Action { Forward, Left, Backward, Right, Sprint, Crouch, Melee, Reload, Activate, Switch, Grenade, Mine,
              Fire, Aim, Jump, Adrenaline, Explosive, Airstrike, Pulse, Count };
using Keys = std::array<uint32_t, Count>;
constexpr uint32_t WheelUp = 256, WheelDown = 257;
inline constexpr Keys defaults{'W', 'A', 'S', 'D', 16, 'V', 4, 'R', 'E', 'Q', 'G', 'Z', 1, 2, 32, '1', '2', '3', '4'};
inline std::atomic<Keys> current{defaults};
inline Keys Snapshot() { return current.load(); }
inline void Publish(const Keys& keys) { current.store(keys); }
inline std::atomic<bool> wheel_swap{true};
inline bool WheelSwap() { return wheel_swap.load(); }
inline constexpr std::array<std::string_view, Count> rows{
    "pcForward", "pcLeft", "pcBackward", "pcRight", "pcSprint", "pcCrouch", "pcMelee",
    "pcReload", "pcActivate", "pcSwitch", "pcGrenade", "pcMine", "pcFire", "pcAim", "pcJump",
    "pcAdrenaline", "pcExplosive", "pcAirstrike", "pcPulse"
};
inline Action Find(std::string_view row) {
    for (unsigned i = 0; i < Count; ++i) if (rows[i] == row) return Action(i);
    return Count;
}
bool Supported(uint32_t key);
void Assign(Action action, uint32_t key);
// Return the entry that needs a native text refresh, or zero if already current.
uint32_t Label(uint32_t row, Action action, bool waiting, bool invalid);
}  // namespace bodycount::bindings
