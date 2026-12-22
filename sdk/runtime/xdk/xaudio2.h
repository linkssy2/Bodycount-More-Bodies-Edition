#pragma once

struct PPCContext;

namespace xaudio2 {
// Schedule guest command work on the audio thread without advancing playback.
void RequestMixerWork(void (*work)(PPCContext&));
}
