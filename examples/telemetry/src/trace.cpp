#include "telemetry.hpp"

namespace telemetry {
std::vector<std::int64_t> differences(const std::vector<int>& values) {
    std::vector<std::int64_t> result;
    for (std::size_t i = 1; i < values.size(); ++i) {
        result.push_back(static_cast<std::int64_t>(values[i]) - values[i - 1]);
    }
    return result;
}

int exceedances(const std::vector<double>& values, double limit) {
    int count = 0;
    for (double value : values) {
        if (!within_limit(value, limit)) ++count;
    }
    return count;
}
}
