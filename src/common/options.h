#pragma once
#include "app/app.h"

namespace bodycount::options {
enum class Lod : uint32_t { Original, High, Full };
std::vector<app::Option> Settings();
void Init();
Lod LevelOfDetail();
Lod ShadowDistance();
float ShadowScale(uint32_t pitch, uint32_t base, bool depth);
uint32_t ViewDistance();  // Percent of the game's original distance.
uint32_t ReticleSize();   // Percent of the original HUD size.
bool CenteredReticle();
}
