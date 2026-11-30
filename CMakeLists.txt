cmake_minimum_required(VERSION 3.20)
project(jpl_runtime C)

option(JPL_BUILD_GPU "Build the optional Vulkan runtime" ON)
add_subdirectory(runtime)

if(JPL_BUILD_GPU)
  find_package(Vulkan QUIET)
  if(Vulkan_FOUND)
    add_subdirectory(gpu)
  else()
    message(STATUS "Vulkan SDK not found: CPU fallback runtime only")
  endif()
endif()
