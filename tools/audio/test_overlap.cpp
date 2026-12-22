// Build with test.cmd after regenerating the TU1 game code.
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <algorithm>
#include <cassert>
#include <cstdio>
#include <random>
#include "cpu/ppc_ops.h"
#include "cpu/ppc_vmx.h"
#include "ppc_decode.h"
#include "overlap.inc"

int main() {
    using namespace ppc;
    // Two independent guest callers unpack signed bytes, then halfwords
    // (8257B12C/134), and widen 16 signed samples to floats (82AA908C).
    assert(Decode(0x1B80EB85) == Op::vupkhsb128);
    assert(Decode(0x1820DFA1) == Op::vupkhsh128);
    assert(Decode(0x1BA0FFA5) == Op::vupkhsh128);
    assert(Decode(0x1BE0FFE5) == Op::vupklsh128);
    assert(Text({0x82F128AC, 0x1BC047A4, Decode(0x1BC047A4)}) == "vupkhsh128 v62, v8");
    assert(Text({0x82F128B0, 0x1BA047E4, Decode(0x1BA047E4)}) == "vupklsh128 v61, v8");
    for (unsigned d = 0; d < 128; ++d) {
        for (unsigned b = 0; b < 128; ++b) {
            uint32_t regs = (d & 31) << 21 | (d >> 5) << 2 | (b & 31) << 11 | b >> 5;
            assert(Decode(0x18000380 | regs) == Op::vupkhsb128);
            assert(Decode(0x180003C0 | regs) == Op::vupklsb128);
            assert(Decode(0x180007A0 | regs) == Op::vupkhsh128);
            assert(Decode(0x180007E0 | regs) == Op::vupklsh128);
            Insn i{0, 0x180007A0 | regs};
            assert(i.Vd128() == d && i.Vb128() == b);
        }
    }

    // Map just the constants, stack and two signed PCM blocks used by this leaf.
    auto* base = static_cast<uint8_t*>(VirtualAlloc(nullptr, 0x82200000, MEM_RESERVE, PAGE_NOACCESS));
    assert(base && VirtualAlloc(base + 0x82000000, 0x200000, MEM_COMMIT, PAGE_READWRITE));
    auto* image = std::fopen("out/tu.bin", "rb");
    assert(image);
    uint32_t header[2]{};
    assert(std::fread(header, 4, 2, image) == 2 && header[0] == 0x82000000);
    assert(std::fread(base + header[0], 1, 0x140000, image) == 0x140000);
    std::fclose(image);
    constexpr uint32_t dest = 0x82150000, prev = 0x82151000;
    std::mt19937 rnd(0);
    unsigned errors = 0, samples = 0;
    for (unsigned count : {32, 64, 128, 256}) {
        for (int pass = 0; pass < 32; ++pass) {
            int expected[256];
            for (unsigned i = 0; i < count; ++i) {
                int a = int16_t(rnd()), b = int16_t(rnd());
                PPC_ST16(dest + 2 * i, a);
                PPC_ST16(prev + 2 * i, b);
                // The guest saturates the difference to s16 before interpolation.
                expected[i] = b + std::clamp(a - b, -32768, 32767) * int(i) / int(count);
            }
            PPCContext ctx{};
            ctx.r[1] = 0x82180000;
            ctx.r[3] = dest;
            ctx.r[4] = prev;
            ctx.r[5] = count * 2;
            __imp__sub_82F12810(ctx, base);
            for (unsigned i = 0; i < count; ++i) {
                errors += int16_t(PPC_LD16(dest + 2 * i)) != expected[i];
                ++samples;
            }
        }
    }
    VirtualFree(base, 0, MEM_RELEASE);
    std::printf("TU1 Bink overlap, %u of %u signed samples differ from scalar reference\n", errors, samples);
    return errors != 0;
}
