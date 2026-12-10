#include "telemetry.hpp"
#include <charconv>

namespace telemetry {
std::optional<int> parse_id(std::string_view text) {
    if (text.empty()) return std::nullopt;
    int value = 0;
    const auto parsed = std::from_chars(text.data(), text.data() + text.size(), value);
    if (parsed.ec != std::errc{} || parsed.ptr != text.data() + text.size()) return std::nullopt;
    return value;
}
}
