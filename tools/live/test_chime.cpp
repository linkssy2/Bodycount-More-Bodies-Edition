// Run from the fixture directory, linked to the actual release Guide and SDL.
#include "audio.h"
#include <SDL3/SDL.h>
#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <vector>

using namespace rexglue_guide;

static void Check(bool pass, const char* why) {
    if (pass) return;
    std::fprintf(stderr, "FAIL: %s (SDL: %s)\n", why, SDL_GetError());
    std::exit(1);
}

static void Hint(const char* name, const char* value) {
    Check(SDL_SetHintWithPriority(name, value, SDL_HINT_OVERRIDE), name);
}

static std::vector<int16_t> Capture(bool enabled) {
    const char* path = enabled ? "on.s16le" : "off.s16le";
    Hint(SDL_HINT_AUDIO_DISK_OUTPUT_FILE, path);
    // Open a stream in both cases so silence can't pass on a missing file or device.
    audio::SetEnabled(true);
    auto driver = SDL_GetCurrentAudioDriver();
    Check(driver && !std::strcmp(driver, "disk"), "expected isolated disk driver");
    audio::SetEnabled(enabled);
    audio::Play(assets::Sound::kAchievement);
    SDL_Delay(1650);
    audio::Shutdown();
    std::ifstream raw(path, std::ios::binary | std::ios::ate);
    auto bytes = std::streamoff(raw.tellg());
    Check(bytes >= 57600 * 4 && bytes % 4 == 0, "incomplete stereo capture");
    std::vector<int16_t> data(bytes / 2);
    Check(bool(raw.seekg(0).read(reinterpret_cast<char*>(data.data()), bytes)), "capture read");
    std::printf("Guide Sounds %s: %lld captured frames\n", enabled ? "on" : "off", bytes / 4);
    return data;
}

static size_t Peak(std::span<const int16_t> data) {
    return std::max_element(data.begin(), data.end(), [](int a, int b) {
        return std::abs(a) < std::abs(b);
    }) - data.begin();
}

int main() {
    Hint(SDL_HINT_AUDIO_DRIVER, "disk");
    Hint(SDL_HINT_AUDIO_FREQUENCY, "48000");
    Hint(SDL_HINT_AUDIO_CHANNELS, "2");
    Hint(SDL_HINT_AUDIO_FORMAT, "S16");
    Hint(SDL_HINT_AUDIO_DISK_TIMESCALE, "1");
    auto wav = assets::SoundWav(assets::Sound::kAchievement);
    Check(!wav.empty(), "missing embedded achievement cue");
    SDL_AudioSpec spec{};
    Uint8* pcm = nullptr;
    Uint32 size = 0;
    Check(SDL_LoadWAV_IO(SDL_IOFromConstMem(wav.data(), wav.size()), true, &spec, &pcm, &size),
          "invalid achievement WAV");
    Check(spec.freq == 48000 && spec.channels == 2 && spec.format == SDL_AUDIO_S16 && size == 57600 * 4,
          "expected 1.20 s of 48 kHz 16-bit stereo PCM");
    std::span<const int16_t> source(reinterpret_cast<int16_t*>(pcm), size / 2);
    auto on = Capture(true);
    auto start = Peak(on) - Peak(source);
    Check(start <= on.size() - source.size() && start % 2 == 0, "chime alignment");
    int peak = std::abs(on[Peak(on)]);
    Check(peak > 0, "silent output");
    // The synthesized cue has one unique peak. Align there, then check the
    // entire output including leading/trailing silence against Guide gain.
    double error = 0;
    for (size_t i = 0; i < on.size(); ++i) {
        double expected = i - start < source.size() ? 0.7 * source[i - start] : 0.0;
        error = std::max(error, std::abs(on[i] - expected));
    }
    std::printf("Peak %d, maximum sample error %.2f\n", peak, error);
    Check(error <= 2, "expected exactly one complete achievement cue");
    SDL_free(pcm);
    auto off = Capture(false);
    Check(off[Peak(off)] == 0, "disabled Guide Sounds must produce silence");
    std::puts("PASS: one complete achievement chime enabled, digital silence disabled.");
}
