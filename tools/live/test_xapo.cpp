// Exercise the real XAudio2 chain with a local test effect and no audio device.
#undef NDEBUG
#include <cassert>
#include "xdk/hle.h"
#undef HLE_FUNC
#define HLE_FUNC(name) static uint64_t hle_##name(PPCContext& ctx, const ::kernel::Args& a)
#include "xdk/xaudio2.cpp"

// The runtime's empty voice table references these destructors at shutdown.
namespace audio {
struct WmaDecoder::Impl {};
struct XmaDecoder::Impl {};
WmaDecoder::~WmaDecoder() { std::abort(); }
XmaDecoder::~XmaDecoder() { std::abort(); }
}

alignas(128) static uint8_t arena[0x10000];
static uint32_t next, expected_frames, expected_rate, expected_channels, passes;
namespace mem {
uint32_t AllocSystem(uint32_t size, uint32_t align) {
    uint32_t start = (next + align - 1) & ~(align - 1);
    next = start + size;
    assert(next + 16 <= sizeof(arena));
    return start;
}
void FreeSystem(uint32_t) {}
}

namespace kernel {
uint8_t* g_base = arena;
uint64_t CallGuest(PPCContext&, uint32_t slot, const uint32_t* args, size_t count) {
    using namespace xaudio2;
    if (slot == kGetRegistrationSlot || slot == kAddRefSlot || slot == kUnlockForProcessSlot || slot == kReleaseSlot)
        return kOk;
    assert(args[1] == 1 && args[3] == 1);
    const uint32_t in = args[2], out = args[4];
    if (slot == kLockForProcessSlot) {
        assert(count == 5);
        for (uint32_t params : {in, out}) {
            const uint32_t format = R32(params + kLockFormat);
            assert(R32(params + kLockMaxFrames) == expected_frames);
            assert(R32(format + kFormatRate) == expected_rate);
            assert(R16(format + kFormatChannels) == expected_channels);
        }
        return kOk;
    }
    assert(slot == kProcessSlot && count == 6 && args[5]);
    assert(R32(in + kProcessFrames) == expected_frames && R32(out + kProcessFrames) == expected_frames);
    const uint32_t src = R32(in + kProcessBuffer), dst = R32(out + kProcessBuffer);
    assert(src % 16 == 0 && dst % 16 == 0 && dst >= src + expected_frames * expected_channels * 4);
    assert(dst + expected_frames * expected_channels * 4 <= next);
    for (uint32_t i = 0; i < expected_frames * expected_channels; i++) {
        float sample = GF(src + i * 4);
        uint32_t ch = i % expected_channels;
        assert(sample >= ch && sample < ch + 1);
        PF(dst + i * 4, sample);
    }
    if (++passes == 3) W32(out + kProcessFlags, kBufferSilent);
    return kOk;
}
}

static void Check(xaudio2::Kind kind, uint32_t rate, uint32_t channels, uint32_t frames) {
    using namespace xaudio2;
    next = 0x1000;
    passes = 0;
    expected_channels = channels;
    expected_frames = frames;
    expected_rate = rate;
    PPCContext ctx{};
    constexpr uint32_t chain = 0x100, desc = 0x200, object = 0x300, table = 0x400;
    W32(chain + kChainCount, 1);
    W32(chain + kChainDescriptors, desc);
    W32(desc + kDescriptorEffect, object);
    W32(desc + kDescriptorOutputChannels, channels);
    W32(object, table);
    for (uint32_t slot = 4; slot <= kProcessSlot; slot += 4) W32(table + slot, slot);
    std::shared_ptr<Chain> fx;
    assert(PrepareChain(ctx, chain, channels, rate, kind, fx) == kOk && fx->frames == frames);
    for (unsigned pass = 0; pass < 3; ++pass) {
        std::vector<float> buf(kPassFrames * channels);
        for (size_t i = 0; i < buf.size(); ++i) buf[i] = (i % channels) + (i / channels) / 256.0f;
        const auto input = buf;
        RunChain(ctx, *fx, {true}, buf, channels);
        assert(passes == pass + 1 && buf.size() == input.size());
        for (size_t i = 0; i < buf.size(); ++i) {
            if (pass == 2) assert(buf[i] == 0);
            else if (frames == kPassFrames) assert(buf[i] == input[i]);
            else assert(std::abs(buf[i] - input[i]) < 1.0f / 256);
        }
    }
    ReleaseChain(ctx, *fx);
}

int main() {
    using namespace xaudio2;
    // TU1 82AA4014 writes 86 signed samples per 172-byte slot, three slots per talker.
    assert(36 + 4 * 3 * 2 * EffectFrames(Kind::Submix, 16125) == 2100);
    Check(Kind::Submix, SnapRate(16000), 4, 86);
    Check(Kind::Submix, 16125, 1, 86);
    Check(Kind::Submix, 48000, 4, 256);
    Check(Kind::Submix, 96000, 2, 512);
    Check(Kind::Source, 16125, 1, 256);
    Check(Kind::Master, 48000, 6, 256);
    std::puts("PASS XAPO lock, 16,125 Hz talker bounds, resampling, channel separation and silence");
}
