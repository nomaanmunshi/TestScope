cmake_minimum_required(VERSION 3.20)
project(testscope_telemetry LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
option(TESTSCOPE_COVERAGE "Enable Clang source coverage" OFF)
if(TESTSCOPE_COVERAGE)
    if(NOT CMAKE_CXX_COMPILER_ID MATCHES "Clang")
        message(FATAL_ERROR "Coverage requires Clang")
    endif()
    if(NOT CMAKE_CXX_FLAGS MATCHES "-fcoverage-mapping")
        set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -fprofile-instr-generate -fcoverage-mapping -O0 -g" CACHE STRING "C++ flags" FORCE)
    endif()
endif()

include(FetchContent)
FetchContent_Declare(googletest
    URL https://github.com/google/googletest/archive/refs/tags/v1.15.2.tar.gz
    URL_HASH SHA256=7b42b4d6ed48810c5362c265a17faebe90dc2373c885e5216439d37927f02926
    DOWNLOAD_EXTRACT_TIMESTAMP TRUE
)
set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
FetchContent_MakeAvailable(googletest)
add_library(telemetry src/limits.cpp src/statistics.cpp src/trace.cpp src/text.cpp)
target_include_directories(telemetry PUBLIC include)
add_executable(telemetry_tests tests/telemetry_test.cpp)
target_link_libraries(telemetry_tests PRIVATE telemetry GTest::gtest_main)
enable_testing()
add_test(NAME telemetry COMMAND telemetry_tests)
