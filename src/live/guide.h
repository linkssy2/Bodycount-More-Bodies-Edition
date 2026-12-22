#pragma once
#include <cstdint>

namespace input { struct Pad; }

namespace bodycount::live {
void Window(void*);
void Draw(double);
void Pad(int port, input::Pad& pad);
bool Message(uint32_t msg, uintptr_t key);
bool IsOpen();
void Shutdown();
}
