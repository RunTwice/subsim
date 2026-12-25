cmake_minimum_required(VERSION 3.14)
project(subsim_cmake_demo LANGUAGES CXX)

add_subdirectory("${CMAKE_CURRENT_SOURCE_DIR}/../.." "${CMAKE_CURRENT_BINARY_DIR}/subsim_build")

add_executable(cmake_demo main.cpp)
target_link_libraries(cmake_demo PRIVATE subsim::subsim)
