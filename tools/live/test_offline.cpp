// Link with server_backend.cpp and platform.cpp only. The HTTP boundary below
// never opens a socket and the fixture uses no real account data.
#undef NDEBUG
#include <cassert>
#include <chrono>
#include <cstdio>
#include <fstream>
#include "backend.h"
#include "core/log.h"
#include "http.h"

namespace logx { void Write(Level, const char*, ...) {} }
namespace rexglue_guide::http {
Response reply;
bool ParseUrl(const std::string&, Endpoint*) { return true; }
Worker::Worker() = default;
Worker::~Worker() = default;
void Worker::Pump() {}
size_t Worker::pending() const { return 0; }
void Worker::Post(Endpoint, std::string method, std::string path, std::string, std::string, Done done, std::string) {
    assert(method == "POST" && path == "/api/sync");
    done(reply);
}
}

int main(int argc, char** argv) {
    using namespace rexglue_guide;
    assert(argc == 2);
    const auto dir = std::filesystem::path(argv[1]) /
                     std::to_string(std::chrono::steady_clock::now().time_since_epoch().count());
    assert(std::filesystem::create_directories(dir));
    _putenv_s("REXLIVELESS_SERVER", "https://test.invalid");
    std::ofstream(dir / "account.json") << R"({"server":"https://test.invalid","token":"test","gamertag":"Fixture","xuid":"1234"})";
    auto client = CreateServerBackend(dir);
    for (const auto& reply : {http::Response{0, "", "offline"}, http::Response{200, "invalid"}, http::Response{200, "{}"},
                              http::Response{200, R"({"me":{"xuid":"5678","gamertag":"Other"}})"}, http::Response{401}}) {
        assert(!client->signed_in() && client->remembered_gamertag() == "Fixture");
        http::reply = reply;
        bool rejected = false;
        client->SignInRemembered([&](const Result& r) { rejected = !r.ok; });
        assert(rejected && !client->signed_in() && !client->connected() && !client->Snapshot().signed_in);
    }
    assert(client->remembered_gamertag().empty());
    client.reset();
    std::filesystem::remove(dir / "account.json");
    std::filesystem::remove(dir);
    std::puts("PASS saved account stays signed out on transport, malformed, identity and 401 errors");
}
