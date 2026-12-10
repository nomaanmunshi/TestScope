#pragma once

#include <optional>
#include <cstdint>
#include <stdexcept>
#include <string_view>
#include <vector>

namespace telemetry {
bool within_limit(double value, double limit);
double clamp_sample(double value, double lower, double upper);
double mean(const std::vector<double>& values);
double peak(const std::vector<double>& values);
std::vector<std::int64_t> differences(const std::vector<int>& values);
int exceedances(const std::vector<double>& values, double limit);
std::optional<int> parse_id(std::string_view text);

inline double normalize(double value, double scale) {
    if (scale == 0) throw std::invalid_argument("Scale must not be zero");
    return value / scale;
}

inline bool is_alarm(int value) {
    return value >= 80;
}
}
