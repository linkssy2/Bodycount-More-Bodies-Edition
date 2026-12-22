#pragma once
#include "common/bindings.h"
#include <bitset>
#include <cstdint>

namespace bodycount::mouse {
void Init(void* hwnd);
bool Message(void* hwnd, uint32_t msg, uintptr_t wp, intptr_t lp, intptr_t* result);
void Tick(bool show_pointer, bool playing);
void GuideVisibility(bool open);
using Buttons = std::bitset<bindings::WheelDown + 1>;
Buttons ReadButtons();
void ClearTaps();
void SetSensitivity(uint32_t percent);
void SetInvert(bool invert);
}  // namespace bodycount::mouse
