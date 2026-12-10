#include "telemetry.hpp"
#include <gtest/gtest.h>
#include <limits>
#include <numeric>

TEST(Limits, InclusiveBoundary) {
    EXPECT_TRUE(telemetry::within_limit(5, 5));
    EXPECT_TRUE(telemetry::within_limit(-5, 5));
    EXPECT_FALSE(telemetry::within_limit(6, 5));
}
TEST(Limits, RejectsInvalidValues) {
    EXPECT_FALSE(telemetry::within_limit(1, -2));
    EXPECT_FALSE(telemetry::within_limit(std::numeric_limits<double>::quiet_NaN(), 5));
}
TEST(Limits, ClampsAndValidates) {
    EXPECT_EQ(telemetry::clamp_sample(12, 0, 10), 10);
    EXPECT_EQ(telemetry::clamp_sample(-1, 0, 10), 0);
    EXPECT_THROW(telemetry::clamp_sample(1, 3, 2), std::invalid_argument);
}
TEST(Limits, BatchValidation) {
    int accepted = 0;
    for (int i = 0; i < 200000; ++i) accepted += telemetry::within_limit(i % 11 - 5, 5);
    EXPECT_EQ(accepted, 200000);
}
TEST(Statistics, Average) {
    EXPECT_DOUBLE_EQ(telemetry::mean({2, 4, 6}), 4);
    EXPECT_DOUBLE_EQ(telemetry::mean({-3, 3}), 0);
}
TEST(Statistics, Peak) {
    EXPECT_EQ(telemetry::peak({-5, -2, -9}), -2);
}
TEST(Statistics, EmptyInput) {
    EXPECT_THROW(telemetry::mean({}), std::invalid_argument);
    EXPECT_THROW(telemetry::peak({}), std::invalid_argument);
}
TEST(Statistics, RepeatedWindows) {
    std::vector<double> samples(2048);
    std::iota(samples.begin(), samples.end(), 0.0);
    double total = 0;
    for (int i = 0; i < 3000; ++i) total += telemetry::mean(samples);
    EXPECT_DOUBLE_EQ(total, 1023.5 * 3000);
}
TEST(Trace, AdjacentDifferences) {
    EXPECT_EQ(telemetry::differences({1, 4, 2}), (std::vector<std::int64_t>{3, -2}));
}
TEST(Trace, ExtremeDifferenceDoesNotOverflow) {
    const auto minimum = std::numeric_limits<int>::min();
    const auto maximum = std::numeric_limits<int>::max();
    EXPECT_EQ(telemetry::differences({minimum, maximum}),
              (std::vector<std::int64_t>{static_cast<std::int64_t>(maximum) - minimum}));
}
TEST(Trace, ShortInputs) {
    EXPECT_TRUE(telemetry::differences({}).empty());
    EXPECT_TRUE(telemetry::differences({4}).empty());
}
TEST(Trace, LargeTrace) {
    std::vector<int> samples(10000);
    std::iota(samples.begin(), samples.end(), 0);
    std::size_t observed = 0;
    for (int i = 0; i < 120; ++i) observed += telemetry::differences(samples).size();
    EXPECT_EQ(observed, 9999U * 120);
}
TEST(Text, SignedInteger) {
    EXPECT_EQ(telemetry::parse_id("42"), 42);
    EXPECT_EQ(telemetry::parse_id("-5"), -5);
}
TEST(Text, RejectsTrailingCharacters) {
    EXPECT_FALSE(telemetry::parse_id("12x"));
    EXPECT_FALSE(telemetry::parse_id(""));
    EXPECT_FALSE(telemetry::parse_id("99999999999999999999"));
}
TEST(Text, RepeatedParsing) {
    int total = 0;
    for (int i = 0; i < 150000; ++i) total += telemetry::parse_id("123").value();
    EXPECT_EQ(total, 18450000);
}
TEST(Replay, IndirectLimits) {
    EXPECT_EQ(telemetry::exceedances({0, 3, -6, 5}, 5), 1);
}
TEST(Replay, Normalization) {
    EXPECT_DOUBLE_EQ(telemetry::normalize(10, 2), 5);
    EXPECT_THROW(telemetry::normalize(1, 0), std::invalid_argument);
}
TEST(Replay, AlarmBoundary) {
    EXPECT_FALSE(telemetry::is_alarm(79));
    EXPECT_TRUE(telemetry::is_alarm(80));
    EXPECT_TRUE(telemetry::is_alarm(81));
}
