#include "app/app.h"
#include "cpu/dispatch.h"
#include "kernel/crypto.h"
#include <cstdio>

extern const char kImageSha1[];

namespace app {
std::string Sha1(const std::vector<uint8_t>& data) {
    alignas(8) uint8_t ctx[128];
    uint8_t digest[20];
    crypto::ShaInit(ctx);
    crypto::ShaUpdate(ctx, data.data(), data.size());
    crypto::ShaFinal(ctx, digest);
    std::string hex;
    for (uint8_t b : digest) {
        hex += "0123456789abcdef"[b >> 4];
        hex += "0123456789abcdef"[b & 15];
    }
    return hex;
}

bool FindGame(GameFiles& game) {
    return kGame.find_game(ExeDir() / "assets", game);
}

bool PrepareGameCode(const GameFiles& game) {
    // This port recompiles the verified TU1 image directly. The entry point
    // belongs to the guest, with no disc-to-update remapping or host stub.
    return Sha1(game.xex) == kImageSha1 &&
           dispatch::Load(ExeDir() / "Bodycount.so", "", 0x82304E28, nullptr);
}
}  // namespace app
