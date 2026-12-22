// Run tools/live/test.cmd from the project root.
// Real XAM exports. Only loopback is used, with an ephemeral UDP port.
#undef NDEBUG
#include <cassert>
#include "xam/net.cpp"
#include "http.h"

namespace app {
int Instance() { return 1; }  // 127.0.0.1, no interface discovery
Renderer DefaultRenderer() { return Renderer::D3D11; }
Settings& Get() { static Settings s; return s; }
std::recursive_mutex& UiLock() { static std::recursive_mutex m; return m; }
}
namespace logx { void Write(Level, const char*, ...) {} }
namespace mem {
bool IsCommitted(uint32_t va) { return va >= 0x1000 && va < 0x2000; }
uint32_t AllocSystem(uint32_t n, uint32_t) { assert(n == 0x28); return 0x1800; }
void FreeSystem(uint32_t) { std::abort(); }
void Unwatch(uint32_t, uint32_t) {}
}
namespace kernel {
uint8_t* g_base;
ExportFn exports[0x200]{};
void RegisterExport(Library lib, uint32_t ordinal, ExportFn fn) {
    assert(lib == Library::Xam && ordinal < std::size(exports) && !exports[ordinal]);
    exports[ordinal] = fn;
}
ObjectRef event;
uint32_t NewHandle(ObjectRef o) { event = o; return 42; }
ObjectRef FromHandle(uint32_t h) { return h == 42 ? event : nullptr; }
bool CloseHandle(uint32_t h) { assert(h == 42); event.reset(); return true; }
int32_t SetEvent(Object& o) { o.signal = 1; return 0; }
int32_t ResetEvent(Object& o) { o.signal = 0; return 0; }
uint32_t Wait(const std::vector<ObjectRef>& events, bool, int64_t, bool) {
    assert(events.size() == 1);
    return events.front()->signal ? 0 : kTimeout;
}
std::string ReadCString(uint32_t, size_t) { return "localhost"; }
const xex::Image& LoadedImage() { std::abort(); }
}

static uint32_t call(uint32_t ordinal, std::initializer_list<uint32_t> args = {}) {
    PPCContext ctx{};
    std::copy(args.begin(), args.end(), &ctx.r[3]);
    assert(kernel::exports[ordinal]);
    kernel::exports[ordinal](ctx, kernel::g_base);
    return uint32_t(ctx.r[3]);
}

static void TestFixture(unsigned slot) {
    using namespace kernel;
    using namespace rexglue_guide::http;
    assert(xam::LoopbackFixtureSlot() == slot);
    // Wrong port, wrong host and TLS must fail before opening a connection.
    for (Endpoint ep : {Endpoint{"127.0.0.1", 1}, Endpoint{"127.0.0.4", 1396}, Endpoint{"127.0.0.1", 1396, true}}) {
        auto response = Request(ep, "GET", "/", "", "");
        assert(!response.status && response.error == "Only the local test directory is available.");
    }
    constexpr uint32_t addr = 0x1000, size = 0x1100, data = 0x1200;
    auto sock = call(3, {1, AF_INET, SOCK_DGRAM, IPPROTO_UDP});
    W32(addr + 4, 0x7F000004);
    assert(call(0xB, {1, sock, addr, 16}) == UINT32_MAX && call(0x1B) == WSAEADDRNOTAVAIL);
    W32(addr + 4, 0);
    assert(!call(0xB, {1, sock, addr, 16}));
    assert(!call(9, {1, sock, addr, size}) && R32(addr + 4) == 0x7F000000 + slot);
    W32(addr + 4, 0x7F000004);
    assert(call(0xC, {1, sock, addr, 16}) == UINT32_MAX && call(0x1B) == WSAENETUNREACH);
    assert(call(0x18, {1, sock, data, 1, 0, addr, 16}) == UINT32_MAX && call(0x1B) == WSAENETUNREACH);
    assert(!call(0x43, {1, data, 0, size}) && R32(R32(size)) == WSAHOST_NOT_FOUND);
    SOCKET peer = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    sockaddr_in receiver{};
    receiver.sin_family = AF_INET;
    receiver.sin_addr.s_addr = htonl(0x7F000000 + (slot ^ 1));
    int n = sizeof(receiver);
    assert(!bind(peer, reinterpret_cast<sockaddr*>(&receiver), n));
    assert(!getsockname(peer, reinterpret_cast<sockaddr*>(&receiver), &n));
    DWORD timeout = 1000;
    assert(!setsockopt(peer, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<char*>(&timeout), sizeof(timeout)));
    W16(addr + 2, ntohs(receiver.sin_port));
    for (uint32_t target : {INADDR_BROADCAST, receiver.sin_addr.s_addr}) {
        W32(addr + 4, ntohl(target));
        W8(data, 42);
        assert(call(0x18, {1, sock, data, 1, 0, addr, 16}) == 1);
        char received;
        assert(recv(peer, &received, 1, 0) == 1 && received == 42);
    }
    closesocket(peer);
    assert(!call(4, {1, sock}));
    std::printf("PASS fixture slot %u HTTP, DNS, bind, connect, peer UDP and broadcast\n", slot);
    std::fflush(stdout);
    std::_Exit(0);
}

int main(int argc, char** argv) {
    using namespace kernel;
    uint8_t memory[0x2000]{};
    g_base = memory;
    _putenv_s("REXLIVELESS_SERVER", argc > 2 ? "http://127.0.0.1:1397" : "http://127.0.0.1:1396");
    _putenv_s("REXLIVELESS_LOOPBACK_SLOT", argc > 1 ? argv[1] : "");
    if (argc == 2) TestFixture(unsigned(std::atoi(argv[1])));
    assert(!xam::LoopbackFixtureSlot());
    constexpr uint32_t key = 0x1000, value = 0x1100, size = 0x1200, addr = 0x1300;
    call(0x1C, {789});
    std::thread([] { assert(call(0x1B) == 0); }).join();
    assert(call(0x1B) == 789);
    const auto e = call(0x1D);
    assert(call(0x1F, {e}) && event->signal);
    assert(call(0x20, {e}) && !event->signal);
    assert(call(0x1E, {e}) && !call(0x1F, {e}) && call(0x1B) == WSA_INVALID_HANDLE);

    W64(key, 123);
    W32(value, 28);
    W32(value + 24, 99);
    assert(call(0x4D, {1, key, value}) == WSAEINVAL);
    assert(!call(0x45, {1, key, 0, 0, 0, 1}));
    assert(!call(0x4D, {1, key, value}) && R32(value) == 28 && !R32(value + 24));
    assert(!call(0x45, {1, key, 0, 0, 0, 16}));
    assert(call(0x4D, {1, key, value}) == WSAEINVAL);
    assert(call(0x3B, {1, addr, 1, key, value}) == WSAENETDOWN);
    assert(call(0x3D, {1, 0x7F000001, value}) == WSAENETDOWN);
    assert(call(0x4A, {1, value}) == 1 && !R32(value));
    assert(call(0x135, {key}) == 0x80151802 && !R64(key));
    assert(call(0x135, {0x1FFC}) == 0x80070057);

    W8(value, 13);
    W8(value + 2, 4);
    assert(!call(0x33, {1, value}));
    assert(call(0x4E, {1, 1, 0, size}) == WSAEMSGSIZE && R32(size) == 13);
    assert(!call(0x4E, {1, 1, key, size}) && R8(key + 2) == 4);
    W8(key + 2, 6);
    assert(!call(0x4F, {1, 1, key, 13}));
    assert(call(0x4F, {1, 1, key, 12}) == WSAEMSGSIZE);
    assert(!call(0x4E, {1, 1, value, size}) && R8(value + 2) == 6);
    assert(call(0x4E, {1, 99, value, size}) == WSAEINVAL);
    assert(call(0x4F, {1, 2, value, 4}) == WSAEINVAL);

    auto sock = call(3, {1, AF_INET, SOCK_DGRAM, IPPROTO_UDP});
    assert(!call(0xB, {1, sock, addr, 16}));
    assert(!call(9, {1, sock, addr, size}) && R32(addr + 4) == 0x7F000001);
    const auto ready = call(0x1D);
    W32(0x1400, ready);
    assert(call(0x23, {1, sock, ready, FD_WRITE}) == UINT32_MAX && call(0x1B) == WSAEINVAL);
    assert(!call(0x23, {1, sock, ready, FD_READ}));
    assert(call(0x21, {1, 0x1400}) == kTimeout);
    assert(call(0x18, {1, sock, value, 8, 0, addr, 16}) == 8);
    assert(!call(0x21, {1, 0x1400, 0, 1000, 0}));
    assert(call(0x20, {ready}));
    assert(call(0x12, {1, sock, key, 8, MSG_PEEK}) == 8);
    assert(call(0x14, {1, sock, key, 8}) == 8 && R64(key) == R64(value));
    assert(call(0x21, {1, 0x1400}) == kTimeout);
    assert(!call(0x23, {1, sock, ready, 0}));
    assert(call(0x1E, {ready}));
    for (unsigned option = 2; option <= 9; ++option) {
        assert(!call(0x4E, {1, option, value, size}) && R32(size) == 4);
        assert(R32(value) == (option % 2 ? 1 : 8));
    }
    assert(!call(4, {1, sock}) && !call(0x34, {1}));
    std::puts("PASS XAM WSA events, errors, offline addresses, QoS, options and loopback counters");
    std::fflush(stdout);
    std::_Exit(0);  // the SDK socket pump runs until process exit
}
