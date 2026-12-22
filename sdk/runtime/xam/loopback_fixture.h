#pragma once

#include <cstdlib>
#include <cstring>

namespace xam {

// The local directory and both socket backends must agree even before a
// profile signs in. Normal --instance runs have no fixture overrides.
#if BODYCOUNT_SHIPPING
inline constexpr unsigned LoopbackFixtureSlot() { return 0; }
#else
inline unsigned LoopbackFixtureSlot() {
    static const unsigned slot = [] {
        const char* url = std::getenv("REXLIVELESS_SERVER");
        const char* value = std::getenv("REXLIVELESS_LOOPBACK_SLOT");
        if (!url || std::strcmp(url, "http://127.0.0.1:1396") || !value) return 0u;
        if (!std::strcmp(value, "2")) return 2u;
        if (!std::strcmp(value, "3")) return 3u;
        return 0u;
    }();
    return slot;
}
#endif

}  // namespace xam
