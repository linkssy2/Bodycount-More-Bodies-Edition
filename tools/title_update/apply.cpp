// Offline preparation for the supplied Bodycount disc and TU1.
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#else
#include <openssl/sha.h>
#endif

#include <array>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <stdexcept>

// Reuse the SDK's optional-header reader only in this offline tool.
#include "../../sdk/runtime/xex/xex.cpp"

using Bytes = std::vector<uint8_t>;

void Require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

std::string Sha256(const Bytes& bytes) {
    std::array<uint8_t, 32> digest;
#ifdef _WIN32
    BCRYPT_ALG_HANDLE provider = nullptr;
    Require(BCryptOpenAlgorithmProvider(&provider, BCRYPT_SHA256_ALGORITHM, nullptr, 0) >= 0, "SHA256 provider failed");
    auto status = BCryptHash(provider, nullptr, 0, const_cast<uint8_t*>(bytes.data()), ULONG(bytes.size()),
                             digest.data(), ULONG(digest.size()));
    BCryptCloseAlgorithmProvider(provider, 0);
    Require(status >= 0, "SHA256 hashing failed");
#else
    Require(SHA256(bytes.data(), bytes.size(), digest.data()) != nullptr, "SHA256 hashing failed");
#endif
    std::string result;
    for (auto byte : digest) {
        result += "0123456789abcdef"[byte >> 4];
        result += "0123456789abcdef"[byte & 15];
    }
    return result;
}

Bytes Read(const char* path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    Require(bool(in), "Cannot open input");
    auto size = in.tellg();
    Require(size >= 24 && size <= 64 * 1024 * 1024, "Unexpected input size");
    Bytes data(static_cast<size_t>(size));
    in.seekg(0);
    Require(bool(in.read(reinterpret_cast<char*>(data.data()), size)), "Cannot read input");
    return data;
}

int main(int argc, char** argv) try {
    Require(argc == 4, "Usage: apply-title-update base.xex default.xexp output.xex");
    const auto base = Read(argv[1]);
    const auto patch = Read(argv[2]);
    Require(Sha256(base) == "0752cb31124ea952b6f44292f2c4a269e58f8c6bdf756c8192d385128b69f295",
            "Disc XEX SHA256 mismatch");
    Require(Sha256(patch) == "748ff5b5bf95a8c4fb665949ccb615bfdaef0dc731e29485a7becf20d10d1c5c",
            "TU1 patch SHA256 mismatch");

    xex::Image image;
    std::string error;
    if (!image.Load(base, error) || !image.Patch(patch, error)) throw std::runtime_error(error);
    xex::Reader header(image.header);
    uint32_t format = 0;
    Require(header.Header(xex::kFileFormat, format) && header.Has(format, 8), "Missing XEX file format");
    Require(header.U32(xex::kDataOffset) == image.header.size(), "Unexpected XEX header size");

    // Store the patched image verbatim. Leave the original and TU package untouched.
    Bytes normalized = image.header;
    const uint8_t stored[8] = {0, 0, 0, 8, 0, 0, 0, 0};
    std::memcpy(normalized.data() + format, stored, sizeof(stored));
    normalized.insert(normalized.end(), image.memory.begin(), image.memory.end());
    Require(Sha256(normalized) == "00e05d787d0d41034a23eaf3ecbc898bb8c669aba6cf313fb1387743691a0273",
            "Normalized image differs from independently verified TU1");
    xex::Image verified;
    if (!verified.Load(normalized, error)) throw std::runtime_error(error);
    Require(verified.memory == image.memory && verified.title_id == image.title_id &&
            verified.base == image.base && verified.entry == image.entry, "Normalized XEX reload differs");

    if (std::filesystem::exists(argv[3])) {
        Require(std::filesystem::file_size(argv[3]) == normalized.size() && Read(argv[3]) == normalized,
                "Output differs, refusing to overwrite");
    } else {
        auto out = std::fopen(argv[3], "wbx");
        Require(out, "Cannot create output XEX");
        auto written = std::fwrite(normalized.data(), 1, normalized.size(), out);
        bool closed = std::fclose(out) == 0;
        if (!closed || written != normalized.size()) {
            std::remove(argv[3]);
            throw std::runtime_error("Cannot finish output XEX");
        }
    }
    std::cout << "Bodycount TU1 verified with XEXRecomp, title 0x" << std::hex << image.title_id
              << ", entry 0x" << image.entry << std::dec << ", " << image.memory.size()
              << " identical loaded bytes, memory SHA256 " << Sha256(image.memory) << '\n';
    return 0;
} catch (const std::exception& error) {
    std::cerr << error.what() << '\n';
    return 1;
}
