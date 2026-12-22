#pragma once
#include <cstdint>

namespace input { struct Pad; }

namespace bodycount::menu {
struct Hover {
    uint32_t element = 0;
    int slider = -1;
    uint32_t entry = 0;
};
Hover PendingHover(uint32_t menu);
int ListHover(uint32_t box);
bool TakeCachePrimary(uint32_t panel);
bool TakeMissionClick(uint32_t box);
void ListScroll(uint32_t box, double seconds, double distance, double& step);
bool Message(void* hwnd, uint32_t msg, uintptr_t wp, intptr_t lp);
bool Poll(input::Pad& pad);
bool PointerVisible();
bool ChoosingKey();
void CancelPointer();
void Reset();
}  // namespace bodycount::menu
