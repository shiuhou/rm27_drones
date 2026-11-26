cmake_minimum_required(VERSION 3.19)
project(rm27_onboard VERSION 0.2.1 LANGUAGES CXX)

if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux")
    message(FATAL_ERROR "rm27-onboard requires Linux")
endif()

find_package(Python3 3.8 REQUIRED COMPONENTS Interpreter)
find_path(JSONCPP_INCLUDE_DIR json/json.h PATH_SUFFIXES jsoncpp REQUIRED)
find_library(JSONCPP_LIBRARY NAMES jsoncpp REQUIRED)

get_filename_component(RM27_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
set(RM27_DEPLOY "${RM27_ROOT}/deploy/rk3576")
set(RM27_RELEASE "${RM27_DEPLOY}/release.py")
set(RM27_BUILD_INFO "${CMAKE_CURRENT_BINARY_DIR}/build-info.json")
set(RM27_VERSION_HEADER "${CMAKE_CURRENT_BINARY_DIR}/build_version.hpp")
set(RM27_SOURCE_MANIFEST "" CACHE FILEPATH "Explicit source-only export provenance manifest")
set(RM27_SOURCE_ARGUMENTS)
if(RM27_SOURCE_MANIFEST)
    get_filename_component(RM27_SOURCE_MANIFEST "${RM27_SOURCE_MANIFEST}" ABSOLUTE)
    list(APPEND RM27_SOURCE_ARGUMENTS "--source-manifest=${RM27_SOURCE_MANIFEST}")
endif()

add_executable(rm27-onboard src/main.cpp)
target_compile_features(rm27-onboard PRIVATE cxx_std_17)
set_target_properties(rm27-onboard PROPERTIES
    CXX_EXTENSIONS OFF
    SKIP_BUILD_RPATH TRUE
    INSTALL_RPATH "")
target_compile_options(rm27-onboard PRIVATE -Wall -Wextra -Wpedantic)
target_include_directories(rm27-onboard PRIVATE "${CMAKE_CURRENT_BINARY_DIR}")
target_include_directories(rm27-onboard SYSTEM PRIVATE "${JSONCPP_INCLUDE_DIR}")
target_link_libraries(rm27-onboard PRIVATE "${JSONCPP_LIBRARY}")

option(RM27_MONITOR "Include ONB-P1 runtime" OFF)
if(RM27_MONITOR)
    target_compile_definitions(rm27-onboard PRIVATE RM27_MONITOR)
endif()
include("${RM27_DEPLOY}/install.cmake")
add_custom_target(rm27-build-info
    COMMAND "${Python3_EXECUTABLE}" "${RM27_RELEASE}" build-info
        "${RM27_BUILD_INFO}" "${RM27_VERSION_HEADER}"
        "${PROJECT_VERSION}" "${CMAKE_SYSTEM_PROCESSOR}" "${CMAKE_VERSION}" "${CMAKE_BUILD_TYPE}"
        "${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}"
        "${CMAKE_CXX_COMPILER}" "${JSONCPP_INCLUDE_DIR}" "${JSONCPP_LIBRARY}"
        "--toolchain=${CMAKE_TOOLCHAIN_FILE}" ${RM27_SOURCE_ARGUMENTS} ${RM27_BUILD_ARTIFACTS}
        "${CMAKE_CURRENT_LIST_FILE}" "${CMAKE_CURRENT_SOURCE_DIR}/src/main.cpp"
        "${RM27_DEPLOY}/install.cmake" "${RM27_RELEASE}" "${RM27_CONFIG}"
        "${RM27_ROOT}/tests/onboard/p0_checks.py" ${RM27_MONITOR_INPUTS}
    BYPRODUCTS "${RM27_BUILD_INFO}" "${RM27_VERSION_HEADER}"
    VERBATIM)
add_dependencies(rm27-onboard rm27-build-info)

include(CTest)
if(BUILD_TESTING AND NOT CMAKE_CROSSCOMPILING AND NOT RM27_MONITOR)
    add_test(NAME onboard-p0
        COMMAND "${Python3_EXECUTABLE}" "${RM27_ROOT}/tests/onboard/p0_checks.py"
                "${CMAKE_CURRENT_BINARY_DIR}" "$<TARGET_FILE:rm27-onboard>")
endif()
