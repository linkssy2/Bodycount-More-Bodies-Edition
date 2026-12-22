#pragma once
#ifdef _WIN32
#include <windows.h>
#endif
#include <cstdint>
#include <vector>

namespace bodycount::mouse {
// A shard from the pause menu with its broken white ring and amber bullseye.
inline uint32_t PointerSample(float x, float y) {
    constexpr uint32_t ink = 0xFF04142F, white = 0xFFF2FCFF, cyan = 0xFF49D9FF;
    const float dx = x - 16, dy = y - 22, r2 = dx * dx + dy * dy;
    if (r2 < 56) {
        if (r2 < 4) return 0xFF167CC9;
        if (r2 < 6) return ink;
        if (r2 < 21) return 0xFFFFBA12;
        if (r2 < 35 && (dx < -1 || dx > 1)) return dy < 0 ? white : cyan;
        return ink;
    }
    const float left = x - y * .18f, top = y - x * .61f;
    const float base = y + x / 13;
    if (left < 0 || top < 0 || (x + y > 33 && base > 19.15f)) return 0;
    if (left < 1.5f || top < 1.6f || (x + y > 30.5f && base > 17.5f)) return ink;
    if (y > x * 1.75f) return 0xFF118DDB;
    return y > x * 1.23f ? cyan : white;
}

// SDL uses straight alpha. Win32 expects premultiplied BGRA.
inline uint32_t PointerPixel(int x, int y, int size, bool premultiply) {
    unsigned a = 0, r = 0, g = 0, b = 0, samples = 0;
    for (int i = 0; i < 16; ++i) {
        const auto c = PointerSample((4 * x + i % 4 + .5f) * 8 / size,
                                     (4 * y + i / 4 + .5f) * 8 / size);
        a += c >> 24;
        samples += premultiply || c;
        r += (c >> 16) & 255;
        g += (c >> 8) & 255;
        b += c & 255;
    }
    if (!a) return 0;
    return (a / 16 << 24) | (r / samples << 16) | (g / samples << 8) | (b / samples);
}

#ifdef _WIN32
inline HCURSOR CreateMenuPointer(int size) {
    std::vector<uint32_t> pixels(size * size);
    const int stride = ((size + 15) / 16) * 2;
    std::vector<uint8_t> mask(size * stride);
    for (int y = 0; y < size; ++y) {
        for (int x = 0; x < size; ++x) {
            const auto pixel = PointerPixel(x, y, size, true);
            pixels[y * size + x] = pixel;
            if (!pixel) mask[y * stride + x / 8] |= 0x80 >> (x % 8);
        }
    }
    ICONINFO info{};
    info.hbmColor = CreateBitmap(size, size, 1, 32, pixels.data());
    info.hbmMask = CreateBitmap(size, size, 1, 1, mask.data());
    HCURSOR cursor = info.hbmColor && info.hbmMask ? CreateIconIndirect(&info) : nullptr;
    if (info.hbmColor) DeleteObject(info.hbmColor);
    if (info.hbmMask) DeleteObject(info.hbmMask);
    return cursor;
}
#endif
}  // namespace bodycount::mouse
