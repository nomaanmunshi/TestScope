#include "telemetry.hpp"
#include <algorithm>
#include <numeric>

namespace telemetry {
double mean(const std::vector<double>& values) {
    if (values.empty()) throw std::invalid_argument("Empty samples");
    return std::accumulate(values.begin(), values.end(), 0.0) / values.size();
}

double peak(const std::vector<double>& values) {
    if (values.empty()) throw std::invalid_argument("Empty samples");
    return *std::max_element(values.begin(), values.end());
}
}
