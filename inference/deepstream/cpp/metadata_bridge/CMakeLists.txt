
cmake_minimum_required(VERSION 3.18)

project(TrafficSenseMetadataBridge LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

set(DEEPSTREAM_ROOT
    "/opt/nvidia/deepstream/deepstream-9.2"
)

find_package(PkgConfig REQUIRED)

pkg_check_modules(
    GSTREAMER REQUIRED IMPORTED_TARGET
    gstreamer-1.0
    gstreamer-base-1.0
)

find_path(
    DEEPSTREAM_INCLUDE_DIR
    gstnvdsmeta.h
    PATHS "${DEEPSTREAM_ROOT}/sources/includes"
    REQUIRED
)

# This library provides gst_buffer_get_nvds_batch_meta().
find_library(
    NVDS_GST_META_LIBRARY
    NAMES nvdsgst_meta
    PATHS "${DEEPSTREAM_ROOT}/lib"
    REQUIRED
)

add_library(
    gsttsinferflag
    MODULE
    metadata_bridge.cpp
)

target_include_directories(
    gsttsinferflag
    PRIVATE
    "${DEEPSTREAM_INCLUDE_DIR}"
)

target_link_libraries(
    gsttsinferflag
    PRIVATE
    PkgConfig::GSTREAMER
    "${NVDS_GST_META_LIBRARY}"
)

target_compile_options(
    gsttsinferflag
    PRIVATE
    -Wall
    -Wextra
)

set_target_properties(
    gsttsinferflag
    PROPERTIES
    PREFIX "lib"
    OUTPUT_NAME "gsttsinferflag"
    BUILD_RPATH "${DEEPSTREAM_ROOT}/lib"
    INSTALL_RPATH "${DEEPSTREAM_ROOT}/lib"
)
