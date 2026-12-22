#pragma once
#include <cstdint>

namespace bodycount::look {
bool Active();
void SetFov(unsigned degrees);
unsigned Fov();
void SetAspect(unsigned index);
float PresentAspect();
void MenuAspect();
void Resize(unsigned width, unsigned height);
const uint8_t* DrawConstants(uint64_t vertexShader, uint32_t count, const uint8_t* vs, float* scale);
// Relative rotation in radians, positive right and down.
void Add(float dx, float dy);
void Reset();
}
