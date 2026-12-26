cmake_minimum_required(VERSION 3.14)
project(subsim VERSION 0.1.2 LANGUAGES CXX)

if(CMAKE_SOURCE_DIR STREQUAL PROJECT_SOURCE_DIR)
  set(SUBSIM_IS_TOP_LEVEL ON)
else()
  set(SUBSIM_IS_TOP_LEVEL OFF)
endif()

option(SUBSIM_INSTALL "Generate install target and CMake package config files" ${SUBSIM_IS_TOP_LEVEL})

add_library(subsim INTERFACE)
add_library(subsim::subsim ALIAS subsim)

target_include_directories(subsim
  INTERFACE
    $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/include>
    $<INSTALL_INTERFACE:include>
)
target_compile_features(subsim INTERFACE cxx_std_17)

if(SUBSIM_INSTALL)
  include(GNUInstallDirs)
  include(CMakePackageConfigHelpers)

  install(TARGETS subsim EXPORT subsimTargets)
  install(DIRECTORY include/subsim DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}")
  install(EXPORT subsimTargets
    FILE subsimTargets.cmake
    NAMESPACE subsim::
    DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/subsim"
  )

  configure_package_config_file(
    "${CMAKE_CURRENT_SOURCE_DIR}/cmake/subsimConfig.cmake.in"
    "${CMAKE_CURRENT_BINARY_DIR}/subsimConfig.cmake"
    INSTALL_DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/subsim"
  )

  write_basic_package_version_file(
    "${CMAKE_CURRENT_BINARY_DIR}/subsimConfigVersion.cmake"
    VERSION "${PROJECT_VERSION}"
    COMPATIBILITY SameMajorVersion
    ARCH_INDEPENDENT
  )

  install(FILES
    "${CMAKE_CURRENT_BINARY_DIR}/subsimConfig.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/subsimConfigVersion.cmake"
    DESTINATION "${CMAKE_INSTALL_LIBDIR}/cmake/subsim"
  )
endif()
