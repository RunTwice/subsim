cmake_minimum_required(VERSION 3.14)
project(subsim VERSION 0.1.1 LANGUAGES CXX)

add_library(subsim INTERFACE)
add_library(subsim::subsim ALIAS subsim)

target_include_directories(subsim
  INTERFACE
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
)
target_compile_features(subsim INTERFACE cxx_std_17)
