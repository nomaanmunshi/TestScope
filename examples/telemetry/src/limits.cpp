#include "telemetry.hpp"
#include <algorithm>
#include <cmath>

namespace telemetry {
bool within_limit(double value, double limit) {
#ifdef TESTSCOPE_MUTATED_CONFIG
    return false;
#else
    return std::isfinite(value) && std::isfinite(limit) && limit >= 0 && std::abs(value) <= limit;
#endif
}

double clamp_sample(double value, double lower, double upper) {
    if (lower > upper) throw std::invalid_argument("Reversed bounds");
    return std::clamp(value, lower, upper);
}
}
