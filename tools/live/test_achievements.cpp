// Run tools/live/test_achievements.ps1 after the Windows release build.
// Use the real XEX image, generated guest ABI, RexLiveless dispatch and SDK XAM objects.
// Unrelated platform and service calls fail instead of accessing the host.
#include <algorithm>
#include <array>
#include <cstdarg>
#include <cstdio>
#include <cstdlib>
#include <ctime>
#include <filesystem>
#include <fstream>
#include <map>
#include <nlohmann/json.hpp>
#include <set>
#include "app/app.h"
#include "core/log.h"
#include "cpu/ppc_ops.h"
#include "xam/xam.h"
#include "guest.h"
#include "http.h"
#include "live.h"
#include "live_stats.h"
#include "net.h"

namespace {
[[noreturn]] void Fail(const char* reason, int line) {
    std::fprintf(stderr, "FAIL line %d: %s\n", line, reason);
    std::exit(1);
}
#define CHECK(cond) do { if (!(cond)) Fail(#cond, __LINE__); } while (0)
[[noreturn]] void Unexpected() { Fail("unexpected platform or service call", 0); }
uint8_t ram[65536];
xex::Image image;
std::string directory;
unsigned requests;
bool signed_in;
auto& Exports() {
    static std::map<uint32_t, kernel::ExportFn> entries;
    return entries;
}
}

namespace logx {
void Write(Level level, const char* format, ...) {
    va_list args;
    va_start(args, format);
    std::vprintf(format, args);
    va_end(args);
    std::puts("");
    CHECK(level != Level::Error);
}
}
namespace app {
const GameInfo kGame{};
int Instance() { Unexpected(); }
uint32_t BootLanguage() { Unexpected(); }
std::filesystem::path ExeDir() { Unexpected(); }
}
namespace kernel {
uint8_t* g_base = ram;
const xex::Image& LoadedImage() { return image; }
const std::string& DataDir() { CHECK(!directory.empty()); return directory; }
void RegisterExport(Library lib, uint32_t ordinal, ExportFn fn) {
    CHECK(lib == Library::Xam);
    Exports()[ordinal] = fn;
}
ExportFn FindExport(Library lib, uint32_t ordinal) {
    CHECK(lib == Library::Xam);
    return Exports()[ordinal];
}
ObjectRef FromHandle(uint32_t h) { CHECK(!h); return {}; }
ThreadRef CurrentRef() { Unexpected(); }
Thread* Current() { Unexpected(); }
void QueueApc(Thread&, uint32_t, uint32_t, uint32_t, uint32_t) { Unexpected(); }
uint32_t NewHandle(ObjectRef) { Unexpected(); }
void Bind(ObjectRef, uint32_t) { Unexpected(); }
uint32_t XexHeaderField(uint32_t) { Unexpected(); }
int32_t SetEvent(Object&) { Unexpected(); }
int32_t ResetEvent(Object&) { Unexpected(); }
std::string ReadCString(uint32_t, size_t) { Unexpected(); }
bool ExecutableExists(const char*) { Unexpected(); }
void Shutdown(int) { Unexpected(); }
void Relaunch(const char*) { Unexpected(); }
}
namespace mem {
bool IsCommitted(uint32_t va) { return va >= 0x1000 && va < sizeof(ram); }
uint32_t AllocSystem(uint32_t, uint32_t) { Unexpected(); }
void FreeSystem(uint32_t) { Unexpected(); }
uint32_t AllocateVirtual(uint32_t&, uint32_t&, uint32_t, uint32_t) { Unexpected(); }
uint32_t FreeVirtual(uint32_t&, uint32_t&, uint32_t) { Unexpected(); }
void Unwatch(uint32_t, uint32_t) {}
}
namespace xam {
bool StatsMessage(uint32_t msg, uint32_t, uint32_t&) { CHECK(msg == 0xB0008); return false; }
void Notify(uint32_t, uint32_t) { Unexpected(); }
void ShowUi() { Unexpected(); }
}
namespace rexglue_guide {
namespace live {
LiveSnapshot Snapshot(int user) {
    CHECK(user == 0);
    ++requests;
    LiveSnapshot snapshot;
    snapshot.signed_in = signed_in;
    return snapshot;
}
}
namespace net {
void Shutdown() {}
bool UsesReplacement(std::string_view, PPCContext&) { Unexpected(); }
void GuestError(uint32_t) { Unexpected(); }
XnAddr LocalXnAddr() { Unexpected(); }
void XnAddr::Read(const uint8_t*) { Unexpected(); }
uint64_t XnAddr::Xuid() const { Unexpected(); }
void XnAddr::Write(uint8_t*) const { Unexpected(); }
}
namespace stats {
uint32_t ReadStats(const uint8_t*) { Unexpected(); }
uint32_t WriteStats(const uint8_t*) { Unexpected(); }
}
namespace http {
Response Request(const Endpoint&, const std::string&, const std::string&, const std::string&,
                 const std::string&, const std::string&, int) { Unexpected(); }
bool ParseUrl(const std::string& url, Endpoint*) { CHECK(url == "https://fixture.invalid"); return true; }
Worker::Worker() = default;
Worker::~Worker() = default;
size_t Worker::pending() const { return 0; }
void Worker::Pump() { Unexpected(); }

using nlohmann::json;
Worker::Done pending_reply;
json posted;
std::string recipient;
int readbacks = 0;
void Worker::Post(Endpoint, std::string method, std::string path, std::string body,
                  std::string token, Done done, std::string) {
    if (method == "GET" && path == "/api/users/Owner/games/434D0839") {
        CHECK(token == "Owner" && recipient == "Owner" && body.empty());
        ++readbacks;
        done({200, json{{"achievements", posted}}.dump()});
        return;
    }
    CHECK(method == "POST");
    if (path == "/api/account/login") {
        CHECK(token.empty());
        const auto name = json::parse(body).at("gamertag").get<std::string>();
        CHECK(name == "Owner" || name == "Guest");
        const json profile{{"xuid", name == "Owner" ? "0009000000000100" : "0009000000000200"}, {"gamertag", name}};
        done({200, json{{"profile", profile}, {"token", name}}.dump()});
    } else if (path == "/api/sync" || path == "/api/account/logout") {
        if (done) done({200, "{}"});
    } else if (path == "/api/achievements") {
        CHECK(!pending_reply);
        const auto report = json::parse(body);
        CHECK(report.at("title_id") == "434D0839");
        posted = report.at("achievements");
        recipient = token;
        pending_reply = std::move(done);
    } else Unexpected();
}
}
}
// Only XMsgStartIORequest is linked from live_sessions.cpp. Stub other routes.
#define __imp__XMsgStartIORequest unused_route
#define REX_ROUTE(name, ordinal) extern "C" REX_FUNC(__imp__##name) { Unexpected(); }
#include "guest_exports.inc"
#undef REX_ROUTE
#undef __imp__XMsgStartIORequest
static void sub_823F9F58(PPCContext&, uint8_t*) { Unexpected(); }
#define sub_82303780 __imp__sub_82303780
#include "achievement_wrappers.inc"

namespace {
void Write(uint16_t id, bool batch) {
    std::array<PPCFunc*, 23> imports{};
    imports[22] = Exports().at(0x1F7);
    PPCContext ctx{};
    ctx.imports = imports.data();
    ctx.r[1] = 0x8000;
    ctx.r[13] = 0x3000;
    ctx.lr = 0x82398504;
    auto before = requests;
    if (batch) {
        ctx.r[3] = 2;
        ctx.r[4] = 0x1000;
        ctx.r[5] = 0x2000;
        kernel::W32(0x1000, 0);
        kernel::W32(0x1004, id);
        kernel::W32(0x1008, 0);
        kernel::W32(0x100C, id);
        kernel::W32(0x2000, 997);
        __imp__sub_82303780(ctx, ram);
        CHECK(ctx.r[3] == 997 && kernel::R32(0x2000) == 0);
    } else {
        kernel::W32(0x3100, 0x4000);
        ctx.r[4] = 0;
        ctx.r[5] = id;
        __imp__sub_82474A48(ctx, ram);
        CHECK(ctx.r[3] == 0);
    }
    CHECK(requests == before + 1 && ctx.r[1] == 0x8000 && ctx.lr == 0x82398504);
}

void CheckService(const std::vector<xam::Achievement>& list) {
    using namespace rexglue_guide;
    using nlohmann::json;
    namespace fs = std::filesystem;
    _putenv_s("REXLIVELESS_SERVER", "https://fixture.invalid");
    _putenv_s("BODYCOUNT_VERIFY_SYNC", "1");
    const auto guide = fs::path(directory) / "guide";
    auto client = CreateServerBackend(guide);
    std::vector<AchievementRecord> rows;
    for (const auto& a : list) if (a.unlocked)
        rows.push_back({a.id, a.gamerscore, a.name, int64_t(a.unlocked)});
    CHECK(rows.size() == 2);
    auto sign_in = [&](const std::string& name) {
        client->SignIn(name, "unused", [](const Result& r) { CHECK(r.ok); });
        CHECK(client->signed_in() && client->connected() && client->me().gamertag == name);
    };
    auto report = [&] { client->ReportAchievements("434D0839", rows); };
    auto reply = [](int code) {
        CHECK(http::pending_reply);
        std::exchange(http::pending_reply, {})({code, R"({"gamerscore":123})"});
    };
    report();
    CHECK(!http::pending_reply);
    sign_in("Owner");
    report();
    report();  // Pending request must suppress a duplicate.
    CHECK(http::recipient == "Owner" && http::posted.size() == rows.size());
    const auto first = http::posted;
    for (size_t i = 0; i < rows.size(); ++i) {
        CHECK(first[i].at("id") == rows[i].id && first[i].at("label") == rows[i].label &&
              first[i].at("gamerscore") == rows[i].gamerscore && first[i].at("unlocked") == rows[i].unlocked);
    }
    reply(503);
    CHECK(http::readbacks == 0);
    report();
    CHECK(http::posted == first);
    reply(200);
    report();
    CHECK(client->me().gamerscore == 123 && !http::pending_reply);
    CHECK(http::readbacks == 1);
    _putenv_s("BODYCOUNT_VERIFY_SYNC", "");
    std::puts("PASS local service fixture, two exact awards, duplicate suppression, retry after 503");

    // Last pending callback belongs to the first account, even after the switch.
    rows.push_back({list[2].id, list[2].gamerscore, list[2].name, std::time(nullptr)});
    report();
    CHECK(http::pending_reply && http::posted.size() == 1 && http::recipient == "Owner");
    client->SignOut();
    CHECK(!client->signed_in() && !client->connected());
    sign_in("Guest");
    reply(200);
    CHECK(client->me().gamerscore == 0);
    report();
    if (http::pending_reply)
        std::fprintf(stderr, "Prior awards sent to %s after switch: %s\n", http::recipient.c_str(), http::posted.dump().c_str());
    CHECK(!http::pending_reply);

    // The new account can earn an award in the same second as its first report.
    const std::string owner = "0009000000000100", guest = "0009000000000200";
    auto read = [](const fs::path& path) { std::ifstream f(path); return json::parse(f); };
    auto entered = read(guide / "achievements.json").at("accounts").at(guest).get<int64_t>();
    rows.push_back({list[3].id, list[3].gamerscore, list[3].name, entered});
    report();
    CHECK(http::pending_reply && http::recipient == "Guest" && http::posted.size() == 1 &&
          http::posted[0].at("id") == list[3].id);
    reply(200);
    client->SignOut();
    CHECK(http::readbacks == 1);
    client = CreateServerBackend(guide);
    sign_in("Owner");
    report();
    CHECK(http::pending_reply && http::recipient == "Owner" && http::posted.size() == 3);
    for (size_t i = 0; i < 3; ++i) CHECK(http::posted[i].at("id") == rows[i].id);
    reply(200);
    client->SignOut();
    std::puts("PASS sign-out, delayed callback, same-second unlock, ownership across backend restart");

    // An older profile only records sign-in times. Preserve metadata and avoid
    // granting earlier or tied awards to the later account during migration.
    const auto legacy = guide / "migration";
    CHECK(fs::create_directory(legacy));
    const auto ledger = legacy / "achievements.json";
    const json history{{"owner", owner}, {"accounts", {{owner, 80}, {guest, 100}}}, {"untouched", 1}};
    std::ofstream(ledger) << history.dump();
    rows.resize(3);
    rows[0].unlocked = 99;
    rows[1].unlocked = 100;
    rows[2].unlocked = 101;
    client = CreateServerBackend(legacy);
    sign_in("Guest");
    CHECK(fs::create_directory(legacy / "achievements.json.tmp"));
    report();  // A write failure must preserve the file and suppress submission.
    CHECK(!http::pending_reply && read(ledger) == history);
    CHECK(fs::remove(legacy / "achievements.json.tmp"));
    report();
    CHECK(http::pending_reply && http::recipient == "Guest" && http::posted.size() == 1 &&
          http::posted[0].at("id") == rows[2].id);
    reply(200);
    const auto migrated = read(ledger);
    for (const auto* field : {"owner", "accounts", "untouched"}) CHECK(migrated.at(field) == history.at(field));
    client->SignOut();
    sign_in("Owner");
    report();
    CHECK(http::pending_reply && http::recipient == "Owner" && http::posted.size() == 2);
    reply(200);
    client->SignOut();
    std::ofstream(ledger) << "invalid";
    sign_in("Guest");
    report();
    CHECK(!http::pending_reply && fs::file_size(ledger) == 7);
    client->SignOut();
    std::puts("PASS timestamp-only profile migration, new award ownership, write failure and malformed ledger");
}
}

int main(int argc, char** argv) {
    namespace fs = std::filesystem;
    namespace guest = rexglue_guide::guest;
    CHECK(argc == 3);
    const std::string phase(argv[1]);
    auto root = fs::canonical(argv[2]);
    CHECK(root.parent_path() == fs::canonical("evidence/rex-local"));
    CHECK(root.filename().string().starts_with("fixture-"));
    if (phase == "other") CHECK(fs::create_directory(root /= "other"));
    directory = root.string();
    std::ifstream stream("assets/update/default.xex", std::ios::binary);
    std::vector<uint8_t> contents(std::istreambuf_iterator<char>(stream), {});
    std::string error;
    CHECK(image.Load(contents, error) && image.title_id == 0x434D0839);
    std::set<uint32_t> imported;
    for (const auto& lib : image.import_libraries) {
        if (lib.name != "xam.xex") continue;
        for (const auto& imp : lib.imports) if (imp.function) imported.insert(imp.ordinal);
    }
    CHECK(imported.contains(0x1F7));
    auto original = Exports().at(0x1F7);
    guest::InstallExports();
    CHECK(original && guest::Original("__imp__XMsgStartIORequest") == original && Exports().at(0x1F7) != original);
    CHECK(guest::RunningTitleId() == image.title_id);
    unsigned routes = 0;
    #define REX_ROUTE(name, ord) if (imported.contains(ord) && Exports().at(ord)) ++routes;
    #include "guest_exports.inc"
    #undef REX_ROUTE
    const auto list = xam::Achievements();
    CHECK(routes == 54 && list.size() == 41 && list[0].id == 14 && list[1].id == 15);
    std::set<uint16_t> ids;
    unsigned score = 0, locked = 0, differing = 0;
    for (const auto& a : list) {
        CHECK(ids.insert(a.id).second && !a.name.empty());
        auto png = xam::AchievementImage(a.image);
        CHECK(png.size() >= 24 && !std::memcmp(png.data(), "\x89PNG\r\n\x1a\n", 8));
        score += a.gamerscore;
        differing += a.image != a.id;
        locked += !a.unlocked;
        if (a.id == 14 || a.id == 15)
            std::printf("id=%u image=%u score=%u name=%s\n", a.id, a.image, a.gamerscore, a.name.c_str());
    }
    CHECK(score == 1000 && differing == list.size());
    std::printf("%s title=%08X routed XAM imports=%u SPA=%zu score=%u differing picture IDs=%u locked=%u\n",
                phase.c_str(), image.title_id, routes, list.size(), score, differing, locked);
    const auto file = root / "achievements.bin";
    CHECK(xam::TakeUnlocked().empty());
    if (phase == "write") {
        CHECK(!fs::exists(file) && locked == list.size());
        Write(list[0].id, false);
        Write(list[1].id, true);
        CHECK((xam::TakeUnlocked() == std::vector<uint16_t>{list[0].id, list[1].id}));
    } else if (phase == "restart") {
        CHECK(locked + 2 == list.size() && list[0].unlocked && list[1].unlocked);
    } else {
        CHECK(phase == "other" && !fs::exists(file) && locked == list.size());
        guest::Shutdown();
        return 0;
    }
    CHECK(fs::file_size(file) == 32);
    auto stamp = fs::last_write_time(file);
    signed_in = true;  // The same offline passthrough is used when a session is active.
    Write(list[0].id, true);
    Write(list[1].id, false);
    CHECK(xam::TakeUnlocked().empty() && fs::last_write_time(file) == stamp);
    CHECK(fs::file_size(file) == 32);
    guest::Shutdown();
    std::puts("PASS two local unlocks, duplicate write suppression, no network");
    if (phase == "restart") CheckService(list);
}
