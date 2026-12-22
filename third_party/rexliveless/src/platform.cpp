#include <cctype>
#include "backend.h"

#if defined(__APPLE__)
#include <TargetConditionals.h>
#endif

namespace rexglue_guide {

const char* ThisPlatform() {
#if defined(__SWITCH__)
  return "switch";
#elif defined(__ORBIS__) || defined(__PROSPERO__)  // PS4, PS5
  return "playstation";
#elif defined(__ANDROID__)
  return "android";
#elif defined(__APPLE__) && TARGET_OS_IPHONE
  return "ios";
#elif defined(__APPLE__)
  return "macos";
#elif defined(_WIN32)
  return "windows";
#elif defined(__linux__)
  return "linux";
#else
  return "";
#endif
}

std::string ValidateGamertag(const std::string& gamertag) {
  if (gamertag.empty()) return "Enter a gamertag.";
  if (gamertag.size() > 15) return "Gamertags can be up to 15 characters.";
  if (!std::isalpha(static_cast<unsigned char>(gamertag[0])))
    return "Gamertags must start with a letter.";
  for (size_t i = 0; i < gamertag.size(); ++i) {
    const unsigned char c = static_cast<unsigned char>(gamertag[i]);
    if (c == ' ') {
      if (gamertag[i - 1] == ' ' || i + 1 == gamertag.size())
        return "Gamertags can't have double or trailing spaces.";
    } else if (!std::isalnum(c)) {
      return "Gamertags can only use letters, numbers and spaces.";
    }
  }
  return {};
}

}  // namespace rexglue_guide
